"""Step2 teach pipeline — mock robot, no DDS."""
from __future__ import annotations

import unittest

from bumi_server_high.core.teach_pipeline import (
    TeachStage,
    TeachTransaction,
    require_end_before_save,
    run_teach_end,
    run_teach_play,
    run_teach_save,
    run_teach_start,
)


class MockRobot:
    def __init__(self, mode: int = 1, pose: str = "standing", connected: bool = True):
        self.mode = mode
        self.pose = pose
        self.connected = connected
        self._abort = False
        self.sent = []

    def _pose_name(self) -> str:
        return self.pose

    def aborted(self) -> bool:
        return self._abort

    def send(self, action, ver=0.0, hor=0.0, data_idx=0, log=True) -> bool:
        self.sent.append((int(action), int(data_idx)))
        return True

    def wait_mode(self, target: int, timeout: float = 3.0) -> bool:
        if self._abort:
            return False
        self.mode = int(target)
        return True


class TestTeachPipeline(unittest.TestCase):
    def test_require_end_default_true(self):
        self.assertTrue(require_end_before_save())

    def test_start_rejects_non_standing_modes(self):
        robot = MockRobot(mode=0)
        tx = TeachTransaction()
        r = run_teach_start(robot, tx, slot_id=3)
        self.assertEqual(r.outcome, "rejected")
        self.assertFalse(r.ok)

    def test_start_confirms_mode_11_from_prepare(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        r = run_teach_start(robot, tx, slot_id=3)
        self.assertEqual(r.outcome, "confirmed")
        self.assertEqual(tx.stage, TeachStage.RECORDING)
        self.assertEqual(robot.sent[0][0], 7)
        self.assertEqual(robot.mode, 11)

    def test_start_confirms_mode_11_from_walk(self):
        robot = MockRobot(mode=2)
        tx = TeachTransaction()
        r = run_teach_start(robot, tx, slot_id=3)
        self.assertEqual(r.outcome, "confirmed")
        self.assertEqual(tx.stage, TeachStage.RECORDING)
        self.assertEqual(robot.mode, 11)

    def test_save_rejected_while_recording(self):
        robot = MockRobot(mode=11)
        tx = TeachTransaction()
        tx.stage = TeachStage.RECORDING
        tx.slot_id = 5
        r = run_teach_save(robot, tx, 5)
        self.assertEqual(r.outcome, "rejected")
        self.assertIn("结束示教", r.msg)

    def test_end_then_save_ok(self):
        robot = MockRobot(mode=11)
        tx = TeachTransaction()
        tx.stage = TeachStage.RECORDING
        tx.slot_id = 5

        def send_end(action, ver=0.0, hor=0.0, data_idx=0, log=True):
            robot.sent.append((int(action), int(data_idx)))
            if int(action) == 9:
                robot.mode = 12
            return True

        robot.send = send_end
        r_end = run_teach_end(robot, tx)
        self.assertEqual(r_end.outcome, "confirmed", r_end.msg)
        self.assertEqual(tx.stage, TeachStage.RECORDED)
        self.assertEqual(robot.sent[-1][0], 9)

        r_save = run_teach_save(robot, tx, 5)
        self.assertEqual(r_save.outcome, "confirmed", r_save.msg)
        self.assertEqual(tx.stage, TeachStage.SAVED)
        self.assertEqual(robot.sent[-1], (8, 5))
        self.assertTrue(r_save.ok)

    def test_save_without_end_when_required(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        tx.stage = TeachStage.IDLE
        r = run_teach_save(robot, tx, 2)
        self.assertEqual(r.outcome, "rejected")

    def test_play_stage_a_timeout(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        tx.stage = TeachStage.SAVED
        tx.slot_id = 5
        robot.wait_mode = lambda target, timeout=3.0: False
        r = run_teach_play(robot, tx, 5)
        self.assertEqual(r.outcome, "timeout")
        self.assertFalse(r.ok)

    def test_play_confirmed_leave_23(self):
        class R3:
            def __init__(self):
                self._modes = [1]
                self.connected = True
                self.sent = []
                self._abort = False

            @property
            def mode(self):
                return self._modes[-1]

            @mode.setter
            def mode(self, v):
                self._modes.append(int(v))

            def _pose_name(self):
                return "standing"

            def aborted(self):
                return False

            def send(self, action, ver=0.0, hor=0.0, data_idx=0, log=True):
                self.sent.append((int(action), int(data_idx)))
                return True

            def wait_mode(self, target, timeout=3.0):
                self.mode = 23
                self._modes.append(1)  # Stage B sees leave 23
                return True

        r3 = R3()
        tx3 = TeachTransaction()
        tx3.stage = TeachStage.SAVED
        tx3.slot_id = 5
        r = run_teach_play(r3, tx3, 5)
        self.assertEqual(r.outcome, "confirmed", r.msg)
        self.assertTrue(r.ok)
        self.assertEqual(r.confirmation_source, "robot_mode")
        self.assertTrue(any(s[0] == 10 for s in r3.sent))


if __name__ == "__main__":
    unittest.main()
