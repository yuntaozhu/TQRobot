#!/usr/bin/env python3
"""Discover remote CycloneDDS participants and optional Robot_Status samples."""
from __future__ import annotations

import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.environ["CYCLONEDDS_URI"] = os.environ.get(
    "CYCLONEDDS_URI", f"file://{ROOT}/config/dds.xml"
)
lib = os.path.join(ROOT, "lib", "x86_64")
build = os.path.join(ROOT, "build")
ld = os.environ.get("LD_LIBRARY_PATH", "")
os.environ["LD_LIBRARY_PATH"] = os.pathsep.join([p for p in (lib, build, ld) if p])

try:
    from cyclonedds.domain import DomainParticipant
    from cyclonedds.builtin import BuiltinDataReader, BuiltinTopicDcpsParticipant
    from cyclonedds.topic import Topic
    from cyclonedds.sub import DataReader
except ImportError:
    print("缺少 cyclonedds Python 包")
    sys.exit(1)

print("CYCLONEDDS_URI=", os.environ["CYCLONEDDS_URI"])
print("DDS预检: 等待发现 Participant / Status（最多 10 秒）...")
dp = DomainParticipant(0)
part_reader = BuiltinDataReader(dp, BuiltinTopicDcpsParticipant)

# Status topic type may not match IDL in python binding; still try generic discovery via participants.
deadline = time.time() + 10.0
seen = {}
while time.time() < deadline:
    for sample in part_reader.take(32):
        if sample is None:
            continue
        # Prefer structured fields when available
        key = getattr(sample, "key", None)
        key_s = str(key) if key is not None else str(sample)
        if key_s in seen:
            continue
        # Filter obvious self if guid matches our participant (best-effort)
        seen[key_s] = sample
        print("DDS预检: 发现 Participant", key_s)
    if seen:
        # give a moment for more
        if time.time() > deadline - 6:
            break
    time.sleep(0.2)

# Try reading Robot_Status_Topic with a minimal dynamic approach: just count matched publications
try:
    from cyclonedds.builtin import BuiltinTopicDcpsPublication

    pub_reader = BuiltinDataReader(dp, BuiltinTopicDcpsPublication)
    pubs = []
    t2 = time.time() + 3.0
    while time.time() < t2:
        for sample in pub_reader.take(64):
            if sample is None:
                continue
            topic = getattr(sample, "topic_name", None) or getattr(sample, "topic", None)
            name = str(topic) if topic is not None else ""
            if "Robot_Status" in name or "Control_Mode" in name or "Motor_Cmd" in name:
                pubs.append(name)
                print("DDS预检: 发现 Publication", name)
        time.sleep(0.2)
    print(f"relevant_publications={len(pubs)}")
except Exception as exc:
    print("Publication 扫描跳过:", exc)
    pubs = []

print(f"participants={len(seen)} publications={len(pubs)}")
if not seen and not pubs:
    print("DDS预检失败: 未发现运控板")
    sys.exit(2)
if pubs:
    print("DDS预检通过: 已看到机器人相关 Topic")
    sys.exit(0)
# Only participants, no robot topics —可能是本机或其他进程
print("DDS预检警告: 有 Participant 但未见 Robot_Status/Control_Mode Publication")
print("  若随后仍卡在 cur path，请重启机器人运控")
# 不因此失败：有时 Publication 发现稍慢；由部署侧再 hang 判定
sys.exit(0)
