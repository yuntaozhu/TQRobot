"""Step4: shared execute_action_with_gate + llm gate parity (no DDS)."""
from __future__ import annotations

import unittest
from unittest import mock

from bumi_server_high.core.session_fsm import GateResult
from bumi_server_high.server.action_exec import (
    execute_action_with_gate,
    resolve_action,
)


class TestResolveAction(unittest.TestCase):
    def test_by_name_and_id(self):
        aid, name = resolve_action("endteach")
        self.assertEqual(aid, 9)
        self.assertEqual(name, "endteach")
        aid2, name2 = resolve_action(7)
        self.assertEqual(aid2, 7)
        self.assertEqual(name2, "startteach")

    def test_unknown(self):
        aid, name = resolve_action("not-a-real-action")
        self.assertIsNone(aid)
        self.assertEqual(name, "not-a-real-action")


class TestExecuteGate(unittest.TestCase):
    def test_no_controller(self):
        with mock.patch("bumi_server_high.server.action_exec.deps") as d:
            d.bumi = None
            body, code = execute_action_with_gate(17, source="api_llm")
            self.assertEqual(code, 503)
            self.assertFalse(body["ok"])
            self.assertEqual(body["source"], "api_llm")

    def test_session_busy_blocks_non_stop(self):
        bumi = mock.MagicMock()
        bumi.cw = object()
        bumi.mode = 1
        bumi.session.op_busy.return_value = True
        bumi.session.check.return_value = GateResult(
            ok=False, code="busy", msg="模式操作进行中", session="TEACH_READY"
        )
        bumi.session.state.value = "TEACH_READY"
        bumi.session.snapshot.return_value = {"state": "TEACH_READY"}
        bumi._pose_name.return_value = "standing"
        with mock.patch("bumi_server_high.server.action_exec.deps") as d:
            d.bumi = bumi
            d.dds_cmd_ready.return_value = (True, None)
            d.ZERO_AXES = {5, 6, 8, 9, 12, 13, 17}
            d.jog_halt = mock.MagicMock()
            body, code = execute_action_with_gate(1, source="api_llm")
            self.assertEqual(code, 200)
            self.assertFalse(body["ok"])
            self.assertTrue(body.get("session_blocked"))
            self.assertEqual(body.get("source"), "api_llm")
            bumi.send.assert_not_called()

    def test_teach_uses_pipeline_not_raw_send(self):
        from bumi_server_high.core.teach_pipeline import TeachActionResult

        bumi = mock.MagicMock()
        bumi.cw = object()
        bumi.mode = 1
        bumi.session.op_busy.return_value = False
        bumi.session.check.return_value = GateResult(
            ok=True, code="ok", msg="", session="IDLE"
        )
        bumi.session.snapshot.return_value = {}
        bumi._pose_name.return_value = "standing"
        bumi._leg_error_count.return_value = 0
        bumi.debouncer.allow.return_value = mock.Mock(ok=True, retry_after_sec=0, msg="")
        bumi.teach_start.return_value = TeachActionResult(
            ok=True,
            outcome="confirmed",
            teach_stage="recording",
            slot_id=0,
            workmode=11,
            confirmation_source="robot_mode",
            msg="ok",
        )
        bumi.teach_snapshot.return_value = {"teach_stage": "RECORDING"}
        with mock.patch("bumi_server_high.server.action_exec.deps") as d:
            d.bumi = bumi
            d.dds_cmd_ready.return_value = (True, None)
            d.ZERO_AXES = {5, 6, 8, 9, 12, 13, 17}
            d.jog_halt = mock.MagicMock()
            with mock.patch(
                "bumi_server_high.teach.ledger.apply_teach_outcome",
                return_value={"saved": False},
            ):
                body, code = execute_action_with_gate(7, source="api_llm")
        self.assertEqual(code, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body.get("outcome"), "confirmed")
        self.assertEqual(body.get("source"), "api_llm")
        bumi.teach_start.assert_called_once()
        bumi.send.assert_not_called()


class TestLlmSourceTag(unittest.TestCase):
    def test_denied_body_keeps_source_api_llm(self):
        """llm path must tag source; ok follows gate (not always true)."""
        bumi = mock.MagicMock()
        bumi.cw = object()
        bumi.mode = 1
        bumi.session.op_busy.return_value = True
        bumi.session.check.return_value = GateResult(
            ok=False, code="busy", msg="模式操作进行中", session="TEACH_READY"
        )
        bumi.session.state.value = "TEACH_READY"
        bumi.session.snapshot.return_value = {"state": "TEACH_READY"}
        bumi._pose_name.return_value = "standing"
        with mock.patch("bumi_server_high.server.action_exec.deps") as d:
            d.bumi = bumi
            d.dds_cmd_ready.return_value = (True, None)
            d.ZERO_AXES = {5, 6, 8, 9, 12, 13, 17}
            d.jog_halt = mock.MagicMock()
            body, code = execute_action_with_gate(1, source="api_llm")
        self.assertEqual(code, 200)
        self.assertFalse(body["ok"])
        self.assertEqual(body["source"], "api_llm")
        # Simulate llm response merge
        body.update({"text": "挥手", "intent": "swing", "action_id": 1})
        self.assertEqual(body["intent"], "swing")
        self.assertFalse(body["ok"])


if __name__ == "__main__":
    unittest.main()
