import socket
import sys
import time
import pickle
import redis
import numpy as np
import ctypes
import threading
import psutil
import os
import re
import sys
sys.path.append(os.getcwd())
from sage_rl.sage import TCPDataProcessor

# REDIS_HOST = '10.134.180.138'
REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
redis_conn.set('stop_trans_flag', 'FALSE')
class tcp_info:
    def __init__(self):
        self.tcpi_state = 10
        self.tcpi_ca_state = 10
        self.tcpi_retransmits = 10
        self.tcpi_probes = 10
        self.tcpi_backoff = 10
        self.tcpi_options = 10
        self.tcpi_snd_wscale = 10
        self.tcpi_rcv_wscale = 10
        self.tcpi_rto = 10
        self.tcpi_ato = 10
        self.tcpi_snd_mss = 10
        self.tcpi_rcv_mss = 10
        self.tcpi_unacked = 10
        self.tcpi_sacked = 10
        self.tcpi_lost = 10
        self.tcpi_retrans = 10
        self.tcpi_fackets = 10
        self.tcpi_last_data_sent = 10
        self.tcpi_last_ack_sent = 10
        self.tcpi_last_data_recv = 10
        self.tcpi_last_ack_recv = 10
        self.tcpi_pmtu = 10
        self.tcpi_rcv_ssthresh = 10
        self.tcpi_rtt = 10
        self.tcpi_rttvar = 10
        self.tcpi_snd_ssthresh = 10
        self.tcpi_snd_cwnd = 10
        self.tcpi_advmss = 10
        self.tcpi_reordering = 10
        self.tcpi_rcv_rtt = 10
        self.tcpi_rcv_space = 10
        self.tcpi_total_retrans = 10
        self.tcpi_bytes_sent = 10
        self.tcpi_bytes_acked = 10
        self.tcpi_delivered = 10
        self.tcpi_min_rtt = 10
        self.tcpi_delivery_rate = 10
        self.tcpi_pacing_rate = 10
    def update(self):
        self.tcpi_state += 1
        self.tcpi_ca_state += 1
        self.tcpi_retransmits += 1
        self.tcpi_probes += 1
        self.tcpi_backoff += 1
        self.tcpi_options += 1
        self.tcpi_snd_wscale += 1
        self.tcpi_rcv_wscale += 1
        self.tcpi_rto += 1
        self.tcpi_ato += 1
        self.tcpi_snd_mss += 1
        self.tcpi_rcv_mss += 1
        self.tcpi_unacked += 1
        self.tcpi_sacked += 1
        self.tcpi_retrans += 1
        self.tcpi_fackets += 1
        self.tcpi_last_data_sent += 1
        self.tcpi_last_ack_sent += 1
        self.tcpi_last_data_recv += 1
        self.tcpi_last_ack_recv += 1
        self.tcpi_pmtu += 1
        self.tcpi_rcv_ssthresh += 1
        self.tcpi_rtt += 1
        self.tcpi_rttvar += 1
        self.tcpi_snd_ssthresh += 1
        self.tcpi_snd_cwnd += 1
        self.tcpi_advmss += 1
        self.tcpi_reordering += 1
        self.tcpi_rcv_rtt += 1
        self.tcpi_rcv_space += 1
        self.tcpi_total_retrans += 1
        self.tcpi_bytes_sent += 1
        self.tcpi_bytes_acked += 1
        self.tcpi_delivered += 1
        self.tcpi_delivery_rate += 1
        self.tcpi_pacing_rate += 1

def probe_rl_decision():
    tcp_info_struct = tcp_info()
    
    mem_r_key = 0x1234
    mem_w_key = 0x5678
    sage_cc = TCPDataProcessor(mem_r_key=mem_r_key, mem_w_key=mem_w_key, actor_id=0)
    sage_cc.start_rl_agent()
    sage_cc.init_timestamps()
    for i in range(5): 
        time.sleep(0.01)
        if redis_conn.get('stop_trans_flag') == b'True':
            break
        else:
            message = sage_cc.update_statistics(tcp_info_struct)
            # print(message)
            if message:
                action = sage_cc.exec_action(message)
                print(f"action_{i} = {action}")
                message = None
            else:
                print(f"action_{i} error")
            
        # message = sage_cc.update_statistics(tcp_info_struct)

        tcp_info_struct.update()
        # time.sleep(0.01)


if __name__ == '__main__':
    probe_rl_decision()




