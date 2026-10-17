# Log

## [2026-10-06] ingest | Noetix Bumi 综合使用文档（web）

- 2026-10-07: 落地课件旁白→MediaController（`/api/robot_speak` + `bumi_media.py`）；Pad/服务器文件日志 `C:\course\logs`；见 [analyses/course-audio-media.md](analyses/course-audio-media.md)
- Source: https://web.noetixrobotics.com/docs/ → `raw/noetix-bumi-docs-2026-10-06.md`
- Created wiki skeleton (Karpathy pattern): schema/index/overview/sources/entities/concepts/analyses
- Key findings filed:
  - ControlCmd enum unchanged; more actions via teach / LowController
  - publish_cmd(x,y,z) official; MediaController EDU voice/video agent expanded
  - Camera paths: Media subscribe vs RealSense vs stop figure-transmission service
- Query answers materialized as analyses: action-delta, voice-delta, camera-howto
