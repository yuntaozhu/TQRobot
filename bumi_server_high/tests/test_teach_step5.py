"""Step5 mock expansion: happy path, timeout cleanup, abort/link, concurrent reject, llm gates."""
from __future__ import annotations

import unittest
from unittest import mock

from bumi_server_high.core.session_fsm import GateResult
from bumi_server_high.core.teach_pipeline import (
    TeachStage,
    TeachTransaction,
    run_teach_end,
    run_teach_play,
    run_teach_save,
    run_teach_start,
)
from bumi_server_high.server.action_exec import execute_action_with_gate
from bumi_server_high.server.intent import parse_intent


class MockRobot:
    def __init__(self, mode: int = 1, pose: str = "standing", connected: bool = True):
        self.mode = mode
        self.pose = pose
        self.connected = connected
        self._abort = False
        self.sent = []
        self.send_ok = True

    def _pose_name(self) -> str:
        return self.pose

    def aborted(self) -> bool:
        return self._abort

    def send(self, action, ver=0.0, hor=0.0, data_idx=0, log=True) -> bool:
        if not self.send_ok:
            return False
        self.sent.append((int(action), int(data_idx)))
        return True

    def wait_mode(self, target: int, timeout: float = 3.0) -> bool:
        if self._abort:
            return False
        self.mode = int(target)
        return True


class TestHappyPath(unittest.TestCase):
    def test_full_cycle_1_11_12_save_23_1(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()

        def send(action, ver=0.0, hor=0.0, data_idx=0, log=True):
            robot.sent.append((int(action), int(data_idx)))
            a = int(action)
            if a == 7:
                robot.mode = 11
            elif a == 9:
                robot.mode = 12
            elif a == 8:
                robot.mode = 1
            elif a == 10:
                robot.mode = 23
            return True

        robot.send = send
        # start
        r0 = run_teach_start(robot, tx, slot_id=11)
        self.assertEqual(r0.outcome, "confirmed", r0.msg)
        self.assertEqual(tx.stage, TeachStage.RECORDING)
        self.assertEqual(robot.mode, 11)
        # end
        r1 = run_teach_end(robot, tx)
        self.assertEqual(r1.outcome, "confirmed", r1.msg)
        self.assertEqual(tx.stage, TeachStage.RECORDED)
        # save
        r2 = run_teach_save(robot, tx, 11)
        self.assertEqual(r2.outcome, "confirmed", r2.msg)
        self.assertEqual(tx.stage, TeachStage.SAVED)
        self.assertEqual(robot.sent[-1], (8, 11))
        # play: Stage A → 23, Stage B leave to 1
        orig_wait = robot.wait_mode

        def wait_play(target, timeout=3.0):
            ok = orig_wait(target, timeout)
            if int(target) == 23 and ok:
                robot.mode = 1
            return ok

        robot.wait_mode = wait_play
        r3 = run_teach_play(robot, tx, 11)
        self.assertEqual(r3.outcome, "confirmed", r3.msg)
        self.assertTrue(r3.ok)
        self.assertEqual(r3.confirmation_source, "robot_mode")
        self.assertEqual(robot.mode, 1)
        self.assertEqual(tx.stage, TeachStage.SAVED)


class TestRejectsAndTimeouts(unittest.TestCase):
    def test_start_rejects_lying(self):
        robot = MockRobot(mode=1, pose="lying")
        r = run_teach_start(robot, TeachTransaction(), slot_id=1)
        self.assertEqual(r.outcome, "rejected")
        self.assertIn("站立", r.msg)

    def test_save_rejects_bad_slot(self):
        robot = MockRobot(mode=12)
        tx = TeachTransaction()
        tx.stage = TeachStage.RECORDED
        r = run_teach_save(robot, tx, 0)
        self.assertEqual(r.outcome, "rejected")
        self.assertIn("槽位", r.msg)

    def test_start_timeout_does_not_enter_recording(self):
        robot = MockRobot(mode=1)
        robot.wait_mode = lambda target, timeout=3.0: False
        tx = TeachTransaction()
        r = run_teach_start(robot, tx, slot_id=4)
        self.assertEqual(r.outcome, "timeout")
        self.assertEqual(tx.stage, TeachStage.IDLE)
        self.assertFalse(r.ok)

    def test_end_timeout_stays_recording(self):
        robot = MockRobot(mode=11)
        tx = TeachTransaction()
        tx.stage = TeachStage.RECORDING
        tx.slot_id = 4
        with mock.patch.object(TeachTransaction, "END_TIMEOUT_S", 0.15):
            r = run_teach_end(robot, tx)
        self.assertEqual(r.outcome, "timeout")
        self.assertEqual(tx.stage, TeachStage.RECORDING)
        self.assertFalse(r.ok)


class TestAbortAndLink(unittest.TestCase):
    def test_start_aborted_marks_idle(self):
        robot = MockRobot(mode=1)

        def wait_abort(target, timeout=3.0):
            robot._abort = True
            return False

        robot.wait_mode = wait_abort
        tx = TeachTransaction()
        r = run_teach_start(robot, tx, slot_id=2)
        self.assertEqual(r.outcome, "aborted")
        self.assertEqual(tx.stage, TeachStage.IDLE)
        # aborted must not look saveable as RECORDING
        r_save = run_teach_save(robot, tx, 2)
        self.assertEqual(r_save.outcome, "rejected")

    def test_send_fail_link_failed(self):
        robot = MockRobot(mode=1)
        robot.send_ok = False
        r = run_teach_start(robot, TeachTransaction(), slot_id=2)
        self.assertEqual(r.outcome, "link_failed")

    def test_play_link_failed_mid_stage_b(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        tx.stage = TeachStage.SAVED
        tx.slot_id = 5

        def wait_enter(target, timeout=3.0):
            robot.mode = 23
            return True

        robot.wait_mode = wait_enter
        # After enter 23, drop link while still in 23
        robot.connected = False
        with mock.patch.object(TeachTransaction, "PLAY_DONE_S", 0.3):
            r = run_teach_play(robot, tx, 5)
        self.assertEqual(r.outcome, "link_failed")
        self.assertEqual(tx.stage, TeachStage.IDLE)
        self.assertFalse(r.ok)

    def test_play_aborted_mid_stage_b(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        tx.stage = TeachStage.SAVED
        tx.slot_id = 6

        def wait_enter(target, timeout=3.0):
            robot.mode = 23
            return True

        robot.wait_mode = wait_enter
        robot._abort = True
        with mock.patch.object(TeachTransaction, "PLAY_DONE_S", 0.3):
            r = run_teach_play(robot, tx, 6)
        self.assertEqual(r.outcome, "aborted")
        self.assertEqual(tx.stage, TeachStage.IDLE)


class TestConcurrentReject(unittest.TestCase):
    def test_second_start_while_recording(self):
        robot = MockRobot(mode=11)
        tx = TeachTransaction()
        tx.stage = TeachStage.RECORDING
        tx.slot_id = 1
        # mode still 11 — start gate also needs mode 1, so force mode 1 to hit stage check
        robot.mode = 1
        r = run_teach_start(robot, tx, slot_id=2)
        self.assertEqual(r.outcome, "rejected")
        self.assertIn("已在录制", r.msg)

    def test_start_while_playing(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        tx.stage = TeachStage.PLAYING
        tx.slot_id = 1
        r = run_teach_start(robot, tx, slot_id=1)
        self.assertEqual(r.outcome, "rejected")
        self.assertIn("播放中", r.msg)

    def test_play_while_already_playing(self):
        robot = MockRobot(mode=23)
        tx = TeachTransaction()
        tx.stage = TeachStage.PLAYING
        tx.slot_id = 3
        r = run_teach_play(robot, tx, 3)
        self.assertEqual(r.outcome, "rejected")

    def test_second_start_after_confirmed_rejected(self):
        robot = MockRobot(mode=1)
        tx = TeachTransaction()
        r1 = run_teach_start(robot, tx, slot_id=8)
        self.assertEqual(r1.outcome, "confirmed")
        # Stage stays RECORDING even if mode temporarily looks like prepare
        robot.mode = 1
        r2 = run_teach_start(robot, tx, slot_id=9)
        self.assertEqual(r2.outcome, "rejected")
        self.assertIn("已在录制", r2.msg)


class TestLlmGatesStep5(unittest.TestCase):
    def test_intent_teach_phrases(self):
        self.assertEqual(parse_intent("开始示教")[1], 7)
        self.assertEqual(parse_intent("结束示教")[1], 9)
        self.assertEqual(parse_intent("保存示教")[1], 8)
        self.assertEqual(parse_intent("播放示教")[1], 10)
        # 「停止录制」 must not become default(17)
        self.assertEqual(parse_intent("停止录制")[1], 9)

    def test_llm_source_denied_on_endteach_gate(self):
        bumi = mock.MagicMock()
        bumi.cw = object()
        bumi.mode = 1  # not recording
        bumi.session.op_busy.return_value = False
        bumi.session.check.return_value = GateResult(
            ok=False, code="need_recording", msg="结束示教需要录制中", session="IDLE"
        )
        bumi.session.snapshot.return_value = {}
        bumi._pose_name.return_value = "standing"
        bumi.debouncer.allow.return_value = mock.Mock(ok=True, retry_after_sec=0, msg="")
        with mock.patch("bumi_server_high.server.action_exec.deps") as d:
            d.bumi = bumi
            d.dds_cmd_ready.return_value = (True, None)
            d.ZERO_AXES = {5, 6, 8, 9, 12, 13, 17}
            d.jog_halt = mock.MagicMock()
            body, code = execute_action_with_gate(9, source="api_llm")
        self.assertEqual(code, 200)
        self.assertFalse(body["ok"])
        self.assertTrue(body.get("session_blocked"))
        self.assertEqual(body["source"], "api_llm")
        bumi.teach_end.assert_not_called()
        bumi.send.assert_not_called()

    def test_llm_saveteach_goes_pipeline(self):
        from bumi_server_high.core.teach_pipeline import TeachActionResult

        bumi = mock.MagicMock()
        bumi.cw = object()
        bumi.mode = 12
        bumi.session.op_busy.return_value = False
        bumi.session.check.return_value = GateResult(
            ok=True, code="ok", msg="", session="IDLE"
        )
        bumi.session.snapshot.return_value = {}
        bumi._pose_name.return_value = "standing"
        bumi.debouncer.allow.return_value = mock.Mock(ok=True, retry_after_sec=0, msg="")
        bumi.teach_save.return_value = TeachActionResult(
            ok=False,
            outcome="rejected",
            teach_stage="recording",
            slot_id=5,
            workmode=11,
            confirmation_source="none",
            msg="仍在录制",
        )
        bumi.teach_snapshot.return_value = {}
        with mock.patch("bumi_server_high.server.action_exec.deps") as d:
            d.bumi = bumi
            d.dds_cmd_ready.return_value = (True, None)
            d.ZERO_AXES = {5, 6, 8, 9, 12, 13, 17}
            d.jog_halt = mock.MagicMock()
            with mock.patch(
                "bumi_server_high.teach.ledger.apply_teach_outcome",
                return_value=None,
            ):
                body, code = execute_action_with_gate(
                    8, index=5, source="api_llm"
                )
        self.assertEqual(code, 200)
        self.assertFalse(body["ok"])
        self.assertEqual(body.get("outcome"), "rejected")
        self.assertEqual(body["source"], "api_llm")
        bumi.teach_save.assert_called_once()
        bumi.send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
