#!/usr/bin/env python3
"""
Bumi Control UI — 实时状态面板 + 键盘手动控制

操作键:
  [1] START     — 使能/失能 toggle
  [2] SWITCH    — 进入准备模式
  [S] STAND     — 起身 (FALLTOSTAND) ⚠️需确认
  [W] WAVE      — 挥手 (SWING, ver=0.3)
  [D] DEFAULT   — 安全停止
  [R] REFRESH   — 刷新状态
  [Q] QUIT      — 安全退出

状态显示:
  - 当前 mode + 中文名称
  - IMU: 加速度、角速度、四元数
  - 电池: SOC、温度
  - 21 关节: 位置 + 错误码

用法:
  python scripts/bumi_ui.py
"""

import sys
import os
import time
import json
import threading
from datetime import datetime

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")

XML = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<CycloneDDS><Domain id="any">'
       '<General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>'
       '<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>'
       '<Discovery><ParticipantIndex>auto</ParticipantIndex>'
       '<Peers><Peer address="192.168.55.102"/></Peers></Discovery>'
       '<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>'
       '</Domain></CycloneDDS>')

with open(DDS_PATH, "w") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES, MOTOR_IDS

# ── Constants ──────────────────────────────────────────────────────────────
STATUS_TOPIC   = "Robot_Status_Topic"
CMD_TOPIC      = "Control_Cmd_Topic"
SETMODE_TOPIC  = "Control_Mode_Topic"

ARM_JOINT_IDS  = [0, 1, 2, 3, 10, 11, 12, 13]
LEG_JOINT_IDS  = [4, 5, 6, 7, 8, 9, 14, 15, 16, 17, 18, 19, 20]

# ── Windows console helpers ────────────────────────────────────────────────
try:
    import msvcrt
    HAS_MSVCRT = True
except ImportError:
    HAS_MSVCRT = False

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def get_key():
    """Non-blocking key read (Windows)."""
    if not HAS_MSVCRT:
        return None
    if msvcrt.kbhit():
        ch = msvcrt.getch()
        try:
            return ch.decode('utf-8').upper()
        except UnicodeDecodeError:
            return ch.decode('latin-1').upper()
    return None


# ── DDS Controller ─────────────────────────────────────────────────────────
class BumiUI:
    def __init__(self):
        self.dp = None
        self.cw = None
        self.sr = None
        self.mw = None
        self._lock = threading.Lock()
        self._running = False

        # Latest data
        self.mode = -1
        self.battery = 0
        self.battery_temp = 0
        self.accel = [0.0, 0.0, 0.0]
        self.gyro = [0.0, 0.0, 0.0]
        self.quat = [0.0, 0.0, 0.0, 0.0]
        self.motors = {}  # {id: {pos, vel, tau, error, temp}}
        self.timestamp = 0

        # Event log
        self.log = []  # list of (time, message)

    def init(self) -> bool:
        try:
            self.dp = DomainParticipant()
            qos = Qos(Policy.Reliability.Reliable(0))

            mt = Topic(self.dp, SETMODE_TOPIC, SetMode, qos=qos)
            self.mw = DataWriter(self.dp, mt)

            ct = Topic(self.dp, CMD_TOPIC, ControlCmd, qos=qos)
            self.cw = DataWriter(self.dp, ct)

            st = Topic(self.dp, STATUS_TOPIC, StatusData, qos=qos)
            self.sr = DataReader(self.dp, st)

            # SetMode
            sm = SetMode()
            sm.mode = uint16(1)
            self.mw.write(sm)
            time.sleep(0.8)

            # Start reader thread
            self._running = True
            t = threading.Thread(target=self._read_loop, daemon=True)
            t.start()

            # Wait for first data
            for _ in range(50):
                if self.mode >= 0:
                    self._log("DDS connected")
                    return True
                time.sleep(0.1)

            self._log("[FAIL] No robot status")
            return False
        except Exception as e:
            self._log(f"[FAIL] {e}")
            return False

    def _read_loop(self):
        while self._running:
            try:
                samples = self.sr.take(1) if self.sr else []
                for s in samples:
                    with self._lock:
                        prev_mode = self.mode
                        self.mode = s.workmode
                        self.battery = s.bmsdata.battery_soc
                        self.battery_temp = s.bmsdata.battery_temp
                        self.accel = list(s.imudata.linear_acc)
                        self.gyro = list(s.imudata.angular_vel)
                        self.quat = list(s.imudata.ori)
                        self.timestamp = s.motorstatearray.timestamp
                        for m in s.motorstatearray.motorstates:
                            self.motors[m.motor_id] = {
                                "pos": m.pos, "vel": m.vel,
                                "tau": m.tau, "error": m.error,
                                "temp": m.temperature
                            }
                    if prev_mode >= 0 and self.mode != prev_mode:
                        self._log(f"Mode: {prev_mode} → {self.mode} "
                                  f"({MODE_NAMES.get(self.mode, '?')})")
            except Exception:
                pass
            time.sleep(0.002)

    def _log(self, msg):
        t = datetime.now().strftime("%H:%M:%S")
        self.log.append((t, msg))
        if len(self.log) > 50:
            self.log = self.log[-50:]

    def send(self, action: int, ver: float = 0.0, hor: float = 0.0):
        cmd = ControlCmd()
        cmd.axes = [float(ver), 0.0, float(hor)]
        cmd.action = int(action)
        cmd.data = uint16(0)
        self.cw.write(cmd)
        name = {
            1: "SWING", 5: "START", 6: "SWITCH",
            12: "FALLTOSTAND", 17: "DEFAULT"
        }.get(action, f"action={action}")
        self._log(f"Sent: {name} (ver={ver}, hor={hor})")

    def shutdown(self):
        # Send DEFAULT first
        if self.cw:
            try:
                cmd = ControlCmd()
                cmd.axes = [0.0, 0.0, 0.0]
                cmd.action = 17
                cmd.data = uint16(0)
                self.cw.write(cmd)
            except Exception:
                pass
        self._running = False
        time.sleep(0.2)
        self.dp = None

    # ── Safety helpers ──────────────────────────────────────────────────
    def is_face_up(self) -> bool:
        """True if robot is face-up (X accel positive)."""
        return self.accel[0] > 0

    def arm_errors(self) -> dict:
        """Return arm joints with non-zero error."""
        return {i: d for i, d in self.motors.items()
                if i in ARM_JOINT_IDS and d.get("error", 0) != 0}


# ── UI Rendering ───────────────────────────────────────────────────────────
def render(ui: BumiUI, msg: str = "", warn: str = ""):
    """Draw the full control panel."""
    clear_screen()

    # Header
    mode = ui.mode
    mode_name = MODE_NAMES.get(mode, f"未知({mode})")
    mode_color = ""
    if mode == 1:    mode_color = "\033[92m"  # green = ready
    elif mode == 30: mode_color = "\033[93m"  # yellow = disabled
    elif mode == 26: mode_color = "\033[91m"  # red = protection
    elif mode == 8:  mode_color = "\033[96m"  # cyan = waving

    print("\033[1m╔══════════════════════════════════════════════════════════╗")
    print("║           Bumi Control UI — 手动控制面板               ║")
    print("╚══════════════════════════════════════════════════════════╝\033[0m")
    print()

    # Status bar
    batt_str = f"{ui.battery}%"
    if ui.battery < 20: batt_str = f"\033[91m{ui.battery}%\033[0m"
    elif ui.battery < 40: batt_str = f"\033[93m{ui.battery}%\033[0m"

    print(f"  Mode: {mode_color}{mode} ({mode_name})\033[0m    "
          f"Battery: {batt_str} ({ui.battery_temp}°C)")
    print()

    # IMU
    print(f"  ── IMU ──")
    acc = ui.accel
    gyr = ui.gyro
    quat = ui.quat
    face = "面朝上" if acc[0] > 3 else "面朝下" if acc[0] < -3 else "侧卧/过渡中"
    print(f"  Accel:     x={acc[0]: 7.2f}  y={acc[1]: 7.2f}  z={acc[2]: 7.2f}  → {face}")
    print(f"  Gyro:      x={gyr[0]: 7.3f}  y={gyr[1]: 7.3f}  z={gyr[2]: 7.3f}")
    print(f"  Quat:      w={quat[0]: 7.4f}  x={quat[1]: 7.4f}  y={quat[2]: 7.4f}  z={quat[3]: 7.4f}")
    print()

    # Arm joints
    print(f"  ── Arm Joints ──")
    left_str = ""
    for i in range(4):
        d = ui.motors.get(i, {})
        pos = d.get("pos", 0)
        err = d.get("error", 0)
        color = "\033[91m" if err else "\033[92m"
        left_str += f"{color}{pos:+.3f}\033[0m "
    print(f"  Left:  {left_str}")

    right_str = ""
    for i in range(10, 14):
        d = ui.motors.get(i, {})
        pos = d.get("pos", 0)
        err = d.get("error", 0)
        color = "\033[91m" if err else "\033[92m"
        right_str += f"{color}{pos:+.3f}\033[0m "
    print(f"  Right: {right_str}")
    print()

    # Leg summary
    leg_errs = sum(1 for i in LEG_JOINT_IDS
                   if ui.motors.get(i, {}).get("error", 0) != 0)
    arm_errs = len(ui.arm_errors())
    print(f"  Leg errors: {leg_errs}/13    Arm errors: {arm_errs}/8")
    print()

    # Controls
    print(f"  ── Controls ──")
    print(f"  \033[1m[1]\033[0m START    \033[1m[2]\033[0m SWITCH    \033[1m[S]\033[0m STAND")
    print(f"  \033[1m[W]\033[0m WAVE     \033[1m[D]\033[0m DEFAULT   \033[1m[R]\033[0m REFRESH")
    print(f"  \033[1m[Q]\033[0m QUIT")
    print()

    # Message
    if msg:
        print(f"  \033[1m>>> {msg}\033[0m")
    if warn:
        print(f"  \033[91m⚠ {warn}\033[0m")
    print()

    # Log (last 8 entries)
    print(f"  ── Event Log ──")
    for t, msg in ui.log[-8:]:
        print(f"  {t}  {msg}")

    print()
    print(f"  Press key...")


# ── Main ────────────────────────────────────────────────────────────────────
def main():
    # 1. Network
    import subprocess
    r = subprocess.run(["ping", "-n", "1", "-w", "1000", "192.168.55.102"],
                       capture_output=True, text=True, shell=True)
    if "TTL=" not in r.stdout and "ttl=" not in r.stdout:
        print("Robot 192.168.55.102 not reachable.")
        print("Check: power, Ethernet cable, PC IP set to 192.168.55.101")
        return 1

    # 2. Init
    ui = BumiUI()
    if not ui.init():
        print("DDS init failed. Is robot on and connected?")
        return 1

    # 3. Main loop
    msg = "Ready. Press key to control."
    warn = ""

    while True:
        render(ui, msg=msg, warn=warn)
        msg = ""
        warn = ""

        # Wait for key (poll at 10Hz)
        key = None
        for _ in range(50):
            key = get_key()
            if key:
                break
            time.sleep(0.02)

        if key is None:
            continue

        # ── Handle key ──
        if key == 'Q':
            msg = "Quitting..."
            render(ui, msg=msg)
            break

        elif key == '1':
            # START: toggle enable/disable
            ui.send(action=5)
            msg = "START sent (enable/disable toggle)"
            time.sleep(0.3)

        elif key == '2':
            # SWITCH: enter prepare
            ui.send(action=6)
            msg = "SWITCH sent (prepare mode)"
            time.sleep(0.3)

        elif key == 'S':
            # FALLTOSTAND — stand up
            if ui.mode == 26:
                warn = "Robot in PROTECTION mode! Cannot stand."
                continue
            if ui.mode not in (1, 0):
                warn = f"Need mode 0 or 1 to stand, current={ui.mode}"
                continue

            print(f"\n  ⚠️  STAND UP — robot will move!")
            print(f"  Mode={ui.mode}, accel_x={ui.accel[0]:.1f}")
            ans = input("  Confirm? (y/N): ").strip().lower()
            if ans != 'y':
                msg = "Stand cancelled."
                continue

            ui.send(action=12)  # FALLTOSTAND
            msg = "FALLTOSTAND sent! Monitoring..."
            render(ui, msg=msg)

            # Monitor for up to 30s
            start_mode = ui.mode
            for i in range(150):
                time.sleep(0.2)
                if ui.mode == 27 and start_mode != 27:
                    msg = "Standing up... (mode=27)"
                    render(ui, msg=msg)
                    start_mode = 27
                if ui.mode == 1 and start_mode == 27:
                    msg = "Stand complete! Robot is upright."
                    break
                if ui.mode == 26:
                    warn = "PROTECTION MODE! Robot may have fallen."
                    break
            else:
                msg = f"Stand timed out. Mode={ui.mode}"

        elif key == 'W':
            # SWING — wave
            if ui.mode != 1:
                warn = f"Need mode=1 (prepare) to wave, current={ui.mode}"
                continue

            ui.send(action=1, ver=0.3)
            msg = "SWING sent! 👋"
            time.sleep(0.3)

            # Wait briefly to see if mode changes
            for i in range(30):
                time.sleep(0.1)
                if ui.mode == 8:
                    msg = "SWING! 👋 Mode=8 detected!"
                    break
                elif ui.mode not in (1,):
                    break

        elif key == 'D':
            # DEFAULT — safe stop
            ui.send(action=17)
            msg = "DEFAULT sent (safe stop)"

        elif key == 'R':
            msg = "Refreshed."

        elif key == ' ':
            pass  # just refresh

    # Cleanup
    print("\nShutting down...")
    ui.shutdown()
    print("[DONE]")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\n[EMERGENCY STOP]")
        print("[DONE]")
        sys.exit(1)
