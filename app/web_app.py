#!/usr/bin/env python3
"""
Bumi Voice App — 语音控制机器人 (Web App)
手机浏览器打开 http://localhost:5000 即可使用
"""
import sys, os, io, base64, struct, threading, time, json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, render_template_string, request, jsonify, send_file
import requests as req

from app.intent_parser import parse_text, CommandType
from app.audio_android import IS_ANDROID

# ─── Config ────────────────────────────────────────────────────────────
BRIDGE_URL = os.getenv("BUMI_BRIDGE", "http://192.168.55.101:9550")
LLM_URL = "https://tanqibot.up.railway.app"
TOKEN = os.getenv("BUMI_DEVICE_TOKEN", "test-token-123")
HEADERS = {"x-device-token": TOKEN, "Authorization": f"Bearer {TOKEN}"}

app = Flask(__name__)

# ─── HTML ───────────────────────────────────────────────────────────────
HTML = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1,user-scalable=no">
<title>🤖 Bumi 语音控制</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#0f0f23;color:#e0e0e0;height:100dvh;display:flex;flex-direction:column;overflow:hidden}
.header{background:#1a1a3e;padding:12px 16px;text-align:center;border-bottom:2px solid #2a2a5e}
.header h1{font-size:20px;margin:0}
.status-bar{display:flex;justify-content:space-around;padding:8px;background:#151530;font-size:13px}
.status-bar span{color:#888}.status-bar .on{color:#4f4}
.chat{flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
.msg{max-width:85%;padding:10px 14px;border-radius:16px;font-size:15px;line-height:1.4;animation:fadeIn .3s}
.msg.user{align-self:flex-end;background:#2563eb;color:#fff;border-bottom-right-radius:4px}
.msg.bot{align-self:flex-start;background:#1e293b;color:#e0e0e0;border-bottom-left-radius:4px}
.msg.action{align-self:flex-start;background:#166534;color:#86efac;font-size:13px;padding:6px 10px}
.bottom{padding:8px 12px 12px;background:#1a1a3e;border-top:1px solid #2a2a5e;display:flex;flex-direction:column;gap:8px}
.controls{display:flex;gap:8px;align-items:center}
.btn{padding:12px 20px;border:none;border-radius:24px;font-size:16px;font-weight:600;cursor:pointer;touch-action:manipulation;transition:all .15s}
.btn:active{transform:scale(.95)}
.btn-talk{flex:1;background:#dc2626;color:#fff;font-size:18px;padding:16px}
.btn-talk.recording{background:#16a34a;animation:pulse 1s infinite}
.btn-talk:disabled{background:#555;color:#999}
.btn-text{flex:1;background:#3b82f6;color:#fff}
.btn-cmd{background:#1e293b;color:#e0e0e0;font-size:14px;padding:8px 14px;border-radius:20px;border:1px solid #333;white-space:nowrap}
.cmd-row{display:flex;flex-wrap:wrap;gap:6px;justify-content:center}
.text-row{display:none;gap:8px}
.text-row.active{display:flex}
.text-row input{flex:1;padding:10px 14px;border-radius:20px;border:1px solid #444;background:#0f0f23;color:#fff;font-size:15px}
.text-row .btn-send{background:#3b82f6;color:#fff;padding:10px 18px;border-radius:20px;border:none;font-size:15px}
.status{text-align:center;font-size:11px;color:#666;padding:4px}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.6}}
@keyframes fadeIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
.spinner{display:none;width:20px;height:20px;border:2px solid #333;border-top:2px solid #3b82f6;border-radius:50%;animation:spin .6s linear infinite;margin:auto}
.spinner.on{display:block}
@keyframes spin{to{transform:rotate(360deg)}}
</style>
</head>
<body>

<div class="header">
  <h1>🤖 Bumi 语音控制</h1>
</div>

<div class="status-bar">
  <span id="robot-status">🔌 检查中...</span>
  <span id="llm-status">🌐 检查中...</span>
</div>

<div class="chat" id="chat">
  <div class="msg bot">👋 你好！按住红色按钮说话，或用文字控制。</div>
</div>

<div class="bottom">
  <div class="cmd-row">
    <button class="btn-cmd" onclick="sendCmd('往前走')">⬆️ 前进</button>
    <button class="btn-cmd" onclick="sendCmd('往左转')">⬅️ 左转</button>
    <button class="btn-cmd" onclick="sendCmd('往右转')">➡️ 右转</button>
    <button class="btn-cmd" onclick="sendCmd('跳个舞')">💃 跳舞</button>
    <button class="btn-cmd" onclick="sendCmd('停下来')">⏹️ 停</button>
    <button class="btn-cmd" onclick="sendCmd('挥挥手')">👋 挥手</button>
  </div>

  <div class="controls">
    <button class="btn btn-talk" id="talkBtn" onmousedown="startRecord()" onmouseup="stopRecord()" onmouseleave="stopRecord()" ontouchstart="startRecord()" ontouchend="stopRecord()">
      🎤 按住说话
    </button>
    <button class="btn btn-text" onclick="toggleText()" style="min-width:56px">💬</button>
  </div>

  <div class="text-row" id="textRow">
    <input id="textInput" placeholder="输入命令..." onkeypress="if(event.key==='Enter')sendText()">
    <button class="btn-send" onclick="sendText()">发送</button>
  </div>

  <div class="status" id="micStatus">麦克风就绪</div>
</div>

<script>
let mediaRecorder = null;
let audioChunks = [];
let bridgeOk = false;
let chat = document.getElementById('chat');

// ── Init ──────────────────────────────────────────
async function init(){
  // Check robot bridge
  try{ let r=await fetch('/health'); let d=await r.json();
    document.getElementById('robot-status').innerHTML = d.ok ? '<span class="on">🟢 '+d.robot+'</span>' : '🔴 '+d.robot;
  }catch(e){ document.getElementById('robot-status').textContent='🔴 离线'; }

  // Check LLM
  try{ let r=await fetch('/llm-health');
    document.getElementById('llm-status').innerHTML = r.ok ? '<span class="on">🟢 LLM</span>' : '🔴 LLM';
  }catch(e){ document.getElementById('llm-status').textContent='🔴 LLM'; }

  // Setup mic
  try{
    let stream = await navigator.mediaDevices.getUserMedia({audio:true});
    mediaRecorder = new MediaRecorder(stream, {mimeType:'audio/webm'});
    mediaRecorder.ondataavailable = e => audioChunks.push(e.data);
    mediaRecorder.onstop = () => sendAudio();
    document.getElementById('micStatus').textContent = '麦克风就绪';
  }catch(e){
    document.getElementById('talkBtn').disabled = true;
    document.getElementById('micStatus').textContent = '⚠️ 需要麦克风权限';
  }
}
init();

// ── Recording ─────────────────────────────────────
function startRecord(){
  if(!mediaRecorder) return;
  audioChunks = [];
  mediaRecorder.start();
  document.getElementById('talkBtn').classList.add('recording');
  document.getElementById('talkBtn').textContent = '🔴 松开发送';
  document.getElementById('micStatus').textContent = '正在录音...';
}
function stopRecord(){
  if(!mediaRecorder || mediaRecorder.state !== 'recording') return;
  mediaRecorder.stop();
  document.getElementById('talkBtn').classList.remove('recording');
  document.getElementById('talkBtn').textContent = '⏳ 处理中...';
  document.getElementById('talkBtn').disabled = true;
  document.getElementById('micStatus').textContent = '正在识别...';
}

async function sendAudio(){
  let blob = new Blob(audioChunks, {type:'audio/webm'});
  addMsg('user', '🎤 语音消息');
  try{
    let form = new FormData();
    form.append('audio', blob, 'voice.webm');
    let r = await fetch('/voice', {method:'POST', body:form});
    let d = await r.json();
    if(d.text) addMsg('bot', d.text);
    if(d.action) addMsg('action', '🤖 '+d.action);
  }catch(e){
    addMsg('bot', '❌ 网络错误: '+e.message);
  }
  document.getElementById('talkBtn').disabled = false;
  document.getElementById('talkBtn').textContent = '🎤 按住说话';
  document.getElementById('micStatus').textContent = '麦克风就绪';
}

// ── Text / Quick Commands ─────────────────────────
function toggleText(){
  document.getElementById('textRow').classList.toggle('active');
  document.getElementById('textInput').focus();
}
async function sendText(){
  let inp = document.getElementById('textInput');
  let text = inp.value.trim();
  if(!text) return;
  inp.value = '';
  addMsg('user', text);
  try{
    let r = await fetch('/text', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text})});
    let d = await r.json();
    if(d.text) addMsg('bot', d.text);
    if(d.action) addMsg('action', '🤖 '+d.action);
  }catch(e){ addMsg('bot','❌ 错误: '+e.message); }
}

async function sendCmd(cmd){
  addMsg('user', cmd);
  try{
    let r = await fetch('/text', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:cmd, direct:true})});
    let d = await r.json();
    if(d.text) addMsg('bot', d.text);
    if(d.action) addMsg('action', '🤖 '+d.action);
  }catch(e){ addMsg('bot','❌ 错误: '+e.message); }
}

function addMsg(type, text){
  let div = document.createElement('div');
  div.className = 'msg '+type;
  div.textContent = text;
  chat.appendChild(div);
  chat.scrollTop = chat.scrollHeight;
}
</script>
</body>
</html>"""

# ─── Routes ──────────────────────────────────────────────────────────────

def _send_robot(action: str, speed=0.3, turn=0.0) -> str:
    """Send command to robot bridge. Returns action description."""
    try:
        r = req.post(f"{BRIDGE_URL}/cmd",
                      json={"action": action, "speed": speed, "turn": turn},
                      timeout=3)
        if r.ok:
            return f"执行: {action}"
        return f"机器人错误: {r.json().get('error','?')}"
    except Exception as e:
        return f"桥接未连接: {e}"


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/health")
def health():
    try:
        r = req.get(f"{BRIDGE_URL}/health", timeout=3)
        d = r.json()
        bat = d.get("battery", "?")
        return {"ok": True, "robot": f"模式{d.get('mode_name','?')} 电量{bat}%"}
    except Exception:
        return {"ok": False, "robot": "离线"}


@app.route("/llm-health")
def llm_health():
    try:
        r = req.get(f"{LLM_URL}/health", timeout=5)
        return {"ok": r.status_code == 200}, r.status_code
    except Exception:
        return {"ok": False}, 503


@app.route("/text", methods=["POST"])
def text():
    """Handle text input — parse intent, send to robot."""
    data = request.get_json() or {}
    text = data.get("text", "").strip()
    direct = data.get("direct", False)
    action_desc = ""
    robot_msg = ""

    if not text:
        return jsonify({"text": "请输入内容"})

    # 1. Intent parsing — direct mode: only keyword matching, no LLM
    cmd = parse_text(text)
    if cmd and cmd.confidence > 0.8:
        robot_msg = _send_robot(cmd.cmd_type.value,
                                cmd.params.get("speed", 0.3),
                                cmd.params.get("turn", 0.0))
        action_desc = f"{cmd.cmd_type.value} (置信度{cmd.confidence:.0%})"

    if direct:
        # Direct command mode — no LLM, just robot action
        if not cmd:
            return jsonify({"text": f"❓ 未识别命令: '{text}'\n试试: 往前走 / 跳舞 / 挥手 / 停", "action": ""})
        return jsonify({"text": f"✅ {action_desc}\n{robot_msg}", "action": robot_msg})

    # 2. Send to LLM for natural reply
    try:
        r = req.post(f"{LLM_URL}/api/device/v1/chat",
                      json={"text": text},
                      headers={**HEADERS, "Content-Type": "application/json"},
                      timeout=15)
        if r.ok:
            llm_data = r.json()
            reply = llm_data.get("text_response", "")
        else:
            reply = ""
    except Exception:
        reply = ""

    # Build response
    final_text = reply if reply else (f"✅ {action_desc}" if cmd else f"收到: {text}")
    if robot_msg:
        final_text += f"\n🤖 {robot_msg}"

    return jsonify({"text": final_text, "action": robot_msg})


@app.route("/voice", methods=["POST"])
def voice():
    """Handle voice input from browser MediaRecorder (webm format)."""
    audio_file = request.files.get("audio")
    if not audio_file:
        return jsonify({"text": "未收到音频"})

    # Read audio blob
    audio_data = audio_file.read()
    print(f"[voice] Received {len(audio_data)} bytes audio")

    # Convert webm to WAV (simple: prepend WAV header for server that expects WAV)
    # The LLM server expects audio/wav. Browser sends webm.
    # We'll send as-is with appropriate content type — the server handles it.
    try:
        r = req.post(f"{LLM_URL}/api/device/v1/voice",
                      data=audio_data,
                      headers={**HEADERS, "Content-Type": "audio/webm"},
                      timeout=20)
        if r.ok:
            data = r.json()
            text = data.get("text_response", "")
            action = ""
            # Parse intent from LLM response
            from app.intent_parser import parse_llm_response
            cmd = parse_llm_response(data)
            if cmd:
                robot_msg = _send_robot(cmd.cmd_type.value,
                                        cmd.params.get("speed", 0.3),
                                        cmd.params.get("turn", 0.0))
                action = f"{cmd.cmd_type.value}: {robot_msg}"

            # Save TTS audio for playback on phone
            b64 = data.get("audio_base64")
            if b64:
                try:
                    raw = base64.b64decode(b64)
                    with open("response_voice.mp3", "wb") as f:
                        f.write(raw)
                    # Try to play on Android
                    if IS_ANDROID:
                        os.system(f"termux-open {os.path.abspath('response_voice.mp3')} &")
                except Exception:
                    pass

            return jsonify({"text": text, "action": action})
        else:
            return jsonify({"text": f"语音识别失败 ({r.status_code})"})
    except Exception as e:
        return jsonify({"text": f"语音服务错误: {e}"})


# ─── Main ────────────────────────────────────────────────────────────────

def main():
    import argparse
    p = argparse.ArgumentParser(description="Bumi Voice Web App")
    p.add_argument("--port", type=int, default=5000)
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--bridge", default=None, help="DDS bridge URL")
    args = p.parse_args()

    global BRIDGE_URL
    if args.bridge:
        BRIDGE_URL = args.bridge
    os.environ["BUMI_BRIDGE"] = BRIDGE_URL

    print("=" * 50)
    print("  🤖 Bumi 语音控制 App")
    print("=" * 50)
    print(f"  打开浏览器访问: http://localhost:{args.port}")
    print(f"  Bridge: {BRIDGE_URL}")
    if IS_ANDROID:
        print(f"  手机访问: http://localhost:{args.port}")
    print("=" * 50)

    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
