#!/data/data/com.termux/files/usr/bin/bash
export PREFIX=/data/data/com.termux/files/usr
export HOME=/data/data/com.termux/files/home
export PATH=$PREFIX/bin:$PREFIX/bin/applets:$PATH
export LD_LIBRARY_PATH=$PREFIX/lib

echo "=== Fixing keys ==="
apt-get update --allow-insecure-repositories -y
apt-get install -y --allow-unauthenticated gnupg termux-keyring
apt-get update -y

echo "=== Installing base packages ==="
apt-get install -y python python-pip clang cmake make termux-api openssh

echo "=== Installing Python packages ==="
pip install cyclonedds requests numpy

echo "=== SETUP COMPLETE ==="
