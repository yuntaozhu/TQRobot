"""Teach workbench + handoff.

UI HTML comes from html_loader (mtime cache + frozen path). home_ui /
workbench_ui are deprecated shims — do not reintroduce static import caches.
"""
from __future__ import annotations

import json
import os
import sys

from flask import Blueprint, jsonify, make_response, render_template_string, request

from bumi_server_high.teach.html_loader import get_home_html, get_teach_html
from bumi_server_high.teach.slots_handoff import (
    TEACH_SLOTS_DATA, _teach_handoff_dirs, _write_teach_handoff,
)

bp = Blueprint("teach", __name__)

@bp.route("/")
def index():
    resp = make_response(render_template_string(get_home_html()))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.route("/teach")
def teach_workbench():
    html = get_teach_html().replace(
        "__TEACH_SLOTS_JSON__", json.dumps(TEACH_SLOTS_DATA, ensure_ascii=False)
    )
    resp = make_response(html)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.route("/api/teach_slots")
def api_teach_slots():
    return jsonify({"ok": True, "slots": TEACH_SLOTS_DATA, "required": [1, 4, 7, 11, 12, 13, 14, 17, 19]})


@bp.route("/api/teach_handoff/export", methods=["POST"])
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


@bp.route("/api/teach_handoff/open", methods=["POST"])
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


