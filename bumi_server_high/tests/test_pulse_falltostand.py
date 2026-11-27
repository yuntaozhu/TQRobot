"""Unit tests for two-stage pulse_falltostand (no DDS / robot)."""
from __future__ import annotations

import threading
import unittest
from typing import List, Tuple

from bumi_server_high.backends.dds_high_mode import DdsModeMixin


class _FakePulseHost(DdsModeMixin):
    """Minimal host for _pulse_falltostand_body with fake clock."""

    def __init__(self) -> None:
        self.mode = 1
        self.frames = 100
        self.connected = True
        self.log: List[str] = []
        self.sent: List[int] = []
        self.abort_event = threading.Event()
        self._t = 0.0
        self._pose = "lying"
        self.gyro = [0.0, 0.0, 0.0]
        self._stand_cooldown_until = 0.0
        self._stand_cooldown_reason = ""
        self._last_link_fail = None
        # scripted transitions: (at_time, mode, pose)
        self._script: List[Tuple[float, int, str]] = []

    def _add_log(self, msg: str) -> None:
        self.log.append(msg)

    def _log_diag(self, tag: str) -> None:
        self.log.append(f"DIAG {tag}")

    def _snapshot(self, tag: str) -> None:
        self.log.append(f"SNAP {tag}")

    def _matched(self, tag: str) -> None:
        return None

    def _dump_stand_fail(self, reason: str) -> None:
        self.log.append(f"FAIL {reason}")

    def _pose_name(self) -> str:
        return self._pose

    def _leg_error_count(self) -> int:
        return 0

    def hw_warn_snapshot(self) -> dict:
        return {"active": False, "level": "ok", "headline": "", "hot": []}

    def _status_age_sec(self) -> float:
        return 0.05

    def _cmd_readers_safe(self) -> int:
        return 1

    def aborted(self) -> bool:
        return self.abort_event.is_set()

    def preflight_dds(self, *, tag: str = "", max_age: float | None = None):
        return True, {
            "connected": True,
            "status_age": 0.0,
            "cmd_readers": 1,
            "frames": self.frames,
        }

    def _stall_tracker_begin(self) -> dict:
        return {"frames0": int(self.frames), "flat_since": None}

    def _stall_tracker_check(self, tracker: dict, **kwargs):
        if self.aborted():
            return "aborted"
        return None

    def _set_link_fail(self, reason: str, **kwargs) -> dict:
        return {"reason": reason, "msg": reason}

    def link_fail_payload(self):
        return None

    def clear_link_fail(self) -> None:
        return None

    def send(self, action: int, ver: float = 0.0, hor: float = 0.0, data_idx: int = 0,
             log: bool = True) -> bool:
        self.sent.append(int(action))
        return True

    def _pulse_now(self) -> float:
        return self._t

    def _pulse_sleep(self, sec: float) -> None:
        self._t += float(sec)
        self._apply_script()

    def _apply_script(self) -> None:
        while self._script and self._script[0][0] <= self._t + 1e-9:
            _, mode, pose = self._script.pop(0)
            self.mode = mode
            self._pose = pose
            self.frames += 1

    def schedule(self, at: float, mode: int, pose: str) -> None:
        self._script.append((at, mode, pose))
        self._script.sort(key=lambda x: x[0])


class TestPulseStandOk(unittest.TestCase):
    def test_modes(self):
        self.assertTrue(DdsModeMixin._pulse_stand_ok(1, "standing"))
        self.assertTrue(DdsModeMixin._pulse_stand_ok(2, "standing"))
        self.assertTrue(DdsModeMixin._pulse_stand_ok(8, "standing"))
        self.assertFalse(DdsModeMixin._pulse_stand_ok(27, "standing"))
        self.assertFalse(DdsModeMixin._pulse_stand_ok(8, "lying"))
        self.assertFalse(DdsModeMixin._pulse_stand_ok(1, "lying"))


class TestTwoStagePulse(unittest.TestCase):
    def test_late_27_then_mode8_standing_ok(self):
        """Mirrors log: enter 27 late, then stand in mode 8 — must not false-timeout."""
        h = _FakePulseHost()
        h.mode = 1
        h._pose = "lying"
        # After ~0.4s of Stage A (first pulses), still lying; at t=1.0 enter 27;
        # at t=1.5 leave 27 into greeting standing.
        # Use tiny stage windows so the fake clock stays small.
        h.schedule(1.0, 27, "transitional")
        h.schedule(1.5, 8, "standing")

        ok = h._pulse_falltostand_body(
            pulses=1,
            gap_s=0.05,
            wait_s=5.0,
            stage_a_observe_s=0.5,
            stage_a_groups=2,
            stage_b_window_s=2.0,
        )
        self.assertTrue(ok)
        self.assertTrue(any("stage_b_standing" in m for m in h.log))
        self.assertIn(12, h.sent)

    def test_stage_a_retries_second_group(self):
        h = _FakePulseHost()
        h.mode = 1
        h._pose = "lying"
        # First group+observe ends without 27; second group observe gets 27 then stand.
        h.schedule(0.9, 27, "lying")
        h.schedule(1.1, 2, "standing")

        ok = h._pulse_falltostand_body(
            pulses=1,
            gap_s=0.05,
            wait_s=5.0,
            stage_a_observe_s=0.4,
            stage_a_groups=3,
            stage_b_window_s=1.5,
        )
        self.assertTrue(ok)
        # at least one stop(17) + multiple 12 pulses across groups
        self.assertGreaterEqual(h.sent.count(12), 1)
        self.assertTrue(any("StageA group" in m for m in h.log))

    def test_stage_a_timeout_without_27(self):
        h = _FakePulseHost()
        h.mode = 1
        h._pose = "lying"
        ok = h._pulse_falltostand_body(
            pulses=1,
            gap_s=0.02,
            wait_s=1.0,
            stage_a_observe_s=0.2,
            stage_a_groups=2,
            stage_b_window_s=0.5,
        )
        self.assertFalse(ok)
        self.assertTrue(any("stage_a_timeout" in m for m in h.log))

    def test_protect_26_aborts_immediately(self):
        """P0-3: already in protect — no stand pulses."""
        h = _FakePulseHost()
        h.mode = 26
        h._pose = "lying"
        ok = h._pulse_falltostand_body(
            pulses=3,
            gap_s=0.05,
            wait_s=5.0,
            stage_a_observe_s=0.5,
            stage_a_groups=5,
            stage_b_window_s=2.0,
        )
        self.assertFalse(ok)
        self.assertTrue(any("reason=protect" in m for m in h.log))
        self.assertNotIn(12, h.sent)

    def test_protect_26_stops_after_first_pulse(self):
        """P0-3: entering 26 mid-group stops further pulses / groups."""
        h = _FakePulseHost()
        h.mode = 1
        h._pose = "lying"
        h.schedule(0.05, 26, "lying")
        ok = h._pulse_falltostand_body(
            pulses=3,
            gap_s=0.05,
            wait_s=8.0,
            stage_a_observe_s=0.4,
            stage_a_groups=5,
            stage_b_window_s=2.0,
        )
        self.assertFalse(ok)
        self.assertTrue(any("reason=protect" in m for m in h.log))
        # Must not empty-fire many groups after protect
        self.assertLessEqual(h.sent.count(12), 3)
        self.assertFalse(any("StageA group 3" in m for m in h.log))

    def test_abort_during_stage_a(self):
        h = _FakePulseHost()
        h.mode = 1
        h._pose = "lying"

        original_sleep = h._pulse_sleep

        def sleep_and_abort(sec: float) -> None:
            original_sleep(sec)
            if h._t >= 0.1:
                h.abort_event.set()

        h._pulse_sleep = sleep_and_abort  # type: ignore[method-assign]
        ok = h._pulse_falltostand_body(
            pulses=3,
            gap_s=0.05,
            wait_s=5.0,
            stage_a_observe_s=1.0,
            stage_a_groups=3,
            stage_b_window_s=2.0,
        )
        self.assertFalse(ok)
        self.assertTrue(any("aborted" in m for m in h.log))

    def test_already_in_27_lying_pulses_before_stage_b(self):
        h = _FakePulseHost()
        h.mode = 27
        h._pose = "lying"
        # After wake-up group, stand
        h.schedule(0.4, 8, "standing")
        ok = h._pulse_falltostand_body(
            pulses=3,
            gap_s=0.05,
            wait_s=3.0,
            stage_a_observe_s=0.2,
            stage_a_groups=1,
            stage_b_window_s=1.5,
        )
        self.assertTrue(ok)
        self.assertGreaterEqual(h.sent.count(12), 3)
        self.assertTrue(any("already in 27 + lying" in m for m in h.log))

    def test_pulse_group_finishes_even_after_early_27(self):
        h = _FakePulseHost()
        h.mode = 1
        h._pose = "lying"
        # Enter 27 on first pulse (after first sleep), but group must still send 3×12
        h.schedule(0.05, 27, "lying")
        h.schedule(0.5, 2, "standing")
        ok = h._pulse_falltostand_body(
            pulses=3,
            gap_s=0.05,
            wait_s=4.0,
            stage_a_observe_s=0.2,
            stage_a_groups=1,
            stage_b_window_s=2.0,
        )
        self.assertTrue(ok)
        self.assertEqual(h.sent.count(12), 3)
        self.assertTrue(any("继续打满本组" in m for m in h.log))

    def test_zombie27_reactivates_in_stage_b(self):
        h = _FakePulseHost()
        h.mode = 27
        h._pose = "lying"
        h.gyro = [0.0, 0.0, 0.0]
        # Stay zombie until reactivate pulses; then stand after t≈7s
        h.schedule(7.2, 2, "standing")
        ok = h._pulse_falltostand_body(
            pulses=3,
            gap_s=0.05,
            wait_s=12.0,
            stage_a_observe_s=0.2,
            stage_a_groups=1,
            stage_b_window_s=10.0,
        )
        self.assertTrue(ok)
        self.assertTrue(any("zombie27_reactivate" in m for m in h.log))
        # already-in-27 group (3) + at least one reactivate group (3)
        self.assertGreaterEqual(h.sent.count(12), 6)


if __name__ == "__main__":
    unittest.main()
