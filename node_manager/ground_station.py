from docker_client import DockerClient
from satellite_node import SatelliteNode
from subnet_allocator import ip2str, str2ip
from const_var import LATITUDE_KEY,LONGITUDE_KEY,HEIGHT_KEY,R_EARTH
import json
import math
import time
from loguru import logger
# hs add
from network_controller import ground_network_object_creation,get_vethes_of_bridge,ground_network_object_creation_app
from const_var import *
from global_var import ground_stations, networks_ground, networks
import redis
import time
import threading
from network_controller import get_network_key

# zwb add
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)

class GroundStation:
    DockerCli : DockerClient = None
    GroundStationCounter : int = 0
    def __init__(self,node_id: str, long: float,lat: float, cont_id: str, net_id: str) -> None:
        self.latitude = lat / 180 * math.pi
        self.longitude = long / 180 * math.pi
        self.node_id = node_id
        self.container_id = cont_id
        self.network_id = net_id
        self.connected_satellite_id = None
        self.connected_node_id = None
        self.handover_times = 0
        self.network_id_next = None
        self.gateway = None
        self.init_connect = False

        # self.switch_sat_node_cnt = 100

    
    def disconnect_satellite(self, sat_cont_id: str):
        if sat_cont_id is None or GroundStation.DockerCli is None :
            return
        GroundStation.DockerCli.disconnect_node(sat_cont_id, self.network_id)
        #hs add
        GroundStation.DockerCli.disconnect_node(self.container_id, self.network_id)
        #用新的network_id替换旧的network_id供下一次disconnect使用
        self.network_id = self.network_id_next
        #hs modify
        # self.connected_satellite_id = None

    def connect_satellite(self, sat_node_id:str, sat_cont_id: str):
        if GroundStation.DockerCli is None:
            return
        GroundStation.DockerCli.connect_node(sat_cont_id, self.network_id, "sat")
        #更新地面站连接的卫星容器id和卫星节点id
        self.connected_satellite_id = sat_cont_id
        self.connected_node_id = sat_node_id

    #hs add
    def add_default_route_to_old_sat(self, container_id_new: str, container_id_old: str):
        network_key = get_network_key(container_id_new, container_id_old)
        try:
            network_obj = networks[network_key]
        except KeyError:
            return
        eth_list = network_obj.eth_interface_list
        new_eth = ""
        old_eth = ""
        if container_id_new < container_id_old:
            new_eth = eth_list[0]
            old_eth = eth_list[1]
        elif container_id_new > container_id_old:
            new_eth = eth_list[1]
            old_eth = eth_list[0]
        # command_get_gateway = ["sh", "-c",
        #                     "ip a | grep %s | awk \'BEGIN{FS=\"inet \"}{print $2}\' | awk \'BEGIN{FS=\"/29\"}{print $1}\'" % new_eth]
        command_get_gateway = ["sh", "-c",
                               "ip a | grep %s | awk \'BEGIN{FS=\"inet \"}{print $2}\' | awk \'BEGIN{FS=\"/29\"}{print $1}\'" % new_eth]
        response_gateway = GroundStation.DockerCli.client.containers.get(container_id_new).exec_run(command_get_gateway)
        # response_new_eth_ip_address = GroundStation.DockerCli.client.containers.get(container_id_new).exec_run(
        #     command_get_gateway)
        new_eth_ip_address = response_gateway.output.decode('utf-8').split('\n')[-2]
        # print(f'old_eth: {old_eth}')
        # print(f'new_eth: {new_eth}')
        # print(f'new_eth_ip_address: {new_eth_ip_address}')
        command_gateway = ["ip", "route", "replace", "default", "via", new_eth_ip_address, "dev", old_eth]
        response_gateway = GroundStation.DockerCli.exec_cmd(container_id=container_id_old, cmd=command_gateway)

    def connect_satellite_for_switch(self, sat_node_id: str, sat_cont_id: str) -> str:
        if GroundStation.DockerCli is None:
            return
        #新建网络
        net_id, net_ip = GroundStation.DockerCli.create_network(self.node_id+"_"+str(self.handover_times))
        time.sleep(1)

        self.network_id_next = net_id
        ans_1 = ip2str(net_ip)
        logger.info(f'new_net_ip: {ans_1}, net_id: {net_id}')

        #把地面站和新卫星加入到新建网络
        # ------------------------------------------------------------------------
        
        GroundStation.DockerCli.connect_node(self.container_id, self.network_id_next, "conn")
        
        # command_eth = ["sh", "-c",
        #             "ip addr | grep \" eth\" | awk \'BEGIN{FS=\": \"}{print $2}\' | awk \'BEGIN{FS=\"@\"}{print $1}\' | sort"]
        command_eth = ["sh", "-c",
                    "ip addr | grep \" eth\" | awk \'BEGIN{FS=\": \"}{print $2}\' | awk \'BEGIN{FS=\"@\"}{print $1}\'"]
        # 获取地面站新接口
        response_ground = GroundStation.DockerCli.client.containers.get(self.container_id).exec_run(command_eth)
        # print(response_ground.output.decode('utf-8').split('\n'))
        # eth接口根据创建的顺序匹配得到，数组最后两个是空字符，最新创建的eth是倒数第三个，下同
        eth_grounds = response_ground.output.decode('utf-8').split('\n')
        if eth_grounds[-3] == "eth_cont":
            eth_ground = eth_grounds[-5]
        else:
            eth_ground = eth_grounds[-3]
        time.sleep(1)
        # eth_down_command = ["ifconfig", "%s" % eth_ground, "down"]
        eth_down_command = ["ip", "link", "set", "%s" % eth_ground, "down"]
        print(eth_down_command)
        GroundStation.DockerCli.exec_cmd(self.container_id, eth_down_command)
        time.sleep(1)

        GroundStation.DockerCli.connect_node(sat_cont_id, self.network_id_next, "sat")
        
        # eth_up_command = ["ifconfig", "%s" % eth_ground, "up"]
        eth_up_command = ["ip", "link", "set", "%s" % eth_ground, "up"]
        GroundStation.DockerCli.exec_cmd(self.container_id, eth_up_command)
        # -------------------------------------------------------------------------
        #获取新卫星eth
        response_sat = GroundStation.DockerCli.client.containers.get(sat_cont_id).exec_run(command_eth)
        eth_sat = response_sat.output.decode('utf-8').split('\n')[-3]
        #获取地面站网关
        command_get_gateway = ["sh", "-c",
                    "ip a | grep %s | awk \'BEGIN{FS=\"inet \"}{print $2}\' | awk \'BEGIN{FS=\"/29\"}{print $1}\'" % eth_sat]
        # print(command_get_gateway)
        response_gateway = GroundStation.DockerCli.client.containers.get(sat_cont_id).exec_run(command_get_gateway)
        new_gateway = response_gateway.output.decode('utf-8').split('\n')[-2]
        
        self.gateway = new_gateway
        #---------------------------------------------------
        #创建网络对象
        #---------------------------------------------------
        network_obj_mission = []
        network_obj_mission.append((net_id, self.container_id, sat_cont_id, self.node_id))
        ground_network_object_creation_app(network_obj_mission, GroundStation.DockerCli)
        #---------------------------------------------------
        self.connected_satellite_id = sat_cont_id
        self.connected_node_id = sat_node_id
        return eth_ground

    def switch_satellite(self, sat_node_id: str, sat_cont_id: str, distance: float, switch_cost: float):
        # hs add
        # ----------------------------------------------
        redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
        new_delay = int(distance / LIGHT_SPEED)
        # new_delay = 43

        # hs add
        network_obj = networks_ground[self.node_id]
        network_obj.update_delay_param(new_delay)

        old_br = network_obj.br_interface_name
        bool_switch = False
        # -----------------------------------------------
        if sat_cont_id == self.connected_satellite_id: 
            # hs add
            network_obj.update_info()
            return
        logger.info("%s switch from %s to %s delay %sms"%(self.node_id,self.connected_node_id,sat_node_id, new_delay))

        old_sat_cont_id = self.connected_satellite_id
        #hs add
        ground_eth = "eth1"
        if self.connected_satellite_id is None:
            self.connect_satellite(sat_node_id, sat_cont_id)
            network_obj.veth_interface_list = get_vethes_of_bridge(network_obj.br_interface_name, GroundStation.DockerCli,{}, self.container_id, sat_cont_id, 0)[0]
            network_obj.update_info()
        else:
            ground_eth = None
            for _ in range(10):
                try:
                    ground_eth = self.connect_satellite_for_switch(sat_node_id, sat_cont_id)
                    break
                except:
                    self.handover_times += 1    
            if ground_eth == None:
                logger.info("switch satellite failed due to connection failure")
                return   
            # 切换星地连接时，实时设置延迟，否则可能存在数据包的rtt为0
            # 切换到最新的卫星后，更新网络对象的延迟参数和veth接口列表，并更新网络对象的信息
            network_obj = networks_ground[self.node_id]
            network_obj.update_delay_param(new_delay)
            network_obj.veth_interface_list = get_vethes_of_bridge(network_obj.br_interface_name, GroundStation.DockerCli,{}, self.container_id, sat_cont_id, 0)[0]
            network_obj.update_info()
            bool_switch = True

        logger.info("connect success")
        time.sleep(1)
        #切换网关
        # 获取新网关与旧网关信息（假设旧网关通过原默认路由获取）
        new_gateway = self.gateway
        command_gateway = ["ip", "route", "replace", "default", "via", new_gateway, "dev", ground_eth]
        response_gateway = self.DockerCli.exec_cmd(container_id=self.container_id, cmd=command_gateway)
        # 获取旧网关 IP（从当前默认路由提取）
        # old_gateway_cmd = ["ip", "route", "show", "default"]
        # old_gateway_output = self.DockerCli.exec_cmd(container_id=self.container_id, cmd=old_gateway_cmd)
        # old_gateway = None
        # old_dev = None
        # if old_gateway_output:
        #     parts = old_gateway_output.strip().split()
        #     if "via" in parts:
        #         idx = parts.index("via")
        #         old_gateway = parts[idx + 1]
        #     if "dev" in parts:
        #         idx = parts.index("dev")
        #         old_dev = parts[idx + 1]

        # # 1. 先添加新路由作为备用（metric 200）
        # command_add_backup = ["ip", "route", "add", "default", "via", new_gateway, "dev", ground_eth, "metric", "200"]
        # self.DockerCli.exec_cmd(container_id=self.container_id, cmd=command_add_backup)
        # time.sleep(1)  # 等待路由表更新

        # # 2. 提升新路由为主用，降低旧路由优先级
        # command_promote_new = ["ip", "route", "change", "default", "via", new_gateway, "dev", ground_eth, "metric", "50"]
        # self.DockerCli.exec_cmd(container_id=self.container_id, cmd=command_promote_new)
        # if old_gateway and old_dev:
        #     command_demote_old = ["ip", "route", "change", "default", "via", old_gateway, "dev", old_dev, "metric", "100"]
        #     self.DockerCli.exec_cmd(container_id=self.container_id, cmd=command_demote_old)
        time.sleep(1)  # 给流量迁移留出缓冲时间
        if bool_switch:
            redis_conn.set('switch_satellite', 'True')
            redis_conn.set('switch_ground', self.node_id)

        logger.info(f"switch gateway success (smooth handover) switch_satellite={redis_conn.get('switch_satellite')}")
        # 3. 断开旧卫星连接
        self.disconnect_satellite(old_sat_cont_id)
        logger.info("disconnect success")

        # # 4. 最终可再调整新路由 metric（如改为 100，与常规一致）
        # command_final_metric = ["ip", "route", "change", "default", "via", new_gateway, "dev", ground_eth, "metric", "100"]
        # self.DockerCli.exec_cmd(container_id=self.container_id, cmd=command_final_metric)

        logger.info("switch gateway success")

        self.handover_times += 1
        
        if bool_switch:
            get_br_status_command = ' '.join(["sudo", "ip", "link", "delete", old_br])
            os.popen(get_br_status_command).read()
            if self.handover_times > 9:
                old_net_id = f"{self.node_id}_{self.handover_times - 9}"
                del_network_command = 'sudo docker network rm %s' % old_net_id
                os.popen(del_network_command).read()

        logger.info("switch satellite success")
        handover_time = time.time()
        redis_conn.rpush('handover_time',handover_time)

def distance(position_data: dict, ground: GroundStation) -> float:
    z1 = (position_data[HEIGHT_KEY]+R_EARTH) * math.sin(position_data[LATITUDE_KEY])
    base1 = (position_data[HEIGHT_KEY]+R_EARTH) * math.cos(position_data[LATITUDE_KEY])
    x1 = base1 * math.cos(position_data[LONGITUDE_KEY])
    y1 = base1 * math.sin(position_data[LONGITUDE_KEY])
    z2 = R_EARTH * math.sin(ground.latitude)
    base2 = R_EARTH * math.cos(ground.latitude)
    x2 = base2 * math.cos(ground.longitude)
    y2 = base2 * math.sin(ground.longitude)
    # hs add
    # ------------------
    # print('卫星高度：%f' % position_data[HEIGHT_KEY])
    # --------------------
    return math.sqrt((x1-x2)**2+(y1-y2)**2+(z1-z2)**2)


from concurrent.futures import ThreadPoolExecutor, as_completed
import subprocess
import sys
import re

def container_route_to_target(container_name, target_route):
    try:
        cmd = ['docker', 'exec', container_name, 'ip', '-4', 'route', 'show']
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        if target_route in result.stdout:
            return True
        else:
            return False
    except:
        return False
    
import ipaddress
def containers_has_route_to_ground(ground, satellites):
    cmd = ['docker', 'exec', ground, 'ip', '-4', 'addr', 'show', 'eth2']
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    # eth2接口是固定不变的
    ground_ip_cidr = re.search(r'inet (\d+\.\d+\.\d+\.\d+/\d+) ', result.stdout).group(1)
    ground_ip_mask = str(ipaddress.IPv4Network(ground_ip_cidr, strict=False).network_address)

    results = {}
    with ThreadPoolExecutor(max_workers=len(satellites)) as executor:
        future_to_name = {
            executor.submit(container_route_to_target, name, ground_ip_mask): name
            for name in satellites
        }
        for future in as_completed(future_to_name):
            name = future_to_name[future]
            route_ground = future.result()
            # 查看容器内的路由表，判断是否有到达地面站网关的路由
            results[name] = route_ground 

    return results
    
def ground_select(satellites: list,position_data: dict,grounds: list,switch_cost: float):
    # logger.info("Enter ground daemon.")
    connections = {}
    ground_sat = {}
    # sat_node_ids = [sat.node_id for sat in satellites]
    # ground_name = grounds[0].node_id
    # if grounds[0].connected_satellite_id is not None:
    #     connect_ground_with_sat = containers_has_route_to_ground(ground_name, sat_node_ids)
    # else:
    #     connect_ground_with_sat = {sat.node_id: True for sat in satellites}
    # print(f"connect_ground_with_sat: {connect_ground_with_sat}")
    for i, ground in enumerate(grounds):
        if ground.connected_satellite_id is None:
            shortest_id = None
            shortest_dis = math.inf
            shortest_cont = None
        else:
            shortest_id = ground.connected_node_id
            shortest_cont = ground.connected_satellite_id
            shortest_dis = distance(position_data[shortest_id],ground)
        
        for sat in satellites:
            # 选择切换节点时，需要保证切换前能够正常通信，否则将会导致地面站连接断开
            # if connect_ground_with_sat[sat.node_id] == False:
            #     continue
            new_distance = distance(position_data[sat.node_id],ground)
            # loggedr.info("%s new %f old: %f"%(sat.node_id,new_distance,shortest_dis))
            if new_distance < shortest_dis:
                shortest_id = sat.node_id
                shortest_cont = sat.container_id
                shortest_dis = new_distance
        ground.switch_satellite(shortest_id,shortest_cont,shortest_dis,switch_cost)
        ground_sat[ground.node_id] = ground.connected_satellite_id
        connections[ground.node_id] = shortest_id
    redis_conn.hset('ground_satellite_mapping', mapping=ground_sat)
    return connections

def create_station_from_json(docker_client : DockerClient, path: str):
    grounds = {}
    # hs add
    # -------------------------
    network_object_mission = []
    # -------------------------
    json_config = open(path,"r")
    config_bytes = json_config.read()
    ground_list = json.loads(config_bytes)
    for ground in ground_list:
        # hs modify
        new_ground,network_obj_mission = create_ground_station(docker_client,ground[LONGITUDE_KEY],ground[LATITUDE_KEY])
        network_object_mission.append((network_obj_mission[0],network_obj_mission[1],"1",network_obj_mission[2]))
        grounds[new_ground.node_id] = {
            "lat": new_ground.latitude,
            "long": new_ground.longitude
        }
    # print(network_object_mission)
    # update function
    ground_network_object_creation_app(network_object_mission, docker_client)
    return grounds

def create_ground_station(docker_client : DockerClient, long: float, lat: float):
    if GroundStation.DockerCli is None :
        GroundStation.DockerCli = docker_client
    # hs add
    if len(ground_stations) == 0:
        GroundStation.GroundStationCounter = 0

    ground_id = "ground_" + str(GroundStation.GroundStationCounter)
    GroundStation.GroundStationCounter += 1
    container_id = docker_client.create_ground_container(ground_id)
    net_id, net_ip = docker_client.create_network(ground_id)
    # hs add
    # --------------------------------------
    network_obj_mission=[]
    network_obj_mission.append(net_id)
    network_obj_mission.append(container_id)
    # --------------------------------------
    docker_client.connect_node(container_id,net_id,"conn")
    new_station = GroundStation(ground_id, long, lat, container_id, net_id)
    ground_stations.append(new_station)
    # docker_client.exec_cmd(container_id=container_id, cmd=[
    #     "ip" "route" "del" "default" "via" "172.17.0.1" "dev" "eth0 && ip route add default via 172.17.0.1 dev eth0 metric 500"])
    command_set_default = ["ip", "route", "replace", "default", "via", ip2str(net_ip+3), "dev", "eth1"]
    # docker_client.exec_cmd(container_id=container_id,cmd=["ip","route","add","default","via",ip2str(net_ip+3)])
    docker_client.client.containers.get(container_id).exec_run(command_set_default)
    # hs modify
    return new_station,network_obj_mission

# zwb add 主动添加链路损坏
def flap_direct_satellite_interfaces(sat_cont, link_info):
    """按顺序对直接连接的卫星容器执行 eth1、eth2、eth3 的 down/up。

    - eth1 down
    - 5s later eth1 up
    - 10s later eth2 down
    - 5s later eth2 up
    - 10s later eth3 down
    - 5s later eth3 up
    """
    if sat_cont is None:
        return
    redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)
    time.sleep(35)  # 等待连接稳定
    cmd = f"docker exec {sat_cont} ip -o -4 addr show"
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)

    for idx, iface in enumerate(("eth1", "eth2", "eth3")):
        pattern = rf'\b{iface}\b\s+inet (\d+\.\d+\.\d+\.\d+)/'
        match = re.search(pattern, result.stdout)
        if match is None:
            logger.warning(f"Interface {iface} not found in container {sat_cont}")
        ip = match.group(1) if match else None

        if ip not in link_info:
            logger.warning(f"IP {ip} of interface {iface} not in link_info for container {sat_cont}")
            continue
        if "173" in ip:
            continue  # 跳过与地面站连接的接口
        try:
            down_cmd = ["ip", "link", "set", iface, "down"]
            redis_conn.set('switch_satellite', 'True')
            GroundStation.DockerCli.exec_cmd(container_id=sat_cont, cmd=down_cmd)
        except Exception:
            pass
        time.sleep(10)

        try:
            up_cmd = ["ip", "link", "set", iface, "up"]
            redis_conn.set('switch_satellite', 'True')
            GroundStation.DockerCli.exec_cmd(container_id=sat_cont, cmd=up_cmd)
        except Exception:
            pass

        break

# import threading
# zwb add 主动添加链路损坏
def flap_direct_satellite_interfaces_by_container(container_name: str, ground, rec, sat_id = None):
    if sat_id is None:
        ground_sat = redis_conn.hgetall('ground_satellite_mapping')
        sat_cont = ground_sat.get(container_name.encode('utf-8'), None)
        sat_cont = sat_cont.decode('utf-8')
    else:
        result = subprocess.run(
            ["docker", "ps", "-aqf", f"name={sat_id}"],
            capture_output=True,
            text=True,
            check=True
        )
        sat_cont = result.stdout.strip()
    
    if sat_cont is None:
        logger.warning(f"Ground station not found: {container_name}")
        return False
    logger.info(f'connected_satellite_id: {sat_cont}')
    cmd = f"docker exec {rec} ip -o -4 addr show dev eth1"
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    output = result.stdout
    match = re.search(r'inet (\d+\.\d+\.\d+\.\d+)/', output)
    rec_ip = match.group(1) if match else None
    if rec_ip is None:
        return False
    if ground == "":
        traceroute = ["traceroute", "-n", "-w", "1", "-q", "1", rec_ip]
    else:
        traceroute = ['docker', 'exec', ground, 'traceroute', '-n', '-w', '1', '-q', '1', rec_ip]

    result = subprocess.run(traceroute, capture_output=True, text=True)
    link_info = result.stdout
    # 创建并启动后台线程执行 flap 操作，防止阻塞
    thread = threading.Thread(target=flap_direct_satellite_interfaces, args=(sat_cont, link_info,), daemon=True)
    thread.start()
    logger.info(f"Started flap_direct_satellite_interfaces thread for container {container_name}")
    return True


# hs add
def create_ground_station_app(docker_client : DockerClient, long: float, lat: float , index: int):
    if GroundStation.DockerCli is None :
        GroundStation.DockerCli = docker_client
    # hs add
    # if len(ground_stations) == 0:
    #     GroundStation.GroundStationCounter = 0

    ground_id = "ground_" + str(index)
    # GroundStation.GroundStationCounter += 1
    container_id = docker_client.create_ground_container(ground_id)
    # output info ie lat, long
    net_id, net_ip = docker_client.create_network(ground_id)
    # hs add
    # --------------------------------------
    network_obj_mission=[]
    network_obj_mission.append(net_id)
    network_obj_mission.append(container_id)
    network_obj_mission.append(ground_id)
    # --------------------------------------
    docker_client.connect_node(container_id,net_id,"conn")
    print(lat)
    print(long)
    new_station = GroundStation(ground_id, long, lat, container_id, net_id)
    ground_stations.append(new_station)
    # docker_client.exec_cmd(container_id=container_id, cmd=["ip","route","del","default","via","172.17.0.1","dev","eth0"])
    # docker_client.exec_cmd(container_id=container_id,cmd=["ip","route","replace","default","gw",ip2str(net_ip+2)])
    docker_client.exec_cmd(container_id=container_id, cmd=["ip", "route", "del", "default", "via", "172.17.0.1", "dev", "eth0"])
    docker_client.exec_cmd(container_id=container_id, cmd=["route", "add", "default", "gw", ip2str(net_ip + 2)])
    # hs modify
    return new_station,network_obj_mission

# hs add
def create_station_from_json_app(docker_client : DockerClient, path: str, create_list:list):
    grounds = {}
    # hs add
    # -------------------------
    network_object_mission = []
    # -------------------------
    json_config = open(path, "r")
    config_bytes = json_config.read()
    ground_list = json.loads(config_bytes)
    # print(ground_list)
    create_ground_station_list = []

    for index in create_list:
        ground_obj = {
            "index":index,
            "obj":ground_list[index]
        }
        create_ground_station_list.append(ground_obj)

    for ground in create_ground_station_list:
        index = ground['index']
        obj = ground['obj']
        # hs modify
        new_ground, network_obj_mission = create_ground_station_app(docker_client, obj[LONGITUDE_KEY_APP],
                                                                obj[LATITUDE_KEY_APP], index)
        network_object_mission.append((network_obj_mission[0], network_obj_mission[1], "1", network_obj_mission[2]))
        grounds[new_ground.node_id] = {
            "lat": new_ground.latitude,
            "long": new_ground.longitude
        }
    # print(network_object_mission)
    ground_network_object_creation_app(network_object_mission, docker_client)

    return grounds