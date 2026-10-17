#!/bin/bash
set -eu
pip3 -q install cyclonedds 2>/tmp/pip-cyclo.log || true
python3 <<'PY'
import os, time
os.environ["CYCLONEDDS_URI"] = "file:///mnt/d/bumi/bumi/third_party/noetix_sdk_bumi/config/dds.xml"
from cyclonedds.domain import DomainParticipant
from cyclonedds.builtin import BuiltinDataReader, BuiltinTopicDcpsSubscription
print("creating participant...")
dp = DomainParticipant()
print("ok, reading subscriptions...")
r = BuiltinDataReader(dp, BuiltinTopicDcpsSubscription)
seen = {}
for i in range(20):
    for s in r.take(100):
        try:
            name = s.topic_name
            typ = s.type_name
        except Exception:
            name = getattr(s, "topic_name", "?")
            typ = getattr(s, "type_name", "?")
        seen[name] = typ
    time.sleep(0.2)
print(f"found {len(seen)}")
for n, t in sorted(seen.items())[:40]:
    print(f"  {n} [{t}]")
PY
