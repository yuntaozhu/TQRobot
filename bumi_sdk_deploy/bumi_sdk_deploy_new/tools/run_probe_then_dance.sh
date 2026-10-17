#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

pkill -9 -f deploy_dance_tracking 2>/dev/null || true
sleep 1

export LD_LIBRARY_PATH="$ROOT/lib/x86_64:$ROOT/build${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export CYCLONEDDS_URI="file://${ROOT}/config/dds.xml"

echo "===== probe ====="
/usr/bin/python3 "$ROOT/tools/probe_discovery.py"
PROBE=$?
echo "PROBE_EXIT=$PROBE"

echo "===== dance 25s ====="
rm -f /tmp/cyclonedds_dance.log /tmp/dance_run2.log
script -q -c "timeout 25 ./run_dance_wsl.sh" /tmp/dance_run2.log || true
echo "===== dance tail ====="
tail -30 /tmp/dance_run2.log || true
echo "===== cyclone hits ====="
if [[ -f /tmp/cyclonedds_dance.log ]]; then
  grep -E 'matched|new remote|Robot_Status|Control_Mode|failed to create|selected interfaces|ownip' /tmp/cyclonedds_dance.log | head -50
else
  echo "no cyclone log"
fi
