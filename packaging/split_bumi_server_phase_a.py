#!/usr/bin/env python3
"""Phase A: split scripts/bumi_server.py into bumi_server_high package.

Run from repo root:
  python packaging/split_bumi_server_phase_a.py
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scripts" / "bumi_server.py"
PKG = ROOT / "bumi_server_high"
BACKUP = ROOT / "scripts" / "bumi_server.monolith.bak.py"


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not content.endswith("\n"):
        content += "\n"
    path.write_text(content, encoding="utf-8")
    print(f"  {path.relative_to(ROOT)} ({content.count(chr(10))} lines)")


def find_line(ls: list[str], needle: str, start: int = 0) -> int:
    for i in range(start, len(ls)):
        if needle in ls[i]:
            return i
    raise SystemExit(f"marker not found: {needle!r}")


def extract_html(ls: list[str], start_idx: int, varname: str) -> tuple[str, int]:
    """Return (html_body, end_line_index). Closing may be alone or suffix of last line."""
    first = ls[start_idx].rstrip("\r\n")
    m = re.match(rf"^{re.escape(varname)} = r\"\"\"(.*)$", first)
    if not m:
        raise SystemExit(f"bad html start: {first[:80]!r}")
    rest = m.group(1)
    if rest.endswith('"""'):
        return rest[:-3], start_idx
    parts = [rest + "\n"]
    for j in range(start_idx + 1, len(ls)):
        line = ls[j]
        stripped = line.rstrip("\r\n")
        if stripped == '"""':
            return "".join(parts), j
        if stripped.endswith('"""'):
            # e.g. </html>"""
            parts.append(stripped[:-3] + "\n")
            return "".join(parts), j
        parts.append(line)
    raise SystemExit(f"unterminated {varname}")


def main() -> None:
    text = SRC.read_text(encoding="utf-8")
    ls = text.splitlines(keepends=True)

    if not BACKUP.exists():
        shutil.copy2(SRC, BACKUP)
        print(f"backup -> {BACKUP.relative_to(ROOT)}")

    i_actions = find_line(ls, "ACTIONS = {")
    i_log = find_line(ls, "LOG_DIR = os.path.join")
    i_bumi = find_line(ls, "class BumiDDS:")
    i_flask_sec = find_line(ls, "# ── Flask")
    i_ui = find_line(ls, 'UI_HTML = r"""')
    i_slots = find_line(ls, "TEACH_SLOTS_DATA = [")
    i_teach = find_line(ls, 'TEACH_HTML = r"""')
    i_index = find_line(ls, '@app.route("/")')

    ui_body, ui_end = extract_html(ls, i_ui, "UI_HTML")
    th_body, th_end = extract_html(ls, i_teach, "TEACH_HTML")

    print(
        "markers:",
        {
            "actions": i_actions + 1,
            "log": i_log + 1,
            "bumi": i_bumi + 1,
            "flask": i_flask_sec + 1,
            "ui": i_ui + 1,
            "ui_end": ui_end + 1,
            "slots": i_slots + 1,
            "teach_html": i_teach + 1,
            "teach_end": th_end + 1,
            "index": i_index + 1,
        },
    )

    if PKG.exists():
        shutil.rmtree(PKG)

    write(PKG / "__init__.py", '"""BumiServer High bridge (classroom + teach)."""\n__version__ = "0.1.0"\n')
    write(PKG / "core" / "__init__.py", "")
    write(PKG / "backends" / "__init__.py", "")
    write(PKG / "teach" / "__init__.py", "")
    write(PKG / "server" / "__init__.py", "")
    write(
        PKG / "configs" / "server_config.yaml",
        "mode: real_high\nport: 9550\n# High classroom bridge — Low/RL belongs in bumi_runtime.\n",
    )

    # paths.py — rewritten for package layout
    write(PKG / "core" / "paths.py", PATHS_PY)

    actions_block = "".join(ls[i_actions:i_log])
    write(
        PKG / "core" / "constants.py",
        '"""HighController action table and DDS topic names."""\n'
        "from __future__ import annotations\n\n"
        + actions_block
        + "\nSTATUS_TOPIC = \"Robot_Status_Topic\"\n"
        "CMD_TOPIC = \"Control_Cmd_Topic\"\n"
        "SETMODE_TOPIC = \"Control_Mode_Topic\"\n",
    )

    write(
        PKG / "teach" / "home_ui.py",
        '"""Main remote control page HTML."""\nUI_HTML = r"""' + ui_body.rstrip("\n") + '\n"""\n',
    )
    write(
        PKG / "teach" / "workbench_ui.py",
        '"""Teach workbench page HTML."""\nTEACH_HTML = r"""' + th_body.rstrip("\n") + '\n"""\n',
    )

    slots_block = "".join(ls[i_slots:i_teach])
    write(
        PKG / "teach" / "slots_handoff.py",
        '"""Teach slot registry and handoff export helpers."""\n'
        "from __future__ import annotations\n\n"
        "import json\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "from datetime import datetime\n\n"
        "from bumi_server_high.core.paths import DATA_DIR\n\n"
        + slots_block,
    )

    # Assemble service.py = original with replacements
    # Keep from BumiDDS through end, but:
    # - drop UI_HTML / TEACH_HTML / TEACH_SLOTS blocks (replace with imports)
    # - drop header through ACTIONS (use imports)
    # Actually easiest: keep from LOG_DIR through end, with HTML/slots replaced by imports,
    # and prepend a proper header.

    mid = []
    mid.append('"""BumiServer High service: DDS controller + Flask routes."""\n')
    mid.append("from __future__ import annotations\n\n")
    mid.append("import sys, os, json, time, logging, threading, re, traceback, socket, subprocess\n")
    mid.append("from datetime import datetime\n\n")
    mid.append("from flask import Flask, request, jsonify, render_template_string, send_from_directory, Response, make_response\n")
    mid.append("from cyclonedds.domain import DomainParticipant\n")
    mid.append("from cyclonedds.topic import Topic\n")
    mid.append("from cyclonedds.pub import DataWriter\n")
    mid.append("from cyclonedds.sub import DataReader\n")
    mid.append("from cyclonedds.qos import Qos, Policy\n")
    mid.append("from cyclonedds.idl.types import uint16\n")
    mid.append("from bumi_control.types import ControlCmd, StatusData, SetMode, cmd_axes_len, pack_cmd_axes\n")
    mid.append("from bumi_control import MODE_NAMES, MOTOR_IDS\n\n")
    mid.append("from bumi_server_high.core import paths as _paths\n")
    mid.append("from bumi_server_high.core.paths import (\n")
    mid.append("    DATA_DIR, DDS_PATH, LOCAL_IP, PROJECT_DIR, SCRIPTS_DIR, ROBOT_IP,\n")
    mid.append("    init_logger, tq_log, tq_log_path, tq_log_dir, _is_frozen,\n")
    mid.append("    bind_domain_participant, get_robot_media_player, _MEDIA_IMPORT_ERR,\n")
    mid.append(")\n")
    mid.append("from bumi_server_high.core.constants import (\n")
    mid.append("    ACTIONS, STATUS_TOPIC, CMD_TOPIC, SETMODE_TOPIC,\n")
    mid.append(")\n")
    mid.append("from bumi_server_high.teach.home_ui import UI_HTML\n")
    mid.append("from bumi_server_high.teach.workbench_ui import TEACH_HTML\n")
    mid.append("from bumi_server_high.teach.slots_handoff import (\n")
    mid.append("    TEACH_SLOTS_DATA, COURSE_HINTS,\n")
    mid.append("    _desktop_dir, _teach_handoff_dirs, _write_teach_handoff,\n")
    mid.append(")\n\n")

    # From LOG_DIR to just before UI_HTML
    mid.extend(ls[i_log:i_ui])
    # skip UI_HTML block
    # From after UI closing """ to TEACH_SLOTS — includes parse_intent and blank lines / comment
    # After ui_end is the closing """ line; next content starts ui_end+1
    # Between ui_end+1 and i_slots there may be blank lines and "# Scheme D..."
    # We skip slots block and teach html, then continue from i_index

    # Content after UI_HTML until TEACH_SLOTS (e.g. blank + comment before slots — skip if only comment for slots)
    # Actually after UI is blank lines then "# Scheme D" then TEACH_SLOTS. Skip all until index routes,
    # BUT we need parse_intent which is BEFORE UI_HTML!

    # Order in file:
    #   ... routes ... parse_intent ... UI_HTML ... TEACH_SLOTS ... TEACH_HTML ... @app.route /
    # So parse_intent is BEFORE UI — already included in i_log:i_ui. Good.

    # After teach html end -> rest of file (routes / teach pages / main)
    mid.extend(ls[th_end + 1 :])

    service_text = "".join(mid)

    # ZERO_AXES may be defined later in original — check
    if "ZERO_AXES" not in service_text:
        service_text = service_text.replace(
            "app = Flask(__name__)",
            "ZERO_AXES = {5, 6, 8, 12, 13, 17}\n\napp = Flask(__name__)",
            1,
        )

    write(PKG / "service.py", service_text)

    write(
        PKG / "main.py",
        '"""Unified entry for BumiServer High."""\n'
        "from __future__ import annotations\n\n"
        "def main(argv=None):\n"
        "    from bumi_server_high.service import main as _main\n"
        "    return _main()\n\n"
        "if __name__ == \"__main__\":\n"
        "    main()\n",
    )

    # Thin scripts entry
    write(
        SRC,
        "#!/usr/bin/env python3\n"
        '"""BumiServer entry — High bridge (classroom + teach).\n\n'
        "PC:  python scripts/bumi_server.py\n"
        "UI:  http://127.0.0.1:9550    Teach: /teach\n"
        '"""\n'
        "from __future__ import annotations\n\n"
        "import os\n"
        "import sys\n\n"
        "# Repo root on sys.path for `bumi_server_high` and `bumi_control`\n"
        "_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n"
        "if _ROOT not in sys.path:\n"
        "    sys.path.insert(0, _ROOT)\n\n"
        "from bumi_server_high.main import main\n\n"
        "if __name__ == \"__main__\":\n"
        "    main()\n",
    )
    print("done Phase A split")


# Inline paths module text (always used)
PATHS_PY = r'''"""Paths, DDS XML bootstrap, optional media/logger imports."""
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
'''


if __name__ == "__main__":
    main()
