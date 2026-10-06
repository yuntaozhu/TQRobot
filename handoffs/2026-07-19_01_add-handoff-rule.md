# Handoff: 添加 CLAUDE.md 项目规范

## 操作时间
2026-07-19

## 操作目标
在全局 CLAUDE.md 中添加 handoff 文档规范，确保每步操作后都有可追溯的记录。

## 修改文件清单
- `C:\Users\87729\.claude\CLAUDE.md` — 在 Project Knowledge Graph 段落前新增 "Handoff 文档规范" 段落
- `C:\waibao\bumi\handoffs\` — 新建 handoffs 文件夹（本次创建）

## 关键决策
- Handoff 文档放在**工作路径下**的 `handoffs/` 文件夹（而非全局路径），这样每个项目有独立的 handoff 历史
- 命名格式 `YYYY-MM-DD_<序号>_<简要描述>.md`，便于时间线和顺序检索
- 文档内容模板包含 7 个必填字段：操作时间、目标、文件清单、决策、状态、下一步、注意事项

## 当前状态
✅ 完成 — 规范已添加，第一个 handoff 文档已创建

## 下一步
回到 Bumi 语音控制 App 移植任务：用户给了 https://tanqibot.up.railway.app/docs 链接需要调查

## 注意事项
- 后续每步操作都必须按此格式写 handoff
- 如果是一步即完成的简单操作（如只读查询），handoff 可简要标注但不应跳过
