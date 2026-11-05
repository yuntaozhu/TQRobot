"""DDS / session health snapshot for High bridge (no Low torque)."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Optional


def _env_sec(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


STATUS_STALE_SEC = _env_sec("BUMI_WD_STATUS_STALE_SEC", 5.0)
PLAY_STUCK_SEC = _env_sec("BUMI_WD_PLAY_STUCK_SEC", 45.0)
MODE_PLAY_TEACH = 23


@dataclass
class HealthReport:
    ok: bool
    dds_unhealthy: bool
    status_stale: bool
    no_cmd_readers: bool
    play_stuck: bool
    age_status_sec: float
    play_age_sec: float
    hint: str

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "dds_unhealthy": self.dds_unhealthy,
            "status_stale": self.status_stale,
            "no_cmd_readers": self.no_cmd_readers,
            "play_stuck": self.play_stuck,
            "age_status_sec": round(self.age_status_sec, 2),
            "play_age_sec": round(self.play_age_sec, 2),
            "hint": self.hint,
        }


class LinkWatchdog:
    """Track last status time and how long we have been in play-teach(23)."""

    def __init__(self):
        self._play_entered_at: float = 0.0
        self._last_play_warn_at: float = 0.0
        self._last_unhealthy_log_at: float = 0.0

    def note_mode(self, mode: int, now: Optional[float] = None) -> Optional[str]:
        """Update play-stuck timer. Return warning string at most every 15s."""
        now = now if now is not None else time.time()
        if mode == MODE_PLAY_TEACH:
            if self._play_entered_at <= 0:
                self._play_entered_at = now
            age = now - self._play_entered_at
            if age >= PLAY_STUCK_SEC and (now - self._last_play_warn_at) >= 15.0:
                self._last_play_warn_at = now
                return (
                    f"WATCHDOG play_stuck mode=23 for {int(age)}s — "
                    "请停止/急停/失能退出，勿连点 playteach/准备"
                )
            return None
        self._play_entered_at = 0.0
        return None

    def evaluate(
        self,
        *,
        last_status_t: float,
        cmd_readers: int,
        mode: int,
        connected: bool,
        now: Optional[float] = None,
    ) -> HealthReport:
        now = now if now is not None else time.time()
        age = (now - last_status_t) if last_status_t > 0 else 999.0
        status_stale = age > STATUS_STALE_SEC or (last_status_t > 0 and not connected)
        no_readers = cmd_readers == 0
        play_age = (
            (now - self._play_entered_at) if self._play_entered_at > 0 else 0.0
        )
        play_stuck = mode == MODE_PLAY_TEACH and play_age >= PLAY_STUCK_SEC
        dds_unhealthy = status_stale or no_readers

        hints = []
        if no_readers:
            hints.append("CmdWriter 无订阅者")
        if status_stale:
            hints.append(f"状态超时>{STATUS_STALE_SEC:.0f}s")
        if play_stuck:
            hints.append(f"播放示教卡死≈{int(play_age)}s，请退出23")
        hint = "；".join(hints) if hints else ""

        return HealthReport(
            ok=not dds_unhealthy and not play_stuck,
            dds_unhealthy=dds_unhealthy,
            status_stale=status_stale,
            no_cmd_readers=no_readers,
            play_stuck=play_stuck,
            age_status_sec=age if last_status_t > 0 else -1.0,
            play_age_sec=play_age,
            hint=hint,
        )

    def should_log_unhealthy(self, report: HealthReport, now: Optional[float] = None) -> bool:
        if report.ok:
            return False
        now = now if now is not None else time.time()
        if now - self._last_unhealthy_log_at < 10.0:
            return False
        self._last_unhealthy_log_at = now
        return True
