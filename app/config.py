"""
Bumi Voice Robot — Configuration

Supports both PC development and phone (Termux) deployment.
Override any value via environment variables.
"""

import os
import sys
import platform


# ─── Platform Detection ──────────────────────────────────────────────────

IS_ANDROID = "ANDROID_ROOT" in os.environ or "TERMUX_VERSION" in os.environ
IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux") and not IS_ANDROID
IS_MACOS = sys.platform == "darwin"


# ─── Network (Robot Connection) ──────────────────────────────────────────

# Robot motion control board IP
ROBOT_IP = os.getenv("BUMI_ROBOT_IP", "192.168.55.102")

# Our IP on the robot network (PC: 192.168.55.101, Phone USB eth: varies)
LOCAL_IP = os.getenv("BUMI_LOCAL_IP", "192.168.55.101")

# Network interface for DDS
DDS_INTERFACE = os.getenv("BUMI_DDS_INTERFACE", LOCAL_IP)

# DDS config file path
import os.path as _path
_PKG_DIR = _path.dirname(_path.dirname(_path.abspath(__file__)))
DDS_CONFIG = os.getenv("BUMI_DDS_CONFIG", _path.join(_PKG_DIR, "bumi_control", "dds.xml"))


# ─── LLM Service ─────────────────────────────────────────────────────────

# Tanqibot server (voice + chat)
BASE_URL = os.getenv("BUMI_LLM_URL", "https://tanqibot.up.railway.app")

# Device auth token
DEVICE_TOKEN = os.getenv("BUMI_DEVICE_TOKEN", "test-token-123")

# Voice endpoint
VOICE_ENDPOINT = f"{BASE_URL}/api/device/v1/voice"

# Chat endpoint (text)
CHAT_ENDPOINT = f"{BASE_URL}/api/device/v1/chat"


# ─── Robot Control ───────────────────────────────────────────────────────

# Default walking speed (0.0 ~ 1.0)
DEFAULT_WALK_SPEED = float(os.getenv("BUMI_WALK_SPEED", "0.3"))

# Timeout for robot actions in seconds
ACTION_TIMEOUT = float(os.getenv("BUMI_ACTION_TIMEOUT", "5.0"))

# Auto-stop after walk commands (seconds, 0 = no auto-stop)
AUTO_STOP_DELAY = float(os.getenv("BUMI_AUTO_STOP_DELAY", "2.0"))


# ─── Audio ───────────────────────────────────────────────────────────────

SAMPLE_RATE = 16000
AUDIO_CHANNELS = 1
RECORD_FILENAME = "voice_input.wav"
RESPONSE_FILENAME = "response_voice.mp3"


# ─── Display ─────────────────────────────────────────────────────────────

def platform_info() -> str:
    """Human-readable platform description."""
    if IS_ANDROID:
        return f"Android (Termux) — {platform.machine()}"
    elif IS_WINDOWS:
        return f"Windows — {platform.machine()}"
    elif IS_LINUX:
        return f"Linux — {platform.machine()}"
    elif IS_MACOS:
        return f"macOS — {platform.machine()}"
    return f"Unknown — {platform.machine()}"


def print_config():
    """Print current configuration (mask secrets)."""
    print("═" * 50)
    print(f"  Platform:      {platform_info()}")
    print(f"  Robot IP:      {ROBOT_IP}")
    print(f"  Local IP:      {LOCAL_IP}")
    print(f"  DDS Interface: {DDS_INTERFACE}")
    print(f"  LLM Server:    {BASE_URL}")
    print(f"  Walk Speed:    {DEFAULT_WALK_SPEED}")
    print(f"  Auto-Stop:     {AUTO_STOP_DELAY}s")
    print("═" * 50)
