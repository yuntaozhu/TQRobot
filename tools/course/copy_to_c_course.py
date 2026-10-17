#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Copy F:\\tqcourse books into C:\\course\\第一册 etc. Prefer voice from F:\\课件 when present."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

SRC = Path(r"F:\tqcourse")
VOICE_REF = Path(r"F:\课件")
DST = Path(r"C:\course")

BOOK_MAP = {
    "1册": "第一册",
    "3册": "第三册",
    "5册": "第五册",
    "7册": "第七册",
}


def merge_voice(src_lesson: Path, dst_lesson: Path, book_key: str) -> None:
    """If F:\\课件 has richer voice pack, overlay it."""
    ref_book = VOICE_REF / book_key
    if not ref_book.is_dir():
        return
    ref_lesson = ref_book / src_lesson.name
    if not ref_lesson.is_dir():
        return
    ref_voice = ref_lesson / "resource" / "voice"
    ref_cv = ref_lesson / "coursevoice.json"
    if ref_cv.is_file():
        shutil.copy2(ref_cv, dst_lesson / "coursevoice.json")
    if ref_voice.is_dir():
        dst_v = dst_lesson / "resource" / "voice"
        if dst_v.exists():
            shutil.rmtree(dst_v)
        shutil.copytree(ref_voice, dst_v)


def copy_lesson(src: Path, dst: Path, book_key: str) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns("*.doc", "*.docx", "~$*", "*.zip"),
    )
    merge_voice(src, dst, book_key)


def main() -> int:
    if not SRC.is_dir():
        print(f"SRC missing: {SRC}", file=sys.stderr)
        return 1
    DST.mkdir(parents=True, exist_ok=True)
    total = 0
    for src_name, dst_name in BOOK_MAP.items():
        src_book = SRC / src_name
        if not src_book.is_dir():
            # also try 第1册 style
            alt = SRC / f"第{src_name}"
            src_book = alt if alt.is_dir() else src_book
        if not src_book.is_dir():
            print(f"skip missing {src_name}")
            continue
        dst_book = DST / dst_name
        dst_book.mkdir(parents=True, exist_ok=True)
        n = 0
        for lesson in sorted(src_book.iterdir()):
            if not lesson.is_dir():
                continue
            copy_lesson(lesson, dst_book / lesson.name, src_name)
            n += 1
            total += 1
            print(f"OK {dst_name}/{lesson.name}")
        print(f"book {dst_name}: {n} lessons")
    print(f"Done total={total} -> {DST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
