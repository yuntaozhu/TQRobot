# Handoff: 手机开发环境配置完成

## 操作时间
2026-07-22

## 操作目标
在手机 (Xiaomi 2409BRN2CC, Android 14, arm64-v8a) 上配置 Termux 环境，部署 Bumi 语音控制代码。

## 修改文件清单

### 系统工具
- `C:\platform-tools\` — ADB v37.0.0 已安装
- 手机: 已安装 Termux (F-Droid v0.118.0) bootstrap 完成

### 已部署到手机 (Termux `~/bumi_app/`)
- `bumi_control/__init__.py` ✓
- `bumi_control/controller.py` ✓
- `bumi_control/types.py` ✓
- `app/__init__.py` ✓
- `app/config.py` ✓
- `app/intent_parser.py` ✓ (35 tests passed on PC)
- `app/audio_android.py` ✓
- `app/voice_robot.py` ✓
- `scripts/gen_dds_config.py` ✓
- `scripts/test_pipeline.py` ✓

### 手机 Termux `~` 目录
- `setup.sh` — 一键安装所有依赖（Python + pip + clang + cyclonedds + requests + numpy）
- `deploy.sh` — 一键部署（检测IP → 生成DDS配置 → 测试连接）

## 当前状态
⚠️ 等待手动操作 — 代码已推送到手机，Python 依赖需要通过手机 Termux 手动安装

### 原因
手机移动网络下载 122MB 软件包速度较慢，通过 ADB `run-as` 方式运行长时间下载命令容易超时（10分钟内未完成）。

## 下一步（用户在手机上操作）

### 1. 打开 Termux，运行安装脚本：
```bash
bash setup.sh
```
等待约 5-15 分钟（取决于网速），看到 "✅ 安装完成！" 即可。

### 2. 运行部署脚本：
```bash
bash deploy.sh
```
这会自动检测 USB 网卡 IP、生成 DDS 配置、测试与机器人连接。

### 3. 启动语音控制：
```bash
cd ~/bumi_app
python app/voice_robot.py --mode text
```

## 注意事项
- `setup.sh` 会下载约 122MB 软件包 + 编译安装 cyclonedds（安装后占约 713MB 存储）
- `deploy.sh` 需要 USB 网卡已连接机器人（192.168.55.102）
- 如果 deploy.sh 找不到 192.168.55.x 的 IP，会自动用默认 192.168.55.100
- cyclonedds 的 pip 安装可能需要编译，所以必须装 clang/cmake/make
- Termux 上的录音需要 `termux-api` 包（setup.sh 已包含）
