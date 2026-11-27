"""DDS High — participant / match / send / read loop (Phase B5)."""
from __future__ import annotations

import os
import socket
import subprocess
import threading
import time
import traceback

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode, cmd_axes_len, pack_cmd_axes
from bumi_control import MODE_NAMES

from bumi_server_high.core.paths import (
    LOCAL_IP,
    DDS_PATH,
    DDS_PEERS,
    SUBNET,
    _RESERVED,
    _nic_ipv4s,
    bind_domain_participant,
)
from bumi_server_high.core.constants import (
    ACTIONS,
    STATUS_TOPIC,
    CMD_TOPIC,
    SETMODE_TOPIC,
    ignore_leg_gate,
)
from bumi_server_high.core.runtime_log import LOG_FILE, _BOOT_TS


class DdsIoMixin:
    def _matched(self, tag=""):
        bits = []
        try:
            if self.cw:
                s = self.cw.get_publication_matched_status()
                bits.append(f"CmdWriter readers={s.current_count} Δ={s.current_count_change}")
        except Exception as e:
            bits.append(f"CmdWriter ERR {e}")
        try:
            if self.mw:
                s = self.mw.get_publication_matched_status()
                bits.append(f"SetModeWriter readers={s.current_count} Δ={s.current_count_change}")
        except Exception as e:
            bits.append(f"SetModeWriter ERR {e}")
        try:
            if self.sr:
                s = self.sr.get_subscription_matched_status()
                bits.append(f"StatusReader writers={s.current_count} Δ={s.current_count_change}")
        except Exception as e:
            bits.append(f"StatusReader ERR {e}")
        msg = "DDS_MATCH" + (f" {tag}" if tag else "") + " | " + " | ".join(bits)
        self._add_log(msg)
        self._last_match = msg
        if "CmdWriter readers=0" in msg:
            self._add_log("HINT: CmdWriter 无订阅者 — 机器人没收到 Control_Cmd_Topic")
        if "SetModeWriter readers=0" in msg:
            self._add_log("HINT: SetModeWriter 无订阅者 — HighController 可能未切到")
        return msg

    def _log_network(self):
        self._add_log(f"CYCLONEDDS_URI={os.environ.get('CYCLONEDDS_URI')}")
        self._add_log(f"DDS_XML_PATH={DDS_PATH}")
        self._add_log(f"DDS bind LOCAL_IP={LOCAL_IP} peers={','.join(DDS_PEERS)}")
        if ignore_leg_gate():
            self._add_log(
                "WARN BUMI_IGNORE_LEG_GATE=on — 腿错≥10 仍允许起身/示教就绪/开录"
            )
        else:
            self._add_log("BUMI_IGNORE_LEG_GATE=off — 腿错≥10 硬拒起身/开录")
        ips = []
        try:
            host = socket.gethostname()
            ips.extend(socket.gethostbyname_ex(host)[2])
            self._add_log(f"hostname={host} ipv4={ips}")
        except Exception as e:
            self._add_log(f"NET hostname lookup FAIL {e}")
        via = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(1.0)
            s.connect(("192.168.55.102", 7410))
            via = s.getsockname()[0]
            s.close()
            self._add_log(f"NET route to 192.168.55.102 via {via}")
        except Exception as e:
            self._add_log(f"NET no UDP route to 192.168.55.102: {e}")
        nic = _nic_ipv4s()
        self._add_log(f"NIC ipv4={nic}")
        if LOCAL_IP and LOCAL_IP not in nic:
            self._add_log(f"WARN: 本机未见 {LOCAL_IP} — dds.xml 网卡绑定可能失败")
        if not any(str(x).startswith(SUBNET) and x not in _RESERVED for x in nic):
            self._add_log("WARN: 本机不在 192.168.55.x — 请连接 VONETS 热点或插入 Bumi 网线")
        try:
            r = subprocess.run(
                ["ping", "-n", "1", "-w", "800", "192.168.55.102"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            ok = r.returncode == 0
            self._add_log(f"PING 192.168.55.102 {'OK' if ok else 'FAIL'} rc={r.returncode}")
            for line in (r.stdout or "").splitlines():
                if line.strip():
                    self._add_log(f"PING {line.strip()}")
                    break
        except Exception as e:
            self._add_log(f"PING skip {e}")

    def _cdr_hex(self, sample, tag):
        try:
            raw = sample.serialize()
            self._add_log(f"CDR {tag} len={len(raw)} hex={raw.hex()}")
        except Exception as e:
            self._add_log(f"CDR {tag} skip {e}")

    def init(self) -> bool:
        if not LOCAL_IP:
            self._add_log(
                "FAIL: 本机没有 192.168.55.x 网卡地址。"
                "请先连接 VONETS_2.4G 热点（或插网线），确认 ipconfig 里是 192.168.55.100 这类地址，"
                "不要用网关 192.168.55.254。"
            )
            return False
        try:
            self._add_log("INIT DDS participant + topics")
            self._add_log(
                f"ControlCmd typename={ControlCmd.__idl_typename__} "
                f"axes_len={len(ControlCmd().axes)} "
                f"profile={'legacy-2axis' if cmd_axes_len()==2 else 'sdk-3.1.0-3axis'} "
                f"BUMI_CMD_AXES={os.environ.get('BUMI_CMD_AXES', '3')} "
                f"BUMI_CMD_PACK={os.environ.get('BUMI_CMD_PACK', 'z0x')}"
            )
            self.dp = DomainParticipant()
            if bind_domain_participant:
                try:
                    bind_domain_participant(self.dp)
                    self._add_log("audio DDS bound to control participant")
                except Exception as e:
                    self._add_log(f"audio DDS bind fail: {e}")
            qos = Qos(Policy.Reliability.Reliable(0))
            mt = Topic(self.dp, SETMODE_TOPIC, SetMode, qos=qos)
            self.mw = DataWriter(self.dp, mt)
            ct = Topic(self.dp, CMD_TOPIC, ControlCmd, qos=qos)
            self.cw = DataWriter(self.dp, ct)
            st = Topic(self.dp, STATUS_TOPIC, StatusData, qos=qos)
            self.sr = DataReader(self.dp, st)
            self._matched("after_create")
            self._add_log("INIT wait 0.5s for DDS discovery")
            time.sleep(0.5)
            self._matched("before_SetMode")
            sm = SetMode(mode=1)
            self._add_log(f"INIT write SetMode(mode={int(sm.mode)}) HighController")
            self._cdr_hex(sm, "SetMode")
            self.mw.write(sm)
            self._add_log("INIT wait 0.5s after SetMode")
            time.sleep(0.5)
            self._matched("after_SetMode")
            self._running = True
            threading.Thread(target=self._read_loop, daemon=True).start()
            for i in range(80):
                if self.mode >= 0:
                    self.connected = True
                    self._add_log(f"INIT status at t={i*0.1:.1f}s")
                    self._snapshot("init_ok")
                    self._matched("init_ok")
                    return True
                time.sleep(0.1)
            self._add_log("FAIL: 8s 未收到 Robot_Status_Topic")
            self._matched("init_timeout")
            return False
        except Exception as e:
            self._add_log(f"FAIL init: {e}")
            self._add_log(traceback.format_exc())
            return False

    def _read_loop(self):
        last_hb = 0
        last_sys = 0
        last_batt = -1
        last_wd = 0.0
        while self._running:
            try:
                samples = self.sr.take(32) if self.sr else []
                for s in samples:
                    if not hasattr(s, "workmode"):
                        continue
                    with self._lock:
                        prev = self.mode; self.mode = int(s.workmode)
                        self.battery = s.bmsdata.battery_soc
                        self.battery_temp = s.bmsdata.battery_temp
                        self.accel = list(s.imudata.linear_acc)
                        self.gyro = list(s.imudata.angular_vel)
                        self.quat = list(s.imudata.ori)
                        self.timestamp = s.motorstatearray.timestamp
                        self._last_status_t = time.time()
                        self.connected = True
                        self.frames += 1
                        for m in s.motorstatearray.motorstates:
                            self.motors[m.motor_id] = {
                                "pos": m.pos, "vel": m.vel, "tau": m.tau,
                                "error": m.error, "temp": m.temperature}
                    if prev < 0:
                        self._add_log(f"STATUS first workmode={self.mode}({MODE_NAMES.get(self.mode,'?')})")
                        self.session.note_robot_mode(self.mode)
                        self.watchdog.note_mode(self.mode)
                    elif self.mode != prev:
                        self._add_log(f"Mode {prev}→{self.mode} ({MODE_NAMES.get(self.mode,'?')})")
                        self.session.note_robot_mode(self.mode)
                        warn = self.watchdog.note_mode(self.mode)
                        if warn:
                            self._add_log(warn)
                    # Battery step changes (≥5%) — useful for classroom dumps
                    if last_batt < 0:
                        last_batt = self.battery
                    elif abs(self.battery - last_batt) >= 5:
                        self._add_log(
                            f"SYS batt {last_batt}%→{self.battery}% temp={self.battery_temp}°C"
                        )
                        last_batt = self.battery
                now = time.time()
                if now - last_hb > 15:
                    self._snapshot("heartbeat")
                    self._matched("heartbeat")
                    last_hb = now
                if now - last_sys > 60:
                    try:
                        readers = -1
                        if self.cw:
                            readers = int(self.cw.get_publication_matched_status().current_count)
                    except Exception:
                        readers = -1
                    pose = self._pose_name() if hasattr(self, "_pose_name") else "?"
                    self._add_log(
                        f"SYS uptime={int(now - _BOOT_TS)}s mode={self.mode} "
                        f"pose={pose} batt={self.battery}% conn={self.connected} "
                        f"frames={self.frames} cmd_readers={readers} "
                        f"log_ring={len(self.log)} file={os.path.basename(LOG_FILE)}"
                    )
                    last_sys = now
                if self._last_status_t and now - self._last_status_t > 5.0:
                    if self.connected:
                        self.connected = False
                        self._add_log("WARN: 状态超时>5s，标记离线")
                # B2: health poll ~1Hz (avoid DDS match query every 2ms)
                if now - last_wd >= 1.0:
                    last_wd = now
                    try:
                        readers = -1
                        if self.cw:
                            readers = int(
                                self.cw.get_publication_matched_status().current_count
                            )
                    except Exception:
                        readers = -1
                    play_warn = self.watchdog.note_mode(self.mode, now=now)
                    if play_warn:
                        self._add_log(play_warn)
                    health = self.watchdog.evaluate(
                        last_status_t=self._last_status_t,
                        cmd_readers=readers,
                        mode=self.mode,
                        connected=self.connected,
                        now=now,
                    )
                    self._last_health = health
                    if self.watchdog.should_log_unhealthy(health, now=now):
                        self._add_log(f"WATCHDOG unhealthy: {health.hint}")
            except Exception as e:
                self._add_log(f"READ_ERR {e}")
                time.sleep(0.05)
            time.sleep(0.002)

    def stream_action(
        self,
        action: int,
        duration_s: float = 0.8,
        hz: float = 40.0,
        ver: float = 0.0,
        hor: float = 0.0,
        data_idx: int = 0,
        *,
        stop_mode: int | None = None,
        tag: str = "",
    ) -> bool:
        """Stream ControlCmd at ``hz`` for ``duration_s`` (gamepad-like).

        Official remote loops every frame; a single write is easy for firmware to miss.
        Stops early if ``stop_mode`` is reached or abort is set.
        """
        if not self.cw:
            self._add_log(f"STREAM abort: no writer tag={tag or action}")
            return False
        period = 1.0 / max(5.0, float(hz))
        t0 = time.time()
        n = 0
        label = tag or str(ACTIONS.get(int(action), {}).get("name") or action)
        self._add_log(
            f"STREAM {label} action={int(action)} dur={duration_s:.2f}s hz={hz:.0f} "
            f"data={int(data_idx)} mode_now={self.mode}"
        )
        while time.time() - t0 < float(duration_s):
            if getattr(self, "aborted", None) and self.aborted():
                self._add_log(f"STREAM {label} aborted n={n}")
                return False
            if stop_mode is not None and int(self.mode) == int(stop_mode):
                self._add_log(
                    f"STREAM {label} hit stop_mode={stop_mode} n={n} "
                    f"t={time.time()-t0:.2f}s"
                )
                return True
            ok = self.send(
                int(action),
                float(ver),
                float(hor),
                data_idx=int(data_idx),
                log=(n == 0),
            )
            if not ok:
                return False
            n += 1
            time.sleep(period)
        self._add_log(f"STREAM {label} done n={n} mode={self.mode}")
        return True

    def send(self, action: int, ver: float = 0.0, hor: float = 0.0, data_idx: int = 0,
             log: bool = True) -> bool:
        if not self.cw:
            self._add_log("SEND abort: no ControlCmd writer")
            return False
        cmd = ControlCmd(
            axes=pack_cmd_axes(ver, hor),
            action=int(action),
            data=uint16(data_idx),
        )
        # Read back IDL fields to prove what will go on the wire
        wire_action = int(cmd.action)
        wire_axes = list(cmd.axes)
        wire_data = int(cmd.data)
        info = ACTIONS.get(action, {"id": f"act={action}", "name": "?"})
        if log:
            # No per-send DDS_MATCH — matched-status queries contend with Cyclone
            # under pulse bursts (log: frames 315Hz → ~5Hz). Keep MATCH on
            # heartbeat / op before-after / fail dumps only.
            self._add_log(
                f"SEND {info['name']} want_action={action} "
                f"wire_action={wire_action} wire_axes={wire_axes} wire_data={wire_data} "
                f"mode_now={self.mode}"
            )
            self._cdr_hex(cmd, f"ControlCmd action={action}")
            if wire_action != action:
                self._add_log(f"BUG: IDL action mismatch want={action} wire={wire_action}")
        try:
            self.cw.write(cmd)
        except Exception as e:
            self._add_log(f"SEND write FAIL {e}")
            return False
        if log:
            info = ACTIONS.get(action, {"id": f"act={action}"})
            self._add_log(f">>> {info['name']}({action}) v={ver:.1f} h={hor:.1f} written")
        if action == 1: self._swing_sent = True
        return True

    def wait_mode(self, target: int, timeout: float = 3.0) -> bool:
        t0 = time.time()
        last = None
        stall = self._stall_tracker_begin()
        while time.time() - t0 < timeout:
            reason = self._stall_tracker_check(stall, tag=f"wait_mode:{target}")
            if reason:
                self._add_log(
                    f"WAIT {reason} target={target} still={self.mode} "
                    f"t={time.time() - t0:.2f}s"
                )
                return False
            m = self.mode
            if m != last:
                self._add_log(f"WAIT target={target} now={m} t={time.time()-t0:.2f}s")
                last = m
            if m == target:
                return True
            time.sleep(0.05)
        self._add_log(f"WAIT timeout {timeout}s target={target} still={self.mode}")
        return False

    def wait_mode_left(self, leave: int, timeout: float = 15.0) -> bool:
        """Wait until mode is no longer `leave` (e.g. leave falltostand 27)."""
        t0 = time.time()
        last = None
        stall = self._stall_tracker_begin()
        while time.time() - t0 < timeout:
            reason = self._stall_tracker_check(stall, tag=f"wait_leave:{leave}")
            if reason:
                self._add_log(
                    f"WAIT leave {reason} leave={leave} still={self.mode} "
                    f"t={time.time() - t0:.2f}s"
                )
                return False
            m = self.mode
            if m != last:
                self._add_log(f"WAIT leave={leave} now={m} t={time.time()-t0:.2f}s")
                last = m
            if m != leave:
                return True
            time.sleep(0.1)
        self._add_log(f"WAIT leave timeout {timeout}s leave={leave} still={self.mode}")
        return False

    def shutdown(self):
        if self.cw:
            try:
                c = ControlCmd(axes=pack_cmd_axes(0.0, 0.0), action=17, data=uint16(0))
                self.cw.write(c)
            except Exception:
                pass
        self._running = False
        time.sleep(0.2)
        self.dp = None
        try:
            self._add_log("shutdown")
            self._fp.close()
        except Exception:
            pass

