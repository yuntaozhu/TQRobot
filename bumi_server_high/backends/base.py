"""Narrow High-bridge backend protocol (Runtime may implement separately).

High classroom package only needs get_state / send / cmd readiness.
Low 500Hz / MuJoCo backends belong in bumi_runtime — do not implement here.
"""
from __future__ import annotations

from typing import Any, Dict, Protocol, runtime_checkable


@runtime_checkable
class HighBackend(Protocol):
    """Minimal surface used by Flask routes (tanqiBot freeze)."""

    mode: int
    connected: bool

    def get_state(self) -> Dict[str, Any]:
        ...

    def send(
        self,
        action: int,
        ver: float = 0.0,
        hor: float = 0.0,
        data_idx: int = 0,
        log: bool = True,
    ) -> bool:
        ...

    def shutdown(self) -> None:
        ...
