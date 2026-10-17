#!/usr/bin/env python3
"""Require a remote Robot_Status_Topic publication (not self)."""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
xml = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "config", "dds.xml")
os.environ["CYCLONEDDS_URI"] = f"file://{xml}"
lib = os.path.join(ROOT, "lib", "x86_64")
os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(
    [lib, os.path.join(ROOT, "build"), os.environ.get("LD_LIBRARY_PATH", "")]
)

from cyclonedds.domain import DomainParticipant
from cyclonedds.builtin import BuiltinDataReader, BuiltinTopicDcpsPublication

print("URI", os.environ["CYCLONEDDS_URI"])
dp = DomainParticipant(0)
reader = BuiltinDataReader(dp, BuiltinTopicDcpsPublication)
deadline = time.time() + 12.0
hits = []
while time.time() < deadline:
    for s in reader.take(64):
        if s is None:
            continue
        topic = str(getattr(s, "topic_name", "") or "")
        typ = str(getattr(s, "type_name", "") or "")
        if topic:
            print(f"  pub topic={topic} type={typ}")
        if "Robot_Status" in topic or "Control_Mode" in topic:
            hits.append(topic)
    if hits:
        break
    time.sleep(0.25)
print(f"robot_topic_hits={len(hits)}")
sys.exit(0 if hits else 2)
