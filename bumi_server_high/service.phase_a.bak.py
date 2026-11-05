"""BumiServer High service: DDS controller + Flask routes."""
from __future__ import annotations

import sys, os, json, time, logging, threading, re, traceback, socket, subprocess
from datetime import datetime

from flask import Flask, request, jsonify, render_template_string, send_from_directory, Response, make_response
from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode, cmd_axes_len, pack_cmd_axes
from bumi_control import MODE_NAMES, MOTOR_IDS

from bumi_server_high.core import paths as _paths
from bumi_server_high.core.paths import (
    DATA_DIR, DDS_PATH, LOCAL_IP, PROJECT_DIR, SCRIPTS_DIR, ROBOT_IP,
    init_logger, tq_log, tq_log_path, tq_log_dir, _is_frozen,
    bind_domain_participant, get_robot_media_player, _MEDIA_IMPORT_ERR,
)
from bumi_server_high.core.constants import (
    ACTIONS, STATUS_TOPIC, CMD_TOPIC, SETMODE_TOPIC,
)
from bumi_server_high.teach.home_ui import UI_HTML
from bumi_server_high.teach.workbench_ui import TEACH_HTML
from bumi_server_high.teach.slots_handoff import (
    TEACH_SLOTS_DATA, COURSE_HINTS,
    _desktop_dir, _teach_handoff_dirs, _write_teach_handoff,
)

from bumi_server_high.core.runtime_log import (
    LOG_DIR, LOG_FILE, LOG_RING_MAX, LOG_EXPORT_MAX_BYTES, _BOOT_TS,
    _read_log_file_text,
)
from bumi_server_high.backends.dds_high import BumiDDS

def _log_bundle_header() -> str:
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
            lines.append(f"cmd_readers={_cmd_reader_count()}")
        except Exception as e:
            lines.append(f"state_err={e}")
    else:
        lines.append("bumi=None (DDS controller not ready)")
    lines.append("======== LOG BODY ========")
    return "\n".join(lines) + "\n"


# ── DDS Controller ─────────────────────────────────────────────────────────
# ── Flask ───────────────────────────────────────────────────────────────────
app = Flask(__name__)
bumi: BumiDDS = None
CORS_ORIGINS = (
    "https://tanqi.minervaedu.app",
    "http://127.0.0.1:9550",
    "http://localhost:9550",
)


@app.before_request
def _cors_preflight():
    if request.method == "OPTIONS":
        return ("", 204)


_HTTP_LOG_SKIP = {
    "/api/state", "/api/log", "/api/log/full", "/api/log/download",
    "/api/robot_speak/status", "/api/diag",
}


@app.after_request
def _cors_headers(resp):
    # Track non-poll HTTP for support dumps (skip high-frequency polls)
    try:
        path = request.path or ""
        if (
            bumi
            and path.startswith("/api/")
            and path not in _HTTP_LOG_SKIP
            and request.method != "OPTIONS"
        ):
            bumi._add_log(f"HTTP {request.method} {path} → {resp.status_code}")
    except Exception:
        pass
    origin = request.headers.get("Origin", "")
    if origin in CORS_ORIGINS or origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:"):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.route("/api/state")
def api_state():
    if not bumi: return jsonify({"ok": False})
    return jsonify({"ok": True, **bumi.get_state()})


@app.route("/api/log")
def api_log():
    if not bumi:
        return jsonify({"ok": False, "entries": [], "log_file": LOG_FILE})
    # Backward compatible: still accept array consumers; prefer object with meta
    entries = [{"t": t, "msg": m} for t, m in bumi.log[-500:]]
    if request.args.get("raw") == "1":
        return jsonify(entries)
    return jsonify({
        "ok": True,
        "entries": entries,
        "count": len(entries),
        "ring_max": LOG_RING_MAX,
        "log_file": LOG_FILE,
        "uptime_sec": int(time.time() - _BOOT_TS),
    })


@app.route("/api/log/full")
def api_log_full():
    """Full runtime log for one-click copy (file + header)."""
    text, meta = _read_log_file_text()
    header = _log_bundle_header()
    if not text and bumi:
        # Fallback to memory ring if file unreadable
        with bumi._lock:
            text = "\n".join(f"[{t}] {m}" for t, m in bumi.log)
        meta["source"] = "memory"
    else:
        meta["source"] = "file"
    body = header + text
    if bumi:
        bumi._add_log(
            f"SYS export full log bytes={len(body.encode('utf-8'))} "
            f"truncated={meta.get('truncated')} source={meta.get('source')}"
        )
    return jsonify({
        "ok": True,
        "text": body,
        "chars": len(body),
        "meta": meta,
        "log_file": LOG_FILE,
    })


@app.route("/api/log/download")
def api_log_download():
    """Download current session log as .txt attachment."""
    from flask import Response
    text, meta = _read_log_file_text()
    header = _log_bundle_header()
    if not text and bumi:
        with bumi._lock:
            text = "\n".join(f"[{t}] {m}" for t, m in bumi.log)
    body = header + text
    if bumi:
        bumi._add_log(f"SYS download log bytes={len(body.encode('utf-8'))} truncated={meta.get('truncated')}")
    name = os.path.basename(LOG_FILE) or "bumi_server.log"
    if not name.endswith(".log"):
        name += ".log"
    return Response(
        body,
        mimetype="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Bumi-Log-Bytes": str(meta.get("bytes", 0)),
            "X-Bumi-Log-Truncated": "1" if meta.get("truncated") else "0",
        },
    )


def _cmd_reader_count() -> int:
    """How many DDS subscribers are matched on ControlCmd writer. -1 if unknown."""
    if not bumi or not bumi.cw:
        return 0
    try:
        return int(bumi.cw.get_publication_matched_status().current_count)
    except Exception:
        return -1


def _dds_cmd_ready():
    """Reject motion when robot is not matched — avoids HTTP 200 fake success."""
    if not bumi or not bumi.cw:
        return False, (jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503)
    n = _cmd_reader_count()
    if n == 0:
        bumi._add_log("REJECT cmd/jog: CmdWriter readers=0 (dds_unmatched)")
        return False, (
            jsonify({
                "ok": False,
                "error": "机器人链路断开（CmdWriter 无订阅者）",
                "dds_unmatched": True,
                "mode": bumi.mode,
            }),
            503,
        )
    return True, None


@app.route("/api/diag")
def api_diag():
    if not bumi:
        return jsonify({"ok": False, "log_file": LOG_FILE})
    try:
        log_bytes = os.path.getsize(LOG_FILE) if os.path.isfile(LOG_FILE) else 0
    except Exception:
        log_bytes = 0
    return jsonify({
        "ok": True,
        "log_file": LOG_FILE,
        "log_bytes": log_bytes,
        "log_ring": len(bumi.log),
        "log_ring_max": LOG_RING_MAX,
        "uptime_sec": int(time.time() - _BOOT_TS),
        "capabilities": {
            "jog": True,
            "api_jog": True,
            "log_full": True,
            "log_download": True,
        },
        "cmd_readers": _cmd_reader_count(),
        "state": bumi.get_state(),
        "log": [{"t": t, "msg": m} for t, m in bumi.log[-80:]],
    })


@app.route("/api/actions")
@app.route("/api/act")
def api_actions():
    acts = []
    for k, v in ACTIONS.items():
        acts.append({"code": k, "id": v["id"], "name": v["name"], "icon": v["icon"],
                     "cat": v["cat"], "danger": v["danger"], "ver": v["ver"],
                     "hor": v["hor"], "desc": v["desc"]})
    return jsonify(acts)


# System / posture actions ignore joystick (起身带速度会容易起身结束后进走路态).
ZERO_AXES = {5, 6, 8, 12, 13, 17}  # start, switch, saveteach, falltostand, standtofall, default


# ── Classroom TTS playback (Pad → Vonets → this host speakers / near Bumi) ──
_speak_lock = threading.Lock()
_speak_proc = None  # type: ignore
_speak_thread = None


def _stop_speak_locked():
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


def _play_mp3_file(path: str) -> tuple[bool, str]:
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


@app.route("/api/speak", methods=["POST", "OPTIONS"])
def api_speak():
    """Play classroom narration on the Bumi host (near robot).

    JSON body:
      { \"mp3_base64\": \"...\", \"stop\": true }
    """
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    if data.get("stop"):
        with _speak_lock:
            _stop_speak_locked()
        if bumi:
            bumi._add_log("[speak] stop")
        tq_log("host speak stop")
        return jsonify({"ok": True, "stopped": True})

    b64 = data.get("mp3_base64") or data.get("audio_base64") or ""
    if not b64:
        return jsonify({"ok": False, "error": "missing mp3_base64"}), 400

    import base64
    import tempfile

    try:
        raw = base64.b64decode(b64)
    except Exception as e:
        return jsonify({"ok": False, "error": f"bad base64: {e}"}), 400
    if len(raw) < 64:
        return jsonify({"ok": False, "error": "audio too small"}), 400

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    tmp.write(raw)
    tmp.close()
    path = tmp.name

    def _job():
        with _speak_lock:
            _stop_speak_locked()
            ok, how = _play_mp3_file(path)
        try:
            os.unlink(path)
        except Exception:
            pass
        msg = f"[speak] {'OK' if ok else 'FAIL'} via {how} ({len(raw)} bytes)"
        if bumi:
            bumi._add_log(msg)
        tq_log(msg)

    # Don't block HTTP for long audio; fire thread and return accepted
    t = threading.Thread(target=_job, daemon=True)
    t.start()
    if bumi:
        bumi._add_log(f"[speak] queued {len(raw)} bytes")
    tq_log(f"host speak queued {len(raw)} bytes")
    return jsonify({"ok": True, "queued": True, "bytes": len(raw)})


def _media_proxy_base() -> str:
    """Ubuntu MediaController proxy. Empty string disables it."""
    raw = os.environ.get("BUMI_MEDIA_PROXY", "http://127.0.0.1:9551").strip().rstrip("/")
    if raw.lower() in ("", "0", "off", "false", "no"):
        return ""
    return raw


def _proxy_json(method: str, path: str, payload=None, timeout: float = 8):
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


@app.route("/api/robot_speak", methods=["POST", "OPTIONS"])
def api_robot_speak():
    """Play course MP3 on Bumi robot speakers via MediaController (EDU).

    JSON: { \"mp3_base64\": \"...\" } or { \"stop\": true }
    Windows forwards this to the Ubuntu MediaController proxy when it is up.
    """
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}

    if _media_proxy_base():
        code, body = _proxy_json("POST", "/api/robot_speak", data, timeout=8 if data.get("stop") else 90)
        if code is None:
            tq_log(f"media proxy unreachable, local fallback: {body.get('error')}", "WARN")
        else:
            tq_log(
                f"robot_speak proxy ok={body.get('ok')} backend={body.get('backend')} err={body.get('error')}"
            )
            return jsonify(body), code

    if get_robot_media_player is None:
        err = f"bumi_media import failed: {_MEDIA_IMPORT_ERR}"
        tq_log(err, "ERROR")
        return jsonify({"ok": False, "error": err, "media_ok": False}), 503

    player = get_robot_media_player()

    if data.get("stop"):
        player.stop()
        if bumi:
            try:
                bumi._add_log("[robot_speak] stop")
            except Exception:
                pass
        tq_log("robot_speak stop")
        return jsonify({"ok": True, "stopped": True})

    b64 = data.get("mp3_base64") or data.get("audio_base64") or ""
    if not b64:
        return jsonify({"ok": False, "error": "missing mp3_base64"}), 400

    import base64

    try:
        raw = base64.b64decode(b64)
    except Exception as e:
        return jsonify({"ok": False, "error": f"bad base64: {e}"}), 400

    result = player.play_mp3_bytes(raw)
    if bumi:
        try:
            bumi._add_log(
                f"[robot_speak] {'queued' if result.get('ok') else 'FAIL'} "
                f"bytes={result.get('bytes', len(raw))} backend={result.get('backend')} "
                f"err={result.get('error')}"
            )
        except Exception:
            pass
    tq_log(
        f"robot_speak api ok={result.get('ok')} bytes={len(raw)} "
        f"backend={result.get('backend')} err={result.get('error')}"
    )
    status = 200 if result.get("ok") else 503
    return jsonify(result), status


@app.route("/api/robot_speak/status", methods=["GET"])
def api_robot_speak_status():
    if _media_proxy_base():
        code, body = _proxy_json("GET", "/api/robot_speak/status", timeout=3)
        if code is not None:
            if isinstance(body, dict):
                body.setdefault("log_path", tq_log_path())
                body.setdefault("log_dir", tq_log_dir())
            return jsonify(body), code
    if get_robot_media_player is None:
        return jsonify({
            "ok": False,
            "media_ok": False,
            "error": f"bumi_media import failed: {_MEDIA_IMPORT_ERR}",
            "log_path": tq_log_path(),
            "log_dir": tq_log_dir(),
        })
    st = get_robot_media_player().status()
    st["ok"] = True
    st["log_path"] = tq_log_path()
    st["log_dir"] = tq_log_dir()
    return jsonify(st)


_jog_lock = threading.Lock()
_jog_stop = threading.Event()
_jog_thread = None


def _jog_halt():
    """Stop the walk repeater. Does not send DEFAULT."""
    global _jog_thread
    _jog_stop.set()
    with _jog_lock:
        t = _jog_thread
        _jog_thread = None
    if t and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=0.4)
    _jog_stop.clear()


def _jog_start(ver: float, hor: float):
    """Hold-to-walk repeater.

    Official move loops stream axes with DEFAULT after walk mode is active;
    WALK is only used to enter mode when needed. Repeating WALK every tick can
    starve forward gait on some firmwares while yaw still looks fine.
    """
    global _jog_thread
    _jog_halt()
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


@app.route("/api/jog", methods=["POST"])
def api_jog():
    """Hold-to-walk. {stop:true} or action=default halts and sends DEFAULT."""
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    data = request.get_json() or {}
    if data.get("stop") or str(data.get("action", "")).lower() in ("stop", "default"):
        _jog_halt()
        ok = bumi.send(17, 0.0, 0.0, log=True)
        return jsonify({"ok": ok, "action": "default", "id": 17, "mode": bumi.mode})
    ready, err = _dds_cmd_ready()
    if not ready:
        return err
    ver = float(data.get("ver", 0.35))
    hor = float(data.get("hor", 0.0))
    ver = max(-1.0, min(1.0, ver))
    hor = max(-1.0, min(1.0, hor))
    pack = os.environ.get("BUMI_CMD_PACK", "hy0")
    wire = pack_cmd_axes(ver, hor)
    _jog_start(ver, hor)
    return jsonify({
        "ok": True,
        "action": "walk",
        "id": 0,
        "ver": ver,
        "hor": hor,
        "mode": bumi.mode,
        "pack": pack,
        "wire_axes": wire,
    })


@app.route("/api/cmd", methods=["POST"])
def api_cmd():
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    data = request.get_json() or {}
    raw = data.get("action", "")
    ver = float(data.get("ver", 0.0))
    hor = float(data.get("hor", 0.0))
    idx = int(data.get("index", 0))

    action_id = None
    action_name = ""
    if isinstance(raw, bool):
        action_id = None
    elif isinstance(raw, int) or (isinstance(raw, str) and raw.strip().lstrip("-").isdigit()):
        action_id = int(raw)
        action_name = ACTIONS.get(action_id, {}).get("id", str(action_id))
    else:
        action_name = str(raw).lower().strip()
        for aid, info in ACTIONS.items():
            if info["id"] == action_name:
                action_id = aid
                break

    if action_id is None or action_id not in ACTIONS:
        return jsonify({"ok": False, "error": f"Unknown: {action_name}",
                        "known": sorted(set(a["id"] for a in ACTIONS.values()))}), 400

    # default always allowed; motion/start blocked when unmatched
    if action_id != 17:
        ready, err = _dds_cmd_ready()
        if not ready:
            return err

    if action_id != 0:
        _jog_halt()
    bumi._add_log(f"HTTP /api/cmd action={action_name} ver={ver} hor={hor} mode={bumi.mode}")
    if action_id in ZERO_AXES:
        ver, hor = 0.0, 0.0

    # Safety gate for teach/stand-up only. playteach stays open for tanqiBot class.
    # 7=startteach, 12=falltostand — refuse when legs heavily faulted.
    if action_id in (7, 12):
        leg_n = bumi._leg_error_count()
        if leg_n >= 10:
            bumi._add_log(
                f"{action_name}: 拒绝 leg_err={leg_n}/13（请先复位，勿反复起身/开录）"
            )
            return jsonify({
                "ok": False,
                "action": action_name,
                "id": action_id,
                "leg_blocked": True,
                "leg_errors": leg_n,
                "mode": bumi.mode,
                "mode_name": MODE_NAMES.get(bumi.mode, "?"),
                "msg": (
                    f"腿故障 {leg_n}/13。请先关机断电复位清腿错，"
                    "再起身/开始示教（上课 playteach 不受此拦截）"
                ),
            })

    # START is a toggle: sending it in mode 0 would disable the robot.
    if action_id == 5:
        if bumi.mode == 0 or bumi.mode == 1:
            bumi._add_log(f"跳过使能: 当前已是 mode={bumi.mode}，再发 START 会失能")
            return jsonify({"ok": True, "action": "start", "id": 5,
                            "skipped": True, "mode": bumi.mode,
                            "msg": "已在使能/准备，未发送 START"})
        if bumi.mode not in (30, -1):
            bumi._add_log(f"跳过使能: mode={bumi.mode} 非失能态，拒绝 START")
            return jsonify({"ok": True, "action": "start", "id": 5,
                            "skipped": True, "mode": bumi.mode,
                            "msg": f"当前 Mode {bumi.mode}，未发送 START"})
        bumi.send(5, 0.0, 0.0)
        bumi.wait_mode(0, 2.0)
        return jsonify({"ok": True, "action": "start", "id": 5, "mode": bumi.mode})

    if action_id == 6:
        ok = bumi.prepare()
        return jsonify({
            "ok": ok,
            "action": "switch",
            "id": 6,
            "mode": bumi.mode,
            "mode_name": MODE_NAMES.get(bumi.mode, "?"),
            "busy": (not ok and bumi.mode_op_busy()),
            "force_failed": bumi._last_force_failed,
            "msg": (
                "模式操作忙，请稍候"
                if (not ok and bumi.mode_op_busy())
                else (
                    "强制失败，请关机复位"
                    if bumi._last_force_failed
                    else ("已请求准备" if ok else "未能进入准备")
                )
            ),
        })

    # 起身/躺下：与 recover 互斥，避免叠指令；强制零速度
    if action_id in (12, 13):
        if bumi.mode_op_busy():
            bumi._add_log(f"{action_name}: 拒绝，模式操作忙")
            return jsonify({
                "ok": False,
                "action": action_name,
                "id": action_id,
                "busy": True,
                "mode": bumi.mode,
                "mode_name": MODE_NAMES.get(bumi.mode, "?"),
                "msg": "回准备/就绪进行中，请稍候再点起身/躺下",
            })
        ver, hor = 0.0, 0.0
        bumi._add_log(f"{action_name}: force ver=0 hor=0 (ignore slider)")

    ok = bumi.send(action_id, ver=ver, hor=hor, data_idx=idx)
    return jsonify({
        "ok": ok,
        "action": action_name,
        "id": action_id,
        "mode": bumi.mode,
        "mode_name": MODE_NAMES.get(bumi.mode, "?"),
        "ver": ver,
        "hor": hor,
    })


@app.route("/api/recover_prepare", methods=["POST"])
def api_recover_prepare():
    """After falltostand (or stuck in walk): soft-exit walk → prepare.

    Body: { "force_disable": true } — only when human is supporting the robot;
    standing + auto START→失能 will collapse the robot.
    """
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    ready, err = _dds_cmd_ready()
    if not ready:
        return err
    _jog_halt()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force_disable") or data.get("force"))
    if bumi.mode_op_busy():
        return jsonify({
            "ok": False,
            "action": "recover_prepare",
            "mode": bumi.mode,
            "mode_name": MODE_NAMES.get(bumi.mode, "?"),
            "pose": bumi._pose_name(),
            "leg_errors": bumi._leg_error_count(),
            "force_disable": force,
            "need_force_disable": False,
            "force_failed": False,
            "leg_blocked": False,
            "busy": True,
            "msg": "模式操作进行中，请稍候再点回准备",
        })
    leg_n_before = bumi._leg_error_count()
    if leg_n_before >= 10:
        bumi._add_log(f"recover_prepare: 拒绝 leg_err={leg_n_before}/13，请先复位清腿错")
        return jsonify({
            "ok": False,
            "action": "recover_prepare",
            "mode": bumi.mode,
            "mode_name": MODE_NAMES.get(bumi.mode, "?"),
            "pose": bumi._pose_name(),
            "leg_errors": leg_n_before,
            "force_disable": force,
            "need_force_disable": False,
            "force_failed": False,
            "leg_blocked": True,
            "busy": False,
            "msg": (
                f"腿故障 {leg_n_before}/13。请先关机断电复位清腿错，"
                "再起身/回准备（勿反复点）"
            ),
        })
    ok = bumi.recover_after_stand(force_disable=force)
    pose = bumi._pose_name()
    leg_n = bumi._leg_error_count()
    force_failed = bool(force and bumi._last_force_failed)
    need_force = (
        not ok and bumi.mode == 2 and pose == "standing" and not force and not force_failed
    )
    if ok:
        msg = "已回准备(1)+站立，可录示教"
    elif force_failed:
        msg = "扶稳强制失败：固件仍卡走路(2)。请关机断电复位，勿继续连点"
    elif leg_n >= 10:
        msg = f"腿故障 {leg_n}/13，站不住。请关机复位清腿错后再起身/录示教"
    elif need_force:
        msg = "站立但卡在走路(2)。请双手扶稳后点「扶稳强制回准备」，或关机复位"
    elif pose != "standing":
        msg = f"姿态={pose}，请先起身站稳再回准备"
    else:
        msg = "未能回到准备，请关机复位后再使能→准备"
    return jsonify({
        "ok": ok,
        "action": "recover_prepare",
        "mode": bumi.mode,
        "mode_name": MODE_NAMES.get(bumi.mode, "?"),
        "pose": pose,
        "leg_errors": leg_n,
        "force_disable": force,
        "need_force_disable": need_force,
        "force_failed": force_failed,
        "leg_blocked": leg_n >= 10,
        "busy": False,
        "msg": msg,
    })


@app.route("/api/teach_ready", methods=["POST"])
def api_teach_ready():
    """Enter teach-ready state: prepare(1) + standing.

    Body:
      force_disable: bool — human-supported hard exit from walk
      do_stand: bool — if lying, send falltostand then recover
    """
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    ready, err = _dds_cmd_ready()
    if not ready:
        return err
    _jog_halt()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force_disable") or data.get("force"))
    do_stand = bool(data.get("do_stand") or data.get("stand"))
    result = bumi.teach_ready(force_disable=force, do_stand=do_stand)
    result["action"] = "teach_ready"
    result["force_disable"] = force
    result["do_stand"] = do_stand
    return jsonify(result)


@app.route("/api/llm", methods=["POST"])
def api_llm():
    if not bumi: return jsonify({"ok": False, "error": "no controller"}), 503
    data = request.get_json() or {}
    text = data.get("text", "").strip()
    if not text: return jsonify({"ok": False, "error": "empty text"}), 400

    intent, action_id, ver, hor, msg = parse_intent(text)
    bumi._add_log(f"💬 '{text}' → {intent}")

    if action_id == 6:
        bumi.prepare()
    elif action_id == 5 and bumi.mode in (0, 1):
        bumi._add_log(f"跳过使能: 当前已是 mode={bumi.mode}")
    elif action_id is not None:
        if action_id in ZERO_AXES:
            ver, hor = 0.0, 0.0
        bumi.send(action_id, ver=ver, hor=hor)
    return jsonify({"ok": True, "text": text, "intent": intent,
                    "action_id": action_id, "ver": ver, "hor": hor, "msg": msg,
                    "mode": bumi.mode})


def parse_intent(text: str):
    """Full intent parser covering all 18 actions."""
    t = text.lower().replace(" ", "")
    # Preset motions
    if any(w in t for w in ["挥手", "招手", "wave", "摆手", "再见"]):
        return ("swing", 1, 0.3, 0.0, "挥手 👋")
    if any(w in t for w in ["握手", "shakehand", "shake"]):
        return ("shake", 2, 0.3, 0.0, "握手 🤝")
    if any(w in t for w in ["欢呼", "庆祝", "cheer", "雀跃"]):
        return ("cheer", 3, 0.3, 0.0, "欢呼 🎉")
    if any(w in t for w in ["擦眼泪", "擦泪", "抹眼泪", "tear", "哭"]):
        return ("tear", 16, 0.3, 0.0, "擦眼泪 😢")
    # Dance
    if any(w in t for w in ["舞蹈3", "舞3", "dance2", "跳第三个"]):
        return ("dance2", 15, 0.3, 0.0, "舞蹈3 💃")
    if any(w in t for w in ["舞蹈2", "舞2", "dance1", "跳第二个"]):
        return ("dance1", 14, 0.3, 0.0, "舞蹈2 🕺")
    if any(w in t for w in ["舞蹈", "跳舞", "dance", "蹦迪"]):
        return ("dance", 11, 0.3, 0.0, "舞蹈1 💃")
    # Standing/lying
    if any(w in t for w in ["起身", "站起来", "起立", "stand", "站立", "站起"]):
        return ("falltostand", 12, 0.0, 0.0, "起身 🦵")
    if any(w in t for w in ["躺下", "坐下", "sit", "sitdown", "卧倒", "趴下", "蹲下", "standtofall"]):
        return ("standtofall", 13, 0.0, 0.0, "躺下 🛌")
    # Walk
    if any(w in t for w in ["跑步", "run", "狂奔", "快跑"]):
        match = re.search(r'[-]?\d+\.?\d*', t)
        spd = float(match.group()) if match else 0.5
        return ("walk", 0, min(abs(spd), 1.0), 0.0, f"走路 speed={spd} 🚶")
    if any(w in t for w in ["走", "walk", "前进", "后退", "往前", "往后", "向前", "向后"]):
        match = re.search(r'[-]?\d+\.?\d*', t)
        spd = float(match.group()) if match else 0.2
        if any(w in t for w in ["后退", "往后", "向后"]): spd = -abs(spd)
        turn = 0.0
        if any(w in t for w in ["左转", "往左"]): turn = 0.5
        elif any(w in t for w in ["右转", "往右"]): turn = -0.5
        return ("walk", 0, spd, turn, f"走路 speed={spd} turn={turn} 🚶")
    # System
    if any(w in t for w in ["停", "stop", "halt", "静止", "不要动", "别动"]):
        return ("default", 17, 0.0, 0.0, "停止 🛑")
    if any(w in t for w in ["使能", "上电", "enable", "激活", "加电"]):
        return ("start", 5, 0.0, 0.0, "使能 🔌")
    if any(w in t for w in ["失能", "断电", "disable", "下电", "关闭"]):
        return ("start", 5, 0.0, 0.0, "失能 🔌 (START toggle)")
    if any(w in t for w in ["准备", "switch", "就绪", "预备", "standby"]):
        return ("switch", 6, 0.0, 0.0, "准备模式 🔧")
    # Teach
    if any(w in t for w in ["播示教", "播放示教", "回放", "playteach", "重放"]):
        return ("playteach", 10, 0.3, 0.0, "播放示教 ▶️")
    if any(w in t for w in ["开始示教", "录制", "startteach", "录像"]):
        return ("startteach", 7, 0.0, 0.0, "开始示教 🎬")
    if any(w in t for w in ["保存示教", "saveteach", "存下来"]):
        return ("saveteach", 8, 0.0, 0.0, "保存示教 💾")
    return ("unknown", None, 0.0, 0.0, "未识别")


# ═══ Web UI (inline single-page app) ═════════════════════════════════════



@app.route("/")
def index():
    resp = make_response(render_template_string(UI_HTML))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/teach")
def teach_workbench():
    import json as _json
    html = TEACH_HTML.replace("__TEACH_SLOTS_JSON__", _json.dumps(TEACH_SLOTS_DATA, ensure_ascii=False))
    resp = make_response(html)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/teach_slots")
def api_teach_slots():
    return jsonify({"ok": True, "slots": TEACH_SLOTS_DATA, "required": [1, 4, 7, 11, 12, 13, 14, 17, 19]})


@app.route("/api/teach_handoff/export", methods=["POST"])
def api_teach_handoff_export():
    data = request.get_json() or {}
    status = data.get("status") or {}
    # normalize keys to int-friendly access inside writer
    norm = {}
    for k, v in status.items():
        try:
            norm[int(k)] = v
        except Exception:
            norm[k] = v
    meta = {
        "operator": data.get("operator") or "",
        "robotName": data.get("robotName") or "",
        "note": data.get("note") or "",
    }
    try:
        result = _write_teach_handoff(norm, meta)
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/teach_handoff/open", methods=["POST"])
def api_teach_handoff_open():
    _, latest, _, desktop_copy = _teach_handoff_dirs()
    target = desktop_copy if os.path.isdir(desktop_copy) else latest
    os.makedirs(target, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            os.startfile(target)  # type: ignore[attr-defined]
        else:
            import subprocess
            subprocess.Popen(["xdg-open", target])
        return jsonify({"ok": True, "path": target})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e), "path": target}), 500


@app.route("/courseware")
def courseware():
    return send_from_directory(SCRIPTS_DIR, "courseware.html")


@app.route("/bridge.js")
def courseware_bridge():
    resp = send_from_directory(SCRIPTS_DIR, "courseware_bridge.js")
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ═══ PWA Manifest + Icons ═══════════════════════════════════════════════

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1a1a3e"/>
      <stop offset="100%" stop-color="#0a0a14"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="40%" r="50%">
      <stop offset="0%" stop-color="#4fc3f7" stop-opacity="0.3"/>
      <stop offset="100%" stop-color="#4fc3f7" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <!-- bg -->
  <rect width="512" height="512" rx="100" fill="url(#bg)"/>
  <circle cx="256" cy="200" r="180" fill="url(#glow)"/>
  <!-- robot head -->
  <rect x="180" y="130" width="152" height="140" rx="28" fill="none" stroke="#4fc3f7" stroke-width="10"/>
  <!-- eyes -->
  <circle cx="228" cy="190" r="16" fill="#4fc3f7"/>
  <circle cx="284" cy="190" r="16" fill="#4fc3f7"/>
  <!-- mouth -->
  <rect x="226" y="220" width="60" height="6" rx="3" fill="#4fc3f7"/>
  <!-- antenna -->
  <line x1="256" y1="130" x2="256" y2="80" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
  <circle cx="256" cy="72" r="12" fill="#ec407a"/>
  <!-- body -->
  <rect x="210" y="280" width="92" height="100" rx="18" fill="none" stroke="#4fc3f7" stroke-width="8"/>
  <!-- arms (wave) -->
  <path d="M210 300 Q150 250 140 210" fill="none" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round">
    <animateTransform attributeName="transform" type="rotate" values="0 210 300;-20 210 300;0 210 300" dur="1.5s" repeatCount="indefinite"/>
  </path>
  <path d="M302 300 Q362 280 380 310" fill="none" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
  <!-- name -->
  <text x="256" y="440" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="52" font-weight="700">BUMI</text>
</svg>"""

ICON_180 = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 180">
  <defs>
    <linearGradient id="bg2" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1a1a3e"/><stop offset="100%" stop-color="#0a0a14"/>
    </linearGradient>
  </defs>
  <rect width="180" height="180" rx="36" fill="url(#bg2)"/>
  <circle cx="90" cy="70" r="60" fill="#4fc3f7" opacity="0.1"/>
  <rect x="62" y="42" width="56" height="50" rx="10" fill="none" stroke="#4fc3f7" stroke-width="3.5"/>
  <circle cx="78" cy="62" r="5.5" fill="#4fc3f7"/>
  <circle cx="102" cy="62" r="5.5" fill="#4fc3f7"/>
  <rect x="78" y="74" width="24" height="2.5" rx="1.2" fill="#4fc3f7"/>
  <line x1="90" y1="42" x2="90" y2="26" stroke="#4fc3f7" stroke-width="3" stroke-linecap="round"/>
  <circle cx="90" cy="22" r="4.5" fill="#ec407a"/>
  <rect x="72" y="98" width="36" height="36" rx="6" fill="none" stroke="#4fc3f7" stroke-width="3"/>
  <text x="90" y="161" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="18" font-weight="700">BUMI</text>
</svg>"""


@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "Bumi Control",
        "short_name": "Bumi",
        "description": "Noetix Bumi Robot Controller",
        "start_url": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#0a0a14",
        "theme_color": "#0a0a14",
        "icons": [
            {"src": "/icon.svg", "sizes": "512x512", "type": "image/svg+xml", "purpose": "any maskable"},
            {"src": "/icon-180.png", "sizes": "180x180", "type": "image/svg+xml"},
        ]
    })


@app.route("/icon.svg")
def icon_svg():
    from flask import Response
    return Response(ICON_SVG, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.route("/icon-180.png")
def icon_png():
    from flask import Response
    return Response(ICON_180, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


def _port_occupied(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def _existing_server_hint(port: int) -> str:
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1.0) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        logf = data.get("log_file") or "?"
        mode = data.get("mode", "?")
        return f"已有实例 log={logf} mode={mode} connected={data.get('connected')}"
    except Exception:
        return "端口已被占用（多半是之前没关的 BumiServer 窗口）"


# ── Main ────────────────────────────────────────────────────────────────────
def main():
    global bumi
    import argparse
    p = argparse.ArgumentParser(description="Bumi Control Server v2.0")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=9550)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("bumi_server")

    file_log = init_logger(
        "bumiserver",
        prefer_dir=r"C:\course\logs" if sys.platform == "win32" else None,
        extra=lambda line: log.info(line) if False else None,
    )
    tq_log(f"BumiServer boot file_log={file_log} LOG_FILE={LOG_FILE} frozen={_is_frozen()}")
    if get_robot_media_player:
        try:
            st = get_robot_media_player().status()
            tq_log(f"robot_media status={st}")
        except Exception as e:
            tq_log(f"robot_media probe fail: {e}", "WARN")
    else:
        tq_log(f"robot_media unavailable: {_MEDIA_IMPORT_ERR}", "WARN")

    # Windows + Flask 默认 SO_REUSEADDR，第二个实例也能绑 9550，浏览器却打到旧进程。
    if _port_occupied(args.port):
        hint = _existing_server_hint(args.port)
        log.error(f"Port {args.port} already in use — {hint}")
        log.error("关掉所有 BumiServer 黑窗口，只开一个，然后刷新浏览器")
        tq_log(f"port {args.port} in use — {hint}", "ERROR")
        sys.exit(2)

    log.info(f"Log file: {LOG_FILE}")
    log.info(f"TQ file log: {file_log}")
    log.info("Diag: http://127.0.0.1:9550/api/diag")
    log.info("Capabilities: jog=/api/jog dds_gate=on")
    log.info("Robot speak: POST /api/robot_speak  status GET /api/robot_speak/status")
    log.info(
        f"ControlCmd profile={'legacy-2axis' if cmd_axes_len()==2 else 'sdk-3.1.0-3axis'} "
        f"BUMI_CMD_AXES={os.environ.get('BUMI_CMD_AXES', '3')} "
        f"BUMI_CMD_PACK={os.environ.get('BUMI_CMD_PACK', 'z0x')}"
    )
    if LOCAL_IP:
        log.info(f"DDS will bind {LOCAL_IP} → {','.join(DDS_PEERS)} (set BUMI_LOCAL_IP to override)")
    else:
        log.error("No 192.168.55.x on this PC — connect VONETS WiFi first, then restart")
    log.info("Connecting to robot...")
    bumi = BumiDDS()
    if not bumi.init():
        log.error("DDS init FAILED — server runs HTTP-only")
    else:
        s = bumi.get_state()
        log.info(f"OK! Mode={s['mode']}({s['mode_name']}) Batt={s['battery']}%")

    for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
        if not ip.startswith("127."):
            log.info(f"  📱 Phone: http://{ip}:{args.port}")
    log.info(f"  🖥  PC:    http://localhost:{args.port}")
    log.info(f"  📚 Courseware: http://localhost:{args.port}/courseware")
    log.info("Ctrl+C to stop")

    if _is_frozen():
        import webbrowser
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}")).start()

    try:
        from werkzeug.serving import BaseWSGIServer
        BaseWSGIServer.allow_reuse_address = False
        app.run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        if bumi: bumi.shutdown()


if __name__ == "__main__":
    main()
