"""P0 live retest: stand → soft leave walk → prepare → teach #30."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:9550"
SLOT = 30


def call(method: str, path: str, body: dict | None = None, timeout: float = 180.0):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/json"} if body is not None else {},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="replace")
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        code = e.code
    payload = json.loads(raw) if raw.startswith("{") else {"raw": raw}
    keep = (
        "ok", "mode", "mode_name", "pose", "msg", "leg_errors", "leg_standby",
        "leg_nonzero", "leg_blocked", "ignore_leg_gate", "teach_gate_ok",
        "need_force_disable", "force_failed", "action", "outcome",
        "confirmation_source", "busy", "session_blocked", "pulsed",
        "treat_0x01_as_fault",
    )
    slim = {k: payload.get(k) for k in keep if k in payload or payload.get(k) is not None}
    # always include common keys even if None for readability
    for k in ("ok", "mode", "pose", "msg", "leg_errors", "leg_standby", "outcome"):
        if k in payload:
            slim[k] = payload.get(k)
    print(f"\n=== {method} {path} HTTP {code} ===")
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return code, payload


def snap(tag: str):
    _, s = call("GET", "/api/state")
    print(
        f"SNAP[{tag}] mode={s.get('mode')} pose={s.get('pose')} "
        f"fault={s.get('leg_errors')} standby={s.get('leg_standby')} "
        f"blocked={s.get('leg_blocked')} teach_ok={s.get('teach_gate_ok')} "
        f"batt={s.get('battery')}"
    )
    return s


def main() -> int:
    s0 = snap("boot")
    if not s0.get("connected"):
        print("ABORT: not connected")
        return 2
    if s0.get("leg_standby") is None:
        print("ABORT: server missing leg_standby — old binary?")
        return 3
    if int(s0.get("leg_errors") or 0) != 0:
        print("WARN: real leg faults present; continuing carefully")

    # Ensure defaults (no bypass) — P0 should work without ignore
    call(
        "POST",
        "/api/safety_bypass",
        {
            "ignore_leg_gate": False,
            "hw_block_stand": True,
            "operator": "cursor-live",
            "reason": "P0 retest: force safe defaults",
        },
    )

    print("\n--- Stand (falltostand) ---")
    _, st = call("POST", "/api/cmd", {"action": "falltostand"})
    s1 = snap("after_stand")
    if s1.get("pose") != "standing":
        print("ABORT: stand failed")
        return 4

    print("\n--- Soft recover / teach_ready (expect soft, not force) ---")
    _, ready = call(
        "POST",
        "/api/teach_ready",
        {"do_stand": False, "force_disable": False},
        timeout=120,
    )
    s2 = snap("after_ready")
    if not (s2.get("mode") == 1 and s2.get("pose") == "standing"):
        print("Soft ready incomplete; try soft recover_prepare once more")
        call("POST", "/api/recover_prepare", {"force_disable": False}, timeout=120)
        s2 = snap("after_soft_recover")

    if not (s2.get("mode") == 1 and s2.get("pose") == "standing"):
        print(
            "NEED_OPERATOR: still not prepare+standing. "
            f"mode={s2.get('mode')} pose={s2.get('pose')} "
            f"need_force={ready.get('need_force_disable')}"
        )
        print("If you are holding the robot, reply 已扶稳 for force path.")
        return 5

    print("\n--- Teach cycle slot 30 ---")
    _, r_start = call("POST", "/api/cmd", {"action": "startteach", "index": SLOT})
    if not r_start.get("ok"):
        print("ABORT startteach")
        return 6
    print("Recording ~2.5s ...")
    time.sleep(2.5)
    _, r_end = call("POST", "/api/cmd", {"action": "endteach"})
    if not r_end.get("ok"):
        call("POST", "/api/cmd", {"action": "default", "emergency": True})
        print("ABORT endteach")
        return 7
    _, r_save = call("POST", "/api/cmd", {"action": "saveteach", "index": SLOT})
    if not r_save.get("ok"):
        print("ABORT saveteach")
        return 8
    _, r_play = call("POST", "/api/cmd", {"action": "playteach", "index": SLOT}, timeout=90)
    if not r_play.get("ok"):
        print("ABORT playteach")
        return 9
    _, r_ver = call(
        "POST",
        "/api/teach_ledger/verify",
        {"index": SLOT, "operator": "cursor-live", "force_manual": False},
    )
    snap("final")
    print(
        f"\nTEACH_RESULTS start={r_start.get('outcome')} end={r_end.get('outcome')} "
        f"save={r_save.get('outcome')} play={r_play.get('outcome')} "
        f"verify_ok={r_ver.get('ok')} mode={r_ver.get('verification_mode')}"
    )
    print("SMOKE_P0_DONE ok" if r_ver.get("ok") else "SMOKE_P0_DONE partial")
    return 0 if r_ver.get("ok") else 10


if __name__ == "__main__":
    sys.exit(main())
