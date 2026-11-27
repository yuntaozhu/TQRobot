"""Unit tests for High-bridge session FSM (no DDS / robot required)."""
from __future__ import annotations

import unittest

from bumi_server_high.core.session_fsm import (
    Intent,
    SessionFSM,
    SessionState,
    evaluate,
    sync_session_from_robot,
)


class TestEvaluateTable(unittest.TestCase):
    def test_default_always_ok(self):
        r = evaluate(
            Intent.DEFAULT,
            session=SessionState.PREPARE_OP,
            robot_mode=23,
            pose="standing",
        )
        self.assertTrue(r.ok)
        self.assertEqual(r.code, "ok")

    def test_busy_blocks_prepare(self):
        r = evaluate(
            Intent.PREPARE,
            session=SessionState.TEACH_READY_OP,
            robot_mode=1,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "busy")

    def test_busy_blocks_generic_and_falltostand(self):
        for intent in (
            Intent.GENERIC_CMD,
            Intent.FALLTOSTAND,
            Intent.PLAYTEACH,
            Intent.PREPARE,
            Intent.TEACH_READY,
        ):
            r = evaluate(
                intent,
                session=SessionState.STAND_OP,
                robot_mode=0,
                pose="lying",
            )
            self.assertFalse(r.ok, msg=str(intent))
            self.assertEqual(r.code, "busy")

        stop = evaluate(
            Intent.DEFAULT,
            session=SessionState.STAND_OP,
            robot_mode=1,
            pose="lying",
        )
        self.assertTrue(stop.ok)

    def test_stand_op_begin_end(self):
        fsm = SessionFSM()
        a = fsm.begin_op(Intent.FALLTOSTAND, tag="起身")
        self.assertTrue(a.ok)
        self.assertEqual(fsm.state, SessionState.STAND_OP)
        self.assertTrue(fsm.snapshot()["op_busy"])

        denied = fsm.check(Intent.PREPARE, robot_mode=0, pose="lying")
        self.assertFalse(denied.ok)
        self.assertEqual(denied.code, "busy")

        denied_swing = fsm.check(Intent.GENERIC_CMD, robot_mode=0, pose="lying")
        self.assertFalse(denied_swing.ok)

        fsm.end_op(Intent.FALLTOSTAND)
        self.assertEqual(fsm.state, SessionState.IDLE)

    def test_play_while_mode_23_denied(self):
        r = evaluate(
            Intent.PLAYTEACH,
            session=SessionState.IDLE,
            robot_mode=23,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "in_playback")

    def test_generic_cmd_while_mode_23_denied(self):
        r = evaluate(
            Intent.GENERIC_CMD,
            session=SessionState.IDLE,
            robot_mode=23,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "in_playback")
        self.assertIn("23", r.msg)

    def test_default_while_mode_23_allowed(self):
        r = evaluate(
            Intent.DEFAULT,
            session=SessionState.TEACH_PLAY,
            robot_mode=23,
            pose="standing",
        )
        self.assertTrue(r.ok)

    def test_prepare_while_mode_23_denied(self):
        r = evaluate(
            Intent.PREPARE,
            session=SessionState.IDLE,
            robot_mode=23,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "in_playback")
        self.assertIn("23", r.msg)

    def test_prepare_while_session_teach_play(self):
        r = evaluate(
            Intent.PREPARE,
            session=SessionState.TEACH_PLAY,
            robot_mode=2,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "in_playback")

    def test_startteach_allows_prepare_or_walk_standing(self):
        bad_mode = evaluate(
            Intent.STARTTEACH,
            session=SessionState.IDLE,
            robot_mode=0,
            pose="standing",
        )
        self.assertFalse(bad_mode.ok)
        self.assertEqual(bad_mode.code, "bad_mode")

        bad_pose = evaluate(
            Intent.STARTTEACH,
            session=SessionState.IDLE,
            robot_mode=1,
            pose="lying",
        )
        self.assertFalse(bad_pose.ok)
        self.assertEqual(bad_pose.code, "bad_pose")

        ok_prep = evaluate(
            Intent.STARTTEACH,
            session=SessionState.IDLE,
            robot_mode=1,
            pose="standing",
        )
        self.assertTrue(ok_prep.ok)

        ok_walk = evaluate(
            Intent.STARTTEACH,
            session=SessionState.IDLE,
            robot_mode=2,
            pose="standing",
        )
        self.assertTrue(ok_walk.ok)

    def test_protect_blocks_motion(self):
        r = evaluate(
            Intent.PLAYTEACH,
            session=SessionState.IDLE,
            robot_mode=26,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "protect")

    def test_play_from_walk_ok(self):
        r = evaluate(
            Intent.PLAYTEACH,
            session=SessionState.IDLE,
            robot_mode=2,
            pose="standing",
        )
        self.assertTrue(r.ok)

    def test_saveteach_lying_denied(self):
        r = evaluate(
            Intent.SAVETEACH,
            session=SessionState.IDLE,
            robot_mode=1,
            pose="lying",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "bad_pose")

    def test_endteach_requires_recording(self):
        bad = evaluate(
            Intent.ENDTEACH,
            session=SessionState.IDLE,
            robot_mode=1,
            pose="standing",
        )
        self.assertFalse(bad.ok)
        self.assertEqual(bad.code, "bad_mode")

        ok_mode = evaluate(
            Intent.ENDTEACH,
            session=SessionState.IDLE,
            robot_mode=11,
            pose="standing",
        )
        self.assertTrue(ok_mode.ok)

        ok_sess = evaluate(
            Intent.ENDTEACH,
            session=SessionState.TEACH_RECORD,
            robot_mode=1,
            pose="standing",
        )
        self.assertTrue(ok_sess.ok)

    def test_saveteach_allows_mode_12(self):
        r = evaluate(
            Intent.SAVETEACH,
            session=SessionState.IDLE,
            robot_mode=12,
            pose="standing",
        )
        self.assertTrue(r.ok)

    def test_saveteach_rejects_mode_11(self):
        r = evaluate(
            Intent.SAVETEACH,
            session=SessionState.IDLE,
            robot_mode=11,
            pose="standing",
        )
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "bad_order")


class TestSyncFromRobot(unittest.TestCase):
    def test_sync_to_play(self):
        self.assertEqual(
            sync_session_from_robot(SessionState.IDLE, 23),
            SessionState.TEACH_PLAY,
        )

    def test_busy_not_overwritten(self):
        self.assertEqual(
            sync_session_from_robot(SessionState.PREPARE_OP, 23),
            SessionState.PREPARE_OP,
        )

    def test_leave_play_to_idle(self):
        self.assertEqual(
            sync_session_from_robot(SessionState.TEACH_PLAY, 1),
            SessionState.IDLE,
        )


class TestSessionFSM(unittest.TestCase):
    def test_begin_end_exclusive(self):
        fsm = SessionFSM()
        a = fsm.begin_op(Intent.PREPARE, tag="准备")
        self.assertTrue(a.ok)
        self.assertEqual(fsm.state, SessionState.PREPARE_OP)

        b = fsm.begin_op(Intent.TEACH_READY, tag="teach_ready")
        self.assertFalse(b.ok)
        self.assertEqual(b.code, "busy")

        fsm.end_op(Intent.PREPARE)
        self.assertEqual(fsm.state, SessionState.IDLE)

        c = fsm.begin_op(Intent.TEACH_READY, tag="teach_ready")
        self.assertTrue(c.ok)
        fsm.end_op(Intent.TEACH_READY)

    def test_check_play_spam_after_sync(self):
        fsm = SessionFSM()
        fsm.note_robot_mode(23)
        self.assertEqual(fsm.state, SessionState.TEACH_PLAY)
        r = fsm.check(Intent.PLAYTEACH, robot_mode=23, pose="standing")
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "in_playback")

    def test_snapshot_keys(self):
        fsm = SessionFSM()
        snap = fsm.snapshot(robot_mode=1, pose="standing")
        self.assertEqual(snap["session"], "idle")
        self.assertFalse(snap["op_busy"])
        self.assertEqual(snap["robot_mode"], 1)


if __name__ == "__main__":
    unittest.main()
