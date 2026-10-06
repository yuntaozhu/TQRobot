export PREFIX=/data/data/com.termux/files/usr
export HOME=/data/data/com.termux/files/home
export PATH=$PREFIX/bin:$PREFIX/bin/applets:$PATH
export LD_LIBRARY_PATH=$PREFIX/lib

# Clean up any stale locks
rm -f $PREFIX/var/lib/dpkg/lock* $PREFIX/var/lib/apt/lists/lock* 2>/dev/null

echo "=== [1/5] apt update ==="
apt-get update 2>&1
echo "=== [1/5] DONE ==="

echo "=== [2/5] Install python + build tools ==="
apt-get install -y python python-pip clang cmake make termux-api openssh 2>&1
echo "=== [2/5] DONE ==="

echo "=== [3/5] Check python ==="
which python3 && python3 --version
echo "=== [3/5] DONE ==="

echo "=== [4/5] pip install cyclonedds ==="
pip install cyclonedds 2>&1
echo "=== [4/5] DONE ==="

echo "=== [5/5] pip install requests numpy ==="
pip install requests numpy 2>&1
echo "=== [5/5] DONE ==="

echo "=== ALL DONE ==="
