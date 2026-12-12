# AGENTS.md · AI Rage Monitor

给在本仓库工作的所有 agent（Claude Code、Codex、Magpie 等）。开始任务前先读本文件；当前进度、真实扫描数字和未验证项以 [HANDOFF.md](HANDOFF.md) 为准。

## 0. 六条红线

1. **本地优先**：只读本机文件、只写本机 SQLite；不新增网络请求、遥测、上传或云端依赖。
2. **真实数据**：界面和报告只显示 SQLite 的真实值；`mockups/` 里的分数、`+41%` 等都是虚构，不得当成结论写进文档。
3. **先样稿后实施**：任何设计、布局、视觉、交互改动，先给可查看的样稿；用户明确同意后才改项目源码。
4. **未经同意不发布**：不 commit、不打 tag、不 push、不发布、不回 GitHub issue，除非用户明确要求。
5. **覆盖所有本地 agent**：数据源不只 Claude Code / Codex；按第 3 节的条件判断，有可读会话就接入。
6. **500k 交接**：上下文到约 500k tokens 时，先原地更新 `HANDOFF.md`，再开新会话（第 7 节）。

## 1. 项目是什么

本地优先的中文「AI 破防」分析器：读 Claude Code、Codex、Antigravity、Claude.ai、ChatGPT 的本地对话记录，以及走本机 Magpie 网关的实时轮次，用规则词库给用户消息打分，回答「在哪儿被 AI 气到、哪个模型最容易让人返工、当时发生了什么」。

- 指标叫「破防指数」，不是跨用户排行榜。
- 核心是 `rage` CLI；另有 `rage-mcp`、`rage serve`、Claude Code / Codex 接入、macOS / Windows 桌面壳、Magpie 插件。
- 私有仓库：`https://github.com/sabercomo/ai-rage-monitor`。

## 2. 先读什么

| 文件 | 用途 |
|---|---|
| [README.md](README.md) | 安装、命令、评分口径、已知限制 |
| [HANDOFF.md](HANDOFF.md) | 当前状态、真实扫描数字、验证/未验证项、下一步；**跨会话唯一交接文件** |
| [方案.md](方案.md) | 产品与指标设计 |
| [形态方案.md](形态方案.md) | 菜单栏 / 托盘 / Magpie 等交付形态 |

代码和实际测试结果与文档冲突时，以代码和测试为准，并顺手修正文档；不要按旧文档的数字编结论。

## 3. 数据源：覆盖本机所有 agent

### 3.1 判定标准

一个产品算不算「对话源」，看四条，缺一不可：

1. 用户确实在里面和模型对话（不是纯补全、纯搜索、纯任务队列）；
2. 本机留有可读的会话内容，至少有用户消息；
3. 能把真实用户输入和 harness 注入分开（系统提示、工具结果、文件快照、skill 菜单、子代理回执、`AGENTS.md` 注入等）；
4. 能离线读取，不需要登录、联网或破解加密。

补充规则：

- 只有用量、配额、遥测或任务状态的库不算对话源。
- 网页版没有本地记录时，只在有导出文件时按导出源接入；不要抓包，不要调用云 API。
- 走 Magpie 网关的产品（WorkBuddy、豆包工作等）统一由 Magpie hooks 收，算 `magpie` 源，不按产品重复建源。
- 编排器 / IDE 如果只是调用别的 agent，优先读底层 agent 的日志；只有它存了底层没有的独有轮次才单列，避免重复计数。

### 3.2 已经支持

`src/rage/ingest/` 的解析器、`src/rage/pipeline.py` 的 `SOURCE_ORDER`、`src/rage/cli.py` 的 `VALID_SOURCES` 是唯一事实来源；下表只是索引。

| 来源 | 读取位置 / 格式 | 说明 |
|---|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` | 跳过 sidechain、meta、tool_result、slash command 和系统注入标签 |
| Codex | `~/.codex/sessions`、`~/.codex/archived_sessions` | 只取真实用户消息，剔除 AGENTS.md、developer 注入和附件头 |
| Antigravity | `~/.gemini/antigravity`、`~/.gemini/antigravity-cli`、`~/Library/Application Support/orca/agy-sessions`；每个会话一个 SQLite | 用户轮为 `steps.step_type = 14`；assistant 文本不可靠，只贡献用户消息 |
| Claude.ai | 导出 ZIP 里的 `conversations.json` | 导出没有逐条模型，归为「未记录（Claude.ai）」 |
| ChatGPT | 导出 ZIP 里的 `conversations.json` | 从 `mapping` + `current_node` 还原当前分支；尚未用真实导出验证 |
| Magpie | 插件 hooks → `POST /api/ingest` | 只收插件安装后的实时轮次；只认 `local` / `magpie-key`，默认跳过子代理，5 分钟去重；历史不回填 |

### 3.3 本机候选（2026-12-12 核对）

路径只对这台 Mac 成立；换机器要重新摸。结论按 3.1 的四条判断。

| 产品 | 本机证据 | 算不算 / 怎么算 |
|---|---|---|
| Qoder | `~/Library/Application Support/com.qoder.app.stable/main.sqlite` 有 `chat_sessions`、`chat_session_messages` | **算**；优先接，尚未写 parser |
| DeepSeek Harness | `~/.dsh/sessions/**/session.v4.jsonl.zstd`，本机 12 个会话 | **算**；尚未接。需要 zstd 解码方案，核心目前 stdlib-only，不要把 `zstandard` 变成硬依赖 |
| WorkBuddy | `~/.config/workbuddy-plus/state.json` 是任务 / 额度 / 页面状态，不是对话内容 | 走 Magpie 时**算作 `magpie`**；不单独建源 |
| 豆包 / DoubaoWork | 独立 App 的 `sdk_storage/common.db` 只有 settings；聊天不在明文表里 | 走 Magpie 时**算作 `magpie`**；独立 App 历史暂不算源 |
| Orca | `orchestration.db`、`agent-session-domain.db`、`agy-sessions/` | **编排壳**；底层 Claude Code / Codex / Antigravity 已覆盖，避免重复计数 |
| T3 Code | 本机未安装，无会话目录 | 规则上算；有本地日志后再评估 |
| Pi | 本机未发现安装或会话目录 | 同上 |
| 其他已装 harness | Gemini CLI、Qwen、iFlow、Kiro、Trae、Roo、Continue、Pochi 等目录存在 | 按 3.1 逐个审计；有可读会话才接，不要凭目录名假定有对话 |

### 3.4 新增一个来源

1. 用真实本机会话确认路径和字段，不要凭产品文档猜格式。
2. 在 `src/rage/ingest/<name>.py` 实现 `iter_conversations(root) -> Iterator[Conversation]`，只产出 `Conversation` / `Message`，不要直接写库。
3. 过滤 harness 注入；拿不准的宁可跳过（项目原则：宁可漏，不误报）。
4. 加 fixture（虚构或脱敏）和测试：至少覆盖一条真实用户消息、一条 harness 注入、assistant 缺失 / 存在。
5. 注册：`SOURCE_ORDER`、`SOURCE_LABELS`、`default_*_roots()`、CLI 参数和 `VALID_SOURCES`、MCP schema、server 的 `sources` 处理。
6. 用真实本机会话跑一次 `rage scan` / `stats`，报告匹配到的会话数和消息数；只跑 fixture 不算验证。
7. 更新 README 的数据源表、HANDOFF 的验证状态；不要改样稿里的虚构数字。

## 4. 硬规则

### 4.1 隐私与仓库卫生

- 不提交 `.data/`、`*.sqlite*`、`artifacts/`、`magpie-plugin/page/data.js`、`dist/`、构建产物。
- `artifacts/` 里的截图可能含真实对话，只作本地验证，不要提交或外发。
- `rage case` 和 MCP 默认脱敏（邮箱、电话、链接、本地路径）；`raw=true` 才返回原文。
- 测试 fixture 用虚构或脱敏数据，测试不访问网络。
- 不要把真实对话原文粘进 commit、PR、issue 或回复。

### 4.2 指标与词库

- 评分口径：六类信号加权，`score = 1 - exp(-Σw / 2.5)`，`score >= 0.5` 记为事件；详见 README。
- 模型对比必须带样本量 `n` 和 95% 区间；样本不足要标注，不把 n 小的模型排第一。
- 精度策略是「宁可漏，不误报」；不要为了提高召回放宽全局词表。后续用 `rage label` 做校准，而不是继续加词。
- 改词库或评分必须升版本，并跑评分回归和真实扫描前后对比。
- 长消息、粘贴文档、创意写作、引用词表的过滤规则是有意为之，不要随手删。

### 4.3 设计与平台

- 用户已确认两套视觉：整活版 [mockups/index.html](mockups/index.html)（默认）和简洁版 [mockups/simple.html](mockups/simple.html)；共用同一份数据和指标。
- 改 `mockups/menubar.html` 后要跑 `python3 tools/build_web.py`，重新生成 `src/rage/web/compact.html`。
- 桌面形态已确认：macOS 用 Swift / AppKit + WKWebView；Windows 用 Tauri 2 + WebView2。不要擅自更换。
- Magpie 侧栏页是断网沙箱，只读 `page/data.js` 快照；不要给页面加 `fetch` 或网络请求。

### 4.4 发布与并发

- 提交、打 tag、push、发布、回 GitHub issue 都需要用户明确同意。
- 工作树可能同时有其他会话的改动；不要回滚或覆盖不属于本任务的修改。提交时只显式暂存本次任务涉及的路径，禁止 `git add -A` / `git add .`。

## 5. 代码地图

| 路径 | 作用 |
|---|---|
| `src/rage/cli.py` | `scan / stats / search / case / explain / serve / index` |
| `src/rage/pipeline.py` | 会话 finalize、评分、写库、`ingest_turn`、各来源默认路径 |
| `src/rage/store.py` | SQLite schema、计数、默认数据库路径 |
| `src/rage/aggregate.py` | 周期 / 周度 / 模型 / 构成 / 转移 / 案发现场摘要 |
| `src/rage/lexicon.py` | 词库加载、评分、长消息 / 创意写作 / 引用词表策略 |
| `src/rage/text.py` | 标签、代码、URL、`pasted_content`、图片清洗、时间、相似度、脱敏 |
| `src/rage/query.py` | `search / get_case / explain / leaderboard`（CLI、MCP、daemon 共用） |
| `src/rage/semantic.py` | 本地 bigram 相似度 + 可选 OpenAI 兼容 embedding 索引 |
| `src/rage/server.py` | `rage serve`：127.0.0.1 + token + `runtime.json` + HTTP/SSE |
| `src/rage/mcp_server.py` | `rage-mcp`：stdio JSON-RPC |
| `src/rage/ingest/` | 各来源解析器：`claude_code`、`codex`、`antigravity`、`claude_ai`、`chatgpt` |
| `src/rage/data/lexicon_zh.json` | 中文词库 |
| `src/rage/web/` | compact / report 页面 |
| `tests/` | 评分、解析器 fixture、MCP、ingest、语义检索测试 |
| `integrations/` | Claude Code 插件、Codex skill |
| `apps/macos/` | Swift 菜单栏 App |
| `apps/windows/` | Tauri 2 托盘 App（未在 Windows 编译） |
| `magpie-plugin/` | Magpie 页面、`rage_*` 工具、实时 hooks |
| `mockups/` | 视觉样稿；虚构数据 |
| `tools/` | `build_web.py`、托盘图标、开发服务脚本 |

## 6. 常用命令

```bash
# 语法检查 + 全量 Python 测试
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Magpie 插件测试
cd magpie-plugin && npm test

# 开发库扫描 / 报告（未安装时用 PYTHONPATH=src python3 -m rage）
PYTHONPATH=src python3 -m rage scan --db .data/rage.sqlite --reset --claude-ai <导出 conversations.json>
PYTHONPATH=src python3 -m rage stats --db .data/rage.sqlite --all

# 本地面板（token 在 runtime.json）
PYTHONPATH=src python3 -m rage serve --db .data/rage.sqlite

# macOS 壳
cd apps/macos && swift build
```

- Python 3.11+，核心无第三方运行时依赖；新依赖需要充分理由和用户同意。
- Node 22+，Magpie 插件测试用 `node --test`。
- 默认数据库：macOS `~/Library/Application Support/AIRageMonitor/rage.sqlite`；Windows `%LOCALAPPDATA%\AIRageMonitor\rage.sqlite`。`RAGE_DB` 可覆盖。
- `pip install -e .` 后可直接用 `rage` / `rage-mcp`。

## 7. 交接协议：上下文到 500k

### 7.1 触发

当前会话上下文达到约 **500,000 tokens** 时触发；以客户端显示的 context usage 为准。看不到精确值时，在明显接近窗口上限之前主动交接。不要等客户端强制压缩。

### 7.2 步骤

1. **停手**：不再开新功能、不发起长扫描、不开始大改；先把当前状态固定下来。
2. **原地更新 `HANDOFF.md`**（不要新建 `handoff-2.md` 之类的文件）：
   - 顶部日期和一句话状态；
   - 本次会话做了什么、改了哪些文件；
   - 验证：跑了哪些命令、结果如何、真实扫描数字；
   - 未验证 / 待办：按优先级排列；
   - 新决策与坑：只写实际确认过的，不把计划写成已完成。
3. **自检**：HANDOFF 里的路径、命令、数字与当前工作树一致；样稿虚构数字没有被写成真实结论；Windows 编译、macOS 原生 UI、真实 Magpie 侧栏等没验证的项明确标注。
4. **开新会话**：
   - 当前客户端支持由 agent 直接开新会话时（例如 Claude Desktop 的 session 工具），直接开，第一句写：`读 HANDOFF.md，继续 <下一项>`；
   - 不支持时，把这一句交给用户，请其新开一个对话。
5. **旧会话停写代码**：交接完成后只回答追问，不再继续实现。

### 7.3 其他约定

- `HANDOFF.md` 是唯一的跨会话交接文件；状态不要散落在多个文件里。
- 大里程碑或用户要求「更新存档」时，即使没到 500k，也按同样结构更新 HANDOFF。
- 交接前不要为了「留个干净状态」擅自提交；未提交改动在 HANDOFF 里说明即可。

## 8. 完成前自检

- 跑过与本任务相关的测试，并在汇报里给出实际结果；没跑就说没跑。
- 逐项对照用户的要求或已确认的计划，说明调整和原因。
- 明确列出仍未验证的项：Windows 实机编译、macOS 原生交互、真实 Magpie 侧栏视觉、真实嵌入索引等。
- 不要声称数据源「已支持」而没有用真实本机会话跑过扫描；只跑 fixture 不算。
- 不要把其他会话正在进行的改动算成自己的成果。

## 9. 已知坑

- Magpie 要求 hooks 导出 `onRequest`，但真正的写入在 `onResponse`；同步 gateway middleware 没有 `fetch`，实时路径必须走 async hooks。
- Magpie 插件页面断网，只读 `page/data.js`；该文件是运行时私密快照，已 gitignore。
- `rage serve` 只绑 `127.0.0.1`，token 写在 `runtime.json`（0600）；页面 HTML 可以不带 token 打开，但 API 会 401。
- `src/rage/web/compact.html` 是从 `mockups/menubar.html` 生成的，改样稿后要重跑 `tools/build_web.py`。
- macOS App 会依次找 App 包内 `rage`、`~/.local/bin`、Homebrew、`/usr/local/bin`，最后回退到源码目录。
- Windows 壳尚未在 Windows 编译；首次实机构建可能要按 Tauri 2 最新 API 修小问题。
- Claude.ai 导出没有逐条模型；ChatGPT 解析器还没有真实导出验证。
- Antigravity 只有用户侧文本可靠；assistant 回复不完整，不要拿它算「AI 防御后的下一轮」。
- 关键词规则不懂反讽和压抑的抱怨；不要用放宽全局词表来补，应该做标注校准。
