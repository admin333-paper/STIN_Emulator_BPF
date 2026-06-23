import socket
import threading
import time
from collections import deque

class PropagationMonitor:
    """
    轻量级传播延迟监测器。
    每0.5秒向目标发送一个UDP探测包，通过滑动窗口取最小RTT估计传播延迟。
    不影响正常业务通信。
    """
    def __init__(self, target_ip: str, target_port: int = 8888, window_size: int = 10):
        self.target_ip = target_ip
        self.target_port = target_port
        self.window_size = window_size
        self._rtt_window = deque(maxlen=window_size)
        self._cached_min_rtt = None   # 缓存的最小RTT(ms)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None

    def start(self):
        """启动后台监测线程"""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        """停止监测线程"""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=1.0)

    def get_delay(self) -> float:
        """返回当前估计的单向传播延迟（毫秒），若无数据则返回None"""
        with self._lock:
            if self._cached_min_rtt is None:
                return None
            return self._cached_min_rtt

    def _send_probe(self) -> float:
        """发送单个UDP探测包，返回RTT(ms)，失败返回None"""
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.2)
            # 小缓冲区减少队列影响
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1024)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
            
            t0 = time.perf_counter()
            sock.sendto(b'P', (self.target_ip, self.target_port))
            sock.recvfrom(16)
            t1 = time.perf_counter()
            return (t1 - t0) * 1000.0
        except Exception:
            return None
        finally:
            sock.close()


    def _loop(self):
        """后台循环：探测→更新缓存→等待"""
        while not self._stop_event.is_set():
            rtt = self._send_probe()
            if rtt is not None:
                with self._lock:
                    self._rtt_window.append(rtt)
                    if self._rtt_window:
                        self._cached_min_rtt = min(self._rtt_window)
            time.sleep(0.5)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()


import subprocess
import re
import threading
import time
import atexit
from collections import deque
from typing import Optional, Dict

class RTTMonitor:
    """
    测量容器到目标IP的RTT，并维护最近10个值。
    相同 (容器名, 目标IP) 组合只会创建一个实例。
    """

    # 类级别数据
    _rtt_data: Dict[str, deque] = {}          # 存储RTT值
    _instances: Dict[str, 'RTTMonitor'] = {}   # 存储实例单例
    _lock = threading.Lock()                   # 线程安全锁

    def __new__(cls, container_name: str, target_ip: str):
        key = f"{container_name}:{target_ip}"
        with cls._lock:
            # 若已存在相同组合的实例，直接返回
            if key in cls._instances:
                return cls._instances[key]
            # 否则创建新实例
            instance = super().__new__(cls)
            cls._instances[key] = instance
            return instance

    def __init__(self, container_name: str, target_ip: str):
        # 避免重复初始化（因为 __init__ 在每次返回实例时都会调用）
        if hasattr(self, '_initialized') and self._initialized:
            return

        self.container_name = container_name
        self.target_ip = target_ip
        self.key = f"{container_name}:{target_ip}"

        # 初始化该键对应的定长队列（若尚未存在）
        with self._lock:
            if self.key not in self._rtt_data:
                self._rtt_data[self.key] = deque(maxlen=10)

        self._running = False
        self._thread: Optional[threading.Thread] = None

        # 标记初始化完成，并自动启动测量线程
        self._initialized = True
        self.start()

    # ---------- 功能1：启动后台线程，每0.05秒ping一次 ----------
    def start(self) -> None:
        """启动测量线程（若未运行）"""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._ping_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """停止测量线程"""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _ping_loop(self) -> None:
        """线程主循环：不断执行ping并记录RTT"""
        while self._running:
            rtt = self._ping_once()
            if rtt is not None:
                with self._lock:
                    self._rtt_data[self.key].append(rtt)
            time.sleep(0.05)   # 固定间隔

    def _ping_once(self) -> Optional[float]:
        """执行一次ping，成功则返回RTT（毫秒），失败返回None"""
        try:
            # Linux / macOS 参数
            cmd = ['docker', 'exec', self.container_name, 'ping', '-c', '1', '-W', '1', self.target_ip]
            output = subprocess.check_output(
                cmd, stderr=subprocess.STDOUT, universal_newlines=True
            )
            match = re.search(r'time=(\d+(?:\.\d+)?)\s*ms', output)
            if match:
                return float(match.group(1))
        except subprocess.CalledProcessError:
            pass
        except Exception:
            pass
        return None

    # ---------- 功能3：查询指定容器-IP的最小RTT ----------
    @classmethod
    def get_min_rtt(cls, container_name: str, target_ip: str) -> Optional[float]:
        """返回指定键最近10个RTT中的最小值"""
        key = f"{container_name}:{target_ip}"
        with cls._lock:
            if key in cls._rtt_data and cls._rtt_data[key]:
                return min(cls._rtt_data[key])
        return None

    # ---------- 功能4：程序退出时自动清理所有资源 ----------
    @classmethod
    def _cleanup(cls):
        """停止所有实例的线程，并清空字典（由 atexit 自动调用）"""
        with cls._lock:
            for instance in cls._instances.values():
                instance.stop()
            cls._instances.clear()
            cls._rtt_data.clear()

    # 辅助方法：获取实例（可选的显式获取接口）
    @classmethod
    def get_instance(cls, container_name: str, target_ip: str) -> 'RTTMonitor':
        """获取或创建指定组合的实例"""
        return cls(container_name, target_ip)


# 注册退出清理函数
atexit.register(RTTMonitor._cleanup)

if '__main__' == __name__:
    # 创建监控实例 —— 第一次会新建并启动线程
    mon1 = RTTMonitor("ground_1", "173.18.10.2")
    mon2 = RTTMonitor("user_0", "173.18.10.2")

    # 再次用相同参数创建 —— 返回已有实例（不会重复启动线程）
    mon1_again = RTTMonitor("ground_1", "173.18.10.2")
    print(mon1 is mon1_again)  # True

    # 等待一段时间收集数据
    time.sleep(1)

    # 查询最小RTT
    print("最小RTT :", RTTMonitor.get_min_rtt("ground_1", "173.18.10.2"))
    print("最小RTT :", RTTMonitor.get_min_rtt("user_0", "173.18.10.2"))
    # 程序正常退出时，atexit 会自动调用 _cleanup 停止所有线程