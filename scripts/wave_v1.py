#!/usr/bin/env python3
"""
Bumi Wave Debug v1 — 基线测试
与 wave_only.py 逻辑一致，增加详细诊断日志

安全: 仅 SWING (ver=0.3)，禁止任何站立/行走动作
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

from bumi_control import BumiController, Action, MODE_NAMES, MOTOR_IDS

# ── Helpers ──────────────────────────────────────────────────
def motor_summary(bot):
    """打印关节状态摘要"""
    s = bot.status
    if not s or not s.motorstatearray.motorstates:
        return
    motors = s.motorstatearray.motorstates
    errors = {}
    for m in motors:
        if m.error != 0:
            errors[m.motor_id] = m.error
    arm_ids = [0,1,2,3, 10,11,12,13]
    arm_ok = all(
        any(m.motor_id == i and m.error == 0 for m in motors)
        for i in arm_ids
    )
    leg_errors = sum(1 for m in motors if m.motor_id in (*range(4,10), *range(14,20)) and m.error != 0)
    print(f"  Arms OK: {arm_ok}, Leg errors: {leg_errors}/12")
    if errors:
        print(f"  Error joints: { {MOTOR_IDS.get(k,f'id{k}'): hex(v) for k,v in errors.items()} }")

# ── Main ─────────────────────────────────────────────────────
print("=" * 60)
print("  Bumi Wave Debug v1 — 基线测试 (ver=0.3, 边沿触发)")
print("=" * 60)

bot = BumiController()

# 1. Init
print("\n[1] Initializing DDS (mode=1)...")
if not bot.init(mode=1):
    print("[FAIL] DDS init failed")
    sys.exit(1)
print("     DDS participant created, SetMode(1) sent")

# 2. Wait for status
print("[2] Waiting for status...")
s = None
for i in range(50):
    s = bot.status
    if s is not None:
        print(f"     OK at t={i*0.1:.1f}s")
        break
    time.sleep(0.1)
if s is None:
    print("[FAIL] No status — is robot powered on and connected?")
    bot.shutdown()
    sys.exit(1)

# 3. Status dump
print("[3] Initial status:")
print(f"    Mode:    {s.workmode} ({MODE_NAMES.get(s.workmode, '?')})")
print(f"    Battery: {s.bmsdata.battery_soc}% SOC, {s.bmsdata.battery_temp}°C")
print(f"    Accel:   x={s.imudata.linear_acc[0]:.2f} y={s.imudata.linear_acc[1]:.2f} z={s.imudata.linear_acc[2]:.2f}")
motor_summary(bot)

# 4. Enable if disabled
if s.workmode == 30:
    print("\n[4] START (enable)...")
    bot.publish_cmd(action=Action.START)
    time.sleep(0.5)
    s = bot.status
    print(f"    Mode -> {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# 5. SWITCH to prepare
print("\n[5] SWITCH (prepare)...")
bot.publish_cmd(action=Action.SWITCH)
time.sleep(0.5)
s = bot.status
print(f"    Mode -> {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

if s.workmode != 1:
    print(f"[WARN] Expected mode=1 (准备), got {s.workmode}. Trying SWING anyway...")

# 6. SWING — 边沿触发，只发一次
print("\n[6] SWING (ver=0.3, hor=0.0) — single edge trigger")
bot.publish_cmd(x=0.3, y=0.0, z=0.0, action=Action.SWING)
print("     Command sent. Monitoring mode changes...")

# 7. Monitor for 10 seconds
last_mode = s.workmode
swing_detected = False
for i in range(100):
    time.sleep(0.1)
    s = bot.status
    if s is None:
        continue
    m = s.workmode
    if m != last_mode:
        name = MODE_NAMES.get(m, '?')
        print(f"    t={i*0.1:.1f}s: mode {last_mode} -> {m} ({name})")
        if m == 8:
            swing_detected = True
            print("    *** SWING DETECTED! Mode=8 ***")
        last_mode = m

if not swing_detected:
    print(f"\n    Final mode: {last_mode} ({MODE_NAMES.get(last_mode,'?')})")

# 8. Done
print("\n[DONE]")
if swing_detected:
    print("  [OK] SWING triggered!")
else:
    print("  [FAIL] SWING did not trigger mode=8")
    print("  Next: wave_v2.py (loop DEFAULT + SWING edge)")

bot.shutdown()
