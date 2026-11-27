"""P0-1: 0x01 standby vs real leg faults."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from bumi_server_high.core import leg_faults as lf


class TestLegFaultClassify(unittest.TestCase):
    def test_0x01_not_fault_by_default(self):
        env = {k: v for k, v in os.environ.items() if k != "BUMI_TREAT_0X01_AS_FAULT"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch(
                "bumi_server_high.core.server_config.load_server_config",
                return_value={"treat_0x01_as_fault": False},
            ):
                motors = {i: {"error": 1} for i in lf.LEG_IDS}
                cls = lf.classify_leg_motor_map(motors)
                self.assertEqual(cls["standby_count"], 13)
                self.assertEqual(cls["fault_count"], 0)
                self.assertEqual(cls["nonzero_count"], 13)
                self.assertFalse(lf.is_leg_fault_code(1))
                self.assertTrue(lf.is_leg_fault_code(2))

    def test_treat_0x01_as_fault_env(self):
        with mock.patch.dict(os.environ, {"BUMI_TREAT_0X01_AS_FAULT": "1"}, clear=False):
            self.assertTrue(lf.is_leg_fault_code(1))
            motors = {4: {"error": 1}, 5: {"error": 2}}
            cls = lf.classify_leg_motor_map(motors)
            self.assertEqual(cls["fault_count"], 2)


if __name__ == "__main__":
    unittest.main()
