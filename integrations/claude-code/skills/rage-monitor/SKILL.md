---
name: rage-monitor
description: 当用户问自己最近为什么老骂 AI、这周被 AI 气了几次、哪个模型最气人、某次对 AI 发火的案发现场、某句话为什么算破防，或要查本机 AI 破防数据时使用。数据来自本机 AI Rage Monitor 的 rage MCP 工具。
---

# AI Rage Monitor

本机有一套 AI Rage Monitor 数据：它扫描 Claude Code、Codex、Claude.ai 和 ChatGPT 的本地对话，用中文词库给「破防」打分。回答相关问题时，先查数据，再回答；不要凭印象编造次数、模型排名或案发原文。

## 工具

- `rage_summary`：周期摘要（指数、事件数、破防率、模型榜、来源、转移率）。默认 `period="7d"`。
- `rage_search`：按关键词搜消息和案发。多个词用空格分隔，表示同时包含。
- `rage_case`：按消息 id 取上下文；默认脱敏，用户明确要原文才传 `raw=true`。
- `rage_explain`：解释一条消息命中了哪些类别、权重和词。
- `rage_leaderboard`：模型/来源榜单，带样本量和 95% 区间。
- `rage_status`：最近扫描时间与各来源计数。
- `rage_scan`：显式触发扫描。只有用户要求刷新数据时才调用。

## 回答规则

1. 先调用工具，再组织答案。
2. 模型排名必须同时说样本量 n 和 95% 区间；样本不足（`min_met=false`）要明说。
3. 引用案发时给时间、来源、模型和一句摘录；不要整段粘贴。
4. 「AI 防御/认错后更气」要用 `summary.transition` 的真实数字，没有显著差异就说没有。
5. 如果数据库为空或没扫描过，直接告诉用户先跑 `rage scan`。
