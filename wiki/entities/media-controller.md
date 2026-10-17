---
type: entity
updated: 2026-10-06
status: current
---

# Entity: MediaController

**仅 EDU**。经 DDS 连接运控板语音模块：扬声器/麦克风、语音交互 Agent、音视频流。

## 能力分组

1. **系统控制**：`TO_WAKEUP` / `TO_SLEEP` / `TO_RESET`；订阅 `SystemStatus` / `SystemError`
2. **Agent 配置**：音量 0–200、休眠超时、唤醒词增删、唤醒/休眠回复词、提示音开关、各数据流导向开关
3. **音频**：订阅内部采集/播放；发布外部音频到 Agent 或扬声器；pause/resume
4. **视频**：订阅内部采集（**无算力板**）或脱敏流；发布外部视频给 Agent；pause/resume 采集

## 音频格式硬约束

| 方向 | channels | sample_rate | format |
|------|----------|-------------|--------|
| 采集 IO | 8 | 16000 | 2（小端 16bit）交错 |
| 播放 IO | 2 | 16000 | 2 |

## 危险约束

所有 **set agent 配置** 调用间隔 **≥ 500ms**，否则可能打崩语音交互系统。

## Demo

SDK：`examples/cpp/example_media.cpp`、`examples/py/test_media.py`  
例：`internal_audio_capture`、`external_video_publish`（ffmpeg `/dev/video4` 640x480 yuyv422@30 → `publish_external_video_stream`）

## 本仓库课堂旁白

- API：`POST /api/robot_speak`（`scripts/bumi_media.py`）
- 格式：MP3 → ffmpeg → 2ch@16k → `publish_external_audio_playback_stream`
- 详见 [analyses/course-audio-media.md](../analyses/course-audio-media.md)

交叉：[voice-agent](../concepts/voice-agent.md) · [camera](camera.md)
