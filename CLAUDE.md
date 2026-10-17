# Bumi 语音机器人项目 — 完整参考文档

> 最后更新: 2026-08-18  
> GitHub SDK 最新版本: v3.1.0 (2026-08-04)  
> 当前状态: ✅ 手机主控 WiFi 桥接器全链路打通, DDS 直连 Bumi 成功

## 开发知识库（优先阅读）

官方文档已按 **Karpathy LLM Wiki** 编译进仓库，后续开发/问答先查 wiki，再查本文件与 raw：

- 入口：[`wiki/index.md`](wiki/index.md) · 总览：[`wiki/overview.md`](wiki/overview.md) · 约定：[`wiki/schema.md`](wiki/schema.md)
- 不可变源：[`raw/`](raw/)（官网快照勿手改；更新用 ingest 流程）
- 动作/语音/相机结论：[`wiki/analyses/`](wiki/analyses/)

---

## 一、项目概述

通过语音控制 [Noetix Bumi 双足机器人](https://www.noetix-robotics.com/)。用户说中文命令 → LLM 识别意图 → DDS 指令 → Bumi 执行动作。

**项目路径**: `C:\waibao\bumi`

### 1.1 连接架构 (2026-08-18 — WiFi 桥接器已打通)

```
手机 (Redmi 14C, Termux + CycloneDDS)
  │  192.168.55.100 (WiFi, DHCP 自动分配)
  │ WiFi (VONETS_2.4G_D258 热点, 密码 12345678)
  ▼
WiFi 桥接器 VONETS VAR11N-300 (AP/桥接模式)
  │  192.168.55.254 (管理页)
  │  网线
  ▼
Bumi 运控板  192.168.55.102
```

**✅ 已验证 (2026-08-18)**:
- 手机 ping 通 Bumi (192.168.55.102, 延迟 8ms)
- 桥接器管理页: http://192.168.55.254 (admin/admin)
- 桥接器已配成 192.168.55.x 网段 (原 192.168.253.x)

### 1.2 桥接器配置要点 (VONETS VAR11N-300)

- 型号: VONETS VAR11N-300 (WiFi Bridge 模式, opmode=0)
- 登录: admin/admin, 管理页 http://192.168.55.254
- 修改 IP: `/goform/setHostip` (POST), 参数 staticIp + staticNetmask
- 重启: `/goform/SystemCommand` (command=reboot)
- 热点: VONETS_2.4G_D258 / 12345678
- 原网段 192.168.253.x → 已改 192.168.55.x (与 Bumi 同网段)

### 1.3 安全约束 (硬性)

- ✅ **只允许**: SWING (挥手) — Action=1
- ✅ **速度限制**: ver ≤ 0.3, hor = 0
- ❌ **严禁**: WALK, FALLTOSTAND, DANCE, CHEER, SHAKE, STANDTOFALL, TEAR, STARTTEACH
- ❌ **严禁**: 任何让机器人站起来的动作
- 桥接器需把 Bumi 的 192.168.55.102 网段桥接到 WiFi, 手机能 ping 通 Bumi 即可

### 1.2 安全约束 (硬性)

- ✅ **只允许**: SWING (挥手) — Action=1
- ✅ **速度限制**: ver ≤ 0.3, hor = 0
- ❌ **严禁**: WALK, FALLTOSTAND, DANCE, CHEER, SHAKE, STANDTOFALL, TEAR, STARTTEACH
- ❌ **严禁**: 任何让机器人站起来的动作
- ⚠️ 机器人必须保持**仰卧姿态** (accel_z ≈ -1.9)

---

## 二、SDK 版本对比

### 2.1 GitHub 最新 (v3.1.0) vs 本地旧版 (v2.0.0)

| 项目 | GitHub v3.1.0 (2026-08-04) | 本地 v2.0.0 |
|------|---------------------------|------------|
| `SDK_VERSION` 宏 | `"3.1.0"` | `"2.0.0"` |
| 命名空间 | `noetix` | `legged` |
| `ControlCmd` 底层类型 | `uint32_t` | `uint8_t` |
| **`publish_cmd` 签名** | `(x, y, z, action, index)` | `(ver, hor, action, index)` |
| `MotorState.error` 类型 | `uint16_t` | `uint8_t` |
| MediaController | ✅ 新增 | ❌ |
| `RLRobotCfg`/`RobotCfg` | ✅ 新增 | ❌ |
| `StreamBuffer` | ✅ 新增 | ❌ |
| `Proprioception` | 含 `robot_quat_` | 不含 |
| 新增目录 | `dds/`, `lib/` | 无 |
| 最近提交 | `57ab087` remove unnecessary data struct | — |
| Contributor | HirresJoe (唯一) | — |

### 2.2 DDS 线格式 (未变，兼容)

```cpp
// RobotControlCmd::ControlCmd — 两个版本完全一致
struct ControlCmd {
    std::array<double, 2> axes;  // [0]=hor/z/转向, [1]=ver/x/前进
    int32_t action;               // ControlCmd 枚举
    uint16_t data;                // 示教索引
};
// 总长: 8+8+4+2+2(pad) = 24 bytes
```

### 2.3 项目适配状态

| 适配项 | 状态 |
|--------|------|
| Python `BumiController` vs v3.1.0 | ✅ 兼容 (签名已对齐 `(x,y,z,action,index)`) |
| `types.py` IDL 类型 | ✅ 匹配 (`axes: array[float64,2]`, `action: int32`, `data: uint16`) |
| `error: uint16` | ✅ 已匹配 v3.1.0 |
| MediaController | ✅ 课堂旁白 `/api/robot_speak`（需 mediacontrol_py 或 example_media + ffmpeg） |
| 边沿触发范式 | ✅ 脚本已遵循 |

### 2.4 数据来源

| 来源 | 路径/URL | 状态 |
|------|----------|------|
| GitHub SDK (最新) | `https://github.com/Noetix-Robotics/noetix_sdk_bumi` | ✅ 已抓取 (2026-08-05) |
| 飞书文档 (Bumi 综合使用文档) | `https://noetixrobotics.feishu.cn/docx/As2adPO27odPBfxQw1ucK6N4nNe` | ⚠️ 需登录，本地有完整副本 |
| 本地飞书副本 | `docs/Bumi-综合使用文档.md` (155KB) | ✅ |
| 飞书环境搭建 | `https://noetixrobotics.feishu.cn/docx/PP2BdXkSUoQ2VOxctJKcEdHanAg` | ⚠️ 需登录 |
| 官方 Web 文档 | `https://web.noetixrobotics.com/docs/` | ✅ 本地摘要 `docs/original/18-web官方文档.md` |

---

## 三、架构与硬件拓扑

### 3.1 目标架构 (手机直连)

```
手机 (Termux + CycloneDDS + Bumi Server)
  │
  │ USB-C Hub (Type-C → RJ45 + PD)
  │ IP: 192.168.55.101 (静态)
  │
  ▼
Bumi 运控板 (192.168.55.102)
```

**手机完全独立运行，不需要 PC**。

### 3.2 PC 调试架构 (当前) (2026-08-01 至今)

```
┌─────────────────────┐         Ethernet (RJ45)        ┌──────────────────┐
│        PC            │ ◄──────────────────────────► │  Bumi 运控板       │
│   Windows 11         │     192.168.55.x 子网          │  192.168.55.102   │
│                      │     网卡: Intel I219-V         │  CycloneDDS       │
│   Python 3.12        │      (以太网)                  │  (21 关节)        │
│   cyclonedds 11.0.1  │                               │  电池: 48V/5100mAh│
│   scripts/wave_*.py  │                               └──────────────────┘
└────────┬─────────────┘
         │ WiFi (192.168.1.x)
         │ ADB over TCP/IP :5555
         ▼
┌─────────────────────┐
│   手机 Redmi 14C     │
│   (待配网卡, 暂未使用) │
│   192.168.1.18       │
└─────────────────────┘
```

### 3.2 目标架构 (手机主控模式)

```
手机 (Termux + Python) ──USB-C Hub──► Ethernet ──► Bumi (192.168.55.102)
     │
     │ WiFi ADB (开发调试)
     ▼
   PC
```

### 3.3 设备清单

| 设备 | 型号/规格 | 角色 | IP |
|------|----------|------|-----|
| Bumi 运控板 | 瑞星微 RK3576, 8+64GB, 6 TOPS | 机器人主控 (不面向用户开放) | `192.168.55.102` |
| Bumi 算力板 | NVIDIA Jetson Orin (Nano/NX) | 二次开发 (EDU版才有) | `192.168.55.101` |
| PC 网卡 Bumi | Intel I219-V (`以太网`) | 连接机器人 | `192.168.55.101` |
| PC 网卡 WiFi | Intel I211 (`以太网 2`) | 上网 + ADB 调试 | `192.168.1.17` |
| 手机 | Redmi 14C (2409BRN2CC), HyperOS, MTK G81 | 未来主控 | WiFi: `192.168.1.18`, USB网卡: 待配 |
| USB Hub | Type-C 转 RJ45 + Type-C PD | 手机连接有线网 | — |

---

## 四、SDK 参考速查

### 4.1 Action 枚举 (ControlCmd)

来源: `noetix_sdk_bumi-main/include/common.h`

| 值 | 枚举名 | 说明 | 文档 mode |
|----|--------|------|----------|
| 0 | WALK | 走路模式 | 2 |
| **1** | **SWING** | **出厂预设动作挥手** 👋 | **8** |
| 2 | SHAKE | 出厂预设动作握手 | 9 |
| 3 | CHEER | 出厂预设动作欢呼 | 10 |
| 4 | RUN | 预留 (不可用) | — |
| 5 | START | 使能/失能 toggle | — |
| 6 | SWITCH | 进入准备模式 | — |
| 7 | STARTTEACH | 开始示教 | 11 |
| 8 | SAVETEACH | 保存示教 | 14/29 |
| 9 | ENDTEACH | 结束示教 (弃用) | 12 |
| 10 | PLAYTEACH | 播放示教 | 23 |
| 11 | DANCE | 舞蹈1 | 5 |
| 12 | FALLTOSTAND | 倒地起身 | 27 |
| 13 | STANDTOFALL | 起身倒地 | 28 |
| 14 | DANCE1 | 舞蹈2 | 31 |
| 15 | DANCE2 | 舞蹈3 | 32 |
| 16 | TEAR | 擦眼泪 | 33 |
| 17 | DEFAULT | 空模式 (停止/心跳) | — |

### 4.2 get_mode() 返回值

| mode | 说明 |
|------|------|
| 0 | 使能模式 |
| **1** | **准备模式** |
| 2 | 走路模式 |
| 5 | 舞蹈模式 |
| **8** | **打招呼 (SWING 执行中)** |
| 9 | 握手 |
| 10 | 欢呼 |
| 26 | 保护模式 |
| 27 | 倒地起身 |
| 28 | 起身倒地 |
| 30 | 失能模式 |
| 31 | 舞蹈1 |
| 32 | 舞蹈2 |
| 33 | 擦眼泪 |

### 4.3 状态机 (官方流程图)

```
  ┌─────────┐  START   ┌─────────┐
  │ 失能(30) │◄────────│ 使能(0)  │
  └─────────┘         └────┬────┘
                           │ SWITCH
                           ▼
                      ┌─────────┐   SWING/CHEER/SHAKE/DANCE    ┌───────────┐
                      │ 准备(1)  │────────────────────────────►│ 执行(8-10) │
                      └─────────┘                             └─────┬─────┘
                           ▲                                      │
                           └────────── 动作完成/超时 ──────────────┘
```

### 4.4 电机错误码

| 码 | 说明 |
|----|------|
| 0x00 | 正常 |
| 0x01 | 未负载/待机 (非故障) |
| 0x02 | 电机过流 |
| 0x03 | 电机电压过低 |
| 0x04 | 电机编码器错误 |
| 0x07 | DRV驱动错误 |
| 0x08 | 超压 |
| 0x09 | 欠压 |
| 0x0A | 过流 |
| 0x0B | MOS过温 |
| 0x0C | 电机线圈过温 |
| 0x0D | 通讯丢失 |
| 0x0E | 过载 |

---

## 五、DDS 通信详解

### 5.1 Topic 名称

| Topic | 类型名 | Python Topic 字符串 | 方向 |
|-------|--------|-------------------|------|
| SetMode | `RobotSetMode::SetMode` | `"Control_Mode_Topic"` | PC→Bumi |
| ControlCmd | `RobotControlCmd::ControlCmd` | `"Control_Cmd_Topic"` | PC→Bumi |
| StatusData | `RobotStatus::StatusData` | `"Robot_Status_Topic"` | Bumi→PC |

### 5.2 ControlCmd 数据格式

```
IDL struct ControlCmd {
    double axes[2];   // [0]=hor (右摇杆Y, 转向), [1]=ver (左摇杆X, 前后)
    int32_t action;   // ControlCmd 枚举值
    uint16_t data;    // 示教文件索引
};
// 总长 24 bytes: 8+8+4+2+2(pad)
```

### 5.3 publish_cmd 参数对应

```cpp
// C++ SDK: highcontroller.cpp
void publish_cmd(double ver, double hor, ControlCmd action, uint16_t index) {
    controlcmd.axes()[0] = hor;    // ⚠️ 第一个是 hor!
    controlcmd.axes()[1] = ver;    // ⚠️ 第二个才是 ver!
    controlcmd.action() = (int32_t)action;
    controlcmd.data() = index;
}
```

### 5.4 CycloneDDS 配置 (dds.xml)

```xml
<CycloneDDS>
    <Domain id="any">
        <General>
            <NetworkInterfaceAddress>192.168.55.101</NetworkInterfaceAddress>
            <Transport>udp</Transport>
            <AllowMulticast>false</AllowMulticast>
        </General>
        <Discovery>
            <ParticipantIndex>auto</ParticipantIndex>
            <Peers>
                <Peer address="192.168.55.102"/>
            </Peers>
        </Discovery>
        <Compatibility>
            <StandardsConformance>lax</StandardsConformance>
        </Compatibility>
    </Domain>
</CycloneDDS>
```

### 5.5 关键约束

- **动作指令必须边沿触发** (只发一次)，不能持续发送  
  持续发送会导致动作被反复打断，表现为"卡住/无反应"
- **SWING 之后应发 DEFAULT** 保持心跳，不重复触发动作
- **指令间隔 ≥ 2ms** (文档: publish_cmd 不能连续调用)
- **SetMode 后等 500ms** 让 discovery 完成
- **SetMode(mode=1)** = HighController (高层调度)
- **SetMode(mode=2)** = LowController (底层电机，仅EDU版)

---

## 六、演示脚本

### 6.1 安全约束
- **只允许 Action.SWING (挥手)**
- 禁止: walk / dance / cheer / shake / stand / sit / tear / teach
- 速度参数 ver=0.3（低速挥手），hor=0.0（不转向）

### 6.2 脚本文件

| 文件 | 用途 | 状态 |
|------|------|------|
| `scripts/wave_only.py` | ⭐ 老版本挥手脚本 | 已废弃 |
| `scripts/wave_loop.py` | SDK 风格持续循环 → 边沿 SWING | 调试中 |
| `scripts/wave_debug.py` | SWING 调试 | 调试中 |
| `scripts/wave_raw.py` | 纯 DDS API | 调试中 |
| `scripts/wave_v[1-4].py` | 分层 SWING 调试脚本 | 已排障 |
| `scripts/stand_and_wave.py` | ⭐ 起身+挥手完整程序 | **当前使用** |
| `scripts/bumi_ui.py` | ⭐ 终端控制面板 (实时状态+键盘控制) | **当前使用** |
| `scripts/arm_control.py` | ⭐ LowController 手臂电机控制 | **当前使用** |
| `scripts/autopilot.py` | 后台自动监控+SWING | 后台 |
| `scripts/bumi_cli.py` | 交互命令行 (⚠️ 可发任意命令) | 仅调试 |
| `scripts/test_comms_py.py` | DDS 通信验证 (通过) | ✅ 验证用 |
| `scripts/gen_dds_config.py` | 生成 dds.xml | ✅ |
| `scripts/dds_bridge.py` | HTTP→DDS 桥接 (手机代理模式) | ✅ |

### 6.3 运行方式

```bash
# 演示挥手 (唯一安全入口)
cd C:\waibao\bumi
python scripts/wave_only.py

# 验证 DDS 通信 (发 DEFAULT)
python scripts/test_comms_py.py --mode high --skip-network

# 生成 DDS 配置
python scripts/gen_dds_config.py --ip 192.168.55.101 --robot-ip 192.168.55.102
```

---

## 七、已验证的状态

| 检查项 | 状态 | 备注 |
|--------|------|------|
| WiFi 桥接器连通 | ✅ | 手机 ping 通 Bumi 192.168.55.102 (8ms) |
| DDS 连接 (手机) | ✅ | cyclonedds 11.0.1 + libddsc 0.11.0, 500Hz 状态流 |
| START/SWITCH | ✅ | 手机发命令, mode 0→1 切换正常 |
| 状态读取 | ✅ | mode/battery/accel/frames 实时 |
| SWING 发送 | ✅ | 命令发出成功, mode 未跳 8 (需先站立) |
| 手臂 (0-3) error | ✅ | 全部 0x00 |

### 7.1 手机 DDS 最终方案 (2026-08-18 打通)

**问题**: cyclonedds Python 包 11.0.1 需要 libddsc 0.11.0, 且不兼容 Python 3.14 (PEP 649)。

**解决步骤**:
1. PC clone CycloneDDS master (版本 11.0.1), 打包推手机
2. 手机编译 (pthread setinheritsched 补丁 + CMAKE_SYSTEM_NAME=Linux)
3. 装 Python 3.13 (cyclonedds 兼容, 3.14 的 PEP 649 坏)
4. `CYCLONEDDS_HOME=~/ci011` + 补 `bin/` 目录 (good_directory 要求)
5. patch internal.py 加 Android 支持
6. 用 PC 同款 `bumi_control/` 代码 (types.py + controller.py)

**关键文件**:
- `~/ci011/lib/libddsc.so` — CycloneDDS 0.11.0 (1.9MB)
- `~/bumi_app/phone_server_v3.py` — 主程序 (cyclonedds 包)
- `~/bumi_app/bumi_control/` — 类型定义 (从 PC 复制)

### 7.2 启动命令 (手机)

```bash
export LD_LIBRARY_PATH=~/ci011/lib
cd ~/bumi_app
python3.13 phone_server_v3.py
# 浏览器 http://localhost:9550
```

---

## 八、手机部署

### 8.1 手机环境 (最终)
- **Termux**: `/data/data/com.termux/files/home/bumi_app/`
- **Python**: 3.13.13 (cyclonedds 兼容, 3.14 不兼容)
- **cyclonedds**: ✅ 11.0.1 (cp313 wheel, 自编译)
- **libddsc.so**: `~/ci011/lib/` (0.11.0, 1.9MB)
- **主程序**: `phone_server_v3.py` (cyclonedds 包, 与 PC 一致)
- **依赖**: rich-click, click, rich, markdown-it-py, mdurl, pygments

### 8.2 连接方案演进

| 时间 | 方案 | 结果 |
|------|------|------|
| 8-08 | USB Hub 直连 | ❌ Redmi 14C 无 OTG/USB Host |
| 8-08 | PC 桥接 | ✅ 可用但手机不独立 |
| 8-14 | **WiFi 桥接器 (VONETS VAR11N-300)** | ✅ **当前方案, 全链路打通** |

**WiFi 桥接器方案**:
- 桥接器 AP 模式, 网线口接 Bumi, 手机 WiFi 连热点 VONETS_2.4G_D258
- 桥接器网段已改 192.168.55.x, 手机 DHCP 拿 192.168.55.100
- 手机 ping 通 Bumi 192.168.55.102

### 8.3 手机服务部署 (已验证)

```bash
# 主程序
~/bumi_app/phone.py       # ctypes DDS + HTTP :9550 + Web UI + 日志
~/bumi_app/b              # 一键启动 (自动配网 + 启动服务)

# 启动
./bumi_app/b
# 或
setsid python3 ~/bumi_app/phone.py &

# 日志
cat ~/bumi_app/logs/bumi_*.log
```

### 8.4 ADB 操作速查

```bash
# USB 连接 (初次)
/c/platform-tools/adb.exe devices -l

# WiFi 连接 (USB 已授权后)
/c/platform-tools/adb.exe tcpip 5555
/c/platform-tools/adb.exe connect 192.168.1.18:5555

# 指定设备执行命令
MSYS_NO_PATHCONV=1 /c/platform-tools/adb.exe -s 192.168.1.18:5555 shell "<cmd>"

# 推送文件 (绕过 Git Bash 路径转义)
MSYS_NO_PATHCONV=1 /c/platform-tools/adb.exe -s 192.168.1.18:5555 push <src> /data/local/tmp/
MSYS_NO_PATHCONV=1 /c/platform-tools/adb.exe -s 192.168.1.18:5555 shell "run-as com.termux cp -r /data/local/tmp/<src> /data/data/com.termux/files/home/bumi_app/"

# 安装 Termux
/c/platform-tools/adb.exe install -r /c/waibao/bumi/termux.apk
```

---

## 九、环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `BUMI_ROBOT_IP` | `192.168.55.102` | Bumi 运控板 IP |
| `BUMI_LOCAL_IP` | `192.168.55.101` | 本机(PC)连 Bumi 的网卡 IP |
| `CYCLONEDDS_URI` | `file://bumi_control/dds.xml` | DDS 配置文件路径 |
| `BUMI_LLM_URL` | `https://tanqibot.up.railway.app` | LLM 服务地址 |
| `BUMI_DEVICE_TOKEN` | `test-token-123` | 设备认证令牌 |
| `BUMI_WALK_SPEED` | `0.3` | 默认步行速度 (仅在 WALK 模式) |

---

## 十、项目文件索引

```
bumi/
├── CLAUDE.md                  ← 本文件
├── README.md                  ← 项目简介
├── install_all.sh             ← 一键安装脚本
├── requirements.txt           ← Python 依赖
│
├── phone/                     # 手机 Termux 部署
│   ├── phone_server.py         # ⭐ 手机原生服务器 (直接 DDS, 不经过 PC)
│   ├── setup.sh                # Termux 环境安装 (编译 CycloneDDS)
│   ├── eth_setup.sh            # USB 以太网设置
│   ├── start.sh                # 一键启动
│   └── deploy.bat              # PC 端 ADB 部署脚本
│
├── app/                       # 语音控制 App
│   ├── voice_robot.py         # 主程序 (语音→LLM→机器人)
│   ├── intent_parser.py       # 中文意图解析
│   ├── audio_android.py       # 跨平台音频
│   ├── robot_client.py        # HTTP 桥接客户端
│   └── config.py              # 配置管理
│
├── bumi_control/              # DDS 机器人控制器
│   ├── controller.py          # BumiController 主类
│   ├── types.py               # IDL 类型定义
│   ├── dds_native.py          # ctypes 原生 DDS (备选)
│   └── dds.xml                # CycloneDDS 配置 (自动生成)
│
├── scripts/                   # 工具脚本
│   ├── wave_only.py           # ⭐ 挥手演示 (安全模式)
│   ├── test_comms_py.py       # DDS 通信验证 ✅
│   ├── dds_bridge.py          # HTTP→DDS 桥接
│   ├── bumi_cli.py            # 交互命令行
│   ├── gen_dds_config.py      # 生成 dds.xml
│   ├── test_pipeline.py       # 完整链路测试
│   └── deploy_to_phone.sh     # 部署到手机
│
├── noetix_sdk_bumi-main/      # C++ SDK (官方)
│   ├── src/highcontroller.cpp # ← publish_cmd 实现
│   ├── include/common.h       # ← ControlCmd 枚举定义
│   ├── examples_py/           # Python 示例
│   └── config/dds.xml         # SDK 自带 DDS 配置
│
├── noetix_sdk_bumi/           # C++ SDK (旧版)
│   └── examples_py/test_high.py  # ← 手势控制参考
│
├── android/                   # Android Gradle 项目 (Kivy)
├── urdf/                      # URDF 仿真模型
├── docs/                      # 详细文档
├── handoffs/                  # 操作记录
└── Bumi 综合使用文档/          # 官方 PDF/文档
```

---

## 十一、当前阻塞与下一步

### 阻塞 — SWING 不触发 (2026-08-05 经 12 轮测试, 确定性结论)

**机器人面朝下 (accel_z=+1.68) 导致运控板固件拒绝所有动作命令。**

证据:
- [x] DDS Writer↔Reader 匹配确认 (1↔1), 命令确实送达机器人
- [x] START/SWITCH 正常, 但 SWING/SHAKE/CHEER/TEAR 全部被拒绝
- [x] 排除 10+ 种软件原因 (参数/时序/封装/序列化/版本)
- [ ] **唯一剩余变量: 物理姿态** — 官方要求"面朝上平躺"

### 已验证 OK
- [x] DDS 通信双向正常 (CmdWriter→1 reader, StatusReader→1 writer)
- [x] **DDS 指令通道完全正常** (START/SWITCH 正确改变 mode)
- [x] Status 订阅 (500Hz), 21 电机 + IMU + 电池
- [x] BumiController Python 封装
- [x] ADB WiFi 调试链路
- [x] GitHub SDK v3.1.0 已对比 (DDS 线格式未变, Python 代码兼容)
- [x] CycloneDDS 版本匹配 (11.0.1)
- [x] 手臂 8 关节 error=0x00 (全部健康)

### 调试脚本 (已创建)
| 脚本 | 策略 | 结果 |
|------|------|------|
| `scripts/wave_v1.py` | 基线: 单次 SWING 边沿 + 诊断 | ❌ |
| `scripts/wave_v2.py` | SDK 循环模拟: 100Hz DEFAULT + SWING | ❌ |
| `scripts/wave_v3.py` | 多变体矩阵: 8 组 ver/hor | 待测试 |
| `scripts/wave_v4.py` | 纯 DDS 绕过 BumiController | ❌ |

### 待验证
- [ ] SWING 在仰卧姿态下是否生效
- [ ] 手机→Bumi 直连
- [ ] 语音→LLM→机器人完整链路

---

## Handoff 规范

每步操作在 `handoffs/` 创建记录:
- `YYYY-MM-DD_<序号>_<描述>.md`
- 含: 操作时间/目标/修改文件/关键决策/当前状态/下一步/注意事项
