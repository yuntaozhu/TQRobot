#!/usr/bin/env python3
"""
Bumi — 语音控制机器人 App (PWA)

Flask服务 + PWA manifest + Service Worker
手机Chrome打开一次 → 添加到主屏幕 → 变成独立App（无浏览器边框、全屏、有图标）
"""
import sys, os, io, base64, struct, threading, time, json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, request, jsonify, send_file, make_response
import requests as req

from app.intent_parser import parse_text, parse_llm_response
from app.audio_android import IS_ANDROID

BRIDGE_URL = os.getenv("BUMI_BRIDGE", "http://192.168.55.101:9550")
LLM_URL = "https://tanqibot.up.railway.app"
TOKEN = os.getenv("BUMI_DEVICE_TOKEN", "test-token-123")
HEADERS = {"x-device-token": TOKEN, "Authorization": f"Bearer {TOKEN}"}

app = Flask(__name__)

# ─── Manifest (PWA install) ───────────────────────────────────────────
@app.route("/manifest.json")
def manifest():
    return jsonify({
        "name": "Bumi 语音控制",
        "short_name": "Bumi",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0F0F23",
        "theme_color": "#6C63FF",
        "description": "语音控制Bumi机器人",
        "icons": [{
            "src": "/icon",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any maskable"
        }]
    })

@app.route("/icon")
def icon():
    """Generate simple robot icon PNG (no Pillow needed)."""
    import zlib, struct as _st
    # Build a 64x64 PNG with a purple robot face
    w, h = 64, 64
    def chunk(t, d):
        c = t + d
        return _st.pack(">I", len(d)) + c + _st.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)
    raw = b""
    for y in range(h):
        raw += b"\x00"  # filter none
        for x in range(w):
            cx, cy = x - 32, y - 32
            r2 = cx*cx + cy*cy
            # Outer circle
            if r2 < 28*28:
                # Face
                if 14 < y < 22 and abs(x-22) < 5 and (x-22)**2+(y-18)**2 < 25:
                    raw += b"\xFF\xFF\xFF\xFF"  # white eyes
                elif 14 < y < 22 and abs(x-42) < 5 and (x-42)**2+(y-18)**2 < 25:
                    raw += b"\xFF\xFF\xFF\xFF"
                elif abs(x-28) < 3 and abs(y-20) < 3:
                    raw += b"\x0F\x0F\x23\xFF"  # pupil
                elif abs(x-38) < 3 and abs(y-20) < 3:
                    raw += b"\x0F\x0F\x23\xFF"
                elif 34 < y < 44 and 20 < x < 44 and (x-32)*0.5+(y-32)*(y-32) < 80:
                    raw += b"\xFF\xFF\xFF\xFF"  # smile
                else:
                    raw += b"\x6C\x63\xFF\xFF"  # purple face
            else:
                raw += b"\x00\x00\x00\x00"  # transparent
    ihdr = _st.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    data = b"\x89PNG\r\n\x1A\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    return send_file(io.BytesIO(data), mimetype="image/png")

@app.route("/sw.js")
def service_worker():
    sw = """
const CACHE = 'bumi-v1';
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(['/','/manifest.json','/icon'])));
});
self.addEventListener('fetch', e => {
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request)));
});
"""
    resp = make_response(sw)
    resp.headers["Content-Type"] = "application/javascript"
    resp.headers["Service-Worker-Allowed"] = "/"
    return resp


# ─── HTML (App UI) ─────────────────────────────────────────────────────
HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="mobile-web-app-capable" content="yes">
<meta name="theme-color" content="#0F0F23">
<link rel="manifest" href="/manifest.json">
<title>Bumi</title>
<style>
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
  background:#0F0F23;color:#E8E8F0;height:100dvh;display:flex;flex-direction:column;
  overscroll-behavior:none;user-select:none;-webkit-user-select:none}
.header{background:#131330;padding:14px 16px;text-align:center;border-bottom:1px solid #1E1E4E}
.header h1{font-size:19px;font-weight:700}
.status{display:flex;justify-content:space-between;padding:8px 16px;background:#0B0B20;font-size:12px;color:#8888AA}
.status .ok{color:#4ADE80}
.chat{flex:1;overflow-y:auto;padding:10px 12px;display:flex;flex-direction:column;gap:6px}
.msg{max-width:85%;padding:10px 14px;border-radius:16px;font-size:15px;line-height:1.45;animation:in .25s}
.usr{align-self:flex-end;background:#2563EB;color:#fff;border-bottom-right-radius:4px}
.bot{align-self:flex-start;background:#1E293B;color:#E0E0E0;border-bottom-left-radius:4px}
.act{align-self:flex-start;background:#166534;color:#86EFAC;font-size:13px;padding:5px 10px;border-radius:10px;margin-left:4px}
.cmds{display:flex;flex-wrap:wrap;gap:8px;padding:10px 12px;background:#131330;justify-content:center}
.cmd-btn{background:#1E1E4E;color:#C8C8E8;border:1px solid #2A2A5E;padding:10px 16px;border-radius:22px;font-size:14px;
  cursor:pointer;white-space:nowrap;touch-action:manipulation;transition:.1s}
.cmd-btn:active{background:#6C63FF;transform:scale(.93)}
.bottom{background:#131330;padding:8px 12px 14px;display:flex;flex-direction:column;gap:10px}
.talk-row{display:flex;gap:10px;align-items:center}
.talk-btn{flex:1;padding:16px;border:none;border-radius:28px;font-size:18px;font-weight:700;color:#fff;
  cursor:pointer;touch-action:manipulation;transition:.12s}
.talk-btn:active{transform:scale(.95)}
.talk-btn.idle{background:linear-gradient(135deg,#DC2626,#B91C1C)}
.talk-btn.recording{background:linear-gradient(135deg,#16A34A,#15803D);animation:pulse 1s infinite}
.talk-btn.waiting{background:#555;color:#999}
.text-btn{width:48px;height:48px;border-radius:24px;border:2px solid #6C63FF;background:transparent;color:#6C63FF;font-size:22px;
  cursor:pointer;display:flex;align-items:center;justify-content:center}
.text-row{display:none;gap:8px}
.text-row.show{display:flex}
.text-row input{flex:1;padding:10px 16px;border-radius:22px;border:1px solid #444;background:#0F0F23;color:#fff;font-size:15px;outline:none}
.text-row input:focus{border-color:#6C63FF}
.send-btn{padding:10px 18px;border-radius:22px;border:none;background:#6C63FF;color:#fff;font-size:15px;font-weight:600;cursor:pointer}
.spin{width:18px;height:18px;border:2px solid #333;border-top:2px solid #6C63FF;border-radius:50%;animation:spin .6s linear infinite;margin-left:8px}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
@keyframes in{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:translateY(0)}}
@keyframes spin{to{transform:rotate(360deg)}}
</style>
</head>
<body>

<div class="header"><h1>🤖 Bumi 语音控制</h1></div>
<div class="status">
  <span id="robot">🔌 检查中...</span>
  <span id="llm">🌐 检查中...</span>
</div>

<div class="chat" id="chat"></div>

<div class="cmds">
  <button class="cmd-btn" style="background:#6C63FF;color:#fff;font-size:16px;font-weight:700;padding:14px 28px" onclick="sendCmd('挥挥手')">👋 挥手</button>
<button class="cmd-btn" onclick="sendCmd('停下来')">⏹️ 停</button>
</div>

<div class="bottom">
  <div class="talk-row">
    <button class="talk-btn idle" id="talk" onmousedown="startRecord()" onmouseup="stopRecord()" onmouseleave="stopRecord()"
      ontouchstart="startRecord(event)" ontouchend="stopRecord(event)">
      🎤 按住说话
    </button>
    <button class="text-btn" onclick="toggleText()">💬</button>
  </div>
  <div class="text-row" id="textRow">
    <input id="textInput" placeholder="输入命令，回车发送..." onkeypress="if(event.key==='Enter')sendText()">
    <button class="send-btn" onclick="sendText()">发送</button>
  </div>
</div>

<script>
if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js')}

let mr=null,chunks=[],chat=document.getElementById('chat');

(async function init(){
  try{let r=await fetch('/health');let d=await r.json();
    document.getElementById('robot').innerHTML=d.ok?'<span class="ok">🟢 '+d.robot+'</span>':'🔴 '+d.robot;
  }catch(e){document.getElementById('robot').textContent='🔴 离线'}
  try{let r=await fetch('/llm-health');
    document.getElementById('llm').innerHTML=r.ok?'<span class="ok">🟢 LLM</span>':'🔴 LLM';
  }catch(e){document.getElementById('llm').textContent='🔴 LLM'}
  try{
    let s=await navigator.mediaDevices.getUserMedia({audio:true});
    mr=new MediaRecorder(s,{mimeType:'audio/webm'});
    mr.ondataavailable=e=>chunks.push(e.data);
    mr.onstop=()=>sendVoice();
  }catch(e){document.getElementById('talk').className='talk-btn waiting';document.getElementById('talk').textContent='🎤 需要麦克风权限'}
  addMsg('bot','👋 你好！按住红色按钮说话，或点击快捷按钮控制机器人。')
})();

function startRecord(e){e.preventDefault();if(!mr)return;chunks=[];mr.start();
  document.getElementById('talk').className='talk-btn recording';document.getElementById('talk').textContent='🔴 松开发送'}
function stopRecord(e){e.preventDefault();if(!mr||mr.state!=='recording')return;mr.stop();
  document.getElementById('talk').className='talk-btn waiting';document.getElementById('talk').textContent='⏳ 识别中...';document.getElementById('talk').disabled=true}

async function sendVoice(){
  let blob=new Blob(chunks,{type:'audio/webm'});
  addMsg('usr','🎤 语音');
  try{
    let f=new FormData();f.append('audio',blob,'v.webm');
    let r=await fetch('/voice',{method:'POST',body:f});let d=await r.json();
    if(d.text)addMsg('bot',d.text);if(d.act)addAct(d.act);
  }catch(e){addMsg('bot','❌ '+e)}
  document.getElementById('talk').className='talk-btn idle';document.getElementById('talk').textContent='🎤 按住说话';document.getElementById('talk').disabled=false
}

function toggleText(){document.getElementById('textRow').classList.toggle('show');document.getElementById('textInput').focus()}

async function sendText(){
  let i=document.getElementById('textInput'),v=i.value.trim();if(!v)return;i.value='';
  addMsg('usr',v);
  try{
    let r=await fetch('/text',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:v})});
    let d=await r.json();
    if(d.text)addMsg('bot',d.text);if(d.act)addAct(d.act);
  }catch(e){addMsg('bot','❌ '+e)}
}

async function sendCmd(c){
  addMsg('usr',c);
  try{
    let r=await fetch('/text',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:c,direct:true})});
    let d=await r.json();
    if(d.text)addMsg('bot',d.text);if(d.act)addAct(d.act);
  }catch(e){addMsg('bot','❌ '+e)}
}

function addMsg(t,text){let d=document.createElement('div');d.className='msg '+(t==='usr'?'usr':'bot');d.textContent=text;chat.appendChild(d);chat.scrollTop=chat.scrollHeight}
function addAct(text){let d=document.createElement('div');d.className='act';d.textContent='🤖 '+text;chat.appendChild(d);chat.scrollTop=chat.scrollHeight}
</script>
</body>
</html>"""


# ─── API Routes ────────────────────────────────────────────────────────

def _cmd_robot(action, speed=0.3, turn=0.0):
    # ⚠️ 安全模式 — 只允许挥手
    if action not in ("wave", "stop"):
        print(f"[SAFETY] Blocked: {action}")
        return False
    try:
        r = req.post(f"{BRIDGE_URL}/cmd", json={"action": action, "speed": speed, "turn": turn}, timeout=3)
        return r.json().get("ok", False)
    except:
        return False


@app.route("/")
def index():
    return HTML


@app.route("/health")
def health():
    try:
        r = req.get(f"{BRIDGE_URL}/health", timeout=2)
        d = r.json()
        return {"ok": True, "robot": f"{d.get('mode_name','?')} 电{d.get('battery','?')}%"}
    except:
        return {"ok": False, "robot": "离线"}


@app.route("/llm-health")
def llm_health():
    try:
        r = req.get(f"{LLM_URL}/health", timeout=5)
        return {"ok": r.ok}
    except:
        return {"ok": False}


@app.route("/text", methods=["POST"])
def text():
    data = request.get_json() or {}
    text = data.get("text", "").strip()
    direct = data.get("direct", False)
    act = ""

    cmd = parse_text(text)
    if cmd and cmd.confidence > 0.7:
        ok = _cmd_robot(cmd.cmd_type.value, cmd.params.get("speed", 0.3), cmd.params.get("turn", 0.0))
        act = f"{cmd.cmd_type.value} ({cmd.confidence:.0%})" if ok else f"桥接离线"

    if direct:
        if cmd:
            return jsonify({"text": f"{'✅' if '离线' not in act else '⚠️'} {act}", "act": act})
        return jsonify({"text": f"❓ 未识别: '{text}'\n试试: 往前走 / 跳舞 / 挥手 / 停", "act": ""})

    # LLM chat
    reply = ""
    try:
        r = req.post(f"{LLM_URL}/api/device/v1/chat", json={"text": text},
                     headers={**HEADERS, "Content-Type": "application/json"}, timeout=15)
        if r.ok:
            reply = r.json().get("text_response", "")
    except:
        pass

    final = reply or (f"✅ {act}" if cmd else f"收到: {text}")
    return jsonify({"text": final, "act": act})


@app.route("/voice", methods=["POST"])
def voice():
    audio = request.files.get("audio")
    if not audio:
        return jsonify({"text": "未收到音频"})

    data = audio.read()
    try:
        r = req.post(f"{LLM_URL}/api/device/v1/voice", data=data,
                     headers={**HEADERS, "Content-Type": "audio/webm"}, timeout=20)
        if r.ok:
            d = r.json()
            text = d.get("text_response", "")
            act = ""
            cmd = parse_llm_response(d)
            if cmd:
                ok = _cmd_robot(cmd.cmd_type.value, cmd.params.get("speed", 0.3), cmd.params.get("turn", 0.0))
                act = f"{cmd.cmd_type.value}" if ok else "桥接离线"

            b64 = d.get("audio_base64")
            if b64:
                threading.Thread(target=_save_play, args=(b64,), daemon=True).start()

            return jsonify({"text": text, "act": act})
    except Exception as e:
        return jsonify({"text": f"语音服务错误: {e}"})

    return jsonify({"text": "识别失败"})


def _save_play(b64):
    try:
        raw = base64.b64decode(b64)
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tts.mp3")
        with open(p, "wb") as f:
            f.write(raw)
        if IS_ANDROID:
            os.system(f"termux-open '{p}' &")
    except:
        pass


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=5000)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--bridge", default=None)
    args = p.parse_args()

    global BRIDGE_URL
    if args.bridge:
        BRIDGE_URL = args.bridge

    print("=" * 50)
    print("  🤖 Bumi 语音控制 App (PWA)")
    print("=" * 50)
    print(f"  打开: http://localhost:{args.port}")
    print(f"  添加到主屏幕即可变成独立 App")
    print(f"  Bridge: {BRIDGE_URL}")
    print("=" * 50)

    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
