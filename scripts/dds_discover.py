#!/usr/bin/env python3
"""Discover what topics exist on the robot's DDS domain"""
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

import cyclonedds
from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.sub import DataReader
from cyclonedds.pub import DataWriter
from cyclonedds.builtin import DcpsParticipant
from cyclonedds.core import Qos, Policy

dp = DomainParticipant()
print("DomainParticipant created, waiting for discovery...")
time.sleep(3.0)

# Try to discover builtin topics
print("Creating builtin subscriber...")
try:
    builtin_topic = Topic(dp, "DCPSPublication", DcpsParticipant)
    builtin_reader = DataReader(dp, builtin_topic)
    time.sleep(1.0)
    samples = builtin_reader.take(10)
    print(f"Builtin samples: {len(samples)}")
    for s in samples:
        print(f"  {s}")
except Exception as e:
    print(f"Builtin error: {e}")

print("\nDone")
