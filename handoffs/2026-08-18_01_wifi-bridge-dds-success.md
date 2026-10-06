# Handoff: 2026-08-18 — WiFi 桥接器方案全链路打通

## 操作时间
2026-08-18

## 操作目标
手机通过 WiFi 桥接器 (VONETS VAR11N-300) 直连 Bumi, 替代 USB Hub 方案

## 完成结果

### ✅ 全链路打通
```
手机 (192.168.55.100) --WiFi--> 桥接器 VONETS (192.168.55.254) --网线--> Bumi (192.168.55.102)
```

验证日志:
```
[11:36:41] DDS 连接成功! mode=0(使能模式) 电池=67%
[11:36:41] Server: http://localhost:9550
```

### 关键步骤

1. **桥接器配置** (VONETS VAR11N-300, admin/admin)
   - 管理页 http://192.168.55.254 (原 192.168.253.254)
   - 改网段: `/goform/setHostip` POST staticIp=192.168.55.254
   - 重启: `/goform/SystemCommand` command=reboot
   - 热点 VONETS_2.4G_D258 / 12345678

2. **手机 CycloneDDS 编译** (解决版本不匹配)
   - 问题: pip cyclonedds 11.0.1 需 libddsc 0.11.0, 且不兼容 Python 3.14
   - 解决: PC clone CycloneDDS master(11.0.1) → 手机编译 → 装 Python 3.13
   - libddsc.so 0.11.0 → `~/ci011/lib/` (1.9MB)

3. **主程序 phone_server_v3.py**
   - 用 cyclonedds 包 (与 PC 一致), 替代之前有 bug 的 ctypes 方案
   - 复制 PC 的 bumi_control/ 类型定义

## 修改文件清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `phone/phone_server_v3.py` | 新建 | 主程序 (cyclonedds 包) |
| `phone/dds_test.py` | 新建 | DDS 连通测试 |
| `phone/rebuild_011.sh` | 新建 | 重编译 CycloneDDS 0.11.0 |
| `phone/build_011.sh` | 新建 | 编译脚本 (从 PC 推送源码) |
| `phone/test_cyclone.py` | 新建 | cyclonedds import 测试 |
| `phone/patch_internal.py` | 新建 | patch Android 支持 |
| `CLAUDE.md` | 更新 | 记录 WiFi 桥接器方案 + 打通状态 |

## 当前状态
✅ 手机 DDS 直连 Bumi 成功, 500Hz 状态流稳定
✅ START/SWITCH 模式切换正常 (0→1)
✅ SWING 命令发送成功 (mode 未跳 8, 需先站立)
⏳ 待验证: 让机器人站立后 SWING 是否触发

## 下一步
1. 手机打开浏览器 http://localhost:9550 查看控制界面
2. 如需完整挥手, 需让机器人先站立 (FALLTOSTAND, 用户在场时)
3. 可把 phone_server_v3.py 设为 Termux 开机自启

## 注意事项
- ⚠️ 手机必须连 VONETS_2.4G_D258 热点 (不是家里 WiFi)
- ⚠️ Python 3.13 才有 cyclonedds, 不能用 3.14
- ⚠️ 桥接器断电重启后网段配置保留 (已保存)
- ⚠️ 严禁站立动作 (需用户在场 + 场地安全)
