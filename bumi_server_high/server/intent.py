"""Text intent parsing."""
from __future__ import annotations

import re


def parse_intent(text: str):
    """Full intent parser covering all 18 actions."""
    t = text.lower().replace(" ", "")
    # Preset motions
    if any(w in t for w in ["挥手", "招手", "wave", "摆手", "再见"]):
        return ("swing", 1, 0.3, 0.0, "挥手 👋")
    if any(w in t for w in ["握手", "shakehand", "shake"]):
        return ("shake", 2, 0.3, 0.0, "握手 🤝")
    if any(w in t for w in ["欢呼", "庆祝", "cheer", "雀跃"]):
        return ("cheer", 3, 0.3, 0.0, "欢呼 🎉")
    if any(w in t for w in ["擦眼泪", "擦泪", "抹眼泪", "tear", "哭"]):
        return ("tear", 16, 0.3, 0.0, "擦眼泪 😢")
    # Dance
    if any(w in t for w in ["舞蹈3", "舞3", "dance2", "跳第三个"]):
        return ("dance2", 15, 0.3, 0.0, "舞蹈3 💃")
    if any(w in t for w in ["舞蹈2", "舞2", "dance1", "跳第二个"]):
        return ("dance1", 14, 0.3, 0.0, "舞蹈2 🕺")
    if any(w in t for w in ["舞蹈", "跳舞", "dance", "蹦迪"]):
        return ("dance", 11, 0.3, 0.0, "舞蹈1 💃")
    # Standing/lying
    if any(w in t for w in ["起身", "站起来", "起立", "stand", "站立", "站起"]):
        return ("falltostand", 12, 0.0, 0.0, "起身 🦵")
    if any(w in t for w in ["躺下", "坐下", "sit", "sitdown", "卧倒", "趴下", "蹲下", "standtofall"]):
        return ("standtofall", 13, 0.0, 0.0, "躺下 🛌")
    # Walk
    if any(w in t for w in ["跑步", "run", "狂奔", "快跑"]):
        match = re.search(r'[-]?\d+\.?\d*', t)
        spd = float(match.group()) if match else 0.5
        return ("walk", 0, min(abs(spd), 1.0), 0.0, f"走路 speed={spd} 🚶")
    if any(w in t for w in ["走", "walk", "前进", "后退", "往前", "往后", "向前", "向后"]):
        match = re.search(r'[-]?\d+\.?\d*', t)
        spd = float(match.group()) if match else 0.2
        if any(w in t for w in ["后退", "往后", "向后"]): spd = -abs(spd)
        turn = 0.0
        if any(w in t for w in ["左转", "往左"]): turn = 0.5
        elif any(w in t for w in ["右转", "往右"]): turn = -0.5
        return ("walk", 0, spd, turn, f"走路 speed={spd} turn={turn} 🚶")
    # Teach phrases before bare 「停」— otherwise 「停止录制」→ default
    if any(w in t for w in ["播示教", "播放示教", "回放", "playteach", "重放"]):
        return ("playteach", 10, 0.3, 0.0, "播放示教 ▶️")
    if any(w in t for w in ["结束示教", "停止录制", "结束录制", "endteach", "停录"]):
        return ("endteach", 9, 0.0, 0.0, "结束示教 ⏹️")
    if any(w in t for w in ["开始示教", "startteach", "开始录制"]):
        return ("startteach", 7, 0.0, 0.0, "开始示教 🎬")
    if any(w in t for w in ["录制", "录像"]) and "停止" not in t and "结束" not in t:
        return ("startteach", 7, 0.0, 0.0, "开始示教 🎬")
    if any(w in t for w in ["保存示教", "saveteach", "存下来"]):
        return ("saveteach", 8, 0.0, 0.0, "保存示教 💾")
    # System
    if any(w in t for w in ["停", "stop", "halt", "静止", "不要动", "别动"]):
        return ("default", 17, 0.0, 0.0, "停止 🛑")
    if any(w in t for w in ["使能", "上电", "enable", "激活", "加电"]):
        return ("start", 5, 0.0, 0.0, "使能 🔌")
    if any(w in t for w in ["失能", "断电", "disable", "下电", "关闭"]):
        return ("start", 5, 0.0, 0.0, "失能 🔌 (START toggle)")
    if any(w in t for w in ["准备", "switch", "就绪", "预备", "standby"]):
        return ("switch", 6, 0.0, 0.0, "准备模式 🔧")
    return ("unknown", None, 0.0, 0.0, "未识别")


# ═══ Web UI (inline single-page app) ═════════════════════════════════════



