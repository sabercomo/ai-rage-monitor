# AI Rage Monitor · Magpie 插件

在 Magpie 侧栏看「破防档案」，在对话里用 `rage_*` 工具查摘要、搜案发、解释分数；可选 hooks 实时把 Magpie 网关的每一轮对话送进本机分析核心。

## 安装

先安装核心：

```bash
cd "/Users/mercury/AI Rage Monitor"
python3 -m pip install -e .
rage scan
```

再把插件装进 Magpie：

```bash
magpie plugin add "/Users/mercury/AI Rage Monitor/magpie-plugin"
```

插件第一次加载时会找 `rage-mcp`/`rage` 或 `~/.local/bin/rage`，没有就试着用 `python3 -m rage serve` 拉起本地 daemon；也可以用环境变量 `RAGE_BIN`、`RAGE_HOME`、`RAGE_DB` 指定。

## 侧栏

`page/index.html` 只读 `page/data.js` 快照（插件每 15 秒写一次），不联网、不发请求。显示：本周破防指数、今天/最近一小时、前三模型、最近案发、来源和扫描时间。

页面必须加载 `_magpie/bridge.js` 并在 `app.js` 里 `await magpie.ready`；否则 Magpie 10 秒内收不到 hello，会显示「此页面已停止工作 / 页面没有响应」。

`page/data.js` 是运行时生成的私密快照，已加入仓库的 `.gitignore`，不会提交。全新安装时文件可能不存在，插件加载后会写入。

## 工具

| 工具 | 作用 |
|---|---|
| `rage_status` | 本周摘要、模型榜、最近案发 |
| `rage_search` | 关键词/本地相似搜索；`semantic=true` 按意思找 |
| `rage_case` | 按 id 取上下文，默认脱敏 |
| `rage_compare` | 模型/来源对比，带 n 和 95% 区间 |
| `rage_scan` | 显式增量扫描 |

在 Magpie 对话里可以直接说：「帮我找一下因为导出按钮骂人的那次」「这周谁最气人」「Claude 道歉后我炸了几次」。

## 实时 hooks

`package.json` 的 `magpie.hooks` 指向 `hooks.mjs`。Magpie 的 **async gateway hooks** 在 Bun 里运行、可以 `fetch`，所以每一轮完成后把「最后一条用户消息 + 最终回复」POST 到本机 `/api/ingest`；同步的 gateway middleware（moejs）没有 `fetch`，因此没有走那条路。

Magpie 要求 hooks 必须导出 `onRequest`，所以文件里保留一个直通实现，真正写入在 `onResponse`。只处理「请求最后一条就是人类 user 文本」的轮次；tool_result、`<severity>`、`<tools-used-before-summary>`、`<thinking>`、文件更新回执等都会被跳过。

这意味着工具续轮不会入库：Claude Code / Codex 的多轮工具调用会被跳过，它们由本地日志扫描覆盖。hooks 负责的是走 Magpie 的普通对话轮次。

隐私：

- 只保留 `ctx.origin` 为 `local` 或 `magpie-key` 的请求；远程/网关密钥流量默认跳过。
- 子代理请求默认跳过；需要时在插件 Options 里设 `{"includeSubagents": true}`。
- 只在本机 `127.0.0.1` 上发送；不写 Magpie 日志，不上传。
- 5 分钟内相同轮次去重。
- 核心按轮追加，保留完整会话；日志重扫（包括 `reset: true`）不清除已入库的 Magpie 历史。

## 本地语义搜索

没有 embedding 时，`rage_search semantic=true` 按中文相邻字对和英文单词的覆盖率排序。`events_only=true` 先筛破防事件，再排序取前 N 条。要使用向量检索，把本机 OpenAI 兼容 embedding 端点接上：

```bash
# Ollama 示例
export RAGE_EMBED_URL="http://127.0.0.1:11434/v1/embeddings"
export RAGE_EMBED_MODEL="nomic-embed-text"
rage index
```

也可以指向 Magpie 本机的 `/v1/embeddings`（需使用本地模型）。只允许 `127.0.0.1`、`[::1]` 或 `localhost`。Daemon、MCP 和插件共用搜索逻辑：筛选范围内的消息均有当前模型的向量时走向量检索，否则回退到本地字词匹配，避免漏掉新消息。

## 选项

在 Magpie 插件 Options 里可设：

```json
{ "refreshSeconds": 15, "includeSubagents": false }
```

环境变量：

- `RAGE_DB`：SQLite 路径（默认 macOS `~/Library/Application Support/AIRageMonitor/rage.sqlite`，Windows `%LOCALAPPDATA%\AIRageMonitor\rage.sqlite`）。
- `RAGE_BIN`：`rage` 可执行文件。
- `RAGE_HOME`：核心源码目录（没有安装 `rage` 时用 `python -m rage`）。
- `RAGE_EMBED_URL` / `RAGE_EMBED_MODEL` / `RAGE_EMBED_KEY`：本地 embedding。

## 开发

```bash
cd magpie-plugin
npm test
```

测试覆盖四种请求/回复形状的消息提取和侧栏快照字段；不访问网络。

## 许可

MIT。
