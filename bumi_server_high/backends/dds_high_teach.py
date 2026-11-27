"""Teach transaction mixin — confirmed start/end/save/play."""
from __future__ import annotations

from typing import Optional

from bumi_server_high.core.teach_pipeline import (
    TeachActionResult,
    TeachTransaction,
    run_exit_play_teach,
    run_teach_end,
    run_teach_play,
    run_teach_save,
    run_teach_start,
)


class DdsTeachMixin:
    """Requires BumiDDS base: send, wait_mode, mode, aborted, connected, session, _add_log."""

    def _ensure_teach_tx(self) -> TeachTransaction:
        tx = getattr(self, "teach_tx", None)
        if tx is None:
            self.teach_tx = TeachTransaction(log=self._add_log)
        return self.teach_tx

    def teach_snapshot(self) -> dict:
        return self._ensure_teach_tx().snapshot()

    def teach_start(self, slot_id: int = 0) -> TeachActionResult:
        self._add_log(f"TEACH start slot={slot_id}")
        return run_teach_start(self, self._ensure_teach_tx(), slot_id=int(slot_id or 0))

    def teach_end(self) -> TeachActionResult:
        self._add_log("TEACH end")
        return run_teach_end(self, self._ensure_teach_tx())

    def teach_save(self, slot_id: int) -> TeachActionResult:
        self._add_log(f"TEACH save slot={slot_id}")
        return run_teach_save(self, self._ensure_teach_tx(), int(slot_id))

    def teach_play(self, slot_id: int) -> TeachActionResult:
        self._add_log(f"TEACH play slot={slot_id}")
        return run_teach_play(self, self._ensure_teach_tx(), int(slot_id))

    def teach_exit_play(self) -> TeachActionResult:
        self._add_log("TEACH exit play (leave 23)")
        return run_exit_play_teach(self, self._ensure_teach_tx())

    def teach_on_abort(self) -> None:
        tx = getattr(self, "teach_tx", None)
        if tx is not None:
            tx.mark_aborted()
