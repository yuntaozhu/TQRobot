"""Teach workbench + handoff.

UI HTML comes from html_loader (mtime cache + frozen path). home_ui /
workbench_ui are deprecated shims — do not reintroduce static import caches.
"""
from __future__ import annotations

import json
import os
import sys

from flask import Blueprint, jsonify, make_response, render_template_string, request

from bumi_server_high.core.constants import ignore_leg_gate
from bumi_server_high.core.hw_guard import hw_block_stand_enabled
from bumi_server_high.core.safety_bypass import bypass_active
from bumi_server_high.teach.html_loader import get_home_html, get_teach_html
from bumi_server_high.teach.ledger import (
    get_status_map,
    reset_slot,
    robot_key,
    verify_pass,
)
from bumi_server_high.teach.slots_handoff import (
    TEACH_SLOTS_DATA, _teach_handoff_dirs, _write_teach_handoff,
)
from bumi_server_high.server import deps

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


@bp.route("/api/teach_ledger", methods=["GET"])
def api_teach_ledger_get():
    """Server ledger is source of truth for workbench checkmarks."""
    rk = request.args.get("robot") or robot_key()
    status = get_status_map(rk)
    # JSON keys as strings for JS
    status_s = {str(k): v for k, v in status.items()}
    teach = {}
    try:
        if deps.bumi:
            teach = deps.bumi.teach_snapshot()
    except Exception:
        pass
    return jsonify({
        "ok": True,
        "robot": rk,
        "status": status_s,
        "teach": teach,
        "ignore_leg_gate": ignore_leg_gate(),
        "hw_block_stand": hw_block_stand_enabled(),
        "safety_bypass_active": bypass_active(),
    })


@bp.route("/api/teach_ledger/verify", methods=["POST"])
def api_teach_ledger_verify():
    data = request.get_json() or {}
    try:
        index = int(data.get("index"))
    except Exception:
        return jsonify({"ok": False, "error": "bad_index"}), 400
    rk = data.get("robot") or robot_key()
    result = verify_pass(
        index,
        operator=str(data.get("operator") or ""),
        force_manual=bool(data.get("force_manual") or data.get("manual_override")),
        rk=rk,
    )
    code = 200 if result.get("ok") else 400
    return jsonify(result), code


@bp.route("/api/teach_ledger/reset", methods=["POST"])
def api_teach_ledger_reset():
    data = request.get_json() or {}
    try:
        index = int(data.get("index"))
    except Exception:
        return jsonify({"ok": False, "error": "bad_index"}), 400
    rk = data.get("robot") or robot_key()
    row = reset_slot(index, rk=rk)
    return jsonify({
        "ok": True,
        "slot": row,
        "msg": "已重置服务端验收台账（机身槽位轨迹未删除，下次同槽保存会覆盖）",
    })


@bp.route("/api/teach_handoff/export", methods=["POST"])
def api_teach_handoff_export():
    data = request.get_json() or {}
    rk = data.get("robot") or robot_key()
    # Prefer server ledger; client status only fills gaps
    status = get_status_map(rk)
    client = data.get("status") or {}
    for k, v in client.items():
        try:
            ik = int(k)
        except Exception:
            continue
        if ik not in status and isinstance(v, dict):
            status[ik] = v
    meta = {
        "operator": data.get("operator") or "",
        "robotName": data.get("robotName") or "",
        "note": data.get("note") or "",
        "ignore_leg_gate": ignore_leg_gate(),
        "hw_block_stand": hw_block_stand_enabled(),
        "safety_bypass_used": bypass_active(),
    }
    try:
        result = _write_teach_handoff(status, meta)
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


