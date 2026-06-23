import multiprocessing
import os.path
import time
from ctypes import c_bool
from multiprocessing import Process
from loguru import logger
from config_monitor import init_monitor, connect_monitor, set_monitor, set_monitor_app
from const_var import *
from constellation_creator import constellation_creator
from data_updater import DataUpdater
from docker_client import DockerClient
from position_broadcaster import position_broadcaster, position_broadcaster_app
from satellite_config import Config
from tle_generator import generate_tle
from delete_containers_and_networks import delete_containers_with_multiple_processes, \
    delete_networks_with_multiple_processes
from network_controller import update_network_delay_with_multi_process
from global_var import networks, connect_order_map, satellite_map,reinit_global_var
from ground_station import create_station_from_json, create_station_from_json_app

from delete_contain_and_network import cleanup_all_containers, cleanup_unused_networks


def get_user_input(stop_process_state_tmp, docker_client: DockerClient):
    while True:
        user_input = input("Please input the command(exit to quit): ")
        if user_input == "exit":
            stop_process_state_tmp.value = True
            logger.warning("start to stop and kill the process!")
            time.sleep(20)
            logger.warning("start to stop and kill the constellation!")
            # os.system("bash stop_and_kill_monitor.sh")
            start_time = time.time()
            delete_containers_with_multiple_processes(docker_client, SUBMISSION_SIZE_FOR_DELETE_CONTAINER)
            delete_networks_with_multiple_processes(docker_client, SUBMISSION_SIZE_FOR_DELETE_NETWORK)
            os.system("bash stop_and_kill_constellation.sh")
            os.system("systemctl restart NetworkManager")
            logger.info("start to clean configuration")
            os.system("bash clean_configuration.sh")
            logger.info("clean configuration done!")
            logger.success("constellation clean process done!")
            end_time = time.time()
            logger.info(f"constellation destroy time cost: {end_time - start_time} s")
            break
        else:
            print("Please input the right command!")

if __name__ == "__main__":
    # 运行清理
    # initial env
    cleanup_all_containers()
    cleanup_unused_networks()
    
    reinit_global_var()
    # the share bool value
    stop_process_state = multiprocessing.Value(c_bool, False)
    # read config.ini file
    # ---------------------------------
    file_path = os.path.abspath('.') + '/config.ini'
    config = Config(file_path)
    host_ip = config.DockerHostIP
    image_name = config.DockerImageName
    ground_image_name = config.GroundImageName
    udp_port = config.UDPPort
    monitor_image_name = config.MonitorImageName
    user_image_name = config.UserImageName

    # print(image_name, ground_image_name, monitor_image_name, user_image_name)
    # exit(0)
    # ---------------------------------

    # create position updater
    # ----------------------------------------------------------
    updater = DataUpdater("<broadcast>", host_ip, int(udp_port))
    # ----------------------------------------------------------

    print(host_ip, int(udp_port))

    print("client_info: ", image_name, host_ip, ground_image_name)

    # create docker client
    # ----------------------------------------------------------
    docker_client = DockerClient(image_name, host_ip, ground_image_name, user_image_name)
    # ----------------------------------------------------------

    # create monitor
    # ----------------------------------------------------------
    successful_init = init_monitor(monitor_image_name, docker_client, udp_port)

    # ----------------------------------------------------------

    # start send monitor data
    connect_monitor()

    # generate satellite infos
    # ----------------------------------------------------------------
    orbit_num = ORBIT_NUM
    satellites_per_orbit = SAT_PER_ORBIT
    satellite_infos, connections = generate_tle(orbit_num, satellites_per_orbit, 0, 0, 0.1, 0.08)
    # print(connections)
    satellite_num = len(satellite_infos)
    # print("connections:", connections)
    # ----------------------------------------------------------------
    
    # generate constellation
    # ----------------------------------------------------------------------------------------------------
    position_datas, monitor_payloads = constellation_creator(docker_client, satellite_infos, connections, host_ip,
                                                             udp_port, successful_init)
    # ----------------------------------------------------------------------------------------------------
    ground_stations = create_station_from_json_app(docker_client, config.GroundConfigPath_APP, [i for i in range(0, 4)])
    # set monitor
    # ----------------------------------------------------------
    process = Process(target=set_monitor_app, args=(monitor_payloads, ground_stations, 20))
    process.start()
    # ----------------------------------------------------------

    # start network delay updater
    # ----------------------------------------------------------
    submission_size = SUBMISSION_SIZE_FOR_UPDATE_NETWORK_DELAY
    update_network_delay_process = Process(target=update_network_delay_with_multi_process,
                                           args=(stop_process_state,
                                                 networks,
                                                 position_datas,
                                                 connect_order_map,
                                                 satellite_map,
                                                 submission_size,
                                                 NETWORK_DELAY_UPDATE_INTERVAL))
    update_network_delay_process.start()
    # ----------------------------------------------------------

    # start position broadcaster
    # ----------------------------------------------------------
    updater = DataUpdater("<broadcast>", host_ip, int(udp_port))
    # print(f"updater_type={type(updater)}")
    update_position_process = Process(target=position_broadcaster_app, args=(satellite_num,
                                                                         position_datas,
                                                                         updater,
                                                                         BROADCAST_SEND_INTERVAL,
                                                                         connect_order_map,
                                                                         SWITCH_COST,
                                                                         docker_client))
    update_position_process.start()
    # ----------------------------------------------------------

    # get user input
    # ----------------------------------------------------------
    get_user_input(stop_process_state, docker_client)
    # ----------------------------------------------------------