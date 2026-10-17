---
type: entity
updated: 2026-10-06
status: current
---

# Entity: ControlCmd / publish_cmd

官方 HighController 发送控制指令的核心类型。交叉引用：[edge-trigger](../concepts/edge-trigger.md) · [teach-mode](../concepts/teach-mode.md) · [action-delta](../analyses/action-delta.md)

## 签名（新文档）

```text
void publish_cmd(double x, double y, double z, ControlCmd action, uint16_t index)
```

| 参数 | 范围 | 含义 |
|------|------|------|
| x | [-1,1] | 纵向，>0 前进 |
| y | [-1,1] | 横向，>0 左移 |
| z | [-1,1] | 转向，>0 左转 |
| action | enum | 模式/动作 |
| index | uint16 | 示教文件索引等 |

约束：两次调用间隔 **≥ 2ms**。  
`x/y/z` 仅在部分 action 生效：文档写明 **TEAR / PLAYTEACH / WALK / SWING / CHEER / SHAKE / DEFAULT**。

本仓库映射：`pack_cmd_axes(ver=x, hor=z)`；`BUMI_CMD_AXES=3` 时 axes=`[x, y, z]`（y 当前常填 0）。

## 枚举（完整，无新增）

| 值 | 名 | 说明 | get_mode 常见结果 |
|----|----|------|-------------------|
| 0 | WALK | 走路（持续速度语义） | 2 |
| 1 | SWING | 挥手 | 8 |
| 2 | SHAKE | 握手 | 9 |
| 3 | CHEER | 欢呼 | 10 |
| 4 | RUN | 预留，不可用 | — |
| 5 | START | 使能/失能 toggle | 0↔30 |
| 6 | SWITCH | 准备模式 | 1 |
| 7 | STARTTEACH | 开始示教 | 11 |
| 8 | SAVETEACH | 保存示教 | 14→29… |
| 9 | ENDTEACH | 弃用 | 12 |
| 10 | PLAYTEACH | 播放示教 | 23 |
| 11 | DANCE | 舞蹈1 | 5 |
| 12 | FALLTOSTAND | 倒地起身 | 27 |
| 13 | STANDTOFALL | 起身倒地 | 28 |
| 14 | DANCE1 | 舞蹈2 | 31 |
| 15 | DANCE2 | 舞蹈3 | 32 |
| 16 | TEAR | 擦眼泪 | 33 |
| 17 | DEFAULT | 空/心跳 | 保持当前 |

代码锚点：`bumi_control/controller.py` → `class Action`。

## 开发含义

- **没有**「新年舞/阿拉伯舞」等新出厂枚举；具名舞蹈不在 HighController 列表里。
- 扩展动作面：示教索引、或 LowController。
