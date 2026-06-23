#!/usr/bin/env python3
"""
简化的RLCC命令行工具
"""

import socket
import struct
import json
import time
import sys
import argparse
import threading
import queue
import os

NETLINK_RLCC = 31
RLCC_MAGIC = 0x524C4343
# PID_MAGIC = 0x524C4344
RLCC_CMD_INIT = 0
RLCC_CMD_ACK = 1
RLCC_CMD_SET_CWND = 2
RLCC_CMD_END = 3
# 事件类型定义
# EVENT_CONNECTION_ESTABLISHED = 0
# EVENT_CONNECTION_CLOSED = 4

class RLCCClient:
    def __init__(self):
        self.netlink_sock = None
        self.pid = os.getpid()  # 使用进程ID
        
        # TCP连接映射：rlcc_id -> TCP socket
        self.rlcc_sockets = {}
        # 连接信息映射：四元组 -> rlcc_id
        self.conn_info_map = {}
        # 接收队列
        self.recv_queue = queue.Queue()
        # 接收线程运行标志
        self.running = True
        # 启动接收线程
        self.recv_thread = None

        self.ack_received = False
        self.ack_condition = threading.Condition()
        # self.hosts = set()
        self.rlcc_ids = set()
    
    def initialize(self):
        try:
            # 创建Netlink socket
            self.netlink_sock = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, NETLINK_RLCC)
            self.netlink_sock.settimeout(60.0)
            self.pid = os.getpid()  # 使用进程ID
            # 绑定socket，加入组播组1
            self.netlink_sock.bind((self.pid, 0))
            print(f"Netlink socket created with PID: {self.pid}")
            
            self.recv_thread = threading.Thread(target=self._receive_messages, daemon=True)
            self.recv_thread.start()
            print(f"Start Netlink receiver")
            if self._send_init_message():
                print("Initialization successful")
                return True
            else:
                print("Initialization failed: No ACK received")
                return False
        except Exception as e:
            print(f"Failed to create Netlink socket: {e}")
            return False

    def _send_init_message(self):
        """发送初始化消息到内核"""
        try:
            print(f"Sending initialization message to kernel, PID={self.pid}")
            msg_len = 16 # 头16字节 + 数据长度
            
            nl_header = struct.pack('=IHHII',
                                  msg_len,
                                  RLCC_CMD_INIT,  # 消息类型
                                  0,              # 标志
                                  0,              # 序列号
                                  self.pid)       # 发送方PID
            
            # 组合完整的消息
            message = nl_header

            print(f"client sends init message")
            # add function for receive ack message
            with self.ack_condition:
                self.ack_received = False
                self.netlink_sock.sendto(message, (0, 0))
                
                # 等待ACK，最多5秒
                start_time = time.time()
                while not self.ack_received:
                    timeout = 5 - (time.time() - start_time)
                    if timeout <= 0:
                        print("client ack timeout")
                        return False
                    
                    # 等待条件变量
                    self.ack_condition.wait(timeout)
                
                print("client receive ack")
                return True
            
        except Exception as e:
            print(f"client fails to send init message: {e}")
            return False

    def _receive_messages(self):
        """后台接收线程"""
        while self.running:
            try:
                data, addr = self.netlink_sock.recvfrom(4096)
                # print("Correct in receive data: ", data)
                if len(data) >= 16:
                    # 解析Netlink头
                    nlmsg_len, nlmsg_type, nlmsg_flags, nlmsg_seq, nlmsg_pid = \
                        struct.unpack('=IHHII', data[:16])
                    
                    if nlmsg_type == RLCC_CMD_ACK and len(data) >= 24:
                        # 解析内核动作结构
                        id, cwnd = struct.unpack('=iI', data[16:24])
                        # 收到ACK
                        with self.ack_condition:
                            self.ack_received = True
                            self.ack_condition.notify_all()
                        print(f"[客户端] 收到ACK: id={id}")
                        continue

                    # 只处理连接建立和关闭事件
                    if nlmsg_type == RLCC_CMD_INIT:
                        if len(data) >= 36:  # 头16字节 + 通知16字节
                            notify_data = data[16:36]
                            (rlcc_id, local_ip, remote_ip,
                             local_port, remote_port, user_pid) = \
                                struct.unpack('<i I I H H I', notify_data)

                            # rlcc_id = struct.unpack('<I', struct.pack('>I', rlcc_id))[0]
                            if user_pid != RLCC_MAGIC:
                                continue
                            # 将端口从网络字节序转换为主机字节序
                            local_port = socket.ntohs(local_port)
                            remote_port = socket.ntohs(remote_port)
                            
                            # 将IP从网络字节序转换为字符串
                            local_ip_str = self._ip_to_str(local_ip)
                            remote_ip_str = self._ip_to_str(remote_ip)
                            
                            # 将消息放入队列
                            self.recv_queue.put({
                                'type': nlmsg_type,
                                'rlcc_id': rlcc_id,
                                'local_ip': local_ip_str,
                                'remote_ip': remote_ip_str,
                                'local_port': local_port,
                                'remote_port': remote_port
                            })
                            
                            print(f"Received message: type={nlmsg_type}, id={rlcc_id}, "
                                  f"local={local_ip_str}:{local_port}, "
                                  f"remote={remote_ip_str}:{remote_port}")
                    elif nlmsg_type == RLCC_CMD_END:
                        if len(data) >= 36:  # 头16字节 + 通知16字节
                            notify_data = data[16:36]
                            (rlcc_id, local_ip, remote_ip,
                             local_port, remote_port, user_pid) = \
                                struct.unpack('<i I I H H I', notify_data)
                            # rlcc_id = struct.unpack('<I', struct.pack('>I', rlcc_id))[0]
                            if user_pid != RLCC_MAGIC:
                                continue
                            # 查找对应的TCP socket并关闭
                            for rs_id, sock in list(self.rlcc_sockets.items()):
                                if rlcc_id == rs_id:
                                    try:
                                        sock.close()
                                    except:
                                        pass
                                    del self.rlcc_sockets[rlcc_id]
                                    print(f"  Closed and removed TCP socket for rlcc_id: {rlcc_id}")
                                    break
                            
                            # 从连接信息映射中移除
                            for conn_info, rid in list(self.conn_info_map.items()):
                                if rid == rlcc_id:
                                    del self.conn_info_map[conn_info]
                                    break
                
            except socket.timeout:
                print("Warning in Timeout")
                continue
            except Exception as e:
                if self.running:
                    print(f"Error in receive thread: {e}")
    
    def _ip_to_str(self, ip_int):
        """转换IP地址为字符串"""
        try:
            return socket.inet_ntoa(struct.pack('<I', ip_int))
        except:
            return "0.0.0.0"
    
    def _wait_for_connection_notification(self, local_ip, local_port, remote_ip, remote_port, timeout=10):
        """
        等待特定连接的通知
        返回对应的rlcc_id，如果超时返回None
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout:
            try:
                # 从队列中获取消息，超时0.5秒
                msg = self.recv_queue.get(timeout=0.5)
                # 检查是否是连接建立通知，并且匹配四元组
                if (msg['type'] == RLCC_CMD_INIT and
                    msg['local_ip'] == local_ip and
                    msg['local_port'] == local_port and
                    msg['remote_ip'] == remote_ip and
                    msg['remote_port'] == remote_port):
                    return msg['rlcc_id']
                
                # 如果不是我们要的消息，放回队列
                self.recv_queue.put(msg)
                    
            except queue.Empty:
                continue
        
        return None
    
    def create_tcp_link(self, host, port):
        """
        创建TCP连接并等待内核通知
        返回: (tcp_socket, rlcc_id) 或 (tcp_socket, None) 如果超时
        """
        # self.hosts.add(host)
        try:
            # 创建TCP socket
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            print(f"Connecting to {host}:{port}...")
            tcp_sock.connect((host, port))
            print(f"Connected to {host}:{port}")
            tcp_sock.settimeout(60)
            tcp_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            
            # 获取本地地址信息（内核分配的）
            local_ip, local_port = tcp_sock.getsockname()
            # 获取远端地址信息
            remote_ip, remote_port = tcp_sock.getpeername()          
            print(f"Local endpoint: {local_ip}:{local_port}")
            print(f"Remote endpoint: {remote_ip}:{remote_port}")
            
            # 等待内核发送该连接的通知
            print(f"Waiting for kernel notification...")
            rlcc_id = self._wait_for_connection_notification(
                local_ip, local_port, remote_ip, remote_port, timeout=5
            )
            if rlcc_id is not None:
                # 保存映射关系
                self.rlcc_sockets[rlcc_id] = tcp_sock
                # self.rlcc_sockets[tcp_sock] = rlcc_id
                self.conn_info_map[(local_ip, local_port, remote_ip, remote_port)] = rlcc_id
                print(f"Successfully mapped TCP connection to rlcc_id: {rlcc_id}")
                return tcp_sock, rlcc_id
            else:
                print(f"Warning: No kernel notification received for connection")
                return tcp_sock, None
                
        except Exception as e:
            print(f"Error creating TCP link: {e}")
            return None, None
    
    def listen(self, duration=10):
        """
        监听内核发送的消息
        注意：实际监听由后台线程完成，这里只是等待一段时间
        """
        print(f"Listening for RLCC events for {duration} seconds...")
        print("-" * 60)
        
        start_time = time.time()
        messages_received = 0
        
        while time.time() - start_time < duration:
            try:
                # 从队列中获取消息
                msg = self.recv_queue.get(timeout=0.5)
                messages_received += 1
                
                event_type_str = "Connection Established" if msg['type'] == RLCC_CMD_INIT else "Connection Closed"
                print(f"\n[{time.strftime('%H:%M:%S')}] {event_type_str}:")
                print(f"  RLCC ID: {msg['rlcc_id']}")
                print(f"  Local:  {msg['local_ip']}:{msg['local_port']}")
                print(f"  Remote: {msg['remote_ip']}:{msg['remote_port']}")
                
                # 如果是连接关闭，从映射中移除
                if msg['type'] == RLCC_CMD_END:
                    # 查找对应的TCP socket并关闭
                    for rlcc_id, sock in list(self.rlcc_sockets.items()):
                        if rlcc_id == msg['rlcc_id']:
                            try:
                                sock.close()
                            except:
                                pass
                            del self.rlcc_sockets[rlcc_id]
                            print(f"  Closed and removed TCP socket for rlcc_id: {rlcc_id}")
                            break
                    
                    # 从连接信息映射中移除
                    for conn_info, rid in list(self.conn_info_map.items()):
                        if rid == msg['rlcc_id']:
                            del self.conn_info_map[conn_info]
                            break
                    
            except queue.Empty:
                continue
            except Exception as e:
                print(f"Error processing message: {e}")
        
        print(f"\nTotal messages received: {messages_received}")
        print(f"Active connections: {len(self.rlcc_sockets)}")
    
    def send_action(self, rlcc_id, cwnd):
        """
        发送控制命令到内核
        """
        try:
            # 构建命令数据
            data = struct.pack('i I',
                rlcc_id,
                cwnd
            )
            # print("struct data")
            # 构建Netlink消息头
            msg_len = 16 + len(data)
            nl_header = struct.pack('=IHHII',
                                  msg_len,
                                  RLCC_CMD_SET_CWND,  # 类型
                                  0,  # 标志
                                  0,  # 序列号
                                  self.pid)
            # 发送消息到内核
            self.netlink_sock.sendto(nl_header + data, (0, 0))
            return True
            
        except Exception as e:
            print(f"Error sending command: {e}")
            return False
    
    def get_active_connections(self):
        """获取所有活动连接"""
        connections = []
        for rlcc_id, sock in self.rlcc_sockets.items():
            try:
                local_ip, local_port = sock.getsockname()
                remote_ip, remote_port = sock.getpeername()
                connections.append({
                    'rlcc_id': rlcc_id,
                    'local': f"{local_ip}:{local_port}",
                    'remote': f"{remote_ip}:{remote_port}",
                    'socket': sock
                })
            except:
                continue
        return connections
    
    def close_all(self):
        """关闭所有连接"""
        print("Closing all connections...")
        
        # 停止接收线程
        self.running = False
        if self.recv_thread.is_alive():
            self.recv_thread.join(timeout=2.0)
        
        # 关闭所有TCP连接
        for rlcc_id, sock in list(self.rlcc_sockets.items()):
            try:
                sock.close()
                print(f"Closed TCP socket for rlcc_id: {rlcc_id}")
            except:
                pass
        
        # 关闭Netlink socket
        try:
            self.netlink_sock.close()
            print("Closed Netlink socket")
        except:
            pass

    def __del__(self):
        """析构函数作为备份"""
        self.close_all()


import ctypes
import struct
import pickle
import json
from datetime import datetime

# 您的TCP信息结构体
class tcp_info(ctypes.Structure):
    _fields_ = [
        # 1. 前6个普通字节字段
        ("tcpi_state", ctypes.c_uint8),
        ("tcpi_ca_state", ctypes.c_uint8),
        ("tcpi_retransmits", ctypes.c_uint8),
        ("tcpi_probes", ctypes.c_uint8),
        ("tcpi_backoff", ctypes.c_uint8),
        ("tcpi_options", ctypes.c_uint8),
        
        # 2. 第7字节：位字段
        ("tcpi_wscale", ctypes.c_uint8),
        
        # 3. 第8字节：位字段
        ("tcpi_delivery_rate_app_limited", ctypes.c_uint8),
        
        # 4. 32位整数字段
        ("tcpi_rto", ctypes.c_uint32),
        ("tcpi_ato", ctypes.c_uint32),
        ("tcpi_snd_mss", ctypes.c_uint32),
        ("tcpi_rcv_mss", ctypes.c_uint32),
        
        ("tcpi_unacked", ctypes.c_uint32),
        ("tcpi_sacked", ctypes.c_uint32),
        ("tcpi_lost", ctypes.c_uint32),
        ("tcpi_retrans", ctypes.c_uint32),
        ("tcpi_fackets", ctypes.c_uint32),
        
        # 5. 时间相关字段
        ("tcpi_last_data_sent", ctypes.c_uint32),
        ("tcpi_last_ack_sent", ctypes.c_uint32),
        ("tcpi_last_data_recv", ctypes.c_uint32),
        ("tcpi_last_ack_recv", ctypes.c_uint32),
        
        # 6. 度量指标
        ("tcpi_pmtu", ctypes.c_uint32),
        ("tcpi_rcv_ssthresh", ctypes.c_uint32),
        ("tcpi_rtt", ctypes.c_uint32),
        ("tcpi_rttvar", ctypes.c_uint32),
        ("tcpi_snd_ssthresh", ctypes.c_uint32),
        ("tcpi_snd_cwnd", ctypes.c_uint32),
        ("tcpi_advmss", ctypes.c_uint32),
        ("tcpi_reordering", ctypes.c_uint32),
        
        ("tcpi_rcv_rtt", ctypes.c_uint32),
        ("tcpi_rcv_space", ctypes.c_uint32),
        ("tcpi_total_retrans", ctypes.c_uint32),
        
        # 7. 64位整数字段开始
        ("tcpi_pacing_rate", ctypes.c_uint64),
        ("tcpi_max_pacing_rate", ctypes.c_uint64),
        ("tcpi_bytes_acked", ctypes.c_uint64),
        ("tcpi_bytes_received", ctypes.c_uint64),
        
        # 8. 返回32位整数
        ("tcpi_segs_out", ctypes.c_uint32),
        ("tcpi_segs_in", ctypes.c_uint32),
        
        ("tcpi_notsent_bytes", ctypes.c_uint32),
        ("tcpi_min_rtt", ctypes.c_uint32),
        
        ("tcpi_data_segs_in", ctypes.c_uint32),
        ("tcpi_data_segs_out", ctypes.c_uint32),
        
        # 9. 更多64位字段
        ("tcpi_delivery_rate", ctypes.c_uint64),
        
        ("tcpi_busy_time", ctypes.c_uint64),
        ("tcpi_rwnd_limited", ctypes.c_uint64),
        ("tcpi_sndbuf_limited", ctypes.c_uint64),
        
        # 10. 返回32位字段
        ("tcpi_delivered", ctypes.c_uint32),
        ("tcpi_delivered_ce", ctypes.c_uint32),
        
        # 11. 更多64位字段
        ("tcpi_bytes_sent", ctypes.c_uint64),
        ("tcpi_bytes_retrans", ctypes.c_uint64),
        
        # 12. 最后32位字段
        ("tcpi_dsack_dups", ctypes.c_uint32),
        ("tcpi_reord_seen", ctypes.c_uint32),
        ("tcpi_rcv_ooopack", ctypes.c_uint32),
        ("tcpi_snd_wnd", ctypes.c_uint32),
    ]


class TCPDataSaver:
    def __init__(self, filename=None):
        """初始化数据保存器"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.filename = f"tcp_info_data_{timestamp}.bin"
        else:
            self.filename = filename
        
        # 元数据文件
        self.meta_filename = self.filename.replace('.bin', '.meta.json')
        
    def save_tcp_info(self, tcp_info_instance):
        """
        保存单个tcp_info结构体到二进制文件
        
        参数:
            tcp_info_instance: tcp_info结构体的实例
        """
        # 获取结构体的原始字节
        raw_bytes = bytes(tcp_info_instance)
        
        # 保存到文件
        with open(self.filename, 'ab') as f:  # 追加模式
            f.write(raw_bytes)
        
        print(f"Saved {len(raw_bytes)} bytes to {self.filename}")
        return len(raw_bytes)
    
    def save_tcp_info_batch(self, tcp_info_list):
        """
        批量保存tcp_info结构体
        
        参数:
            tcp_info_list: tcp_info实例的列表
        """
        total_bytes = 0
        for info in tcp_info_list:
            total_bytes += self.save_tcp_info(info)
        
        # 保存元数据
        self._save_metadata(len(tcp_info_list), total_bytes)
        
        return total_bytes
    
    def save_tcp_info_with_timestamp(self, tcp_info_instance, timestamp=None):
        """
        保存tcp_info结构体并附带时间戳
        
        参数:
            tcp_info_instance: tcp_info结构体的实例
            timestamp: 时间戳，如果为None则使用当前时间
        """
        if timestamp is None:
            timestamp = datetime.now().timestamp()
        
        # 创建带时间戳的数据包
        data_packet = {
            'timestamp': timestamp,
            'data': bytes(tcp_info_instance)
        }
        
        # 使用pickle保存
        with open(self.filename.replace('.bin', '_with_ts.pkl'), 'ab') as f:
            pickle.dump(data_packet, f)
        
        return len(data_packet['data'])
    
    def _save_metadata(self, num_records, total_bytes):
        """保存元数据"""
        metadata = {
            'filename': self.filename,
            'num_records': num_records,
            'total_bytes': total_bytes,
            'record_size': ctypes.sizeof(tcp_info),
            'created_at': datetime.now().isoformat(),
            'format': 'binary',
            'endianness': 'little' if struct.pack('@I', 1) == struct.pack('<I', 1) else 'big'
        }
        
        with open(self.meta_filename, 'w') as f:
            json.dump(metadata, f, indent=2)
    
    def save_as_csv(self, tcp_info_instance, csv_filename=None):
        """
        将tcp_info保存为CSV格式（可选，用于调试）
        
        参数:
            tcp_info_instance: tcp_info结构体的实例
            csv_filename: CSV文件名
        """
        if csv_filename is None:
            csv_filename = self.filename.replace('.bin', '.csv')
        
        # 检查文件是否存在，如果不存在则写入标题
        write_header = not os.path.exists(csv_filename)
        
        with open(csv_filename, 'a') as f:
            if write_header:
                # 写入字段名
                fields = [field[0] for field in tcp_info._fields_]
                f.write(','.join(fields) + '\n')
            
            # 写入数据
            values = []
            for field_name, _ in tcp_info._fields_:
                value = getattr(tcp_info_instance, field_name)
                values.append(str(value))
            
            f.write(','.join(values) + '\n')

# # 使用示例
# def example_usage():
#     """示例使用方式"""
#     # 假设您已经从内核读取了数据
#     # 这里创建一个模拟的tcp_info实例
#     info = tcp_info()
    
#     # 填充一些示例数据
#     info.tcpi_state = 1
#     info.tcpi_ca_state = 2
#     info.tcpi_snd_cwnd = 100
#     info.tcpi_rtt = 50000
#     # ... 其他字段
    
#     # 保存数据
#     saver = TCPDataSaver()
    
#     # 保存单个结构体
#     saver.save_tcp_info(info)
    
#     # 或者批量保存
#     # info_list = [info1, info2, info3]
#     # saver.save_tcp_info_batch(info_list)
    
#     print(f"数据结构大小: {ctypes.sizeof(tcp_info)} 字节")
#     print(f"数据已保存到: {saver.filename}")

# if __name__ == "__main__":
#     example_usage()

def main():
    pass

if __name__ == '__main__':
    main()