#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从已有 resource/voice/*.mp3 + courserobot.json 写出 coursevoice.json。
不调用豆包，不重生成 MP3。

用法:
  python tools/course/link_coursevoice_from_mp3.py --lesson "F:\\tqcourse\\1册\\第1册第01课……"
  python tools/course/link_coursevoice_from_mp3.py --root "F:\\tqcourse\\1册" --lessons 01-08
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate_course_voice import VOICE_TYPE, split_narration, text_hash  # noqa: E402


def page_segment_files(voice_dir: Path, index: int) -> list[Path]:
    single = voice_dir / f"p{index:02d}.mp3"
    if single.is_file() and single.stat().st_size > 0:
        return [single]
    segs = sorted(
        p
        for p in voice_dir.glob(f"p{index:02d}_s*.mp3")
        if p.is_file() and p.stat().st_size > 0
    )
    # natural order by trailing number
    def key(p: Path) -> int:
        m = re.search(r"_s(\d+)\.mp3$", p.name, re.I)
        return int(m.group(1)) if m else 0

    return sorted(segs, key=key)


def build_manifest(lesson_dir: Path) -> tuple[dict, list[str]]:
    course_path = lesson_dir / "courserobot.json"
    if not course_path.is_file():
        course_path = lesson_dir / "course.json"
    if not course_path.is_file():
        raise FileNotFoundError(f"缺少 courserobot.json: {lesson_dir}")

    course = json.loads(course_path.read_text(encoding="utf-8"))
    voice_dir = lesson_dir / "resource" / "voice"
    warnings: list[str] = []
    pages_out: list[dict] = []

    for index, page in enumerate(course.get("pages") or []):
        text = (page.get("text") or "").strip()
        entry: dict = {
            "index": index,
            "textHash": text_hash(text) if text else "",
            "segments": [],
        }
        files = page_segment_files(voice_dir, index) if voice_dir.is_dir() else []
        if text and not files:
            warnings.append(f"page {index}: 有文案但无 mp3")
        if files:
            chunks = split_narration(text) if text else []
            if len(chunks) == len(files):
                texts = chunks
            elif len(files) == 1:
                texts = [text]
            else:
                texts = [chunks[i] if i < len(chunks) else "" for i in range(len(files))]
                if len(chunks) != len(files):
                    warnings.append(
                        f"page {index}: 文案分段={len(chunks)} mp3={len(files)}，已按文件挂载"
                    )
            for f, t in zip(files, texts):
                rel = f.relative_to(lesson_dir).as_posix()
                entry["segments"].append({"file": rel, "text": t, "chars": len(t)})

        for kind, key in (("success", "successText"), ("fail", "failText")):
            feedback = (page.get(key) or "").strip()
            if not feedback:
                continue
            out = voice_dir / f"p{index:02d}_{kind}.mp3"
            if out.is_file() and out.stat().st_size > 0:
                entry[kind] = {
                    "file": out.relative_to(lesson_dir).as_posix(),
                    "text": feedback,
                    "textHash": text_hash(feedback),
                }
            else:
                warnings.append(f"page {index}: 缺 {out.name}")
                entry[kind] = {
                    "file": None,
                    "text": feedback,
                    "textHash": text_hash(feedback),
                }

        pages_out.append(entry)

    manifest = {
        "version": 1,
        "engine": "doubao-seed-tts-2.0",
        "speaker": VOICE_TYPE,
        "speech_rate": -8,
        "sample_rate": 24000,
        "source": course_path.name,
        "title": course.get("title", ""),
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "note": "Linked from existing mp3; no TTS re-synthesis.",
        "pages": pages_out,
    }
    return manifest, warnings


def iter_lessons(root: Path, lesson_spec: str) -> list[Path]:
    """lesson_spec like 01-08 or 1,2,3"""
    lesson_spec = lesson_spec.strip()
    nums: set[int] = set()
    if "-" in lesson_spec and "," not in lesson_spec:
        a, b = lesson_spec.split("-", 1)
        nums = set(range(int(a), int(b) + 1))
    else:
        nums = {int(x) for x in lesson_spec.split(",") if x.strip()}

    out: list[Path] = []
    for p in sorted(root.iterdir()):
        if not p.is_dir():
            continue
        for n in nums:
            if f"第{n:02d}课" in p.name or f"第{n}课" in p.name:
                out.append(p)
                break
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="已有 MP3 → coursevoice.json")
    ap.add_argument("--lesson", default="", help="单课目录")
    ap.add_argument("--root", default=r"F:\tqcourse\1册")
    ap.add_argument("--lessons", default="", help="如 01-08")
    args = ap.parse_args()

    lessons: list[Path] = []
    if args.lesson:
        lessons = [Path(args.lesson)]
    elif args.lessons:
        lessons = iter_lessons(Path(args.root), args.lessons)
    else:
        print("需要 --lesson 或 --lessons", file=sys.stderr)
        return 2

    if not lessons:
        print("未匹配到课时", file=sys.stderr)
        return 1

    ok = fail = 0
    for lesson in lessons:
        try:
            manifest, warnings = build_manifest(lesson)
            out = lesson / "coursevoice.json"
            out.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            segs = sum(len(p.get("segments") or []) for p in manifest["pages"])
            print(f"OK {lesson.name} pages={len(manifest['pages'])} segments={segs} -> {out.name}")
            for w in warnings:
                print(f"  WARN {w}")
            ok += 1
        except Exception as e:
            print(f"FAIL {lesson}: {e}", file=sys.stderr)
            fail += 1
    print(f"Done ok={ok} fail={fail}")
    return 1 if fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
