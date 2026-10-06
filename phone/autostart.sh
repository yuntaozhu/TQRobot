#!/data/data/com.termux/files/usr/bin/bash
# Bumi — 自启动 + PWA 桌面图标
export HOME=/data/data/com.termux/files/home
export PATH=$HOME/../usr/bin:$HOME/../usr/bin/applets:$PATH
export LD_LIBRARY_PATH="$HOME/ci/lib:$LD_LIBRARY_PATH"

cd $HOME/bumi_app
pkill -f phone.py 2>/dev/null
sleep 2

nohup python3 phone.py > /dev/null 2>&1 &

echo ""
echo "  \033[1;36m=======================================\033[0m"
echo "  \033[1;32m  Bumi App 已启动 \033[0m"
echo "  \033[1;36m=======================================\033[0m"
echo ""
echo "  \033[1;33m  请在手机浏览器执行以下步骤：\033[0m"
echo ""
echo "    1. 打开 \033[1;37mhttp://localhost:9550\033[0m"
echo "    2. 浏览器菜单 → \033[1;32m添加到主屏幕\033[0m"
echo "    3. 桌面出现 Bumi 图标 ← 就是 App"
echo ""
echo "  \033[1;36m=======================================\033[0m"
