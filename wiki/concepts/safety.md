---
type: concept
updated: 2026-10-06
status: current
---

# Concept: 安全

- `workmode=26` 保护模式：IMU 姿态异常 → 全身失能，阻断后续动作
- 起身波及约 **3m×3m**，范围内无杂物
- START：mode==30 使能，否则失能
- 课堂默认安全集：SWING；走路/舞蹈限速限时 + 吊架；低电量勿跑移动/舞蹈
- 大模型直接映射任意 ControlCmd：**官方明示有风险**

交叉：合同/方案 `docs/探奇Blockly积木编程-开发方案.md`
