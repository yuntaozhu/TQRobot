---
type: analysis
updated: 2026-10-06
status: current
---

# Analysis: 如何使用机器人摄像头（Checklist）

## 先确认机型

1. 标准 Bumi（DC_V93）还是 EDU（RealSense D435i）？
2. 有没有算力板（192.168.55.101）？

## 路径 A — EDU + 算力板，自己做视觉

```bash
ssh noetix@192.168.55.101
sudo systemctl stop noetix-video-capture.service
# 按 librealsense 例程打开 D435i
```

用完恢复图传服务（若还要 App 看画面）。

## 路径 B — 无算力板，拿内部流

MediaController（EDU）：

- `init` → `subscribe_internal_video_capture(callback)`
- 帧为 YUYV；可 `pause_video_capture` / `resume_video_capture`

## 路径 C — 把画面喂给机载 Agent

- 采集（如 ffmpeg `/dev/video4` 640x480 yuyv422@30）
- `publish_external_video_stream`
- `set_external_custom_video_data_to_agent_enable(true)`（注意 ≥500ms 间隔）
- Demo：`test_media.py external_video_publish`

## 路径 D — 只给人看

手机 App **图传模式**；开发侧不要停 `noetix-video-capture.service`。

## 本仓库现状

当前 TQRobot/探奇链路**尚未**接入相机话题；若要做「看见学生再说话」，优先确认实机是否 EDU+算力板，再选 A 或 C。

交叉：[camera](../entities/camera.md) · [camera-access](../concepts/camera-access.md)
