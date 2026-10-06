"""
Bumi Robot Client (HTTP bridge mode)

Does NOT require cyclonedds. Sends commands to the DDS Bridge Server
running on the PC (scripts/dds_bridge.py).

Usage:
    from app.robot_client import RobotClient
    robot = RobotClient("http://192.168.55.101:9550")
    robot.walk(0.3, 0)
    robot.stop()
"""

import time
import json
import requests


class RobotClient:
    """Lightweight robot control client via HTTP bridge."""

    def __init__(self, bridge_url: str = "http://192.168.55.101:9550"):
        self.base = bridge_url.rstrip("/")
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    def check(self) -> bool:
        """Check bridge connectivity. Returns True if bridge is reachable."""
        try:
            r = requests.get(f"{self.base}/health", timeout=3)
            self._connected = r.status_code == 200
            if self._connected:
                data = r.json()
                print(f"  ✓ Bridge OK | Robot: {data.get('mode_name','?')} |"
                      f" Battery: {data.get('battery','?')}%")
            return self._connected
        except Exception as e:
            self._connected = False
            print(f"  ✗ Bridge unreachable: {e}")
            return False

    def _cmd(self, action: str, **kwargs) -> bool:
        """Send a command to the bridge."""
        payload = {"action": action, **kwargs}
        try:
            r = requests.post(f"{self.base}/cmd", json=payload, timeout=5)
            result = r.json()
            if result.get("ok"):
                return True
            print(f"  Cmd error: {result.get('error')}")
            return False
        except Exception as e:
            print(f"  Cmd failed: {e}")
            return False

    def status(self) -> dict | None:
        """Get robot status."""
        try:
            r = requests.get(f"{self.base}/status", timeout=3)
            return r.json() if r.status_code == 200 else None
        except Exception:
            return None

    # ── Convenience methods ──────────────────────────────────────────

    def walk(self, speed: float = 0.3, turn: float = 0.0, duration: float = 0):
        self._cmd("walk", speed=speed, turn=turn, duration=duration)

    def stop(self):
        self._cmd("stop")

    def dance(self, variant: int = 0):
        act = {0: "dance", 1: "dance1", 2: "dance2"}.get(variant, "dance")
        self._cmd(act)

    def cheer(self):
        self._cmd("cheer")

    def wave(self):
        self._cmd("wave")

    def shake(self):
        self._cmd("shake")

    def stand_up(self):
        self._cmd("stand_up")

    def sit_down(self):
        self._cmd("sit_down")

    def enable(self):
        self._cmd("enable")

    def disable(self):
        self._cmd("disable")

    def tear(self):
        self._cmd("tear")
