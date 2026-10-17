---
type: concept
updated: 2026-10-06
status: current
---

# Concept: 边沿触发

动作类 `ControlCmd`（SWING/CHEER/PLAYTEACH/DANCE…）是**事件**，只发一次；控制循环其余时间发 `DEFAULT`。持续重发会打断未完成动作，表现为卡住/无反应。

WALK 是例外语义：需要持续速度则持续发 WALK，停止发 DEFAULT（本项目积木解释器约定）。

交叉：[control-cmd](../entities/control-cmd.md)
