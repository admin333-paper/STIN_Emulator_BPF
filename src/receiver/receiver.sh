pkill -f "receiver.py"
pkill -f "sender.py"
TYPE=$1
PORT=$2
TARGET_IP=$3

# python3 /probe_udp_sender.py  $TARGET_IP 8888&

if [ $TYPE = "longlive" ]; then
    python3 /probe_performance_receiver.py 0.0.0.0 $PORT 0 campus
else
    python3 /FCT_receiver.py 0.0.0.0 $PORT 0 campus
fi