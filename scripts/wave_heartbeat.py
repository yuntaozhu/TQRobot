#!/usr/bin/env python3
"""Continuous heartbeat DEFAULT, edge-trigger SWING once."""
import sys,os,time,threading

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")
XML = '<?xml version="1.0" encoding="UTF-8"?><CycloneDDS><Domain id="any"><General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress><Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General><Discovery><ParticipantIndex>auto</ParticipantIndex><Peers><Peer address="192.168.55.102"/></Peers></Discovery><Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility></Domain></CycloneDDS>'
with open(DDS_PATH,"w") as f: f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES

dp = DomainParticipant()
q = Qos(Policy.Reliability.Reliable(0))

mt=Topic(dp,"Control_Mode_Topic",SetMode,qos=q); mw=DataWriter(dp,mt)
ct=Topic(dp,"Control_Cmd_Topic",ControlCmd,qos=q); cw=DataWriter(dp,ct)
st=Topic(dp,"Robot_Status_Topic",StatusData,qos=q); sr=DataReader(dp,st)
time.sleep(0.5)

# SetMode
sm=SetMode(); sm.mode=1; mw.write(sm)
time.sleep(1.0)

# Wait status
for _ in range(100):
    ss=sr.take(1) or []
    if ss: break
    time.sleep(0.1)
if not ss: print("NO STATUS"); sys.exit(1)
m=ss[0].workmode
print(f"Mode={m} ({MODE_NAMES.get(m,'?')})")

# Enable
if m==30:
    cmd=ControlCmd(); cmd.axes=[0.0,0.0,0.0]; cmd.action=5
    cw.write(cmd); time.sleep(0.5)

# SWITCH
cmd=ControlCmd(); cmd.axes=[0.0,0.0,0.0]; cmd.action=6
cw.write(cmd); time.sleep(0.5)

# === Heartbeat thread: continuous DEFAULT at ~200Hz ===
running = True
last_mode = 1
swing_requested = False

def heartbeat():
    cmd = ControlCmd(); cmd.axes=[0.0,0.0,0.0]; cmd.action=17  # DEFAULT
    trigger = ControlCmd(); trigger.axes=[0.0,0.0,0.0]; trigger.action=1  # SWING
    while running:
        global swing_requested
        if swing_requested:
            cw.write(trigger)
            swing_requested = False
        else:
            cw.write(cmd)
        time.sleep(0.005)  # 5ms ≈ 200Hz

hb = threading.Thread(target=heartbeat, daemon=True)
hb.start()

# Let heartbeat run for 2 seconds, then trigger SWING
time.sleep(2.0)
print("Requesting SWING...")
swing_requested = True

# Watch mode
for i in range(60):
    time.sleep(0.1)
    ss = sr.take(1) or []
    if ss:
        mn = ss[0].workmode
        if mn != last_mode:
            print(f"  t={i*0.1:.1f}s mode={mn} ({MODE_NAMES.get(mn,'?')})")
            last_mode = mn

running = False
print("Done")
