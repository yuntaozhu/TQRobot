"""
Bumi Robot Controller via CycloneDDS

Communicates with Bumi's motion control board (192.168.55.102)
using CycloneDDS pub/sub. No C++ SDK compilation needed.

Usage:
    from bumi_control import BumiController

    robot = BumiController()
    robot.init()
    robot.enable()       # enter enabled mode
    robot.walk(0.3, 0)   # walk forward at 30% speed
    robot.cheer()        # do a cheer motion
    robot.status()       # print current robot status
"""

import os
import sys
import time
import threading
from enum import IntEnum
from dataclasses import dataclass

from cyclonedds.idl.types import uint16

import cyclonedds
from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy

from .types import ControlCmd, StatusData, MotorCmd, MotorCmdArray, SetMode, pack_cmd_axes

# ─── Action Enum ───────────────────────────────────────────────────────────

class Action(IntEnum):
    """Control actions matching the C++ ControlCmd enum."""
    WALK        = 0
    SWING       = 1
    SHAKE       = 2
    CHEER       = 3
    RUN         = 4
    START       = 5   # toggle enable/disable
    SWITCH      = 6   # prepare mode
    STARTTEACH  = 7
    SAVETEACH   = 8
    ENDTEACH    = 9
    PLAYTEACH   = 10
    DANCE       = 11
    FALLTOSTAND = 12
    STANDTOFALL = 13
    DANCE1      = 14
    DANCE2      = 15
    TEAR        = 16
    DEFAULT     = 17


# ─── Workmode Mapping ──────────────────────────────────────────────────────

MODE_NAMES = {
    0:  "使能模式",
    1:  "准备模式",
    2:  "走路模式",
    5:  "舞蹈模式",
    8:  "打招呼",
    9:  "握手",
    10: "欢呼",
    11: "开始示教",
    12: "结束示教",
    14: "保存示教1",
    23: "播放示教",
    26: "保护模式",
    27: "倒地起身",
    28: "起身倒地",
    29: "保存示教2",
    30: "失能模式",
    31: "舞蹈模式1",
    32: "舞蹈模式2",
    33: "擦眼泪动作",
}


# ─── Motor Name -> ID ──────────────────────────────────────────────────────

MOTOR_NAMES = {
    "arm_l1_joint": 0,   "arm_l2_joint": 1,   "arm_l3_joint": 2,
    "arm_l4_joint": 3,   "leg_l1_joint": 4,   "leg_l2_joint": 5,
    "leg_l3_joint": 6,   "leg_l4_joint": 7,   "leg_l5_joint": 8,
    "leg_l6_joint": 9,   "arm_r1_joint": 10,  "arm_r2_joint": 11,
    "arm_r3_joint": 12,  "arm_r4_joint": 13,  "leg_r1_joint": 14,
    "leg_r2_joint": 15,  "leg_r3_joint": 16,  "leg_r4_joint": 17,
    "leg_r5_joint": 18,  "leg_r6_joint": 19,  "waist_1_joint": 20,
}

# Reverse mapping
MOTOR_IDS = {v: k for k, v in MOTOR_NAMES.items()}


# ─── Controller ────────────────────────────────────────────────────────────

class BumiController:
    """High-level Bumi robot controller via DDS."""

    def __init__(self, config_file: str = None):
        """Create controller.

        Args:
            config_file: Path to dds.xml. Default: ./bumi_control/dds.xml or
                        use CYCLONEDDS_URI env var if set.
        """
        if config_file is None:
            # Find dds.xml relative to this file
            pkg_dir = os.path.dirname(os.path.abspath(__file__))
            config_file = os.path.join(pkg_dir, "dds.xml")

        if os.path.exists(config_file):
            os.environ["CYCLONEDDS_URI"] = f"file://{config_file}"

        self._participant = None
        self._cmd_writer = None
        self._status_reader = None
        self._cmd_topic = None
        self._status_topic = None

        self._running = False
        self._status_thread = None
        self._lock = threading.Lock()

        # Latest received status
        self._latest_status: StatusData = None
        self._status_callbacks = []

    # ── Init / Shutdown ─────────────────────────────────────────────────

    # DDS topic names discovered from robot's builtin topics
    STATUS_TOPIC = "Robot_Status_Topic"
    CMD_TOPIC = "Control_Cmd_Topic"
    SETMODE_TOPIC = "Control_Mode_Topic"

    def init(self, mode: int = 1) -> bool:
        """Initialize DDS connection. Returns True on success.

        Sends SetMode(mode) to tell robot which mode to enter:
          1 = HighController (prepare) — 只读状态，不控制电机
          2 = LowController  (walk)    — 电机控制
        """
        try:
            self._participant = DomainParticipant()

            qos = Qos(Policy.Reliability.Reliable(0))

            # Step 1: Create ALL topics FIRST (matching C++ SDK order)
            #   C++ DDSWrapper constructor creates all topics before SetMode
            mode_topic = Topic(
                self._participant, self.SETMODE_TOPIC, SetMode, qos=qos
            )
            mode_writer = DataWriter(self._participant, mode_topic)

            self._cmd_topic = Topic(
                self._participant, self.CMD_TOPIC, ControlCmd, qos=qos
            )
            self._cmd_writer = DataWriter(self._participant, self._cmd_topic)

            self._status_topic = Topic(
                self._participant, self.STATUS_TOPIC, StatusData, qos=qos
            )
            self._status_reader = DataReader(
                self._participant, self._status_topic
            )

            time.sleep(0.5)  # let DDS discovery complete

            # Step 2: NOW send SetMode (after all topics are discovered)
            print(f"[Bumi] Sending SetMode(mode={mode})...")
            set_mode = SetMode()
            set_mode.mode = mode
            mode_writer.write(set_mode)
            time.sleep(0.5)  # wait for robot to process and discover our writers

            # Step 3: Start status reader thread
            self._running = True
            self._status_thread = threading.Thread(
                target=self._read_status_loop, daemon=True
            )
            self._status_thread.start()

            print("[Bumi] DDS connected. Waiting for robot status...")
            return True

        except Exception as e:
            print(f"[Bumi] Init failed: {e}")
            return False

    def shutdown(self):
        """Close DDS connection."""
        self._running = False
        if self._status_thread:
            self._status_thread.join(timeout=2.0)
        self._participant = None
        self._cmd_writer = None
        self._status_reader = None

    # ── Status Reading ──────────────────────────────────────────────────

    def _read_status_loop(self):
        """Background thread reading robot status."""
        while self._running:
            try:
                samples = self._status_reader.take(1) if self._status_reader else []
                for sample in samples:
                    with self._lock:
                        self._latest_status = sample
                    for cb in self._status_callbacks:
                        try:
                            cb(sample)
                        except Exception:
                            pass
            except Exception:
                pass
            time.sleep(0.002)  # 500Hz-ish

    def on_status(self, callback):
        """Register callback(StatusData) for incoming status."""
        self._status_callbacks.append(callback)

    @property
    def status(self) -> StatusData:
        """Get latest robot status."""
        with self._lock:
            return self._latest_status

    # ── Command Sending ─────────────────────────────────────────────────

    def publish_cmd(self, x: float = 0.0, y: float = 0.0, z: float = 0.0,
                    action: Action = Action.DEFAULT, index: int = 0):
        """Send a control command. Matches GitHub SDK v3.1.0 signature.

        Args:
            x:  Forward/backward [-1, 1], >0 forward  (left stick X)
            y:  Unused, always 0 (per example_high.cpp)
            z:  Turn left/right [-1, 1], >0 left       (right stick Y)
            action: ControlCmd enum value
            index: Teach file index
        """
        if not self._cmd_writer:
            print("[Bumi] Not initialized!")
            return

        cmd = ControlCmd()
        # x=ver, z=hor; pack_cmd_axes follows BUMI_CMD_AXES (2=old firmware, 3=SDK 3.1.0)
        cmd.axes = pack_cmd_axes(ver=float(x), hor=float(z))
        cmd.action = int(action)
        cmd.data = uint16(index)
        self._cmd_writer.write(cmd)

    # Backward-compatible alias
    def send_cmd(self, **kwargs):
        """Deprecated alias for publish_cmd. Accepts ver= and hor= for compatibility."""
        if 'ver' in kwargs or 'hor' in kwargs:
            kwargs.setdefault('x', kwargs.pop('ver', 0.0))
            kwargs.setdefault('z', kwargs.pop('hor', 0.0))
        self.publish_cmd(**kwargs)

    # ── Convenience Methods ──────────────────────────────────────────────

    def enable(self):
        """Enter enabled mode (motors powered)."""
        self.send_cmd(action=Action.START)
        time.sleep(0.1)
        mode = self.get_mode()
        print(f"[Bumi] Enable → mode={mode} ({MODE_NAMES.get(mode, '?')})")

    def disable(self):
        """Enter disabled mode (motors off)."""
        # Send START when already enabled → disables
        self.send_cmd(action=Action.START)

    def switch(self):
        """Enter prepare/standby mode."""
        self.send_cmd(action=Action.SWITCH)
        time.sleep(0.1)

    def walk(self, speed: float = 0.3, turn: float = 0.0):
        """Walk. speed: forward speed, turn: rotation."""
        self.send_cmd(ver=speed, hor=turn, action=Action.WALK)

    def stop(self):
        """Stop moving."""
        self.send_cmd(action=Action.DEFAULT)

    def stand_up(self):
        """Stand up from ground."""
        self.send_cmd(action=Action.FALLTOSTAND)

    def sit_down(self):
        """Sit down to ground."""
        self.send_cmd(action=Action.STANDTOFALL)

    def cheer(self):
        """Do cheer motion."""
        self.send_cmd(action=Action.CHEER)

    def shake(self):
        """Do handshake motion."""
        self.send_cmd(action=Action.SHAKE)

    def wave(self):
        """Wave hand."""
        self.send_cmd(action=Action.SWING)

    def dance(self, variant: int = 0):
        """Dance! variant: 0=主舞, 1=舞2, 2=舞3."""
        acts = [Action.DANCE, Action.DANCE1, Action.DANCE2]
        self.send_cmd(action=acts[min(variant, 2)])

    def tear(self):
        """Wipe tears motion."""
        self.send_cmd(action=Action.TEAR)

    def start_teach(self):
        """Start recording a teach sequence."""
        self.send_cmd(action=Action.STARTTEACH)

    def save_teach(self, file_index: int = 1):
        """Save recorded teach sequence."""
        self.send_cmd(action=Action.SAVETEACH, index=file_index)

    def play_teach(self, file_index: int = 1):
        """Play back a saved teach sequence."""
        self.send_cmd(action=Action.PLAYTEACH, index=file_index)

    # ── State Queries ───────────────────────────────────────────────────

    def get_mode(self) -> int:
        """Get current robot workmode."""
        s = self.status
        return s.workmode if s else -1

    def get_joint_state(self) -> list:
        """Get 21 motor states as list of dicts."""
        s = self.status
        if not s or not s.motorstatearray.motorstates:
            return []
        return [
            {
                "id": m.motor_id,
                "name": MOTOR_IDS.get(m.motor_id, f"motor_{m.motor_id}"),
                "pos": m.pos,
                "vel": m.vel,
                "tau": m.tau,
                "temp": m.temperature,
                "error": m.error,
            }
            for m in s.motorstatearray.motorstates
        ]

    def get_battery(self) -> dict:
        """Get battery info."""
        s = self.status
        if not s:
            return {}
        b = s.bmsdata
        return {
            "soc": b.battery_soc,
            "temp": b.battery_temp,
            "alarm": b.battery_alarm,
            "soh": b.battery_soh,
        }

    def get_imu(self) -> dict:
        """Get IMU data."""
        s = self.status
        if not s:
            return {}
        i = s.imudata
        return {
            "ori": list(i.ori),
            "angular_vel": list(i.angular_vel),
            "linear_acc": list(i.linear_acc),
        }

    # ── Print Status ────────────────────────────────────────────────────

    def print_status(self):
        """Print current robot status."""
        s = self.status
        if not s:
            print("No status received yet. Is the robot on and connected?")
            return

        mode = MODE_NAMES.get(s.workmode, f"未知({s.workmode})")
        b = s.bmsdata
        imu = s.imudata

        print(f"╔══ Bumi Status ═══════════════════")
        print(f"║ Mode:    {mode}")
        print(f"║ Battery: {b.battery_soc}% SOC, {b.battery_temp}°C")
        print(f"║ IMU ori: w={imu.ori[0]:.3f} x={imu.ori[1]:.3f} y={imu.ori[2]:.3f} z={imu.ori[3]:.3f}")
        print(f"║ Accel:   x={imu.linear_acc[0]:.2f} y={imu.linear_acc[1]:.2f} z={imu.linear_acc[2]:.2f}")
        motors = s.motorstatearray.motorstates
        if motors:
            print(f"║ Motors:  {len(motors)} joints reporting")
            for m in motors[:3]:
                print(f"║   [{m.motor_id}] pos={m.pos:.2f} vel={m.vel:.2f} tau={m.tau:.2f}")
            if len(motors) > 3:
                print(f"║   ... and {len(motors)-3} more")
        print(f"╚═══════════════════════════════════")
