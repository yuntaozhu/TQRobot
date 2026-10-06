# Handoff: 2026-08-08 — 01 起身+挥手+手臂控制+UI

## 操作时间
2026-08-08

## 操作目标
根据调试结论（SWING 需要先站起来），编写三个完整控制程序

## 新建文件

### 1. `scripts/stand_and_wave.py` — 起身+挥手
完整流程:
1. 网络检查 (ping 192.168.55.102)
2. 安全检查确认 (y/N 确认)
3. DDS 初始化 (HighController mode=1)
4. 姿态检测 (IMU)
5. 使能 (mode 30→0) → 准备 (0→1)
6. **FALLTOSTAND** (action=12) — 起身
7. 监控 mode 变化 (1→27→1)，超时 30s
8. 稳定等待 3s
9. **SWING** (action=1, ver=0.3) — 挥手
10. 监控 SWING 完成

安全特性:
- 起身前 y/N 确认
- 起身中实时监控模式变化
- mode=26 (保护模式) 自动中止
- DEFAULT 心跳保持连接
- Ctrl+C 紧急 DEFAULT + 安全退出

用法: `python scripts/stand_and_wave.py` (需确认) / `--confirm` (跳过确认)

### 2. `scripts/bumi_ui.py` — 终端控制面板
实时状态面板 + 键盘手动控制:

按键:
- [1] START — 使能/失能 toggle
- [2] SWITCH — 进入准备模式
- [S] STAND — 起身 (FALLTOSTAND) ⚠️需确认
- [W] WAVE — 挥手 (SWING, ver=0.3)
- [D] DEFAULT — 安全停止
- [R] REFRESH — 刷新状态
- [Q] QUIT — 安全退出

显示:
- 当前 mode + 中文名称 (颜色高亮)
- IMU: 加速度、角速度、四元数、面朝向判断
- 电池: SOC、温度
- 手臂关节: 8 个位置 + 错误码
- 腿部错误统计
- 事件日志 (最近 8 条)

用法: `python scripts/bumi_ui.py`

### 3. `scripts/arm_control.py` — 手臂电机控制 (LowController)
通过 SetMode(2) 进入 LowController，直接控制 21 个电机:

模式:
- `--joint 0 --delta 0.05` — 移动单个关节
- `--demo` — 安全挥手 demo
- `--interactive` / `-i` — 交互式控制

安全设计:
- 只控制手臂关节 (0-3, 10-13)，腿+腰锁定
- 每步 ≤ 0.03 rad, kp ≤ 2.0, kd ≤ 0.3
- 关节硬限位在文档范围内
- Ctrl+C 5 级渐降卸力

用法: `python scripts/arm_control.py --interactive`

## 当前状态
三个程序已就绪，等待机器人开机测试

## 下一步
1. 确保机器人开机、面朝上、以太网连接
2. 运行 `python scripts/bumi_ui.py` — 手动控制面板
3. 或运行 `python scripts/stand_and_wave.py` — 一键起身+挥手
4. 如果需要单独控制手臂: `python scripts/arm_control.py --interactive`

## 注意事项
- ⚠️ FALLTOSTAND 会让机器人站起来，需确保场地安全
- ⚠️ 文档要求: 地面平坦、无杂物、周围 2m 安全距离
- ⚠️ 调试建议使用吊架
- ⚠️ 手臂控制仅 EDU 版 Bumi 可用
- 遇到异常立即 Ctrl+C
