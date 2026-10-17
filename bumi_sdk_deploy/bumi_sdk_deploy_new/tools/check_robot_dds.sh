#!/usr/bin/env bash
set -euo pipefail
echo "=== listen SPDP 8s ==="
python3 "$(dirname "$0")/listen_spdp.py" 8
echo "=== probe unicast ==="
python3 "$(dirname "$0")/probe_robot_dds.py"
echo "=== tcp 7410 via python ==="
python3 - <<'PY'
import socket
s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
s.settimeout(2)
try:
    s.connect(("192.168.55.102",7410))
    print("tcp_7410: connected (unexpected for pure UDP DDS, but host responds)")
except Exception as e:
    print(f"tcp_7410: {e}")
finally:
    s.close()
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.settimeout(1)
s.bind(("192.168.55.101",0))
s.sendto(b"\x52\x54\x50\x53", ("192.168.55.102",7410))  # 'RTPS'
try:
    data,addr=s.recvfrom(2048)
    print(f"udp_rtps_reply: {addr} {len(data)} bytes")
except Exception as e:
    print(f"udp_rtps_reply: {e}")
s.close()
PY
