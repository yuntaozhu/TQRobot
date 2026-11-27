"""Wait until High bridge DDS is healthy enough for teach."""
from __future__ import annotations

import json
import sys
import time
import urllib.request

BASE = "http://127.0.0.1:9550"


def main() -> int:
    for i in range(40):
        try:
            s = json.load(urllib.request.urlopen(BASE + "/api/state", timeout=5))
        except Exception as e:
            print(f"try {i} api-err {e}")
            time.sleep(3)
            continue
        h = s.get("health") or {}
        readers = int(s.get("cmd_readers") or 0)
        ok = bool(s.get("connected")) and readers >= 1 and bool(h.get("ok"))
        print(
            f"try {i} conn={s.get('connected')} readers={readers} "
            f"health_ok={h.get('ok')} mode={s.get('mode')} pose={s.get('pose')} "
            f"age={h.get('age_status_sec')}"
        )
        if ok:
            print("READY")
            return 0
        time.sleep(3)
    print("NOT_READY")
    return 1


if __name__ == "__main__":
    sys.exit(main())
