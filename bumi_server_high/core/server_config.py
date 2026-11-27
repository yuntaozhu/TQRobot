"""Load High bridge server_config.yaml (no PyYAML dependency)."""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

from bumi_server_high.core.paths import PROJECT_DIR, _HIGH_ROOT

_CONFIG_CACHE: Optional[Dict[str, Any]] = None


def config_path() -> str:
    for cand in (
        os.path.join(PROJECT_DIR, "bumi_server_high", "configs", "server_config.yaml"),
        os.path.join(_HIGH_ROOT, "configs", "server_config.yaml"),
    ):
        if os.path.isfile(cand):
            return cand
    return os.path.join(_HIGH_ROOT, "configs", "server_config.yaml")


def _parse_scalar(raw: str) -> Any:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
        return s[1:-1]
    low = s.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    try:
        if "." in s:
            return float(s)
        return int(s)
    except ValueError:
        return s


def load_server_config(force: bool = False) -> Dict[str, Any]:
    """Minimal YAML subset: `key: value` lines (comments allowed)."""
    global _CONFIG_CACHE
    if _CONFIG_CACHE is not None and not force:
        return _CONFIG_CACHE
    path = config_path()
    out: Dict[str, Any] = {
        "mode": "real_high",
        "port": 9550,
        "ignore_leg_gate": False,
        "python_runtime": "3.11",
        "motor_temp_warn": 75,
        "batt_warn": 20,
        "batt_hard": 18,
        "hw_block_stand": True,
        "require_end_before_save": True,
        "treat_0x01_as_fault": False,
    }
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line or ":" not in line:
                    continue
                key, _, rest = line.partition(":")
                key = key.strip()
                if not key:
                    continue
                out[key] = _parse_scalar(rest)
    except FileNotFoundError:
        pass
    except OSError:
        pass
    _CONFIG_CACHE = out
    return out


def apply_config_env() -> Dict[str, Any]:
    """Fill unset env vars from yaml. Env always wins when already set."""
    cfg = load_server_config()
    if not os.environ.get("BUMI_IGNORE_LEG_GATE", "").strip():
        os.environ["BUMI_IGNORE_LEG_GATE"] = (
            "1" if bool(cfg.get("ignore_leg_gate", False)) else "0"
        )
    if not os.environ.get("BUMI_HW_BLOCK_STAND", "").strip():
        os.environ["BUMI_HW_BLOCK_STAND"] = (
            "1" if bool(cfg.get("hw_block_stand", True)) else "0"
        )
    if not os.environ.get("BUMI_TREAT_0X01_AS_FAULT", "").strip():
        os.environ["BUMI_TREAT_0X01_AS_FAULT"] = (
            "1" if bool(cfg.get("treat_0x01_as_fault", False)) else "0"
        )
    return cfg
