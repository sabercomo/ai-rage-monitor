<img align="right" src="apps/windows/src-tauri/icons/128x128.png" width="96" height="96" alt="AI Rage Monitor 的红温对话气泡图标">

# AI Rage Monitor

**一个在本机运行的中文 AI 对话分析器，帮你找出反复纠正、要求返工和忍不住发火的那几轮对话。**

同一句「重写」，可能是正常改稿，也可能是第三次提醒 AI 别删同一张表。AI Rage Monitor 结合上下文识别这类负反馈。你可以按日期和来源筛选，比较不同模型的表现，再回到具体那一轮，看 AI 说了什么、哪条规则记了这次「破防」。

支持 Claude Code、Codex、Antigravity 的本地日志，Claude.ai、ChatGPT 的导出文件，以及 Magpie 网关的新对话。核心只用 **Python 3.11+ 标准库和 SQLite**，基础分析无需 API Key，也不用下载模型。

[快速开始](#快速开始) · [数据来源](#数据来源) · [读懂报告](#读懂报告) · [计分原理](#计分原理) · [常用命令](#常用命令) · [技术栈](#技术栈) · [安装与接入](#安装与接入) · [隐私与存储](#隐私与存储) · [常见问题](#常见问题)

## 适合用来查什么

| 你想知道 | 在哪里看 | 看结果时注意什么 |
| --- | --- | --- |
| 最近是真的更容易被气到，还是只是用得多？ | 总览里的消息数、破防次数、破防率和个人指数 | 次数受用量影响；指数和你自己的历史比较 |
| 哪个模型经常让我重复同一个要求？ | 模型榜的高频信号、样本量和 95% 区间 | 同一个工具可以切换模型，同一个模型也可能出现在多个工具里 |
| 哪天开始不对劲？ | 在按日趋势图里点选一天，再看 24 小时分布 | 点击返回可回到原区间，不必重新选日期 |
| 上次是怎么把导出按钮改坏的？ | 关键词或相似搜索 → 消息 ID → 上下文 → 计分解释 | 可以看到命中的词和规则，自己判断是否误报 |
| AI 说「抱歉」以后，下一轮真的更糟吗？ | `rage stats` 的「AI 防御/认错后的下一轮」 | 比较的是两个比例，不能据此认定道歉导致了不满 |

## 快速开始

在仓库根目录执行以下命令（macOS / Linux）。只想先看效果、不想读取自己的聊天记录，可以在安装后跳到下方的**仓库样例**。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

扫描自己的对话并打开浏览器报告：

```bash
rage scan
rage stats --all --top 0
rage serve --open
```

1. `rage scan` 默认查找 Claude Code、Codex 和 Antigravity 的本地记录，跳过不存在的路径。**扫描会把可解析的对话文本写入本机数据库**，不会修改源日志。
2. `rage stats --all --top 0` 先看全部历史汇总，不在终端列出案发摘录。去掉 `--top 0` 可看高分案例。
3. `rage serve --open` 启动本地服务并打开报告。若已有实例，命令会打印现有地址，复制到浏览器即可。地址里有访问令牌，不要公开分享。前台服务可用 `Ctrl+C` 停止。

<details>
<summary><strong>先用仓库样例试跑，不读自己的对话</strong></summary>

安装后，用下面几条命令代替上面的扫描和查看步骤。样例库放在单独目录，不会和日常数据库混在一起。

```bash
rage scan --db .data/demo/rage.sqlite --sources claude_code,codex \
  --claude-root tests/fixtures/claude_projects --codex-home tests/fixtures/codex_home
rage stats --db .data/demo/rage.sqlite --all
rage search "导出按钮" --db .data/demo/rage.sqlite --all
rage case claude_code:s1:u1 --db .data/demo/rage.sqlite --context 1 --redact
rage explain claude_code:s1:u1 --db .data/demo/rage.sqlite
```

使用内置词库和空白样例库时，这组 [测试会话](tests/fixtures/) 会导入 **2 个会话、5 条用户消息、0 次破防**。搜索能找到 `claude_code:s1:u1`。这也说明，普通请求可以被搜到，不一定是破防事件。

运行 `rage serve --db .data/demo/rage.sqlite --open` 可以查看样例报告。样例日期是固定的，请选「全部」。试用时不要点「立即扫描」，否则会把本机日志导入样例库。

</details>

<details>
<summary><strong>Windows PowerShell / 不安装直接运行</strong></summary>

Windows 安装了 Python 3.11 或更高版本后，可以直接调用虚拟环境里的程序：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\rage.exe scan
.\.venv\Scripts\rage.exe serve --open
```

只想在源码目录试跑，macOS / Linux 也可以跳过安装：

```bash
PYTHONPATH=src python3 -m rage scan
PYTHONPATH=src python3 -m rage stats --all --top 0
PYTHONPATH=src python3 -m rage serve --open
```

</details>

## 数据来源

**来源**指对话记录来自哪个工具，**模型**指回复由谁生成。比如在 Codex 里切换模型，来源仍然是 Codex。前五种来源读取文件，Magpie 由网关实时写入。

| 来源 | 标识 | 怎么读取 | 覆盖范围 |
| --- | --- | --- | --- |
| Claude Code | `claude_code` | `~/.claude/projects/**/*.jsonl` | 跳过旁支、元消息、工具结果和系统注入；可用 `--claude-root` 指定目录 |
| Codex | `codex` | `~/.codex/sessions` 和 `~/.codex/archived_sessions` 下的 `rollout-*.jsonl` | 区分用户输入与环境、附件头和 AGENTS.md 注入；`--codex-home` 指向包含上述子目录的根目录 |
| Antigravity | `antigravity` | `~/.gemini/antigravity`、`~/.gemini/antigravity-cli` 和 Orca 的 `agy-sessions`；可用 `--antigravity-root` 指定 | 从会话 SQLite 读取用户轮次和可用的模型信息；助手正文不可靠，无法还原完整上下文 |
| Claude.ai | `claude_ai` | `--claude-ai` 指向导出后解压的 `conversations.json` | 导出缺少逐条模型名，归为「未记录（Claude.ai）」 |
| ChatGPT | `chatgpt` | `--chatgpt` 指向导出后解压的 `conversations.json` | 沿 `mapping` 和 `current_node` 还原当前分支；已用测试样例验证，尚未用真实导出验证 |
| Magpie | `magpie` | [插件](magpie-plugin/)的异步网关钩子 → `POST /api/ingest` | 只记录启用后符合条件的新轮次，不回填历史；经该网关的工具统一记为 Magpie |

```bash
# 只扫描两个来源
rage scan --sources claude_code,codex

# 只导入两份已解压的导出文件，路径按实际位置替换
rage scan --sources claude_ai,chatgpt \
  --claude-ai ~/Downloads/claude-export/conversations.json \
  --chatgpt ~/Downloads/chatgpt-export/conversations.json
```

不写 `--sources` 时，提供导出路径会在默认三种来源之外追加导入。显式写了 `--sources`，就只扫描列出的来源。网页版聊天需要先自行导出；程序不会登录账号或从云端拉取历史。

## 读懂报告

完整报告和小组件默认看**近 7 天**，可切换今日、近 7 / 30 / 90 天、全部，或指定一天和起止日期。按服务所在机器的本地自然日统计，包含首尾两天。来源可以多选，也可以点「仅看」；菜单中的条数是该日期范围内各来源的消息数。

- **整活版**用黄豆、压力表、弹幕和「案发现场」展示数据，可以关闭弹幕和动效。拍桌、彩蛋和评分测试不会写成对话事件。
- **简洁版**保留相同的指标、模型对比和上下文，便于长时间阅读。界面风格与明暗外观可分别设置。
- **设置**里可以指定默认周期或记住上次预设。菜单栏 / 托盘角标可以单独选近 7 天、今日或跟随默认周期，临时翻看历史不必改变常驻角标。
- **趋势**根据区间长度自动选择粒度：单日按小时，2–31 天按日，32–120 天按周，更长按月。单日热力图显示 24 小时，多日显示星期与小时的分布。

### 次数、破防率和指数有什么区别

| 指标 | 算法 | 含义 |
| --- | --- | --- |
| 破防次数 | `is_event` 为真的用户消息数 | 同一条消息命中多个信号，仍只算一次 |
| 破防率 | 破防次数 ÷ 用户消息数 × 100% | 平均每 100 条用户消息里有多少条被判为事件 |
| 破防指数 | 破防率严格低于本期的历史可比区间数 ÷ 可比区间总数 × 100 | 本期在个人历史中的位置，范围 0–100 |

例如，假设选了近 7 天，200 条用户消息里有 8 次破防，破防率就是 **4%**。此前有 10 个可比的 7 天区间，其中 7 个的破防率低于 4%，那么指数是 **70**。这不代表 70% 的消息都在生气，更不是与其他用户比较。

[聚合逻辑](src/rage/aggregate.py)先限定相同来源，再从本期起点向过去切出互不重叠的等长区间。早于所选来源首条记录的残缺区间不参与比较；每段至少要有 5 条用户消息。同率不算超过，本期不跟自己比。这是个人使用记录的相对位置，不能用来诊断情绪。

| 当前数据 | 网页和小组件的主数字 | JSON 的 `period_index_mode` |
| --- | --- | --- |
| 没有用户消息 | 暂无记录（—） | `empty` |
| 只有 1–4 条消息 | 破防次数，标注样本不足 | `small_sample` |
| 至少 5 条，但历史可比区间不足 4 个 | 本期破防率 | `insufficient_history` |
| 至少 5 条，且选择了全部历史 | 累计破防率 | `all` |
| 本期和历史样本都足够 | 个人破防指数 | `percentile` |

**图上的基线是什么？** 基线是当前所选来源在历史有效周的破防率中位数，没有可用历史周时用这些来源的全期破防率。它和上面按等长区间计算的指数用途不同。

**模型榜怎么读？** 优先把一次反馈归到上一轮助手使用的模型，缺失时回退到消息记录的模型。默认正式上榜门槛为 50 条用户消息。正式模型不足两个时，报告可能补充小样本模型供参考。看破防率时一起看样本量 `n` 和 95% Wilson 置信区间；任务越难、使用场景差异越大，越不适合把榜单当成模型能力排名。

**为什么信号次数加起来比事件多？** 「气从哪儿来」按事件中出现的信号类别统计占比，一条消息可以同时触发返工和质疑。概览中的分类计数还会包含命中信号但未判为事件的消息。「AI 认错」则检查上一轮回复是否含道歉或防御措辞，不能证明 AI 确实犯了错。系统会比较这类回复后下一条用户消息的破防率与本期总体破防率，前者不足 30 条时标注样本不足。

## 计分原理

### 从一轮对话到一次事件

1. **还原会话。** [各来源解析器](src/rage/ingest/)把不同格式转换成 `Conversation` 和 `Message`，尽量剔除系统提示、工具回执、附件及重复记录。
2. **保留上下文。** [处理流程](src/rage/pipeline.py)按会话顺序关联前一条用户输入和上一轮助手回复。只有用户消息参与破防计分，助手回复提供上下文和模型信息。
3. **识别信号。** [词库与规则](src/rage/lexicon.py)匹配词条、正则和相邻输入的相似度。按类别累加权重，再判断这是对 AI 的负反馈、一般请求，还是对第三方的吐槽。
4. **保存可核对的结果。** [存储层](src/rage/store.py)把消息、分数、命中项、标记和版本写进 SQLite。报告和检索读取同一批结果，`rage explain` 可以回查单条消息的依据。

### 六类信号

当前评分规则为 **0.4**，内置[中文词库](src/rage/data/lexicon_zh.json)版本为 **0.3**。两者分别记录，调整计分逻辑不一定改动词表。

| 信号 | 词库键 | 基础权重 | 识别线索 |
| --- | --- | ---: | --- |
| 脏话 / 辱骂 | `profanity` | 4 | 直接辱骂、明确指向对方的攻击 |
| 返工指令 | `rework` | 3 | 做错、漏做、擅自修改后的纠正 |
| 无语 / 失望 | `despair` | 2 | 放弃、失望、准备自己接手 |
| 质疑 / 反问 | `doubt` | 2 | 质疑回答、连续问号 |
| 重复 / 复读 | `repeat` | 2 | 反复强调已说过的要求、相邻输入高度相似 |
| 标点 / 音量 | `punctuation` | 1 | 密集感叹号、英文大写强调 |

基础强度为 `score = 1 − exp(−Σw / 2.5)`。同类词不会按出现次数无限叠加，部分组合会调整权重。**分数达到 0.5 是必要条件，最终是否计入看 `is_event`。** 下面是内置规则对独立输入的结果，无需加载模型：

| 输入示例 | 单条分数 | 计入事件 | 原因 |
| --- | ---: | :---: | --- |
| 请重写一下。 | 0.00 | 否 | 普通改写请求，标记为 `routine` |
| ？？？？ | 0.55 | 否 | 同一串问号不重复计权，单独的轻度质疑不算事件 |
| 你又改错了，重写！ | 0.70 | 是 | 明确指出错误并要求返工 |
| 你又改错了，重写！！！ | 0.80 | 是 | 返工之外还命中标点强调 |

<details>
<summary><strong>误报控制、局限和可选的本地模型复核</strong></summary>

- 「回滚」「可靠」「垃圾回收」等常见技术词先做排除。仅凭两条用户输入高度相似，不单独算破防。
- 清洗后超过 1,200 个字符或疑似粘贴文档时，只检查开头 250 和结尾 350 个字符中的辱骂信号。创作提示和词表示例另有过滤规则。
- 抱怨第三方时可能保留强度分数并标记 `venting`，不计为对 AI 的事件。反讽、委婉抱怨、跨语言表达和强烈的正面感叹仍可能误判。
- [本地复核](src/rage/feedback.py)是可选项。只有存在纠错证据、规则又难以确定的候选，才会进入复核。独立进程用 Qwen3-1.7B Q4_K_M 做两次判断，第二次使用 WildReward 提示模板；用 WildFB 样本校准阈值。它不是通用情绪识别器。
- [离线校准脚本](tools/calibrate_feedback.py)依赖单独的 `llama-cpp-python` 环境和通过哈希校验的模型、样本、模板，仓库不附带这些资源。脚本会改写指定库的评分，请先备份并在副本上验证。已校准的库可复用缓存；源码环境中资源齐备时，`rage serve` 会处理新增的 `review_pending` 候选。未配置时基础规则仍可独立运行。

</details>

## 常用命令

### 按时间和来源查统计

```bash
rage stats --today
rage stats --days 30 --source codex --top 3
rage stats --from 2026-12-07 --to 2026-12-13 --source claude_code,codex --json
rage stats --from 2026-12-12 --to 2026-12-12 --json
rage stats --all --min-model-n 100
```

**对齐网页和命令行时，注意两处差异：**

- 网页的「近 7 天」包含今天和之前 6 个自然日。`rage stats` 默认最近 30 天，`--days 7` 从当前时刻回溯 168 小时。要逐条对齐，请指定相同的 `--from`、`--to` 和 `--source`。
- CLI 文本里的次数和破防率按所选区间统计，但标为「本周」的指数仍按最近有记录的一周计算，历史不足时使用绝对映射。对照网页请用 `--json`，读取 `period_index` 和 `period_index_mode`，不要用兼容字段 `index`。没有可比指数时，`period_index` 为 `null`。

### 从一句话追到上下文

```bash
rage search "导出 按钮" --all
rage search "又错了" --events-only --days 7 --limit 5
rage search "改坏了导出功能" --semantic --source codex --all
```

空格分隔的关键词要求同时出现。搜索结果附带消息 ID；用完整 ID 替换下面的 `MESSAGE_ID`。第一次查看建议带上 `--redact`。

```bash
rage case "MESSAGE_ID" --context 3 --redact
rage explain "MESSAGE_ID" --json
```

`--semantic` 默认可用中文相邻字对和英文词匹配，响应中的模式名为 `local-bigram`。`--events-only` 先筛选事件再排序，不会先截取前几条再过滤。

<details>
<summary><strong>可选：用本机 embedding 模型做相似检索</strong></summary>

如果本机已有兼容 OpenAI embeddings 接口的服务和对应模型，可在运行检索的进程环境中配置，例如：

```bash
export RAGE_EMBED_URL="http://127.0.0.1:11434/v1/embeddings"
export RAGE_EMBED_MODEL="nomic-embed-text"
rage index
rage search "改坏了导出功能" --semantic --events-only --all
```

[检索模块](src/rage/semantic.py)只接受回环主机 `127.0.0.1`、`[::1]` 或 `localhost`。建索引会把消息文本交给这个服务；请确保服务本身也使用本地模型。当前范围的索引不完整、模型不匹配或向量服务不可用时，搜索回退到本地字词匹配。向量不参与破防计分。

</details>

### 改词库、重扫和重算

可以在报告的「设置」中编辑词库、测试句子，也可以用命令行。用户词条叠加在内置词库之上，不能删除内置项。

```bash
rage lexicon path
rage lexicon list
rage lexicon add "又漏看需求了" --category rework
rage rescore
```

| 操作 | 什么时候用 | 对已有数据的影响 |
| --- | --- | --- |
| `rage scan` | 本地对话增加或导出文件更新 | 重读选中的文件来源，更新读到的会话；不会主动清理没读到的旧会话 |
| `rage scan --reset` | 确认当前文件集合完整，要同步已删除的会话 | 仅在选中来源完整扫描且无报错后清理该来源的旧会话；不清除 Magpie 历史或未选来源。指定路径缺失、限量扫描时不做这项清理 |
| `rage rescore` | 只改了词库或评分规则 | 用库中已有消息重算，不重读源文件，保留会话和向量 |
| `rage lexicon remove "又漏看需求了" --category rework` | 删除自己的词条 | 后续扫描或实时写入使用新规则；要更新历史分数，再执行 `rage rescore` |
| `rage lexicon reset` | 恢复默认词库 | 删除用户覆盖文件，不删除对话记录 |

添加或移除正则时用 `--regex`。显式指定 `--lexicon` 表示用整份 JSON 替代默认词库，而非追加。只想试扫部分文件可用 `--max-files`。各子命令的完整参数见 `rage <子命令> --help`。

## 技术栈

评分、归因、统计和检索都在同一个 Python 核心里。命令行和 MCP 直接调用核心；桌面壳负责窗口与进程管理，复用本地 Web 报告。切换界面不需要重新导入数据。

```mermaid
flowchart TD
    A["本地日志 / 导出 JSON"] --> B["解析与清洗"]
    M["Magpie 网关 hooks"] -->|POST /api/ingest| C["关联上下文与计分"]
    B --> C
    C --> D[("本机 SQLite")]
    D --> E["聚合、检索与解释"]
    E --> F["rage CLI"]
    E --> G["rage-mcp · stdio"]
    E --> H["rage serve · HTTP / SSE"]
    H --> I["浏览器 / macOS / Windows"]
    H --> J["Magpie 插件后台"]
    J -->|本地快照| K["破防档案侧栏"]
```

| 层 | 技术和职责 | 代码入口 |
| --- | --- | --- |
| 核心与存储 | Python 3.11+ 标准库、SQLite WAL；解析、评分、查询、重算 | [pipeline.py](src/rage/pipeline.py) · [store.py](src/rage/store.py) · [query.py](src/rage/query.py) |
| CLI / MCP | setuptools 命令入口；MCP 使用 stdio 上按行传输的 JSON-RPC 2.0 | [cli.py](src/rage/cli.py) · [mcp_server.py](src/rage/mcp_server.py) |
| 本地服务与报告 | `ThreadingHTTPServer`、JSON API、SSE；HTML、CSS、原生 JavaScript、SVG 和仓库内置的 Tailwind 资源 | [server.py](src/rage/server.py) · [web/](src/rage/web/) |
| macOS | Swift 5.9、SwiftPM、AppKit、WKWebView；菜单栏、跨桌面固定面板、独立报告窗口 | [apps/macos/](apps/macos/) |
| Windows | Rust 1.94+、Tauri 2、WebView2；托盘、置顶窗口、NSIS / MSI 打包配置 | [apps/windows/](apps/windows/) |
| Magpie | Node.js 22+、ES Modules、Bun 异步网关钩子；工具、实时写入和离线快照 | [index.mjs](magpie-plugin/index.mjs) · [hooks.mjs](magpie-plugin/hooks.mjs) |
| Linux / Docker | 复用 CLI 和浏览器报告；Python 3.12 slim、Compose、非 root 容器 | [deploy/docker/](deploy/docker/) |

## 安装与接入

### 桌面应用与 Docker

| 环境 | 怎么启动 | 当前边界 |
| --- | --- | --- |
| macOS 13+ | 安装核心后执行 `(cd apps/macos && ./build_app.sh)`，再运行 `open apps/macos/dist/RageMonitor.app` | [菜单栏应用](apps/macos/README.md)已在 macOS 构建并启动。采用本地临时签名，未公证；应用包尚未内嵌 Python 核心 |
| Windows 10/11 x64 | 准备 MSVC、Rust、Tauri CLI 2 和 WebView2，在 `apps/windows` 中执行 `cargo tauri build` | 已提供[源码与构建说明](apps/windows/README.md)，尚未在 Windows 实机编译验证。仍需可用的 `rage.exe` 或 Python 环境 |
| Linux | `rage serve --open`，或用 CLI | 没有单独的原生桌面壳 |
| Docker | 参考 [Compose 部署说明](deploy/docker/README.md) 配置 `.env` 和固定令牌，再启动 `rage` 服务 | 示例只读挂载 Claude Code、Codex 日志，用卷持久化数据库。已校验配置，镜像构建及容器实跑待验证 |

macOS 应用不显示 Dock 图标。左键菜单栏黄豆打开面板，右键可扫描、固定窗口或打开完整报告。若核心只装在虚拟环境里，先在已激活的终端运行 `rage serve`，再打开应用，桌面壳会复用这个服务。

### Claude Code、Codex 与 MCP

```bash
# Claude Code：从当前仓库加载插件，使用 /rage
claude --plugin-dir "$PWD/integrations/claude-code"

# Codex：注册本地 MCP 服务，使用虚拟环境里的绝对路径
codex mcp add rage -- "$PWD/.venv/bin/rage-mcp"
```

也可以单独使用 [Codex Skill](integrations/codex/rage-monitor/SKILL.md) 调用 CLI。其他 MCP 客户端将启动命令指向 `rage-mcp` 即可，不必另开 HTTP 服务。客户端配置示例见[接入指南](integrations/README.md)。使用虚拟环境时，启动 Claude Code 前请先激活环境，确保它能找到 `rage-mcp`。

| MCP 工具 | 用途 |
| --- | --- |
| `rage_summary`、`rage_leaderboard` | 周期摘要和模型对比；摘要支持 `period`、`date_from`、`date_to`、`sources` |
| `rage_search`、`rage_case`、`rage_explain` | 搜消息、取上下文、解释一次判定 |
| `rage_status` | 数据库计数和最近扫描状态 |
| `rage_scan`、`rage_lexicon` | 显式扫描会写库；词库支持 `list`、`add`、`remove`，后两项会修改本机词库 |

### Magpie

先安装 Python 核心，再在仓库根目录执行：

```bash
magpie plugin add "$PWD/magpie-plugin"
magpie plugin list
```

若插件宿主找不到虚拟环境中的命令，可以先运行 `rage serve`，或在宿主环境用 `RAGE_BIN` 指向 `rage` 的绝对路径。

- **实时记录**：成功响应后，钩子提取最后一条用户消息和最终回复。只接收 `local` / `magpie-key`，默认跳过子代理、工具续轮和注入内容。相同会话的相同问答在 5 分钟内去重，合格轮次按次追加。
- **破防档案**：后台默认每 15 秒更新一次近 90 天快照。侧栏只读 `page/data.js`，不直接联网；要任意选择日期、组合来源、编辑词库或查看完整上下文，请打开本地报告。
- **对话工具**：`rage_status`、`rage_search`、`rage_case`、`rage_compare`、`rage_scan`。工具参数和网关配置见 [Magpie 插件说明](magpie-plugin/README.md)。

### 本地 HTTP 接口

`rage serve` 默认监听 `127.0.0.1` 的随机端口。数据库同目录的 `runtime.json` 记录端口、进程 ID 和令牌。页面外壳和 `/health` 可直接打开，`/api/*` 与 `/events` 需要令牌。脚本可用 `X-Rage-Token` 或 `Authorization: Bearer …` 请求头。

| 请求 | 用途 |
| --- | --- |
| `GET /report`、`/report?style=simple`、`/compact` | 完整报告、简洁报告、紧凑面板 |
| `GET /api/summary?range=7d&sources=claude_code,codex` | 按自然日和来源取摘要；自选区间改用 `from` 和 `to` |
| `GET /api/status`、`/api/search`、`/api/case`、`/api/explain` | 状态、消息搜索、上下文和命中依据 |
| `GET /events` | SSE 数据变更通知，供面板刷新 |
| `GET` / `POST /api/prefs`、`/api/lexicon` | 读写显示偏好和用户词库 |
| `POST /api/score` | 试算一句话，不写入对话历史 |
| `POST /api/scan`、`/api/ingest`、`/api/rescore`、`/api/index`、`/api/lexicon/reset` | 扫描、追加轮次、重算、建索引和恢复词库 |

## 隐私与存储

默认分析不向云端发送对话，不包含遥测。**本机数据库保存对话文本，不只保存分数。** 源日志、导出文件、数据库、服务令牌和插件快照都应按私人数据保管。

| 系统 | 默认数据库位置 |
| --- | --- |
| macOS | `~/Library/Application Support/AIRageMonitor/rage.sqlite` |
| Windows | `%LOCALAPPDATA%\AIRageMonitor\rage.sqlite` |
| Linux | `$XDG_DATA_HOME/AIRageMonitor/rage.sqlite`，未设置时为 `~/.local/share/AIRageMonitor/rage.sqlite` |

- **换库**：用 `RAGE_DB` 指定数据库，或给单条命令加 `--db`。建议不同实例使用不同目录，避免共用 `runtime.json`。`RAGE_LEXICON` 和 `RAGE_PREFS` 可分别指定用户词库 `lexicon_user.json` 和偏好文件 `prefs.json`。仅传 `--db` 不会自动切换用户词库。
- **分享**：`rage case` 默认显示原文，`--redact` 会遮蔽常见邮箱、电话、链接和本地路径。网页「分享打码」只改变显示效果；标题、模型名、时间和用量仍可能暴露信息。
- **连接其他客户端**：MCP 的 `rage_case` 默认脱敏，`raw=true` 可取原文。摘要、搜索和解释等其他工具可能返回文本或摘录。工具在本机运行，不代表接收结果的 AI 客户端也在本机处理。
- **跨容器**：仅在受信任的容器网络中配置 `RAGE_API_URL` 和 `RAGE_API_TOKEN`，后者需与服务端 `RAGE_TOKEN` 一致。此时 Magpie 会把轮次发送到指定服务。不要把带令牌的链接或服务端口公开到公网。

## 常见问题

**为什么刚扫描完，报告却是空的？** 先用 `rage stats --all --top 0` 确认库里有没有消息。若有，检查日期和来源；若没有，检查日志路径、文件权限和导出文件是否已解压。扫描输出的总计只涵盖本次选中的来源。

**为什么昨天的新对话没出现？** 文件来源需要重新运行 `rage scan`。打开报告或收到刷新通知只会重新读库，不会自动重扫全部日志。Magpie 实时钩子也不会补录启用前的聊天。

**为什么命令行、报告和侧栏的数字不一样？** 核对是否使用同一个 `RAGE_DB`、相同日期范围和来源，再看是不是读了 Magpie 的 90 天快照、独立角标或 CLI 的周指标。直接请求 `/api/summary` 时建议显式传 `range`；省略时普通摘要默认 90 天，`compact=1` 默认 7 天。

**页面可以打开，数据却报 401？** 用 `rage serve` 打印的当前地址重新进入。重启服务后，端口或令牌可能已经变化。

## 开发与测试

```bash
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
(cd magpie-plugin && npm test)
```

- 桌面小组件以 [menubar.html](mockups/menubar.html) 为模板，运行 `python3 tools/build_web.py` 生成 `src/rage/web/compact.html`。
- 修改报告页后，运行 `node magpie-plugin/build-page.mjs` 同步两套离线页面，不要把运行时快照 `magpie-plugin/page/data.js` 提交进仓库。
- [设计规范](design.md)和 [HTML 样稿](mockups/)用于对照界面，样稿数字不代表实测结果。提交问题时请使用脱敏样例，不要附私人日志、SQLite 文件或带令牌的地址。

## 许可证

[MIT](LICENSE) · Copyright © 2026 Mercury
