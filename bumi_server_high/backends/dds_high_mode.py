"""DDS High — prepare / recover / teach_ready mode ops (Phase B5)."""
from __future__ import annotations

import time

from bumi_server_high.core.constants import (
    MODE_NAMES,
    cmd_axes_len,
    ignore_leg_gate,
    pack_cmd_axes,
)
from bumi_server_high.core.hw_guard import hw_block_stand_enabled
from bumi_server_high.core.session_fsm import Intent
from bumi_server_high.core.runtime_log import LOG_FILE


class DdsModeMixin:
    # Soft exit (P1): multi-pass DEFAULT/WALK/SetMode/SWITCH; never auto-force.
    SOFT_EXIT_WALK_WAIT_S = 3.0
    SOFT_EXIT_WALK_PASSES = 3
    # After force-collapse, refuse stand pulses for this many seconds.
    STAND_COOLDOWN_S = 25.0

    def _write_setmode_high(self, mode: int = 1) -> bool:
        """Best-effort SetMode(HighController) before SWITCH (P1 soft assist)."""
        mw = getattr(self, "mw", None)
        if mw is None:
            return False
        try:
            from bumi_control.types import SetMode

            sm = SetMode(mode=int(mode))
            mw.write(sm)
            self._add_log(f"exit_walk: SetMode(mode={int(mode)}) HighController")
            return True
        except Exception as e:
            self._add_log(f"exit_walk: SetMode write fail {e}")
            return False

    def _mark_stand_cooldown(self, reason: str, sec: float | None = None) -> None:
        dur = float(self.STAND_COOLDOWN_S if sec is None else sec)
        self._stand_cooldown_until = time.time() + max(0.0, dur)
        self._stand_cooldown_reason = str(reason or "cooldown")
        self._add_log(
            f"STAND_COOLDOWN {dur:.0f}s reason={self._stand_cooldown_reason} "
            "— 禁止连打起身"
        )

    def _stand_cooldown_remaining(self) -> float:
        until = float(getattr(self, "_stand_cooldown_until", 0.0) or 0.0)
        return max(0.0, until - time.time())

    def _stand_blocked_by_cooldown(self) -> tuple[bool, str]:
        left = self._stand_cooldown_remaining()
        if left <= 0:
            return False, ""
        reason = getattr(self, "_stand_cooldown_reason", "") or "cooldown"
        return True, (
            f"起身冷却中剩余 {left:.0f}s（{reason}）。"
            "强制回准备后勿连点起身；请扶稳等待、或断电复位后再起"
        )

    def _soft_exit_walk_once(self, pass_label: str = "1", wait_s: float = 2.5) -> bool:
        """One soft attempt: DEFAULT + zero-speed WALK + SetMode + SWITCH."""
        self._add_log(f"exit_walk: soft pass {pass_label} wait={wait_s:.1f}s")
        if getattr(self, "aborted", None) and self.aborted():
            self._set_link_fail("aborted", tag=f"exit_walk:{pass_label}")
            self._add_log(f"exit_walk: soft pass {pass_label} aborted")
            return False
        self.send(17, 0.0, 0.0, log=True)
        time.sleep(0.15)
        self.send(0, 0.0, 0.0, log=True)
        time.sleep(0.15)
        self.send(17, 0.0, 0.0, log=True)
        time.sleep(0.1)
        self._write_setmode_high(1)
        time.sleep(0.1)
        self.send(6, 0.0, 0.0, log=True)
        t0 = time.time()
        stall = self._stall_tracker_begin()
        while time.time() - t0 < wait_s:
            if getattr(self, "aborted", None) and self.aborted():
                self._set_link_fail("aborted", tag=f"exit_walk:{pass_label}")
                self._add_log(f"exit_walk: soft pass {pass_label} aborted")
                return False
            reason = self._stall_tracker_check(
                stall, tag=f"exit_walk:{pass_label}"
            )
            if reason:
                self._add_log(
                    f"exit_walk: soft pass {pass_label} {reason} — stop waiting"
                )
                return False
            if self.mode in (0, 1):
                return True
            if self.mode != 2:
                return self.mode in (0, 1, 30)
            time.sleep(0.1)
        return self.mode in (0, 1)

    def _force_exit_walk_pulse(self) -> bool:
        """force=True path: skip soft; 17 + pulsed START → 30 → 0.

        Field log: soft 0% under leg_err=13; force 5→30→5→0 succeeded in ~0.64s
        when soft was skipped. Pulse START up to 3× so a single lost frame does
        not immediately force_failed.
        """
        self._add_log("exit_walk: FORCE skip soft → 停止(17) + 脉冲使能(5)")
        self.send(17, 0.0, 0.0, log=True)
        time.sleep(0.2)

        def _pulse_start(target_modes: frozenset, label: str, wait_s: float = 2.0) -> bool:
            for i in range(3):
                if getattr(self, "aborted", None) and self.aborted():
                    self._set_link_fail("aborted", tag=f"exit_walk_force:{label}")
                    self._add_log(f"exit_walk: force {label} aborted")
                    return False
                ok_pf, fail = self.preflight_dds(tag=f"exit_walk_force_{label}_{i+1}")
                if not ok_pf:
                    self._add_log(
                        f"exit_walk: force {label} preflight "
                        f"{fail.get('reason')} — stop"
                    )
                    return False
                self._add_log(
                    f"exit_walk: force {label} START pulse {i+1}/3 "
                    f"mode_now={self.mode}"
                )
                self.send(5, 0.0, 0.0, log=True)
                t0 = time.time()
                stall = self._stall_tracker_begin()
                while time.time() - t0 < wait_s:
                    reason = self._stall_tracker_check(
                        stall, tag=f"exit_walk_force:{label}"
                    )
                    if reason:
                        self._add_log(f"exit_walk: force {label} WAIT {reason}")
                        break
                    if self.mode in target_modes:
                        self._add_log(
                            f"exit_walk: force {label} ok mode={self.mode} "
                            f"t={time.time()-t0:.2f}s pulse={i+1}"
                        )
                        return True
                    time.sleep(0.08)
                if self.mode in target_modes:
                    return True
                time.sleep(0.35)
            return self.mode in target_modes

        if self.mode == 2:
            if not _pulse_start(frozenset({30, 0, 1}), "to_disable", wait_s=2.0):
                self._mark_force_failed("强制 START 未离开走路(2)")
                return False
        if self.mode == 30:
            if not _pulse_start(frozenset({0, 1}), "to_enable", wait_s=2.0):
                self._mark_force_failed("失能后使能失败，仍非 mode 0/1")
                return False
        ok = self.mode in (0, 1, 30)
        if not ok and self.mode == 2:
            self._mark_force_failed("强制后仍卡走路(2)")
        return ok

    def _mark_force_failed(self, detail: str) -> None:
        self._last_force_failed = True
        self._add_log(
            f"exit_walk: force_failed — {detail}。"
            "请关机断电复位清腿错后再使能→准备（勿继续连点）"
        )

    def _force_failed_blocks(self) -> bool:
        """Sticky force_failed while still walk(2) with high leg_err."""
        if not getattr(self, "_last_force_failed", False):
            return False
        if self.mode != 2:
            return False
        try:
            return self._leg_error_count() >= 10
        except Exception:
            return True

    def _clear_force_failed_if_recovered(self) -> None:
        if not getattr(self, "_last_force_failed", False):
            return
        if self.mode != 2 or self._leg_error_count() < 10:
            self._last_force_failed = False
            self._add_log(
                f"exit_walk: clear force_failed "
                f"(mode={self.mode} leg={self._leg_error_count()}/13)"
            )

    # Falltostand Stage A/B (field: enter 27 can take >40s; leave 27→stand ~25s)
    PULSE_STAGE_A_OBSERVE_S = 6.0
    PULSE_STAGE_A_GROUPS = 3
    PULSE_STAGE_B_WINDOW_S = 30.0
    PULSE_STAND_OK_MODES = frozenset({1, 2, 8})

    def _hw_stand_gate(self, *, tag: str = "") -> tuple[bool, dict]:
        """Log hardware warn; optionally hard-block stand when configured."""
        hw = self.hw_warn_snapshot()
        if hw.get("active") and hw.get("headline"):
            self._add_log(f"{tag + ': ' if tag else ''}{hw['headline']}")
        if (
            hw.get("level") == "critical"
            and hw_block_stand_enabled()
        ):
            self._add_log(
                f"{tag + ': ' if tag else ''}HW_BLOCK_STAND — "
                f"拒起身/就绪（hw_block_stand=on）"
            )
            return False, hw
        return True, hw

    @staticmethod
    def _pulse_stand_ok(mode: int, pose: str) -> bool:
        """Standing success: pose standing and mode prepare/walk/greeting."""
        return pose == "standing" and int(mode) in (1, 2, 8)

    def _pulse_now(self) -> float:
        return time.time()

    def _pulse_sleep(self, sec: float) -> None:
        time.sleep(sec)

    def pulse_falltostand(
        self,
        pulses: int = 3,
        gap_s: float = 0.35,
        wait_s: float = 25.0,
        *,
        _holding_mode_lock: bool = False,
        stage_a_observe_s: float | None = None,
        stage_a_groups: int | None = None,
        stage_b_window_s: float | None = None,
    ) -> bool:
        """Send FALLTOSTAND(12) in short pulses (closer to APP edge/stream).

        Takes exclusive ``stand_op`` + ``_recover_lock`` unless caller already holds
        a mode-op lock (e.g. ``teach_ready``). Stop/default sets ``abort_event``.

        Two-stage wait (P1):
          A) up to N pulse groups, each followed by observe window for mode 27
          B) on saw27, reset deadline and wait for standing in modes 1/2/8
        """
        own_lock = False
        if not _holding_mode_lock:
            if not self.try_mode_op("起身", intent=Intent.FALLTOSTAND):
                self._add_log(
                    "======== PULSE_FALLTOSTAND END ok=False reason=session_busy ========"
                )
                return False
            own_lock = True
        if getattr(self, "clear_abort", None):
            self.clear_abort()
        try:
            blocked, cool_msg = self._stand_blocked_by_cooldown()
            if blocked:
                self._add_log(
                    "======== PULSE_FALLTOSTAND END ok=False reason=stand_cooldown "
                    f"{cool_msg} ========"
                )
                self._last_link_fail = {
                    "reason": "stand_cooldown",
                    "msg": cool_msg,
                }
                return False
            return self._pulse_falltostand_body(
                pulses=pulses,
                gap_s=gap_s,
                wait_s=wait_s,
                stage_a_observe_s=stage_a_observe_s,
                stage_a_groups=stage_a_groups,
                stage_b_window_s=stage_b_window_s,
            )
        finally:
            if own_lock:
                self.release_mode_op()

    def _pulse_falltostand_body(
        self,
        pulses: int = 3,
        gap_s: float = 0.35,
        wait_s: float = 25.0,
        stage_a_observe_s: float | None = None,
        stage_a_groups: int | None = None,
        stage_b_window_s: float | None = None,
    ) -> bool:
        """Inner two-stage pulse/wait (caller owns session lock if any)."""
        observe_s = (
            self.PULSE_STAGE_A_OBSERVE_S
            if stage_a_observe_s is None
            else float(stage_a_observe_s)
        )
        groups = (
            self.PULSE_STAGE_A_GROUPS
            if stage_a_groups is None
            else max(1, int(stage_a_groups))
        )
        stage_b_s = (
            self.PULSE_STAGE_B_WINDOW_S
            if stage_b_window_s is None
            else float(stage_b_window_s)
        )
        min_ab = groups * observe_s
        # wait_s remains a caller ceiling; never shorter than A+B field budget
        wall_budget = max(float(wait_s), min_ab + stage_b_s)
        # Reserve Stage B; use the rest for trigger retries (field may need >40s to enter 27)
        stage_a_budget = max(min_ab, wall_budget - stage_b_s)

        pose0 = self._pose_name()
        frames0 = self.frames
        mode0 = self.mode
        t_wall0 = self._pulse_now()
        stage_a_deadline = t_wall0 + stage_a_budget
        self._add_log("======== PULSE_FALLTOSTAND START ========")
        self._log_diag("pulse_before")
        self._snapshot("pulse_before")
        try:
            self._matched("pulse_before")
        except Exception:
            pass

        if self._pulse_stand_ok(self.mode, pose0):
            self._add_log(f"pulse_falltostand: already standing mode={self.mode}")
            self._add_log("======== PULSE_FALLTOSTAND END ok=True reason=already_standing ========")
            return True

        # P0-3: protect mode — never pulse stand
        if int(self.mode) == 26:
            self._add_log(
                "======== PULSE_FALLTOSTAND END ok=False reason=protect "
                "mode=26 请断电复位 ========"
            )
            self._dump_stand_fail("protect_mode_26")
            return False

        ok_pf, fail = self.preflight_dds(tag="pulse_falltostand")
        if not ok_pf:
            self._add_log(
                f"======== PULSE_FALLTOSTAND END ok=False reason={fail.get('reason')} ========"
            )
            return False
        ok_hw, hw = self._hw_stand_gate(tag="pulse_falltostand")
        if not ok_hw:
            self._last_link_fail = {
                "reason": "hw_block",
                "msg": hw.get("headline") or "硬件危急，已拦截起身",
                "hw_warn": hw,
            }
            self._add_log(
                "======== PULSE_FALLTOSTAND END ok=False reason=hw_block ========"
            )
            return False

        # Already in 27 while still lying = often a "zombie" shell (log: gyro=0,
        # no motion for 30s). Must pulse a full group before Stage B — never
        # jump straight to wait with zero action=12 writes.
        if self.mode == 27 and pose0 == "lying":
            self._add_log(
                f"pulse_falltostand: already in 27 + lying → 先发满一组起身脉冲 "
                f"再 Stage B window={stage_b_s:.1f}s"
            )
            self.send(17, 0.0, 0.0, log=True)
            self._pulse_sleep(0.15)
            self._pulse_send_group(pulses=pulses, gap_s=gap_s)
            return self._pulse_stage_b_wait(
                frames0=frames0,
                mode0=mode0,
                pose0=pose0,
                t_wall0=t_wall0,
                wall_budget=wall_budget,
                stage_b_s=stage_b_s,
                saw27_already=True,
            )
        if self.mode == 27:
            self._add_log(
                f"pulse_falltostand: already in 27 pose={pose0} → Stage B "
                f"window={stage_b_s:.1f}s"
            )
            return self._pulse_stage_b_wait(
                frames0=frames0,
                mode0=mode0,
                pose0=pose0,
                t_wall0=t_wall0,
                wall_budget=wall_budget,
                stage_b_s=stage_b_s,
                saw27_already=True,
            )

        leg_n = self._leg_error_count()
        ignore = ignore_leg_gate()
        self._add_log(
            f"pulse_falltostand: plan StageA budget={stage_a_budget:.1f}s "
            f"observe={observe_s:.1f}s min_groups={groups} "
            f"pulses/group={pulses} gap={gap_s}s | StageB={stage_b_s:.1f}s "
            f"wall={wall_budget:.1f}s (wait_s={wait_s}) "
            f"mode0={mode0} pose0={pose0} frames0={frames0} "
            f"leg={leg_n}/13 ignore_leg={ignore}"
        )

        # Clear any lingering walk/jog axes before stand request
        self.send(17, 0.0, 0.0, log=True)
        self._pulse_sleep(0.15)

        g = 0
        while self._pulse_now() < stage_a_deadline:
            if getattr(self, "aborted", None) and self.aborted():
                self._add_log("======== PULSE_FALLTOSTAND END ok=False reason=aborted ========")
                return False
            if int(self.mode) == 26:
                self._add_log(
                    "======== PULSE_FALLTOSTAND END ok=False reason=protect "
                    f"mode=26 after groups={g} 请断电复位 ========"
                )
                self._dump_stand_fail("protect_mode_26_stage_a")
                return False
            if self._pulse_now() - t_wall0 >= wall_budget:
                break

            g += 1
            self._add_log(
                f"pulse_falltostand: StageA group {g} "
                f"(left={stage_a_deadline - self._pulse_now():.1f}s)"
            )
            entered27 = self._pulse_send_group(pulses=pulses, gap_s=gap_s)
            if int(self.mode) == 26:
                self._add_log(
                    "======== PULSE_FALLTOSTAND END ok=False reason=protect "
                    f"mode=26 during StageA group={g} 请断电复位 ========"
                )
                self._dump_stand_fail("protect_mode_26_stage_a_group")
                return False
            if entered27 or self.mode == 27:
                self._add_log(
                    f"pulse_falltostand: StageA→B on group {g} (mode={self.mode})"
                )
                return self._pulse_stage_b_wait(
                    frames0=frames0,
                    mode0=mode0,
                    pose0=pose0,
                    t_wall0=t_wall0,
                    wall_budget=wall_budget,
                    stage_b_s=stage_b_s,
                    saw27_already=True,
                )
            if self._pulse_stand_ok(self.mode, self._pose_name()):
                self._add_log(
                    "======== PULSE_FALLTOSTAND END ok=True reason=stage_a_standing ========"
                )
                return True

            # Observe window for delayed firmware entry into 27
            obs0 = self._pulse_now()
            obs_deadline = min(obs0 + observe_s, stage_a_deadline)
            last_mode = self.mode
            last_pose = self._pose_name()
            last_tick = obs0
            stall = self._stall_tracker_begin()
            while self._pulse_now() < obs_deadline:
                reason = self._stall_tracker_check(
                    stall, tag="pulse_stage_a", now=self._pulse_now()
                )
                if reason:
                    self._add_log(
                        f"======== PULSE_FALLTOSTAND END ok=False reason={reason} ========"
                    )
                    return False
                if self._pulse_now() - t_wall0 >= wall_budget:
                    break
                pose = self._pose_name()
                if int(self.mode) == 26:
                    self._add_log(
                        "======== PULSE_FALLTOSTAND END ok=False reason=protect "
                        f"mode=26 during observe g={g} 请断电复位 ========"
                    )
                    self._dump_stand_fail("protect_mode_26_observe")
                    return False
                if self.mode == 27:
                    self._add_log(
                        f"pulse_falltostand: StageA saw27 during observe "
                        f"group={g} t_obs={self._pulse_now() - obs0:.1f}s"
                    )
                    return self._pulse_stage_b_wait(
                        frames0=frames0,
                        mode0=mode0,
                        pose0=pose0,
                        t_wall0=t_wall0,
                        wall_budget=wall_budget,
                        stage_b_s=stage_b_s,
                        saw27_already=True,
                    )
                if self._pulse_stand_ok(self.mode, pose):
                    self._add_log(
                        "======== PULSE_FALLTOSTAND END ok=True "
                        "reason=stage_a_observe_standing ========"
                    )
                    return True
                if self.mode != last_mode or pose != last_pose:
                    self._add_log(
                        f"pulse_falltostand: StageA observe t={self._pulse_now() - obs0:.1f}s "
                        f"mode {last_mode}→{self.mode}({MODE_NAMES.get(self.mode, '?')}) "
                        f"pose {last_pose}→{pose}"
                    )
                    last_mode = self.mode
                    last_pose = pose
                if self._pulse_now() - last_tick >= 2.0:
                    last_tick = self._pulse_now()
                    self._log_diag(
                        f"pulse_stage_a g={g} t={self._pulse_now() - obs0:.0f}s"
                    )
                self._pulse_sleep(0.25)

            self._add_log(
                f"pulse_falltostand: StageA group {g} no-27 after observe "
                f"mode={self.mode} pose={self._pose_name()}"
            )

        # Never entered 27 after Stage A budget
        self._snapshot("pulse_fail")
        self._dump_stand_fail(
            f"stage_a_timeout groups={g} observe={observe_s}s budget={stage_a_budget:.1f}s "
            f"mode0={mode0}→{self.mode} pose0={pose0}→{self._pose_name()} "
            f"Δframes={self.frames - frames0} wall={self._pulse_now() - t_wall0:.1f}s"
        )
        self._add_log("======== PULSE_FALLTOSTAND END ok=False reason=stage_a_timeout ========")
        return self._pulse_stand_ok(self.mode, self._pose_name())

    def _pulse_send_group(self, pulses: int = 3, gap_s: float = 0.35) -> bool:
        """Send one full pulse group of action=12.

        Even if mode becomes 27 on pulse 1/3, still finish the group — firmware
        often needs the full edge train to start the stand trajectory (zombie 27).
        """
        saw27 = False
        n = max(1, int(pulses))
        for i in range(n):
            if getattr(self, "aborted", None) and self.aborted():
                return False
            if int(self.mode) == 26:
                self._add_log(
                    f"pulse_falltostand: protect(26) — 中止脉冲组 "
                    f"剩余 {n - i} 不发"
                )
                return False
            mode_pre = self.mode
            frames_pre = self.frames
            ok = self.send(12, 0.0, 0.0, log=True)
            self._pulse_sleep(gap_s)
            self._add_log(
                f"pulse_falltostand: pulse {i + 1}/{n} write_ok={ok} "
                f"mode {mode_pre}→{self.mode} pose={self._pose_name()} "
                f"Δframes={self.frames - frames_pre} "
                f"status_age={self._status_age_sec():.2f}s "
                f"cmd_readers={self._cmd_readers_safe()}"
            )
            if int(self.mode) == 26:
                self._add_log(
                    f"pulse_falltostand: entered protect(26) on pulse {i + 1} "
                    f"— 立即停止本组"
                )
                return False
            if self.mode == 27:
                if not saw27:
                    self._add_log(
                        f"pulse_falltostand: entered 27 on pulse {i + 1} "
                        f"— 继续打满本组剩余 {n - i - 1} 脉冲"
                    )
                saw27 = True
        return saw27 or self.mode == 27

    def _gyro_almost_still(self, thresh: float = 0.08) -> bool:
        try:
            g = list(getattr(self, "gyro", [0.0, 0.0, 0.0]) or [0.0, 0.0, 0.0])
            return abs(g[0]) + abs(g[1]) + abs(g[2]) < thresh
        except Exception:
            return False

    def _pulse_stage_b_wait(
        self,
        *,
        frames0: int,
        mode0: int,
        pose0: str,
        t_wall0: float,
        wall_budget: float,
        stage_b_s: float,
        saw27_already: bool,
    ) -> bool:
        """Stage B: after saw27 (or already in 27), wait for standing completion."""
        t_b0 = self._pulse_now()
        deadline = t_b0 + stage_b_s
        saw27 = saw27_already or self.mode == 27
        last_mode = self.mode
        last_pose = self._pose_name()
        last_tick = t_b0
        stall = self._stall_tracker_begin()
        zombie_since: float | None = None
        zombie_reactivates = 0
        max_zombie_reactivates = 2
        zombie_still_s = 6.0
        self._add_log(
            f"pulse_falltostand: StageB start window={stage_b_s:.1f}s "
            f"mode={self.mode} pose={last_pose} saw27={saw27}"
        )

        while True:
            now = self._pulse_now()
            if int(self.mode) == 26:
                self._add_log(
                    "======== PULSE_FALLTOSTAND END ok=False reason=protect "
                    f"mode=26 stage=B t={now - t_b0:.1f}s 请断电复位 ========"
                )
                self._dump_stand_fail("protect_mode_26_stage_b")
                return False
            reason = self._stall_tracker_check(
                stall, tag="pulse_stage_b", now=now
            )
            if reason:
                self._log_diag(f"pulse_{reason}")
                self._add_log(
                    f"======== PULSE_FALLTOSTAND END ok=False reason={reason} "
                    f"stage=B t={now - t_b0:.1f}s saw27={saw27} ========"
                )
                return False
            if now >= deadline or now - t_wall0 >= wall_budget:
                break

            if self.mode == 27:
                if not saw27:
                    # First sighting of 27 inside Stage B — refresh window
                    saw27 = True
                    deadline = now + stage_b_s
                    self._add_log(
                        f"pulse_falltostand: StageB saw27 refresh +{stage_b_s:.1f}s"
                    )
                saw27 = True

            pose = self._pose_name()
            if self.mode != last_mode or pose != last_pose:
                self._add_log(
                    f"pulse_falltostand: StageB t={now - t_b0:.1f}s "
                    f"mode {last_mode}→{self.mode}({MODE_NAMES.get(self.mode, '?')}) "
                    f"pose {last_pose}→{pose} frames={self.frames} "
                    f"Δframes={self.frames - frames0} saw27={saw27}"
                )
                last_mode = self.mode
                last_pose = pose
                zombie_since = None
                # Leaving 27 into greeting/walk/prepare while standing is success
                if self._pulse_stand_ok(self.mode, pose):
                    self._log_diag("pulse_ok_stage_b")
                    self._add_log(
                        f"pulse_falltostand: OK StageB standing mode={self.mode} "
                        f"t_b={now - t_b0:.1f}s wall={now - t_wall0:.1f}s "
                        f"Δframes={self.frames - frames0}"
                    )
                    self._add_log(
                        "======== PULSE_FALLTOSTAND END ok=True reason=stage_b_standing ========"
                    )
                    return True

            if self._pulse_stand_ok(self.mode, pose):
                self._log_diag("pulse_ok_stage_b")
                self._add_log(
                    f"======== PULSE_FALLTOSTAND END ok=True reason=stage_b_standing "
                    f"mode={self.mode} t_b={now - t_b0:.1f}s ========"
                )
                return True

            # Zombie Mode 27: shell entered but trajectory never started
            if (
                self.mode == 27
                and pose == "lying"
                and self._gyro_almost_still()
                and zombie_reactivates < max_zombie_reactivates
            ):
                if zombie_since is None:
                    zombie_since = now
                elif now - zombie_since >= zombie_still_s:
                    zombie_reactivates += 1
                    self._add_log(
                        f"pulse_falltostand: zombie27_reactivate "
                        f"n={zombie_reactivates}/{max_zombie_reactivates} "
                        f"still={now - zombie_since:.1f}s — 停止(17)+起身×3"
                    )
                    self.send(17, 0.0, 0.0, log=True)
                    self._pulse_sleep(0.15)
                    self._pulse_send_group(pulses=3, gap_s=0.35)
                    zombie_since = None
                    stall = self._stall_tracker_begin()
            else:
                zombie_since = None

            if now - last_tick >= 2.0:
                last_tick = now
                self._log_diag(f"pulse_stage_b t={now - t_b0:.0f}s")

            self._pulse_sleep(0.25)

        self._snapshot("pulse_fail")
        self._dump_stand_fail(
            f"stage_b_timeout window={stage_b_s}s saw27={saw27} "
            f"mode0={mode0}→{self.mode} pose0={pose0}→{self._pose_name()} "
            f"Δframes={self.frames - frames0} "
            f"t_b={self._pulse_now() - t_b0:.1f}s wall={self._pulse_now() - t_wall0:.1f}s"
        )
        self._add_log("======== PULSE_FALLTOSTAND END ok=False reason=stage_b_timeout ========")
        return self._pulse_stand_ok(self.mode, self._pose_name())

    def mode_op_busy(self) -> bool:
        return self._recover_lock.locked()

    @staticmethod
    def _intent_for_mode_tag(tag: str) -> Intent:
        t = (tag or "").lower()
        if "就绪" in tag or "teach_ready" in t or "teach-ready" in t:
            return Intent.TEACH_READY
        if "recover" in t or "回准备" in tag:
            return Intent.RECOVER
        if "起身" in tag or "falltostand" in t or "stand_op" in t:
            return Intent.FALLTOSTAND
        if "躺下" in tag or "standtofall" in t:
            return Intent.STANDTOFALL
        return Intent.PREPARE

    def try_mode_op(self, tag: str, intent: Intent | None = None) -> bool:
        intent = intent or self._intent_for_mode_tag(tag)
        gate = self.session.check(
            intent, robot_mode=self.mode, pose=self._pose_name()
        )
        if not gate.ok:
            self._add_log(f"{tag}: SESSION 拒绝 [{gate.code}] {gate.msg}")
            return False
        if not self._recover_lock.acquire(blocking=False):
            self._add_log(f"{tag}: 忽略，模式操作忙（recover/就绪/准备/起身进行中）")
            return False
        if getattr(self, "clear_abort", None):
            self.clear_abort()
        begun = self.session.begin_op(intent, tag=tag)
        if not begun.ok:
            self._add_log(f"{tag}: SESSION begin 失败 [{begun.code}] {begun.msg}")
            try:
                self._recover_lock.release()
            except RuntimeError:
                pass
            return False
        return True

    def release_mode_op(self) -> None:
        try:
            self.session.end_op()
        except Exception:
            pass
        # Drop abort so the next op is not killed by a prior stop/default.
        if getattr(self, "clear_abort", None):
            try:
                self.clear_abort()
            except Exception:
                pass
        try:
            self._recover_lock.release()
        except RuntimeError:
            pass

    def exit_walk_toward_enable(self, force_disable: bool = False) -> bool:
        """Leave walk(2) without collapsing a standing robot.

        Soft path (default): up to N DEFAULT/WALK/SetMode/SWITCH passes, then
        refuse so UI can prompt 扶稳强制 — never auto force-disable.
        Hard path (force_disable=True): skip soft entirely; pulsed START → 30 → 0.
        Standing + auto force-disable is forbidden — drops holding torque and falls.
        """
        self._clear_force_failed_if_recovered()
        if force_disable and self._force_failed_blocks():
            self._add_log(
                "exit_walk: sticky force_failed — 拒绝再强制，请断电复位"
            )
            self._add_log("======== EXIT_WALK END mode=2 force_failed_sticky ========")
            return False

        ok_pf, fail = self.preflight_dds(tag="exit_walk")
        if not ok_pf:
            self._add_log(
                f"======== EXIT_WALK END ok=False reason={fail.get('reason')} ========"
            )
            return False
        self._add_log(
            f"======== EXIT_WALK START force_disable={force_disable} ========"
        )
        self._snapshot("exit_walk_before")

        if self.mode != 2:
            self._add_log(f"exit_walk: 已非走路 mode={self.mode}")
            self._clear_force_failed_if_recovered()
            self._add_log("======== EXIT_WALK END ========")
            return self.mode in (0, 1, 30)

        # —— Force path: never run soft (log: 16.5s soft then lost single START) ——
        if force_disable:
            pose = self._pose_name()
            if pose == "standing" or pose == "lying" or pose == "transitional":
                ok_pf2, fail2 = self.preflight_dds(tag="exit_walk_force")
                if not ok_pf2:
                    self._snapshot("exit_walk_after")
                    self._add_log(
                        f"======== EXIT_WALK END mode=2 {fail2.get('reason')} "
                        "(skip force START) ========"
                    )
                    return False
                ok = self._force_exit_walk_pulse()
                self._snapshot("exit_walk_after")
                if ok:
                    self._clear_force_failed_if_recovered()
                self._add_log(
                    f"======== EXIT_WALK END mode={self.mode} "
                    f"{'force_ok' if ok else 'force_failed'} ========"
                )
                return ok and self.mode in (0, 1, 30)
            self._add_log(f"exit_walk: force 拒绝 pose={pose}")
            self._add_log("======== EXIT_WALK END mode=2 refused_force ========")
            return False

        # —— Soft path: skip only when hard leg-fault gate is on ——
        # P0-2: ignore_leg_gate (or 0x01-only after P0-1) must still try soft.
        leg_n = self._leg_error_count()
        if leg_n >= 10 and not ignore_leg_gate():
            self._add_log(
                f"exit_walk: leg_fault={leg_n}/13 跳过 soft，直接 need_force"
            )
            self._snapshot("exit_walk_after")
            self._add_log("======== EXIT_WALK END mode=2 skip_soft_high_leg ========")
            return False
        if leg_n >= 10 and ignore_leg_gate():
            self._add_log(
                f"exit_walk: WARN leg_fault={leg_n}/13 仍尝试 soft"
                "（ignore_leg_gate=on）"
            )

        passes = max(1, int(getattr(self, "SOFT_EXIT_WALK_PASSES", 3)))
        wait_s = float(self.SOFT_EXIT_WALK_WAIT_S)
        soft_ok = False
        for i in range(1, passes + 1):
            soft_ok = self._soft_exit_walk_once(
                pass_label=f"{i}/{passes}", wait_s=wait_s
            )
            link = self.link_fail_payload()
            if link and link.get("reason") in ("dds_stalled", "dds_offline", "aborted"):
                self._add_log(
                    f"exit_walk: soft后链路异常 reason={link.get('reason')} — "
                    "结束（不自动强制）"
                )
                self._snapshot("exit_walk_after")
                self._add_log(
                    f"======== EXIT_WALK END mode={self.mode} {link.get('reason')} ========"
                )
                return False
            if self.mode in (0, 1):
                soft_ok = True
                break
            if self.mode != 2:
                soft_ok = self.mode in (0, 1, 30)
                break
            self._add_log(
                f"exit_walk: soft pass {i}/{passes} 后仍 mode={self.mode} "
                f"pose={self._pose_name()} soft_ok={soft_ok}"
            )

        self._add_log(
            f"exit_walk: soft后 mode={self.mode}({MODE_NAMES.get(self.mode,'?')}) "
            f"pose={self._pose_name()} soft_ok={soft_ok} passes={passes}"
        )
        if self.mode in (0, 1):
            self._clear_force_failed_if_recovered()
            self._snapshot("exit_walk_after")
            self._add_log(f"======== EXIT_WALK END mode={self.mode} soft_ok ========")
            return True

        if self.mode != 2:
            self._clear_force_failed_if_recovered()
            self._snapshot("exit_walk_after")
            self._add_log(f"======== EXIT_WALK END mode={self.mode} ========")
            return self.mode in (0, 1, 30)

        pose = self._pose_name()
        self._add_log(
            f"exit_walk: 站立中拒绝强制失能(START) pose={pose}。"
            "请双手扶稳后点「扶稳强制回准备」，或关机复位后再使能→准备"
        )
        self._snapshot("exit_walk_after")
        self._add_log("======== EXIT_WALK END mode=2 refused_force ========")
        return False

    def recover_after_stand(self, force_disable: bool = False) -> bool:
        """After falltostand: wait leave 27, soft standing, soft-exit walk, prepare.

        Success requires mode==1 AND pose standing. Never auto force-disable while standing.
        Concurrent calls are rejected (recover lock).
        """
        gate = self.session.check(
            Intent.RECOVER, robot_mode=self.mode, pose=self._pose_name()
        )
        if not gate.ok:
            self._add_log(f"recover: SESSION 拒绝 [{gate.code}] {gate.msg}")
            return False
        if not self._recover_lock.acquire(blocking=False):
            self._add_log("recover: 忽略连点，上一轮 recover/teach_ready 还在进行")
            return False
        if getattr(self, "clear_abort", None):
            self.clear_abort()
        self.session.begin_op(Intent.RECOVER, tag="recover")
        try:
            return self._recover_after_stand_locked(force_disable=force_disable)
        finally:
            self.session.end_op(Intent.RECOVER)
            if getattr(self, "clear_abort", None):
                self.clear_abort()
            self._recover_lock.release()

    def _recover_after_stand_locked(self, force_disable: bool = False) -> bool:
        self._add_log(
            f"======== RECOVER_AFTER_STAND START force_disable={force_disable} ========"
        )
        self._clear_force_failed_if_recovered()
        if self._force_failed_blocks():
            self._add_log(
                "======== RECOVER_AFTER_STAND END ok=False force_failed_sticky ========"
            )
            return False
        ok_pf, fail = self.preflight_dds(tag="recover")
        if not ok_pf:
            self._add_log(
                f"======== RECOVER_AFTER_STAND END ok=False reason={fail.get('reason')} ========"
            )
            return False
        if self.mode == 27:
            self._add_log("recover: 等待离开倒地起身(27)…")
            self.wait_mode_left(27, 20.0)
        time.sleep(0.5)
        self._snapshot("recover_after_stand_pose")
        # Let stand settle before any mode toggle
        if self._pose_name() != "standing":
            self._add_log("recover: 等待站稳(standing)…")
            self.wait_pose("standing", 10.0)
        self._snapshot("recover_after_stand_settled")

        if self.mode == 2:
            self.exit_walk_toward_enable(force_disable=force_disable)

        if force_disable and self.mode == 2 and self._last_force_failed:
            self._add_log(
                "recover: force_failed — 固件未离开走路，停止后续 soft/prepare，请关机复位"
            )
            self._add_log(
                f"======== RECOVER_AFTER_STAND END ok=False force_failed "
                f"mode={self.mode} pose={self._pose_name()} "
                f"fault={self._leg_error_count()}/13 "
                f"standby={self._leg_standby_count()}/13 ========"
            )
            return False

        if self.mode == 30:
            self._add_log("recover: 失能→使能")
            self.send(5, 0.0, 0.0, log=True)
            self.wait_mode(0, 3.0)

        ok = False
        if self.mode == 1:
            ok = True
            self._add_log("recover: 已在准备")
        elif self.mode == 2 and self._pose_name() == "standing" and not force_disable:
            self._add_log(
                "recover: 仍走路(2)+站立，跳过 prepare（避免强制失能摔倒）。"
                "请扶稳后 force_disable 或关机复位"
            )
            ok = False
        elif self.mode in (0, 2, 30) or self.mode >= 0:
            ok = self.prepare(force_disable=force_disable, _holding_mode_lock=True)

        pose = self._pose_name()
        if ok and (self.mode != 1 or pose != "standing"):
            self._add_log(
                f"recover: 模式/姿态未达标 mode={self.mode} pose={pose} → ok=False"
            )
            ok = False

        # Hold check: leg faults / force often collapse within seconds after SWITCH
        hold_s = 5.0 if force_disable else 2.0
        if ok:
            time.sleep(hold_s)
            pose2 = self._pose_name()
            leg_n = self._leg_error_count()
            if pose2 != "standing":
                self._add_log(
                    f"recover: 站立保持失败 {hold_s:.0f}s后 pose={pose2} "
                    f"fault={leg_n}/13 → ok=False"
                )
                ok = False
                pose = pose2
                if force_disable:
                    self._mark_stand_cooldown("collapsed_after_force")
            elif leg_n >= 10 and not ignore_leg_gate():
                self._add_log(
                    f"recover: 腿故障过多 fault={leg_n}/13，站姿不可靠 → ok=False "
                    "请关机复位清腿错后再录示教"
                )
                ok = False
            elif leg_n >= 10:
                self._add_log(
                    f"recover: WARN leg_err={leg_n}/13 仍视为可录"
                    f"（BUMI_IGNORE_LEG_GATE=on；{hold_s:.0f}s hold 已过，仍建议尽快复位）"
                )

        self._add_log(
            f"======== RECOVER_AFTER_STAND END ok={ok} mode={self.mode} "
            f"({MODE_NAMES.get(self.mode,'?')}) pose={self._pose_name()} "
            f"fault={self._leg_error_count()}/13 "
            f"standby={self._leg_standby_count()}/13 ========"
        )
        return ok

    def teach_ready(
        self,
        force_disable: bool = False,
        do_stand: bool = False,
        stand_timeout: float = 90.0,
    ) -> dict:
        """Orchestrate to prepare(1)+standing for teaching. Uses recover lock.

        Returns dict keys: ok, need_stand_up, need_force_disable, mode, pose,
        leg_errors, msg, teach_gate_ok (mode1+standing+leg_err<10).
        """
        gate = self.session.check(
            Intent.TEACH_READY, robot_mode=self.mode, pose=self._pose_name()
        )
        if not gate.ok:
            self._add_log(f"teach_ready: SESSION 拒绝 [{gate.code}] {gate.msg}")
            pose = self._pose_name()
            leg_n = self._leg_error_count()
            return {
                "ok": False,
                "need_stand_up": False,
                "need_force_disable": False,
                "force_failed": False,
                "leg_blocked": False,
                "busy": gate.code == "busy",
                "session_blocked": True,
                "session_code": gate.code,
                "mode": self.mode,
                "pose": pose,
                "leg_errors": leg_n,
                "msg": gate.msg,
                "teach_gate_ok": False,
                "ignore_leg_gate": ignore_leg_gate(),
            }
        if not self._recover_lock.acquire(blocking=False):
            self._add_log("teach_ready: 忽略连点，上一轮 recover/teach_ready 还在进行")
            pose = self._pose_name()
            leg_n = self._leg_error_count()
            return {
                "ok": False,
                "need_stand_up": False,
                "need_force_disable": False,
                "force_failed": False,
                "leg_blocked": False,
                "busy": True,
                "mode": self.mode,
                "pose": pose,
                "leg_errors": leg_n,
                "msg": "上一轮就绪/回准备仍在进行，请稍候",
                "teach_gate_ok": False,
            }
        # Clear sticky abort from a prior default/stop so this session can WAIT.
        if getattr(self, "clear_abort", None):
            self.clear_abort()
        self.session.begin_op(Intent.TEACH_READY, tag="teach_ready")
        try:
            return self._teach_ready_locked(
                force_disable=force_disable,
                do_stand=do_stand,
                stand_timeout=stand_timeout,
            )
        finally:
            self.session.end_op(Intent.TEACH_READY)
            if getattr(self, "clear_abort", None):
                self.clear_abort()
            self._recover_lock.release()

    def _teach_ready_locked(
        self,
        force_disable: bool = False,
        do_stand: bool = False,
        stand_timeout: float = 90.0,
    ) -> dict:
        self._add_log(
            f"======== TEACH_READY START force={force_disable} do_stand={do_stand} ========"
        )
        self._log_diag("teach_ready_start")
        self._snapshot("teach_ready_start")

        def _pack(
            ok,
            need_stand_up=False,
            need_force=False,
            msg="",
            force_failed=False,
            leg_blocked=False,
            reason: str | None = None,
        ):
            p = self._pose_name()
            ln = self._leg_error_count()
            ignore_leg = ignore_leg_gate()
            gate = (
                self.mode in (1, 2)
                and p == "standing"
                and (ln < 10 or ignore_leg)
            )
            link = self.link_fail_payload()
            if not reason and link:
                reason = link.get("reason")
            if not msg and link:
                msg = str(link.get("msg") or "")
            sb = self._leg_standby_count()
            cool = self._stand_cooldown_remaining()
            self._add_log(
                f"======== TEACH_READY END ok={ok} mode={self.mode} pose={p} "
                f"need_stand={need_stand_up} need_force={need_force} "
                f"force_failed={force_failed} leg_blocked={leg_blocked} "
                f"fault={ln}/13 standby={sb}/13 gate={gate} ignore_leg={ignore_leg} "
                f"stand_cool={cool:.0f}s reason={reason or '-'} ========"
            )
            out = {
                "ok": ok,
                "need_stand_up": need_stand_up,
                "need_force_disable": need_force,
                "force_failed": force_failed,
                "leg_blocked": leg_blocked,
                "ignore_leg_gate": ignore_leg,
                "busy": False,
                "mode": self.mode,
                "mode_name": MODE_NAMES.get(self.mode, "?"),
                "pose": p,
                "leg_errors": ln,
                "leg_standby": sb,
                "stand_cooldown_s": round(cool, 1),
                "msg": msg,
                "teach_gate_ok": gate,
            }
            if reason:
                out["reason"] = reason
            if link:
                out["link"] = link
            return out

        ok_pf, fail = self.preflight_dds(tag="teach_ready")
        if not ok_pf:
            return _pack(
                False,
                msg=str(fail.get("msg") or "DDS 离线"),
                reason=str(fail.get("reason") or "dds_offline"),
            )
        ok_hw, hw = self._hw_stand_gate(tag="teach_ready")
        if not ok_hw:
            return _pack(
                False,
                msg=str(hw.get("headline") or "硬件危急，已拦截就绪"),
                reason="hw_block",
            )

        self._clear_force_failed_if_recovered()
        if self._force_failed_blocks() and not force_disable:
            return _pack(
                False,
                force_failed=True,
                msg="强制失败粘滞：请关机断电复位清腿错后再就绪（勿连点）",
            )
        if self._force_failed_blocks() and force_disable:
            return _pack(
                False,
                force_failed=True,
                msg="强制已失败且仍卡走路(2)：请关机断电复位，勿再次强制",
            )

        pose = self._pose_name()
        leg_n = self._leg_error_count()
        # Field recording: with ignore_leg_gate, auto stand when lying so one
        # 「示教就绪」can reach prepare+standing without a second confirm click.
        if (
            ignore_leg_gate()
            and not do_stand
            and (pose == "lying" or self.mode == 27)
            and not force_disable
        ):
            self._add_log(
                "teach_ready: ignore_leg_gate → auto do_stand "
                f"(pose={pose} mode={self.mode} leg={leg_n}/13)"
            )
            do_stand = True

        # Hard stop for teach/stand-up loops — but still try to leave walk(2)
        # so the UI is not stuck in 走路 after falltostand + high leg_err.
        if leg_n >= 10 and not ignore_leg_gate():
            left_walk = False
            if self.mode == 2 and pose == "standing":
                self._add_log(
                    f"teach_ready: leg_err={leg_n}/13 禁止示教，仍尝试软退出走路(2)→准备(1)"
                )
                try:
                    left_walk = bool(self._prepare_body(force_disable=False))
                except Exception as e:
                    self._add_log(f"teach_ready: 腿错下软回准备异常 {e}")
            tip = (
                f"腿故障 {leg_n}/13。请先关机断电复位清腿错，"
                "确认腿错<10 后再使能→起身→示教（勿反复点就绪）"
            )
            if left_walk and self.mode == 1:
                tip = (
                    f"已离开走路进入准备(1)，但腿故障仍 {self._leg_error_count()}/13，"
                    "禁止示教：请关机断电复位清腿错后再就绪"
                )
            elif self.mode == 2:
                tip = (
                    f"腿故障 {leg_n}/13 且仍卡在走路(2)。"
                    "请扶稳后点「软回准备/扶稳强制」，或关机断电复位；勿反复点就绪/起身"
                )
            return _pack(False, leg_blocked=True, msg=tip)
        if leg_n >= 10:
            self._add_log(
                f"teach_ready: WARN leg_err={leg_n}/13 仍继续就绪"
                f"（BUMI_IGNORE_LEG_GATE=on）"
            )

        # Already ready
        if self.mode == 1 and pose == "standing":
            return _pack(True, msg="已是准备(1)+站立，可开始示教")

        # Lying: need stand-up (optional auto falltostand)
        if pose == "lying" or self.mode == 27:
            if self.mode == 27 and not do_stand:
                # Already standing up — wait it out then continue
                self._add_log("teach_ready: 已在倒地起身(27)，等待结束…")
                self.wait_mode_left(27, 25.0)
                self.wait_pose("standing", 15.0)
            elif pose == "lying" and not do_stand:
                return _pack(
                    False,
                    need_stand_up=True,
                    msg="当前平躺，请确认后起身，或去主页点起身",
                )
            elif pose == "lying" and do_stand:
                self._add_log("teach_ready: 平躺→pulse falltostand(零速)")
                # No 45s cap: Stage A may need >40s to enter 27; Stage B needs ~30s.
                stood = self.pulse_falltostand(
                    pulses=3,
                    gap_s=0.35,
                    wait_s=max(float(stand_timeout), 60.0),
                    _holding_mode_lock=True,
                )
                if not stood and self._pose_name() != "standing":
                    link = self.link_fail_payload()
                    if link:
                        return _pack(
                            False,
                            need_stand_up=True,
                            msg=str(link.get("msg") or "DDS 链路异常，起身已中止"),
                            reason=str(link.get("reason") or "dds_offline"),
                        )
                    tip = "起身未站稳：固件未进27/站立"
                    if ignore_leg_gate() and self._leg_error_count() >= 10:
                        tip += (
                            f"（leg_err={self._leg_error_count()}/13 已忽略门禁；"
                            "若 APP 能起而此处不能，请关掉 APP 只留 BumiServer 再试，"
                            "或断电复位清粘住腿错）"
                        )
                    else:
                        tip += "，请主页再点起身或检查腿错"
                    self._dump_stand_fail("teach_ready_do_stand_fail")
                    return _pack(False, need_stand_up=True, msg=tip)

        # Soft (or force) recover into prepare+standing
        ok = self._recover_after_stand_locked(force_disable=force_disable)
        pose = self._pose_name()
        leg_n = self._leg_error_count()
        force_failed = bool(force_disable and self._last_force_failed)
        link = self.link_fail_payload()

        if ok:
            return _pack(True, msg="已回准备(1)+站立，可开始示教")

        if link:
            return _pack(
                False,
                msg=str(link.get("msg") or "DDS 链路异常"),
                reason=str(link.get("reason") or "dds_offline"),
                force_failed=force_failed,
            )
        if force_failed:
            return _pack(
                False,
                force_failed=True,
                msg="扶稳强制失败：固件仍卡在走路(2)。请关机断电复位，勿继续连点",
            )
        cool_left = self._stand_cooldown_remaining()
        if cool_left > 0 and pose != "standing":
            _, cool_msg = self._stand_blocked_by_cooldown()
            return _pack(
                False,
                need_stand_up=False,
                msg=cool_msg or f"起身冷却中剩余 {cool_left:.0f}s，勿连打起身",
                reason="stand_cooldown",
            )
        if self.mode == 2 and pose == "standing" and not force_disable:
            return _pack(
                False,
                need_force=True,
                msg="站立但卡在走路(2)。请双手扶稳后确认「扶稳强制」",
            )
        if pose != "standing":
            return _pack(
                False,
                need_stand_up=(pose == "lying"),
                msg=f"姿态={pose}，未能就绪",
            )
        return _pack(False, msg="未能进入准备(1)+站立，请关机复位后再使能→准备")

    def prepare(self, force_disable: bool = False, *, _holding_mode_lock: bool = False) -> bool:
        """SWITCH into prepare(1). Shares mode-op lock with recover/teach_ready."""
        own_lock = False
        if not _holding_mode_lock:
            if not self.try_mode_op("准备"):
                return False
            own_lock = True
        try:
            return self._prepare_body(force_disable=force_disable)
        finally:
            if own_lock:
                self.release_mode_op()

    # Standing action / walk modes that cannot SWITCH 0→1 directly (log: 8→2)
    _PREPARE_EXIT_WALK_MODES = frozenset({2, 5, 8, 9, 10})

    def _prepare_body(self, force_disable: bool = False) -> bool:
        ok_pf, fail = self.preflight_dds(tag="prepare")
        if not ok_pf:
            self._add_log(
                f"准备: PREFLIGHT 拒绝 reason={fail.get('reason')} {fail.get('msg')}"
            )
            return False
        if self.mode == 23:
            self._add_log(
                "准备: 拒绝，当前播放示教(23) — 请先停止/急停/失能退出后再进准备"
            )
            return False
        if self.mode == 27:
            self._add_log("准备: 仍在倒地起身(27)，先等待结束")
            self.wait_mode_left(27, 20.0)
        if self.mode in self._PREPARE_EXIT_WALK_MODES:
            self._add_log(
                f"准备: 当前 mode={self.mode}({MODE_NAMES.get(self.mode, '?')})，"
                "先 exit_walk 再 SWITCH"
            )
            left = self.exit_walk_toward_enable(force_disable=force_disable)
            if self.mode in self._PREPARE_EXIT_WALK_MODES:
                self._add_log(
                    f"准备: 仍在 mode={self.mode} left={left} "
                    f"force_failed={self._last_force_failed}，无法 SWITCH，请扶稳强制或复位"
                )
                return False
        if self.mode == 30:
            self._add_log("准备: 失能→使能")
            self.send(5, 0.0, 0.0, log=True)
            self.wait_mode(0, 3.0)

        if not self._prepare_lock.acquire(blocking=False):
            self._add_log("准备: 忽略连点，上一轮 SWITCH 还在进行")
            return False
        try:
            return self._prepare_switch_once(force_disable=force_disable)
        finally:
            self._prepare_lock.release()

    def _prepare_switch_once(self, force_disable: bool = False) -> bool:
        self._add_log("======== PREPARE (SWITCH 0→1) START ========")
        self._snapshot("prepare_before")
        self._matched("prepare_before")
        self._add_log("准备: DEFAULT 心跳 ×8")
        for i in range(8):
            self.send(17, 0.0, 0.0, log=(i == 0 or i == 7))
            time.sleep(0.05)
        self.send(6, 0.0, 0.0, log=True)
        ok = self.wait_mode(1, 3.0)
        # Log case: started in mode 8, firmware jumped to 2 during wait → retry exit_walk
        if (not ok) and self.mode == 2:
            self._add_log(
                "准备: WAIT 后落入走路(2)，自动 exit_walk 再 SWITCH 一次"
            )
            left = self.exit_walk_toward_enable(force_disable=force_disable)
            if self.mode == 2:
                self._add_log(
                    f"准备: 重试后仍走路(2) left={left} "
                    f"force_failed={self._last_force_failed}"
                )
                self._snapshot("prepare_after")
                self._dump_prepare_fail()
                self._add_log("======== PREPARE END ========")
                return False
            self._add_log("准备: exit_walk 后再次 SWITCH")
            for i in range(8):
                self.send(17, 0.0, 0.0, log=(i == 0 or i == 7))
                time.sleep(0.05)
            self.send(6, 0.0, 0.0, log=True)
            ok = self.wait_mode(1, 3.0)

        self._snapshot("prepare_after")
        self._matched("prepare_after")
        if ok:
            self._add_log("准备: SUCCESS mode=1")
        else:
            self._add_log(
                f"准备: FAIL still mode={self.mode}({MODE_NAMES.get(self.mode, '?')}) "
                "固件未进入准备"
            )
            self._dump_prepare_fail()
        self._add_log("======== PREPARE END ========")
        return ok

    def _dump_prepare_fail(self):
        """One copy-paste block so the next chat can see why mode stayed 0."""
        with self._lock:
            a = list(self.accel)
            mode = self.mode
            batt = self.battery
            frames = self.frames
        self._add_log("======== DIAG_COPY_START (paste this) ========")
        self._add_log(f"goal=mode 0→1 SWITCH  result=FAIL  still={mode}({MODE_NAMES.get(mode,'?')})")
        self._add_log(self._last_match or "DDS_MATCH missing")
        self._add_log(
            f"batt={batt}% frames={frames} accel=[{a[0]:.2f},{a[1]:.2f},{a[2]:.2f}] "
            f"pose={'lying' if abs(a[0])>5 else 'other'}"
        )
        self._add_log(
            f"expect SWITCH wire_action=6 axes={pack_cmd_axes(0.0, 0.0)} "
            f"CmdWriter readers>=1 axes_len={cmd_axes_len()}"
        )
        self._add_log(f"full log: {LOG_FILE}")
        self._add_log("diag url: http://127.0.0.1:9550/api/diag")
        self._add_log("======== DIAG_COPY_END ========")

