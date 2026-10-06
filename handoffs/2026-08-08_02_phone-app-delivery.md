# Handoff: 2026-08-08 — 02 手机 App 交付

## 交付物

手机 `~/bumi_app/` 下有完整的独立控制程序。

### 启动方式（桌面图标）

1. **Termux:Widget** — 长按桌面 → 添加 Widget → Termux → 放置
2. 点击 Widget → 看到 `bumi` → 点一下 → 服务启动
3. 浏览器打开 `http://localhost:9550` → 底部分享 → **添加到主屏幕**
4. 桌面出现 Bumi 图标，点击即全屏独立 App

### 文件清单

| 路径 | 用途 |
|------|------|
| `~/bumi_app/phone.py` | 主程序 48KB — DDS + HTTP + Web UI + 日志 |
| `~/bumi_app/b` | 一键启动: `./b` |
| `~/.shortcuts/bumi` | Termux:Widget 桌面快捷方式 |
| `~/bumi_app/logs/` | 日志文件目录 |
| `~/ci/lib/libddsc.so` | CycloneDDS 编译库 1.5MB |
| `~/dds_config.xml` | DDS 配置 (运行时自动生成) |

### 功能清单

| 功能 | 内容 |
|------|------|
| **系统** | 使能/失能 (START) · 准备 (SWITCH) · 停止 (DEFAULT) |
| **运动** | 走路 (WALK) · 起身 (FALLTOSTAND) · 躺下 (STANDTOFALL) |
| **预设动作** | 挥手 · 握手 · 欢呼 · 擦泪 · 舞蹈1/2/3 |
| **示教** | 开始录制 · 保存 · 播放 |
| **LLM 输入** | 自然语言: "站起来" "挥手" "走路0.3" "跳舞" |
| **实时状态** | Mode · 电量 · 姿态 · 加速度 · 角速度 |
| **事件日志** | 两栏切换: Control / Log |
| **连接状态** | 顶部连接条: 🟢在线 / 🟡离线 / 🔴断开, 实时脉冲动画 |
| **安全** | 危险动作弹出确认框, 离线拒绝, 速度限制 ±1.0 |
| **PWA** | manifest.json + SVG 图标, 全屏独立 App |

### 日志系统

每条日志含毫秒级时间戳, 6 级分类:
- **INFO/WARN/ERROR** — 常规/警告/错误
- **DDS** — 通信初始化, 心跳 (每 60s: `frames= N mode= N battery= N%`)
- **STATE** — 模式变化: `Mode 1->27 (倒地起身)`
- **CMD/HTTP** — 每条命令发送结果, HTTP 请求

日志文件: `~/bumi_app/logs/bumi_YYYYMMDD_HHmmss.log`
Web UI `/log` 接口: 最近 200 条

## 当前状态

✅ 代码已部署, 语法验证通过
⏳ 等待: 手机 USB 以太网线连接 Bumi

## 下一步

1. USB Hub 插网线连 Bumi（Bumi 必须开机）
2. Terminal: `./b` 启动服务
3. 浏览器: `http://localhost:9550`
4. 查看日志: `cat ~/bumi_app/logs/bumi_*.log`

## 审查记录 (3 passes)

- Pass 1 (正确性): 27/27 — CDR 偏移, DDS API, struct 布局
- Pass 2 (安全性): 7/7 — 确认弹窗, 速度限制, 离线拒绝, 关机 DEFAULT
- Pass 3 (日志): 启动/网络/DDS/状态/命令/HTTP/心跳/错误/关机 全覆盖
