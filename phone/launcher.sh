#!/data/data/com.termux/files/usr/bin/bash
# Bumi WiFi 桥接器方案 — 一键启动
H=/data/data/com.termux/files/home
export HOME=$H
export PATH=$H/../usr/bin:$H/../usr/bin/applets:$PATH
export LD_LIBRARY_PATH="$H/ci/lib:$LD_LIBRARY_PATH"

L=$H/bumi_app/logs/launcher.log
mkdir -p $H/bumi_app/logs
echo "===== $(date) 启动 =====" >> $L

# 1. 探测 WiFi IP 并记录 (phone.py 会自动探测, 这里仅日志)
WIFI_IP=$(ip -o addr show 2>/dev/null | grep -E 'wlan0|eth0' | grep -oE 'inet [0-9.]+' | awk '{print $2}' | head -1)
echo "WiFi IP: $WIFI_IP" >> $L

# 2. 测试到 Bumi 的可达性
echo "测试 Bumi 连通性 (192.168.55.102)..." >> $L
if ping -c 2 -W 2 192.168.55.102 > /dev/null 2>&1; then
    echo "Bumi 可达 ✅" >> $L
else
    echo "Bumi 不可达 ⚠️ (检查桥接器)" >> $L
fi

# 3. 杀掉旧实例
pkill -f phone.py 2>/dev/null
sleep 1

# 4. 启动服务
cd $H/bumi_app
echo "启动 phone.py..." >> $L
exec python3 phone.py "$@"
