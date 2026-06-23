# actor.py
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.distributions import Categorical, Normal, MixtureSameFamily, Independent


# ---------------------------------------------------------------------------
# 基础组件（actor 和 critic 共用）
# ---------------------------------------------------------------------------
class LayerNormMLP(nn.Module):
    """单隐层MLP，后接LayerNorm和激活函数。"""
    def __init__(self, hidden_size: int, activation: str = "tanh"):
        super().__init__()
        self.linear = nn.LazyLinear(hidden_size)
        self.ln = nn.LayerNorm(hidden_size)
        self.act = get_activation(activation)

    def forward(self, x):
        return self.act(self.ln(self.linear(x)))


class ControlNetwork(nn.Module):
    """将观测编码为隐层特征，可选拼接动作（用于Critic）。"""
    def __init__(self, proprio_encoder_size: int, activation: str = "tanh"):
        super().__init__()
        self.encoder = LayerNormMLP(proprio_encoder_size, activation)

    def forward(self, obs: torch.Tensor, action: torch.Tensor = None):
        if action is not None:
            x = torch.cat([obs, action], dim=-1)
        else:
            x = obs
        return self.encoder(x)


class ResidualBlock(nn.Module):
    """LayerNorm -> Linear -> act -> Linear，然后残差连接。"""
    def __init__(self, hidden_size: int, activation: str = "tanh"):
        super().__init__()
        self.ln = nn.LayerNorm(hidden_size)
        self.linear1 = nn.Linear(hidden_size, hidden_size)
        self.act = get_activation(activation)
        self.linear2 = nn.Linear(hidden_size, hidden_size)

    def forward(self, x):
        residual = x
        x = self.ln(x)
        x = self.act(self.linear1(x))
        x = self.linear2(x)
        return x + residual


class LayerNormAndResidualMLP(nn.Module):
    """由多个 ResidualBlock 堆叠而成。"""
    def __init__(self, hidden_size: int, num_blocks: int, activation: str = "tanh"):
        super().__init__()
        self.blocks = nn.ModuleList(
            [ResidualBlock(hidden_size, activation) for _ in range(num_blocks)]
        )

    def forward(self, x):
        for block in self.blocks:
            x = block(x)
        return x


def get_activation(name: str):
    if name == "tanh":
        return torch.tanh
    elif name == "leaky":
        return F.leaky_relu
    elif name == "relu":
        return F.relu
    else:
        raise ValueError(f"Unsupported activation: {name}")


# ---------------------------------------------------------------------------
# 策略网络（Actor）
# ---------------------------------------------------------------------------
class PolicyNetwork(nn.Module):
    """
    循环策略网络：
    obs -> ControlNetwork -> GRU layers -> ControlNetwork -> ResidualMLP -> GMM Head
    """
    def __init__(
        self,
        obs_dim: int,
        action_dim: int,
        p_enc_size: int = 256,
        p_mlp_size: int = 256,
        p_mlp_depth: int = 2,
        p_lstm_size: int = 1024,
        lstm_depth: int = 1,
        num_components: int = 5,
        act_fn: str = "leaky",
    ):
        super().__init__()
        self._lstm_depth = lstm_depth
        self._p_lstm_size = p_lstm_size

        # Encoder 1
        self.encoder1 = ControlNetwork(p_enc_size, act_fn)
        # GRU cells（使用GRUCell便于逐时间步控制）
        self.gru_cells = nn.ModuleList(
            [nn.GRUCell(p_enc_size if i == 0 else p_lstm_size, p_lstm_size)
             for i in range(lstm_depth)]
        )
        # Encoder 2
        self.encoder2 = ControlNetwork(p_enc_size, act_fn)
        # Residual neck
        self.neck = LayerNormAndResidualMLP(p_mlp_size, p_mlp_depth, act_fn)
        # GMM head
        self.head = nn.Linear(p_mlp_size, num_components * (2 * action_dim + 1))  # logits, locs, scales
        self._num_components = num_components
        self._action_dim = action_dim

    def initial_state(self, batch_size: int):
        """返回所有GRU层的零状态列表。"""
        device = next(self.parameters()).device
        return [torch.zeros(batch_size, self._p_lstm_size, device=device)
                for _ in range(self._lstm_depth)]

    def forward(self, obs: torch.Tensor, prev_states: list):
        """
        obs: (B, obs_dim)
        prev_states: list of (B, hidden)
        返回 distribution (MixtureSameFamily) 和新状态列表。
        """
        x = self.encoder1(obs)
        new_states = []
        for gru_cell, h in zip(self.gru_cells, prev_states):
            h_new = gru_cell(x, h)
            new_states.append(h_new)
            x = h_new
        x = self.encoder2(x)
        x = self.neck(x)
        params = self.head(x)  # (B, num_components * (1 + 2*act_dim))

        # 分解参数
        logits, locs, scale_diags = self._unpack_params(params)
        # 构建分布
        mix = Categorical(logits=logits)
        comp = Independent(Normal(locs, scale_diags), 1)  # 每个成分独立正态
        dist = MixtureSameFamily(mix, comp)
        return dist, new_states

    def _unpack_params(self, params):
        """将线性层输出拆分为logits, locs, scale_diags。"""
        n = self._num_components
        d = self._action_dim
        logits = params[..., :n]
        locs = params[..., n:n + n * d].view(-1, n, d)
        scale_diags = F.softplus(params[..., n + n * d:]).view(-1, n, d)
        return logits, locs, scale_diags