"""Unit tests for hardware warn helpers (no CycloneDDS)."""
from __future__ import annotations

import unittest

from bumi_server_high.core.hw_guard import evaluate_hw_warn


class TestHwWarn(unittest.TestCase):
    def test_ok(self):
        w = evaluate_hw_warn(hot=[], battery=80, leg_errors=0)
        self.assertFalse(w["active"])
        self.assertEqual(w["level"], "ok")

    def test_hot_joint(self):
        w = evaluate_hw_warn(hot=[(10, 79)], battery=50, leg_errors=0)
        self.assertTrue(w["active"])
        self.assertIn(w["level"], ("warn", "critical"))
        self.assertIn("过热", w["headline"])
        self.assertIn("10", w["headline"])

    def test_batt_hard(self):
        w = evaluate_hw_warn(hot=[], battery=18, leg_errors=0)
        self.assertTrue(w["active"])
        self.assertEqual(w["level"], "critical")
        self.assertIn("电量", w["headline"])

    def test_batt_warn(self):
        w = evaluate_hw_warn(hot=[], battery=20, leg_errors=0)
        self.assertTrue(w["active"])
        self.assertEqual(w["level"], "warn")

    def test_combined_log_case(self):
        """Mirrors bumi_server_20261105_112956.log: hot 80 + batt 18 + leg 13."""
        w = evaluate_hw_warn(
            hot=[(10, 80)], battery=18, leg_errors=13, temp_warn=75, batt_hard=18
        )
        self.assertTrue(w["active"])
        self.assertEqual(w["level"], "critical")
        self.assertTrue(w["headline"].startswith("【硬件拦截预警】"))
        self.assertGreaterEqual(len(w["lines"]), 2)


if __name__ == "__main__":
    unittest.main()
