#!/usr/bin/env python3
"""Bumi Wave Demo — state machine: START -> SWITCH -> SWING"""
import sys, os, time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_CONFIG_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")

config_xml = '''<?xml version="1.0" encoding="UTF-8"?>
<CycloneDDS><Domain id="any"><General>
<NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>
<Transport>udp</Transport><AllowMulticast>false</AllowMulticast>
</General><Discovery><ParticipantIndex>auto</ParticipantIndex>
<Peers><Peer address="192.168.55.102"/></Peers></Discovery>
<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>
</Domain></CycloneDDS>'''

with open(DDS_CONFIG_PATH, "w", encoding="utf-8") as f:
    f.write(config_xml)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_CONFIG_PATH}"
sys.path.insert(0, PROJECT_DIR)

from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController(config_file=DDS_CONFIG_PATH)
print("[1] init mode=1 (HighController)...")
bot.init(mode=1)

for i in range(30):
    s = bot.status
    if s:
        print(f"    Mode={MODE_NAMES.get(s.workmode,'?')}")
        break
    time.sleep(0.1)

# Step A: START (toggle enable — if currently disabled, this enables)
print("\n[2] START (enable motors)...")
bot.send_cmd(action=Action.START)
time.sleep(0.5)
s = bot.status
if s:
    print(f"    Mode={MODE_NAMES.get(s.workmode,'?')}")

# Step B: SWITCH (enter prepare mode)
print("\n[3] SWITCH (prepare mode)...")
bot.send_cmd(action=Action.SWITCH)
time.sleep(0.5)
s = bot.status
if s:
    print(f"    Mode={MODE_NAMES.get(s.workmode,'?')}")

# Step C: SWING (wave!)
print("\n[4] SWING (wave)...")
bot.send_cmd(action=Action.SWING)
time.sleep(0.5)
s = bot.status
if s:
    print(f"    Mode={MODE_NAMES.get(s.workmode,'?')}")

time.sleep(2.0)
bot.shutdown()
print("[Done]")
