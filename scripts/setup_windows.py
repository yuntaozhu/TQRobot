#!/usr/bin/env python3
"""
Bumi Setup Helper for Windows (No WSL Required)

This script:
  1. Installs CycloneDDS Python bindings
  2. Shows you how to configure the network
  3. Tests connection to the robot

Run:  python scripts/setup_windows.py
"""

import subprocess
import sys
import os


def run(cmd, **kwargs):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, **kwargs)


def check_python():
    print("=" * 60)
    print("1. Checking Python...")
    print(f"   Python {sys.version}")
    print(f"   Path: {sys.executable}")
    if sys.version_info < (3, 8):
        print("   [FAIL] Python 3.8+ required")
        return False
    print("   [OK]")
    return True


def install_cyclonedds():
    print("\n" + "=" * 60)
    print("2. Installing CycloneDDS Python package...")

    # Check if already installed
    result = run(f'"{sys.executable}" -m pip show cyclonedds')
    if result.returncode == 0:
        for line in result.stdout.split('\n'):
            if line.startswith('Version:'):
                print(f"   Already installed: {line.strip()}")
                return True

    print("   Installing...")
    result = run(f'"{sys.executable}" -m pip install cyclonedds')
    if result.returncode != 0:
        print(f"   [FAIL] pip install failed:\n{result.stderr}")
        print("\n   Try manually: pip install cyclonedds")
        print("   If that doesn't work, you need Microsoft Visual C++ Redistributable:")
        print("   https://aka.ms/vs/17/release/vc_redist.x64.exe")
        return False

    print("   [OK] cyclonedds installed")
    return True


def check_network():
    print("\n" + "=" * 60)
    print("3. Network Configuration")
    print()
    print("   You need to set your PC's Ethernet IP to 192.168.55.101")
    print()
    print("   Steps:")
    print("   a) Open: Settings > Network & Internet > Ethernet")
    print("   b) Click on your Ethernet adapter")
    print("   c) Under 'IP assignment', click Edit")
    print("   d) Select Manual, toggle IPv4 ON")
    print("   e) Enter:")
    print("        IP address:  192.168.55.101")
    print("        Subnet mask: 255.255.255.0")
    print("        Gateway:     (leave empty)")
    print("   f) Save")
    print()
    input("   Press Enter when you've configured the network (or skip)...")

    # Check if IP is set
    result = run("ipconfig")
    if "192.168.55" in result.stdout:
        print("   [OK] 192.168.55.x network detected!")
    else:
        print("   [WARN] 192.168.55.x network not detected.")
        print("   Make sure the network cable is plugged into Bumi's back.")


def ping_robot():
    print("\n" + "=" * 60)
    print("4. Testing connection to robot (192.168.55.102)...")
    result = run("ping -n 3 192.168.55.102")
    if result.returncode == 0:
        print("   [OK] Robot is reachable!")
        return True
    else:
        print("   [FAIL] Cannot ping robot.")
        print()
        print("   Checklist:")
        print("   - Is Bumi powered on? (battery inserted, switch on)")
        print("   - Is the network cable plugged into Bumi's back RJ45 port?")
        print("   - Is your PC IP set to 192.168.55.101?")
        return False


def test_dds():
    print("\n" + "=" * 60)
    print("5. Testing DDS communication...")

    pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    config = os.path.join(pkg_dir, "bumi_control", "dds.xml")

    # Quick Python test
    test_code = f'''
import os, sys
os.environ["CYCLONEDDS_URI"] = "file://{config}"
sys.path.insert(0, r"{os.path.dirname(pkg_dir)}")
try:
    from bumi_control import BumiController
    bot = BumiController()
    if bot.init():
        import time
        for _ in range(30):
            if bot.status is not None:
                s = bot.status
                print(f"CONNECTED! Mode={{s.workmode}}, Battery={{s.bmsdata.battery_soc}}%")
                bot.shutdown()
                break
            time.sleep(0.1)
        else:
            print("TIMEOUT: No status received")
            bot.shutdown()
    else:
        print("INIT_FAILED")
except Exception as e:
    print(f"ERROR: {{e}}")
'''

    result = run(f'"{sys.executable}" -c "{test_code}"')
    output = result.stdout + result.stderr

    if "CONNECTED" in output:
        print("   [OK] DDS communication works!")
        print(f"   {output.strip()}")
        return True
    elif "INIT_FAILED" in output:
        print("   [FAIL] DDS init failed (type discovery may not match)")
        print("   This may work once the robot is actually connected.")
        return False
    elif "TIMEOUT" in output:
        print("   [WARN] DDS init OK but no status received.")
        print("   Robot might need to be in enabled mode first.")
        return False
    else:
        print(f"   [FAIL] Error:\n{output}")
        return False


def main():
    print("╔══════════════════════════════════════╗")
    print("║   Bumi Robot - Setup Assistant      ║")
    print("╚══════════════════════════════════════╝")
    print()
    print("This will set up your PC to control Bumi via CycloneDDS.")
    print()

    ok = check_python()
    if not ok:
        return 1

    ok = install_cyclonedds()
    if not ok:
        return 1

    check_network()
    ping_robot()

    if ping_robot():
        test_dds()

    print("\n" + "=" * 60)
    print("Setup complete!")
    print()
    print("To start the controller:")
    print(f"  {sys.executable} scripts/bumi_cli.py")
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
