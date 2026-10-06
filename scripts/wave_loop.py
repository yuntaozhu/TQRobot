#!/usr/bin/env python3
"""Mimic SDK loop: continuous DEFAULT, SWING as single-frame edge trigger"""

import sys, os, time
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")
XML = '<?xml version="1.0" encoding="UTF-8"?><CycloneDDS><Domain id="any"><General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress><Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General><Discovery><ParticipantIndex>auto</ParticipantIndex><Peers><Peer address="192.168.55.102"/></Peers></Discovery><Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility></Domain></CycloneDDS>'
with open(DDS_PATH, "w") as f: f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController(); bot.init(mode=1)
for _ in range(30):
    if bot.status: break
    time.sleep(0.1)

# Enable
while bot.status and bot.status.workmode == 30:
    bot.send_cmd(action=Action.START); time.sleep(0.5)

# Now in 使能, do SWITCH
bot.send_cmd(action=Action.SWITCH); time.sleep(0.5)
print(f"Ready: {MODE_NAMES.get(bot.status.workmode,'?')}")

# === SDK-style loop ===
# Send DEFAULT at ~100Hz, SWING once as edge trigger
swing_frame = 50  # send SWING on frame N
last_mode = bot.status.workmode
for tick in range(150):
    if tick == swing_frame:
        bot.send_cmd(ver=0.3, hor=0.0, action=Action.SWING)
        print(f"Frame {tick}: >>> SWING <<<")
    else:
        bot.send_cmd(action=Action.DEFAULT)

    time.sleep(0.01)  # 10ms ≈ 100Hz

    m = bot.status.workmode if bot.status else -1
    if m != last_mode:
        print(f"Frame {tick}: Mode={m} ({MODE_NAMES.get(m,'?')})")
        last_mode = m

print(f"Final: {MODE_NAMES.get(bot.status.workmode,'?')}")
bot.shutdown()
