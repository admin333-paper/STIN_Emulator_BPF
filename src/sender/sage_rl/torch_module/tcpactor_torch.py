#!/usr/bin/env python3
"""
PyTorch version of tcpactor_evalcrr.py.
Loads final.pt and evaluates in TCP environment.
Usage: python tcpactor_evalcrr_pytorch.py --mem_r <key> --mem_w <key> ...
"""
import sys
import os
import argparse
import numpy as np
import torch
import sysv_ipc
from ruamel.yaml import YAML
from acme import wrappers, specs
sys.path.append('./')
from envwapper import TCP_dmEnv_Wrapper
from networks_torch import PolicyNetwork
import time
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
yaml = YAML()

torch.set_num_threads(1)  
class RecurrentActor:
    """Maintains RNN state and selects actions deterministically."""
    def __init__(self, policy_network: PolicyNetwork, action_spec, obs_dim=69, device='cpu'):
        self.network = policy_network
        self.device = device
        self.action_spec = action_spec
        self._state = None
        self._reset_state()
        


    def _reset_state(self):
        self._state = self.network.initial_state(1)

    def observe_first(self, timestep):
        self._reset_state()

    def select_action(self, observation):
        obs_t = torch.as_tensor(observation, dtype=torch.float32, device=self.device).unsqueeze(0)
        st = time.time()
        with torch.inference_mode():
            action_t, self._state = self.network(obs_t, self._state)
        action_t = action_t.mean
        action = action_t.squeeze(0).cpu().numpy()
        low, high = self.action_spec.minimum[0], self.action_spec.maximum[0]
        action = np.clip(action, low, high)
        return np.array([action[0]], dtype=np.float32)

    def observe(self, action, next_timestep):
        pass   # Not needed for evaluation


def run_eval(args):
    # Load config
    config_rl_module_path = os.path.dirname(os.path.realpath(__file__))
    with open(os.path.join(config_rl_module_path, "config-rl-eval.yaml"), 'r') as fs:
        config = yaml.load(fs)

    # Shared memory
    try:
        shrmem_r = sysv_ipc.SharedMemory(args.mem_r)
        shrmem_w = sysv_ipc.SharedMemory(args.mem_w)
    except:
        sys.stderr.write("ISSUE WITH SHARED MEMORY ...\n")
        return

    # Environment
    env = TCP_dmEnv_Wrapper(config=config['tcpspec'], for_init_only=False,
                            shrmem_r=shrmem_r, shrmem_w=shrmem_w, id=args.id,
                            env_bw=args.bw, num_flows=args.flows)
    env = wrappers.SinglePrecisionWrapper(env)
    environment_spec = specs.make_environment_spec(env)

    # Build policy network
    obs_dim = config['tcpspec']['obs_dim']
    action_dim = 1
    cfg_off = config['offline_config']

    policy_net = PolicyNetwork(
        obs_dim=obs_dim,
        action_dim=action_dim,
        p_enc_size=cfg_off.get('p_enc_size', 256),
        p_mlp_size=cfg_off.get('p_mlp_size', 256),
        p_mlp_depth=cfg_off.get('p_mlp_depth', 2),
        p_lstm_size=cfg_off.get('policy_lstm_size', 1024),
        lstm_depth=cfg_off.get('lstm_depth', 1),
        num_components=cfg_off.get('num_components', 5),
        act_fn=cfg_off.get('act_fn', 'tanh')
    )


    # Load PyTorch weights
    load_path = cfg_off.get('load_ckpt_dir', None)
    if load_path is None:
        raise ValueError("Missing load_ckpt_dir in config")
    model_file = os.path.join(config_rl_module_path, load_path, 'final.pt')
    if not os.path.exists(model_file):
        model_file = load_path   # fallback to absolute path
    print("Loading PyTorch model from:", model_file)
    checkpoint = torch.load(model_file, map_location='cpu')
    if 'policy' in checkpoint:
        policy_state_dict = checkpoint['policy']
    else:
        policy_state_dict = checkpoint
    policy_net.load_state_dict(policy_state_dict)

    policy_net.eval()

    device = torch.device('cpu')
    policy_net.to(device)

    actor = RecurrentActor(policy_net, environment_spec.actions, device=device)

    # Initial reset
    timestep, _, _ = env.reset0()
    timestep = env.reset()
    actor.observe_first(timestep)

    a = actor.select_action(timestep.observation)
    env.write_action(a)

    iterations = 0
    episode_return = 0.0
    num_episodes = 0
    report_period = config['tcpactor']['return_report_period']

    while iterations < config['num_training_step']:
        iterations += 1
        next_timestep, _, error_code = env.step0(a, eval_=args.eval)
        next_timestep = env.step(a)

        if error_code:
            actor.observe(action=a, next_timestep=next_timestep)
            a1 = actor.select_action(next_timestep.observation)
            env.write_action(a1)
            episode_return += next_timestep.reward
        else:
            sys.stderr.write("Invalid state received...\n")
            env.write_action(a)
            continue

        if iterations % report_period == 0:
            # print(f"Iter {iterations}, Episode return: {episode_return:.2f}")
            episode_return = 0.0
            num_episodes += 1

        a = a1


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--mem_r', type=int, required=True)
    parser.add_argument('--mem_w', type=int, required=True)
    parser.add_argument('--id', type=int, default=0)
    parser.add_argument('--bw', type=int, default=48)
    parser.add_argument('--flows', type=int, default=1)
    parser.add_argument('--eval', action='store_true')
    args = parser.parse_args()
    run_eval(args)