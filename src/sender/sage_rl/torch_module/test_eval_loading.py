#!/usr/bin/env python3
"""
PyTorch 模型测试脚本
加载 final.pt (包含 policy, critic, opt 等)，提取 policy 权重，进行滑动窗口推理并绘图。
"""

import os
import sys
import numpy as np
import torch
import matplotlib.pyplot as plt
from ruamel.yaml import YAML

# 导入与训练时完全一致的 PyTorch 网络定义
from networks_torch import PolicyNetwork

# 配置
yaml = YAML()
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
print(f"使用设备: {device}")

# 1. 加载配置文件
config_rl_module_path = os.path.dirname(os.path.realpath(__file__))
config_path = os.path.join(config_rl_module_path, "config-rl-eval.yaml")
if not os.path.exists(config_path):
    raise FileNotFoundError(f"配置文件未找到: {config_path}")

with open(config_path, 'r') as f:
    config = yaml.load(f)

# 2. 获取环境参数（从配置中读取）
obs_dim = config['tcpspec']['obs_dim']
action_dim = 1   # 原始环境动作空间为 1 维

off_cfg = config['offline_config']

# 3. 构建 PyTorch 策略网络（结构与训练时完全一致）
policy_net = PolicyNetwork(
    obs_dim=obs_dim,
    action_dim=action_dim,
    p_enc_size=off_cfg.get('p_enc_size', 256),
    p_mlp_size=off_cfg.get('p_mlp_size', 256),
    p_mlp_depth=off_cfg.get('p_mlp_depth', 2),
    p_lstm_size=off_cfg.get('policy_lstm_size', 1024),
    lstm_depth=off_cfg.get('lstm_depth', 1),
    num_components=off_cfg.get('num_components', 5),
    act_fn=off_cfg.get('act_fn', 'tanh')
)

# 4. 加载模型权重（提取 'policy' 子字典）
load_dir = off_cfg.get('load_ckpt_dir', None)
if load_dir is None:
    raise ValueError("配置文件中缺少 offline_config.load_ckpt_dir")
model_path = os.path.join(config_rl_module_path, load_dir, 'final.pt')
if not os.path.exists(model_path):
    model_path = load_dir   # 尝试直接作为路径
    if not os.path.exists(model_path):
        raise FileNotFoundError(f"模型文件未找到: {model_path}")

print(f"加载模型: {model_path}")
checkpoint = torch.load(model_path, map_location='cpu')

# 提取 policy state_dict
if 'policy' in checkpoint:
    policy_state_dict = checkpoint['policy']
    print("成功提取 'policy' 子字典")
else:
    # 兼容直接保存 policy 的情况
    policy_state_dict = checkpoint
    print("警告: checkpoint 中没有 'policy' 键，将整个 checkpoint 视为 policy state_dict")

# 可选：检查键名是否匹配，若不匹配可尝试映射（见下方注释）
policy_net.load_state_dict(policy_state_dict)

policy_net.to(device)
policy_net.eval()

# 5. 加载数据
data_path = os.path.join(config_rl_module_path, "./dataset/data.txt")
if not os.path.exists(data_path):
    raise FileNotFoundError(f"数据文件未找到: {data_path}")

all_data = np.loadtxt(data_path, dtype=np.float32)
print(f"原始数据形状: {all_data.shape}")

# 取前 obs_dim 列作为观测（与训练时的特征顺序一致）
selected_data = all_data[:, :obs_dim]
total_steps = selected_data.shape[0]
window_size = 50   # 滑动窗口长度，与 TensorFlow 测试代码一致

if total_steps < window_size:
    raise ValueError(f"数据步数 {total_steps} 小于窗口长度 {window_size}")

# 构建滑动窗口: (num_windows, window_size, obs_dim)
windows = []
for start in range(0, total_steps - window_size + 1):
    windows.append(selected_data[start:start + window_size])
windows = np.array(windows, dtype=np.float32)
num_windows = windows.shape[0]
print(f"构建了 {num_windows} 个时间窗口 (每个窗口 {window_size} 步)")

# 6. 批量推理
batch_size = 64
predictions = []

for start_idx in range(0, num_windows, batch_size):
    end_idx = min(start_idx + batch_size, num_windows)
    batch_windows = windows[start_idx:end_idx]   # (B, window_size, obs_dim)
    curr_batch = batch_windows.shape[0]

    # 初始化 RNN 隐藏状态
    hidden_states = policy_net.initial_state(curr_batch)

    # 逐时间步前向传播
    for t in range(window_size):
        step_feat = torch.tensor(batch_windows[:, t, :], dtype=torch.float32, device=device)
        with torch.no_grad():
            output, hidden_states = policy_net(step_feat, hidden_states)
            if t == window_size - 1:
                final_output = output.mean          # (batch, action_dim)
        # output shape: (curr_batch, action_dim)

    # 收集最后一个时间步的输出（动作预测值）
    pred_vals = final_output.numpy().flatten()   # (curr_batch,)
    predictions.extend(pred_vals.tolist())

predictions = np.array(predictions)
print(f"推理完成，共 {len(predictions)} 个预测值")

# 7. 绘制预测曲线
plt.figure(figsize=(12, 6))
plt.plot(range(len(predictions)), predictions, linestyle='-', linewidth=0.8, color='blue')
plt.title("PyTorch 模型预测结果（滑动窗口=50步，batch_size=64）")
plt.xlabel("窗口索引（起始步）")
plt.ylabel("预测动作值（混合高斯均值）")
plt.grid(True)
# plt.ylim(-0.1, 0.1)   # 与原始 TensorFlow 测试保持一致
save_path = os.path.join(config_rl_module_path, "prediction_plot_pytorch.png")
plt.savefig(save_path, dpi=150)
print(f"预测曲线已保存至: {save_path}")
plt.show()   # 若在图形界面运行会弹出窗口

print("测试完成！")