#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Convert a lesson .doc/.docx to .md via Word COM (preserves @ markers)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def extract_doc_text(doc_path: Path) -> str:
    import win32com.client  # type: ignore

    word = win32com.client.Dispatch("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    try:
        doc = word.Documents.Open(str(doc_path.resolve()), False, True)
        try:
            return doc.Content.Text or ""
        finally:
            doc.Close(False)
    finally:
        word.Quit()


def convert_lesson(lesson_dir: Path, force: bool = False) -> Path:
    docs = sorted(
        [p for p in lesson_dir.iterdir() if p.suffix.lower() in (".doc", ".docx")]
    )
    if not docs:
        raise FileNotFoundError(f"no Word doc in {lesson_dir}")
    doc_path = docs[0]
    out = lesson_dir / f"{doc_path.stem}.md"
    if out.is_file() and not force and out.stat().st_size > 0:
        print(f"SKIP existing {out}")
        return out
    text = extract_doc_text(doc_path)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # drop NUL / control junk from Word
    text = "".join(ch if ch == "\n" or ord(ch) >= 32 or ch == "\t" else " " for ch in text)
    out.write_text(text, encoding="utf-8")
    print(f"OK {out} chars={len(text)}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lesson", required=True, help="lesson directory")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    lesson = Path(args.lesson)
    if not lesson.is_dir():
        print(f"not a dir: {lesson}", file=sys.stderr)
        return 1
    convert_lesson(lesson, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
