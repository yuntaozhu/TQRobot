"""Per-command cooldown to stop HTTP spam (playteach / switch / falltostand)."""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


def _env_sec(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


# action_id → cooldown seconds (0 = no debounce)
DEFAULT_COOLDOWNS: Dict[int, float] = {
    6: 1.5,   # switch / prepare
    7: 2.0,   # startteach
    8: 1.0,   # saveteach
    9: 1.5,   # endteach
    10: 2.5,  # playteach
    12: 2.0,  # falltostand
    13: 2.0,  # standtofall
}


@dataclass(frozen=True)
class DebounceResult:
    ok: bool
    code: str
    msg: str
    retry_after_sec: float = 0.0


class CmdDebouncer:
    def __init__(self, cooldowns: Optional[Dict[int, float]] = None):
        self._lock = threading.Lock()
        self._last: Dict[Tuple[int, int], float] = {}
        self._cooldowns = dict(cooldowns or DEFAULT_COOLDOWNS)
        # Global scale, e.g. BUMI_CMD_DEBOUNCE_SCALE=0 disables all
        self._scale = _env_sec("BUMI_CMD_DEBOUNCE_SCALE", 1.0)

    def cooldown_for(self, action_id: int) -> float:
        if self._scale <= 0:
            return 0.0
        base = self._cooldowns.get(int(action_id), 0.0)
        return base * self._scale

    def check(self, action_id: int, index: int = 0) -> DebounceResult:
        """Non-mutating peek."""
        cd = self.cooldown_for(action_id)
        if cd <= 0:
            return DebounceResult(True, "ok", "无冷却")
        key = (int(action_id), int(index))
        now = time.time()
        with self._lock:
            last = self._last.get(key, 0.0)
        elapsed = now - last
        if last > 0 and elapsed < cd:
            left = round(cd - elapsed, 2)
            return DebounceResult(
                False,
                "debounce",
                f"指令冷却中，请 {left}s 后再试（防连点）",
                retry_after_sec=left,
            )
        return DebounceResult(True, "ok", "允许")

    def allow(self, action_id: int, index: int = 0) -> DebounceResult:
        """Check and, if allowed, stamp the time."""
        cd = self.cooldown_for(action_id)
        if cd <= 0:
            return DebounceResult(True, "ok", "无冷却")
        key = (int(action_id), int(index))
        now = time.time()
        with self._lock:
            last = self._last.get(key, 0.0)
            elapsed = now - last
            if last > 0 and elapsed < cd:
                left = round(cd - elapsed, 2)
                return DebounceResult(
                    False,
                    "debounce",
                    f"指令冷却中，请 {left}s 后再试（防连点）",
                    retry_after_sec=left,
                )
            self._last[key] = now
        return DebounceResult(True, "ok", "允许")

    def clear(self, action_id: Optional[int] = None) -> None:
        with self._lock:
            if action_id is None:
                self._last.clear()
            else:
                drop = [k for k in self._last if k[0] == int(action_id)]
                for k in drop:
                    del self._last[k]
