"""Live: standing walk → startteach → record → end/save → play #30."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:9550"
SLOT = 1  # field: low indices more likely populated / accepted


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
    except Exception as e:
        print(f"ERR {method} {path}: {e}")
        return 0, {"ok": False, "msg": str(e)}
    payload = json.loads(raw) if raw.startswith("{") else {"raw": raw}
    keys = (
        "ok", "mode", "mode_name", "pose", "msg", "leg_errors", "leg_standby",
        "teach_gate_ok", "force_failed", "action", "outcome",
        "confirmation_source", "reason", "busy",
    )
    print(f"\n=== {method} {path} HTTP {code} ===")
    print(json.dumps({k: payload.get(k) for k in keys if k in payload}, ensure_ascii=False, indent=2))
    return code, payload


def snap(tag: str):
    _, s = call("GET", "/api/state")
    print(
        f"SNAP[{tag}] mode={s.get('mode')} pose={s.get('pose')} "
        f"gate={s.get('teach_gate_ok')} conn={s.get('connected')} "
        f"fault={s.get('leg_errors')} standby={s.get('leg_standby')}"
    )
    return s


def main() -> int:
    s0 = snap("boot")
    if not s0.get("connected"):
        print("ABORT: DDS not connected")
        return 2
    health = s0.get("health") or {}
    readers = int(s0.get("cmd_readers") or 0)
    if health.get("ok") is False or readers < 1:
        print(
            f"ABORT: link unhealthy health={health} cmd_readers={readers} "
            "— 请检查 VONETS / 断电复位后再测"
        )
        return 2

    if s0.get("pose") != "standing":
        print("--- falltostand ---")
        call("POST", "/api/cmd", {"action": "falltostand"}, timeout=120)
        s0 = snap("after_stand")
        if s0.get("pose") != "standing":
            print("ABORT: not standing")
            return 4

    if s0.get("mode") not in (1, 2):
        print(f"ABORT: unexpected mode {s0.get('mode')}")
        return 3

    print(f"\n--- startteach from mode={s0.get('mode')} (expect 11) ---")
    _, r1 = call("POST", "/api/cmd", {"action": "startteach", "index": SLOT}, timeout=40)
    s1 = snap("after_start")
    if not r1.get("ok") or s1.get("mode") != 11:
        print("FAIL startteach — firmware did not enter 11")
        return 6

    print("Recording ~2.5s (hold arms still / small move)...")
    time.sleep(2.5)

    print("\n--- endteach ---")
    _, r2 = call("POST", "/api/cmd", {"action": "endteach"}, timeout=20)
    s2 = snap("after_end")

    print("\n--- saveteach ---")
    _, r3 = call("POST", "/api/cmd", {"action": "saveteach", "index": SLOT}, timeout=20)
    if not r3.get("ok") and s2.get("mode") == 11:
        print("end may be ignored by firmware; retry save with require_end=0 path")
    if not r3.get("ok"):
        print("ABORT saveteach")
        return 8

    print("\n--- playteach ---")
    _, r4 = call("POST", "/api/cmd", {"action": "playteach", "index": SLOT}, timeout=90)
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
        f"\nRESULT start={r1.get('outcome')} end={r2.get('outcome')} "
        f"save={r3.get('outcome')} play={r4.get('outcome')} verify={r5.get('ok')}"
    )
    print("TEACH_WALK_OK" if r5.get("ok") else "TEACH_WALK_PARTIAL")
    return 0 if r5.get("ok") else 10


if __name__ == "__main__":
    sys.exit(main())
