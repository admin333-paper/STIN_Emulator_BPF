import subprocess
import sys

class HostContainerNetwork:
    """管理宿主机与容器直连的虚拟网络（网桥 + veth）"""

    def __init__(
        self,
        bridge_name="br-custom",
        bridge_ip="173.18.183.1/29",
        host_eth_host_side="eth_host",
        host_veth_host_side="veth_host",
        host_ip="173.18.183.2/29",
        container_veth_host_side="veth_cont",
        container_eth_cont_side="eth_cont",
        container_ip="173.18.183.3/29",
        gateway="173.18.183.1",
        subset_ip = "173.18.183.0/29",
        # container_name = "ground_1"
    ):
        self.bridge_name = bridge_name
        self.bridge_ip = bridge_ip
        self.host_eth_host_side = host_eth_host_side
        self.host_veth_host_side = host_veth_host_side
        self.host_ip = host_ip
        self.container_name = None  # 创建网络时才设置
        self.container_veth_host_side = container_veth_host_side
        self.container_eth_cont_side = container_eth_cont_side
        self.container_ip = container_ip
        self.gateway = gateway
        self.subset_ip = subset_ip
        self.connected = None
        self._isolated = False  # 跟踪网桥 L2 隔离规则是否已添加

    def _run_cmd(self, cmd, check=True):
        """运行命令并打印，若失败则退出"""
        print(f"[执行] {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True)
        return result

    def get_eth_interfaces(self):
        return [self.host_veth_host_side, self.container_veth_host_side]

    def get_host_ip(self):
        return self.host_ip.split('/')[0]
    
    def get_container_ip(self):
        return self.container_ip.split('/')[0]

    def _get_container_pid(self):
        """获取指定容器的 PID"""
        try:
            pid = subprocess.check_output(
                ["sudo", "docker", "inspect", "-f", "{{.State.Pid}}", self.container_name],
                text=True
            ).strip()
        except subprocess.CalledProcessError as e:
            print(f"[错误] 获取容器 PID 失败: {e.stderr}")
            sys.exit(1)
        print(f"容器 {self.container_name} 的 PID = {pid}")
        return pid

    def create_network(self, container_name):
        print(f"\n🚀 开始为容器 '{container_name}' 创建网络配置...")
        if self.connected != container_name:
            if self.connected != None:
                self.delete()  # 先清理旧配置
        else:
            return  # 已连接同一容器，无需重复创建
        self.connected = container_name
        self.container_name = container_name
        """创建网桥、veth 对，并将容器接入网络，删除网桥的路由，使流量走veth接口"""
        # 1. 创建并配置网桥
        self._run_cmd(["sudo", "ip", "link", "add", self.bridge_name, "type", "bridge"])
        self._run_cmd(["sudo", "ip", "link", "set", self.bridge_name, "up"])
        self._run_cmd(["sudo", "ip", "addr", "add", self.bridge_ip, "dev", self.bridge_name])
        self._run_cmd(["sudo", "ip", "route", "del", "173.18.183.0/29"])  # 删除网桥默认路由，强制走veth

        # 2. 创建宿主机侧 veth（一端配IP，一端插网桥）
        self._run_cmd([
            "sudo", "ip", "link", "add", self.host_eth_host_side, "type", "veth",
            "peer", "name", self.host_veth_host_side
        ])
        self._run_cmd(["sudo", "ip", "link", "set", self.host_veth_host_side, "master", self.bridge_name])
        self._run_cmd(["sudo", "ip", "link", "set", self.host_veth_host_side, "up"])
        self._run_cmd(["sudo", "ip", "addr", "add", self.host_ip, "dev", self.host_eth_host_side])
        self._run_cmd(["sudo", "ip", "link", "set", self.host_eth_host_side, "up"])
        # 阻止 NetworkManager 接管该接口（避免 DHCP 清除静态 IP）
        self._run_cmd(["sudo", "nmcli", "device", "set", self.host_eth_host_side, "managed", "no"], check=False)

        # 3. 获取容器 PID
        pid = self._get_container_pid()

        # 4. 创建容器侧 veth 并移入容器
        self._run_cmd([
            "sudo", "ip", "link", "add", self.container_veth_host_side, "type", "veth",
            "peer", "name", self.container_eth_cont_side
        ])
        self._run_cmd(["sudo", "ip", "link", "set", self.container_eth_cont_side, "netns", pid])
        self._run_cmd(["sudo", "ip", "link", "set", self.container_veth_host_side, "master", self.bridge_name])
        self._run_cmd(["sudo", "ip", "link", "set", self.container_veth_host_side, "up"])
        # 阻止 NetworkManager 接管该接口（避免 DHCP 清除静态 IP）
        self._run_cmd(["sudo", "nmcli", "device", "set", self.container_veth_host_side, "managed", "no"], check=False)

        # 5. 在容器内配置 IP 和路由
        nsenter_base = ["sudo", "nsenter", "-t", pid, "-n"]
        self._run_cmd(nsenter_base + ["ip", "addr", "add", self.container_ip, "dev", self.container_eth_cont_side])
        self._run_cmd(nsenter_base + ["ip", "link", "set", self.container_eth_cont_side, "up"])
        # 若需要默认路由，取消下一行注释
        # self._run_cmd(nsenter_base + ["ip", "route", "add", "default", "via", self.gateway])

        print("\n✅ 所有网络配置完成！")


    def delete(self):
        if self.connected != None:
            """删除所有创建的虚拟接口和网桥"""

            # 1. 删除 veth 对（只删宿主机侧即可，对端会自动删除；若已在容器命名空间内需先移回，但这里采用直接尝试删除）
            for iface in [
                self.host_eth_host_side,
                self.host_veth_host_side,
                self.container_veth_host_side,
                self.container_eth_cont_side
            ]:
                try:
                    self._run_cmd(["sudo", "ip", "link", "del", iface])
                except Exception as e:
                    pass
            try:
                # 删除网桥（若仍有从属接口可能失败，可先强制关闭）
                self._run_cmd(["sudo", "ip", "link", "set", self.bridge_name, "down"])
                self._run_cmd(["sudo", "ip", "link", "del", self.bridge_name])
            except Exception as e:
                pass
        self.connected = None

if __name__ == "__main__":

    net = HostContainerNetwork()