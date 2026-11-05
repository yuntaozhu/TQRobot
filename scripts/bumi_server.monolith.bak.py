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

from flask import Flask, request, jsonify, render_template_string, send_from_directory, Response, make_response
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
LOG_RING_MAX = 3000  # in-memory ring for UI /api/log
LOG_EXPORT_MAX_BYTES = 8 * 1024 * 1024  # cap download/copy size
_BOOT_TS = time.time()


def _read_log_file_text(max_bytes: int = LOG_EXPORT_MAX_BYTES) -> tuple[str, dict]:
    """Read current LOG_FILE; if oversized, keep the tail. Returns (text, meta)."""
    meta = {
        "path": LOG_FILE,
        "exists": os.path.isfile(LOG_FILE),
        "bytes": 0,
        "truncated": False,
        "max_bytes": max_bytes,
    }
    if not meta["exists"]:
        return "", meta
    try:
        size = os.path.getsize(LOG_FILE)
        meta["bytes"] = size
        with open(LOG_FILE, "rb") as f:
            if size > max_bytes:
                f.seek(size - max_bytes)
                raw = f.read()
                meta["truncated"] = True
                # drop partial first line
                nl = raw.find(b"\n")
                if nl >= 0:
                    raw = raw[nl + 1 :]
            else:
                raw = f.read()
        text = raw.decode("utf-8", errors="replace")
        return text, meta
    except Exception as e:
        meta["error"] = str(e)
        return "", meta


def _log_bundle_header() -> str:
    """Prefix pasted into copy/download so support sees context."""
    lines = [
        "======== BUMI SERVER LOG BUNDLE ========",
        f"generated={datetime.now().isoformat(timespec='seconds')}",
        f"log_file={LOG_FILE}",
        f"uptime_sec={int(time.time() - _BOOT_TS)}",
        f"python={sys.version.split()[0]} frozen={getattr(sys, 'frozen', False)}",
        f"cwd={os.getcwd()}",
        f"LOCAL_IP={LOCAL_IP}",
    ]
    if bumi:
        try:
            st = bumi.get_state()
            lines.append(
                f"mode={st.get('mode')}({st.get('mode_name')}) batt={st.get('battery')}% "
                f"pose={st.get('pose')} connected={st.get('connected')} frames={st.get('frames')} "
                f"arm_err={st.get('arm_errors')} leg_err={st.get('leg_errors')}"
            )
            lines.append(f"cmd_readers={_cmd_reader_count()}")
        except Exception as e:
            lines.append(f"state_err={e}")
    else:
        lines.append("bumi=None (DDS controller not ready)")
    lines.append("======== LOG BODY ========")
    return "\n".join(lines) + "\n"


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
        # Shared by recover / teach_ready / prepare / switch / falltostand (mode ops).
        self._recover_lock = threading.Lock()
        self._last_force_failed = False
        self._fp = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        self._last_match = ""
        self._add_log(f"LOG_FILE {LOG_FILE}")
        self._add_log(f"python={sys.version.split()[0]} cwd={os.getcwd()}")
        self._add_log(f"LOG_RING_MAX={LOG_RING_MAX} export_cap_bytes={LOG_EXPORT_MAX_BYTES}")
        self._log_network()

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

    def wait_mode_left(self, leave: int, timeout: float = 15.0) -> bool:
        """Wait until mode is no longer `leave` (e.g. leave falltostand 27)."""
        t0 = time.time()
        last = None
        while time.time() - t0 < timeout:
            m = self.mode
            if m != last:
                self._add_log(f"WAIT leave={leave} now={m} t={time.time()-t0:.2f}s")
                last = m
            if m != leave:
                return True
            time.sleep(0.1)
        self._add_log(f"WAIT leave timeout {timeout}s leave={leave} still={self.mode}")
        return False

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
        while time.time() - t0 < timeout:
            last = self._pose_name()
            if last == target:
                self._add_log(f"WAIT_POSE target={target} ok t={time.time()-t0:.2f}s")
                return True
            time.sleep(0.1)
        self._add_log(f"WAIT_POSE target={target} timeout last={last}")
        return False

    def _soft_exit_walk_once(self, pass_label: str = "1", wait_s: float = 6.0) -> bool:
        """One soft attempt: zero-speed WALK + DEFAULT + SWITCH, wait up to wait_s."""
        self._add_log(f"exit_walk: soft pass {pass_label} wait={wait_s:.1f}s")
        self.send(0, 0.0, 0.0, log=True)
        time.sleep(0.25)
        for i in range(8):
            self.send(17, 0.0, 0.0, log=(i == 0 or i == 7))
            time.sleep(0.08)
        self.send(6, 0.0, 0.0, log=True)
        t0 = time.time()
        while time.time() - t0 < wait_s:
            if self.mode in (0, 1):
                return True
            if self.mode != 2:
                return self.mode in (0, 1, 30)
            time.sleep(0.1)
        return self.mode in (0, 1)

    def mode_op_busy(self) -> bool:
        return self._recover_lock.locked()

    def try_mode_op(self, tag: str) -> bool:
        if not self._recover_lock.acquire(blocking=False):
            self._add_log(f"{tag}: 忽略，模式操作忙（recover/就绪/准备进行中）")
            return False
        return True

    def release_mode_op(self) -> None:
        try:
            self._recover_lock.release()
        except RuntimeError:
            pass

    def exit_walk_toward_enable(self, force_disable: bool = False) -> bool:
        """Leave walk(2) without collapsing a standing robot.

        Soft path (default): zero-speed + DEFAULT + try SWITCH (up to 2 passes).
        Hard path (force_disable=True only): START toggle walk→30→0.
        Standing + auto force-disable is forbidden — it drops holding torque and falls.
        """
        self._last_force_failed = False
        self._add_log(
            f"======== EXIT_WALK START force_disable={force_disable} ========"
        )
        self._snapshot("exit_walk_before")
        for i in range(8):
            self.send(17, 0.0, 0.0, log=(i == 0 or i == 7))
            time.sleep(0.08)
        if self.mode != 2:
            self._add_log(f"exit_walk: 已非走路 mode={self.mode}")
            self._add_log("======== EXIT_WALK END ========")
            return self.mode in (0, 1)

        soft_ok = self._soft_exit_walk_once(pass_label="1/2", wait_s=6.0)
        if not soft_ok and self.mode == 2:
            self._add_log("exit_walk: soft 第1次未离开走路，DEFAULT×8 后再 SWITCH")
            soft_ok = self._soft_exit_walk_once(pass_label="2/2", wait_s=8.0)
        self._add_log(
            f"exit_walk: soft后 mode={self.mode}({MODE_NAMES.get(self.mode,'?')}) "
            f"pose={self._pose_name()} soft_ok={soft_ok}"
        )
        if self.mode in (0, 1):
            self._snapshot("exit_walk_after")
            self._add_log(f"======== EXIT_WALK END mode={self.mode} soft_ok ========")
            return True

        if self.mode != 2:
            self._snapshot("exit_walk_after")
            self._add_log(f"======== EXIT_WALK END mode={self.mode} ========")
            return self.mode in (0, 1, 30)

        pose = self._pose_name()
        # Standing: never auto-disable — holding torque loss → fall
        if pose == "standing" and not force_disable:
            self._add_log(
                "exit_walk: 站立中拒绝强制失能(START)。"
                "请双手扶稳后点「扶稳强制回准备」，或关机复位后再使能→准备"
            )
            self._snapshot("exit_walk_after")
            self._add_log("======== EXIT_WALK END mode=2 refused_force ========")
            return False

        if not force_disable and pose != "lying":
            self._add_log(
                f"exit_walk: pose={pose} 非平躺，拒绝强制失能（防摔）"
            )
            self._snapshot("exit_walk_after")
            self._add_log("======== EXIT_WALK END mode=2 refused_force ========")
            return False

        self._add_log(
            f"exit_walk: 走路(2) 强制 START→失能 pose={pose} force={force_disable}"
        )
        self.send(5, 0.0, 0.0, log=True)
        t0 = time.time()
        while time.time() - t0 < 4.0:
            if self.mode != 2:
                break
            time.sleep(0.1)
        self._add_log(f"exit_walk: START后 mode={self.mode}({MODE_NAMES.get(self.mode,'?')})")

        if self.mode == 30:
            self._add_log("exit_walk: 失能→再 START 使能")
            self.send(5, 0.0, 0.0, log=True)
            self.wait_mode(0, 3.0)
        elif self.mode == 2:
            # Force START ignored by firmware — stop soft-spinning; guide power-cycle.
            self._last_force_failed = True
            self._add_log(
                "exit_walk: 强制 START 未离开走路(2) → force_failed。"
                "请关机断电复位清腿错后再使能→准备（勿继续连点）"
            )
            self._snapshot("exit_walk_after")
            self._add_log("======== EXIT_WALK END mode=2 force_failed ========")
            return False

        self._snapshot("exit_walk_after")
        self._add_log(f"======== EXIT_WALK END mode={self.mode} ========")
        return self.mode in (0, 1, 30)

    def recover_after_stand(self, force_disable: bool = False) -> bool:
        """After falltostand: wait leave 27, soft standing, soft-exit walk, prepare.

        Success requires mode==1 AND pose standing. Never auto force-disable while standing.
        Concurrent calls are rejected (recover lock).
        """
        if not self._recover_lock.acquire(blocking=False):
            self._add_log("recover: 忽略连点，上一轮 recover/teach_ready 还在进行")
            return False
        try:
            return self._recover_after_stand_locked(force_disable=force_disable)
        finally:
            self._recover_lock.release()

    def _recover_after_stand_locked(self, force_disable: bool = False) -> bool:
        self._add_log(
            f"======== RECOVER_AFTER_STAND START force_disable={force_disable} ========"
        )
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
                f"leg_err={self._leg_error_count()}/13 ========"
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

        # Hold check: leg faults often collapse within seconds after soft SWITCH
        if ok:
            time.sleep(2.0)
            pose2 = self._pose_name()
            leg_n = self._leg_error_count()
            if pose2 != "standing":
                self._add_log(
                    f"recover: 站立保持失败 2s后 pose={pose2} leg_err={leg_n}/13 → ok=False"
                )
                ok = False
                pose = pose2
            elif leg_n >= 10:
                self._add_log(
                    f"recover: 腿故障过多 leg_err={leg_n}/13，站姿不可靠 → ok=False "
                    "请关机复位清腿错后再录示教"
                )
                ok = False

        self._add_log(
            f"======== RECOVER_AFTER_STAND END ok={ok} mode={self.mode} "
            f"({MODE_NAMES.get(self.mode,'?')}) pose={self._pose_name()} "
            f"leg_err={self._leg_error_count()}/13 ========"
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
        try:
            return self._teach_ready_locked(
                force_disable=force_disable,
                do_stand=do_stand,
                stand_timeout=stand_timeout,
            )
        finally:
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
        pose = self._pose_name()
        leg_n = self._leg_error_count()

        def _pack(
            ok,
            need_stand_up=False,
            need_force=False,
            msg="",
            force_failed=False,
            leg_blocked=False,
        ):
            p = self._pose_name()
            ln = self._leg_error_count()
            gate = (self.mode == 1 and p == "standing" and ln < 10)
            self._add_log(
                f"======== TEACH_READY END ok={ok} mode={self.mode} pose={p} "
                f"need_stand={need_stand_up} need_force={need_force} "
                f"force_failed={force_failed} leg_blocked={leg_blocked} "
                f"leg={ln}/13 gate={gate} ========"
            )
            return {
                "ok": ok,
                "need_stand_up": need_stand_up,
                "need_force_disable": need_force,
                "force_failed": force_failed,
                "leg_blocked": leg_blocked,
                "busy": False,
                "mode": self.mode,
                "mode_name": MODE_NAMES.get(self.mode, "?"),
                "pose": p,
                "leg_errors": ln,
                "msg": msg,
                "teach_gate_ok": gate,
            }

        # Hard stop: leg faults make stand/teach unsafe — do not loop falltostand.
        if leg_n >= 10:
            return _pack(
                False,
                leg_blocked=True,
                msg=(
                    f"腿故障 {leg_n}/13。请先关机断电复位清腿错，"
                    "确认腿错<10 后再使能→起身→示教（勿反复点就绪）"
                ),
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
                self._add_log("teach_ready: 平躺→发 falltostand(零速)")
                self.send(12, 0.0, 0.0, log=True)
                # Wait for progress
                t0 = time.time()
                saw27 = False
                while time.time() - t0 < stand_timeout:
                    if self.mode == 27:
                        saw27 = True
                    pose_now = self._pose_name()
                    if saw27 and self.mode != 27 and pose_now == "standing":
                        break
                    if self.mode == 2 and pose_now == "standing":
                        break
                    if self.mode == 1 and pose_now == "standing":
                        break
                    time.sleep(0.4)
                if self._pose_name() != "standing":
                    return _pack(
                        False,
                        need_stand_up=True,
                        msg="起身未站稳，请主页再点起身或检查腿错",
                    )

        # Soft (or force) recover into prepare+standing
        ok = self._recover_after_stand_locked(force_disable=force_disable)
        pose = self._pose_name()
        leg_n = self._leg_error_count()
        force_failed = bool(force_disable and self._last_force_failed)

        if ok:
            return _pack(True, msg="已回准备(1)+站立，可开始示教")

        if force_failed:
            return _pack(
                False,
                force_failed=True,
                msg="扶稳强制失败：固件仍卡在走路(2)。请关机断电复位，勿继续连点",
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

    def _leg_error_count(self) -> int:
        leg_ids = list(range(4, 10)) + list(range(14, 21))
        with self._lock:
            return sum(1 for i in leg_ids if self.motors.get(i, {}).get("error", 0) != 0)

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

    def _prepare_body(self, force_disable: bool = False) -> bool:
        if self.mode == 27:
            self._add_log("准备: 仍在倒地起身(27)，先等待结束")
            self.wait_mode_left(27, 20.0)
        if self.mode == 2:
            self._add_log("准备: 当前走路(2)，先退出走路")
            left = self.exit_walk_toward_enable(force_disable=force_disable)
            if self.mode == 2:
                self._add_log(
                    f"准备: 仍在走路(2) left={left} force_failed={self._last_force_failed}，"
                    "无法 SWITCH，请扶稳强制或复位"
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
            a = list(self.accel)
            pose = "lying" if abs(a[0]) > 5 else ("standing" if abs(a[2]) > 5 else "transitional")
            teach_gate_ok = (
                self.mode == 1 and pose == "standing" and leg_errs < 10
            )
            reset_hint = ""
            if leg_errs >= 10:
                reset_hint = "腿故障过多：请关机断电复位清腿错后再录/起身"
            elif self._last_force_failed:
                reset_hint = "强制退出走路失败：请关机断电复位"
            cmd_readers = 0
            if self.cw:
                try:
                    cmd_readers = int(
                        self.cw.get_publication_matched_status().current_count
                    )
                except Exception:
                    cmd_readers = -1
            return {
                "mode": self.mode, "mode_name": MODE_NAMES.get(self.mode, "?"),
                "battery": self.battery, "battery_temp": self.battery_temp,
                "accel": self.accel, "gyro": self.gyro, "quat": self.quat,
                "pose": pose,
                "arm_errors": arm_errs, "leg_errors": leg_errs,
                "connected": self.connected, "timestamp": self.timestamp,
                "frames": self.frames, "log_file": LOG_FILE,
                "cmd_axes": cmd_axes_len(),
                "cmd_profile": "legacy-2axis" if cmd_axes_len() == 2 else "sdk-3.1.0-3axis",
                "mode_op_busy": self._recover_lock.locked(),
                "force_failed": self._last_force_failed,
                "leg_blocked": leg_errs >= 10,
                "teach_gate_ok": teach_gate_ok,
                "reset_hint": reset_hint,
                "cmd_readers": cmd_readers,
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


_HTTP_LOG_SKIP = {
    "/api/state", "/api/log", "/api/log/full", "/api/log/download",
    "/api/robot_speak/status", "/api/diag",
}


@app.after_request
def _cors_headers(resp):
    # Track non-poll HTTP for support dumps (skip high-frequency polls)
    try:
        path = request.path or ""
        if (
            bumi
            and path.startswith("/api/")
            and path not in _HTTP_LOG_SKIP
            and request.method != "OPTIONS"
        ):
            bumi._add_log(f"HTTP {request.method} {path} → {resp.status_code}")
    except Exception:
        pass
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
    if not bumi:
        return jsonify({"ok": False, "entries": [], "log_file": LOG_FILE})
    # Backward compatible: still accept array consumers; prefer object with meta
    entries = [{"t": t, "msg": m} for t, m in bumi.log[-500:]]
    if request.args.get("raw") == "1":
        return jsonify(entries)
    return jsonify({
        "ok": True,
        "entries": entries,
        "count": len(entries),
        "ring_max": LOG_RING_MAX,
        "log_file": LOG_FILE,
        "uptime_sec": int(time.time() - _BOOT_TS),
    })


@app.route("/api/log/full")
def api_log_full():
    """Full runtime log for one-click copy (file + header)."""
    text, meta = _read_log_file_text()
    header = _log_bundle_header()
    if not text and bumi:
        # Fallback to memory ring if file unreadable
        with bumi._lock:
            text = "\n".join(f"[{t}] {m}" for t, m in bumi.log)
        meta["source"] = "memory"
    else:
        meta["source"] = "file"
    body = header + text
    if bumi:
        bumi._add_log(
            f"SYS export full log bytes={len(body.encode('utf-8'))} "
            f"truncated={meta.get('truncated')} source={meta.get('source')}"
        )
    return jsonify({
        "ok": True,
        "text": body,
        "chars": len(body),
        "meta": meta,
        "log_file": LOG_FILE,
    })


@app.route("/api/log/download")
def api_log_download():
    """Download current session log as .txt attachment."""
    from flask import Response
    text, meta = _read_log_file_text()
    header = _log_bundle_header()
    if not text and bumi:
        with bumi._lock:
            text = "\n".join(f"[{t}] {m}" for t, m in bumi.log)
    body = header + text
    if bumi:
        bumi._add_log(f"SYS download log bytes={len(body.encode('utf-8'))} truncated={meta.get('truncated')}")
    name = os.path.basename(LOG_FILE) or "bumi_server.log"
    if not name.endswith(".log"):
        name += ".log"
    return Response(
        body,
        mimetype="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "X-Bumi-Log-Bytes": str(meta.get("bytes", 0)),
            "X-Bumi-Log-Truncated": "1" if meta.get("truncated") else "0",
        },
    )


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
        return jsonify({"ok": False, "log_file": LOG_FILE})
    try:
        log_bytes = os.path.getsize(LOG_FILE) if os.path.isfile(LOG_FILE) else 0
    except Exception:
        log_bytes = 0
    return jsonify({
        "ok": True,
        "log_file": LOG_FILE,
        "log_bytes": log_bytes,
        "log_ring": len(bumi.log),
        "log_ring_max": LOG_RING_MAX,
        "uptime_sec": int(time.time() - _BOOT_TS),
        "capabilities": {
            "jog": True,
            "api_jog": True,
            "log_full": True,
            "log_download": True,
        },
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


# System / posture actions ignore joystick (起身带速度会容易起身结束后进走路态).
ZERO_AXES = {5, 6, 8, 12, 13, 17}  # start, switch, saveteach, falltostand, standtofall, default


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
    """Hold-to-walk repeater.

    Official move loops stream axes with DEFAULT after walk mode is active;
    WALK is only used to enter mode when needed. Repeating WALK every tick can
    starve forward gait on some firmwares while yaw still looks fine.
    """
    global _jog_thread
    _jog_halt()
    _jog_stop.clear()
    pack = os.environ.get("BUMI_CMD_PACK", "hy0")
    wire = pack_cmd_axes(ver, hor)

    def loop():
        n = 0
        while not _jog_stop.is_set():
            if bumi and bumi.cw:
                mode = int(getattr(bumi, "mode", -1) or -1)
                # Enter walk once if not already in mode 2; then stream DEFAULT+axes.
                action = 0 if (n == 0 and mode != 2) else 17
                bumi.send(action, ver=ver, hor=hor, log=(n < 2))
            n += 1
            if _jog_stop.wait(0.05):
                break

    with _jog_lock:
        _jog_thread = threading.Thread(target=loop, name="walk-jog", daemon=True)
        _jog_thread.start()
    if bumi:
        bumi._add_log(
            f"JOG walk start ver={ver:.2f} hor={hor:.2f} "
            f"pack={pack} wire_axes={wire}"
        )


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
    pack = os.environ.get("BUMI_CMD_PACK", "hy0")
    wire = pack_cmd_axes(ver, hor)
    _jog_start(ver, hor)
    return jsonify({
        "ok": True,
        "action": "walk",
        "id": 0,
        "ver": ver,
        "hor": hor,
        "mode": bumi.mode,
        "pack": pack,
        "wire_axes": wire,
    })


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

    # Safety gate for teach/stand-up only. playteach stays open for tanqiBot class.
    # 7=startteach, 12=falltostand — refuse when legs heavily faulted.
    if action_id in (7, 12):
        leg_n = bumi._leg_error_count()
        if leg_n >= 10:
            bumi._add_log(
                f"{action_name}: 拒绝 leg_err={leg_n}/13（请先复位，勿反复起身/开录）"
            )
            return jsonify({
                "ok": False,
                "action": action_name,
                "id": action_id,
                "leg_blocked": True,
                "leg_errors": leg_n,
                "mode": bumi.mode,
                "mode_name": MODE_NAMES.get(bumi.mode, "?"),
                "msg": (
                    f"腿故障 {leg_n}/13。请先关机断电复位清腿错，"
                    "再起身/开始示教（上课 playteach 不受此拦截）"
                ),
            })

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
        return jsonify({
            "ok": ok,
            "action": "switch",
            "id": 6,
            "mode": bumi.mode,
            "mode_name": MODE_NAMES.get(bumi.mode, "?"),
            "busy": (not ok and bumi.mode_op_busy()),
            "force_failed": bumi._last_force_failed,
            "msg": (
                "模式操作忙，请稍候"
                if (not ok and bumi.mode_op_busy())
                else (
                    "强制失败，请关机复位"
                    if bumi._last_force_failed
                    else ("已请求准备" if ok else "未能进入准备")
                )
            ),
        })

    # 起身/躺下：与 recover 互斥，避免叠指令；强制零速度
    if action_id in (12, 13):
        if bumi.mode_op_busy():
            bumi._add_log(f"{action_name}: 拒绝，模式操作忙")
            return jsonify({
                "ok": False,
                "action": action_name,
                "id": action_id,
                "busy": True,
                "mode": bumi.mode,
                "mode_name": MODE_NAMES.get(bumi.mode, "?"),
                "msg": "回准备/就绪进行中，请稍候再点起身/躺下",
            })
        ver, hor = 0.0, 0.0
        bumi._add_log(f"{action_name}: force ver=0 hor=0 (ignore slider)")

    ok = bumi.send(action_id, ver=ver, hor=hor, data_idx=idx)
    return jsonify({
        "ok": ok,
        "action": action_name,
        "id": action_id,
        "mode": bumi.mode,
        "mode_name": MODE_NAMES.get(bumi.mode, "?"),
        "ver": ver,
        "hor": hor,
    })


@app.route("/api/recover_prepare", methods=["POST"])
def api_recover_prepare():
    """After falltostand (or stuck in walk): soft-exit walk → prepare.

    Body: { "force_disable": true } — only when human is supporting the robot;
    standing + auto START→失能 will collapse the robot.
    """
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    ready, err = _dds_cmd_ready()
    if not ready:
        return err
    _jog_halt()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force_disable") or data.get("force"))
    if bumi.mode_op_busy():
        return jsonify({
            "ok": False,
            "action": "recover_prepare",
            "mode": bumi.mode,
            "mode_name": MODE_NAMES.get(bumi.mode, "?"),
            "pose": bumi._pose_name(),
            "leg_errors": bumi._leg_error_count(),
            "force_disable": force,
            "need_force_disable": False,
            "force_failed": False,
            "leg_blocked": False,
            "busy": True,
            "msg": "模式操作进行中，请稍候再点回准备",
        })
    leg_n_before = bumi._leg_error_count()
    if leg_n_before >= 10:
        bumi._add_log(f"recover_prepare: 拒绝 leg_err={leg_n_before}/13，请先复位清腿错")
        return jsonify({
            "ok": False,
            "action": "recover_prepare",
            "mode": bumi.mode,
            "mode_name": MODE_NAMES.get(bumi.mode, "?"),
            "pose": bumi._pose_name(),
            "leg_errors": leg_n_before,
            "force_disable": force,
            "need_force_disable": False,
            "force_failed": False,
            "leg_blocked": True,
            "busy": False,
            "msg": (
                f"腿故障 {leg_n_before}/13。请先关机断电复位清腿错，"
                "再起身/回准备（勿反复点）"
            ),
        })
    ok = bumi.recover_after_stand(force_disable=force)
    pose = bumi._pose_name()
    leg_n = bumi._leg_error_count()
    force_failed = bool(force and bumi._last_force_failed)
    need_force = (
        not ok and bumi.mode == 2 and pose == "standing" and not force and not force_failed
    )
    if ok:
        msg = "已回准备(1)+站立，可录示教"
    elif force_failed:
        msg = "扶稳强制失败：固件仍卡走路(2)。请关机断电复位，勿继续连点"
    elif leg_n >= 10:
        msg = f"腿故障 {leg_n}/13，站不住。请关机复位清腿错后再起身/录示教"
    elif need_force:
        msg = "站立但卡在走路(2)。请双手扶稳后点「扶稳强制回准备」，或关机复位"
    elif pose != "standing":
        msg = f"姿态={pose}，请先起身站稳再回准备"
    else:
        msg = "未能回到准备，请关机复位后再使能→准备"
    return jsonify({
        "ok": ok,
        "action": "recover_prepare",
        "mode": bumi.mode,
        "mode_name": MODE_NAMES.get(bumi.mode, "?"),
        "pose": pose,
        "leg_errors": leg_n,
        "force_disable": force,
        "need_force_disable": need_force,
        "force_failed": force_failed,
        "leg_blocked": leg_n >= 10,
        "busy": False,
        "msg": msg,
    })


@app.route("/api/teach_ready", methods=["POST"])
def api_teach_ready():
    """Enter teach-ready state: prepare(1) + standing.

    Body:
      force_disable: bool — human-supported hard exit from walk
      do_stand: bool — if lying, send falltostand then recover
    """
    if not bumi or not bumi.cw:
        return jsonify({"ok": False, "error": "DDS not connected", "dds_unmatched": True}), 503
    ready, err = _dds_cmd_ready()
    if not ready:
        return err
    _jog_halt()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force_disable") or data.get("force"))
    do_stand = bool(data.get("do_stand") or data.get("stand"))
    result = bumi.teach_ready(force_disable=force, do_stand=do_stand)
    result["action"] = "teach_ready"
    result["force_disable"] = force
    result["do_stand"] = do_stand
    return jsonify(result)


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
.btn:disabled{opacity:.4;cursor:not-allowed;filter:none;pointer-events:none}
.btn.danger{border-color:#e6510080;background:#1a1210}
.btn.walk{border-color:#1976d280;background:#0d1a2a}
.btn.system{border-color:#555;background:#1a1a1a}
.btn.preset{border-color:#7b1fa280;background:#1a1020}
.btn.teach{border-color:#00838f80;background:#102020}
.teach-box{background:var(--card);border:1px solid #00838f55;border-radius:12px;padding:10px;margin-top:6px}
.teach-row{display:flex;gap:8px;align-items:center;margin:6px 0;flex-wrap:wrap}
.teach-row label{color:var(--dim);font-size:12px;min-width:52px}
.teach-row select,.teach-row input[type=number]{flex:1;min-width:140px;background:#0d1520;border:1px solid var(--border);
  border-radius:8px;padding:8px 10px;color:var(--text);font-size:14px}
.teach-hint{font-size:11px;color:var(--dim);line-height:1.45;margin:4px 0 8px}
.teach-hint b{color:#4dd0e1}
.teach-cur{font-size:13px;color:#4dd0e1;font-weight:600;margin:4px 0 8px}
.teach-lib{max-height:280px;overflow-y:auto;margin-top:8px;border:1px solid var(--border);border-radius:10px}
.teach-item{display:flex;align-items:center;gap:6px;padding:8px 10px;border-bottom:1px solid #1a1a2e;font-size:12px}
.teach-item:last-child{border-bottom:none}
.teach-item .idx{color:#4dd0e1;font-weight:700;min-width:28px}
.teach-item .nm{flex:1;color:var(--text)}
.teach-item .st{font-size:10px;color:var(--dim);min-width:48px}
.teach-item .st.ok{color:#81c784}
.teach-item .st.saved{color:#ffd54f}
.teach-item button{background:#102028;border:1px solid #00838f66;border-radius:8px;color:var(--text);
  padding:4px 8px;font-size:11px;cursor:pointer}
.teach-item button:active{filter:brightness(1.2)}
.teach-item.active{background:#0a2030}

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
<div id="modeBusyBanner" style="display:none;margin:0 0 8px;padding:10px 12px;border-radius:10px;background:#3e2723;border:1px solid #ff980088;color:#ffe0b2;font-size:13px;font-weight:700">模式操作进行中（回准备/就绪）…请稍候，勿连点准备/起身</div>
<div class="conn-bar" id="conn-bar">
  <div class="conn-dot off" id="conn-dot"></div>
  <div class="conn-info">
    <div class="ci-title" id="conn-title">搜索机器人...</div>
    <div class="ci-sub" id="conn-sub">等待 DDS 连接</div>
  </div>
  <div class="conn-time" id="conn-time">--:--:--</div>
</div>

<a class="teach-banner" href="/teach" target="_blank" rel="noopener"
  onclick="window.open('/teach','bumi_teach','noopener,noreferrer,width=980,height=920');return false;"
  style="display:block;margin:0 0 10px;padding:14px 16px;border-radius:14px;text-decoration:none;
  background:linear-gradient(135deg,#004d40,#006064);border:1px solid #4dd0e1;color:#e0f7fa">
  <div style="font-size:15px;font-weight:800">🎬 示教工作台 → 新窗口打开（本页继续看状态）</div>
  <div style="font-size:11px;opacity:.9;margin-top:4px">按 PPT 逐条录制 · 主窗口保留 Mode/姿态/电量，勿关掉本页</div>
</a>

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
    <button class="btn system" data-mode-op="1" onclick="send('switch',0,0)"><span class="ic">🔧</span><span class="nm">准备</span></button>
    <button class="btn system" data-mode-op="1" onclick="recoverPrepare(false)" style="grid-column:1/-1"><span class="ic">♻️</span><span class="nm">软回准备（不强制失能）</span></button>
    <button class="btn danger" data-mode-op="1" onclick="recoverPrepare(true)" style="grid-column:1/-1"><span class="ic">🛟</span><span class="nm">扶稳强制回准备</span></button>
    <button class="btn system" onclick="send('default',0,0)" style="grid-column:1/-1"><span class="ic">🛑</span><span class="nm">停止</span></button>
  </div>
</div>

<!-- Motion -->
<div class="sec">
  <div class="sec-t">🏃 运动 <span class="badge">⚠️需确认</span></div>
  <div class="btns">
    <button class="btn walk" onclick="sendCaution('walk')"><span class="ic">🚶</span><span class="nm">走路</span></button>
    <button class="btn walk" onclick="sendCaution('run')"><span class="ic">🏃</span><span class="nm">跑步</span></button>
    <button class="btn danger" data-mode-op="1" onclick="sendCaution('falltostand')"><span class="ic">🦵</span><span class="nm">起身</span></button>
    <button class="btn danger" data-mode-op="1" onclick="sendCaution('standtofall')"><span class="ic">🛌</span><span class="nm">躺下</span></button>
    <button class="btn system" data-mode-op="1" onclick="recoverPrepare(false)" style="grid-column:1/-1"><span class="ic">🧍</span><span class="nm">站立准备 / 示教就绪</span></button>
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

<!-- Teach CTA: full workbench is /teach -->
<div class="sec">
  <div class="sec-t">📹 示教 <span class="badge">请用工作台</span></div>
  <div class="teach-box">
    <div class="teach-hint">示教在<strong>独立窗口</strong>打开；本页继续显示 Mode/姿态。仅准备(1)且站立时可录播。</div>
    <a class="btn teach" href="/teach" target="_blank" rel="noopener"
      onclick="window.open('/teach','bumi_teach','noopener,noreferrer,width=980,height=920');return false;"
      style="text-decoration:none;padding:16px">
      <span class="ic">🎬</span><span class="nm">新窗口打开示教工作台</span>
    </a>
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
<div class="log-bar" style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin:8px 0 4px">
  <button class="btn system" type="button" onclick="copyAllLogs()" style="flex:1;min-width:140px">
    <span class="ic">📋</span><span class="nm">复制全部日志</span>
  </button>
  <button class="btn system" type="button" onclick="downloadAllLogs()" style="flex:1;min-width:140px">
    <span class="ic">⬇️</span><span class="nm">下载全部日志</span>
  </button>
</div>
<div class="log" id="log"></div>
<div class="foot">日志: logs/bumi_server_*.log ·
  <a href="/api/log/download" style="color:#4fc3f7">下载</a> ·
  <a href="/api/diag" style="color:#4fc3f7">/api/diag</a>
  <span id="log-meta" style="color:var(--dim)"></span>
</div>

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
let lastMode=-1, lastConnState='unknown', pollFails=0, modeOpBusy=false;
function fmt(v,d){return v!=null?Number(v).toFixed(d):'--'}
function getV(){return parseFloat(document.getElementById('ver').value)||0}
function getH(){return parseFloat(document.getElementById('hor').value)||0}
function applyModeOpBusy(busy){
  modeOpBusy=!!busy;
  document.querySelectorAll('[data-mode-op]').forEach(function(el){
    el.disabled=modeOpBusy;
  });
  var b=document.getElementById('modeBusyBanner');
  if(b) b.style.display=modeOpBusy?'block':'none';
}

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

/* ── Scheme D teach library (index slots) ── */
const TEACH_SLOTS=[
  {index:1,name:"举手"},{index:2,name:"请起立"},{index:3,name:"请上前来"},
  {index:4,name:"停止"},{index:5,name:"我不知道"},{index:6,name:"拥抱"},
  {index:7,name:"碰拳"},{index:8,name:"抱起物品"},{index:9,name:"向你保证"},
  {index:10,name:"请看左边"},{index:11,name:"小手背后"},{index:12,name:"大家好再见"},
  {index:13,name:"自我介绍"},{index:14,name:"你真棒"},{index:15,name:"请来这里"},
  {index:16,name:"请看右边"},{index:17,name:"鼓掌"},{index:18,name:"不可以错误"},
  {index:19,name:"请看这里"},{index:20,name:"听声音"},{index:21,name:"请安静坐下"},
  {index:22,name:"双手交叉胸前"},{index:23,name:"双手外展"},{index:24,name:"单手加油"},
  {index:25,name:"摸脑袋"},{index:26,name:"双手叠放身前"},{index:27,name:"指向老师"},
  {index:28,name:"双手捂眼"},{index:29,name:"单手禁止摆手"},{index:30,name:"认真观察委屈"},
  {index:31,name:"双手加油"}
];
const TEACH_STATUS_KEY="bumi_teach_status_v1";
function loadTeachStatus(){
  try{return JSON.parse(localStorage.getItem(TEACH_STATUS_KEY)||"{}")}catch(e){return {}}
}
function saveTeachStatus(m){localStorage.setItem(TEACH_STATUS_KEY,JSON.stringify(m||{}))}
function slotMeta(i){return TEACH_SLOTS.find(s=>s.index===i)||{index:i,name:"槽"+i}}
function getTeachIndex(){
  let el=document.getElementById("teach-slot");
  return el?parseInt(el.value,10)||1:1;
}
function onTeachSlotChange(){
  let i=getTeachIndex(),m=slotMeta(i);
  document.getElementById("teach-cur").textContent="当前：#"+i+" · "+m.name+"（保存/播放都进此槽）";
  renderTeachLib();
}
function initTeachUI(){
  let sel=document.getElementById("teach-slot");
  if(!sel)return;
  sel.innerHTML=TEACH_SLOTS.map(s=>'<option value="'+s.index+'">#'+String(s.index).padStart(2,"0")+" · "+s.name+"</option>").join("");
  sel.value="11";
  onTeachSlotChange();
}
function renderTeachLib(){
  let box=document.getElementById("teach-lib");
  if(!box)return;
  let st=loadTeachStatus(),cur=getTeachIndex();
  box.innerHTML=TEACH_SLOTS.map(s=>{
    let s0=st[s.index]||{};
    let label=s0.passed?"已通过":(s0.played?"已试播":(s0.saved?"已保存":"未录"));
    let cls=s0.passed?"ok":(s0.saved||s0.played?"saved":"");
    let active=s.index===cur?" active":"";
    return '<div class="teach-item'+active+'"><span class="idx">'+String(s.index).padStart(2,"0")+'</span>'
      +'<span class="nm">'+s.name+'</span><span class="st '+cls+'">'+label+'</span>'
      +'<button onclick="selectTeachSlot('+s.index+')">选中</button>'
      +'<button onclick="playTeachIndex('+s.index+')">播放</button></div>';
  }).join("");
}
function selectTeachSlot(i){
  document.getElementById("teach-slot").value=String(i);
  onTeachSlotChange();
}
function markStatus(i,patch){
  let st=loadTeachStatus();
  st[i]=Object.assign({},st[i]||{},patch,{updatedAt:new Date().toISOString()});
  saveTeachStatus(st);renderTeachLib();
}
async function send(action,ver,hor,index){
  ver=ver??getV();hor=hor??getH();
  let body={action:action,ver:ver,hor:hor};
  if(index!==undefined&&index!==null) body.index=index;
  try{
    let r=await fetch('/api/cmd',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body)})
    let d=await r.json()
    let extra=(index!==undefined&&index!==null)?(" index="+index):"";
    let tip=d.msg?(" · "+d.msg):(d.error?(" · "+d.error):"");
    addLog((d.ok?"✓ ":"✗ ")+action+extra+(d.mode!=null?(" mode="+d.mode):"")+tip,d.ok?"#4caf50":"#f44336");
    if(!d.ok && d.leg_blocked) addLog("请先关机复位清腿错，勿反复起身/开录","#f44336");
    if(!d.ok && d.dds_unmatched) addLog("链路断开：只开一个 BumiServer / 检查 VONETS","#ffb74d");
    if(!d.ok) console.warn(d.error||d.msg)
    return d
  }catch(e){addLog("✗ "+action+" "+e,"#f44336");console.error(e);return {ok:false}}
}
async function recoverPrepare(force){
  force=!!force;
  if(modeOpBusy){addLog("模式操作进行中，请稍候","#ffb74d");return}
  if(force){
    document.getElementById('modal-msg').textContent='扶稳强制回准备\n⚠️ 双手扶住机身！短时失能会摔倒。';
    document.getElementById('modal-go').onclick=async function(){
      closeModal();
      await doTeachReadyHome({force:true});
    };
    document.getElementById('modal').classList.add('on');
    return;
  }
  let d=await doTeachReadyHome({});
  if(d&&d.leg_blocked){
    addLog("腿错过高：请先关机复位清腿错，勿反复点","#f44336");
    return;
  }
  if(d&&d.force_failed){
    addLog("强制失败：请关机断电复位，勿继续连点","#f44336");
    return;
  }
  if(d&&d.need_force_disable){
    const go=await homeCautionAsync('软切失败：站立但走路(2)\n⚠️ 请双手扶住机身！确认后短时失能再回准备。');
    if(go){
      d=await doTeachReadyHome({force:true});
      if(d&&d.force_failed) addLog("强制失败：请关机断电复位","#f44336");
    }
  }
}
async function doRecoverPrepare(force){
  return doTeachReadyHome({force:!!force});
}
async function doTeachReadyHome(opts){
  opts=opts||{};
  const force=!!opts.force, doStand=!!opts.doStand;
  applyModeOpBusy(true);
  addLog((force?"扶稳强制":(doStand?"起身+":"软"))+"示教就绪…","#4dd0e1");
  try{
    const r=await fetch('/api/teach_ready',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({force_disable:force,do_stand:doStand})});
    const d=await r.json();
    addLog((d.ok?"✓ ":"✗ ")+"teach_ready mode="+d.mode+" pose="+(d.pose||"?")+(d.msg?(" · "+d.msg):""),d.ok?"#4caf50":"#f44336");
    return d;
  }catch(e){addLog("✗ teach_ready "+e,"#f44336");return {ok:false}}
  finally{
    try{
      const s=await fetchState();
      applyModeOpBusy(!!(s&&s.mode_op_busy));
    }catch(_e){applyModeOpBusy(false)}
  }
}
function homeCautionAsync(msg){
  return new Promise(function(resolve){
    document.getElementById('modal-msg').textContent=msg;
    document.getElementById('modal-go').onclick=function(){closeModal();resolve(true)};
    const no=document.querySelector('#modal .no')||document.getElementById('modal-cancel');
    if(no) no.onclick=function(){closeModal();resolve(false)};
    document.getElementById('modal').classList.add('on');
  });
}
function sleepMs(ms){return new Promise(r=>setTimeout(r,ms))}
async function fetchState(){
  try{
    const r=await fetch('/api/state',{cache:'no-store'});
    return await r.json();
  }catch(e){return null}
}
async function waitStandReady(maxSec){
  // Wait until falltostand has really progressed: saw 27, or already walk(2)+standing.
  // Do NOT treat mode=1+lying as success (that was the early-recover bug).
  addLog("起身已发送：等待进入倒地起身(27)或站稳走路(2)…","#4dd0e1");
  let saw27=false;
  const n=Math.max(10, Math.floor((maxSec||90)*2));
  for(let i=0;i<n;i++){
    await sleepMs(500);
    const s=await fetchState();
    if(!s) continue;
    const m=s.mode;
    const pose=s.pose||"";
    if(i%2===0||m===27||m===2){
      addLog("起身监视 t+"+((i+1)*0.5)+"s mode="+m+(s.mode_name?("("+s.mode_name+")"):"")+" pose="+pose,"#90caf9");
    }
    if(m===27) saw27=true;
    if(saw27 && m!==27){
      // left 27 — wait standing briefly
      if(pose==="standing" || m===2 || m===1){
        if(pose!=="standing"){
          addLog("已离开27，再等站稳…","#90caf9");
          for(let j=0;j<20;j++){
            await sleepMs(500);
            const s2=await fetchState();
            if(s2&&s2.pose==="standing"){addLog("已站稳 mode="+s2.mode,"#81c784");return s2;}
          }
        }
        return s;
      }
    }
    // Firmware sometimes skips reporting 27 in our poll window but lands on walk standing
    if(m===2 && pose==="standing"){
      addLog("已在走路(2)+站立，准备软回准备","#81c784");
      return s;
    }
    // Only accept prepare+standing (already good for teach)
    if(m===1 && pose==="standing"){
      addLog("已在准备(1)+站立","#81c784");
      return s;
    }
  }
  addLog("起身监视超时，将仍尝试软回准备","#ffb74d");
  return await fetchState();
}
async function afterStandRecover(){
  await waitStandReady(90);
  let d=await doTeachReadyHome({});
  if(d&&d.busy){
    addLog("回准备忙线，2s 后再试…","#ffb74d");
    await sleepMs(2000);
    d=await doTeachReadyHome({});
  }
  if(d&&d.leg_blocked){
    addLog("腿错过高：请关机复位清腿错后再示教","#f44336");
    return;
  }
  if(d&&d.force_failed){
    addLog("强制失败：请关机断电复位，勿连点","#f44336");
    return;
  }
  if(d&&!d.ok&&d.need_force_disable){
    addLog("软切失败：请双手扶稳，确认后强制回准备","#ffb74d");
    const go=await homeCautionAsync("软切失败：站立但走路(2)\n⚠️ 请双手扶住机身！确认后短时失能再回准备。");
    if(go){
      d=await doTeachReadyHome({force:true});
      if(d&&d.force_failed) addLog("强制失败：请关机断电复位","#f44336");
    }
  }else if(d&&!d.ok){
    const s=await fetchState();
    const m=s&&s.mode, pose=s&&s.pose;
    if(pose==="lying"||m===27){
      addLog("起身尚未完成，继续监视后重试…","#ffb74d");
      await waitStandReady(60);
      d=await doTeachReadyHome({});
    }
  }
  if(d&&d.ok){
    addLog("起身流程完成：准备(1)+站立，可去示教 /teach","#81c784");
  }else if(d&&(d.need_force_disable||d.mode===2)){
    addLog("提示：运动区「站立准备」或「扶稳强制回准备」","#ffb74d");
  }else{
    addLog("未能自动回准备，请检查腿错/再点「站立准备」","#f44336");
  }
}
function sendCaution(action){
  if(modeOpBusy && (action==="falltostand"||action==="standtofall"||action==="walk"||action==="run")){
    addLog("模式操作进行中，请稍候再点 "+action,"#ffb74d");
    return;
  }
  let i=getTeachIndex(),m=slotMeta(i);
  let info={"walk":"走路 🚶 将移动","run":"跑步 🏃 速度较快",
    "falltostand":"起身 🦵\n⚠️ 零速度起身；站稳后自动软回准备(1)，以便示教","standtofall":"躺下 🛌\n⚠️ 机器人将躺下!",
    "swing":"挥手 👋","shake":"握手 🤝","cheer":"欢呼 🎉",
    "tear":"擦眼泪 😢","dance":"舞蹈1 💃","dance1":"舞蹈2 🕺",
    "dance2":"舞蹈3 💃",
    "startteach":"开始录制示教 🎬\n当前槽 #"+i+" "+m.name+"\n录完后请点「保存到当前槽」",
    "playteach":"播放示教 ▶️\n槽 #"+i+" "+m.name}
  let msg=info[action]||action
  document.getElementById('modal-msg').textContent=msg
  document.getElementById('modal-go').onclick=function(){
    closeModal();
    if(action==="playteach") playTeachSlot();
    else if(action==="falltostand"){
      send("falltostand",0,0).then(function(d){
        if(d&&d.busy){addLog("起身被拒：模式操作忙","#ffb74d");return}
        if(d&&d.ok) afterStandRecover();
      });
    }else if(action==="standtofall") send("standtofall",0,0);
    else send(action);
  }
  document.getElementById('modal').classList.add('on')
}
function closeModal(){document.getElementById('modal').classList.remove('on')}
async function saveTeachSlot(){
  let i=getTeachIndex(),m=slotMeta(i);
  let d=await send("saveteach",0,0,i);
  if(d&&d.ok){markStatus(i,{saved:true});addLog("已保存示教 → #"+i+" "+m.name,"#4dd0e1")}
}
async function playTeachSlot(){return playTeachIndex(getTeachIndex())}
async function playTeachIndex(i){
  selectTeachSlot(i);
  let m=slotMeta(i);
  let d=await send("playteach",0.3,0,i);
  if(d&&d.ok){markStatus(i,{played:true});addLog("播放示教 → #"+i+" "+m.name,"#4dd0e1")}
}
function markTeachPassed(){
  let i=getTeachIndex(),m=slotMeta(i);
  markStatus(i,{saved:true,played:true,passed:true});
  addLog("标记通过 → #"+i+" "+m.name,"#81c784");
}
function exportTeachRegistry(){
  let st=loadTeachStatus();
  let rows=TEACH_SLOTS.map(s=>({
    index:s.index,name:s.name,
    saved:Boolean(st[s.index]&&st[s.index].saved),
    played:Boolean(st[s.index]&&st[s.index].played),
    passed:Boolean(st[s.index]&&st[s.index].passed),
    updatedAt:(st[s.index]&&st[s.index].updatedAt)||null
  }));
  let blob=new Blob([JSON.stringify({version:1,robot:"bumi",slots:rows},null,2)],{type:"application/json"});
  let a=document.createElement("a");
  a.href=URL.createObjectURL(blob);
  a.download="teach-registry-"+new Date().toISOString().slice(0,10)+".json";
  a.click();
  URL.revokeObjectURL(a.href);
  addLog("已导出示教对照表 JSON","#4dd0e1");
}
initTeachUI();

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
    applyModeOpBusy(!!s.mode_op_busy);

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
    let r=await fetch('/api/log'),d=await r.json()
    let es=Array.isArray(d)?d:(d.entries||[])
    if(!es.length)return
    let meta=document.getElementById('log-meta')
    if(meta&&!Array.isArray(d)){
      meta.textContent=' · 内存'+(d.count||es.length)+'/'+(d.ring_max||'?')+' · 运行'+(d.uptime_sec||0)+'s'
    }
    let l=document.getElementById('log'),html=''
    for(let e of es.slice(-120)){
      let c='#666'
      if(e.msg.startsWith('>>>')) c='var(--orange)'
      if(e.msg.startsWith('💬')||e.msg.startsWith('HTTP ')||e.msg.startsWith('SYS ')) c='var(--blue)'
      if(e.msg.includes('Mode')) c='var(--green)'
      if(e.msg.includes('FAIL')||e.msg.includes('readers=0')||e.msg.includes('BUG')||e.msg.includes('WARN')) c='var(--red)'
      if(e.msg.includes('SUCCESS')) c='var(--green)'
      if(e.msg.includes('DDS_MATCH')||e.msg.startsWith('SNAP')||e.msg.startsWith('SEND')||e.msg.startsWith('CDR')) c='#90caf9'
      if(e.msg.includes('DIAG_COPY')||e.msg.includes('HINT')) c='var(--orange)'
      html+='<div><span class="t">'+e.t+'</span><span style="color:'+c+'">'+e.msg+'</span></div>'
    }
    l.innerHTML=html;l.scrollTop=l.scrollHeight
  }catch(e){}
}
async function copyAllLogs(){
  try{
    let r=await fetch('/api/log/full')
    let d=await r.json()
    if(!d.ok||!d.text){addLog('复制失败：无日志','#f44336');return}
    await navigator.clipboard.writeText(d.text)
    addLog('已复制全部运行日志 '+d.chars+' 字'+(d.meta&&d.meta.truncated?'（已截尾）':''),'#4dd0e1')
  }catch(e){addLog('复制失败 '+e,'#f44336')}
}
function downloadAllLogs(){
  addLog('开始下载全部日志…','#4dd0e1')
  window.location.href='/api/log/download'
}
setInterval(poll,500);poll();
setInterval(pollLog,2000);pollLog()
</script>
</body>
</html>"""


# ── Scheme D teach slots (PPT-aligned) ───────────────────────────────────
TEACH_SLOTS_DATA = [
    {"index": 1, "name": "举手", "hint": "一只手抬起，一只手放下面，定格"},
    {"index": 2, "name": "请起立", "hint": "一只手抬起抬两下"},
    {"index": 3, "name": "请上前来", "hint": "手肘朝外手心向里，手臂弯曲两次"},
    {"index": 4, "name": "停止", "hint": "单手向前伸"},
    {"index": 5, "name": "我不知道", "hint": "双手摊开"},
    {"index": 6, "name": "拥抱", "hint": "双臂打开（不做实际抱人）"},
    {"index": 7, "name": "碰拳", "hint": "右手向前碰拳"},
    {"index": 8, "name": "抱起物品", "hint": "双手手肘向外，小臂相对"},
    {"index": 9, "name": "向你保证", "hint": "一只手放到胸口，点两下"},
    {"index": 10, "name": "请看左边", "hint": "右手向右上角伸"},
    {"index": 11, "name": "小手背后", "hint": "双手背后，示意坐好"},
    {"index": 12, "name": "大家好再见", "hint": "双手向上举，来回摆动"},
    {"index": 13, "name": "自我介绍", "hint": "双手放到胸前，来回摆动两次"},
    {"index": 14, "name": "你真棒", "hint": "双手弯曲向前伸，重复两次"},
    {"index": 15, "name": "请来这里", "hint": "右手向右下角伸"},
    {"index": 16, "name": "请看右边", "hint": "左手向左上角伸"},
    {"index": 17, "name": "鼓掌", "hint": "双手相击"},
    {"index": 18, "name": "不可以错误", "hint": "一只手抬起左右摆动"},
    {"index": 19, "name": "请看这里", "hint": "双手由内向外打开"},
    {"index": 20, "name": "听声音", "hint": "一只手放到耳朵边"},
    {"index": 21, "name": "请安静坐下", "hint": "双手掌心向下缓慢下压"},
    {"index": 22, "name": "双手交叉胸前", "hint": "双臂在胸前交叉定格"},
    {"index": 23, "name": "双手外展", "hint": "双手由胸前慢慢向外展开"},
    {"index": 24, "name": "单手加油", "hint": "单手向下做加油"},
    {"index": 25, "name": "摸脑袋", "hint": "单手摸头思考"},
    {"index": 26, "name": "双手叠放身前", "hint": "双手叠放身前示意坐好"},
    {"index": 27, "name": "指向老师", "hint": "抬臂指向教师方向"},
    {"index": 28, "name": "双手捂眼", "hint": "双手捂住眼睛再放开"},
    {"index": 29, "name": "单手禁止摆手", "hint": "单手左右摆动表示不可以"},
    {"index": 30, "name": "认真观察委屈", "hint": "略低头双手前伸观察"},
    {"index": 31, "name": "双手加油", "hint": "双手加油可循环"},
]

COURSE_HINTS = {
    "tank_robot": {
        "path": "C:/course/第7册示范课/坦克机器人",
        "usedIndexes": [1, 6, 7, 11, 14, 17, 19, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31],
        "features": ["sequence", "lockPage", "waypointConfirm", "preclass", "overlayAudio"],
        "mapping": [
            {"pageHint": "P1开场四连", "teachIndex": "22-24+swing", "ppt": "交叉/外展/加油"},
            {"pageHint": "P2-3/16指屏", "teachIndex": 19, "ppt": "请看这里"},
            {"pageHint": "P4问答锁1分钟", "teachIndex": 25, "ppt": "摸脑袋+31"},
            {"pageHint": "P6音后小手背后", "teachIndex": 11, "ppt": "小手背后"},
            {"pageHint": "P10捂眼", "teachIndex": 28, "ppt": "双手捂眼"},
            {"pageHint": "P13锁10分钟", "teachIndex": 19, "ppt": "指作品+v13"},
            {"pageHint": "P18巡场", "teachIndex": 31, "ppt": "双手加油"},
            {"pageHint": "P22拥抱", "teachIndex": 6, "ppt": "拥抱"},
            {"pageHint": "作品做好了", "teachIndex": 14, "ppt": "你真棒"},
        ],
        "opsGuide": "C:/course/第7册示范课/坦克机器人/录制人员操作规范.md",
        "waypoints": "C:/course/第7册示范课/坦克机器人/waypoints.md",
        "preclass": "C:/course/第7册示范课/坦克机器人/preclass.json",
    }
}


def _desktop_dir():
    home = os.path.expanduser("~")
    desk = os.path.join(home, "Desktop")
    if os.path.isdir(desk):
        return desk
    # Chinese Windows
    desk_cn = os.path.join(home, "桌面")
    if os.path.isdir(desk_cn):
        return desk_cn
    return home


def _teach_handoff_dirs():
    root = os.path.join(DATA_DIR, "teach_handoff")
    latest = os.path.join(root, "最新")
    archive = os.path.join(root, "archive")
    desktop_copy = os.path.join(_desktop_dir(), "小布米示教交付_最新")
    return root, latest, archive, desktop_copy


def _write_teach_handoff(status_map, meta):
    import json
    import shutil
    from datetime import datetime

    root, latest, archive, desktop_copy = _teach_handoff_dirs()
    os.makedirs(latest, exist_ok=True)
    os.makedirs(archive, exist_ok=True)

    slots_out = []
    passed = 0
    for s in TEACH_SLOTS_DATA:
        st = (status_map or {}).get(str(s["index"])) or (status_map or {}).get(s["index"]) or {}
        row = {
            "index": s["index"],
            "name": s["name"],
            "hint": s["hint"],
            "saved": bool(st.get("saved")),
            "played": bool(st.get("played")),
            "passed": bool(st.get("passed")),
            "updatedAt": st.get("updatedAt"),
        }
        if row["passed"]:
            passed += 1
        slots_out.append(row)

    registry = {
        "version": 1,
        "robot": "bumi",
        "source": "小布米动作视频.pptx",
        "slots": [{"index": s["index"], "name": s["name"], "hint": s["hint"], "ppt": s["index"]} for s in TEACH_SLOTS_DATA],
    }
    recording = {
        "version": 1,
        "robot": "bumi",
        "passedCount": passed,
        "total": len(TEACH_SLOTS_DATA),
        "slots": slots_out,
    }
    meta_out = {
        "version": 1,
        "exportedAt": datetime.now().isoformat(timespec="seconds"),
        "dataDir": DATA_DIR,
        "operator": (meta or {}).get("operator") or "",
        "robotName": (meta or {}).get("robotName") or "",
        "note": (meta or {}).get("note") or "",
        "software": "BumiServer teach workbench v2",
    }
    readme = f"""# 小布米示教交付包（给 Cursor / 开发）

导出时间：{meta_out['exportedAt']}
操作员：{meta_out['operator'] or '（未填）'}
机身备注：{meta_out['robotName'] or '（未填）'}
已通过：{passed} / {len(TEACH_SLOTS_DATA)}

## 请 Cursor 做什么

1. 读取 `teach-recording-status.json`，只对 **passed=true** 的编号做课件挂钩。
2. 读取 `teach-index-registry.json` 作为台账（与 PPT 页码一致）。
3. 读取 `course-hints.json`，更新坦克课等 `courserobot.json` 的 `playteach` + `teachIndex`。
4. 确认 Pad `bumiCmd` 传 `index`；联调日志应出现 `wire_data=<编号>`。
5. **不要**声称已支持「新机一键导入示教文件」（轨迹在机身槽；本包无二进制示教数据）。

## 工作人员已完成

- 在 `http://127.0.0.1:9550/teach` 按 PPT 录制编号槽
- 真动作在机器人本机示教槽；本目录是台账与验收状态

## 文件

- teach-index-registry.json
- teach-recording-status.json
- course-hints.json
- meta.json
"""

    files = {
        "README_给Cursor.md": readme,
        "teach-index-registry.json": json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
        "teach-recording-status.json": json.dumps(recording, ensure_ascii=False, indent=2) + "\n",
        "course-hints.json": json.dumps(COURSE_HINTS, ensure_ascii=False, indent=2) + "\n",
        "meta.json": json.dumps(meta_out, ensure_ascii=False, indent=2) + "\n",
    }
    for name, content in files.items():
        with open(os.path.join(latest, name), "w", encoding="utf-8") as f:
            f.write(content)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_path = os.path.join(archive, f"teach_handoff_{stamp}.zip")
    try:
        import zipfile
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in files:
                zf.write(os.path.join(latest, name), arcname=name)
    except Exception:
        zip_path = ""

    # Desktop copy for staff
    try:
        if os.path.isdir(desktop_copy):
            shutil.rmtree(desktop_copy)
        shutil.copytree(latest, desktop_copy)
    except Exception as e:
        desktop_copy = f"(桌面复制失败: {e})"

    return {
        "ok": True,
        "passed": passed,
        "total": len(TEACH_SLOTS_DATA),
        "latestDir": latest,
        "desktopDir": desktop_copy,
        "zipPath": zip_path,
        "dataDir": DATA_DIR,
    }


TEACH_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"/>
<title>小布米示教录制工作台</title>
<style>
:root{--bg:#070b12;--card:#121a24;--border:#243042;--text:#e8eef6;--dim:#8b9bb0;--cyan:#4dd0e1;--green:#81c784;--red:#ef5350;--orange:#ffb74d}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--text)}
.top{position:sticky;top:0;z-index:20;background:#0b1220ee;backdrop-filter:blur(8px);border-bottom:1px solid var(--border);padding:10px 14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.top h1{font-size:16px;margin:0}
.prog{font-size:13px;color:var(--cyan);font-weight:700}
.btn-stop{background:var(--red);color:#fff;border:none;border-radius:999px;padding:10px 16px;font-weight:800;cursor:pointer}
.statusbar{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:6px;width:100%;margin-top:8px}
@media(max-width:700px){.statusbar{grid-template-columns:repeat(2,1fr)}}
.stpill{background:#0a1018;border:1px solid var(--border);border-radius:10px;padding:8px 10px;min-width:0}
.stpill .k{font-size:10px;color:var(--dim)}
.stpill .v{font-size:13px;font-weight:800;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stpill.warn{border-color:#ef535088;background:#2a1212}
.stpill.ok{border-color:#81c78455;background:#122016}
.gate{margin-top:8px;font-size:12px;font-weight:700;padding:8px 10px;border-radius:10px;border:1px solid var(--border)}
.gate.ok{color:#81c784;background:#122016;border-color:#81c78455}
.gate.bad{color:#ffcdd2;background:#2a1212;border-color:#ef535088}
.actions button:disabled,.nav button:disabled{opacity:.4;cursor:not-allowed;filter:none;pointer-events:none}
#modeBusyBanner{display:none;margin-top:8px;font-size:12px;font-weight:700;padding:8px 10px;border-radius:10px;background:#3e2723;border:1px solid #ffb74d88;color:#ffe0b2}
#ddsBanner{display:none;margin-top:8px;font-size:12px;font-weight:700;padding:8px 10px;border-radius:10px;background:#1a237e;border:1px solid #7986cb88;color:#c5cae9}
#resetGuide{display:none;margin-top:10px;padding:12px;border-radius:10px;background:#2a1212;border:1px solid #ef535088;color:#ffcdd2;font-size:13px;line-height:1.55}
#resetGuide b{color:#fff}
.preflight{font-size:12px;color:var(--dim);line-height:1.6;margin:0;padding-left:18px}
.preflight li.ok{color:#81c784}
.preflight li.bad{color:#ef5350;font-weight:700}
.preflight li.warn{color:#ffb74d}
.wrap{max-width:920px;margin:0 auto;padding:12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:14px;margin:10px 0}
.hint{font-size:12px;color:var(--dim);line-height:1.5}
.hint b{color:var(--cyan)}
.nav{display:flex;gap:8px;flex-wrap:wrap;margin:8px 0}
.nav button,.actions button,.export button{border:1px solid var(--border);background:#0e1622;color:var(--text);border-radius:12px;padding:12px 14px;font-size:14px;cursor:pointer}
.nav button:active,.actions button:active{filter:brightness(1.2)}
.big{font-size:22px;font-weight:800;margin:6px 0}
.sub{font-size:13px;color:var(--dim)}
.steps{display:grid;gap:8px;margin:12px 0}
.step{display:flex;gap:10px;align-items:center;padding:10px;border-radius:12px;background:#0a1018;border:1px solid var(--border)}
.step .n{width:28px;height:28px;border-radius:50%;background:#16303a;color:var(--cyan);display:flex;align-items:center;justify-content:center;font-weight:800}
.actions{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.actions button.primary{background:#00695c;border-color:#4db6ac;font-weight:700}
.actions button.ok{background:#2e7d32;border-color:#81c784;font-weight:700}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
@media(min-width:700px){.grid{grid-template-columns:repeat(7,1fr)}}
.slot{border:1px solid var(--border);border-radius:10px;padding:8px 6px;text-align:center;font-size:11px;cursor:pointer;background:#0a1018}
.slot .i{font-weight:800;color:var(--cyan)}
.slot.cur{outline:2px solid var(--cyan)}
.slot.passed{background:#1b331f;border-color:#81c78455}
.slot.saved{background:#3e300e;border-color:#ffb74d55}
.meta{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.meta label{font-size:11px;color:var(--dim);display:block;margin-bottom:4px}
.meta input{width:100%;padding:10px;border-radius:10px;border:1px solid var(--border);background:#0a1018;color:var(--text)}
.export{display:grid;gap:8px}
.path{font-size:12px;color:var(--green);word-break:break-all;min-height:1.2em}
.log{max-height:180px;overflow:auto;font-size:11px;font-family:Consolas,monospace;background:#070b12;border-radius:10px;padding:8px;border:1px solid var(--border)}
a.back{color:var(--cyan);font-size:12px}
.modal{display:none;position:fixed;inset:0;background:rgba(0,0,0,.85);z-index:99;align-items:center;justify-content:center}
.modal.on{display:flex}
.modal .box{background:var(--card);border:2px solid var(--red);border-radius:16px;padding:20px;max-width:320px;text-align:center}
.modal .acts{display:flex;gap:10px;justify-content:center;margin-top:12px}
.modal button{padding:10px 16px;border-radius:10px;border:none;cursor:pointer;font-weight:700}
.modal .yes{background:var(--red);color:#fff}
.modal .no{background:#333;color:#fff}
</style>
</head>
<body>
<div class="top">
  <a class="back" href="/" onclick="window.open('/','_blank');return false;">遥控器(另窗)</a>
  <h1>示教工作台 <span style="color:var(--cyan)">v7</span></h1>
  <div class="prog" id="prog">已通过 0 / 31</div>
  <button class="btn-stop" onclick="estop()">急停</button>
  <div class="statusbar">
    <div class="stpill" id="pillMode"><div class="k">模式</div><div class="v" id="stMode">—</div></div>
    <div class="stpill" id="pillPose"><div class="k">姿态</div><div class="v" id="stPose">—</div></div>
    <div class="stpill" id="pillBatt"><div class="k">电量</div><div class="v" id="stBatt">—</div></div>
    <div class="stpill" id="pillErr"><div class="k">臂错/腿错</div><div class="v" id="stErr">—</div></div>
    <div class="stpill" id="pillConn"><div class="k">连接</div><div class="v" id="stConn">—</div></div>
  </div>
  <div class="gate bad" id="gateMsg">等待状态…</div>
  <div id="modeBusyBanner">模式操作进行中…请稍候，勿连点准备/起身/就绪</div>
  <div id="ddsBanner">DDS 链路断开（无订阅者）…请确认只开一个 BumiServer，并等待重连后再操作</div>
</div>
<div class="wrap">
  <div class="card hint">
    本页建议<strong>独立窗口</strong>；请保留主遥控器窗口看状态。课堂 tanqiBot 仍走同一 High 桥 <code>/api/cmd</code>。<br/>
    <b>门禁：</b>仅 <b>准备(1) + 站立 + 腿错&lt;10</b> 可「开始/播放」；保存允许准备(1)或开始示教(11)。<br/>
    <b>就绪：</b>点「进入示教就绪」自动编排到准备(1)+站立；软切失败会引导扶稳强制。<br/>
    <b>腿错≥10：</b>禁止就绪/起身/开录（避免空转）。请先<strong>关机断电复位</strong>，再复制日志给开发。<br/>
    录动作只动手臂、脚不离地、≤2～3 秒，避免录进摔倒轨迹。
  </div>

  <div class="card">
    <div class="sec-t" style="font-size:12px;color:var(--dim);margin-bottom:6px">开录预检</div>
    <ul class="preflight" id="preflightList">
      <li>等待状态…</li>
    </ul>
    <div id="resetGuide">
      <b>须先复位清腿错</b><br/>
      1. 关机并断电（拔电池或按厂商流程彻底掉电）<br/>
      2. 等待约 30 秒后上电，确认顶栏腿错 &lt; 10<br/>
      3. 只开一个 BumiServer，刷新本页后再点「进入示教就绪」<br/>
      4. 若仍失败：点「复制全部日志」发给开发 / AI<br/>
      <span id="resetHintText"></span>
    </div>
  </div>

  <div class="card">
    <div class="nav">
      <button onclick="prevSlot()">上一条</button>
      <button onclick="nextSlot()">下一条</button>
      <button onclick="jumpRequired()">跳到本课必录</button>
      <button class="primary" id="btnTeachReady" data-mode-op="1" onclick="enterTeachReady()" style="background:#00695c;border-color:#4db6ac;font-weight:800">进入示教就绪</button>
      <button data-mode-op="1" onclick="doPrepare()">进入准备</button>
      <button data-mode-op="1" onclick="softRecover()">软回准备</button>
      <button data-mode-op="1" onclick="forceRecover()">扶稳强制回准备</button>
    </div>
    <div class="big" id="title">#11 小手背后</div>
    <div class="sub" id="ppt">PPT 第 11 页</div>
    <div class="sub" id="hint">要点：—</div>
    <div class="steps">
      <div class="step"><div class="n">0</div><div>点「进入示教就绪」→ 顶栏准备(1)+站立（绿字允许）后再录</div></div>
      <div class="step"><div class="n">1</div><div>打开 PPT 该页视频，看清动作</div></div>
      <div class="step"><div class="n">2</div><div>点「开始示教」，拖机器人手臂（建议 ≤3 秒）</div></div>
      <div class="step"><div class="n">3</div><div>点「保存到本槽」，等几秒再「播放本槽」（勿连点）</div></div>
      <div class="step"><div class="n">4</div><div>像则「本条通过」，进入下一条</div></div>
    </div>
    <div class="actions">
      <button class="primary" id="btnStart" onclick="startTeach()">① 开始示教</button>
      <button class="primary" id="btnSave" onclick="saveTeach()">② 保存到本槽</button>
      <button class="primary" id="btnPlay" onclick="playTeach()">③ 播放本槽</button>
      <button class="ok" onclick="passTeach()">④ 本条通过</button>
      <button onclick="failRerecord()">清勾选（重录）</button>
      <button onclick="estop()">急停</button>
    </div>
  </div>

  <div class="card">
    <div class="sec-t" style="font-size:12px;color:var(--dim);margin-bottom:8px">31 格清单（点选切换）</div>
    <div class="grid" id="grid"></div>
  </div>

  <div class="card">
    <div class="meta">
      <div><label>操作员</label><input id="operator" placeholder="姓名"/></div>
      <div><label>机身备注</label><input id="robotName" placeholder="样机A / 教室1"/></div>
    </div>
    <div class="export" style="margin-top:10px">
      <button class="primary" onclick="exportHandoff()">📦 导出交付包（桌面 + 软件目录）</button>
      <button onclick="openHandoff()">📂 打开交付目录</button>
      <button onclick="copyPath()">复制桌面路径</button>
      <div class="path" id="outPath">交付路径将显示在这里</div>
    </div>
  </div>

  <div class="card" style="display:flex;gap:8px;flex-wrap:wrap">
    <button class="primary" type="button" onclick="copyAllLogs()">📋 复制全部日志</button>
    <button type="button" onclick="downloadAllLogs()">⬇️ 下载全部日志</button>
  </div>
  <div class="card log" id="log"></div>
</div>

<div class="modal" id="modal"><div class="box">
  <h2 style="margin:0 0 8px">确认</h2>
  <p id="modal-msg"></p>
  <div class="acts"><button class="no" onclick="closeModal()">取消</button><button class="yes" id="modal-go">确认</button></div>
</div></div>

<script>
const SLOTS = __TEACH_SLOTS_JSON__;
const REQUIRED = [1,11,14,17,19,22,23,24,25,26,27,28,29,30,31];
const KEY = "bumi_teach_status_v5";
const MODE_NAMES = {0:"使能",1:"准备",2:"走路",5:"舞蹈",8:"打招呼",9:"握手",10:"欢呼",11:"开始示教",12:"结束示教",14:"保存示教1",23:"播放示教",26:"保护",27:"倒地起身",28:"起身倒地",29:"保存示教2",30:"失能",31:"舞蹈1",32:"舞蹈2",33:"擦泪"};
const PLAY_COOLDOWN_MS = 4500;
let cur = 11;
let lastMode = -1;
let lastPose = "unknown";
let lastBatt = -1;
let lastConnected = false;
let lastArmErr = 0;
let lastLegErr = 0;
let lastCmdReaders = -1;
let lastResetHint = "";
let lastForceFailed = false;
let modeOpBusy = false;
let playBusyUntil = 0;
let slotMin = Math.min.apply(null, SLOTS.map(s=>s.index));
let slotMax = Math.max.apply(null, SLOTS.map(s=>s.index));

function loadSt(){try{return JSON.parse(localStorage.getItem(KEY)||"{}")}catch(e){return {}}}
function saveSt(m){localStorage.setItem(KEY,JSON.stringify(m||{}))}
function meta(i){return SLOTS.find(s=>s.index===i)||{index:i,name:"槽"+i,hint:""}}
function stOf(i){return loadSt()[i]||{}}
function modeLabel(m){return (MODE_NAMES[m]||"?")+"("+m+")"}
function poseFromAccel(a){
  a=a||[0,0,0];
  if(Math.abs(a[0])>5) return "lying";
  if(Math.abs(a[2])>5) return "standing";
  return "transitional";
}
function poseLabel(p){return p==="lying"?"平躺":(p==="standing"?"站立":(p==="transitional"?"过渡":"—"))}
function log(msg,c){const el=document.getElementById("log");el.innerHTML+='<div style="color:'+(c||'#8b9bb0')+'">'+msg+"</div>";el.scrollTop=el.scrollHeight}
function setCur(i){cur=i;render();log("当前槽 #"+i+" "+meta(i).name,"#4dd0e1")}
function passedCount(){let st=loadSt(),n=0;SLOTS.forEach(s=>{if(st[s.index]&&st[s.index].passed)n++});return n}
function linkOk(){return lastCmdReaders!==0}
function canStartOrPlay(){return linkOk() && lastMode===1 && lastPose==="standing" && lastLegErr<10}
function canSave(){return linkOk() && (lastMode===1||lastMode===11) && lastPose!=="lying"}
function applyModeOpBusy(busy){
  modeOpBusy=!!busy;
  document.querySelectorAll("[data-mode-op]").forEach(function(el){el.disabled=modeOpBusy||lastLegErr>=10||!linkOk()});
  const b=document.getElementById("modeBusyBanner");
  if(b) b.style.display=modeOpBusy?"block":"none";
  const d=document.getElementById("ddsBanner");
  if(d) d.style.display=(!linkOk() && lastMode>=0)?"block":"none";
}
function gateReason(){
  if(lastMode<0) return "等待机身状态…";
  if(!linkOk()) return "链路断开：CmdWriter 无订阅者。只开一个 BumiServer，连 VONETS，等重连后再操作";
  if(modeOpBusy) return "模式操作进行中，请稍候…";
  if(lastLegErr>=10) return "禁止录播：腿故障 "+lastLegErr+"/13。请先关机断电复位清腿错（勿反复点就绪/起身）";
  if(lastForceFailed) return "强制失败：请关机断电复位，勿继续 soft/强制空转";
  if(lastPose==="lying") return "禁止录播：当前平躺，请点「进入示教就绪」确认起身";
  if(lastMode===2 && lastPose==="standing") return "站立但走路(2)：点「进入示教就绪」；软切失败会引导扶稳强制";
  if(lastMode===2) return "禁止录播：走路(2)且未站稳，请等站稳或点「进入示教就绪」";
  if(lastMode===27) return "禁止录播：倒地起身(27)，点「进入示教就绪」等待站稳回准备";
  if(lastMode===26) return "禁止录播：保护模式(26)";
  if(lastMode!==1 && lastMode!==11) return "禁止录播：需要准备(1)，点「进入示教就绪」。当前 "+modeLabel(lastMode);
  if(lastMode===11) return "录制中(11)：可保存；播放需回到准备(1)";
  if(lastBatt>=0 && lastBatt<20) return "准备(1)+站立可用；电量偏低("+lastBatt+"%)，注意防摔";
  if(lastLegErr>0) return "允许但注意：腿错 "+lastLegErr+"/13，易再摔";
  return "允许：准备(1)+站立 · 可开始/保存/播放";
}
function updatePreflight(){
  const ul=document.getElementById("preflightList");
  const rg=document.getElementById("resetGuide");
  const rh=document.getElementById("resetHintText");
  if(!ul) return;
  const rows=[
    {ok:linkOk(), warn:false, t: linkOk()?"DDS 链路正常（有订阅者）":"DDS 链路异常：等待重连 / 检查只开一个服务"},
    {ok:lastConnected, warn:false, t: lastConnected?"机身状态在刷新":"状态弱/离线"},
    {ok:lastLegErr<10, warn:lastLegErr>0&&lastLegErr<10, t: lastLegErr<10?("腿错 "+lastLegErr+"/13（录制允许）"):("腿错 "+lastLegErr+"/13 → 必须复位")},
    {ok:lastMode===1, warn:lastMode===11, t: "模式 "+modeLabel(lastMode)+(lastMode===1?"":(lastMode===11?"（录制中）":" → 点示教就绪"))},
    {ok:lastPose==="standing", warn:false, t: "姿态 "+poseLabel(lastPose)+(lastPose==="standing"?"":" → 需站立")},
    {ok:canStartOrPlay(), warn:false, t: canStartOrPlay()?"门禁已通过，可开始/播放":"门禁未通过，勿强行开录"}
  ];
  ul.innerHTML=rows.map(function(r){
    const cls=r.ok?"ok":(r.warn?"warn":"bad");
    return "<li class=\""+cls+"\">"+r.t+"</li>";
  }).join("");
  if(rg){
    const show=lastLegErr>=10 || lastForceFailed;
    rg.style.display=show?"block":"none";
    if(rh) rh.textContent=lastResetHint?("提示："+lastResetHint):"";
  }
}
function applyStatusPills(){
  const setPill=function(id,warn,ok){
    const el=document.getElementById(id);
    if(!el) return;
    el.className="stpill"+(warn?" warn":(ok?" ok":""));
  };
  document.getElementById("stMode").textContent=modeLabel(lastMode);
  document.getElementById("stPose").textContent=poseLabel(lastPose);
  document.getElementById("stBatt").textContent=lastBatt>=0?(lastBatt+"%"):"—";
  document.getElementById("stErr").textContent=lastArmErr+" / "+lastLegErr;
  document.getElementById("stConn").textContent=(!linkOk())?"链路断":(lastConnected?"已连接":"离线/弱");
  setPill("pillMode", lastMode!==1 && lastMode!==11, lastMode===1);
  setPill("pillPose", lastPose!=="standing", lastPose==="standing");
  setPill("pillBatt", lastBatt>=0 && lastBatt<25, false);
  setPill("pillErr", lastLegErr>0 || lastArmErr>0, false);
  setPill("pillConn", !linkOk() || !lastConnected, linkOk() && lastConnected);
  const g=document.getElementById("gateMsg");
  g.className="gate "+(canStartOrPlay()?"ok":"bad");
  g.textContent=gateReason();
  updatePreflight();
}
function ingestState(d){
  if(!d) return;
  if(typeof d.mode==="number") lastMode=d.mode;
  if(d.pose) lastPose=d.pose;
  else lastPose=poseFromAccel(d.accel);
  if(typeof d.battery==="number") lastBatt=d.battery;
  lastConnected=Boolean(d.connected);
  lastArmErr=d.arm_errors||0;
  lastLegErr=d.leg_errors||0;
  if(typeof d.cmd_readers==="number") lastCmdReaders=d.cmd_readers;
  lastForceFailed=!!d.force_failed;
  lastResetHint=d.reset_hint||"";
  applyModeOpBusy(!!d.mode_op_busy);
}
function render(){
  const m=meta(cur),st=stOf(cur);
  document.getElementById("title").textContent="#"+String(cur).padStart(2,"0")+" "+m.name;
  document.getElementById("ppt").textContent=(cur<=21?("PPT 第 "+cur+" 页"):("扩录槽 #"+cur+"（无对应 PPT 页）"));
  document.getElementById("hint").textContent="要点："+m.hint+(st.passed?" · 已通过":(st.saved?" · 已保存":""));
  document.getElementById("prog").textContent="已通过 "+passedCount()+" / "+SLOTS.length;
  const grid=document.getElementById("grid");
  const all=loadSt();
  grid.innerHTML=SLOTS.map(s=>{
    const s0=all[s.index]||{};
    let cls="slot"+(s.index===cur?" cur":"")+(s0.passed?" passed":(s0.saved?" saved":""));
    return '<div class="'+cls+'" onclick="setCur('+s.index+')"><div class="i">'+String(s.index).padStart(2,"0")+'</div>'+s.name+"</div>";
  }).join("");
  const cool=Math.max(0, playBusyUntil-Date.now());
  const bStart=document.getElementById("btnStart");
  const bSave=document.getElementById("btnSave");
  const bPlay=document.getElementById("btnPlay");
  if(bStart) bStart.disabled=!canStartOrPlay();
  if(bSave) bSave.disabled=!canSave();
  if(bPlay){
    bPlay.disabled=!(canStartOrPlay() && cool<=0);
    bPlay.textContent = cool>0 ? ("③ 冷却 "+Math.ceil(cool/1000)+"s") : "③ 播放本槽";
  }
  applyStatusPills();
}
function prevSlot(){setCur(cur<=slotMin?slotMax:cur-1)}
function nextSlot(){setCur(cur>=slotMax?slotMin:cur+1)}
function jumpRequired(){
  const st=loadSt();
  const next=REQUIRED.find(i=>!(st[i]&&st[i].passed));
  setCur(next||REQUIRED[0]);
}
function mark(i,patch){const st=loadSt();st[i]=Object.assign({},st[i]||{},patch,{updatedAt:new Date().toISOString()});saveSt(st);render()}
function snapLog(tag){
  log("SNAP "+tag+" "+modeLabel(lastMode)+" "+poseLabel(lastPose)+" batt="+lastBatt+"% err="+lastArmErr+"/"+lastLegErr+" conn="+(lastConnected?"1":"0"),"#90caf9");
}
async function pollState(){
  try{
    const r=await fetch("/api/state",{cache:"no-store"});
    const d=await r.json();
    ingestState(d);
  }catch(e){}
  render();
}
async function cmd(action,index){
  const body={action,ver:action==="playteach"?0.3:0,hor:0};
  if(index!=null) body.index=index;
  try{
    const r=await fetch("/api/cmd",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const d=await r.json();
    if(typeof d.mode==="number") lastMode=d.mode;
    const mtxt=typeof d.mode==="number"?(" "+modeLabel(d.mode)):"";
    const err=d.error?(" · "+d.error):(d.msg?(" · "+d.msg):"");
    log((d.ok?"✓ ":"✗ ")+action+(index!=null?(" index="+index):"")+mtxt+err,d.ok?"#81c784":"#ef5350");
    if(!d.ok && d.dds_unmatched) log("链路断开：检查网线/只开一个控制端","#ffb74d");
    if(!d.ok && d.leg_blocked) log("已拦截：请先关机复位清腿错，勿反复起身/开录","#ef5350");
    return d;
  }catch(e){log("✗ "+e,"#ef5350");return {ok:false}}
}
function caution(msg,fn){
  document.getElementById("modal-msg").textContent=msg;
  document.getElementById("modal-go").onclick=function(){closeModal();fn()};
  document.getElementById("modal").classList.add("on");
}
function cautionAsync(msg){
  return new Promise(function(resolve){
    document.getElementById("modal-msg").textContent=msg;
    document.getElementById("modal-go").onclick=function(){closeModal();resolve(true)};
    const noBtn=document.querySelector("#modal .no");
    if(noBtn){
      noBtn.onclick=function(){closeModal();resolve(false)};
    }
    document.getElementById("modal").classList.add("on");
  });
}
function closeModal(){document.getElementById("modal").classList.remove("on")}
async function postRecover(force){
  try{
    const r=await fetch("/api/recover_prepare",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({force_disable:!!force})
    });
    const d=await r.json();
    if(typeof d.mode==="number") lastMode=d.mode;
    if(d.pose) lastPose=d.pose;
    if(typeof d.leg_errors==="number") lastLegErr=d.leg_errors;
    log((d.ok?"✓ ":"✗ ")+"recover"+(force?"(强制)":"(软)")+" mode="+modeLabel(lastMode)+" pose="+(d.pose||lastPose)+(d.msg?(" · "+d.msg):""),d.ok?"#81c784":"#ef5350");
    return d;
  }catch(e){log("✗ recover "+e,"#ef5350");return {ok:false}}
}
function applyTeachReadyResult(d){
  if(!d) return;
  if(typeof d.mode==="number") lastMode=d.mode;
  if(d.pose) lastPose=d.pose;
  if(typeof d.leg_errors==="number") lastLegErr=d.leg_errors;
  render();
}
async function postTeachReady(opts){
  opts=opts||{};
  try{
    const r=await fetch("/api/teach_ready",{
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({
        force_disable:!!opts.force,
        do_stand:!!opts.doStand
      })
    });
    const d=await r.json();
    applyTeachReadyResult(d);
    const tag=opts.force?"(强制)":(opts.doStand?"(含起身)":"(软)");
    log((d.ok?"✓ ":"✗ ")+"teach_ready"+tag+" mode="+modeLabel(lastMode)+" pose="+(d.pose||lastPose)+(d.msg?(" · "+d.msg):""),d.ok?"#81c784":"#ef5350");
    return d;
  }catch(e){log("✗ teach_ready "+e,"#ef5350");return {ok:false}}
}
function highlightStartBtn(){
  const b=document.getElementById("btnStart");
  if(!b) return;
  b.style.outline="2px solid #4dd0e1";
  b.style.boxShadow="0 0 0 4px #4dd0e133";
  setTimeout(function(){b.style.outline="";b.style.boxShadow="";},4000);
}
async function enterTeachReady(){
  if(modeOpBusy){log("模式操作进行中，请稍候","#ffb74d");return}
  const btn=document.getElementById("btnTeachReady");
  if(btn) btn.disabled=true;
  applyModeOpBusy(true);
  try{
    await pollState();
    if(!linkOk()){
      log("链路断开：等 DDS 重连后再点就绪","#ef5350");
      return;
    }
    if(lastLegErr>=10){
      log("腿故障 "+lastLegErr+"/13：请先关机复位清腿错，勿反复点就绪","#ef5350");
      updatePreflight();
      return;
    }
    log("进入示教就绪…","#4dd0e1");
    let d=await postTeachReady({});
    if(d&&d.busy){
      log("上一轮还在进行，请稍候再点","#ffb74d");
      return;
    }
    if(d&&d.leg_blocked){
      log(d.msg||"腿错过高，请先复位","#ef5350");
      return;
    }
    if(d&&d.need_stand_up){
      const go=await cautionAsync("当前平躺\n确认平坦地面后起身，并自动回准备(1)+站立？");
      if(!go){log("已取消起身","#ffb74d");return}
      d=await postTeachReady({doStand:true});
      if(d&&d.leg_blocked){log(d.msg||"腿错过高","#ef5350");return}
    }
    if(d&&!d.ok&&d.need_force_disable){
      const go=await cautionAsync("软切失败：站立但走路(2)\n⚠️ 请双手扶住机身！确认后短时失能再回准备。");
      if(!go){log("已取消扶稳强制","#ffb74d");return}
      d=await postTeachReady({force:true});
    }
    if(d&&d.force_failed){
      log(d.msg||"强制失败：请关机断电复位，勿继续连点","#ef5350");
      return;
    }
    await pollState();
    snapLog("after_teach_ready");
    if(d&&d.ok){
      if(d.teach_gate_ok){
        log("示教就绪：可点「① 开始示教」","#81c784");
        highlightStartBtn();
      }else{
        log("模式已就绪，但门禁未过（检查腿错）","#ffb74d");
      }
    }else if(d&&!(d.need_stand_up||d.need_force_disable||d.busy||d.leg_blocked||d.force_failed)){
      log("未能进入示教就绪："+(d.msg||"请检查腿错/连接"),"#ef5350");
    }
  }finally{
    await pollState();
    render();
  }
}
async function doPrepare(){
  if(modeOpBusy){log("模式操作进行中，请稍候","#ffb74d");return}
  await pollState();
  if(!linkOk()){log("链路断开：请稍候再进准备","#ef5350");return}
  if(lastLegErr>=10){log("腿故障过高：请先关机复位清腿错","#ef5350");return}
  if(lastPose==="lying"){
    log("平躺中：请点「进入示教就绪」确认起身（勿在腿错≥10时反复起身）","#ffb74d");
    return;
  }
  applyModeOpBusy(true);
  try{
    if(lastMode===2 || lastMode===30 || lastMode===0 || lastMode===27){
      log("进入准备（软恢复，站立不强制失能）…","#4dd0e1");
      const d=await postRecover(false);
      if(d&&d.force_failed) log(d.msg||"强制失败，请复位","#ef5350");
      if(d&&d.leg_blocked) log(d.msg||"腿错过高","#ef5350");
    }else{
      log("进入准备…","#4dd0e1");
      const d=await cmd("switch");
      if(d&&d.ok) log("已请求准备(switch)","#81c784");
      else if(d&&d.busy) log("准备忙线，请稍候","#ffb74d");
      else log("准备失败","#ffb74d");
    }
  }finally{
    await pollState();
    snapLog("after_prepare");
  }
}
async function softRecover(){
  if(modeOpBusy){log("模式操作进行中，请稍候","#ffb74d");return}
  await pollState();
  if(lastLegErr>=10){log("腿故障过高：请先关机复位清腿错","#ef5350");return}
  applyModeOpBusy(true);
  try{
    log("软回准备…","#4dd0e1");
    const d=await postRecover(false);
    if(d&&d.leg_blocked) log(d.msg||"腿错过高","#ef5350");
  }finally{
    await pollState();
    snapLog("after_soft_recover");
  }
}
async function forceRecover(){
  if(modeOpBusy){log("模式操作进行中，请稍候","#ffb74d");return}
  await pollState();
  if(lastLegErr>=10){log("腿故障过高：请先关机复位清腿错","#ef5350");return}
  caution("扶稳强制回准备\n⚠️ 双手扶住机身！将短时失能再使能，无人扶会摔倒。",async ()=>{
    applyModeOpBusy(true);
    try{
      log("强制回准备（已确认扶稳）…","#ffb74d");
      const d=await postRecover(true);
      if(d&&d.force_failed) log(d.msg||"强制失败：请关机复位","#ef5350");
    }finally{
      await pollState();
      snapLog("after_force_recover");
    }
  });
}
function refuseGate(kind){
  snapLog("refuse_"+kind);
  log("已拦截「"+kind+"」："+gateReason(),"#ef5350");
}
function startTeach(){
  if(!canStartOrPlay()){refuseGate("开始示教");return}
  caution("开始示教 #"+cur+" "+meta(cur).name+"\\n只动手臂、脚不离地、≤3秒。完成后点保存。",async ()=>{
    await pollState();
    if(!canStartOrPlay()){refuseGate("开始示教");return}
    snapLog("before_startteach");
    await cmd("startteach");
    await pollState();
    snapLog("after_startteach");
  });
}
async function saveTeach(){
  await pollState();
  if(!canSave()){refuseGate("保存");return}
  snapLog("before_saveteach");
  const d=await cmd("saveteach",cur);
  if(d&&d.ok){
    mark(cur,{saved:true});
    log("已保存 → #"+cur+"（等几秒，确认准备(1)+站立后再播放）","#4dd0e1");
  }
  await pollState();
  snapLog("after_saveteach");
}
async function watchPlayPose(){
  for(let i=0;i<10;i++){
    await new Promise(r=>setTimeout(r,500));
    await pollState();
    snapLog("play_t+"+((i+1)*0.5)+"s");
    if(lastPose==="lying" || lastMode===27){
      log("警告：播放后检测到平躺/倒地起身，本槽轨迹可能危险，建议重录","#ef5350");
      break;
    }
  }
}
async function playTeach(){
  const now=Date.now();
  if(now<playBusyUntil){
    log("播放冷却中，请等待边沿触发","#ffb74d");
    return;
  }
  await pollState();
  if(!canStartOrPlay()){refuseGate("播放");return}
  playBusyUntil=now+PLAY_COOLDOWN_MS;
  render();
  snapLog("before_playteach");
  const d=await cmd("playteach",cur);
  if(d&&d.ok){
    mark(cur,{played:true});
    log("播放 → #"+cur+"（监视姿态中，不自动强切准备）","#4dd0e1");
    await watchPlayPose();
    if(canStartOrPlay()){
      await cmd("switch");
      await pollState();
      snapLog("after_play_switch");
    }else{
      log("播后非准备/非站立，跳过自动准备，请人工处理","#ffb74d");
    }
  }
  setTimeout(render, 100);
}
function passTeach(){
  const s=stOf(cur);
  if(!s.saved){log("请先保存再标记通过","#ffb74d");return}
  if(!s.played){log("建议先成功播放一次再标记通过","#ffb74d")}
  mark(cur,{saved:true,played:true,passed:true});
  log("通过 → #"+cur+" "+meta(cur).name,"#81c784");
  const st=loadSt();
  const next=REQUIRED.find(i=>i>cur&&!(st[i]&&st[i].passed))||REQUIRED.find(i=>!(st[i]&&st[i].passed));
  if(next) setTimeout(()=>setCur(next),400);
}
function failRerecord(){
  mark(cur,{saved:false,played:false,passed:false});
  log("已清除网页勾选 #"+cur+"（机身槽未删）。重录前必须准备(1)+站立","#ffb74d");
}
async function estop(){
  await cmd("default");
  log("急停 default（未自动准备，避免走路态误 switch）","#ef5350");
  await pollState();
  snapLog("after_estop");
}
async function exportHandoff(){
  const body={
    status:loadSt(),
    operator:document.getElementById("operator").value.trim(),
    robotName:document.getElementById("robotName").value.trim()
  };
  try{
    const r=await fetch("/api/teach_handoff/export",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const d=await r.json();
    if(!d.ok){log("导出失败 "+(d.error||""),"#ef5350");return}
    const msg="桌面："+d.desktopDir+"\\n目录："+d.latestDir+(d.zipPath?("\\nZIP："+d.zipPath):"");
    document.getElementById("outPath").textContent=msg;
    log("已导出交付包 通过 "+d.passed+"/"+d.total,"#81c784");
  }catch(e){log("导出失败 "+e,"#ef5350")}
}
async function openHandoff(){
  try{await fetch("/api/teach_handoff/open",{method:"POST"});log("已请求打开交付目录","#4dd0e1")}catch(e){log(""+e,"#ef5350")}
}
async function copyPath(){
  const t=document.getElementById("outPath").textContent||"";
  const line=(t.split("\\n").find(x=>x.indexOf("桌面")>=0)||t).replace(/^桌面：/,"");
  try{await navigator.clipboard.writeText(line);log("已复制："+line,"#4dd0e1")}catch(e){log("复制失败，请手动选中路径","#ffb74d")}
}
async function copyAllLogs(){
  try{
    const r=await fetch("/api/log/full");
    const d=await r.json();
    if(!d.ok||!d.text){log("复制日志失败","#ef5350");return}
    await navigator.clipboard.writeText(d.text);
    log("已复制全部运行日志 "+d.chars+" 字"+(d.meta&&d.meta.truncated?"（已截尾）":""),"#4dd0e1");
  }catch(e){log("复制日志失败 "+e,"#ef5350")}
}
function downloadAllLogs(){
  log("开始下载全部日志…","#4dd0e1");
  window.location.href="/api/log/download";
}
setCur(11);
pollState();
setInterval(pollState,1000);
</script>
</body>
</html>"""


@app.route("/")
def index():
    resp = make_response(render_template_string(UI_HTML))
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/teach")
def teach_workbench():
    import json as _json
    html = TEACH_HTML.replace("__TEACH_SLOTS_JSON__", _json.dumps(TEACH_SLOTS_DATA, ensure_ascii=False))
    resp = make_response(html)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/api/teach_slots")
def api_teach_slots():
    return jsonify({"ok": True, "slots": TEACH_SLOTS_DATA, "required": [1, 4, 7, 11, 12, 13, 14, 17, 19]})


@app.route("/api/teach_handoff/export", methods=["POST"])
def api_teach_handoff_export():
    data = request.get_json() or {}
    status = data.get("status") or {}
    # normalize keys to int-friendly access inside writer
    norm = {}
    for k, v in status.items():
        try:
            norm[int(k)] = v
        except Exception:
            norm[k] = v
    meta = {
        "operator": data.get("operator") or "",
        "robotName": data.get("robotName") or "",
        "note": data.get("note") or "",
    }
    try:
        result = _write_teach_handoff(norm, meta)
        return jsonify(result)
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/api/teach_handoff/open", methods=["POST"])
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
        f"BUMI_CMD_PACK={os.environ.get('BUMI_CMD_PACK', 'z0x')}"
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
