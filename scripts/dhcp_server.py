#!/usr/bin/env python3
"""
Minimal DHCP server for Bumi phone Ethernet.
Gives the phone an IP on 192.168.55.x so we can connect.
Run: python scripts/dhcp_server.py
"""
import socket
import struct
import time

# Config
SERVER_IP = "192.168.55.101"
DHCP_RANGE_START = 100  # 192.168.55.100
SUBNET_MASK = "255.255.255.0"
ROUTER_IP = "192.168.55.101"  # PC acts as gateway too
LEASE_TIME = 86400  # 24 hours

def ip_to_int(ip):
    return struct.unpack("!I", socket.inet_aton(ip))[0]

def int_to_ip(n):
    return socket.inet_ntoa(struct.pack("!I", n))

def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

    # Bind to DHCP server port on our specific interface
    sock.bind((SERVER_IP, 67))

    server_id = ip_to_int(SERVER_IP)
    subnet_mask = ip_to_int(SUBNET_MASK)
    router = ip_to_int(ROUTER_IP)
    dns = ip_to_int(ROUTER_IP)

    offered_ips = {}

    print(f"[DHCP] Listening on {SERVER_IP}:67")
    print(f"[DHCP] Waiting for phone to request IP...")
    print(f"[DHCP] (Make sure phone is connected via USB-C hub with RJ45 to PC)")
    print()

    while True:
        try:
            sock.settimeout(2.0)
            data, addr = sock.recvfrom(4096)

            if len(data) < 240:
                continue

            op = data[0]
            msg_type = None
            requested_ip = None
            client_mac = data[28:34]
            client_mac_str = ":".join(f"{b:02x}" for b in client_mac)

            # Parse DHCP options
            pos = 240
            if data[pos:pos+4] == b'\x63\x82\x53\x63':  # Magic cookie
                pos += 4
                while pos < len(data):
                    opt = data[pos]
                    if opt == 255: break
                    pos += 1
                    if pos >= len(data): break
                    length = data[pos]
                    pos += 1
                    if pos + length > len(data): break
                    value = data[pos:pos+length]
                    if opt == 53 and length >= 1: msg_type = value[0]
                    if opt == 50 and length >= 4: requested_ip = struct.unpack("!I", value)[0]
                    if opt == 61 and length >= 7: client_id = value
                    pos += length

            if op == 1 and msg_type == 1:  # DHCP DISCOVER
                print(f"[DHCP] DISCOVER from {client_mac_str}")

                # Offer an IP
                if client_mac_str in offered_ips:
                    offered_ip = offered_ips[client_mac_str]
                else:
                    offered_ip = ip_to_int(f"192.168.55.{DHCP_RANGE_START}") + len(offered_ips)
                    offered_ips[client_mac_str] = offered_ip

                print(f"[DHCP] OFFER  {int_to_ip(offered_ip)} -> {client_mac_str}")

                # Build DHCP OFFER
                offer = _build_dhcp_packet(
                    op=2, xid=data[4:8], yiaddr=offered_ip,
                    server_id=server_id, subnet_mask=subnet_mask,
                    router=router, dns=dns, lease_time=LEASE_TIME,
                    client_mac=client_mac, msg_type=2  # OFFER
                )
                sock.sendto(offer, ('255.255.255.255', 68))

            elif op == 1 and msg_type == 3:  # DHCP REQUEST
                print(f"[DHCP] REQUEST from {client_mac_str}")

                assigned_ip = offered_ips.get(client_mac_str,
                    ip_to_int(f"192.168.55.{DHCP_RANGE_START}"))

                print(f"[DHCP] ACK    {int_to_ip(assigned_ip)} -> {client_mac_str}")
                print()
                print(f"*** Phone got IP: {int_to_ip(assigned_ip)} ***")
                print(f"Now try: adb connect {int_to_ip(assigned_ip)}")
                print()

                ack = _build_dhcp_packet(
                    op=2, xid=data[4:8], yiaddr=assigned_ip,
                    server_id=server_id, subnet_mask=subnet_mask,
                    router=router, dns=dns, lease_time=LEASE_TIME,
                    client_mac=client_mac, msg_type=5  # ACK
                )
                sock.sendto(ack, ('255.255.255.255', 68))

        except socket.timeout:
            continue
        except KeyboardInterrupt:
            print("[DHCP] Stopped.")
            break

def _build_dhcp_packet(op, xid, yiaddr, server_id, subnet_mask, router, dns, lease_time, client_mac, msg_type):
    packet = bytearray(240)
    packet[0] = op  # BOOTREPLY
    packet[1] = 1   # Ethernet
    packet[2] = 6   # HW addr len
    packet[4:8] = xid
    packet[8:10] = b'\x00\x00'  # secs
    packet[10:12] = b'\x00\x80'  # flags (broadcast)
    packet[12:16] = b'\x00\x00\x00\x00'  # ciaddr
    struct.pack_into("!I", packet, 16, yiaddr)  # yiaddr
    struct.pack_into("!I", packet, 20, server_id)  # siaddr
    packet[28:34] = client_mac  # chaddr

    # Magic cookie
    packet[236:240] = b'\x63\x82\x53\x63'

    def add_option(opt, value):
        packet.append(opt)
        packet.append(len(value) if isinstance(value, bytes) else len(value))
        if isinstance(value, bytes):
            packet.extend(value)
        elif isinstance(value, int):
            packet.extend(struct.pack("!I", value))
        elif isinstance(value, list):
            for b in value:
                packet.append(b)

    # DHCP Message Type
    add_option(53, [msg_type])
    add_option(54, server_id)  # Server Identifier
    add_option(51, lease_time)  # Lease Time
    add_option(1, subnet_mask)  # Subnet Mask
    add_option(3, router)  # Router
    add_option(6, dns)  # DNS
    add_option(255, b'')  # End

    return bytes(packet)

if __name__ == "__main__":
    main()
