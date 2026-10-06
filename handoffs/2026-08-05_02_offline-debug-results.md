# Handoff: 2026-08-05 — 02 离线调试最终状态

## 操作时间
2026-08-05 02:00 UTC+8

## 操作目标
用户离线后持续 debug SWING 不触发问题

## 调试过程

### 已执行的测试（共 8 轮）
| # | 测试 | 方法 | 结果 |
|---|------|------|------|
| 1 | wave_v1.py | 单次 SWING 边沿触发, ver=0.3 | ❌ |
| 2 | wave_v2.py | 100Hz DEFAULT 循环 + SWING 边沿 | ❌ |
| 3 | wave_v3.py | 8 组 ver/hor 参数矩阵 | ❌ (未执行完全) |
| 4 | wave_v4.py | 纯 DDS, 绕过 BumiController | ❌ |
| 5 | 指令通道验证 | START/SWITCH 循环 | ✅ (1→30→0→1 OK) |
| 6 | DEFAULT 心跳 + SWING | 50 帧预热后 SWING | ❌ |
| 7 | 轴序测试 | 5 种 axes 组合 | ❌ |
| 8 | 冷重启周期 | 强制 disable→enable→prepare→SWING | ❌ |

### 已排除的原因
- ❌ ver/hor 参数值 (0.0~0.5 全试过)
- ❌ 轴序映射 (正序/反序都试过)
- ❌ 边沿触发 vs 持续发送
- ❌ DDS 序列化格式 (START/SWITCH/DEFAULT 均正常)
- ❌ Topic discovery 时序
- ❌ BumiController 封装层
- ❌ SetMode 干扰
- ❌ DEFAULT 预热不足
- ❌ 发送频率 (10ms/2ms 都试过)
- ❌ 指令间隔时间
- ❌ 运行循环缺失 (500Hz 精确循环测试)
- ❌ 旧状态残留 (完整冷重启周期测试)

### 保留原因
- **机器人面朝下 (accel_z=+1.68)**, 官方要求"面朝上平躺"
- SWING 手臂运动在面朝下时会撞地 → 运控安全机制拦截

## 后台监控

### autopilot.py — 已部署并运行中
- **状态**: ✅ 运行正常, 每 ~60s 心跳
- **位置**: `scripts/autopilot.py`
- **日志**: `handoffs/autopilot_log.jsonl`
- **功能**:
  1. 每 2 秒读取机器人状态
  2. 检测 accel_z 变化 (姿态变动时记录)
  3. 每 60 秒发心跳 (cycle count + 当前状态)
  4. **当 accel_z < -0.5 (面朝上) 时自动尝试 SWING**
  5. 成功后记录并停止重复尝试

### 最新状态
- Mode: 1 (准备)
- accel_z: +1.68 (面朝下)
- 电池: 52%
- 等待: 机器人被翻转为面朝上

## 修改文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `CLAUDE.md` | 更新 | SDK 版本对比、安全约束、调试结果 |
| `scripts/wave_v1.py` | 新建 | 基线 SWING 测试 |
| `scripts/wave_v2.py` | 新建 | SDK 手柄循环模拟 |
| `scripts/wave_v3.py` | 新建 |多变体参数矩阵 |
| `scripts/wave_v4.py` | 新建 | 纯 DDS 原始测试 |
| `scripts/auto_monitor.py` | 新建 | 单次监控脚本 |
| `scripts/autopilot.py` | 新建 | 后台持续监控+自动 SWING |
| `handoffs/2026-08-05_01_*.md` | 新建 | 文档阅读+调试准备 |
| `handoffs/2026-08-05_02_*.md` | 新建 | 本文件 |

## 当前状态
⏳ **等待用户翻转机器人** — 一旦 accel_z < -0.5，autopilot 自动触发 SWING

## 用户恢复后的步骤
1. 检查 `handoffs/autopilot_log.jsonl` 看是否有 FACE_UP_DETECTED 事件
2. 如果翻转后 SWING 仍失败，需排查:
   - 固件版本 (可能不是所有固件都编译了 SWING)
   - 联系 Noetix 技术支持
3. 如果 SWING 成功 → 继续语音控制开发

## 注意事项
- autopilot.py 后台进程仍在运行，可 `taskkill` 终止
- ⚠️ 禁止任何站立/行走动作
- 机器人需保持在地面平整处
