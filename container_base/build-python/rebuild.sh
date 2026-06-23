#!/bin/bash -er
docker rmi ubuntu_python
docker builder prune
bash build_dockerfile.sh