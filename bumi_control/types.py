"""
Bumi DDS Type Definitions

These Python dataclass types mirror the C++ IDL definitions from noetix_sdk_bumi.
The typename strings must exactly match the C++ type names for DDS discovery.

ControlCmd wire layout depends on robot firmware:
  BUMI_CMD_AXES=3  GitHub SDK v3.1.0  axes[3]
  BUMI_CMD_AXES=2  older firmware     axes[2] = [hor, ver]
  BUMI_CMD_PACK=
    x0z  SDK wiki [ver, 0, hor]
    z0x  field yaw-first [hor, 0, ver]
    hy0  classroom Pad [hor, ver, 0]  (yaw on axes[0], forward on axes[1])
tanqiBot classroom spawn defaults BUMI_CMD_PACK=hy0.
tanqiBot2 (old firmware) sets BUMI_CMD_AXES=2 before starting BumiServer.
"""

import os
from dataclasses import dataclass, field
from cyclonedds.idl import IdlStruct
from cyclonedds.idl.types import array, sequence, float64, int32, uint32, int64, uint16


def cmd_axes_len() -> int:
    raw = os.environ.get("BUMI_CMD_AXES", "3").strip()
    return 2 if raw == "2" else 3


def pack_cmd_axes(ver: float = 0.0, hor: float = 0.0):
    """Pack ver/hor into the firmware-specific axes array."""
    if cmd_axes_len() == 2:
        return [float(hor), float(ver)]
    # x0z = SDK [ver, 0, hor]; z0x = [hor, 0, ver]; hy0 = [hor, ver, 0]
    pack = os.environ.get("BUMI_CMD_PACK", "hy0").strip().lower()
    if pack in ("hy0", "hor_ver0", "y_mid"):
        return [float(hor), float(ver), 0.0]
    if pack in ("z0x", "hor_ver", "swap"):
        return [float(hor), 0.0, float(ver)]
    return [float(ver), 0.0, float(hor)]


# ─── High-Level Control Command ───────────────────────────────────────────
# Same IDL typename; field layout must match the robot or CmdWriter stays unmatched.

if cmd_axes_len() == 2:

    @dataclass
    class ControlCmd(IdlStruct, typename="RobotControlCmd::ControlCmd"):
        """Old firmware: std::array<double, 2> axes_ = [hor, ver]."""
        axes: array[float64, 2] = field(default_factory=lambda: [0.0, 0.0])
        action: int32 = 0
        data: uint16 = 0

else:

    @dataclass
    class ControlCmd(IdlStruct, typename="RobotControlCmd::ControlCmd"):
        """GitHub SDK v3.1.0: std::array<double, 3> axes_ = [x/ver, y, z/hor]."""
        axes: array[float64, 3] = field(default_factory=lambda: [0.0, 0.0, 0.0])
        action: int32 = 0
        data: uint16 = 0


# ─── Robot Status (received from robot) ───────────────────────────────────

@dataclass
class ImuData(IdlStruct, typename="RobotStatus::ImuData"):
    """IMU sensor data."""
    ori: array[float64, 4] = field(default_factory=lambda: [0.0]*4)
    ori_cov: array[float64, 9] = field(default_factory=lambda: [0.0]*9)
    angular_vel: array[float64, 3] = field(default_factory=lambda: [0.0]*3)
    angular_vel_cov: array[float64, 9] = field(default_factory=lambda: [0.0]*9)
    linear_acc: array[float64, 3] = field(default_factory=lambda: [0.0]*3)
    linear_acc_cov: array[float64, 9] = field(default_factory=lambda: [0.0]*9)


@dataclass
class JoyData(IdlStruct, typename="RobotStatus::JoyData"):
    """Gamepad data."""
    axes: array[float64, 2] = field(default_factory=lambda: [0.0, 0.0])
    button: array[int32, 14] = field(default_factory=lambda: [0]*14)


@dataclass
class MotorState(IdlStruct, typename="RobotStatus::MotorState"):
    """Single motor state."""
    pos: float64 = 0.0
    vel: float64 = 0.0
    tau: float64 = 0.0
    motor_id: uint16 = 0
    error: uint16 = 0
    temperature: int32 = 0


@dataclass
class BmsState(IdlStruct, typename="RobotStatus::BmsState"):
    """Battery management state."""
    battery_temp: uint16 = 0
    battery_alarm: uint16 = 0
    battery_soc: uint16 = 0
    battery_soh: uint16 = 0


@dataclass
class MotorStateArray(IdlStruct, typename="RobotStatus::MotorStateArray"):
    """Array of 21 motor states with timestamp."""
    motorstates: sequence[MotorState, 21] = field(default_factory=list)
    timestamp: int64 = 0


@dataclass
class StatusData(IdlStruct, typename="RobotStatus::StatusData"):
    """Complete robot status packet (received at 500Hz)."""
    imudata: ImuData = field(default_factory=ImuData)
    joydata: JoyData = field(default_factory=JoyData)
    bmsdata: BmsState = field(default_factory=BmsState)
    workmode: uint16 = 0
    motorstatearray: MotorStateArray = field(default_factory=MotorStateArray)


# ─── Set Mode Command ────────────────────────────────────────────────────

@dataclass
class SetMode(IdlStruct, typename="RobotSetMode::SetMode"):
    """Set robot work mode. Sent before subscribing to Status.

    HighController uses mode=1 (prepare)
    LowController uses mode=2 (walk/standby)
    """
    mode: uint16 = 0


# ─── Low-Level Motor Command (EDU only) ────────────────────────────────────

@dataclass
class MotorCmd(IdlStruct, typename="RobotMotorCmd::MotorCmd"):
    """Single motor command (LowController only)."""
    pos: float64 = 0.0
    vel: float64 = 0.0
    tau: float64 = 0.0
    kp: float64 = 0.0
    kd: float64 = 0.0
    motor_id: uint16 = 0


@dataclass
class MotorCmdArray(IdlStruct, typename="RobotMotorCmd::MotorCmdArray"):
    """Array of 21 motor commands (LowController only)."""
    motorcmds: sequence[MotorCmd, 21] = field(default_factory=list)
    timestamp: int64 = 0
