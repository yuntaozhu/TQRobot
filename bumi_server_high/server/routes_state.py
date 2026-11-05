"""State / log routes."""
from __future__ import annotations

import json
import os
import time

from flask import Blueprint, Response, jsonify, request, stream_with_context

from bumi_server_high.core.runtime_log import (
    LOG_FILE, LOG_RING_MAX, _BOOT_TS, _read_log_file_text,
)
from bumi_server_high.core.constants import ACTIONS
from bumi_server_high.server import deps

bp = Blueprint("state", __name__)

# B6: SSE push rate (Hz). Keep modest — classroom Pad, not 50Hz.
_SSE_HZ = float(os.environ.get("BUMI_STATE_SSE_HZ", "3") or "3")
_SSE_HZ = max(0.5, min(_SSE_HZ, 5.0))
_SSE_PERIOD = 1.0 / _SSE_HZ


@bp.route("/api/state")
def api_state():
    if not deps.bumi: return jsonify({"ok": False})
    return jsonify({"ok": True, **deps.bumi.get_state()})


@bp.route("/api/state/stream")
def api_state_stream():
    """Server-Sent Events state feed (~2–5 Hz). Keeps GET /api/state unchanged."""

    @stream_with_context
    def gen():
        # Hello so clients know the stream is live even before first robot state
        yield f"event: hello\ndata: {json.dumps({'ok': True, 'hz': _SSE_HZ})}\n\n"
        while True:
            try:
                if not deps.bumi:
                    payload = {"ok": False, "error": "no controller"}
                else:
                    payload = {"ok": True, **deps.bumi.get_state()}
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            except GeneratorExit:
                break
            except Exception as e:
                yield f"event: error\ndata: {json.dumps({'ok': False, 'error': str(e)})}\n\n"
            time.sleep(_SSE_PERIOD)

    return Response(
        gen(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@bp.route("/api/log")
def api_log():
    if not deps.bumi:
        return jsonify({"ok": False, "entries": [], "log_file": LOG_FILE})
    # Backward compatible: still accept array consumers; prefer object with meta
    entries = [{"t": t, "msg": m} for t, m in deps.bumi.log[-500:]]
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


@bp.route("/api/log/full")
def api_log_full():
    """Full runtime log for one-click copy (file + header)."""
    text, meta = _read_log_file_text()
    header = deps.log_bundle_header()
    if not text and deps.bumi:
        # Fallback to memory ring if file unreadable
        with deps.bumi._lock:
            text = "\n".join(f"[{t}] {m}" for t, m in deps.bumi.log)
        meta["source"] = "memory"
    else:
        meta["source"] = "file"
    body = header + text
    if deps.bumi:
        deps.bumi._add_log(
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


@bp.route("/api/log/download")
def api_log_download():
    """Download current session log as .txt attachment."""
    from flask import Response
    text, meta = _read_log_file_text()
    header = deps.log_bundle_header()
    if not text and deps.bumi:
        with deps.bumi._lock:
            text = "\n".join(f"[{t}] {m}" for t, m in deps.bumi.log)
    body = header + text
    if deps.bumi:
        deps.bumi._add_log(f"SYS download log bytes={len(body.encode('utf-8'))} truncated={meta.get('truncated')}")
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

@bp.route("/api/diag")
def api_diag():
    if not deps.bumi:
        return jsonify({"ok": False, "log_file": LOG_FILE})
    try:
        log_bytes = os.path.getsize(LOG_FILE) if os.path.isfile(LOG_FILE) else 0
    except Exception:
        log_bytes = 0
    return jsonify({
        "ok": True,
        "log_file": LOG_FILE,
        "log_bytes": log_bytes,
        "log_ring": len(deps.bumi.log),
        "log_ring_max": LOG_RING_MAX,
        "uptime_sec": int(time.time() - _BOOT_TS),
        "capabilities": {
            "jog": True,
            "api_jog": True,
            "log_full": True,
            "log_download": True,
            "state_sse": True,
            "state_sse_hz": _SSE_HZ,
        },
        "cmd_readers": deps.cmd_reader_count(),
        "state": deps.bumi.get_state(),
        "log": [{"t": t, "msg": m} for t, m in deps.bumi.log[-80:]],
    })


@bp.route("/api/actions")
@bp.route("/api/act")
def api_actions():
    acts = []
    for k, v in ACTIONS.items():
        acts.append({"code": k, "id": v["id"], "name": v["name"], "icon": v["icon"],
                     "cat": v["cat"], "danger": v["danger"], "ver": v["ver"],
                     "hor": v["hor"], "desc": v["desc"]})
    return jsonify(acts)


# System / posture actions ignore joystick (起身带速度会容易起身结束后进走路态).
