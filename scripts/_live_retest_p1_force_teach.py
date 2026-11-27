"""P1: stand → force teach_ready → #30 teach (operator holding)."""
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
    except Exception as e:
        print(f"\n=== {method} {path} ERR {e} ===")
        return 0, {"ok": False, "msg": str(e)}
    payload = json.loads(raw) if raw.startswith("{") else {"raw": raw}
    keys = (
        "ok", "mode", "mode_name", "pose", "msg", "leg_errors", "leg_standby",
        "need_force_disable", "force_failed", "teach_gate_ok",
        "stand_cooldown_s", "stand_cooldown_reason", "reason",
        "action", "outcome", "busy", "confirmation_source",
    )
    slim = {k: payload.get(k) for k in keys if k in payload}
    print(f"\n=== {method} {path} HTTP {code} ===")
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return code, payload


def snap(tag: str):
    _, s = call("GET", "/api/state")
    print(
        f"SNAP[{tag}] mode={s.get('mode')} pose={s.get('pose')} "
        f"fault={s.get('leg_errors')} standby={s.get('leg_standby')} "
        f"cool={s.get('stand_cooldown_s')} teach_ok={s.get('teach_gate_ok')}"
    )
    return s


def main() -> int:
    s0 = snap("boot")
    if not s0.get("connected"):
        print("ABORT: not connected")
        return 2

    call(
        "POST",
        "/api/safety_bypass",
        {
            "ignore_leg_gate": False,
            "hw_block_stand": True,
            "operator": "cursor-live",
            "reason": "P1 force+teach retest",
        },
    )

    if s0.get("pose") != "standing":
        print("\n--- Stand ---")
        call("POST", "/api/cmd", {"action": "falltostand"}, timeout=120)
        s1 = snap("after_stand")
        if s1.get("pose") != "standing":
            print("ABORT: stand failed")
            return 4

    print("\n--- FORCE teach_ready (operator holding) ---")
    _, ready = call(
        "POST",
        "/api/teach_ready",
        {"force_disable": True, "do_stand": False},
        timeout=180,
    )
    s2 = snap("after_force")
    if not (s2.get("mode") == 1 and s2.get("pose") == "standing"):
        cool = float(s2.get("stand_cooldown_s") or 0)
        print(f"FORCE incomplete cool={cool} msg={ready.get('msg')}")
        if cool > 0 or s2.get("pose") != "standing":
            _, st = call("POST", "/api/cmd", {"action": "falltostand"}, timeout=20)
            print(f"cooldown_probe reason={st.get('reason')} ok={st.get('ok')}")
        return 5

    print("\n--- Teach #30 ---")
    _, r1 = call("POST", "/api/cmd", {"action": "startteach", "index": SLOT}, timeout=30)
    if not r1.get("ok"):
        snap("startteach_fail")
        print("ABORT startteach")
        return 6
    print("Recording ~2.5s ...")
    time.sleep(2.5)
    _, r2 = call("POST", "/api/cmd", {"action": "endteach"}, timeout=20)
    if not r2.get("ok"):
        call("POST", "/api/cmd", {"action": "default", "emergency": True})
        print("ABORT endteach")
        return 7
    _, r3 = call("POST", "/api/cmd", {"action": "saveteach", "index": SLOT}, timeout=20)
    if not r3.get("ok"):
        print("ABORT saveteach")
        return 8
    _, r4 = call(
        "POST", "/api/cmd", {"action": "playteach", "index": SLOT}, timeout=90
    )
    if not r4.get("ok"):
        print("ABORT playteach")
        return 9
    _, r5 = call(
        "POST",
        "/api/teach_ledger/verify",
        {"index": SLOT, "operator": "cursor-live", "force_manual": False},
    )
    snap("final")
    print(
        f"TEACH start={r1.get('outcome')} end={r2.get('outcome')} "
        f"save={r3.get('outcome')} play={r4.get('outcome')} verify={r5.get('ok')}"
    )
    print("SMOKE_P1_FORCE_TEACH ok" if r5.get("ok") else "SMOKE_P1_FORCE_TEACH partial")
    return 0 if r5.get("ok") else 10


if __name__ == "__main__":
    sys.exit(main())
