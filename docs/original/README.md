# Bumi 原厂资料

所有文件来自以下来源, 原封不动保存:

## 来源

1. **Bumi 综合使用文档 (官方)**: https://web.noetixrobotics.com/docs/
2. **GitHub SDK**: https://github.com/Noetix-Robotics/noetix_sdk_bumi
3. **飞书文档** (需登录): https://noetixrobotics.feishu.cn/docx/As2adPO27odPBfxQw1ucK6N4nNe

## 文件清单

| 序号 | 文件名 | 来源 | 说明 |
|:----:|--------|------|------|
| 00 | `00-Bumi综合使用文档-原始.md` | docs/ 本地离线版 | 完整官方文档 |
| 01 | `01-README.md` | GitHub README | SDK 介绍 |
| 02 | `02-common.h` | GitHub include/common.h | ControlCmd枚举+数据结构 (v3.1.0) |
| 03 | `03-highcontroller.cpp` | 本地 SDK src/ | publish_cmd 实现 (v2.0.0) |
| 04 | `04-DDSWrapper.h` | 本地 SDK include/ | DDS topic/reader/writer 定义 |
| 05 | `05-Robot_controlcmd.hpp` | 本地 SDK include/ | ControlCmd IDL 类型定义 |
| 06 | `06-test_comms.py` | 本地 SDK examples_py/ | 通信测试 (躺姿) |
| 07 | `07-dds.xml` | 本地 SDK config/ | CycloneDDS 配置模板 |
| 08 | `08-test_high_github.py` | GitHub examples_py/ | HighController Python 示例 (v3.1.0) ⚠️ 5参数publish_cmd |
| 09 | `09-highcontrol_py.pyi` | GitHub examples_py/ | Python 类型存根 (v3.1.0) |
| 10 | `10-test_high_old_sdk.py` | 本地 SDK examples_py/ | 旧版示例 (v2.0.0) |
| 11 | `11-build.sh` | GitHub | 编译脚本 |
| 12 | `12-CMakeLists.txt` | GitHub | CMake 构建文件 |
| 13 | `13-config_dds.xml` | GitHub config/ | SDK 自带 DDS 配置 |
| 14 | `14-example_high.cpp` | GitHub examples_cpp/ | C++ HighController 示例 |
| 15 | `15-example_low.cpp` | GitHub examples_cpp/ | C++ LowController 示例 |
| 16 | `16-lowcontrol_py.pyi` | GitHub examples_py/ | LowController Python 类型存根 |
| 17 | `17-highcontroller.h` | GitHub include/ | HighController 类声明 |
| 18 | `18-web官方文档.md` | web.noetixrobotics.com/docs/ | 官方文档全文保存 |

## ⚠️ 版本差异

| 项目 | 本地 SDK (v2.0.0) | GitHub SDK (v3.1.0) |
|------|:---:|:---:|
| namespace | `legged` | `noetix` |
| SDK_VERSION | "2.0.0" | "3.1.0" |
| ControlCmd 类型 | `uint8_t` | `uint32_t` |
| publish_cmd 参数 | `(ver, hor, action, index)` | `(x, 0, yaw, action, fileindex)` |
| `sleep_ms` | 全局宏 | 全局宏 |
