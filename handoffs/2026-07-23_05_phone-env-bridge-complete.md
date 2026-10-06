# Handoff: 手机环境调通 + 桥接模式适配

## 操作时间
2026-07-23

## 操作目标
解决手机 Termux 上 `libexpat.so.1` 缺失导致 pip 崩溃的问题，升级全部系统包，并改 HTTP 桥接架构让手机无需 cyclonedds 也能控制机器人。

## 修改文件清单

### 新建
- `app/robot_client.py` — 轻量机器人客户端（HTTP → DDS Bridge），无需 cyclonedds
- `scripts/dds_bridge.py` — PC 端 DDS 桥接服务器（Flask HTTP → CycloneDDS）

### 修改
- `app/voice_robot.py` — 新增 `--bridge` 参数，自动检测回退到桥接模式
- `app/__init__.py` — 更新导出
- 手机 `~/setup.sh` — 换清华源
- 手机 Termux 系统包: 69 个包升级 (`apt-get dist-upgrade`)

### 手机环境安装的包
- `python 3.14.6`, `python-numpy 2.4.4`, `clang/cmake/make`
- `flask`, `requests` (pip)
- `libexpat 2.8.2` (修复了 `libexpat.so.1` 缺失)

## 关键决策

1. **HTTP 桥接架构** — 手机不用 cyclonedds（需要交叉编译 C 库且 GitHub 被墙），改为通过 HTTP 调用 PC 的 DDS Bridge
2. **清华镜像源** — apt + pip 都切到 `mirrors.tuna.tsinghua.edu.cn`，下载速度从 10KB/s 提升到 11MB/s
3. **自动回退** — `voice_robot.py` 先尝试导入 `bumi_control`，失败则自动使用 `robot_client` 桥接模式

## 当前状态
✅ 手机开发环境调试完成，所有依赖就绪

## 手机验证结果
```
✅ numpy 2.4.4
✅ requests
✅ flask
✅ app.config
✅ intent parser (往前走 → walk)
✅ audio module
✅ robot client (bridge mode)
⚠️  bumi_control (ModuleNotFoundError) → 自动用 bridge 模式
```

## 运行方式

### PC 端（先启动）
```bash
# 启动 DDS 桥接服务
python scripts/dds_bridge.py
```

### 手机 Termux 端
```bash
cd ~/bumi_app

# 文本模式（推荐先用这个测试）
python app/voice_robot.py --mode text --bridge http://192.168.55.101:9550

# 直接命令
python app/voice_robot.py --cmd "往前走" --bridge http://192.168.55.101:9550
```

## 注意事项
- PC 和手机必须在同一子网（192.168.55.x），PC 先启动 `dds_bridge.py`
- 手机 `--bridge` 参数指向 PC 的 IP:9550
- 如果用 `--bridge` 参数，手机端不需要 cyclonedds
- 未来如果要手机直连机器人（不走 PC），需要在手机上编译安装 CycloneDDS C 库
