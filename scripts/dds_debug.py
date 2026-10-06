#!/usr/bin/env python3
"""Debug: discover what topics the robot has"""
import sys, os, time

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")

# DDS config with tracing
XML = '''<?xml version="1.0" encoding="UTF-8"?>
<CycloneDDS><Domain id="any">
<General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>
<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>
<Discovery><ParticipantIndex>auto</ParticipantIndex>
<Peers><Peer address="192.168.55.102"/></Peers></Discovery>
<Tracing><Verbosity>config</Verbosity><OutputFile>dds_trace.log</OutputFile></Tracing>
<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>
</Domain></CycloneDDS>'''

with open(DDS_PATH, "w", encoding="utf-8") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController(config_file=DDS_PATH)
bot.init(mode=1)

# Wait 5 seconds for discovery
print("Waiting 5s for discovery...")
time.sleep(5.0)

# Try sending SWING
print("Sending SWING...")
bot.send_cmd(action=Action.SWING)
time.sleep(3.0)
s = bot.status
if s: print(f"Mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

bot.shutdown()

# Print trace
print("\n=== DDS Trace ===")
with open("dds_trace.log") as f:
    for line in f:
        if any(k in line for k in ['topic', 'Topic', 'writer', 'reader', 'WRITER', 'READER', 'matched', 'Matched', 'discover', 'control', 'Control']):
            print(line.rstrip())
