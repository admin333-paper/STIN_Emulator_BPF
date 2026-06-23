import requests
import redis
import os
import sys
import time
import pickle
import matplotlib.pyplot as plt
from datetime import datetime
import argparse

current_path = os.path.dirname(os.path.abspath(__file__))
parent_path = os.path.dirname(current_path)
sys.path.append(parent_path)
from draw_figure.draw import *

REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)

colors = ["#ea4a1d", "#a92119", "#056cb0", "#5fbf49", "#63278c", "#f9b542", "#75767c"]
idx = 0
hatches = ['', '/', '+', 'x', '|']

# Base trace configuration
base_trace = {
    "sender": "",
    "receiver": [0],
    "network_type": "starlink",
    "streaming_type": "longlive",
    "link_failure_rate": 0,
    "algo": "cubic",
    "ground": 1,
    "flows": 2,
    "replay": "True",
    "port": 9999,
    "env": "",
    "trace_path": "",
    "trace": {
        "bandwidth": [50],
        "delay": [[1, 0]],
        "loss": [0],
        "queue": [],
        "duration": [60]
    }
}

# Experiment configurations
experiments = {
    "delay_jitter": {
        "trace": {
            "bandwidth": [60, 64, 60],
            "delay": [[1, 10]],
            "loss": [0],
            "queue": [],
            "duration": [60]
        }
    },
    "stable_link": {
        "trace": {
            "bandwidth": [60, 64, 60],
            "delay": [[1, 0]],
            "loss": [0],
            "queue": [],
            "duration": [60]
        }
    },
    "random_loss": {
        "trace": {
            "bandwidth": [60, 64, 60],
            "delay": [[1, 0]],
            "loss": [0.005],
            "queue": [],
            "duration": [60]
        }
    },
    "high_delay": {
        "trace": {
            "bandwidth": [60, 64, 60],
            "delay": [[200, 0]],
            "loss": [0],
            "queue": [],
            "duration": [60]
        }
    },
    "max_bw_fluctuation": {
        "trace": {
            "bandwidth": [96, 24, 24],
            "delay": [[1, 0]],
            "loss": [0],
            "queue": [],
            "duration": [60]
        }
    },
    # "satellite_handover": {
    #     "trace": {
    #         "bandwidth": [60, 64, 60],
    #         "delay": [[1, 0]],
    #         "loss": [],
    #         "queue": [],
    #         "duration": [60]
    #     }
    # },
    # "dynamic_routing": {
    #     "trace": {
    #         "bandwidth": [60, 64, 60],
    #         "delay": [[1, 0]],
    #         "loss": [0],
    #         "queue": [],
    #         "duration": [60]
    #     }
    # }
}

def run_experiment(experiment_name):
    if experiment_name not in experiments:
        print(f"Experiment {experiment_name} not found.")
        return

    config = experiments[experiment_name]
    trace = base_trace.copy()
    trace.update(config)
    trace['trace']['duration'] = [20, 100, 120]
    trace['trace']['queue'] = [2e6] 

    all_keys = []
    algos = ['cubic', 'reno', 'vegas', 'bbr', 'bbr2', 'bbr_new', 'leocc', 'rlcc']
    for algo in algos:
        trace['algo'] = algo
        url = "http://localhost:5001/api/start_probe_performance"
        response = requests.post(url, json=trace)
        if response.status_code == 200:
            data = response.json()
            keys = data['keys']
            all_keys.append(keys)
        else:
            print(f"Failed to start probe for {algo}: {response.status_code}")

    # Assuming draw_figure function exists
    plot_mult_boxplot(all_keys, algos, redis_conn, experiment_name)

if __name__ == "__main__":
    # parser = argparse.ArgumentParser(description="Run integrated experiments")
    # parser.add_argument("experiment", choices=experiments.keys(), help="Experiment to run")
    # args = parser.parse_args()
    # run_experiment(args.experiment)
    for experiment in experiments.keys():
        run_experiment(experiment)