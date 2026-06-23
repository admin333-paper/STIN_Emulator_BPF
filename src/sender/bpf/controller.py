#!/usr/bin/env python3
import ctypes
import struct
import socket
import os
import sys
import subprocess
import re
current_path = os.path.dirname(os.path.abspath(__file__))
sys.path.append(current_path)
from tcp_struct import tcp_info  # 假设该模块定义了 tcp_info 结构体

# -------------------- FlowKey 结构体定义 --------------------
class FlowKey(ctypes.Structure):
    _fields_ = [
        ("saddr", ctypes.c_uint32),
        ("daddr", ctypes.c_uint32),
        ("sport", ctypes.c_uint16),
        ("dport", ctypes.c_uint16),
    ]

# -------------------- 主要功能类 --------------------
class CwndManager:
    # TCP 拥塞控制算法选项常量
    TCP_CONGESTION = 13

    def __init__(self, map_name="cwnd_map"):
        """
        初始化：加载 libbpf.so，通过 bpftool 查找指定 map 并获取其 fd。
        :param map_name: 要在 bpftool map list 中匹配的 map 名称
        """
        # 1. 加载 libbpf 动态库
        self.libbpf = ctypes.CDLL("libbpf.so")
        # 设置函数原型
        self.libbpf.bpf_map_get_fd_by_id.argtypes = [ctypes.c_uint]
        self.libbpf.bpf_map_get_fd_by_id.restype = ctypes.c_int

        self.libbpf.bpf_map_update_elem.argtypes = [
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_ulonglong,
        ]
        self.libbpf.bpf_map_update_elem.restype = ctypes.c_int

        # 2. 查找并获取 map fd
        map_id = self._get_map_id_by_name(map_name)
        self.map_fd = self._get_map_fd_by_id(map_id)
        self.all_sks = []
        print(f"Map '{map_name}' (ID: {map_id}) opened with fd: {self.map_fd}")

    def _get_map_id_by_name(self, name):
        """运行 sudo bpftool map list，解析输出找到指定名称的 map ID。"""
        try:
            result = subprocess.run(
                ["sudo", "bpftool", "map", "list"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True
            )
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"bpftool command failed: {e.stderr}")

        # 示例输出行: "82: hash  name cwnd_map  flags 0x0 ..."
        for line in result.stdout.split("\n"):
            if name in line:
                match = re.match(r"^(\d+):", line.strip())
                if match:
                    return int(match.group(1))
        raise RuntimeError(f"Map with name '{name}' not found in bpftool output")

    def _get_map_fd_by_id(self, map_id):
        """通过 map ID 获取文件描述符。"""
        fd = self.libbpf.bpf_map_get_fd_by_id(map_id)
        if fd < 0:
            raise RuntimeError(f"Failed to get fd for map id={map_id}")
        return fd

    def build_flow_key(self, sk):
        """
        根据已连接的 socket 构造 FlowKey。
        返回 FlowKey 结构体实例。
        """
        local_ip, local_port = sk.getsockname()
        remote_ip, remote_port = sk.getpeername()

        key = FlowKey()
        key.saddr = struct.unpack("I", socket.inet_aton(local_ip))[0]
        key.daddr = struct.unpack("I", socket.inet_aton(remote_ip))[0]
        key.sport = local_port
        key.dport = socket.htons(remote_port)
        return key

    def set_cwnd(self, sk, cwnd):
        """
        设置给定 socket 对应的拥塞窗口（cwnd）。
        :param sk: 已连接的 TCP socket
        :param cwnd: 拥塞窗口大小（以 MSS 为单位）
        """
        flow_key = self.build_flow_key(sk)
        value = ctypes.c_uint32(cwnd)
        ret = self.libbpf.bpf_map_update_elem(
            self.map_fd,
            ctypes.byref(flow_key),
            ctypes.byref(value),
            0,
        )
        if ret < 0:
            err = -ret
            raise OSError(err, os.strerror(err))

    def create_connection(self, ip, port, cc_algo="noop", timeout=120):
        """
        创建 TCP 连接，并设置指定的拥塞控制算法。
        :param ip: 服务器 IP
        :param port: 服务器端口
        :param cc_algo: 拥塞控制算法名称
        :param timeout: 连接超时（秒）
        :return: 已连接的 socket 对象
        """
        sk = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sk.setsockopt(socket.IPPROTO_TCP, self.TCP_CONGESTION, cc_algo.encode())
        sk.settimeout(timeout)
        sk.connect((ip, port))
        self.all_sks.append(sk)
        return sk

    def close(self):
        """关闭 map 文件描述符（可选）。"""
        if hasattr(self, "map_fd") and self.map_fd >= 0:
            os.close(self.map_fd)
            self.map_fd = -1
        for sk in self.all_sks:
            try:
                sk.close()
            except Exception:
                pass   # 已经关闭，忽略异常
                
    def __exit__(self):
        self.close()

# -------------------- 使用示例 --------------------
if __name__ == "__main__":
    import time

    try:
        # 初始化管理器，自动查找 cwnd_map
        manager = CwndManager(map_name="cwnd_map")

        # 创建连接并获取 socket
        sk = manager.create_connection("173.18.12.3", 9999, cc_algo="mycc")
        print("Connected.")

        # 设置拥塞窗口为 100
        manager.set_cwnd(sk, 100)

        # 发送测试数据
        for _ in range(5):
            sk.sendall(b"hello from mycc client")
        time.sleep(5)

        # 读取并打印实际 cwnd（需要 tcp_info 结构体）
        tcp_info_struct = tcp_info()
        tcp_info_size = ctypes.sizeof(tcp_info_struct)
        tcp_info_raw = sk.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, tcp_info_size)
        ctypes.memmove(ctypes.byref(tcp_info_struct), tcp_info_raw, tcp_info_size)
        print(f"Current cwnd: {tcp_info_struct.tcpi_snd_cwnd}")

    except Exception as e:
        print(f"Error: {e}")
    finally:
        if 'sk' in locals():
            sk.close()
        if 'manager' in locals():
            manager.close()