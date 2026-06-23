#!/bin/bash
container=$1
if [ -z "$container" ]; then
    echo "用法: $0 <容器名>"
    exit 1
fi

PID=$(docker inspect -f '{{.State.Pid}}' "$container" 2>/dev/null)
if [ -z "$PID" ]; then
    echo "容器不存在或未运行"
    exit 1
fi

echo "容器 PID: $PID"
echo "宿主机上对应的 veth 接口："

sudo nsenter -t $PID -n ip -o link show | grep -v 'lo:' | while read line; do
    # 提取接口名（如 eth0@if7）
    iface_with_idx=$(echo $line | awk -F': ' '{print $2}')
    # 提取对端索引（@if 后面的数字）
    peer_idx=$(echo $iface_with_idx | grep -o '@if[0-9]*' | cut -d'f' -f2)
    if [ -n "$peer_idx" ]; then
        # 在宿主机上查找索引对应的接口名
        veth=$(ip -o link | grep "^$peer_idx:" | awk -F': ' '{print $2}' | cut -d '@' -f1)
        echo "容器接口 $(echo $iface_with_idx | cut -d '@' -f1)  -> 宿主机接口 $veth"
    else
        echo "容器接口 $(echo $iface_with_idx | cut -d '@' -f1) 没有 veth 对端（可能不是 veth 类型）"
    fi
done

