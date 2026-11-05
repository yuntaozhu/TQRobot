"""Sticky abort_event helpers + session op_busy (no DDS / Cyclone)."""
from __future__ import annotations

import threading
import unittest

from bumi_server_high.core.session_fsm import Intent, SessionFSM


class _AbortHost:
    def __init__(self) -> None:
        self.abort_event = threading.Event()
        self.log: list[str] = []

    def request_abort(self, reason: str = "stop") -> None:
        self.abort_event.set()
        self.log.append(f"ABORT set reason={reason}")

    def clear_abort(self) -> None:
        self.abort_event.clear()

    def aborted(self) -> bool:
        return bool(self.abort_event.is_set())


class TestAbortSticky(unittest.TestCase):
    def test_request_then_clear(self):
        b = _AbortHost()
        b.request_abort("test")
        self.assertTrue(b.aborted())
        b.clear_abort()
        self.assertFalse(b.aborted())

    def test_session_op_busy(self):
        fsm = SessionFSM(log=None)
        self.assertFalse(fsm.op_busy())
        r = fsm.begin_op(Intent.TEACH_READY, tag="t")
        self.assertTrue(r.ok)
        self.assertTrue(fsm.op_busy())
        fsm.end_op(Intent.TEACH_READY)
        self.assertFalse(fsm.op_busy())


if __name__ == "__main__":
    unittest.main()
