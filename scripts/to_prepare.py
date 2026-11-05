"""Bring Bumi to prepare mode: default -> (if lying) falltostand -> switch."""
from __future__ import annotations

import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:9550"


def get(path: str) -> dict:
    with urllib.request.urlopen(BASE + path, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


def cmd(action: str, **extra) -> dict:
    body = json.dumps({"action": action, "ver": 0, "hor": 0, **extra}).encode("utf-8")
    req = urllib.request.Request(
        BASE + "/api/cmd",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def summarize(st: dict) -> str:
    a = st.get("accel") or [0, 0, 0]
    return (
        f"mode={st.get('mode')}({st.get('mode_name')}) "
        f"batt={st.get('battery')}% "
        f"accel=[{a[0]:.2f},{a[1]:.2f},{a[2]:.2f}] "
        f"leg_err={st.get('leg_errors')} connected={st.get('connected')}"
    )


def is_lying(st: dict) -> bool:
    a = st.get("accel") or [0, 0, 0]
    return abs(float(a[0])) > 5


def main() -> int:
    try:
        st = get("/api/state")
    except Exception as e:
        print("无法连接 BumiServer:", e)
        return 1

    print("BEFORE", summarize(st))

    print(">> default")
    print(cmd("default"))
    time.sleep(0.8)

    st = get("/api/state")
    if is_lying(st):
        print("检测到平躺，发送 falltostand（请确保空地）…")
        print(cmd("falltostand"))
        stood = False
        for i in range(25):
            time.sleep(1)
            st = get("/api/state")
            print(f"  t+{i+1}s", summarize(st))
            if not is_lying(st) and abs(float((st.get("accel") or [0, 0, 9])[2])) > 5:
                print("已接近站立")
                stood = True
                break
        if not stood:
            print("起身未完成：请人手扶正站稳，再重新运行本脚本")
            print("当前 mode 虽可能已是准备，但躺姿+腿错时不建议录示教")
            return 2
        time.sleep(1.5)

    if st.get("mode") != 1:
        print(">> switch (准备)")
        print(cmd("switch"))
        time.sleep(0.5)
        st = get("/api/state")
    else:
        print("mode 已是准备，跳过 switch")

    print("AFTER", summarize(st))
    if st.get("mode") == 1 and not is_lying(st):
        print("SUCCESS: 准备模式且已站立")
        return 0
    if st.get("mode") == 1:
        print("PARTIAL: 已是准备模式，但仍像躺姿/腿错，请先扶正再录")
        return 4

    print("FAIL: 仍未进入准备。常见原因：仍躺着 / 腿电机全错 / 电量过低")
    print("请：人手扶正 → 主页点「起身」→ 再点「准备」；电量建议>30%")
    return 3


if __name__ == "__main__":
    sys.exit(main())
