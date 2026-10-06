#!/usr/bin/env python3
"""
Bumi Autopilot — 后台持续监控，姿态翻转为仰卧时自动尝试 SWING

部署: 在后台持续运行，每 2 秒检查一次机器人状态
当检测到 accel_z < 0（仰卧/面朝上）时，自动执行 SWING 测试并记录

安全: 仅 SWING (ver≤0.3)，绝不执行任何站立/行走动作
"""
import sys, os, time, json
from datetime import datetime

PROJECT_DIR = r'C:\waibao\bumi'
DDS_PATH = os.path.join(PROJECT_DIR, 'bumi_control', 'dds.xml')
LOG_PATH = os.path.join(PROJECT_DIR, 'handoffs', 'autopilot_log.jsonl')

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
from bumi_control import MODE_NAMES, MOTOR_IDS

def log(entry):
    """Append JSON line to log file."""
    with open(LOG_PATH, 'a') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')
    # Also print for terminal
    ts = entry.get('time', '')[-8:] if 'time' in entry else ''
    print(f"[{ts}] {entry.get('event','?')}: {entry.get('msg','')}")

def init_dds():
    """Initialize DDS connection. Returns (cw, sr) or (None, None)."""
    try:
        dp = DomainParticipant()
        qos = Qos(Policy.Reliability.Reliable(0))
        ct = Topic(dp, 'Control_Cmd_Topic', ControlCmd, qos=qos)
        cw = DataWriter(dp, ct)
        st = Topic(dp, 'Robot_Status_Topic', StatusData, qos=qos)
        sr = DataReader(dp, st)
        mt = Topic(dp, 'Control_Mode_Topic', SetMode, qos=qos)
        mw = DataWriter(dp, mt)
        sm = SetMode(); sm.mode = 1
        mw.write(sm)
        time.sleep(0.3)
        return cw, sr
    except Exception as e:
        log({"time": datetime.now().isoformat(), "event": "DDS_INIT_FAIL", "msg": str(e)})
        return None, None

def read_status(sr):
    """Read latest status. Returns StatusData or None."""
    try:
        samples = sr.take(1) or []
        return samples[0] if samples else None
    except:
        return None

def ensure_mode1(cw, sr):
    """Ensure robot is in mode 1 (prepare). Returns True if successful."""
    cmd = ControlCmd(); cmd.data = uint16(0); cmd.axes = [0.0, 0.0, 0.0]
    for _ in range(5):
        s = read_status(sr)
        if not s: time.sleep(0.2); continue
        if s.workmode == 1: return True
        if s.workmode == 30:
            cmd.action = 5; cw.write(cmd); time.sleep(0.5)  # enable
        elif s.workmode == 0:
            cmd.action = 6; cw.write(cmd); time.sleep(0.5)  # prepare
        else:
            # Unknown mode, try SWITCH
            cmd.action = 6; cw.write(cmd); time.sleep(0.5)
    return read_status(sr) is not None and read_status(sr).workmode == 1

def try_swing(cw, sr, ver=0.3):
    """Attempt SWING. Returns (success, result_mode)."""
    cmd = ControlCmd(); cmd.data = uint16(0)
    cmd.action = 1; cmd.axes = [float(ver), 0.0, 0.0]
    cw.write(cmd)

    for i in range(25):
        time.sleep(0.1)
        s = read_status(sr)
        if s and s.workmode != 1:
            return (s.workmode == 8, s.workmode)
    return (False, read_status(sr).workmode if read_status(sr) else -1)

# ═══════════════════════════════════════════════════════════════
log({"time": datetime.now().isoformat(), "event": "AUTOPILOT_START", "msg": "Bumi autopilot started"})

ROBOT_WAS_OFFLINE = False
FACE_UP_SWING_TRIED = False
PREV_ACCEL_Z = None
CYCLE = 0

while True:
    CYCLE += 1
    cw, sr = init_dds()

    if cw is None:
        if not ROBOT_WAS_OFFLINE:
            log({"time": datetime.now().isoformat(), "event": "ROBOT_OFFLINE", "msg": "Cannot reach robot"})
            ROBOT_WAS_OFFLINE = True
        time.sleep(5)
        continue

    if ROBOT_WAS_OFFLINE:
        log({"time": datetime.now().isoformat(), "event": "ROBOT_ONLINE", "msg": "Robot reconnected"})
        ROBOT_WAS_OFFLINE = False

    s = read_status(sr)
    if not s:
        time.sleep(2)
        continue

    az = round(s.imudata.linear_acc[2], 3)
    mode = s.workmode
    batt = s.bmsdata.battery_soc
    pose = "face_down" if az > 0.5 else "face_up" if az < -0.5 else "sideways"

    # Log significant changes
    if PREV_ACCEL_Z is None or abs(az - PREV_ACCEL_Z) > 0.3:
        log({"time": datetime.now().isoformat(), "event": "POSE", "msg": f"{pose} accel_z={az} mode={mode} batt={batt}%"})
        PREV_ACCEL_Z = az

    # FACE UP detected! Try SWING!
    if pose == "face_up" and mode == 1 and not FACE_UP_SWING_TRIED:
        log({"time": datetime.now().isoformat(), "event": "FACE_UP_DETECTED", "msg": "Robot is now face-up! Attempting SWING..."})
        ensure_mode1(cw, sr)
        ok, result_mode = try_swing(cw, sr, ver=0.3)
        log({
            "time": datetime.now().isoformat(), "event": "SWING_ATTEMPT",
            "msg": f"Result: {'SUCCESS mode=8!' if ok else f'FAIL mode={result_mode}'}",
            "success": ok, "result_mode": result_mode
        })
        FACE_UP_SWING_TRIED = True

    # Reset face_up flag if robot goes back to face_down
    if pose == "face_down" and FACE_UP_SWING_TRIED:
        FACE_UP_SWING_TRIED = False

    # Log heartbeat and current status every ~60s
    if CYCLE % 30 == 0:
        log({"time": datetime.now().isoformat(), "event": "HEARTBEAT",
             "msg": f"cycle={CYCLE} {pose} mode={mode} batt={batt}% accel_z={az}"})

    time.sleep(2)
