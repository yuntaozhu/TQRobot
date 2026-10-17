#!/usr/bin/env python3
"""Probe whether robot 192.168.55.102 answers CycloneDDS-like UDP on peer ports."""
from __future__ import annotations

import socket
import time

PEER = "192.168.55.102"
# CycloneDDS domain 0 unicast SPDP-ish ports: 7410 + 2*participant_index
PORTS = list(range(7410, 7450, 2))
TIMEOUT = 0.15


def main() -> None:
    print(f"probe {PEER} ports {PORTS[0]}..{PORTS[-1]} step 2")
    hits = []
    for port in PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(TIMEOUT)
        try:
            sock.bind(("192.168.55.101", 0))
            # minimal probe payload; robot may ignore but ICMP unreachable helps
            sock.sendto(b"\x00" * 16, (PEER, port))
            try:
                data, addr = sock.recvfrom(2048)
                hits.append((port, addr, len(data)))
                print(f"  REPLY port={port} from={addr} bytes={len(data)}")
            except socket.timeout:
                pass
        except OSError as exc:
            print(f"  ERR port={port}: {exc}")
        finally:
            sock.close()
    print(f"replies={len(hits)}")

    # listen briefly for any unsolicited UDP from robot on DDS range
    print("listen 3s for any UDP from peer on local 7400-7620...")
    listeners = []
    for port in range(7410, 7420, 2):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("0.0.0.0", port))
            s.settimeout(0.2)
            listeners.append((port, s))
        except OSError:
            s.close()
    end = time.time() + 3.0
    got = 0
    while time.time() < end:
        for port, s in listeners:
            try:
                data, addr = s.recvfrom(2048)
                if addr[0] == PEER:
                    print(f"  UNSOLICITED local={port} from={addr} bytes={len(data)}")
                    got += 1
            except socket.timeout:
                pass
    for _, s in listeners:
        s.close()
    print(f"unsolicited={got}")


if __name__ == "__main__":
    main()
