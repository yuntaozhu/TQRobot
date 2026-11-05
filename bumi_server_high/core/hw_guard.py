"""Hardware health warnings (motor temp / battery) — pure helpers, no DDS."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

# Defaults (overridable via server_config.yaml / env)
MOTOR_TEMP_WARN = 75
BATT_WARN = 20
BATT_HARD = 18


def evaluate_hw_warn(
    *,
    hot: Sequence[Tuple[int, float]],
    battery: int,
    leg_errors: int = 0,
    temp_warn: float = MOTOR_TEMP_WARN,
    batt_warn: int = BATT_WARN,
    batt_hard: int = BATT_HARD,
) -> Dict[str, Any]:
    """Build a UI/API-friendly hardware warning payload.

    ``hot`` is a list of ``(motor_id, temp_c)`` already filtered (e.g. temp>=70).
    """
    hot_list = [(int(i), float(t)) for i, t in hot]
    max_temp = max((t for _, t in hot_list), default=0.0)
    hottest = sorted(hot_list, key=lambda x: -x[1])[:5]
    over_temp = [(i, t) for i, t in hot_list if t >= temp_warn]

    level = "ok"
    lines: List[str] = []

    if over_temp:
        level = "critical" if max_temp >= temp_warn + 5 else "warn"
        ids = ",".join(str(i) for i, _ in over_temp[:4])
        more = "…" if len(over_temp) > 4 else ""
        lines.append(
            f"关节过热：#{ids}{more} 最高 {max_temp:.0f}°C（阈值 {temp_warn:.0f}°C）"
        )

    batt = int(battery)
    if batt <= batt_hard:
        level = "critical"
        lines.append(f"电量危急：{batt}%（≤{batt_hard}%），起身/切换易欠压拒收")
    elif batt <= batt_warn:
        if level == "ok":
            level = "warn"
        lines.append(f"电量偏低：{batt}%（≤{batt_warn}%），注意防摔/充电")

    if leg_errors >= 10:
        if level == "ok":
            level = "warn"
        lines.append(f"腿错 {leg_errors}/13（固件可能拒绝模式切换）")

    headline = ""
    if lines:
        headline = "【硬件拦截预警】" + " / ".join(lines)

    return {
        "active": level != "ok",
        "level": level,
        "headline": headline,
        "lines": lines,
        "max_temp": round(max_temp, 1),
        "hot": [{"id": i, "temp": round(t, 1)} for i, t in hottest],
        "battery": batt,
        "leg_errors": int(leg_errors),
        "thresholds": {
            "motor_temp_warn": float(temp_warn),
            "batt_warn": int(batt_warn),
            "batt_hard": int(batt_hard),
        },
    }


def hw_block_stand_enabled() -> bool:
    """Optional hard-block stand when critical hw warn (default off = warn-only)."""
    import os

    raw = os.environ.get("BUMI_HW_BLOCK_STAND", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    try:
        from bumi_server_high.core.server_config import load_server_config

        return bool(load_server_config().get("hw_block_stand", False))
    except Exception:
        return False


def hw_thresholds() -> Tuple[float, int, int]:
    """Return (temp_warn, batt_warn, batt_hard) from config/env."""
    import os

    temp = MOTOR_TEMP_WARN
    bw = BATT_WARN
    bh = BATT_HARD
    try:
        from bumi_server_high.core.server_config import load_server_config

        cfg = load_server_config()
        temp = float(cfg.get("motor_temp_warn", temp))
        bw = int(cfg.get("batt_warn", bw))
        bh = int(cfg.get("batt_hard", bh))
    except Exception:
        pass
    if os.environ.get("BUMI_MOTOR_TEMP_WARN", "").strip():
        try:
            temp = float(os.environ["BUMI_MOTOR_TEMP_WARN"])
        except ValueError:
            pass
    if os.environ.get("BUMI_BATT_WARN", "").strip():
        try:
            bw = int(os.environ["BUMI_BATT_WARN"])
        except ValueError:
            pass
    if os.environ.get("BUMI_BATT_HARD", "").strip():
        try:
            bh = int(os.environ["BUMI_BATT_HARD"])
        except ValueError:
            pass
    return temp, bw, bh
