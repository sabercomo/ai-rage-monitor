---
description: 查看本周 AI 破防摘要，或搜索/回放/解释一次案发
argument-hint: [search <关键词> | case <id> | explain <id> | leaderboard]
allowed-tools: mcp__rage__rage_summary, mcp__rage__rage_search, mcp__rage__rage_case, mcp__rage__rage_explain, mcp__rage__rage_leaderboard, mcp__rage__rage_status
---

用户请求：$ARGUMENTS

根据参数选择 rage MCP 工具：

- 没有参数：调用 `rage_summary`，period 用 `7d`，top_cases 用 3。
- `search <关键词>`：调用 `rage_search`，query 为关键词，period 用 `all`，limit 10。
- `case <id>`：调用 `rage_case`，id 原样传入，context 用 3，默认不要 raw。
- `explain <id>`：调用 `rage_explain`，id 原样传入。
- `leaderboard`：调用 `rage_leaderboard`，period 用 `30d`。

回答用中文，简洁，先给结论再给证据。模型榜必须同时给出样本量 n 和 95% 区间；`min_met=false` 要标注「样本不足」。没有数据就直接说没有，不要编造案发或百分比。原文只在用户明确要求时用 `rage_case` 的 `raw=true`。
