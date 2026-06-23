#!/bin/bash -er
docker rmi ubuntu_modified
docker builder prune
bash build_dockerfile.sh