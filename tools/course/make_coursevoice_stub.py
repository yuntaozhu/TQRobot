#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build coursevoice.json without TTS API (player falls back to speechSynthesis)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


def text_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", text.strip())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lesson", required=True)
    args = ap.parse_args()
    lesson = Path(args.lesson)
    course = json.loads((lesson / "courserobot.json").read_text(encoding="utf-8"))
    pages = []
    for index, page in enumerate(course.get("pages") or []):
        text = (page.get("text") or "").strip()
        entry = {
            "index": index,
            "textHash": text_hash(text) if text else "",
            "segments": [{"file": None, "text": text, "chars": len(text)}] if text else [],
        }
        for kind, key in (("success", "successText"), ("fail", "failText")):
            feedback = (page.get(key) or "").strip()
            if feedback:
                entry[kind] = {
                    "file": None,
                    "text": feedback,
                    "textHash": text_hash(feedback),
                }
        pages.append(entry)

    manifest = {
        "version": 1,
        "engine": "browser-speechSynthesis-fallback",
        "speaker": "system",
        "note": "No DOUBAO_TTS_API_KEY; Pad uses Web Speech API. Re-run generate_course_voice.py when key is set.",
        "source": "courserobot.json",
        "title": course.get("title", ""),
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "pages": pages,
    }
    out = lesson / "coursevoice.json"
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out} pages={len(pages)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
