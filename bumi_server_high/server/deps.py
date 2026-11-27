"""Shared runtime state and helpers."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime
from typing import Optional

from flask import jsonify, request

from bumi_control.types import pack_cmd_axes
from bumi_server_high.backends.dds_high import BumiDDS
from bumi_server_high.core.paths import LOCAL_IP, get_robot_media_player
from bumi_server_high.core.runtime_log import LOG_FILE, _BOOT_TS, _read_log_file_text

bumi: Optional[BumiDDS] = None

CORS_ORIGINS = (
    "https://tanqi.minervaedu.app",
    "http://127.0.0.1:9550",
    "http://localhost:9550",
)

_HTTP_LOG_SKIP = {
    "/api/state", "/api/state/stream", "/api/log", "/api/log/full", "/api/log/download",
    "/api/robot_speak/status", "/api/diag",
}

def log_bundle_header() -> str:
    """Prefix pasted into copy/download so support sees context."""
    lines = [
        "======== BUMI SERVER LOG BUNDLE ========",
        f"generated={datetime.now().isoformat(timespec='seconds')}",
        f"log_file={LOG_FILE}",
        f"uptime_sec={int(time.time() - _BOOT_TS)}",
        f"python={sys.version.split()[0]} frozen={getattr(sys, 'frozen', False)}",
        f"cwd={os.getcwd()}",
        f"LOCAL_IP={LOCAL_IP}",
    ]
    if bumi:
        try:
            st = bumi.get_state()
            lines.append(
                f"mode={st.get('mode')}({st.get('mode_name')}) batt={st.get('battery')}% "
                f"pose={st.get('pose')} connected={st.get('connected')} frames={st.get('frames')} "
                f"arm_err={st.get('arm_errors')} leg_err={st.get('leg_errors')}"
            )
            lines.append(
                f"cmd_readers={cmd_reader_count()} "
                f"ignore_leg_gate={st.get('ignore_leg_gate')} "
                f"leg_blocked={st.get('leg_blocked')} "
                f"teach_gate_ok={st.get('teach_gate_ok')} "
                f"force_failed={st.get('force_failed')} "
                f"mode_op_busy={st.get('mode_op_busy')}"
            )
            acc = st.get("accel") or []
            if len(acc) >= 3:
                lines.append(
                    f"accel=[{acc[0]:.2f},{acc[1]:.2f},{acc[2]:.2f}] "
                    f"reset_hint={st.get('reset_hint') or '-'}"
                )
            sess = st.get("session") or {}
            lines.append(
                f"session={sess.get('session')} op_tag={sess.get('op_tag')} "
                f"op_busy={sess.get('op_busy')}"
            )
            health = st.get("health") or {}
            if health:
                lines.append(
                    f"health ok={health.get('ok')} stale={health.get('status_stale')} "
                    f"no_readers={health.get('no_cmd_readers')} "
                    f"play_stuck={health.get('play_stuck')} "
                    f"hint={health.get('hint') or '-'}"
                )
            try:
                lines.append(bumi._diag_line("bundle"))
            except Exception:
                pass
        except Exception as e:
            lines.append(f"state_err={e}")
    else:
        lines.append("bumi=None (DDS controller not ready)")
    lines.append("======== LOG BODY ========")
    return "\n".join(lines) + "\n"


# ── DDS Controller ─────────────────────────────────────────────────────────
# ── Flask ───────────────────────────────────────────────────────────────────

def cmd_reader_count() -> int:
    """How many DDS subscribers are matched on ControlCmd writer. -1 if unknown."""
    if not bumi or not bumi.cw:
        return 0
    try:
        return int(bumi.cw.get_publication_matched_status().current_count)
    except Exception:
        return -1


def dds_cmd_ready():
    """Reject motion when robot is not matched — avoids HTTP 200 fake success."""
    if not bumi or not bumi.cw:
        return False, (jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503)
    n = cmd_reader_count()
    health = None
    try:
        health = bumi.watchdog.evaluate(
            last_status_t=getattr(bumi, "_last_status_t", 0.0) or 0.0,
            cmd_readers=n,
            mode=bumi.mode,
            connected=bool(bumi.connected),
        ).as_dict()
    except Exception:
        health = None
    if n == 0:
        bumi._add_log("REJECT cmd/jog: CmdWriter readers=0 (dds_unmatched)")
        payload = {
            "ok": False,
            "error": "机器人链路断开（CmdWriter 无订阅者）",
            "dds_unmatched": True,
            "mode": bumi.mode,
        }
        if health is not None:
            payload["health"] = health
        return False, (jsonify(payload), 503)
    return True, None



ZERO_AXES = {5, 6, 8, 9, 12, 13, 17}  # start, switch, saveteach, endteach, falltostand, standtofall, default

# ── Classroom TTS playback (Pad → Vonets → this host speakers / near Bumi) ──
_speak_lock = threading.Lock()
_speak_proc = None  # type: ignore
_speak_thread = None


def stop_speak_locked():
    global _speak_proc
    if _speak_proc is not None:
        try:
            _speak_proc.terminate()
        except Exception:
            pass
        try:
            _speak_proc.kill()
        except Exception:
            pass
        _speak_proc = None


def play_mp3_file(path: str) -> tuple[bool, str]:
    """Play mp3 on this host (PC/phone near robot). Returns (ok, how)."""
    global _speak_proc
    # 1) ffplay (ffmpeg)
    for bin_name in ("ffplay", "ffplay.exe"):
        try:
            _speak_proc = subprocess.Popen(
                [bin_name, "-nodisp", "-autoexit", "-loglevel", "quiet", path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _speak_proc.wait()
            _speak_proc = None
            return True, "ffplay"
        except FileNotFoundError:
            continue
        except Exception as e:
            _speak_proc = None
            return False, f"ffplay: {e}"

    # 2) Termux media player (Android phone master)
    try:
        r = subprocess.run(
            ["termux-media-player", "play", path],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if r.returncode == 0:
            return True, "termux-media-player"
    except FileNotFoundError:
        pass
    except Exception as e:
        return False, f"termux: {e}"

    # 3) Windows: PowerShell + NAudio-less fallback via wmplayer / start
    if sys.platform == "win32":
        try:
            ps = (
                f"$p = New-Object -ComObject WMPlayer.OCX.7; "
                f"$m = $p.newMedia('{path.replace(chr(39), chr(39)+chr(39))}'); "
                f"$p.currentPlaylist.clear(); $p.currentPlaylist.appendItem($m); "
                f"$p.controls.play(); "
                f"while ($p.playState -eq 3) {{ Start-Sleep -Milliseconds 200 }}; "
                f"$p.close()"
            )
            _speak_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _speak_proc.wait()
            _speak_proc = None
            return True, "wmplayer"
        except Exception as e:
            _speak_proc = None
            return False, f"wmplayer: {e}"

    return False, "no player (install ffmpeg ffplay or use Termux)"



_jog_lock = threading.Lock()
_jog_stop = threading.Event()
_jog_thread = None


def jog_halt():
    """Stop the walk repeater. Does not send DEFAULT."""
    global _jog_thread
    _jog_stop.set()
    with _jog_lock:
        t = _jog_thread
        _jog_thread = None
    if t and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=0.4)
    _jog_stop.clear()


def jog_start(ver: float, hor: float):
    """Hold-to-walk repeater.

    Official move loops stream axes with DEFAULT after walk mode is active;
    WALK is only used to enter mode when needed. Repeating WALK every tick can
    starve forward gait on some firmwares while yaw still looks fine.
    """
    global _jog_thread
    jog_halt()
    _jog_stop.clear()
    pack = os.environ.get("BUMI_CMD_PACK", "hy0")
    wire = pack_cmd_axes(ver, hor)

    def loop():
        n = 0
        while not _jog_stop.is_set():
            if bumi and bumi.cw:
                mode = int(getattr(bumi, "mode", -1) or -1)
                # Enter walk once if not already in mode 2; then stream DEFAULT+axes.
                action = 0 if (n == 0 and mode != 2) else 17
                bumi.send(action, ver=ver, hor=hor, log=(n < 2))
            n += 1
            if _jog_stop.wait(0.05):
                break

    with _jog_lock:
        _jog_thread = threading.Thread(target=loop, name="walk-jog", daemon=True)
        _jog_thread.start()
    if bumi:
        bumi._add_log(
            f"JOG walk start ver={ver:.2f} hor={hor:.2f} "
            f"pack={pack} wire_axes={wire}"
        )



def port_occupied(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def existing_server_hint(port: int) -> str:
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1.0) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        logf = data.get("log_file") or "?"
        mode = data.get("mode", "?")
        return f"已有实例 log={logf} mode={mode} connected={data.get('connected')}"
    except Exception:
        return "端口已被占用（多半是之前没关的 BumiServer 窗口）"

def media_proxy_base() -> str:
    """Ubuntu MediaController proxy. Empty string disables it."""
    raw = os.environ.get("BUMI_MEDIA_PROXY", "http://127.0.0.1:9551").strip().rstrip("/")
    if raw.lower() in ("", "0", "off", "false", "no"):
        return ""
    return raw


def proxy_json(method: str, path: str, payload=None, timeout: float = 8):
    """Return (http_status_or_None, body). None status means the proxy is down."""
    import urllib.error
    import urllib.request

    base = _media_proxy_base()
    if not base:
        return None, {}
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            body = json.loads(raw) if raw else {}
            return resp.status, body
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw else {}
        except Exception:
            body = {"ok": False, "error": raw or str(e)}
        return e.code, body
    except Exception as e:
        return None, {"ok": False, "error": str(e)}


