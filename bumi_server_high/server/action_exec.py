"""Unified gated action execution for /api/cmd and /api/llm (Step4)."""
from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

from bumi_server_high.core.constants import ACTIONS, MODE_NAMES, ignore_leg_gate
from bumi_server_high.core.session_fsm import Intent
from bumi_server_high.server import deps


def _session_gate(intent: Intent):
    return deps.bumi.session.check(
        intent,
        robot_mode=deps.bumi.mode,
        pose=deps.bumi._pose_name(),
    )


def _session_deny_body(action_name: str, action_id: int, gate) -> Dict[str, Any]:
    deps.bumi._add_log(
        f"SESSION deny action={action_name} [{gate.code}] {gate.msg}"
    )
    return {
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
    }


def _debounce_deny_body(action_name: str, action_id: int, index: int = 0) -> Optional[Dict[str, Any]]:
    if action_id == 17:
        return None
    deb = deps.bumi.debouncer.allow(action_id, index)
    if deb.ok:
        return None
    deps.bumi._add_log(
        f"DEBOUNCE deny action={action_name} retry_after={deb.retry_after_sec}s"
    )
    return {
        "ok": False,
        "action": action_name,
        "id": action_id,
        "debounce": True,
        "retry_after_sec": deb.retry_after_sec,
        "mode": deps.bumi.mode,
        "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
        "msg": deb.msg,
    }


def resolve_action(raw: Any) -> Tuple[Optional[int], str]:
    action_id = None
    action_name = ""
    if isinstance(raw, bool):
        return None, ""
    if isinstance(raw, int) or (isinstance(raw, str) and raw.strip().lstrip("-").isdigit()):
        action_id = int(raw)
        action_name = ACTIONS.get(action_id, {}).get("id", str(action_id))
        return action_id, action_name
    action_name = str(raw).lower().strip()
    for aid, info in ACTIONS.items():
        if info["id"] == action_name:
            return aid, action_name
    return None, action_name


def execute_action_with_gate(
    action_id: int,
    *,
    ver: float = 0.0,
    hor: float = 0.0,
    index: int = 0,
    source: str = "api_cmd",
    emergency: bool = False,
) -> Tuple[Dict[str, Any], int]:
    """
    Shared path for cmd/llm.
    Returns (body_dict, http_status).
    ``ok`` for teach actions is True only when outcome==confirmed.
    """
    if not deps.bumi or not deps.bumi.cw:
        return {
            "ok": False,
            "error": "DDS not connected",
            "dds_unmatched": True,
            "source": source,
        }, 503

    if action_id not in ACTIONS:
        return {
            "ok": False,
            "error": f"Unknown action id {action_id}",
            "known": sorted(set(a["id"] for a in ACTIONS.values())),
            "source": source,
        }, 400

    action_name = ACTIONS[action_id]["id"]
    idx = int(index or 0)

    if action_id == 17:
        # Mode23 退出依赖 DEFAULT/jog stream；若先 request_abort，stream 会被立刻掐死
        # （日志：exit23_* aborted n=0 → 退不出 23）。卡在 23 时只清 abort、跑 exit。
        if int(deps.bumi.mode) == 23 and not emergency:
            deps.bumi.clear_abort()
            deps.bumi._add_log(
                "ABORT skip: mode=23 default → exit_play_teach（勿 abort 掐流）"
            )
        else:
            sess_busy = bool(deps.bumi.session.op_busy())
            if emergency or not sess_busy:
                deps.bumi.request_abort(reason=f"{source}:{action_name}")
            else:
                deps.bumi._add_log(
                    "ABORT skip: session busy — default 仅清零轴，不中断模式操作"
                    f"（emergency=0 session={deps.bumi.session.state.value} source={source}）"
                )
    else:
        busy_gate = _session_gate(Intent.GENERIC_CMD)
        if not busy_gate.ok and busy_gate.code == "busy":
            body = _session_deny_body(action_name, action_id, busy_gate)
            body["source"] = source
            return body, 200
        # Mode23: block swing/cheer/dance/etc (DEFAULT=17 and WALK=0 still allowed)
        if action_id not in (0, 17) and int(deps.bumi.mode) == 23:
            gate23 = _session_gate(Intent.GENERIC_CMD)
            if not gate23.ok:
                body = _session_deny_body(action_name, action_id, gate23)
                body["source"] = source
                return body, 200
        deps.bumi.clear_abort()

    if action_id != 17:
        ready, err = deps.dds_cmd_ready()
        if not ready:
            data: Dict[str, Any] = {
                "ok": False,
                "error": "dds not ready",
                "source": source,
            }
            code = 503
            if isinstance(err, tuple) and len(err) >= 2:
                resp, code = err[0], int(err[1])
                try:
                    parsed = resp.get_json(silent=True)
                except Exception:
                    parsed = None
                if isinstance(parsed, dict):
                    data = dict(parsed)
                    data["source"] = source
            return data, code

    if action_id != 0:
        deps.jog_halt()
    deps.bumi._add_log(
        f"HTTP {source} action={action_name} ver={ver} hor={hor} mode={deps.bumi.mode}"
    )
    if action_id in deps.ZERO_AXES:
        ver, hor = 0.0, 0.0

    # Stop while stuck in play-teach(23): force exit (DEFAULT + short jog)
    if action_id == 17 and int(deps.bumi.mode) == 23:
        exit_fn = getattr(deps.bumi, "teach_exit_play", None)
        if callable(exit_fn):
            tr = exit_fn()
        else:
            from bumi_server_high.core.teach_pipeline import run_exit_play_teach

            tr = run_exit_play_teach(deps.bumi, getattr(deps.bumi, "teach_tx", None))
        left = int(deps.bumi.mode) != 23
        return {
            "ok": left,
            "action": "default",
            "id": 17,
            "mode": deps.bumi.mode,
            "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
            "exited_23": left,
            "msg": tr.msg or ("已退出示教播放" if left else "停止已发，请确认是否仍 Mode23"),
            "source": source,
            "session": deps.bumi.session.snapshot(
                robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
            ),
            "teach": deps.bumi.teach_snapshot() if hasattr(deps.bumi, "teach_snapshot") else None,
        }, 200

    if action_id in (7, 12):
        leg_n = deps.bumi._leg_error_count()
        if leg_n >= 10 and not ignore_leg_gate():
            deps.bumi._add_log(
                f"{action_name}: 拒绝 leg_err={leg_n}/13（请先复位，勿反复起身/开录）"
            )
            return {
                "ok": False,
                "action": action_name,
                "id": action_id,
                "leg_blocked": True,
                "leg_errors": leg_n,
                "mode": deps.bumi.mode,
                "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
                "source": source,
                "msg": (
                    f"腿故障 {leg_n}/13。请先关机断电复位清腿错，"
                    "再起身/开始示教（上课 playteach 不受此拦截）"
                ),
            }, 200
        if leg_n >= 10 and ignore_leg_gate():
            deps.bumi._add_log(
                f"{action_name}: WARN leg_err={leg_n}/13 仍放行"
                f"（leg_gate bypass on, source={source}）"
            )

    if action_id == 5:
        if deps.bumi.mode == 0 or deps.bumi.mode == 1:
            deps.bumi._add_log(f"跳过使能: 当前已是 mode={deps.bumi.mode}，再发 START 会失能")
            return {
                "ok": True,
                "action": "start",
                "id": 5,
                "skipped": True,
                "mode": deps.bumi.mode,
                "source": source,
                "msg": "已在使能/准备，未发送 START",
            }, 200
        if deps.bumi.mode not in (30, -1):
            deps.bumi._add_log(f"跳过使能: mode={deps.bumi.mode} 非失能态，拒绝 START")
            return {
                "ok": True,
                "action": "start",
                "id": 5,
                "skipped": True,
                "mode": deps.bumi.mode,
                "source": source,
                "msg": f"当前 Mode {deps.bumi.mode}，未发送 START",
            }, 200
        deps.bumi.send(5, 0.0, 0.0)
        deps.bumi.wait_mode(0, 2.0)
        return {
            "ok": True,
            "action": "start",
            "id": 5,
            "mode": deps.bumi.mode,
            "source": source,
        }, 200

    if action_id == 6:
        gate = _session_gate(Intent.PREPARE)
        if not gate.ok:
            body = _session_deny_body(action_name, action_id, gate)
            body["source"] = source
            return body, 200
        denied = _debounce_deny_body(action_name, action_id, idx)
        if denied is not None:
            denied["source"] = source
            return denied, 200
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
            "source": source,
        }
        if link:
            payload["reason"] = link.get("reason")
            payload["link"] = link
        return payload, 200

    if action_id in (12, 13):
        stand_intent = Intent.FALLTOSTAND if action_id == 12 else Intent.STANDTOFALL
        gate = _session_gate(stand_intent)
        if not gate.ok:
            body = _session_deny_body(action_name, action_id, gate)
            body["source"] = source
            return body, 200
        if deps.bumi.mode_op_busy():
            deps.bumi._add_log(f"{action_name}: 拒绝，模式操作忙")
            return {
                "ok": False,
                "action": action_name,
                "id": action_id,
                "busy": True,
                "mode": deps.bumi.mode,
                "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
                "source": source,
                "msg": "回准备/就绪进行中，请稍候再点起身/躺下",
            }, 200
        ver, hor = 0.0, 0.0
        deps.bumi._add_log(f"{action_name}: force ver=0 hor=0 (ignore slider)")

    if action_id == 12:
        denied = _debounce_deny_body(action_name, action_id, idx)
        if denied is not None:
            denied["source"] = source
            return denied, 200
        cool_left = float(deps.bumi._stand_cooldown_remaining())
        if cool_left > 0:
            blocked, cool_msg = deps.bumi._stand_blocked_by_cooldown()
            deps.bumi._add_log(
                f"HTTP falltostand blocked stand_cooldown left={cool_left:.0f}s"
            )
            return {
                "ok": False,
                "action": action_name,
                "id": action_id,
                "mode": deps.bumi.mode,
                "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
                "pose": deps.bumi._pose_name(),
                "leg_errors": deps.bumi._leg_error_count(),
                "leg_standby": deps.bumi._leg_standby_count(),
                "stand_cooldown_s": round(cool_left, 1),
                "reason": "stand_cooldown",
                "msg": cool_msg if blocked else f"起身冷却中剩余 {cool_left:.0f}s",
                "source": source,
                "session": deps.bumi.session.snapshot(
                    robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
                ),
            }, 200
        deps.bumi._add_log(
            f"HTTP falltostand begin mode={deps.bumi.mode} pose={deps.bumi._pose_name()} "
            f"fault={deps.bumi._leg_error_count()}/13 "
            f"standby={deps.bumi._leg_standby_count()}/13 ignore={ignore_leg_gate()}"
        )
        stood = deps.bumi.pulse_falltostand(pulses=3, gap_s=0.35, wait_s=60.0)
        pose = deps.bumi._pose_name()
        leg_n = deps.bumi._leg_error_count()
        standby_n = deps.bumi._leg_standby_count()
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
            f"fault={leg_n}/13 standby={standby_n}/13 msg={msg}"
        )
        payload = {
            "ok": stood,
            "action": action_name,
            "id": action_id,
            "mode": deps.bumi.mode,
            "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
            "pose": pose,
            "leg_errors": leg_n,
            "leg_standby": standby_n,
            "ignore_leg_gate": ignore_leg_gate(),
            "pulsed": True,
            "msg": msg,
            "source": source,
            "session": deps.bumi.session.snapshot(
                robot_mode=deps.bumi.mode, pose=pose
            ),
        }
        if link:
            payload["reason"] = link.get("reason")
            payload["link"] = link
        return payload, 200

    if action_id == 10:
        gate = _session_gate(Intent.PLAYTEACH)
        if not gate.ok:
            body = _session_deny_body(action_name, action_id, gate)
            body["source"] = source
            return body, 200
    if action_id == 7:
        gate = _session_gate(Intent.STARTTEACH)
        if not gate.ok:
            body = _session_deny_body(action_name, action_id, gate)
            body["source"] = source
            return body, 200
    if action_id == 9:
        gate = _session_gate(Intent.ENDTEACH)
        if not gate.ok:
            body = _session_deny_body(action_name, action_id, gate)
            body["source"] = source
            return body, 200
    if action_id == 8:
        gate = _session_gate(Intent.SAVETEACH)
        if not gate.ok:
            body = _session_deny_body(action_name, action_id, gate)
            body["source"] = source
            return body, 200

    denied = _debounce_deny_body(action_name, action_id, idx)
    if denied is not None:
        denied["source"] = source
        return denied, 200

    if action_id in (7, 8, 9, 10):
        if action_id == 7:
            tr = deps.bumi.teach_start(slot_id=idx)
        elif action_id == 9:
            tr = deps.bumi.teach_end()
        elif action_id == 8:
            tr = deps.bumi.teach_save(slot_id=idx)
        else:
            tr = deps.bumi.teach_play(slot_id=idx)
        ledger_row = None
        try:
            from bumi_server_high.teach.ledger import apply_teach_outcome

            slot_for_ledger = int(tr.slot_id or idx or 0)
            ledger_row = apply_teach_outcome(action_id, slot_for_ledger, tr.outcome)
        except Exception as e:
            deps.bumi._add_log(f"TEACH ledger update skip: {e}")
        body = tr.as_dict()
        body.update({
            "action": action_name,
            "id": action_id,
            "mode": deps.bumi.mode,
            "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
            "ver": ver,
            "hor": hor,
            "index": idx,
            "source": source,
            "session": deps.bumi.session.snapshot(
                robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
            ),
            "teach": deps.bumi.teach_snapshot(),
            "ledger": ledger_row,
        })
        return body, 200

    ok = deps.bumi.send(action_id, ver=ver, hor=hor, data_idx=idx)
    return {
        "ok": ok,
        "action": action_name,
        "id": action_id,
        "mode": deps.bumi.mode,
        "mode_name": MODE_NAMES.get(deps.bumi.mode, "?"),
        "ver": ver,
        "hor": hor,
        "source": source,
        "session": deps.bumi.session.snapshot(
            robot_mode=deps.bumi.mode, pose=deps.bumi._pose_name()
        ),
    }, 200
