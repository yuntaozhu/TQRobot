#!/usr/bin/env bash
set -uo pipefail
echo "=== ssh keys ==="
ls -la ~/.ssh 2>/dev/null || echo "no ~/.ssh"

for user in noetix oem ubuntu root; do
  echo "=== try $user@192.168.55.102 ==="
  ssh -o BatchMode=yes -o ConnectTimeout=4 -o StrictHostKeyChecking=no \
    "${user}@192.168.55.102" \
    'echo HOST=$(hostname); echo USER=$(whoami); ss -ulnp 2>/dev/null | grep -E "741|7400" | head -20; ps -eo pid,cmd | grep -iE "dds|cyclone|control|robot|bumi" | grep -v grep | head -30' \
    2>&1 | head -50
done
