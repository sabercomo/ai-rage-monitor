# HANDOFF · AI Rage Monitor

**日期：2026-12-13** · **状态：P0 完成；两套真实数据报告页（整活版 / 简洁版）已完成；MCP、Claude Code / Codex / Antigravity 接入、macOS 壳、Magpie 插件 / hooks / 本地相似搜索已完成并装进本机 Magpie；Windows 10 x64 实机编译、托盘面板和内置核心已验证。**

**私有仓库：** https://github.com/sabercomo/ai-rage-monitor （private，main 已推送）

**2026-12-13 新增 Gemini CLI / OpenCode 本地来源**：
- 两个来源加入 CLI/MCP/HTTP 默认扫描，支持 `--gemini-root` / `--opencode-db`。Gemini CLI 按原生 JSON/JSONL 读取主会话、重放更新和撤回，优先可见用户文本，排除角色为 user 的工具回执以及系统/钩子上下文。OpenCode 按 SQLite v1/v2 只读扫描，过滤 synthetic、system、compaction、工具/推理及子会话；v1/v2 迁移共存不重复计算。
- 公开材料取自 [SWE-chat 原生记录镜像](https://huggingface.co/datasets/cfahlgren1/SWE-chat/blob/main/README.md#agent-traces) 和 [Tiryoh 的公开 Entire checkpoint](https://github.com/Tiryoh/entireio-local-viewer/tree/entire/checkpoints/v1/57/f6fa690973/0)。Gemini 使用公开原生 JSON，并用官方 0.73.0 记录器离线转写 JSONL；两份真实工具结果通过原生记录器套入 user 信封后也未误计为用户。OpenCode 使用官方 1.19.6 导入公开原生导出、2.5.1 原生迁移写入 SQLite；只给脱敏造成冲突的 ID 重新编号，正文、角色及 synthetic 标志未改。v2 内联正文使用真实会话验证；2.4+ 分表读取有上游结构与合成回归测试，未用公开原生分表数据库实测。
- 隔离库全链路结果：**Gemini CLI 3 会话 / 4 条用户 / 9 条可见助手消息；OpenCode 4 会话 / 7 条用户 / 35 条可见助手消息**，均 0 扫描错误。CLI / HTTP / MCP 一致，重扫 ID 和源文件哈希不变；v1/v2 真人文本逐条一致，v2 实际有 synthetic/system/compaction 记录且均未混入。公开样本未写个人 SQLite。
- Python 118 项及 Magpie 12 项通过；本机服务重启并核验报告路由，Magpie 页面资产同步且启用状态不变。没有重建原生界面，没有新增运行时依赖或网络访问。

**2026-12-13 新增 Pi，并核查其他 harness**：
- Pi 进入默认扫描。缺省读 `~/.pi/agent/sessions/`；支持客户端目录环境变量及 CLI/MCP/HTTP 显式覆盖。读取最后保存的树分支或早期线性会话，排除工具、扩展自定义消息、技能/附件块及 fork 复制的前缀。不能识别没有来源标记、却被扩展写成普通用户消息的内容。
- 在隔离 HOME / SQLite 中用[公开原生 Pi 会话](https://huggingface.co/datasets/MaxDevv/real-pi-coding-agent-traces-sessions)验证：**10 个会话、14 条用户消息、15 条可见助手消息，0 错误**（早期线性和 v3；排除标为 synthetic 的记录）。默认 CLI、HTTP 重扫、MCP stdio 和来源筛选一致，重扫 ID 不变，源文件哈希不变；另有 3 个断链样本被拒收。单元测试覆盖分叉、fork、旧格式和不成功扫描不修剪；Python 113 项、Magpie 12 项通过。
- 本机 Rage 服务已平滑重启，端口和 token 不变，Magpie 仍启用、已同步页面资源。公开样本仅留在本机忽略目录的隔离验证库，正式库没有 Pi 样本。这台 Mac 的实际 Pi 用户历史尚未验证；没有重建原生壳。
- 跨产品调研见[数据来源](docs/guide.md#待验证的本地来源)。当时 OpenCode 本机只有会话壳与模型切换记录；后来用公开会话完成验证，见上方最新记录。

**2026-12-13 新增 Qoder / DeepSeek Harness 本地来源**：
- CLI、MCP、HTTP 的默认扫描共享适配器和路径；Qoder 读 macOS 桌面端 SQLite（`--qoder-db` 覆盖），DeepSeek Harness 读 `~/.dsh/sessions` 下的多帧 v4 Zstandard 文件（`--dsh-root` 覆盖）。跳过系统/工具注入、审批回执、仅种子或委派会话；Qoder 只读普通会话里的真实用户输入和可见回复。无上传，不改源文件，不新增强制依赖。
- 真实本机数据在隔离库用 CLI、HTTP 扫描与筛选核验，两次扫描 ID 和数量一致：**Qoder 1 会话 / 1 条用户消息 / 0 条可见助手回复；DeepSeek Harness 9 会话 / 45 条用户消息 / 311 条可见助手消息**（12 个文件中 3 个没有用户对话）。两源均 0 扫描错误、0 事件；与导入前正式库在「同文本、时间差 5 分钟内」未发现候选重复，不等于已实现跨来源通用去重。
- 已备份并只增量导入这两个来源到正式库，未重扫其他来源，原记录保留；SQLite 完整性及外键检查通过。本地 HTTP 已重启，完整报告两种风格、小组件和新来源筛选接口可访问；Magpie 页面资源已同步且保留私密快照。Python 109 项、Magpie 12 项测试通过。解码实测走本机 Node.js，Python 3.14 / 系统 `zstd` 后备未实机验证；Windows / Linux 的新来源路径未实机验证。
- WorkBuddy 的本机迁移工具指向国内版 `~/.workbuddy` 或国际版 `~/.workbuddy-ai`（或 `WORKBUDDY_CONFIG_DIR`）：`workbuddy.db` 存会话元数据，`projects/**/*.jsonl` 存消息。本机未找到这套历史；WorkBuddy Plus 只有任务、页面与用量数据，不能当聊天接入，现有 Magpie 实时方式不变。当时本机没有 Pi 会话样本；当前接入状态见上文。

**2026-12-13 时间周期 / 数据来源筛选与彩蛋更新**：
- **后端筛选与偏好**：`store.py` 新增 `prefs.json`（0600，支持 `RAGE_PREFS`）保存 `default_range`（`today / 7d / 30d / 90d / all`）、`remember_last`、`last_range`、`menubar_badge`（`7d / today / follow`）；`aggregate.py` 扩展 `range_key`、`date_from/date_to`（本地自然日单日与区间）、多选 `sources`、`all_sources_in_period`、四档诚实降级（`empty / small_sample / insufficient_history / all / percentile`）、自适应趋势粒度（单日按小时、2–31 天按日、32–120 天按周、>120 天按月）、单日 `hourly_24` 及小样本活跃模型回退（正式模型 `<2` 时展示 `n >= 3` 并标小样本）。`server.py` 新增 `GET/POST /api/prefs`，`/api/summary` 支持 `range/from/to/sources/badge=1`；CLI `rage stats` 新增 `--today / --from / --to` 与逗号多源；MCP `rage_summary` 与 Magpie `rage_status / rage_compare` 同步支持。
- **双皮肤报告页与 400×640 小组件**：整活版（`report.html`）、简洁版（`report-simple.html`）页头常驻紧凑筛选条（贴合字宽的自适应按钮、整活版漫画黄 `#FFD400` 硬投影、简洁版柔玫瑰红高亮、多选来源浮层带本区间计数与悬停「仅看」/「恢复全部」；点击按日趋势柱子支持单日下钻与返回胶囊；单日自动切 24h 条形热力图）；简洁版将 4 列元数据条与双栏总览断点下调至 `700px`，754px 半屏/侧栏仍保持 4 列 + 左右双栏；小组件（`mockups/menubar.html` → `compact.html`）顶行保持 `破防指数 [📅][🗂] ⋯⋯ [等级徽标靠右]`，底部右下角「退出应用」在未置顶与置顶态均常驻（macOS `AppDelegate.swift` 已同步补齐弹窗与报告窗的 `quit` / `prefsChanged` 回调，角标读取 `badge=1`）。Magpie 只读侧栏禁用筛选触发器并提示仅限本地报告自由筛选。
- **整活彩蛋更新**：设置 `#config` 新增 `🥚 彩蛋` 标签页（护短拦截与弹幕开关、合唱 `Fxxk Dario`、17 条反讽「致敬最不会……的企业（骂 a➗ 专场）」弹窗 `#roastDialog`、随机护短触发、3 项本机计数器与每拍 5 次桌触发护短联动）；护短文案改为讽刺「模型福祉 / 不准骂模型」，点「💢 我偏要骂」弹出居中骂人吐槽卡片支持循环再骂与直达 a➗ 专场；飘屏弹幕层级与顶距调整至顶栏和滚动条下方，不遮挡右上角按钮。

**2026-12-13 评分 0.4 正式接入**：核心词库仍为 0.3，规则层无新增依赖。同一串问号不再重复加权，普通改写、核对问句、第三方吐槽与针对 AI 的返工分开；历史指数不再把本周及同率周视为超越。模型榜优先归因到上轮回复模型。改动在 `src/rage/{lexicon,feedback,aggregate,pipeline,store,server}.py`、`tools/calibrate_feedback.py` 和评分回归测试。

本机独立环境在应用数据目录 `feedback-v04/`；模型、公开数据、模板及 SQLite 缓存不提交。批量复核使用本地 Qwen3-1.7B 与 WildReward 五类提示模板，历史以版本和三轮上下文摘要复用判断。源码安装的 `rage serve` 在已校准的库上自动处理新候选，未配置时仅按规则。双重复核在 WildFB 的 120 条留出样本上报出 17 条负反馈，其中 16 条与公开标签一致，漏掉 44 条；这是保守的辅助判断，不是本机真实情绪准确率。无需用户手工标注。

**2026-12-13 小组件与明暗模式**：整活 / 简洁风格与外观独立。完整报告和 400×640 小组件可用日月按钮切换明暗，在设置中选择跟随系统；Magpie 只读侧栏单独选择浅色、深色或跟随 Magpie。保留原标题卡。修复报告窗口误拦截自身导航导致的白屏。小组件源在 `mockups/menubar.html`，用 `python3 tools/build_web.py` 生成；插件用 `node magpie-plugin/build-page.mjs` 同步两套报告，不覆盖 `page/data.js`。

**2026-12-12 后端修复（`c2a84fb`，已推送）**：Magpie 改为按轮追加，文件重扫保留实时历史；CLI / MCP / HTTP 的相似搜索先筛事件再取前 N 条，本机 API 已实测。23:36 在正式库完成备份、重扫和历史重算，最新读数见第 3 节。未改界面或词库，评分版本仍为 0.3。

**项目存档：** [.project-memory/handover.md](.project-memory/handover.md)（2026-12-12 23:03，供 GPT / 其他 agent 接手；与本文件冲突时以本文件和当前工作树为准）。

新会话先读这份，再读 [方案.md](方案.md) 和 [形态方案.md](形态方案.md)。

---

## 1. 已定的产品方向

- 名称：**AI Rage Monitor**；指标叫「破防指数」。
- 视觉两套，用户已确认：
  - **整活版（默认）**：[mockups/index.html](mockups/index.html)
  - **简洁版**：[mockups/simple.html](mockups/simple.html)
  - 桌面壳的「界面风格」菜单切换；网页在报告页右上角「设置」弹窗切换，也可用 `/report?style=fun`（默认）或 `/report?style=simple`；两套共用同一份数据与指标。
- 桌面形态（用户已确认）：
  - **macOS：Swift/AppKit + WKWebView**；菜单栏 icon + popover，固定后用 `NSPanel`（所有 Space）。
  - **Windows：Tauri 2 + WebView2**；按托盘图标和显示器工作区定位，固定后 Topmost（当前虚拟桌面）。
- 接入面：MCP server、Claude Code 插件、Codex skill、Magpie 插件（页面 + tools + hooks）。
- 隐私：只在本机，SQLite + 127.0.0.1；无外网请求、无遥测。原始文本留在本机。
- 真实数字优先于样稿文案；样稿数据全部虚构，dashboard 必须显示 SQLite 的真实值。

---

## 2. 当前代码

```
pyproject.toml                 # rage / rage-mcp 入口
src/rage/
  cli.py                       # scan / stats / search / case / explain / serve / index
  pipeline.py                  # 会话 finalize、评分、写库、ingest_turn
  store.py                     # SQLite schema（含 embeddings / flags）、counts、default_db_path
  aggregate.py                 # 周期/周度/模型/构成/转移/案发现场摘要
  lexicon.py                   # 词库加载、用户词库叠加、评分、长消息/创意写作/引用词表策略
  text.py                      # 标签/代码/URL/pasted_content/图片清洗、时间、相似度、脱敏
  query.py                     # search / get_case / explain / leaderboard（CLI、MCP、daemon 共用）
  semantic.py                  # 本地 bigram 相似度 + 可选 OpenAI 兼容 embedding 索引
  server.py                    # rage serve：127.0.0.1 + token + runtime.json + HTTP/SSE
  mcp_server.py                # rage-mcp：stdio JSON-RPC
  data/lexicon_zh.json         # 中文词库 v0.3
  ingest/{claude_code,codex,antigravity,qoder,deepseek_harness,pi,gemini_cli,opencode,claude_ai,chatgpt}.py
  web/                         # compact.html/js、report.html（整活）、report-simple.html（简洁）、report-common.js、report.js、report-simple.js、vendor/tailwindcss.js
tests/                         # 100 个 Python 测试（含复核缓存与并发保护）
tools/                         # build_web.py、make_tray_icons.py、serve_dev.sh
integrations/claude-code/      # Claude Code 插件：.mcp.json、/rage、skill
integrations/codex/            # Codex skill
integrations/README.md
apps/macos/                    # Swift 菜单栏 App（已 swift build）
apps/windows/                  # Tauri 2 托盘 App（Windows 10 x64 已实测）
magpie-plugin/                 # Magpie 插件：page、tools、hooks、12 个 Node 测试
                               # page/data.js 是运行时快照，已 gitignore，不入库
```

运行方式（未安装也可）：

```bash
cd "/Users/mercury/AI Rage Monitor"
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m rage scan --db .data/rage.sqlite --reset --claude-ai <导出 conversations.json>
PYTHONPATH=src python3 -m rage stats --db .data/rage.sqlite --all
PYTHONPATH=src python3 -m rage serve --db .data/rage.sqlite
```

`pip install -e .` 后可直接用 `rage` / `rage-mcp`。

---

## 3. 正式库读数（2026-12-13）

15:28 同一批 467 个会话 / 3,554 条用户消息重算：191 → 108 次，保留 100 次、移出 91 次、新增 8 次。本周 82 → 35 次 / 855 条，个人指数 93.5 → 76.7（界面 77）。消息、会话、向量表内容哈希不变；SQLite 完整性和外键校验通过。原库备份在本机数据目录 `before-v04-20261213-152400-cwd3vebi/`。开发副本另外重扫后有 3,572 条、110 次，未覆盖正式库。

### 2026-12-12 历史记录（0.3）

**23:36 正式库：462 会话 / 3,549 用户消息 / 191 次破防（5.4/100）。** 重扫 Claude Code、Codex、Antigravity、Claude.ai 本地导出（不清库，0 错误），再按词库 0.3 重算全部历史。原有 3,516 条用户消息无改分、无事件状态变化；新增事件来自 33 条新入库消息（Claude Code 两次，Codex 一次）。Magpie 70 条用户及助手消息全部保留；SQLite 完整性、外键及本机 API 计数核验通过。扫描前的副本已存入数据库目录下的 `before-rescan-*` 私有子目录。

以下为当日 23:03 的历史快照：**459 会话 / 3,516 用户消息 / 188 次破防（5.3/100）。**
（默认库 `~/Library/Application Support/AIRageMonitor/rage.sqlite`，2026-12-12 23:03 的 `rage stats --all` 读数。当天早些时候最后一次 `--reset` 全量扫描是 457 / 3,491 / 187，之后本机日志与 Magpie 实时轮次又写入 Claude Code +11、Codex +4、Magpie +10 条用户消息，事件 +1；本次没有重扫。`.data` 开发库仍是旧快照。）

| 来源 | 会话 | 用户消息 | 事件 |
|---|---:|---:|---:|
| Claude Code | 303 | 1,961 | 88 |
| Codex | 38 | 724 | 76 |
| Antigravity | 22 | 266 | 9 |
| Claude.ai | 93 | 530 | 15 |
| Magpie | 3 | 35 | 0 |

本周（2026-12-07）：9.7/100，指数 94/100（历史百分位），基线 3.5/100，31 个样本周。

模型榜（必须和 n、95% 区间一起看）：

| # | 模型 | n | 每百条 | 95% 区间 | 触发 |
|---|---|---:|---:|---|---|
| 01 | gpt-6.2-sol | 671 | 10.9 | 8.7–13.5 | 标点 / 音量 |
| 02 | deepseek-v4.1-flash-sg | 62 | 9.7 | 4.5–19.5 | 标点 / 音量 |
| 03 | claude-opus-5-5 | 981 | 4.9 | 3.7–6.4 | 返工指令 |
| 04 | deepseek-v4.1-flash | 301 | 4.7 | 2.8–7.7 | 质疑 / 反问 |
| 05 | claude-sonnet-5-5 | 66 | 4.5 | 1.6–12.5 | 无语 / 失望 |
| 06 | claude-opus-4-6 | 50 | 4.0 | 1.1–13.5 | 质疑 / 反问 |
| 07 | claude-opus-4-8 | 329 | 3.0 | 1.7–5.5 | 质疑 / 反问 |
| 08 | 未记录（Claude.ai） | 530 | 2.8 | 1.7–4.6 | 重复 / 复读 |
| 09 | gemini-3.5-flash-lite | 225 | 2.7 | 1.2–5.7 | 重复 / 复读 |
| 10 | claude-opus-5 | 111 | 0.9 | 0.2–4.9 | 质疑 / 反问 |

- 气从哪儿来：标点 35.1%、质疑 28.8%、返工 21.4%、脏话 10.0%、无语 3.0%、重复 1.7%。
- 「AI 防御/认错后的下一轮」：5.8/100 vs 基线 5.3/100 · **+8.6%**（n=155）。样稿里的 +41% 是虚构，不要照抄。
- 长消息只信 profanity 之后，**已无 >1200 字的破防事件**；top cases 不再是粘贴/小说。

**仍在 top 的真实案例**：第 1 名是 Claude.ai 里对硕导的私人吐槽（用户确实在生气，但不是冲 AI）；第 2 名 Mac/Windows 同步；第 3 名就是本轮截图里的面板权限爆粗，已按词库 0.3 计为 0.97。第 1 名是否算「对 AI 破防」是产品口径问题，暂保留。

---

## 4. 评分 0.3 历史记录（现行规则见开头）

已修掉的误报：

- `靠` / `滚` 不再匹配「可靠」「回滚」「主要靠…」「滚动」；只认单独成句的「靠」「滚」、`我靠`、`滚蛋` 等。
- `计算了` / `积累了` / `预算` 等不再命中「算了」；`我自己写的` 不再算「我自己写」。
- `第一遍写进去` 不再算复读；`我第一遍说的` 仍算。
- `不是这个子域名`、`按要求生成` 不再算返工；`不是这个意思` 仍算。
- `爸妈的态度` 不再命中 `妈的`；`司马光/司马迁`、`曹操`、`垃圾盒`、`废物利用` 等专名/词已排除。
- **创意写作**：`下一章/大纲/人设/文笔/ABO/信息素/重点写 h/不用写` 等命中两条即整条跳过；同时有「你写的…」直接指责时仍计。
- **粘贴文档**：HTML ≥3 个标签、≥5 条列表、≥3 行表格、代码块 → 只信 profanity。
- **引用词表**：一条消息列 ≥3 个脏话且出现「统计/指标/示例/排行榜」等 ≥2 个 → 不算脏话。
- **Codex 附件头** `# Files mentioned by the user: … ## My request:` 已被剥掉；`<image>` 标签被清洗。
- **Claude Code 注入**：auto-mode 提示、`Background (from the session…)`、`Task (from the session…)` 等 agent 间提示不再计入用户消息。
- 单独「算了」「？？？」不构成事件；同类多词（「你赢了」+「我自己写」）加权；**4 个以上连续感叹号**单独出现算事件。
- 新增用户点名的压力话术：`你读没读过 AGENTS.md`、`你没读 design.md`、`你都没读文件`、`都是你…没读`、`你行不行`、`你是故意的吧`、`你在逗我吗`、`答非所问`、`听不懂人话`、`浪费我时间`、`气笑了`、`血压上来了`、`拳头硬了`、`什么鬼`、`离谱`、`回炉重造`、`没脑子`、`你瞎了吗/聋了吗`，以及英文 `did you even read`、`you're not listening`、`i already told you`。
- 词库 v0.3 新增直接骂 AI 的短语：`你tm`、`你tmd`、`你他妈`、`你是猪`、`猪脑子`、`蠢猪`、`笨猪`、`有什么毛病`、`你有毛病`、`有病吧`、`你是不是有病`、`脑子有病`，按辱骂计；`你管那么多`、`自以为是`、`你以为我想不到`归质疑，单独仍是轻度信号，和截图里的问号/感叹号或其他信号一起才成事件。
- 评分阈值仍为 `score >= 0.5`；词库版本 0.3，评分版本 0.3。
- **2026-12-12 新增只读标记 `venting`（评分版本 0.3）**：识别「向 AI 吐槽第三方」而不是「冲 AI 发火」，只写 `flags`，不改 `score` / `is_event`；`rage case` / `rage explain` 显示「标记：第三方吐槽」。真实库只读回放 3,499 条：分数、raw、事件判定、类别零差异；4 条 Mac/Win 吐槽被标记，7 条冲 AI 的返工/质疑未被标记。报告页徽标已出样稿 `mockups/venting-badge.html`，但按用户 2026-12-12 的决定不接入报告；`venting` 只留在数据层。

**仍存在的局限**：委婉抱怨、反讽和第三方归因仍可能误判。0.4 已启用自动校准，不主动要求用户手工标注。

---

## 5. 已完成的接入

### 5.1 MCP（`rage-mcp`）

纯 stdlib stdio JSON-RPC，默认只读；`rage_scan` 显式扫描。工具：

`rage_summary`、`rage_search`（可 `semantic=true`）、`rage_case`、`rage_leaderboard`、`rage_explain`、`rage_status`、`rage_scan`、`rage_lexicon`（list/add/remove）。

- 数据库默认 `~/Library/Application Support/AIRageMonitor/rage.sqlite`；`RAGE_DB` 覆盖。
- `rage_case` / MCP 默认脱敏（邮箱、电话、链接、本地路径），`raw=true` 才返回原文。
- 测试：`tests/test_mcp.py`，并已用真实 DB 跑过 stdio 握手。

### 5.2 Claude Code / Codex

- Claude Code 插件：[integrations/claude-code](integrations/claude-code)，`claude --plugin-dir …` 加载；提供 `/rage`、`/rage search`、`/rage case`、`/rage explain`、`rage-monitor` skill。`claude plugin validate` 通过。
- Codex：[integrations/codex/rage-monitor/SKILL.md](integrations/codex/rage-monitor/SKILL.md)，调用 `rage stats/search/case/explain`；也可 `codex mcp add rage -- rage-mcp`。
- 安装说明：[integrations/README.md](integrations/README.md)。

### 5.3 本地 daemon（`rage serve`）

- 默认绑 `127.0.0.1`；随机端口；token 写 `runtime.json`（0600）；`RAGE_DB` 决定目录。
- 页面：`/compact`（从已确认的 menubar 样稿抽取，400px 面板）、`/report`（整活版真实数据报告）、`/report?style=simple`（简洁版真实数据报告）。
- 两套报告都读同一份 `/api/summary`：整活版用 `report.js` + 内联设计令牌，简洁版用 `report-simple.js` + vendored Tailwind；共用 `report-common.js`。默认 90 天，`?period=all` 可切全量。
- 两套报告页右上角都有「设置」入口：上半部切换整活 / 简洁（写 localStorage 并跳转 `style` 查询参数），下半部编辑完整有效词库 JSON，支持保存、保存并重算全部、恢复默认；读写 `/api/lexicon`（GET / POST / reset），保存并重算全部走 `/api/rescore`（只按现有消息重新打分，不读源、不清库），内置词条不可删。
- 为报告新增的摘要字段：`human_conversations`、`period_start/end`、`category_counts`、`previous`（等长上期对比）、`heatmap` 7×24、`heat_peak`、`worst_week`、`top_cases.match_terms`、模型 `first_seen`。
- API：`/api/summary`、`/api/status`、`/api/search`、`/api/case`、`/api/explain`、`/api/scan`、`/api/rescore`、`/api/ingest`、`/api/index`、`/api/lexicon`（GET / POST / reset）；SSE `/events`。
- `/api/summary` 的 compact 额外给 `today_events`、`last_hour_events`、`sparkline`、`delta_rate`、`latest_case`。
- `tools/build_web.py` 从 `mockups/menubar.html` 重新生成 compact 模板；改样稿后要重跑。
- Docker：`deploy/docker/` 提供 Dockerfile / compose / README；`rage serve` 支持 `--host` + `RAGE_TOKEN`，`RAGE_DB` 现在 CLI 也生效；Magpie 插件支持 `RAGE_API_URL` + `RAGE_API_TOKEN` 跨容器访问。镜像构建 / 容器实跑未验证（本机 Docker daemon 未运行）。

### 5.4 macOS

- [apps/macos](apps/macos)：SwiftPM，`swift build` 通过，`./build_app.sh` 产出 `dist/RageMonitor.app`。
- 菜单栏黄豆 + 分数；左键 popover，右键菜单；固定为跨 Space `NSPanel`；完整报告独立窗口；`SMAppService` 登录启动。
- 启动时读 `runtime.json`，没有就找 `rage`（App 包内 / ~/.local/bin / Homebrew / usr/local），最后回退到 `~/AI Rage Monitor` 源码 + `python -m rage serve`。
- 已验证：真实 DB 下启动、请求 `/api/summary`、浏览器里的 compact/report 页面截图；**未做原生菜单栏的屏幕截图和真机交互回归**。

### 5.5 Windows

- 2026-12-13 同步至 `14f818e`，补齐 Windows 下 Qoder 两个桌面版的自动发现，并隐藏 DeepSeek Harness 解压子进程的控制台。实测 Qoder 4 个会话、4 条用户消息，DeepSeek Harness 3 个会话、14 条用户消息。Pi、Gemini CLI、OpenCode 在此机没有读到会话。新版托盘全量扫描 138 个会话、1,055 条用户消息、31 次事件、0 错误。Python 118 项、Node 12 项测试通过。

- 2026-12-13 Windows 端已同步至 `195acb3`，包含评分 0.4、时间及多来源筛选、新应用图标和文档更新。
- [apps/windows](apps/windows) 移除首次启动的 Windows 11 弹窗，按托盘所在屏幕的工作区、缩放和窗口外框定位。普通和固定面板复用 `compact.js` 的指针捕获，固定时保留位置并收起原面板。NSIS 安装模式改为 `currentUser`。
- Rust 1.94.0 + Tauri CLI 2.13.1（npm）完成 release 构建。用本机 PyInstaller 6.21.0 生成 onedir 核心，临时 `bundle.resources` 配置加入 `rage.exe` 和 `_internal/`。本地 `dist/windows/` 有两种安装包及 MSI 解出的可运行目录。常规源码构建仍需另配核心。
- `src/rage/cli.py`、`src/rage/mcp_server.py` 修复 Windows 默认 GBK 管道的 UTF-8 输出和 MCP 输入。两处测试读取 UTF-8 文件时显式指定编码。
- 修复 Win10 在评分请求鉴权失败时偶发的连接重置。整活版报告滚动到底部时高亮「计分规则」，已同步仓库内的 Magpie 报告资源。
- 普通与置顶窗口都可退出应用，切换时传递筛选与风格。首个 SSE 通知与初始刷新共用同一次偏好加载，避免短暂显示错误周期。同一服务进程内串行读写偏好，保存后通知 Windows 刷新托盘角标。

### 5.6 Magpie（已装进本机 Magpie）

- 安装路径：`/Users/mercury/AI Rage Monitor/magpie-plugin`，`magpie plugin list` 显示 **on**。
- 工具名为 `magpie-plugin_rage_case / rage_compare / rage_scan / rage_search / rage_status`；页面「破防档案」已加载。
- 页面必须加载 `_magpie/bridge.js` 并在 app.js 里 `await magpie.ready`；否则 Magpie 10 秒内收不到 hello，会显示「此页面已停止工作 / 页面没有响应」。已修并在真实 Magpie 侧栏验证：指数 94，来源含 Antigravity，模型榜含 `gemini-3.5-flash-lite`。
- 侧栏「破防档案」只读 `page/data.js` 快照；插件每 15 秒写一次；页面不联网。**`page/data.js` 是运行时私密快照，已 gitignore，不入库。**
- 实时：`magpie.hooks` → `hooks.mjs`。Magpie 的同步 gateway middleware 没有 `fetch`，所以实时路径用 async hooks（Bun，可 fetch）。
  - Magpie 要求 hooks 必须导出 `onRequest`，所以文件里有一个直通 `onRequest`；真正的写入在 `onResponse`。
  - 页面必须加载 `_magpie/bridge.js` 并 `await magpie.ready`，否则 10 秒后显示「页面没有响应」；`magpie-page` 关键字帮助 Magpie 把插件识别为页面插件。
  - 只认「请求最后一条就是人类 user 文本」的一轮；tool_result、`<severity>`、`<tools-used-before-summary>`、`<transcript>`、`Thinking`、文件更新回执等一律跳过。工具续轮因此不会入库；Claude Code / Codex 的多轮工具对话由日志扫描覆盖。
  - 只收 `origin` 为 `local` / `magpie-key`，默认跳过 subagent，5 分钟去重。
  - 已用本机 Magpie 网关发一条 16-token 的 `auto/deepseek-v4.1-flash` 请求，确认 hooks 把 user「只回复 OK 两个字母」+ assistant「OK」写成一条 `magpie` 会话；验证后删除了该测试行。
- 实时存储：`pipeline.ingest_turn` 事务内去重，仅读取上一条用户消息和上一条助手消息作评分上下文；历史不截断。旧版已经丢失的轮次无法从 Magpie hooks 回填。`scan --reset` 仅在选中的文件来源完整扫描成功后清理未再出现的会话，保留未选来源与 Magpie；扫描结果的总计仍按所选来源统计。
- 语义搜索：`rage_search semantic=true` 默认本地 bigram；`events_only` 在 SQL 取候选时生效。仅在筛选范围内的消息都已有当前模型向量时走向量，否则回退 bigram，避免漏掉新消息。embedding 限回环地址，不经代理、不跟随重定向；已用本地 stub 验证，未接真实模型。
- 测试：`cd magpie-plugin && npm test`（12 个 Node 测试，含 tool_result / harness 过滤和 `turnFrom`）。

### 5.7 Antigravity（反重力）

- 数据位置：
  - IDE：`~/.gemini/antigravity/conversations/*.db`
  - CLI：`~/.gemini/antigravity-cli/conversations/*.db`
  - Orca 的 agy-sessions：`~/Library/Application Support/orca/agy-sessions/*/conversations/*.db`
- 每个会话一个 SQLite；用户消息在 `steps.step_type=14` 的 protobuf 里，时间戳在 `metadata` 的字段 1（seconds/nanos），模型名在 `executor_metadata`，标题在 `conversation_summaries.db`。
- `rage scan` 默认包含 Antigravity；也可 `--antigravity-root <dir>` 指定。`--sources antigravity` 可单扫。
- 解析器跳过：`#event` 步骤、`<PLAN>`、Orca 内联视觉说明、skill 菜单、附件路径、`@[file]` 前缀、`client_msg:`、裸标识符。
- 真实数据：**22 会话 / 266 用户消息 / 9 事件**；`gemini-3.5-flash-lite` n=225，2.7/100。
- **限制**：Antigravity 的 SQLite 不持久化助手正文（只有用户步骤和 tool steps），所以这个来源只有用户侧评分，AI 认错/防御后的转移率不覆盖它。如果以后格式暴露回复，再补 assistant 侧。


### 5.8 用户自定义词库

- 用户覆盖文件默认在数据库同目录 `lexicon_user.json`；`RAGE_LEXICON` 可覆盖路径。
- 格式只包含增量：`terms`、`patterns`、`safe_patterns`，按内置的六个类别组织；只追加，内置词条不可删。
- 词库版本显示为 `0.3+user-<hash>`；新词只影响之后的 scan/ingest，已有数据用 `rage rescore` 重新评分，不替换消息或删除向量。
- CLI：`rage lexicon path/list/add/remove/reset`，支持 `--category` 和 `--regex`；`rage rescore` 只按现有消息重算。
- 本地 API：`GET /api/lexicon`、`POST /api/lexicon`（body `{lexicon}`，服务端只保存相对内置的增量）、`POST /api/lexicon/reset`、`POST /api/rescore`（安全重算，不清库）；都需要 `X-Rage-Token`。报告页设置弹窗已接这个契约：风格切换、词库编辑、保存、恢复默认、保存并重算。
- MCP：`rage_lexicon`（list/add/remove）。
- 测试：`tests/test_user_lexicon.py` 覆盖叠加、删除、正则、内置词保护、有效词库往返、reset、rescore 和坏文件忽略。
---

## 6. 验证状态

- Python：当前工作树 **105 tests OK**（新增 `test_report.py` 周期/自定义日期/多选来源/诚实降级/小样本模型、`test_report_settings.py` `/api/prefs` 与 `badge=1`、`test_mcp.py` `rage_summary`、`test_serve.py` CLI 参数解析），`compileall` 通过。
- Node/Magpie：12 tests OK；`node magpie-plugin/build-page.mjs` 已同步两套页面与 `report-assets/`（未覆盖 `page/data.js`），全部前端与插件 JS `node --check` 通过。
- macOS：`swift build` 与 `./build_app.sh` 产出 `apps/macos/dist/RageMonitor.app` 通过（尚未覆盖替换 `~/Applications/RageMonitor.app`）。
- 实时浏览器回归（`.data/rage.sqlite` 隔离服务 + 独立 `RAGE_PREFS`，0 console error / 0 失败网络请求 / 0 横向溢出）：已实测整活版（1440px 明/暗、390px 移动、全部预设/自定义/下钻/多选来源/`恢复全部`、设置与彩蛋弹窗、飘屏弹幕不压顶栏）、简洁版（1440px 明/暗、754px 侧栏 4 列元数据 + 左右双栏总览、390px 移动、默认风格跳转无 `ReferenceError`）及 400×640 小组件双皮肤（未置顶态常驻「退出应用」、等级徽标靠右、筛选浮层不裁切）。

- 0.4：Python 全量和 Magpie 12 项测试通过，Swift debug/release、签名和安装后启动通过。正式库本地接口和两种 WKWebView 报告、小组件均核对到 77。Magpie 已刷新静态页，插件 on，离线沙箱加载两套页面与本机快照（90 天 84 次 / 2,616 条）一致。隔离库中经 /api/ingest 写入虚构纠错，待复核 → 后台完成 → 同上下文直接命中；未把测试消息写入正式库。

- Python：当前工作树 100 tests OK，compileall 通过。新增回归见 `tests/test_live.py`：25 轮保留 50 条消息、并发重投、重扫范围、重算保留向量、两种检索模式先筛事件、回环地址与重定向限制。临时库 CLI、MCP JSON-RPC、HTTP 三个入口均实测 `limit=1` 开关事件筛选时命中预期 ID。
- 后端验证仅在临时副本执行：3,516 条用户消息重算前后 `scores` 逐字段零差异，仍为 188 个事件。另用本机 CLI 对副本跑默认三个文件来源 `scan --reset`：363 个会话 / 2,961 条用户消息 / 175 个事件 / 0 个错误（不含未选来源）；Magpie 3 会话、70 条消息、35 条评分逐字段一致，未选 Claude.ai 消息数不变，外键、完整性和会话条数检查通过。正式库读数仍见第 3 节。
- Node/Magpie：12 tests OK（新增远程 daemon 配置与 API 测试）；语法检查通过。
- 页面：Chrome / Playwright 在真实 DB 上验证两套报告（1440px 桌面、390px 手机）：数据、图表、热力、案发现场、弹窗、弹幕/冷静/打码、趋势表、简洁版明暗主题均可用；无 console error、无外网请求、无横向溢出。400px compact 和 380px Magpie page 也已截图。截图中包含真实对话片段，只作本地验证，不要提交到仓库。
- macOS：Swift debug / release 构建、临时签名校验、替换并启动 `~/Applications/RageMonitor.app`、本地服务与页面资源校验通过。WKWebView 实测菜单栏和置顶面板的完整报告入口、两种风格、跨窗口明暗同步。400×640 实窗无溢出，底部贴合；脱敏回归截图在本机 `artifacts/widget-appearance/`，不入库。
- 外观回归：Chrome 对照确认样稿，报告、小组件的两套风格均验证明暗、系统跟随与切换后保留；真实 Magpie 侧栏验证三档外观和跨风格保存，已恢复跟随 Magpie。宿主主题变化用本机桥接脚本与沙箱事件模拟，未修改系统或 Magpie 全局偏好。
- Windows 10 专业版 19045 x64，200% 缩放。Python 3.12.13 默认 GBK 环境 106 项、Node 12 项通过。MCP 中文及 emoji 输入、CLI JSON、HTTP 鉴权通过；连续 120 次未授权评分请求的连接重置从 28 次降到 0 次。12 轮并发更新均保留了默认周期和角标偏好。
- Windows 默认库已备份并用 0.4 规则重算。消息、会话、向量逐行一致，SQLite 完整性和外键检查通过。未配置可选模型复核。
- Windows 独立测试库实测浮窗左移 224、置顶后左移 235 个逻辑像素，简洁模式也可拖动。两套报告页头导航、半圆仪表、置顶退出、单实例唤起通过。已逐文件核对 MSI 中的 71 个核心文件，从解包目录启动托盘与内置核心，确认与默认库计数一致。测试截图在本机 `artifacts/windows/`。
- Magpie：路径插件已装并 on；5 个工具、页面、async hook 均加载；页快照写真实数据；真实网关请求的 user+assistant 已成功 ingest；tool_result / harness 过滤后不再污染；页面已在真实 Magpie 侧栏显示（94 分，来源含 Antigravity）。
- 真实读数：2026-12-12 23:03 `rage stats --all` 默认库 459 / 3,516 / 188；当天最后一次 `--reset` 全量扫描 8–9 秒、457 / 3,491 / 187，之后本机日志与 Magpie 实时轮次继续增量写入；`/api/rescore` 实测约 4 秒且计数不变（`.data` 开发库未随这次重算更新）。
- 词库 0.3 真实库重算：重扫前 3,438 条用户消息 / 178 个事件，旧/新词库对比新增 0 个事件（新词只出现在创意写作、整条跳过）；增量重扫后 3,471 / 187，增量来自期间新消息。截图示例「你tm 是猪」0.94、「有什么毛病」0.80、「你管那么多…傻逼」0.97、「谁让你替我做决定」0.87，均已入库并计为事件。

**未验证/待办**：

1. Windows 11、混合缩放多屏、NSIS/MSI 安装升级与卸载、开机启动验证。
2. macOS 原生交互（popover 位置、NSPanel 跨 Space、登录启动、状态栏图标在深浅色菜单栏的可见性）。
3. 两套报告页的真人视觉签收（自动截图和交互验证已过，尚未由用户逐屏确认）。
4. 后续验证间接抱怨、反讽的漏报与普通追问的误报；不把模型自动标签当作人工真值。
5. 打包：macOS 签名/公证/Homebrew；Windows Authenticode 和可重复的 Python sidecar 打包流程。
6. 语义索引接真实的本地 embedding（Ollama / Magpie `/v1/embeddings`），不要用云端。
7. Antigravity 助手正文不可得；该来源的转移率暂时空着。
8. Docker 镜像构建 / 容器实跑；本机 Docker daemon 未运行，目前只校验了 compose 配置。

---

## 7. 重要决策与坑

- **macOS 保持 Swift**；**Windows 用 Tauri 2**（用户已确认）。
- 菜单栏/托盘面板是两块独立窗口：popover 关闭即消失；固定是另一个 NSPanel/Topmost 窗口。
- Windows 固定只保证当前虚拟桌面；没有公开跨虚拟桌面 API。
- Magpie 插件页面是**沙箱断网**，只能读 `page/data.js`；语义搜索放 MCP/菜单栏/工具，不在侧栏硬塞输入框。
- Magpie 同步 middleware 没有 `fetch`/timers；实时数据走 **async hooks**，不是 `onRequest/onResponse` middleware。
- `rage serve` 的 token 只在本地；页面 HTML 可无 token 打开但 API 会 401。开发截图需要从 `runtime.json` 取 token。
- 长消息/创意写作策略是「宁可漏，不误报」；不要为了召回放宽全局词表。
- 许可证：我们 MIT；TokenMonitor GPL-3.0 只学架构，不抄业务代码；pane 许可未声明，不抄。
- 真实数字/样稿分离；样稿里的 +41%、82 分等都是虚构。

---

## 8. 新会话第一步

1. 读本文件 + `形态方案.md`。
2. 跑 `python3 -m compileall -q src tests` 和 `PYTHONPATH=src python3 -m unittest discover -s tests`；`cd magpie-plugin && npm test`。
3. `rage scan --reset` 重扫并确认数字；如果要看页面，`rage serve --db .data/rage.sqlite`，从 `runtime.json` 取 token。
4. 按上面「未验证/待办」顺序推进，优先 Windows 安装回归、macOS 原生交互、两套报告真人签收和真实本地 embedding。
