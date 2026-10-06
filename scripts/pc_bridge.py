#!/usr/bin/env python3
"""
PC Bridge — 手机→PC→Bumi 透明转发

PC 以太网连 Bumi (192.168.55.102)
手机 WiFi 连 PC  (192.168.1.x)
手机发 HTTP 命令到 PC:9551 → PC 转 DDS → Bumi

和手机 server API 完全兼容, 手机 App 切地址即可。
"""

import sys, os, time, json, logging, threading, struct, ctypes, re, socket
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler

# ── DDS config ──
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DDS_PATH = os.path.join(PROJECT_DIR, "bumi_control", "dds.xml")
XML = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<CycloneDDS><Domain id="any">'
       '<General><NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>'
       '<Transport>udp</Transport><AllowMulticast>false</AllowMulticast></General>'
       '<Discovery><ParticipantIndex>auto</ParticipantIndex>'
       '<Peers><Peer address="192.168.55.102"/></Peers></Discovery>'
       '<Compatibility><StandardsConformance>lax</StandardsConformance></Compatibility>'
       '</Domain></CycloneDDS>')

with open(DDS_PATH, "w") as f: f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES

# ── Logger ──
LOG_DIR = os.path.join(PROJECT_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, f"bridge_{datetime.now():%Y%m%d_%H%M%S}.log")

class Log:
    def __init__(self):
        self._f = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        self._buf = []
        self._lk = threading.Lock()
    def w(self, tag, msg):
        t = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"[{t}] {tag:5s} {msg}"
        with self._lk:
            self._f.write(line + "\n"); self._f.flush()
            self._buf.append((t, msg))
            if len(self._buf) > 300: self._buf = self._buf[-300:]
    def recent(self, n=100):
        with self._lk: return list(self._buf[-n:])

log = Log()

# ── DDS ──
class BridgeDDS:
    def __init__(self):
        self.dp = None; self.cw = None; self.sr = None
        self.mode = -1; self.battery = -1; self.accel = [0,0,0]
        self.connected = False; self._lk = threading.Lock()
        self._running = False; self._t0 = time.time()
        self.frames = 0

    def init(self):
        try:
            self.dp = DomainParticipant()
            qos = Qos(Policy.Reliability.Reliable(0))
            mt = Topic(self.dp, "Control_Mode_Topic", SetMode, qos=qos)
            mw = DataWriter(self.dp, mt)
            ct = Topic(self.dp, "Control_Cmd_Topic", ControlCmd, qos=qos)
            self.cw = DataWriter(self.dp, ct)
            st = Topic(self.dp, "Robot_Status_Topic", StatusData, qos=qos)
            self.sr = DataReader(self.dp, st)
            sm = SetMode(); sm.mode = uint16(1); mw.write(sm)
            time.sleep(0.8)
            self._running = True
            threading.Thread(target=self._reader, daemon=True).start()
            for _ in range(80):
                if self.mode >= 0: self.connected = True; return True
                time.sleep(0.1)
            return False
        except Exception as e:
            log.w("DDS", f"init failed: {e}"); return False

    def _reader(self):
        last_log = 0
        while self._running:
            try:
                ss = self.sr.take(1) or []
                for s in ss:
                    with self._lk:
                        self.mode = s.workmode
                        self.battery = s.bmsdata.battery_soc
                        self.accel = list(s.imudata.linear_acc)
                    self.frames += 1
                now = time.time()
                if now - last_log > 30:
                    log.w("DDS", f"frames={self.frames} mode={self.mode} batt={self.battery}%")
                    last_log = now
            except: time.sleep(0.01)

    def send(self, action, ver=0, hor=0):
        if not self.cw: return False
        cmd = ControlCmd()
        cmd.axes = [float(ver), 0.0, float(hor)]
        cmd.action = int(action); cmd.data = uint16(0)
        self.cw.write(cmd)
        return True

    def shutdown(self):
        if self.cw: self.send(17)
        self._running = False; time.sleep(0.2)
        if self.dp: self.dp = None

    def state(self):
        with self._lk:
            a = self.accel
            if abs(a[2]) > 5: pose = "standing"
            elif abs(a[0]) > 5: pose = "lying"
            else: pose = "transitional"
            return {"mode":self.mode, "mode_name":MODE_NAMES.get(self.mode,"?"),
                    "battery":self.battery, "accel":a, "pose":pose,
                    "connected":self.connected,
                    "uptime":int(time.time()-self._t0)}


# ── HTTP ──
ACTIONS = {
    0:("walk","走路",True), 1:("swing","挥手",False), 2:("shake","握手",False),
    3:("cheer","欢呼",False), 5:("start","使能",False), 6:("switch","准备",False),
    7:("startteach","开始示教",True), 8:("saveteach","保存示教",False),
    10:("playteach","播放示教",True), 11:("dance","舞蹈1",True), 12:("falltostand","起身",True),
    13:("standtofall","躺下",True), 14:("dance1","舞蹈2",True), 15:("dance2","舞蹈3",True),
    16:("tear","擦泪",False), 17:("default","停止",False),
}
_INTENT_MAP = {}
for k,v in ACTIONS.items(): _INTENT_MAP[v[0]] = k

bridge: BridgeDDS = None

class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _r(self, code, body, ct="application/json"):
        self.send_response(code); self.send_header("Content-Type", ct)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache"); self.end_headers()
        self.wfile.write((body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()))

    def do_GET(self):
        if self.path in ("/s","/state"):
            if not bridge: return self._r(200, {"ok":False})
            return self._r(200, {"ok":True, **bridge.state()})
        if self.path == "/h":
            if not bridge: return self._r(200, {"status":"no-controller"})
            return self._r(200, {"status":"robot" if bridge.connected else "no-robot",
                "robot":bridge.connected,"version":"bridge-1.0"})
        if self.path == "/log":
            return self._r(200, [{"t":t,"msg":m} for t,m in log.recent(100)])
        self._r(404, "not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length",0))
        data = json.loads(self.rfile.read(length)) if length else {}
        if self.path == "/c":
            if not bridge or not bridge.connected:
                return self._r(503, {"ok":False,"error":"robot offline"})
            an = data.get("action","").lower().strip()
            aid = _INTENT_MAP.get(an)
            if aid is None: return self._r(400, {"ok":False,"error":f"unknown:{an}"})
            ver = float(data.get("ver",0)); hor = float(data.get("hor",0))
            if aid == 0 and ver == 0 and hor == 0: ver = 0.2
            ok = bridge.send(aid, ver=ver, hor=hor)
            log.w("CMD", f"{an}({aid}) ver={ver:.1f} -> {'OK' if ok else 'FAIL'}")
            return self._r(200, {"ok":ok,"action":an,"id":aid})
        if self.path == "/l":
            if not bridge or not bridge.connected:
                return self._r(503, {"ok":False,"error":"robot offline"})
            text = data.get("text","").strip()
            if not text: return self._r(400, {"ok":False,"error":"no text"})
            intent, aid, ver, hor = _parse(text)
            log.w("LLM", f"'{text[:40]}' -> {intent}({aid}) v={ver:.1f}")
            if aid is not None: bridge.send(aid, ver=ver, hor=hor)
            return self._r(200, {"ok":True,"text":text,"intent":intent,"action_id":aid})
        self._r(404, "not found")

def _parse(t):
    t = t.lower().strip()
    if re.search(r'挥手|招手|wave|摆手|再见',t): return ("swing",1,0.3,0.0)
    if re.search(r'握手|shake',t): return ("shake",2,0.3,0.0)
    if re.search(r'欢呼|庆祝|cheer',t): return ("cheer",3,0.3,0.0)
    if re.search(r'擦泪|tear',t): return ("tear",16,0.3,0.0)
    spd = float(re.search(r'[-]?\d+\.?\d*',t).group()) if re.search(r'[-]?\d+\.?\d*',t) else 0.2
    spd = max(-1.0, min(1.0, spd))
    if re.search(r'后退|向后',t): spd = -abs(spd)
    if re.search(r'走|walk|前进|往前',t): return ("walk",0,spd,0.0)
    if re.search(r'舞蹈|跳舞|dance',t): return ("dance",11,0.3,0.0)
    if re.search(r'起身|站|stand',t): return ("falltostand",12,0.0,0.0)
    if re.search(r'躺|坐|sit',t): return ("standtofall",13,0.0,0.0)
    if re.search(r'停|stop',t): return ("default",17,0.0,0.0)
    if re.search(r'使能|enable',t): return ("start",5,0.0,0.0)
    if re.search(r'准备|switch',t): return ("switch",6,0.0,0.0)
    if re.search(r'示教|录制|teach|record',t): return ("startteach",7,0.0,0.0)
    if re.search(r'播放|play',t): return ("playteach",10,0.3,0.0)
    if re.search(r'保存|save',t): return ("saveteach",8,0.0,0.0)
    return ("unknown",None,0.0,0.0)


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=9551)
    args = p.parse_args()

    log.w("SYS", "=== PC Bridge v1.0 ===")
    log.w("SYS", f"DDS: 192.168.55.101 -> 192.168.55.102")
    log.w("SYS", f"HTTP: 0.0.0.0:{args.port}")

    global bridge
    bridge = BridgeDDS()
    if not bridge.init():
        log.w("SYS", "DDS FAILED - running HTTP-only (waiting for Bumi)")
    else:
        s = bridge.state()
        log.w("SYS", f"Connected! mode={s['mode']}({s['mode_name']}) batt={s['battery']}%")

    for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
        if not ip.startswith("127.") and ":" not in ip:
            log.w("SYS", f"Phone should connect to: http://{ip}:{args.port}")

    srv = HTTPServer(("0.0.0.0", args.port), H)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log.w("SYS", "Shutdown")
    finally:
        if bridge: bridge.shutdown()

if __name__ == "__main__":
    main()
