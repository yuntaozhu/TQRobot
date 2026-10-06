# Bumi 语音控制机器人 (Voice-Controlled Robot App)

通过语音与 [Bumi 双足机器人](https://www.noetix-robotics.com/) 交互。

**架构**: 手机 (Android/Termux) → USB 网卡 → DDS → Bumi 运控板

```
你说"往前走" → 录音 → LLM 语音识别/理解 → 意图解析 → DDS 指令 → 机器人前进
```

## 快速开始

### 环境要求

- Python 3.10+
- CycloneDDS Python 绑定
- Android 手机 (带 OTG + USB 网卡)
- [Termux](https://f-droid.org/packages/com.termux/) (F-Droid 版本)

### 安装

```bash
# 1. 安装 Python 依赖
pip install cyclonedds requests numpy sounddevice scipy

# 2. 生成 DDS 配置 (根据你的网络 IP)
python scripts/gen_dds_config.py --ip 192.168.55.100

# 3. 测试连接
python scripts/test_pipeline.py --test-dds
```

### 运行

```bash
# PC 开发模式 (文本输入)
python app/voice_robot.py --mode text

# PC 开发模式 (全自动语音 VAD)
python app/voice_robot.py --mode auto

# 直接发送命令 (不经过 LLM)
python app/voice_robot.py --cmd "往前走"

# 仅测试语音+LLM (不连机器人)
python app/voice_robot.py --no-robot --mode text
```

## 项目结构

```
bumi/
├── app/                        # 语音控制 App
│   ├── voice_robot.py          # 主程序 (语音+LLM+机器人)
│   ├── intent_parser.py        # 意图解析器 (中文→机器人动作)
│   ├── audio_android.py        # 跨平台音频 (PC + Android)
│   ├── config.py               # 配置管理
│   └── __init__.py
├── bumi_control/               # 机器人 DDS 控制器
│   ├── controller.py           # BumiController (高层控制)
│   ├── types.py                # DDS 类型定义
│   ├── dds.xml                 # CycloneDDS 配置文件
│   └── __init__.py
├── scripts/                    # 工具脚本
│   ├── bumi_cli.py             # 命令行机器人控制台
│   ├── test_comms_py.py        # DDS 通信测试
│   ├── test_pipeline.py        # 完整链路测试
│   ├── gen_dds_config.py       # DDS 配置生成器
│   ├── deploy_to_phone.sh      # 部署到手机
│   └── setup_windows.py        # Windows 环境配置
├── urdf/                       # URDF 仿真模型
├── noetix_sdk_bumi/            # C++ SDK (原始)
├── noetix_sdk_bumi-main/       # C++ SDK (新版)
└── handoffs/                   # 操作记录
```

## 支持的语音命令

| 语音命令 | 机器人动作 |
|---------|-----------|
| 往前走、前进、直走 | 前进 |
| 后退、往后、倒着走 | 后退 |
| 左转、右转、拐弯 | 转向 |
| 跳舞、来段舞、扭一扭 | 跳舞 |
| 挥手、打招呼、你好 | 挥手 |
| 握手、握个手 | 握手 |
| 欢呼、好耶、加油 | 欢呼 |
| 站起来、起来、起立 | 站起 |
| 蹲下、坐下、趴下 | 蹲下 |
| 停下来、停、站住 | 停止 |

## 部署到手机

### 1. 手机端准备

```bash
# 在 Termux 中:
pkg update && pkg upgrade
pkg install python python-pip clang cmake make termux-api
pip install cyclonedds requests numpy
```

### 2. 部署代码

```bash
# 在 PC 上 (需要 ADB):
bash scripts/deploy_to_phone.sh --full
```

### 3. 运行

```bash
# 在手机 Termux 中:
cd ~/bumi_app

# 配置网络 (手机 USB 网卡 IP)
python scripts/gen_dds_config.py

# 测试 DDS 连接
python scripts/test_pipeline.py --test-dds

# 启动语音控制
python app/voice_robot.py --mode text
```

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `BUMI_ROBOT_IP` | `192.168.55.102` | 机器人运控板 IP |
| `BUMI_LOCAL_IP` | `192.168.55.101` | 本机 IP |
| `BUMI_LLM_URL` | `https://tanqibot.up.railway.app` | LLM 服务地址 |
| `BUMI_DEVICE_TOKEN` | `test-token-123` | 设备认证令牌 |
| `BUMI_WALK_SPEED` | `0.3` | 默认步行速度 |
| `CYCLONEDDS_URI` | `file://bumi_control/dds.xml` | DDS 配置文件路径 |

## 网络拓扑

```
┌──────────────────┐       USB 网卡        ┌─────────────────┐
│   手机 (Android)  │ ◄──────────────────► │  Bumi 运控板      │
│                  │   192.168.55.x 子网    │  192.168.55.102  │
│  Termux + Python │       UDP/DDS         │  CycloneDDS      │
│  voice_robot.py  │                       │  (21 关节控制)    │
└────────┬─────────┘                       └─────────────────┘
         │ WiFi/4G
         ▼
┌──────────────────┐
│  LLM 服务         │
│  tanqibot API     │
│  STT → NLU → TTS  │
└──────────────────┘
```

## License

Proprietary — Beijing Noetix Robotics Technology Co., Ltd.
