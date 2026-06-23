#!/usr/bin/env python3
import subprocess
import sys
import os
import re
def get_host_veths(container_name):
    """
    返回容器在宿主机上对应的所有 veth 接口名列表。
    如果容器不存在或无法获取，抛出异常。
    """
    # 1. 获取容器 PID
    try:
        result = subprocess.run(
            ['docker', 'inspect', '-f', '{{.State.Pid}}', container_name],
            capture_output=True, text=True, check=True
        )
        pid = result.stdout.strip()
        if not pid:
            raise ValueError(f"容器 {container_name} 可能未运行")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"无法获取容器 PID: {e.stderr}")

    # 2. 进入容器网络命名空间，获取接口列表（需要 sudo）
    try:
        nsenter_cmd = ['sudo', 'nsenter', '-t', pid, '-n', 'ip', '-o', 'link', 'show']
        result = subprocess.run(nsenter_cmd, capture_output=True, text=True, check=True)
        container_lines = result.stdout.strip().split('\n')
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"nsenter 失败: {e.stderr}")

    # 3. 解析容器接口，提取对端索引（@if 后面的数字）
    peer_indices = []
    for line in container_lines:
        if 'lo:' in line:
            continue  # 忽略回环接口
        # 匹配形如 "3: eth0@if7:" 的行
        match = re.search(r'\d+:\s+[^@]+@if(\d+):', line)
        if match:
            peer_indices.append(match.group(1))
        # 如果没有 @if，说明不是 veth 类型，忽略

    if not peer_indices:
        return []  # 没有找到任何 veth 对端

    # 4. 获取宿主机所有接口的索引到名称映射
    try:
        result = subprocess.run(['ip', '-o', 'link'], capture_output=True, text=True, check=True)
        host_lines = result.stdout.strip().split('\n')
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"获取宿主机接口失败: {e.stderr}")

    host_iface_map = {}
    for line in host_lines:
        # 格式: "1: lo: <LOOPBACK,UP,LOWER_UP> ..."
        # 提取索引和接口名（去掉 @ 后缀）
        parts = line.split(': ', 1)
        if len(parts) < 2:
            continue
        idx = parts[0].strip()
        rest = parts[1]
        # 接口名可能带 @，如 vethabc@if7
        iface_name = rest.split('@', 1)[0] if '@' in rest else rest.split(':', 1)[0]
        host_iface_map[idx] = iface_name
    # 5. 根据对端索引查找宿主机接口名
    host_veths = []
    for idx in peer_indices:
        if idx in host_iface_map:
            host_veths.append(host_iface_map[idx])
            result = subprocess.run(['tc', '-s', 'qdisc', 'show', 'dev', host_iface_map[idx]], capture_output=True, text=True, check=True)
            # 检查接口信息中是否包含 "tbf master"，如果包含说明该接口被流量控制器管理，返回该接口名
            if 'qdisc tbf' in result.stdout and 'delay' not in result.stdout:
                return host_iface_map[idx]
    return None


def get_bridge_for_veth(veth):
    """返回 veth 接口所属的网桥名称"""
    master_path = f"/sys/class/net/{veth}/master"
    if os.path.exists(master_path):
        return os.path.basename(os.readlink(master_path))
    return None

def get_veths_on_bridge(bridge):
    """返回指定网桥上挂载的所有 veth 接口列表"""
    brif_path = f"/sys/class/net/{bridge}/brif"
    if not os.path.exists(brif_path):
        return []
    return [iface for iface in os.listdir(brif_path) if iface.startswith('veth')]

def get_vethes_of_bridge(container_name):
    veth = get_host_veths(container_name)
    bridge = get_bridge_for_veth(veth)
    if not bridge:
        return []
    veth_list = get_veths_on_bridge(bridge)
    veth_list.append(bridge)  # 将网桥本身也加入列表
    print(veth_list)
    return veth_list

if __name__ == "__main__":
    get_vethes_of_bridge('ground_1')