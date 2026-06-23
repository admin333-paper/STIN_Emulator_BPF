import socket
import time
import struct
import sys

# 目标接收端 IP 和端口
TARGET_IP = sys.argv[1]

TARGET_PORT = int(sys.argv[2])
INTERVAL = 0.05  # 发送间隔（秒）

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

while True:
    send_time = time.time()
    # 打包为 8 字节大端 double
    data = struct.pack('!d', send_time)
    sock.sendto(data, (TARGET_IP, TARGET_PORT))
    # print(f"[Sender] Sent packet with timestamp={send_time:.6f}")
    time.sleep(INTERVAL)