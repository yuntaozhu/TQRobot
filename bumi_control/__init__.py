"""
Bumi Control - Python DDS controller for Noetix Bumi humanoid robot.

No C++ SDK compilation needed. Uses CycloneDDS Python bindings
with dynamic type discovery to communicate directly with the
robot's motion control board.

Quick start:
    from bumi_control import BumiController

    robot = BumiController()
    robot.init()
    robot.enable()
    robot.wave()
    robot.print_status()
"""

from .controller import BumiController, Action, MODE_NAMES, MOTOR_NAMES, MOTOR_IDS
from .types import ControlCmd, StatusData, MotorState, SetMode, cmd_axes_len, pack_cmd_axes

__version__ = "0.1.0"
__all__ = [
    "BumiController",
    "Action",
    "MODE_NAMES",
    "MOTOR_NAMES",
    "MOTOR_IDS",
    "ControlCmd",
    "StatusData",
    "MotorState",
    "SetMode",
    "cmd_axes_len",
    "pack_cmd_axes",
]
