#!/data/data/com.termux/files/usr/bin/bash
# 重新编译 CycloneDDS 0.11.0 (匹配 cyclonedds Python 11.0.1)
H=/data/data/com.termux/files/home
P=/data/data/com.termux/files/usr/bin
export PATH=$P:$P/applets:$PATH
export HOME=$H

echo "=== 重新编译 CycloneDDS 0.11.0 ==="

# 1. 重新 clone 0.11.0 (浅克隆)
echo "[1] Clone CycloneDDS 0.11.0..."
rm -rf $H/cdd-011
git clone --depth 1 --branch 0.11.0 \
    https://github.com/eclipse-cyclonedds/cyclonedds.git $H/cdd-011 2>&1 | tail -3
if [ ! -d "$H/cdd-011/src" ]; then
    # tag 0.11.0 可能不存在, 试 releases/0.11.x 分支
    echo "  tag 0.11.0 失败, 试 releases/0.11.x 分支..."
    rm -rf $H/cdd-011
    git clone --depth 1 --branch releases/0.11.x \
        https://github.com/eclipse-cyclonedds/cyclonedds.git $H/cdd-011 2>&1 | tail -3
fi

# 2. pthread 补丁 (Android bionic 缺 setinheritsched)
echo "[2] pthread 补丁..."
THREADS=$H/cdd-011/src/ddsrt/src/threads/posix/threads.c
if grep -q "pthread_attr_setinheritsched" "$THREADS" 2>/dev/null; then
    python3 - << 'PYEOF'
path = "/data/data/com.termux/files/home/cdd-011/src/ddsrt/src/threads/posix/threads.c"
src = open(path).read()
import re
target = re.compile(r'if\s*\(\(result\s*=\s*pthread_attr_setinheritsched[^}]*\}', re.DOTALL)
m = target.search(src)
if m:
    replacement = "// ANDROID: pthread_attr_setinheritsched not available\n"
    src = src[:m.start()] + replacement + src[m.end():]
    open(path, "w").write(src)
    print("  patched setinheritsched")
else:
    print("  not found (maybe already ok)")
PYEOF
fi

# 3. 编译
echo "[3] 编译 (约10分钟)..."
rm -rf $H/cdd-011-build $H/ci011
mkdir -p $H/cdd-011-build $H/ci011
cd $H/cdd-011-build

cmake $H/cdd-011 \
    -DCMAKE_INSTALL_PREFIX=$H/ci011 \
    -DCMAKE_SYSTEM_NAME=Linux \
    -DCMAKE_SYSTEM_VERSION=1 \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_FLAGS="-w" \
    -DBUILD_SHARED_LIBS=ON \
    -DBUILD_IDLC=OFF \
    -DBUILD_EXAMPLES=OFF \
    -DBUILD_TESTING=OFF \
    -DENABLE_SSL=OFF \
    -DENABLE_SECURITY=OFF \
    -G Ninja 2>&1 | tail -3

echo "  cmake done, ninja..."
ninja -j2 2>&1 | tail -5
echo "  ninja exit: $?"

# 手动复制 .so (install 可能失败, 直接复制)
mkdir -p $H/ci011/lib
cp $H/cdd-011-build/lib/libddsc.so* $H/ci011/lib/ 2>/dev/null
ls -la $H/ci011/lib/libddsc.so 2>&1

echo "=== 完成 ==="
