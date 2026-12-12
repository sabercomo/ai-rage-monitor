---
name: rage-monitor
description: 当用户问自己最近为什么老骂 AI、这周被 AI 气了几次、哪个模型最气人、某次对 AI 发火的案发现场、某句话为什么算破防，或要查本机 AI 破防数据时使用。通过 rage CLI 读取本机 AI Rage Monitor 数据。
---

# AI Rage Monitor（Codex skill）

本机有一套 AI Rage Monitor 数据：扫描 Claude Code、Codex、Claude.ai、ChatGPT 的本地对话，用中文词库给「破防」打分。回答相关问题时先查数据，再回答；不要编造次数、排名或原文。

## 命令

优先用已安装的 `rage`：

```bash
rage stats --days 7 --json
rage stats --all --json
rage search "关键词" --all --json
rage case <消息 id 或后缀> --context 3 --json
rage explain <消息 id 或后缀> --json
```

如果 `rage` 不在 PATH，用项目内入口：

```bash
PYTHONPATH="/Users/mercury/AI Rage Monitor/src" python3 -m rage stats --days 7 --json
```

要刷新数据时先显式扫描（默认扫 Claude Code 和 Codex）：

```bash
rage scan
```

## 回答规则

1. 先跑命令，再组织答案。
2. 模型榜必须同时给样本量 n 和 95% 区间；`min_met=false` 标注「样本不足」。
3. 引用案发时给时间、来源、模型和一句摘录，不整段粘贴；需要脱敏时加 `--redact`。
4. 「AI 防御/认错后更气」用 `stats` 里的 `transition` 真实数字；不显著就说没有。
5. 数据库为空就告诉用户先跑 `rage scan`。

## MCP 方式（可选）

如果 Codex 配了 MCP，也可以直接调用同名工具：

```bash
codex mcp add rage -- rage-mcp
```

工具：`rage_summary`、`rage_search`、`rage_case`、`rage_explain`、`rage_leaderboard`、`rage_status`、`rage_scan`。
