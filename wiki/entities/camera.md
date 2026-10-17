---
type: entity
updated: 2026-10-06
status: current
---

# Entity: Camera / 图传

| 机型 | 相机 | 访问要点 |
|------|------|----------|
| Bumi 标准 | DC_V93 | App 图传；开发侧见 Media / 设备节点 |
| Bumi-EDU（多数） | RealSense D435i / D435ICB | 算力板直连；`librealsense` |
| EDU_Air | 文档表：除外说明 | 以实机为准 |

## 有算力板

相机在算力板上。调用前：

```bash
sudo systemctl stop noetix-video-capture.service
sudo systemctl disable noetix-video-capture.service   # 若需长期占用
# 恢复：
sudo systemctl start noetix-video-capture.service
sudo systemctl enable noetix-video-capture.service
```

EDU：按 [librealsense](https://github.com/IntelRealSense/librealsense) 例程。

若要把画面喂给机载语音/视觉 Agent：用 MediaController `publish_external_video_stream`（YUYV）。

## 无算力板

- `subscribe_internal_video_capture` 拿内部 camera 流
- `pause_video_capture` / `resume_video_capture`

带算力板若要用脱敏流：`subscribe_internal_video_desensed`（需持续发布外部视频）。

`VideoStream`：format 目前 **仅 YUYV(=1)**；含 width/height/fps/`video_data`。

交叉：[camera-access](../concepts/camera-access.md) · [camera-howto](../analyses/camera-howto.md)
