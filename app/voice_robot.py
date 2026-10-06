#!/usr/bin/env python3
"""
Bumi Voice Robot — 语音控制 Bumi 机器人

通过语音与 Bumi 机器人交互，支持:
  - 🎤 语音输入（自动 VAD / 手动 / 文本三种模式）
  - 🤖 LLM 理解意图并生成自然语言回复
  - 🦾 自动将语音意图映射为机器人动作
  - 🔊 TTS 语音播报

用法:
    # PC 开发环境
    python app/voice_robot.py

    # 手机 Termux 环境
    python voice_robot.py --mode text    # 仅文本模式
    python voice_robot.py --mode voice   # 仅语音模式
    python voice_robot.py --mode auto    # 全自动 VAD 语音模式 (默认)

    # 直接发送文本命令（不经过 LLM）
    python app/voice_robot.py --cmd "往前走"

依赖:
    pip install cyclonedds requests numpy sounddevice scipy
"""

import sys
import os
import time
import json
import traceback
import logging
from datetime import datetime

# ─── Early error logging (before any other import) ───────────────────────
LOG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "voice_robot.log")

def _setup_logging():
    """Setup file+console logging so phone users can check errors."""
    fmt = logging.Formatter("[%(asctime)s] %(levelname)s %(message)s",
                            datefmt="%H:%M:%S")
    # File handler (everything)
    fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)
    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(fh)
    root.addHandler(ch)
    return logging.getLogger("voice_robot")

_log = _setup_logging()
_log.info("─" * 40)
_log.info(f"Voice Robot starting — {datetime.now().isoformat()}")
_log.info(f"Python {sys.version} | Platform {sys.platform} | CWD {os.getcwd()}")

# ─── Robot controller: try direct DDS, fallback to HTTP bridge ────────
_ROBOT_BACKEND = "dds"  # or "bridge"
BumiController = Action = MODE_NAMES = MOTOR_NAMES = None
RobotClient = None

try:
    from bumi_control import BumiController, Action, MODE_NAMES, MOTOR_NAMES
    _log.info("bumi_control imported OK → direct DDS mode")
except Exception as e:
    _log.warning(f"bumi_control import failed: {e}")
    _log.info("Falling back to HTTP bridge mode")
    _ROBOT_BACKEND = "bridge"
    from app.robot_client import RobotClient

_log.info(f"Robot backend: {_ROBOT_BACKEND}")
import argparse
import threading
import base64

# Add parent dir to path for package imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import (
    BASE_URL, DEVICE_TOKEN, VOICE_ENDPOINT, CHAT_ENDPOINT,
    DDS_CONFIG, DDS_INTERFACE, ROBOT_IP,
    DEFAULT_WALK_SPEED, AUTO_STOP_DELAY, ACTION_TIMEOUT,
    IS_ANDROID, print_config,
)
from app.intent_parser import parse_text, parse_llm_response, CommandType, ParsedCommand
from app.audio_android import (
    record_audio, record_audio_vad, record_audio_interactive,
    play_audio, SAMPLE_RATE, RECORD_FILENAME,
)
from bumi_control import BumiController, Action, MODE_NAMES, MOTOR_NAMES


# ─── HTTP Session ────────────────────────────────────────────────────────

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

_session = None

def get_session():
    global _session
    if _session is None:
        _session = requests.Session()
        retry = Retry(total=2, backoff_factor=0.5)
        adapter = HTTPAdapter(max_retries=retry)
        _session.mount("https://", adapter)
        _session.mount("http://", adapter)
    return _session


def _headers(content_type: str = "application/json") -> dict:
    return {
        "x-device-token": DEVICE_TOKEN,
        "Authorization": f"Bearer {DEVICE_TOKEN}",
        "Content-Type": content_type,
        "User-Agent": "BumiVoiceRobot/1.0",
    }


# ─── LLM Communication ───────────────────────────────────────────────────

def send_voice(audio_filepath: str) -> dict | None:
    """Send audio file to LLM voice endpoint. Returns response dict."""
    url = VOICE_ENDPOINT

    try:
        with open(audio_filepath, "rb") as f:
            audio_data = f.read()

        print(f"📤 发送语音 ({len(audio_data)} bytes) → LLM...")
        res = get_session().post(url, data=audio_data,
                                 headers=_headers("audio/wav"),
                                 timeout=30)

        if res.status_code == 200:
            data = res.json()
            res.close()
            return data
        else:
            print(f"[ERROR] LLM 语音接口返回 {res.status_code}: {res.text[:200]}")
            res.close()
            return None

    except Exception as e:
        print(f"[ERROR] 语音请求失败: {e}")
        return None


def send_text(text: str) -> dict | None:
    """Send text to LLM chat endpoint. Returns response dict."""
    url = CHAT_ENDPOINT

    try:
        print(f"📤 发送文本: {text}")
        res = get_session().post(url, json={"text": text},
                                 headers=_headers(),
                                 timeout=30)

        if res.status_code == 200:
            data = res.json()
            res.close()
            return data
        else:
            print(f"[ERROR] LLM 文本接口返回 {res.status_code}: {res.text[:200]}")
            res.close()
            return None

    except Exception as e:
        print(f"[ERROR] 文本请求失败: {e}")
        return None


def save_and_play_audio(b64_data: str, filename: str = "response_voice.mp3") -> bool:
    """Decode base64 audio and play it."""
    try:
        raw = base64.b64decode(b64_data)
        with open(filename, "wb") as f:
            f.write(raw)
        print(f"💾 语音已保存: {filename}")
        play_audio(filename)
        return True
    except Exception as e:
        print(f"[ERROR] 音频处理失败: {e}")
        return False


# ─── Robot Command Execution ─────────────────────────────────────────────

def execute_command(bot: BumiController, cmd: ParsedCommand) -> bool:
    """Execute a parsed robot command. Returns True on success."""
    ct = cmd.cmd_type

    if ct == CommandType.UNKNOWN:
        print(f"  ⚠️ 未知命令: {cmd.raw_text}")
        return False

    print(f"  🤖 执行动作: {ct.value} (置信度: {cmd.confidence:.2f})")
    print(f"     {cmd.debug_info}")

    try:
        if ct == CommandType.WALK:
            speed = cmd.params.get("speed", DEFAULT_WALK_SPEED)
            turn = cmd.params.get("turn", 0.0)
            bot.walk(speed, turn)
            # Auto-stop after delay
            if AUTO_STOP_DELAY > 0:
                threading.Thread(target=_auto_stop, args=(bot,), daemon=True).start()

        elif ct == CommandType.STOP:
            bot.stop()

        elif ct == CommandType.DANCE:
            variant = cmd.params.get("variant", 0)
            bot.dance(variant)

        elif ct == CommandType.CHEER:
            bot.cheer()

        elif ct == CommandType.WAVE:
            bot.wave()

        elif ct == CommandType.SHAKE:
            bot.shake()

        elif ct == CommandType.STAND_UP:
            bot.stand_up()

        elif ct == CommandType.SIT_DOWN:
            bot.sit_down()

        elif ct == CommandType.ENABLE:
            bot.enable()

        elif ct == CommandType.DISABLE:
            bot.disable()

        elif ct == CommandType.TEAR:
            bot.tear()

        else:
            return False

        return True

    except Exception as e:
        print(f"  [ERROR] 执行失败: {e}")
        return False


def _auto_stop(bot: BumiController):
    """Auto-stop after AUTO_STOP_DELAY seconds."""
    time.sleep(AUTO_STOP_DELAY)
    bot.stop()
    print("  ⏹️ 自动停止")


# ─── Interaction Loop ────────────────────────────────────────────────────

def process_voice_input(bot: BumiController) -> bool:
    """Record voice, send to LLM, parse response, execute robot commands."""
    # 1. Record
    ok = record_audio_vad(RECORD_FILENAME)
    if not ok:
        return False

    # 2. Send to LLM voice endpoint
    response = send_voice(RECORD_FILENAME)
    if not response:
        print("[WARN] LLM 无响应，尝试本地关键词匹配...")
        # Fallback: we can't transcribe, so just return
        return False

    # 3. Display LLM text response
    text_response = response.get("text_response", "")
    if text_response:
        print(f"\n🤖 探奇: {text_response}")

    # 4. Parse intent from LLM response
    cmd = parse_llm_response(response)
    if cmd:
        execute_command(bot, cmd)

    # 5. Play TTS audio
    audio_b64 = response.get("audio_base64")
    if audio_b64:
        # Play in background to not block
        threading.Thread(target=save_and_play_audio,
                         args=(audio_b64,), daemon=True).start()

    return True


def process_text_input(bot: BumiController, text: str) -> bool:
    """Send text to LLM, parse response, execute robot commands."""
    if not text.strip():
        return False

    # 1. Check if it's a direct command (no LLM needed)
    cmd = parse_text(text)
    if cmd and cmd.confidence > 0.9:
        print(f"\n🎯 直接识别命令: {cmd.debug_info}")
        return execute_command(bot, cmd)

    # 2. Send to LLM chat endpoint
    response = send_text(text)
    if not response:
        # Fallback: try keyword parsing
        cmd = parse_text(text)
        if cmd:
            print(f"🎯 关键词匹配: {cmd.debug_info}")
            return execute_command(bot, cmd)
        return False

    # 3. Display response
    text_response = response.get("text_response", "")
    if text_response:
        print(f"\n🤖 探奇: {text_response}")

    # 4. Parse intent
    cmd = parse_llm_response(response)
    if cmd:
        execute_command(bot, cmd)

    # 5. Play TTS
    audio_b64 = response.get("audio_base64")
    if audio_b64:
        threading.Thread(target=save_and_play_audio,
                         args=(audio_b64,), daemon=True).start()

    return True


def direct_command(bot: BumiController, text: str) -> bool:
    """Execute a direct command without LLM (keyword matching only)."""
    cmd = parse_text(text)
    if cmd:
        return execute_command(bot, cmd)
    else:
        print(f"❓ 无法识别命令: '{text}'")
        print("   试试: 往前走 / 后退 / 左转 / 跳舞 / 挥手 / 握手 / 站起来 / 蹲下 / 停")
        return False


# ─── Main ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Bumi Voice Robot — 语音控制 Bumi 机器人"
    )
    parser.add_argument(
        "--mode", choices=["auto", "voice", "text", "both"],
        default="auto",
        help="交互模式: auto=VAD全自动语音, voice=手动按键语音, "
             "text=文本输入, both=语音+文本 (默认: auto)"
    )
    parser.add_argument(
        "--cmd", type=str, default=None,
        help="直接发送文本命令（不经过 LLM），例如: --cmd '往前走'"
    )
    parser.add_argument(
        "--no-robot", action="store_true",
        help="不连接机器人（仅测试语音+LLM）"
    )
    parser.add_argument(
        "--bridge", type=str, default=None,
        help="DDS Bridge URL (e.g. http://192.168.55.101:9550)"
    )
    parser.add_argument(
        "--config", action="store_true",
        help="打印配置并退出"
    )
    args = parser.parse_args()

    print()
    print("╔══════════════════════════════════════╗")
    print("║   🤖 Bumi 语音控制机器人             ║")
    print("║   Voice-Controlled Robot App        ║")
    print("╚══════════════════════════════════════╝")
    print()

    if args.config:
        print_config()
        return 0

    print_config()
    print(f"  Robot Backend: {_ROBOT_BACKEND}")

    # ── Init Robot Connection ─────────────────────────────────────────
    bot = None
    if not args.no_robot:
        print("\n🔌 连接机器人...")

        if _ROBOT_BACKEND == "bridge" or args.bridge:
            bridge_url = args.bridge or "http://192.168.55.101:9550"
            _log.info(f"Using HTTP bridge: {bridge_url}")
            bot = RobotClient(bridge_url)
            if bot.check():
                print("✓ 桥接模式已连接")
            else:
                print(f"[ERROR] 无法连接 DDS Bridge ({bridge_url})")
                print("  先在 PC 上运行: python scripts/dds_bridge.py")
                return 1
        else:
            bot = BumiController()
            if not bot.init():
                _log.error("DDS init failed")
                print("[ERROR] 机器人 DDS 连接失败")
                print("  尝试桥接模式: python app/voice_robot.py --bridge http://PC_IP:9550")
                return 1

            print("⏳ 等待机器人状态...")
            for i in range(30):
                if bot.status is not None:
                    s = bot.status
                    mode_name = MODE_NAMES.get(s.workmode, f"?{s.workmode}")
                    bat = s.bmsdata.battery_soc
                    print(f"✓ 已连接! 模式: {mode_name} | 电量: {bat}%")
                    break
                time.sleep(0.1)
            else:
                print("[WARN] 未收到机器人状态，但继续运行...")

    # ── Direct command mode ───────────────────────────────────────────
    if args.cmd:
        if bot is None:
            print("[ERROR] 直接命令模式需要连接机器人 (去掉 --no-robot)")
            return 1
        direct_command(bot, args.cmd)
        if bot and hasattr(bot, "shutdown"):
            bot.shutdown()
        return 0

    # ── Interactive loop ──────────────────────────────────────────────
    print()
    print("─" * 50)
    if args.mode == "auto":
        print("🎧 全自动语音模式 — 直接说话，自动识别")
        print("   支持命令: 往前走/后退/左转/右转/跳舞/挥手/握手/欢呼/站起来/蹲下/停")
        print("   按 Ctrl+C 退出")
    elif args.mode == "voice":
        print("🎤 手动语音模式 — 按 Enter 开始/结束录音")
    elif args.mode in ("text", "both"):
        print("💬 文本模式 — 输入文字对话")
        if args.mode == "both":
            print("   也可直接说话（自动 VAD）")
    print("─" * 50)
    print()

    try:
        while True:
            if args.mode in ("auto", "both"):
                # Voice mode with auto VAD
                process_voice_input(bot)
                time.sleep(0.5)

            elif args.mode == "voice":
                # Manual voice mode
                ok = record_audio_interactive(RECORD_FILENAME)
                if ok:
                    response = send_voice(RECORD_FILENAME)
                    if response:
                        text_resp = response.get("text_response", "")
                        if text_resp:
                            print(f"\n🤖 探奇: {text_resp}")
                        cmd = parse_llm_response(response)
                        if cmd and bot:
                            execute_command(bot, cmd)
                        audio_b64 = response.get("audio_base64")
                        if audio_b64:
                            threading.Thread(target=save_and_play_audio,
                                             args=(audio_b64,), daemon=True).start()

            if args.mode in ("text", "both"):
                # Text mode
                try:
                    text = input("\n💬 你: ").strip()
                except EOFError:
                    break

                if text.lower() in ("q", "quit", "exit", "退出"):
                    print("👋 再见!")
                    break

                if text:
                    if bot:
                        process_text_input(bot, text)
                    else:
                        # Just chat without robot
                        response = send_text(text)
                        if response:
                            print(f"🤖 探奇: {response.get('text_response', '')}")
                            audio_b64 = response.get("audio_base64")
                            if audio_b64:
                                threading.Thread(target=save_and_play_audio,
                                                 args=(audio_b64,), daemon=True).start()

            if args.mode == "text":
                # Text-only: no voice loop
                pass

    except KeyboardInterrupt:
        print("\n\n👋 用户中断。")

    finally:
        if bot and hasattr(bot, "shutdown"):
            bot.shutdown()
            print("🔌 机器人已断开。")

    return 0


if __name__ == "__main__":
    sys.exit(main())
