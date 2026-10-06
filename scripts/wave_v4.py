#!/usr/bin/env python3
"""
Bumi Wave Debug v4 — 纯原始 DDS，绕过 BumiController
直接操作 DomainParticipant/DataWriter/DataReader

安全: 仅 SWING (ver<=0.5), 不站立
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

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES

# ── Init DDS ─────────────────────────────────────────────────
print("[1] Creating DDS participant...")
dp = DomainParticipant()
qos = Qos(Policy.Reliability.Reliable(0))

# Create ALL topics BEFORE SetMode (exact C++ SDK order)
print("[2] Creating topics...")
mode_topic = Topic(dp, "Control_Mode_Topic", SetMode, qos=qos)
mode_writer = DataWriter(dp, mode_topic)

cmd_topic = Topic(dp, "Control_Cmd_Topic", ControlCmd, qos=qos)
cmd_writer = DataWriter(dp, cmd_topic)

status_topic = Topic(dp, "Robot_Status_Topic", StatusData, qos=qos)
status_reader = DataReader(dp, status_topic)

# SetMode
print("[3] SetMode(mode=1) HighController...")
sm = SetMode()
sm.mode = 1
mode_writer.write(sm)
time.sleep(1.0)  # longer discovery wait

# Wait for status
print("[4] Waiting for status...")
s = None
for _ in range(50):
    samples = status_reader.take(1) or []
    if samples:
        s = samples[0]
        break
    time.sleep(0.1)

if not s:
    print("[FAIL] No status received")
    sys.exit(1)

print(f"    Mode: {s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")
print(f"    Accel Z: {s.imudata.linear_acc[2]:.2f}")

# If not in mode 1, try to get there
if s.workmode == 30:
    print("[5] START (enable)...")
    cmd = ControlCmd()
    cmd.axes = [0.0, 0.0, 0.0]
    cmd.action = 5  # START
    cmd.data = uint16(0)
    cmd_writer.write(cmd)
    time.sleep(0.5)

if s.workmode != 1:
    print("[5] SWITCH (prepare)...")
    cmd = ControlCmd()
    cmd.axes = [0.0, 0.0, 0.0]
    cmd.action = 6  # SWITCH
    cmd.data = uint16(0)
    cmd_writer.write(cmd)
    time.sleep(0.5)

# ── SWING Test ────────────────────────────────────────────────
# 3 attempts with different axis values
tests = [
    ("ver=0.0 hor=0.0", 0.0, 0.0),
    ("ver=0.3 hor=0.0", 0.3, 0.0),
    ("ver=0.5 hor=0.0", 0.5, 0.0),
    ("ver=0.0 hor=0.3", 0.0, 0.3),
]

for label, ver, hor in tests:
    print(f"\n[6] SWING: {label}")
    cmd = ControlCmd()
    # v3.1.0 axes=[x, y, z]=[ver, 0, hor]
    cmd.axes = [float(ver), 0.0, float(hor)]
    cmd.action = 1  # SWING
    cmd.data = uint16(0)
    cmd_writer.write(cmd)
    print(f"    Wrote: action=1 axes=[{ver}, 0, {hor}]")

    # Wait up to 3s for mode change
    for _ in range(30):
        time.sleep(0.1)
        samples = status_reader.take(1) or []
        if samples:
            m = samples[0].workmode
            if m != 1 and m != s.workmode:
                name = MODE_NAMES.get(m, '?')
                print(f"    Mode changed: {m} ({name})")
                if m == 8:
                    print("    *** SWING OK! ***")
                s = samples[0]
                break
    else:
        # Check final mode
        samples = status_reader.take(1) or []
        m = samples[0].workmode if samples else -1
        print(f"    No mode change, still {m} ({MODE_NAMES.get(m,'?')})")

    # Re-SWITCH if mode changed from 1
    if s.workmode != 1:
        print("    Re-SWITCH to prepare...")
        cmd.action = 6  # SWITCH
        cmd.axes = [0.0, 0.0, 0.0]
        cmd_writer.write(cmd)
        time.sleep(0.5)

print("\n[DONE]")
print("If SWING never triggered, likely causes:")
print("  1. Robot is face-down (accel_z>0), try face-up (accel_z<0)")
print("  2. Firmware version mismatch with SDK v3.1.0")
print("  3. Need to verify with Wireshark that packets are actually sent")
