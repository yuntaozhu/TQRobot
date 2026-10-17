#!/bin/bash
# Install Ubuntu 22.04 packages and build the official Bumi SDK (x86_64 or aarch64).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
SDK_ROOT="${BUMI_SDK_ROOT:-/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi}"

if [ ! -f "$SDK_ROOT/CMakeLists.txt" ]; then
  echo "SDK missing at $SDK_ROOT"
  exit 1
fi

apt-get update
apt-get install -y python3 python3-pip python3-dev ffmpeg cmake g++ pkg-config \
  libeigen3-dev pybind11-dev

if ! ldconfig -p | grep -q onnxruntime; then
  pip3 install --upgrade onnxruntime || true
fi

cd "$SDK_ROOT"
chmod +x build.sh || true
./build.sh
echo "SDK build finished: $SDK_ROOT/build"
