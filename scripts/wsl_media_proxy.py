#!/usr/bin/env python3
"""Ubuntu MediaController proxy for plan B (same Windows Pad + WSL).

Listens on 0.0.0.0:9551. Windows BumiServer forwards /api/robot_speak here.
Audio is int16, 2ch, 16 kHz, format=2, published with the official SDK.
"""

from __future__ import annotations

import array
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = os.environ.get("BUMI_PROXY_HOST", "0.0.0.0")
PORT = int(os.environ.get("BUMI_PROXY_PORT", "9551"))
SDK_ROOT = os.environ.get("BUMI_SDK_ROOT", "/mnt/d/bumi/bumi/third_party/noetix_sdk_bumi")

_lock = threading.Lock()
_stop = threading.Event()
_gen = 0
_state = {
    "status": "idle",
    "backend": "mediacontrol_py",
    "media_ok": False,
    "error": None,
    "bytes": 0,
    "readers": None,
    "topic": None,
    "type_name": None,
    "last_ok": None,
}
_ctrl = None
_mod = None


def _log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    log_dir = "/mnt/c/course/logs"
    try:
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, "wsl-media-proxy.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _sdk_paths() -> list[str]:
    arch = os.uname().machine
    lib_arch = "aarch64" if arch in ("aarch64", "arm64") else "x86_64"
    paths = [
        os.path.join(SDK_ROOT, "build"),
        os.path.join(SDK_ROOT, "lib", lib_arch),
        os.path.join(SDK_ROOT, "dds", lib_arch, "lib"),
    ]
    extra = os.environ.get("BUMI_SDK_BUILD", "").strip()
    if extra:
        paths.insert(0, extra)
    return [p for p in paths if p and os.path.isdir(p)]


def _write_dds_xml() -> str:
    """Match official example_media: set CYCLONEDDS_URI before MediaController.init()."""
    local_ip = os.environ.get("BUMI_LOCAL_IP", "192.168.55.101").strip() or "192.168.55.101"
    robot_ip = os.environ.get("BUMI_ROBOT_IP", "192.168.55.102").strip() or "192.168.55.102"
    # Index 0 keeps UDP 7400 for this proxy; Windows BumiServer uses index 1.
    part_idx = os.environ.get("BUMI_DDS_PARTICIPANT_INDEX", "auto").strip() or "auto"
    iface = (
        f"<Interfaces><NetworkInterface address=\"{local_ip}\"/></Interfaces>"
        if local_ip
        else ""
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<CycloneDDS><Domain id=\"any\">"
        f"<General>{iface}<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>"
        f"<Discovery><ParticipantIndex>{part_idx}</ParticipantIndex>"
        f'<Peers><Peer address="{robot_ip}"/></Peers>'
        "<SPDPInterval>50ms</SPDPInterval></Discovery>"
        "</Domain></CycloneDDS>"
    )
    out = os.environ.get("BUMI_DDS_XML", "").strip() or "/tmp/bumi-wsl-media-dds.xml"
    with open(out, "w", encoding="utf-8") as f:
        f.write(xml)
    return out


def _prepare_env() -> None:
    paths = _sdk_paths()
    if paths:
        os.environ["PYTHONPATH"] = os.pathsep.join(paths + [os.environ.get("PYTHONPATH", "")])
        os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(
            paths + [os.environ.get("LD_LIBRARY_PATH", "")]
        )
        # Python already started; extend sys.path for this process.
        import sys

        for p in reversed(paths):
            if p not in sys.path:
                sys.path.insert(0, p)
    dds_xml = _write_dds_xml()
    os.environ["CYCLONEDDS_URI"] = f"file://{dds_xml}"
    _log(f"CYCLONEDDS_URI={os.environ['CYCLONEDDS_URI']}")


def _load_controller():
    global _ctrl, _mod
    if _ctrl is not None:
        return _ctrl, _mod
    _prepare_env()
    import mediacontrol_py as m

    ctrl = m.MediaController.instance()
    if not ctrl.init():
        raise RuntimeError("MediaController.init() 返回 false。确认本进程源 IP 为 192.168.55.101，且运控板音视频服务已启动。")
    _mod = m
    _ctrl = ctrl
    _state["media_ok"] = True
    _state["error"] = None
    _log("MediaController init OK")
    return ctrl, m


def _find_ffmpeg() -> str | None:
    env = os.environ.get("BUMI_FFMPEG", "").strip()
    if env and os.path.isfile(env):
        return env
    return shutil.which("ffmpeg")


def _mp3_to_wav(src: str, dst: str) -> None:
    ffmpeg = _find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("WSL 内找不到 ffmpeg")
    subprocess.run(
        [
            ffmpeg, "-y", "-i", src,
            "-ac", "2", "-ar", "16000", "-sample_fmt", "s16",
            dst,
        ],
        check=True,
        capture_output=True,
    )


def _read_pcm(path: str) -> tuple[array.array, int, int]:
    with wave.open(path, "rb") as wf:
        ch = wf.getnchannels()
        sr = wf.getframerate()
        sw = wf.getsampwidth()
        if sw != 2:
            raise RuntimeError(f"需要 16-bit WAV，当前 sampwidth={sw}")
        pcm = array.array("h")
        pcm.frombytes(wf.readframes(wf.getnframes()))
    return pcm, ch, sr


def _to_stereo(pcm: array.array, channels: int) -> array.array:
    if channels == 2:
        return pcm
    if channels != 1:
        raise RuntimeError(f"不支持的声道数 {channels}")
    out = array.array("h")
    for s in pcm:
        out.append(s)
        out.append(s)
    return out


def _set_playback_route(ctrl, mod) -> None:
    try:
        ctrl.set_internal_capture_audio_data_to_agent_enable(False)
        time.sleep(0.55)
    except Exception as e:
        _log(f"mic off skip: {e}")
    try:
        ctrl.set_external_custom_audio_data_to_playback_enable(True)
        time.sleep(0.55)
    except Exception as e:
        _log(f"external playback enable skip: {e}")
    try:
        ctrl.set_system_control(mod.SystemControlType.TO_WAKEUP, True)
        time.sleep(0.55)
    except Exception as e:
        _log(f"TO_WAKEUP skip: {e}")


def _play_wav(wav_path: str, gen: int) -> None:
    ctrl, mod = _load_controller()
    _set_playback_route(ctrl, mod)
    pcm, ch, sr = _read_pcm(wav_path)
    pcm = _to_stereo(pcm, ch)
    if sr != 16000:
        _log(f"WARN sample_rate={sr}")
    frame = max(1, (sr // 100) * 2)  # 10ms, 2ch int16, matches official example
    AudioStream = mod.AudioStream
    offset = 0
    frames = 0
    started = False
    while offset < len(pcm):
        if _stop.is_set() or _gen != gen:
            _log("playback stopped")
            break
        chunk = pcm[offset : offset + frame]
        stream = AudioStream()
        stream.timestamp_us = int(time.time() * 1e6)
        stream.channels = 2
        stream.sample_rate = int(sr)
        stream.format = 2
        stream.duration_ms = 10
        stream.audio_data = chunk.tolist()
        ctrl.publish_external_audio_playback_stream(stream)
        frames += 1
        if not started:
            started = True
            with _lock:
                if _gen == gen:
                    _state["status"] = "playing"
                    _state["last_ok"] = None
                    _state["error"] = None
        offset += frame
        time.sleep(0.01)
    with _lock:
        if _gen == gen and not _stop.is_set():
            _state["status"] = "idle"
            _state["last_ok"] = True
            _state["error"] = None
            _log(f"playback done frames={frames}")
        elif _gen == gen:
            _state["status"] = "idle"
            _state["last_ok"] = None


def _job(gen: int, raw: bytes) -> None:
    mp3 = wav = None
    try:
        fd, mp3 = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        with open(mp3, "wb") as f:
            f.write(raw)
        fd, wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        _mp3_to_wav(mp3, wav)
        if _gen != gen or _stop.is_set():
            return
        _play_wav(wav, gen)
    except Exception as e:
        _log(f"FAIL {e}")
        with _lock:
            if _gen == gen:
                _state["status"] = "error"
                _state["error"] = str(e)
                _state["last_ok"] = False
                _state["media_ok"] = _ctrl is not None
    finally:
        for p in (mp3, wav):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass


def _begin_play(raw: bytes) -> dict:
    global _gen
    if len(raw) < 64:
        return {"ok": False, "error": "audio too small", "backend": "mediacontrol_py", "media_ok": False}
    if not _find_ffmpeg():
        return {"ok": False, "error": "WSL 内找不到 ffmpeg", "backend": "mediacontrol_py", "media_ok": False}
    with _lock:
        _gen += 1
        gen = _gen
        _stop.set()
        _state.update(status="starting", bytes=len(raw), error=None, last_ok=None)
    _stop.clear()
    threading.Thread(target=_job, args=(gen, raw), daemon=True).start()
    deadline = time.time() + 25
    while time.time() < deadline:
        with _lock:
            if _gen != gen:
                return {"ok": False, "error": "已被下一条旁白替换", "replaced": True, "backend": "mediacontrol_py"}
            st = dict(_state)
        if st.get("status") == "error":
            return {"ok": False, "error": st.get("error"), "backend": "mediacontrol_py", "media_ok": st.get("media_ok")}
        if st.get("status") == "playing" and _ctrl is not None:
            return {"ok": True, "queued": True, "bytes": len(raw), "backend": "mediacontrol_py", "media_ok": True}
        time.sleep(0.05)
    return {"ok": False, "error": "MediaController 未能开始推流", "backend": "mediacontrol_py", "media_ok": _ctrl is not None}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] != "/api/robot_speak/status":
            self._send(404, {"ok": False, "error": "not found"})
            return
        with _lock:
            body = dict(_state)
        body["ok"] = True
        self._send(200, body)

    def do_POST(self) -> None:
        if self.path.split("?", 1)[0] != "/api/robot_speak":
            self._send(404, {"ok": False, "error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            self._send(400, {"ok": False, "error": "bad json"})
            return
        if data.get("stop"):
            global _gen
            with _lock:
                _gen += 1
                _stop.set()
                _state["status"] = "idle"
            self._send(200, {"ok": True, "stopped": True, "backend": "mediacontrol_py"})
            return
        import base64

        b64 = data.get("mp3_base64") or data.get("audio_base64") or ""
        try:
            audio = base64.b64decode(b64)
        except Exception as e:
            self._send(400, {"ok": False, "error": f"bad base64: {e}"})
            return
        result = _begin_play(audio)
        self._send(200 if result.get("ok") else 503, result)

    def log_message(self, fmt: str, *args) -> None:
        _log("http " + (fmt % args))


def main() -> None:
    _prepare_env()
    try:
        _load_controller()
    except Exception as e:
        _state["media_ok"] = False
        _state["error"] = str(e)
        _log(f"controller not ready: {e}")
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    _log(f"listening {HOST}:{PORT} sdk={SDK_ROOT}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
