# Handoff: 架构切换 — 手机主控 + CLAUDE.md 定义

## 操作时间
2026-08-01 16:50

## 操作目标
将架构从「PC 连 Bumi」改为「手机做主控，PC WiFi 调试」，并创建项目 CLAUDE.md 定义基础概念和模式。

## 修改文件清单
- `C:\waibao\bumi\CLAUDE.md` — 新建，项目级 CLAUDE.md（架构、设备、模块、约束、状态）

## 关键决策
1. **手机主控架构**: 手机通过 USB-C Hub 上的 RJ45 口直连 Bumi 运控板，PC 仅通过 WiFi ADB 调试手机
2. **两条独立链路**: WiFi (192.168.1.x) 用于 ADB 调试，USB 以太网 (192.168.55.x) 用于 DDS 机器人通信
3. **安全模式**: 演示阶段只允许 SWING(挥手)，`scripts/wave_only.py` 是唯一入口，排除其他动作

## 当前状态
进行中 — CLAUDE.md 已写，但手机端尚有阻塞项：
- [ ] 手机 `eth0` 未配 IP (需在手机 Termux 里 `ip addr add 192.168.55.100/24 dev eth0`)
- [ ] 手机缺少 cyclonedds (需要 C 库，备选方案是 PC 运行 `dds_bridge.py` 做 HTTP→DDS 桥接)
- [ ] Bumi 网线未接入

## 下一步
1. 手机配好 eth0 IP 并连通 Bumi
2. 决定走「PC 桥接」还是继续尝试在手机装 cyclonedds
3. 从手机发一次 SWING 验证完整链路

## 注意事项
- ADB shell 下 `ip addr add` 被拒绝 (Permission denied)，可能需要在手机 HyperOS 设置里开网络权限，或在 Termux 里用 `sudo` 不行的话试试 `termux-usb` 或直接用系统 Ethernet 设置
- 代码同时存在 PC (`C:\waibao\bumi`) 和手机 (`/data/data/com.termux/files/home/bumi_app`)，改了 PC 记得 push
