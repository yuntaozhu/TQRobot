#!/usr/bin/env python3
"""
DDS Bridge Server — runs on PC, translates HTTP → DDS robot commands.

The phone (running voice_robot.py) sends HTTP requests to this bridge,
which translates them to CycloneDDS commands for the robot.

Usage:
    python scripts/dds_bridge.py                    # default port 9550
    python scripts/dds_bridge.py --port 9550 --host 0.0.0.0
"""

import sys
import os
import json
import time
import logging

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, request, jsonify
from bumi_control import BumiController, Action, MODE_NAMES

app = Flask(__name__)
_robot = None
_log = logging.getLogger("dds_bridge")

# ─── Action Mapping ──────────────────────────────────────────────────────

# ⚠️ 安全模式 — 只允许挥手动作
ACTION_MAP = {
    "wave":          lambda v,h: Action.SWING,
    # 以下动作暂时禁用，测试通过后逐步放开
    # "stop":          lambda v,h: Action.DEFAULT,
    # "walk":          lambda v,h: Action.WALK,
    # "dance":         lambda v,h: Action.DANCE,
    # "cheer":         lambda v,h: Action.CHEER,
    # "shake":         lambda v,h: Action.SHAKE,
    # "stand_up":      lambda v,h: Action.FALLTOSTAND,
    # "sit_down":      lambda v,h: Action.STANDTOFALL,
    # "enable":        lambda v,h: Action.START,
    # "disable":       lambda v,h: Action.START,
}


# ─── Routes ──────────────────────────────────────────────────────────────

@app.route("/health", methods=["GET"])
def health():
    s = _robot.status if _robot else None
    if s:
        return jsonify({
            "status": "ok",
            "mode": s.workmode,
            "mode_name": MODE_NAMES.get(s.workmode, "?"),
            "battery": s.bmsdata.battery_soc,
        })
    return jsonify({"status": "no_robot", "mode": -1})


@app.route("/cmd", methods=["POST"])
def cmd():
    """Execute a robot command.

    POST JSON:
      {"action": "walk", "speed": 0.3, "turn": 0.0, "duration": 2.0}
    """
    data = request.get_json() or {}
    action_name = data.get("action", "").lower().strip()
    speed = float(data.get("speed", 0.3))
    turn = float(data.get("turn", 0.0))
    duration = float(data.get("duration", 0))  # 0 = no auto-stop

    _log.info(f"CMD: {action_name} speed={speed} turn={turn} dur={duration}")

    if not _robot or not _robot._cmd_writer:
        return jsonify({"ok": False, "error": "Robot not connected"}), 503

    handler = ACTION_MAP.get(action_name)
    if not handler:
        return jsonify({
            "ok": False,
            "error": f"Unknown action: {action_name}",
            "known": list(ACTION_MAP.keys()),
        }), 400

    action = handler(speed, turn)

    if action_name == "walk":
        _robot.send_cmd(ver=speed, hor=turn, action=action)
        if duration > 0:
            time.sleep(duration)
            _robot.send_cmd(action=Action.DEFAULT)
    elif action_name in ("dance", "dance1", "dance2"):
        _robot.send_cmd(action=action)
    else:
        _robot.send_cmd(action=action)

    return jsonify({"ok": True, "action": action_name})


@app.route("/status", methods=["GET"])
def status():
    """Get full robot status."""
    if not _robot or not _robot.status:
        return jsonify({"ok": False, "error": "No status"}), 503

    s = _robot.status
    motors = [
        {"id": m.motor_id, "pos": m.pos, "vel": m.vel, "tau": m.tau, "temp": m.temperature}
        for m in s.motorstatearray.motorstates
    ]
    b = s.bmsdata
    i = s.imudata
    return jsonify({
        "ok": True,
        "mode": s.workmode,
        "mode_name": MODE_NAMES.get(s.workmode, "?"),
        "battery": {
            "soc": b.battery_soc, "temp": b.battery_temp,
            "alarm": b.battery_alarm, "soh": b.battery_soh,
        },
        "imu": {
            "ori": list(i.ori), "angular_vel": list(i.angular_vel),
            "linear_acc": list(i.linear_acc),
        },
        "motors": motors[:5],  # only first 5 to keep response small
        "motor_count": len(motors),
    })


# ─── Main ────────────────────────────────────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Bumi DDS Bridge Server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9550)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="[%(asctime)s] %(levelname)s %(message)s",
                        datefmt="%H:%M:%S")

    global _robot
    _log.info("Initializing robot connection...")
    _robot = BumiController()

    if not _robot.init():
        _log.error("DDS init failed!")
        sys.exit(1)

    for i in range(50):
        if _robot.status is not None:
            s = _robot.status
            _log.info(f"Connected! Mode={s.workmode}, Battery={s.bmsdata.battery_soc}%")
            break
        time.sleep(0.1)
    else:
        _log.warning("No status from robot (will still serve HTTP)")

    _log.info(f"DDS Bridge listening on {args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=args.debug)


if __name__ == "__main__":
    main()
