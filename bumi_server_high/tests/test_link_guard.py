"""Unit tests for DDS link preflight / stall helpers (no CycloneDDS)."""
from __future__ import annotations

import unittest

from bumi_server_high.core.link_guard import evaluate_preflight, evaluate_stall


class TestPreflight(unittest.TestCase):
    def test_ok(self):
        ok, reason = evaluate_preflight(
            connected=True, status_age=0.2, cmd_readers=1
        )
        self.assertTrue(ok)
        self.assertEqual(reason, "ok")

    def test_offline_not_connected(self):
        ok, reason = evaluate_preflight(
            connected=False, status_age=0.1, cmd_readers=1
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "dds_offline")

    def test_offline_stale_age(self):
        ok, reason = evaluate_preflight(
            connected=True, status_age=23.64, cmd_readers=1
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "dds_offline")

    def test_offline_no_readers(self):
        ok, reason = evaluate_preflight(
            connected=True, status_age=0.1, cmd_readers=0
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "dds_offline")

    def test_unknown_age_ok(self):
        # status_age < 0 means never received — treat as not stale-by-age
        ok, reason = evaluate_preflight(
            connected=True, status_age=-1.0, cmd_readers=1
        )
        self.assertTrue(ok)


class TestStall(unittest.TestCase):
    def test_age_stall(self):
        reason, frames0, flat = evaluate_stall(
            status_age=6.0,
            frames=1805,
            frames0=1805,
            flat_since=None,
            now=100.0,
        )
        self.assertEqual(reason, "dds_stalled")

    def test_flat_frames_stall(self):
        reason, frames0, flat = evaluate_stall(
            status_age=1.0,
            frames=1805,
            frames0=1805,
            flat_since=10.0,
            now=13.0,
            flat_s=3.0,
        )
        self.assertEqual(reason, "dds_stalled")
        self.assertEqual(frames0, 1805)

    def test_flat_frames_begin(self):
        reason, frames0, flat = evaluate_stall(
            status_age=0.5,
            frames=100,
            frames0=100,
            flat_since=None,
            now=50.0,
        )
        self.assertIsNone(reason)
        self.assertEqual(flat, 50.0)

    def test_frame_advance_clears_flat(self):
        reason, frames0, flat = evaluate_stall(
            status_age=0.5,
            frames=101,
            frames0=100,
            flat_since=50.0,
            now=52.0,
        )
        self.assertIsNone(reason)
        self.assertEqual(frames0, 101)
        self.assertIsNone(flat)

    def test_aborted(self):
        reason, _, _ = evaluate_stall(
            status_age=0.1,
            frames=1,
            frames0=1,
            flat_since=None,
            now=1.0,
            aborted=True,
        )
        self.assertEqual(reason, "aborted")


if __name__ == "__main__":
    unittest.main()
