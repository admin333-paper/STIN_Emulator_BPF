# import socket
# import time
# import struct
# import sys
# LISTEN_IP = "0.0.0.0"
# LISTEN_PORT = int(sys.argv[1])

# sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
# sock.bind((LISTEN_IP, LISTEN_PORT))
# while True:
#     data, addr = sock.recvfrom(1024)
#     # 解包发送端的双精度浮点时间戳
#     send_time = struct.unpack('!d', data)[0]
#     recv_time = time.time()
#     delay = recv_time - send_time
#     print(f"[Receiver] From {addr} | send_time={send_time:.6f} | "
#           f"recv_time={recv_time:.6f} | delay={delay:.9f} sec")
    

import socket
import time
import struct
import sys
import threading
from collections import deque


class DelayReceiver:
    """UDP 接收端，后台线程计算单向延迟，维护最近 N 次延迟的滑动窗口"""

    def __init__(self, port, window_size=4):
        self.port = port
        self.window_size = window_size
        self.delays = deque(maxlen=window_size)
        self.lock = threading.Lock()          # 保护 delays 的线程锁

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", self.port))
        self.sock.settimeout(30)             # 接收超时，便于检查停止标志

        self._running = False
        self._thread = None

    def start(self):
        """启动后台接收线程（非阻塞）"""
        if self._running:
            print("[Receiver] Already running.")
            return
        self._running = True
        self._thread = threading.Thread(target=self._recv_loop, daemon=True)
        self._thread.start()
        print(f"[Receiver] Started thread listening on 0.0.0.0:{self.port}")

    def _recv_loop(self):
        """实际接收循环，运行在独立线程中"""
        print(f"[Receiver] Thread active.")
        while self._running:
            try:
                data, addr = self.sock.recvfrom(1024)
            except socket.timeout:
                continue

            # 解包发送时间戳
            send_time = struct.unpack('!d', data)[0]
            recv_time = time.time()
            delay = recv_time - send_time
            # print(f"[Receiver] Delay: {delay:.9f} sec")
            with self.lock:
                self.delays.append(delay)

        self.sock.close()
        print("[Receiver] Socket closed, thread exiting.")

    def stop(self):
        """停止接收线程并释放资源"""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)   # 等待线程结束
        print("[Receiver] Fully stopped.")

    def get_min_delay(self):
        """返回当前窗口中最小延迟（无数据返回 None）"""
        with self.lock:
            return min(self.delays) * 2 * 1000 if self.delays else None

    def get_all_delays(self):
        """返回当前窗口中所有延迟（旧→新）"""
        with self.lock:
            return list(self.delays)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python receiver.py <port>")
        sys.exit(1)

    port = int(sys.argv[1])
    receiver = DelayReceiver(port)
    receiver.start()          # 非阻塞，立即返回

    # 示例：主线程可以做其他事情，比如定期查询最小延迟
    try:
        while True:
            time.sleep(5)
            min_delay = receiver.get_min_delay()
            all_delays = receiver.get_all_delays()
            if min_delay is not None:
                print(f"[Main] Min delay in window: {min_delay:.9f} sec")
            else:
                print("[Main] No delay data yet.")
    except KeyboardInterrupt:
        print("\n[Main] Interrupt received, stopping receiver...")
        receiver.stop()