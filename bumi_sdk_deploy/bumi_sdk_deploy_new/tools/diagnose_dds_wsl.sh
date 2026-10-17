#!/usr/bin/env bash
# Diagnose WSL <-> robot DDS discovery (run inside WSL).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

rm -f /tmp/cyclonedds_dance.log /tmp/dds_pcap.pcap /tmp/dance_run.log /tmp/tcpdump.out

if ! command -v tcpdump >/dev/null 2>&1; then
  echo "缺少 tcpdump，尝试安装..."
  sudo apt-get update -qq && sudo apt-get install -y -qq tcpdump
fi

echo "=== network ==="
ip -4 addr show eth1 || true
ping -c 2 -W 1 192.168.55.102 || true

echo "=== start tcpdump on eth1 ==="
sudo tcpdump -i eth1 -nn -s 0 'udp and host 192.168.55.102' -w /tmp/dds_pcap.pcap > /tmp/tcpdump.out 2>&1 &
TPID=$!
sleep 1

echo "=== run deploy 22s ==="
script -q -c "timeout 22 ./run_dance_wsl.sh" /tmp/dance_run.log || true
sleep 1
sudo kill "$TPID" 2>/dev/null || sudo pkill tcpdump || true
sleep 1

echo "=== tcpdump meta ==="
cat /tmp/tcpdump.out || true
ls -la /tmp/dds_pcap.pcap || true

echo "=== packet directions (top) ==="
if [[ -s /tmp/dds_pcap.pcap ]]; then
  sudo tcpdump -nn -r /tmp/dds_pcap.pcap 2>/dev/null | head -60
  echo "--- uniq ---"
  sudo tcpdump -nn -r /tmp/dds_pcap.pcap 2>/dev/null \
    | awk '{print $3" -> "$5}' | sort | uniq -c | sort -rn | head -25
else
  echo "pcap empty or missing"
fi

echo "=== cyclone discovery hits ==="
if [[ -f /tmp/cyclonedds_dance.log ]]; then
  grep -cE 'matched|new remote|discovered' /tmp/cyclonedds_dance.log || true
  grep -E 'matched|new remote|discovered|failed|selected interfaces|ownip|add_peer' /tmp/cyclonedds_dance.log | head -40
else
  echo "no cyclone log"
fi

echo "=== deploy tail ==="
tail -20 /tmp/dance_run.log || true
