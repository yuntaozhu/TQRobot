# 来源: https://web.noetixrobotics.com/docs/
# 抓取时间: 2026-08-04
# 状态: 全文抓取, 含一二三章全部内容

Bumi 整机具备 21 个自由度。单臂拥有 4 个自由度，包括（左手坐标系）：
1. 肩关节pitch
2. 肩关节roll
3. 上臂关节yaw
4. 手肘关节pitch

单腿拥有 6 个自由度，包括：
5. 胯关节pitch
6. 髋关节roll
7. 大腿关节yaw
8. 膝关节pitch
9. 踝关节pitch
10. 踝关节roll
腰关节: 腰关节yaw

详细信息:
| 参数 | Bumi | Bumi-教育版 |
| 高宽厚(站立) | 98cm*35cm*20cm | |
| 带电池重量 | 约17kg | |
| 总自由度 | 21 | |
| 单腿自由度 | 6 | |
| 单手臂自由度 | 4 | |
| 腰部自由度 | 1 | |
| 算力模块 | / | NVIDIA Jetson Orin |
| 关节通讯方式 | Ethercat & Canfd | |
| 关节最大扭矩 | 70N.m | |
| 供电方式 | 锂电池 | |
| 基础算力 | 6 Tops | 6 + 67/117 Tops |
| 二次开发(highcontroller) | 有 | 有 |
| 二次开发(lowcontroller) | / | 有 |
| 续航 | 2~3H |

机载计算机:
| 类型 | 型号 | IP | 用户/密码 |
| 运控板 | 瑞星微 RK3576 | 192.168.55.102 | 不开放 |
| 算力板 | Jetson Orin Nano | 192.168.55.101 | noetix/bumi |
| 算力板 | Jetson Orin NX | 192.168.55.101 | noetix/bumi |

电气接口: RJ45(千兆交换机), USB3.0×2, HDMI

SDK: CycloneDDS 0.11.0, 500Hz C/S架构

ControlCmd 枚举 (uint8_t):
WALK=0, SWING=1, SHAKE=2, CHEER=3, RUN=4, START=5, SWITCH=6,
STARTTEACH=7, SAVETEACH=8, ENDTEACH=9, PLAYTEACH=10, DANCE=11,
FALLTOSTAND=12, STANDTOFALL=13, DANCE1=14, DANCE2=15, TEAR=16, DEFAULT=17

publish_cmd(ver, hor, action, index):
- ver: [-1,1] 纵向, >0前进
- hor: [-1,1] 转向, >0左转
- 不能连续调用, 至少2ms间隔
- ver/hor仅在 SWING,CHEER,SHAKE,WALK,TEAR,PLAYTEACH,DEFAULT 生效

get_mode() 返回:
0=使能, 1=准备, 2=走路, 5=舞蹈, 8=打招呼, 9=握手, 10=欢呼,
11=开始示教, 12=结束示教, 14=保存示教1, 23=播放示教,
26=保护模式, 27=倒地起身, 28=起身倒地, 29=保存示教2,
30=失能, 31=舞蹈1, 32=舞蹈2, 33=擦眼泪

START: workmode==30时发送→使能; workmode!=30时发送→失能
动作边沿触发: 只发一次, 后续循环发DEFAULT

21关节电机信息 [ID:名称:扭矩]:
0:arm_l1(左肩pitch,5Nm)  1:arm_l2(左肩roll,5)  2:arm_l3(左臂yaw,5)  3:arm_l4(左肘pitch,5)
4:leg_l1(左髋pitch,60)  5:leg_l2(左髋roll,60)  6:leg_l3(左大腿yaw,15)
7:leg_l4(左膝pitch,60)  8:leg_l5(左踝pitch,30)  9:leg_l6(左踝roll,30)
10:arm_r1(右肩pitch,5)  11:arm_r2(右肩roll,5)  12:arm_r3(右臂yaw,5)  13:arm_r4(右肘pitch,5)
14:leg_r1(右髋pitch,60)  15:leg_r2(右髋roll,60)  16:leg_r3(右大腿yaw,15)
17:leg_r4(右膝pitch,60)  18:leg_r5(右踝pitch,30)  19:leg_r6(右踝roll,30)
20:waist_1(腰yaw,27)

电机错误码: 02H=过流 03H=电压低 04H=编码器 07H=DRV 08H=超压 09H=欠压 0AH=过流 0BH=MOS温 0CH=线圈温 0DH=通讯丢失 0EH=过载

手柄: axes[0]=右摇杆Y, axes[1]=左摇杆X; button: RB=1 LB=2 X=5 Y=6 B=7 A=8 +=9 -=10

保护模式(26): IMU检测姿态偏移→全身失能, 最高优先级

LowController: 仅EDU版可用

快速开发:
- 有线SSH: ssh noetix@192.168.55.101
- 无线SSH: ssh -p 2222 noetix@[WIFI-IP]
- 编译: cd noetix_sdk_bumi; ./build.sh
- Python: python3 examples_py/test_high.py

安全: 调试全程使用吊架
