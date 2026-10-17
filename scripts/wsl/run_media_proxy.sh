#!/bin/bash
# Start the MediaController HTTP proxy inside Ubuntu 22.04 (WSL).
set -euo pipefail
SDK_ROOT="${BUMI_SDK_ROOT:-/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi}"
ARCH="$(uname -m)"
case "$ARCH" in
  aarch64|arm64) LIBARCH=aarch64 ;;
  *) LIBARCH=x86_64 ;;
esac
export BUMI_SDK_ROOT="$SDK_ROOT"
export LD_LIBRARY_PATH="$SDK_ROOT/lib/$LIBARCH:$SDK_ROOT/dds/$LIBARCH/lib:${LD_LIBRARY_PATH:-}"
export PYTHONPATH="$SDK_ROOT/build:$SDK_ROOT/lib/$LIBARCH:${PYTHONPATH:-}"
exec python3 /mnt/d/bumi/bumi/scripts/wsl_media_proxy.py
