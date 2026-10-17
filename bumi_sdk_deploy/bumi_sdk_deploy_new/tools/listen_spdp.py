#!/usr/bin/env python3
"""Listen for CycloneDDS SPDP multicast / peer unicast from robot."""
from __future__ import annotations

import socket
import struct
import sys
import time

IFACE = "192.168.55.101"
MCAST = "239.255.0.1"
MCAST_PORT = 7400
LISTEN_SEC = float(sys.argv[1]) if len(sys.argv) > 1 else 8.0


def main() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("", MCAST_PORT))
    except OSError as exc:
        print(f"bind {MCAST_PORT} failed: {exc}")
        return
    mreq = struct.pack("=4s4s", socket.inet_aton(MCAST), socket.inet_aton(IFACE))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    sock.settimeout(0.5)
    print(f"listening {MCAST}:{MCAST_PORT} on {IFACE} for {LISTEN_SEC}s")
    end = time.time() + LISTEN_SEC
    n = 0
    while time.time() < end:
        try:
            data, addr = sock.recvfrom(4096)
            n += 1
            print(f"  pkt#{n} from={addr} bytes={len(data)}")
        except socket.timeout:
            pass
    sock.close()
    print(f"total={n}")
    if n == 0:
        print("机器人未发出 SPDP 组播：请确认机载控制/DDS 服务已启动，且 BumiServer 已关闭。")


if __name__ == "__main__":
    main()
