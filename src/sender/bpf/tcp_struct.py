import ctypes

class tcp_info(ctypes.Structure):
    """
    Linux内核tcp_info结构体的Python ctypes表示
    包含完整字段，正确处理位字段和对齐
    """
    _fields_ = [
        # 1. 前6个普通字节字段
        ("tcpi_state", ctypes.c_uint8),               # 偏移 0
        ("tcpi_ca_state", ctypes.c_uint8),            # 偏移 1
        ("tcpi_retransmits", ctypes.c_uint8),         # 偏移 2
        ("tcpi_probes", ctypes.c_uint8),              # 偏移 3
        ("tcpi_backoff", ctypes.c_uint8),             # 偏移 4
        ("tcpi_options", ctypes.c_uint8),             # 偏移 5
        
        # 2. 第7字节：位字段 - tcpi_snd_wscale:4, tcpi_rcv_wscale:4
        ("tcpi_wscale", ctypes.c_uint8),                   # 偏移 6
        
        # 3. 第8字节：位字段 - tcpi_delivery_rate_app_limited:1, tcpi_fastopen_client_fail:2
        ("tcpi_delivery_rate_app_limited", ctypes.c_uint8),                   # 偏移 7
        
        # 4. 32位整数字段（需要4字节对齐，但前面8个字节正好对齐）
        ("tcpi_rto", ctypes.c_uint32),                # 偏移 8
        ("tcpi_ato", ctypes.c_uint32),                # 偏移 12
        ("tcpi_snd_mss", ctypes.c_uint32),            # 偏移 16
        ("tcpi_rcv_mss", ctypes.c_uint32),            # 偏移 20
        
        ("tcpi_unacked", ctypes.c_uint32),            # 偏移 24
        ("tcpi_sacked", ctypes.c_uint32),             # 偏移 28
        ("tcpi_lost", ctypes.c_uint32),               # 偏移 32
        ("tcpi_retrans", ctypes.c_uint32),            # 偏移 36
        ("tcpi_fackets", ctypes.c_uint32),            # 偏移 40
        
        # 5. 时间相关字段（单位：毫秒）
        ("tcpi_last_data_sent", ctypes.c_uint32),     # 偏移 44
        ("tcpi_last_ack_sent", ctypes.c_uint32),      # 偏移 48
        ("tcpi_last_data_recv", ctypes.c_uint32),     # 偏移 52
        ("tcpi_last_ack_recv", ctypes.c_uint32),      # 偏移 56
        
        # 6. 度量指标
        ("tcpi_pmtu", ctypes.c_uint32),               # 偏移 60
        ("tcpi_rcv_ssthresh", ctypes.c_uint32),       # 偏移 64
        ("tcpi_rtt", ctypes.c_uint32),                # 偏移 68 - 单位：微秒
        ("tcpi_rttvar", ctypes.c_uint32),             # 偏移 72 - 单位：微秒
        ("tcpi_snd_ssthresh", ctypes.c_uint32),       # 偏移 76
        ("tcpi_snd_cwnd", ctypes.c_uint32),           # 偏移 80 - 拥塞窗口（段数）
        ("tcpi_advmss", ctypes.c_uint32),             # 偏移 84
        ("tcpi_reordering", ctypes.c_uint32),         # 偏移 88
        
        ("tcpi_rcv_rtt", ctypes.c_uint32),            # 偏移 92
        ("tcpi_rcv_space", ctypes.c_uint32),          # 偏移 96
        
        ("tcpi_total_retrans", ctypes.c_uint32),      # 偏移 100
        
        # 7. 64位整数字段开始（需要8字节对齐）
        
        ("tcpi_pacing_rate", ctypes.c_uint64),        # 偏移 112 - 单位：bps
        ("tcpi_max_pacing_rate", ctypes.c_uint64),    # 偏移 120 - 单位：bps
        ("tcpi_bytes_acked", ctypes.c_uint64),        # 偏移 128 - 已确认字节数
        ("tcpi_bytes_received", ctypes.c_uint64),     # 偏移 136 - 接收字节数
        
        # 8. 返回32位整数
        ("tcpi_segs_out", ctypes.c_uint32),           # 偏移 144 - 发送段数
        ("tcpi_segs_in", ctypes.c_uint32),            # 偏移 148 - 接收段数
        
        ("tcpi_notsent_bytes", ctypes.c_uint32),      # 偏移 152 - 未发送字节数
        ("tcpi_min_rtt", ctypes.c_uint32),            # 偏移 156 - 单位：微秒
        
        ("tcpi_data_segs_in", ctypes.c_uint32),       # 偏移 160 - 数据段入
        ("tcpi_data_segs_out", ctypes.c_uint32),      # 偏移 164 - 数据段出
        
        # 9. 更多64位字段
        ("tcpi_delivery_rate", ctypes.c_uint64),      # 偏移 168 - 传输速率（bps）
        
        ("tcpi_busy_time", ctypes.c_uint64),          # 偏移 176 - 忙碌时间（微秒）
        ("tcpi_rwnd_limited", ctypes.c_uint64),       # 偏移 184 - 接收窗口限制时间
        ("tcpi_sndbuf_limited", ctypes.c_uint64),     # 偏移 192 - 发送缓冲区限制时间
        
        # 10. 返回32位字段
        ("tcpi_delivered", ctypes.c_uint32),          # 偏移 200 - 已交付段数
        ("tcpi_delivered_ce", ctypes.c_uint32),       # 偏移 204 - 带ECN的已交付段数
        
        # 11. 更多64位字段
        ("tcpi_bytes_sent", ctypes.c_uint64),         # 偏移 208 - 已发送字节数
        ("tcpi_bytes_retrans", ctypes.c_uint64),      # 偏移 216 - 重传字节数
        
        # 12. 最后32位字段
        ("tcpi_dsack_dups", ctypes.c_uint32),         # 偏移 224 - DSACK重复数
        ("tcpi_reord_seen", ctypes.c_uint32),         # 偏移 228 - 重排序事件数
        ("tcpi_rcv_ooopack", ctypes.c_uint32),        # 偏移 232 - 乱序包数
        ("tcpi_snd_wnd", ctypes.c_uint32),            # 偏移 236 - 对端通告窗口（字节）
    ]
