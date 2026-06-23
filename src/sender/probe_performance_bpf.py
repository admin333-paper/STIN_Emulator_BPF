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
from sage_rl.sage import TCPDataProcessor
import math
import json
from loguru import logger
from bpf.controller import CwndManager
from bpf.tcp_struct import tcp_info
MAX_CWND = 20000
MIN_CWND = 4
# REDIS_HOST = '10.134.180.138'
REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
redis_conn.set('stop_trans_flag', 'FALSE')
manager = CwndManager()
num_flow = 1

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

def collect_cc_info(pair, start_timestamp, bw, tcp_info_struct):
    cwnd = tcp_info_struct.tcpi_snd_cwnd
    unacked = tcp_info_struct.tcpi_unacked
    pacing_rate = tcp_info_struct.tcpi_pacing_rate
    max_pacing_rate = tcp_info_struct.tcpi_max_pacing_rate
    rtt = tcp_info_struct.tcpi_rtt / 1000  # 将微秒转换为毫秒
    bytes_sent = tcp_info_struct.tcpi_bytes_sent
    lost = tcp_info_struct.tcpi_lost
    # retrans = tcp_info_struct.tcpi_retrans
    retrans = tcp_info_struct.tcpi_min_rtt / 1000
    total_retrans = tcp_info_struct.tcpi_total_retrans
    rwnd = tcp_info_struct.tcpi_snd_wnd
    print(f'timestamp={time.time() - start_timestamp}, {redis_conn.get("switch_satellite")}, pair: {pair} cwnd: {cwnd} , rtt: {rtt}, unacked: {unacked}, bytes_send: {bytes_sent}, lost: {lost}')
    res_time_s = time.time() - start_timestamp

    result_switch = {
        'time': res_time_s,
    }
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

def probe_cwnd_and_rtt(sk, pair, HOST, sage_cc, is_rl):
    """统一监测cwnd和rtt，支持RL（通过BPF调整cwnd）和非RL（仅监控）模式。

    Args:
        sk: 已连接的TCP socket
        pair: 标识字符串，格式 "{ALGO}_{PAIR}_{ENV}"
        HOST: 目标主机IP
        sage_cc: RL模式下传入的TCPDataProcessor实例；非RL模式为None，函数内部自行创建
    """
    tcp_info_struct = tcp_info()
    tcp_info_size = ctypes.sizeof(tcp_info_struct)

    sage_cc.init_timestamps()
    start_timestamp = time.time()
    waiting_time = time.time()
    while True:
        if redis_conn.get('stop_trans_flag') == b'True':
            break
        
        message, tcp_info_struct = sage_cc.update_statistics(sk, tcp_info_struct, tcp_info_size)

        if is_rl:
            next_cwnd = tcp_info_struct.tcpi_snd_cwnd
            if message:
                action = sage_cc.exec_action(message)
                next_cwnd = math.ceil(next_cwnd * action)
            else:
                continue
            # print(action, next_cwnd)
            manager.set_cwnd(sk, min(max(next_cwnd, MIN_CWND), MAX_CWND))

        if time.time() - waiting_time > base_interval:
            bw = int(redis_conn.get('bw_current_max').decode())
            collect_cc_info(pair, start_timestamp, bw, tcp_info_struct)
            waiting_time = time.time()

def sender(HOST, PORT, PAIR, ALGO, ENV, is_rl=False):
    """统一的发送器，支持RL（通过BPF动态调整cwnd）和非RL（传统拥塞控制）模式。

    RL模式下会先初始化TCPDataProcessor并启动RL Agent（Sage或Torch），再创建连接。
    通过20秒同步等待确保RL模型载入与连接建立的时间对齐。
    """
    # 同步强化学习与非强化学习的启动时间，防止强化学习模型载入时间过长
    sync_time = time.time()

    interface, gateway = get_interface_by_route(HOST)
    if interface is None:
        interface = 'eth1'  # 默认接口名
    print(f"Interface: {interface}, Gateway: {gateway}, HOST: {HOST}, PAIR: {PAIR}")

    # --- RL模式：初始化RL Agent（在创建连接之前，利用同步等待时间） ---
    sage_cc = None
    if is_rl:
        mem_r_key = PORT + PAIR * 100
        mem_w_key = PORT + PAIR * 100 + 1
        sage_cc = TCPDataProcessor(mem_r_key=mem_r_key, mem_w_key=mem_w_key, actor_id=0)
        if ALGO.upper() == "RLCC" or ALGO.upper() == "NOOP":
            print("start Sage Mode")
            sage_cc.start_rl_agent(python_path="python3")
        else:
            print("start RL Mode")
            sage_cc.start_rl_agent_with_torch(python_path="python3")
    else:
        sage_cc = TCPDataProcessor(None, None, 0, int(num_flow))

    # trace_name = redis_conn.get('trace_name').decode()
    # logger.info(f"probe_cwnd_and_rtt start: {algo}_{trace_name}_{num_flow}")

    # --- 创建TCP连接 ---
    sk = manager.create_connection(HOST, PORT, ALGO)
    if time.time() - sync_time < 20:
        time.sleep(20 - time.time() + sync_time)

    redis_conn.set('switch_satellite', 'False')

    # --- 启动吞吐量监测线程 ---
    tp_handler = threading.Thread(target=probe_throughput, args=(f"{ALGO}_{PAIR}_{ENV}", interface))
    tp_handler.start()

    # --- 启动cwnd/rtt监测（和RL调整）线程 ---
    cwnd_and_rtt_handler = threading.Thread(
        target=probe_cwnd_and_rtt,
        args=(sk, f"{ALGO}_{PAIR}_{ENV}", HOST, sage_cc, is_rl)
    )
    cwnd_and_rtt_handler.start()

    # --- 发送循环：每次发送4MB数据 ---
    msg = b'x' * 4000000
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

if __name__ == '__main__':
    PORT = int(sys.argv[1])
    ALGO = sys.argv[2]
    ENV = sys.argv[3]
    HOSTS = sys.argv[4:]
    ALGO = ALGO.lower()
    num_flow = len(HOSTS)
    with open(f'{current_path}/algorithms.json', 'r', encoding='utf-8') as f:
        algos = json.load(f)
    if ALGO in algos['rl_cc']:
        for PAIR, HOST in enumerate(HOSTS):
            thread = threading.Thread(target=sender, args=(HOST, PORT, PAIR, ALGO, ENV, True))
            thread.start()
    elif ALGO in algos['traditional_cc']:
        for PAIR, HOST in enumerate(HOSTS):
            thread = threading.Thread(target=sender, args=(HOST, PORT, PAIR, ALGO, ENV, False))
            thread.start()
    else:
        print(f"Unknown algorithm: {ALGO}, 请在algorithms.json添加该算法")
