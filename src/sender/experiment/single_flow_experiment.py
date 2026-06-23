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
    "sender": "0",
    "receiver": [2],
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
letters = [f"({chr(ord('a') + i)})" for i in range(26)]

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

def collect_redis_experiment_data(num_line=2, repeat=4):
    experiment_groups = {
        # "Shanghai":[['cubic_0_05.29.26-05:39_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-05:41_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-05:42_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-05:43_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-05:45_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-05:46_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-05:47_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-05:49_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-05:50_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-05:51_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-05:53_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-05:54_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-05:55_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-05:57_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-05:58_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-05:59_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:01_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:02_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:03_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:05_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:06_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:07_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:09_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:10_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:12_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:13_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:14_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:16_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-06:17_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-06:18_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-06:20_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-06:21_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-06:22_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0'], ['cubic_0_05.29.26-06:24_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-06:25_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-06:26_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-06:28_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-06:29_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-06:30_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-06:32_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-06:33_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-06:34_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-06:36_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-06:37_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-06:38_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-06:40_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-06:41_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-06:42_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-06:44_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:45_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:46_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:48_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-06:49_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:50_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:52_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:53_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-06:54_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:56_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:57_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-06:58_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-07:00_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:01_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:03_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:04_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:05_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-07:07_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0'], ['cubic_0_05.29.26-07:08_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-07:09_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-07:11_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-07:12_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-07:13_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-07:15_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-07:16_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-07:17_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-07:19_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-07:20_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-07:21_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-07:23_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-07:24_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-07:25_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-07:27_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-07:28_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-07:29_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-07:31_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-07:32_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-07:33_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-07:35_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-07:36_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-07:37_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-07:39_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-07:40_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-07:42_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-07:43_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-07:44_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:46_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:47_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:48_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-07:50_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-07:51_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0'], ['cubic_0_05.29.26-07:52_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-07:54_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-07:55_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-07:57_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-07:58_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:00_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:01_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:03_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:04_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:05_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:07_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:08_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:10_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:11_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:13_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:14_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-08:16_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-08:17_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-08:19_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-08:20_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-08:21_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-08:23_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-08:24_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-08:26_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-08:27_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-08:29_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-08:30_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-08:32_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-08:33_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-08:34_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-08:36_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-08:37_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-08:39_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0']],
        # "London": [['cubic_0_05.29.26-08:40_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-08:41_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-08:43_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-08:44_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:45_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:47_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:48_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-08:49_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:51_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:52_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:54_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-08:55_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:56_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:58_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-08:59_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-09:00_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:02_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:03_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:04_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:06_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:07_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:08_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:10_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:11_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:12_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:14_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:15_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:16_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-09:18_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-09:19_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-09:20_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-09:22_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-09:23_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0'], ['cubic_0_05.29.26-09:24_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-09:26_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-09:27_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-09:28_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-09:30_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-09:31_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-09:32_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-09:34_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-09:35_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-09:36_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-09:38_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-09:39_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-09:40_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-09:42_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-09:43_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-09:44_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:46_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:47_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:49_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-09:50_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:51_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:53_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:54_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-09:55_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:57_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:58_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-09:59_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-10:01_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:02_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:03_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:05_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:06_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-10:07_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0'], ['cubic_0_05.29.26-10:09_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-10:10_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-10:11_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-10:13_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-10:14_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-10:15_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-10:17_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-10:18_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-10:19_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-10:21_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-10:22_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-10:23_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-10:25_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-10:26_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-10:28_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-10:29_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-10:30_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-10:32_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-10:33_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-10:34_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-10:36_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-10:37_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-10:38_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-10:40_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-10:41_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-10:42_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-10:44_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-10:45_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:46_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:48_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:49_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-10:50_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-10:52_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0'], ['cubic_0_05.29.26-10:53_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-10:55_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-10:56_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'cubic_0_05.29.26-10:58_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-10:59_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-11:00_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-11:02_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'reno_0_05.29.26-11:03_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-11:05_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-11:06_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-11:08_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'vegas_0_05.29.26-11:09_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-11:11_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-11:12_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-11:13_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_0_05.29.26-11:15_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-11:16_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-11:18_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-11:19_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr2_0_05.29.26-11:21_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-11:22_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-11:23_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-11:25_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'bbr_new_0_05.29.26-11:26_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-11:28_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-11:29_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-11:31_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'leocc_0_05.29.26-11:32_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-11:34_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-11:35_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-11:36_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'rlcc_0_05.29.26-11:38_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0', 'freeze_0_05.29.26-11:39_6_11_dg0_ds0_bwg100_bwsat100_lg0_ls0']]
    }
    with open('./keys.txt', 'r', encoding='utf-8') as f:
        # 最大容量为n的队列，自动丢弃旧行
        buffer = []
        for line in f:
            if line.strip():
                buffer.append(line.strip())
    for line in buffer[-num_line:]:
        info = "{" + line.split("=")[1].strip() + "}"
        info_dict = eval(info)
        experiment_groups.update(info_dict)
    experiment_result_li_names = []
    algo_names_list = []
    experiment_groups_li_names = []          # 完整的多实验key列表
    experiment_groups_one_li_name = []       # 只保留第一次实验key的列表
    for city, multi_groups in experiment_groups.items():
        multi_groups_li_names = []
        multi_groups_one_li_name = []
        for group in multi_groups:
            group_li_names = []    # 完整的多实验
            group_one_li_names = [] # 只保留第一次实验
            algo_names = []
            for li_name in group:
                if 'bbr_new' in li_name:
                    algo_name = 'bbr_new'
                else:
                    algo_name = li_name.split("_")[0]
                if algo_name not in algo_names:
                    group_li_names.append([])
                    group_one_li_names.append([])   # 对应算法分组，开始为空
                    algo_names.append(algo_name)
                group_li_names[-1].append(li_name)
                # 对于第一次实验的key，只有当前算法分组为空时才添加
                if len(group_one_li_names[-1]) == 0:
                    group_one_li_names[-1].append(li_name)
            multi_groups_li_names.append(group_li_names)
            multi_groups_one_li_name.append(group_one_li_names)
        experiment_groups_li_names.append(multi_groups_li_names)
        experiment_groups_one_li_name.append(multi_groups_one_li_name)
        algo_names_list.append(algo_names)
    
import datetime
import time

if __name__ == "__main__":
    # if True:
    #     collect_redis_experiment_data(num_line=2, repeat=4)
    #     exit(0)

    city = ['Beijing', 'Shanghai', 'New York', 'Moscow', 'London', 'Paris', 'Tokyo']
    # 定义算法和目的地城市列表 'bbr', 
    # 'cubic', 'reno', 'vegas', 'rlcc', 
    algos = ['cubic', 'bbr2', 'bbr_new', 'bbr', 'leocc', 'freeze20',]
    algos = ['freeze20']
    dst_cities = [1]
    base_start_time = 2674
    redis_conn.set('init_current_time', base_start_time - 60)
    redis_conn.set('reset_current_time', b'True')
    time.sleep(60)
    for round in range(6):
        all_experiments_key = []
        all_trace_names = []
        for dst in dst_cities:
            trace_flow_groups = []
            trace_names = []
            for env in range(3, 4):
                start_time = base_start_time + 50
                trace = base_trace.copy()
                trace["trace"]["loss"] = []
                trace["sender"] = "0"
                if env == 1:
                    trace["trace"]["loss"] = [0.005]
                elif env == 2:
                    trace["link_failure"] = "True"
                elif env == 3:
                    start_time = base_start_time
                src_city = city[0]
                dst_city = city[dst]
                trace_name = f"{src_city}→{dst_city}"
                trace['receiver'] = [dst]
                trace_flow_group = []
                for algo in algos:
                    trace_flow_group.append([])
                    for i in range(1):     # 原代码 i>0 才执行，这里改为全部执行（也可按需保留条件，但删除 exit(0)）
                        redis_conn.set('init_current_time', start_time - 45)
                        redis_conn.set('reset_current_time', b'True')
                        time.sleep(8)
                        current_time = int(redis_conn.get('current_time_j'))
                        print(f"current_time_j={current_time}, reset_current_time={redis_conn.get('reset_current_time')}")
                        while current_time < start_time - 35:
                            time.sleep(0.1)
                            current_time = int(redis_conn.get('current_time_j'))
                        print(f"current_time_j={current_time}, reset_current_time={redis_conn.get('reset_current_time')}")
                        
                        algo = 'cubic'

                        trace["trace"]["bandwidth"] = [80]
                        trace["trace"]["queue"] = [2e6]
                        trace['algo'] = algo
                        url = "http://localhost:5001/api/start_probe_performance"
                        response = requests.post(url, json=trace)
                        data = response.json()
                        exit(0)
                        keys = data['keys']
                        trace_flow_group[-1].append(keys[0])
                        
                        # 收集本次实验的原始 RTT 记录（保留时间和值）
                
                trace_flow_groups.append(trace_flow_group)
                trace_names.append([trace_name] * len(trace_flow_groups))
            
            all_experiments_key.append(trace_flow_groups)
            all_trace_names.append(trace_names)

        with open("li_names.txt", "a+", encoding="utf-8") as f:
            f.write(f"recordtime_{datetime.datetime.now()}_start_time_{start_time}='{trace_name}': {all_experiments_key}\n")
        with open("li_names.txt", "a+", encoding="utf-8") as f:
            f.write(f"recordtime_{datetime.datetime.now()}_start_time_{start_time}=trace_names: {all_trace_names}\n")
        with open("li_names.txt", "a+", encoding="utf-8") as f:
            f.write(f"recordtime_{datetime.datetime.now()}_start_time_{start_time}=algo_names: '{[algos] * len(dst_cities)}'\n")

    # collect_redis_experiment_data(num_line=2, repeat=4)