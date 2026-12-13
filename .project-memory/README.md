# 项目记忆库

由 `project-save-load` Skill 管理，2026-12-12 23:03 CST 首次建立，用于交接给 GPT / 其他 agent。

## 当前快照

- `state.md`：项目目标、当前状态、已完成、阻塞与下一步。
- `handover.md`：最紧凑的接手说明，先读这份。
- `todo.md`：现在 / 下一步 / 稍后 / 阻塞 / 已完成。

## 追加历史

- `session-summary.md`：按时间追加的会话记录。
- `decisions.md`：已确认的决策与依据。
- `logs/YYYY-MM-DD.md`：每次存档点的分析日志。
- `archive/`：覆盖前的历史快照。

## 稳定知识

- `technical-notes.md`：架构、命令、Bug 原因与验证方法。
- `cautions.md`：用户要求、已知陷阱、禁止操作、待核实事实、隐私边界。

## 规则

- 不得保存密码、令牌、私钥、Cookie、恢复码或其他完整凭据；只写 `[REDACTED]` 和配置位置。
- 不粘贴真实对话原文；需要举例时用概述。
- 与 `HANDOFF.md` 冲突时，以 `HANDOFF.md` 和当前工作树为准；本目录是补充，不替代项目自己的交接文件。
