#!/usr/bin/env python3
"""BumiServer entry — High bridge (classroom + teach).

PC:  python scripts/bumi_server.py
UI:  http://127.0.0.1:9550    Teach: /teach
"""
from __future__ import annotations

import os
import sys

# Repo root on sys.path for `bumi_server_high` and `bumi_control`
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from bumi_server_high.main import main

if __name__ == "__main__":
    main()
