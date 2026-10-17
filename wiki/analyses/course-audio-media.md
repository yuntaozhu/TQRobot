---
type: analysis
updated: 2026-10-07
status: current
---

# Analysis: 课件旁白 → MediaController 扬声器

## 结论

课堂 MP3 经 Pad → BumiServer `/api/robot_speak` →（ffmpeg 转 2ch@16k）→ `MediaController.publish_external_audio_playback_stream` 推到 **小布米机身扬声器**（仅 EDU）。

旧 `/api/speak` 仍保留：只在跑 BumiServer 的主机本地播，**不是**机身。

## 链路

1. `TqCoursePlayer` 读 `coursevoice.json` → `urlToBase64(mp3)`
2. `POST /api/robot_speak` `{ mp3_base64 }`
3. `scripts/bumi_media.py`：解码 → 分片 20ms → MediaController
4. 讲课前关闭 `internal_capture_audio → agent`（≥500ms），结束后恢复，避免旁白唤醒对话

## 后端选择

| 优先级 | 后端 | 条件 |
|--------|------|------|
| 1 | `mediacontrol_py` | `BUMI_SDK_BUILD` 或 SDK `build/` 在 path |
| 2 | CLI | `BUMI_EXAMPLE_MEDIA` / `BUMI_TEST_MEDIA` 指向 `example_media` 或 `test_media.py` |

依赖：本机 **ffmpeg**（`BUMI_FFMPEG` 可覆盖）。

## 日志（排障）

| 来源 | 路径（优先） |
|------|----------------|
| BumiServer | `C:\course\logs\bumiserver-YYYYMMDD.log` |
| tanqiBot | `C:\course\logs\tanqibot-YYYYMMDD.log` |
| 回退 | `%APPDATA%\tanqiBot\logs\` |

环境变量：`TQ_LOG_DIR`。状态：`GET /api/robot_speak/status`（含 `log_path`）。

## 冒烟

```bash
python scripts/robot_speak_smoke.py
python scripts/robot_speak_smoke.py --via-http path.mp3
```

交叉：[media-controller](../entities/media-controller.md) · [voice-agent](../concepts/voice-agent.md) · [voice-delta](voice-delta.md)
