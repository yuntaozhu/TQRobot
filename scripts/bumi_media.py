#!/usr/bin/env python3
"""Course narration → Bumi MediaController speaker (EDU).

Pipeline:
  MP3 bytes → ffmpeg → WAV 2ch@16k PCM → publish_external_audio_playback_stream

Backends (first available wins):
  1) mediacontrol_py (official pybind)
  2) example_media / test_media CLI (BUMI_EXAMPLE_MEDIA / BUMI_TEST_MEDIA)
"""

from __future__ import annotations

import os
import sys
import time
import wave
import array
import shutil
import tempfile
import threading
import subprocess
from typing import Any, Callable, Optional

try:
    from tq_logger import tq_log
except Exception:  # pragma: no cover
    def tq_log(msg: str, level: str = "INFO") -> None:
        print(f"[{level}] {msg}", flush=True)


LogFn = Callable[[str], None]


def _log(msg: str, level: str = "INFO") -> None:
    tq_log(f"media {msg}", level)


def find_ffmpeg() -> Optional[str]:
    env = os.environ.get("BUMI_FFMPEG", "").strip()
    if env and os.path.isfile(env):
        return env
    which = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if which:
        return which
    # common Windows locations
    for p in (
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "ffmpeg", "bin", "ffmpeg.exe"),
    ):
        if p and os.path.isfile(p):
            return p
    return None


def mp3_to_wav_pcm16_2ch_16k(mp3_path: str, wav_path: str) -> None:
    """Decode/resample MP3 to WAV int16 stereo 16 kHz via ffmpeg."""
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("找不到 ffmpeg。请安装并加入 PATH，或设置 BUMI_FFMPEG")
    cmd = [
        ff, "-y", "-hide_banner", "-loglevel", "error",
        "-i", mp3_path,
        "-ac", "2", "-ar", "16000", "-sample_fmt", "s16",
        wav_path,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not os.path.isfile(wav_path):
        err = (r.stderr or r.stdout or "").strip() or f"exit {r.returncode}"
        raise RuntimeError(f"ffmpeg 转码失败: {err}")


def read_wav_int16(path: str) -> tuple[array.array, int, int]:
    with wave.open(path, "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        sw = wf.getsampwidth()
        n = wf.getnframes()
        raw = wf.readframes(n)
    if sw != 2:
        raise RuntimeError(f"需要 16-bit WAV，当前 sampwidth={sw}")
    pcm = array.array("h")
    pcm.frombytes(raw)
    return pcm, ch, sr


def to_2ch(pcm: array.array, channels: int) -> array.array:
    if channels == 2:
        return pcm
    if channels <= 0:
        raise RuntimeError("invalid channels")
    frames = len(pcm) // channels
    out = array.array("h")
    if channels == 1:
        for i in range(frames):
            s = pcm[i]
            out.append(s)
            out.append(s)
        return out
    # take first 2 channels
    for i in range(frames):
        base = i * channels
        out.append(pcm[base])
        out.append(pcm[base + 1])
    return out


def _add_sdk_paths() -> None:
    paths = []
    env = os.environ.get("BUMI_SDK_BUILD", "").strip()
    if env:
        paths.append(env)
    # common relative layouts next to repo / frozen bundle
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    for p in (
        os.path.join(root, "noetix_sdk_bumi", "build"),
        os.path.join(root, "noetix_sdk_bumi-main", "build"),
        os.path.join(root, "build"),
        os.path.join(here, "build"),
    ):
        paths.append(p)
    for p in paths:
        if p and os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)


class MediaBackend:
    name = "none"

    def available(self) -> bool:
        return False

    def play_wav(self, wav_path: str, stop_event: threading.Event) -> None:
        raise NotImplementedError

    def prepare_classroom(self) -> None:
        pass

    def restore_classroom(self) -> None:
        pass


class MediaControlPyBackend(MediaBackend):
    name = "mediacontrol_py"

    def __init__(self) -> None:
        self._ctrl = None
        self._mod = None
        self._saved_mic: Optional[bool] = None

    def available(self) -> bool:
        if self._ctrl is not None:
            return True
        _add_sdk_paths()
        try:
            import mediacontrol_py as m  # type: ignore
        except Exception as e:
            _log(f"mediacontrol_py import fail: {e}", "WARN")
            return False
        try:
            ctrl = m.MediaController.instance()
            if not ctrl.init():
                _log("MediaController.init() returned false", "WARN")
                return False
            self._mod = m
            self._ctrl = ctrl
            _log("MediaController init OK")
            return True
        except Exception as e:
            _log(f"MediaController init fail: {e}", "WARN")
            return False

    def prepare_classroom(self) -> None:
        ctrl = self._ctrl
        if not ctrl:
            return
        try:
            self._saved_mic = bool(ctrl.get_internal_capture_audio_data_to_agent_enable())
            ctrl.set_internal_capture_audio_data_to_agent_enable(False)
            time.sleep(0.55)  # wiki: set* ≥500ms
            # ensure external custom audio can reach playback if switch exists
            try:
                ctrl.set_external_custom_audio_data_to_playback_enable(True)
                time.sleep(0.55)
            except Exception:
                pass
            try:
                SystemControlType = self._mod.SystemControlType
                ctrl.set_system_control(SystemControlType.TO_WAKEUP, True)
                time.sleep(0.55)
            except Exception as e:
                _log(f"TO_WAKEUP skip: {e}", "WARN")
            _log("classroom: mic→agent OFF for narration")
        except Exception as e:
            _log(f"prepare_classroom fail: {e}", "WARN")

    def restore_classroom(self) -> None:
        ctrl = self._ctrl
        if not ctrl or self._saved_mic is None:
            return
        try:
            time.sleep(0.55)
            ctrl.set_internal_capture_audio_data_to_agent_enable(self._saved_mic)
            _log(f"classroom: mic→agent restored={self._saved_mic}")
            self._saved_mic = None
        except Exception as e:
            _log(f"restore_classroom fail: {e}", "WARN")

    def play_wav(self, wav_path: str, stop_event: threading.Event) -> None:
        ctrl = self._ctrl
        m = self._mod
        if not ctrl or not m:
            raise RuntimeError("MediaController not ready")
        pcm, ch, sr = read_wav_int16(wav_path)
        pcm2 = to_2ch(pcm, ch)
        if sr != 16000:
            _log(f"WARN sample_rate={sr} (expect 16000)", "WARN")
        # 20ms frames, 2ch
        frame = max(1, (sr // 50) * 2)
        AudioStream = m.AudioStream
        offset = 0
        frames_sent = 0
        t0 = time.time()
        while offset < len(pcm2):
            if stop_event.is_set():
                _log("playback stopped by client")
                break
            chunk = pcm2[offset : offset + frame]
            stream = AudioStream()
            stream.timestamp_us = int(time.time() * 1e6)
            stream.channels = 2
            stream.sample_rate = int(sr)
            stream.format = 2
            stream.duration_ms = max(1, len(chunk) // 2 * 1000 // sr)
            stream.audio_data = chunk.tolist()
            ctrl.publish_external_audio_playback_stream(stream)
            offset += frame
            frames_sent += 1
            time.sleep(0.02)
        dur = time.time() - t0
        _log(f"playback done frames={frames_sent} wall={dur:.1f}s samples={len(pcm2)}")


class ExampleMediaCliBackend(MediaBackend):
    """Spawn official example_media / test_media external_audio_playback <wav>."""

    name = "example_media_cli"

    def __init__(self) -> None:
        self._bin = self._resolve()

    def _resolve(self) -> Optional[str]:
        for key in ("BUMI_EXAMPLE_MEDIA", "BUMI_TEST_MEDIA"):
            p = os.environ.get(key, "").strip()
            if p and os.path.isfile(p):
                return p
        which = shutil.which("example_media") or shutil.which("example_media.exe")
        return which

    def available(self) -> bool:
        return bool(self._bin)

    def play_wav(self, wav_path: str, stop_event: threading.Event) -> None:
        if not self._bin:
            raise RuntimeError("example_media not configured")
        _log(f"CLI play via {self._bin}")
        # python test_media.py external_audio_playback <wav>
        # or ./example_media external_audio_playback <wav>
        if self._bin.lower().endswith(".py"):
            cmd = [sys.executable, self._bin, "external_audio_playback", wav_path]
        else:
            cmd = [self._bin, "external_audio_playback", wav_path]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        try:
            while True:
                if stop_event.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
                    _log("CLI stopped by client")
                    return
                ret = proc.poll()
                if ret is not None:
                    out = ""
                    try:
                        out = (proc.stdout.read() if proc.stdout else "") or ""
                    except Exception:
                        pass
                    if ret != 0:
                        raise RuntimeError(f"CLI exit {ret}: {out[-400:]}")
                    _log("CLI playback finished")
                    return
                time.sleep(0.1)
        finally:
            if proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass


class RobotMediaPlayer:
    """Queue-less interruptable player for classroom MP3."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._backend: Optional[MediaBackend] = None
        self._state = {
            "status": "idle",  # idle|playing|error
            "backend": None,
            "bytes": 0,
            "error": None,
            "media_ok": False,
            "last_ok": None,
            "ffmpeg": find_ffmpeg(),
        }
        self._pick_backend()

    def _pick_backend(self) -> None:
        candidates: list[MediaBackend] = [MediaControlPyBackend(), ExampleMediaCliBackend()]
        for b in candidates:
            try:
                if b.available():
                    self._backend = b
                    self._state["backend"] = b.name
                    self._state["media_ok"] = True
                    _log(f"backend selected: {b.name}")
                    return
            except Exception as e:
                _log(f"backend probe {b.name} fail: {e}", "WARN")
        self._backend = None
        self._state["backend"] = None
        self._state["media_ok"] = False
        self._state["error"] = (
            "无 MediaController 后端。请在 EDU 机上安装 mediacontrol_py "
            "(设 BUMI_SDK_BUILD)，或设置 BUMI_EXAMPLE_MEDIA 指向 example_media/test_media.py"
        )
        _log(self._state["error"], "WARN")

    def status(self) -> dict[str, Any]:
        with self._lock:
            st = dict(self._state)
            st["ffmpeg"] = find_ffmpeg()
            return st

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t and t.is_alive():
            t.join(timeout=3.0)
        with self._lock:
            if self._state["status"] == "playing":
                self._state["status"] = "idle"
        _log("stop requested")

    def play_mp3_bytes(self, raw: bytes) -> dict[str, Any]:
        if not raw or len(raw) < 64:
            return {"ok": False, "error": "audio too small"}
        if not find_ffmpeg():
            err = "找不到 ffmpeg（转码 MP3→16k WAV 需要）"
            with self._lock:
                self._state["status"] = "error"
                self._state["error"] = err
            _log(err, "ERROR")
            return {"ok": False, "error": err}

        # refresh backend each play (SDK may appear later)
        if not self._backend or not self._state.get("media_ok"):
            self._pick_backend()
        if not self._backend:
            err = self._state.get("error") or "media backend unavailable"
            _log(err, "ERROR")
            return {"ok": False, "error": err, "media_ok": False}

        self.stop()
        self._stop = threading.Event()
        stop_ev = self._stop

        def _job() -> None:
            tmp_mp3 = None
            tmp_wav = None
            backend = self._backend
            assert backend is not None
            try:
                with self._lock:
                    self._state["status"] = "playing"
                    self._state["bytes"] = len(raw)
                    self._state["error"] = None
                    self._state["last_ok"] = None
                fd, tmp_mp3 = tempfile.mkstemp(suffix=".mp3")
                os.close(fd)
                with open(tmp_mp3, "wb") as f:
                    f.write(raw)
                fd2, tmp_wav = tempfile.mkstemp(suffix=".wav")
                os.close(fd2)
                _log(f"decode {len(raw)} bytes → wav")
                mp3_to_wav_pcm16_2ch_16k(tmp_mp3, tmp_wav)
                if stop_ev.is_set():
                    return
                backend.prepare_classroom()
                try:
                    backend.play_wav(tmp_wav, stop_ev)
                finally:
                    backend.restore_classroom()
                with self._lock:
                    self._state["status"] = "idle"
                    self._state["last_ok"] = True
                _log("robot_speak OK")
            except Exception as e:
                with self._lock:
                    self._state["status"] = "error"
                    self._state["error"] = str(e)
                    self._state["last_ok"] = False
                _log(f"robot_speak FAIL: {e}", "ERROR")
            finally:
                for p in (tmp_mp3, tmp_wav):
                    if p:
                        try:
                            os.unlink(p)
                        except Exception:
                            pass

        self._thread = threading.Thread(target=_job, daemon=True, name="robot-speak")
        self._thread.start()
        return {
            "ok": True,
            "queued": True,
            "bytes": len(raw),
            "backend": self._state.get("backend"),
            "media_ok": True,
        }


_player: Optional[RobotMediaPlayer] = None
_player_lock = threading.Lock()


def get_player() -> RobotMediaPlayer:
    global _player
    with _player_lock:
        if _player is None:
            _player = RobotMediaPlayer()
        return _player
