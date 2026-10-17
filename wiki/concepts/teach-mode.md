---
type: concept
updated: 2026-10-06
status: current
---

# Concept: 示教模式（扩展动作的主路径）

在 HighController 上**不增加枚举**也能「更多动作」：

```text
STARTTEACH →（摆姿/录制）→ SAVETEACH(index) → … → PLAYTEACH(index)
```

- `index` 指定示教文件
- SAVETEACH 后 mode 会经退出示教 / 保存示教1 / 保存示教2
- PLAYTEACH 必须边沿触发

适合课堂：预录「点赞」「鞠躬」等，再由语音/积木触发 `PLAYTEACH`。

交叉：[action-delta](../analyses/action-delta.md)
