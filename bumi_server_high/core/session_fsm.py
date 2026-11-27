"""High-bridge session FSM — intent gate over robot workmode + in-flight ops.

Does **not** replace firmware workmodes (0/1/2/23/…). It decides whether the
HTTP/DDS bridge may start a user intent right now, and tracks exclusive ops
(prepare / teach_ready / recover / stand) so logs and APIs share one vocabulary.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Optional


class SessionState(str, Enum):
    IDLE = "idle"
    PREPARE_OP = "prepare_op"
    TEACH_READY_OP = "teach_ready_op"
    RECOVER_OP = "recover_op"
    STAND_OP = "stand_op"
    TEACH_RECORD = "teach_record"
    TEACH_PLAY = "teach_play"


class Intent(str, Enum):
    PREPARE = "prepare"
    TEACH_READY = "teach_ready"
    RECOVER = "recover"
    PLAYTEACH = "playteach"
    STARTTEACH = "startteach"
    ENDTEACH = "endteach"
    SAVETEACH = "saveteach"
    FALLTOSTAND = "falltostand"
    STANDTOFALL = "standtofall"
    DEFAULT = "default"
    GENERIC_CMD = "generic_cmd"


# Firmware workmodes we care about for gating
MODE_ENABLE = 0
MODE_PREPARE = 1
MODE_WALK = 2
MODE_TEACH_RECORD = 11
MODE_TEACH_END = 12
MODE_PLAY_TEACH = 23
MODE_PROTECT = 26
MODE_FALL_TO_STAND = 27
MODE_DISABLE = 30

_BUSY_SESSIONS = frozenset({
    SessionState.PREPARE_OP,
    SessionState.TEACH_READY_OP,
    SessionState.RECOVER_OP,
    SessionState.STAND_OP,
})

_OP_INTENT_TO_STATE = {
    Intent.PREPARE: SessionState.PREPARE_OP,
    Intent.TEACH_READY: SessionState.TEACH_READY_OP,
    Intent.RECOVER: SessionState.RECOVER_OP,
    Intent.FALLTOSTAND: SessionState.STAND_OP,
    Intent.STANDTOFALL: SessionState.STAND_OP,
}


@dataclass(frozen=True)
class GateResult:
    ok: bool
    code: str
    msg: str
    session: str

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "code": self.code,
            "msg": self.msg,
            "session": self.session,
        }


def _ok(session: SessionState, msg: str = "允许") -> GateResult:
    return GateResult(True, "ok", msg, session.value)


def _deny(session: SessionState, code: str, msg: str) -> GateResult:
    return GateResult(False, code, msg, session.value)


def evaluate(
    intent: Intent,
    *,
    session: SessionState,
    robot_mode: int,
    pose: str = "unknown",
) -> GateResult:
    """Pure decision table. Safe to unit-test without DDS."""
    pose = (pose or "unknown").lower()

    # default / stop always allowed at FSM layer (still subject to DDS match)
    if intent == Intent.DEFAULT:
        return _ok(session, "停止/DEFAULT 允许")

    # Exclusive mode ops in flight — only stop/default may interrupt
    if session in _BUSY_SESSIONS:
        return _deny(
            session,
            "busy",
            f"模式操作进行中({session.value})，请稍候再试（急停除外）",
        )

    # Stick in play-teach(23): no re-entry play, no pretend 0→1 prepare,
    # no generic performance cmds (swing/cheer/dance) — only DEFAULT / walk escape.
    if robot_mode == MODE_PLAY_TEACH or session == SessionState.TEACH_PLAY:
        if intent == Intent.PLAYTEACH:
            return _deny(
                session if session != SessionState.IDLE else SessionState.TEACH_PLAY,
                "in_playback",
                "已在播放示教(23)，请等待结束或先停止/失能退出后再播",
            )
        if intent == Intent.PREPARE:
            return _deny(
                session if session != SessionState.IDLE else SessionState.TEACH_PLAY,
                "in_playback",
                "卡在播放示教(23)：无法 SWITCH 进准备，请先停止/急停/失能退出 23",
            )
        if intent == Intent.STARTTEACH:
            return _deny(
                session if session != SessionState.IDLE else SessionState.TEACH_PLAY,
                "in_playback",
                "播放示教中，禁止开始示教录制",
            )
        if intent == Intent.GENERIC_CMD:
            return _deny(
                session if session != SessionState.IDLE else SessionState.TEACH_PLAY,
                "in_playback",
                "播放示教(23)中禁止动作口令，请先按停止退出",
            )

    if robot_mode == MODE_PROTECT:
        if intent in (Intent.PLAYTEACH, Intent.STARTTEACH, Intent.PREPARE,
                      Intent.FALLTOSTAND, Intent.TEACH_READY):
            return _deny(session, "protect", "保护模式(26)，请先复位后再操作")

    if intent == Intent.STARTTEACH:
        # Field+SDK: STARTTEACH is accepted from prepare(1) or walk(2) while standing.
        # Requiring prepare-only blocked classroom when soft/force leave-walk failed.
        if robot_mode not in (MODE_PREPARE, MODE_WALK):
            return _deny(
                session,
                "bad_mode",
                f"开始示教需要准备(1)或走路(2)+站立，当前 mode={robot_mode}",
            )
        if pose != "standing":
            return _deny(
                session,
                "bad_pose",
                f"开始示教需要站立，当前 pose={pose}",
            )
        return _ok(session, "允许开始示教")

    if intent == Intent.ENDTEACH:
        if robot_mode != MODE_TEACH_RECORD and session != SessionState.TEACH_RECORD:
            return _deny(
                session,
                "bad_mode",
                f"结束示教需要录制中(11)，当前 mode={robot_mode}",
            )
        return _ok(session, "允许结束示教")

    if intent == Intent.SAVETEACH:
        # When require_end_before_save: must leave 11 first (ENDTEACH).
        # Official SDK sample: SAVETEACH while recording ends+saves in one step.
        try:
            from bumi_server_high.core.teach_pipeline import require_end_before_save

            need_end = bool(require_end_before_save())
        except Exception:
            need_end = True
        if robot_mode == MODE_TEACH_RECORD and need_end:
            return _deny(
                session,
                "bad_order",
                "仍在录制(11)：请先结束示教(ENDTEACH)再保存",
            )
        # After ENDTEACH firmware may land in 12, 1, or walk(2).
        if robot_mode not in (
            MODE_PREPARE,
            MODE_TEACH_END,
            MODE_WALK,
            MODE_ENABLE,
            MODE_TEACH_RECORD,
        ):
            return _deny(
                session,
                "bad_mode",
                f"保存示教需准备(1)/结束(12)/走路(2)/使能(0)/录制(11)，当前 mode={robot_mode}",
            )
        if pose == "lying":
            return _deny(session, "bad_pose", "平躺中禁止保存示教")
        return _ok(session, "允许保存示教")

    if intent == Intent.PLAYTEACH:
        if robot_mode in (MODE_DISABLE,):
            return _deny(session, "bad_mode", "失能(30)下无法播放示教，请先使能")
        return _ok(session, "允许播放示教")

    if intent == Intent.PREPARE:
        return _ok(session, "允许进入准备流程")

    if intent == Intent.TEACH_READY:
        return _ok(session, "允许示教就绪")

    if intent == Intent.RECOVER:
        return _ok(session, "允许回准备")

    if intent in (Intent.FALLTOSTAND, Intent.STANDTOFALL):
        return _ok(session, "允许起身/躺下")

    return _ok(session, "允许通用指令")


def sync_session_from_robot(session: SessionState, robot_mode: int) -> SessionState:
    """Derive soft session tags from firmware mode when no exclusive op is active."""
    if session in _BUSY_SESSIONS:
        return session
    if robot_mode == MODE_PLAY_TEACH:
        return SessionState.TEACH_PLAY
    if robot_mode == MODE_TEACH_RECORD:
        return SessionState.TEACH_RECORD
    if session in (SessionState.TEACH_PLAY, SessionState.TEACH_RECORD):
        return SessionState.IDLE
    return session


class SessionFSM:
    """Thread-safe session holder + exclusive op begin/end."""

    def __init__(self, log: Optional[Callable[[str], None]] = None):
        self._lock = threading.RLock()
        self._state = SessionState.IDLE
        self._op_tag = ""
        self._op_since = 0.0
        self._log = log

    def _emit(self, msg: str) -> None:
        if self._log:
            try:
                self._log(msg)
            except Exception:
                pass

    @property
    def state(self) -> SessionState:
        with self._lock:
            return self._state

    def snapshot(self, robot_mode: int = -1, pose: str = "") -> dict:
        with self._lock:
            st = self._state
            if robot_mode >= 0 and st not in _BUSY_SESSIONS:
                st = sync_session_from_robot(st, robot_mode)
                self._state = st
            return {
                "session": st.value,
                "op_tag": self._op_tag,
                "op_busy": st in _BUSY_SESSIONS,
                "op_age_sec": (
                    round(time.time() - self._op_since, 2) if self._op_since else 0.0
                ),
                "pose": pose or "",
                "robot_mode": robot_mode,
            }

    def check(
        self,
        intent: Intent,
        *,
        robot_mode: int,
        pose: str = "unknown",
    ) -> GateResult:
        with self._lock:
            if self._state not in _BUSY_SESSIONS:
                self._state = sync_session_from_robot(self._state, robot_mode)
            return evaluate(
                intent,
                session=self._state,
                robot_mode=robot_mode,
                pose=pose,
            )

    def op_busy(self) -> bool:
        """True while an exclusive mode op (prepare/ready/recover/stand) is in flight."""
        with self._lock:
            return self._state in _BUSY_SESSIONS

    def begin_op(self, intent: Intent, tag: str = "") -> GateResult:
        """Acquire exclusive prepare/teach_ready/recover/stand session."""
        target = _OP_INTENT_TO_STATE.get(intent)
        if target is None:
            return _deny(self.state, "bad_intent", f"{intent} 不是独占操作")
        with self._lock:
            if self._state in _BUSY_SESSIONS:
                return _deny(
                    self._state,
                    "busy",
                    f"模式操作进行中({self._state.value}/{self._op_tag})，请稍候",
                )
            self._state = target
            self._op_tag = tag or intent.value
            self._op_since = time.time()
            self._emit(f"SESSION begin {self._state.value} tag={self._op_tag}")
            return _ok(self._state, f"已进入 {self._state.value}")

    def end_op(self, intent: Optional[Intent] = None) -> None:
        with self._lock:
            if self._state not in _BUSY_SESSIONS:
                return
            if intent is not None:
                expect = _OP_INTENT_TO_STATE.get(intent)
                if expect is not None and self._state != expect:
                    # Still release to avoid deadlock if mismatched
                    self._emit(
                        f"SESSION end mismatch have={self._state.value} "
                        f"expect={expect.value} — force idle"
                    )
            prev = self._state.value
            self._state = SessionState.IDLE
            self._op_tag = ""
            self._op_since = 0.0
            self._emit(f"SESSION end {prev} → idle")

    def note_robot_mode(self, robot_mode: int) -> None:
        with self._lock:
            if self._state in _BUSY_SESSIONS:
                return
            nxt = sync_session_from_robot(self._state, robot_mode)
            if nxt != self._state:
                self._emit(f"SESSION sync {self._state.value} → {nxt.value} mode={robot_mode}")
                self._state = nxt
