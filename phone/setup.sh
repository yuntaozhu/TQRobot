#!/data/data/com.termux/files/usr/bin/bash
# ═══════════════════════════════════════════════════════════════
# Bumi Phone Setup — Termux 原生环境一键安装
#
# 手机直接控制 Bumi, 不需要 PC
# 架构: Phone(Termux+CycloneDDS) ──USB-C Hub──► Ethernet ──► Bumi
#
# 安装: ./setup.sh
# 启动: cd ~/bumi_app && python scripts/phone_server.py
# ═══════════════════════════════════════════════════════════════

set -e

echo "========================================="
echo "  Bumi Phone Setup v1.0"
echo "========================================="
echo ""

# ── Step 1: Termux base packages ────────────────────────────
echo "[1/6] Installing system packages..."
pkg update -y
pkg install -y \
    python python-pip python-numpy \
    cmake ninja build-essential binutils \
    git curl wget \
    busybox termux-api

# ── Step 2: Build CycloneDDS from source ─────────────────────
echo ""
echo "[2/6] Building CycloneDDS C library (this takes ~5-10 min)..."

CYCLONE_SRC="$HOME/cyclonedds-src"
CYCLONE_BUILD="$HOME/cyclonedds-build"
CYCLONE_INSTALL="$HOME/cyclonedds-install"

# Clone if not exists
if [ ! -d "$CYCLONE_SRC" ]; then
    git clone --depth 1 --branch releases/0.10.x \
        https://github.com/eclipse-cyclonedds/cyclonedds.git "$CYCLONE_SRC"
fi

mkdir -p "$CYCLONE_BUILD" "$CYCLONE_INSTALL"
cd "$CYCLONE_BUILD"

cmake "$CYCLONE_SRC" \
    -DCMAKE_INSTALL_PREFIX="$CYCLONE_INSTALL" \
    -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=ON \
    -DBUILD_EXAMPLES=OFF \
    -DBUILD_TESTING=OFF \
    -DENABLE_SSL=OFF \
    -DENABLE_SECURITY=OFF \
    -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -G Ninja

ninja -j4
ninja install

echo "  CycloneDDS built: $(ls $CYCLONE_INSTALL/lib/libddsc* 2>/dev/null)"

# ── Step 3: Install cyclonedds Python binding ────────────────
echo ""
echo "[3/6] Installing Python cyclonedds..."

export CMAKE_PREFIX_PATH="$CYCLONE_INSTALL"
export LD_LIBRARY_PATH="$CYCLONE_INSTALL/lib:$LD_LIBRARY_PATH"

pip install cyclonedds

python -c "import cyclonedds; print('  cyclonedds OK:', cyclonedds)" 2>&1 || {
    echo "  [WARN] cyclonedds import failed, trying alternate install..."
    pip install --no-build-isolation cyclonedds
}

# ── Step 4: Deploy Bumi app files ────────────────────────────
echo ""
echo "[4/6] Deploying Bumi app..."

APP_DIR="$HOME/bumi_app"
mkdir -p "$APP_DIR"

# Copy all needed Python files from the sdcard or use inline creation
cd "$APP_DIR"

# We'll create the app files below
echo "  App dir: $APP_DIR"

# ── Step 5: Install Python dependencies ──────────────────────
echo ""
echo "[5/6] Installing Python dependencies..."
pip install flask sounddevice numpy requests

# ── Step 6: Create startup script ────────────────────────────
echo ""
echo "[6/6] Creating startup script..."

cat > "$HOME/.shortcuts/bumi" << 'SHORTCUT'
#!/data/data/com.termux/files/usr/bin/bash
cd ~/bumi_app
export LD_LIBRARY_PATH="$HOME/cyclonedds-install/lib:$LD_LIBRARY_PATH"
python scripts/phone_server.py
SHORTCUT
chmod +x "$HOME/.shortcuts/bumi"

echo ""
echo "========================================="
echo "  Setup Complete!"
echo "========================================="
echo ""
echo "  Next steps:"
echo "    1. 部署 app 文件到 ~/bumi_app/"
echo "    2. 配置 USB 网卡: ./eth_setup.sh"
echo "    3. 启动服务: ./bumi_app/start.sh"
echo "    4. 手机浏览器打开 http://localhost:9550"
echo ""
echo "  Termux Widget 快捷方式已创建"
echo "========================================="
