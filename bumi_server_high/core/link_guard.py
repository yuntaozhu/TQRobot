"""Pure DDS link preflight / stall checks (no CycloneDDS import)."""
from __future__ import annotations

from typing import Optional, Tuple


PREFLIGHT_STATUS_AGE_MAX = 2.5
STALL_STATUS_AGE_MAX = 5.0
STALL_FLAT_FRAMES_S = 3.0


def evaluate_preflight(
    *,
    connected: bool,
    status_age: float,
    cmd_readers: int,
    max_age: float = PREFLIGHT_STATUS_AGE_MAX,
) -> Tuple[bool, str]:
    """Return (ok, reason). reason is ``ok`` or ``dds_offline``."""
    if not connected:
        return False, "dds_offline"
    if cmd_readers == 0:
        return False, "dds_offline"
    if status_age >= 0 and status_age > max_age:
        return False, "dds_offline"
    return True, "ok"


def evaluate_stall(
    *,
    status_age: float,
    frames: int,
    frames0: int,
    flat_since: Optional[float],
    now: float,
    age_limit: float = STALL_STATUS_AGE_MAX,
    flat_s: float = STALL_FLAT_FRAMES_S,
    aborted: bool = False,
) -> Tuple[Optional[str], int, Optional[float]]:
    """Return (reason_or_None, next_frames0, next_flat_since)."""
    if aborted:
        return "aborted", frames0, flat_since
    if status_age > age_limit:
        return "dds_stalled", frames0, flat_since
    if frames == frames0:
        if flat_since is None:
            return None, frames0, now
        if now - flat_since >= flat_s:
            return "dds_stalled", frames0, flat_since
        return None, frames0, flat_since
    return None, frames, None
