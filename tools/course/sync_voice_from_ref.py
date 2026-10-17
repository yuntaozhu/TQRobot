#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Copy Doubao voice pack from F:\\课件 reference into F:\\tqcourse + tanqibot/public."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

REF = Path(r"F:\课件\1册\第1册第09课望远镜")
TGT = Path(r"F:\tqcourse\1册\第1册第09课望远镜")
PUB = Path(r"d:\bumi\bumi\tanqibot\public\tqcourse\1\09")


def main() -> int:
    if not REF.is_dir():
        print(f"REF missing: {REF}", file=sys.stderr)
        return 1
    if not (REF / "coursevoice.json").is_file():
        print("REF coursevoice.json missing", file=sys.stderr)
        return 1
    src_v = REF / "resource" / "voice"
    if not src_v.is_dir():
        print("REF voice dir missing", file=sys.stderr)
        return 1

    TGT.mkdir(parents=True, exist_ok=True)
    (TGT / "resource").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REF / "coursevoice.json", TGT / "coursevoice.json")
    dst_v = TGT / "resource" / "voice"
    if dst_v.exists():
        shutil.rmtree(dst_v)
    shutil.copytree(src_v, dst_v)
    print(f"tgt mp3={len(list(dst_v.glob('*.mp3')))}")

    PUB.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TGT / "coursevoice.json", PUB / "coursevoice.json")
    if (TGT / "courserobot.json").is_file():
        shutil.copy2(TGT / "courserobot.json", PUB / "courserobot.json")
    pub_v = PUB / "resource" / "voice"
    if pub_v.exists():
        shutil.rmtree(pub_v)
    pub_v.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(dst_v, pub_v)
    for p in (TGT / "resource").iterdir():
        if p.name == "voice" or not p.is_file():
            continue
        d = PUB / "resource" / p.name
        if not d.exists():
            shutil.copy2(p, d)

    cv = json.loads((PUB / "coursevoice.json").read_text(encoding="utf-8"))
    missing = 0
    for pg in cv.get("pages") or []:
        for s in pg.get("segments") or []:
            f = s.get("file")
            if f and not (PUB / f).is_file():
                missing += 1
                print("missing", f)
    print(
        f"pub engine={cv.get('engine')} pages={len(cv.get('pages') or [])} "
        f"mp3={len(list(pub_v.glob('*.mp3')))} missing={missing}"
    )
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
