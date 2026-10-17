# Overview — Bumi / TQRobot 开发知识

**状态**: current · **更新**: 2026-10-06  
**主源**: [raw/noetix-bumi-docs-2026-10-06.md](../raw/noetix-bumi-docs-2026-10-06.md) · https://web.noetixrobotics.com/docs/

## 一句话

官方文档把 Bumi 二次开发拆成三条路：**HighController（出厂动作+示教）**、**LowController（EDU 底层/RL 新动作）**、**MediaController（EDU 音视频与机载语音 Agent）**；相机按「标准 DC_V93 / EDU RealSense」与「有无算力板」分岔。

## 对本仓库最重要的结论

1. **`ControlCmd` 出厂动作枚举没有新增成员**（仍是 WALK…DEFAULT 共 18 项）。要「更多动作」靠 **示教 PLAYTEACH** 或 **LowController 策略**，不是新枚举。详见 [analyses/action-delta.md](analyses/action-delta.md)。
2. **`publish_cmd` 官方签名已是 `(x, y, z, action, index)`**：纵向 / 横向左移 / 转向。本仓库 `BUMI_CMD_AXES=3` 已对齐；旧固件 `=2` 仍需兼容。
3. **语音最大变化是 EDU 的 MediaController**：唤醒词、音量、内外音频流、视频进 Agent。本项目当前路径仍是「手机/PC + 外挂 LLM → DDS」，与机载 Agent **可并存但不是同一套栈**。详见 [analyses/voice-delta.md](analyses/voice-delta.md)。
4. **摄像头**：无算力板走 MediaController 订阅；有算力板先停 `noetix-video-capture.service`，EDU 用 librealsense，标准机/外挂可 ffmpeg `/dev/video*` 再 `publish_external_video_stream`。详见 [analyses/camera-howto.md](analyses/camera-howto.md)。

## 开发默认路径（探奇课堂）

| 目标 | 推荐接口 | 备注 |
|------|----------|------|
| 挥手/握手/欢呼/擦泪 | HighController 边沿触发 | 安全默认集 |
| 自定义课堂动作 | 示教录制 → PLAYTEACH(index) | 无需改固件 |
| 走路/舞蹈 | HighController + 限速限时 + 吊架 | 高风险 |
| 全新步态/舞蹈 | LowController + RL（仅 EDU） | 工程量大 |
| 机载对话/唤醒 | MediaController（仅 EDU） | set 间隔 ≥500ms |
| 课件旁白机身出声 | `/api/robot_speak` → MediaController | 需 ffmpeg + mediacontrol_py；见 [course-audio-media](analyses/course-audio-media.md) |
| 看画面做视觉 | 按机型选相机路径 | 图传服务会占设备 |

## 与代码的锚点

- 动作枚举：`bumi_control/controller.py` → `Action`
- 轴打包：`bumi_control/types.py` → `pack_cmd_axes` / `BUMI_CMD_AXES`
- 项目运行笔记：根目录 `CLAUDE.md`（现场拓扑）；**开发决策优先以 `wiki/` 为准并回写**
