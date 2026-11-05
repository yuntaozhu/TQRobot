#!/usr/bin/env python3
"""Phase B5: split backends/dds_high.py into mixins (behavior-preserving)."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "bumi_server_high" / "backends" / "dds_high.py"
BAK = ROOT / "bumi_server_high" / "backends" / "dds_high.pre_b5.bak.py"
OUT = ROOT / "bumi_server_high" / "backends"


def slice_methods(lines: list[str], ranges: list[tuple[int, int]]) -> str:
    """ranges are 1-indexed inclusive start, exclusive end."""
    parts = []
    for a, b in ranges:
        parts.append("".join(lines[a - 1 : b - 1]))
    return "".join(parts)


def main() -> None:
    text = SRC.read_text(encoding="utf-8")
    if not BAK.exists():
        BAK.write_text(text, encoding="utf-8")
        print(f"backup {BAK.relative_to(ROOT)}")
    lines = text.splitlines(keepends=True)

    state_body = slice_methods(
        lines,
        [
            (75, 98),
            (181, 204),
            (427, 449),
            (918, 923),
            (1025, len(lines) + 1),
        ],
    )
    io_body = slice_methods(
        lines,
        [
            (98, 181),
            (204, 427),
            (1009, 1025),
        ],
    )
    mode_body = slice_methods(
        lines,
        [
            (449, 918),
            (923, 1009),
        ],
    )
    init_body = "".join(lines[48:74])  # __init__ only (1-index 49-74)

    state = f'''"""DDS High — logging / pose / get_state (Phase B5)."""
from __future__ import annotations

from datetime import datetime
import sys
import time

from bumi_control import MODE_NAMES, MOTOR_IDS
from bumi_control.types import cmd_axes_len
from bumi_server_high.core.constants import ignore_leg_gate
from bumi_server_high.core.runtime_log import (
    LOG_FILE,
    LOG_RING_MAX,
)


class DdsStateMixin:
{state_body}'''

    io = f'''"""DDS High — participant / match / send / read loop (Phase B5)."""
from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
import traceback

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode, cmd_axes_len, pack_cmd_axes
from bumi_control import MODE_NAMES

from bumi_server_high.core.paths import (
    LOCAL_IP,
    DDS_PATH,
    DDS_PEERS,
    SUBNET,
    _RESERVED,
    _nic_ipv4s,
    bind_domain_participant,
)
from bumi_server_high.core.constants import (
    ACTIONS,
    STATUS_TOPIC,
    CMD_TOPIC,
    SETMODE_TOPIC,
    ignore_leg_gate,
)
from bumi_server_high.core.runtime_log import LOG_FILE, _BOOT_TS


class DdsIoMixin:
{io_body}'''

    mode = f'''"""DDS High — prepare / recover / teach_ready mode ops (Phase B5)."""
from __future__ import annotations

import time

from bumi_control import MODE_NAMES
from bumi_control.types import cmd_axes_len, pack_cmd_axes
from bumi_server_high.core.constants import ignore_leg_gate
from bumi_server_high.core.session_fsm import Intent
from bumi_server_high.core.runtime_log import LOG_FILE


class DdsModeMixin:
{mode_body}'''

    main = f'''"""HighController DDS controller (Phase B5: mixin composition)."""
from __future__ import annotations

import os
import sys
import threading

from bumi_server_high.backends.dds_high_io import DdsIoMixin
from bumi_server_high.backends.dds_high_mode import DdsModeMixin
from bumi_server_high.backends.dds_high_state import DdsStateMixin
from bumi_server_high.core.session_fsm import SessionFSM
from bumi_server_high.core.watchdog import LinkWatchdog
from bumi_server_high.core.cmd_debounce import CmdDebouncer
from bumi_server_high.core.runtime_log import (
    LOG_FILE,
    LOG_RING_MAX,
    LOG_EXPORT_MAX_BYTES,
)


class BumiDDS(DdsStateMixin, DdsIoMixin, DdsModeMixin):
{init_body}
'''

    for name, content in (
        ("dds_high_state.py", state),
        ("dds_high_io.py", io),
        ("dds_high_mode.py", mode),
        ("dds_high.py", main),
    ):
        path = OUT / name
        if not content.endswith("\n"):
            content += "\n"
        path.write_text(content, encoding="utf-8")
        print(f"  {path.relative_to(ROOT)} ({content.count(chr(10))} lines)")

    print("Phase B5 dds_high split done")


if __name__ == "__main__":
    main()
