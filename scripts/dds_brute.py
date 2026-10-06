#!/usr/bin/env python3
"""Brute-force the robot's ControlCmd topic name"""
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

with open(DDS_PATH, "w") as f: f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.qos import Qos, Policy
from bumi_control.types import ControlCmd, SetMode, StatusData
from bumi_control import Action, MODE_NAMES
import threading

# Topic names to try for ControlCmd
TOPIC_NAMES = [
    "Control_Cmd_Topic",
    "Control_Cmd",
    "Robot_Control_Cmd_Topic",
    "Robot_Control_Cmd",
    "Cmd_Topic",
    "RobotControlCmd_ControlCmd",
    "rt/robot_control_cmd",
    "RobotControlCmd::ControlCmd",
]

for tname in TOPIC_NAMES:
    try:
        dp = DomainParticipant()
        qos = Qos(Policy.Reliability.Reliable(0))

        # Create mode topic to fire up the robot
        mode_topic = Topic(dp, "Control_Mode_Topic", SetMode, qos=qos)
        mode_writer = DataWriter(dp, mode_topic)
        set_mode = SetMode()
        set_mode.mode = 1
        mode_writer.write(set_mode)
        time.sleep(0.2)

        # Create cmd writer on test topic
        cmd_topic = Topic(dp, tname, ControlCmd, qos=qos)
        cmd_writer = DataWriter(dp, cmd_topic)

        # Subscribe to status to monitor mode changes
        status_topic = Topic(dp, "Robot_Status_Topic", StatusData, qos=qos)
        status_reader = cyclonedds.sub.DataReader(dp, status_topic)

        # Wait for status
        current_mode = -1
        for _ in range(20):
            samples = status_reader.take(1) if status_reader else []
            if samples:
                current_mode = samples[0].workmode
                break
            time.sleep(0.1)

        if current_mode < 0:
            print(f"  {tname:40s} -> no status")
            continue

        # Enable if needed
        if current_mode == 30:
            cmd = ControlCmd()
            cmd.axes = [0.0, 0.0, 0.0]
            cmd.action = 5  # START
            cmd_writer.write(cmd)
            time.sleep(0.5)

        # SWITCH
        cmd = ControlCmd()
            cmd.axes = [0.0, 0.0, 0.0]
        cmd.action = 6  # SWITCH
        cmd_writer.write(cmd)
        time.sleep(0.5)

        # SWING!
        cmd = ControlCmd()
            cmd.axes = [0.0, 0.0, 0.0]
        cmd.action = 1  # SWING
        cmd_writer.write(cmd)
        time.sleep(1.5)

        # Check mode
        samples = status_reader.take(1) or []
        new_mode = samples[0].workmode if samples else -1
        success = "MATCH!" if new_mode == 8 else f"no (mode={new_mode})"
        print(f"  {tname:40s} -> {success}")

    except Exception as e:
        print(f"  {tname:40s} -> ERROR: {e}")

print("\nDone")
