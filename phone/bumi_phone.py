#!/usr/bin/env python3
"""
Bumi Phone — 手机原生机器人控制 v2.1
=====================================
架构: Phone(Termux) ──USB Hub──► Ethernet ──► Bumi(192.168.55.102)

纯 ctypes + libddsc.so。内置 HTTP + Web UI + 意图解析 + PWA。
所有操作记录到日志文件，可通过 Web UI /log 查看。

用法:
  export BUMI_LOCAL_IP=192.168.55.101   # USB 网卡 IP (可选)
  export BUMI_ROBOT_IP=192.168.55.102   # Bumi IP (可选)
  ./bumi_phone.py                       # 默认端口 9550
  ./bumi_phone.py --port 8080           # 自定义端口
"""

# ═══════════════════════════════════════════════════════════════
# 0. IMPORTS & PATHS
# ═══════════════════════════════════════════════════════════════
import sys, os, struct, time, json, logging, threading, re, ctypes, socket
import traceback, io
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler

HOME    = os.environ.get("HOME", "/data/data/com.termux/files/home")
APP_DIR = os.path.join(HOME, "bumi_app")
LOG_DIR = os.path.join(APP_DIR, "logs")
LIB     = os.path.join(HOME, "ci/lib/libddsc.so")
os.makedirs(LOG_DIR, exist_ok=True)

# ── File Logger ─────────────────────────────────────────────────────────────
LOG_FILE = os.path.join(LOG_DIR, f"bumi_{datetime.now():%Y%m%d_%H%M%S}.log")

class FileLogger:
    """Thread-safe file logger with ring buffer for Web UI."""
    def __init__(self, max_memory=500):
        self._lock = threading.Lock()
        self._file = None
        self._buffer = []        # recent entries for /log API
        self._max = max_memory
        try:
            self._file = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        except Exception:
            pass

    def write(self, msg: str) -> None:
        t = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        line = f"[{t}] {msg}"
        with self._lock:
            if self._file:
                try:
                    self._file.write(line + "\n")
                    self._file.flush()
                except Exception:
                    pass
            self._buffer.append((t, msg))
            if len(self._buffer) > self._max:
                self._buffer = self._buffer[-self._max:]

    def info(self, msg: str) -> None:   self.write(f"INFO  {msg}")
    def warn(self, msg: str) -> None:   self.write(f"WARN  {msg}")
    def error(self, msg: str) -> None:  self.write(f"ERROR {msg}")
    def dds(self, msg: str) -> None:    self.write(f"DDS   {msg}")
    def http(self, msg: str) -> None:   self.write(f"HTTP  {msg}")
    def cmd(self, msg: str) -> None:    self.write(f"CMD   {msg}")
    def state(self, msg: str) -> None:  self.write(f"STATE {msg}")

    def recent(self, n: int = 200) -> list:
        with self._lock:
            return list(self._buffer[-n:])

    def close(self) -> None:
        with self._lock:
            if self._file:
                self._file.close()
                self._file = None

LOG = FileLogger()
LOG.info(f"=== Bumi Phone v2.1 ===")
LOG.info(f"PID={os.getpid()}  HOME={HOME}")
LOG.info(f"Log: {LOG_FILE}")
LOG.info(f"libddsc: {LIB}")


# ═══════════════════════════════════════════════════════════════
# 1. DDS CONFIG (WiFi 桥接器方案 — 自动探测手机 WiFi IP)
# ═══════════════════════════════════════════════════════════════
ROBOT_IP  = os.environ.get("BUMI_ROBOT_IP", "192.168.55.102")
LOCAL_IP  = os.environ.get("BUMI_LOCAL_IP", "")  # 空 = 自动探测
BRIDGE_IP = os.environ.get("BUMI_BRIDGE", "")    # 可选: 旧 PC 桥接兜底 (已弃用)

def _detect_wifi_ip():
    """自动探测手机本机 IPv4 地址。

    用 UDP socket connect 到 Bumi 的 IP, 内核会自动选出
    能路由到 Bumi 网段的本地接口 IP。不依赖 ip 命令。
    """
    # 方法1: socket connect 到 ROBOT_IP, 让内核选源接口
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect((ROBOT_IP, 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            LOG.info(f"Auto-detect (socket): {ip}")
            return ip
    except Exception as e:
        LOG.warn(f"socket detect failed: {e}")

    # 方法2: 遍历接口 (备用, 依赖 ip 命令)
    candidates = []
    try:
        import subprocess as sp
        r = sp.run("ip -o addr show 2>/dev/null || ip addr show 2>/dev/null",
                   shell=True, capture_output=True, text=True, timeout=5)
        for line in r.stdout.split("\n"):
            m = re.search(r'inet\s+(\d+\.\d+\.\d+\.\d+)/(\d+)', line)
            if not m: continue
            ip = m.group(1)
            if ip.startswith("127."): continue
            ifm = re.search(r'^\d+:\s+(\S+)', line)
            ifname = ifm.group(1) if ifm else "?"
            candidates.append((ip, ifname))
    except Exception:
        pass

    for ip, ifname in candidates:
        if ip.startswith("192.168.55"):
            LOG.info(f"Auto-detect: {ifname} = {ip}")
            return ip
    for ip, ifname in candidates:
        if "docker" in ifname or "veth" in ifname or "tun" in ifname:
            continue
        LOG.info(f"Auto-detect: {ifname} = {ip}")
        return ip
    return ""

def _bridge_url(path=""):
    if not BRIDGE_IP: return ""
    if ":" in BRIDGE_IP: host, port = BRIDGE_IP.split(":", 1)
    else: host, port = BRIDGE_IP, "9551"
    return f"http://{host}:{port}{path}"

def _check_bridge():
    """Returns True if PC bridge is reachable."""
    if not BRIDGE_IP: return False
    try:
        import urllib.request
        r = urllib.request.urlopen(_bridge_url("/h"), timeout=2)
        return r.getcode() == 200
    except:
        return False

def _bridge_get(path="/s"):
    if not BRIDGE_IP: return None
    try:
        import urllib.request
        r = urllib.request.urlopen(_bridge_url(path), timeout=3)
        return json.loads(r.read()) if r.getcode() == 200 else None
    except:
        return None

def _bridge_post(path, data):
    if not BRIDGE_IP: return None
    try:
        import urllib.request
        req = urllib.request.Request(_bridge_url(path),
            data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"})
        r = urllib.request.urlopen(req, timeout=3)
        return json.loads(r.read()) if r.getcode() == 200 else None
    except:
        return None

# 探测本地 IP (未显式指定时)
if not LOCAL_IP:
    LOCAL_IP = _detect_wifi_ip()
    if not LOCAL_IP:
        LOCAL_IP = "127.0.0.1"
        LOG.warn("No WiFi IP detected, DDS may not work")

CONFIG_FILE = os.path.join(HOME, "dds_config.xml")
DDS_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<CycloneDDS>
  <Domain id="any">
    <General>
      <NetworkInterfaceAddress>{LOCAL_IP}</NetworkInterfaceAddress>
      <Transport>udp</Transport>
      <AllowMulticast>false</AllowMulticast>
    </General>
    <Discovery>
      <ParticipantIndex>auto</ParticipantIndex>
      <Peers><Peer address="{ROBOT_IP}"/></Peers>
    </Discovery>
    <Compatibility>
      <StandardsConformance>lax</StandardsConformance>
    </Compatibility>
  </Domain>
</CycloneDDS>"""

with open(CONFIG_FILE, "w") as f:
    f.write(DDS_XML)
os.environ["CYCLONEDDS_URI"] = f"file://{CONFIG_FILE}"
LOG.info(f"DDS config: {CONFIG_FILE}  (local {LOCAL_IP} -> Bumi {ROBOT_IP})")

# ═══════════════════════════════════════════════════════════════
# 2. LOAD libddsc.so + DECLARE C API
# ═══════════════════════════════════════════════════════════════
if not os.path.exists(LIB):
    LOG.error(f"libddsc.so NOT FOUND at {LIB}")
    LOG.error("Run: cd ~/bumi_app && bash setup.sh")
    sys.exit(1)
LOG.info(f"libddsc.so: {os.path.getsize(LIB)} bytes")

_dll = ctypes.CDLL(LIB)
LOG.info("libddsc.so loaded")

# ⚠️ dds_entity_t 是 int32_t 整数句柄, 不是指针!
# Participant: dds_create_participant(domain, qos, listener) -> dds_entity_t
_dll.dds_create_participant.argtypes = [
    ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
_dll.dds_create_participant.restype  = ctypes.c_int32
_dll.dds_delete.argtypes = [ctypes.c_int32]
_dll.dds_delete.restype  = ctypes.c_int32

# Topic: dds_create_topic(participant, descriptor, name, qos, listener) -> dds_entity_t
_dll.dds_create_topic.argtypes = [
    ctypes.c_int32, ctypes.c_void_p, ctypes.c_char_p,
    ctypes.c_void_p, ctypes.c_void_p]
_dll.dds_create_topic.restype  = ctypes.c_int32

# Writer: dds_create_writer(participant, topic, qos, listener) -> dds_entity_t
_dll.dds_create_writer.argtypes = [
    ctypes.c_int32, ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p]
_dll.dds_create_writer.restype  = ctypes.c_int32

# Reader: dds_create_reader(participant, topic, qos, listener) -> dds_entity_t
_dll.dds_create_reader.argtypes = [
    ctypes.c_int32, ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p]
_dll.dds_create_reader.restype  = ctypes.c_int32

# Write: dds_write(writer, data) -> dds_return_t (int32)
_dll.dds_write.argtypes = [ctypes.c_int32, ctypes.c_void_p]
_dll.dds_write.restype  = ctypes.c_int32

# Take: dds_take(reader, buf_ptrs, sample_infos, bufsz, maxs) -> dds_return_t
# ⚠️ bufsz 和 maxs 都是 uint32_t (4 字节)
_dll.dds_take.argtypes = [
    ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p,
    ctypes.c_uint32,  ctypes.c_uint32]
_dll.dds_take.restype  = ctypes.c_int32

# ═══════════════════════════════════════════════════════════════
# 3. CDR SERIALIZATION (verified against IDL, 2026-08-08)
# ═══════════════════════════════════════════════════════════════

def cdr_pack_cmd(hor: float, ver: float, action: int, data_idx: int = 0) -> bytes:
    """CDR-encode RobotControlCmd::ControlCmd v3.1.0 (32 bytes).
       axes=[x, y, z]=[ver, 0, hor].
       layout: double[3] + int32 + uint16 + 2pad = 8+8+8+4+2+2 = 32
    """
    return struct.pack("<dddiHxx",
                       ctypes.c_double(ver).value,
                       ctypes.c_double(0.0).value,
                       ctypes.c_double(hor).value,
                       ctypes.c_int32(action).value,
                       ctypes.c_uint16(data_idx).value)

def cdr_pack_setmode(mode: int) -> bytes:
    """CDR-encode RobotSetMode::SetMode (4 bytes, uint16 + 2pad)."""
    return struct.pack("<Hxx", ctypes.c_uint16(mode).value)

# ── CDR StatusData field offsets (all verified 2026-08-08) ──

OFF_ORI         = 0     # ori[4]        = 32 bytes
OFF_ORI_COV     = 32    # ori_cov[9]    = 72
OFF_ANG_VEL     = 104   # ang_vel[3]    = 24
OFF_ANG_VEL_COV = 128   # ang_vel_cov[9]= 72
OFF_LIN_ACC     = 200   # lin_acc[3]    = 24
OFF_LIN_ACC_COV = 224   # lin_acc_cov[9]= 72
# ImuData total: 296

OFF_JOY_AXES    = 296   # axes[2]       = 16
OFF_JOY_BUTTON  = 312   # button[14]    = 56
# JoyData total: 72  (subtotal 368)

OFF_BMS_TEMP    = 368   # uint16
OFF_BMS_ALARM   = 370   # uint16
OFF_BMS_SOC     = 372   # uint16
OFF_BMS_SOH     = 374   # uint16
# BmsState total: 8  (subtotal 376)

OFF_WORKMODE    = 376   # uint16
OFF_MOTORSTATE  = 378   # MotorStateArray (sequence)

def cdr_unpack_workmode(data: bytes) -> int:
    """Extract workmode uint16 from CDR StatusData at offset 376."""
    if len(data) < OFF_WORKMODE + 2:
        return -1
    return struct.unpack_from("<H", data, OFF_WORKMODE)[0]

def cdr_unpack_accel(data: bytes) -> list:
    """Extract linear_acc[3] double from CDR at offset 200."""
    if len(data) < OFF_LIN_ACC + 24:
        return [0.0, 0.0, 0.0]
    return [round(v, 3) for v in
            struct.unpack_from("<ddd", data, OFF_LIN_ACC)]

def cdr_unpack_battery_soc(data: bytes) -> int:
    if len(data) < OFF_BMS_SOC + 2:
        return -1
    return struct.unpack_from("<H", data, OFF_BMS_SOC)[0]

def cdr_unpack_battery_temp(data: bytes) -> int:
    if len(data) < OFF_BMS_TEMP + 2:
        return -1
    return struct.unpack_from("<H", data, OFF_BMS_TEMP)[0]

def cdr_unpack_motor_errors(data: bytes) -> dict:
    """Extract motor errors from CDR. Returns {motor_id: error_code}."""
    if len(data) < OFF_MOTORSTATE + 4:
        return {}
    seq_len = struct.unpack_from("<I", data, OFF_MOTORSTATE)[0]
    errors = {}
    off = OFF_MOTORSTATE + 4  # skip uint32 sequence length
    for i in range(seq_len):
        if off + 26 > len(data):
            break
        # MotorState: pos(8) vel(8) tau(8) motor_id(2) error(2) temp(4) + 0?
        # Actually: double(8) double(8) double(8) uint16(2) uint16(2) int32(4)
        # = 8+8+8+2+2+4 = 32. But there might be padding after error for alignment
        # Let's read: pos(8)+vel(8)+tau(8)=24, motor_id(2)+error(2)+temp(4)=8
        # Total = 32 bytes per MotorState
        motor_id = struct.unpack_from("<H", data, off + 24)[0]
        error    = struct.unpack_from("<H", data, off + 26)[0]
        if error != 0:
            errors[motor_id] = error
        off += 32
    return errors

# ═══════════════════════════════════════════════════════════════
# 4. ACTION REGISTRY
# ═══════════════════════════════════════════════════════════════
ACTIONS = {
     0: ("walk",        "走路",     "\U0001f6b6", "motion", True),
     1: ("swing",       "挥手",     "\U0001f44b", "preset", False),
     2: ("shake",       "握手",     "\U0001f91d", "preset", False),
     3: ("cheer",       "欢呼",     "\U0001f389", "preset", False),
     5: ("start",       "使能",     "\U0001f50c", "system", False),
     6: ("switch",      "准备",     "\U0001f527", "system", False),
     7: ("startteach",  "开始示教", "\\u23fa",    "teach",  True),
     8: ("saveteach",   "保存示教", "\U0001f4be", "teach",  False),
    10: ("playteach",   "播放示教", "\\u25b6",    "teach",  True),
    11: ("dance",       "舞蹈1",    "\U0001f483", "preset", True),
    12: ("falltostand", "起身",     "\\u2b06",    "motion", True),
    13: ("standtofall", "躺下",     "\\u2b07",    "motion", True),
    14: ("dance1",      "舞蹈2",    "\U0001f57a", "preset", True),
    15: ("dance2",      "舞蹈3",    "\U0001faa9", "preset", True),
    16: ("tear",        "擦泪",     "\U0001f622", "preset", False),
    17: ("default",     "停止",     "\U0001f6d1", "system", False),
}

MODE_NAMES = {
    0:"使能",   1:"准备",   2:"走路",   5:"舞蹈",
    8:"打招呼", 9:"握手",  10:"欢呼",  11:"开始示教",
   12:"结束示教", 14:"保存示教1", 23:"播放示教", 26:"保护",
   27:"倒地起身", 28:"起身倒地", 29:"保存示教2", 30:"失能",
   31:"舞蹈1",  32:"舞蹈2", 33:"擦泪",
}

# ═══════════════════════════════════════════════════════════════
# 5. NETWORK CHECK
# ═══════════════════════════════════════════════════════════════
def check_network() -> dict:
    """Check network interfaces. Returns status dict."""
    info = {"interfaces": [], "has_bumi_subnet": False, "ips": []}
    try:
        import subprocess as sp
        r = sp.run("ip addr show 2>/dev/null || ifconfig 2>/dev/null",
                   shell=True, capture_output=True, text=True, timeout=5)
        for line in r.stdout.split("\n"):
            # Extract IPs
            m = re.search(r'inet\s+(\d+\.\d+\.\d+\.\d+)', line)
            if m:
                ip = m.group(1)
                info["ips"].append(ip)
                if ip.startswith("192.168.55"):
                    info["has_bumi_subnet"] = True
            m = re.search(r'^\d+:\s+(\S+)', line)
            if m:
                info["interfaces"].append(m.group(1))
    except Exception as e:
        info["error"] = str(e)
    return info


# ═══════════════════════════════════════════════════════════════
# 6. DDS CONTROLLER (full logging)
# ═══════════════════════════════════════════════════════════════
class BumiDDS:

    def __init__(self):
        # handles
        self._dp  = None; self._mw  = None; self._cw  = None
        self._sr  = None; self._tm  = None; self._tc  = None
        self._ts  = None
        # state
        self._lock     = threading.Lock()
        self._running  = False
        self.mode        = -1
        self.battery     = -1
        self.battery_tmp = -1
        self.accel       = [0.0, 0.0, 0.0]
        self.motor_errs  = {}
        self.connected   = False
        self._init_at    = time.time()
        self._frames_in  = 0
        self._last_frame = 0
        self._cmd_count  = 0

    # ── init ────────────────────────────────────────────────────────
    def init(self) -> bool:
        LOG.info("=== DDS INIT START ===")
        t0 = time.time()
        try:
            # 1. Check lib
            LOG.info(f"libddsc.so: {LIB}  ({os.path.getsize(LIB)} bytes)")
            LOG.info(f"CYCLONEDDS_URI={os.environ.get('CYCLONEDDS_URI','?')}")

            # 2. Network
            net = check_network()
            LOG.info(f"Network: ifaces={net['interfaces']}  ips={net['ips']}  "
                     f"bumi_subnet={'OK' if net['has_bumi_subnet'] else 'NO'}")

            # 3. Participant
            LOG.dds("Creating participant...")
            self._dp = _dll.dds_create_participant(0, None, None)
            if not self._dp:
                LOG.error("dds_create_participant returned NULL")
                return False
            LOG.dds(f"Participant OK: {hex(id(self._dp))}")
            time.sleep(0.3)

            # 4. SetMode Topic + Writer
            LOG.dds("Creating SetMode writer (Control_Mode_Topic)...")
            self._tm = _dll.dds_create_topic(self._dp, None,
                                             b"Control_Mode_Topic", None, None)
            if not self._tm:
                LOG.error("SetMode topic NULL")
                return False
            self._mw = _dll.dds_create_writer(self._dp, self._tm, None, None)
            if not self._mw:
                LOG.error("SetMode writer NULL")
                return False
            LOG.dds("SetMode writer OK")

            # 5. ControlCmd Topic + Writer
            LOG.dds("Creating ControlCmd writer (Control_Cmd_Topic)...")
            self._tc = _dll.dds_create_topic(self._dp, None,
                                             b"Control_Cmd_Topic", None, None)
            if not self._tc:
                LOG.error("ControlCmd topic NULL")
                return False
            self._cw = _dll.dds_create_writer(self._dp, self._tc, None, None)
            if not self._cw:
                LOG.error("ControlCmd writer NULL")
                return False
            LOG.dds("ControlCmd writer OK")

            # 6. Status Topic + Reader
            LOG.dds("Creating Status reader (Robot_Status_Topic)...")
            self._ts = _dll.dds_create_topic(self._dp, None,
                                             b"Robot_Status_Topic", None, None)
            if not self._ts:
                LOG.error("Status topic NULL")
                return False
            self._sr = _dll.dds_create_reader(self._dp, self._ts, None, None)
            if not self._sr:
                LOG.error("Status reader NULL")
                return False
            LOG.dds("Status reader OK")

            # 7. Send SetMode(mode=1) — MUST be after all topics created
            raw = cdr_pack_setmode(1)
            buf = ctypes.create_string_buffer(raw)
            rc = _dll.dds_write(self._mw, ctypes.cast(buf, ctypes.c_void_p))
            rc_map = {0: "OK", -4: "TIMEOUT (no network?)", -1: "ERROR",
                      -2: "UNSUPPORTED", -3: "BAD_PARAMETER"}
            LOG.dds(f"SetMode(1) sent: rc={rc} ({rc_map.get(rc, '?')})")
            time.sleep(0.8)

            # 8. Start reader thread
            self._running = True
            self._reader_t = threading.Thread(target=self._reader_loop,
                                              daemon=True, name="dds-reader")
            self._reader_t.start()
            LOG.dds("Reader thread started")

            # 9. Wait for first status frame
            for i in range(100):
                if self.mode >= 0:
                    self.connected = True
                    elapsed = time.time() - t0
                    LOG.info(f"DDS init OK after {elapsed:.1f}s  "
                             f"mode={self.mode}({MODE_NAMES.get(self.mode,'?')})  "
                             f"battery={self.battery}%  accel={self.accel}")
                    return True
                time.sleep(0.1)

            elapsed = time.time() - t0
            LOG.error(f"No status after {elapsed:.1f}s. Check:")
            LOG.error(f"  1. Bumi powered on? Battery LED flowing?")
            LOG.error(f"  2. USB Ethernet cable plugged into Bumi RJ45 port?")
            LOG.error(f"  3. Phone USB hub has Ethernet?")
            LOG.error(f"  4. Phone eth0 IP = {LOCAL_IP}?")
            return False

        except Exception as e:
            LOG.error(f"DDS init exception: {e}")
            LOG.error(traceback.format_exc())
            return False

    # ── reader loop ──────────────────────────────────────────────────
    def _reader_loop(self) -> None:
        LOG.dds("Reader loop started")
        buf      = (ctypes.c_byte * 4096)()
        si       = (ctypes.c_byte * 64)()     # dds_sample_info_t (valid_data @ offset 32)
        ptrs     = (ctypes.c_void_p * 1)()    # ptr array for 1 sample
        BUF_SZ   = ctypes.c_uint32(4096)
        MAXS     = ctypes.c_uint32(1)
        last_log = 0
        while self._running:
            try:
                ptrs[0] = None
                n = _dll.dds_take(self._sr,
                                  ctypes.cast(ptrs, ctypes.c_void_p),
                                  ctypes.cast(si, ctypes.c_void_p),
                                  BUF_SZ, MAXS)
                if n <= 0 or not ptrs[0]:
                    time.sleep(0.002)
                    continue

                # dds_sample_info_t 布局:
                #   sample_state(4) + pad(4) + source_timestamp(8)
                #   + publication_handle(8) + instance_handle(8)
                #   -> valid_data 在 offset 32
                valid = struct.unpack_from("<I", si, 32)[0]
                if not valid:
                    time.sleep(0.002)
                    continue

                raw = bytes(ctypes.cast(ptrs[0], ctypes.POINTER(ctypes.c_byte * 4096)).contents)
                with self._lock:
                    prev = self.mode
                    self.mode        = cdr_unpack_workmode(raw)
                    self.battery     = cdr_unpack_battery_soc(raw)
                    self.battery_tmp = cdr_unpack_battery_temp(raw)
                    self.accel       = cdr_unpack_accel(raw)
                    self._frames_in += 1
                    self._last_frame = time.time()
                    # Unpack motor errors every 100 frames (~5Hz, cheap)
                    if self._frames_in % 100 == 0:
                        self.motor_errs = cdr_unpack_motor_errors(raw)

                if prev >= 0 and self.mode != prev and self.mode >= 0:
                    LOG.state(f"Mode {prev}->{self.mode} ({MODE_NAMES.get(self.mode,'?')})")

                # Periodic heartbeat log
                now = time.time()
                if now - last_log >= 60:
                    LOG.dds(f"Heartbeat: frames={self._frames_in}  "
                            f"mode={self.mode}  battery={self.battery}%  "
                            f"accel={self.accel}  errors={len(self.motor_errs)}")
                    last_log = now

            except Exception:
                time.sleep(0.01)

        LOG.dds("Reader loop stopped")

    # ── send command ─────────────────────────────────────────────────
    def send(self, action: int, ver: float = 0.0, hor: float = 0.0,
             data_idx: int = 0) -> bool:
        if not self._cw:
            LOG.error(f"send({action}) failed: writer is NULL")
            return False
        raw = cdr_pack_cmd(hor, ver, action, data_idx)
        buf = ctypes.create_string_buffer(raw)
        rc = _dll.dds_write(self._cw, ctypes.cast(buf, ctypes.c_void_p))
        ok = (rc == 0)
        name = ACTIONS[action][0] if action in ACTIONS else f"act={action}"
        self._cmd_count += 1
        if ok:
            LOG.cmd(f"#{self._cmd_count} {name}({action}) ver={ver:.1f} hor={hor:.1f} -> OK")
        else:
            LOG.error(f"#{self._cmd_count} {name}({action}) ver={ver:.1f} hor={hor:.1f} -> FAIL rc={rc}")
        return ok

    # ── shutdown ─────────────────────────────────────────────────────
    def shutdown(self) -> None:
        LOG.info("Shutting down DDS...")
        self._running = False
        if self._cw:
            try:
                raw = cdr_pack_cmd(0, 0, 17)  # DEFAULT
                buf = ctypes.create_string_buffer(raw)
                _dll.dds_write(self._cw, ctypes.cast(buf, ctypes.c_void_p))
                LOG.dds("Sent DEFAULT before shutdown")
            except Exception as e:
                LOG.error(f"Final DEFAULT failed: {e}")
        time.sleep(0.2)

        for name, h in [("mw", self._mw), ("cw", self._cw),
                        ("sr", self._sr), ("dp", self._dp)]:
            try:
                if h:
                    _dll.dds_delete(h)
                    LOG.dds(f"Deleted {name}")
            except Exception as e:
                LOG.error(f"Delete {name}: {e}")

        LOG.info(f"DDS shutdown complete.  "
                 f"frames={self._frames_in}  cmds={self._cmd_count}  "
                 f"uptime={int(time.time()-self._init_at)}s")

    # ── state ────────────────────────────────────────────────────────
    def get_state(self) -> dict:
        with self._lock:
            a = self.accel
            if abs(a[2]) > 5.0:    pose = "standing"
            elif abs(a[0]) > 5.0:  pose = "lying"
            else:                   pose = "transitional"
            return {
                "mode":          self.mode,
                "mode_name":     MODE_NAMES.get(self.mode, "?"),
                "battery":       self.battery,
                "battery_temp":  self.battery_tmp,
                "accel":         a,
                "pose":          pose,
                "motor_errors":  len(self.motor_errs),
                "connected":     self.connected,
                "frames_in":     self._frames_in,
                "cmds_sent":     self._cmd_count,
                "uptime":        int(time.time() - self._init_at),
                "bridge":        _check_bridge() if not self.connected else False,
            }


# ═══════════════════════════════════════════════════════════════
# 7. INTENT PARSER
# ═══════════════════════════════════════════════════════════════
def parse_intent(text: str) -> tuple:
    t = text.lower().strip()
    if re.search(r'(使能|上电|enable|激活|加电)', t):
        return ("start", 5, 0.0, 0.0)
    if re.search(r'(准备|switch|standby|就绪)', t):
        return ("switch", 6, 0.0, 0.0)
    if re.search(r'(停止|停下|stop|停|别动|不要动)', t):
        return ("default", 17, 0.0, 0.0)
    if re.search(r'(起身|站起来|起立|stand|站立)', t):
        return ("falltostand", 12, 0.0, 0.0)
    if re.search(r'(躺下|坐下|sit|卧倒|趴下|蹲下)', t):
        return ("standtofall", 13, 0.0, 0.0)
    spd_m = re.search(r'[-]?(\d+\.?\d*)', t)
    spd = float(spd_m.group(1)) if spd_m else 0.2
    spd = max(-1.0, min(1.0, spd))
    if re.search(r'(后退|往后|向后|倒退)', t):
        spd = -abs(spd)
    if re.search(r'(跑步|快跑|run|狂奔)', t):
        spd = max(abs(spd), 0.5)
    if re.search(r'(走|walk|前进|往前|向前)', t):
        return ("walk", 0, spd, 0.0)
    if re.search(r'(挥手|招手|wave|摆手|再见|你好)', t):
        return ("swing", 1, 0.3, 0.0)
    if re.search(r'(握手|shake)', t):
        return ("shake", 2, 0.3, 0.0)
    if re.search(r'(欢呼|庆祝|cheer|雀跃)', t):
        return ("cheer", 3, 0.3, 0.0)
    if re.search(r'(擦泪|抹眼泪|tear|哭)', t):
        return ("tear", 16, 0.3, 0.0)
    if re.search(r'(舞蹈3|舞3|dance2)', t):
        return ("dance2", 15, 0.3, 0.0)
    if re.search(r'(舞蹈2|舞2|dance1)', t):
        return ("dance1", 14, 0.3, 0.0)
    if re.search(r'(舞蹈|跳舞|dance|蹦迪)', t):
        return ("dance", 11, 0.3, 0.0)
    if re.search(r'(开始示教|录制|startteach|录像)', t):
        return ("startteach", 7, 0.0, 0.0)
    if re.search(r'(保存示教|save)', t):
        return ("saveteach", 8, 0.0, 0.0)
    if re.search(r'(播放示教|回放|playteach|重放)', t):
        return ("playteach", 10, 0.3, 0.0)
    return ("unknown", None, 0.0, 0.0)


# ═══════════════════════════════════════════════════════════════
# 8. WEB UI  (dark theme, mobile-first, PWA)
# ═══════════════════════════════════════════════════════════════

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
<stop offset="0%" stop-color="#1a1a3e"/><stop offset="100%" stop-color="#0a0a14"/>
</linearGradient></defs><rect width="512" height="512" rx="100" fill="url(#g)"/>
<rect x="180" y="130" width="152" height="140" rx="28" fill="none" stroke="#4fc3f7" stroke-width="10"/>
<circle cx="228" cy="190" r="16" fill="#4fc3f7"/><circle cx="284" cy="190" r="16" fill="#4fc3f7"/>
<rect x="226" y="220" width="60" height="6" rx="3" fill="#4fc3f7"/>
<line x1="256" y1="130" x2="256" y2="80" stroke="#4fc3f7" stroke-width="8" stroke-linecap="round"/>
<circle cx="256" cy="72" r="12" fill="#ec407a"/>
<rect x="210" y="280" width="92" height="100" rx="18" fill="none" stroke="#4fc3f7" stroke-width="8"/>
<text x="256" y="440" text-anchor="middle" fill="#4fc3f7" font-family="sans-serif" font-size="52" font-weight="700">BUMI</text>
</svg>"""

MANIFEST = {"name":"Bumi Control","short_name":"Bumi","start_url":"/",
    "display":"standalone","orientation":"portrait",
    "background_color":"#0a0a14","theme_color":"#0a0a14",
    "icons":[{"src":"/i","sizes":"512x512","type":"image/svg+xml",
              "purpose":"any maskable"}]}

UI_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no,viewport-fit=cover">
<title>Bumi</title>
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="Bumi">
<meta name="theme-color" content="#0a0a14">
<link rel="manifest" href="/m">
<link rel="apple-touch-icon" sizes="180x180" href="/i">
<style>
:root{--bg:#0a0a14;--card:#141428;--bdr:#252540;--tx:#ccc;--dim:#777;
  --bl:#4fc3f7;--gr:#4caf50;--rd:#f44336;--or:#ff9800}
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;
  background:var(--bg);color:var(--tx);min-height:100vh;
  padding:max(8px,env(safe-area-inset-top)) 10px max(20px,env(safe-area-inset-bottom))}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
@keyframes flash{0%{filter:brightness(2)}100%{filter:brightness(1)}}

/* ── Connection Bar ── */
.cbar{display:flex;align-items:center;gap:10px;background:var(--card);
  border-radius:14px;padding:12px 14px;margin-bottom:8px}
.cbar .dot{width:14px;height:14px;border-radius:50%;flex-shrink:0;transition:background .3s}
.dot.off{background:#555}
.dot.on{background:var(--gr);box-shadow:0 0 12px rgba(76,175,80,.5);animation:pulse 2s infinite}
.dot.warn{background:var(--or)}
.dot.err{background:var(--rd);box-shadow:0 0 10px rgba(244,67,54,.4)}
.cbar .ci{flex:1;min-width:0}
.cbar .ci .t{font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.cbar .ci .s{font-size:10px;color:var(--dim)}
.cbar .ct{font-size:10px;color:var(--dim);text-align:right;flex-shrink:0}

/* ── Status Cards ── */
.scards{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin:8px 0}
.scard{background:var(--card);border-radius:10px;padding:8px;text-align:center;transition:filter .3s}
.scard .val{font-size:17px;font-weight:700;line-height:1.2;word-break:break-word}
.scard .lbl{font-size:9px;color:var(--dim);margin-top:2px}
.scard.flash{animation:flash .4s ease-out}
.scard.mode1 .val{color:var(--gr)}
.scard.mode26 .val{color:var(--rd)}
.scard.mode27 .val{color:var(--or)}

/* ── Tabs ── */
.tabs{display:flex;gap:2px;margin:10px 0}
.tab{flex:1;padding:8px;text-align:center;font-size:11px;color:var(--dim);
  background:var(--card);border:1px solid var(--bdr);cursor:pointer;border-radius:8px 8px 0 0}
.tab.active{color:var(--tx);border-bottom-color:transparent;font-weight:600}

/* ── Panels ── */
.panel{display:none}
.panel.active{display:block}

/* ── Sections ── */
.sec{margin:10px 0;margin-top:0}
.sec-h{font-size:10px;color:var(--dim);letter-spacing:2px;
  border-bottom:1px solid var(--bdr);padding:4px 0;margin-bottom:6px;
  display:flex;justify-content:space-between}

/* ── Buttons ── */
.btns{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}
.btns.c2{grid-template-columns:repeat(2,1fr)}
.btn{background:var(--card);border:1px solid var(--bdr);border-radius:12px;
  padding:12px 4px;color:var(--tx);font-size:12px;cursor:pointer;text-align:center;
  transition:all .12s;-webkit-tap-highlight-color:transparent;
  display:flex;flex-direction:column;align-items:center;gap:3px;user-select:none}
.btn .ic{font-size:22px;line-height:1}
.btn .nm{font-size:11px}
.btn:active{transform:scale(.94);filter:brightness(1.3)}
.btn.danger{border-color:#e6510080;background:#1a1210}
.btn.system{background:#1a1a1a;border-color:#444}
.btn.preset{border-color:#7b1fa280;background:#1a1020}
.btn.teach{border-color:#00838f80;background:#102020}

/* ── LLM ── */
.llm{display:flex;gap:6px;margin:8px 0;position:sticky;bottom:0;
  background:var(--bg);padding:6px 0}
.llm input{flex:1;background:var(--card);border:1px solid var(--bdr);
  border-radius:12px;padding:10px 14px;color:var(--tx);font-size:15px;outline:none}
.llm input:focus{border-color:var(--bl)}
.llm button{background:var(--bl);color:#000;border:none;border-radius:12px;
  padding:10px 16px;font-size:15px;font-weight:600;cursor:pointer}
.llm-hint{font-size:9px;color:var(--dim);text-align:center;margin-top:3px}

/* ── Log (tab content) ── */
.log{background:var(--card);border-radius:10px;padding:6px 10px;margin:8px 0;
  max-height:50vh;overflow-y:auto;font-size:10px;font-family:monospace}
.log div{padding:2px 0;border-bottom:1px solid rgba(255,255,255,.03)}
.log .t{color:#555;margin-right:6px}

/* ── Modal ── */
.modal{display:none;position:fixed;top:0;left:0;right:0;bottom:0;
  background:rgba(0,0,0,.85);z-index:999;justify-content:center;align-items:center}
.modal.on{display:flex}
.modal .box{background:var(--card);border:2px solid var(--rd);border-radius:16px;
  padding:24px;max-width:300px;width:90%;text-align:center}
.modal .box h2{color:var(--rd);margin-bottom:8px;font-size:17px}
.modal .box p{color:var(--tx);margin-bottom:16px;font-size:14px;line-height:1.4}
.modal .box .acts{display:flex;gap:8px}
.modal .box .acts button{flex:1;padding:12px;border:none;border-radius:10px;
  font-size:14px;cursor:pointer;font-weight:600}
.modal .yes{background:var(--rd);color:#fff}
.modal .no{background:#333;color:var(--tx)}
.ft{text-align:center;font-size:9px;color:var(--dim);padding:10px 0}
</style></head><body>

<!-- Connection Bar -->
<div class="cbar" id="cbar">
  <div class="dot off" id="dot"></div>
  <div class="ci"><div class="t" id="ctitle">Searching...</div><div class="s" id="csub">Waiting for DDS</div></div>
  <div class="ct" id="ctime">--:--</div>
</div>

<!-- Status Cards -->
<div class="scards">
  <div class="scard" id="s-mode"><div class="val">--</div><div class="lbl">Mode</div></div>
  <div class="scard" id="s-batt"><div class="val">--</div><div class="lbl">Battery</div></div>
  <div class="scard" id="s-pose"><div class="val">--</div><div class="lbl">Pose</div></div>
</div>

<!-- Tabs -->
<div class="tabs">
  <div class="tab active" onclick="showTab('ctrl')">Control</div>
  <div class="tab" onclick="showTab('log')">Log</div>
</div>

<!-- Control Panel -->
<div class="panel active" id="panel-ctrl">
  <div class="sec"><div class="sec-h">SYSTEM</div>
    <div class="btns c2">
      <button class="btn system" onclick="S('start')"><span class="ic">&#x1f50c;</span><span class="nm">Enable</span></button>
      <button class="btn system" onclick="S('switch')"><span class="ic">&#x1f527;</span><span class="nm">Prepare</span></button>
      <button class="btn system" onclick="S('default')" style="grid-column:1/-1"><span class="ic">&#x1f6d1;</span><span class="nm">Stop</span></button>
    </div>
  </div>
  <div class="sec"><div class="sec-h">MOTION <span style="color:var(--rd);font-size:9px">confirm</span></div>
    <div class="btns">
      <button class="btn danger" onclick="C('walk')"><span class="ic">&#x1f6b6;</span><span class="nm">Walk</span></button>
      <button class="btn danger" onclick="C('falltostand')"><span class="ic">&#x2b06;</span><span class="nm">Stand</span></button>
      <button class="btn danger" onclick="C('standtofall')"><span class="ic">&#x2b07;</span><span class="nm">Sit</span></button>
    </div>
  </div>
  <div class="sec"><div class="sec-h">PRESETS</div>
    <div class="btns">
      <button class="btn preset" onclick="S('swing')"><span class="ic">&#x1f44b;</span><span class="nm">Wave</span></button>
      <button class="btn preset" onclick="S('shake')"><span class="ic">&#x1f91d;</span><span class="nm">Shake</span></button>
      <button class="btn preset" onclick="S('cheer')"><span class="ic">&#x1f389;</span><span class="nm">Cheer</span></button>
      <button class="btn preset" onclick="S('tear')"><span class="ic">&#x1f622;</span><span class="nm">Tear</span></button>
      <button class="btn preset" onclick="C('dance')"><span class="ic">&#x1f483;</span><span class="nm">Dance1</span></button>
      <button class="btn preset" onclick="C('dance1')"><span class="ic">&#x1f57a;</span><span class="nm">Dance2</span></button>
      <button class="btn preset" onclick="C('dance2')"><span class="ic">&#x1faa9;</span><span class="nm">Dance3</span></button>
    </div>
  </div>
  <div class="sec"><div class="sec-h">TEACH</div>
    <div class="btns c2">
      <button class="btn teach" onclick="C('startteach')"><span class="ic">&#x23fa;</span><span class="nm">Record</span></button>
      <button class="btn teach" onclick="S('saveteach')"><span class="ic">&#x1f4be;</span><span class="nm">Save</span></button>
      <button class="btn teach" onclick="C('playteach')"><span class="ic">&#x25b6;</span><span class="nm">Play</span></button>
    </div>
  </div>

  <div class="llm">
    <input type="text" id="llm-in" placeholder="stand up / wave / walk 0.3 / dance..."
      onkeydown="if(event.key==='Enter')L()" autocomplete="off" autocorrect="off">
    <button onclick="L()">Send</button>
  </div>
  <div class="llm-hint">Wave &middot; Stand &middot; Walk &middot; Dance &middot; Stop &middot; Shake &middot; Cheer &middot; Tear</div>
</div>

<!-- Log Panel -->
<div class="panel" id="panel-log">
  <div class="log" id="log"><div>Loading...</div></div>
  <button class="btn system" onclick="plog()" style="width:100%;margin-top:4px">Refresh Log</button>
</div>

<div class="ft">Bumi Phone v2.1 &middot; Zero PC</div>

<!-- Confirm Modal -->
<div class="modal" id="modal">
  <div class="box"><h2>CONFIRM</h2><p id="modal-msg"></p>
    <div class="acts">
      <button class="no" onclick="clm()">Cancel</button>
      <button class="yes" id="modal-go">OK</button>
    </div>
  </div>
</div>

<script>
let lm=-1, cs='', pf=0, ct='ctrl';
function ns(){return new Date().toLocaleTimeString()}
function fm(v,d){return v!=null?Number(v).toFixed(d):'--'}

function showTab(t){
  ct=t;
  document.querySelectorAll('.tab').forEach(function(e){e.classList.toggle('active',e.textContent.trim()===(t==='ctrl'?'Control':'Log'))});
  document.getElementById('panel-ctrl').classList.toggle('active',t==='ctrl');
  document.getElementById('panel-log').classList.toggle('active',t==='log');
  if(t==='log')plog();
}

function sc(s,t,sub){
  if(s===cs)return;cs=s;
  let d=document.getElementById('dot');d.className='dot '+s;
  document.getElementById('ctitle').textContent=t;
  document.getElementById('csub').textContent=sub;
  document.getElementById('ctime').textContent=ns();
}

async function S(a){
  try{
    let r=await fetch('/c',{method:'POST',body:JSON.stringify({action:a})});
    let d=await r.json();
    if(!d.ok)addLog('FAIL: '+a+' - '+(d.error||'?'),'var(--rd)');
  }catch(e){addLog('ERR: '+e,'var(--rd)')}
}

function C(a){
  let ms={'walk':'Walk - robot will move','falltostand':'STAND UP - robot will rise!',
    'standtofall':'LIE DOWN','dance':'Dance mode','dance1':'Dance mode 2',
    'dance2':'Dance mode 3','startteach':'Record teach','playteach':'Play saved teach'};
  document.getElementById('modal-msg').textContent=ms[a]||a;
  document.getElementById('modal-go').onclick=function(){clm();S(a)};
  document.getElementById('modal').classList.add('on');
}
function clm(){document.getElementById('modal').classList.remove('on')}

async function L(){
  let t=document.getElementById('llm-in').value.trim();if(!t)return;
  document.getElementById('llm-in').value='';
  try{
    let r=await fetch('/l',{method:'POST',body:JSON.stringify({text:t})});
    let d=await r.json();
    addLog('YOU: '+t+' → '+d.intent+(d.ok?'':''),d.ok?'var(--gr)':'var(--rd)');
  }catch(e){addLog('ERR: '+e,'var(--rd)')}
}

function addLog(msg,color){
  let l=document.getElementById('log');
  l.innerHTML+='<div style="color:'+(color||'#888')+'">'+msg+'</div>';
  l.scrollTop=l.scrollHeight;
}

async function poll(){
  try{
    let r=await fetch('/s',{signal:AbortSignal.timeout(3000)}),d=await r.json();
    if(!d.ok){pf++;if(pf>3)sc('err','Offline','Server unreachable');return}
    pf=0;
    let nc=d.connected===true,m=d.mode,mn=d.mode_name||'?';
    if(nc&&m>=0) sc('on','Robot Online','DDS direct - Mode '+m+' ('+mn+')');
    else if(d.bridge) sc('warn','PC Bridge Active','Commands via PC - Mode '+m+' ('+mn+')');
    else sc('warn','Offline','No DDS, no PC bridge');

    let mc=document.getElementById('s-mode');
    mc.className='scard'+(m==26?' mode26':m==1||m==0||m==27?' mode1':'');
    mc.querySelector('.val').textContent=m+'\n'+mn;
    if(lm>=0&&m!==lm){
      mc.classList.add('flash');setTimeout(function(){mc.classList.remove('flash')},400);
      if(ct==='ctrl')addLog('Mode: '+lm+' → '+m+' ('+mn+')','var(--bl)');
      if(m==26)addLog('PROTECTION!','var(--rd)');
      if(m==27)addLog('Standing up...','var(--or)');
    }
    lm=m;
    document.getElementById('s-batt').querySelector('.val').textContent=(d.battery>=0?d.battery+'%':'--');
    document.getElementById('s-pose').querySelector('.val').textContent=d.pose||'--';
    document.getElementById('ctime').textContent=ns();
  }catch(e){pf++;if(pf>3)sc('err','Offline','')}
}

async function plog(){
  try{
    let r=await fetch('/log'),es=await r.json();
    let l=document.getElementById('log'),h='';
    for(let e of es.slice(-50)){
      let c='#666';
      if(e.msg.startsWith('>>>'))c='var(--or)';
      if(e.msg.startsWith('YOU:'))c='var(--bl)';
      if(/Mode/.test(e.msg))c='var(--gr)';
      if(/FAIL|PROTECTION|ERROR/.test(e.msg))c='var(--rd)';
      if(/DDS|STATE|CMD/.test(e.msg))c='#888';
      h+='<div><span class="t">'+e.t+'</span><span style="color:'+c+'">'+e.msg+'</span></div>';
    }
    l.innerHTML=h||'<div>--</div>';l.scrollTop=l.scrollHeight;
  }catch(e){}
}
setInterval(poll,600);setInterval(plog,3000);poll();plog();
</script></body></html>"""


# ═══════════════════════════════════════════════════════════════
# 9. HTTP SERVER
# ═══════════════════════════════════════════════════════════════
bumi: BumiDDS | None = None

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _reply(self, code: int, body, ct: str = "application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ct)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.wfile.write(b)

    def _json(self, obj) -> str:
        return json.dumps(obj, ensure_ascii=False)

    def do_GET(self):
        p = self.path
        if p == "/":
            return self._reply(200, UI_HTML, "text/html; charset=utf-8")
        if p == "/s":
            if not bumi:
                return self._reply(200, self._json({"ok": False}))
            return self._reply(200, self._json({"ok": True, **bumi.get_state()}))
        if p == "/h":
            return self._reply(200, self._json({
                "ok": True, "status": ("connected" if bumi and bumi.connected else "no-robot"),
                "robot": (bumi.connected if bumi else False),
                "version": "2.1"}))
        if p == "/log":
            if not bumi:
                return self._reply(200, "[]")
            entries = LOG.recent(200)
            return self._reply(200, self._json(
                [{"t": t, "msg": m} for t, m in entries]))
        if p == "/m":
            return self._reply(200, self._json(MANIFEST))
        if p == "/i":
            return self._reply(200, ICON_SVG, "image/svg+xml")
        self._reply(404, "Not Found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            return self._reply(400, self._json({"ok": False, "error": "bad json"}))

        if self.path == "/c":
            an = data.get("action", "").strip().lower()
            aid = next((k for k, v in ACTIONS.items() if v[0] == an), None)
            if aid is None:
                LOG.http(f"CMD rejected: unknown action '{an}'")
                return self._reply(400, self._json(
                    {"ok": False, "error": f"unknown: {an}"}))
            ver = float(data.get("ver", 0))
            hor = float(data.get("hor", 0))
            if aid == 0 and ver == 0 and hor == 0:
                ver = 0.2

            # Try DDS first, fall back to bridge
            if bumi and bumi.connected:
                ok = bumi.send(aid, ver=ver, hor=hor)
                LOG.http(f"CMD-DDS {an}({aid}) ver={ver:.1f} -> {'OK' if ok else 'FAIL'}")
                return self._reply(200, self._json({"ok":ok,"action":an,"id":aid,"via":"dds"}))
            else:
                br = _bridge_post("/c", {"action":an,"ver":ver,"hor":hor})
                if br and br.get("ok"):
                    LOG.http(f"CMD-BRIDGE {an}({aid}) -> OK")
                    return self._reply(200, self._json({"ok":True,"action":an,"id":aid,"via":"bridge"}))
                LOG.http(f"CMD rejected: no DDS, no bridge (action={an})")
                return self._reply(503, self._json({"ok":False,"error":"no connection"}))

        if self.path == "/l":
            text = data.get("text", "").strip()
            if not text:
                return self._reply(400, self._json({"ok": False, "error": "no text"}))
            intent, aid, ver, hor = parse_intent(text)
            LOG.http(f"LLM '{text[:40]}' -> {intent}(id={aid}) v={ver:.1f}")
            if aid is not None:
                if bumi and bumi.connected:
                    bumi.send(aid, ver=ver, hor=hor)
                else:
                    _bridge_post("/l", {"text": text})
            return self._reply(200, self._json(
                {"ok": True, "text": text, "intent": intent,
                 "action_id": aid, "ver": ver, "hor": hor}))

        self._reply(404, "Not Found")


# ═══════════════════════════════════════════════════════════════
# 10. MAIN
# ═══════════════════════════════════════════════════════════════
def main() -> int:
    global bumi
    import argparse
    p = argparse.ArgumentParser(description="Bumi Phone Server v2.1")
    p.add_argument("--port", type=int, default=9550)
    p.add_argument("--local-ip",  default=LOCAL_IP)
    p.add_argument("--robot-ip",  default=ROBOT_IP)
    args = p.parse_args()

    LOG.info(f"=== Bumi Phone Server v2.1 ===")
    LOG.info(f"Config: {args.local_ip} -> {args.robot_ip}  port={args.port}")
    LOG.info(f"Python: {sys.version}")
    LOG.info(f"Platform: {sys.platform}  arch={os.uname().machine if hasattr(os,'uname') else '?'}")

    # Network check
    net = check_network()
    LOG.info(f"Network: ifaces={net['interfaces']}  ips={net['ips']}")
    if not net["has_bumi_subnet"]:
        LOG.warn("No 192.168.55.x interface! USB hub Ethernet may need setup.")
        LOG.warn("Run: bash ~/bumi_app/scripts/eth_setup.sh")

    # DDS
    LOG.info("Starting DDS...")
    bumi = BumiDDS()
    if not bumi.init():
        LOG.error("DDS init FAILED — running HTTP-only")
    else:
        s = bumi.get_state()
        LOG.info(f"Connected! mode={s['mode']}({s['mode_name']}) "
                 f"battery={s['battery']}% pose={s['pose']}")

    # HTTP
    addr = ("0.0.0.0", args.port)
    srv = HTTPServer(addr, Handler)
    LOG.info(f"Server: http://localhost:{args.port}")
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127.") and ":" not in ip:
                LOG.info(f"  URL: http://{ip}:{args.port}")
    except Exception:
        pass
    LOG.info("Ready. Open in browser -> Add to Home Screen.")

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        LOG.info("Interrupted")
    except Exception as e:
        LOG.error(f"Server crash: {e}\n{traceback.format_exc()}")
    finally:
        if bumi:
            bumi.shutdown()
        LOG.info("Exit")
        LOG.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
