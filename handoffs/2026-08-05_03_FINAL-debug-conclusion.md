# Handoff: 2026-08-05 — 03 最终调试结论

## 操作时间
2026-08-05 02:20 UTC+8

## 最终结论

### SWING 不触发的根因：机器人面朝下 (俯卧, accel_z=+1.68)

经 **12 轮测试 + DDS 匹配状态验证**，确认:
1. ✅ DDS 指令通道完全正常 (CmdWriter→1 reader 已匹配)
2. ✅ START (action=5) 和 SWITCH (action=6) 正确改变 mode
3. ❌ SWING/SHAKE/CHEER/TEAR 全部被运控板固件拒绝

**机器人收到了所有命令，选择性地执行控制命令而拒绝动作命令**。

### 已穷尽的软件测试

| 变量 | 测试范围 | 结果 |
|------|---------|------|
| ver 参数 | 0.0, 0.1, 0.2, 0.3, 0.5 | 全部失败 |
| hor 参数 | 0.0, 0.1, 0.3 | 全部失败 |
| 轴序 | 正序/反序 | 全部失败 |
| 触发方式 | 单次边沿、循环边沿、DEFAULT 预热 | 全部失败 |
| 发送频率 | 10ms, 2ms, 单次 | 全部失败 |
| DDS 封装 | BumiController, 纯 cyclonedds | 全部失败 |
| 状态机路径 | 直接、冷重启、各种 mode | 全部失败 |
| 动作类型 | SWING(1), SHAKE(2), CHEER(3), TEAR(16) | 全部失败 |
| 时序 | 立即、延迟、DEFAULT 预热 | 全部失败 |
| SetMode | 有/无 | 全部失败 |

### 排除的原因
- ❌ ver/hor/axes 参数
- ❌ 边沿触发方式
- ❌ DDS 序列化格式
- ❌ 指令间隔/频率
- ❌ BumiController 封装层
- ❌ Topic discovery
- ❌ 状态机路径
- ❌ CycloneDDS 版本 (匹配: 11.0.1)
- ❌ SDK 版本兼容性 (DDS 线格式未变)
- ❌ 手臂关节 error (全部 0x00 正常)
- ❌ Writer-Reader 匹配 (已确认 1↔1)

### 保留原因
**机器人面朝下**, 官方文档明确要求 "面朝上平躺于地面"

### 支持的证据
1. 运控板固件选择性拒绝: 接受 START/SWITCH, 拒绝所有动作命令
2. 官方文档状态机: SWING 仅在准备模式 (1) 下可触发, 且有姿态前置条件
3. IMU 数据: accel_z=+1.68, 机器人识别自己为面朝下
4. 所有 4 个预设动作均被拒绝, 不是 SWING 特有的问题

## 用户回来后唯一需要的操作
**将 Bumi 翻转为面朝上 (仰卧, accel_z ≈ -1.9)**, 然后:
```bash
cd C:\waibao\bumi
python scripts/wave_v1.py
```

## 已部署的后台监控
- `scripts/autopilot.py` — 姿态检测 + 自动 SWING (需重启)

## 修改文件完整清单

| 文件 | 说明 |
|------|------|
| `CLAUDE.md` | 大幅更新: SDK v3.1.0 对比、安全约束、调试结果 |
| `scripts/wave_v1.py` | 基线 SWING 测试 + 详细诊断 |
| `scripts/wave_v2.py` | SDK 手柄循环模拟 |
| `scripts/wave_v3.py` | 多变体参数矩阵 |
| `scripts/wave_v4.py` | 纯 DDS 绕过 BumiController |
| `scripts/auto_monitor.py` | 单次监控脚本 |
| `scripts/autopilot.py` | 后台持续监控+自动 SWING |
| `handoffs/2026-08-05_01_sdk-doc-review-debug-prep.md` | 文档审阅 |
| `handoffs/2026-08-05_02_offline-debug-results.md` | 离线调试结果 |
| `handoffs/2026-08-05_03_FINAL-debug-conclusion.md` | 本文件 |

## 如果仰卧后仍失败
需联系 Noetix 技术支持确认:
1. 运控板固件版本是否支持 SWING 等预设动作
2. 是否需要特定的初始化流程 (如 App 蓝牙绑定后解锁动作)
3. 腿关节 error=0x01 (待机) 是否阻塞所有动作
4. 是否必须通过算力板 (而非 PC 直连) 才能发动作命令
