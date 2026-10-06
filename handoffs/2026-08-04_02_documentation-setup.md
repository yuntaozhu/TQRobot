# Handoff: 项目文档体系建设

## 操作时间
2026-08-04

## 操作目标
基于 Bumi 原厂文档 (web.noetixrobotics.com/docs/) 和 GitHub SDK 仓库，建立完整的项目文档体系。

## 修改文件清单

### 新建
- `docs/01-Bumi硬件与启动.md` — 机器人规格、开机流程、安全须知 (来源: 官方文档)
- `docs/02-DDS通信与SDK.md` — SDK 架构、编译、DDS 协议、Python 接入方案对比 (来源: GitHub + SDK源码)
- `docs/03-控制指令参考.md` — ControlCmd 枚举、publish_cmd 接口、get_mode 表、状态机 (来源: 官方文档 + common.h)
- `docs/04-演示操作手册.md` — 挥手演示完整流程、安全约束、脚本清单
- `docs/05-手机部署方案.md` — ADB 调试、阻塞问题、三种可行方案
- `docs/06-网络配置.md` — IP 分配、PC 配网、DDS 配置、故障排查

### 更新
- `CLAUDE.md` — 重写为完整项目参考 (架构/设备/SDK/DDS/脚本/状态/索引)

## 关键决策

1. **优先级**: 所有技术数据以 Bumi 官方文档和 GitHub SDK 源码为准
2. **分文件组织**: 拆为 7 个独立文档而非一个大文件，方便按需查阅
3. **中英对照**: 保持原厂术语 (ControlCmd, workmode 等) 的英文名，说明用中文
4. **状态透明**: 明确标注已验证/待解决/阻塞项

## 当前状态
✅ 文档体系建设完成

## 已知阻塞 (来自本次调试)
- SWING 命令发出后 workmode 未跳到 8 (DDS 双向通信正常)
- 13 个腿+腰关节 error=0x01, 手臂 (0-3, 10-13) 无错误
- 手机 eth0 无 IPv4 (Android 非 root 限制)
- 手机无 cyclonedds

## 下一步
- 解决 SWING 不触发问题 (编译 SDK pybind 或联系官方技术支持)
- 验证完整挥手效果

## 参考来源
- Bumi 官方文档: https://web.noetixrobotics.com/docs/
- GitHub SDK: https://github.com/Noetix-Robotics/noetix_sdk_bumi
- 飞书环境搭建: https://noetixrobotics.feishu.cn/docx/PP2BdXkSUoQ2VOxctJKcEdHanAg
- 飞书 SDK 文档: https://noetixrobotics.feishu.cn/docx/As2adPO27odPBfxQw1ucK6N4nNe
