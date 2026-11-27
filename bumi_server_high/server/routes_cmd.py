"""Jog / cmd / recover / teach_ready / llm routes."""
from __future__ import annotations

import os

from flask import Blueprint, jsonify, request

from bumi_server_high.core.constants import MODE_NAMES, ignore_leg_gate, pack_cmd_axes
from bumi_server_high.core.safety_bypass import (
    bypass_active,
    set_safety_bypass,
    snapshot as safety_snapshot,
)
from bumi_server_high.core.session_fsm import Intent
from bumi_server_high.server import deps
from bumi_server_high.server.action_exec import (
    execute_action_with_gate,
    resolve_action,
)
from bumi_server_high.server.intent import parse_intent


def _session_gate(intent: Intent):
    """Return GateResult; caller must handle deny."""
    return deps.bumi.session.check(
        intent,
        robot_mode=deps.bumi.mode,
        pose=deps.bumi._pose_name(),
    )


def _session_deny(action_name: str, action_id: int, gate) -> tuple:
    deps.bumi._add_log(
        f"SESSION deny action={action_name} [{gate.code}] {gate.msg}"
    )
    return jsonify({
        "ok": False,
        "action": action_name,
        "id": action_id,
        "session_blocked": True,
        "session_code": gate.code,
        "busy": gate.code == "busy",
        "mode": deps.bumi.mode,
        "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
        "msg": gate.msg,
        "session": deps.bumi.session.snapshot(
            robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
        ),
    })

bp = Blueprint("cmd", __name__)

@bp.route("/api/jog", methods=["POST"])
def api_jog():
    """Hold-to-walk. {stop:true} or action=default halts and sends DEFAULT."""
    if not deps.bumi or not deps.bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    data = request.get_json() or {}
    if data.get("stop") or str(data.get("action", "")).lower() in ("stop", "default"):
        # Explicit jog stop always aborts; plain default while mode-op busy only zeros axes
        emergency = bool(data.get("emergency") or data.get("estop") or data.get("stop"))
        if emergency or not deps.bumi.session.op_busy():
            deps.bumi.request_abort(reason="api_jog:stop")
        else:
            deps.bumi._add_log(
                "ABORT skip: session busy — jog default 不清 abort（急停请带 stop/emergency）"
            )
        deps.jog_halt()
        ok = deps.bumi.send(17, 0.0, 0.0, log=True)
        return jsonify({"ok": ok, "action": "default", "id": 17, "mode": deps.bumi.mode})
    busy_gate = _session_gate(Intent.GENERIC_CMD)
    if not busy_gate.ok and busy_gate.code == "busy":
        return _session_deny("jog", 0, busy_gate)
    ready, err = deps.dds_cmd_ready()
    if not ready:
        return err
    ver = float(data.get("ver", 0.35))
    hor = float(data.get("hor", 0.0))
    ver = max(-1.0, min(1.0, ver))
    hor = max(-1.0, min(1.0, hor))
    pack = os.environ.get("BUMI_CMD_PACK", "hy0")
    wire = pack_cmd_axes(ver, hor)
    deps.jog_start(ver, hor)
    return jsonify({
        "ok": True,
        "action": "walk",
        "id": 0,
        "ver": ver,
        "hor": hor,
        "mode": deps.bumi.mode,
        "pack": pack,
        "wire_axes": wire,
    })


@bp.route("/api/cmd", methods=["POST"])
def api_cmd():
    data = request.get_json() or {}
    raw = data.get("action", "")
    ver = float(data.get("ver", 0.0))
    hor = float(data.get("hor", 0.0))
    idx = int(data.get("index", 0))
    action_id, action_name = resolve_action(raw)
    if action_id is None:
        from bumi_server_high.core.constants import ACTIONS

        return jsonify({
            "ok": False,
            "error": f"Unknown: {action_name}",
            "known": sorted(set(a["id"] for a in ACTIONS.values())),
        }), 400
    emergency = bool(
        data.get("emergency")
        or data.get("estop")
        or str(data.get("stop", "")).lower() in ("1", "true", "yes")
    )
    body, code = execute_action_with_gate(
        action_id,
        ver=ver,
        hor=hor,
        index=idx,
        source="api_cmd",
        emergency=emergency,
    )
    return jsonify(body), code


@bp.route("/api/recover_prepare", methods=["POST"])
def api_recover_prepare():
    """After falltostand (or stuck in walk): soft-exit walk → prepare.

    Body: { "force_disable": true } — only when human is supporting the robot;
    standing + auto START→失能 will collapse the robot.
    """
    if not deps.bumi or not deps.bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    ready, err = deps.dds_cmd_ready()
    if not ready:
        return err
    deps.jog_halt()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force_disable") or data.get("force"))
    if deps.bumi.mode_op_busy():
        return jsonify({
            "ok": False,
            "action": "recover_prepare",
            "mode": deps.bumi.mode,
            "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
            "pose": deps.bumi._pose_name(),
            "leg_errors": deps.bumi._leg_error_count(),
            "force_disable": force,
            "need_force_disable": False,
            "force_failed": False,
            "leg_blocked": False,
            "busy": True,
            "msg": "模式操作进行中，请稍候再点回准备",
        })
    # Allow soft/force leave-walk even with high leg_err (otherwise stuck in mode=2).
    # Teach gate stays closed via ok=False + leg_blocked when leg_err>=10.
    ok = deps.bumi.recover_after_stand(force_disable=force)
    pose = deps.bumi._pose_name()
    leg_n = deps.bumi._leg_error_count()
    ignore_leg = ignore_leg_gate()
    link = deps.bumi.link_fail_payload()
    force_failed = bool(force and deps.bumi._last_force_failed)
    need_force = (
        not ok and deps.bumi.mode == 2 and pose == "standing" and not force and not force_failed
        and not link
    )
    if ok:
        msg = "已回准备(1)+站立，可录示教"
        if leg_n >= 10 and ignore_leg:
            msg += f"（腿错 {leg_n}/13，已忽略门禁）"
    elif link:
        msg = str(link.get("msg") or "DDS 链路异常，回准备已中止")
    elif force_failed:
        msg = "扶稳强制失败：固件仍卡走路(2)。请关机断电复位，勿继续连点"
    elif leg_n >= 10 and not ignore_leg and deps.bumi.mode == 1 and pose == "standing":
        msg = (
            f"已离开走路进入准备(1)，但腿故障 {leg_n}/13，禁止示教："
            "请关机断电复位清腿错后再就绪"
        )
    elif leg_n >= 10 and not ignore_leg and deps.bumi.mode == 2:
        msg = (
            f"腿故障 {leg_n}/13 且仍卡在走路(2)。"
            "请扶稳后点「扶稳强制回准备」，或关机断电复位；勿反复点起身"
        )
    elif leg_n >= 10 and not ignore_leg:
        msg = f"腿故障 {leg_n}/13。请关机复位清腿错后再起身/录示教"
    elif need_force:
        msg = "站立但卡在走路(2)。请双手扶稳后点「扶稳强制回准备」，或关机复位"
    elif pose != "standing":
        msg = f"姿态={pose}，请先起身站稳再回准备"
    else:
        msg = "未能回到准备，请关机复位后再使能→准备"
    payload = {
        "ok": ok,
        "action": "recover_prepare",
        "mode": deps.bumi.mode,
        "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
        "pose": pose,
        "leg_errors": leg_n,
        "force_disable": force,
        "need_force_disable": need_force,
        "force_failed": force_failed,
        "leg_blocked": leg_n >= 10 and not ignore_leg,
        "ignore_leg_gate": ignore_leg,
        "busy": False,
        "msg": msg,
    }
    if link:
        payload["reason"] = link.get("reason")
        payload["link"] = link
    return jsonify(payload)


@bp.route("/api/teach_ready", methods=["POST"])
def api_teach_ready():
    """Enter teach-ready state: prepare(1) + standing.

    Body:
      force_disable: bool — human-supported hard exit from walk
      do_stand: bool — if lying, send falltostand then recover
    """
    if not deps.bumi or not deps.bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    ready, err = deps.dds_cmd_ready()
    if not ready:
        return err
    deps.jog_halt()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force_disable") or data.get("force"))
    do_stand = bool(data.get("do_stand") or data.get("stand"))
    result = deps.bumi.teach_ready(force_disable=force, do_stand=do_stand)
    result["action"] = "teach_ready"
    result["force_disable"] = force
    result["do_stand"] = do_stand
    return jsonify(result)


@bp.route("/api/llm", methods=["POST"])
def api_llm():
    """Natural-language command — same gates as /api/cmd (Step4)."""
    if not deps.bumi:
        return jsonify({"ok": False, "error": "no controller"}), 503
    data = request.get_json() or {}
    text = data.get("text", "").strip()
    if not text:
        return jsonify({"ok": False, "error": "empty text"}), 400

    intent, action_id, ver, hor, msg = parse_intent(text)
    deps.bumi._add_log(f"💬 '{text}' → {intent}")

    if action_id is None:
        return jsonify({
            "ok": False,
            "text": text,
            "intent": intent,
            "action_id": None,
            "ver": ver,
            "hor": hor,
            "msg": msg or "未识别指令",
            "mode": deps.bumi.mode,
            "source": "api_llm",
        }), 200

    emergency = bool(
        data.get("emergency")
        or data.get("estop")
        or str(data.get("stop", "")).lower() in ("1", "true", "yes")
        or intent in ("stop", "estop", "emergency")
    )
    idx = int(data.get("index", 0) or 0)
    body, code = execute_action_with_gate(
        action_id,
        ver=ver,
        hor=hor,
        index=idx,
        source="api_llm",
        emergency=emergency,
    )
    body.update({
        "text": text,
        "intent": intent,
        "action_id": action_id,
        "msg": body.get("msg") or msg,
    })
    return jsonify(body), code


@bp.route("/api/safety_bypass", methods=["GET"])
def api_safety_bypass_get():
    snap = safety_snapshot()
    snap["ok"] = True
    snap["bypass_active"] = bypass_active()
    return jsonify(snap)


@bp.route("/api/safety_bypass", methods=["POST"])
def api_safety_bypass_set():
    """Explicit unsafe override with audit (Step4).

    Body: {
      ignore_leg_gate?: bool,
      hw_block_stand?: bool,
      operator?: str,
      reason?: str
    }
    """
    data = request.get_json(silent=True) or {}
    ignore = data.get("ignore_leg_gate", data.get("ignore_leg"))
    hw_block = data.get("hw_block_stand", data.get("hw_block"))
    if ignore is None and hw_block is None:
        return jsonify({
            "ok": False,
            "error": "provide ignore_leg_gate and/or hw_block_stand",
            **safety_snapshot(),
        }), 400
    ignore_b = None if ignore is None else bool(ignore)
    hw_b = None if hw_block is None else bool(hw_block)
    # Opening leg-gate ignore or turning off hw block requires a reason for audit clarity
    opening_unsafe = (ignore_b is True) or (hw_b is False)
    reason = str(data.get("reason") or "").strip()
    if opening_unsafe and not reason:
        return jsonify({
            "ok": False,
            "error": "开启旁路须填写 reason（留痕）",
            **safety_snapshot(),
        }), 400
    snap = set_safety_bypass(
        ignore_leg=ignore_b,
        hw_block_stand=hw_b,
        operator=str(data.get("operator") or ""),
        reason=reason,
        source="api_safety_bypass",
    )
    snap["bypass_active"] = bypass_active()
    return jsonify(snap)


