---
type: source
updated: 2026-10-06
sources: [raw/noetix-bumi-docs-2026-10-06.md]
status: current
---

# Source: Bumi 综合使用文档（官方 Web）

- URL: https://web.noetixrobotics.com/docs/
- Snapshot: `raw/noetix-bumi-docs-2026-10-06.md`
- Also listed in nav（未完整 ingest）: N2/E1 文档、小布米 FAQ、**语音模块使用文档**（独立页；本次抓取 `/docs/voice` 未返回正文）

## 文档结构（开发相关）

1. 关于 Bumi — 自由度、电气、机载计算机、**相机型号**、电池
2. 使用说明 — APP、起身/移动/基本动作/示教/舞蹈/**图传**/语音交互视频
3. 开发指南
   - HighController（`publish_cmd`、`ControlCmd`、`get_mode`）
   - LowController（500Hz 电机、训练框架，EDU）
   - **音频开发 MediaController**（大段新增/展开）
   - **相机例程**
   - 快速开发 / docker / FAQ

## 相对本仓库旧摘要（`docs/original/18-web官方文档.md`，2026-08-04）的显著增量

| 主题 | 旧摘要 | 新文档 |
|------|--------|--------|
| publish_cmd | `(ver, hor, action, index)` | `(x, y, z, action, index)` 含横向 y |
| ControlCmd 列表 | 18 项 | **同 18 项**，无新枚举名 |
| MediaController | 几乎未收录 | 完整接口 + Demo（audio/video/agent） |
| 相机 | 简短 RealSense | 分机型 + systemd 图传服务 + 外部流发布 |
| 语音 | APP 视频级 | 机载 Agent 唤醒/休眠/流控 + 独立「语音模块」入口 |

## 写入 wiki 时已引用的章节锚点

- ControlCmd 表 → [entities/control-cmd.md](../entities/control-cmd.md)
- MediaController → [entities/media-controller.md](../entities/media-controller.md)
- 相机例程 → [entities/camera.md](../entities/camera.md)
