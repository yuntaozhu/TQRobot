"""After save #1: enable → stand → playteach → verify."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:9550"
SLOT = 1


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
        "ok", "mode", "mode_name", "pose", "msg", "action", "outcome",
        "skipped", "teach_gate_ok", "reason",
    )
    print(f"\n=== {method} {path} HTTP {code} ===")
    print(json.dumps({k: payload.get(k) for k in keys if k in payload}, ensure_ascii=False, indent=2))
    return code, payload


def snap(tag: str):
    _, s = call("GET", "/api/state")
    h = s.get("health") or {}
    print(
        f"SNAP[{tag}] mode={s.get('mode')} pose={s.get('pose')} "
        f"conn={s.get('connected')} readers={s.get('cmd_readers')} "
        f"health_ok={h.get('ok')} age={h.get('age_status_sec')}"
    )
    return s


def wait_link(n: int = 30) -> bool:
    for i in range(n):
        s = snap(f"wait{i}")
        h = s.get("health") or {}
        if s.get("connected") and int(s.get("cmd_readers") or 0) >= 1 and h.get("ok"):
            return True
        time.sleep(2)
    return False


def main() -> int:
    if not wait_link():
        print("ABORT: link not ready")
        return 2

    s = snap("boot")
    if s.get("mode") == 30:
        print("--- start/enable ---")
        call("POST", "/api/cmd", {"action": "start"})
        time.sleep(1)
        s = snap("after_start")

    if s.get("pose") != "standing":
        print("--- falltostand ---")
        call("POST", "/api/cmd", {"action": "falltostand"}, timeout=120)
        s = snap("after_stand")
        if s.get("pose") != "standing":
            print("ABORT: not standing")
            return 4

    print(f"\n--- playteach #{SLOT} ---")
    _, r = call("POST", "/api/cmd", {"action": "playteach", "index": SLOT}, timeout=90)
    s = snap("after_play")
    if not r.get("ok") and s.get("mode") != 23:
        print("ABORT play")
        return 9

    _, v = call(
        "POST",
        "/api/teach_ledger/verify",
        {"index": SLOT, "operator": "cursor-live", "force_manual": False},
    )
    snap("final")
    print(f"PLAY outcome={r.get('outcome')} verify={v.get('ok')} mode={s.get('mode')}")
    print("TEACH_PLAY_OK" if r.get("ok") or s.get("mode") in (23, 1, 2, 12) else "TEACH_PLAY_FAIL")
    return 0 if r.get("ok") else 10


if __name__ == "__main__":
    sys.exit(main())
