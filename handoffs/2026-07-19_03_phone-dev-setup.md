# Handoff: 手机开发环境配置

## 操作时间
2026-07-19

## 操作目标
安装 ADB 工具链，配置手机开发环境，为代码部署做准备。

## 修改文件清单

### 系统安装
- `C:\platform-tools\` — Android Platform Tools v37.0.0 (adb, fastboot, etc.) 已下载解压
- ADB 可执行路径: `C:\platform-tools\adb.exe`

### 新建文件
- 无（仅系统工具安装）

## 关键决策
- ADB 安装在 `C:\platform-tools\`，需要手动加入 PATH 或使用完整路径 `/c/platform-tools/adb`

## 当前状态
⚠️ 进行中 — ADB 工具已安装，但**手机尚未通过 USB 调试授权**

### 已验证
- [x] ADB v1.0.41 安装成功
- [x] `adb start-server` 正常启动 daemon
- [ ] 手机 USB 调试授权 (当前: `adb devices` 显示空列表)

## 下一步（用户手动操作）

### 手机上操作：

1. **开启开发者选项**
   - 设置 → 关于手机
   - 连续点击"版本号" 7 次
   - 提示"您已进入开发者模式"

2. **开启 USB 调试**
   - 设置 → 系统 → 开发者选项
   - 打开 "USB 调试" (USB Debugging)
   - 建议同时打开 "USB 安装" 和 "USB 调试(安全设置)"

3. **连接 USB 并授权**
   - 用 USB 数据线连接手机和电脑
   - 手机屏幕弹出 "允许 USB 调试?" 对话框
   - 勾选 "一律允许使用这台计算机进行调试"
   - 点击 "允许"

4. **确认连接**
   - PC 上运行: `C:\platform-tools\adb.exe devices`
   - 应显示: `XXXXXXX device`（设备序列号）

### 安装 Termux (ADB 连接成功后):

5. **下载 Termux**
   - 手机浏览器打开: https://f-droid.org/packages/com.termux/
   - 下载并安装 Termux APK
   - **注意**: 必须从 F-Droid 安装，Google Play 版本已过时

6. **安装 Termux:API** (提供麦克风/扬声器访问)
   - 同样从 F-Droid 安装: https://f-droid.org/packages/com.termux.api/

7. **在 Termux 中安装依赖**
   ```bash
   pkg update && pkg upgrade
   pkg install python python-pip clang cmake make termux-api
   pip install cyclonedds requests numpy
   ```

8. **部署代码** (PC 上运行)
   ```bash
   cd C:\waibao\bumi
   bash scripts/deploy_to_phone.sh
   ```

## 注意事项
- 如果 ADB 仍检测不到设备，尝试:
  1. 更换 USB 数据线（有些线仅支持充电）
  2. 更换 USB 端口
  3. 在手机上切换 USB 模式（设置 → USB 偏好 → 文件传输/MTP）
  4. 安装手机对应品牌的 USB 驱动（Windows 可能需要）
- Termux 安装后首次启动需要联网
- `termux-api` 包提供 `termux-microphone-record` 等命令，是录音功能的前提
