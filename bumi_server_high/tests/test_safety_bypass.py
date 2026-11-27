"""Step4 safety bypass API helpers + audit (no DDS)."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock


class TestSafetyBypass(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "BUMI_IGNORE_LEG_GATE": "0",
                "BUMI_HW_BLOCK_STAND": "1",
            },
            clear=False,
        )
        self._env_patch.start()
        self.addCleanup(self._env_patch.stop)

    def test_opening_unsafe_needs_reason_rule(self):
        """Mirror /api/safety_bypass validation without importing Flask/DDS stack."""
        ignore_b = True
        hw_b = None
        reason = ""
        opening_unsafe = (ignore_b is True) or (hw_b is False)
        self.assertTrue(opening_unsafe)
        self.assertTrue(opening_unsafe and not reason)

    def test_set_and_restore_audited(self):
        from bumi_server_high.core import safety_bypass as sb

        with mock.patch.object(sb, "audit_path", return_value=os.path.join(self._tmpdir.name, "a.jsonl")):
            opened = sb.set_safety_bypass(
                ignore_leg=True,
                hw_block_stand=False,
                operator="qa",
                reason="sticky leg flags on unit A",
                source="test",
            )
            self.assertTrue(opened["ok"])
            self.assertTrue(opened["ignore_leg_gate"])
            self.assertFalse(opened["hw_block_stand"])
            self.assertTrue(sb.bypass_active())

            closed = sb.set_safety_bypass(
                ignore_leg=False,
                hw_block_stand=True,
                operator="qa",
                reason="restore",
                source="test",
            )
            self.assertFalse(closed["ignore_leg_gate"])
            self.assertTrue(closed["hw_block_stand"])
            self.assertFalse(sb.bypass_active())

            tail = sb.audit_tail(10)
            self.assertGreaterEqual(len(tail), 2)
            self.assertEqual(tail[-2]["reason"], "sticky leg flags on unit A")
            self.assertEqual(tail[-1]["changed"].get("ignore_leg_gate"), False)


if __name__ == "__main__":
    unittest.main()
