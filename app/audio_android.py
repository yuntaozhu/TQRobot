"""
Bumi Voice Robot — Audio Module (Cross-Platform)

Supports:
  - PC (Windows/macOS/Linux): sounddevice + numpy + scipy
  - Android (Termux): termux-microphone-record + termux-media-player

All audio is 16kHz, 16-bit, mono WAV.
"""

import os
import sys
import time
import subprocess
import tempfile


SAMPLE_RATE = 16000
CHANNELS = 1

# ─── Platform Detection ──────────────────────────────────────────────────

IS_ANDROID = "ANDROID_ROOT" in os.environ or "TERMUX_VERSION" in os.environ

# Lazy imports for PC-only dependencies
_sd = None
_np = None
_wavfile = None

def _ensure_pc_audio():
    """Import PC audio libs (lazy, fails gracefully on import error)."""
    global _sd, _np, _wavfile
    if _sd is None:
        try:
            import sounddevice as _sd
            import numpy as _np
            from scipy.io.wavfile import write as _wavfile
        except ImportError:
            pass


# ─── Audio Recording ─────────────────────────────────────────────────────

def record_audio(filename: str = "voice_input.wav",
                 duration: float = 5.0,
                 fs: int = SAMPLE_RATE) -> bool:
    """Record fixed-duration audio. Returns True on success."""
    if IS_ANDROID:
        return _record_android(filename, duration, fs)
    else:
        return _record_pc(filename, duration, fs)


def record_audio_vad(filename: str = "voice_input.wav",
                     fs: int = SAMPLE_RATE,
                     silence_timeout: float = 1.5,
                     threshold: float = 600.0) -> bool:
    """Record with Voice Activity Detection. Auto-stops on silence.

    Returns True if speech was detected and saved, False otherwise.
    """
    if IS_ANDROID:
        # Android: use termux-microphone-record with manual stop
        print("🎤 请直接说话，说完后按 Ctrl+C 停止录音...")
        return _record_android_interactive(filename, fs)
    else:
        return _record_pc_vad(filename, fs, silence_timeout, threshold)


def record_audio_interactive(filename: str = "voice_input.wav",
                             fs: int = SAMPLE_RATE) -> bool:
    """Interactive recording: press Enter to start, Enter to stop."""
    if IS_ANDROID:
        print("🎤 按 Enter 开始录音...")
        input()
        return _record_android_interactive(filename, fs)
    else:
        return _record_pc_interactive(filename, fs)


# ─── PC Implementation ───────────────────────────────────────────────────

def _record_pc(filename: str, duration: float, fs: int) -> bool:
    """Record on PC using sounddevice."""
    _ensure_pc_audio()
    if _sd is None:
        print("[ERROR] Install sounddevice: pip install sounddevice numpy scipy")
        return False

    print(f"🎙️ 录音 {duration}s... 开始说话！")
    try:
        recording = _sd.rec(int(duration * fs), samplerate=fs,
                            channels=CHANNELS, dtype='int16')
        _sd.wait()
        _wavfile(filename, fs, recording)
        print(f"✓ 录音已保存: {filename}")
        return True
    except Exception as e:
        print(f"[ERROR] 录音失败: {e}")
        return False


def _record_pc_vad(filename: str, fs: int,
                   silence_timeout: float, threshold: float) -> bool:
    """Record on PC with auto VAD."""
    _ensure_pc_audio()
    if _sd is None:
        print("[ERROR] Install sounddevice: pip install sounddevice numpy scipy")
        return False

    import queue
    q = queue.Queue()

    state = {"status": 0, "last_active": time.time(), "chunks": []}

    def callback(indata, frames, time_info, status):
        if status:
            print(status, file=sys.stderr)
        amp = _np.max(_np.abs(indata))
        now = time.time()

        if state["status"] == 0:
            if amp > threshold:
                state["status"] = 1
                state["last_active"] = now
                print("\n🎙️ 检测到声音，正在听...")
                state["chunks"].append(indata.copy())
        elif state["status"] == 1:
            state["chunks"].append(indata.copy())
            if amp > threshold:
                state["last_active"] = now
            elif now - state["last_active"] > silence_timeout:
                state["status"] = 2
                print("🤫 静音检测，录音结束。")
                raise _sd.CallbackStop()

    print("\n🎧 全自动语音模式 — 直接说话即可...")

    try:
        stream = _sd.InputStream(samplerate=fs, channels=CHANNELS,
                                 dtype='int16', callback=callback,
                                 blocksize=2048)
        with stream:
            while state["status"] < 2:
                time.sleep(0.1)
    except _sd.CallbackStop:
        pass
    except KeyboardInterrupt:
        print("\n[退出录音]")
        return False
    except Exception as e:
        print(f"[ERROR] VAD录音失败: {e}")
        return False

    if not state["chunks"]:
        print("未检测到声音。")
        return False

    audio_np = _np.concatenate(state["chunks"], axis=0)
    _wavfile(filename, fs, audio_np)
    print(f"✓ 录音已保存: {filename} ({len(audio_np)/fs:.1f}s)")
    return True


def _record_pc_interactive(filename: str, fs: int) -> bool:
    """Record on PC with manual enter-to-stop."""
    _ensure_pc_audio()
    if _sd is None:
        print("[ERROR] Install sounddevice: pip install sounddevice numpy scipy")
        return False

    import queue
    q = queue.Queue()

    def callback(indata, frames, time_info, status):
        if status:
            print(status, file=sys.stderr)
        q.put(indata.copy())

    print("🔴 正在录音... 按 Enter 停止录音。")

    try:
        stream = _sd.InputStream(samplerate=fs, channels=CHANNELS,
                                 dtype='int16', callback=callback)
        with stream:
            input()  # Block until Enter
    except Exception as e:
        print(f"[ERROR] 录音失败: {e}")
        return False

    chunks = []
    while not q.empty():
        chunks.append(q.get())

    if not chunks:
        print("未检测到声音。")
        return False

    audio_np = _np.concatenate(chunks, axis=0)
    _wavfile(filename, fs, audio_np)
    print(f"✓ 录音已保存: {filename} ({len(audio_np)/fs:.1f}s)")
    return True


# ─── Android (Termux) Implementation ─────────────────────────────────────

def _record_android(filename: str, duration: float, fs: int) -> bool:
    """Record on Android. Tries termux-microphone-record, falls back to system recorder."""
    # Method 1: termux-microphone-record (needs termux-api APK from F-Droid)
    if _check_cmd("termux-microphone-record"):
        return _record_via_termux_mic(filename, duration, fs)

    # Method 2: Launch system sound recorder (user must press record/stop)
    print("⚠️ termux-api APK 未安装，无法自动录音")
    print("   使用系统录音机代替（需手动操作）...")
    return _record_via_system_app(filename)


def _check_cmd(cmd: str) -> bool:
    """Check if a command is available."""
    try:
        subprocess.run(["which", cmd], capture_output=True)
        return True
    except Exception:
        return False


def _record_via_termux_mic(filename: str, duration: float, fs: int) -> bool:
    tmp_file = "/data/data/com.termux/files/home/tmp_record.wav"
    try:
        subprocess.run(["termux-microphone-record", "-q"], capture_output=True)
        subprocess.run(
            ["termux-microphone-record",
             "-f", tmp_file, "-l", str(int(duration)), "-r", str(fs)],
            check=True, timeout=int(duration) + 5
        )
        if os.path.exists(tmp_file):
            os.rename(tmp_file, filename)
            print(f"✓ 录音已保存: {filename}")
            return True
    except Exception as e:
        print(f"[ERROR] 录音失败: {e}")
    return False


def _record_via_system_app(filename: str) -> bool:
    """Launch Android system sound recorder (user operated, saves to Downloads)."""
    try:
        subprocess.run([
            "am", "start", "-a", "android.provider.MediaStore.RECORD_SOUND"
        ], timeout=5)
        print("   请在系统录音机中点击录音，完成后保存到 Downloads/")
        print("   然后使用: python app/voice_robot.py --mode text")
        return False
    except Exception:
        return False


def _record_android_interactive(filename: str, fs: int) -> bool:
    """Record on Android interactively (stops on Ctrl+C)."""
    if _check_cmd("termux-microphone-record"):
        return _record_interactive_termux(filename, fs)
    return _record_via_system_app(filename)


def _record_interactive_termux(filename: str, fs: int) -> bool:
    tmp_file = "/data/data/com.termux/files/home/tmp_record.wav"
    try:
        subprocess.run(["termux-microphone-record", "-q"], capture_output=True)
        proc = subprocess.Popen(
            ["termux-microphone-record",
             "-f", tmp_file,
             "-l", "120",
             "-r", str(fs)]
        )
        try:
            proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            proc.wait(timeout=3)
            print("\n录音已停止。")
        if os.path.exists(tmp_file):
            os.rename(tmp_file, filename)
            print(f"✓ 录音已保存: {filename}")
            return True
    except Exception as e:
        print(f"[ERROR] 录音失败: {e}")
    return False


# ─── Audio Playback ──────────────────────────────────────────────────────

def play_audio(filepath: str) -> bool:
    """Play audio file. Returns True on success."""
    if not os.path.exists(filepath):
        print(f"[ERROR] 音频文件不存在: {filepath}")
        return False

    print(f"🔊 播放语音: {os.path.basename(filepath)}")

    if IS_ANDROID:
        return _play_android(filepath)
    else:
        return _play_pc(filepath)


def _play_pc(filepath: str) -> bool:
    """Play audio on PC using system-appropriate player."""
    abs_path = os.path.abspath(filepath)

    if sys.platform == "win32":
        # Windows: use PowerShell Media.SoundPlayer (WAV) or WMPlayer (MP3)
        try:
            if filepath.endswith('.wav'):
                subprocess.run(
                    ["powershell", "-c",
                     f"(New-Object Media.SoundPlayer '{abs_path}').PlaySync();"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=30)
            else:
                subprocess.run(
                    ["powershell", "-c",
                     f"$m = New-Object -ComObject WMPlayer.OCX; "
                     f"$m.URL = '{abs_path}'; "
                     f"while($m.playState -ne 1) {{ Start-Sleep -m 100 }}"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=30)
            return True
        except Exception:
            pass

    elif sys.platform == "darwin":
        try:
            subprocess.run(["afplay", filepath], check=True, timeout=30)
            return True
        except Exception:
            pass

    elif sys.platform.startswith("linux"):
        for player in ['paplay', 'aplay', 'mpv', 'ffplay']:
            try:
                if player == 'ffplay':
                    subprocess.run([player, '-nodisp', '-autoexit',
                                    '-loglevel', 'quiet', filepath],
                                   timeout=30)
                else:
                    subprocess.run([player, filepath], timeout=30)
                return True
            except Exception:
                continue

    # Fallback: try sounddevice
    try:
        import soundfile as sf
        data, fs = sf.read(filepath)
        import sounddevice as sd
        sd.play(data, fs)
        sd.wait()
        return True
    except ImportError:
        pass

    print(f"⚠️ 无法播放音频，文件已保存到: {filepath}")
    return False


def _play_android(filepath: str) -> bool:
    """Play audio on Android using termux-open (built-in, no extra APK needed)."""
    abs_path = os.path.abspath(filepath)

    # 1. Use termux-open (part of termux-tools, always installed)
    #    This shares files via Android content provider to system apps
    try:
        result = subprocess.run(
            ["termux-open", abs_path],
            timeout=10
        )
        if result.returncode == 0:
            print("✓ 已发送到系统播放器")
            return True
    except Exception:
        pass

    # 2. Fallback: try am start intent directly
    try:
        subprocess.run(
            ["am", "start", "-a", "android.intent.action.VIEW",
             "-d", f"file://{abs_path}",
             "-t", "audio/*"],
            timeout=5
        )
        return True
    except Exception:
        pass

    # 3. Last resort: termux-media-player (needs termux-api APK)
    try:
        subprocess.run(["termux-media-player", "play", abs_path], timeout=5)
        return True
    except Exception:
        pass

    print(f"⚠️ 无法自动播放，文件: {filepath}")
    return False
