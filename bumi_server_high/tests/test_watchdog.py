"""Unit tests for LinkWatchdog (no DDS)."""
from __future__ import annotations

import unittest

from bumi_server_high.core import watchdog as wd_mod
from bumi_server_high.core.watchdog import LinkWatchdog


class TestLinkWatchdog(unittest.TestCase):
    def test_healthy_when_fresh_and_matched(self):
        w = LinkWatchdog()
        now = 1000.0
        r = w.evaluate(
            last_status_t=now - 0.5,
            cmd_readers=1,
            mode=1,
            connected=True,
            now=now,
        )
        self.assertTrue(r.ok)
        self.assertFalse(r.dds_unhealthy)
        self.assertFalse(r.play_stuck)

    def test_stale_status(self):
        w = LinkWatchdog()
        now = 1000.0
        r = w.evaluate(
            last_status_t=now - 10.0,
            cmd_readers=1,
            mode=1,
            connected=False,
            now=now,
        )
        self.assertFalse(r.ok)
        self.assertTrue(r.status_stale)
        self.assertTrue(r.dds_unhealthy)

    def test_no_readers(self):
        w = LinkWatchdog()
        now = 1000.0
        r = w.evaluate(
            last_status_t=now - 0.1,
            cmd_readers=0,
            mode=1,
            connected=True,
            now=now,
        )
        self.assertFalse(r.ok)
        self.assertTrue(r.no_cmd_readers)

    def test_play_stuck_after_threshold(self):
        w = LinkWatchdog()
        t0 = 1000.0
        self.assertIsNone(w.note_mode(23, now=t0))
        early = w.evaluate(
            last_status_t=t0,
            cmd_readers=1,
            mode=23,
            connected=True,
            now=t0 + 10.0,
        )
        self.assertFalse(early.play_stuck)
        stuck_at = t0 + wd_mod.PLAY_STUCK_SEC + 1.0
        warn = w.note_mode(23, now=stuck_at)
        self.assertIsNotNone(warn)
        self.assertIn("play_stuck", warn)
        late = w.evaluate(
            last_status_t=stuck_at,
            cmd_readers=1,
            mode=23,
            connected=True,
            now=stuck_at,
        )
        self.assertTrue(late.play_stuck)
        self.assertFalse(late.ok)

    def test_leave_play_clears_timer(self):
        w = LinkWatchdog()
        t0 = 1000.0
        w.note_mode(23, now=t0)
        w.note_mode(1, now=t0 + 50.0)
        r = w.evaluate(
            last_status_t=t0 + 50.0,
            cmd_readers=1,
            mode=1,
            connected=True,
            now=t0 + 50.0,
        )
        self.assertFalse(r.play_stuck)
        self.assertEqual(r.play_age_sec, 0.0)

    def test_unhealthy_log_throttle(self):
        w = LinkWatchdog()
        now = 1000.0
        bad = w.evaluate(
            last_status_t=now - 20.0,
            cmd_readers=0,
            mode=1,
            connected=False,
            now=now,
        )
        self.assertTrue(w.should_log_unhealthy(bad, now=now))
        self.assertFalse(w.should_log_unhealthy(bad, now=now + 5.0))
        self.assertTrue(w.should_log_unhealthy(bad, now=now + 11.0))


if __name__ == "__main__":
    unittest.main()
