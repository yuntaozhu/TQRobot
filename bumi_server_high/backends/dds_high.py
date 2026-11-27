"""HighController DDS controller (Phase B5: mixin composition)."""
from __future__ import annotations

import os
import sys
import threading

from bumi_server_high.backends.dds_high_io import DdsIoMixin
from bumi_server_high.backends.dds_high_mode import DdsModeMixin
from bumi_server_high.backends.dds_high_state import DdsStateMixin
from bumi_server_high.backends.dds_high_teach import DdsTeachMixin
from bumi_server_high.core.session_fsm import SessionFSM
from bumi_server_high.core.teach_pipeline import TeachTransaction
from bumi_server_high.core.watchdog import LinkWatchdog
from bumi_server_high.core.cmd_debounce import CmdDebouncer
from bumi_server_high.core.runtime_log import (
    LOG_FILE,
    LOG_RING_MAX,
    LOG_EXPORT_MAX_BYTES,
)


class BumiDDS(DdsStateMixin, DdsIoMixin, DdsModeMixin, DdsTeachMixin):
    def __init__(self):
        self.dp = None; self.cw = None; self.sr = None; self.mw = None
        self._lock = threading.RLock(); self._running = False
        self.mode = -1; self.battery = 0; self.battery_temp = 0
        self.accel = [0.0]*3; self.gyro = [0.0]*3; self.quat = [0.0]*4
        self.motors = {}; self.timestamp = 0; self.connected = False
        self.log = []; self._last_swing_frame = 0; self._swing_sent = False
        self._last_status_t = 0.0
        self.frames = 0
        self._prepare_lock = threading.Lock()
        # Shared by recover / teach_ready / prepare / switch / falltostand (mode ops).
        self._recover_lock = threading.Lock()
        self._last_force_failed = False
        # P1: after force-collapse, block falltostand for a cool-down window.
        self._stand_cooldown_until = 0.0
        self._stand_cooldown_reason = ""
        # Last preflight/stalled failure payload for API ({reason, msg, status_age, ...}).
        self._last_link_fail = None
        # Set by default/stop (17); exclusive WAIT / pulse loops poll and early-exit.
        self.abort_event = threading.Event()
        self._fp = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        self._last_match = ""
        self.session = SessionFSM(log=self._add_log)
        self.teach_tx = TeachTransaction(log=self._add_log)
        self.watchdog = LinkWatchdog()
        self.debouncer = CmdDebouncer()
        self._last_health = None
        self._add_log(f"LOG_FILE {LOG_FILE}")
        self._add_log(f"python={sys.version.split()[0]} cwd={os.getcwd()}")
        self._add_log(f"LOG_RING_MAX={LOG_RING_MAX} export_cap_bytes={LOG_EXPORT_MAX_BYTES}")
        self._add_log("SESSION_FSM ready (B1)")
        self._add_log("WATCHDOG+DEBOUNCE ready (B2/B3)")
        self._add_log("TEACH_PIPELINE ready (Step2)")
        self._log_network()

    def request_abort(self, reason: str = "stop") -> None:
        self.abort_event.set()
        self._add_log(f"ABORT set reason={reason}")
        try:
            self.teach_on_abort()
        except Exception:
            pass

    def clear_abort(self) -> None:
        self.abort_event.clear()

    def aborted(self) -> bool:
        return bool(self.abort_event.is_set())


