ALGO=$1
IP=$2
PORT=$3
FLOW=$4
TYPE=$5
ENV=$6
echo "$ALGO" > /proc/sys/net/ipv4/tcp_congestion_control
pkill -f "sender.py"
if [ $TYPE = "longlive" ]; then
    python3 probe_performance_bpf.py $IP 9999 0 $ALGO $ENV   
else
    python3 FCT_sender.py $IP 9999 0 $ALGO $ENV
fi