#!/data/data/com.termux/files/usr/bin/bash
# ═══════════════════════════════════════════════════════════════
# Bumi Phone — USB Ethernet Setup
#
# 给 USB-C Hub 的以太网卡配置静态 IP
# Bumi 网段: 192.168.55.0/24, 手机 IP: 192.168.55.101
#
# 用法: ./eth_setup.sh
# ═══════════════════════════════════════════════════════════════

set -e

TARGET_IP="192.168.55.101"
ROBOT_IP="192.168.55.102"
PREFIX="24"

echo "=== Bumi Ethernet Setup ==="
echo ""

# ── Method 1: Termux ip command ──────────────────────────────
echo "[1] Trying 'ip' command..."
if command -v ip &>/dev/null; then
    # Find the USB Ethernet interface
    ETH=$(ip link show 2>/dev/null | grep -v "lo\|wlan\|dummy\|rmnet\|wifi" | head -1 | awk -F': ' '{print $2}' | cut -d@ -f1)
    if [ -n "$ETH" ]; then
        echo "  Found: $ETH"
        ip addr flush dev "$ETH" 2>/dev/null
        ip addr add "${TARGET_IP}/${PREFIX}" dev "$ETH" 2>/dev/null && {
            ip link set "$ETH" up 2>/dev/null
            echo "  [OK] $ETH = $TARGET_IP/$PREFIX"
            ping -c 1 -W 2 "$ROBOT_IP" 2>/dev/null && echo "  [OK] Robot reachable!" || echo "  [WARN] Can't ping robot"
            exit 0
        } || echo "  [FAIL] 'ip addr add' failed (no root)"
    else
        echo "  No Ethernet interface found"
    fi
fi

# ── Method 2: Termux tsu (root) ──────────────────────────────
echo ""
echo "[2] Trying tsu (root)..."
if command -v tsu &>/dev/null; then
    ETH=$(tsu ip link show 2>/dev/null | grep -v "lo\|wlan\|dummy\|rmnet\|wifi" | head -1 | awk -F': ' '{print $2}' | cut -d@ -f1)
    if [ -n "$ETH" ]; then
        tsu ip addr flush dev "$ETH" 2>/dev/null
        tsu ip addr add "${TARGET_IP}/${PREFIX}" dev "$ETH"
        tsu ip link set "$ETH" up
        ping -c 1 -W 2 "$ROBOT_IP" 2>/dev/null && echo "  [OK] Robot reachable!" || echo "  [WARN] Can't ping robot"
        exit 0
    fi
fi

# ── Method 3: BusyBox + ifconfig ─────────────────────────────
echo ""
echo "[3] Trying busybox ifconfig..."
if command -v busybox &>/dev/null; then
    ETH=$(busybox ip link show 2>/dev/null | grep -v "lo\|wlan\|dummy\|rmnet\|wifi" | head -1 | awk -F': ' '{print $2}' | cut -d@ -f1)
    if [ -n "$ETH" ]; then
        busybox ifconfig "$ETH" "$TARGET_IP" netmask 255.255.255.0 up 2>/dev/null && {
            echo "  [OK] $ETH = $TARGET_IP via busybox"
            ping -c 1 -W 2 "$ROBOT_IP" 2>/dev/null && echo "  [OK] Robot reachable!" || echo "  [WARN] Can't ping robot"
            exit 0
        } || echo "  [FAIL]"
    fi
fi

# ── Help ─────────────────────────────────────────────────────
echo ""
echo "========================================="
echo "  CANNOT configure Ethernet"
echo "========================================="
echo ""
echo "  Manual fix:"
echo "    1. Settings > Connections > Ethernet"
echo "    2. Set static IP: $TARGET_IP/24"
echo "    3. Or use ADB: adb shell settings put global ethernet_static_ip $TARGET_IP"
echo ""
echo "  After fixing, run this script again."
