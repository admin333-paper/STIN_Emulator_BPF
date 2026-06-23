import docker

def cleanup_unused_networks():
    """清理所有未使用的网络"""
    client = docker.from_env()
    
    # 获取所有网络
    networks = client.networks.list()
    
    for network in networks:
        # 检查网络是否在使用中
        if len(network.containers) == 0 and network.name not in ['bridge', 'host', 'none']:
            try:
                network.remove()
                print(f"删除未使用网络: {network.name}")
            except Exception as e:
                print(f"无法删除网络 {network.name}: {e}")

# 使用示例
cleanup_unused_networks()
