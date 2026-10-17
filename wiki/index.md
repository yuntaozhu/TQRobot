# Wiki Index

> 查询时先读本页，再进入具体页面。更新于 2026-10-06。

## Overview
- [overview.md](overview.md) — Bumi 开发知识总览与本轮文档结论

## Schema / Ops
- [schema.md](schema.md) — Karpathy wiki 约定与工作流
- [log.md](log.md) — 操作日志

## Sources
- [sources/noetix-bumi-docs.md](sources/noetix-bumi-docs.md) — 官方《Bumi 综合使用文档》ingest 摘要（2026-10-06）

## Entities
- [entities/control-cmd.md](entities/control-cmd.md) — HighController `ControlCmd` 动作枚举与 `publish_cmd`
- [entities/high-controller.md](entities/high-controller.md) — HighController / DDS 高层控制
- [entities/low-controller.md](entities/low-controller.md) — LowController / 自定义策略
- [entities/media-controller.md](entities/media-controller.md) — MediaController 音视频与语音 Agent
- [analyses/course-audio-media.md](analyses/course-audio-media.md) — 课件旁白→机身扬声器
- [entities/camera.md](entities/camera.md) — 相机硬件与访问路径
- [entities/bumi-hardware.md](entities/bumi-hardware.md) — 机型、自由度、板卡与网络

## Concepts
- [concepts/edge-trigger.md](concepts/edge-trigger.md) — 边沿触发与 DEFAULT 心跳
- [concepts/teach-mode.md](concepts/teach-mode.md) — 示教录制/播放扩展动作
- [concepts/voice-agent.md](concepts/voice-agent.md) — 机载语音交互 vs 本项目外挂 LLM 语音
- [concepts/camera-access.md](concepts/camera-access.md) — 如何使用摄像头（按机型分支）
- [concepts/safety.md](concepts/safety.md) — 保护模式、起身范围、开发安全集

## Analyses
- [analyses/action-delta.md](analyses/action-delta.md) — 动作指令有无新增？能否开发更多动作？
- [analyses/voice-delta.md](analyses/voice-delta.md) — 语音控制相对旧版/本仓库的变化
- [analyses/camera-howto.md](analyses/camera-howto.md) — 摄像头使用路径速查（开发 checklist）
