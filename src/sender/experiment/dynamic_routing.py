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
trace = {
    "sender": "",
    "receiver": [0],
    "network_type": "starlink",
    "streaming_type": "longlive",
    "algo": "cubic",
    "ground": 1,
    "flows": 2,
    "replay": "True",
    "port": 9999,
    "env": "",
    "trace_path": "",
    "trace": {
        "bandwidth": [60, 64, 60],
        "delay": [[1, 0]],
        "loss": [0],
        "queue": [2e6],
        "duration": [200, 200, 200]
    }
}

import time
import pickle
import redis
import matplotlib.pyplot as plt
from datetime import datetime
colors = ["#ea4a1d", "#a92119", "#056cb0", "#5fbf49", "#63278c", "#f9b542", "#75767c"]  
idx = 0
hatches = ['', '/', '+', 'x', '|']
if __name__ == "__main__":
    # redis_conn.set('draw_figure', 'False')
    all_keys = []
    algos = ['bbr2', 'bbr', 'cubic', 'leocc', 'reno', 'vegas', 'rlcc']
    for algo in algos:
        trace["trace"]["bandwidth"] = [60, 64, 60]
        trace["trace"]["queue"] = [2e6]
        trace['algo'] = algo
        url = "http://localhost:5001/api/start_probe_performance"
        response = requests.post(url, json=trace)
        time.sleep(1)
        data = response.json()
        keys = data['keys']
        all_keys.append(keys)
        
        print(f"Sent trace with algo {algo}")
    # redis_conn.set('draw_figure', 'True')
    print(all_keys)
    plot_mult_boxplot(all_keys, algos, redis_conn, 'dynamic_routing')
