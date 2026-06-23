FROM ubuntu_python:latest
# FROM ubuntu:20.04

LABEL mantainer="HeFan Zhang" description="Source routing"
# 设置时区
ENV TZ=Asia/Shanghai
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone
# 以root用户权限进行登陆
USER root
# 替换为国内源
# RUN sed -i 's/archive.ubuntu.com/mirrors.aliyun.com/g' /etc/apt/sources.list
COPY sources.list /etc/apt/sources.list
# COPY start_trans_recv.sh /
# COPY start_trans_send.sh /
## Update the system and install required packages
RUN apt-get update 
RUN apt-get install -y \
    build-essential \
    zlib1g-dev \
    libncurses5-dev  \
    libgdbm-dev \
    libnss3-dev \
    libssl-dev \
    libreadline-dev \
    libffi-dev \
    wget \
    libnetfilter-queue-dev \
    net-tools \
    iptables \
    vim \
    iputils-ping \
    cmake \
    libsm6 \
    libxext6 \
    libxrender-dev \
    frr \
    xauth \
    iperf3 \
    tcpdump \
    traceroute \
    ethtool\
    redis-server\
    libbz2-dev\
    libbpf-dev\
    linux-tools-common\
    linux-tools-generic\
    sudo


RUN touch /root/.Xauthority
RUN xauth add unix:0.0 MIT-MAGIC-COOKIE-1  ed38891ce0eb40149fbdc76e11c94e76
# COPY the daemons to frr
COPY ./daemons /etc/frr/daemons

# 启用ipv4转发
RUN echo "net.ipv4.ip_forward = 1" >> /etc/sysctl.conf && sysctl -p

# RUN mkdir sage_rl
# COPY ./sage_rl /sage_rl
# COPY test_sage.py /sage_rl

COPY ./bpftool /bpftool
RUN cd /bpftool/src && sudo make -j$(nproc) && sudo make install

COPY jaxlib-0.1.60-cp36-none-manylinux2010_x86_64.whl /
RUN pip install ./jaxlib-0.1.60-cp36-none-manylinux2010_x86_64.whl

RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 拷贝配置文件
COPY requirements.txt /

RUN export LANG=en_US.UTF-8
RUN export LC_ALL=en_US.UTF-8

RUN python -m pip install --upgrade pip

# 进行依赖的安装, 豆瓣源
RUN LC_ALL=C.UTF-8 pip install --no-deps -r requirements.txt
RUN LC_ALL=C.UTF-8 pip install -r requirements.txt
# RUN pip install --no-deps -r requirements.txt
# RUN pip install -r requirements.txt