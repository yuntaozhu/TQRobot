#!/data/data/com.termux/files/usr/bin/python3
"""
Bumi Phone Server v3 — 手机主控 (cyclonedds 包, WiFi 桥接器)
=============================================================
用 cyclonedds Python 包 (与 PC 一致), 手机 WiFi 连桥接器直连 Bumi。

用法:
  python3.13 phone_server_v3.py
  浏览器: http://localhost:9550

依赖:
  python3.13 + cyclonedds 11.0.1 (已编译 libddsc 0.11.0)
"""

import os, sys, time, json, logging, threading, re, socket
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler

H = "/data/data/com.termux/files/home"
APP_DIR = f"{H}/bumi_app"
LOG_DIR = f"{APP_DIR}/logs"
os.makedirs(LOG_DIR, exist_ok=True)
os.environ["LD_LIBRARY_PATH"] = f"{H}/ci011/lib:" + os.environ.get("LD_LIBRARY_PATH", "")
sys.path.insert(0, APP_DIR)

# ── 日志 ──
LOG_FILE = os.path.join(LOG_DIR, f"bumi_{datetime.now():%Y%m%d_%H%M%S}.log")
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

# ── DDS 配置 ──
ROBOT_IP = os.environ.get("BUMI_ROBOT_IP", "192.168.55.102")

def detect_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((ROBOT_IP, 80)); return s.getsockname()[0]
    finally:
        s.close()

LOCAL_IP = detect_local_ip()
log.w("SYS", f"本机 IP: {LOCAL_IP}, Bumi: {ROBOT_IP}")

CONFIG = f"{H}/dds_config.xml"
with open(CONFIG, "w") as f:
    f.write(f"""<?xml version="1.0" encoding="UTF-8"?>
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
</CycloneDDS>""")
os.environ["CYCLONEDDS_URI"] = f"file://{CONFIG}"

# ── cyclonedds ──
from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy

from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES

# ── Action registry ──
ACTIONS = {
     0: ("walk", "走路", "🚶", True),
     1: ("swing", "挥手", "👋", False),
     2: ("shake", "握手", "🤝", False),
     3: ("cheer", "欢呼", "🎉", False),
     5: ("start", "使能", "🔌", False),
     6: ("switch", "准备", "🔧", False),
     7: ("startteach", "开始示教", "⏺️", True),
     8: ("saveteach", "保存示教", "💾", False),
    10: ("playteach", "播放示教", "▶️", True),
    11: ("dance", "舞蹈1", "💃", True),
    12: ("falltostand", "起身", "⬆️", True),
    13: ("standtofall", "躺下", "⬇️", True),
    14: ("dance1", "舞蹈2", "🕺", True),
    15: ("dance2", "舞蹈3", "🪩", True),
    16: ("tear", "擦泪", "😢", False),
    17: ("default", "停止", "🛑", False),
}

# ── DDS 控制器 ──
class BumiDDS:
    def __init__(self):
        self.dp = None; self.cw = None; self.sr = None; self.mw = None
        self.mode = -1; self.battery = -1; self.accel = [0,0,0]
        self.connected = False
        self._running = False; self._lk = threading.Lock()
        self._t0 = time.time(); self.frames = 0

    def init(self):
        try:
            self.dp = DomainParticipant()
            qos = Qos(Policy.Reliability.Reliable(0))
            mt = Topic(self.dp, "Control_Mode_Topic", SetMode, qos=qos)
            self.mw = DataWriter(self.dp, mt)
            ct = Topic(self.dp, "Control_Cmd_Topic", ControlCmd, qos=qos)
            self.cw = DataWriter(self.dp, ct)
            st = Topic(self.dp, "Robot_Status_Topic", StatusData, qos=qos)
            self.sr = DataReader(self.dp, st)
            self.mw.write(SetMode(mode=1))
            time.sleep(0.8)
            self._running = True
            threading.Thread(target=self._reader, daemon=True).start()
            for _ in range(100):
                if self.mode >= 0:
                    self.connected = True
                    log.w("DDS", f"连接成功! mode={self.mode} 电池={self.battery}%")
                    return True
                time.sleep(0.1)
            log.w("DDS", "10秒未收到状态")
            return False
        except Exception as e:
            log.w("DDS", f"init 失败: {e}")
            return False

    def _reader(self):
        last_log = 0
        while self._running:
            try:
                ss = self.sr.take(1) or []
                for s in ss:
                    with self._lk:
                        prev = self.mode
                        self.mode = s.workmode
                        self.battery = s.bmsdata.battery_soc
                        self.accel = list(s.imudata.linear_acc)
                    self.frames += 1
                    if prev >= 0 and self.mode != prev:
                        log.w("STATE", f"Mode {prev}->{self.mode} ({MODE_NAMES.get(self.mode,'?')})")
                now = time.time()
                if now - last_log > 60:
                    log.w("DDS", f"心跳 frames={self.frames} mode={self.mode} 电池={self.battery}%")
                    last_log = now
            except: time.sleep(0.01)

    def send(self, action, ver=0.0, hor=0.0):
        if not self.cw: return False
        try:
            cmd = ControlCmd(axes=[float(ver), 0.0, float(hor)], action=int(action), data=0)
            self.cw.write(cmd)
            name = ACTIONS.get(action, ("?",))[0]
            log.w("CMD", f">>> {name}({action}) v={ver:.1f} h={hor:.1f}")
            return True
        except Exception as e:
            log.w("CMD", f"send 失败: {e}")
            return False

    def shutdown(self):
        self._running = False
        if self.cw: self.send(17)
        time.sleep(0.2)

    def state(self):
        with self._lk:
            a = self.accel
            if abs(a[2]) > 5: pose = "standing"
            elif abs(a[0]) > 5: pose = "lying"
            else: pose = "transitional"
            return {"mode": self.mode, "mode_name": MODE_NAMES.get(self.mode,"?"),
                    "battery": self.battery, "accel": a, "pose": pose,
                    "connected": self.connected, "frames": self.frames,
                    "uptime": int(time.time()-self._t0)}


# ── 意图解析 ──
def parse_intent(t):
    t = t.lower().strip()
    if re.search(r'挥手|招手|wave|摆手|再见|你好', t): return ("swing", 1, 0.3, 0.0)
    if re.search(r'握手|shake', t): return ("shake", 2, 0.3, 0.0)
    if re.search(r'欢呼|庆祝|cheer', t): return ("cheer", 3, 0.3, 0.0)
    if re.search(r'擦泪|tear|哭', t): return ("tear", 16, 0.3, 0.0)
    if re.search(r'舞蹈3|舞3|dance2', t): return ("dance2", 15, 0.3, 0.0)
    if re.search(r'舞蹈2|舞2|dance1', t): return ("dance1", 14, 0.3, 0.0)
    if re.search(r'舞蹈|跳舞|dance', t): return ("dance", 11, 0.3, 0.0)
    if re.search(r'起身|站|stand', t): return ("falltostand", 12, 0.0, 0.0)
    if re.search(r'躺|坐|sit', t): return ("standtofall", 13, 0.0, 0.0)
    spd = re.search(r'[-]?\d+\.?\d*', t)
    spd = max(-1.0, min(1.0, float(spd.group()) if spd else 0.2))
    if re.search(r'后退|向后', t): spd = -abs(spd)
    if re.search(r'走|walk|前进|往前', t): return ("walk", 0, spd, 0.0)
    if re.search(r'停|stop', t): return ("default", 17, 0.0, 0.0)
    if re.search(r'使能|enable', t): return ("start", 5, 0.0, 0.0)
    if re.search(r'准备|switch', t): return ("switch", 6, 0.0, 0.0)
    if re.search(r'示教|录制|teach|record', t): return ("startteach", 7, 0.0, 0.0)
    if re.search(r'播放|play', t): return ("playteach", 10, 0.3, 0.0)
    if re.search(r'保存|save', t): return ("saveteach", 8, 0.0, 0.0)
    return ("unknown", None, 0.0, 0.0)


# ── Web UI (简洁移动端) ──
UI = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no,viewport-fit=cover">
<title>Bumi</title><meta name="theme-color" content="#0a0a14">
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:sans-serif;background:#0a0a14;color:#ccc;min-height:100vh;padding:10px}
.cbar{display:flex;align-items:center;gap:10px;background:#141428;border-radius:14px;padding:12px 14px;margin-bottom:8px}
.dot{width:14px;height:14px;border-radius:50%;background:#555}
.dot.on{background:#4caf50;box-shadow:0 0 12px rgba(76,175,80,.5);animation:p 2s infinite}
.dot.warn{background:#ff9800}
@keyframes p{0%,100%{opacity:1}50%{opacity:.5}}
.cbar .ci{flex:1}.cbar .t{font-size:13px;font-weight:700}.cbar .s{font-size:10px;color:#777}
.scards{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin:8px 0}
.scard{background:#141428;border-radius:10px;padding:8px;text-align:center}
.scard .v{font-size:18px;font-weight:700}.scard .l{font-size:9px;color:#777}
.sec{margin:10px 0}.sec-h{font-size:10px;color:#777;letter-spacing:2px;border-bottom:1px solid #252540;padding:4px 0;margin-bottom:6px}
.btns{display:grid;grid-template-columns:repeat(3,1fr);gap:6px}.btns.c2{grid-template-columns:repeat(2,1fr)}
.btn{background:#141428;border:1px solid #252540;border-radius:12px;padding:12px 4px;color:#ccc;font-size:12px;cursor:pointer;text-align:center;-webkit-tap-highlight-color:transparent;display:flex;flex-direction:column;align-items:center;gap:3px;user-select:none}
.btn .ic{font-size:22px}.btn:active{transform:scale(.94);filter:brightness(1.3)}
.btn.danger{border-color:#e6510080;background:#1a1210}.btn.sys{background:#1a1a1a}
.llm{display:flex;gap:6px;margin:8px 0;position:sticky;bottom:0;background:#0a0a14;padding:6px 0}
.llm input{flex:1;background:#141428;border:1px solid #252540;border-radius:12px;padding:10px 14px;color:#ccc;font-size:15px;outline:none}
.llm button{background:#4fc3f7;color:#000;border:none;border-radius:12px;padding:10px 16px;font-size:15px;font-weight:600}
.log{background:#141428;border-radius:10px;padding:6px 10px;margin:8px 0;max-height:140px;overflow-y:auto;font-size:10px;font-family:monospace}
.log div{padding:2px 0;border-bottom:1px solid #1a1a2e}.log .t{color:#555;margin-right:6px}
.ft{text-align:center;font-size:9px;color:#555;padding:10px 0}
</style></head><body>
<div class="cbar"><div class="dot" id="dot"></div><div class="ci"><div class="t" id="ctitle">连接中...</div><div class="s" id="csub"></div></div></div>
<div class="scards">
<div class="scard"><div class="v" id="s-mode">--</div><div class="l">模式</div></div>
<div class="scard"><div class="v" id="s-batt">--</div><div class="l">电量</div></div>
<div class="scard"><div class="v" id="s-pose">--</div><div class="l">姿态</div></div>
</div>
<div class="sec"><div class="sec-h">系统</div><div class="btns c2">
<button class="btn sys" onclick="S('start')"><span class="ic">🔌</span>使能</button>
<button class="btn sys" onclick="S('switch')"><span class="ic">🔧</span>准备</button>
<button class="btn sys" onclick="S('default')" style="grid-column:1/-1"><span class="ic">🛑</span>停止</button></div></div>
<div class="sec"><div class="sec-h">运动</div><div class="btns">
<button class="btn danger" onclick="S('walk')"><span class="ic">🚶</span>走路</button>
<button class="btn danger" onclick="S('falltostand')"><span class="ic">⬆️</span>起身</button>
<button class="btn danger" onclick="S('standtofall')"><span class="ic">⬇️</span>躺下</button></div></div>
<div class="sec"><div class="sec-h">预设动作</div><div class="btns">
<button class="btn" onclick="S('swing')"><span class="ic">👋</span>挥手</button>
<button class="btn" onclick="S('shake')"><span class="ic">🤝</span>握手</button>
<button class="btn" onclick="S('cheer')"><span class="ic">🎉</span>欢呼</button>
<button class="btn" onclick="S('tear')"><span class="ic">😢</span>擦泪</button>
<button class="btn" onclick="S('dance')"><span class="ic">💃</span>舞蹈1</button>
<button class="btn" onclick="S('dance1')"><span class="ic">🕺</span>舞蹈2</button>
<button class="btn" onclick="S('dance2')"><span class="ic">🪩</span>舞蹈3</button></div></div>
<div class="llm"><input type="text" id="in" placeholder="挥手 / 起身 / 走路0.3 / 跳舞..." onkeydown="if(event.key==='Enter')L()"><button onclick="L()">发</button></div>
<div class="log" id="log"></div><div class="ft">Bumi Phone v3</div>
<script>
let lm=-1,cs='';
function S(a){fetch('/c',{method:'POST',body:JSON.stringify({action:a})})}
async function L(){let t=document.getElementById('in').value.trim();if(!t)return;document.getElementById('in').value='';fetch('/l',{method:'POST',body:JSON.stringify({text:t})})}
async function poll(){try{let r=await fetch('/s'),d=await r.json();if(!d.ok)return;
let nc=d.connected,m=d.mode,mn=d.mode_name;
if(nc&&m>=0){if(cs!=='on'){cs='on';document.getElementById('dot').className='dot on';document.getElementById('ctitle').textContent='机器人在线 · Mode '+m+' ('+mn+')';}
else document.getElementById('ctitle').textContent='机器人在线 · Mode '+m+' ('+mn+')';}
else {cs='warn';document.getElementById('dot').className='dot warn';document.getElementById('ctitle').textContent='机器人离线';}
document.getElementById('s-mode').textContent=m+' '+mn;
document.getElementById('s-batt').textContent=(d.battery>=0?d.battery+'%':'--');
document.getElementById('s-pose').textContent=d.pose||'--';
if(lm>=0&&m!==lm){let l=document.getElementById('log');l.innerHTML+='<div>⚡ Mode '+lm+' → '+m+' ('+mn+')</div>';l.scrollTop=l.scrollHeight;}
lm=m;}catch(e){}}
async function plog(){try{let r=await fetch('/log'),es=await r.json();let l=document.getElementById('log'),h='';for(let e of es.slice(-20)){let c='#666';if(e.msg.startsWith('>>>'))c='#ff9800';if(/Mode/.test(e.msg))c='#4caf50';if(/FAIL|失败/.test(e.msg))c='#f44336';h+='<div><span class="t">'+e.t+'</span>'+e.msg+'</div>';}l.innerHTML=h||'<div>--</div>';l.scrollTop=l.scrollHeight;}catch(e){}}
setInterval(poll,600);setInterval(plog,2000);poll();plog();
</script></body></html>"""


# ── HTTP ──
bumi = None

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _r(self, code, body, ct="application/json"):
        self.send_response(code); self.send_header("Content-Type", ct)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache"); self.end_headers()
        self.wfile.write((body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()))

    def do_GET(self):
        if self.path == "/": return self._r(200, UI, "text/html; charset=utf-8")
        if self.path == "/s":
            if not bumi: return self._r(200, {"ok": False})
            return self._r(200, {"ok": True, **bumi.state()})
        if self.path == "/h":
            if not bumi: return self._r(200, {"status": "no-controller"})
            return self._r(200, {"status": "robot" if bumi.connected else "no-robot",
                                 "robot": bumi.connected, "version": "3.0"})
        if self.path == "/log":
            return self._r(200, [{"t":t,"msg":m} for t,m in log.recent(100)])
        self._r(404, "not found")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length)) if length else {}
        if self.path == "/c":
            if not bumi or not bumi.connected:
                return self._r(503, {"ok": False, "error": "robot offline"})
            an = data.get("action", "").strip().lower()
            aid = next((k for k,v in ACTIONS.items() if v[0]==an), None)
            if aid is None: return self._r(400, {"ok":False,"error":f"unknown:{an}"})
            ver = float(data.get("ver",0)); hor = float(data.get("hor",0))
            if aid == 0 and ver == 0 and hor == 0: ver = 0.2
            ok = bumi.send(aid, ver=ver, hor=hor)
            return self._r(200, {"ok":ok,"action":an,"id":aid})
        if self.path == "/l":
            if not bumi or not bumi.connected:
                return self._r(503, {"ok":False,"error":"robot offline"})
            text = data.get("text","").strip()
            intent, aid, ver, hor = parse_intent(text)
            log.w("LLM", f"'{text[:40]}' -> {intent}({aid})")
            if aid is not None: bumi.send(aid, ver=ver, hor=hor)
            return self._r(200, {"ok":True,"text":text,"intent":intent,"action_id":aid})
        self._r(404, "not found")


def main():
    import argparse
    p = argparse.ArgumentParser(); p.add_argument("--port", type=int, default=9550)
    args = p.parse_args()

    log.w("SYS", "=== Bumi Phone Server v3 (cyclonedds) ===")
    log.w("SYS", f"{LOCAL_IP} -> {ROBOT_IP} port={args.port}")

    global bumi
    bumi = BumiDDS()
    if not bumi.init():
        log.w("SYS", "DDS 失败, HTTP-only 模式")
    else:
        s = bumi.state()
        log.w("SYS", f"连接成功 mode={s['mode']}({s['mode_name']}) 电池={s['battery']}%")

    srv = HTTPServer(("0.0.0.0", args.port), H)
    log.w("SYS", f"Server: http://localhost:{args.port}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log.w("SYS", "Shutdown")
    finally:
        if bumi: bumi.shutdown()

if __name__ == "__main__":
    main()
