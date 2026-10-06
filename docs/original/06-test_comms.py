"""
通信测试（躺姿版）—— 无算力板，机器人在躺姿下进行通信验证。
只验证:
  1. DDS 通信链路正常
  2. 能读写关节状态和 IMU 数据
  3. 电机指令通道正常

安全策略：先读当前角度 → PD 锁死在当前躺姿
   躺姿下关节几乎零负载，用较轻的 PD 参数即可
   退出时渐变卸力，不会突然瘫软
"""

import sys
import os
import time

os.environ["CYCLONEDDS_URI"] = "file://config/dds.xml"
sys.path.append(os.path.abspath("./build"))
from lowcontrol_py import *

NUM_JOINTS = 21

# 躺姿下重力负载小，用较轻的 PD 即可锁住姿态
HOLD_KP = 5.0
HOLD_KD = 0.3

ctrl = LowController.instance()
ctrl.init()
print("[COMMS TEST] LowController 初始化完成")
print("[COMMS TEST] 机器人处于躺姿，无算力板，不执行起身")

# ============================================================
# 第一步：读取当前关节角度
# ============================================================
print("[COMMS TEST] 读取当前躺姿关节状态...")
try:
    states = ctrl.get_joint_state()
    current_positions = [states[i].pos for i in range(NUM_JOINTS)]
    for i in range(NUM_JOINTS):
        print(f"  电机[{i:2d}]: pos={current_positions[i]: 7.4f} rad")
    print("[COMMS TEST] 已捕获当前躺姿角度")
except Exception as e:
    print(f"[COMMS TEST] 读取失败: {e}")
    sys.exit(1)

# ============================================================
# 第二步：锁死当前躺姿 —— 目标 = 当前位置
# ============================================================
cmds = [MotorCmd() for _ in range(NUM_JOINTS)]
for i in range(NUM_JOINTS):
    cmds[i].pos = current_positions[i]   # 目标 = 当前位置，不动
    cmds[i].vel = 0.0
    cmds[i].tau = 0.0
    cmds[i].kp = HOLD_KP                 # 轻刚度，锁住即可
    cmds[i].kd = HOLD_KD
    cmds[i].motor_id = i

print(f"[COMMS TEST] 发送锁定指令（kp={HOLD_KP}, kd={HOLD_KD}, pos=当前位置）...")
try:
    ctrl.set_joint(cmds)
    print("[COMMS TEST] set_joint 成功 —— 躺姿已锁")
except Exception as e:
    print(f"[COMMS TEST] set_joint 失败: {e}")
    sys.exit(1)

# ============================================================
# 第三步：IMU + 电机反馈 回读
# ============================================================
print("[COMMS TEST] 读取 IMU 和关节反馈...")
try:
    imu = ctrl.get_imu_data()
    print(f"  quat:  [{imu.ori[0]:.4f}, {imu.ori[1]:.4f}, "
          f"{imu.ori[2]:.4f}, {imu.ori[3]:.4f}]")
    print(f"  gyro:  [{imu.angular_vel[0]:.4f}, "
          f"{imu.angular_vel[1]:.4f}, {imu.angular_vel[2]:.4f}]")
    print(f"  accel: [{imu.linear_acc[0]:.4f}, "
          f"{imu.linear_acc[1]:.4f}, {imu.linear_acc[2]:.4f}]")
    print("[COMMS TEST] 回读 OK")
except Exception as e:
    print(f"[COMMS TEST] 回读失败: {e}")

# ============================================================
# 第四步：持续循环，始终锁躺姿
# ============================================================
print("[COMMS TEST] 进入持续通信循环（Ctrl+C 退出）...")
print("           每轮刷新锁定位置，不漂移")
loop = 0
try:
    while True:
        states = ctrl.get_joint_state()
        for i in range(NUM_JOINTS):
            cmds[i].pos = states[i].pos
        ctrl.set_joint(cmds)

        if loop % 500 == 0:  # 每秒一次
            imu = ctrl.get_imu_data()
            # 躺姿下 accel_z 应该是 ~-1（base 朝上）或 ~+1（base 朝下）
            print(f"  [{loop:5d}] accel_z={imu.linear_acc[2]:.4f}, "
                  f"pos[0]={states[0].pos:.4f}")

        loop += 1
        time.sleep(0.002)  # 500Hz

except KeyboardInterrupt:
    print("\n[COMMS TEST] 用户中断")

    # 渐变卸力
    print("[COMMS TEST] 安全卸力中...")
    for step in range(20):
        fade = 1.0 - step / 20.0
        for i in range(NUM_JOINTS):
            cmds[i].kp = HOLD_KP * fade
            cmds[i].kd = max(HOLD_KD * fade, 0.01)
        ctrl.set_joint(cmds)
        time.sleep(0.05)
    print("[COMMS TEST] 已安全退出。")
