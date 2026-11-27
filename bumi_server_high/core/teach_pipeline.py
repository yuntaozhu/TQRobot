"""Teach transaction: send + wait workmode confirmation (Action ≠ WorkMode).

Action: STARTTEACH=7, SAVETEACH=8, ENDTEACH=9, PLAYTEACH=10.
WorkMode: RECORD=11, END=12, PLAY=23.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Optional


class TeachStage(str, Enum):
    IDLE = "idle"
    RECORDING = "recording"
    RECORDED = "recorded"
    SAVING = "saving"
    SAVED = "saved"
    PLAYING = "playing"
    VERIFIED = "verified"


@dataclass
class TeachActionResult:
    ok: bool
    outcome: str  # rejected|sent|confirmed|timeout|aborted|link_failed
    teach_stage: str
    slot_id: Optional[int]
    workmode: int
    confirmation_source: str  # robot_mode|operator_manual|none
    msg: str

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "outcome": self.outcome,
            "teach_stage": self.teach_stage,
            "slot_id": self.slot_id,
            "workmode": self.workmode,
            "confirmation_source": self.confirmation_source,
            "msg": self.msg,
        }


def require_end_before_save() -> bool:
    raw = os.environ.get("BUMI_REQUIRE_END_BEFORE_SAVE", "").strip().lower()
    if raw:
        return raw in ("1", "true", "yes", "on")
    try:
        from bumi_server_high.core.server_config import load_server_config

        return bool(load_server_config().get("require_end_before_save", True))
    except Exception:
        return True


def _result(
    outcome: str,
    stage: TeachStage,
    *,
    slot_id: Optional[int],
    workmode: int,
    msg: str,
    source: str = "none",
) -> TeachActionResult:
    return TeachActionResult(
        ok=(outcome == "confirmed"),
        outcome=outcome,
        teach_stage=stage.value,
        slot_id=slot_id,
        workmode=workmode,
        confirmation_source=source,
        msg=msg,
    )


class TeachTransaction:
    """Server-side teach lifecycle bound to one slot_id at a time."""

    START_TIMEOUT_S = 5.0
    END_TIMEOUT_S = 3.0
    SAVE_SETTLE_S = 0.5
    PLAY_ENTER_S = 2.5
    PLAY_DONE_S = 60.0
    SLOT_MIN = 1
    # APP 动作库编号可达数百；线协议 ControlCmd.data 为 uint16（最大 65535）
    # 可用环境变量 BUMI_TEACH_SLOT_MAX 覆盖（默认 65535）
    SLOT_MAX = int(os.environ.get("BUMI_TEACH_SLOT_MAX", "65535") or "65535")

    def __init__(self, log: Optional[Callable[[str], None]] = None):
        self._lock = threading.RLock()
        self.stage = TeachStage.IDLE
        self.slot_id: Optional[int] = None
        self._log = log

    def _emit(self, msg: str) -> None:
        if self._log:
            try:
                self._log(msg)
            except Exception:
                pass

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "teach_stage": self.stage.value,
                "slot_id": self.slot_id,
                "require_end_before_save": require_end_before_save(),
            }

    def reset(self, reason: str = "") -> None:
        with self._lock:
            self.stage = TeachStage.IDLE
            self.slot_id = None
            if reason:
                self._emit(f"TEACH reset: {reason}")

    def mark_aborted(self) -> None:
        with self._lock:
            if self.stage in (
                TeachStage.RECORDING,
                TeachStage.RECORDED,
                TeachStage.SAVING,
                TeachStage.PLAYING,
            ):
                self._emit(f"TEACH aborted at stage={self.stage.value} slot={self.slot_id}")
            # Keep slot_id for diagnostics; stage idle so save/play cannot claim success
            self.stage = TeachStage.IDLE

    def _valid_slot(self, slot_id: int) -> bool:
        return self.SLOT_MIN <= int(slot_id) <= self.SLOT_MAX


def run_teach_start(robot: Any, tx: TeachTransaction, slot_id: int = 0) -> TeachActionResult:
    """STARTTEACH(7) → wait workmode 11.

    Accepts prepare(1) or walk(2) while standing (field: prepare-only never entered 11;
    official gamepad edge also fires from standing walk).
    """
    mode = int(getattr(robot, "mode", -1))
    pose = str(getattr(robot, "_pose_name", lambda: "unknown")())
    if mode not in (1, 2):
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg=f"开始示教需要准备(1)或走路(2)+站立，当前 mode={mode}",
        )
    if pose != "standing":
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg=f"开始示教需要站立，当前 pose={pose}",
        )
    if not getattr(robot, "connected", False):
        return _result(
            "link_failed", tx.stage, slot_id=slot_id, workmode=mode,
            msg="DDS 未连接",
        )

    with tx._lock:
        if tx.stage == TeachStage.RECORDING:
            return _result(
                "rejected", tx.stage, slot_id=tx.slot_id, workmode=mode,
                msg="已在录制中，请先结束示教",
            )
        if tx.stage == TeachStage.PLAYING:
            return _result(
                "rejected", tx.stage, slot_id=tx.slot_id, workmode=mode,
                msg="播放中禁止开始录制",
            )

    # Best-effort SetMode(1) — some firmwares accept teach only after HighController set.
    write_sm = getattr(robot, "_write_setmode_high", None)
    if callable(write_sm):
        try:
            write_sm(1)
        except Exception:
            pass

    # Gamepad-like stream: DEFAULT keepalive then STARTTEACH burst (field: single
    # writes of 7/10 were ignored while FALLTOSTAND pulses worked).
    ok = False
    stream = getattr(robot, "stream_action", None)
    if callable(stream):
        stream(17, duration_s=0.35, hz=30.0, tag="teach_keepalive")
        for burst in range(1, 4):
            if getattr(robot, "aborted", lambda: False)():
                break
            tx._emit(f"TEACH start stream burst {burst}/3")
            stream(
                7,
                duration_s=0.9,
                hz=40.0,
                data_idx=0,
                stop_mode=11,
                tag=f"startteach_{burst}",
            )
            if int(getattr(robot, "mode", -1)) == 11:
                ok = True
                break
            if robot.wait_mode(11, 1.5):
                ok = True
                break
            stream(17, duration_s=0.25, hz=30.0, tag="teach_gap")
    else:
        for _ in range(3):
            if not robot.send(7, 0.0, 0.0, data_idx=0, log=True):
                return _result(
                    "link_failed", tx.stage, slot_id=slot_id, workmode=robot.mode,
                    msg="STARTTEACH 写出失败",
                )
            if robot.wait_mode(11, TeachTransaction.START_TIMEOUT_S / 3.0):
                ok = True
                break
            time.sleep(0.2)

    if getattr(robot, "aborted", lambda: False)():
        tx.mark_aborted()
        return _result(
            "aborted", TeachStage.IDLE, slot_id=slot_id, workmode=robot.mode,
            msg="开始示教被急停中断",
        )
    if not ok:
        return _result(
            "timeout", tx.stage, slot_id=slot_id, workmode=robot.mode,
            msg=f"未在 {TeachTransaction.START_TIMEOUT_S}s 内进入录制(11)",
        )

    with tx._lock:
        tx.stage = TeachStage.RECORDING
        tx.slot_id = int(slot_id) if slot_id else tx.slot_id
    return _result(
        "confirmed", TeachStage.RECORDING, slot_id=tx.slot_id, workmode=robot.mode,
        msg="已进入录制(11)", source="robot_mode",
    )


def run_teach_end(robot: Any, tx: TeachTransaction) -> TeachActionResult:
    """ENDTEACH(9) → wait workmode 12 or leave 11."""
    mode = int(getattr(robot, "mode", -1))
    with tx._lock:
        stage = tx.stage
        slot_id = tx.slot_id
    if stage != TeachStage.RECORDING and mode != 11:
        return _result(
            "rejected", stage, slot_id=slot_id, workmode=mode,
            msg=f"结束示教需要录制中，stage={stage.value} mode={mode}",
        )

    if not robot.send(9, 0.0, 0.0, data_idx=0, log=True):
        return _result(
            "link_failed", stage, slot_id=slot_id, workmode=robot.mode,
            msg="ENDTEACH 写出失败",
        )

    # Prefer 12; also accept leave 11 (some firmwares skip lingering on 12)
    t0 = time.time()
    saw_leave = False
    while time.time() - t0 < TeachTransaction.END_TIMEOUT_S:
        if getattr(robot, "aborted", lambda: False)():
            tx.mark_aborted()
            return _result(
                "aborted", TeachStage.IDLE, slot_id=slot_id, workmode=robot.mode,
                msg="结束示教被急停中断",
            )
        m = int(robot.mode)
        if m == 12:
            saw_leave = True
            break
        if m != 11:
            saw_leave = True
            break
        time.sleep(0.05)

    if not saw_leave:
        return _result(
            "timeout", stage, slot_id=slot_id, workmode=robot.mode,
            msg=f"未在 {TeachTransaction.END_TIMEOUT_S}s 内离开录制(11)",
        )

    with tx._lock:
        tx.stage = TeachStage.RECORDED
    return _result(
        "confirmed", TeachStage.RECORDED, slot_id=slot_id, workmode=robot.mode,
        msg="录制已结束，可保存", source="robot_mode",
    )


def run_teach_save(robot: Any, tx: TeachTransaction, slot_id: int) -> TeachActionResult:
    """SAVETEACH(8, slot) — hard reject while still mode 11 / RECORDING."""
    mode = int(getattr(robot, "mode", -1))
    pose = str(getattr(robot, "_pose_name", lambda: "unknown")())
    if not tx._valid_slot(slot_id):
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg=f"槽位 index 须在 {tx.SLOT_MIN}–{tx.SLOT_MAX}，收到 {slot_id}",
        )
    if pose == "lying":
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg="平躺中禁止保存示教",
        )

    with tx._lock:
        stage = tx.stage
        bound = tx.slot_id

    if mode == 11 or stage == TeachStage.RECORDING:
        return _result(
            "rejected", stage, slot_id=slot_id, workmode=mode,
            msg="仍在录制(11)：请先结束示教(ENDTEACH)再保存",
        )

    if require_end_before_save() and stage not in (
        TeachStage.RECORDED,
        TeachStage.SAVED,
        TeachStage.PLAYING,
        TeachStage.VERIFIED,
    ):
        # Allow re-save from SAVED; otherwise require RECORDED
        if stage != TeachStage.SAVED:
            return _result(
                "rejected", stage, slot_id=slot_id, workmode=mode,
                msg=f"保存前须先结束录制（stage={stage.value}）",
            )

    if bound is not None and int(bound) != 0 and int(bound) != int(slot_id):
        # Soft warn only — classroom may bind slot at save time
        tx._emit(f"TEACH save slot mismatch bound={bound} save={slot_id}")

    with tx._lock:
        tx.stage = TeachStage.SAVING
        tx.slot_id = int(slot_id)

    if not robot.send(8, 0.0, 0.0, data_idx=int(slot_id), log=True):
        with tx._lock:
            tx.stage = TeachStage.RECORDED
        return _result(
            "link_failed", TeachStage.RECORDED, slot_id=slot_id, workmode=robot.mode,
            msg="SAVETEACH 写出失败",
        )

    # Settle: leave 11 if any; prefer not stuck in recording
    t0 = time.time()
    while time.time() - t0 < TeachTransaction.SAVE_SETTLE_S:
        if getattr(robot, "aborted", lambda: False)():
            tx.mark_aborted()
            return _result(
                "aborted", TeachStage.IDLE, slot_id=slot_id, workmode=robot.mode,
                msg="保存被急停中断",
            )
        time.sleep(0.05)

    if int(robot.mode) == 11:
        with tx._lock:
            tx.stage = TeachStage.RECORDED
        return _result(
            "timeout", TeachStage.RECORDED, slot_id=slot_id, workmode=robot.mode,
            msg="保存后仍停留在录制(11)，未确认",
        )

    if not getattr(robot, "connected", True):
        with tx._lock:
            tx.stage = TeachStage.RECORDED
        return _result(
            "link_failed", TeachStage.RECORDED, slot_id=slot_id, workmode=robot.mode,
            msg="保存确认期间链路断开",
        )

    with tx._lock:
        tx.stage = TeachStage.SAVED
    return _result(
        "confirmed", TeachStage.SAVED, slot_id=slot_id, workmode=robot.mode,
        msg=f"已保存槽位 #{slot_id}", source="robot_mode",
    )


def run_teach_play(robot: Any, tx: TeachTransaction, slot_id: int) -> TeachActionResult:
    """PLAYTEACH(10): Stage A enter 23; Stage B natural return to 1."""
    mode = int(getattr(robot, "mode", -1))
    if not tx._valid_slot(slot_id):
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg=f"槽位 index 须在 {tx.SLOT_MIN}–{tx.SLOT_MAX}",
        )
    if mode == 30:
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg="失能(30)下无法播放示教",
        )
    if mode == 23 or tx.stage == TeachStage.PLAYING:
        return _result(
            "rejected", tx.stage, slot_id=slot_id, workmode=mode,
            msg="已在播放示教(23)，请等待结束",
        )

    # Prefer server tx SAVED; classroom playteach may still play without this session's save
    with tx._lock:
        saved_here = tx.stage in (
            TeachStage.SAVED,
            TeachStage.VERIFIED,
            TeachStage.PLAYING,
        ) and (tx.slot_id is None or int(tx.slot_id) == int(slot_id) or tx.slot_id == 0)

    stream = getattr(robot, "stream_action", None)
    if callable(stream):
        stream(17, duration_s=0.25, hz=30.0, tag="play_keepalive")
        if not stream(
            10,
            duration_s=0.8,
            hz=40.0,
            ver=0.0,
            hor=0.0,
            data_idx=int(slot_id),
            stop_mode=23,
            tag=f"playteach_{slot_id}",
        ):
            return _result(
                "link_failed", tx.stage, slot_id=slot_id, workmode=robot.mode,
                msg="PLAYTEACH 写出失败",
            )
    elif not robot.send(10, 0.0, 0.0, data_idx=int(slot_id), log=True):
        return _result(
            "link_failed", tx.stage, slot_id=slot_id, workmode=robot.mode,
            msg="PLAYTEACH 写出失败",
        )

    with tx._lock:
        tx.stage = TeachStage.PLAYING
        tx.slot_id = int(slot_id)

    # Stage A
    if not robot.wait_mode(23, TeachTransaction.PLAY_ENTER_S):
        if getattr(robot, "aborted", lambda: False)():
            tx.mark_aborted()
            return _result(
                "aborted", TeachStage.IDLE, slot_id=slot_id, workmode=robot.mode,
                msg="播放启动被急停中断",
            )
        with tx._lock:
            tx.stage = TeachStage.SAVED if saved_here else TeachStage.IDLE
        return _result(
            "timeout", tx.stage, slot_id=slot_id, workmode=robot.mode,
            msg="未进入播放(23)",
        )

    # Stage B: wait leave 23; field often sticks — nudge DEFAULT stream, still
    # treat "entered 23" as play success (classroom cares that playback started).
    t0 = time.time()
    left_23 = False
    nudged = False
    while time.time() - t0 < TeachTransaction.PLAY_DONE_S:
        if getattr(robot, "aborted", lambda: False)():
            tx.mark_aborted()
            return _result(
                "aborted", TeachStage.IDLE, slot_id=slot_id, workmode=robot.mode,
                msg="播放被急停中断",
            )
        if not getattr(robot, "connected", True):
            tx.mark_aborted()
            return _result(
                "link_failed", TeachStage.IDLE, slot_id=slot_id, workmode=robot.mode,
                msg="播放中 DDS 断链",
            )
        m = int(robot.mode)
        if m != 23:
            left_23 = True
            break
        # Mid-play nudge once if still stuck after ~8s
        if (not nudged) and (time.time() - t0) >= 8.0:
            nudged = True
            stream = getattr(robot, "stream_action", None)
            tx._emit("TEACH play nudge DEFAULT to leave 23")
            if callable(stream):
                stream(17, duration_s=0.6, hz=40.0, stop_mode=None, tag="play_nudge")
            else:
                robot.send(17, 0.0, 0.0, log=True)
        time.sleep(0.1)

    with tx._lock:
        tx.stage = TeachStage.SAVED

    if left_23:
        return _result(
            "confirmed", TeachStage.SAVED, slot_id=slot_id, workmode=robot.mode,
            msg=f"播放完成（已离开23）槽 #{slot_id}", source="robot_mode",
        )

    # Entered 23 but did not leave — force exit (DEFAULT + short jog, field-proven).
    tx._emit("TEACH play stuck in 23 → exit_play_teach")
    exited = run_exit_play_teach(robot, tx=tx)
    return _result(
        "confirmed", TeachStage.SAVED, slot_id=slot_id, workmode=robot.mode,
        msg=(
            f"已进入播放(23)槽 #{slot_id}；"
            + (exited.msg or "已尝试强制退出")
        ),
        source="robot_mode",
    )


def run_exit_play_teach(
    robot: Any, tx: Any = None
) -> TeachActionResult:
    """Leave firmware Mode23: DEFAULT burst, then short walk nudge + DEFAULT.

    Field log 2026-11-18: single DEFAULT often stuck; jog walk kicked 23→2.
    """
    mode = int(getattr(robot, "mode", -1))
    emit = getattr(tx, "_emit", None) if tx is not None else None

    def _log(msg: str) -> None:
        if callable(emit):
            try:
                emit(msg)
                return
            except Exception:
                pass
        add = getattr(robot, "_add_log", None)
        if callable(add):
            try:
                add(msg)
            except Exception:
                pass

    slot_id = None
    if tx is not None:
        try:
            slot_id = getattr(tx, "slot_id", None)
        except Exception:
            slot_id = None

    if mode != 23:
        return _result(
            "confirmed",
            TeachStage.IDLE,
            slot_id=slot_id,
            workmode=mode,
            msg="当前非播放示教(23)，无需退出",
            source="robot_mode",
        )

    stream = getattr(robot, "stream_action", None)
    _log("EXIT23: DEFAULT stream 1.2s")
    if callable(stream):
        stream(17, duration_s=1.2, hz=40.0, tag="exit23_default")
    else:
        for i in range(24):
            robot.send(17, 0.0, 0.0, log=(i == 0))
            time.sleep(0.05)
    time.sleep(0.15)
    if int(getattr(robot, "mode", -1)) != 23:
        if tx is not None:
            with getattr(tx, "_lock", _NullLock()):
                if hasattr(tx, "stage"):
                    tx.stage = TeachStage.SAVED
        return _result(
            "confirmed",
            TeachStage.SAVED,
            slot_id=slot_id,
            workmode=robot.mode,
            msg="已退出播放示教(23)",
            source="robot_mode",
        )

    # Short forward jog then stop — matches field recovery at 19:25:24
    _log("EXIT23: short jog nudge then DEFAULT")
    if callable(stream):
        stream(
            0,
            duration_s=0.35,
            hz=40.0,
            ver=0.35,
            hor=0.0,
            tag="exit23_jog",
        )
        stream(17, duration_s=0.6, hz=40.0, tag="exit23_stop")
    else:
        robot.send(0, 0.35, 0.0, log=True)
        time.sleep(0.35)
        robot.send(17, 0.0, 0.0, log=True)
        time.sleep(0.2)

    left = int(getattr(robot, "mode", -1)) != 23
    if tx is not None:
        try:
            with getattr(tx, "_lock", _NullLock()):
                if hasattr(tx, "stage"):
                    tx.stage = TeachStage.SAVED if left else TeachStage.PLAYING
        except Exception:
            pass
    return _result(
        "confirmed" if left else "timeout",
        TeachStage.SAVED if left else TeachStage.PLAYING,
        slot_id=slot_id,
        workmode=robot.mode,
        msg=(
            "已退出播放示教(23)（含轻推）"
            if left
            else "仍卡在播放示教(23)，请急停或再试停止"
        ),
        source="robot_mode",
    )


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False
