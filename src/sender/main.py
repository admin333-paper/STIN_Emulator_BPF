import os
import subprocess

# 启动app.py
if __name__ == "__main__":      
    cmd = 'sudo systemctl restart redis-server'
    subprocess.run(cmd, shell=True, check=True)
    base_path = os.path.dirname(os.path.abspath(__file__))
    gp_path = os.path.dirname(os.path.dirname(base_path ))
    cmd = f"cd {os.path.join(gp_path, 'node_manager')} && sudo python3 app.py"
    subprocess.run(cmd, shell=True)