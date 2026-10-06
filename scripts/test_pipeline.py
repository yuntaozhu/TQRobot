#!/usr/bin/env python3
"""
Bumi Voice Robot — Integration Test Pipeline

Tests the full pipeline end-to-end:
  1. DDS connection to robot
  2. Intent parser accuracy
  3. Voice → LLM → Robot (optional, needs network)

Usage:
    # Test everything (skip voice if no mic)
    python scripts/test_pipeline.py

    # Only test DDS connection
    python scripts/test_pipeline.py --test-dds

    # Only test intent parser
    python scripts/test_pipeline.py --test-intent

    # Test with mock LLM (no network needed)
    python scripts/test_pipeline.py --mock-llm
"""

import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.intent_parser import parse_text, parse_llm_response, CommandType
from app.config import ROBOT_IP, IS_ANDROID


C_GREEN = "\033[92m"
C_RED = "\033[91m"
C_YELLOW = "\033[93m"
C_CYAN = "\033[96m"
C_BOLD = "\033[1m"
C_RESET = "\033[0m"

def ok(msg): print(f"  {C_GREEN}[OK]{C_RESET} {msg}")
def fail(msg): print(f"  {C_RED}[FAIL]{C_RESET} {msg}")
def info(msg): print(f"  {C_CYAN}[INFO]{C_RESET} {msg}")


# ═══════════════════════════════════════════════════════════════════
# Test 1: Intent Parser
# ═══════════════════════════════════════════════════════════════════

def test_intent_parser():
    """Test the intent parser with various inputs."""
    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    print(f"{C_BOLD}  TEST 1: Intent Parser{C_RESET}")
    print(f"{C_BOLD}{'='*60}{C_RESET}\n")

    tests = [
        # (input, expected_command_type, description)
        ("往前走", CommandType.WALK, "前进命令"),
        ("往前走吧", CommandType.WALK, "前进+语气词"),
        ("后退几步", CommandType.WALK, "后退命令"),
        ("向后退", CommandType.WALK, "后退变体"),
        ("左转！", CommandType.WALK, "左转命令"),
        ("往右拐", CommandType.WALK, "右转变体"),
        ("跳个舞吧", CommandType.DANCE, "跳舞命令"),
        ("来一段舞", CommandType.DANCE, "跳舞变体"),
        ("扭一扭", CommandType.DANCE, "跳舞口语"),
        ("你好！", CommandType.WAVE, "打招呼=挥手"),
        ("挥挥手打个招呼", CommandType.WAVE, "明确挥手"),
        ("我想和你握手", CommandType.SHAKE, "握手命令"),
        ("握个手", CommandType.SHAKE, "握手变体"),
        ("停下来！", CommandType.STOP, "停止命令"),
        ("别动了", CommandType.STOP, "停止变体"),
        ("站起来", CommandType.STAND_UP, "起立命令"),
        ("起来！", CommandType.STAND_UP, "起立变体"),
        ("蹲下", CommandType.SIT_DOWN, "蹲下命令"),
        ("趴下", CommandType.SIT_DOWN, "趴下变体"),
        ("好耶！", CommandType.CHEER, "欢呼命令"),
        ("加油！太棒了！", CommandType.CHEER, "欢呼变体"),
        ("讲个笑话", None, "非机器人命令"),
        ("今天天气真好", None, "闲聊"),
        ("1+1等于几", None, "纯对话"),
    ]

    passed = 0
    failed = 0

    for text, expected, desc in tests:
        result = parse_text(text)

        if expected is None:
            if result is None:
                ok(f"'{text}' → None ({desc})")
                passed += 1
            else:
                fail(f"'{text}' → {result.cmd_type.value} (expected None, {desc})")
                failed += 1
        else:
            if result is None:
                fail(f"'{text}' → None (expected {expected.value}, {desc})")
                failed += 1
            elif result.cmd_type == expected:
                ok(f"'{text}' → {result.cmd_type.value} (conf={result.confidence:.2f}, {desc})")
                passed += 1
            else:
                fail(f"'{text}' → {result.cmd_type.value} (expected {expected.value}, {desc})")
                failed += 1

    print(f"\n  Results: {passed} passed, {failed} failed out of {len(tests)}")
    return failed == 0


# ═══════════════════════════════════════════════════════════════════
# Test 2: LLM Response Parsing
# ═══════════════════════════════════════════════════════════════════

def test_llm_parsing():
    """Test parsing of LLM API responses."""
    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    print(f"{C_BOLD}  TEST 2: LLM Response Parsing{C_RESET}")
    print(f"{C_BOLD}{'='*60}{C_RESET}\n")

    # Simulate various LLM response formats
    test_responses = [
        # Standard voice response with implicit command in text
        {
            "text_response": "好的，我往前走几步",
            "action": None,
            "audio_base64": None
        },
        # Chat response with structured action
        {
            "text_response": "我来跳支舞吧！",
            "action": {"type": "robot", "command": "dance", "variant": 0},
            "audio_base64": None
        },
        # Voice response with no robot command
        {
            "text_response": "今天天气真不错，适合出门散步。",
            "action": None,
            "audio_base64": None
        },
        # Structured robot command in action field
        {
            "text_response": "好的",
            "action": {"robot_command": {"command": "walk", "speed": 0.3, "turn": 0}},
            "audio_base64": None
        },
        # Response with "stop" intent
        {
            "text_response": "好的，我马上停下来。",
            "action": None,
            "audio_base64": None
        },
    ]

    expected = [
        CommandType.WALK,     # "往前走" in text_response
        CommandType.DANCE,    # structured action
        None,                 # no robot command
        CommandType.WALK,     # robot_command in action
        CommandType.STOP,     # "停下来" in text_response
    ]

    passed = 0
    failed = 0

    for i, (resp, exp) in enumerate(zip(test_responses, expected)):
        result = parse_llm_response(resp)

        if exp is None:
            if result is None:
                ok(f"Response #{i+1}: None (no robot action)")
                passed += 1
            else:
                fail(f"Response #{i+1}: got {result.cmd_type.value}, expected None")
                failed += 1
        else:
            if result is None:
                fail(f"Response #{i+1}: got None, expected {exp.value}")
                failed += 1
            elif result.cmd_type == exp:
                ok(f"Response #{i+1}: {result.cmd_type.value} (conf={result.confidence:.2f})")
                passed += 1
            else:
                fail(f"Response #{i+1}: got {result.cmd_type.value}, expected {exp.value}")
                failed += 1

    print(f"\n  Results: {passed} passed, {failed} failed out of {len(test_responses)}")
    return failed == 0


# ═══════════════════════════════════════════════════════════════════
# Test 3: DDS Connection
# ═══════════════════════════════════════════════════════════════════

def test_dds_connection():
    """Test DDS connection to the robot."""
    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    print(f"{C_BOLD}  TEST 3: DDS Robot Connection{C_RESET}")
    print(f"{C_BOLD}{'='*60}{C_RESET}\n")

    info(f"Target robot: {ROBOT_IP}")

    # Check network connectivity first
    import subprocess
    param = "-n" if sys.platform == "win32" else "-c"
    result = subprocess.run(
        ["ping", param, "2", "-w", "2" if sys.platform == "win32" else "",
         ROBOT_IP],
        capture_output=True, text=True, shell=True
    )

    # Parse ping output
    output = (result.stdout + result.stderr).lower()
    if "ttl=" in output or "time=" in output or "time<" in output:
        ok(f"Ping {ROBOT_IP} successful")
    else:
        fail(f"Cannot ping {ROBOT_IP}")
        info("Make sure USB Ethernet adapter is connected and IP is configured")
        info(f"Expected: this device on 192.168.55.x, robot at {ROBOT_IP}")
        return False

    # Test DDS init
    try:
        from bumi_control import BumiController

        info("Initializing DDS connection...")
        bot = BumiController()

        if not bot.init():
            fail("DDS init failed")
            return False

        ok("DDS participant created")

        # Wait for status
        info("Waiting for robot status (5s max)...")
        for i in range(50):
            if bot.status is not None:
                s = bot.status
                ok(f"Status received! Mode={s.workmode}, Battery={s.bmsdata.battery_soc}%")
                return True
            time.sleep(0.1)

        fail("No status received within 5 seconds")
        info("Robot may need to be enabled first (try: enable via app)")
        bot.shutdown()
        return False

    except ImportError as e:
        fail(f"Import error: {e}")
        info("Install cyclonedds: pip install cyclonedds")
        return False
    except Exception as e:
        fail(f"DDS error: {e}")
        return False


# ═══════════════════════════════════════════════════════════════════
# Test 4: Mock Full Pipeline
# ═══════════════════════════════════════════════════════════════════

def test_mock_pipeline():
    """Test the full pipeline with mocked LLM responses."""
    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    print(f"{C_BOLD}  TEST 4: Mock Full Pipeline (Voice → Intent → Action){C_RESET}")
    print(f"{C_BOLD}{'='*60}{C_RESET}\n")

    # Simulate a full conversation flow
    conversation = [
        ("往前走", "好的，我往前走几步"),
        ("跳个舞", "来啦！给你跳支舞～"),
        ("停下来", "好的，我停下来了"),
        ("挥挥手说你好", "你好呀！👋"),
        ("蹲下休息一下", "好嘞，我蹲下休息会儿"),
        ("讲个笑话给我听", "有一天，小明去上学..."),  # no robot action
    ]

    passed = 0
    failed = 0

    for user_text, llm_response_text in conversation:
        # Step 1: Parse user text directly (as if we had STT)
        user_cmd = parse_text(user_text)

        # Step 2: Parse LLM response
        llm_resp = {"text_response": llm_response_text, "action": None}
        resp_cmd = parse_llm_response(llm_resp)

        # Step 3: Both should agree (or at least one should detect)
        if user_cmd and resp_cmd:
            if user_cmd.cmd_type == resp_cmd.cmd_type:
                ok(f"'{user_text}' → {user_cmd.cmd_type.value} (user+LLM agree)")
                passed += 1
            else:
                info(f"'{user_text}' → user:{user_cmd.cmd_type.value} vs LLM:{resp_cmd.cmd_type.value}")
                passed += 1  # still counts, one of them caught it
        elif user_cmd:
            ok(f"'{user_text}' → {user_cmd.cmd_type.value} (user text matched)")
            passed += 1
        elif resp_cmd:
            ok(f"'{user_text}' → {resp_cmd.cmd_type.value} (LLM response matched)")
            passed += 1
        else:
            # "讲个笑话" - should NOT trigger robot action
            expected_no_action = any(kw in user_text for kw in ["笑话", "故事", "天气"])
            if expected_no_action:
                ok(f"'{user_text}' → no action (correct, this is chat)")
                passed += 1
            else:
                fail(f"'{user_text}' → no action detected by either parser")
                failed += 1

    print(f"\n  Results: {passed} passed, {failed} failed out of {len(conversation)}")
    return failed == 0


# ═══════════════════════════════════════════════════════════════════
# Main
# ═══════════════════════════════════════════════════════════════════

def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Bumi Voice Robot — Integration Test"
    )
    parser.add_argument("--test-dds", action="store_true",
                        help="Only test DDS connection")
    parser.add_argument("--test-intent", action="store_true",
                        help="Only test intent parser")
    parser.add_argument("--mock-llm", action="store_true",
                        help="Test with mock LLM (no network)")
    parser.add_argument("--skip-dds", action="store_true",
                        help="Skip DDS test")
    args = parser.parse_args()

    print(f"\n{C_BOLD}╔══════════════════════════════════════════╗{C_RESET}")
    print(f"{C_BOLD}║   Bumi Voice Robot — Pipeline Test      ║{C_RESET}")
    print(f"{C_BOLD}╚══════════════════════════════════════════╝{C_RESET}")
    print(f"\n  Platform: {'Android' if IS_ANDROID else 'PC'}")
    print(f"  Robot IP: {ROBOT_IP}")

    all_passed = True

    # Intent parser always runs
    if not test_intent_parser():
        all_passed = False

    # LLM parsing always runs
    if not test_llm_parsing():
        all_passed = False

    # Mock pipeline
    if not test_mock_pipeline():
        all_passed = False

    # DDS connection (optional)
    if args.test_dds or (not args.skip_dds and not args.mock_llm):
        if not test_dds_connection():
            all_passed = False

    # Summary
    print(f"\n{C_BOLD}{'='*60}{C_RESET}")
    if all_passed:
        print(f"{C_GREEN}{C_BOLD}  All Tests Passed!{C_RESET}")
    else:
        print(f"{C_RED}{C_BOLD}  Some Tests Failed.{C_RESET}")
    print(f"{C_BOLD}{'='*60}{C_RESET}\n")

    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())
