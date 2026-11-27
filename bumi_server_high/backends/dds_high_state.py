"""DDS High — logging / pose / get_state (Phase B5)."""
from __future__ import annotations

from datetime import datetime
import sys
import time

from bumi_control import MODE_NAMES, MOTOR_IDS
from bumi_control.types import cmd_axes_len
from bumi_server_high.core.constants import ignore_leg_gate
from bumi_server_high.core.hw_guard import evaluate_hw_warn, hw_thresholds
from bumi_server_high.core.leg_faults import classify_leg_motor_map
from bumi_server_high.core.link_guard import (
    PREFLIGHT_STATUS_AGE_MAX,
    STALL_FLAT_FRAMES_S,
    STALL_STATUS_AGE_MAX,
    evaluate_preflight,
    evaluate_stall,
)
from bumi_server_high.core.runtime_log import (
    LOG_FILE,
    LOG_RING_MAX,
)


class DdsStateMixin:
    def _add_log(self, msg):
        t = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"[{t}] {msg}"
        with self._lock:
            self.log.append((t, msg))
            if len(self.log) > LOG_RING_MAX:
                self.log = self.log[-LOG_RING_MAX:]
            try:
                self._fp.write(line + "\n"); self._fp.flush()
            except Exception:
                pass
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            enc = getattr(sys.stdout, "encoding", None) or "utf-8"
            safe = line.encode(enc, errors="replace").decode(enc, errors="replace")
            try:
                print(safe, flush=True)
            except Exception:
                pass
        except Exception:
            pass

    def _cmd_readers_safe(self) -> int:
        if not self.cw:
            return -1
        try:
            return int(self.cw.get_publication_matched_status().current_count)
        except Exception:
            return -1

    def _status_age_sec(self) -> float:
        t = getattr(self, "_last_status_t", 0.0) or 0.0
        if t <= 0:
            return -1.0
        return time.time() - t

    # P2: offline preflight + WAIT stalled early-abort
    PREFLIGHT_STATUS_AGE_MAX = PREFLIGHT_STATUS_AGE_MAX
    STALL_STATUS_AGE_MAX = STALL_STATUS_AGE_MAX
    STALL_FLAT_FRAMES_S = STALL_FLAT_FRAMES_S

    def clear_link_fail(self) -> None:
        self._last_link_fail = None

    def link_fail_payload(self) -> dict | None:
        fail = getattr(self, "_last_link_fail", None)
        return dict(fail) if isinstance(fail, dict) else None

    def _set_link_fail(
        self,
        reason: str,
        *,
        tag: str = "",
        status_age: float | None = None,
        cmd_readers: int | None = None,
        extra_msg: str = "",
    ) -> dict:
        age = self._status_age_sec() if status_age is None else float(status_age)
        readers = self._cmd_readers_safe() if cmd_readers is None else int(cmd_readers)
        msg = (
            extra_msg
            or (
                f"DDS通信离线(status_age={age:.1f}s, readers={readers})，已拦截盲发指令"
                if reason == "dds_offline"
                else (
                    "操作被急停中断"
                    if reason == "aborted"
                    else f"DDS状态流停滞(status_age={age:.1f}s, frames={self.frames})，已中止等待"
                )
            )
        )
        payload = {
            "reason": reason,
            "ok": False,
            "connected": bool(self.connected),
            "status_age": round(age, 2) if age >= 0 else -1.0,
            "cmd_readers": readers,
            "frames": int(self.frames),
            "msg": msg,
            "tag": tag or "",
        }
        self._last_link_fail = payload
        self._add_log(
            f"LINK_FAIL [{reason}] tag={tag or '-'} age={payload['status_age']}s "
            f"readers={readers} frames={payload['frames']} conn={payload['connected']}"
        )
        return payload

    def preflight_dds(
        self,
        *,
        tag: str = "",
        max_age: float | None = None,
    ) -> tuple[bool, dict]:
        """Refuse long mode ops when status is already stale / unmatched.

        Fails when: not connected, status_age > max_age, or cmd_readers == 0.
        """
        max_age = (
            self.PREFLIGHT_STATUS_AGE_MAX if max_age is None else float(max_age)
        )
        age = self._status_age_sec()
        readers = self._cmd_readers_safe()
        connected = bool(self.connected)
        info = {
            "connected": connected,
            "status_age": round(age, 2) if age >= 0 else -1.0,
            "cmd_readers": readers,
            "frames": int(self.frames),
        }
        ok, reason = evaluate_preflight(
            connected=connected,
            status_age=age,
            cmd_readers=readers,
            max_age=max_age,
        )
        if not ok:
            fail = self._set_link_fail(
                reason,
                tag=tag,
                status_age=age,
                cmd_readers=readers,
            )
            return False, fail
        self.clear_link_fail()
        return True, info

    def _stall_tracker_begin(self) -> dict:
        """Start a frames/age stall tracker for one WAIT loop."""
        return {
            "frames0": int(self.frames),
            "flat_since": None,
        }

    def _stall_tracker_check(
        self,
        tracker: dict,
        *,
        tag: str = "",
        age_limit: float | None = None,
        flat_s: float | None = None,
        now: float | None = None,
    ) -> str | None:
        """Return ``dds_stalled`` / ``aborted`` reason, or None if still healthy."""
        age_limit = (
            self.STALL_STATUS_AGE_MAX if age_limit is None else float(age_limit)
        )
        flat_s = self.STALL_FLAT_FRAMES_S if flat_s is None else float(flat_s)
        now = time.time() if now is None else float(now)
        age = self._status_age_sec()
        aborted = bool(getattr(self, "aborted", None) and self.aborted())
        reason, frames0, flat_since = evaluate_stall(
            status_age=age,
            frames=int(self.frames),
            frames0=int(tracker.get("frames0", self.frames)),
            flat_since=tracker.get("flat_since"),
            now=now,
            age_limit=age_limit,
            flat_s=flat_s,
            aborted=aborted,
        )
        tracker["frames0"] = frames0
        tracker["flat_since"] = flat_since
        if reason == "aborted":
            self._set_link_fail("aborted", tag=tag, extra_msg="操作被急停中断")
            return "aborted"
        if reason == "dds_stalled":
            self._set_link_fail("dds_stalled", tag=tag, status_age=age)
            return "dds_stalled"
        return None

    def _leg_error_detail(self) -> list:
        """[(motor_id, error_code), ...] for any nonzero leg error (incl. 0x01)."""
        with self._lock:
            return list(classify_leg_motor_map(self.motors).get("details") or [])

    def _leg_classify(self) -> dict:
        with self._lock:
            return classify_leg_motor_map(self.motors)

    def _diag_line(self, tag: str = "") -> str:
        """One-line rich context for stand/teach debugging."""
        with self._lock:
            a = list(self.accel)
            g = list(self.gyro)
            mode = self.mode
            batt = self.battery
            frames = self.frames
            connected = self.connected
            force_failed = bool(getattr(self, "_last_force_failed", False))
        pose = "lying" if abs(a[0]) > 5 else ("standing" if abs(a[2]) > 5 else "transitional")
        legs = self._leg_error_detail()
        fault_n = self._leg_error_count()
        standby_n = self._leg_standby_count()
        cool_left = 0.0
        try:
            cool_left = float(self._stand_cooldown_remaining())
        except Exception:
            cool_left = 0.0
        readers = self._cmd_readers_safe()
        age = self._status_age_sec()
        sess = "?"
        try:
            sess = self.session.snapshot(robot_mode=mode, pose=pose).get("session", "?")
        except Exception:
            pass
        busy = False
        try:
            busy = self._recover_lock.locked()
        except Exception:
            pass
        return (
            f"DIAG {tag} mode={mode}({MODE_NAMES.get(mode, '?')}) pose={pose} "
            f"batt={batt}% frames={frames} conn={connected} "
            f"status_age={age:.2f}s cmd_readers={readers} "
            f"session={sess} mode_op_busy={busy} force_failed={force_failed} "
            f"ignore_leg={ignore_leg_gate()} "
            f"fault={fault_n}/13 standby={standby_n}/13 nonzero={len(legs)}/13 "
            f"leg_ids={[x[0] for x in legs[:8]]}{'…' if len(legs) > 8 else ''} "
            f"stand_cool={cool_left:.0f}s "
            f"accel=[{a[0]:.2f},{a[1]:.2f},{a[2]:.2f}] "
            f"gyro=[{g[0]:.2f},{g[1]:.2f},{g[2]:.2f}] "
            f"axes_len={cmd_axes_len()}"
        )

    def _log_diag(self, tag: str = "") -> str:
        line = self._diag_line(tag)
        self._add_log(line)
        return line

    def _dump_stand_fail(self, reason: str = "") -> None:
        """Paste-friendly block after failed falltostand / teach stand."""
        self._add_log("======== STAND_DIAG_COPY_START ========")
        self._add_log(f"reason={reason or 'stand_fail'}")
        self._log_diag("stand_fail")
        try:
            self._matched("stand_fail")
        except Exception as e:
            self._add_log(f"DDS_MATCH stand_fail skip {e}")
        legs = self._leg_error_detail()
        self._add_log(f"leg_detail={legs}")
        self._add_log(
            "hints: 1) 只开一个 BumiServer，关掉官方 APP  "
            "2) 断电30s清粘住腿错  3) 对比 APP 起身前后 Mode 是否进27"
        )
        self._add_log(f"full log: {LOG_FILE}")
        self._add_log("======== STAND_DIAG_COPY_END ========")

    def _snapshot(self, tag=""):
        with self._lock:
            a = list(self.accel)
            g = list(self.gyro)
            arm_ids = [0,1,2,3,10,11,12,13]
            leg_ids = list(range(4,10)) + list(range(14,21))
            arm_err = [i for i in arm_ids if self.motors.get(i, {}).get("error", 0) != 0]
            leg_err = [(i, self.motors.get(i, {}).get("error", 0))
                       for i in leg_ids if self.motors.get(i, {}).get("error", 0) != 0]
            hot = [(i, self.motors.get(i, {}).get("temp", 0))
                   for i in range(21) if self.motors.get(i, {}).get("temp", 0) >= 70]
            pose = "lying" if abs(a[0]) > 5 else ("standing" if abs(a[2]) > 5 else "transitional")
            frames = self.frames
            connected = self.connected
            mode = self.mode
            batt = self.battery
        fault_n = self._leg_error_count()
        standby_n = self._leg_standby_count()
        cool_left = 0.0
        try:
            cool_left = float(self._stand_cooldown_remaining())
        except Exception:
            cool_left = 0.0
        age = self._status_age_sec()
        readers = self._cmd_readers_safe()
        msg = (
            f"SNAP {tag} mode={mode}({MODE_NAMES.get(mode,'?')}) "
            f"batt={batt}% pose={pose} "
            f"accel=[{a[0]:.2f},{a[1]:.2f},{a[2]:.2f}] "
            f"gyro=[{g[0]:.2f},{g[1]:.2f},{g[2]:.2f}] "
            f"frames={frames} connected={connected} status_age={age:.2f}s "
            f"cmd_readers={readers} "
            f"arm_err={arm_err or 0} "
            f"fault={fault_n}/13 standby={standby_n}/13 nonzero={len(leg_err)}/13 "
            f"leg_codes={leg_err[:6]}{'...' if len(leg_err)>6 else ''} "
            f"stand_cool={cool_left:.0f}s "
            f"hot={hot} ignore_leg={ignore_leg_gate()}"
        )
        self._add_log(msg)
        return msg

    def _pose_name(self) -> str:
        with self._lock:
            a = list(self.accel)
        if abs(a[0]) > 5:
            return "lying"
        if abs(a[2]) > 5:
            return "standing"
        return "transitional"

    def wait_pose(self, target: str, timeout: float = 8.0) -> bool:
        """Wait until IMU pose label matches (standing/lying/transitional)."""
        t0 = time.time()
        last = ""
        stall = self._stall_tracker_begin()
        while time.time() - t0 < timeout:
            reason = self._stall_tracker_check(stall, tag=f"wait_pose:{target}")
            if reason:
                self._add_log(
                    f"WAIT_POSE {reason} target={target} last={last or self._pose_name()}"
                )
                return False
            last = self._pose_name()
            if last == target:
                self._add_log(f"WAIT_POSE target={target} ok t={time.time()-t0:.2f}s")
                return True
            time.sleep(0.1)
        self._add_log(f"WAIT_POSE target={target} timeout last={last}")
        return False

    def _leg_error_count(self) -> int:
        """Gate-facing fault count (0x01 excluded unless treat_0x01_as_fault)."""
        return int(self._leg_classify().get("fault_count") or 0)

    def _leg_standby_count(self) -> int:
        return int(self._leg_classify().get("standby_count") or 0)

    def get_state(self) -> dict:
        with self._lock:
            arm_ids = [0,1,2,3,10,11,12,13]
            arm_errs = sum(1 for i in arm_ids if self.motors.get(i, {}).get("error", 0) != 0)
            leg_cls = classify_leg_motor_map(self.motors)
            leg_errs = int(leg_cls.get("fault_count") or 0)
            leg_standby = int(leg_cls.get("standby_count") or 0)
            leg_nonzero = int(leg_cls.get("nonzero_count") or 0)
            joint_states = [{
                "id": i, "name": MOTOR_IDS.get(i, f"j{i}"),
                "pos": round(self.motors.get(i, {}).get("pos", 0), 4),
                "vel": round(self.motors.get(i, {}).get("vel", 0), 4),
                "tau": round(self.motors.get(i, {}).get("tau", 0), 4),
                "error": self.motors.get(i, {}).get("error", 0),
                "temp": self.motors.get(i, {}).get("temp", 0),
            } for i in range(21)]
            a = list(self.accel)
            pose = "lying" if abs(a[0]) > 5 else ("standing" if abs(a[2]) > 5 else "transitional")
            ignore_leg = ignore_leg_gate()
            status_fresh = True
            try:
                status_fresh = float(self._status_age_sec()) < 2.0
            except Exception:
                status_fresh = bool(self.connected)
            teach_gate_ok = (
                bool(self.connected)
                and status_fresh
                and self.mode in (1, 2)
                and pose == "standing"
                and (leg_errs < 10 or ignore_leg)
            )
            hot_pairs = [
                (i, float(self.motors.get(i, {}).get("temp", 0) or 0))
                for i in range(21)
                if float(self.motors.get(i, {}).get("temp", 0) or 0) >= 70
            ]
            tw, bw, bh = hw_thresholds()
            hw_warn = evaluate_hw_warn(
                hot=hot_pairs,
                battery=int(self.battery),
                leg_errors=leg_errs,
                temp_warn=tw,
                batt_warn=bw,
                batt_hard=bh,
            )
            reset_hint = ""
            if hw_warn.get("active"):
                reset_hint = str(hw_warn.get("headline") or "")
            if leg_errs >= 10 and ignore_leg:
                tip = (
                    f"腿真故障 {leg_errs}/13：门禁已忽略(BUMI_IGNORE_LEG_GATE)，"
                    "可录课但仍建议尽快断电复位"
                )
                reset_hint = f"{reset_hint}；{tip}" if reset_hint else tip
            elif leg_errs >= 10:
                tip = "腿真故障过多：请关机断电复位清腿错后再录/起身"
                reset_hint = f"{reset_hint}；{tip}" if reset_hint else tip
            elif leg_standby >= 10 and leg_errs < 10:
                tip = (
                    f"腿待命 0x01×{leg_standby}/13（默认不计故障门禁；"
                    "若固件仍拒切换可开旁路或断电复位）"
                )
                reset_hint = f"{reset_hint}；{tip}" if reset_hint else tip
            elif self._last_force_failed:
                tip = "强制退出走路失败：请关机断电复位"
                reset_hint = f"{reset_hint}；{tip}" if reset_hint else tip
            cmd_readers = 0
            if self.cw:
                try:
                    cmd_readers = int(
                        self.cw.get_publication_matched_status().current_count
                    )
                except Exception:
                    cmd_readers = -1
            health = self.watchdog.evaluate(
                last_status_t=self._last_status_t,
                cmd_readers=cmd_readers,
                mode=self.mode,
                connected=self.connected,
            )
            self._last_health = health
            return {
                "mode": self.mode, "mode_name": MODE_NAMES.get(self.mode, "?"),
                "battery": self.battery, "battery_temp": self.battery_temp,
                "accel": self.accel, "gyro": self.gyro, "quat": self.quat,
                "pose": pose,
                "arm_errors": arm_errs,
                "leg_errors": leg_errs,
                "leg_standby": leg_standby,
                "leg_nonzero": leg_nonzero,
                "treat_0x01_as_fault": bool(leg_cls.get("treat_0x01_as_fault")),
                "connected": self.connected, "timestamp": self.timestamp,
                "frames": self.frames, "log_file": LOG_FILE,
                "cmd_axes": cmd_axes_len(),
                "cmd_profile": "legacy-2axis" if cmd_axes_len() == 2 else "sdk-3.1.0-3axis",
                "mode_op_busy": self._recover_lock.locked(),
                "force_failed": self._last_force_failed,
                "stand_cooldown_s": round(self._stand_cooldown_remaining(), 1),
                "stand_cooldown_reason": (
                    str(getattr(self, "_stand_cooldown_reason", "") or "")
                    if self._stand_cooldown_remaining() > 0
                    else ""
                ),
                "leg_blocked": leg_errs >= 10 and not ignore_leg,
                "ignore_leg_gate": ignore_leg,
                "teach_gate_ok": teach_gate_ok,
                "reset_hint": reset_hint,
                "hw_warn": hw_warn,
                "cmd_readers": cmd_readers,
                "health": health.as_dict(),
                "session": self.session.snapshot(
                    robot_mode=self.mode, pose=pose
                ),
                "joints": joint_states,
            }

    def hw_warn_snapshot(self) -> dict:
        """Current hardware warn payload (for cmd gates / DIAG)."""
        with self._lock:
            hot_pairs = [
                (i, float(self.motors.get(i, {}).get("temp", 0) or 0))
                for i in range(21)
                if float(self.motors.get(i, {}).get("temp", 0) or 0) >= 70
            ]
            batt = int(self.battery)
            leg_n = sum(
                1
                for i in (list(range(4, 10)) + list(range(14, 21)))
                if self.motors.get(i, {}).get("error", 0) != 0
            )
        tw, bw, bh = hw_thresholds()
        return evaluate_hw_warn(
            hot=hot_pairs,
            battery=batt,
            leg_errors=leg_n,
            temp_warn=tw,
            batt_warn=bw,
            batt_hard=bh,
        )


