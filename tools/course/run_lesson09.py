#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pipeline for book1 lesson 09 望远镜: doc→md→courserobot.json"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(r"F:\tqcourse")


def find_lesson09() -> Path:
    book1 = None
    for p in ROOT.iterdir():
        if p.is_dir() and "1" in p.name and "册" in p.name:
            # prefer exact 1册 not 11
            if p.name.startswith("1") or p.name.startswith("第1"):
                book1 = p
                break
    if book1 is None:
        # fallback: folder named like 1册
        for p in ROOT.iterdir():
            if p.is_dir() and p.name.replace("第", "").startswith("1"):
                book1 = p
                break
    if book1 is None:
        raise FileNotFoundError("book 1 folder not found")

    for lesson in book1.iterdir():
        if not lesson.is_dir():
            continue
        if "09" in lesson.name or "望远镜" in lesson.name:
            return lesson
    raise FileNotFoundError("lesson 09 not found")


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from doc_to_md import convert_lesson
    from generate_courserobot_json import build_courserobot, load_lesson_text
    import json

    lesson = find_lesson09()
    print("lesson:", lesson)
    convert_lesson(lesson, force=True)
    raw, source = load_lesson_text(lesson)
    course = build_courserobot(lesson, lesson.parent.name, raw)
    out = lesson / "courserobot.json"
    out.write_text(json.dumps(course, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"src={source} pages={len(course['pages'])} wrote {out}")
    for i, p in enumerate(course["pages"][:5]):
        bumi = p.get("bumi") or {}
        print(f"  [{i}] {p.get('type')} enter={bumi.get('onEnter')} text={ (p.get('text') or '')[:40]}")
    print("  ...")
    for i, p in enumerate(course["pages"]):
        if p.get("type") == "互动题页" or (p.get("bumi") or {}).get("onEnter"):
            if i >= 5:
                bumi = p.get("bumi") or {}
                print(f"  [{i}] {p.get('type')} enter={bumi.get('onEnter')} text={ (p.get('text') or '')[:40]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
