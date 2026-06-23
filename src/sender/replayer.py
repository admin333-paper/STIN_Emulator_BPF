from asyncio.log import logger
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
import subprocess

REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
MAX_CWND = 20000
MIN_CWND = 10
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
from datetime import datetime
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from draw_figure.draw import *
class create_tcp_link:
    def __init__(self):
        self.base_path = os.path.dirname(os.path.abspath(__file__))
        self.parent_path = os.path.dirname(self.base_path )
        self.streaming_type = "longlive"
        self.algo = "bbr"
        self.target_ip = None
        self.env = ""
        self.port = 9999
        self.user = os.environ.get('SUDO_USER')

    def init_receiver(self, container_name, sender_ip):
        cmd = f"docker cp {os.path.join(self.parent_path, 'receiver')}/.  {container_name}:/"
        os.popen(cmd)
        time.sleep(1)
        cmd = f"docker exec {container_name} ip -4 -o addr show eth1 2>/dev/null | awk '{{print $4}}' | cut -d/ -f1"
        target_ip = os.popen(cmd).read().split('\n')[0]
        cmd = f"docker exec -d {container_name} bash /receiver.sh {self.streaming_type} {self.port} {sender_ip}"
        print(cmd)
        subprocess.run(cmd, shell=True)
        return target_ip

    def init_remote_sender(self, container_name, receivers):
        folder_path = os.path.join(self.parent_path, 'sender')
        entries = os.listdir(folder_path)
        for entry in entries:
            if 'draw_figure' in entry or 'experiment' in entry or 'mod_ko' in entry:
                continue
            cmd = f"docker cp {folder_path}/{entry}  {container_name}:/"
            os.popen(cmd)
        time.sleep(1)

        cmd = f"docker exec -u root {container_name} nohup python3 /probe_performance_bpf.py {self.port} {self.algo} {self.env}"
        for rec in receivers:
            target_container = f"user_{rec}"
            host_cmd = f"docker exec {target_container} ip -4 -o addr show eth1 2>/dev/null | awk '{{print $4}}' | cut -d/ -f1"
            HOST = os.popen(host_cmd).read().split('\n')[0]
            cmd = f"{cmd} {HOST}"
        print(cmd)
        subprocess.run(cmd, shell=True)

    def init_local_sender(self, receivers):

        # target_container, num_flow
        # cmd = f"docker exec {target_container} ip -4 -o addr show eth1 2>/dev/null | awk '{{print $4}}' | cut -d/ -f1"
        # target_ip = os.popen(cmd).read().split('\n')[0]
        # {target_ip} 
        path_to_file = os.path.join(self.base_path, "probe_performance_sender.py")
        # cmd = f"sudo -u {self.user} nohup python3 {path_to_file} {target_ip} {self.port} {num_flow} {self.algo} {self.env} > output_{num_flow}.log"
        cmd = f"sudo -u {self.user} nohup python3 {path_to_file} {self.port} {self.algo} {self.env}"

        for rec in receivers:
            target_container = f"user_{rec}"
            host_cmd = f"docker exec {target_container} ip -4 -o addr show eth1 2>/dev/null | awk '{{print $4}}' | cut -d/ -f1"
            HOST = os.popen(host_cmd).read().split('\n')[0]
            cmd = f"{cmd} {HOST}"
        print(cmd)
        subprocess.run(cmd, shell=True)
        # self.draw_figure(num_flow, title)

    def get_interface_by_route(self, target_ip):
        """
        根据目标IP地址，从路由表获取对应的网络接口
        返回 (接口名, 网关) 元组
        """
        try:
            # 执行 ip route get 命令
            cmd = f"ip route get {target_ip}"
            result = os.popen(cmd).read().split(' ')
            
            # 解析输出，格式通常为：
            # 172.17.0.2 dev docker0 src 172.17.0.1 uid 1000 
            # 或者
            # 8.8.8.8 via 192.168.1.1 dev eth0 src 192.168.1.100 uid 1000
            
            # 查找 dev 后面的接口名
            parts = result
            for i, part in enumerate(parts):
                if part == "dev" and i + 1 < len(parts):
                    interface = parts[i + 1]
                    # 如果有via，则获取网关
                    gateway = None
                    for j, p in enumerate(parts):
                        if p == "via" and j + 1 < len(parts):
                            gateway = parts[j + 1]
                            break
                    return interface, gateway
            
            return None, None
        except Exception as e:
            print(f"获取路由接口失败: {e}")
            return None, None

    # 第一跳路由到特定的地面站(本地)
    def set_route_to_ground(self, ground_ip, user):
        cmd = f"docker exec {user} ip -4 -o addr show eth1 2>/dev/null | awk \'{{print $4}}\'"
        try:
            u_ip, u_cidr = os.popen(cmd).read().split('/')
        except:
            print(f"{user}的ip读取失败")
            return None, None
        # dev, _ = self.get_interface_by_route(u_ip)
        u_cidr = eval(u_cidr)
        ips = u_ip.split('.')
        if u_cidr > 24:
            ips[3] = str(0xFF << (32 - u_cidr) & eval(ips[3]))
        elif u_cidr > 16:
            ips[2] = str(0xFF << (24 - u_cidr) & eval(ips[2]))
            ips[3] = '0'
        elif u_cidr > 8:
            ips[1] = str(0xFF << (16 - u_cidr) & eval(ips[1]))
            ips[2] = '0'
            ips[3] = '0'
        mask_ip = '.'.join(ips)
     
        cmd = f"sudo ip route del {mask_ip}/{u_cidr}"
        print(f"删除与目的地址的直接路由：{cmd}")
        subprocess.run(cmd, shell=True)

        # cmd = f"docker exec {ground} ip -4 -o addr show eth2 2>/dev/null | awk '{{print $4}}'"
        # g_ip, g_cidr = os.popen(cmd).read().split('/')   

        # 宿主机到容器
        cmd = f"sudo ip route add {mask_ip}/{u_cidr} via {ground_ip}"
        print(f"与目的地址的路由设置为地面站：{cmd}")
        subprocess.run(cmd, shell=True)

        # 容器到宿主机，
        # host_ip = os.popen("ip -4 addr show docker0 | grep -oP '(?<=inet\s)\d+(\.\d+){3}'").read().split('\n')[0]
        # cmd = f"docker exec {ground}  ip route add {host_ip}/32 dev eth2"
        # print(f"地面站通过特定网桥路由到宿主机：{cmd}")
        # subprocess.run(cmd, shell=True)

        # 容器路由到宿主机
        # cmd = f"docker exec {ground} ip route add 192.168.183.0/24 dev eth2"
        # subprocess.run(cmd, shell=True)
        print("数据包的转发路径为：发送方->地面站->星链->地面站->接收方")
        return u_ip, u_cidr

    # 设置直接到容器的路由，用于复现trace
    def set_route_to_target(self, user):
        cmd = f"docker exec {user} ip -4 -o addr show eth1 2>/dev/null | awk \'{{print $4}}\'"
        u_ip, u_cidr = os.popen(cmd).read().split('/')
        # dev, _ = self.get_interface_by_route(u_ip)
        u_cidr = eval(u_cidr)
        ips = u_ip.split('.')
        if u_cidr > 24:
            ips[3] = str(0xFF << (32 - u_cidr) & eval(ips[3]))
        elif u_cidr > 16:
            ips[2] = str(0xFF << (24 - u_cidr) & eval(ips[2]))
            ips[3] = '0'
        elif u_cidr > 8:
            ips[1] = str(0xFF << (16 - u_cidr) & eval(ips[1]))
            ips[2] = '0'
            ips[3] = '0'
        mask_ip = '.'.join(ips)
        ips[3] = str(eval(ips[3]) + 1)
        s_ip = '.'.join(ips)
        cmd = f"sudo ip route del {mask_ip}/{u_cidr}"
        print(f"删除与目的地址的直接路由：{cmd}")
        subprocess.run(cmd, shell=True)

        cmd = f"sudo ip route add {mask_ip}/{u_cidr} via {s_ip}"
        print(f"与目的地址的路由设置为地面站：{cmd}")
        subprocess.run(cmd, shell=True)
        print("数据包的发送路径：发送方->接收方")

        return u_ip, u_cidr


def get_vethes_of_bridge(interface_name: str, pid_dict:dict, container_id1: str, container_id2: str, flag: int) -> list:
    command = "ip l | " \
              "grep -e \"veth\" | " \
              "grep \"%s\" | " \
              "awk \'BEGIN{FS=\": \"}{print $2}\' | " \
              "awk \'BEGIN{FS=\"@\"}{print $1\"\\n\"$2}\'" % interface_name
    veth_and_eth_list_str = os.popen(command).read()

    veth_and_eth_list = veth_and_eth_list_str.split("\n")[:-1]
    return_veth_and_eth_list = []
    veth_list = []
    ifindex_list = []
    eth_list = []
    inner_eth_dict = {}
    for i in range(len(veth_and_eth_list)):
        if i % 2 == 0:
            veth_list.append(veth_and_eth_list[i])
        else:
            ifindex_list.append(veth_and_eth_list[i])
    # logger.info(ifindex_list)
    if flag == 0 or len(ifindex_list) == 1:
        pass
    else:
        source_container_ifindex = int(float(ifindex_list[0][2:]))
        target_container_ifindex = int(float(ifindex_list[1][2:]))
        #new add
        container_id_list = [container_id1, container_id2]
        ifindex_list = [source_container_ifindex, target_container_ifindex]
        for container_id in container_id_list:
            for ifindex in ifindex_list:
                container_pid = pid_dict[container_id]
                netns_path = f'/proc/{container_pid}/ns/net'
                # get_eth_command = ["nsenter", "--net=%s" % netns_path, "ip l | grep \"%d: \" | awk \'BEGIN{FS=\": \"}{print $2}\' | awk \'BEGIN{FS=\"@\"}{print $1}\'" % ifindex]
                get_eth_command = "nsenter --net=%s \
                                   ip l | grep \"%d: \" | awk \'BEGIN{FS=\": \"}{print $2}\' | awk \'BEGIN{FS=\"@\"}{print $1}\'" % (netns_path, ifindex)
                # response = docker_client.client.containers.get(container_id).exec_run(get_eth_command)
                response = os.popen(get_eth_command).read()
                eth_name = response.split('\n')[0]


                if eth_name == '':
                    continue
                else:
                    inner_eth_dict[container_id] = eth_name
                    break

    return_veth_and_eth_list.append(veth_list)
    # return_veth_and_eth_list.append(eth_list)
    return_veth_and_eth_list.append([])
    return_veth_and_eth_list.append(inner_eth_dict)
    return return_veth_and_eth_list

# 设置链路带宽和延迟和路由切换
class Replayer: 
    def __init__(self):
        self.bandwidths = [200]
        self.delays = [[100, 0]]
        self.random_loss = [0]
        self.queue_length = [100]
        self.durations = [120]
        self.base_path = os.path.dirname(os.path.abspath(__file__))

    # def init_network(self):
    #     gp_path = os.path.dirname(os.path.dirname(self.base_path ))
    #     cmd = f"nohup sudo python3 {os.path.join(gp_path, 'node_manager', 'app.py')} &"
    #     subprocess.run(cmd, shell=True)
    def get_interface_by_route(self, target_ip, container_name=None):
        """
        根据目标IP地址，从路由表获取对应的网络接口
        返回 (接口名, 网关) 元组
        """
        try:
            # 执行 ip route get 命令
            if container_name == None:
                cmd = f"ip route get {target_ip}"
            else:
                cmd = f"docker exec {container_name} ip route get {target_ip}"
            result = os.popen(cmd).read().split(' ')
            # 查找 dev 后面的接口名
            parts = result
            for i, part in enumerate(parts):
                if part == "dev" and i + 1 < len(parts):
                    interface = parts[i + 1]
                    # 如果有via，则获取网关
                    gateway = None
                    for j, p in enumerate(parts):
                        if p == "via" and j + 1 < len(parts):
                            gateway = parts[j + 1]
                            break
                    return interface, gateway
            
            return None, None
        except Exception as e:
            print(f"获取路由接口失败: {e}")
            return None, None



    def init_params(self, trace):
        self.bandwidths = trace['bandwidth']
        self.delays = trace['delay']
        self.random_loss = trace['loss']
        self.queue_length = trace['queue']
        self.durations = trace['duration']

    def reset_params(self):
        self.bandwidths = [200]
        self.delays = [[100, 0]]
        self.random_loss = [0]
        self.queue_length = [100]
        self.durations = [120]

    def set_ground_network(self, network_obj):
        redis_conn.set('stop_trans_flag', 'False')
        for i, duration in enumerate(self.durations):
            loss, delay, jitter, bandwidth = None, None, None, None
            if len(self.random_loss) > 0:
                loss = str(self.random_loss[min(i, len(self.random_loss)-1)])
            if len(self.delays) > 0:
                delay = self.delays[min(i, len(self.delays)-1)][0]
                jitter = self.delays[min(i, len(self.delays)-1)][1]
            if len(self.bandwidths) > 0:
                bandwidth = str(125 * self.bandwidths[min(i, len(self.bandwidths)-1)])
            
            network_obj.update_all_param(bandwidth, delay, jitter, loss)
            if bandwidth:
                redis_conn.set('bw_current_max', int(bandwidth) / 125)
            logger.info(f"网络设置： 带宽: {bandwidth}kbps, 延迟: {delay}ms, 抖动: {jitter}ms, 丢包率: {loss}, 时间间隔: {duration}")
            for _ in range(duration):
                time.sleep(1)
                if redis_conn.get('stop_trans_flag') == b'True':
                    break
            if redis_conn.get('stop_trans_flag') == b'True':
                break

        redis_conn.set('stop_trans_flag', 'True')

    # 设置网络接口的配置
    def set_network(self, dev, container_name = None):
        print(dev)
        redis_conn.set('stop_trans_flag', 'False')
        docker_exec = ''
        # 接口都是主机上存在的，因此不需要这步操作
        # if container_name != None:
        #     docker_exec = f'docker exec -u root {container_name}'
        if dev == None:
            time.sleep(sum(self.durations))
            redis_conn.set('stop_trans_flag', 'True')
            logger.info("trace回放结束")
            return
        check_cmd = f"sudo {docker_exec} tc qdisc show dev {dev[0]} | grep -q 'tbf'"
        
        result = subprocess.run(check_cmd, shell=True, capture_output=False)

        # for veth in dev:
        #     if result.returncode == 0:
        #         cmd_netem = f"sudo {docker_exec} tc qdisc del dev {veth} parent 1:0 handle 2:0 netem"
        #         exec_res = os.popen(cmd_netem).read()

        bw = None
        for i, duration in enumerate(self.durations):
            set_netem = False
            # 使用 shell=True，并捕获返回码
            # 设置带宽
            if i < len(self.bandwidths):   
                bw = self.bandwidths[i]
                for veth in dev:
                    # if result.returncode != 0:
                    #     command = "sudo %s tc  qdisc add dev %s root handle 1:0 tbf rate %dMbit burst %dMbit limit %dMbit" % (
                    #     docker_exec, veth, int(bw), 5, int(bw))
                    # else:
                    command = "sudo %s tc qdisc replace dev %s root handle 1:0 tbf rate %dMbit burst %dMbit latency 100ms" % (
                    docker_exec, veth, int(bw), 5)
                    print(command)
                    exec_res = os.popen(command).read()
                redis_conn.set('bw_current_max', bw)
            
            cmd = ""

            if len(self.delays) > 0:
                if i < len(self.delays):
                    [delay, jitter] = self.delays[i]
                else:
                    [delay, jitter] = self.delays[-1]
                cmd = f"{cmd} delay {delay}ms {jitter}ms"
                set_netem = True

            if len(self.random_loss) > 0:
                if i < len(self.random_loss):
                    loss = self.random_loss[i]
                else:
                    loss = self.random_loss[-1]
                cmd = f"{cmd} loss {loss * 100}%"
                set_netem = True
            if set_netem:
                if len(self.queue_length) > 0:
                    if i < len(self.queue_length):
                        queue = self.queue_length[i]
                    else:
                        queue = self.queue_length[-1]
                else:
                    queue = 1000000
                for veth in dev:
                    # if result.returncode != 0:
                    #     cmd_netem = f"sudo {docker_exec} tc qdisc add dev {veth} parent 1:0 handle 2:0 netem {cmd}"
                    # else:
                    cmd_netem = f"sudo {docker_exec} tc qdisc replace dev {veth} parent 1:0 handle 2:0 netem {cmd}"
                    exec_res = os.popen(cmd_netem).read()

                    cmd_queue = f"sudo {docker_exec} tc qdisc replace dev {veth} parent 2:0 handle 10:0 bfifo limit {queue}"
                    exec_res = os.popen(cmd_queue).read()

            logger.info(f"网络设置： {cmd} 时间间隔: {duration}, {redis_conn.get('stop_trans_flag')}")
            for _ in range(duration):
                time.sleep(1)
                if redis_conn.get('stop_trans_flag') == b'True':
                    break
            if redis_conn.get('stop_trans_flag') == b'True':
                break
        redis_conn.set('stop_trans_flag', 'True')
        for veth in dev:
            cmd = f"sudo {docker_exec} tc qdisc replace dev {veth} parent 1:0 handle 2:0 netem limit 1000"
            os.popen(cmd).read()
        logger.info("trace回放结束")

def draw_figure(keys, labels, title):
    while True:
        time.sleep(5)
        if redis_conn.get('stop_trans_flag') == b'True':
            now = datetime.now()
            folder_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), f'draw_figure/{now.date()}')
            if not os.path.exists(folder_path):
                os.makedirs(folder_path)
                logger.info(f"文件夹 '{folder_path}' 已创建")
            else:
                logger.info(f"文件夹 '{folder_path}' 已存在")
            # f"{ALGO}_{PAIR}_{ENV}"
            draw_one_plot(redis_conn, keys, labels, title, folder_path)
            break

if __name__ == "__main__":
    ctl = create_tcp_link()
    player = Replayer()
    # 路由设置测试
    ctl.target_ip, _ = ctl.set_route_to_ground('ground_1', 'user_0')
    print(player.get_interface_by_route(ctl.target_ip))
    ctl.set_route_to_target('user_0')
    print(player.get_interface_by_route(ctl.target_ip))