---
type: concept
updated: 2026-10-06
status: current
---

# Concept: 摄像头接入分支

```text
需要画面?
 ├─ 仅 App 查看 → 官方图传（勿停服务）
 ├─ EDU + 算力板开发视觉 → stop 图传服务 → librealsense D435i
 ├─ 无算力板 → MediaController.subscribe_internal_video_capture
 └─ 喂给机载 Agent → publish_external_video_stream (YUYV)
```

交叉：[camera](../entities/camera.md) · [camera-howto](../analyses/camera-howto.md)
