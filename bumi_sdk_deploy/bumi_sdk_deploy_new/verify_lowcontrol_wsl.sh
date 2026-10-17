#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
source .venv/bin/activate
export LD_LIBRARY_PATH="$ROOT/lib/x86_64:$ROOT/build${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="$ROOT/build${PYTHONPATH:+:$PYTHONPATH}"
echo "=== ldd missing ==="
ldd build/lowcontrol_py.cpython-310-x86_64-linux-gnu.so | grep "not found" || echo "(none)"
echo "=== import ==="
python -c "import lowcontrol_py; print('lowcontrol_py OK')"
