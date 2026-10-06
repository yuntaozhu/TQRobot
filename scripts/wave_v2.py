#!/usr/bin/env python3
"""
Bumi Wave Debug v2 — 模拟 SDK 手柄循环
持续以 ~100Hz 发送 DEFAULT，SWING 单帧边沿触发。
与 GitHub example_high.cpp / test_high.py 逻辑完全一致。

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

from bumi_control import BumiController, Action, MODE_NAMES

# ── Init ─────────────────────────────────────────────────────
bot = BumiController()
bot.init(mode=1)

for _ in range(50):
    if bot.status: break
    time.sleep(0.1)

s = bot.status
print(f"Init: mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# Enable if needed
while s and s.workmode == 30:
    bot.publish_cmd(action=Action.START)
    time.sleep(0.5)
    s = bot.status
    print(f"  START -> {s.workmode}")

# SWITCH
bot.publish_cmd(action=Action.SWITCH)
time.sleep(0.5)
s = bot.status
print(f"  SWITCH -> {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# ── SDK-style loop ───────────────────────────────────────────
# 精确复现 example_high.cpp 逻辑:
#   - 默认 action=DEFAULT, x=axes[1], yaw=axes[0]
#   - SWING 只在按键边沿触发一帧，之后回到 DEFAULT
#   - sleep(2ms) 每循环 (C++), Python 用 10ms

print("\nLoop: 100Hz DEFAULT loop, SWING trigger at frame 50...")
swing_frame = 50
last_mode = s.workmode if s else -1
swing_sent = False
swing_detected = False

for tick in range(150):
    # 决定 action: 只在指定帧发 SWING
    if tick == swing_frame:
        action = Action.SWING
        x_val = 0.3
        z_val = 0.0
        swing_sent = True
    else:
        action = Action.DEFAULT
        x_val = 0.0
        z_val = 0.0

    # 发送 (匹配 C++ SDK: publish_cmd(x, 0, yaw, action, index))
    bot.publish_cmd(x=x_val, y=0.0, z=z_val, action=action)

    if tick == swing_frame:
        print(f"  Frame {tick}: >>> SWING edge trigger <<<")

    time.sleep(0.01)  # 10ms = 100Hz

    # 检查 mode 变化
    s = bot.status
    m = s.workmode if s else -1
    if m != last_mode:
        name = MODE_NAMES.get(m, '?')
        print(f"  Frame {tick}: mode {last_mode} -> {m} ({name})")
        if m == 8:
            swing_detected = True
            print("  *** SWING DETECTED! Mode=8 ***")
        last_mode = m

# ── Result ───────────────────────────────────────────────────
print(f"\nFinal mode: {last_mode} ({MODE_NAMES.get(last_mode,'?')})")
if swing_detected:
    print("✓ SWING 成功触发！")
elif swing_sent:
    print("✗ SWING 已发送但 mode 未变到 8")
    print("  下一步: wave_v3.py (多变体测试)")

bot.shutdown()
