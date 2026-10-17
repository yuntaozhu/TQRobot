#!/usr/bin/env bash
# Run policy dance tracking under WSL (x86_64).
# Stop Windows BumiServer first. Keep hang/support on the robot.

set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -f .venv/bin/activate ]]; then
  echo "缺少 .venv，请先: python3 -m venv .venv && source .venv/bin/activate && pip install numpy onnxruntime"
  exit 1
fi
# shellcheck disable=SC1091
source .venv/bin/activate

export LD_LIBRARY_PATH="$ROOT/lib/x86_64:$ROOT/build${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="$ROOT/build${PYTHONPATH:+:$PYTHONPATH}"
# Must be file:// URI for CycloneDDS
export CYCLONEDDS_URI="file://${ROOT}/config/dds.xml"

echo "=== preflight ==="
echo "CYCLONEDDS_URI=$CYCLONEDDS_URI"
ip -4 addr show eth1 2>/dev/null || ip -4 addr
ping -c 1 -W 2 192.168.55.102 >/dev/null && echo "ping 192.168.55.102 OK" || {
  echo "ping 192.168.55.102 FAIL — 无法继续"
  exit 1
}
rm -f /tmp/cyclonedds_dance.log

# 清理上次卡住/Ctrl+Z 挂起占用 DDS 端口 7410+ 的部署进程
STALE="$(pgrep -af 'deploy_dance_tracking\.py' || true)"
if [[ -n "${STALE}" ]]; then
  echo "发现残留部署进程，正在结束："
  echo "${STALE}"
  pkill -9 -f 'deploy_dance_tracking\.py' || true
  sleep 1
fi
if ss -ulnp 2>/dev/null | grep -qE ':741[0-9]\b'; then
  echo "警告：DDS 端口仍被占用："
  ss -ulnp | grep -E ':741[0-9]\b' || true
  echo "强制清理后重试..."
  pkill -9 -f 'deploy_dance_tracking\.py' || true
  sleep 1
fi

# DDS 预检：必须看到运控板 Robot_Status / Control_Mode Publication
# 跳过: BUMI_SKIP_DDS_PROBE=1 ./run_dance_wsl.sh
if [[ "${BUMI_SKIP_DDS_PROBE:-0}" != "1" ]]; then
  PROBE_PY=""
  if python -c "import cyclonedds" 2>/dev/null; then
    PROBE_PY="python"
  elif /usr/bin/python3 -c "import cyclonedds" 2>/dev/null; then
    PROBE_PY="/usr/bin/python3"
  fi
  if [[ -n "${PROBE_PY}" ]]; then
    if ! "${PROBE_PY}" "${ROOT}/tools/probe_status.py" "${ROOT}/config/dds.xml"; then
      echo "DDS预检失败: 运控板未发布 Robot_Status/Control_Mode"
      echo "  这就是卡在 SDK_VERSION / cur path（wait_for_reader）的原因"
      echo "  请: 1) 关掉 Windows BumiServer  2) 机器人整机断电再上电  3) 再跑本脚本"
      echo "  诊断: /usr/bin/python3 tools/probe_status.py"
      echo "  跳过预检: BUMI_SKIP_DDS_PROBE=1 ./run_dance_wsl.sh"
      exit 2
    fi
  else
    echo "警告: 无 cyclonedds Python 包，跳过 DDS 预检"
  fi
fi

python -c "import lowcontrol_py; print('lowcontrol_py OK')"
echo "=== start deploy (hang/support required) ==="
echo "吊挂确认后按 v 开始；按 c 退出。不要 Ctrl+Z（会占死 DDS 端口）。退出用 Ctrl+C。"
exec python -u examples_py/deploy_dance_tracking.py "$@"