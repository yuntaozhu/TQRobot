"""HighController action table and DDS topic names."""
from __future__ import annotations

import os

# Mirror bumi_control.controller.MODE_NAMES — kept here so mode-op unit tests
# can import dds_high_mode without CycloneDDS.
MODE_NAMES = {
    0: "使能模式",
    1: "准备模式",
    2: "走路模式",
    5: "舞蹈模式",
    8: "打招呼",
    9: "握手",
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


def cmd_axes_len() -> int:
    raw = os.environ.get("BUMI_CMD_AXES", "3").strip()
    return 2 if raw == "2" else 3


def pack_cmd_axes(ver: float = 0.0, hor: float = 0.0):
    """Pack ver/hor into firmware axes (same rules as bumi_control.types)."""
    if cmd_axes_len() == 2:
        return [float(hor), float(ver)]
    pack = os.environ.get("BUMI_CMD_PACK", "hy0").strip().lower()
    if pack in ("hy0", "hor_ver0", "y_mid"):
        return [float(hor), float(ver), 0.0]
    if pack in ("z0x", "hor_ver", "swap"):
        return [float(hor), 0.0, float(ver)]
    return [float(ver), 0.0, float(hor)]


def ignore_leg_gate() -> bool:
    """Skip leg_err>=10 hard blocks for stand / teach_ready / startteach.

    Precedence:
      1. Env ``BUMI_IGNORE_LEG_GATE`` if set (1/true/yes/on or 0/false/no/off)
      2. ``configs/server_config.yaml`` key ``ignore_leg_gate`` (default false, Step4)
    Temporary open: ``POST /api/safety_bypass`` (audited).
    ``playteach`` is never hard-blocked by leg faults (classroom playback).
    """
    raw = os.environ.get("BUMI_IGNORE_LEG_GATE", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    try:
        from bumi_server_high.core.server_config import load_server_config

        return bool(load_server_config().get("ignore_leg_gate", False))
    except Exception:
        return False


ACTIONS = {
    0:  {"id": "walk",        "name": "走路",     "icon": "🚶", "cat": "motion", "danger": True,
         "ver": True, "hor": True,  "desc": "机器人走路, 用速度/转向控制"},
    1:  {"id": "swing",       "name": "挥手",     "icon": "👋", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "出厂预设挥手动作"},
    2:  {"id": "shake",       "name": "握手",     "icon": "🤝", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "出厂预设握手动作"},
    3:  {"id": "cheer",       "name": "欢呼",     "icon": "🎉", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "出厂预设欢呼动作"},
    4:  {"id": "run",         "name": "跑步",     "icon": "🏃", "cat": "motion", "danger": True,
         "ver": True, "hor": True,  "desc": "预留模式 (可能不可用)"},
    5:  {"id": "start",       "name": "使能",     "icon": "🔌", "cat": "system", "danger": False,
         "ver": False, "hor": False, "desc": "toggle 使能/失能 (30↔0)"},
    6:  {"id": "switch",      "name": "准备",     "icon": "🔧", "cat": "system", "danger": False,
         "ver": False, "hor": False, "desc": "进入准备模式 (0→1)"},
    7:  {"id": "startteach",  "name": "开始示教", "icon": "🎬", "cat": "teach",  "danger": True,
         "ver": True, "hor": True,  "desc": "开始录制示教动作 → workmode 11"},
    8:  {"id": "saveteach",   "name": "保存示教", "icon": "💾", "cat": "teach",  "danger": False,
         "ver": False, "hor": False, "desc": "保存示教到槽位, 需指定 index；应先 ENDTEACH(9)"},
    9:  {"id": "endteach",    "name": "结束示教", "icon": "⏹️", "cat": "teach",  "danger": False,
         "ver": False, "hor": False, "desc": "结束录制 → workmode 12（或离开 11）；保存前必经"},
    10: {"id": "playteach",   "name": "播放示教",  "icon": "▶️", "cat": "teach",  "danger": True,
         "ver": True, "hor": True,  "desc": "播放已保存的示教动作 → workmode 23"},

    11: {"id": "dance",       "name": "舞蹈1",    "icon": "💃", "cat": "preset", "danger": True,
         "ver": True, "hor": False, "desc": "舞蹈模式 1"},
    12: {"id": "falltostand", "name": "起身",     "icon": "🦵", "cat": "motion", "danger": True,
         "ver": False, "hor": False, "desc": "从躺姿站起来 ⚠️需平坦地面"},
    13: {"id": "standtofall", "name": "躺下",     "icon": "🛌", "cat": "motion", "danger": True,
         "ver": False, "hor": False, "desc": "从站姿躺下"},
    14: {"id": "dance1",      "name": "舞蹈2",    "icon": "🕺", "cat": "preset", "danger": True,
         "ver": True, "hor": False, "desc": "舞蹈模式 2"},
    15: {"id": "dance2",      "name": "舞蹈3",    "icon": "💃", "cat": "preset", "danger": True,
         "ver": True, "hor": False, "desc": "舞蹈模式 3"},
    16: {"id": "tear",        "name": "擦眼泪",   "icon": "😢", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "擦眼泪预设动作"},
    17: {"id": "default",     "name": "停止",     "icon": "🛑", "cat": "system", "danger": False,
         "ver": False, "hor": False, "desc": "空指令/安全停止"},
}



# Teach ControlCmd.action ids — Action ≠ WorkMode (11/12/23 are modes).
TEACH_ACTIONS = frozenset({"startteach", "endteach", "saveteach", "playteach"})
TEACH_ACTION_IDS = frozenset({7, 8, 9, 10})

STATUS_TOPIC = "Robot_Status_Topic"
CMD_TOPIC = "Control_Cmd_Topic"
SETMODE_TOPIC = "Control_Mode_Topic"

