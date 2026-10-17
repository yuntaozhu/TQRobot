---
type: entity
updated: 2026-10-06
status: current
---

# Entity: HighController

DDS 高层控制：SetMode + ControlCmd + Status 订阅。用户程序跑在算力板或外挂主机（仿 192.168.55.101），连运控板 192.168.55.102。

## 典型流程

1. `init()` / SetMode(High)
2. START → 使能；SWITCH → 准备
3. 边沿发动作；循环 DEFAULT
4. 读 `get_mode()` / Status（电机、IMU、电池）

## 文档强调用途

- 结合语音模块自然语言控制
- 接大模型动态调用原厂动作（**有风险，需安全策略**）

详见 [control-cmd](control-cmd.md) · [safety](../concepts/safety.md)
