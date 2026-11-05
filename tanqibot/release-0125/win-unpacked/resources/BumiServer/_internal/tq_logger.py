#!/usr/bin/env python3
"""Shared file logger for BumiServer / course tools.

Prefer Pad course disk:  C:\\course\\logs\\
Fallback:                %APPDATA%\\tanqiBot\\logs\\  or ./logs
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime
from typing import Callable, Optional

_lock = threading.Lock()
_fp = None
_log_dir = None
_log_path = None
_extra: Optional[Callable[[str], None]] = None


def _writable_dir(path: str) -> bool:
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_probe")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def resolve_log_dir(prefer: Optional[str] = None) -> str:
    candidates = []
    if prefer:
        candidates.append(prefer)
    env = os.environ.get("TQ_LOG_DIR", "").strip()
    if env:
        candidates.append(env)
    if sys.platform == "win32":
        candidates.append(r"C:\course\logs")
        appdata = os.environ.get("APPDATA") or ""
        if appdata:
            candidates.append(os.path.join(appdata, "tanqiBot", "logs"))
        local = os.environ.get("LOCALAPPDATA") or ""
        if local:
            candidates.append(os.path.join(local, "tanqiBot", "logs"))
    candidates.append(os.path.join(os.getcwd(), "logs"))
    home = os.path.expanduser("~")
    if home:
        candidates.append(os.path.join(home, "tanqiBot", "logs"))

    for c in candidates:
        if c and _writable_dir(c):
            return c
    # last resort: temp
    import tempfile

    d = os.path.join(tempfile.gettempdir(), "tanqiBot-logs")
    os.makedirs(d, exist_ok=True)
    return d


def init_logger(name: str = "bumiserver", prefer_dir: Optional[str] = None, extra: Optional[Callable[[str], None]] = None) -> str:
    """Open daily log file. Returns absolute log path."""
    global _fp, _log_dir, _log_path, _extra
    with _lock:
        _extra = extra
        _log_dir = resolve_log_dir(prefer_dir)
        day = datetime.now().strftime("%Y%m%d")
        _log_path = os.path.join(_log_dir, f"{name}-{day}.log")
        if _fp:
            try:
                _fp.close()
            except Exception:
                pass
        _fp = open(_log_path, "a", encoding="utf-8", buffering=1)
        _fp.write(f"\n===== {name} start {datetime.now().isoformat(timespec='seconds')} =====\n")
        _fp.flush()
        return _log_path


def log_path() -> Optional[str]:
    return _log_path


def log_dir() -> Optional[str]:
    return _log_dir


def tq_log(msg: str, level: str = "INFO") -> None:
    t = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    line = f"[{t}] [{level}] {msg}"
    with _lock:
        if _fp:
            try:
                _fp.write(line + "\n")
                _fp.flush()
            except Exception:
                pass
        extra = _extra
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "utf-8"
        safe = line.encode(enc, errors="replace").decode(enc, errors="replace")
        try:
            print(safe, flush=True)
        except Exception:
            pass
    if extra:
        try:
            extra(line)
        except Exception:
            pass
