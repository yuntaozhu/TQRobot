# BumiServer High 桥与 Runtime 架构（保 tanqiBot）

> **版本**：1.0 · 2026-11-04  
> **硬约束**：tanqiBot 继续使用现有 **HighController 桥**（`127.0.0.1:9550`）正常上课。

---

## 1. 双产品边界

| 产品 | 职责 | 端口 | 打包 | 谁用 |
|------|------|------|------|------|
| **BumiServer-High**（现网） | HighController DDS 桥、课堂 `/api/cmd`、示教工作台 `/teach` | **9550** | PyInstaller，随 tanqiBot | 课堂 Pad、示教录制 |
| **BumiRuntime**（规划中） | Low 500Hz、RL/ONNX、MuJoCo Backend、安全 FSM | **9551+**（建议） | Orin/Docker/C++，**不进**课堂 Setup | EDU / 策略部署 |

- **禁止**上课时双开两个 DDS 写端指挥同一台机器人。  
- **禁止**把 PyTorch / TensorRT / 500Hz Low 环打进默认 tanqiBot 安装包。  
- Sim-to-Real 五维优化（去 GIL、零拷贝、RT 隔离、DAMPING、Backend 抽象）落在 **Runtime**，不替换课堂桥。

---

## 2. tanqiBot 兼容面（冻结）

必须保持：

- `GET /api/state`、`POST /api/cmd`、`POST /api/jog`
- `playteach` + `index` → 机身示教槽回放（`wire_data`）
- 启动地址 `http://127.0.0.1:9550`
- 能力探测：`/api/jog` 存在
- 可选增强：`GET /api/state/stream`（SSE，不影响旧客户端）

示教增强（门禁、就绪编排、日志复制）**不得**删除或改名上述接口。

---

## 3. 本阶段已做 / 不做

**已做（High 线，惠及示教，课堂仍可用）：**

- 腿错 ≥10：默认可录（`ignore_leg_gate: true`）；设 `BUMI_IGNORE_LEG_GATE=0` 则硬拒起身 / `teach_ready` / `startteach`
- 模式操作互斥；`force_failed` 停 soft 空转
- 示教 UI：忙线禁用、复位指引、DDS 掉线提示、**忽略门禁黄条**、预检清单
- `playteach` **不因腿错服务端硬拒**（保证上课回放链路）
- **Phase A 解耦**：`bumi_server_high/` 包（见下），`scripts/bumi_server.py` 薄入口；行为与 API 不变
- **Phase B0 工程卫生**：`.gitignore` 含 `__pycache__`；运行时 **Python 3.11**；bak 不进 PyInstaller datas
- **Phase B1 会话 FSM**：`core/session_fsm.py` — 按意图裁决（禁 mode=23 连点 playteach/准备空转；`startteach` 需准备+站立）；`/api/state.session` 可观测；独占 op 与 `_recover_lock` 对齐
- **Phase B2 链路看门狗**：`core/watchdog.py` — 状态超时 / CmdWriter 无订阅者 / mode=23 播放卡死告警；`/api/state.health`；读环 ~1Hz 节流日志
- **Phase B3 指令防抖**：`core/cmd_debounce.py` — `switch/playteach/起身` 等冷却；会话门禁之后生效；`default(17)` 不防抖；`BUMI_CMD_DEBOUNCE_SCALE=0` 关闭
- **Phase B4 腿错策略**：`configs/server_config.yaml` + `core/server_config.py`；启动日志打印有效策略；UI 黄条
- **Phase B5**：`backends/base.py` 窄接口；`dds_high` 拆为 `dds_high_io` / `dds_high_mode` / `dds_high_state` mixin（行为不变；`dds_high.pre_b5.bak.py` 对照）
- **Phase B6**：`GET /api/state/stream` SSE（默认 ~3Hz，`BUMI_STATE_SSE_HZ`）；示教台优先 SSE、失败回退 1s 轮询；`/api/state` 不变
- **Phase B7**：UI 仍走 `html_loader`；`home_ui`/`workbench_ui` 仅 shim；不迁移 FastAPI
- **P0–P3（起身/互斥/链路/硬件）**：`stand_op` 互斥 + abort；两阶段 `pulse_falltostand`；`preflight`/`stalled` 早退；prepare 对 mode 8/2 走 `exit_walk`；`/api/state.hw_warn` + 主页/示教台硬件预警横幅（默认 warn-only，`hw_block_stand` 可硬拦）
- **PR-A/B（示教就绪可靠性）**：SESSION begin/end 清 `abort_event`；busy 下普通 `default` 不置 abort；`exit_walk` force 跳过 soft、soft 单轮 ~2.5s；起身脉冲打满组 + 僵尸 Mode27 唤醒；`send` 去掉 per-send `DDS_MATCH`；`force_failed` 粘滞门禁

**不做（留给 Runtime）：**

- 替换 PyInstaller 为 C++ 推理服务  
- LowController 500Hz 环、Iceoryx、策略 ONNX  

### 3.1 High 包目录（Phase A）

```text
bumi_server_high/
  configs/server_config.yaml
  core/paths.py, constants.py, runtime_log.py, server_config.py,
  session_fsm.py, cmd_debounce.py, watchdog.py
  backends/base.py, dds_high.py, dds_high_{io,mode,state}.py
  server/
    deps.py                      # 共享状态 / jog / speak / DDS gate
    app_factory.py               # create_app + CORS
    intent.py
    routes_state.py | routes_cmd.py | routes_media.py | routes_static.py
  teach/
    static/home.html | teach_workbench.html   # Phase C 外置 UI
    html_loader.py | home_ui.py | workbench_ui.py
    slots_handoff.py | routes.py
  service.py                     # 薄启动（挂 deps.bumi + app.run）
  main.py
scripts/bumi_server.py           # 入口（PyInstaller 仍指向此处）
scripts/bumi_server.monolith.bak.py
bumi_server_high/service.phase_a.bak.py
```
  

---

## 4. 发版注意

- **运行时 Python 3.11**（conda env `bumi`）；勿用 3.14 跑现场服务  
- 改 High 源码后：`packaging/build_exe.bat` → `dist` + `dist-autoip`  
- tanqiBot `extraResources` 指向 `dist-autoip/BumiServer`  
- `service.phase_a.bak.py` / monolith bak：**保留源码对照，不进 datas**  
- 课堂回归：启动 → 连机 → 翻页 playteach → jog  
- 腿错：录课可用默认忽略；课堂样机发版说明建议 `BUMI_IGNORE_LEG_GATE=0`  

---

*课堂吃 High；策略吃 Runtime；示教在 High 上做强。*
