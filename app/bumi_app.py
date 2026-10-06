#!/usr/bin/env python3
"""
Bumi — 语音控制机器人 App
Termux 一键启动，全程 App 内操作，无需 Bash
"""
import sys, os, base64, time, struct, ctypes, threading, subprocess, re

# ═══ Network Config ════════════════════════════════════════════════════

def setup_network():
    """配置 USB 网卡 IP，失败不阻塞"""
    if not ("ANDROID_ROOT" in os.environ or "TERMUX_VERSION" in os.environ):
        return {"ok": True, "ip": "PC模式"}
    try:
        info = subprocess.run(["ip", "addr"], capture_output=True, text=True).stdout
        eth = None
        for m in re.finditer(r"^(\d+): (eth\d+|usb\d+):", info, re.M):
            eth = m.group(2)
        if not eth:
            return {"ok": False, "msg": "未找到USB网卡"}
        ip = re.search(rf"{eth}.*?inet (192\.168\.55\.\d+)", info, re.S)
        if ip: return {"ok": True, "ip": ip.group(1), "eth": eth}
        os.system(f"ip addr add 192.168.55.100/24 dev {eth} 2>/dev/null")
        os.system(f"ip link set {eth} up 2>/dev/null")
        time.sleep(1)
        info2 = subprocess.run(["ip", "addr", "show", eth], capture_output=True, text=True).stdout
        if "192.168.55" in info2: return {"ok": True, "ip": "192.168.55.100", "eth": eth}
        return {"ok": False, "msg": f"{eth} 配置失败，请手动设置"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}

# ═══ DDS Client ═════════════════════════════════════════════════════════

class Dds:
    ACTIONS = {"wave": 1, "stop": 17}
    def __init__(self):
        self.dp = None; self.cmd_wr = None; self.dll = None
    def _load(self):
        if self.dll: return True
        for p in ["/data/data/com.termux/files/usr/lib/libddsc.so",
                   "/data/data/com.termux/files/home/lib/libddsc.so"]:
            if os.path.exists(p):
                self.dll = ctypes.CDLL(p); return True
        return False
    def init(self):
        if not self._load(): return False
        d = self.dll
        d.dds_create_participant.restype = ctypes.c_void_p
        d.dds_create_participant.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        d.dds_create_topic.restype = ctypes.c_void_p
        d.dds_create_topic.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        d.dds_create_writer.restype = ctypes.c_void_p
        d.dds_create_writer.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        d.dds_write.restype = ctypes.c_int
        d.dds_write.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        d.dds_delete.restype = ctypes.c_int
        d.dds_delete.argtypes = [ctypes.c_void_p]
        self.dp = d.dds_create_participant(0, None, None)
        if not self.dp: return False
        time.sleep(0.3)
        t = d.dds_create_topic(self.dp, None, b"Control_Mode_Topic", None, None, None)
        if t:
            w = d.dds_create_writer(self.dp, t, None, None)
            time.sleep(0.1)
            sm = struct.pack("<HH", 1, 0)
            buf = (ctypes.c_char * len(sm)).from_buffer_copy(sm)
            d.dds_write(w, ctypes.cast(buf, ctypes.c_void_p))
            time.sleep(0.2)
        t2 = d.dds_create_topic(self.dp, None, b"Control_Cmd_Topic", None, None, None)
        if t2:
            self.cmd_wr = d.dds_create_writer(self.dp, t2, None, None)
            time.sleep(0.1)
        return bool(self.cmd_wr)
    def send(self, code):
        if not self.cmd_wr or not self.dll: return False
        data = struct.pack("<dddiHxx", 0.0, 0.0, 0.0, code, 0)
        buf = (ctypes.c_char * len(data)).from_buffer_copy(data)
        return self.dll.dds_write(self.cmd_wr, ctypes.cast(buf, ctypes.c_void_p)) == 0

# ═══ Intent ═════════════════════════════════════════════════════════════

CMDS = [
    ("wave", 1,  r"挥手|挥挥手|招手|打招呼|[Hh][Ii]|你好|哈[喽囉]"),
    ("stop", 17, r"停[下止]|站住|别动|不动|halt|stop"),
]
def parse(text):
    for name, code, pat in CMDS:
        if re.search(pat, text.strip()): return name, code
    return None, None

# ═══ Flask App ══════════════════════════════════════════════════════════

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flask import Flask, request, jsonify, make_response, send_file
import requests as req

LLM = "https://tanqibot.up.railway.app"
TOKEN = os.getenv("BUMI_TOKEN", "test-token-123")
HDRS = {"x-device-token": TOKEN, "Authorization": f"Bearer {TOKEN}"}
IS_ANDROID = "ANDROID_ROOT" in os.environ or "TERMUX_VERSION" in os.environ
app = Flask(__name__)
robot = None
net_state = {"ok": False, "msg": "等待配置"}

@app.route("/")
def index():
    return HTML

HTML = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#0F0F23">
<link rel="manifest" href="/m">
<title>Bumi</title>
<style>
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#0F0F23;color:#E8E8F0;height:100dvh;display:flex;flex-direction:column;overscroll-behavior:none;user-select:none;-webkit-user-select:none}
.top{background:#131330;padding:12px 16px;text-align:center}
.top h1{font-size:20px;font-weight:700}
.st{display:flex;gap:8px;padding:8px 12px;background:#0B0B20;font-size:12px;align-items:center;flex-wrap:wrap;min-height:36px}
.st .g{color:#4ADE80}.st .r{color:#F87171}.st .y{color:#FBBF24}
.st button{font-size:11px;padding:4px 12px;border-radius:10px;border:none;background:#6C63FF;color:#fff;cursor:pointer;margin-left:auto}
.chat{flex:1;overflow-y:auto;padding:10px 12px;display:flex;flex-direction:column;gap:8px}
.msg{max-width:85%;padding:10px 14px;border-radius:16px;font-size:15px;line-height:1.4;animation:in .25s;word-break:break-word}
.u{align-self:flex-end;background:#2563EB;color:#fff;border-bottom-right-radius:4px}
.b{align-self:flex-start;background:#1E293B;color:#E0E0E0;border-bottom-left-radius:4px}
.a{align-self:flex-start;background:#166534;color:#86EFAC;font-size:13px;padding:6px 10px;border-radius:10px}
.btns{display:flex;gap:10px;padding:12px;background:#131330;justify-content:center;flex-wrap:wrap}
.btn{border:none;padding:14px 28px;border-radius:24px;font-size:16px;font-weight:700;cursor:pointer;touch-action:manipulation;color:#fff;background:#6C63FF;transition:.1s}
.btn.stp{background:#1E1E4E;font-size:14px;padding:10px 20px}
.btn:active{transform:scale(.93)}
.bot{background:#131330;padding:10px 16px 14px;display:flex;flex-direction:column;gap:10px}
.tbtn{flex:1;padding:18px;border:none;border-radius:28px;font-size:20px;font-weight:700;cursor:pointer;touch-action:manipulation;color:#fff;transition:.1s}
.tbtn.idle{background:linear-gradient(135deg,#DC2626,#B91C1C)}
.tbtn.rec{background:linear-gradient(135deg,#16A34A,#15803D);animation:pulse 1s infinite}
.tbtn.wait{background:#555;color:#999}.tbtn:disabled{background:#444;color:#888}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
@keyframes in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}
</style>
</head>
<body>
<div class="top"><h1>🤖 Bumi</h1></div>
<div class="st">
  <span id="net">📡</span>
  <span id="rs">🔌</span>
  <button onclick="connect()">🔄 重连</button>
</div>
<div class="chat" id="ch">
  <div class="msg b">👋 你好！<br>按住红色按钮说话，或点击挥手按钮</div>
</div>
<div class="btns">
  <button class="btn" onclick="sendCmd('挥挥手')">👋 挥手</button>
  <button class="btn stp" onclick="sendCmd('停下来')">⏹️ 停</button>
</div>
<div class="bot">
  <button class="tbtn idle" id="tb" ontouchstart="start(event)" ontouchend="stop(event)" onmousedown="start(event)" onmouseup="stop(event)" onmouseleave="stop(event)">🎤 按住说话</button>
</div>
<script>
if('serviceWorker' in navigator) navigator.serviceWorker.register('/sw');
let mr=null, audioChunks=[];
const chat=document.getElementById('ch');
chat.id='chat';

function addMsg(type,text){
  let d=document.createElement('div');
  d.className='msg '+type;
  d.textContent=text;
  document.getElementById('chat').appendChild(d);
  document.getElementById('chat').scrollTop=document.getElementById('chat').scrollHeight;
}

async function refresh(){
  try{
    let r=await fetch('/h');
    let d=await r.json();
    document.getElementById('net').innerHTML=d.net;
    document.getElementById('rs').innerHTML=d.dds;
  }catch(e){}
}

async function connect(){
  addMsg('b','🔌 正在连接机器人...');
  try{
    let r=await fetch('/connect');
    let d=await r.json();
    if(d.ok) addMsg('b','✅ 机器人已连接！');
    else addMsg('b','❌ '+d.m);
    refresh();
  }catch(e){addMsg('b','❌ 连接失败');}
}

(async function init(){
  refresh();
  setInterval(refresh, 8000);
  try{
    let stream=await navigator.mediaDevices.getUserMedia({audio:true});
    mr=new MediaRecorder(stream,{mimeType:'audio/webm'});
    mr.ondataavailable=e=>audioChunks.push(e.data);
    mr.onstop=()=>sendVoice();
  }catch(e){
    document.getElementById('tb').className='tbtn wait';
    document.getElementById('tb').textContent='🎤 需要麦克风权限';
  }
})();

function start(e){
  e.preventDefault();
  if(!mr) return;
  audioChunks=[];
  mr.start();
  document.getElementById('tb').className='tbtn rec';
  document.getElementById('tb').textContent='🔴 松开发送';
}

function stop(e){
  e.preventDefault();
  if(!mr || mr.state!=='recording') return;
  mr.stop();
  document.getElementById('tb').className='tbtn wait';
  document.getElementById('tb').textContent='⏳ 识别中...';
  document.getElementById('tb').disabled=true;
}

async function sendVoice(){
  let blob=new Blob(audioChunks,{type:'audio/webm'});
  addMsg('u','🎤 语音');
  try{
    let f=new FormData(); f.append('a',blob,'v.webm');
    let r=await fetch('/v',{method:'POST',body:f});
    let d=await r.json();
    if(d.t) addMsg('b',d.t);
    if(d.a) addMsg('a','🤖 '+d.a);
  }catch(e){addMsg('b','❌ '+e);}
  document.getElementById('tb').className='tbtn idle';
  document.getElementById('tb').textContent='🎤 按住说话';
  document.getElementById('tb').disabled=false;
}

async function sendCmd(cmd){
  addMsg('u',cmd);
  try{
    let r=await fetch('/c',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({t:cmd})});
    let d=await r.json();
    addMsg('b',d.t);
    if(d.a) addMsg('a','🤖 '+d.a);
  }catch(e){addMsg('b','❌ '+e);}
}
</script>
</body>
</html>"""

@app.route("/m")
def manifest():
    return jsonify({"name":"Bumi","short_name":"Bumi","start_url":"/","display":"standalone","background_color":"#0F0F23","theme_color":"#6C63FF"})

@app.route("/sw")
def sw():
    return make_response("""self.addEventListener('install',e=>caches.open('b1').then(c=>c.addAll(['/','/m'])));self.addEventListener('fetch',e=>e.respondWith(caches.match(e.request).then(r=>r||fetch(e.request))))""",200,{"Content-Type":"application/javascript"})

@app.route("/h")
def health():
    global net_state, robot
    now_net = setup_network()
    if now_net.get("ok"):
        net_state = now_net
    net_str = f"📡 {net_state.get('ip',net_state.get('msg','?'))}" if net_state.get("ok") else f"<span class=y>📡 {net_state.get('msg','未配置')}</span>"
    if robot and robot.cmd_wr:
        dds_str = "<span class=g>🟢 机器人</span>"
    else:
        dds_str = "<span class=r>🔴 未连接</span>"
    return {"net": net_str, "dds": dds_str, "ok": bool(robot and robot.cmd_wr)}

@app.route("/connect")
def connect():
    global net_state, robot
    net_state = setup_network()
    if not net_state.get("ok"): return {"ok": False, "m": net_state.get("msg","网络失败")}
    try:
        robot = Dds()
        if robot.init(): return {"ok": True, "m": "已连接"}
        return {"ok": False, "m": "DDS初始化失败，请确保网卡已连机器人"}
    except Exception as e: return {"ok": False, "m": str(e)[:80]}

@app.route("/l")
def llm():
    try: r = req.get(f"{LLM}/health", timeout=5); return {"ok": r.ok}
    except: return {"ok": False}

@app.route("/c", methods=["POST"])
def cmd():
    global robot
    t = (request.get_json() or {}).get("t","").strip()
    name, code = parse(t)
    if not name: return {"t": f"未识别: {t}", "a": ""}
    if robot and robot.cmd_wr:
        ok = robot.send(code)
        return {"t": f"{'✅' if ok else '❌'} {name}", "a": f"{name} {'✅' if ok else '❌'}"}
    return {"t": f"⚠️ {name} (未连接机器人，请点击🔄重连)", "a": ""}

@app.route("/v", methods=["POST"])
def voice():
    global robot
    a = request.files.get("a")
    if not a: return {"t": "未收到音频"}
    try:
        r = req.post(f"{LLM}/api/device/v1/voice", data=a.read(), headers={**HDRS, "Content-Type": "audio/webm"}, timeout=20)
        if r.ok:
            d = r.json(); text = d.get("text_response",""); act = ""
            if text:
                name, code = parse(text)
                if name and robot and robot.cmd_wr:
                    ok = robot.send(code); act = f"{name} {'✅' if ok else '❌'}"
            b64 = d.get("audio_base64")
            if b64 and IS_ANDROID:
                threading.Thread(target=_play, args=(b64,), daemon=True).start()
            return {"t": text, "a": act}
    except Exception as ex: return {"t": f"错误: {ex}"}
    return {"t": "无响应"}

def _play(b64):
    try:
        raw = base64.b64decode(b64)
        p = os.path.join(os.path.expanduser("~"), "bumi_app", "tts.mp3")
        with open(p, "wb") as f: f.write(raw)
        os.system(f"termux-open '{p}' &")
    except: pass

def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=5000)
    args = p.parse_args()
    global net_state, robot

    print("=" * 45)
    print("  🤖 Bumi App")
    print("=" * 45)

    print("📡 配置网络...")
    net_state = setup_network()
    if net_state.get("ok"): print(f"  ✅ {net_state.get('ip')} ({net_state.get('eth','')})")
    else: print(f"  ⚠️ {net_state.get('msg')}")

    print("🔌 连接机器人...")
    try:
        robot = Dds()
        if robot.init(): print("  ✅ DDS 已连接")
        else: print("  ⚠️ 未连接，请在 App 中点击🔄重连")
    except Exception as ex: print(f"  ⚠️ {ex}")

    print(f"\n  📱 App 地址: http://localhost:{args.port}")
    print(f"  💡 添加到主屏幕即可变成独立 App")
    print("=" * 45)

    if IS_ANDROID:
        threading.Timer(1.5, lambda: os.system(
            f"termux-open http://localhost:{args.port} &"
        )).start()

    try:
        from waitress import serve
        serve(app, host="0.0.0.0", port=args.port)
    except ImportError:
        app.run(host="0.0.0.0", port=args.port, debug=False)

if __name__ == "__main__":
    main()
