import pickle
import socket
import sys
import redis
import psutil
import threading
import time
import ctypes
import os
import re
sys.path.append('./')
from sage import TCPDataProcessor
import math
import json

def build_message_from_data(file_path: str, num_features: int = 69) -> list:
    """
    从 data.txt 读取数据，每行取前 num_features 个特征，以空格拼接成字符串。

    Args:
        file_path: data.txt 文件路径
        num_features: 需要提取的特征数量（默认69）

    Returns:
        messages: 字符串列表，每个元素对应一行转换后的 message
    """
    messages = []
    with open(file_path, 'r') as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue  # 跳过空行
            # 按逗号分割
            features = line.split(' ')

            # 以空格拼接成字符串
            message = ' '.join(features)
            messages.append(message)

    return messages

if '__main__' == __name__:
    PORT = 8888
    PAIR = 0
    mem_r_key = PORT + PAIR * 100
    mem_w_key = PORT + PAIR * 100 + 1
    sage_cc = TCPDataProcessor(mem_r_key=mem_r_key, mem_w_key=mem_w_key, actor_id=0)
    print("start RL Mode")
    sage_cc.start_rl_agent_with_torch()
    messages = build_message_from_data('./torch_module/dataset/data.txt')
    # 在data.txt中按行读取测试样本，每个样本前69个特征为输入特征，每个特征间的分隔符为逗号。message的格式为69个特征，并以空格隔开
    for message in messages[: 200]:
        # 推理
        st = time.time()
        action = sage_cc.exec_action(message)
        et = time.time()
        print(f"inference time: {et - st:.4f} seconds")
        print(action)