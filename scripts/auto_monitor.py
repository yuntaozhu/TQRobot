#!/usr/bin/env python3
"""
Bumi Auto-Monitor — 持续监控机器人状态，自动检测姿态变化并尝试 SWING

当检测到 accel_z < 0（翻转为仰卧）时，自动触发 SWING 测试
"""
import sys, os, time, json
from datetime import datetime

PROJECT_DIR = r'C:\waibao\bumi'
DDS_PATH = os.path.join(PROJECT_DIR, 'bumi_control', 'dds.xml')
LOG_PATH = os.path.join(PROJECT_DIR, 'handoffs', 'auto_monitor_log.jsonl')

XML = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<CycloneDDS><Domain id="any">'
       '<General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>'
       '<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>'
       '<Discovery><ParticipantIndex>auto</ParticipantIndex>'
       '<Peers><Peer address="192.168.55.102"/></Peers></Discovery>'
       '<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>'
       '</Domain></CycloneDDS>')

with open(DDS_PATH, 'w') as f: f.write(XML)
os.environ['CYCLONEDDS_URI'] = f'file://{DDS_PATH}'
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
ct = Topic(dp, 'Control_Cmd_Topic', ControlCmd, qos=qos)
cw = DataWriter(dp, ct)
st = Topic(dp, 'Robot_Status_Topic', StatusData, qos=qos)
sr = DataReader(dp, st)
mt = Topic(dp, 'Control_Mode_Topic', SetMode, qos=qos)
mw = DataWriter(dp, mt)

# SetMode
sm = SetMode(); sm.mode = 1; mw.write(sm)
time.sleep(0.3)

# Read initial state
for _ in range(20):
    ss = sr.take(1) or []
    if ss: break; time.sleep(0.1)

if not ss:
    print(json.dumps({"status": "NO_ROBOT", "time": datetime.now().isoformat()}))
    sys.exit(0)

s = ss[0]
prev_mode = s.workmode
prev_accel_z = s.imudata.linear_acc[2]
prev_batt = s.bmsdata.battery_soc

# Ensure mode 1
cmd = ControlCmd(); cmd.axes = [0.0, 0.0, 0.0]; cmd.data = uint16(0)
if s.workmode == 30:
    cmd.action = 5; cw.write(cmd); time.sleep(0.5)
    ss = sr.take(1) or []; s = ss[0] if ss else s
if s.workmode == 0:
    cmd.action = 6; cw.write(cmd); time.sleep(0.5)
    ss = sr.take(1) or []; s = ss[0] if ss else s

data = {
    "time": datetime.now().isoformat(),
    "mode": s.workmode if s else -1,
    "mode_name": MODE_NAMES.get(s.workmode, '?') if s else '?',
    "accel_z": round(prev_accel_z, 3),
    "battery": s.bmsdata.battery_soc if s else -1,
    "pose": "face_down" if prev_accel_z > 0.5 else "face_up" if prev_accel_z < -0.5 else "sideways",
    "action": None,
    "result": None,
}

# If face-up, try SWING!
FACE_UP = prev_accel_z < -0.5
if FACE_UP and (s.workmode if s else -1) == 1:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] Face-up detected! Trying SWING...")
    cmd.action = 1; cmd.axes = [0.3, 0.0, 0.0]
    cw.write(cmd)

    swing_ok = False
    for i in range(20):
        time.sleep(0.15)
        ss = sr.take(1) or []
        if ss and ss[0].workmode == 8:
            swing_ok = True
            break
        elif ss and ss[0].workmode != 1:
            break

    data["action"] = "SWING"
    data["result"] = "OK_mode=8" if swing_ok else "NO_RESPONSE"
    print(f"  Result: {'SUCCESS!' if swing_ok else 'No response (still not triggering)'}")
else:
    data["action"] = "monitor_only"
    data["result"] = f"face_down_skip" if not FACE_UP else f"mode_{s.workmode if s else '?'}_skip"

# Log
with open(LOG_PATH, 'a') as f:
    f.write(json.dumps(data) + '\n')

print(json.dumps(data))
