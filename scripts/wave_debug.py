#!/usr/bin/env python3
"""Wave debug — check DDS writer is working"""
import sys, os, time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")

XML = '''<?xml version="1.0" encoding="UTF-8"?>
<CycloneDDS><Domain id="any">
<General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>
<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>
<Discovery><ParticipantIndex>auto</ParticipantIndex>
<Peers><Peer address="192.168.55.102"/></Peers></Discovery>
<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>
</Domain></CycloneDDS>'''

with open(DDS_PATH, "w", encoding="utf-8") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController(config_file=DDS_PATH)

print("[1] Init mode=1")
bot.init(mode=1)

for _ in range(30):
    s = bot.status
    if s:
        print(f"    Status OK: mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")
        break
    time.sleep(0.1)

# Enable if needed
if s.workmode == 30:
    print("[2] START")
    bot.send_cmd(action=Action.START)
    time.sleep(0.5)

# SWITCH
print("[3] SWITCH")
bot.send_cmd(action=Action.SWITCH)
time.sleep(0.5)

# Check writer is actually alive
print(f"[4] Writer alive: {bot._cmd_writer is not None}")

# Try SWING with non-zero axes (ver=0.3 might mean "speed" of wave?)
print("[5] SWING action=1 ver=0.3 hor=0.0")
bot.send_cmd(ver=0.3, hor=0.0, action=Action.SWING)
time.sleep(1.0)
s = bot.status
print(f"    Mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# Try SWING with different params
print("[6] SWING action=1 ver=0.5 hor=0.0")
bot.send_cmd(ver=0.5, hor=0.0, action=Action.SWING)
time.sleep(1.0)
s = bot.status
print(f"    Mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# Try raw SWING enum value directly (not through send_cmd)
print("[7] Raw SWING via writer directly")
from bumi_control.types import ControlCmd
from cyclonedds.idl.types import uint16
cmd = ControlCmd()
cmd.axes = [0.3, 0.0, 0.0]  # x=ver, y=0, z=hor
cmd.action = 1  # SWING
cmd.data = uint16(0)
bot._cmd_writer.write(cmd)
time.sleep(1.5)
s = bot.status
print(f"    Mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

bot.shutdown()
print("[DONE]")
