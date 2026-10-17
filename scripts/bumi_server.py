#!/usr/bin/env python3
"""
Bumi Control Server — DDS 桥接 + 完整 Web UI + LLM 意图端点

PC 运行:  python scripts/bumi_server.py
手机打开: http://<PC_WiFi_IP>:9550

包含全部 ControlCmd (0-17):
  WALK(0)  SWING(1)  SHAKE(2)  CHEER(3)  START(5)  SWITCH(6)
  STARTTEACH(7)  SAVETEACH(8)  PLAYTEACH(10)  DANCE(11)
  FALLTOSTAND(12)  STANDTOFALL(13)  DANCE1(14)  DANCE2(15)
  TEAR(16)  DEFAULT(17)
"""

import sys, os, json, time, logging, threading, re, traceback, socket, subprocess
from datetime import datetime

# Chinese Windows consoles default to GBK; emoji in logs must not crash HTTP.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ── Project setup (source tree or PyInstaller exe) ─────────────────────────
def _is_frozen():
    return bool(getattr(sys, "frozen", False))

if _is_frozen():
    BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    PROJECT_DIR = BUNDLE_DIR
    DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.dirname(sys.executable)), "BumiServer")
    os.makedirs(DATA_DIR, exist_ok=True)
    SCRIPTS_DIR = BUNDLE_DIR
else:
    PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    DATA_DIR = PROJECT_DIR
    SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))

DDS_PATH = os.path.join(DATA_DIR, "dds.xml")
ROBOT_IP = os.environ.get("BUMI_ROBOT_IP", "192.168.55.102").strip()
SUBNET = "192.168.55."
# VONETS gateway / Bumi / net / broadcast — never a PC NIC
_RESERVED = {ROBOT_IP, "192.168.55.254", "192.168.55.0", "192.168.55.255"}

# File logger: prefer C:\course\logs on Pad
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
try:
    from tq_logger import init_logger, tq_log, log_path as tq_log_path, log_dir as tq_log_dir
except Exception:
    def init_logger(*_a, **_k):
        return None

    def tq_log(msg, level="INFO"):
        print(f"[{level}] {msg}", flush=True)

    def tq_log_path():
        return None

    def tq_log_dir():
        return None

try:
    from bumi_media import bind_domain_participant, get_player as get_robot_media_player
except Exception as _media_import_err:
    get_robot_media_player = None  # type: ignore
    bind_domain_participant = None  # type: ignore
    _MEDIA_IMPORT_ERR = _media_import_err
else:
    _MEDIA_IMPORT_ERR = None


def _nic_ipv4s():
    """IPv4 addresses assigned to this machine (not gateway lines from ipconfig)."""
    ips = []
    try:
        ips.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except Exception:
        pass
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["ipconfig"], capture_output=True, text=True, encoding="utf-8", errors="replace"
            ).stdout or ""
            for line in out.splitlines():
                if re.search(r"IPv4|IPv4 地址", line, re.I) and "网关" not in line and "gateway" not in line.lower():
                    m = re.search(r"(\d+\.\d+\.\d+\.\d+)", line)
                    if m:
                        ips.append(m.group(1))
        except Exception:
            pass
    seen = []
    for ip in ips:
        if ip not in seen:
            seen.append(ip)
    return seen


def _usable_local_ip(ip: str, nic_ips) -> bool:
    if not ip or not ip.startswith(SUBNET):
        return False
    if ip in _RESERVED or ip.endswith(".0") or ip.endswith(".255") or ip.endswith(".254"):
        return False
    if ip.startswith("169.254.") or ip.startswith("127."):
        return False
    return ip in nic_ips


def _detect_local_ip():
    """Bind DDS only to a real 192.168.55.x address on this PC."""
    nic_ips = _nic_ipv4s()
    forced = os.environ.get("BUMI_LOCAL_IP", "").strip()
    if forced and _usable_local_ip(forced, nic_ips):
        return forced
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(1.0)
        s.connect((ROBOT_IP, 7410))
        ip = s.getsockname()[0]
        s.close()
        if _usable_local_ip(ip, nic_ips):
            return ip
    except Exception:
        pass
    for ip in nic_ips:
        if _usable_local_ip(ip, nic_ips):
            return ip
    return None


LOCAL_IP = _detect_local_ip()
if LOCAL_IP:
    iface = f"<NetworkInterfaceAddress>{LOCAL_IP}</NetworkInterfaceAddress>"
else:
    iface = ""
# Motion board is 102. This classroom PC is often 192.168.55.101, so do not peer it.
# An extra peer is only added when BUMI_MEDIA_PEER is some other host.
MEDIA_PEER = os.environ.get("BUMI_MEDIA_PEER", "192.168.55.101").strip()
DDS_PEERS = [ROBOT_IP]
if MEDIA_PEER and MEDIA_PEER not in DDS_PEERS and MEDIA_PEER != (LOCAL_IP or ""):
    DDS_PEERS.append(MEDIA_PEER)
os.environ["BUMI_DDS_PEERS"] = ",".join(DDS_PEERS)
_peer_xml = "".join(f'<Peer address="{p}"/>' for p in DDS_PEERS)
# Leave participant index 0 (UDP 7400) for WSL MediaController under mirrored networking.
# Windows motion BumiServer uses index 1 by default; override with BUMI_DDS_PARTICIPANT_INDEX.
_part_idx = os.environ.get("BUMI_DDS_PARTICIPANT_INDEX", "1").strip() or "1"
XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<CycloneDDS><Domain id="any">'
    f"<General>{iface}<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>"
    f"<Discovery><ParticipantIndex>{_part_idx}</ParticipantIndex>"
    f"<Peers>{_peer_xml}</Peers></Discovery>"
    "<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>"
    "</Domain></CycloneDDS>"
)

with open(DDS_PATH, "w") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from flask import Flask, request, jsonify, render_template_string, send_from_directory, Response
from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode, cmd_axes_len, pack_cmd_axes
from bumi_control import MODE_NAMES, MOTOR_IDS

STATUS_TOPIC  = "Robot_Status_Topic"
CMD_TOPIC     = "Control_Cmd_Topic"
SETMODE_TOPIC = "Control_Mode_Topic"

# ── All Actions ─────────────────────────────────────────────────────────────
ACTIONS = {
    0:  {"id": "walk",        "name": "走路",     "icon": "🚶", "cat": "motion", "danger": True,
         "ver": True, "hor": True,  "desc": "机器人走路, 用速度/转向控制"},
    1:  {"id": "swing",       "name": "挥手",     "icon": "👋", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "出厂预设挥手动作"},
    2:  {"id": "shake",       "name": "握手",     "icon": "🤝", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "出厂预设握手动作"},
    3:  {"id": "cheer",       "name": "欢呼",     "icon": "🎉", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "出厂预设欢呼动作"},
    4:  {"id": "run",         "name": "跑步",     "icon": "🏃", "cat": "motion", "danger": True,
         "ver": True, "hor": True,  "desc": "预留模式 (可能不可用)"},
    5:  {"id": "start",       "name": "使能",     "icon": "🔌", "cat": "system", "danger": False,
         "ver": False, "hor": False, "desc": "toggle 使能/失能 (30↔0)"},
    6:  {"id": "switch",      "name": "准备",     "icon": "🔧", "cat": "system", "danger": False,
         "ver": False, "hor": False, "desc": "进入准备模式 (0→1)"},
    7:  {"id": "startteach",  "name": "开始示教", "icon": "🎬", "cat": "teach",  "danger": True,
         "ver": True, "hor": True,  "desc": "开始录制示教动作"},
    8:  {"id": "saveteach",   "name": "保存示教", "icon": "💾", "cat": "teach",  "danger": False,
         "ver": False, "hor": False, "desc": "保存示教, 需指定文件索引"},
    10: {"id": "playteach",   "name": "播放示教",  "icon": "▶️", "cat": "teach",  "danger": True,
         "ver": True, "hor": True,  "desc": "播放已保存的示教动作"},
    11: {"id": "dance",       "name": "舞蹈1",    "icon": "💃", "cat": "preset", "danger": True,
         "ver": True, "hor": False, "desc": "舞蹈模式 1"},
    12: {"id": "falltostand", "name": "起身",     "icon": "🦵", "cat": "motion", "danger": True,
         "ver": False, "hor": False, "desc": "从躺姿站起来 ⚠️需平坦地面"},
    13: {"id": "standtofall", "name": "躺下",     "icon": "🛌", "cat": "motion", "danger": True,
         "ver": False, "hor": False, "desc": "从站姿躺下"},
    14: {"id": "dance1",      "name": "舞蹈2",    "icon": "🕺", "cat": "preset", "danger": True,
         "ver": True, "hor": False, "desc": "舞蹈模式 2"},
    15: {"id": "dance2",      "name": "舞蹈3",    "icon": "💃", "cat": "preset", "danger": True,
         "ver": True, "hor": False, "desc": "舞蹈模式 3"},
    16: {"id": "tear",        "name": "擦眼泪",   "icon": "😢", "cat": "preset", "danger": False,
         "ver": True, "hor": False, "desc": "擦眼泪预设动作"},
    17: {"id": "default",     "name": "停止",     "icon": "🛑", "cat": "system", "danger": False,
         "ver": False, "hor": False, "desc": "空指令/安全停止"},
}


LOG_DIR = os.path.join(DATA_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, f"bumi_server_{datetime.now():%Y%m%d_%H%M%S}.log")


# ── DDS Controller ─────────────────────────────────────────────────────────
class BumiDDS:
    def __init__(self):
        self.dp = None; self.cw = None; self.sr = None; self.mw = None
        self._lock = threading.RLock(); self._running = False
        self.mode = -1; self.battery = 0; self.battery_temp = 0
        self.accel = [0.0]*3; self.gyro = [0.0]*3; self.quat = [0.0]*4
        self.motors = {}; self.timestamp = 0; self.connected = False
        self.log = []; self._last_swing_frame = 0; self._swing_sent = False
        self._last_status_t = 0.0
        self.frames = 0
        self._prepare_lock = threading.Lock()
        self._fp = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        self._last_match = ""
        self._add_log(f"LOG_FILE {LOG_FILE}")
        self._add_log(f"python={sys.version.split()[0]} cwd={os.getcwd()}")
        self._log_network()

    def _add_log(self, msg):
        t = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"[{t}] {msg}"
        with self._lock:
            self.log.append((t, msg))
            if len(self.log) > 500:
                self.log = self.log[-500:]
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

    def _snapshot(self, tag=""):
        with self._lock:
            a = list(self.accel)
            arm_ids = [0,1,2,3,10,11,12,13]
            leg_ids = list(range(4,10)) + list(range(14,21))
            arm_err = [i for i in arm_ids if self.motors.get(i, {}).get("error", 0) != 0]
            leg_err = [(i, self.motors.get(i, {}).get("error", 0))
                       for i in leg_ids if self.motors.get(i, {}).get("error", 0) != 0]
            hot = [(i, self.motors.get(i, {}).get("temp", 0))
                   for i in range(21) if self.motors.get(i, {}).get("temp", 0) >= 70]
            pose = "lying" if abs(a[0]) > 5 else ("standing" if abs(a[2]) > 5 else "transitional")
            msg = (
                f"SNAP {tag} mode={self.mode}({MODE_NAMES.get(self.mode,'?')}) "
                f"batt={self.battery}% pose={pose} "
                f"accel=[{a[0]:.2f},{a[1]:.2f},{a[2]:.2f}] "
                f"frames={self.frames} connected={self.connected} "
                f"arm_err={arm_err or 0} leg_err={len(leg_err)}/13 "
                f"leg_codes={leg_err[:6]}{'...' if len(leg_err)>6 else ''} "
                f"hot={hot}"
            )
        self._add_log(msg)
        return msg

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
                f"BUMI_CMD_PACK={os.environ.get('BUMI_CMD_PACK', 'x0z')}"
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
                    elif self.mode != prev:
                        self._add_log(f"Mode {prev}→{self.mode} ({MODE_NAMES.get(self.mode,'?')})")
                now = time.time()
                if now - last_hb > 15:
                    self._snapshot("heartbeat")
                    self._matched("heartbeat")
                    last_hb = now
                if self._last_status_t and now - self._last_status_t > 5.0:
                    if self.connected:
                        self.connected = False
                        self._add_log("WARN: 状态超时>5s，标记离线")
            except Exception as e:
                self._add_log(f"READ_ERR {e}")
                time.sleep(0.05)
            time.sleep(0.002)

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
            self._matched(f"before_send {info['name']}")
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
            self._matched(f"after_send {info['name']}")
        if action == 1: self._swing_sent = True
        return True

    def wait_mode(self, target: int, timeout: float = 3.0) -> bool:
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            m = self.mode
            if m != last:
                self._add_log(f"WAIT target={target} now={m} t={time.time()-t0:.2f}s")
                last = m
            if m == target:
                return True
            time.sleep(0.05)
        self._add_log(f"WAIT timeout {timeout}s target={target} still={self.mode}")
        return False

    def prepare(self) -> bool:
        if not self._prepare_lock.acquire(blocking=False):
            self._add_log("准备: 忽略连点，上一轮还在进行")
            return False
        try:
            self._add_log("======== PREPARE (SWITCH 0→1) START ========")
            self._snapshot("prepare_before")
            self._matched("prepare_before")
            self._add_log("准备: DEFAULT 心跳 ×8")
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
                    f"准备: FAIL still mode={self.mode}({MODE_NAMES.get(self.mode,'?')}) "
                    "固件未进入准备"
                )
                self._dump_prepare_fail()
            self._add_log("======== PREPARE END ========")
            return ok
        finally:
            self._prepare_lock.release()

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

    def get_state(self) -> dict:
        with self._lock:
            arm_ids = [0,1,2,3,10,11,12,13]
            leg_ids = list(range(4,10)) + list(range(14,21))
            arm_errs = sum(1 for i in arm_ids if self.motors.get(i, {}).get("error", 0) != 0)
            leg_errs = sum(1 for i in leg_ids if self.motors.get(i, {}).get("error", 0) != 0)
            joint_states = [{
                "id": i, "name": MOTOR_IDS.get(i, f"j{i}"),
                "pos": round(self.motors.get(i, {}).get("pos", 0), 4),
                "vel": round(self.motors.get(i, {}).get("vel", 0), 4),
                "tau": round(self.motors.get(i, {}).get("tau", 0), 4),
                "error": self.motors.get(i, {}).get("error", 0),
                "temp": self.motors.get(i, {}).get("temp", 0),
            } for i in range(21)]
            return {
                "mode": self.mode, "mode_name": MODE_NAMES.get(self.mode, "?"),
                "battery": self.battery, "battery_temp": self.battery_temp,
                "accel": self.accel, "gyro": self.gyro, "quat": self.quat,
                "arm_errors": arm_errs, "leg_errors": leg_errs,
                "connected": self.connected, "timestamp": self.timestamp,
                "frames": self.frames, "log_file": LOG_FILE,
                "cmd_axes": cmd_axes_len(),
                "cmd_profile": "legacy-2axis" if cmd_axes_len() == 2 else "sdk-3.1.0-3axis",
                "joints": joint_states,
            }


# ── Flask ───────────────────────────────────────────────────────────────────
app = Flask(__name__)
bumi: BumiDDS = None
CORS_ORIGINS = (
    "https://tanqi.minervaedu.app",
    "http://127.0.0.1:9550",
    "http://localhost:9550",
)


@app.before_request
def _cors_preflight():
    if request.method == "OPTIONS":
        return ("", 204)


@app.after_request
def _cors_headers(resp):
    origin = request.headers.get("Origin", "")
    if origin in CORS_ORIGINS or origin.startswith("http://127.0.0.1:") or origin.startswith("http://localhost:"):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


@app.route("/api/state")
def api_state():
    if not bumi: return jsonify({"ok": False})
    return jsonify({"ok": True, **bumi.get_state()})


@app.route("/api/log")
def api_log():
    if not bumi: return jsonify([])
    return jsonify([{"t": t, "msg": m} for t, m in bumi.log[-120:]])


def _cmd_reader_count() -> int:
    """How many DDS subscribers are matched on ControlCmd writer. -1 if unknown."""
    if not bumi or not bumi.cw:
        return 0
    try:
        return int(bumi.cw.get_publication_matched_status().current_count)
    except Exception:
        return -1


def _dds_cmd_ready():
    """Reject motion when robot is not matched — avoids HTTP 200 fake success."""
    if not bumi or not bumi.cw:
        return False, (jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503)
    n = _cmd_reader_count()
    if n == 0:
        bumi._add_log("REJECT cmd/jog: CmdWriter readers=0 (dds_unmatched)")
        return False, (
            jsonify({
                "ok": False,
                "error": "机器人链路断开（CmdWriter 无订阅者）",
                "dds_unmatched": True,
                "mode": bumi.mode,
            }),
            503,
        )
    return True, None


@app.route("/api/diag")
def api_diag():
    if not bumi:
        return jsonify({"ok": False})
    return jsonify({
        "ok": True,
        "log_file": LOG_FILE,
        "capabilities": {"jog": True, "api_jog": True},
        "cmd_readers": _cmd_reader_count(),
        "state": bumi.get_state(),
        "log": [{"t": t, "msg": m} for t, m in bumi.log[-80:]],
    })


@app.route("/api/actions")
@app.route("/api/act")
def api_actions():
    acts = []
    for k, v in ACTIONS.items():
        acts.append({"code": k, "id": v["id"], "name": v["name"], "icon": v["icon"],
                     "cat": v["cat"], "danger": v["danger"], "ver": v["ver"],
                     "hor": v["hor"], "desc": v["desc"]})
    return jsonify(acts)


# System actions ignore joystick; non-zero axes previously blocked SWITCH.
ZERO_AXES = {5, 6, 8, 17}  # start, switch, saveteach, default


# ── Classroom TTS playback (Pad → Vonets → this host speakers / near Bumi) ──
_speak_lock = threading.Lock()
_speak_proc = None  # type: ignore
_speak_thread = None


def _stop_speak_locked():
    global _speak_proc
    if _speak_proc is not None:
        try:
            _speak_proc.terminate()
        except Exception:
            pass
        try:
            _speak_proc.kill()
        except Exception:
            pass
        _speak_proc = None


def _play_mp3_file(path: str) -> tuple[bool, str]:
    """Play mp3 on this host (PC/phone near robot). Returns (ok, how)."""
    global _speak_proc
    # 1) ffplay (ffmpeg)
    for bin_name in ("ffplay", "ffplay.exe"):
        try:
            _speak_proc = subprocess.Popen(
                [bin_name, "-nodisp", "-autoexit", "-loglevel", "quiet", path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _speak_proc.wait()
            _speak_proc = None
            return True, "ffplay"
        except FileNotFoundError:
            continue
        except Exception as e:
            _speak_proc = None
            return False, f"ffplay: {e}"

    # 2) Termux media player (Android phone master)
    try:
        r = subprocess.run(
            ["termux-media-player", "play", path],
            capture_output=True,
            text=True,
            timeout=600,
        )
        if r.returncode == 0:
            return True, "termux-media-player"
    except FileNotFoundError:
        pass
    except Exception as e:
        return False, f"termux: {e}"

    # 3) Windows: PowerShell + NAudio-less fallback via wmplayer / start
    if sys.platform == "win32":
        try:
            ps = (
                f"$p = New-Object -ComObject WMPlayer.OCX.7; "
                f"$m = $p.newMedia('{path.replace(chr(39), chr(39)+chr(39))}'); "
                f"$p.currentPlaylist.clear(); $p.currentPlaylist.appendItem($m); "
                f"$p.controls.play(); "
                f"while ($p.playState -eq 3) {{ Start-Sleep -Milliseconds 200 }}; "
                f"$p.close()"
            )
            _speak_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _speak_proc.wait()
            _speak_proc = None
            return True, "wmplayer"
        except Exception as e:
            _speak_proc = None
            return False, f"wmplayer: {e}"

    return False, "no player (install ffmpeg ffplay or use Termux)"


@app.route("/api/speak", methods=["POST", "OPTIONS"])
def api_speak():
    """Play classroom narration on the Bumi host (near robot).

    JSON body:
      { \"mp3_base64\": \"...\", \"stop\": true }
    """
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}
    if data.get("stop"):
        with _speak_lock:
            _stop_speak_locked()
        if bumi:
            bumi._add_log("[speak] stop")
        tq_log("host speak stop")
        return jsonify({"ok": True, "stopped": True})

    b64 = data.get("mp3_base64") or data.get("audio_base64") or ""
    if not b64:
        return jsonify({"ok": False, "error": "missing mp3_base64"}), 400

    import base64
    import tempfile

    try:
        raw = base64.b64decode(b64)
    except Exception as e:
        return jsonify({"ok": False, "error": f"bad base64: {e}"}), 400
    if len(raw) < 64:
        return jsonify({"ok": False, "error": "audio too small"}), 400

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".mp3")
    tmp.write(raw)
    tmp.close()
    path = tmp.name

    def _job():
        with _speak_lock:
            _stop_speak_locked()
            ok, how = _play_mp3_file(path)
        try:
            os.unlink(path)
        except Exception:
            pass
        msg = f"[speak] {'OK' if ok else 'FAIL'} via {how} ({len(raw)} bytes)"
        if bumi:
            bumi._add_log(msg)
        tq_log(msg)

    # Don't block HTTP for long audio; fire thread and return accepted
    t = threading.Thread(target=_job, daemon=True)
    t.start()
    if bumi:
        bumi._add_log(f"[speak] queued {len(raw)} bytes")
    tq_log(f"host speak queued {len(raw)} bytes")
    return jsonify({"ok": True, "queued": True, "bytes": len(raw)})


def _media_proxy_base() -> str:
    """Ubuntu MediaController proxy. Empty string disables it."""
    raw = os.environ.get("BUMI_MEDIA_PROXY", "http://127.0.0.1:9551").strip().rstrip("/")
    if raw.lower() in ("", "0", "off", "false", "no"):
        return ""
    return raw


def _proxy_json(method: str, path: str, payload=None, timeout: float = 8):
    """Return (http_status_or_None, body). None status means the proxy is down."""
    import urllib.error
    import urllib.request

    base = _media_proxy_base()
    if not base:
        return None, {}
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            body = json.loads(raw) if raw else {}
            return resp.status, body
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            body = json.loads(raw) if raw else {}
        except Exception:
            body = {"ok": False, "error": raw or str(e)}
        return e.code, body
    except Exception as e:
        return None, {"ok": False, "error": str(e)}


@app.route("/api/robot_speak", methods=["POST", "OPTIONS"])
def api_robot_speak():
    """Play course MP3 on Bumi robot speakers via MediaController (EDU).

    JSON: { \"mp3_base64\": \"...\" } or { \"stop\": true }
    Windows forwards this to the Ubuntu MediaController proxy when it is up.
    """
    if request.method == "OPTIONS":
        return ("", 204)
    data = request.get_json(silent=True) or {}

    if _media_proxy_base():
        code, body = _proxy_json("POST", "/api/robot_speak", data, timeout=8 if data.get("stop") else 90)
        if code is None:
            tq_log(f"media proxy unreachable, local fallback: {body.get('error')}", "WARN")
        else:
            tq_log(
                f"robot_speak proxy ok={body.get('ok')} backend={body.get('backend')} err={body.get('error')}"
            )
            return jsonify(body), code

    if get_robot_media_player is None:
        err = f"bumi_media import failed: {_MEDIA_IMPORT_ERR}"
        tq_log(err, "ERROR")
        return jsonify({"ok": False, "error": err, "media_ok": False}), 503

    player = get_robot_media_player()

    if data.get("stop"):
        player.stop()
        if bumi:
            try:
                bumi._add_log("[robot_speak] stop")
            except Exception:
                pass
        tq_log("robot_speak stop")
        return jsonify({"ok": True, "stopped": True})

    b64 = data.get("mp3_base64") or data.get("audio_base64") or ""
    if not b64:
        return jsonify({"ok": False, "error": "missing mp3_base64"}), 400

    import base64

    try:
        raw = base64.b64decode(b64)
    except Exception as e:
        return jsonify({"ok": False, "error": f"bad base64: {e}"}), 400

    result = player.play_mp3_bytes(raw)
    if bumi:
        try:
            bumi._add_log(
                f"[robot_speak] {'queued' if result.get('ok') else 'FAIL'} "
                f"bytes={result.get('bytes', len(raw))} backend={result.get('backend')} "
                f"err={result.get('error')}"
            )
        except Exception:
            pass
    tq_log(
        f"robot_speak api ok={result.get('ok')} bytes={len(raw)} "
        f"backend={result.get('backend')} err={result.get('error')}"
    )
    status = 200 if result.get("ok") else 503
    return jsonify(result), status


@app.route("/api/robot_speak/status", methods=["GET"])
def api_robot_speak_status():
    if _media_proxy_base():
        code, body = _proxy_json("GET", "/api/robot_speak/status", timeout=3)
        if code is not None:
            if isinstance(body, dict):
                body.setdefault("log_path", tq_log_path())
                body.setdefault("log_dir", tq_log_dir())
            return jsonify(body), code
    if get_robot_media_player is None:
        return jsonify({
            "ok": False,
            "media_ok": False,
            "error": f"bumi_media import failed: {_MEDIA_IMPORT_ERR}",
            "log_path": tq_log_path(),
            "log_dir": tq_log_dir(),
        })
    st = get_robot_media_player().status()
    st["ok"] = True
    st["log_path"] = tq_log_path()
    st["log_dir"] = tq_log_dir()
    return jsonify(st)


_jog_lock = threading.Lock()
_jog_stop = threading.Event()
_jog_thread = None


def _jog_halt():
    """Stop the walk repeater. Does not send DEFAULT."""
    global _jog_thread
    _jog_stop.set()
    with _jog_lock:
        t = _jog_thread
        _jog_thread = None
    if t and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=0.4)
    _jog_stop.clear()


def _jog_start(ver: float, hor: float):
    """Repeat WALK on the DDS thread so a pad hold is not one HTTP per tick."""
    global _jog_thread
    _jog_halt()
    _jog_stop.clear()

    def loop():
        n = 0
        while not _jog_stop.is_set():
            if bumi and bumi.cw:
                bumi.send(0, ver=ver, hor=hor, log=(n == 0))
            n += 1
            if _jog_stop.wait(0.05):
                break

    with _jog_lock:
        _jog_thread = threading.Thread(target=loop, name="walk-jog", daemon=True)
        _jog_thread.start()
    if bumi:
        bumi._add_log(f"JOG walk start ver={ver:.2f} hor={hor:.2f}")


@app.route("/api/jog", methods=["POST"])
def api_jog():
    """Hold-to-walk. {stop:true} or action=default halts and sends DEFAULT."""
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    data = request.get_json() or {}
    if data.get("stop") or str(data.get("action", "")).lower() in ("stop", "default"):
        _jog_halt()
        ok = bumi.send(17, 0.0, 0.0, log=True)
        return jsonify({"ok": ok, "action": "default", "id": 17, "mode": bumi.mode})
    ready, err = _dds_cmd_ready()
    if not ready:
        return err
    ver = float(data.get("ver", 0.35))
    hor = float(data.get("hor", 0.0))
    ver = max(-1.0, min(1.0, ver))
    hor = max(-1.0, min(1.0, hor))
    _jog_start(ver, hor)
    return jsonify({"ok": True, "action": "walk", "id": 0, "ver": ver, "hor": hor, "mode": bumi.mode})


@app.route("/api/cmd", methods=["POST"])
def api_cmd():
    if not bumi or not bumi.cw:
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

    # default always allowed; motion/start blocked when unmatched
    if action_id != 17:
        ready, err = _dds_cmd_ready()
        if not ready:
            return err

    if action_id != 0:
        _jog_halt()
    bumi._add_log(f"HTTP /api/cmd action={action_name} ver={ver} hor={hor} mode={bumi.mode}")
    if action_id in ZERO_AXES:
        ver, hor = 0.0, 0.0

    # START is a toggle: sending it in mode 0 would disable the robot.
    if action_id == 5:
        if bumi.mode == 0 or bumi.mode == 1:
            bumi._add_log(f"跳过使能: 当前已是 mode={bumi.mode}，再发 START 会失能")
            return jsonify({"ok": True, "action": "start", "id": 5,
                            "skipped": True, "mode": bumi.mode,
                            "msg": "已在使能/准备，未发送 START"})
        if bumi.mode not in (30, -1):
            bumi._add_log(f"跳过使能: mode={bumi.mode} 非失能态，拒绝 START")
            return jsonify({"ok": True, "action": "start", "id": 5,
                            "skipped": True, "mode": bumi.mode,
                            "msg": f"当前 Mode {bumi.mode}，未发送 START"})
        bumi.send(5, 0.0, 0.0)
        bumi.wait_mode(0, 2.0)
        return jsonify({"ok": True, "action": "start", "id": 5, "mode": bumi.mode})

    if action_id == 6:
        ok = bumi.prepare()
        return jsonify({"ok": ok, "action": "switch", "id": 6, "mode": bumi.mode})

    ok = bumi.send(action_id, ver=ver, hor=hor, data_idx=idx)
    return jsonify({"ok": ok, "action": action_name, "id": action_id, "mode": bumi.mode})


@app.route("/api/llm", methods=["POST"])
def api_llm():
    if not bumi: return jsonify({"ok": False, "error": "no controller"}), 503
    data = request.get_json() or {}
    text = data.get("text", "").strip()
    if not text: return jsonify({"ok": False, "error": "empty text"}), 400

    intent, action_id, ver, hor, msg = parse_intent(text)
    bumi._add_log(f"💬 '{text}' → {intent}")

    if action_id == 6:
        bumi.prepare()
    elif action_id == 5 and bumi.mode in (0, 1):
        bumi._add_log(f"跳过使能: 当前已是 mode={bumi.mode}")
    elif action_id is not None:
        if action_id in ZERO_AXES:
            ver, hor = 0.0, 0.0
        bumi.send(action_id, ver=ver, hor=hor)
    return jsonify({"ok": True, "text": text, "intent": intent,
                    "action_id": action_id, "ver": ver, "hor": hor, "msg": msg,
                    "mode": bumi.mode})


def parse_intent(text: str):
    """Full intent parser covering all 18 actions."""
    t = text.lower().replace(" ", "")
    # Preset motions
    if any(w in t for w in ["挥手", "招手", "wave", "摆手", "再见"]):
        return ("swing", 1, 0.3, 0.0, "挥手 👋")
    if any(w in t for w in ["握手", "shakehand", "shake"]):
        return ("shake", 2, 0.3, 0.0, "握手 🤝")
    if any(w in t for w in ["欢呼", "庆祝", "cheer", "雀跃"]):
        return ("cheer", 3, 0.3, 0.0, "欢呼 🎉")
    if any(w in t for w in ["擦眼泪", "擦泪", "抹眼泪", "tear", "哭"]):
        return ("tear", 16, 0.3, 0.0, "擦眼泪 😢")
    # Dance
    if any(w in t for w in ["舞蹈3", "舞3", "dance2", "跳第三个"]):
        return ("dance2", 15, 0.3, 0.0, "舞蹈3 💃")
    if any(w in t for w in ["舞蹈2", "舞2", "dance1", "跳第二个"]):
        return ("dance1", 14, 0.3, 0.0, "舞蹈2 🕺")
    if any(w in t for w in ["舞蹈", "跳舞", "dance", "蹦迪"]):
        return ("dance", 11, 0.3, 0.0, "舞蹈1 💃")
    # Standing/lying
    if any(w in t for w in ["起身", "站起来", "起立", "stand", "站立", "站起"]):
        return ("falltostand", 12, 0.0, 0.0, "起身 🦵")
    if any(w in t for w in ["躺下", "坐下", "sit", "sitdown", "卧倒", "趴下", "蹲下", "standtofall"]):
        return ("standtofall", 13, 0.0, 0.0, "躺下 🛌")
    # Walk
    if any(w in t for w in ["跑步", "run", "狂奔", "快跑"]):
        match = re.search(r'[-]?\d+\.?\d*', t)
        spd = float(match.group()) if match else 0.5
        return ("walk", 0, min(abs(spd), 1.0), 0.0, f"走路 speed={spd} 🚶")
    if any(w in t for w in ["走", "walk", "前进", "后退", "往前", "往后", "向前", "向后"]):
        match = re.search(r'[-]?\d+\.?\d*', t)
        spd = float(match.group()) if match else 0.2
        if any(w in t for w in ["后退", "往后", "向后"]): spd = -abs(spd)
        turn = 0.0
        if any(w in t for w in ["左转", "往左"]): turn = 0.5
        elif any(w in t for w in ["右转", "往右"]): turn = -0.5
        return ("walk", 0, spd, turn, f"走路 speed={spd} turn={turn} 🚶")
    # System
    if any(w in t for w in ["停", "stop", "halt", "静止", "不要动", "别动"]):
        return ("default", 17, 0.0, 0.0, "停止 🛑")
    if any(w in t for w in ["使能", "上电", "enable", "激活", "加电"]):
        return ("start", 5, 0.0, 0.0, "使能 🔌")
    if any(w in t for w in ["失能", "断电", "disable", "下电", "关闭"]):
        return ("start", 5, 0.0, 0.0, "失能 🔌 (START toggle)")
    if any(w in t for w in ["准备", "switch", "就绪", "预备", "standby"]):
        return ("switch", 6, 0.0, 0.0, "准备模式 🔧")
    # Teach
    if any(w in t for w in ["播示教", "播放示教", "回放", "playteach", "重放"]):
        return ("playteach", 10, 0.3, 0.0, "播放示教 ▶️")
    if any(w in t for w in ["开始示教", "录制", "startteach", "录像"]):
        return ("startteach", 7, 0.0, 0.0, "开始示教 🎬")
    if any(w in t for w in ["保存示教", "saveteach", "存下来"]):
        return ("saveteach", 8, 0.0, 0.0, "保存示教 💾")
    return ("unknown", None, 0.0, 0.0, "未识别")


# ═══ Web UI (inline single-page app) ═════════════════════════════════════

UI_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no,viewport-fit=cover">
<title>Bumi Control</title>
<!-- PWA -->
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Bumi">
<meta name="theme-color" content="#0a0a14">
<meta name="mobile-web-app-capable" content="yes">
<link rel="manifest" href="/manifest.json">
<link rel="apple-touch-icon" sizes="180x180" href="/icon-180.png">
<link rel="icon" type="image/svg+xml" href="/icon.svg">
<style>
:root{--bg:#0a0a14;--card:#141428;--border:#252540;--text:#ccc;--dim:#777;
  --blue:#4fc3f7;--green:#4caf50;--red:#f44336;--orange:#ff9800;--pink:#ec407a}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
  background:var(--bg);color:var(--text);min-height:100vh;
  padding:env(safe-area-inset-top,8px) 10px env(safe-area-inset-bottom,20px)}
.hdr{text-align:center;padding:8px 0 4px}
.hdr h1{font-size:18px;color:var(--blue);letter-spacing:1px}
.hdr .sub{font-size:10px;color:var(--dim)}

/* status row */
.sbar{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:8px 0}
.scard{background:var(--card);border-radius:10px;padding:8px 4px;text-align:center}
.scard .v{font-size:18px;font-weight:700;line-height:1.2}
.scard .l{font-size:9px;color:var(--dim);margin-top:1px}
.sconnected .v{color:var(--green)} .smode26 .v{color:var(--red)}
.sbatt-low .v{color:var(--red)} .smode1 .v{color:var(--green)}

/* imu */
.imu{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;margin:6px 0;
  font-size:10px;color:var(--dim)}
.imu .i{background:var(--card);border-radius:6px;padding:4px 6px;text-align:center}
.imu .i .val{color:#aaa;font-size:11px}

/* section */
.sec{margin:10px 0}
.sec-t{font-size:11px;color:var(--dim);text-transform:uppercase;letter-spacing:2px;
  padding:4px 0;border-bottom:1px solid var(--border);margin-bottom:6px}
.sec-t .badge{float:right;font-size:9px;background:var(--border);padding:2px 6px;border-radius:4px}

/* button grid */
.btns{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.btns.col2{grid-template-columns:repeat(2,1fr)}
.btn{background:var(--card);border:1px solid var(--border);border-radius:10px;
  padding:12px 4px;color:var(--text);font-size:13px;cursor:pointer;text-align:center;
  transition:all .12s;-webkit-tap-highlight-color:transparent;
  display:flex;flex-direction:column;align-items:center;gap:3px;user-select:none}
.btn .ic{font-size:24px;line-height:1}
.btn .nm{font-size:12px}
.btn:active{transform:scale(.94);filter:brightness(1.3)}
.btn.danger{border-color:#e6510080;background:#1a1210}
.btn.walk{border-color:#1976d280;background:#0d1a2a}
.btn.system{border-color:#555;background:#1a1a1a}
.btn.preset{border-color:#7b1fa280;background:#1a1020}
.btn.teach{border-color:#00838f80;background:#102020}

/* slider */
.param{display:flex;gap:6px;align-items:center;margin:6px 0;font-size:12px}
.param label{color:var(--dim);min-width:30px;text-align:right}
.param input[type=range]{flex:1;accent-color:var(--blue)}
.param .pv{color:var(--text);min-width:28px;text-align:center;font-size:13px;font-weight:600}

/* llm input */
.llm{display:flex;gap:6px;margin:8px 0;position:sticky;bottom:0;background:var(--bg);padding:6px 0}
.llm input{flex:1;background:var(--card);border:1px solid var(--border);border-radius:12px;
  padding:10px 14px;color:var(--text);font-size:15px;outline:none}
.llm input:focus{border-color:var(--blue)}
.llm button{background:var(--blue);color:#000;border:none;border-radius:12px;
  padding:10px 16px;font-size:15px;font-weight:600;cursor:pointer}
.llm button:active{filter:brightness(.8)}
.llm-hint{font-size:9px;color:var(--dim);text-align:center;margin-top:2px}

/* log */
.log{background:var(--card);border-radius:10px;padding:6px 10px;margin:8px 0;
  max-height:260px;overflow-y:auto;font-size:10px;font-family:'SF Mono',Consolas,monospace}
.log div{padding:2px 0;border-bottom:1px solid #1a1a2e}
.log .t{color:#555;margin-right:6px}

/* modal */
.modal{display:none;position:fixed;top:0;left:0;right:0;bottom:0;
  background:rgba(0,0,0,.85);z-index:999;justify-content:center;align-items:center}
.modal.on{display:flex}
.modal .box{background:var(--card);border:2px solid var(--red);border-radius:16px;
  padding:24px;max-width:300px;text-align:center}
.modal .box h2{color:var(--red);margin-bottom:8px;font-size:16px}
.modal .box p{color:var(--text);margin-bottom:16px;font-size:13px}
.modal .box .acts{display:flex;gap:8px}
.modal .box .acts button{flex:1;padding:12px;border:none;border-radius:10px;
  font-size:14px;cursor:pointer;font-weight:600}
.modal .yes{background:var(--red);color:#fff}
.modal .no{background:#333;color:var(--text)}

/* motor detail */
.motor-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:2px;font-size:9px}
.motor-item{background:var(--card);border-radius:4px;padding:3px;text-align:center}
.motor-item .mid{color:var(--dim)}
.motor-item .mpos{font-weight:600;font-size:10px}
.motor-item .merr{color:var(--red);font-size:8px}
.motor-item .mok{color:var(--green);font-size:8px}

.foot{text-align:center;font-size:10px;color:var(--dim);padding:10px 0}

/* ── Connection status bar ── */
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
@keyframes spin{to{transform:rotate(360deg)}}
.conn-bar{display:flex;align-items:center;gap:10px;background:var(--card);border-radius:12px;padding:10px 14px;margin-bottom:8px;transition:all .3s}
.conn-dot{width:14px;height:14px;border-radius:50%;flex-shrink:0;transition:background .3s}
.conn-dot.off{background:#555;box-shadow:0 0 0 0 rgba(85,85,85,0)}
.conn-dot.robot{background:var(--green);box-shadow:0 0 10px rgba(76,175,80,.6);animation:pulse 2s infinite}
.conn-dot.http-only{background:var(--orange);box-shadow:0 0 8px rgba(255,152,0,.4)}
.conn-dot.lost{background:var(--red);box-shadow:0 0 12px rgba(244,67,54,.5)}
.conn-info{flex:1;min-width:0}
.conn-info .ci-title{font-size:12px;font-weight:700;line-height:1.4}
.conn-info .ci-sub{font-size:10px;color:var(--dim);line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.conn-time{font-size:10px;color:var(--dim);flex-shrink:0;text-align:right;line-height:1.3}

/* ── Mode transition flash ── */
@keyframes modeFlash{0%{filter:brightness(2)}100%{filter:brightness(1)}}
.mode-changed{animation:modeFlash .4s ease-out}

</style>
</head>
<body>
<!-- Connection status bar -->
<div class="conn-bar" id="conn-bar">
  <div class="conn-dot off" id="conn-dot"></div>
  <div class="conn-info">
    <div class="ci-title" id="conn-title">搜索机器人...</div>
    <div class="ci-sub" id="conn-sub">等待 DDS 连接</div>
  </div>
  <div class="conn-time" id="conn-time">--:--:--</div>
</div>

<div class="sbar">
  <div class="scard" id="sc-mode"><div class="v">--</div><div class="l">Mode</div></div>
  <div class="scard" id="sc-batt"><div class="v">--%</div><div class="l">电量</div></div>
  <div class="scard" id="sc-pose"><div class="v">--</div><div class="l">姿态</div></div>
  <div class="scard" id="sc-err"><div class="v">--</div><div class="l">错误</div></div>
</div>

<div class="imu">
  <div class="i">加速度<div class="val" id="im-acc">--</div></div>
  <div class="i">角速度<div class="val" id="im-gyr">--</div></div>
  <div class="i">姿态四元数<div class="val" id="im-quat">--</div></div>
</div>

<!-- Speed & Turn sliders -->
<div class="param">
  <label>速度</label><input type="range" id="ver" min="-1" max="1" step="0.05" value="0.3">
  <div class="pv" id="ver-v">0.3</div>
  <label>转向</label><input type="range" id="hor" min="-1" max="1" step="0.05" value="0">
  <div class="pv" id="hor-v">0.0</div>
</div>

<!-- System -->
<div class="sec">
  <div class="sec-t">⚙️ 系统 <span class="badge">模式切换</span></div>
  <div class="btns col2">
    <button class="btn system" onclick="send('start',0,0)"><span class="ic">🔌</span><span class="nm">使能</span></button>
    <button class="btn system" onclick="send('switch',0,0)"><span class="ic">🔧</span><span class="nm">准备</span></button>
    <button class="btn system" onclick="send('default',0,0)" style="grid-column:1/-1"><span class="ic">🛑</span><span class="nm">停止</span></button>
  </div>
</div>

<!-- Motion -->
<div class="sec">
  <div class="sec-t">🏃 运动 <span class="badge">⚠️需确认</span></div>
  <div class="btns">
    <button class="btn walk" onclick="sendCaution('walk')"><span class="ic">🚶</span><span class="nm">走路</span></button>
    <button class="btn walk" onclick="sendCaution('run')"><span class="ic">🏃</span><span class="nm">跑步</span></button>
    <button class="btn danger" onclick="sendCaution('falltostand')"><span class="ic">🦵</span><span class="nm">起身</span></button>
    <button class="btn danger" onclick="sendCaution('standtofall')"><span class="ic">🛌</span><span class="nm">躺下</span></button>
  </div>
</div>

<!-- Preset -->
<div class="sec">
  <div class="sec-t">🎭 预设动作</div>
  <div class="btns">
    <button class="btn preset" onclick="sendCaution('swing')"><span class="ic">👋</span><span class="nm">挥手</span></button>
    <button class="btn preset" onclick="sendCaution('shake')"><span class="ic">🤝</span><span class="nm">握手</span></button>
    <button class="btn preset" onclick="sendCaution('cheer')"><span class="ic">🎉</span><span class="nm">欢呼</span></button>
    <button class="btn preset" onclick="sendCaution('tear')"><span class="ic">😢</span><span class="nm">擦泪</span></button>
    <button class="btn preset" onclick="sendCaution('dance')"><span class="ic">💃</span><span class="nm">舞蹈1</span></button>
    <button class="btn preset" onclick="sendCaution('dance1')"><span class="ic">🕺</span><span class="nm">舞蹈2</span></button>
    <button class="btn preset" onclick="sendCaution('dance2')"><span class="ic">💃</span><span class="nm">舞蹈3</span></button>
  </div>
</div>

<!-- Teach -->
<div class="sec">
  <div class="sec-t">📹 示教 <span class="badge">录制/播放</span></div>
  <div class="btns col2">
    <button class="btn teach" onclick="sendCaution('startteach')"><span class="ic">🎬</span><span class="nm">开始示教</span></button>
    <button class="btn teach" onclick="send('saveteach')"><span class="ic">💾</span><span class="nm">保存示教</span></button>
    <button class="btn teach" onclick="sendCaution('playteach')"><span class="ic">▶️</span><span class="nm">播放示教</span></button>
  </div>
</div>

<!-- LLM -->
<div class="llm">
  <input type="text" id="llm-in" placeholder="说「站起来」「挥手」「走路0.3」..."
    onkeydown="if(event.key==='Enter')llmSend()">
  <button onclick="llmSend()">发送</button>
</div>
<div class="llm-hint">支持: 挥手 · 握手 · 欢呼 · 擦泪 · 起身 · 躺下 · 走路 · 舞蹈 · 停止 · 使能 · 准备 · 示教</div>

<!-- Log -->
<div class="log" id="log"></div>
<div class="foot">日志: logs/bumi_server_*.log · 诊断: <a href="/api/diag" style="color:#4fc3f7">/api/diag</a></div>

<!-- Confirm modal -->
<div class="modal" id="modal">
  <div class="box">
    <h2>⚠️ 确认操作</h2>
    <p id="modal-msg"></p>
    <div class="acts">
      <button class="no" onclick="closeModal()">取消</button>
      <button class="yes" id="modal-go">确认</button>
    </div>
  </div>
</div>

<script>
let lastMode=-1, lastConnState='unknown', pollFails=0;
function fmt(v,d){return v!=null?Number(v).toFixed(d):'--'}
function getV(){return parseFloat(document.getElementById('ver').value)||0}
function getH(){return parseFloat(document.getElementById('hor').value)||0}

document.getElementById('ver').oninput=function(){document.getElementById('ver-v').textContent=this.value}
document.getElementById('hor').oninput=function(){document.getElementById('hor-v').textContent=this.value}

function now(){return new Date().toLocaleTimeString()}

function setConn(state,title,sub){
  let dot=document.getElementById('conn-dot');
  let bar=document.getElementById('conn-bar');
  dot.className='conn-dot '+state;
  document.getElementById('conn-title').textContent=title;
  document.getElementById('conn-sub').textContent=sub;
  document.getElementById('conn-time').textContent=now();
  if(state===lastConnState) return;
  lastConnState=state;
  bar.style.filter='brightness(1.5)';
  setTimeout(function(){bar.style.filter=''},300);
}

async function send(action,ver,hor){
  ver=ver??getV();hor=hor??getH();
  try{
    let r=await fetch('/api/cmd',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action:action,ver:ver,hor:hor})})
    let d=await r.json()
    if(!d.ok) console.warn(d.error)
  }catch(e){console.error(e)}
}

function sendCaution(action){
  let info={"walk":"走路 🚶 将移动","run":"跑步 🏃 速度较快",
    "falltostand":"起身 🦵\n⚠️ 机器人将站起来!","standtofall":"躺下 🛌\n⚠️ 机器人将躺下!",
    "swing":"挥手 👋","shake":"握手 🤝","cheer":"欢呼 🎉",
    "tear":"擦眼泪 😢","dance":"舞蹈1 💃","dance1":"舞蹈2 🕺",
    "dance2":"舞蹈3 💃","startteach":"开始录制示教 🎬",
    "playteach":"播放示教 ▶️"}
  let msg=info[action]||action
  document.getElementById('modal-msg').textContent=msg
  document.getElementById('modal-go').onclick=function(){closeModal();send(action)}
  document.getElementById('modal').classList.add('on')
}
function closeModal(){document.getElementById('modal').classList.remove('on')}

async function llmSend(){
  let inp=document.getElementById('llm-in'),txt=inp.value.trim()
  if(!txt)return;inp.value=''
  try{
    let r=await fetch('/api/llm',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({text:txt})})
    let d=await r.json()
    addLog(d.ok?('💬 '+txt+' → '+d.msg):('❌ '+txt+' → 未识别'),d.ok?'#4caf50':'#f44336')
  }catch(e){}
}

function addLog(msg,color){
  let l=document.getElementById('log')
  l.innerHTML+='<div style="color:'+(color||'#888')+'">'+msg+'</div>'
  l.scrollTop=l.scrollHeight
}

let pollCount=0
async function poll(){
  try{
    let r=await fetch('/api/state',{signal:AbortSignal.timeout(3000)}),s=await r.json()
    if(!s.ok){pollFails++;return}
    pollFails=0;
    let nowConnected=s.connected===true;
    let m=s.mode,mn=s.mode_name||'?';

    // ── Connection status ──
    if(nowConnected && m>=0){
      setConn('robot',
        '🟢 机器人已连接 · Mode '+m+' ('+mn+')',
        '电池 '+s.battery+'% · DDS 通信正常 @ 500Hz');
    }else if(nowConnected){
      setConn('robot',
        '🟢 DDS 已连接',
        '等待状态数据...');
    }else if(m>=0 && (s.frames||0)>0){
      setConn('http-only',
        '🟡 状态暂停 · 最后 Mode '+m+' ('+mn+')',
        '只开一个 BumiServer。关掉多余黑窗口后刷新本页');
    }else{
      setConn('http-only',
        '🟡 仅 Web 服务 · 机器人离线',
        '等待 Bumi 开机，并连接 VONETS 热点');
    }

    // ── Mode ──
    let mc=document.getElementById('sc-mode');
    let modeClass='sconnected';
    if(m==26) modeClass='smode26';
    else if(m==1||m==0||m==27) modeClass='smode1';
    else if(m==30) modeClass='';
    mc.className='scard '+modeClass;
    mc.querySelector('.v').textContent=m+'\n'+mn;
    if(lastMode>=0&&m!==lastMode){
      mc.classList.add('mode-changed');
      setTimeout(function(){mc.classList.remove('mode-changed')},400);
      addLog('Mode '+lastMode+' → '+m+' ('+mn+')','var(--blue)');
      if(m==26) addLog('PROTECTION! Robot may have fallen','var(--red)');
      if(m==27) addLog('Standing up...','var(--orange)');
      if(m==8) addLog('WAVING!','var(--blue)');
    }
    lastMode=m;

    let bc=document.getElementById('sc-batt')
    bc.querySelector('.v').textContent=s.battery+'%'
    bc.className='scard'+(s.battery<20?' sbatt-low':'')

    let a=s.accel||[0,0,0]
    let pose='🔄'
    if(Math.abs(a[2])>6) pose='🦵 站立'
    else if(Math.abs(a[0])>6) pose='🛌 平躺'
    document.getElementById('sc-pose').querySelector('.v').textContent=pose

    let ec=document.getElementById('sc-err')
    ec.querySelector('.v').textContent=(s.arm_errors||0)+'/'+(s.leg_errors||0)

    document.getElementById('im-acc').textContent=fmt(a[0],1)+'/'+fmt(a[1],1)+'/'+fmt(a[2],1)
    let g=s.gyro||[0,0,0]
    document.getElementById('im-gyr').textContent=fmt(g[0],2)+'/'+fmt(g[1],2)+'/'+fmt(g[2],2)
    let q=s.quat||[0,0,0,0]
    document.getElementById('im-quat').textContent=fmt(q[0],2)+'/'+fmt(q[1],2)+'/'+fmt(q[2],2)+'/'+fmt(q[3],2)

  }catch(e){
    pollFails++;
    if(pollFails>3){
      setConn('lost','🔴 连接断开','服务器无响应 · 检查 PC 网络');
    }
  }
  document.getElementById('conn-time').textContent=now();
}

async function pollLog(){
  try{
    let r=await fetch('/api/log'),es=await r.json()
    if(!es.length)return
    let l=document.getElementById('log'),html=''
    for(let e of es.slice(-60)){
      let c='#666'
      if(e.msg.startsWith('>>>')) c='var(--orange)'
      if(e.msg.startsWith('💬')) c='var(--blue)'
      if(e.msg.includes('Mode')) c='var(--green)'
      if(e.msg.includes('FAIL')||e.msg.includes('readers=0')||e.msg.includes('BUG')) c='var(--red)'
      if(e.msg.includes('SUCCESS')) c='var(--green)'
      if(e.msg.includes('DDS_MATCH')||e.msg.startsWith('SNAP')||e.msg.startsWith('SEND')||e.msg.startsWith('CDR')) c='#90caf9'
      if(e.msg.includes('DIAG_COPY')||e.msg.includes('HINT')) c='var(--orange)'
      html+='<div><span class="t">'+e.t+'</span><span style="color:'+c+'">'+e.msg+'</span></div>'
    }
    l.innerHTML=html;l.scrollTop=l.scrollHeight
  }catch(e){}
}
setInterval(poll,500);poll();
setInterval(pollLog,2000);pollLog()
</script>
</body>
</html>"""


@app.route("/")
def index():
    return render_template_string(UI_HTML)


@app.route("/courseware")
def courseware():
    return send_from_directory(SCRIPTS_DIR, "courseware.html")


@app.route("/bridge.js")
def courseware_bridge():
    resp = send_from_directory(SCRIPTS_DIR, "courseware_bridge.js")
    resp.headers["Content-Type"] = "application/javascript; charset=utf-8"
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ═══ PWA Manifest + Icons ═══════════════════════════════════════════════

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1a1a3e"/>
      <stop offset="100%" stop-color="#0a0a14"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="40%" r="50%">
      <stop offset="0%" stop-color="#4fc3f7" stop-opacity="0.3"/>
      <stop offset="100%" stop-color="#4fc3f7" stop-opacity="0"/>
    </radialGradient>
  </defs>
  <!-- bg -->
  <rect width="512" height="512" rx="100" fill="url(#bg)"/>
  <circle cx="256" cy="200" r="180" fill="url(#glow)"/>
  <!-- robot head -->
  <rect x="180" y="130" width="152" height="140" rx="28" fill="none" stroke="#4fc3f7" stroke-width="10"/>
  <!-- eyes -->
  <circle cx="228" cy="190" r="16" fill="#4fc3f7"/>
  <circle cx="284" cy="190" r="16" fill="#4fc3f7"/>
  <!-- mouth -->
  <rect x="226" y="220" width="60" height="6" rx="3" fill="#4fc3f7"/>
  <!-- antenna -->
  <line x1="256" y1="130" x2="256" y2="80" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
  <circle cx="256" cy="72" r="12" fill="#ec407a"/>
  <!-- body -->
  <rect x="210" y="280" width="92" height="100" rx="18" fill="none" stroke="#4fc3f7" stroke-width="8"/>
  <!-- arms (wave) -->
  <path d="M210 300 Q150 250 140 210" fill="none" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round">
    <animateTransform attributeName="transform" type="rotate" values="0 210 300;-20 210 300;0 210 300" dur="1.5s" repeatCount="indefinite"/>
  </path>
  <path d="M302 300 Q362 280 380 310" fill="none" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
  <!-- name -->
  <text x="256" y="440" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="52" font-weight="700">BUMI</text>
</svg>"""

ICON_180 = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 180">
  <defs>
    <linearGradient id="bg2" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1a1a3e"/><stop offset="100%" stop-color="#0a0a14"/>
    </linearGradient>
  </defs>
  <rect width="180" height="180" rx="36" fill="url(#bg2)"/>
  <circle cx="90" cy="70" r="60" fill="#4fc3f7" opacity="0.1"/>
  <rect x="62" y="42" width="56" height="50" rx="10" fill="none" stroke="#4fc3f7" stroke-width="3.5"/>
  <circle cx="78" cy="62" r="5.5" fill="#4fc3f7"/>
  <circle cx="102" cy="62" r="5.5" fill="#4fc3f7"/>
  <rect x="78" y="74" width="24" height="2.5" rx="1.2" fill="#4fc3f7"/>
  <line x1="90" y1="42" x2="90" y2="26" stroke="#4fc3f7" stroke-width="3" stroke-linecap="round"/>
  <circle cx="90" cy="22" r="4.5" fill="#ec407a"/>
  <rect x="72" y="98" width="36" height="36" rx="6" fill="none" stroke="#4fc3f7" stroke-width="3"/>
  <text x="90" y="161" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="18" font-weight="700">BUMI</text>
</svg>"""


@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "Bumi Control",
        "short_name": "Bumi",
        "description": "Noetix Bumi Robot Controller",
        "start_url": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#0a0a14",
        "theme_color": "#0a0a14",
        "icons": [
            {"src": "/icon.svg", "sizes": "512x512", "type": "image/svg+xml", "purpose": "any maskable"},
            {"src": "/icon-180.png", "sizes": "180x180", "type": "image/svg+xml"},
        ]
    })


@app.route("/icon.svg")
def icon_svg():
    from flask import Response
    return Response(ICON_SVG, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


@app.route("/icon-180.png")
def icon_png():
    from flask import Response
    return Response(ICON_180, mimetype="image/svg+xml",
                    headers={"Cache-Control": "public, max-age=86400"})


def _port_occupied(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def _existing_server_hint(port: int) -> str:
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1.0) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        logf = data.get("log_file") or "?"
        mode = data.get("mode", "?")
        return f"已有实例 log={logf} mode={mode} connected={data.get('connected')}"
    except Exception:
        return "端口已被占用（多半是之前没关的 BumiServer 窗口）"


# ── Main ────────────────────────────────────────────────────────────────────
def main():
    global bumi
    import argparse
    p = argparse.ArgumentParser(description="Bumi Control Server v2.0")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=9550)
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("bumi_server")

    file_log = init_logger(
        "bumiserver",
        prefer_dir=r"C:\course\logs" if sys.platform == "win32" else None,
        extra=lambda line: log.info(line) if False else None,
    )
    tq_log(f"BumiServer boot file_log={file_log} LOG_FILE={LOG_FILE} frozen={_is_frozen()}")
    if get_robot_media_player:
        try:
            st = get_robot_media_player().status()
            tq_log(f"robot_media status={st}")
        except Exception as e:
            tq_log(f"robot_media probe fail: {e}", "WARN")
    else:
        tq_log(f"robot_media unavailable: {_MEDIA_IMPORT_ERR}", "WARN")

    # Windows + Flask 默认 SO_REUSEADDR，第二个实例也能绑 9550，浏览器却打到旧进程。
    if _port_occupied(args.port):
        hint = _existing_server_hint(args.port)
        log.error(f"Port {args.port} already in use — {hint}")
        log.error("关掉所有 BumiServer 黑窗口，只开一个，然后刷新浏览器")
        tq_log(f"port {args.port} in use — {hint}", "ERROR")
        sys.exit(2)

    log.info(f"Log file: {LOG_FILE}")
    log.info(f"TQ file log: {file_log}")
    log.info("Diag: http://127.0.0.1:9550/api/diag")
    log.info("Capabilities: jog=/api/jog dds_gate=on")
    log.info("Robot speak: POST /api/robot_speak  status GET /api/robot_speak/status")
    log.info(
        f"ControlCmd profile={'legacy-2axis' if cmd_axes_len()==2 else 'sdk-3.1.0-3axis'} "
        f"BUMI_CMD_AXES={os.environ.get('BUMI_CMD_AXES', '3')} "
        f"BUMI_CMD_PACK={os.environ.get('BUMI_CMD_PACK', 'x0z')}"
    )
    if LOCAL_IP:
        log.info(f"DDS will bind {LOCAL_IP} → {','.join(DDS_PEERS)} (set BUMI_LOCAL_IP to override)")
    else:
        log.error("No 192.168.55.x on this PC — connect VONETS WiFi first, then restart")
    log.info("Connecting to robot...")
    bumi = BumiDDS()
    if not bumi.init():
        log.error("DDS init FAILED — server runs HTTP-only")
    else:
        s = bumi.get_state()
        log.info(f"OK! Mode={s['mode']}({s['mode_name']}) Batt={s['battery']}%")

    for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
        if not ip.startswith("127."):
            log.info(f"  📱 Phone: http://{ip}:{args.port}")
    log.info(f"  🖥  PC:    http://localhost:{args.port}")
    log.info(f"  📚 Courseware: http://localhost:{args.port}/courseware")
    log.info("Ctrl+C to stop")

    if _is_frozen():
        import webbrowser
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}")).start()

    try:
        from werkzeug.serving import BaseWSGIServer
        BaseWSGIServer.allow_reuse_address = False
        app.run(host=args.host, port=args.port, debug=False, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        if bumi: bumi.shutdown()


if __name__ == "__main__":
    main()
