#!/usr/bin/env python3
"""Direct DDS wave — raw cyclonedds, generates config inline"""
import sys, os, time
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")
XML = '<?xml version="1.0" encoding="UTF-8"?><CycloneDDS><Domain id="any"><General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress><Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General><Discovery><ParticipantIndex>auto</ParticipantIndex><Peers><Peer address="192.168.55.102"/></Peers></Discovery><Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility></Domain></CycloneDDS>'
with open(DDS_PATH, "w") as f: f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES

dp = DomainParticipant()
qos = Qos(Policy.Reliability.Reliable(0))

# Topics
print("[1] Creating topics...")
mt = Topic(dp, "Control_Mode_Topic", SetMode, qos=qos)
mw = DataWriter(dp, mt)

st = Topic(dp, "Robot_Status_Topic", StatusData, qos=qos)
sr = DataReader(dp, st)

ct = Topic(dp, "Control_Cmd_Topic", ControlCmd, qos=qos)
cw = DataWriter(dp, ct)

# SetMode HighController
sm = SetMode(); sm.mode = 1
mw.write(sm)
time.sleep(0.5)

# Wait status
for _ in range(30):
    ss = sr.take(1) or []
    if ss: break
    time.sleep(0.1)
ss = sr.take(1) or []
m = ss[0].workmode if ss else -1
print(f"    Mode={m} ({MODE_NAMES.get(m,'?')})")

if m < 0:
    print("[FAIL] No status")
    sys.exit(1)

# Enable if disabled
cmd = ControlCmd()
cmd.axes = [0.0, 0.0, 0.0]
cmd.data = uint16(0)

if m == 30:
    print("[2] START")
    cmd.action = 5; cw.write(cmd)
    time.sleep(0.5)
    ss = sr.take(1) or []
    m = ss[0].workmode if ss else -1
    print(f"    -> {MODE_NAMES.get(m,'?')}")

# SWITCH
print("[3] SWITCH")
cmd.action = 6; cw.write(cmd)
time.sleep(0.5)
ss = sr.take(1) or []
m = ss[0].workmode if ss else -1
print(f"    -> {MODE_NAMES.get(m,'?')}")

# SWING!
print("[4] SWING (ver=0.1)")
cmd.action = 1
cmd.axes = [0.1, 0.0, 0.0]  # x=ver, y=0, z=hor
cw.write(cmd)
time.sleep(1.0)
ss = sr.take(1) or []
m = ss[0].workmode if ss else -1
print(f"    -> {MODE_NAMES.get(m,'?')} ({m})")
print("    SUCCESS!" if m == 8 else "")

time.sleep(2)
print("[DONE]")
