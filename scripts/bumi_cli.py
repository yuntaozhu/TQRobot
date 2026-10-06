#!/usr/bin/env python3
"""
Bumi Robot CLI - interactive command-line interface.

Usage:
    python scripts/bumi_cli.py

    # Or with custom DDS config:
    CYCLONEDDS_URI=file://my_config.xml python scripts/bumi_cli.py
"""

import sys
import os
import time
import threading
import readline  # enables line editing + history

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bumi_control import BumiController, Action, MODE_NAMES


COLORS = {
    "reset": "\033[0m",
    "green": "\033[92m",
    "yellow": "\033[93m",
    "red": "\033[91m",
    "cyan": "\033[96m",
    "bold": "\033[1m",
}

def c(color, text):
    return f"{COLORS.get(color, '')}{text}{COLORS['reset']}"


def spin_indicator(bot, stop_event):
    """Show a spinning status line."""
    frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
    i = 0
    while not stop_event.is_set():
        s = bot.status
        if s:
            mode = MODE_NAMES.get(s.workmode, f"?{s.workmode}")
            bat = s.bmsdata.battery_soc
            line = f"  {frames[i % len(frames)]} Mode: {mode} | Battery: {bat}%  "
            sys.stdout.write(f"\r{c('cyan', line)}")
            sys.stdout.flush()
        i += 1
        time.sleep(0.1)
    sys.stdout.write("\r" + " " * 60 + "\r")
    sys.stdout.flush()


def main():
    print(c("bold", "\n╔══════════════════════════════════╗"))
    print(c("bold", "║     Bumi Robot Controller       ║"))
    print(c("bold", "╚══════════════════════════════════╝"))
    print()

    # Init
    print(c("yellow", "Connecting to Bumi..."))
    bot = BumiController()

    if not bot.init():
        print(c("red", "Failed to initialize DDS connection."))
        print()
        print("Troubleshooting:")
        print("  1. Is the network cable plugged into Bumi's RJ45 port?")
        print("  2. Did you set your PC IP to 192.168.55.101?")
        print("  3. Is Bumi powered on?")
        print("  4. Run: pip install cyclonedds")
        return 1

    # Wait for first status
    print(c("yellow", "Waiting for robot status..."))
    for _ in range(50):  # ~5 seconds
        if bot.status is not None:
            break
        time.sleep(0.1)
    else:
        print(c("red", "No status received. Check connections."))
        bot.shutdown()
        return 1

    print(c("green", "Connected! Robot is online.\n"))

    # Start status spinner
    stop_spin = threading.Event()
    spinner = threading.Thread(target=spin_indicator, args=(bot, stop_spin), daemon=True)
    spinner.start()

    # Print help
    print_help()

    try:
        while True:
            line = input(c("bold", "\nbumi> ")).strip()
            if not line:
                continue

            parts = line.split()
            cmd = parts[0].lower()
            args = parts[1:]

            stop_spin.set()
            spinner.join(timeout=0.3)

            try:
                if cmd in ("q", "quit", "exit"):
                    print("Bye!")
                    break

                elif cmd in ("h", "help", "?"):
                    print_help()

                elif cmd == "enable":
                    bot.enable()

                elif cmd == "disable":
                    bot.disable()

                elif cmd == "switch":
                    bot.switch()

                elif cmd == "walk":
                    speed = float(args[0]) if args else 0.3
                    turn = float(args[1]) if len(args) > 1 else 0.0
                    bot.walk(speed, turn)
                    print(f"Walking: speed={speed}, turn={turn}")

                elif cmd == "stop":
                    bot.stop()
                    print("Stopped.")

                elif cmd in ("stand", "standup"):
                    bot.stand_up()
                    print("Standing up...")

                elif cmd in ("sit", "sitdown"):
                    bot.sit_down()
                    print("Sitting down...")

                elif cmd == "cheer":
                    bot.cheer()
                    print("Cheering!")

                elif cmd == "shake":
                    bot.shake()
                    print("Shaking hands!")

                elif cmd == "wave":
                    bot.wave()
                    print("Waving!")

                elif cmd == "dance":
                    v = int(args[0]) if args else 0
                    bot.dance(v)
                    print(f"Dancing! (variant {v})")

                elif cmd == "tear":
                    bot.tear()
                    print("Wiping tears...")

                elif cmd == "mode":
                    s = bot.status
                    if s:
                        print(f"Mode: {s.workmode} ({MODE_NAMES.get(s.workmode, '?')})")

                elif cmd == "status":
                    bot.print_status()

                elif cmd == "battery":
                    b = bot.get_battery()
                    if b:
                        print(f"Battery: {b['soc']}% SOC, {b['temp']}°C")
                    else:
                        print("No data")

                elif cmd == "imu":
                    imu = bot.get_imu()
                    if imu:
                        print(f"Orientation: w={imu['ori'][0]:.3f} x={imu['ori'][1]:.3f} y={imu['ori'][2]:.3f} z={imu['ori'][3]:.3f}")
                        print(f"Angular vel: {[f'{v:.3f}' for v in imu['angular_vel']]}")
                        print(f"Linear acc:  {[f'{v:.3f}' for v in imu['linear_acc']]}")
                    else:
                        print("No data")

                elif cmd == "motors":
                    joints = bot.get_joint_state()
                    if joints:
                        for j in joints:
                            print(f"  [{j['id']:2d}] {j['name']:20s} pos={j['pos']:7.2f} vel={j['vel']:7.2f} tau={j['tau']:7.2f}")
                    else:
                        print("No joint data")

                elif cmd == "teach":
                    sub = args[0] if args else "help"
                    if sub == "start":
                        bot.start_teach()
                        print("Recording teach...")
                    elif sub == "save":
                        idx = int(args[1]) if len(args) > 1 else 1
                        bot.save_teach(idx)
                        print(f"Saved teach to slot {idx}")
                    elif sub == "play":
                        idx = int(args[1]) if len(args) > 1 else 1
                        bot.play_teach(idx)
                        print(f"Playing teach {idx}")

                elif cmd == "raw":
                    if len(args) < 1:
                        print("Usage: raw <action> [ver] [hor] [index]")
                    else:
                        act = int(args[0])
                        ver = float(args[1]) if len(args) > 1 else 0
                        hor = float(args[2]) if len(args) > 2 else 0
                        idx = int(args[3]) if len(args) > 3 else 0
                        bot.send_cmd(ver, hor, act, idx)
                        print(f"Sent: action={act} ver={ver} hor={hor} idx={idx}")

                else:
                    print(f"Unknown command: {cmd}. Type 'h' for help.")

            except ValueError as e:
                print(c("red", f"Invalid argument: {e}"))
            except Exception as e:
                print(c("red", f"Error: {e}"))

            # Restart spinner
            stop_spin = threading.Event()
            spinner = threading.Thread(target=spin_indicator, args=(bot, stop_spin), daemon=True)
            spinner.start()

    except KeyboardInterrupt:
        print("\n")

    finally:
        stop_spin.set()
        bot.shutdown()
        print("Disconnected.")

    return 0


def print_help():
    print(c("cyan", """
Commands:
  enable / disable   ─ Power motors on/off
  switch             ─ Enter prepare mode
  stand / sit        ─ Stand up / sit down
  walk <speed> <turn>─ Walk (e.g. walk 0.3 0)
  stop               ─ Stop moving
  cheer / shake / wave─ Pre-set motions
  dance [0|1|2]      ─ Dance!
  tear               ─ Wipe tears
  mode / status      ─ Show robot state
  battery / imu      ─ Show sensors
  motors             ─ Show all 21 joint positions
  teach start/save/play─ Teach mode
  raw <act> [v] [h]  ─ Send raw command
  quit / Ctrl+C      ─ Exit
"""))


if __name__ == "__main__":
    sys.exit(main())
