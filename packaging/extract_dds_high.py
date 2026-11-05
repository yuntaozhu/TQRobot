#!/usr/bin/env python3
"""Extract BumiDDS + log constants into dedicated modules (no circular imports)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SVC = ROOT / "bumi_server_high" / "service.py"
LOG_MOD = ROOT / "bumi_server_high" / "core" / "runtime_log.py"
DDS_MOD = ROOT / "bumi_server_high" / "backends" / "dds_high.py"


def main() -> None:
    text = SVC.read_text(encoding="utf-8")
    ls = text.splitlines(keepends=True)

    i_log = next(n for n, l in enumerate(ls) if l.startswith("LOG_DIR = "))
    i_cls = next(n for n, l in enumerate(ls) if l.startswith("class BumiDDS:"))
    i_flask = next(n for n, l in enumerate(ls) if l.startswith("# ── Flask"))

    # runtime_log: LOG_* and _BOOT_TS + file readers that don't need bumi at import
    # Keep _read_log_file_text in runtime_log; keep _log_bundle_header in service (needs bumi)

    log_consts = "".join(ls[i_log:i_cls])
    # Only keep through _read_log_file_text end; strip _log_bundle_header if present
    # Currently: LOG_* , _BOOT_TS, _read_log_file_text, _log_bundle_header, blank, class
    # Find _log_bundle_header
    i_bundle = next(n for n, l in enumerate(ls) if l.startswith("def _log_bundle_header"))
    log_part = "".join(ls[i_log:i_bundle])

    LOG_MOD.write_text(
        '"""Process log file path and ring export helpers."""\n'
        "from __future__ import annotations\n\n"
        "import os\n"
        "import time\n"
        "from datetime import datetime\n\n"
        "from bumi_server_high.core.paths import DATA_DIR\n\n"
        + log_part,
        encoding="utf-8",
    )
    print(f"wrote {LOG_MOD.relative_to(ROOT)}")

    cls = "".join(ls[i_cls:i_flask])
    DDS_MOD.write_text(
        '"""HighController DDS controller."""\n'
        "from __future__ import annotations\n\n"
        "import os\n"
        "import sys\n"
        "import time\n"
        "import threading\n"
        "import traceback\n"
        "import socket\n"
        "import subprocess\n"
        "from datetime import datetime\n\n"
        "from cyclonedds.domain import DomainParticipant\n"
        "from cyclonedds.topic import Topic\n"
        "from cyclonedds.pub import DataWriter\n"
        "from cyclonedds.sub import DataReader\n"
        "from cyclonedds.qos import Qos, Policy\n"
        "from cyclonedds.idl.types import uint16\n"
        "from bumi_control.types import ControlCmd, StatusData, SetMode, cmd_axes_len, pack_cmd_axes\n"
        "from bumi_control import MODE_NAMES, MOTOR_IDS\n\n"
        "from bumi_server_high.core.paths import LOCAL_IP, bind_domain_participant\n"
        "from bumi_server_high.core.constants import STATUS_TOPIC, CMD_TOPIC, SETMODE_TOPIC\n"
        "from bumi_server_high.core.runtime_log import LOG_FILE, LOG_RING_MAX, LOG_EXPORT_MAX_BYTES\n\n"
        + cls,
        encoding="utf-8",
    )
    print(f"wrote {DDS_MOD.relative_to(ROOT)}")

    # Rebuild service header + bundle + flask
    head = "".join(ls[:i_log])
    # Inject imports for log + BumiDDS after existing teach imports
    inject = (
        "from bumi_server_high.core.runtime_log import (\n"
        "    LOG_DIR, LOG_FILE, LOG_RING_MAX, LOG_EXPORT_MAX_BYTES, _BOOT_TS,\n"
        "    _read_log_file_text,\n"
        ")\n"
        "from bumi_server_high.backends.dds_high import BumiDDS\n\n"
    )
    # Remove duplicate if we already have similar — head ends at teach imports + blank before LOG_DIR
    mid = "".join(ls[i_bundle:i_cls])  # _log_bundle_header through blank before class
    tail = "".join(ls[i_flask:])

    # Drop cyclonedds/bumi_control imports from service if only used by BumiDDS?
    # service routes still use MODE_NAMES, ControlCmd maybe in speak? Keep them for safety.

    new_text = head + inject + mid + tail
    SVC.write_text(new_text, encoding="utf-8")
    print(f"rewrote {SVC.relative_to(ROOT)} ({new_text.count(chr(10))} lines)")


if __name__ == "__main__":
    main()
