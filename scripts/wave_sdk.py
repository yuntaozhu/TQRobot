#!/usr/bin/env python3
"""Mimic SDK test_high.py exactly - edge-triggered SWING with 10ms loop"""
import sys, os, time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bumi_control import BumiController, Action, MODE_NAMES

bot = BumiController()
bot.init(mode=1)

# Wait for status
for _ in range(30):
    if bot.status: break
    time.sleep(0.1)

s = bot.status
print(f"Init mode={s.workmode} ({MODE_NAMES.get(s.workmode,'?')})")

# Enable if needed
if s.workmode == 30:
    bot.send_cmd(action=Action.START)
    time.sleep(0.5)
    s = bot.status
    print(f"  After START: {MODE_NAMES.get(s.workmode,'?')}")

# SWITCH
bot.send_cmd(action=Action.SWITCH)
time.sleep(0.5)
s = bot.status
print(f"  After SWITCH: {MODE_NAMES.get(s.workmode,'?')}")

# Now mimic the SDK loop: send DEFAULT at high rate, SWING edge-triggered once
swing_sent = False
start = time.time()
last_mode = s.workmode

while time.time() - start < 8:
    s = bot.status
    cur = s.workmode if s else -1

    if not swing_sent and time.time() - start > 1.0:
        # Edge-trigger SWING once
        bot.send_cmd(ver=0.0, hor=0.0, action=Action.SWING)
        swing_sent = True
        print(f"{time.time()-start:.1f}s: >> SWING <<")
    else:
        # Default: send DEFAULT to not interfere
        bot.send_cmd(action=Action.DEFAULT)

    if cur != last_mode:
        print(f"{time.time()-start:.1f}s: Mode={cur} ({MODE_NAMES.get(cur,'?')})")
        last_mode = cur

    time.sleep(0.01)  # ~100Hz, matches SDK pattern

print(f"Final mode={bot.status.workmode}")
bot.shutdown()
