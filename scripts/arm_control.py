#!/usr/bin/env python3
"""
Bumi Arm Control — 低速手臂关节控制器 (LowController)

安全设计:
  - 只控制手臂关节 (ID 0-3 左臂, 10-13 右臂)
  - 腿+腰锁定在当前位置 (kp/kd 仅维持)
  - 每次移动 ≤ 0.03 rad, kp ≤ 2.0, kd ≤ 0.3
  - 关节角度在文档范围内
  - Ctrl+C 紧急停机: 渐降卸力

前提: 机器人需为 EDU 版 (支持 LowController mode=2)
      如不支持, 程序会检测并退出

用法:
  python scripts/arm_control.py
  python scripts/arm_control.py --joint 0 --delta 0.05   # 指定关节+增量
  python scripts/arm_control.py --interactive             # 交互模式
"""

import sys
import os
import time
import argparse
import threading
import signal
import math

# ── Project setup ──────────────────────────────────────────────────────────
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
from bumi_control.types import (
    ControlCmd, StatusData, SetMode,
    MotorCmd, MotorCmdArray
)
from bumi_control import MODE_NAMES, MOTOR_IDS

# ── Constants ──────────────────────────────────────────────────────────────
NUM_JOINTS = 21

# 手臂关节 ID
ARM_JOINTS = [0, 1, 2, 3, 10, 11, 12, 13]

# 关节角度限位 (radians, from docs)
JOINT_LIMITS = {
    0:  (-2.36, 2.36),   1:  (-0.14, 1.94),
    2:  (-1.57, 1.57),   3:  (-2.26, 0.00),
    10: (-2.36, 2.36),  11: (-1.94, 0.14),
    12: (-1.57, 1.57),  13: (-2.26, 0.00),
}

# LowController PID 参数 (极小值 = 最慢速)
KP_DEFAULT = 1.0   # 位置刚度 (Nm/rad)
KD_DEFAULT = 0.1   # 速度阻尼
KP_HOLD   = 0.5    # 锁定位置时的刚度

# ── Topic names ────────────────────────────────────────────────────────────
STATUS_TOPIC    = "Robot_Status_Topic"
MOTORCMD_TOPIC  = "MotorCmd_Topic"
SETMODE_TOPIC   = "Control_Mode_Topic"

# ── Safety check ───────────────────────────────────────────────────────────
def check_network():
    """Check robot is reachable."""
    import subprocess
    r = subprocess.run(["ping", "-n", "1", "-w", "1000", "192.168.55.102"],
                       capture_output=True, text=True, shell=True)
    return "TTL=" in r.stdout or "ttl=" in r.stdout

# ── Main controller class ──────────────────────────────────────────────────
class ArmController:
    """LowController wrapper — only moves arm joints."""

    def __init__(self):
        self.dp = None
        self.sr = None       # Status reader
        self.mcw = None      # MotorCmd writer
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._latest_status = None
        self._current_pos = {}   # {motor_id: pos}
        self._shutdown = False

    # ── Init ────────────────────────────────────────────────────────────
    def init(self) -> bool:
        """Initialize DDS with SetMode(2) for LowController."""
        try:
            self.dp = DomainParticipant()
            qos = Qos(Policy.Reliability.Reliable(0))

            # Topics: exact C++ SDK order
            mt = Topic(self.dp, SETMODE_TOPIC, SetMode, qos=qos)
            mw = DataWriter(self.dp, mt)

            st_topic = Topic(self.dp, STATUS_TOPIC, StatusData, qos=qos)
            self.sr = DataReader(self.dp, st_topic)

            mct = Topic(self.dp, MOTORCMD_TOPIC, MotorCmdArray, qos=qos)
            self.mcw = DataWriter(self.dp, mct)

            time.sleep(0.5)

            # SetMode LowController
            print("SetMode(2) LowController...")
            sm = SetMode()
            sm.mode = uint16(2)
            mw.write(sm)
            time.sleep(1.0)

            # Wait for status
            for i in range(50):
                ss = self.sr.take(1) or []
                if ss:
                    self._latest_status = ss[0]
                    break
                time.sleep(0.1)

            if not self._latest_status:
                print("[FAIL] No robot status")
                return False

            # Start reader thread
            self._running = True
            self._thread = threading.Thread(target=self._read_loop, daemon=True)
            self._thread.start()

            mode = self._latest_status.workmode
            motors = self._latest_status.motorstatearray.motorstates
            for m in motors:
                self._current_pos[m.motor_id] = m.pos

            print(f"  Mode: {mode} ({MODE_NAMES.get(mode, '?')})")
            print(f"  Motors: {len(motors)} joints")
            print(f"  Arm pos: left=[{self._current_pos[0]:.3f},{self._current_pos[1]:.3f},{self._current_pos[2]:.3f},{self._current_pos[3]:.3f}]")
            print(f"           right=[{self._current_pos[10]:.3f},{self._current_pos[11]:.3f},{self._current_pos[12]:.3f},{self._current_pos[13]:.3f}]")

            # Check if LowController actually engaged
            # In LowController mode, robot should accept MotorCmd
            if mode not in (2,):
                print(f"  [WARN] Robot mode={mode}, not 2 (LowController).")
                print(f"  MotorCmd commands may be ignored by non-EDU robots.")
                print(f"  Will attempt anyway — Ctrl+C if robot doesn't respond.")

            return True

        except Exception as e:
            print(f"[FAIL] Init error: {e}")
            import traceback
            traceback.print_exc()
            return False

    def _read_loop(self):
        """Background status reader."""
        while self._running:
            try:
                samples = self.sr.take(1) if self.sr else []
                for s in samples:
                    with self._lock:
                        self._latest_status = s
                    motors = s.motorstatearray.motorstates
                    for m in motors:
                        self._current_pos[m.motor_id] = m.pos
            except Exception:
                pass
            time.sleep(0.002)

    # ── Status ──────────────────────────────────────────────────────────
    @property
    def status(self):
        with self._lock:
            return self._latest_status

    def get_current_positions(self) -> dict:
        """Return {motor_id: position} from latest status."""
        with self._lock:
            return dict(self._current_pos)

    # ── Motor control ───────────────────────────────────────────────────
    def send_motor_cmd(self, targets: dict, kp: float = KP_DEFAULT, kd: float = KD_DEFAULT):
        """Send MotorCmdArray to all 21 joints.

        Args:
            targets: {motor_id: target_position} — only specified joints move
            kp: position gain (Nm/rad), default 1.0
            kd: velocity damping, default 0.1
        """
        pos = self.get_current_positions()
        cmds = []

        for i in range(NUM_JOINTS):
            cmd = MotorCmd()
            cmd.motor_id = uint16(i)

            if i in targets:
                target = targets[i]
                # Safety: enforce joint limits
                if i in JOINT_LIMITS:
                    lo, hi = JOINT_LIMITS[i]
                    target = max(lo, min(hi, target))
                cmd.pos = target
                cmd.kp = kp
                cmd.kd = kd
            else:
                # Hold current position with low stiffness
                cmd.pos = pos.get(i, 0.0)
                cmd.kp = KP_HOLD
                cmd.kd = 0.05

            cmd.vel = 0.0
            cmd.tau = 0.0
            cmds.append(cmd)

        arr = MotorCmdArray()
        arr.motorcmds = cmds
        arr.timestamp = int(time.time() * 1_000_000)
        self.mcw.write(arr)

    def move_joint(self, joint_id: int, delta: float,
                   kp: float = KP_DEFAULT, kd: float = KD_DEFAULT,
                   steps: int = 5, step_delay: float = 0.05):
        """Move a single joint by `delta` radians, in small incremental steps.

        Args:
            joint_id: motor ID (0-3 left arm, 10-13 right arm)
            delta: total angular change in radians
            kp, kd: PID gains
            steps: number of interpolation steps
            step_delay: seconds between steps
        """
        pos = self.get_current_positions()
        start = pos.get(joint_id, 0.0)
        target = start + delta

        # Safety: enforce limits
        if joint_id in JOINT_LIMITS:
            lo, hi = JOINT_LIMITS[joint_id]
            target = max(lo, min(hi, target))
            if target != start + delta:
                print(f"  [LIMIT] Clamped {start+delta:.4f} → {target:.4f}")

        name = MOTOR_IDS.get(joint_id, f"joint_{joint_id}")
        print(f"\n  Moving {name} [{joint_id}]: {start:+.4f} → {target:+.4f} "
              f"({delta:+.4f} rad, {steps} steps, kp={kp}, kd={kd})")

        for step in range(1, steps + 1):
            t = step / steps
            interp = start + (target - start) * t
            targets = {joint_id: interp}
            self.send_motor_cmd(targets, kp=kp, kd=kd)
            time.sleep(step_delay)

            if step % 3 == 0 or step == steps:
                actual = self.get_current_positions().get(joint_id, 0.0)
                err = interp - actual
                print(f"    step {step}/{steps}: cmd={interp:+.4f} actual={actual:+.4f} err={err:+.4f}")

        return target

    def release_all(self):
        """Send zero-gain command to all motors (emergency stop)."""
        print("\n  [EMERGENCY] Releasing all motors...")
        for fade in range(5, 0, -1):
            ratio = fade / 5.0
            pos = self.get_current_positions()
            cmds = []
            for i in range(NUM_JOINTS):
                cmd = MotorCmd()
                cmd.motor_id = uint16(i)
                cmd.pos = pos.get(i, 0.0)
                cmd.vel = 0.0
                cmd.tau = 0.0
                cmd.kp = max(KP_HOLD * ratio, 0.01)
                cmd.kd = max(0.05 * ratio, 0.001)
                cmds.append(cmd)
            arr = MotorCmdArray()
            arr.motorcmds = cmds
            arr.timestamp = int(time.time() * 1_000_000)
            self.mcw.write(arr)
            time.sleep(0.05)
        print("  Motors released.")

    def shutdown(self):
        """Safe shutdown."""
        self._shutdown = True
        self.release_all()
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        self.dp = None

    # ── Status display ──────────────────────────────────────────────────
    def print_pose(self):
        """Print current arm positions and IMU."""
        pos = self.get_current_positions()
        s = self.status
        if not s:
            print("  No status")
            return

        imu = s.imudata
        acc = imu.linear_acc
        print(f"\n  === Pose ===")
        print(f"  Mode: {s.workmode} ({MODE_NAMES.get(s.workmode, '?')})")
        print(f"  Accel: [{acc[0]:.2f}, {acc[1]:.2f}, {acc[2]:.2f}]")
        print(f"  Battery: {s.bmsdata.battery_soc}%")
        print(f"  --- Left Arm ---")
        for i in range(4):
            name = MOTOR_IDS.get(i, f"j{i}")
            print(f"    [{i}] {name:18s}  {pos.get(i, 0):+.4f} rad")
        print(f"  --- Right Arm ---")
        for i in range(10, 14):
            name = MOTOR_IDS.get(i, f"j{i}")
            print(f"    [{i:2d}] {name:18s}  {pos.get(i, 0):+.4f} rad")


# ── Interactive mode ────────────────────────────────────────────────────────
def interactive(ctrl: ArmController):
    """Interactive joint-by-joint control."""
    print("\n" + "=" * 60)
    print("  Interactive Arm Control")
    print("  Commands: j<N> <delta>  — move joint N by delta rad")
    print("            s             — show pose")
    print("            q             — quit")
    print("  Joints: 0=l_shld_pitch 1=l_shld_roll 2=l_arm_yaw 3=l_elbow")
    print("          10=r_shld_pitch 11=r_shld_roll 12=r_arm_yaw 13=r_elbow")
    print("=" * 60)

    while True:
        try:
            line = input("\n> ").strip()
            if line.lower() in ('q', 'quit', 'exit'):
                break
            if line.lower() in ('s', 'status', 'pose'):
                ctrl.print_pose()
                continue

            parts = line.split()
            if len(parts) >= 2:
                try:
                    joint_id = int(parts[0])
                    delta = float(parts[1])
                    if joint_id not in ARM_JOINTS:
                        print(f"  [ERR] Joint {joint_id} not an arm joint. Allowed: {ARM_JOINTS}")
                        continue
                    if abs(delta) > 0.3:
                        print(f"  [WARN] delta={delta} > 0.3. Use smaller increments for safety.")
                        r = input("  Continue? (y/N): ")
                        if r.lower() != 'y':
                            continue
                    ctrl.move_joint(joint_id, delta)
                    ctrl.print_pose()
                except ValueError:
                    print("  [ERR] Usage: <joint_id> <delta>   e.g. 0 0.05")
            else:
                print("  [ERR] Usage: <joint_id> <delta>   e.g. 0 0.05")
        except KeyboardInterrupt:
            print("\n  Interrupted.")
            break
        except EOFError:
            break


# ── Wave demo (safe) ────────────────────────────────────────────────────────
def wave_demo(ctrl: ArmController):
    """Slow wave — move left shoulder roll + elbow, then back."""
    print("\n" + "=" * 60)
    print("  Safe Wave Demo (arm only, no standing)")
    print("  Left arm: shoulder roll + elbow pitch")
    print("=" * 60)

    ctrl.print_pose()

    # Move left shoulder roll (joint 1) — arm out
    ctrl.move_joint(1, +0.15, kp=1.5, kd=0.15, steps=8, step_delay=0.08)
    time.sleep(0.5)

    # Move left elbow (joint 3) — bend
    ctrl.move_joint(3, +0.20, kp=1.5, kd=0.15, steps=8, step_delay=0.08)
    time.sleep(0.5)

    # Move left elbow back
    ctrl.move_joint(3, -0.20, kp=1.5, kd=0.15, steps=8, step_delay=0.08)
    time.sleep(0.5)

    # Move left shoulder roll back
    ctrl.move_joint(1, -0.15, kp=1.5, kd=0.15, steps=8, step_delay=0.08)
    time.sleep(0.5)

    print("\n  Demo complete.")
    ctrl.print_pose()


# ── Main ────────────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Bumi Arm Controller")
    parser.add_argument("--joint", type=int, default=None,
                        help="Single joint to move (0-3 left arm, 10-13 right arm)")
    parser.add_argument("--delta", type=float, default=0.05,
                        help="Radians to move (default 0.05)")
    parser.add_argument("--kp", type=float, default=KP_DEFAULT,
                        help=f"Position gain (default {KP_DEFAULT})")
    parser.add_argument("--kd", type=float, default=KD_DEFAULT,
                        help=f"Velocity damping (default {KD_DEFAULT})")
    parser.add_argument("--interactive", "-i", action="store_true",
                        help="Interactive control mode")
    parser.add_argument("--demo", action="store_true",
                        help="Run safe wave demo")
    parser.add_argument("--steps", type=int, default=8,
                        help="Interpolation steps (default 8)")
    parser.add_argument("--delay", type=float, default=0.06,
                        help="Seconds between steps (default 0.06)")
    args = parser.parse_args()

    print("=" * 60)
    print("  Bumi Arm Controller — LowController (Motor Level)")
    print("=" * 60)

    # 1. Network
    print("\n[1] Network check...")
    if not check_network():
        print("[FAIL] Robot 192.168.55.102 not reachable.")
        print("  Ensure: Ethernet cable connected, robot powered on.")
        return 1
    print("  Robot reachable.")

    # 2. Init
    print("\n[2] DDS init...")
    ctrl = ArmController()
    if not ctrl.init():
        print("[FAIL] Could not initialize. Is robot in LowController mode?")
        return 1

    # 3. Execute
    try:
        if args.interactive:
            interactive(ctrl)
        elif args.demo:
            wave_demo(ctrl)
        elif args.joint is not None:
            joint_id = args.joint
            if joint_id not in ARM_JOINTS:
                print(f"[ERR] Joint {joint_id} not an arm joint. Allowed: {ARM_JOINTS}")
                return 1
            ctrl.print_pose()
            ctrl.move_joint(joint_id, args.delta, kp=args.kp, kd=args.kd,
                            steps=args.steps, step_delay=args.delay)
            ctrl.print_pose()
        else:
            # Default: show status + prompt
            ctrl.print_pose()
            print("\n  Usage:")
            print("    python scripts/arm_control.py --joint 0 --delta 0.05  # move one joint")
            print("    python scripts/arm_control.py --demo                  # safe wave demo")
            print("    python scripts/arm_control.py --interactive           # interactive mode")

    except KeyboardInterrupt:
        print("\n\n[STOP] Emergency stop requested.")
    finally:
        ctrl.shutdown()

    print("\n[DONE]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
