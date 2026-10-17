---
type: entity
updated: 2026-10-06
status: current
---

# Entity: Bumi 硬件与网络

- 自由度 21：单臂 4、单腿 6、腰 yaw 1
- 运控板 RK3576：`192.168.55.102`，**不对用户开放**
- 算力板 Jetson Orin Nano/NX：`192.168.55.101`，用户 `noetix` / 文档密码 `bumi`（以实机为准）
- SSH：有线 `ssh noetix@192.168.55.101`；无线 `ssh -p 2222 noetix@<WIFI-IP>`
- 外挂开发：自备主机须占用 **101** 同网段角色，经背部 RJ45 交换机与运控通信
- 感知：IMU + 相机；麦克风阵列/扬声器标配
- HighController 全系有；LowController / MediaController **EDU**

交叉：现场拓扑见仓库根 `CLAUDE.md`（WiFi 桥接等实测笔记）
