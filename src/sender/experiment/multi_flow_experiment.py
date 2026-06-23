import requests
import redis
import os
import sys
current_path = os.path.dirname(os.path.abspath(__file__))
parent_path = os.path.dirname(current_path)
sys.path.append(parent_path)
from draw_figure.draw import *
REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
base_trace = {
    "sender": "",
    "receiver": [0],
    "network_type": "starlink",
    "streaming_type": "longlive",
    "algo": "cubic",
    "ground": 0,
    "flows": 2,
    "replay": "True",
    "port": 9999,
    "env": "",
    "trace_path": "",
    "link_failure": "False",
    "link_failure_node": "",
    "trace": {
        "bandwidth":[100],
        "delay": [[1, 0]],
        "loss": [],
        "queue": [2e6],
        "duration": [60]
    }
}

import time
import pickle
import redis
import matplotlib.pyplot as plt
from datetime import datetime
import numpy as np   # 用于插值
colors = ["#ea4a1d", "#a92119", "#056cb0", "#5fbf49", "#63278c", "#f9b542", "#75767c"]
idx = 0
hatches = ['', '/', '+', 'x', '|']

def get_base_rtt_map(freeze_records):
    """
    从 freeze 算法的 RTT 记录构建基准时间->RTT 的插值函数。
    freeze_records: list of dict, 每个元素 {'time': float, 'rtt': float}
    返回一个函数，输入时间返回对应的基准 RTT。
    """
    if not freeze_records:
        return lambda t: 0.0  # 无数据时返回0，避免除零，实际可处理为1
    times = np.array([rec['time'] for rec in freeze_records])
    rtts = np.array([rec['rtt'] for rec in freeze_records])
    # 按时间排序
    sort_idx = np.argsort(times)
    times = times[sort_idx]
    rtts = rtts[sort_idx]
    # 线性插值，超出范围使用边缘值
    def interpolate(t):
        return np.interp(t, times, rtts, left=rtts[0], right=rtts[-1])
    return interpolate

if __name__ == "__main__":
    city = ['Beijing', 'Shanghai', 'New York', 'Moscow', 'London', 'Paris', 'Tokyo']
    all_experiments_results = {}
    slp = 60
    # 定义算法和目的地城市列表
    # algos = ['cubic', 'reno', 'vegas', 'bbr', 'bbr2', 'bbr_new', 'leocc', 'rlcc', 'freeze']
    algos = ['leocc']
    dst_cities = [4, 1]
    for round in range(2):
        for city_idx in dst_cities:
            all_experiments_results[city[city_idx]] = {}

        for dst in dst_cities:
            trace_flow_groups = []
            trace_names = []
            for env in range(3, 4):
                start_time = 2674 + 35
                trace = base_trace.copy()
                trace["trace"]["loss"] = []
                if env == 1:
                    trace["trace"]["loss"] = [0.005]
                elif env == 2:
                    trace["link_failure"] = "True"
                elif env == 3:
                    start_time = 2674
                src_city = city[0]
                dst_city = city[dst]
                trace_name = f"{src_city}--{dst_city}"
                trace['receiver'] = [dst]
                trace_flow_group = []

                # 用于暂存当前 env 所有算法的原始记录
                env_raw_data = {}   # algo -> {'rtt_records': [...], 'thrs': [...]}

                for algo in algos:
                    # 多次实验，收集原始记录
                    all_rtt_records = []   # 存放该 algo 所有次实验的原始 RTT 记录（列表的列表）
                    all_thrs = []          # 存放吞吐量数值

                    for i in range(1):     # 原代码 i>0 才执行，这里改为全部执行（也可按需保留条件，但删除 exit(0)）
                        if algo == 'freeze' and i > 0:
                            break                    #freeze只测试依次即可
                        redis_conn.set('init_current_time', start_time - slp)
                        redis_conn.set('reset_current_time', b'True')
                        time.sleep(20)
                        current_time = int(redis_conn.get('current_time_j'))
                        print(f"current_time_j={current_time}, reset_current_time={redis_conn.get('reset_current_time')}")
                        while current_time < start_time - 30:
                            time.sleep(0.1)
                            current_time = int(redis_conn.get('current_time_j'))
                        print(f"current_time_j={current_time}, reset_current_time={redis_conn.get('reset_current_time')}")

                        trace["trace"]["bandwidth"] = [100]
                        trace["trace"]["queue"] = [1e6]
                        trace['algo'] = algo
                        url = "http://localhost:5001/api/start_probe_performance"
                        response = requests.post(url, json=trace)
                        time.sleep(5)

                        data = response.json()
                        keys = data['keys']

                        # 收集本次实验的原始 RTT 记录（保留时间和值）
                        for key in keys:
                            rtts_list = redis_conn.lrange(f"rtt_li_{key}", 0, -1)
                            thrs_list = redis_conn.lrange(f"throughput_li_sender_{key}", 0, -1)
                            # 处理吞吐量（只取值）
                            for thr in thrs_list:
                                thr = pickle.loads(thr)
                                if thr['time'] > 1:
                                    all_thrs.append(thr['TP'])
                            # 处理 RTT：保存完整的 {time, rtt} 记录
                            for rtt in rtts_list:
                                rtt = pickle.loads(rtt)
                                if rtt['time'] > 1:
                                    all_rtt_records.append({'time': rtt['time'], 'rtt': rtt['rtt']})

                        trace_flow_group.append(keys)
                        print(f"Sent trace with algo {algo}")
                    exit(0)
                    # 将当前 algo 的原始数据暂存
                    env_raw_data[algo] = {
                        'rtt_records': all_rtt_records,
                        'thrs': all_thrs
                    }

                # --- 归一化 RTT，使用 freeze 作为基准 ---
                freeze_records = env_raw_data.get('freeze', {}).get('rtt_records', [])
                base_rtt_interp = get_base_rtt_map(freeze_records)

                for algo in algos:
                    if algo == 'freeze':
                        # freeze 自身保留原始 RTT 值或者也可设为全1（膨胀比为1）
                        normalized_rtts = [rec['rtt'] for rec in env_raw_data[algo]['rtt_records']]
                    else:
                        # 其他算法：计算 rtt / base_rtt
                        records = env_raw_data[algo]['rtt_records']
                        normalized_rtts = []
                        for rec in records:
                            base = base_rtt_interp(rec['time'])
                            if base > 0:
                                normalized_rtts.append(max(rec['rtt'] / base, 1))  # 避免负值
                            else:
                                normalized_rtts.append(float('inf'))  # 无有效基准时设为无穷，根据需求调整
                    # 将归一化后的 RTT 和原始吞吐量存入最终结果
                    if algo not in all_experiments_results[city[dst]]:
                        all_experiments_results[city[dst]][algo] = [normalized_rtts, env_raw_data[algo]['thrs']]
                    else:
                        all_experiments_results[city[dst]][algo].append(normalized_rtts)
                        all_experiments_results[city[dst]][algo].append(env_raw_data[algo]['thrs'])

                trace_flow_groups.append(trace_flow_group)
                trace_names.append(trace_name)

            with open("keys.txt", "a+", encoding="utf-8") as f:
                f.write(f"round_{round}_st_{start_time}_{trace_name}" + str(trace_flow_groups) + "\n")

        with open("all_experiments_results.txt", "a+", encoding="utf-8") as f:
            f.write(str(all_experiments_results) + "\n")

        # 调用绘图函数（参数未变，但 RTT 数据已变为膨胀比）
        plot_mult_boxplot_results(all_experiments_results, f"st_{start_time}",
                                algos[:-1],
                                row_order=[city[dst] for dst in dst_cities])