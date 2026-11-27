"""One-shot live teach smoke against local High bridge :9550."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:9550"
SLOT = 30


def call(method: str, path: str, body: dict | None = None, timeout: float = 120.0):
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
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        payload = {"raw": raw}
    print(f"\n=== {method} {path} → HTTP {code} ===")
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:2000])
    return code, payload


def state():
    _, s = call("GET", "/api/state")
    return s


def main() -> int:
    s = state()
    print(
        f"\nSNAPSHOT mode={s.get('mode')} pose={s.get('pose')} "
        f"leg={s.get('leg_errors')} ignore={s.get('ignore_leg_gate')} "
        f"connected={s.get('connected')} teach_ok={s.get('teach_gate_ok')}"
    )
    if not s.get("connected"):
        print("ABORT: robot not connected")
        return 2

    print("\n--- Phase A: expect leg gate reject ---")
    _, r1 = call("POST", "/api/cmd", {"action": "startteach", "index": SLOT})
    _, r2 = call("POST", "/api/cmd", {"action": "falltostand"})
    a_ok = (not r1.get("ok")) and (r1.get("leg_blocked") or "腿" in str(r1.get("msg", "")))
    b_ok = (not r2.get("ok")) and (r2.get("leg_blocked") or "腿" in str(r2.get("msg", "")))
    print(f"GATE_CHECK startteach_blocked={a_ok} falltostand_blocked={b_ok}")

    print("\n--- Phase B: open audited bypass ---")
    _, bp = call(
        "POST",
        "/api/safety_bypass",
        {
            "ignore_leg_gate": True,
            "hw_block_stand": False,
            "operator": "cursor-live",
            "reason": "live smoke sticky leg error=0x01 x13 lying; teach cycle slot30",
        },
    )
    if not bp.get("ok"):
        print("ABORT: bypass failed")
        return 3

    print("\n--- Phase C: teach_ready (prepare + stand) ---")
    print("NOTE: robot should be clear; operator nearby for estop")
    _, ready = call(
        "POST",
        "/api/teach_ready",
        {"do_stand": True, "force_disable": False},
        timeout=180,
    )
    s2 = state()
    print(
        f"AFTER_READY mode={s2.get('mode')} pose={s2.get('pose')} "
        f"leg={s2.get('leg_errors')} teach_ok={s2.get('teach_gate_ok')} "
        f"ready_ok={ready.get('ok')} msg={ready.get('msg')}"
    )

    if not (s2.get("mode") == 1 and s2.get("pose") == "standing"):
        print("ABORT: not prepare+standing — skip teach cycle (safety)")
        # still restore safer defaults
        call(
            "POST",
            "/api/safety_bypass",
            {
                "ignore_leg_gate": False,
                "hw_block_stand": True,
                "operator": "cursor-live",
                "reason": "restore after failed ready",
            },
        )
        return 4

    print("\n--- Phase D: teach cycle slot 30 ---")
    # start
    _, st = call("POST", "/api/cmd", {"action": "startteach", "index": SLOT})
    if not st.get("ok"):
        print(f"ABORT startteach: {st.get('msg') or st.get('outcome')}")
        return 5
    print("Recording 2.5s (arms only expected)...")
    time.sleep(2.5)

    _, en = call("POST", "/api/cmd", {"action": "endteach"})
    if not en.get("ok"):
        print(f"ABORT endteach: {en.get('msg') or en.get('outcome')}")
        call("POST", "/api/cmd", {"action": "default", "emergency": True})
        return 6

    _, sv = call("POST", "/api/cmd", {"action": "saveteach", "index": SLOT})
    if not sv.get("ok"):
        print(f"ABORT saveteach: {sv.get('msg') or sv.get('outcome')}")
        return 7

    _, pl = call("POST", "/api/cmd", {"action": "playteach", "index": SLOT}, timeout=90)
    if not pl.get("ok"):
        print(f"ABORT playteach: {pl.get('msg') or pl.get('outcome')}")
        return 8

    _, ver = call(
        "POST",
        "/api/teach_ledger/verify",
        {"index": SLOT, "operator": "cursor-live", "force_manual": False},
    )
    s3 = state()
    print(
        f"\nFINAL mode={s3.get('mode')} pose={s3.get('pose')} "
        f"start={st.get('outcome')} end={en.get('outcome')} "
        f"save={sv.get('outcome')} play={pl.get('outcome')} "
        f"verify_ok={ver.get('ok')} verify_mode={ver.get('verification_mode')}"
    )

    print("\n--- Phase E: restore safety defaults ---")
    call(
        "POST",
        "/api/safety_bypass",
        {
            "ignore_leg_gate": False,
            "hw_block_stand": True,
            "operator": "cursor-live",
            "reason": "restore after live smoke",
        },
    )
    print("\nSMOKE_DONE ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
