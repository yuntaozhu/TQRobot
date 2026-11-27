"""Step1: ENDTEACH(9) is routable; intent + TEACH_ACTIONS aligned (no DDS)."""
from __future__ import annotations

import unittest

from bumi_server_high.core.cmd_debounce import CmdDebouncer
from bumi_server_high.core.constants import ACTIONS, TEACH_ACTION_IDS, TEACH_ACTIONS
from bumi_server_high.server.intent import parse_intent


class TestTeachActionsStep1(unittest.TestCase):
    def test_actions_has_endteach_9(self):
        self.assertIn(9, ACTIONS)
        self.assertEqual(ACTIONS[9]["id"], "endteach")
        self.assertEqual(ACTIONS[9]["name"], "结束示教")
        self.assertEqual(ACTIONS[7]["id"], "startteach")
        self.assertEqual(ACTIONS[8]["id"], "saveteach")
        self.assertEqual(ACTIONS[10]["id"], "playteach")
        # Dance must remain 11 — never confuse with saveteach
        self.assertEqual(ACTIONS[11]["id"], "dance")

    def test_teach_action_sets(self):
        self.assertEqual(TEACH_ACTIONS, frozenset({"startteach", "endteach", "saveteach", "playteach"}))
        self.assertEqual(TEACH_ACTION_IDS, frozenset({7, 8, 9, 10}))
        for aid in TEACH_ACTION_IDS:
            self.assertIn(ACTIONS[aid]["id"], TEACH_ACTIONS)

    def test_intent_endteach(self):
        for text in ("结束示教", "停止录制", "结束录制", "endteach", "停录"):
            name, aid, *_ = parse_intent(text)
            self.assertEqual(name, "endteach", text)
            self.assertEqual(aid, 9, text)

    def test_intent_start_not_confused_with_end(self):
        name, aid, *_ = parse_intent("开始示教")
        self.assertEqual(name, "startteach")
        self.assertEqual(aid, 7)

    def test_debounce_covers_endteach(self):
        d = CmdDebouncer()
        self.assertGreater(d.cooldown_for(9), 0.0)
        first = d.allow(9)
        self.assertTrue(first.ok)
        second = d.allow(9)
        self.assertFalse(second.ok)
        self.assertEqual(second.code, "debounce")


if __name__ == "__main__":
    unittest.main()
