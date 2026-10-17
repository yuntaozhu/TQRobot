#!/usr/bin/env python3
"""P0 smoke: decode a short tone/WAV and try MediaController playback.

Usage:
  python scripts/robot_speak_smoke.py [path.mp3|path.wav]
  python scripts/robot_speak_smoke.py --via-http [path.mp3]
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
import wave
import array
import math
import tempfile

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from tq_logger import init_logger, tq_log  # noqa: E402
from bumi_media import get_player, find_ffmpeg  # noqa: E402


def make_beep_wav(path: str, seconds: float = 1.5, sr: int = 16000) -> None:
    n = int(sr * seconds)
    pcm = array.array("h")
    for i in range(n):
        v = int(8000 * math.sin(2 * math.pi * 440 * i / sr))
        pcm.append(v)
        pcm.append(v)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", nargs="?", help="mp3/wav path")
    ap.add_argument("--via-http", action="store_true", help="POST to local BumiServer")
    args = ap.parse_args()

    init_logger("robot-speak-smoke", prefer_dir=r"C:\course\logs" if sys.platform == "win32" else None)
    tq_log(f"ffmpeg={find_ffmpeg()}")

    tmp_files = []
    try:
        src = args.audio
        if not src:
            fd, src = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            make_beep_wav(src)
            tmp_files.append(src)
            tq_log(f"generated beep {src}")

        if args.via_http:
            import json
            import urllib.request

            if src.lower().endswith(".mp3"):
                raw = open(src, "rb").read()
            else:
                # wrap wav as body still ok — server expects mp3 but ffmpeg accepts wav if we send as .mp3 wrongly.
                # Convert: send real bytes; server always writes .mp3 suffix — ffmpeg still probes format.
                raw = open(src, "rb").read()
            body = json.dumps({"mp3_base64": base64.b64encode(raw).decode("ascii")}).encode("utf-8")
            req = urllib.request.Request(
                "http://127.0.0.1:9550/api/robot_speak",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                print(r.read().decode("utf-8", "replace"))
            return 0

        player = get_player()
        st = player.status()
        tq_log(f"status={st}")
        if not st.get("media_ok"):
            tq_log("FAIL: no media backend — install mediacontrol_py or set BUMI_EXAMPLE_MEDIA", "ERROR")
            return 2

        if src.lower().endswith(".mp3"):
            raw = open(src, "rb").read()
            result = player.play_mp3_bytes(raw)
        else:
            # play wav by wrapping as fake mp3 path through play_mp3_bytes after re-encode
            fd, mp3ish = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)
            # copy wav bytes; ffmpeg will detect wav container despite .mp3 name if we convert first
            fd2, wav16 = tempfile.mkstemp(suffix=".wav")
            os.close(fd2)
            # ensure 16k wav then "mp3" via ffmpeg
            ff = find_ffmpeg()
            if not ff:
                tq_log("no ffmpeg", "ERROR")
                return 3
            import subprocess

            subprocess.check_call([ff, "-y", "-i", src, "-ac", "2", "-ar", "16000", mp3ish],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            tmp_files.extend([mp3ish, wav16])
            raw = open(mp3ish, "rb").read()
            result = player.play_mp3_bytes(raw)

        tq_log(f"queued={result}")
        if not result.get("ok"):
            return 4
        # wait for thread
        import time
        for _ in range(120):
            time.sleep(0.5)
            s = player.status()
            if s.get("status") != "playing":
                tq_log(f"final={s}")
                return 0 if s.get("last_ok") else 5
        tq_log("timeout waiting playback", "ERROR")
        return 6
    finally:
        for p in tmp_files:
            try:
                os.unlink(p)
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
