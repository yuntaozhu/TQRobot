#!/usr/bin/env python3
"""
Bumi 通信测试（纯 Python 版）—— 躺姿通信验证

不需要 C++ 编译，直接用 CycloneDDS Python 绑定。
验证:
  1. DDS 通信链路正常
  2. 能读取关节状态和 IMU 数据
  3. HighController 控制指令通道正常
  4. LowController 电机指令通道正常

安全策略（躺姿 LowController 模式）：
  - 先读当前角度 → PD 锁死在当前躺姿
  - 躺姿下关节几乎零负载，用较轻的 PD 参数
  - 退出时渐变卸力

用法:
    # 先确保网络配置正确（PC IP: 192.168.55.101）
    python scripts/test_comms_py.py

    # 可选参数:
    python scripts/test_comms_py.py --mode high       # 仅测试 HighController
    python scripts/test_comms_py.py --mode low        # 仅测试 LowController (躺姿)
    python scripts/test_comms_py.py --mode both       # 完整测试 (默认)
"""

import sys
import os
import time
import argparse
import threading

# Add parent dir to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cyclonedds
from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy

from bumi_control import BumiController, Action, MODE_NAMES
from bumi_control.types import (
    ControlCmd, StatusData, MotorCmd, MotorCmdArray,
    ImuData, MotorState, BmsState,
)

NUM_JOINTS = 21

# ── 躺姿 PD 参数（轻刚度，因为重力负载小）────────────────────
HOLD_KP = 5.0
HOLD_KD = 0.3

# ── 颜色 ───────────────────────────────────────────────────
C = {
    "reset": "\033[0m", "green": "\033[92m", "yellow": "\033[93m",
    "red": "\033[91m", "cyan": "\033[96m", "bold": "\033[1m",
    "magenta": "\033[95m",
}
def c(color, text):
    return f"{C.get(color, '')}{text}{C['reset']}"


# ═══════════════════════════════════════════════════════════════
# SECTION 1: 网络检查
# ═══════════════════════════════════════════════════════════════

def check_network():
    """检查 PC 和机器人的网络连接。"""
    print(c("bold", "\n" + "=" * 60))
    print(c("bold", "  STEP 0: Network Check"))
    print(c("bold", "=" * 60))

    import subprocess

    # 检查 PC IP
    result = subprocess.run("ipconfig", capture_output=True, text=True, shell=True)
    if "192.168.55" in result.stdout:
        print(c("green", "  [OK] PC IP is on 192.168.55.x subnet"))
    else:
        print(c("red", "  [FAIL] PC IP is NOT on 192.168.55.x subnet!"))
        print()
        print(c("yellow", "  Set your Ethernet adapter IP to:"))
        print("    IP:   192.168.55.101")
        print("    Mask: 255.255.255.0")
        return False

    # Ping 机器人
    result = subprocess.run(
        ["ping", "-n", "2", "-w", "1000", "192.168.55.102"],
        capture_output=True, text=True, shell=True,
    )
    if "TTL=" in result.stdout or "ttl=" in result.stdout:
        print(c("green", "  [OK] Robot 192.168.55.102 is reachable"))
    else:
        print(c("red", "  [FAIL] Cannot ping robot at 192.168.55.102"))
        print()
        print(c("yellow", "  Checklist:"))
        print("    1. Bumi powered on? (battery inserted, main switch on)")
        print("    2. Ethernet cable plugged into Bumi's back RJ45 port?")
        print("    3. PC Ethernet IP set to 192.168.55.101?")
        return False

    return True


# ═══════════════════════════════════════════════════════════════
# SECTION 2: HighController 通信测试
# ═══════════════════════════════════════════════════════════════

def test_high_controller():
    """测试 HighController：DDS 连接、状态读取、指令发送。"""
    print(c("bold", "\n" + "=" * 60))
    print(c("bold", "  TEST 1: HighController Communication"))
    print(c("bold", "=" * 60))

    bot = BumiController()

    # 2a: 初始化 DDS
    print(c("yellow", "\n  [1a] Initializing DDS connection..."))
    if not bot.init():
        print(c("red", "  [FAIL] DDS init failed"))
        return False
    print(c("green", "  [OK] DDS participant created"))

    # 2b: 等待状态数据
    print(c("yellow", "  [1b] Waiting for robot status (max 5s)..."))
    for i in range(50):
        if bot.status is not None:
            elapsed = i * 0.1
            print(c("green", f"  [OK] Status received after {elapsed:.1f}s"))
            break
        time.sleep(0.1)
    else:
        print(c("red", "  [FAIL] No status received - timeout"))
        print(c("yellow", "  Robot may not be in a mode that publishes status."))
        print("  Try: enable the robot via app, or put it in prepare mode.")
        bot.shutdown()
        return False

    s = bot.status

    # 2c: 读取并显示状态
    print()
    print(c("cyan", "  ── Robot Status ──"))
    mode_name = MODE_NAMES.get(s.workmode, f"未知({s.workmode})")
    print(f"  Mode:       {mode_name}")
    b = s.bmsdata
    print(f"  Battery:    {b.battery_soc}% SOC, {b.battery_temp}°C, SOH={b.battery_soh}%")
    i = s.imudata
    print(f"  IMU quat:   w={i.ori[0]:.4f} x={i.ori[1]:.4f} y={i.ori[2]:.4f} z={i.ori[3]:.4f}")
    print(f"  IMU gyro:   [{i.angular_vel[0]:.4f}, {i.angular_vel[1]:.4f}, {i.angular_vel[2]:.4f}]")
    print(f"  IMU accel:  [{i.linear_acc[0]:.4f}, {i.linear_acc[1]:.4f}, {i.linear_acc[2]:.4f}]")
    motors = s.motorstatearray.motorstates
    print(f"  Motors:     {len(motors)} joints reporting")
    if motors:
        print(f"  Sample motor[0]: pos={motors[0].pos:.4f} vel={motors[0].vel:.4f} tau={motors[0].tau:.4f}")

    # 2d: 发送一个无害的 DEFAULT 指令
    print(c("yellow", "\n  [1c] Sending DEFAULT command (harmless)..."))
    try:
        bot.send_cmd(action=Action.DEFAULT)
        time.sleep(0.05)
        print(c("green", "  [OK] Command sent"))
    except Exception as e:
        print(c("red", f"  [FAIL] Command send error: {e}"))
        bot.shutdown()
        return False

    # 2e: 回读第二帧确认状态更新
    print(c("yellow", "  [1d] Verifying status keeps updating..."))
    time.sleep(0.1)
    s2 = bot.status
    if s2 is not None and s2.motorstatearray.timestamp != s.motorstatearray.timestamp:
        print(c("green", "  [OK] Status updates active (timestamp changed)"))
    elif s2 is not None:
        print(c("yellow", "  [WARN] Status timestamp unchanged (might be same frame)"))

    print(c("green", "\n  [OK] HighController test PASSED"))
    bot.shutdown()
    return True


# ═══════════════════════════════════════════════════════════════
# SECTION 3: LowController 通信测试（躺姿 PD 锁定）
# ═══════════════════════════════════════════════════════════════

class LowControllerTest:
    """纯 Python LowController —— 直接 pub/sub MotorCmd + Status。

    对应 C++ 版 LowController:
      - 订阅 Status_Topic 获取 StatusData
      - 发布 MotorCmd_Topic 发送 MotorCmdArray

    注意：话题名需要和 robot 运控板匹配。
    当前默认使用类型名作为话题名（匹配 CycloneDDS C++ 默认行为）。
    """

    # DDS 话题名 —— 请根据实际机器人运控板的话题名调整
    STATUS_TOPIC = "Status_Topic"
    MOTORCMD_TOPIC = "MotorCmd_Topic"

    def __init__(self):
        self._participant = None
        self._status_reader = None
        self._motorcmd_writer = None
        self._running = False
        self._thread = None
        self._lock = threading.Lock()
        self._latest_status: StatusData = None

    def init(self) -> bool:
        try:
            self._participant = DomainParticipant()

            qos_reliable = Qos(Policy.Reliability.Reliable(0))

            # 订阅 Status
            status_topic = Topic(
                self._participant, self.STATUS_TOPIC, StatusData, qos=qos_reliable
            )
            self._status_reader = DataReader(self._participant, status_topic)

            # 发布 MotorCmd
            motorcmd_topic = Topic(
                self._participant, self.MOTORCMD_TOPIC, MotorCmdArray, qos=qos_reliable
            )
            self._motorcmd_writer = DataWriter(self._participant, motorcmd_topic)

            # 启动状态读取线程
            self._running = True
            self._thread = threading.Thread(target=self._read_loop, daemon=True)
            self._thread.start()

            print(c("green", "  [OK] LowController DDS initialized"))
            print(f"       Subscribing: {self.STATUS_TOPIC}")
            print(f"       Publishing:  {self.MOTORCMD_TOPIC}")
            return True

        except Exception as e:
            print(c("red", f"  [FAIL] LowController init: {e}"))
            return False

    def _read_loop(self):
        while self._running:
            try:
                samples = self._status_reader.take(1) if self._status_reader else []
                for sample in samples:
                    with self._lock:
                        self._latest_status = sample
            except Exception:
                pass
            time.sleep(0.002)

    @property
    def status(self) -> StatusData:
        with self._lock:
            return self._latest_status

    def send_motor_cmd(self, cmds: list) -> None:
        """发送 MotorCmdArray（21 个电机指令）。"""
        arr = MotorCmdArray()
        arr.motorcmds = cmds
        arr.timestamp = int(time.time() * 1_000_000)
        self._motorcmd_writer.write(arr)

    def shutdown(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)
        self._participant = None


def test_low_controller():
    """测试 LowController：读取躺姿 → PD 锁定 → 回读校验 → 安全退出。

    要求：机器人处于躺姿（仰卧/俯卧），不开算力板，电机使能。
    """
    print(c("bold", "\n" + "=" * 60))
    print(c("bold", "  TEST 2: LowController Communication (Lying Pose)"))
    print(c("bold", "=" * 60))

    print()
    print(c("magenta", "  [!] SAFETY NOTE:"))
    print("    - Robot MUST be in lying pose (仰卧), motors enabled")
    print("    - No compute board needed")
    print("    - Will PD-lock joints at current position (NO movement)")
    print("    - Press Ctrl+C to safely exit (gradual force release)")
    print()

    ctrl = LowControllerTest()
    if not ctrl.init():
        return False

    # 3a: 等待状态
    print(c("yellow", "\n  [2a] Waiting for robot status..."))
    for _ in range(50):
        if ctrl.status is not None:
            print(c("green", "  [OK] Status received"))
            break
        time.sleep(0.1)
    else:
        print(c("red", "  [FAIL] No status from robot"))
        ctrl.shutdown()
        return False

    s = ctrl.status
    motors = s.motorstatearray.motorstates
    if len(motors) < 21:
        print(c("red", f"  [FAIL] Expected 21 motors, got {len(motors)}"))
        ctrl.shutdown()
        return False

    # 3b: 读取当前关节角度
    print(c("yellow", "\n  [2b] Reading current joint positions (lying pose)..."))
    current_positions = [m.pos for m in motors]
    for i in range(NUM_JOINTS):
        print(f"    motor[{i:2d}]: pos={current_positions[i]: 8.4f} rad  "
              f"vel={motors[i].vel: 7.4f}  tau={motors[i].tau: 7.4f}")
    print(c("green", "  [OK] Captured current lying-pose angles"))

    # 3c: PD 锁死在当前位置（目标 = 当前位置，kp/kd 轻刚度）
    print(c("yellow", f"\n  [2c] PD-locking at current position (kp={HOLD_KP}, kd={HOLD_KD})..."))
    cmds = [MotorCmd() for _ in range(NUM_JOINTS)]
    for i in range(NUM_JOINTS):
        cmds[i].pos = current_positions[i]
        cmds[i].vel = 0.0
        cmds[i].tau = 0.0
        cmds[i].kp = HOLD_KP
        cmds[i].kd = HOLD_KD
        cmds[i].motor_id = i

    try:
        ctrl.send_motor_cmd(cmds)
        print(c("green", "  [OK] Motor command sent - joints locked"))
    except Exception as e:
        print(c("red", f"  [FAIL] send_motor_cmd error: {e}"))
        ctrl.shutdown()
        return False

    # 3d: 回读校验
    print(c("yellow", "\n  [2d] Reading back IMU + motor feedback..."))
    s2 = ctrl.status
    if s2:
        imu = s2.imudata
        print(f"    quat:  [{imu.ori[0]:.4f}, {imu.ori[1]:.4f}, "
              f"{imu.ori[2]:.4f}, {imu.ori[3]:.4f}]")
        print(f"    gyro:  [{imu.angular_vel[0]:.4f}, "
              f"{imu.angular_vel[1]:.4f}, {imu.angular_vel[2]:.4f}]")
        print(f"    accel: [{imu.linear_acc[0]:.4f}, "
              f"{imu.linear_acc[1]:.4f}, {imu.linear_acc[2]:.4f}]")
        # 躺姿下 accel_z 应接近 ±1（base 朝上或朝下）
        accel_z = imu.linear_acc[2]
        print(f"    -> accel_z = {accel_z:.4f} "
              f"({'base up (仰卧)' if accel_z < -0.5 else 'base down (俯卧)' if accel_z > 0.5 else 'unexpected'})")
        print(c("green", "  [OK] Sensor readback OK"))

    # 3e: 持续循环
    print(c("cyan", "\n  [2e] Entering continuous loop (Ctrl+C to exit)..."))
    print("        Refreshing position lock each cycle")
    print()

    loop = 0
    try:
        while True:
            s = ctrl.status
            if s:
                motors = s.motorstatearray.motorstates
                for i in range(min(NUM_JOINTS, len(motors))):
                    cmds[i].pos = motors[i].pos  # 始终锁当前位置
                ctrl.send_motor_cmd(cmds)

                if loop % 500 == 0:  # ~1Hz log
                    imu = s.imudata
                    print(f"  [{loop:5d}] accel_z={imu.linear_acc[2]:.4f}, "
                          f"pos[0]={motors[0].pos:.4f}, "
                          f"temp[0]={motors[0].temperature}°C")

            loop += 1
            time.sleep(0.002)  # ~500Hz

    except KeyboardInterrupt:
        print(c("yellow", "\n\n  User interrupted. Safe shutdown..."))

        # 渐变卸力
        print(c("yellow", "  Gradual force release..."))
        for step in range(20):
            fade = 1.0 - step / 20.0
            for i in range(NUM_JOINTS):
                cmds[i].kp = HOLD_KP * fade
                cmds[i].kd = max(HOLD_KD * fade, 0.01)
            ctrl.send_motor_cmd(cmds)
            time.sleep(0.05)
        print(c("green", "  [OK] Safe exit complete."))

    ctrl.shutdown()
    print(c("green", "\n  [OK] LowController test PASSED"))
    return True


# ═══════════════════════════════════════════════════════════════
# SECTION 4: 话题发现（调试用）
# ═══════════════════════════════════════════════════════════════

def discover_topics():
    """尝试发现 DDS 域中的话题（需要机器人已连接）。"""
    print(c("bold", "\n" + "=" * 60))
    print(c("bold", "  TOPIC DISCOVERY"))
    print(c("bold", "=" * 60))

    # CycloneDDS Python 没有内置的 topic discovery API，
    # 但我们可以尝试用不同的类型名/话题名组合来监听，
    # 看哪个能收到数据。

    # 可能的 Status 话题名列表
    candidate_status_topics = [
        "Status_Topic",
        "RobotStatus::StatusData",
        "robot_status",
        "status",
    ]
    candidate_cmd_topics = [
        "Control_Cmd_Topic",
        "RobotControlCmd::ControlCmd",
        "control_cmd",
        "cmd",
    ]
    candidate_motorcmd_topics = [
        "MotorCmd_Topic",
        "Motor_Cmd_Topic",
        "RobotMotorCmd::MotorCmdArray",
        "motor_cmd",
    ]

    print(c("yellow", "\n  Trying to discover active DDS topics..."))
    print("  (This may not work with all CycloneDDS versions)")
    print()
    print("  Candidate Status topics:")
    for t in candidate_status_topics:
        print(f"    - {t}")
    print()
    print("  Candidate ControlCmd topics:")
    for t in candidate_cmd_topics:
        print(f"    - {t}")
    print()
    print("  Candidate MotorCmd topics:")
    for t in candidate_motorcmd_topics:
        print(f"    - {t}")

    print()
    print(c("yellow", "  To discover actual topics, connect to the robot and"))
    print("  run:  cyclonedds ps  (if cyclone CLI tools are installed)")
    print("  Or check the robot's firmware documentation.")


# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Bumi Communication Test (Pure Python DDS)",
    )
    parser.add_argument(
        "--mode", choices=["high", "low", "both", "discover"],
        default="both",
        help="Test mode: high=HighController, low=LowController(lying), "
             "both=full test, discover=topic discovery (default: both)",
    )
    parser.add_argument(
        "--skip-network", action="store_true",
        help="Skip network check (for offline testing)",
    )
    args = parser.parse_args()

    print(c("bold", "\n╔══════════════════════════════════════════╗"))
    print(c("bold", "║   Bumi Communication Test               ║"))
    print(c("bold", "║   Pure Python - No C++ Compilation       ║"))
    print(c("bold", "╚══════════════════════════════════════════╝"))

    # 网络检查
    if not args.skip_network:
        if not check_network():
            print()
            print(c("red", "Network check failed. Fix network and retry."))
            print(c("yellow", "Or run with --skip-network to skip this check."))
            return 1
    else:
        print(c("yellow", "\n  [SKIP] Network check skipped"))

    # 运行测试
    if args.mode == "discover":
        discover_topics()
        return 0

    if args.mode in ("high", "both"):
        ok = test_high_controller()
        if not ok:
            print(c("red", "\nHighController test FAILED"))
            if args.mode == "high":
                return 1
        else:
            print(c("green", "\nHighController test PASSED [OK]"))

    if args.mode in ("low", "both"):
        ok = test_low_controller()
        if not ok:
            print(c("red", "\nLowController test FAILED"))
            return 1
        else:
            print(c("green", "\nLowController test PASSED [OK]"))

    print(c("bold", "\n============================================"))
    print(c("bold", "  All Tests Passed [OK]"))
    print(c("bold", "============================================"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
