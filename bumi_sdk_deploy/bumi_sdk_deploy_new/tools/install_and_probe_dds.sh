#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c "import cyclonedds" 2>/dev/null; then
  echo "installing cyclonedds into .venv ..."
  pip install -q "cyclonedds>=0.10.2"
fi
python -c "import cyclonedds; print('cyclonedds', getattr(cyclonedds,'__version__','?'))"

export CYCLONEDDS_HOME="${CYCLONEDDS_HOME:-}"
export LD_LIBRARY_PATH="$ROOT/lib/x86_64:$ROOT/build${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export CYCLONEDDS_URI="file://${ROOT}/config/dds.xml"

python - <<'PY'
import os, time, sys
os.environ.setdefault("CYCLONEDDS_URI", "")
from cyclonedds.domain import DomainParticipant
from cyclonedds.builtin import BuiltinDataReader, BuiltinTopicDcpsParticipant

uri = os.environ.get("CYCLONEDDS_URI", "")
print("CYCLONEDDS_URI=", uri)
dp = DomainParticipant(0)
reader = BuiltinDataReader(dp, BuiltinTopicDcpsParticipant)
deadline = time.time() + 8.0
seen = set()
while time.time() < deadline:
    for sample in reader.take(10):
        if not sample:
            continue
        key = str(sample.key)
        if key in seen:
            continue
        seen.add(key)
        print("FOUND participant", key)
    time.sleep(0.2)
print(f"remote_participants={len(seen)}")
if not seen:
    print("FAIL: 8s 内未发现运控板 DomainParticipant")
    sys.exit(2)
print("OK: DDS discovery works")
PY
