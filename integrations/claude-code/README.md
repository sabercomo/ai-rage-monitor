# AI Rage Monitor · Claude Code plugin

Ask Claude Code about your own AI frustration data without leaving the terminal. The plugin registers the `rage` MCP server and adds a `/rage` command plus a `rage-monitor` skill, so Claude can read the local AI Rage Monitor database: weekly rage index, event count, angriest model with confidence intervals, case replay, and an explanation of why a message scored as a rage event.

## Requirements

Install the Python core first:

```bash
cd "/Users/mercury/AI Rage Monitor"
python3 -m pip install -e .
rage scan
```

`rage-mcp` must be on `PATH`.

## Usage

```bash
claude --plugin-dir "/Users/mercury/AI Rage Monitor/integrations/claude-code"
```

Then run `/rage`, `/rage search 导出按钮`, `/rage case <id>`, `/rage explain <id>`, or just ask “这周谁最气人”.

Data stays local. The MCP tools are read-only until you explicitly call `rage_scan`; `rage_case` redacts emails, phone numbers, URLs and local paths by default.
