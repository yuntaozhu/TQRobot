#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
用豆包 seed-tts-2.0（天才童声，与 coursevoice 同音色）重生成坦克课 overlay MP3。

用法:
  set DOUBAO_TTS_API_KEY=...
  python tools/course/generate_overlay_voice.py --force
  python tools/course/generate_overlay_voice.py --lesson "C:\\course\\第7册示范课\\坦克机器人" --force
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from generate_course_voice import (  # noqa: E402
    DEFAULT_SPEECH_RATE,
    VOICE_TYPE,
    doubao_tts,
)

# Overlay 默认正常语速（主旁白 -8 偏慢，清单要求「语速太慢」要调回）
OVERLAY_SPEECH_RATE = 0

# 坦克课叠加语音文案表（文件名 → 文案）
OVERLAY_LINES: list[tuple[str, str]] = [
    ("v4a.mp3", "小朋友，你们还记得分成了几个部分吗？快和我说说吧。"),
    ("v4b.mp3", "小朋友你真棒。"),
    ("v6a.mp3", "现在我要选择一位坐的最好的小朋友，快请老师帮我找找吧。"),
    ("v6b.mp3", "请先不要打开袋子。现在请所有的小朋友小手背背后。"),
    ("v9.mp3", "小朋友，太棒了。"),
    ("v9_raise.mp3", "小朋友完成，请举手！"),
    ("v9_great.mp3", "小朋友太棒了！"),
    ("v13.mp3", "小朋友们，我的机器人已经搭建完成了，你们也来试试吧。"),
    ("v15.mp3", "注意在看屏幕时不可以动作品哟。"),
    ("v18.mp3", "接下来就到了自由探索的时间了，请跟老师一起到空场来玩吧。"),
    ("v22.mp3", "本节人工智能编程课到这儿就结束了，请小朋友们排好队伍到这里来哟。"),
]


def backup_existing(overlay_dir: Path) -> Path | None:
    existing = [p for p in overlay_dir.glob("*.mp3") if p.is_file()]
    if not existing:
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak = overlay_dir / f"_bak_{stamp}"
    bak.mkdir(parents=True, exist_ok=True)
    for p in existing:
        shutil.copy2(p, bak / p.name)
    print(f"Backup → {bak} ({len(existing)} files)")
    return bak


def generate(lesson_dir: Path, api_key: str, speech_rate: int, force: bool) -> dict:
    overlay_dir = lesson_dir / "resource" / "overlay"
    overlay_dir.mkdir(parents=True, exist_ok=True)
    if force:
        backup_existing(overlay_dir)

    api_calls = 0
    items: list[dict] = []
    for name, text in OVERLAY_LINES:
        out = overlay_dir / name
        need = force or (not out.is_file()) or out.stat().st_size <= 0
        if need:
            info = doubao_tts(text, api_key, speech_rate, out)
            api_calls += 1
            print(f"  OK  {name}  {info['bytes']} bytes  words={info.get('words')}")
            time.sleep(0.35)
        else:
            print(f"  SKIP {name} ({out.stat().st_size} bytes)")
        items.append(
            {
                "file": f"resource/overlay/{name}",
                "text": text,
                "chars": len(text),
                "bytes": out.stat().st_size if out.is_file() else 0,
            }
        )

    manifest = {
        "version": 1,
        "engine": "doubao-seed-tts-2.0",
        "speaker": VOICE_TYPE,
        "speech_rate": speech_rate,
        "lesson": str(lesson_dir),
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "items": items,
    }
    out_json = overlay_dir / "overlay_manifest.json"
    out_json.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_json}  api_calls={api_calls}")
    return {"lesson": str(lesson_dir), "api_calls": api_calls, "count": len(items)}


def main() -> int:
    parser = argparse.ArgumentParser(description="豆包重生成 overlay MP3")
    parser.add_argument(
        "--lesson",
        default=r"C:\course\第7册示范课\坦克机器人",
        help="课目录（含 resource/overlay）",
    )
    parser.add_argument("--force", action="store_true", help="备份并强制重合成")
    parser.add_argument(
        "--speech-rate",
        type=int,
        default=OVERLAY_SPEECH_RATE,
        help=f"speech_rate -50~100，默认 {OVERLAY_SPEECH_RATE}（正常语速；主旁白默认 {DEFAULT_SPEECH_RATE}）",
    )
    args = parser.parse_args()

    api_key = os.environ.get("DOUBAO_TTS_API_KEY", "").strip()
    if not api_key:
        print("请设置环境变量 DOUBAO_TTS_API_KEY", file=sys.stderr)
        return 2

    lesson = Path(args.lesson)
    if not lesson.is_dir():
        print(f"课目录不存在: {lesson}", file=sys.stderr)
        return 1

    speech_rate = max(-50, min(100, args.speech_rate))
    try:
        generate(lesson, api_key, speech_rate, args.force)
    except Exception as e:
        print(f"FAIL: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
