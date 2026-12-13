# AI Rage Monitor

本地优先的中文「AI 破防」分析器。读 Claude Code、Codex、Claude.ai 和 ChatGPT 的本地对话记录，统计你在哪句话上被 AI 气到、哪个模型最容易让你返工，以及当时到底发生了什么。

数据只在本机：SQLite + 本地进程，没有网络请求，没有遥测，原始对话不离开这台电脑。

## 能回答什么

- 本周破防指数多少，处在自己历史的什么位置；
- 哪个模型最气人——**同时给出样本量和 95% 区间**，不把 n=3 的模型排到第一；
- 气从哪儿来：脏话、返工指令、无语失望、质疑反问、重复复读、标点音量；
- 案发现场：原话、模型、时间、命中的词，以及上一轮 AI 说了什么；
- AI 防御/认错之后，下一轮是不是更容易破防——按真实数据算，不编相关系数。

## 评分口径

六类信号及权重：

| 类别 | 权重 | 例子 |
|---|---:|---|
| 脏话 / 辱骂 | 4 | 傻逼、我靠、服了（脏话用法）、滚 |
| 返工指令 | 3 | 又错了、我说的是、重写一下、你读没读过 AGENTS.md |
| 无语 / 失望 | 2 | 服了、麻了、算了、我自己写 |
| 质疑 / 反问 | 2 | 你确定、你在干嘛、？？？？ |
| 重复 / 复读 | 2 | 我说了、说了几遍、又是这个 |
| 标点 / 音量 | 1 | ！！！、？？？？、ALL CAPS |

`score = 1 - exp(-Σw / 2.5)`；评分 0.4 将强度与归因分开，达到 0.5 仍须通过对象和上下文检查，以 `is_event` 为准。

几条精度规则：

- **长消息**（清洗后 > 1200 字符）只看开头 250 + 结尾 350，并且只信脏话。粘贴的文档、小说和代码不算用户对 AI 发火。
- **粘贴文档**（HTML、5 条以上列表、表格、代码块）同样只信脏话。
- **创意写作**（下一章、大纲、人设、重点写 h、ABO 等）整条跳过；但如果同时出现「你写的…」这类直接指责，仍按真实不满计。
- **词表/指标讨论**（一条消息里列了 3 个以上脏话并讨论统计、示例、排行榜）不按脏话算。
- 同一串问号只算一次；单独的「算了」「？？？」只提供轻度线索。强烈感叹号仍可构成事件，但明确的夸奖、玩笑和普通改写请求会被排除。
- 直接骂 AI：你tm、你他妈、你是猪、猪脑子、蠢猪、笨猪、有什么毛病、有病吧、脑子有病等按辱骂计；你管那么多、自以为是、你以为我想不到归质疑信号，通常要和问号、感叹号或其他信号一起才构成事件。
- 常见技术词不误伤：可靠、回滚、计算了、积累了、操作、草稿、靠谱、垃圾回收、废物利用等；「这个接口有什么毛病」这类技术追问不算辱骂。
- 草莓、草稿、操作、靠谱、滚动、回滚、垃圾回收、司马光/司马迁等专名已加入排除。
- **归因**：向 AI 抱怨第三方的消息标为 `venting`，保留情绪强度，但不再计入破防事件。按模型汇总时优先使用上一轮助手的模型，缺失时沿用原记录。
- **个人指数**：只比较本周之前至少 5 条消息的周，按破防率严格低于本周的周数占比计算，本周不参与比较，同率周不算被超过。可比周不足 4 个时按绝对映射。
- **本地复核**：标准库可独立运行规则层。可选复核器用 Qwen3-1.7B Q4_K_M 做中文负反馈判断，再读取 WildReward 的五类模板确认，规则证据和两次判断都支持时才补记。使用 WildFB 的公开自动标签做校准与留出验证；这不等同于私人对话的准确率。

离线批处理入口见 [tools/calibrate_feedback.py](tools/calibrate_feedback.py)，会就地重算指定库，使用前先备份。校准过的库可按版本与上下文摘要复用结果。源码安装的 `rage serve` 在应用数据目录 `feedback-v04/` 有独立环境 `env/bin/python`（llama-cpp-python）及校验通过的模型、公开样本和模板时，后台只复核 `review_pending` 候选，不加载模型到主进程；没有资源时保留规则结果。词库可通过 `--lexicon` 替换，本次词库版本不变。

## 用户自定义词库

默认使用内置词库，也可以叠加自己的词条，不必改源码。

- 用户词库默认在数据库同目录的 `lexicon_user.json`；`RAGE_LEXICON` 可指定其他路径。
- 只追加，不改内置词条；内置词条不能删除。`--lexicon` 仍是整份替换内置词库，不叠加用户词库。
- 新词条在下次 `rage scan` 或 Magpie ingest 时生效；已有数据用 `rage rescore` 按现有消息重新打分（不读源、不清库）。
- 自定义后词库版本会显示为 `0.3+user-<hash>`，便于知道这批分数用了哪份覆盖。

```bash
rage lexicon path
rage lexicon add "你大爷" --category profanity
rage lexicon add "你[们您]大爷" --category profanity --regex
rage lexicon list
rage lexicon remove "你大爷" --category profanity
rage lexicon reset
rage rescore
```

分类可选：`profanity`、`rework`、`despair`、`doubt`、`repeat`、`punctuation`。报告页的设置弹窗也通过本地 `/api/lexicon` 读写同一份用户词库；「保存并重算全部」调用 `POST /api/rescore`，只按现有消息重新打分，不读源、不清库。

## 安装

需要 Python 3.11+，没有第三方依赖。

```bash
cd "AI Rage Monitor"
python3 -m pip install -e .
```

不安装也可以直接跑：

```bash
PYTHONPATH=src python3 -m rage stats
```

## 使用

```bash
# 扫描 Claude Code + Codex（默认路径），并附上 Claude.ai 导出
rage scan --claude-ai ~/Downloads/data-xxxx/conversations.json

# 全部历史报告（默认数据库在 ~/Library/Application Support/AIRageMonitor/rage.sqlite）
rage stats --all

# 最近 30 天、只看某个来源、JSON 输出
rage stats --days 30 --source codex --json

# 搜对话和案发
rage search "导出按钮" --all
rage search "分镜" --days 7 --events-only
rage search "动画做得太差" --semantic --all
rage search "导出按钮" --semantic --events-only --limit 1 --all

# 可选：接本机 embedding，建立向量索引后再用 --semantic
export RAGE_EMBED_URL="http://127.0.0.1:11434/v1/embeddings"
export RAGE_EMBED_MODEL="nomic-embed-text"
rage index

# 看某次案发的上下文；--redact 遮蔽邮箱、电话、链接和本地路径
rage case <消息 id 或 id 后缀> --context 3
rage case <id> --redact --json

# 解释一条消息为什么被计为破防
rage explain <消息 id 或 id 后缀>
```

**重扫与重算。** Magpie 每次只追加新轮次，历史不会随会话变长被截断。`scan --reset` 只清理本次完整扫描的文件来源，不清空全库；Magpie 和未选来源保留。缺少指定路径、扫描报错或使用 `--max-files` 时，不清理该来源未扫描到的旧会话。仅调整词库时用 `rage rescore`，它只更新评分，保留消息和已有向量。

**相似搜索。** `--events-only` 先筛事件，再按相似度排序取前 N 条。本机向量端点只接受 `127.0.0.1`、`[::1]` 或 `localhost`，不走代理、不跟随重定向。当前检索范围内如有新消息未建索引、模型不匹配或本机服务不可用，整次查询回退到本地字词匹配（`local-bigram`）；可用 `rage index` 重新建索引。向量不参与破防评分。

开发时把数据库放在仓库里：

```bash
rage scan --db .data/rage.sqlite --reset --claude-ai <导出路径>
rage stats --db .data/rage.sqlite --all
```

## 数据源

| 来源 | 路径 | 说明 |
|---|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` | 跳过 sidechain、meta、tool_result、slash command 和系统注入标签 |
| Codex | `~/.codex/sessions`、`~/.codex/archived_sessions` | 只取真实用户消息，剔除 AGENTS.md、developer 注入和附件头 |
| Antigravity | `~/.gemini/antigravity/conversations/*.db`、`~/.gemini/antigravity-cli`、Orca `agy-sessions` | 每个会话一个 SQLite；读 `steps.step_type=14` 的用户消息和 `executor_metadata` 里的模型名。助手正文不落库，所以该来源只贡献用户侧评分 |
| Claude.ai | 导出 ZIP 里的 `conversations.json` | 导出没有逐条模型，归为「未记录（Claude.ai）」 |
| ChatGPT | 导出 ZIP 里的 `conversations.json` | 从 `mapping` + `current_node` 还原当前分支；本机尚无真实导出可验 |
| Magpie | 网关 hooks → `POST /api/ingest` | 可选实时；只收本机 `local` / `magpie-key`，默认跳过子代理 |

Windows 默认数据库为 `%LOCALAPPDATA%\AIRageMonitor\rage.sqlite`。

## 隐私

- 只读本地文件，只写本机 SQLite；没有上传、遥测或远程接口。
- `rage case` 默认显示原文；加 `--redact` 再输出时可遮蔽联系方式与路径。
- MCP 工具默认只返回摘要和片段，原文读取需要本地显式调用。

## 接入与桌面壳

- **MCP**：`rage-mcp`，工具 `rage_summary / rage_search / rage_case / rage_leaderboard / rage_explain / rage_status / rage_scan / rage_lexicon`。
- **Claude Code**：[integrations/claude-code](integrations/claude-code)，`/rage` + `rage-monitor` skill。
- **Codex**：[integrations/codex/rage-monitor/SKILL.md](integrations/codex/rage-monitor/SKILL.md)。
- **本地面板服务**：`rage serve`，127.0.0.1 + token，提供 `/compact`、`/report`（整活版，默认）、`/report?style=simple`（简洁版）、JSON API 和 SSE。两套报告共用同一份真实数据和指标。
- **macOS**：[apps/macos](apps/macos)，Swift 菜单栏 App，`swift build` / `./build_app.sh`。
- **Windows**：[apps/windows](apps/windows)，Tauri 2 托盘 App（待 Windows 实机编译）。
- **Magpie**：[magpie-plugin](magpie-plugin)，侧栏快照 + `rage_*` 工具 + 实时 hooks；本地相似/可选 embedding 搜索。
- **Docker**：[deploy/docker](deploy/docker)，核心 + Web 的 Dockerfile / compose；Magpie 装在容器里时用 `RAGE_API_URL` / `RAGE_API_TOKEN` 连 sidecar 或宿主 daemon。

安装与接入细节见 [integrations/README.md](integrations/README.md) 和 [HANDOFF.md](HANDOFF.md)。

## 开发与测试

```bash
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
cd magpie-plugin && npm test
```

Python 测试包括词库/评分回归、用户词库、五个解析器 fixture（Claude Code、Codex、Antigravity、Claude.ai、ChatGPT）、MCP、实时 ingest、报告摘要和本地/向量检索；Magpie 测试覆盖四种请求/回复形状的消息提取和侧栏快照。

## 已知限制

- 这是关键词 + 规则的 v0.1，不做 ML 情绪分类；反讽、压抑的抱怨和跨语言表达可能漏掉。
- 小说/粘贴过滤是启发式的：它会跳过绝大多数创作提示，但可能把「你写的小说第三章太差」之外的少量真实不满一起跳过。
- Claude.ai 导出没有逐条模型；ChatGPT 解析器还没有真实导出验证。
- 破防指数是个人历史百分位，不是跨用户排行榜；样本少的周会标注。
- 案发现场的摘录围绕命中词，不展示整段粘贴。

## 后续

Windows 实机编译、macOS 原生交互回归、两套报告真人视觉签收、真实本地 embedding 索引、`rage label` 校准、macOS 签名/公证与 Windows 安装包。架构和阶段见 [形态方案.md](形态方案.md)，当前进度和未验证项见 [HANDOFF.md](HANDOFF.md)。

## License

MIT，见 [LICENSE](LICENSE)。
