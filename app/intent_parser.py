"""
Bumi Voice Robot — Intent Parser

Parses natural language (from user speech or LLM response) into
structured robot commands.

Strategy:
  1. Exact keyword match on common Chinese robot commands
  2. Fuzzy match with confidence scoring
  3. Fallback: send to LLM chat endpoint for structured parsing
"""

import re
import json
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional


# ─── Command Types ───────────────────────────────────────────────────────

class CommandType(Enum):
    """Robot command types."""
    WALK = "walk"
    STOP = "stop"
    DANCE = "dance"
    CHEER = "cheer"
    WAVE = "wave"
    SHAKE = "shake"
    STAND_UP = "stand_up"
    SIT_DOWN = "sit_down"
    ENABLE = "enable"
    DISABLE = "disable"
    TEAR = "tear"
    UNKNOWN = "unknown"


@dataclass
class ParsedCommand:
    """Result of intent parsing."""
    cmd_type: CommandType
    confidence: float          # 0.0 ~ 1.0
    params: dict = field(default_factory=dict)
    raw_text: str = ""
    debug_info: str = ""


# ─── Keyword Patterns ────────────────────────────────────────────────────

# (pattern, command_type, confidence, default_params)
COMMAND_PATTERNS = [
    # ── Walk ──
    (r"往前|前进|直走|向前走|往前走", CommandType.WALK, 0.95,
     {"speed": 0.3, "turn": 0.0}),
    (r"后退|往后|倒着走|向后走|退后", CommandType.WALK, 0.95,
     {"speed": -0.3, "turn": 0.0}),
    (r"左转|往左|向左转|左拐", CommandType.WALK, 0.95,
     {"speed": 0.0, "turn": 0.3}),
    (r"右转|往右|向右转|右拐", CommandType.WALK, 0.95,
     {"speed": 0.0, "turn": -0.3}),
    (r"走.*(快|跑)", CommandType.WALK, 0.85,
     {"speed": 0.6, "turn": 0.0}),
    (r"慢.*走|慢慢走", CommandType.WALK, 0.85,
     {"speed": 0.15, "turn": 0.0}),

    # ── Stop ──
    (r"停[下止]|站住|别动|不动|halt|stop", CommandType.STOP, 0.95,
     {}),

    # ── Dance ──
    (r"跳舞|跳个舞|来[一]?段舞|舞[蹈蹈]|扭[一]?扭|蹦[一]?蹦",
     CommandType.DANCE, 0.90, {"variant": 0}),
    (r"舞[蹈蹈]一|第一[个种]舞", CommandType.DANCE, 0.85,
     {"variant": 0}),
    (r"舞[蹈蹈]二|第二[个种]舞", CommandType.DANCE, 0.85,
     {"variant": 1}),
    (r"舞[蹈蹈]三|第三[个种]舞", CommandType.DANCE, 0.85,
     {"variant": 2}),

    # ── Cheer ──
    (r"欢呼|庆祝|好耶|太棒了|万岁|加油", CommandType.CHEER, 0.90,
     {}),

    # ── Wave ──
    (r"挥手|挥挥手|招手|打招呼|[Hh][Ii]|你好|哈[喽囉]", CommandType.WAVE, 0.90,
     {}),

    # ── Shake ──
    (r"握手|握个手|握握手", CommandType.SHAKE, 0.90,
     {}),

    # ── Stand Up ──
    (r"站起|起来|起立|站[直立]|爬起", CommandType.STAND_UP, 0.90,
     {}),

    # ── Sit Down ──
    (r"蹲下|坐下|坐下|趴下|卧倒|躺下", CommandType.SIT_DOWN, 0.90,
     {}),

    # ── Enable/Disable ──
    (r"使能|启动|开机|激活|电机开", CommandType.ENABLE, 0.85,
     {}),
    (r"失能|关机|关闭电机|电机关|休眠", CommandType.DISABLE, 0.85,
     {}),

    # ── Tear (wipe tears) ──
    (r"擦眼泪|抹眼泪|哭|伤心|难过", CommandType.TEAR, 0.80,
     {}),
]


def parse_text(text: str) -> Optional[ParsedCommand]:
    """Parse natural language text into a robot command.

    Args:
        text: User's speech transcript or LLM response text.

    Returns:
        ParsedCommand if a robot command is detected, None otherwise.
    """
    if not text or not text.strip():
        return None

    text_clean = text.strip()

    best_match = None
    best_confidence = 0.0

    for pattern, cmd_type, base_confidence, params in COMMAND_PATTERNS:
        match = re.search(pattern, text_clean)
        if match:
            # Boost confidence for exact/short matches
            matched_text = match.group()
            confidence = base_confidence
            if len(matched_text) == len(text_clean):
                confidence = min(1.0, confidence + 0.05)

            if confidence > best_confidence:
                best_confidence = confidence
                # Customize params based on match
                customized_params = dict(params)
                best_match = ParsedCommand(
                    cmd_type=cmd_type,
                    confidence=confidence,
                    params=customized_params,
                    raw_text=text_clean,
                    debug_info=f"Matched '{matched_text}' → {cmd_type.value}"
                )

    return best_match


def parse_llm_response(response_data: dict) -> Optional[ParsedCommand]:
    """Parse LLM voice/chat response for robot commands.

    Checks structured 'action' field first, then falls back to
    parsing the text_response.

    Args:
        response_data: JSON response from LLM API.
            e.g. {"text_response": "...", "action": {...}, "audio_base64": "..."}

    Returns:
        ParsedCommand or None.
    """
    # 1. Check for structured robot action
    action = response_data.get("action")
    if isinstance(action, dict):
        robot_cmd = action.get("robot_command")
        if robot_cmd:
            return _parse_structured(robot_cmd)

    # 2. Check for special action field with type
    if isinstance(action, dict) and action.get("type") == "robot":
        return _parse_structured(action)

    # 3. Parse the text response
    text = response_data.get("text_response", "")
    if text:
        return parse_text(text)

    # 4. Parse user_query if available (echoed back from some endpoints)
    user_query = response_data.get("user_query", "")
    if user_query:
        return parse_text(user_query)

    return None


def _parse_structured(cmd: dict) -> Optional[ParsedCommand]:
    """Parse a structured robot command from JSON."""
    cmd_name = cmd.get("command", cmd.get("name", "")).lower()

    type_map = {
        "walk": CommandType.WALK,
        "walk_forward": CommandType.WALK,
        "walk_backward": CommandType.WALK,
        "turn_left": CommandType.WALK,
        "turn_right": CommandType.WALK,
        "stop": CommandType.STOP,
        "dance": CommandType.DANCE,
        "cheer": CommandType.CHEER,
        "wave": CommandType.WAVE,
        "shake": CommandType.SHAKE,
        "stand_up": CommandType.STAND_UP,
        "sit_down": CommandType.SIT_DOWN,
        "enable": CommandType.ENABLE,
        "disable": CommandType.DISABLE,
        "tear": CommandType.TEAR,
    }

    cmd_type = type_map.get(cmd_name, CommandType.UNKNOWN)
    if cmd_type == CommandType.UNKNOWN:
        return None

    params = {}
    if "speed" in cmd:
        params["speed"] = float(cmd["speed"])
    if "turn" in cmd:
        params["turn"] = float(cmd["turn"])
    if "variant" in cmd:
        params["variant"] = int(cmd["variant"])

    return ParsedCommand(
        cmd_type=cmd_type,
        confidence=0.99,  # structured commands are high confidence
        params=params,
        raw_text=json.dumps(cmd, ensure_ascii=False),
        debug_info=f"Structured command: {cmd_name}"
    )


# ─── Test ────────────────────────────────────────────────────────────────

def _test():
    """Run quick tests on the intent parser."""
    test_cases = [
        ("往前走", CommandType.WALK, {"speed": 0.3}),
        ("后退几步", CommandType.WALK, {"speed": -0.3}),
        ("左转！", CommandType.WALK, {"turn": 0.3}),
        ("跳个舞吧", CommandType.DANCE, {}),
        ("你好！", CommandType.WAVE, {}),
        ("停下来", CommandType.STOP, {}),
        ("我想和你握手", CommandType.SHAKE, {}),
        ("今天天气真好，好耶！", CommandType.CHEER, {}),
        ("站起来！", CommandType.STAND_UP, {}),
        ("蹲下！", CommandType.SIT_DOWN, {}),
        ("随便聊聊", None, {}),  # no robot command
        ("讲个笑话", None, {}),  # no robot command
    ]

    passed = 0
    failed = 0
    for text, expected_type, expected_params in test_cases:
        result = parse_text(text)
        if expected_type is None:
            if result is None:
                print(f"  [PASS] '{text}' -> None")
                passed += 1
            else:
                print(f"  [FAIL] '{text}' -> {result.cmd_type.value} (expected None)")
                failed += 1
        else:
            if result is None:
                print(f"  [FAIL] '{text}' -> None (expected {expected_type.value})")
                failed += 1
            elif result.cmd_type != expected_type:
                print(f"  [FAIL] '{text}' -> {result.cmd_type.value} (expected {expected_type.value})")
                failed += 1
            else:
                print(f"  [PASS] '{text}' -> {result.cmd_type.value} (conf={result.confidence:.2f})")
                passed += 1

    # Test structured response
    resp = {
        "text_response": "好的，我跳个舞",
        "action": {"type": "robot", "command": "dance", "variant": 1}
    }
    result = parse_llm_response(resp)
    if result and result.cmd_type == CommandType.DANCE:
        print(f"  [PASS] Structured response -> dance (conf={result.confidence:.2f})")
        passed += 1
    else:
        print(f"  [FAIL] Structured response -> {result}")
        failed += 1

    print(f"\n  Results: {passed} passed, {failed} failed out of {passed + failed}")
    return failed == 0


if __name__ == "__main__":
    _test()
