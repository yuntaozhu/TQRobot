#!/usr/bin/env python3
"""
Bumi Wave Debug v3 — 多变体矩阵测试
依次尝试不同参数组合，看哪个能触发 SWING (mode=8)

安全: 仅 SWING, ver≤0.5, hor=0, 不站立
"""
import sys, os, time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")

XML = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<CycloneDDS><Domain id="any">'
       '<General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>'
       '<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>'
       '<Discovery><ParticipantIndex>auto</ParticipantIndex>'
       '<Peers><Peer address="192.168.55.102"/></Peers></Discovery>'
       '<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>'
       '</Domain></CycloneDDS>')

with open(DDS_PATH, "w") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController()
bot.init(mode=1)

for _ in range(50):
    if bot.status: break
    time.sleep(0.1)

s = bot.status
print(f"Init: mode={s.workmode}")

# Enable
while s and s.workmode == 30:
    bot.publish_cmd(action=Action.START); time.sleep(0.5)
    s = bot.status

# SWITCH
bot.publish_cmd(action=Action.SWITCH); time.sleep(0.5)
s = bot.status
print(f"After SWITCH: mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

if s.workmode != 1:
    print("[WARN] Not in prepare mode (1), trying SWING anyway...")

# ── Test Matrix ──────────────────────────────────────────────
# 变体: (ver, hor, label)
variants = [
    (0.0, 0.0, "ver=0.0 hor=0.0"),
    (0.1, 0.0, "ver=0.1 hor=0.0"),
    (0.2, 0.0, "ver=0.2 hor=0.0"),
    (0.3, 0.0, "ver=0.3 hor=0.0"),
    (0.5, 0.0, "ver=0.5 hor=0.0"),
    (0.0, 0.1, "ver=0.0 hor=0.1"),
    (0.1, 0.1, "ver=0.1 hor=0.1"),
    (0.3, 0.1, "ver=0.3 hor=0.1"),
]

results = []

for ver, hor, label in variants:
    # Ensure we're in prepare mode
    s = bot.status
    if s and s.workmode not in (1, 8, 9, 10):
        print(f"  (re-SWITCH, current mode={s.workmode})")
        bot.publish_cmd(action=Action.SWITCH)
        time.sleep(0.3)

    print(f"\n--- Test: {label} ---")
    bot.publish_cmd(x=ver, y=0.0, z=hor, action=Action.SWING)

    # Wait for mode change
    detected = False
    for _ in range(20):
        time.sleep(0.15)
        s = bot.status
        if s and s.workmode == 8:
            detected = True
            break
        elif s and s.workmode not in (1,):
            print(f"    mode -> {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

    if detected:
        print(f"  *** SWING OK! {label} ***")
        results.append((label, True))
        # Wait for SWING to complete before next test
        for _ in range(40):
            time.sleep(0.1)
            s = bot.status
            if s and s.workmode == 1:
                print(f"    SWING complete, back to mode=1")
                break
    else:
        s = bot.status
        m = s.workmode if s else -1
        print(f"  No mode=8, final mode={m} ({MODE_NAMES.get(m,'?')})")
        results.append((label, False))

    time.sleep(1.0)  # gap between tests

# ── Summary ──────────────────────────────────────────────────
print("\n" + "=" * 60)
print("  Test Matrix Results:")
print("=" * 60)
for label, ok in results:
    mark = "✓" if ok else "✗"
    print(f"  {mark} {label}")

n_ok = sum(1 for _, ok in results if ok)
print(f"\n  {n_ok}/{len(results)} variants triggered SWING")

if n_ok == 0:
    print("\n  所有参数都未能触发 SWING.")
    print("  可能原因:")
    print("    1. 腿关节 error=0x01 阻止运控执行动作")
    print("    2. DDS writer 未真正发送数据 (需抓包验证)")
    print("    3. 运控板固件版本与 SDK v3.1.0 不匹配")
    print("  下一步: wave_v4.py (绕过 BumiController, 原始 DDS)")

bot.shutdown()
