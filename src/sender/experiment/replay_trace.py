#!/usr/bin/env python3
"""
在 Docker 宿主机上测量容器间两两时延（docker exec + ping 版本）
- 通过 docker exec 在源容器中持续 ping 目标 IP
- 解析 ping 输出，按发送顺序写入 CSV（seq, delay_ms, current_time_j, lost）
- 自动调整发包总数不超过 65536（ping 序列号上限）
"""

import os
import sys
import time
import csv
import re
import subprocess
import threading
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import redis

# ---------- Redis ----------
REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, db=REDIS_DB)

# ---------- 获取容器 IP ----------
def get_container_ip(name):
    cmd = [
        'docker', 'exec', name, 'sh', '-c',
        "ip -4 addr show eth1 | grep -oP '(?<=inet\\s)\\d+(\\.\\d+){3}'"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    ip = res.stdout.strip().split('\n')[0]
    if not ip:
        raise ValueError(f"容器 {name} 没有 IP")
    return ip

# ---------- 单对测量（ping 方式）----------
def measure_pair(source, target_ip, count, interval, label):
    """
    在 source 容器中执行 ping，逐行解析输出，按发送顺序写入 CSV。
    CSV 列：seq, delay_ms, current_time_j, lost
    """
    os.makedirs('./delays', exist_ok=True)
    csv_path = f"./delays/delay_{label.replace('→','-')}.csv"

    total_received = 0
    total_lost = 0
    total_delay = 0.0
    seq_index = 0

    # ping 命令：-O 报告丢包，-i 间隔，-c 包数，-W 超时
    cmd = [
        'docker', 'exec', source,
        'ping', '-O', '-c', str(count), '-i', str(interval), '-W', '1',
        target_ip
    ]

    print(f"[{label}] 开始 ping {target_ip}，总包数 {count}...")
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1
    )

    with open(csv_path, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['seq', 'delay_ms', 'current_time_j', 'lost'])

        for line in proc.stdout:
            # 匹配 icmp_seq
            seq_match = re.search(r'icmp_seq=(\d+)', line)
            if not seq_match:
                continue
            seq_index += 1

            # 读取当前 Redis 时间
            try:
                redis_val = redis_conn.get('current_time_j')
                redis_val = redis_val.decode() if redis_val else '0'
            except Exception:
                redis_val = '0'

            # 匹配 RTT
            rtt_match = re.search(r'time=(\d+\.?\d*) ms', line)
            if rtt_match:
                delay = float(rtt_match.group(1))
                lost = 0
                total_received += 1
                total_delay += delay
            else:
                delay = 0.0
                lost = 1
                total_lost += 1

            writer.writerow([seq_index, delay, redis_val, lost])

            # 进度打印
            if seq_index % 10000 == 0:
                print(f"[{label}] 已收 {seq_index}/{count} 包, recv {total_received}, lost {total_lost}")

    proc.wait()
    if proc.returncode != 0 and total_received == 0 and total_lost == 0:
        stderr = proc.stderr.read()
        raise RuntimeError(f"[{label}] ping 失败: {stderr.strip()}")

    print(f"[{label}] 完成，成功 {total_received}，丢包 {total_lost}")
    return {
        'label': label,
        'total_expected': count,
        'total_received': total_received,
        'total_lost': total_lost,
        'average_delay': (total_delay / total_received) if total_received else 0.0,
        'csv_path': csv_path,
    }

# ---------- 绘图 ----------
def plot_pair(data, output_path):
    delays, lost_x, lost_y = [], [], []
    if data.get('csv_path') and os.path.exists(data['csv_path']):
        with open(data['csv_path']) as f:
            for row in csv.DictReader(f):
                seq = int(row['seq'])
                d = float(row['delay_ms'])
                l = int(row['lost'])
                if l:
                    lost_x.append(seq)
                    lost_y.append(0)
                else:
                    delays.append((seq, d))
    plt.figure(figsize=(14, 5))
    if delays:
        xs, ys = zip(*delays)
        plt.scatter(xs, ys, s=0.5, c='blue', alpha=0.5, label='RTT')
    if lost_x:
        plt.scatter(lost_x, lost_y, s=1, c='red', marker='x', alpha=0.7, label='loss')
    plt.xlabel('seq')
    plt.ylabel('RTT (ms)')
    plt.title(f"{data['label']} ({data['total_received']}/{data['total_expected']})")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(output_path, dpi=200)

# ---------- 监控线程 ----------
def monitor_switch(duration, stop_event):
    redis_conn.set('switch_satellite', 'False')
    start = time.time()
    while not stop_event.is_set() and time.time() - start < duration:
        try:
            if redis_conn.get('switch_satellite').decode().strip().lower() == 'true':
                ground = redis_conn.get('switch_ground').decode().strip() or 'unknown'
                time_j = redis_conn.get('current_time_j').decode().strip() or '0'
                fname = './delays/switch_ground.csv'
                with open(fname, 'a', newline='') as f:
                    w = csv.writer(f)
                    if f.tell() == 0:
                        w.writerow(['timestamp', 'switch_ground', 'current_time_j'])
                    w.writerow([time.time(), ground, time_j])
                redis_conn.set('switch_satellite', 'False')
        except Exception:
            pass
        time.sleep(0.1)

# ---------- 主程序 ----------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-d', '--duration', type=int, default=3600)
    parser.add_argument('-c', '--containers', type=int, default=8)
    args = parser.parse_args()
    duration = args.duration
    n = args.containers
    containers = [f'user_{i}' for i in range(n)]

    try:
        subprocess.run(['docker', 'version'], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        sys.exit("错误：未找到 docker 命令")

    # 固定发送间隔 0.01 秒
    interval = 0.5
    desired_pkts = int(duration / interval)
    MAX_PING = 65535   # ping 命令支持的最大包数
    if desired_pkts > MAX_PING:
        total_packets = MAX_PING
        actual_interval = duration / MAX_PING
        print(f"⚠ 所需包数 {desired_pkts} 超过 ping 上限 {MAX_PING}，已调整为 {total_packets} 包，实际间隔 {actual_interval:.4f} 秒")
        interval = actual_interval
    else:
        total_packets = desired_pkts

    print("正在获取容器 IP...")
    ips = {name: get_container_ip(name) for name in containers}

    pairs = [(containers[i], containers[j]) for i in range(n) for j in range(i+1, n)]
    print(f"将测量 {len(pairs)} 对容器: {pairs}")
    print(f"每对发送 {total_packets} 个包，间隔 {interval:.4f} 秒，预计耗时 {duration/3600:.1f} 小时")
    print("开始并行测量...")

    stop_event = threading.Event()
    threading.Thread(target=monitor_switch, args=(duration, stop_event), daemon=True).start()

    futures = {}
    with ThreadPoolExecutor(max_workers=len(pairs)) as executor:
        for src, dst in pairs:
            label = f'{src}→{dst}'
            future = executor.submit(measure_pair, src, ips[dst], total_packets, interval, label)
            futures[future] = label

        done = 0
        for future in as_completed(futures):
            label = futures[future]
            try:
                data = future.result()
                futures[future] = data
            except Exception as e:
                print(f"[{label}] 异常: {e}")
                futures[future] = None
            done += 1
            print(f"进度: {done}/{len(pairs)} 对完成")

    os.makedirs('./delays', exist_ok=True)
    print("\n测量完成，开始绘图...")

    for src, dst in pairs:
        label = f'{src}→{dst}'
        data = None
        for fut, val in futures.items():
            if isinstance(val, dict) and val.get('label') == label:
                data = val
                break
        if data is None:
            print(f"跳过 {label}: 无数据")
            continue
        total_rcv = data.get('total_received', 0)
        total_lost = data.get('total_lost', 0)
        avg = data.get('average_delay', 0.0)
        print(f"{label}: 成功 {total_rcv} 包, 丢包 {total_lost} 包, 平均 RTT {avg:.3f} ms")
        plot_pair(data, f"./delays/delay_{src}-{dst}.png")

    print("全部完成。")

if __name__ == '__main__':
    main()