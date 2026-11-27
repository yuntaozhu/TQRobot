"""Server-side teach slot verification ledger (source of truth for workbench)."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from typing import Any, Dict, Optional

from bumi_server_high.core.paths import DATA_DIR, ROBOT_IP

_LOCK = threading.RLock()
_LEDGER_NAME = "teach_slots_ledger.json"


def ledger_path() -> str:
    d = os.path.join(DATA_DIR, "data")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, _LEDGER_NAME)


def robot_key(explicit: Optional[str] = None) -> str:
    if explicit and str(explicit).strip():
        return str(explicit).strip()
    return (ROBOT_IP or "default").strip() or "default"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _empty_slot() -> Dict[str, Any]:
    return {
        "saved": False,
        "played": False,
        "passed": False,
        "recorded": False,
        "save_confirmed_by_robot": False,
        "play_confirmed_by_robot": False,
        "save_confirmed_at": None,
        "play_confirmed_at": None,
        "passed_at": None,
        "verification_mode": None,
        "verified_by": None,
        "confirmation_source": "unverified",
        "updatedAt": None,
    }


def _load_raw() -> Dict[str, Any]:
    path = ledger_path()
    if not os.path.isfile(path):
        return {"version": 1, "robots": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {"version": 1, "robots": {}}
        data.setdefault("version", 1)
        data.setdefault("robots", {})
        return data
    except Exception:
        return {"version": 1, "robots": {}}


def _save_raw(data: Dict[str, Any]) -> None:
    path = ledger_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def get_robot_slots(rk: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    key = robot_key(rk)
    with _LOCK:
        data = _load_raw()
        slots = data.get("robots", {}).get(key, {}).get("slots") or {}
        # normalize keys to str
        return {str(k): dict(v) for k, v in slots.items()}


def get_status_map(rk: Optional[str] = None) -> Dict[int, Dict[str, Any]]:
    """Workbench-compatible map: int index → slot flags."""
    out: Dict[int, Dict[str, Any]] = {}
    for k, v in get_robot_slots(rk).items():
        try:
            out[int(k)] = v
        except ValueError:
            continue
    return out


def patch_slot(
    index: int,
    patch: Dict[str, Any],
    *,
    rk: Optional[str] = None,
) -> Dict[str, Any]:
    key = robot_key(rk)
    idx = str(int(index))
    with _LOCK:
        data = _load_raw()
        robots = data.setdefault("robots", {})
        robot = robots.setdefault(key, {"slots": {}, "updatedAt": None})
        slots = robot.setdefault("slots", {})
        cur = dict(_empty_slot())
        cur.update(slots.get(idx) or {})
        cur.update(patch or {})
        cur["updatedAt"] = _now()
        slots[idx] = cur
        robot["updatedAt"] = cur["updatedAt"]
        _save_raw(data)
        return dict(cur)


def reset_slot(index: int, *, rk: Optional[str] = None) -> Dict[str, Any]:
    """Clear verification flags only — does not delete on-robot trajectory."""
    return patch_slot(index, _empty_slot(), rk=rk)


def apply_teach_outcome(
    action_id: int,
    slot_id: int,
    outcome: str,
    *,
    rk: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Update ledger from TeachActionResult when confirmed."""
    if outcome != "confirmed":
        return None
    if action_id == 7:  # startteach
        return patch_slot(
            slot_id or 0,
            {"recorded": True, "confirmation_source": "robot_mode"},
            rk=rk,
        )
    if action_id == 9:  # endteach
        return patch_slot(
            slot_id or 0,
            {"recorded": True, "confirmation_source": "robot_mode"},
            rk=rk,
        )
    if action_id == 8:  # saveteach
        return patch_slot(
            int(slot_id),
            {
                "saved": True,
                "save_confirmed_by_robot": True,
                "save_confirmed_at": _now(),
                "confirmation_source": "robot_mode",
                "passed": False,  # re-save clears pass until re-verify
            },
            rk=rk,
        )
    if action_id == 10:  # playteach
        return patch_slot(
            int(slot_id),
            {
                "played": True,
                "play_confirmed_by_robot": True,
                "play_confirmed_at": _now(),
                "confirmation_source": "robot_mode",
            },
            rk=rk,
        )
    return None


def verify_pass(
    index: int,
    *,
    operator: str = "",
    force_manual: bool = False,
    rk: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Mark passed. Requires saved.
    If play not robot-confirmed, only allow with force_manual → manual_override.
    """
    st = get_status_map(rk).get(int(index)) or _empty_slot()
    if not st.get("saved") and not st.get("save_confirmed_by_robot"):
        return {
            "ok": False,
            "error": "need_saved",
            "msg": "请先保存并经机器人确认后再标记通过",
            "slot": st,
        }
    play_ok = bool(st.get("played") or st.get("play_confirmed_by_robot"))
    if not play_ok and not force_manual:
        return {
            "ok": False,
            "error": "need_play_or_override",
            "msg": "未检测到完整回放确认。请先播放验证，或显式选择人工签字通过",
            "slot": st,
        }
    mode = "robot_and_operator" if play_ok else "manual_override"
    source = "robot_mode" if play_ok else "operator_manual"
    row = patch_slot(
        int(index),
        {
            "passed": True,
            "played": True if play_ok else bool(st.get("played")),
            # Never invent play_confirmed_by_robot on manual override
            "play_confirmed_by_robot": bool(st.get("play_confirmed_by_robot")),
            "passed_at": _now(),
            "verification_mode": mode,
            "verified_by": (operator or "").strip() or None,
            "confirmation_source": source,
        },
        rk=rk,
    )
    return {"ok": True, "slot": row, "verification_mode": mode}
