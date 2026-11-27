"""Step3 server teach ledger (no DDS)."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from bumi_server_high.teach import ledger


class TestTeachLedger(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self._patch = mock.patch.object(
            ledger, "ledger_path", return_value=os.path.join(self._td.name, "teach_slots_ledger.json")
        )
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_save_then_verify_needs_play_or_override(self):
        ledger.apply_teach_outcome(8, 5, "confirmed")
        st = ledger.get_status_map()[5]
        self.assertTrue(st["saved"])
        self.assertTrue(st["save_confirmed_by_robot"])

        denied = ledger.verify_pass(5, operator="A", force_manual=False)
        self.assertFalse(denied["ok"])
        self.assertEqual(denied["error"], "need_play_or_override")

        forced = ledger.verify_pass(5, operator="A", force_manual=True)
        self.assertTrue(forced["ok"])
        self.assertEqual(forced["verification_mode"], "manual_override")
        self.assertEqual(forced["slot"]["confirmation_source"], "operator_manual")
        # Must NOT invent robot play confirm
        self.assertFalse(forced["slot"]["play_confirmed_by_robot"])
        self.assertTrue(forced["slot"]["passed"])

    def test_play_confirmed_then_robot_pass(self):
        ledger.apply_teach_outcome(8, 7, "confirmed")
        ledger.apply_teach_outcome(10, 7, "confirmed")
        ok = ledger.verify_pass(7, operator="B", force_manual=False)
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["verification_mode"], "robot_and_operator")
        self.assertTrue(ok["slot"]["play_confirmed_by_robot"])

    def test_reset_clears_flags(self):
        ledger.apply_teach_outcome(8, 3, "confirmed")
        ledger.apply_teach_outcome(10, 3, "confirmed")
        ledger.verify_pass(3, operator="C")
        row = ledger.reset_slot(3)
        self.assertFalse(row["saved"])
        self.assertFalse(row["played"])
        self.assertFalse(row["passed"])

    def test_unconfirmed_outcome_no_write(self):
        self.assertIsNone(ledger.apply_teach_outcome(8, 9, "timeout"))
        self.assertNotIn(9, ledger.get_status_map())


if __name__ == "__main__":
    unittest.main()
