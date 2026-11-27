"""Leg motor error classification (P0-1).

0x01 is often unloaded/standby (Songyan TBD) — not counted as gate fault by default.
Env ``BUMI_TREAT_0X01_AS_FAULT=1`` or yaml ``treat_0x01_as_fault: true`` restores old behavior.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

MOTOR_ERR_OK = 0
MOTOR_ERR_STANDBY = 1  # 0x01 — often non-fault

LEG_IDS: Tuple[int, ...] = tuple(list(range(4, 10)) + list(range(14, 21)))


def treat_0x01_as_fault() -> bool:
    raw = os.environ.get("BUMI_TREAT_0X01_AS_FAULT", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    try:
        from bumi_server_high.core.server_config import load_server_config

        return bool(load_server_config().get("treat_0x01_as_fault", False))
    except Exception:
        return False


def is_leg_fault_code(code: int) -> bool:
    c = int(code)
    if c == MOTOR_ERR_OK:
        return False
    if c == MOTOR_ERR_STANDBY and not treat_0x01_as_fault():
        return False
    return True


def is_leg_standby_code(code: int) -> bool:
    return int(code) == MOTOR_ERR_STANDBY


def classify_leg_motor_map(
    motors: Mapping[int, Mapping[str, Any]] | Mapping[Any, Any],
    leg_ids: Sequence[int] = LEG_IDS,
) -> Dict[str, Any]:
    """Return fault/standby/nonzero counts and detail list from motor map."""
    details: List[Tuple[int, int]] = []
    faults = 0
    standby = 0
    nonzero = 0
    for i in leg_ids:
        raw = motors.get(i, {}) if hasattr(motors, "get") else {}
        if not isinstance(raw, Mapping):
            code = 0
        else:
            code = int(raw.get("error", 0) or 0)
        if code == MOTOR_ERR_OK:
            continue
        nonzero += 1
        details.append((int(i), code))
        if is_leg_standby_code(code):
            standby += 1
        if is_leg_fault_code(code):
            faults += 1
    return {
        "fault_count": faults,
        "standby_count": standby,
        "nonzero_count": nonzero,
        "details": details,
        "treat_0x01_as_fault": treat_0x01_as_fault(),
    }


def classify_leg_codes(
    codes: Iterable[Tuple[int, int]],
) -> Dict[str, Any]:
    """Classify from ``[(motor_id, error_code), ...]`` already filtered nonzero."""
    details = [(int(i), int(c)) for i, c in codes]
    faults = sum(1 for _, c in details if is_leg_fault_code(c))
    standby = sum(1 for _, c in details if is_leg_standby_code(c))
    return {
        "fault_count": faults,
        "standby_count": standby,
        "nonzero_count": len(details),
        "details": details,
        "treat_0x01_as_fault": treat_0x01_as_fault(),
    }
