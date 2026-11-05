"""Load teach/home HTML from static files (source or frozen)."""
from __future__ import annotations

import os
import sys

_cache: dict[str, tuple[float, str]] = {}


def _static_dir() -> str:
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        return os.path.join(base, "bumi_server_high", "teach", "static")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


def load_html(name: str) -> str:
    path = os.path.join(_static_dir(), name)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = -1.0
    hit = _cache.get(name)
    if hit and hit[0] == mtime:
        return hit[1]
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    _cache[name] = (mtime, text)
    return text


def get_home_html() -> str:
    return load_html("home.html")


def get_teach_html() -> str:
    return load_html("teach_workbench.html")
