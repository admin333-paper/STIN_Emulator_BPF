FROM ubuntu_modified:latest
## 将Python-3.6.9 拷贝解压缩
# FROM ubuntu:20.04
RUN apt-get update 
RUN apt-get install -y \
    make build-essential libssl-dev zlib1g-dev \
    libbz2-dev libreadline-dev libsqlite3-dev wget curl llvm \
    libncurses5-dev libncursesw5-dev xz-utils tk-dev \
    libffi-dev liblzma-dev python3-openssl

COPY Python-3.6.9.tgz /

# RUN tar -zxf Python-3.6.9.tgz
COPY Python-3.6.9.tgz /

RUN tar xvf Python-3.6.9.tgz
# 进入Python-3.6.9目录，安装Python-3.6.9
# RUN cd Python-3.6.9 && ./configure && make && make install

RUN cd Python-3.6.9 && \
    ./configure \
    --prefix=/usr/local \
    --enable-shared \
    --enable-optimizations \
    --enable-loadable-sqlite-extensions \
    --with-ensurepip=install && \
    make -j$(nproc) && \
    make install

RUN echo "/usr/local/lib" > /etc/ld.so.conf.d/python3.6.conf && \
    ldconfig

RUN cd ..

## 将tgz包删除
RUN rm -rf Python-3.6.9.tgz

# 将python3 替换为 python
# RUN ln -s /usr/local/bin/python3 /usr/bin/python
# RUN ln -s /usr/local/bin/pip3 /usr/bin/pip
RUN rm -f /usr/bin/python && \
    ln -s /usr/local/bin/python3 /usr/bin/python

# 将pip3 替换为 pip
RUN  rm -f /usr/bin/pip && \
    ln -s /usr/local/bin/pip3 /usr/bin/pip

RUN pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple

# 拷贝配置文件
COPY requirements.txt /

RUN python -m pip install --upgrade pip

# 进行依赖的安装, 豆瓣源
RUN pip install -r requirements.txt --verbose
# RUN export LANG=en_US.UTF-8
# RUN export LC_ALL=en_US.UTF-8

# 进行依赖的安装, 豆瓣源

# RUN pip install --no-deps -r requirements.txt
# RUN pip install -r requirements.txt