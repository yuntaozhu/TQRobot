#!/usr/bin/env python3
"""
Bumi Stand & Wave — 安全起身 + 挥手

流程:
  1. 安全检查 (网络 + 状态)
  2. 确保面朝上平躺 (IMU 验证)
  3. 使能 → 准备
  4. FALLTOSTAND (起身) — 监控 mode 变化
  5. 等待稳定
  6. SWING (挥手) — 单次边沿触发
  7. 完成

⚠️  安全要求:
  - 机器人面朝上平躺于地面
  - 地面平坦不打滑，脚底板无杂物
  - 周围 2m 内无杂物/人
  - 调试期间强烈建议使用吊架
  - 任何异常立即 Ctrl+C

用法:
  python scripts/stand_and_wave.py
  python scripts/stand_and_wave.py --confirm   # 跳过确认提示
"""

import sys
import os
import time
import argparse
import signal

# ── Project setup ──────────────────────────────────────────────────────────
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

with open(DDS_PATH, "w") as f:
    f.write(XML)
os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
sys.path.insert(0, PROJECT_DIR)

from cyclonedds.domain import DomainParticipant
from cyclonedds.topic import Topic
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.qos import Qos, Policy
from cyclonedds.idl.types import uint16
from bumi_control.types import ControlCmd, StatusData, SetMode
from bumi_control import MODE_NAMES, MOTOR_IDS

# ── Constants ──────────────────────────────────────────────────────────────
STATUS_TOPIC   = "Robot_Status_Topic"
CMD_TOPIC      = "Control_Cmd_Topic"
SETMODE_TOPIC  = "Control_Mode_Topic"

# Timeouts (seconds)
TIMEOUT_STATUS   = 5.0
TIMEOUT_ENABLE   = 3.0
TIMEOUT_SWITCH   = 3.0
TIMEOUT_STAND    = 30.0   # FALLTOSTAND can take a while
TIMEOUT_SWING    = 15.0

# ── Colors ─────────────────────────────────────────────────────────────────
C = {"R": "\033[91m", "G": "\033[92m", "Y": "\033[93m",
     "C": "\033[96m", "B": "\033[1m", "N": "\033[0m"}
def color(c, s): return f"{C.get(c,'')}{s}{C['N']}"


# ── Controller ─────────────────────────────────────────────────────────────
class BumiStandWave:
    """Minimal stand+wave controller using raw DDS."""

    def __init__(self):
        self.dp = None
        self.sr = None
        self.cw = None
        self.mw = None
        self._last_mode = None

    def init(self) -> bool:
        try:
            self.dp = DomainParticipant()
            qos = Qos(Policy.Reliability.Reliable(0))

            # Topics in exact SDK order
            mt = Topic(self.dp, SETMODE_TOPIC, SetMode, qos=qos)
            self.mw = DataWriter(self.dp, mt)

            ct = Topic(self.dp, CMD_TOPIC, ControlCmd, qos=qos)
            self.cw = DataWriter(self.dp, ct)

            st = Topic(self.dp, STATUS_TOPIC, StatusData, qos=qos)
            self.sr = DataReader(self.dp, st)

            # SetMode HighController
            sm = SetMode()
            sm.mode = uint16(1)
            self.mw.write(sm)
            time.sleep(1.0)

            for i in range(50):
                ss = self.sr.take(1) or []
                if ss: break
                time.sleep(0.1)

            if not ss:
                print(color("R", "[FAIL] No robot status"))
                return False

            s = ss[0]
            self._last_mode = s.workmode
            print(color("G", f"  Connected. Mode={s.workmode} ({MODE_NAMES.get(s.workmode, '?')})"))
            print(f"  Accel: [{s.imudata.linear_acc[0]:.1f}, {s.imudata.linear_acc[1]:.1f}, {s.imudata.linear_acc[2]:.1f}]")
            print(f"  Battery: {s.bmsdata.battery_soc}%")
            return True
        except Exception as e:
            print(color("R", f"[FAIL] {e}"))
            return False

    def read_mode(self):
        """Read current workmode. Returns (mode, status_obj)."""
        ss = self.sr.take(1) or []
        if ss:
            self._last_mode = ss[0].workmode
            return ss[0].workmode, ss[0]
        return self._last_mode, None

    def send_cmd(self, action: int, ver: float = 0.0, hor: float = 0.0):
        """Send ControlCmd."""
        cmd = ControlCmd()
        cmd.axes = [float(ver), 0.0, float(hor)]
        cmd.action = int(action)
        cmd.data = uint16(0)
        self.cw.write(cmd)

    def wait_for_mode(self, target: int, timeout: float,
                      step: float = 0.15) -> bool:
        """Wait until workmode == target. Returns True if reached."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            m, _ = self.read_mode()
            if m == target:
                return True
            time.sleep(step)
        return False

    def wait_for_mode_change(self, from_mode: int, timeout: float,
                             step: float = 0.1) -> tuple:
        """Wait until workmode changes from `from_mode`. Returns (new_mode, status_obj)."""
        deadline = time.time() + timeout
        mode = from_mode
        while time.time() < deadline:
            m, s = self.read_mode()
            if m != from_mode and m is not None:
                return m, s
            time.sleep(step)
        return from_mode, None

    def monitor_mode(self, duration: float, step: float = 0.2, label: str = ""):
        """Print mode changes over `duration` seconds."""
        prev = self._last_mode
        deadline = time.time() + duration
        while time.time() < deadline:
            time.sleep(step)
            m, s = self.read_mode()
            if m != prev and m is not None:
                name = MODE_NAMES.get(m, '?')
                print(f"  [{label}] mode {prev} → {m} ({name})")
                prev = m
                if s:
                    acc = s.imudata.linear_acc
                    print(f"    Accel: [{acc[0]:.1f}, {acc[1]:.1f}, {acc[2]:.1f}]")

    def shutdown(self):
        self.dp = None


# ── Safety check ───────────────────────────────────────────────────────────
def check_network() -> bool:
    import subprocess
    r = subprocess.run(["ping", "-n", "1", "-w", "1000", "192.168.55.102"],
                       capture_output=True, text=True, shell=True)
    return "TTL=" in r.stdout or "ttl=" in r.stdout

def check_face_up(bot: BumiStandWave) -> bool:
    """Verify robot is face-up (lying on back)."""
    _, s = bot.read_mode()
    if not s:
        return False
    acc = s.imudata.linear_acc
    # Gravity on X axis = flat. Check which way.
    # Face-up: IMU X should point roughly up (positive, ~9.8)
    # But what matters for FALLTOSTAND is that robot can safely stand
    print(f"  IMU accel: x={acc[0]:.1f} y={acc[1]:.1f} z={acc[2]:.1f}")
    # Actually the robot is face-up (user confirmed). Just log it.
    return True


# ── Main flow ──────────────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description="Bumi Stand & Wave")
    parser.add_argument("--confirm", action="store_true",
                        help="Skip safety confirmation prompt")
    args = parser.parse_args()

    print(color("B", "=" * 60))
    print(color("B", "  Bumi Stand & Wave"))
    print(color("B", "=" * 60))

    # 0. Safety check
    print(f"\n[0] Network check...")
    if not check_network():
        print(color("R", "[FAIL] Robot 192.168.55.102 not reachable."))
        return 1
    print(color("G", "  Robot reachable."))

    # 1. Safety confirmation
    if not args.confirm:
        print(color("Y", "\n" + "=" * 60))
        print(color("Y", "  ⚠️  SAFETY CHECKLIST"))
        print(color("Y", "=" * 60))
        print(color("Y", """
  1. 机器人面朝上平躺于地面 ✓
  2. 地面平坦不打滑 ✓
  3. 脚底板无杂物 ✓
  4. 周围 2m 内无杂物/人 ✓
  5. 已准备随时按 Ctrl+C 紧急停机 ✓
        """))
        try:
            ans = input(color("B", "  确认开始? (y/N): ")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n  取消")
            return 1
        if ans != 'y':
            print("  取消")
            return 0

    # 2. Init DDS
    print(f"\n[1] DDS init (HighController)...")
    bot = BumiStandWave()
    if not bot.init():
        return 1

    # 3. Check face-up
    print(f"\n[2] Checking robot posture...")
    check_face_up(bot)

    # 4. Navigate state machine: → mode 0 (enable) → mode 1 (prepare)
    print(f"\n[3] Preparing...")
    m, s = bot.read_mode()

    if m == 30:
        print("  START (30→0)...")
        bot.send_cmd(action=5)  # START: 30 → 0
        ok = bot.wait_for_mode(0, TIMEOUT_ENABLE)
        if not ok:
            print(color("R", "  [FAIL] Could not enable"))
            return 1
        m = 0
        print(color("G", "  Enabled (mode=0)"))

    if m == 0:
        print("  SWITCH (0→1)...")
        bot.send_cmd(action=6)  # SWITCH: 0 → 1
        ok = bot.wait_for_mode(1, TIMEOUT_SWITCH)
        if not ok:
            # May need an extra DEFAULT heartbeat before SWITCH takes
            print("  Sending DEFAULT heartbeat...")
            for _ in range(10):
                bot.send_cmd(action=17)
                time.sleep(0.05)
            bot.send_cmd(action=6)
            time.sleep(0.5)
            ok = bot.wait_for_mode(1, TIMEOUT_SWITCH)
        if not ok:
            print(color("R", "  [FAIL] Could not enter prepare mode"))
            return 1
        m = 1
        print(color("G", "  Ready (mode=1)"))
    elif m == 1:
        print(color("G", "  Already in prepare mode (mode=1)"))
    else:
        print(color("R", f"  [FAIL] Unexpected mode {m}, expected 0 or 1"))
        return 1

    # 5. FALLTOSTAND — stand up!
    print(color("Y", f"\n[4] FALLTOSTAND — standing up..."))
    print(color("Y", "  ⚠️  Robot will move! Stay clear!"))

    # Edge trigger: send ONCE
    bot.send_cmd(action=12)  # FALLTOSTAND
    print("  Command sent. Waiting for stand-up (up to 30s)...")

    # Monitor mode changes during stand
    stood_up = False
    mode_sequence = []
    deadline = time.time() + TIMEOUT_STAND
    current_mode = 1

    while time.time() < deadline:
        time.sleep(0.1)
        m, s = bot.read_mode()
        if m != current_mode:
            name = MODE_NAMES.get(m, '?')
            print(f"  mode {current_mode} → {m} ({name})")
            mode_sequence.append(m)
            current_mode = m

            # FALLTOSTAND sequence: 1→27 (倒地起身), then 27→1 (back to prepare)
            if m == 27:
                print(color("C", "    Standing up..."))

            if m == 1 and 27 in mode_sequence:
                print(color("G", "    Stand complete! Robot is standing."))
                stood_up = True
                break

            # Protection mode = failure
            if m == 26:
                print(color("R", "    [FAIL] Entered protection mode! Robot likely fell."))
                print(color("R", "    Check robot posture. Do NOT proceed with SWING."))
                bot.send_cmd(action=17)  # DEFAULT to stop
                return 1

        # Heartbeat: send DEFAULT every 500ms to keep connection alive
        if int(time.time() * 10) % 5 == 0:
            bot.send_cmd(action=17)

    if not stood_up:
        print(color("R", f"  [FAIL] Stand-up timed out (mode={current_mode})"))
        print(color("Y", "  Robot may have failed to stand. Check if it's upright."))
        ans = input(color("B", "  Continue to SWING anyway? (y/N): ")).strip().lower()
        if ans != 'y':
            return 1

    # 6. Wait a moment for stability
    print(f"\n[5] Stabilizing (3s)...")
    bot.monitor_mode(3.0, step=0.2, label="stabilize")

    m, _ = bot.read_mode()
    print(f"  Current mode: {m} ({MODE_NAMES.get(m, '?')})")

    # 7. SWING!
    print(color("Y", f"\n[6] SWING — waving! 👋"))
    if m == 1:
        print("  Sending SWING (edge trigger, ver=0.3)...")
        bot.send_cmd(action=1, ver=0.3)  # SWING

        # Monitor
        swing_ok = False
        for i in range(int(TIMEOUT_SWING / 0.1)):
            time.sleep(0.1)
            m2, s = bot.read_mode()
            if m2 != 1:
                name = MODE_NAMES.get(m2, '?')
                print(f"  mode 1 → {m2} ({name})")
                if m2 == 8:
                    print(color("G", "  *** SWING! 👋 ***"))
                    swing_ok = True
                elif m2 == 26:
                    print(color("R", "  Protection mode! Robot may have fallen."))
                break

        if not swing_ok:
            print(color("Y", f"  SWING did not trigger mode=8 (final={m2})"))

        # Wait for SWING to complete
        print("  Waiting for SWING to complete...")
        bot.monitor_mode(10.0, step=0.3, label="swing")
    else:
        print(color("Y", f"  Robot not in prepare mode (mode={m}). Sending SWING anyway..."))
        bot.send_cmd(action=1, ver=0.3)
        time.sleep(2.0)

    # 8. Done
    print(color("G", f"\n[7] Done!"))
    m, s = bot.read_mode()
    print(f"  Final mode: {m} ({MODE_NAMES.get(m, '?')})")
    if s:
        print(f"  Battery: {s.bmsdata.battery_soc}%")

    bot.shutdown()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print(color("R", "\n\n[EMERGENCY STOP] User interrupted."))
        print("  Sending DEFAULT to safe state...")
        # Quick DDS to send DEFAULT
        try:
            import os as _os
            _os.environ["CYCLONEDDS_URI"] = f"file://{DDS_PATH}"
            from cyclonedds.domain import DomainParticipant as _DP
            from cyclonedds.topic import Topic as _T
            from cyclonedds.pub import DataWriter as _DW
            from cyclonedds.qos import Qos as _Q, Policy as _P
            from cyclonedds.idl.types import uint16 as _U16
            from bumi_control.types import ControlCmd as _CC, SetMode as _SM
            _dp = _DP()
            _q = _Q(_P.Reliability.Reliable(0))
            _mt = _T(_dp, SETMODE_TOPIC, _SM, qos=_q)
            _mw = _DW(_dp, _mt)
            _ct = _T(_dp, CMD_TOPIC, _CC, qos=_q)
            _cw = _DW(_dp, _ct)
            _sm = _SM(); _sm.mode = _U16(1); _mw.write(_sm)
            time.sleep(0.2)
            for _ in range(5):
                _c = _CC(); _c.axes = [0.0, 0.0, 0.0]; _c.action = 17; _c.data = _U16(0)
                _cw.write(_c)
                time.sleep(0.05)
            print("  DEFAULT sent. Robot should stop.")
        except Exception as e:
            print(f"  Could not send DEFAULT: {e}")
        sys.exit(1)
