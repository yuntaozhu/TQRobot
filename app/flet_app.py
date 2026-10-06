#!/usr/bin/env python3
"""
Bumi — 语音控制机器人 App (Flet / Flutter UI)
"""
import sys, os, time, base64, threading, struct

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flet as ft
import requests as req
from app.intent_parser import parse_text
from app.audio_android import IS_ANDROID

# ─── Config ────────────────────────────────────────────────────────────
BRIDGE_URL = os.getenv("BUMI_BRIDGE", "http://192.168.55.101:9550")
LLM_URL = "https://tanqibot.up.railway.app"
TOKEN = os.getenv("BUMI_DEVICE_TOKEN", "test-token-123")
HEADERS = {"x-device-token": TOKEN, "Authorization": f"Bearer {TOKEN}"}

# ─── Theme ──────────────────────────────────────────────────────────────
BG = "#0F0F23"
CARD = "#1A1A3E"
ACCENT = "#6C63FF"
GREEN = "#16A34A"
RED = "#DC2626"
BLUE = "#3B82F6"
TEXT = "#E8E8F0"
SUB = "#8888AA"


def main(page: ft.Page):
    page.title = "Bumi 语音控制"
    page.bgcolor = BG
    page.padding = 0
    page.window_width = 420
    page.window_height = 800
    page.window_resizable = False

    # ── State ──────────────────────────────────────────────────────────
    robot_online = ft.Ref[bool]()
    robot_online.current = False
    robot_status_text = ft.Ref[str]()
    robot_status_text.current = "等待连接..."

    # ── Robot Bridge ────────────────────────────────────────────────────
    def _send_robot(action: str, speed=0.3, turn=0.0) -> str:
        try:
            r = req.post(f"{BRIDGE_URL}/cmd",
                         json={"action": action, "speed": speed, "turn": turn},
                         timeout=3)
            if r.ok:
                robot_status_text.current = f"🤖 {action}"
                return f"✅ {action}"
            return f"❌ {r.json().get('error','?')}"
        except:
            return ""

    def _check_robot():
        try:
            r = req.get(f"{BRIDGE_URL}/health", timeout=2)
            d = r.json()
            if d.get("ok"):
                robot_online.current = True
                robot_status_text.current = f"🟢 {d.get('mode_name','?')} 电量{d.get('battery','?')}%"
            else:
                robot_online.current = False
                robot_status_text.current = "🔴 未连接机器人"
        except:
            robot_online.current = False
            robot_status_text.current = "🔴 桥接离线"
        robot_ref.current.update()

    # ── LLM Chat ────────────────────────────────────────────────────────
    def _send_to_llm(text: str) -> str:
        try:
            r = req.post(f"{LLM_URL}/api/device/v1/chat",
                         json={"text": text},
                         headers={**HEADERS, "Content-Type": "application/json"},
                         timeout=15)
            if r.ok:
                return r.json().get("text_response", "")
        except:
            pass
        return ""

    def _send_voice_to_llm(audio_bytes: bytes) -> tuple:
        try:
            r = req.post(f"{LLM_URL}/api/device/v1/voice",
                         data=audio_bytes,
                         headers={**HEADERS, "Content-Type": "audio/webm"},
                         timeout=20)
            if r.ok:
                d = r.json()
                return d.get("text_response", ""), d.get("audio_base64", "")
        except:
            pass
        return "", None

    def _play_tts(b64_data: str):
        if not b64_data:
            return
        try:
            raw = base64.b64decode(b64_data)
            path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tts.mp3")
            with open(path, "wb") as f:
                f.write(raw)
            if IS_ANDROID:
                os.system(f"termux-open '{path}' &")
        except:
            pass

    # ── Quick Command Buttons ──────────────────────────────────────────
    commands = [
        ("⬆️ 前进", "往前走"),
        ("⬅️ 左转", "往左转"),
        ("➡️ 右转", "往右转"),
        ("💃 跳舞", "跳个舞"),
        ("👋 挥手", "挥挥手"),
        ("🤝 握手", "握个手"),
        ("🎉 欢呼", "好耶"),
        ("⏹️ 停止", "停下来"),
    ]

    # ── UI Components ──────────────────────────────────────────────────
    chat = ft.ListView(expand=True, spacing=8, padding=12, auto_scroll=True)

    def add_msg(text: str, is_user: bool = False):
        chat.controls.append(
            ft.Container(
                content=ft.Text(text, size=15, color=TEXT),
                padding=ft.padding.symmetric(12, 8),
                border_radius=ft.BorderRadius(16, 16, 4 if is_user else 16, 16),
                bgcolor=BLUE if is_user else CARD,
                alignment=ft.alignment.center_right if is_user else ft.alignment.center_left,
                margin=ft.margin.only(left=60 if is_user else 0, right=0 if is_user else 60),
            )
        )
        page.update()

    def add_action(text: str):
        chat.controls.append(
            ft.Container(
                content=ft.Text(f"🤖 {text}", size=13, color="#86EFAC", italic=True),
                padding=ft.padding.symmetric(6, 8),
                border_radius=10,
                bgcolor="#166534",
                margin=ft.margin.only(right=60),
            )
        )
        page.update()

    # Robot status bar
    robot_ref = ft.Ref[ft.Container]()

    robot_bar = ft.Container(
        ref=robot_ref,
        content=ft.Row([
            ft.Text(robot_status_text.current, size=12, color=SUB),
            ft.ElevatedButton("检查", on_click=lambda e: _check_robot(),
                              height=28, style=ft.ButtonStyle(bgcolor=ACCENT, color=TEXT, padding=4)),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        padding=ft.padding.symmetric(8, 16),
        bgcolor="#131330",
    )

    robot_ref.current = robot_bar

    # Text input
    text_input = ft.TextField(
        hint_text="输入命令...",
        border_radius=24,
        bgcolor="#1E1E3E",
        border_color="#333366",
        text_size=16,
        color=TEXT,
        hint_style=ft.TextStyle(color="#555"),
        expand=True,
        on_submit=lambda e: handle_text(e.control.value),
    )

    def handle_text(text: str):
        text = text.strip()
        if not text:
            return
        text_input.value = ""
        add_msg(text, True)

        # Intent parsing
        cmd = parse_text(text)
        if cmd and cmd.confidence > 0.7:
            robot_msg = _send_robot(cmd.cmd_type.value,
                                    cmd.params.get("speed", 0.3),
                                    cmd.params.get("turn", 0.0))
            if robot_msg:
                add_action(f"{cmd.cmd_type.value} ({cmd.confidence:.0%})")
            robot_bar.content.controls[0].value = robot_status_text.current
            robot_bar.update()

        # LLM
        reply = _send_to_llm(text)
        if reply:
            add_msg(reply)
        elif cmd:
            add_msg(f"收到！{cmd.cmd_type.value}")

        text_input.focus()
        page.update()

    def quick_cmd(text: str):
        add_msg(text, True)
        cmd = parse_text(text)
        if cmd:
            robot_msg = _send_robot(cmd.cmd_type.value,
                                    cmd.params.get("speed", 0.3),
                                    cmd.params.get("turn", 0.0))
            status = f"{cmd.cmd_type.value} ({cmd.confidence:.0%})"
            if robot_msg:
                add_action(status)
            else:
                add_msg(f"✅ {status}")
            robot_bar.content.controls[0].value = robot_status_text.current
            robot_bar.update()
        else:
            add_msg(f"❓ 未识别: {text}")

        page.update()

    # Record button (hold-to-talk)
    record_btn = ft.Ref[ft.ElevatedButton]()
    recording = ft.Ref[bool]()
    recording.current = False
    record_btn_text = ft.Ref[str]()
    record_btn_text.current = "🎤 按住说话"

    def start_record(e):
        recording.current = True
        record_btn_text.current = "🔴 松开发送"
        record_btn.current.update()
        page.update()

    def stop_record(e):
        if not recording.current:
            return
        recording.current = False
        record_btn_text.current = "⏳ 处理中..."
        record_btn.current.disabled = True
        record_btn.current.update()

        # Simulate: send a short silent WAV since we don't have in-app mic capture yet
        # In production, this would use a proper audio recording package
        threading.Thread(target=lambda: _do_voice(), daemon=True).start()

    def _do_voice():
        # Make 1 second WAV
        sr, ch, bps = 16000, 1, 16
        n = sr * 1 * ch * (bps // 8)
        wav = struct.pack('<4sI4s4sIHHIIHH4sI',
            b'RIFF', 36+n, b'WAVE', b'fmt ', 16, 1, ch, sr,
            sr*ch*bps//8, ch*bps//8, bps, b'data', n) + b'\x00' * n

        text, audio_b64 = _send_voice_to_llm(wav)
        if text:
            add_msg(text)

            # Intent
            from app.intent_parser import parse_llm_response
            resp = {"text_response": text}
            cmd = parse_llm_response(resp)
            if cmd:
                robot_msg = _send_robot(cmd.cmd_type.value,
                                        cmd.params.get("speed", 0.3),
                                        cmd.params.get("turn", 0.0))
                if robot_msg:
                    add_action(f"{cmd.cmd_type.value}")
                robot_bar.content.controls[0].value = robot_status_text.current
                robot_bar.update()

        if audio_b64:
            _play_tts(audio_b64)

        record_btn_text.current = "🎤 按住说话"
        record_btn.current.disabled = False
        record_btn.current.update()
        page.update()

    record_btn.current = ft.ElevatedButton(
        content=ft.Text(record_btn_text.current, size=18, weight="bold"),
        on_long_press_start=start_record,
        on_long_press_end=stop_record,
        style=ft.ButtonStyle(
            bgcolor=RED,
            color="white",
            padding=ft.padding.symmetric(20, 16),
            shape=ft.RoundedRectangleBorder(radius=24),
        ),
    )
    record_btn_ref = record_btn

    # ── Layout ──────────────────────────────────────────────────────────

    quick_cmds_grid = ft.Wrap(
        controls=[
            ft.ElevatedButton(
                content=ft.Text(label, size=13),
                on_click=lambda e, t=cmd: quick_cmd(t),
                style=ft.ButtonStyle(
                    bgcolor=CARD,
                    color=TEXT,
                    padding=ft.padding.symmetric(10, 14),
                    shape=ft.RoundedRectangleBorder(radius=20),
                ),
            )
            for label, cmd in commands
        ],
        spacing=6,
        run_spacing=6,
        alignment=ft.MainAxisAlignment.CENTER,
    )

    page.add(
        ft.Column([
            # Header
            ft.Container(
                content=ft.Text("🤖 Bumi 语音控制", size=20, weight="bold", color=TEXT),
                padding=ft.padding.symmetric(16, 16),
                bgcolor="#131330",
                alignment=ft.alignment.center,
            ),
            # Status
            robot_bar,
            # Chat area
            ft.Container(content=chat, expand=True),
            # Quick commands
            ft.Container(content=quick_cmds_grid, padding=ft.padding.symmetric(8, 12), bgcolor="#131330"),
            # Bottom bar
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        record_btn.current,
                        ft.IconButton(
                            icon=ft.icons.MESSAGE,
                            icon_color=ACCENT,
                            icon_size=28,
                            on_click=lambda e: text_input.focus(),
                        ),
                    ], alignment=ft.MainAxisAlignment.CENTER),
                    ft.Row([
                        text_input,
                    ], visible=True),
                ]),
                padding=ft.padding.symmetric(12, 16),
                bgcolor="#131330",
            ),
        ], expand=True)
    )

    # Initial
    add_msg("👋 你好！按住红色按钮说话，或点击按钮/输入文字控制机器人。")
    _check_robot()


if __name__ == "__main__":
    ft.app(target=main)
