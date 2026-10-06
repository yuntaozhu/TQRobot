export PREFIX=/data/data/com.termux/files/usr
export HOME=/data/data/com.termux/files/home
export PATH=$PREFIX/bin:$PREFIX/bin/applets:$PATH
export LD_LIBRARY_PATH=$PREFIX/lib

echo "=== Step 1: Fix GPG keys ==="
apt-get update --allow-insecure-repositories 2>&1 || true
apt-get install -y --allow-unauthenticated gnupg termux-keyring 2>&1
apt-get update 2>&1
echo "=== STEP1_DONE ==="
