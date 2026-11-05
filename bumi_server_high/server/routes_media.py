"""Host / robot speak routes."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
import traceback

from flask import Blueprint, jsonify, request

from bumi_server_high.core.paths import (
    get_robot_media_player, _MEDIA_IMPORT_ERR, tq_log, tq_log_path, tq_log_dir,
)
from bumi_server_high.server import deps

bp = Blueprint("media", __name__)

@bp.route("/api/speak", methods=["POST", "OPTIONS"])
def api_speak():
    """Play classroom narration on the Bumi host (near robot).

    JSON body:
      { \"mp3_base64\": \"...\", \"stop\": true }
    """
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    if data.get("stop"):
        with deps._speak_lock:
            deps.stopdeps._speak_locked()
        if deps.bumi:
            deps.bumi._add_log("[speak] stop")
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
        with deps._speak_lock:
            deps.stopdeps._speak_locked()
            ok, how = deps.play_mp3_file(path)
        try:
            os.unlink(path)
        except Exception:
            pass
        msg = f"[speak] {'OK' if ok else 'FAIL'} via {how} ({len(raw)} bytes)"
        if deps.bumi:
            deps.bumi._add_log(msg)
        tq_log(msg)

    # Don't block HTTP for long audio; fire thread and return accepted
    t = threading.Thread(target=_job, daemon=True)
    t.start()
    if deps.bumi:
        deps.bumi._add_log(f"[speak] queued {len(raw)} bytes")
    tq_log(f"host speak queued {len(raw)} bytes")
    return jsonify({"ok": True, "queued": True, "bytes": len(raw)})


@bp.route("/api/robot_speak", methods=["POST", "OPTIONS"])
def api_robot_speak():
    """Play course MP3 on Bumi robot speakers via MediaController (EDU).

    JSON: { \"mp3_base64\": \"...\" } or { \"stop\": true }
    Windows forwards this to the Ubuntu MediaController proxy when it is up.
    """
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}

    if deps.media_proxy_base():
        code, body = deps.proxy_json("POST", "/api/robot_speak", data, timeout=8 if data.get("stop") else 90)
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
        if deps.bumi:
            try:
                deps.bumi._add_log("[robot_speak] stop")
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
    if deps.bumi:
        try:
            deps.bumi._add_log(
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


@bp.route("/api/robot_speak/status", methods=["GET"])
def api_robot_speak_status():
    if deps.media_proxy_base():
        code, body = deps.proxy_json("GET", "/api/robot_speak/status", timeout=3)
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


