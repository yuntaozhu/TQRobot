"""Jog / cmd / recover / teach_ready / llm routes."""
from __future__ import annotations

import os

from flask import Blueprint, jsonify, request

from bumi_control import MODE_NAMES
from bumi_control.types import pack_cmd_axes
from bumi_server_high.core.constants import ACTIONS, ignore_leg_gate
from bumi_server_high.core.paths import tq_log
from bumi_server_high.core.session_fsm import Intent
from bumi_server_high.server import deps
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


def _debounce_deny(action_name: str, action_id: int, index: int = 0):
    """B3: stamp cooldown; return Flask response if still cooling, else None."""
    if action_id == 17:
        return None
    deb = deps.bumi.debouncer.allow(action_id, index)
    if deb.ok:
        return None
    deps.bumi._add_log(
        f"DEBOUNCE deny action={action_name} retry_after={deb.retry_after_sec}s"
    )
    return jsonify({
        "ok": False,
        "action": action_name,
        "id": action_id,
        "debounce": True,
        "retry_after_sec": deb.retry_after_sec,
        "mode": deps.bumi.mode,
        "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
        "msg": deb.msg,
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
    if not deps.bumi or not deps.bumi.cw:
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

    # Stop/default: only abort WAIT loops on explicit emergency, or when idle.
    # Joystick-release default during teach_ready/exit_walk must NOT sticky-abort
    # the next session (log: ABORT set → next TEACH_READY dies in 0.25s).
    if action_id == 17:
        emergency = bool(
            data.get("emergency")
            or data.get("estop")
            or str(data.get("stop", "")).lower() in ("1", "true", "yes")
        )
        sess_busy = bool(deps.bumi.session.op_busy())
        if emergency or not sess_busy:
            deps.bumi.request_abort(reason=f"api_cmd:{action_name or 'default'}")
        else:
            deps.bumi._add_log(
                "ABORT skip: session busy — default 仅清零轴，不中断模式操作"
                f"（emergency=0 session={deps.bumi.session.state.value}）"
            )
    else:
        # Exclusive session: deny every non-stop intent (incl. swing/shake/cheer)
        busy_gate = _session_gate(Intent.GENERIC_CMD)
        if not busy_gate.ok and busy_gate.code == "busy":
            return _session_deny(action_name, action_id, busy_gate)
        # Accepted new command: drop stale abort from a prior stop while idle
        deps.bumi.clear_abort()

    # default always allowed; motion/start blocked when unmatched
    if action_id != 17:
        ready, err = deps.dds_cmd_ready()
        if not ready:
            return err

    if action_id != 0:
        deps.jog_halt()
    deps.bumi._add_log(f"HTTP /api/cmd action={action_name} ver={ver} hor={hor} mode={deps.bumi.mode}")
    if action_id in deps.ZERO_AXES:
        ver, hor = 0.0, 0.0

    # Safety gate for teach/stand-up only. playteach stays open for tanqiBot class.
    # 7=startteach, 12=falltostand — refuse when legs heavily faulted
    # unless BUMI_IGNORE_LEG_GATE is on (default on for field recording).
    if action_id in (7, 12):
        leg_n = deps.bumi._leg_error_count()
        if leg_n >= 10 and not ignore_leg_gate():
            deps.bumi._add_log(
                f"{action_name}: 拒绝 leg_err={leg_n}/13（请先复位，勿反复起身/开录）"
            )
            return jsonify({
                "ok": False,
                "action": action_name,
                "id": action_id,
                "leg_blocked": True,
                "leg_errors": leg_n,
                "mode": deps.bumi.mode,
                "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
                "msg": (
                    f"腿故障 {leg_n}/13。请先关机断电复位清腿错，"
                    "再起身/开始示教（上课 playteach 不受此拦截）"
                ),
            })
        if leg_n >= 10 and ignore_leg_gate():
            deps.bumi._add_log(
                f"{action_name}: WARN leg_err={leg_n}/13 仍放行"
                f"（BUMI_IGNORE_LEG_GATE=on）"
            )

    # START is a toggle: sending it in mode 0 would disable the robot.
    if action_id == 5:
        if deps.bumi.mode == 0 or deps.bumi.mode == 1:
            deps.bumi._add_log(f"跳过使能: 当前已是 mode={deps.bumi.mode}，再发 START 会失能")
            return jsonify({"ok": True, "action": "start", "id": 5,
                            "skipped": True, "mode": deps.bumi.mode,
                            "msg": "已在使能/准备，未发送 START"})
        if deps.bumi.mode not in (30, -1):
            deps.bumi._add_log(f"跳过使能: mode={deps.bumi.mode} 非失能态，拒绝 START")
            return jsonify({"ok": True, "action": "start", "id": 5,
                            "skipped": True, "mode": deps.bumi.mode,
                            "msg": f"当前 Mode {deps.bumi.mode}，未发送 START"})
        deps.bumi.send(5, 0.0, 0.0)
        deps.bumi.wait_mode(0, 2.0)
        return jsonify({"ok": True, "action": "start", "id": 5, "mode": deps.bumi.mode})

    if action_id == 6:
        gate = _session_gate(Intent.PREPARE)
        if not gate.ok:
            return _session_deny(action_name, action_id, gate)
        denied = _debounce_deny(action_name, action_id, idx)
        if denied is not None:
            return denied
        # Walk/action modes cannot SWITCH 0→1 directly — route via exit_walk/recover.
        if deps.bumi.mode in getattr(
            deps.bumi, "_PREPARE_EXIT_WALK_MODES", frozenset({2, 5, 8, 9, 10})
        ):
            deps.bumi._add_log(
                f"switch: mode={deps.bumi.mode} → recover_after_stand(soft) "
                "（勿盲发 SWITCH）"
            )
            ok = deps.bumi.recover_after_stand(force_disable=False)
        else:
            ok = deps.bumi.prepare()
        link = deps.bumi.link_fail_payload()
        if ok:
            msg = "已请求准备"
        elif deps.bumi.mode_op_busy():
            msg = "模式操作忙，请稍候"
        elif link:
            msg = str(link.get("msg") or "DDS 链路异常")
        elif deps.bumi._last_force_failed:
            msg = "强制失败，请关机复位"
        elif deps.bumi.mode == 2:
            msg = "仍卡走路(2)：请扶稳后点「扶稳强制回准备」或关机复位"
        elif deps.bumi.mode == 23:
            msg = "卡在播放示教(23)，请先退出再准备"
        else:
            msg = "未能进入准备"
        payload = {
            "ok": ok,
            "action": "switch",
            "id": 6,
            "mode": deps.bumi.mode,
            "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
            "busy": (not ok and deps.bumi.mode_op_busy()),
            "force_failed": deps.bumi._last_force_failed,
            "session": deps.bumi.session.snapshot(
                robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
            ),
            "msg": msg,
        }
        if link:
            payload["reason"] = link.get("reason")
            payload["link"] = link
        return jsonify(payload)

    # 起身/躺下：与 recover 互斥，避免叠指令；强制零速度
    if action_id in (12, 13):
        stand_intent = Intent.FALLTOSTAND if action_id == 12 else Intent.STANDTOFALL
        gate = _session_gate(stand_intent)
        if not gate.ok:
            return _session_deny(action_name, action_id, gate)
        if deps.bumi.mode_op_busy():
            deps.bumi._add_log(f"{action_name}: 拒绝，模式操作忙")
            return jsonify({
                "ok": False,
                "action": action_name,
                "id": action_id,
                "busy": True,
                "mode": deps.bumi.mode,
                "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
                "msg": "回准备/就绪进行中，请稍候再点起身/躺下",
            })
        ver, hor = 0.0, 0.0
        deps.bumi._add_log(f"{action_name}: force ver=0 hor=0 (ignore slider)")

    # falltostand: pulsed send (APP-like) instead of single write
    if action_id == 12:
        denied = _debounce_deny(action_name, action_id, idx)
        if denied is not None:
            return denied
        deps.bumi._add_log(
            f"HTTP falltostand begin mode={deps.bumi.mode} pose={deps.bumi._pose_name()} "
            f"leg={deps.bumi._leg_error_count()}/13 ignore={ignore_leg_gate()}"
        )
        # wait_s floor raised: Stage A+B field budget ≈ 18+30; wall uses max(wait, A+B)
        stood = deps.bumi.pulse_falltostand(pulses=3, gap_s=0.35, wait_s=60.0)
        pose = deps.bumi._pose_name()
        leg_n = deps.bumi._leg_error_count()
        link = deps.bumi.link_fail_payload()
        if stood:
            msg = "已起身/站立"
        elif link:
            msg = str(link.get("msg") or "DDS 链路异常，起身已中止")
        else:
            msg = (
                "起身未进入27/站立（指令已脉冲发出；"
                "请确认只开 BumiServer、关掉 APP；"
                "仍失败则断电复位清腿错）"
            )
        deps.bumi._add_log(
            f"HTTP falltostand end ok={stood} mode={deps.bumi.mode} pose={pose} "
            f"leg={leg_n}/13 msg={msg}"
        )
        payload = {
            "ok": stood,
            "action": action_name,
            "id": action_id,
            "mode": deps.bumi.mode,
            "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
            "pose": pose,
            "leg_errors": leg_n,
            "ignore_leg_gate": ignore_leg_gate(),
            "pulsed": True,
            "msg": msg,
            "session": deps.bumi.session.snapshot(
                robot_mode=deps.bumi.mode, pose=pose
            ),
        }
        if link:
            payload["reason"] = link.get("reason")
            payload["link"] = link
        return jsonify(payload)

    if action_id == 10:
        gate = _session_gate(Intent.PLAYTEACH)
        if not gate.ok:
            return _session_deny(action_name, action_id, gate)

    if action_id == 7:
        gate = _session_gate(Intent.STARTTEACH)
        if not gate.ok:
            return _session_deny(action_name, action_id, gate)

    if action_id == 8:
        gate = _session_gate(Intent.SAVETEACH)
        if not gate.ok:
            return _session_deny(action_name, action_id, gate)

    # B3: after session gates; skip default(17) inside helper
    denied = _debounce_deny(action_name, action_id, idx)
    if denied is not None:
        return denied

    ok = deps.bumi.send(action_id, ver=ver, hor=hor, data_idx=idx)
    return jsonify({
        "ok": ok,
        "action": action_name,
        "id": action_id,
        "mode": deps.bumi.mode,
        "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
        "ver": ver,
        "hor": hor,
        "session": deps.bumi.session.snapshot(
            robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
        ),
    })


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
    if not deps.bumi: return jsonify({"ok": False, "error": "no controller"}), 503
    data = request.get_json() or {}
    text = data.get("text", "").strip()
    if not text: return jsonify({"ok": False, "error": "empty text"}), 400

    intent, action_id, ver, hor, msg = parse_intent(text)
    deps.bumi._add_log(f"💬 '{text}' → {intent}")

    if action_id == 6:
        deps.bumi.prepare()
    elif action_id == 5 and deps.bumi.mode in (0, 1):
        deps.bumi._add_log(f"跳过使能: 当前已是 mode={deps.bumi.mode}")
    elif action_id is not None:
        if action_id in deps.ZERO_AXES:
            ver, hor = 0.0, 0.0
        deps.bumi.send(action_id, ver=ver, hor=hor)
    return jsonify({"ok": True, "text": text, "intent": intent,
                    "action_id": action_id, "ver": ver, "hor": hor, "msg": msg,
                    "mode": deps.bumi.mode})


