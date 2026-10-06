#!/data/data/com.termux/files/usr/bin/bash
# 编译 CycloneDDS 0.11.0 (从 PC 推送的源码)
H=/data/data/com.termux/files/home
P=/data/data/com.termux/files/usr/bin
export PATH=$P:$P/applets:$PATH
export HOME=$H

echo "=== 编译 CycloneDDS 0.11.0 ==="

# 1. 解压源码
echo "[1] 解压源码..."
cd $H
rm -rf cdd-011
tar xzf /data/local/tmp/cdd011.tar.gz 2>&1
# tar 解压后是 cdd011 目录, 重命名
if [ -d "$H/cdd011" ]; then mv $H/cdd011 $H/cdd-011; fi
if [ ! -d "$H/cdd-011/src" ]; then
    # 可能解压到别的结构
    find $H -maxdepth 2 -name "CMakeLists.txt" -path "*cdd*" 2>/dev/null | head -3
    ls $H/ | grep cdd
    exit 1
fi
echo "  源码 OK: $H/cdd-011"

# 2. pthread 补丁
echo "[2] pthread 补丁..."
THREADS=$H/cdd-011/src/ddsrt/src/threads/posix/threads.c
if [ -f "$THREADS" ] && grep -q "pthread_attr_setinheritsched" "$THREADS" 2>/dev/null; then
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
    print("  setinheritsched not found")
PYEOF
else
    echo "  threads.c 无 setinheritsched, 跳过"
fi

# 3. 编译
echo "[3] cmake..."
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
    -G Ninja 2>&1 | tail -5

echo "  cmake exit: $?"
if [ ! -f build.ninja ]; then
    echo "  CMAKE FAILED, 完整输出:"
    cmake $H/cdd-011 -DCMAKE_INSTALL_PREFIX=$H/ci011 -DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_VERSION=1 -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="-w" -DBUILD_SHARED_LIBS=ON -DBUILD_IDLC=OFF -DBUILD_EXAMPLES=OFF -DBUILD_TESTING=OFF -DENABLE_SSL=OFF -DENABLE_SECURITY=OFF -G Ninja 2>&1 | grep -iE "error|fail" | head -20
    exit 1
fi

echo "[4] ninja 编译 (约10分钟)..."
ninja -j2 2>&1 | tail -8
echo "  ninja exit: $?"

# 4. 复制 .so
echo "[5] 复制 libddsc.so..."
mkdir -p $H/ci011/lib
cp $H/cdd-011-build/lib/libddsc.so* $H/ci011/lib/ 2>/dev/null
ls -la $H/ci011/lib/libddsc.so 2>&1

echo "=== 完成 ==="
