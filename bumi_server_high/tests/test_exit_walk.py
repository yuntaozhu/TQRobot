"""Unit tests for exit_walk soft/force split (no DDS / robot)."""
from __future__ import annotations

import threading
import unittest
from typing import List
from unittest import mock

from bumi_server_high.backends.dds_high_mode import DdsModeMixin


class _FakeExitHost(DdsModeMixin):
    def __init__(self) -> None:
        self.mode = 2
        self.frames = 1000
        self.connected = True
        self.log: List[str] = []
        self.sent: List[int] = []
        self.abort_event = threading.Event()
        self._pose = "standing"
        self._leg_n = 0
        self._last_force_failed = False
        self._last_link_fail = None
        self._stand_cooldown_until = 0.0
        self._stand_cooldown_reason = ""
        self.gyro = [0.0, 0.0, 0.0]
        self.mw = None
        self._mode_script: List[tuple] = []  # (after_n_sends_of_5, new_mode)

    def _add_log(self, msg: str) -> None:
        self.log.append(msg)

    def _snapshot(self, tag: str) -> None:
        self.log.append(f"SNAP {tag}")

    def _pose_name(self) -> str:
        return self._pose

    def _leg_error_count(self) -> int:
        return int(self._leg_n)

    def aborted(self) -> bool:
        return self.abort_event.is_set()

    def clear_abort(self) -> None:
        self.abort_event.clear()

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
        self._last_link_fail = {"reason": reason, "msg": reason}
        return self._last_link_fail

    def link_fail_payload(self):
        return self._last_link_fail

    def clear_link_fail(self) -> None:
        self._last_link_fail = None

    def wait_mode(self, target: int, timeout: float = 3.0) -> bool:
        return self.mode == target

    def send(self, action: int, ver: float = 0.0, hor: float = 0.0, data_idx: int = 0,
             log: bool = True) -> bool:
        self.sent.append(int(action))
        if int(action) == 5 and self._mode_script:
            after_n, new_mode = self._mode_script[0]
            n5 = self.sent.count(5)
            if n5 >= after_n:
                self.mode = new_mode
                self._mode_script.pop(0)
        return True


class TestSoftExitWalk(unittest.TestCase):
    def test_soft_multi_pass_refuses_force_when_still_walk(self):
        h = _FakeExitHost()
        h.mode = 2
        h._pose = "standing"
        h._leg_n = 0
        h.SOFT_EXIT_WALK_WAIT_S = 0.02
        h.SOFT_EXIT_WALK_PASSES = 3
        ok = h.exit_walk_toward_enable(force_disable=False)
        self.assertFalse(ok)
        self.assertEqual(h.mode, 2)
        self.assertTrue(any("soft pass 1/3" in m for m in h.log))
        self.assertTrue(any("soft pass 3/3" in m for m in h.log))
        self.assertEqual(h.sent.count(6), 3)  # SWITCH ×3
        self.assertNotIn(5, h.sent)  # no force START
        self.assertTrue(any("refused_force" in m for m in h.log))

    def test_soft_exits_early_when_mode_leaves_walk(self):
        h = _FakeExitHost()
        h.mode = 2
        h._pose = "standing"
        h.SOFT_EXIT_WALK_WAIT_S = 0.05
        h.SOFT_EXIT_WALK_PASSES = 3

        orig_send = h.send

        def send_flip(action, ver=0.0, hor=0.0, data_idx=0, log=True):
            ok = orig_send(action, ver, hor, data_idx, log=log)
            if int(action) == 6:
                h.mode = 1
            return ok

        h.send = send_flip  # type: ignore[method-assign]
        ok = h.exit_walk_toward_enable(force_disable=False)
        self.assertTrue(ok)
        self.assertEqual(h.mode, 1)
        self.assertEqual(h.sent.count(6), 1)
        self.assertFalse(any("soft pass 2/3" in m for m in h.log))

    def test_soft_skipped_when_high_leg_err(self):
        h = _FakeExitHost()
        h.mode = 2
        h._leg_n = 13
        with mock.patch(
            "bumi_server_high.backends.dds_high_mode.ignore_leg_gate",
            return_value=False,
        ):
            ok = h.exit_walk_toward_enable(force_disable=False)
        self.assertFalse(ok)
        self.assertTrue(any("跳过 soft" in m for m in h.log))
        self.assertNotIn(6, h.sent)  # no SWITCH soft attempt

    def test_soft_attempted_when_high_leg_but_ignore_on(self):
        """P0-2: ignore_leg_gate must not skip soft."""
        h = _FakeExitHost()
        h.mode = 2
        h._pose = "standing"
        h._leg_n = 13
        h.SOFT_EXIT_WALK_WAIT_S = 0.02
        h.SOFT_EXIT_WALK_PASSES = 2
        with mock.patch(
            "bumi_server_high.backends.dds_high_mode.ignore_leg_gate",
            return_value=True,
        ):
            ok = h.exit_walk_toward_enable(force_disable=False)
        self.assertFalse(ok)  # still walk after soft
        self.assertTrue(any("仍尝试 soft" in m for m in h.log))
        self.assertTrue(any("soft pass 1/2" in m for m in h.log))
        self.assertIn(6, h.sent)  # SWITCH attempted


class TestStandCooldown(unittest.TestCase):
    def test_mark_blocks_pulse_falltostand(self):
        h = _FakeExitHost()
        h.mode = 1
        h._pose = "lying"
        h._stand_cooldown_until = 0.0
        h.try_mode_op = lambda *a, **k: True  # type: ignore[attr-defined]
        h.release_mode_op = lambda: None  # type: ignore[attr-defined]
        h._mark_stand_cooldown("collapsed_after_force", sec=30.0)
        ok = h.pulse_falltostand(
            pulses=1, gap_s=0.01, wait_s=1.0, _holding_mode_lock=True
        )
        self.assertFalse(ok)
        self.assertEqual(h._last_link_fail.get("reason"), "stand_cooldown")
        self.assertTrue(any("stand_cooldown" in m for m in h.log))
        self.assertNotIn(12, h.sent)


class TestForceExitWalk(unittest.TestCase):
    def test_force_skips_soft_and_reaches_enable(self):
        h = _FakeExitHost()
        h.mode = 2
        h._pose = "standing"
        # First START → 30, second START → 0
        h._mode_script = [(1, 30), (2, 0)]
        ok = h.exit_walk_toward_enable(force_disable=True)
        self.assertTrue(ok)
        self.assertEqual(h.mode, 0)
        self.assertTrue(any("FORCE skip soft" in m for m in h.log))
        self.assertFalse(any("soft pass" in m for m in h.log))
        self.assertIn(5, h.sent)
        self.assertFalse(h._last_force_failed)

    def test_force_failed_sticky_blocks_retry(self):
        h = _FakeExitHost()
        h.mode = 2
        h._pose = "standing"
        h._leg_n = 13
        h._last_force_failed = True
        ok = h.exit_walk_toward_enable(force_disable=True)
        self.assertFalse(ok)
        self.assertTrue(any("force_failed_sticky" in m for m in h.log))
        self.assertNotIn(5, h.sent)


class TestAbortClearHelpers(unittest.TestCase):
    def test_clear_force_failed_when_left_walk(self):
        h = _FakeExitHost()
        h._last_force_failed = True
        h.mode = 1
        h._leg_n = 13
        h._clear_force_failed_if_recovered()
        self.assertFalse(h._last_force_failed)


if __name__ == "__main__":
    unittest.main()
