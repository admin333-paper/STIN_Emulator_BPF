import requests
import redis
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
        "bandwidth":[],
        "delay": [[1, 0]],
        "loss": [],
        "queue": [],
        "duration": [12, 10, 10, 10]
    }
}

import time
import random
cnt = 0
if __name__ == "__main__":
    random.seed(42)  
    redis_conn.set('draw_figure', 'False')
    for bw1 in [12, 24, 48, 96, 192]:
        for bw2 in [12, 24, 48, 96, 192]:
            for queue in [50, 100, 500]:
                for algo in ["cubic", "vegas", "bbr", "cdg", "hybla", "reno", "highspeed", "illinois", "westwood", "yeah", "htcp", "bic", "veno"]:
                    bw3 = min(max(random.randint(6, 192), bw2 / 4), bw2 * 4)
                    bw4 = min(max(random.randint(6, 192), int(bw3 / 4)), bw3 * 4)
                    redis_conn.set('trace_name', f'{bw1}_{bw2}_{bw3}_{bw4}_{queue}')
                    trace["trace"]["bandwidth"] = [bw1, bw2, bw3, bw4]
                    trace["trace"]["queue"] = [queue]
                    trace['algo'] = algo
                    url = "http://localhost:5001/api/start_probe_performance"
                    response = requests.post(url, json=trace)
                    time.sleep(1)
                    cnt += 1
                    print(f"Sent trace {cnt} with algo {algo}")
    redis_conn.set('draw_figure', 'True')
                
            