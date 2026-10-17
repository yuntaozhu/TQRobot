---
type: analysis
updated: 2026-10-06
status: current
---

# Analysis: 语音控制有什么变化

## 结论

相对本仓库早期「只有 APP 语音演示视频 + 我们自己做外挂 LLM」的状态，新文档的实质变化是：**EDU 正式开放 MediaController，把机载语音 Agent 的配置与音视频流变成可开发 API。**

`ControlCmd` 本身没有「语音专用新动作」。

## 变化清单

| 项 | 变化 |
|----|------|
| MediaController | 大段接口：唤醒/休眠/重启、音量、超时、唤醒词、流开关、订阅/发布音视频 |
| 音频格式 | 采集 8ch@16k、播放 2ch@16k，format=2 |
| 配置频率 | set* ≥500ms |
| Demo | `test_media.py` / `example_media` |
| 导航 | 另有「语音模块使用文档」（正文本次未 ingest，**gap**） |
| 与 HighController | 文档鼓励「语音模块 + 大模型调用原厂动作」 |

## 对本项目的影响

1. **短期**：继续用现有外挂语音链路即可上课；不必阻塞在 MediaController。
2. **中期（若机器是 EDU）**：可试点机载唤醒词 → 我们的意图服务，或把 TTS 播到机器人扬声器（`publish_external_audio_playback_stream`）。**已落地课堂旁白推流**：见 [course-audio-media.md](course-audio-media.md)。
3. **标准机（无 EDU Media）**：仍只能走外挂麦/喇叭或 App。

交叉：[voice-agent](../concepts/voice-agent.md) · [media-controller](../entities/media-controller.md)


