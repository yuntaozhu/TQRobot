"""Runtime safety gate overrides with audit trail (Step4)."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from bumi_server_high.core.constants import ignore_leg_gate
from bumi_server_high.core.hw_guard import hw_block_stand_enabled
from bumi_server_high.core.paths import DATA_DIR

_LOCK = threading.RLock()
_AUDIT_NAME = "safety_bypass_audit.jsonl"
_MAX_TAIL = 50


def audit_path() -> str:
    d = os.path.join(DATA_DIR, "data")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, _AUDIT_NAME)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _append_audit(row: Dict[str, Any]) -> None:
    path = audit_path()
    line = json.dumps(row, ensure_ascii=False)
    with _LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def audit_tail(limit: int = 20) -> List[Dict[str, Any]]:
    path = audit_path()
    if not os.path.isfile(path):
        return []
    with _LOCK:
        try:
            with open(path, "r", encoding="utf-8") as f:
                lines = f.readlines()
        except OSError:
            return []
    out: List[Dict[str, Any]] = []
    for raw in lines[-max(1, min(limit, _MAX_TAIL)) :]:
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def snapshot() -> Dict[str, Any]:
    from bumi_server_high.core.server_config import load_server_config

    cfg = load_server_config()
    return {
        "ignore_leg_gate": ignore_leg_gate(),
        "hw_block_stand": hw_block_stand_enabled(),
        "env": {
            "BUMI_IGNORE_LEG_GATE": os.environ.get("BUMI_IGNORE_LEG_GATE", ""),
            "BUMI_HW_BLOCK_STAND": os.environ.get("BUMI_HW_BLOCK_STAND", ""),
        },
        "yaml": {
            "ignore_leg_gate": bool(cfg.get("ignore_leg_gate", False)),
            "hw_block_stand": bool(cfg.get("hw_block_stand", True)),
        },
        "audit_path": audit_path(),
        "audit_tail": audit_tail(10),
    }


def set_safety_bypass(
    *,
    ignore_leg: Optional[bool] = None,
    hw_block_stand: Optional[bool] = None,
    operator: str = "",
    reason: str = "",
    source: str = "api",
) -> Dict[str, Any]:
    """Toggle runtime env overrides. Empty reason is allowed but audited."""
    before = {
        "ignore_leg_gate": ignore_leg_gate(),
        "hw_block_stand": hw_block_stand_enabled(),
    }
    changed: Dict[str, Any] = {}
    if ignore_leg is not None:
        os.environ["BUMI_IGNORE_LEG_GATE"] = "1" if ignore_leg else "0"
        changed["ignore_leg_gate"] = bool(ignore_leg)
    if hw_block_stand is not None:
        os.environ["BUMI_HW_BLOCK_STAND"] = "1" if hw_block_stand else "0"
        changed["hw_block_stand"] = bool(hw_block_stand)

    after = {
        "ignore_leg_gate": ignore_leg_gate(),
        "hw_block_stand": hw_block_stand_enabled(),
    }
    row = {
        "ts": _now(),
        "source": source,
        "operator": (operator or "").strip(),
        "reason": (reason or "").strip() or "(none)",
        "before": before,
        "after": after,
        "changed": changed,
    }
    if changed:
        _append_audit(row)
        try:
            from bumi_server_high.server import deps

            if deps.bumi:
                deps.bumi._add_log(
                    "SAFETY_BYPASS "
                    f"op={row['operator'] or '-'} "
                    f"ignore_leg={after['ignore_leg_gate']} "
                    f"hw_block_stand={after['hw_block_stand']} "
                    f"reason={row['reason']}"
                )
        except Exception:
            pass

    snap = snapshot()
    snap["ok"] = True
    snap["changed"] = changed
    snap["last"] = row if changed else None
    return snap


def bypass_active() -> bool:
    """True when leg gate is ignored OR hw stand block is off (unsafe relative to Step4 defaults)."""
    return bool(ignore_leg_gate()) or (not hw_block_stand_enabled())
