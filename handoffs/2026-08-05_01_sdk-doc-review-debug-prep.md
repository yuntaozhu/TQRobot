# Handoff: 2026-08-05 — 01 文档阅读 + 调试准备

## 操作时间
2026-08-05

## 操作目标
1. 阅读 GitHub SDK 最新版 (v3.1.0) 和飞书官方文档
2. 对比本地 v2.0.0 与线上 v3.1.0 差异
3. 更新 CLAUDE.md 到最新状态
4. 创建三层调试脚本准备测试 SWING

## 修改文件清单

| 操作 | 文件 | 说明 |
|------|------|------|
| 更新 | `CLAUDE.md` | 新增 SDK 版本对比 (二)、安全约束强化、更新所有章节编号、更新调试计划 |
| 新建 | `scripts/wave_v1.py` | 基线测试 — 与 wave_only.py 一致，增加详细诊断 |
| 新建 | `scripts/wave_v2.py` | SDK 手柄循环模拟 — 100Hz DEFAULT + SWING 单帧边沿 |
| 新建 | `scripts/wave_v3.py` | 多变体矩阵 — 8 种 ver/hor 参数组合依次测试 |

## 关键发现

### SDK 版本差异 (GitHub v3.1.0 vs 本地 v2.0.0)
- **DDS 线格式未变** — 项目 Python 代码兼容最新运控板
- 命名空间: `legged` → `noetix`
- `ControlCmd` 底层: `uint8_t` → `uint32_t`
- `publish_cmd` 签名: `(ver, hor)` → `(x, y, z)` (y 恒为 0)
- 新增 MediaController (不需要)
- 最近提交: 2026-08-04 (昨天), contributor: HirresJoe

### 飞书文档
- 需登录才能看完整内容
- 本地 `docs/Bumi-综合使用文档.md` (155KB) 已包含全部开发内容  
- 关键确认: SWING 时 ver/hor 参数生效、边沿触发必须遵守

### SWING 不触发根因分析
已排除: DDS 连接、Status 订阅、START/SWITCH 模式切换  
待验证: ver 参数非零、topic discovery 时序、腿关节 error=0x01 影响

## 调试脚本策略
| 脚本 | 策略 | 目的 |
|------|------|------|
| wave_v1.py | 简单边沿触发 + 诊断日志 | 基线确认 |
| wave_v2.py | 模拟 SDK 手柄循环 (100Hz) | 排除循环模式差异 |
| wave_v3.py | 8 组参数矩阵 | 找最优 ver/hor |

## 当前状态
准备调试 — 等机器人开机连接

## 调试结果 (2026-08-05 实时测试)

### 环境确认
- ✅ `ping 192.168.55.102` — <1ms, 可达
- ✅ DDS Status 订阅正常
- ✅ Mode=1 (准备模式), 电池 57%
- ✅ 手臂 8 关节 error=0x00 (全部健康)
- ⚠️ 腿+腰 13 关节 error=0x01 (待机，非故障)
- ⚠️ **accel_z=1.68 → 机器人面朝下 (俯卧)**

### 测试结果

| 测试 | 方法 | 结果 |
|------|------|------|
| wave_v1.py | 单次 SWING 边沿触发 (ver=0.3) | ❌ mode 保持 1 |
| wave_v2.py | SDK 循环风格: 100Hz DEFAULT + SWING 边沿 | ❌ mode 保持 1 |
| wave_v4.py | 纯 DDS (绕过 BumiController), 4 组 ver/hor | ❌ 全部失败 |
| 指令通道验证 | START (5): 1→30 ✅, 30→0 ✅, SWITCH (6): 0→1 ✅ | ✅ 通道正常 |
| DEFAULT 心跳 + SWING | 50 帧 DEFAULT 预热后发 SWING | ❌ mode 保持 1 |

### 根因分析
1. **DDS 指令通道已验证正常** — START/SWITCH/DEFAULT 均能正确改变 mode
2. **SWING 命令被运控板收到但拒绝执行** — 不是通信问题
3. **最可能原因: 机器人面朝下 (俯卧)**
   - 官方文档要求: "将 Bumi **面朝上平躺**于地面"
   - SWING 的手臂运动轨迹可能在地面以下 → 运控安全机制拦截
   - 或者 SWING 动作设计为仰卧姿态专用

### 排除的因素
- ❌ ver/hor 参数 (0.0~0.5 都试过)
- ❌ 边沿触发 vs 持续发送
- ❌ DDS 序列化格式
- ❌ Topic discovery 时序
- ❌ BumiController 封装层

### 下一步
1. **将机器人翻转为面朝上 (仰卧)** — accel_z 应约 -1.9
2. 重新运行 wave_v1.py 测试 SWING
3. 如仍失败，需联系 Noetix 技术支持确认:
   - 固件版本是否支持 SWING
   - 是否需要在特定姿态/准备姿势下才能触发

## 注意事项
- ⚠️ **绝不运行** WALK / FALLTOSTAND / DANCE 等危险动作
- 机器人必须仰卧 (accel_z ≈ -1.9)
- 每次测试之间至少间隔 1 秒
- 如机器人异常动作，立即 Ctrl+C + 拔电池
