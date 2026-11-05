"""server_config + ignore_leg_gate productization (no DDS)."""
from __future__ import annotations

import os
import unittest
from unittest import mock

from bumi_server_high.core import constants
from bumi_server_high.core.server_config import load_server_config


class TestServerConfig(unittest.TestCase):
    def test_yaml_has_ignore_default(self):
        cfg = load_server_config(force=True)
        self.assertIn("ignore_leg_gate", cfg)
        self.assertTrue(cfg["ignore_leg_gate"])
        self.assertEqual(str(cfg.get("python_runtime")), "3.11")

    def test_env_overrides_yaml(self):
        with mock.patch.dict(os.environ, {"BUMI_IGNORE_LEG_GATE": "0"}, clear=False):
            self.assertFalse(constants.ignore_leg_gate())
        with mock.patch.dict(os.environ, {"BUMI_IGNORE_LEG_GATE": "1"}, clear=False):
            self.assertTrue(constants.ignore_leg_gate())

    def test_unset_env_uses_yaml(self):
        env = {k: v for k, v in os.environ.items() if k != "BUMI_IGNORE_LEG_GATE"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(constants.ignore_leg_gate())


if __name__ == "__main__":
    unittest.main()
