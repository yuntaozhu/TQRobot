# Wiki Schema（Karpathy LLM Wiki）

本知识库遵循 [Karpathy LLM Wiki](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f) 三层架构：

| 层 | 路径 | 谁写 | 规则 |
|----|------|------|------|
| Raw sources | `raw/` | 人（只增不改） | 官方文档快照、合同、探针记录。LLM **只读** |
| Wiki | `wiki/` | LLM | 编译后的实体/概念/分析页。人主要阅读；LLM 维护 |
| Schema | `wiki/schema.md` + `CLAUDE.md` 指针 | 人+LLM 共进化 | 约定结构与工作流 |

## 目录约定

```
raw/                         # 不可变源
wiki/
  schema.md                  # 本文件
  index.md                   # 内容目录（每次 ingest 更新）
  log.md                     # 追加式操作日志
  overview.md                # 总览与当前开发结论
  sources/                   # 每个 raw 源的摘要页
  entities/                  # 实体：硬件、控制器、枚举、服务
  concepts/                  # 概念：边沿触发、示教、语音 Agent、相机接入
  analyses/                  # 分析：新旧对比、可行性、开发建议
```

## 页面模板

每页顶部可选 YAML：

```yaml
---
type: entity|concept|source|analysis|overview
updated: YYYY-MM-DD
sources: [raw/...]
status: current|stale|conflict
---
```

正文用 `[[wiki路径]]` 或相对 Markdown 链接交叉引用。结论要可被后续开发直接执行。

## 工作流

### Ingest
1. 把新源放入 `raw/`（勿改已有文件；新版本用新文件名）
2. 读源 → 更新/新建 `sources/` 摘要
3. 刷新相关 `entities/`、`concepts/`
4. 若与旧结论冲突，在 `analyses/` 写明并改 `status`
5. 更新 `index.md`，在 `log.md` 追加一条

### Query
1. 先读 `index.md`，再钻具体页
2. 有价值的答案可落成新 `analyses/` 页并回链

### Lint
定期检查：矛盾、过期、孤儿页、缺实体、缺交叉引用、与本仓库代码（`bumi_control/`）不一致。

## 本仓库开发硬约束（写进 wiki 时不得淡化）

- 运控板 `192.168.55.102` 不对用户开放；用户程序跑在算力板/外挂主机
- 动作类 `ControlCmd` **边沿触发**；循环里发 `DEFAULT`
- 保护模式 `workmode=26` 最高优先级，立即停机
- 课堂/探奇场景默认安全集：优先 `SWING`；走路/舞蹈需吊架与限速限时
- `MediaController` **仅 EDU**；配置类 set 接口间隔 ≥ 500ms
