"""Unit tests for CmdDebouncer (no DDS)."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from bumi_server_high.core.cmd_debounce import CmdDebouncer, DEFAULT_COOLDOWNS


class TestCmdDebouncer(unittest.TestCase):
    def test_first_allow_ok(self):
        d = CmdDebouncer({10: 2.5})
        r = d.allow(10, 111)
        self.assertTrue(r.ok)

    def test_second_blocked_same_key(self):
        d = CmdDebouncer({10: 2.5})
        self.assertTrue(d.allow(10, 111).ok)
        r = d.allow(10, 111)
        self.assertFalse(r.ok)
        self.assertEqual(r.code, "debounce")
        self.assertGreater(r.retry_after_sec, 0)

    def test_different_index_independent(self):
        d = CmdDebouncer({10: 2.5})
        self.assertTrue(d.allow(10, 111).ok)
        self.assertTrue(d.allow(10, 112).ok)

    def test_check_does_not_stamp(self):
        d = CmdDebouncer({10: 2.5})
        self.assertTrue(d.check(10, 1).ok)
        self.assertTrue(d.allow(10, 1).ok)
        self.assertFalse(d.check(10, 1).ok)

    def test_unlisted_action_no_cooldown(self):
        d = CmdDebouncer()
        self.assertTrue(d.allow(17).ok)
        self.assertTrue(d.allow(17).ok)
        self.assertTrue(d.allow(5).ok)

    def test_defaults_cover_spammy_actions(self):
        for aid in (6, 7, 8, 10, 12, 13):
            self.assertGreater(DEFAULT_COOLDOWNS[aid], 0)

    def test_scale_zero_disables(self):
        with mock.patch.dict(os.environ, {"BUMI_CMD_DEBOUNCE_SCALE": "0"}):
            d = CmdDebouncer({10: 2.5})
            self.assertEqual(d.cooldown_for(10), 0.0)
            self.assertTrue(d.allow(10, 1).ok)
            self.assertTrue(d.allow(10, 1).ok)

    def test_clear(self):
        d = CmdDebouncer({10: 2.5, 6: 1.5})
        d.allow(10, 1)
        d.allow(6, 0)
        d.clear(10)
        self.assertTrue(d.allow(10, 1).ok)
        self.assertFalse(d.allow(6, 0).ok)
        d.clear()
        self.assertTrue(d.allow(6, 0).ok)


if __name__ == "__main__":
    unittest.main()
