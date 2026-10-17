#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从课件 course.json 用豆包 seed-tts-2.0（天才童声）预生成 MP3 + coursevoice.json。

用法:
  set DOUBAO_TTS_API_KEY=...
  python tools/generate_course_voice.py --lesson "G:\\课件\\1册\\第1册第09课望远镜"
  python tools/generate_course_voice.py --root "G:\\课件" --force

仅调用豆包 V3 openspeech，不走阿里云 /api/v1/tts。
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
RESOURCE_ID = "seed-tts-2.0"
VOICE_TYPE = "zh_male_tiancaitongsheng_uranus_bigtts"
DEFAULT_SPEECH_RATE = -8  # ≈ speed_ratio 0.92
MAX_CHUNK_CHARS = 80
REQUEST_GAP_SEC = 0.35
MAX_RETRIES = 3

SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；;])")


def text_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", text.strip())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def split_narration(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", text.replace("\n", " ")).strip()
    if not clean:
        return []
    sentences = [s.strip() for s in SENTENCE_SPLIT.split(clean) if s.strip()] or [clean]
    out: list[str] = []
    for sentence in sentences:
        if len(sentence) <= MAX_CHUNK_CHARS:
            out.append(sentence)
        else:
            start = 0
            while start < len(sentence):
                end = min(start + MAX_CHUNK_CHARS, len(sentence))
                out.append(sentence[start:end])
                start = end
    return out


def parse_doubao_audio_response(resp: requests.Response) -> tuple[bytes, dict]:
    """
    V3 unidirectional 返回 NDJSON 流：多行 code=0 的 base64 data 片段，
    最后一行多为 code=20000000 message=OK。需拼接所有 data 再解码。
    """
    logid = resp.headers.get("X-Tt-Logid", "")
    chunks: list[bytes] = []
    usage: dict = {}
    final_ok = False
    error_msg = ""

    for raw_line in resp.text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as e:
            raise RuntimeError(f"TTS 行解析失败 logid={logid}: {e}; line={line[:120]}") from e

        code = obj.get("code")
        if code not in (0, 20000000, None):
            error_msg = f"code={code} msg={obj.get('message')} logid={logid}"
            continue

        if code == 20000000:
            final_ok = True
            if obj.get("usage"):
                usage = obj["usage"]
            continue

        data_b64 = obj.get("data")
        if isinstance(data_b64, str) and data_b64:
            chunks.append(base64.b64decode(data_b64))
        if obj.get("usage"):
            usage = obj["usage"]

    if error_msg and not chunks:
        raise RuntimeError(f"TTS 失败 {error_msg}")
    if not chunks:
        raise RuntimeError(f"TTS 无 audio data logid={logid} final_ok={final_ok}")

    return b"".join(chunks), {"usage": usage, "logid": logid, "final_ok": final_ok}


def doubao_tts(text: str, api_key: str, speech_rate: int, output_path: Path) -> dict:
    headers = {
        "X-Api-Key": api_key,
        "X-Api-Resource-Id": RESOURCE_ID,
        "X-Api-Request-Id": uuid.uuid4().hex,
        "Content-Type": "application/json",
    }
    payload = {
        "req_params": {
            "text": text,
            "speaker": VOICE_TYPE,
            "audio_params": {
                "format": "mp3",
                "sample_rate": 24000,
                "bit_rate": 64000,
                "speech_rate": speech_rate,
                "loudness_rate": 0,
            },
        }
    }
    last_err: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.post(URL, headers=headers, json=payload, timeout=60)
            resp.raise_for_status()
            audio_bytes, meta = parse_doubao_audio_response(resp)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(audio_bytes)
            usage = meta.get("usage") or {}
            return {
                "bytes": len(audio_bytes),
                "words": usage.get("text_words"),
                "logid": meta.get("logid", ""),
            }
        except Exception as e:
            last_err = e
            if attempt < MAX_RETRIES:
                time.sleep(0.8 * attempt)
            else:
                raise
    raise last_err  # type: ignore[misc]


def synthesize_segments(
    texts: list[str],
    out_files: list[Path],
    api_key: str,
    speech_rate: int,
    force: bool,
) -> tuple[list[dict], int]:
    """返回 (segments meta, 新请求次数)。"""
    segments: list[dict] = []
    api_calls = 0
    for text, path in zip(texts, out_files):
        rel = path.as_posix()
        # path may be absolute; store relative later by caller
        need = force or (not path.is_file()) or path.stat().st_size <= 0
        if need:
            info = doubao_tts(text, api_key, speech_rate, path)
            api_calls += 1
            print(f"  OK  {path.name}  {info['bytes']} bytes  words={info['words']}")
            time.sleep(REQUEST_GAP_SEC)
        else:
            print(f"  SKIP cache {path.name} ({path.stat().st_size} bytes)")
        segments.append(
            {
                "file": None,  # filled by caller with relative path
                "text": text,
                "chars": len(text),
                "_abs": path,
            }
        )
    return segments, api_calls


def process_lesson(lesson_dir: Path, api_key: str, speech_rate: int, force: bool) -> dict:
    course_json = lesson_dir / "courserobot.json"
    if not course_json.is_file():
        course_json = lesson_dir / "course.json"
    if not course_json.is_file():
        raise FileNotFoundError(f"缺少 courserobot.json/course.json: {lesson_dir}")

    course = json.loads(course_json.read_text(encoding="utf-8"))
    pages = course.get("pages") or []
    voice_dir = lesson_dir / "resource" / "voice"
    voice_dir.mkdir(parents=True, exist_ok=True)

    voice_pages: list[dict] = []
    total_api = 0
    total_words = 0

    for index, page in enumerate(pages):
        page_entry: dict = {"index": index}
        text = (page.get("text") or "").strip()
        page_entry["textHash"] = text_hash(text) if text else ""

        chunks = split_narration(text)
        if chunks:
            files = [
                voice_dir / (f"p{index:02d}.mp3" if len(chunks) == 1 else f"p{index:02d}_s{si}.mp3")
                for si in range(len(chunks))
            ]
            print(f"[{lesson_dir.name}] page {index}: {len(chunks)} segment(s)")
            segs, calls = synthesize_segments(chunks, files, api_key, speech_rate, force)
            total_api += calls
            rel_segs = []
            for s, f in zip(segs, files):
                rel = f.relative_to(lesson_dir).as_posix()
                rel_segs.append({"file": rel, "text": s["text"], "chars": s["chars"]})
            page_entry["segments"] = rel_segs
        else:
            page_entry["segments"] = []

        for kind, key in (("success", "successText"), ("fail", "failText")):
            feedback = (page.get(key) or "").strip()
            if not feedback:
                continue
            out = voice_dir / f"p{index:02d}_{kind}.mp3"
            print(f"[{lesson_dir.name}] page {index} {kind}")
            need = force or (not out.is_file()) or out.stat().st_size <= 0
            if need:
                info = doubao_tts(feedback, api_key, speech_rate, out)
                total_api += 1
                print(f"  OK  {out.name}  {info['bytes']} bytes  words={info['words']}")
                if info.get("words"):
                    total_words += int(info["words"])
                time.sleep(REQUEST_GAP_SEC)
            else:
                print(f"  SKIP cache {out.name}")
            page_entry[kind] = {
                "file": out.relative_to(lesson_dir).as_posix(),
                "text": feedback,
                "textHash": text_hash(feedback),
            }

        voice_pages.append(page_entry)

    manifest = {
        "version": 1,
        "engine": "doubao-seed-tts-2.0",
        "speaker": VOICE_TYPE,
        "speech_rate": speech_rate,
        "sample_rate": 24000,
        "source": course_json.name,
        "title": course.get("title", ""),
        "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "pages": voice_pages,
    }
    out_json = lesson_dir / "coursevoice.json"
    out_json.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {out_json}  api_calls={total_api}")
    return {"lesson": str(lesson_dir), "api_calls": total_api, "pages": len(voice_pages)}


def main() -> int:
    parser = argparse.ArgumentParser(description="豆包预生成课件语音")
    parser.add_argument("--root", default=r"G:\课件", help="课件根目录")
    parser.add_argument("--lesson", default="", help="单课目录（优先）")
    parser.add_argument("--force", action="store_true", help="强制重新合成")
    parser.add_argument(
        "--speech-rate",
        type=int,
        default=DEFAULT_SPEECH_RATE,
        help="speech_rate -50~100，默认 -8",
    )
    args = parser.parse_args()

    api_key = os.environ.get("DOUBAO_TTS_API_KEY", "").strip()
    if not api_key:
        print("请设置环境变量 DOUBAO_TTS_API_KEY", file=sys.stderr)
        return 2

    speech_rate = max(-50, min(100, args.speech_rate))

    if args.lesson:
        lessons = [Path(args.lesson)]
    else:
        root = Path(args.root)
        lessons = sorted({p.parent for p in root.rglob("course.json")})

    if not lessons:
        print("未找到课时", file=sys.stderr)
        return 1

    summary = []
    for lesson in lessons:
        try:
            summary.append(process_lesson(lesson, api_key, speech_rate, args.force))
        except Exception as e:
            print(f"FAIL {lesson}: {e}", file=sys.stderr)
            summary.append({"lesson": str(lesson), "error": str(e)})

    report = Path(__file__).with_name("generate_voice_report.txt")
    report.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Report: {report}")
    failed = [s for s in summary if s.get("error")]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
