# 接入其他 Agent

所有接入共用同一个核心：SQLite 和 `rage` CLI。MCP 工具只读，`rage_scan` 需要显式调用。

## 先安装核心

```bash
cd "/Users/mercury/AI Rage Monitor"
python3 -m pip install -e .
rage scan
rage stats --days 7
```

`rage-mcp` 会随 `pip install -e .` 一起安装。数据库默认在 `~/Library/Application Support/AIRageMonitor/rage.sqlite`，可用环境变量 `RAGE_DB` 覆盖。

## Claude Code

插件在 `integrations/claude-code/`，包含：

- `.mcp.json`：注册 `rage` MCP server（`rage-mcp`）；
- `commands/rage.md`：斜杠命令 `/rage`、`/rage search 导出按钮`、`/rage case <id>`；
- `skills/rage-monitor/SKILL.md`：让 Claude 在相关提问时先查 `rage_*`。

本地加载：

```bash
claude --plugin-dir "/Users/mercury/AI Rage Monitor/integrations/claude-code"
```

或者把该目录加进自己的插件市场/插件目录。加载后可以用：

```
/rage
/rage leaderboard
/rage search 小火箭
/rage case <消息 id>
/rage explain <消息 id>
```

## Codex

把 skill 复制到 Codex 的 skills 目录：

```bash
mkdir -p ~/.codex/skills
cp -R "/Users/mercury/AI Rage Monitor/integrations/codex/rage-monitor" ~/.codex/skills/
```

然后可以直接问 Codex「帮我查这周谁最气人」「找一下因为导出按钮骂人的那次」。skill 会调用 `rage stats` / `rage search` / `rage case`。

如果 Codex 配 MCP：

```bash
codex mcp add rage -- rage-mcp
```

## 其他 MCP 客户端

Claude Desktop、Cursor、Windsurf、Magpie 等都填同一条：

```json
{
  "mcpServers": {
    "rage": {
      "command": "rage-mcp",
      "args": []
    }
  }
}
```

没有安装 `rage-mcp` 时可以用：

```json
{
  "mcpServers": {
    "rage": {
      "command": "python3",
      "args": ["-m", "rage.mcp_server"],
      "env": { "PYTHONPATH": "/Users/mercury/AI Rage Monitor/src" }
    }
  }
}
```

工具列表：

| 工具 | 作用 |
|---|---|
| `rage_summary` | 周期摘要：指数、事件、破防率、模型榜 |
| `rage_search` | 关键词搜消息/案发 |
| `rage_case` | 按 id 取上下文（默认脱敏） |
| `rage_leaderboard` | 模型/来源榜单，带样本量与区间 |
| `rage_explain` | 解释一条消息为什么算破防 |
| `rage_status` | 最近扫描时间与计数 |
| `rage_scan` | 显式增量扫描 |

## 隐私

MCP 只在本机 stdio 上通信；除 `rage_scan` 外全部只读。`rage_case` 默认遮蔽邮箱、电话、链接和本地路径，`raw=true` 才返回原文。
