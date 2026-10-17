#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
预生成门口欢迎语 MP3（豆包 seed-tts-2.0 天才童声，与 coursevoice 同音色）。

用法:
  set DOUBAO_TTS_API_KEY=...
  python tools/course/generate_welcome_voice.py
  python tools/course/generate_welcome_voice.py --text "小朋友们好，欢迎来到探奇课堂。"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_course_voice import (  # noqa: E402
    DEFAULT_SPEECH_RATE,
    VOICE_TYPE,
    doubao_tts,
)

DEFAULT_TEXT = "小朋友们好，欢迎来到探奇课堂。我是小布米，很高兴见到大家。"
OUT_MP3 = ROOT / "tanqibot" / "public" / "audio" / "welcome.mp3"
OUT_META = ROOT / "tanqibot" / "public" / "audio" / "welcome.meta.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="生成探奇欢迎语 MP3")
    parser.add_argument("--text", default=DEFAULT_TEXT)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--speech-rate", type=int, default=DEFAULT_SPEECH_RATE)
    args = parser.parse_args()

    api_key = os.environ.get("DOUBAO_TTS_API_KEY", "").strip()
    if not api_key:
        print("请设置环境变量 DOUBAO_TTS_API_KEY", file=sys.stderr)
        return 2

    text = (args.text or DEFAULT_TEXT).strip()
    if OUT_MP3.is_file() and OUT_MP3.stat().st_size > 0 and not args.force:
        print(f"SKIP exists {OUT_MP3} ({OUT_MP3.stat().st_size} bytes); use --force")
        return 0

    OUT_MP3.parent.mkdir(parents=True, exist_ok=True)
    info = doubao_tts(text, api_key, args.speech_rate, OUT_MP3)
    meta = {
        "engine": "doubao-seed-tts-2.0",
        "speaker": VOICE_TYPE,
        "speech_rate": args.speech_rate,
        "text": text,
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "bytes": info.get("bytes"),
        "logid": info.get("logid"),
        "note": "Replaces 昆御府 kindergarten song; same voice as coursevoice.",
    }
    OUT_META.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_MP3} bytes={info.get('bytes')}")
    print(f"Wrote {OUT_META}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
