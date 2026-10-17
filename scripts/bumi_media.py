#!/usr/bin/env python3
"""Course narration → Bumi MediaController speaker (EDU).

Pipeline:
  MP3 bytes → ffmpeg → WAV 2ch@16k PCM → publish_external_audio_playback_stream

Backends (first available wins):
  1) mediacontrol_py (official pybind, Linux)
  2) cyclonedds publisher (Windows / Pad)
  3) example_media / test_media CLI (BUMI_EXAMPLE_MEDIA / BUMI_TEST_MEDIA)
"""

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


class NoAudioSubscriber(RuntimeError):
    """Robot motion DDS is up, but no matching audio reader."""


def make_audio_types(header_name: str, stream_name: str):
    """Build IDL classes. Annotations must stay live objects (no future annotations)."""
    from dataclasses import dataclass, field
    from cyclonedds.idl import IdlStruct
    from cyclonedds.idl.types import int8, sequence, uint32, uint64

    @dataclass
    class AgentHeader(IdlStruct, typename=header_name):
        message_id: uint64 = 0
        timestamp_us: uint64 = 0
        sn: str = ""

    @dataclass
    class AgentAudioStream(IdlStruct, typename=stream_name):
        header: AgentHeader = field(default_factory=AgentHeader)
        timestamp_us: uint64 = 0
        channels: uint32 = 2
        sample_rate: uint32 = 16000
        format: uint32 = 2
        duration_ms: uint32 = 20
        audio_data: sequence[int8] = field(default_factory=list)

    return AgentHeader, AgentAudioStream


def _infer_header(stream_type: str) -> str:
    env = os.environ.get("BUMI_AUDIO_HEADER_TYPENAME", "").strip()
    if env:
        return env
    suffix = "::audio::Stream"
    if stream_type.endswith(suffix):
        return stream_type[: -len(suffix)] + "::Header"
    return "agent::Header"


def _is_motion_topic(name: str) -> bool:
    n = (name or "").lower()
    return any(k in n for k in ("control_cmd", "control_mode", "robot_status", "motorcmd", "motor_cmd"))


def _audio_score(name: str, type_name: str) -> int:
    blob = f"{name} {type_name}".lower()
    if not any(k in blob for k in ("audio", "playback", "speaker", "voice", "media")):
        return 99
    if "playback" in blob:
        return 0
    if "speaker" in blob:
        return 1
    if "audio" in blob:
        return 2
    if "voice" in blob:
        return 3
    return 4


def discover_subscriptions(dp, attempts: int = 4, pause: float = 0.12) -> dict:
    """Remote readers visible on this participant. topic name -> type name."""
    from cyclonedds.builtin import BuiltinDataReader, BuiltinTopicDcpsSubscription

    reader = BuiltinDataReader(dp, BuiltinTopicDcpsSubscription)
    found: dict = {}
    for i in range(attempts):
        before = len(found)
        try:
            samples = reader.read(64)
        except Exception as e:
            _log(f"discover read fail: {e}", "WARN")
            break
        for sample in samples or []:
            name = getattr(sample, "topic_name", "") or ""
            if not name or name.startswith("DCPS"):
                continue
            found[name] = getattr(sample, "type_name", "") or ""
        # A new builtin reader often delivers the list in more than one read.
        # Returning on the first hit dropped topics, then later calls saw none.
        if found and i > 0 and len(found) == before:
            break
        if i + 1 < attempts:
            time.sleep(pause)
    return found


def _log(msg: str, level: str = "INFO") -> None:
    tq_log(f"media {msg}", level)


def find_ffmpeg() -> Optional[str]:
    env = os.environ.get("BUMI_FFMPEG", "").strip()
    if env and os.path.isfile(env):
        return env
    which = shutil.which("ffmpeg") or shutil.which("ffmpeg.exe")
    if which:
        return which

    roots = [
        r"C:\ffmpeg",
        r"C:\Program Files\ffmpeg",
        r"C:\Program Files\ffmpeg\ffmpeg-9.0.2-full_build",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "ffmpeg"),
    ]
    base = r"C:\Program Files\ffmpeg"
    if os.path.isdir(base):
        try:
            for name in os.listdir(base):
                roots.append(os.path.join(base, name))
        except Exception:
            pass

    seen = set()
    for root in roots:
        if not root or root in seen:
            continue
        seen.add(root)
        for rel in (os.path.join("bin", "ffmpeg.exe"), "ffmpeg.exe"):
            p = os.path.join(root, rel)
            if os.path.isfile(p):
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


class CycloneAudioBackend(MediaBackend):
    """Windows/Pad path: publish PCM with cyclonedds, no mediacontrol_py.

    Uses the BumiServer participant when bound, so discovery shares the robot
    network config. Topic and type come from a remote audio reader when one
    exists. audio_data is signed bytes (vector<char>), 2ch 16 kHz format=2.
    """

    name = "cyclone_dds"

    def __init__(self) -> None:
        self._shared_dp = None
        self._owned_dp = None
        self._writer = None
        self._stream_cls = None
        self._header_cls = None
        self._topic_name = ""
        self._type_name = ""
        self._discovered: dict = {}
        self.readers = 0

    def available(self) -> bool:
        try:
            import cyclonedds  # noqa: F401
            from cyclonedds.domain import DomainParticipant  # noqa: F401
            return True
        except Exception as e:
            _log(f"cyclonedds import fail: {e}", "WARN")
            return False

    def set_participant(self, dp) -> None:
        self._shared_dp = dp
        self._writer = None
        _log("cyclone audio bound to control participant")

    def _participant(self):
        if self._shared_dp is not None:
            return self._shared_dp
        if self._owned_dp is None:
            from cyclonedds.domain import DomainParticipant
            self._owned_dp = DomainParticipant()
        return self._owned_dp

    def _search_participants(self):
        """Control participant first, then other domains on the same peer list."""
        found_dps = []
        primary = self._participant()
        found_dps.append(primary)
        raw = os.environ.get("BUMI_AUDIO_DOMAINS", "1").strip()
        extra = getattr(self, "_extra_dps", None)
        if extra is None:
            self._extra_dps = {}
            extra = self._extra_dps
        from cyclonedds.domain import DomainParticipant
        for part in raw.split(","):
            part = part.strip()
            if not part.isdigit():
                continue
            domain_id = int(part)
            if domain_id == 0:
                continue
            if domain_id not in extra:
                try:
                    extra[domain_id] = DomainParticipant(domain_id)
                    _log(f"audio discovery participant domain={domain_id}")
                except Exception as e:
                    _log(f"audio domain {domain_id} skip: {e}", "WARN")
                    continue
            found_dps.append(extra[domain_id])
        return found_dps

    def _resolve_endpoint(self) -> None:
        env_topic = os.environ.get("BUMI_AUDIO_TOPIC", "").strip()
        env_type = os.environ.get("BUMI_AUDIO_TYPENAME", "").strip()
        merged = {}
        chosen_dp = None
        chosen_audio = None
        for dp in self._search_participants():
            found = discover_subscriptions(dp, attempts=4, pause=0.15)
            for name, typ in found.items():
                merged.setdefault(name, typ)
            if chosen_audio is not None:
                continue
            audio = sorted(
                ((n, t) for n, t in found.items() if _audio_score(n, t) < 99 and not _is_motion_topic(n)),
                key=lambda it: _audio_score(it[0], it[1]),
            )
            if audio:
                chosen_dp = dp
                chosen_audio = audio[0]
        if not merged and self._discovered:
            merged = dict(self._discovered)
            _log(
                "dds readers empty, reuse last: "
                + ", ".join(list(merged.keys())[:12])
            )
        elif merged:
            self._discovered = merged
            _log("dds readers " + ", ".join(f"{n} [{t}]" for n, t in list(merged.items())[:12]))
        else:
            _log("dds readers none", "WARN")

        peer_note = os.environ.get("BUMI_DDS_PEERS", "").strip() or os.environ.get(
            "BUMI_ROBOT_IP", "192.168.55.102"
        ).strip()
        motion = [n for n in merged if _is_motion_topic(n)]
        if env_topic:
            topic = env_topic
            typ = env_type or merged.get(env_topic) or "agent::audio::Stream"
            dp = chosen_dp or self._participant()
        elif chosen_audio and chosen_dp is not None:
            topic, typ = chosen_audio
            if env_type:
                typ = env_type
            dp = chosen_dp
            _log(f"audio reader picked topic={topic} type={typ}")
        elif motion:
            shown = ", ".join(list(merged.keys())[:12])
            raise NoAudioSubscriber(
                f"同一条 DDS（对端 {peer_note}）上只有动作话题，没有音频订阅。"
                f"机身 MediaController 未在该网络监听播放。发现: {shown}"
            )
        else:
            shown = ", ".join(list(merged.keys())[:12]) or "无"
            raise NoAudioSubscriber(
                f"同一条 DDS（对端 {peer_note}）上没有音频订阅。"
                f"机身 MediaController 未在该网络监听播放。发现: {shown}"
            )
        self._open_writer(dp, topic, typ or "agent::audio::Stream")

    def _open_writer(self, dp, topic_name: str, type_name: str) -> None:
        if (
            self._writer is not None
            and self._topic_name == topic_name
            and self._type_name == type_name
            and getattr(self, "_writer_dp", None) is dp
        ):
            return
        from cyclonedds.topic import Topic
        from cyclonedds.pub import DataWriter
        from cyclonedds.qos import Qos, Policy

        header_name = _infer_header(type_name)
        header_cls, stream_cls = make_audio_types(header_name, type_name)
        qos = Qos(Policy.Reliability.Reliable(0))
        topic = Topic(dp, topic_name, stream_cls, qos=qos)
        self._writer = DataWriter(dp, topic)
        self._writer_dp = dp
        self._stream_cls = stream_cls
        self._header_cls = header_cls
        self._topic_name = topic_name
        self._type_name = type_name
        _log(f"cyclone writer topic={topic_name} type={type_name} header={header_name}")

    def _matched_readers(self) -> int:
        try:
            st = self._writer.get_publication_matched_status()
            return int(getattr(st, "current_count", 0) or 0)
        except Exception as e:
            _log(f"match status skip: {e}", "WARN")
            return 0

    def play_wav(self, wav_path: str, stop_event: threading.Event) -> None:
        self._resolve_endpoint()
        pcm, ch, sr = read_wav_int16(wav_path)
        pcm2 = to_2ch(pcm, ch)
        if sr != 16000:
            _log(f"WARN sample_rate={sr} (expect 16000)", "WARN")
        frame = max(1, (sr // 50) * 2)  # 20ms, 2ch int16
        Stream = self._stream_cls
        Header = self._header_cls
        offset = 0
        frames_sent = 0
        self.readers = 0
        t0 = time.time()
        while offset < len(pcm2):
            if stop_event.is_set():
                _log("playback stopped by client")
                break
            chunk = pcm2[offset : offset + frame]
            raw = chunk.tobytes()
            samples = [b - 256 if b > 127 else b for b in raw]
            now = int(time.time() * 1e6)
            stream = Stream()
            stream.header = Header(message_id=frames_sent, timestamp_us=now, sn="")
            stream.timestamp_us = now
            stream.channels = 2
            stream.sample_rate = int(sr)
            stream.format = 2
            stream.duration_ms = max(1, (len(chunk) // 2) * 1000 // sr)
            stream.audio_data = samples
            self._writer.write(stream)
            frames_sent += 1
            if frames_sent == 1:
                deadline = time.time() + 1.0
                while time.time() < deadline and not stop_event.is_set():
                    self.readers = self._matched_readers()
                    if self.readers:
                        break
                    time.sleep(0.05)
                _log(f"audio writer readers={self.readers} topic={self._topic_name}")
                hook = getattr(self, "_on_match", None)
                if hook:
                    try:
                        hook(self.readers)
                    except Exception:
                        pass
                if stop_event.is_set():
                    _log("playback stopped by client")
                    break
                if not self.readers:
                    shown = ", ".join(list(self._discovered.keys())[:12]) or "无"
                    raise NoAudioSubscriber(
                        f"机身未订阅音频话题 {self._topic_name}（类型 {self._type_name}）。发现: {shown}"
                    )
            offset += frame
            time.sleep(0.02)
        dur = time.time() - t0
        _log(f"playback done frames={frames_sent} wall={dur:.1f}s readers={self.readers}")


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
    """One clip at a time. A new page replaces the clip in progress."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._gen = 0
        self._pending: Optional[tuple] = None
        self._backend: Optional[MediaBackend] = None
        self._state = {
            "status": "idle",  # idle|playing|error
            "backend": None,
            "bytes": 0,
            "error": None,
            "media_ok": False,
            "last_ok": None,
            "ffmpeg": find_ffmpeg(),
            "gen": 0,
            "readers": None,
            "topic": None,
            "type_name": None,
            "discovered": [],
        }
        self._pick_backend()
        self._worker = threading.Thread(target=self._loop, daemon=True, name="robot-speak")
        self._worker.start()

    def _pick_backend(self) -> None:
        candidates: list[MediaBackend] = [
            MediaControlPyBackend(),
            CycloneAudioBackend(),
            ExampleMediaCliBackend(),
        ]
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
            "无音频后端。需要 cyclonedds、mediacontrol_py，或 BUMI_EXAMPLE_MEDIA"
        )
        _log(self._state["error"], "WARN")

    def status(self) -> dict[str, Any]:
        with self._lock:
            st = dict(self._state)
            st["ffmpeg"] = find_ffmpeg()
            return st

    def _write_state(self, gen: int, **fields: Any) -> bool:
        with self._cv:
            if self._gen != gen:
                return False
            with self._lock:
                self._state["gen"] = gen
                self._state.update(fields)
        return True

    def stop(self) -> None:
        with self._cv:
            self._gen += 1
            self._pending = None
            self._stop.set()
            self._cv.notify_all()
        _log("stop requested")

    def _loop(self) -> None:
        while True:
            with self._cv:
                while self._pending is None:
                    self._cv.wait()
                gen, raw = self._pending
                self._pending = None
            if self._gen != gen:
                continue
            self._stop.clear()
            if self._gen != gen:
                continue
            self._play_one(gen, raw)

    def _play_one(self, gen: int, raw: bytes) -> None:
        tmp_mp3 = None
        tmp_wav = None
        backend = self._backend
        if backend is None:
            self._write_state(gen, status="error", error="media backend unavailable", last_ok=False)
            return
        backend.readers = 0
        try:
            if not self._write_state(
                gen,
                status="playing",
                bytes=len(raw),
                error=None,
                last_ok=None,
                readers=None,
            ):
                return
            fd, tmp_mp3 = tempfile.mkstemp(suffix=".mp3")
            os.close(fd)
            with open(tmp_mp3, "wb") as f:
                f.write(raw)
            fd2, tmp_wav = tempfile.mkstemp(suffix=".wav")
            os.close(fd2)
            _log(f"decode {len(raw)} bytes to wav")
            mp3_to_wav_pcm16_2ch_16k(tmp_mp3, tmp_wav)
            if self._gen != gen or self._stop.is_set():
                self._write_state(gen, status="idle", last_ok=None)
                return
            backend.readers = 0

            def _on_match(n: int, _gen: int = gen, _backend: MediaBackend = backend) -> None:
                self._write_state(
                    _gen,
                    readers=n,
                    topic=getattr(_backend, "_topic_name", None),
                    type_name=getattr(_backend, "_type_name", None),
                    discovered=list(getattr(_backend, "_discovered", {}) or []),
                )

            backend._on_match = _on_match  # type: ignore[attr-defined]
            backend.prepare_classroom()
            try:
                backend.play_wav(tmp_wav, self._stop)
            finally:
                backend.restore_classroom()
            readers = getattr(backend, "readers", None)
            topic = getattr(backend, "_topic_name", None)
            type_name = getattr(backend, "_type_name", None)
            discovered = list(getattr(backend, "_discovered", {}) or [])
            if self._gen != gen or self._stop.is_set():
                self._write_state(
                    gen,
                    status="idle",
                    last_ok=None,
                    readers=readers,
                    topic=topic,
                    type_name=type_name,
                    discovered=discovered,
                )
                return
            self._write_state(
                gen,
                status="idle",
                last_ok=True,
                error=None,
                readers=readers,
                topic=topic,
                type_name=type_name,
                discovered=discovered,
            )
            _log("robot_speak OK")
        except Exception as e:
            if self._write_state(gen, status="error", error=str(e), last_ok=False,
                                 readers=getattr(backend, "readers", 0),
                                 topic=getattr(backend, "_topic_name", None),
                                 type_name=getattr(backend, "_type_name", None),
                                 discovered=list(getattr(backend, "_discovered", {}) or [])):
                _log(f"robot_speak FAIL: {e}", "ERROR")
        finally:
            for p in (tmp_mp3, tmp_wav):
                if p:
                    try:
                        os.unlink(p)
                    except Exception:
                        pass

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

        if not self._backend or not self._state.get("media_ok"):
            self._pick_backend()
        if not self._backend:
            err = self._state.get("error") or "media backend unavailable"
            _log(err, "ERROR")
            return {"ok": False, "error": err, "media_ok": False}

        with self._cv:
            self._gen += 1
            gen = self._gen
            self._pending = (gen, raw)
            self._stop.set()
            self._cv.notify()
        deadline = time.time() + 20
        while time.time() < deadline:
            with self._cv:
                current = self._gen
            with self._lock:
                st = dict(self._state)
            base = {
                "bytes": len(raw),
                "backend": st.get("backend"),
                "media_ok": True,
                "topic": st.get("topic"),
                "readers": st.get("readers"),
            }
            if current != gen:
                return {"ok": False, "error": "已被下一条旁白替换", "replaced": True, **base}
            readers_now = int(getattr(self._backend, "readers", 0) or 0)
            if st.get("gen") == gen and readers_now:
                base["readers"] = readers_now
                base["topic"] = getattr(self._backend, "_topic_name", None)
                return {"ok": True, "queued": True, **base}
            if st.get("gen") == gen and st.get("status") == "error":
                return {"ok": False, "error": st.get("error"), **base}
            if st.get("gen") == gen and st.get("status") == "idle" and st.get("last_ok"):
                return {"ok": True, "queued": True, **base}
            time.sleep(0.05)
        return {
            "ok": False,
            "error": "等待机身音频订阅超时",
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


def bind_domain_participant(dp) -> None:
    """Reuse the control DomainParticipant so audio discovery sees the robot."""
    player = get_player()
    backend = player._backend
    if isinstance(backend, CycloneAudioBackend):
        backend.set_participant(dp)
