#!/usr/bin/env python3
"""Bumi Wave — 最简: 使能→准备→SWING→等待"""
import sys, os, time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")

XML = '<?xml version="1.0" encoding="UTF-8"?><CycloneDDS><Domain id="any"><General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress><Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General><Discovery><ParticipantIndex>auto</ParticipantIndex><Peers><Peer address="192.168.55.102"/></Peers></Discovery><Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility></Domain></CycloneDDS>'

with open(DDS_PATH, "w") as f: f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController()
bot.init(mode=1)
for _ in range(50):
    s = bot.status
    if s: break
    time.sleep(0.1)

print(f"Mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')}) Bat={s.bmsdata.battery_soc}%")

# Step 1: 使能
if s.workmode == 30:
    print("[1] START")
    bot.publish_cmd(action=Action.START)
    time.sleep(0.5)
    s = bot.status
    print(f"    -> {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# Step 2: 准备
print("[2] SWITCH")
bot.publish_cmd(action=Action.SWITCH)
time.sleep(0.5)
s = bot.status
print(f"    -> {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# Step 3: SWING — 只发一次, SDK 文档说 SWING 用 x/yaw 参数控制运动
print("[3] SWING")
bot.publish_cmd(x=0.0, y=0.0, z=0.0, action=Action.SWING)

# Step 4: 等动作完成, 不发任何其他指令
last = s.workmode
for i in range(60):
    time.sleep(0.1)
    s = bot.status
    if s.workmode != last:
        print(f"    [{i*0.1:.1f}s] mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")
        last = s.workmode

print(f"Done: {MODE_NAMES.get(last,'?')} ({last})")
bot.shutdown()
