import collections
import math
from typing import Tuple

class sage_info:
    def __init__(self):
        self.state = None
        self.ca_state = None
        self.retransmits = None
        self.probes = None
        self.backoff = None
        self.options = None
        self.snd_wscale = 4
        self.rcv_wscale = 4
        self.delivery_rate_app_limited = 1

        self.rto = None
        self.ato = None
        self.snd_mss = None
        self.rcv_mss = None

        self.unacked = None
        self.sacked = None
        self.lost = None
        self.retrans = None
        self.fackets = None

        self.last_data_sent = None
        self.last_ack_sent = None   
        self.last_data_recv = None
        self.last_ack_recv = None

        self.pmtu = None
        self.rcv_ssthresh = None
        self.rtt = None
        self.rttvar = None
        self.snd_ssthresh = None
        self.snd_cwnd = None
        self.advmss = None
        self.reordering = None

        self.rcv_rtt = None
        self.rcv_space = None

        self.total_retrans = None

        self.pacing_rate = None
        self.max_pacing_rate = None
        self.bytes_acked = None    
        self.bytes_received = None
        self.segs_out = None	
        self.segs_in = None	  

        self.notsent_bytes = None
        self.min_rtt = None
        self.data_segs_in = None	
        self.data_segs_out = None	

        self.delivery_rate = None
        self.busy_time = None      
        self.rwnd_limited = None   
        self.sndbuf_limited = None

        self.delivered = None
        self.delivered_ce = None

        self.bytes_sent = None     
        self.bytes_retrans = None
        self.dsack_dups = None  
        self.reord_seen = None  
        
class dq_sage:
    def __init__(self, size: int, default_max: float = 100) -> None:
        """初始化dq_sage
        
        Args:
            size: 队列最大容量
            default_max: 默认最大值（默认100）
        """
        self.size = size
        self.default_max = default_max
        self.dq = collections.deque(maxlen=size)
        self.dq_min = collections.deque(maxlen=size)  # 存储最小值
        self.dq_max = collections.deque(maxlen=size)  # 存储最大值
        self.average = 0.0
        self.length = 0
    
    def get_min(self) -> float:
        """获取当前最小值"""
        return self.dq_min[0] if self.dq_min else 1e6
    
    def get_max(self) -> float:
        """获取当前最大值"""
        return self.dq_max[0] if self.dq_max else 0
    
    def get_avg(self) -> float:
        """获取当前平均值"""
        return self.average
    
    def get_sum(self) -> float:
        """获取当前总和"""
        return self.average * len(self.dq)
    
    def add(self, entry: float) -> None:
        """添加元素到队列
        
        Args:
            entry: 要添加的元素
        """
        new_min = self.get_min()
        new_max = self.get_max()
        
        if entry < new_min:
            new_min = entry
        if entry > new_max:
            new_max = entry
        
        current_len = len(self.dq)
        
        if current_len >= self.size:
            # 队列已满，需要移除旧元素
            to_be_removed = self.dq[-1]  # 获取将被移除的元素
            self.dq.appendleft(entry)  # 自动移除最旧的元素并添加新元素
            
            # 更新平均值
            self.average = (self.average * current_len - to_be_removed + entry) / current_len
            
            # 如果需要，重新计算最小值
            if to_be_removed == self.get_min():
                new_min = self.min()
                if entry < new_min:
                    new_min = entry
            
            # 更新最小值队列
            if self.dq_min:
                self.dq_min.pop()  # 移除最旧的元素
            self.dq_min.appendleft(new_min)
            
            # 如果需要，重新计算最大值
            if to_be_removed == self.get_max():
                new_max = self.max()
                if entry > new_max:
                    new_max = entry
            
            # 更新最大值队列
            if self.dq_max:
                self.dq_max.pop()  # 移除最旧的元素
            self.dq_max.appendleft(new_max)
        else:
            # 队列未满，直接添加
            self.dq.appendleft(entry)
            self.length = current_len + 1
            
            # 更新平均值
            if current_len > 0:
                self.average = (self.average * current_len + entry) / (current_len + 1)
            else:
                self.average = float(entry)
            
            # 更新最小值和最大值队列
            self.dq_min.appendleft(new_min)
            self.dq_max.appendleft(new_max)
    
    def max(self) -> float:
        """通过遍历计算当前队列的最大值"""
        if not self.dq:
            return 0
        return max(self.dq)
    
    def min(self) -> float:
        """通过遍历计算当前队列的最小值"""
        if not self.dq:
            return 1e6
        return min(self.dq)
    
    def sum(self) -> float:
        """通过遍历计算当前队列的总和"""
        return sum(self.dq)
    
    def avg(self) -> float:
        """通过遍历计算当前队列的平均值"""
        if not self.dq:
            return 0.0
        return sum(self.dq) / len(self.dq)
    
    def std(self) -> Tuple[float, float]:
        """计算当前队列的均值和标准差
        
        Returns:
            包含均值和标准差的元组
        """
        mean = self.avg()
        if not self.dq:
            return 0.0
        
        var = sum((mean - x) * (mean - x) for x in self.dq) / len(self.dq)
        std_dev = math.sqrt(var)
        return mean, std_dev
    
    def __len__(self) -> int:
        """返回当前队列长度"""
        return len(self.dq)
    
    def __str__(self) -> str:
        """返回队列的字符串表示"""
        return f"dq_sage(size={self.size}, current_len={len(self.dq)}, avg={self.average:.2f})"
    
# 使用示例
if __name__ == "__main__":
    # 创建容量为5的队列
    queue = dq_sage(5)
    print(f"min={queue.get_min()}, max={queue.get_max()}, avg={queue.get_avg():.2f}")
