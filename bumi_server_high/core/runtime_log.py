"""Process log file path and ring export helpers."""
from __future__ import annotations

import os
import time
from datetime import datetime

from bumi_server_high.core.paths import DATA_DIR

LOG_DIR = os.path.join(DATA_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, f"bumi_server_{datetime.now():%Y%m%d_%H%M%S}.log")
LOG_RING_MAX = 3000  # in-memory ring for UI /api/log
LOG_EXPORT_MAX_BYTES = 8 * 1024 * 1024  # cap download/copy size
_BOOT_TS = time.time()


def _read_log_file_text(max_bytes: int = LOG_EXPORT_MAX_BYTES) -> tuple[str, dict]:
    """Read current LOG_FILE; if oversized, keep the tail. Returns (text, meta)."""
    meta = {
        "path": LOG_FILE,
        "exists": os.path.isfile(LOG_FILE),
        "bytes": 0,
        "truncated": False,
        "max_bytes": max_bytes,
    }
    if not meta["exists"]:
        return "", meta
    try:
        size = os.path.getsize(LOG_FILE)
        meta["bytes"] = size
        with open(LOG_FILE, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                raw = f.read()
                meta["truncated"] = True
                # drop partial first line
                nl = raw.find(b"\n")
                if nl >= 0:
                    raw = raw[nl + 1 :]
            else:
                raw = f.read()
        text = raw.decode("utf-8", errors="replace")
        return text, meta
    except Exception as e:
        meta["error"] = str(e)
        return "", meta


