"""P1 live retest: soft multi-pass, force→cooldown, fault/standby logs."""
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
    keep = (
        "ok", "mode", "mode_name", "pose", "msg", "leg_errors", "leg_standby",
        "leg_nonzero", "leg_blocked", "ignore_leg_gate", "teach_gate_ok",
        "need_force_disable", "force_failed", "stand_cooldown_s",
        "stand_cooldown_reason", "reason", "action", "outcome", "busy", "pulsed",
    )
    slim = {k: payload.get(k) for k in keep if k in payload}
    print(f"\n=== {method} {path} HTTP {code} ===")
    print(json.dumps(slim, ensure_ascii=False, indent=2))
    return code, payload


def snap(tag: str):
    _, s = call("GET", "/api/state")
    print(
        f"SNAP[{tag}] mode={s.get('mode')} pose={s.get('pose')} "
        f"fault={s.get('leg_errors')} standby={s.get('leg_standby')} "
        f"cool={s.get('stand_cooldown_s')} reason={s.get('stand_cooldown_reason')!r} "
        f"teach_ok={s.get('teach_gate_ok')} batt={s.get('battery')} "
        f"conn={s.get('connected')}"
    )
    return s


def main() -> int:
    s0 = snap("boot")
    if not s0.get("connected"):
        print("ABORT: not connected — 检查 VONETS / 192.168.55.102 / 是否已开机")
        return 2
    if "stand_cooldown_s" not in s0:
        print("ABORT: server missing stand_cooldown_s — 未加载 P1 代码？请重启 High 桥")
        return 3
    if "leg_standby" not in s0:
        print("ABORT: server missing leg_standby — 未加载 P0 代码？")
        return 3

    call(
        "POST",
        "/api/safety_bypass",
        {
            "ignore_leg_gate": False,
            "hw_block_stand": True,
            "operator": "cursor-live",
            "reason": "P1 retest: safe defaults",
        },
    )

    print("\n--- 1) Stand ---")
    call("POST", "/api/cmd", {"action": "falltostand"}, timeout=120)
    s1 = snap("after_stand")
    if s1.get("pose") != "standing":
        print("ABORT: stand failed")
        return 4

    print("\n--- 2) Soft teach_ready (expect multi soft, maybe need_force) ---")
    _, ready = call(
        "POST",
        "/api/teach_ready",
        {"do_stand": False, "force_disable": False},
        timeout=150,
    )
    s2 = snap("after_soft_ready")
    soft_ok = s2.get("mode") == 1 and s2.get("pose") == "standing"
    if soft_ok:
        print("SOFT_PATH_OK: mode1+standing without force")
    else:
        print(
            f"SOFT_NEED_FORCE: mode={s2.get('mode')} pose={s2.get('pose')} "
            f"need_force={ready.get('need_force_disable')}"
        )
        print("NEED_OPERATOR: 扶稳后回复「已扶稳」再继续 force；本脚本先停在此处安全点")
        return 5

    print("\n--- 3) Teach #30 ---")
    _, r_start = call("POST", "/api/cmd", {"action": "startteach", "index": SLOT})
    if not r_start.get("ok"):
        print("ABORT startteach")
        return 6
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
        f"\nTEACH start={r_start.get('outcome')} end={r_end.get('outcome')} "
        f"save={r_save.get('outcome')} play={r_play.get('outcome')} "
        f"verify_ok={r_ver.get('ok')}"
    )
    print("SMOKE_P1_DONE ok" if r_ver.get("ok") else "SMOKE_P1_DONE partial")
    return 0 if r_ver.get("ok") else 10


if __name__ == "__main__":
    sys.exit(main())
