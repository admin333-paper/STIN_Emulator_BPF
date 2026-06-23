import pickle
import socket
import sys
import redis
import psutil
import threading
import time
import ctypes
import os
import re
current_path = os.path.dirname(os.path.abspath(__file__))
parent_path = os.path.dirname(current_path)
sys.path.append(current_path)
import controller
from sage_rl.sage import TCPDataProcessor
from probe_min_rtt_sender import PropagationMonitor
from probe_udp_receiver import DelayReceiver
import math
import json
MAX_CWND = 20000
MIN_CWND = 10
# REDIS_HOST = '10.134.180.138'
REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
redis_conn.set('stop_trans_flag', 'FALSE')

num_flow = 1

class tcp_info(ctypes.Structure):
    """
    Linux内核tcp_info结构体的Python ctypes表示
    包含完整字段，正确处理位字段和对齐
    """
    _fields_ = [
        # 1. 前6个普通字节字段
        ("tcpi_state", ctypes.c_uint8),               # 偏移 0
        ("tcpi_ca_state", ctypes.c_uint8),            # 偏移 1
        ("tcpi_retransmits", ctypes.c_uint8),         # 偏移 2
        ("tcpi_probes", ctypes.c_uint8),              # 偏移 3
        ("tcpi_backoff", ctypes.c_uint8),             # 偏移 4
        ("tcpi_options", ctypes.c_uint8),             # 偏移 5
        
        # 2. 第7字节：位字段 - tcpi_snd_wscale:4, tcpi_rcv_wscale:4
        ("tcpi_wscale", ctypes.c_uint8),                   # 偏移 6
        
        # 3. 第8字节：位字段 - tcpi_delivery_rate_app_limited:1, tcpi_fastopen_client_fail:2
        ("tcpi_delivery_rate_app_limited", ctypes.c_uint8),                   # 偏移 7
        
        # 4. 32位整数字段（需要4字节对齐，但前面8个字节正好对齐）
        ("tcpi_rto", ctypes.c_uint32),                # 偏移 8
        ("tcpi_ato", ctypes.c_uint32),                # 偏移 12
        ("tcpi_snd_mss", ctypes.c_uint32),            # 偏移 16
        ("tcpi_rcv_mss", ctypes.c_uint32),            # 偏移 20
        
        ("tcpi_unacked", ctypes.c_uint32),            # 偏移 24
        ("tcpi_sacked", ctypes.c_uint32),             # 偏移 28
        ("tcpi_lost", ctypes.c_uint32),               # 偏移 32
        ("tcpi_retrans", ctypes.c_uint32),            # 偏移 36
        ("tcpi_fackets", ctypes.c_uint32),            # 偏移 40
        
        # 5. 时间相关字段（单位：毫秒）
        ("tcpi_last_data_sent", ctypes.c_uint32),     # 偏移 44
        ("tcpi_last_ack_sent", ctypes.c_uint32),      # 偏移 48
        ("tcpi_last_data_recv", ctypes.c_uint32),     # 偏移 52
        ("tcpi_last_ack_recv", ctypes.c_uint32),      # 偏移 56
        
        # 6. 度量指标
        ("tcpi_pmtu", ctypes.c_uint32),               # 偏移 60
        ("tcpi_rcv_ssthresh", ctypes.c_uint32),       # 偏移 64
        ("tcpi_rtt", ctypes.c_uint32),                # 偏移 68 - 单位：微秒
        ("tcpi_rttvar", ctypes.c_uint32),             # 偏移 72 - 单位：微秒
        ("tcpi_snd_ssthresh", ctypes.c_uint32),       # 偏移 76
        ("tcpi_snd_cwnd", ctypes.c_uint32),           # 偏移 80 - 拥塞窗口（段数）
        ("tcpi_advmss", ctypes.c_uint32),             # 偏移 84
        ("tcpi_reordering", ctypes.c_uint32),         # 偏移 88
        
        ("tcpi_rcv_rtt", ctypes.c_uint32),            # 偏移 92
        ("tcpi_rcv_space", ctypes.c_uint32),          # 偏移 96
        
        ("tcpi_total_retrans", ctypes.c_uint32),      # 偏移 100
        
        # 7. 64位整数字段开始（需要8字节对齐）
        
        ("tcpi_pacing_rate", ctypes.c_uint64),        # 偏移 112 - 单位：bps
        ("tcpi_max_pacing_rate", ctypes.c_uint64),    # 偏移 120 - 单位：bps
        ("tcpi_bytes_acked", ctypes.c_uint64),        # 偏移 128 - 已确认字节数
        ("tcpi_bytes_received", ctypes.c_uint64),     # 偏移 136 - 接收字节数
        
        # 8. 返回32位整数
        ("tcpi_segs_out", ctypes.c_uint32),           # 偏移 144 - 发送段数
        ("tcpi_segs_in", ctypes.c_uint32),            # 偏移 148 - 接收段数
        
        ("tcpi_notsent_bytes", ctypes.c_uint32),      # 偏移 152 - 未发送字节数
        ("tcpi_min_rtt", ctypes.c_uint32),            # 偏移 156 - 单位：微秒
        
        ("tcpi_data_segs_in", ctypes.c_uint32),       # 偏移 160 - 数据段入
        ("tcpi_data_segs_out", ctypes.c_uint32),      # 偏移 164 - 数据段出
        
        # 9. 更多64位字段
        ("tcpi_delivery_rate", ctypes.c_uint64),      # 偏移 168 - 传输速率（bps）
        
        ("tcpi_busy_time", ctypes.c_uint64),          # 偏移 176 - 忙碌时间（微秒）
        ("tcpi_rwnd_limited", ctypes.c_uint64),       # 偏移 184 - 接收窗口限制时间
        ("tcpi_sndbuf_limited", ctypes.c_uint64),     # 偏移 192 - 发送缓冲区限制时间
        
        # 10. 返回32位字段
        ("tcpi_delivered", ctypes.c_uint32),          # 偏移 200 - 已交付段数
        ("tcpi_delivered_ce", ctypes.c_uint32),       # 偏移 204 - 带ECN的已交付段数
        
        # 11. 更多64位字段
        ("tcpi_bytes_sent", ctypes.c_uint64),         # 偏移 208 - 已发送字节数
        ("tcpi_bytes_retrans", ctypes.c_uint64),      # 偏移 216 - 重传字节数
        
        # 12. 最后32位字段
        ("tcpi_dsack_dups", ctypes.c_uint32),         # 偏移 224 - DSACK重复数
        ("tcpi_reord_seen", ctypes.c_uint32),         # 偏移 228 - 重排序事件数
        ("tcpi_rcv_ooopack", ctypes.c_uint32),        # 偏移 232 - 乱序包数
        ("tcpi_snd_wnd", ctypes.c_uint32),            # 偏移 236 - 对端通告窗口（字节）
    ]
from loguru import logger

def get_interface_by_route(target_ip):
    """
    根据目标IP地址，从路由表获取对应的网络接口
    返回 (接口名, 网关) 元组
    """
    try:
        # 执行 ip route get 命令
        cmd = f"ip route get {target_ip}"
        result = os.popen(cmd).read().split(' ')
        # 查找 dev 后面的接口名
        parts = result
        for i, part in enumerate(parts):
            if part == "dev" and i + 1 < len(parts):
                interface = parts[i + 1]
                # 如果有via，则获取网关
                gateway = None
                for j, p in enumerate(parts):
                    if p == "via" and j + 1 < len(parts):
                        gateway = parts[j + 1]
                        break
                return interface, gateway
        
        return None, None
    except Exception as e:
        print(f"获取路由接口失败: {e}")
        return None, None

def probe_throughput(pair, interface):
    old = 0     # 存储上一次发送的数据量
    start_time = time.time()
    while True:
        if redis_conn.get('stop_trans_flag') == b'True':
            break
        else:
            time.sleep(0.5)
            # 获取接口名
            new = 0
            new_eth_sent = 0
            data = psutil.net_io_counters(pernic=True, nowrap=True)
            try:
                new += data['eth1'].bytes_sent
            except KeyError:
                new += data[interface].bytes_sent
            current_bytes_sent = new - old
            tp = current_bytes_sent / 125000   # 计算吞吐，并把单位换算成Mbps
            current_time_s = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
            # print('--------------------------')
            # print(current_time_s)
            # print(f'throughput: {tp}')
            # print('--------------------------')
            if old > 0:
                result = {
                    'time': time.time() - start_time,
                    'TP': tp * 2
                }
                li_name = 'throughput_li_sender_' + str(pair)
                pickled_data = pickle.dumps(result)
                redis_conn.rpush(li_name, pickled_data)
            old = new

def collect_cc_info(pair, start_timestamp, bw, tcp_info_struct, monitor):
    cwnd = tcp_info_struct.tcpi_snd_cwnd
    unacked = tcp_info_struct.tcpi_unacked
    pacing_rate = tcp_info_struct.tcpi_pacing_rate
    max_pacing_rate = tcp_info_struct.tcpi_max_pacing_rate
    rtt = tcp_info_struct.tcpi_rtt / 1000  # 将微秒转换为毫秒
    bytes_sent = tcp_info_struct.tcpi_bytes_sent
    lost = tcp_info_struct.tcpi_lost
    retrans = tcp_info_struct.tcpi_min_rtt / 1000
    total_retrans = tcp_info_struct.tcpi_total_retrans
    rwnd = tcp_info_struct.tcpi_min_rtt / 1000
    print(f'timestamp={time.time() - start_timestamp}, {redis_conn.get("switch_satellite")}, pair: {pair} cwnd: {cwnd} , rtt: {rtt}, unacked: {unacked}, bytes_send: {bytes_sent}, lost: {lost}')
    res_time_s = time.time() - start_timestamp

    result_switch = {
        'time': res_time_s,
    }
    # prop_delay = monitor.get_min_delay() if monitor and monitor.get_min_delay() else 0
    prop_delay = 0

    result_bytes_sent = {
        'time': res_time_s,
        'bytes_sent': bytes_sent,
        'bandwidth': int(bw)
    }

    result_lost = {
        'time': res_time_s,
        'lost': lost
    }
    result_retrans = {
        'time': res_time_s,
        'retrans': retrans
    }
    result_total_retrans = {
        'time': res_time_s,
        'total_retrans': total_retrans
    }
    result_cwnd = {
        'time': res_time_s,
        'cwnd': cwnd
    }
    result_rtt = {
        'time': res_time_s,
        'rtt': rtt,
        'prop_delay': prop_delay
    }
    result_unacked = {
        'time': res_time_s,
        'unacked': unacked
    }
    result_pr = {
        'time': res_time_s,
        'pr': pacing_rate
    }
    result_mpr = {
        'time': res_time_s,
        'mpr': max_pacing_rate
    }
    pickled_data_cwnd = pickle.dumps(result_cwnd)
    pickled_data_rtt = pickle.dumps(result_rtt)
    pickled_data_unacked = pickle.dumps(result_unacked)
    pickled_data_pr = pickle.dumps(result_pr)
    pickled_date_mpr = pickle.dumps(result_mpr)
    li_name_cwnd = 'cwnd_li_' + str(pair)
    li_name_rtt = 'rtt_li_' + str(pair)
    li_name_unacked = 'unacked_li_' + str(pair)
    li_name_pr = 'pr_li_' + str(pair)
    li_name_mpr = 'mpr_li_' + str(pair)
    li_name_bytes_sent = 'bytes_sent_li_' + str(pair)
    li_name_lost = 'lost_li_' + str(pair)
    li_name_retrans = 'retrans_li_' + str(pair)
    li_name_total_retrans = 'total_retrans_li_' + str(pair)
    li_name_switch = 'switch_li_' + str(pair)
    redis_conn.rpush(li_name_cwnd, pickled_data_cwnd)
    redis_conn.rpush(li_name_rtt, pickled_data_rtt)
    redis_conn.rpush(li_name_unacked, pickled_data_unacked)
    redis_conn.rpush(li_name_pr, pickled_data_pr)
    redis_conn.rpush(li_name_mpr, pickled_date_mpr)
    redis_conn.rpush(li_name_bytes_sent, pickle.dumps(result_bytes_sent))
    redis_conn.rpush(li_name_lost, pickle.dumps(result_lost))
    redis_conn.rpush(li_name_retrans, pickle.dumps(result_retrans))
    redis_conn.rpush(li_name_total_retrans, pickle.dumps(result_total_retrans))
    if redis_conn.get('switch_satellite') == b'True':
        redis_conn.rpush(li_name_switch, pickle.dumps(result_switch))
    redis_conn.set('switch_satellite', 'False')

base_interval = 0.1

def probe_rl_cwnd_and_rtt(sk, rlcc_id, sage_cc, client, pair, HOST):
    
    tcp_info_struct = tcp_info()
    tcp_info_size = ctypes.sizeof(tcp_info_struct)
    sage_cc.init_timestamps()
    start_timestamp = time.time()
    
    # 创建传播延迟监测器
    # monitor = DelayReceiver(8888)
    # monitor.start()
    monitor = None
    waitting_time = time.time()
    while True:
        if redis_conn.get('stop_trans_flag') == b'True':
            break
        else:
            message, tcp_info_struct = sage_cc.update_statistics(sk, tcp_info_struct, tcp_info_size)
            next_cwnd = tcp_info_struct.tcpi_snd_cwnd
            if message:
                action = sage_cc.exec_action(message)

                message = None
                next_cwnd = math.ceil(next_cwnd * action)
            else:
                continue
            if time.time() - waitting_time > base_interval:
                bw = int(redis_conn.get('bw_current_max').decode())
                collect_cc_info(pair, start_timestamp, bw, tcp_info_struct, monitor)
                rtt = tcp_info_struct.tcpi_rtt / 1000000  # 将微秒转换为秒
                bdp = int(rtt * bw / 1500 / 8 * 1000000)  # 计算BDP，单位为段数
                waitting_time = time.time()
                print(f"timestamp = {waitting_time - start_timestamp}, action = {action}, next_cwnd = {next_cwnd}, cwnd = {tcp_info_struct.tcpi_snd_cwnd}, bdp = {bdp}")
            client.send_action(rlcc_id, min(max(next_cwnd, MIN_CWND), MAX_CWND))

    # monitor.stop()

def probe_cwnd_and_rtt(sk, pair, HOST):
    tcp_info_struct = tcp_info()
    tcp_info_size = ctypes.sizeof(tcp_info_struct)
    algo = pair.split('_')[0]
    sage_cc = TCPDataProcessor(None, None, 0, int(num_flow))
    sage_cc.init_timestamps()
    trace_name = redis_conn.get('trace_name').decode()
    logger.info(f"probe_cwnd_and_rtt start: {algo}_{trace_name}_{num_flow}")
    # 暂时注释掉训练数据的获取
    # index = 0
    # while True:
    #     sage_filename = f"{current_path}/dataset/sage_{algo}_{trace_name}_{num_flow}_{index}.txt"
    #     if not os.path.exists(sage_filename):
    #         break
    #     index += 1
    # index = 0
    # while True:
    #     filename = f"{current_path}/dataset/{algo}_{trace_name}_{num_flow}_{index}.txt"
    #     if not os.path.exists(filename):
    #         break
    #     index += 1
    # f = open(filename, "a")
    # sage_f = open(sage_filename, "a")
    # prev_cwnd = 10
    
    start_timestamp = time.time()
    # 创建传播延迟监测器
    # monitor = DelayReceiver(8888)
    # monitor.start()
    monitor = None
    waitting_time = time.time()
    while True:
        if redis_conn.get('stop_trans_flag') == b'True':
            break
        else:
            message, tcp_info_struct = sage_cc.update_statistics(sk, tcp_info_struct, tcp_info_size)
            bw = int(redis_conn.get('bw_current_max').decode())
            # if message is not None:
            #     if prev_cwnd > 0:
            #         list_message = message.split(' ')
            #         list_message[-1] = str(tcp_info_struct.tcpi_snd_cwnd / prev_cwnd)
            #         message = ' '.join(list_message)
            #     else:
            #         list_message = message.split(' ')
            #         list_message[-1] = '0'
            #         message = ' '.join(list_message)
            #     prev_cwnd = tcp_info_struct.tcpi_snd_cwnd
            #     sage_f.write(message + '\n')
            #     res_time_s = time.time() - start_timestamp
            #     features = [res_time_s, tcp_info_struct.tcpi_ca_state, tcp_info_struct.tcpi_snd_cwnd, tcp_info_struct.tcpi_rtt, tcp_info_struct.tcpi_rttvar, tcp_info_struct.tcpi_min_rtt, 
            #                 tcp_info_struct.tcpi_unacked,tcp_info_struct.tcpi_snd_mss, tcp_info_struct.tcpi_bytes_acked, tcp_info_struct.tcpi_bytes_received,
            #                 tcp_info_struct.tcpi_lost, tcp_info_struct.tcpi_retrans, tcp_info_struct.tcpi_bytes_sent, tcp_info_struct.tcpi_rto, tcp_info_struct.tcpi_ato, 
            #                 tcp_info_struct.tcpi_pacing_rate, tcp_info_struct.tcpi_max_pacing_rate, tcp_info_struct.tcpi_delivery_rate, tcp_info_struct.tcpi_delivered, bw]
            #     features = [str(feature) for feature in features]
            #     f.write(' '.join(features) + '\n')
            if time.time() - waitting_time > base_interval:
                collect_cc_info(pair, start_timestamp, bw, tcp_info_struct, monitor)
                waitting_time = time.time()

    # monitor.stop()
    # sage_f.close()
    f.close()

def sender(HOST, PORT, PAIR, ALGO, ENV):
    # 同步强化学习与非强化学习的启动时间，防止出现强化学习模型载入时间过长的问题
    sync_time = time.time()
    interface, gateway = get_interface_by_route(HOST)
    if interface is None:
        interface = 'eth1'  # 默认接口名
    # 创建套接字
    # ----------------------------------------------------
    sk = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sk.settimeout(120)
    sk.connect((HOST, PORT))
    if time.time() - sync_time < 20:
        time.sleep(20 - time.time() + sync_time)

    # ----------------------------------------------------
    redis_conn.set('switch_satellite', 'False')
    tp_handler = threading.Thread(target=probe_throughput, args=(f"{ALGO}_{PAIR}_{ENV}", interface))
    tp_handler.start()
    # ----------------------------------------------------
    cwnd_and_rtt_handler = threading.Thread(target=probe_cwnd_and_rtt, args=(sk, f"{ALGO}_{PAIR}_{ENV}", HOST))
    cwnd_and_rtt_handler.start()
    # ----------------------------------------------------
    
    msg = b'x' * 4000000  # 每次发送4MB数据
    try:
        while True:
            if redis_conn.get('stop_trans_flag') == b'True':
                break
            else:
                sk.sendall(msg)
    except socket.timeout:
        pass
    try:
        sk.close()
    except:
        pass

def rl_sender(HOST, PORT, PAIR, ALGO, ENV, client):
    sync_time = time.time()

    interface, gateway = get_interface_by_route(HOST)
    if interface is None:
        interface = 'eth1'  # 默认接口名
    print(f"Interface: {interface}, Gateway: {gateway}, HOST: {HOST}, PAIR: {PAIR}")
    # 创建套接字
    # ----------------------------------------------------
    mem_r_key = PORT + PAIR * 100
    mem_w_key = PORT + PAIR * 100 + 1
    sage_cc = TCPDataProcessor(mem_r_key=mem_r_key, mem_w_key=mem_w_key, actor_id=0)
    # if ALGO.upper() == "RLCC":
    #     print("start Sage Mode")
    #     sage_cc.start_rl_agent()
    # else:
    #     print("start RL Mode")
    #     sage_cc.start_rl_agent_with_torch()
    print("start Sage Mode")
    sage_cc.start_rl_agent()

    sk, rlcc_id = client.create_tcp_link(HOST, PORT)
    if time.time() - sync_time < 20:
        time.sleep(20 - time.time() + sync_time)

    print(f'Connected to receiver at {HOST}:{PORT}, rlcc_id={rlcc_id}')

    if rlcc_id != None:
        redis_conn.set('switch_satellite', 'False')
        # ----------------------------------------------------
        msg = b'x' * 4000000  # 每次发送4MB数据
        #开始检测网络接口吞吐
        # ----------------------------------------------------
        tp_handler = threading.Thread(target=probe_throughput, args=(f"{ALGO}_{PAIR}_{ENV}", interface,))
        tp_handler.start()
        # ----------------------------------------------------
        #开始监测cwnd和rtt
        # ----------------------------------------------------
        cwnd_and_rtt_handler = threading.Thread(target=probe_rl_cwnd_and_rtt, args=(sk, rlcc_id, sage_cc, client, f"{ALGO}_{PAIR}_{ENV}", HOST))
        cwnd_and_rtt_handler.start()
        # ----------------------------------------------------

        try:
            while True:
                if redis_conn.get('stop_trans_flag') == b'True':
                    break
                else:
                    sk.sendall(msg)
        except socket.timeout:
            pass
        try:
            sk.close()
        except:
            pass
    else:
        print("Error: can't create rlcc link")

if __name__ == '__main__':
    PORT = int(sys.argv[1])
    ALGO = sys.argv[2]
    ENV = sys.argv[3]
    HOSTS = sys.argv[4: ]
    ALGO = ALGO.lower()
    num_flow = len(HOSTS)
    with open(f'{current_path}/algorithms.json', 'r', encoding='utf-8') as f:
        algos = json.load(f)
    if ALGO in algos['rl_cc']:
        client = controller.RLCCClient()
        client.initialize()
        for PAIR, HOST in enumerate(HOSTS):
            thread = threading.Thread(target=rl_sender, args=(HOST, PORT, PAIR, ALGO, ENV, client))
            thread.start()
    elif ALGO in algos['traditional_cc']:
        for PAIR, HOST in enumerate(HOSTS):
            thread = threading.Thread(target=sender, args=(HOST, PORT, PAIR, ALGO, ENV,))
            thread.start()
    else:
        print(f"Unknown algorithm: {ALGO}, 请在algorithms.json添加该算法")
