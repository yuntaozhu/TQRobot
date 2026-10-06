#!/usr/bin/env python3
"""
Generate CycloneDDS config with the correct local IP address.

When deploying to phone via USB Ethernet adapter, the phone's IP
may differ from the default 192.168.55.101. This script detects
the correct interface and generates dds.xml.

Usage:
    python scripts/gen_dds_config.py                    # auto-detect
    python scripts/gen_dds_config.py --ip 192.168.55.100  # explicit IP
    python scripts/gen_dds_config.py --interface eth0     # by interface name
"""

import sys
import os
import argparse
import subprocess
import re
import socket


DDS_TEMPLATE = '''<?xml version="1.0" encoding="UTF-8"?>
<CycloneDDS>
    <Domain id="any">
        <General>
            <NetworkInterfaceAddress>{local_ip}</NetworkInterfaceAddress>
            <Transport>udp</Transport>
            <AllowMulticast>false</AllowMulticast>
        </General>
        <Discovery>
            <ParticipantIndex>auto</ParticipantIndex>
            <Peers>
                <Peer address="{robot_ip}"/>
            </Peers>
        </Discovery>
        <Compatibility>
            <StandardsConformance>lax</StandardsConformance>
        </Compatibility>
    </Domain>
</CycloneDDS>
'''


def get_local_ip_on_subnet(subnet: str = "192.168.55") -> str | None:
    """Find local IP on the given subnet.

    Args:
        subnet: Subnet prefix to match (e.g. '192.168.55')

    Returns:
        Local IP address string, or None if not found.
    """
    # Method 1: Try connecting a socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.168.55.102", 1))
        ip = s.getsockname()[0]
        s.close()
        if ip.startswith(subnet):
            return ip
    except Exception:
        pass

    # Method 2: Parse ipconfig (Windows) or ip addr (Linux)
    if sys.platform == "win32":
        try:
            result = subprocess.run(
                "ipconfig", capture_output=True, text=True, shell=True
            )
            # Find all IPv4 addresses
            for line in result.stdout.splitlines():
                m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                if m:
                    ip = m.group(1)
                    if ip.startswith(subnet):
                        return ip
        except Exception:
            pass
    else:
        try:
            result = subprocess.run(
                ["ip", "addr"], capture_output=True, text=True
            )
            for line in result.stdout.splitlines():
                m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", line)
                if m:
                    ip = m.group(1)
                    if ip.startswith(subnet):
                        return ip
        except Exception:
            pass

    return None


def get_interface_ip(interface: str) -> str | None:
    """Get IP address of a specific network interface.

    Args:
        interface: Interface name (e.g. 'eth0', 'enp3s0', '以太网')

    Returns:
        IP address or None.
    """
    if sys.platform == "win32":
        try:
            result = subprocess.run(
                f'powershell -c "Get-NetIPAddress -InterfaceAlias '
                f'\'{interface}\' -AddressFamily IPv4 | Select -ExpandProperty IPAddress"',
                capture_output=True, text=True, shell=True
            )
            ip = result.stdout.strip()
            if ip:
                return ip
        except Exception:
            pass

        # Try netsh
        try:
            result = subprocess.run(
                ["netsh", "interface", "ip", "show", "addresses", interface],
                capture_output=True, text=True
            )
            m = re.search(r"IP Address:\s+(\d+\.\d+\.\d+\.\d+)", result.stdout)
            if m:
                return m.group(1)
        except Exception:
            pass
    else:
        try:
            result = subprocess.run(
                ["ip", "-4", "addr", "show", interface],
                capture_output=True, text=True
            )
            m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", result.stdout)
            if m:
                return m.group(1)
        except Exception:
            pass

    return None


def generate_config(local_ip: str, robot_ip: str = "192.168.55.102",
                    output_path: str = None) -> str:
    """Generate a DDS config XML file.

    Args:
        local_ip: Our local IP on the robot network
        robot_ip: Robot's motion control board IP
        output_path: Where to write (default: bumi_control/dds.xml)

    Returns:
        Path to generated config file.
    """
    if output_path is None:
        output_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "bumi_control", "dds.xml"
        )

    config = DDS_TEMPLATE.format(local_ip=local_ip, robot_ip=robot_ip)

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        f.write(config)

    print(f"✓ DDS 配置已生成: {output_path}")
    print(f"  本地 IP:  {local_ip}")
    print(f"  机器人 IP: {robot_ip}")
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Generate CycloneDDS config for Bumi robot"
    )
    parser.add_argument("--ip", type=str, default=None,
                        help="Explicit local IP address")
    parser.add_argument("--interface", type=str, default=None,
                        help="Network interface name")
    parser.add_argument("--robot-ip", type=str, default="192.168.55.102",
                        help="Robot IP (default: 192.168.55.102)")
    parser.add_argument("--output", type=str, default=None,
                        help="Output config file path")
    parser.add_argument("--subnet", type=str, default="192.168.55",
                        help="Subnet to search (default: 192.168.55)")
    parser.add_argument("--list-ips", action="store_true",
                        help="List all detected IPs and exit")
    args = parser.parse_args()

    ip = args.ip

    if ip is None and args.interface:
        ip = get_interface_ip(args.interface)
        if ip:
            print(f"✓ 接口 {args.interface}: {ip}")
        else:
            print(f"[ERROR] 无法获取接口 {args.interface} 的 IP")
            return 1

    if ip is None:
        ip = get_local_ip_on_subnet(args.subnet)
        if ip:
            print(f"✓ 自动检测到 IP: {ip} (子网 {args.subnet})")

    if args.list_ips:
        _list_all_ips()
        return 0

    if ip is None:
        print(f"[ERROR] 未找到 {args.subnet}.x 子网上的 IP")
        print()
        print("请确保:")
        print("  1. USB 网卡已连接并配置了 IP")
        print("  2. 或手动指定: --ip <your-ip>")
        print()
        print("查看所有 IP:")
        print(f"  python {__file__} --list-ips")
        return 1

    generate_config(ip, args.robot_ip, args.output)
    return 0


def _list_all_ips():
    """Print all detected network IPs."""
    if sys.platform == "win32":
        result = subprocess.run("ipconfig", capture_output=True, text=True, shell=True)
        for line in result.stdout.splitlines():
            if "IPv4" in line or "IP" in line:
                print(f"  {line.strip()}")
    else:
        result = subprocess.run(["ip", "addr"], capture_output=True, text=True)
        for line in result.stdout.splitlines():
            if "inet " in line:
                print(f"  {line.strip()}")


if __name__ == "__main__":
    sys.exit(main())
