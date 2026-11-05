"""Paths, DDS XML bootstrap, optional media/logger imports."""
from __future__ import annotations

import os
import re
import socket
import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


_CORE_DIR = os.path.dirname(os.path.abspath(__file__))
_HIGH_ROOT = os.path.dirname(_CORE_DIR)
_REPO_ROOT = os.path.dirname(_HIGH_ROOT)

if _is_frozen():
    BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    PROJECT_DIR = BUNDLE_DIR
    DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.dirname(sys.executable)), "BumiServer")
    os.makedirs(DATA_DIR, exist_ok=True)
    SCRIPTS_DIR = BUNDLE_DIR
else:
    PROJECT_DIR = _REPO_ROOT
    DATA_DIR = PROJECT_DIR
    SCRIPTS_DIR = os.path.join(PROJECT_DIR, "scripts")

DDS_PATH = os.path.join(DATA_DIR, "dds.xml")
ROBOT_IP = os.environ.get("BUMI_ROBOT_IP", "192.168.55.102").strip()
SUBNET = "192.168.55."
_RESERVED = {ROBOT_IP, "192.168.55.254", "192.168.55.0", "192.168.55.255"}

if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

try:
    from tq_logger import init_logger, tq_log, log_path as tq_log_path, log_dir as tq_log_dir
except Exception:
    def init_logger(*_a, **_k):
        return None

    def tq_log(msg, level="INFO"):
        print(f"[{level}] {msg}", flush=True)

    def tq_log_path():
        return None

    def tq_log_dir():
        return None

try:
    from bumi_media import bind_domain_participant, get_player as get_robot_media_player
except Exception as _media_import_err:
    get_robot_media_player = None  # type: ignore
    bind_domain_participant = None  # type: ignore
    _MEDIA_IMPORT_ERR = _media_import_err
else:
    _MEDIA_IMPORT_ERR = None


def _nic_ipv4s():
    ips = []
    try:
        ips.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["ipconfig"], capture_output=True, text=True, encoding="utf-8", errors="replace"
            ).stdout or ""
            for line in out.splitlines():
                if re.search(r"IPv4|IPv4 地址", line, re.I) and "网关" not in line and "gateway" not in line.lower():
                    m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                    if m:
                        ips.append(m.group(1))
        except Exception:
            pass
    seen = []
    for ip in ips:
        if ip not in seen:
            seen.append(ip)
    return seen


def _usable_local_ip(ip: str, nic_ips) -> bool:
    if not ip or not ip.startswith(SUBNET):
        return False
    if ip in _RESERVED or ip.endswith(".0") or ip.endswith(".255") or ip.endswith(".254"):
        return False
    if ip.startswith("169.254.") or ip.startswith("127."):
        return False
    return ip in nic_ips


def _detect_local_ip():
    nic_ips = _nic_ipv4s()
    forced = os.environ.get("BUMI_LOCAL_IP", "").strip()
    if forced and _usable_local_ip(forced, nic_ips):
        return forced
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1.0)
        s.connect((ROBOT_IP, 7410))
        ip = s.getsockname()[0]
        s.close()
        if _usable_local_ip(ip, nic_ips):
            return ip
    except Exception:
        pass
    for ip in nic_ips:
        if _usable_local_ip(ip, nic_ips):
            return ip
    return None


LOCAL_IP = _detect_local_ip()
iface = f"<NetworkInterfaceAddress>{LOCAL_IP}</NetworkInterfaceAddress>" if LOCAL_IP else ""
MEDIA_PEER = os.environ.get("BUMI_MEDIA_PEER", "192.168.55.101").strip()
DDS_PEERS = [ROBOT_IP]
if MEDIA_PEER and MEDIA_PEER not in DDS_PEERS and MEDIA_PEER != (LOCAL_IP or ""):
    DDS_PEERS.append(MEDIA_PEER)
os.environ["BUMI_DDS_PEERS"] = ",".join(DDS_PEERS)
_peer_xml = "".join(f'<Peer address="{p}"/>' for p in DDS_PEERS)
_part_idx = os.environ.get("BUMI_DDS_PARTICIPANT_INDEX", "1").strip() or "1"
XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<CycloneDDS><Domain id="any">'
    f"<General>{iface}<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>"
    f"<Discovery><ParticipantIndex>{_part_idx}</ParticipantIndex>"
    f"<Peers>{_peer_xml}</Peers></Discovery>"
    "<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>"
    "</Domain></CycloneDDS>"
)

os.makedirs(DATA_DIR, exist_ok=True)
with open(DDS_PATH, "w", encoding="utf-8") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
