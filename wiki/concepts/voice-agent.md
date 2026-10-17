---
type: concept
updated: 2026-10-06
status: current
---

# Concept: 语音控制的两条栈

## A. 机载语音 Agent（官方 MediaController，EDU）

- 唤醒词 / 回复词 / 休眠超时 / 音量
- 麦克风 → Agent；Agent → 扬声器
- 可开关：内部采集进 Agent、外部音频/视频进 Agent
- 状态：READY / SLEEPED / WAKEUPED；原因含 AUDIO_WAKEUPED、TIMEOUT_SLEEPED 等

## B. 本仓库外挂栈（已落地）

手机/PC 录音 → 云端/本地 LLM（ASR+意图）→ DDS `ControlCmd`

不依赖 MediaController；标准机与 EDU 均可（只要 DDS 通）。

## 关系

- A 适合「机器人自带对话」；B 适合「可控、可审计的课堂脚本 + 自定义 LLM」
- 文档写 HighController「结合语音模块 / 接大模型」——可把 B 的意图输出映射到 A 未覆盖的动作表
- 独立「语音模块使用文档」入口在官网导航；本次未成功抓到正文，标为 gap

交叉：[voice-delta](../analyses/voice-delta.md) · [media-controller](../entities/media-controller.md)
