from collections import deque
import sysv_ipc
import numpy as np
import time
import sys
import socket
import mmap
import os
import time
import struct
import subprocess
import threading
import ctypes
import math
from collections import deque
from typing import Optional, List, Tuple
import redis
sys.path.append(os.path.dirname(os.path.realpath(__file__)))
from define import dq_sage

SHORT_WIN = 10
MID_WIN = 200
LONG_WIN = 1000
WIN_SIZE = 500
report_period = 10

REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)

class TCPDataProcessor:
    def __init__(self, mem_r_key = None, mem_w_key = None, actor_id = 0, flows_num = 1, env_bw = 48):
        self.actor_id = actor_id
        self.flows_num = flows_num
        self.env_bw = env_bw
        self.mem_r_key = mem_r_key
        self.mem_w_key = mem_w_key
        # 如果输入了共享内存键，则尝试连接或创建共享内存，否则不使用共享内存
        if mem_r_key and mem_w_key:
            try:
                # 尝试连接已有的共享内存
                self.shmem_r = sysv_ipc.SharedMemory(mem_r_key)
                self.shmem_w = sysv_ipc.SharedMemory(mem_w_key)
            except sysv_ipc.ExistentialError:
                # 如果不存在，则创建
                self.shmem_r = sysv_ipc.SharedMemory(mem_r_key, sysv_ipc.IPC_CREAT, size=1024)
                self.shmem_w = sysv_ipc.SharedMemory(mem_w_key, sysv_ipc.IPC_CREAT, size=1024)
        else:
            self.shmem_r = None
            self.shmem_w = None

        self.pre_cwnd = 10
        # 初始化双端队列（使用deque而不是list）
        self.sent_db = dq_sage(100)    # 发送字节增量
        self.sent_dt = dq_sage(100)    # 发送时间增量
        self.dlv_db = dq_sage(100)     # 送达字节增量
        self.uack_db = dq_sage(100)    # 未确认字节
        self.loss_db = dq_sage(100)    # 丢失字节
        
        # 长期窗口统计（对应C++代码）
        self.rtt_s = dq_sage(SHORT_WIN)      # SHORT_WIN
        self.rtt_m = dq_sage(MID_WIN)     # MID_WIN
        self.rtt_l = dq_sage(LONG_WIN)    # LONG_WIN

        self.thr_s = dq_sage(SHORT_WIN)
        self.thr_m = dq_sage(MID_WIN)
        self.thr_l = dq_sage(LONG_WIN)
        
        self.rtt_rate_s = dq_sage(SHORT_WIN)
        self.rtt_rate_m = dq_sage(MID_WIN)
        self.rtt_rate_l = dq_sage(LONG_WIN)
        
        self.rtt_var_s = dq_sage(SHORT_WIN)
        self.rtt_var_m = dq_sage(MID_WIN)
        self.rtt_var_l = dq_sage(LONG_WIN)
        
        self.inflight_s = dq_sage(SHORT_WIN)
        self.inflight_m = dq_sage(MID_WIN)
        self.inflight_l = dq_sage(LONG_WIN)
        
        self.lost_s = dq_sage(SHORT_WIN)
        self.lost_m = dq_sage(MID_WIN)
        self.lost_l = dq_sage(LONG_WIN)
        
        # 其他窗口
        self.dr_w = dq_sage(200)      # 2秒窗口
        self.rtt_w = dq_sage(200)
        
        self.loss_win = dq_sage(50)
        self.delta_time_win = dq_sage(50)

        self.sending_rates = dq_sage(WIN_SIZE * 10)
        self.delivery_rates = dq_sage(WIN_SIZE * 10)

        # 状态变量
        self.total_bytes_acked_pre = 0
        self.pre_bytes_sent = 0
        self.pre_pkt_dlv = 0
        self.pre_pkt_lost = 0
        self.pre_lost_packets = 0

        self.pre_dr_w_mbps = 0
        self.pre_dr_w_max = 0
        self.pre_action = 1

        self.dt_pre = time.time()
        self.send_begun = time.time()
        # high-resolution microsecond timestamps to match C++ timestamp() semantics
        self.dt_pre_us = int(time.time() * 1e6)
        self.t0_us = int(time.time() * 1e6)
        self.send_begun_us = int(time.time() * 1e6)
        self.start_timestamp_us = int(time.time() * 1e6)

        self.start_timestamp = time.time()

        # self.time_on_trace
        # self.pre_time_delta = time.time()
        
        self.msg_id = 657
        self.pre_id = 99999
        self.OK_SIGNAL = 99999
        self.rl_process = None
    
    def init_timestamps(self):
        """初始化时间戳"""
        self.start_timestamp = time.time()
        self.dt_pre_us = int(self.start_timestamp * 1e6)
        self.t0_us = int(self.start_timestamp * 1e6)
        self.send_begun_us = int(self.start_timestamp * 1e6)
        self.start_timestamp_us = int(self.start_timestamp * 1e6)
        # with open("./data.txt", "w") as f:
        #     f.write("")  # 清空文件内容

    # sage_info_dict is from Linux Kernel
    def update_statistics(self, sk, sage_info_dict, tcp_info_size):
        network_bw = int(redis_conn.get('bw_current_max'))
        if network_bw is not None:
            self.env_bw = network_bw
        now_us = int(time.time() * 1e6)
        if now_us - self.t0_us < report_period * 1000:
            time.sleep(report_period/1000.0 - (now_us - self.t0_us)/1000000.0)
        
        tcp_info_raw = sk.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, tcp_info_size)
        ctypes.memmove(ctypes.byref(sage_info_dict), tcp_info_raw, tcp_info_size)

        """更新统计信息，模拟C++中的处理逻辑"""
        # 计算增量
        bytes_acked_ = sage_info_dict.tcpi_bytes_acked - self.total_bytes_acked_pre
        d_dp = sage_info_dict.tcpi_delivered - self.pre_pkt_dlv
        d_db = d_dp * sage_info_dict.tcpi_snd_mss
        self.pre_pkt_dlv = sage_info_dict.tcpi_delivered
        if bytes_acked_ > 0 or d_db > 0:
            # use microsecond timestamps (match C++ timestamp())
            now_us = int(time.time() * 1e6)
            dt = now_us - self.dt_pre_us
            # dt = 10000
            if dt <= 0:
                dt = 1  # 防止除以零
            self.dt_pre_us = now_us

            s_db = sage_info_dict.tcpi_bytes_sent - self.pre_bytes_sent

            # numbers of lost packets
            l_db = (sage_info_dict.tcpi_lost - self.pre_pkt_lost) * sage_info_dict.tcpi_snd_mss \
                   if sage_info_dict.tcpi_lost > self.pre_pkt_lost else 0
            self.pre_pkt_lost = sage_info_dict.tcpi_lost
            
            # 更新短期窗口
            self.uack_db.add(sage_info_dict.tcpi_unacked * sage_info_dict.tcpi_snd_mss)
            self.sent_db.add(s_db)
            self.dlv_db.add(d_db)
            self.loss_db.add(l_db)
            self.sent_dt.add(dt)
            
            # 计算速率（dt 存储为 microseconds，与 C++ 保持一致）
            dt_sum = self.sent_dt.sum()

            sr_w_mbps = 8 * self.sent_db.sum() / dt_sum if dt_sum > 0 else 0
            dr_w_mbps = 8 * self.dlv_db.sum() / dt_sum if dt_sum > 0 else 0
            l_w_mbps = 8 * self.loss_db.sum() / dt_sum if dt_sum > 0 else 0
            
            # 更新长期窗口
            self.dr_w.add(dr_w_mbps)
            # div 1e5 to match C++ code scaling
            self.rtt_w.add(sage_info_dict.tcpi_rtt / 100000.0)
            dr_w_max = self.dr_w.max()
            if dr_w_max == 0:
                dr_w_max = 1

            # time_delta: seconds since last message batch (match C++ t0 logic)
            time_delta_seconds = (now_us - self.t0_us) / 1e6
            time_delta_seconds = max(time_delta_seconds, 1e-6)

            # time_delta_seconds = 0.01  # for testing only
            # print("dt = ", dt, "dt_sum:", dt_sum, " dr_w_mbps:", dr_w_mbps, "l_w_mbps: ", l_w_mbps, "time_delta_seconds:", time_delta_seconds)
            # acked / sent rates in bytes per second
            acked_rate_bps = bytes_acked_ / time_delta_seconds
            # 计算发送速率
            sending_rate_bps = (sage_info_dict.tcpi_bytes_sent - self.pre_bytes_sent) / time_delta_seconds
            self.total_bytes_acked_pre = sage_info_dict.tcpi_bytes_acked
            self.pre_bytes_sent = sage_info_dict.tcpi_bytes_sent

            # related c programmer to line 725-781
            # dr_w_max is taken from dr_w.max() where dr_w entries were
            # computed as `8 * bytes / dt_sum` with dt_sum in microseconds.
            # Converting that to bytes/sec: (dr_w_max * 1e6 / 8)
            max_delivery_rate_bps = dr_w_max * 1e6 / 8
            # store recent delivery-rate history for later normalization/guards
            if max_delivery_rate_bps > 0:
                self.delivery_rates.add(max_delivery_rate_bps)
            else:
                # still push a zero to keep windows moving
                self.delivery_rates.add(0)
            # expose a safe max value for other computations
            max_delivery_rate_bps_val = max(self.delivery_rates.max(), 1.0)

            # 计算RTT比率
            rtt_rate = 0.0
            if sage_info_dict.tcpi_rtt > 0 and sage_info_dict.tcpi_min_rtt > 0:
                rtt_rate = sage_info_dict.tcpi_min_rtt / float(sage_info_dict.tcpi_rtt)
                time_delta = time_delta_seconds * 1e6 / sage_info_dict.tcpi_min_rtt
            else:
                time_delta = report_period
            # normalize sending_rates with bytes/sec
            self.sending_rates.add(sending_rate_bps)
            max_sending = self.sending_rates.max()
            if max_sending <= 0:
                max_sending = 1
            acked_rate_norm = acked_rate_bps / max_sending

            s_db_tmp = int(self.sent_db.sum())
            ua_db_tmp = int(self.uack_db.avg())
            
            if s_db_tmp > 0:
                cwnd_unacked_rate = ua_db_tmp/s_db_tmp
            else:
                cwnd_unacked_rate = ua_db_tmp
            # print(s_db_tmp, "\t", ua_db_tmp, "\t", cwnd_unacked_rate)

            time_tmp = now_us - self.send_begun_us
            time_tmp = max(time_tmp, 1)
            srate = 8 * sage_info_dict.tcpi_bytes_sent / time_tmp
            drate = 8 * sage_info_dict.tcpi_delivered * sage_info_dict.tcpi_snd_mss / time_tmp
            lrate = 8 * math.fabs((sage_info_dict.tcpi_lost - self.pre_lost_packets)) * sage_info_dict.tcpi_snd_mss / time_tmp
            cwnd_bits = sage_info_dict.tcpi_snd_cwnd * sage_info_dict.tcpi_snd_mss * 8
            if cwnd_bits == 0:
                cwnd_bits += 1
            
            self.pre_lost_packets = sage_info_dict.tcpi_lost
            max_tmp = self.env_bw
            time_on_trace = time.time() - self.start_timestamp
            bw_true_value = dr_w_mbps
            # 计算奖励（移植自 sage.cc）
            if self.flows_num == 1:
                rtt_rate_tmp = 1.0 if rtt_rate >= 0.8 else rtt_rate
                signof_bw = 1
                if dr_w_mbps < 2 * l_w_mbps:
                    signof_bw = -1

                if bw_true_value > self.env_bw :
                    bw_true_value = self.env_bw * 0.9

                reward = signof_bw * (25.0 * (bw_true_value - 2 * l_w_mbps) * (bw_true_value - 2 * l_w_mbps)) / (self.env_bw * self.env_bw) * rtt_rate_tmp
            else:
                max_tmp = float(self.env_bw) * 0.95
                fair_share = max_tmp / float(self.flows_num) if self.flows_num > 0 else 0.0
                if dr_w_mbps > 2.0 * fair_share:
                    x_norm = 2.0
                else:
                    x_norm = (dr_w_mbps / fair_share) if fair_share > 0.0 else 0.0
                param = -8.0 * (x_norm - 1.0) * (x_norm - 1.0)
                reward = 25.0 * math.exp(param)

            # 更新各个统计窗口（对应C++中的add操作）
            BW_NORM_FACTOR = 100
            
            self.rtt_s.add(sage_info_dict.tcpi_rtt / 100000)
            self.rtt_m.add(sage_info_dict.tcpi_rtt / 100000)
            self.rtt_l.add(sage_info_dict.tcpi_rtt / 100000)
            
            self.rtt_rate_s.add(rtt_rate)
            self.rtt_rate_m.add(rtt_rate)
            self.rtt_rate_l.add(rtt_rate)
            
            self.rtt_var_s.add(sage_info_dict.tcpi_rttvar / 1000.0)
            self.rtt_var_m.add(sage_info_dict.tcpi_rttvar / 1000.0)
            self.rtt_var_l.add(sage_info_dict.tcpi_rttvar / 1000.0)
            
            self.thr_s.add(sage_info_dict.tcpi_delivery_rate / 125000.0 / BW_NORM_FACTOR)
            self.thr_m.add(sage_info_dict.tcpi_delivery_rate / 125000.0 / BW_NORM_FACTOR)
            self.thr_l.add(sage_info_dict.tcpi_delivery_rate / 125000.0 / BW_NORM_FACTOR)
            
            self.inflight_s.add(sage_info_dict.tcpi_unacked / 1000.0)
            self.inflight_m.add(sage_info_dict.tcpi_unacked / 1000.0)
            self.inflight_l.add(sage_info_dict.tcpi_unacked / 1000.0)
            
            self.lost_s.add(sage_info_dict.tcpi_lost / 100.0)
            self.lost_m.add(sage_info_dict.tcpi_lost / 100.0)
            self.lost_l.add(sage_info_dict.tcpi_lost / 100.0)
            
            # self.pre_bytes_sent already updated above to current bytes_sent
            

            """格式化状态消息，模拟C++中的格式"""
            
            # 构建extra_features部分
            message_extra = (
                f"{sage_info_dict.tcpi_rtt/100000.0:.7f} "
                f"{sage_info_dict.tcpi_rttvar/1000.0:.7f} "
                f"{sage_info_dict.tcpi_rto/100000.0:.7f} "
                f"{sage_info_dict.tcpi_ato/100000.0:.7f} "
                f"{sage_info_dict.tcpi_pacing_rate/125000.0/BW_NORM_FACTOR:.7f} "
                f"{sage_info_dict.tcpi_delivery_rate/125000.0/BW_NORM_FACTOR:.7f} "
                f"{sage_info_dict.tcpi_snd_ssthresh} "
                f"{sage_info_dict.tcpi_ca_state} "
                
                f"{self.rtt_s.get_avg():.7f} {self.rtt_s.get_min():.7f} {self.rtt_s.get_max():.7f} "
                f"{self.rtt_m.get_avg():.7f} {self.rtt_m.get_min():.7f} {self.rtt_m.get_max():.7f} "
                f"{self.rtt_l.get_avg():.7f} {self.rtt_l.get_min():.7f} {self.rtt_l.get_max():.7f} "
                
                f"{self.thr_s.get_avg():.7f} {self.thr_s.get_min():.7f} {self.thr_s.get_max():.7f} "
                f"{self.thr_m.get_avg():.7f} {self.thr_m.get_min():.7f} {self.thr_m.get_max():.7f} "
                f"{self.thr_l.get_avg():.7f} {self.thr_l.get_min():.7f} {self.thr_l.get_max():.7f} "
                
                f"{self.rtt_rate_s.get_avg():.7f} {self.rtt_rate_s.get_min():.7f} {self.rtt_rate_s.get_max():.7f} "
                f"{self.rtt_rate_m.get_avg():.7f} {self.rtt_rate_m.get_min():.7f} {self.rtt_rate_m.get_max():.7f} "
                f"{self.rtt_rate_l.get_avg():.7f} {self.rtt_rate_l.get_min():.7f} {self.rtt_rate_l.get_max():.7f} "
                
                f"{self.rtt_var_s.get_avg():.7f} {self.rtt_var_s.get_min():.7f} {self.rtt_var_s.get_max():.7f} "
                f"{self.rtt_var_m.get_avg():.7f} {self.rtt_var_m.get_min():.7f} {self.rtt_var_m.get_max():.7f} "
                f"{self.rtt_var_l.get_avg():.7f} {self.rtt_var_l.get_min():.7f} {self.rtt_var_l.get_max():.7f} "
                
                f"{self.inflight_s.get_avg():.7f} {self.inflight_s.get_min():.7f} {self.inflight_s.get_max():.7f} "
                f"{self.inflight_m.get_avg():.7f} {self.inflight_m.get_min():.7f} {self.inflight_m.get_max():.7f} "
                f"{self.inflight_l.get_avg():.7f} {self.inflight_l.get_min():.7f} {self.inflight_l.get_max():.7f} "
                
                f"{self.lost_s.get_avg():.7f} {self.lost_s.get_min():.7f} {self.lost_s.get_max():.7f} "
                f"{self.lost_m.get_avg():.7f} {self.lost_m.get_min():.7f} {self.lost_m.get_max():.7f} "
                f"{self.lost_l.get_avg():.7f} {self.lost_l.get_min():.7f} {self.lost_l.get_max():.7f} "
            )
            
            # 构建完整消息
            # timestamp = time.time()
            net_throughput = dr_w_mbps - l_w_mbps
            # time_delta = 0.01  # 假设10ms间隔
            
            # 按照 sage.cc 的 sprintf 字段顺序严格构建 message（16 个字段）
            msg_ts = float(time.time() - self.start_timestamp)
            pre_dr_ratio = (dr_w_mbps / self.pre_dr_w_mbps) if self.pre_dr_w_mbps > 0 else dr_w_mbps
            drw_ratio_prev = (dr_w_max / self.pre_dr_w_max) if self.pre_dr_w_max > 0 else dr_w_max
            cwnd_rate = round(math.log2(self.pre_action) * 1000) / 1000.0 if self.pre_action > 0 else math.log2(0.0001)
            message = (
                f"{msg_ts:.7f} {float(max_tmp):.7f} {message_extra} "
                f"{dr_w_mbps - l_w_mbps:.7f} {time_delta:.7f} {rtt_rate:.7f} "
                f"{l_w_mbps/BW_NORM_FACTOR:.7f} "
                f"{acked_rate_norm:.7f} "  # acked_rate placeholder to match C++
                f"{pre_dr_ratio:.7f} "
                f"{(dr_w_max*sage_info_dict.tcpi_min_rtt)/(cwnd_bits):.7f} "  # placeholder
                f"{dr_w_mbps / BW_NORM_FACTOR:.7f} "
                f"{cwnd_unacked_rate:.7f} "  # cwnd_unacked_rate placeholder
                f"{drw_ratio_prev:.7f} "
                f"{dr_w_max/BW_NORM_FACTOR:.7f} "
                f"{reward:.7f} "
                f"{cwnd_rate:.7f}"
            )
            # 更新前值，与 C++ 保持一致
            self.pre_dr_w_mbps = dr_w_mbps
            self.pre_dr_w_max = dr_w_max
            # advance t0 for next batch
            self.t0_us = int(time.time() * 1e6)
            # print(self.t0_us - now_us)
            return message, sage_info_dict

        return None, sage_info_dict
    


    # "/usr/bin/python3"
    # /home/u22/vscode/sage_rl/py37/bin/
    def start_rl_agent(self, python_path: str = "/home/u22/vscode/sage_rl/py37/bin/python3",
                       rl_script: str = "",
                       actor_id: int = 0, flows_num: int = 1, env_bw: int = 48):
        """
        启动RL代理进程
        
        参数:
            python_path: Python解释器路径
            rl_script: RL代理脚本路径
            actor_id: 代理ID
            flows_num: 流数量
            env_bw: 环境带宽(Mbps)
        """

        # USER = os.environ.get('SUDO_USER')
        if rl_script == "":
            current_path = os.path.dirname(os.path.abspath(__file__))
            rl_script = os.path.join(current_path, 'rl_module/tcpactor.py')
        # 构建命令
        base_path = "rl_module"
        cmd = f"{python_path} {rl_script} --base_path={base_path} --mode=0 --mem_r={self.mem_w_key} --mem_w={self.mem_r_key} --id={actor_id} --flows={flows_num} --bw={env_bw}"
        
        # 启动进程
        try:
            # 使用subprocess启动，但不等待（后台运行）
            self.rl_process = subprocess.Popen(cmd, shell=True, start_new_session=True)
            print(f"RL agent starts: PID={self.rl_process.pid}")     
            # 等待RL代理准备就绪
            # print("等待RL代理准备就绪...")
            signal_check_counter = 0
            while 1:
                time.sleep(1)
                if signal_check_counter > 100:
                    break
                try:
                    memory_value = self.shmem_r.read()
                except sysv_ipc.ExistentialError:
                    print("No shared memory(read) Now, python ends gracefully :)")
                memory_value = memory_value.decode('utf-8')
                # print(memory_value)
                i = memory_value.find('\0')
                memory_value = memory_value[:i]
                read_action = np.fromstring(memory_value, dtype=float, sep=' ')
                if len(read_action) > 0:
                    if read_action[0] == self.OK_SIGNAL:
                        print(f"(Actor {self.actor_id}) RL Module is Ready. Let's Start ...\n\n")
                        return
                    
                signal_check_counter += 1

        except Exception as e:
            print(f"RL agent fails to start: {e}")
        if signal_check_counter > 100:
            print(f"After 1 minute, no response (OK_Signal) from the Actor {self.actor_id} is received! We are going down down down ...\n")

    def start_rl_agent_with_torch(self, python_path: str = "/home/u22/vscode/sage_rl/py37/bin/python3",
                       rl_script: str = "",
                       actor_id: int = 0, flows_num: int = 1, env_bw: int = 48):

        # USER = os.environ.get('SUDO_USER')
        if rl_script == "":
            current_path = os.path.dirname(os.path.abspath(__file__))
            rl_script = os.path.join(current_path, 'torch_module/tcpactor_torch.py')
        # 构建命令
        # base_path = "torch_module"
        cmd = f"{python_path} {rl_script} --mem_r={self.mem_w_key} --mem_w={self.mem_r_key} --id={actor_id} --flows={flows_num} --bw={env_bw}"
        
        # 启动进程
        try:
            # 使用subprocess启动，但不等待（后台运行）
            self.rl_process = subprocess.Popen(cmd, shell=True, start_new_session=True)
            print(f"RL agent with torch starts: PID={self.rl_process.pid}")     
            # 等待RL代理准备就绪
            # print("等待RL代理准备就绪...")
            signal_check_counter = 0
            while 1:
                time.sleep(1)
                if signal_check_counter > 100:
                    break
                try:
                    memory_value = self.shmem_r.read()
                except sysv_ipc.ExistentialError:
                    print("No shared memory(read) Now, python ends gracefully :)")
                memory_value = memory_value.decode('utf-8')
                # print(memory_value)
                i = memory_value.find('\0')
                memory_value = memory_value[:i]
                read_action = np.fromstring(memory_value, dtype=float, sep=' ')
                if len(read_action) > 0:
                    if read_action[0] == self.OK_SIGNAL:
                        print(f"(Actor {self.actor_id}) RL Module is Ready. Let's Start ...\n\n")
                        return
                    
                signal_check_counter += 1

        except Exception as e:
            print(f"RL agent fails to start: {e}")
        if signal_check_counter > 100:
            print(f"After 1 minute, no response (OK_Signal) from the Actor {self.actor_id} is received! We are going down down down ...\n")

    def exec_action(self, message):
        # st = time.time()
        try:
            msg = str(self.msg_id) + " " + str(message) + '\0'
            self.shmem_w.write(msg)
            self.msg_id += 1
        except sysv_ipc.ExistentialError:
            print("No shared memory(write) Now, python ends gracefully :)") 
        # self.t0_us = int(time.time() * 1e6)
        # print("write time:", time.time() - st)
        error_cnt = 0
        action = -1
        while 1:
            if error_cnt > 2000:
                break
            try:
                memory_value = self.shmem_r.read()
            except sysv_ipc.ExistentialError:
                print("No shared memory(read) Now, python ends gracefully :)")
            i = memory_value.find(b'\0')
            if i != -1:
                memory_value = memory_value[:i].decode('utf-8')
                read_action = np.fromstring(memory_value, dtype=float, sep=' ')
                if len(read_action) > 1:
                    if self.pre_id != read_action[0]:
                        self.pre_id = read_action[0]
                        action = read_action[1]
                        self.pre_action = action
                        break
                    else:
                        time.sleep(1e-4)
            else:
                time.sleep(1e-4)
            error_cnt += 1
        # print("read time:", time.time() - st, " error_cnt:", error_cnt)
        return action
    
    def cleanup(self):
        if hasattr(self, 'rl_process') and self.rl_process:
            print(f"RL agent is stopping (Actor {self.actor_id}), PID={self.rl_process.pid}")
            # 发送终止信号
            try:
                # 发送SIGTERM信号，允许进程优雅退出
                self.rl_process.terminate()
                # 等待一段时间让进程退出
                self.rl_process.wait(timeout=5)
                print(f"RL agent exit (Actor {self.actor_id})")
            except subprocess.TimeoutExpired:
                print(f"RL agent force to exit (Actor {self.actor_id})")
                self.rl_process.kill()  # 强制终止
                self.rl_process.wait()
            except Exception as e:
                print(f"RL agent exit error: {e}")
            finally:
                self.rl_process = None

        """清理共享内存资源"""
        print("clear share memory...")
        try:
            if self.shmem_r:
                self.shmem_r.remove()
        except Exception as e:
            print(f"fail to clear share memory (key={self.key_r}): {e}")
        try:
            if self.shmem_w:
                self.shmem_w.remove()
        except Exception as e:
            print(f"fail to clear share memory (key={self.key_w}): {e}")

    def __del__(self):
        """析构函数，确保资源被清理"""
        self.cleanup()
        
# 运行性能测试
if __name__ == "__main__":
    TCPDataProcessor(0x100, 0x200, 10)
    print("hello world")