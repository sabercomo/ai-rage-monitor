# AGENTS.md · AI Rage Monitor

给在本仓库工作的所有 agent（Claude Code、Codex、Magpie 等）。开始任务前先读本文件；当前进度、真实扫描数字和未验证项以 [HANDOFF.md](HANDOFF.md) 为准。

## 0. 六条红线

1. **本地优先**：只读本机文件、只写本机 SQLite；不新增网络请求、遥测、上传或云端依赖。
2. **真实数据**：界面和报告只显示 SQLite 的真实值；`mockups/` 里的分数、`+41%` 等都是虚构，不得当成结论写进文档。
3. **先样稿后实施，严格照稿实现**：任何设计、布局、视觉、交互改动，先给可查看的样稿；用户明确同意后才改项目源码，并按确认的 HTML 设计稿逐项实现，不得偷懒简化。
4. **未经同意不发布**：不 commit、不打 tag、不 push、不发布、不回 GitHub issue，除非用户明确要求。
5. **覆盖所有本地 agent**：数据源不只 Claude Code / Codex；按第 3 节的条件判断，有可读会话就接入。
6. **500k 交接**：上下文到约 500k tokens 时，先原地更新 `HANDOFF.md`，再开新会话（第 7 节）。

## 1. 项目与交付形态

### 1.1 项目是什么

本地优先的中文「AI 破防」分析器：读 Claude Code、Codex、Antigravity、Claude.ai、ChatGPT 的本地对话记录，以及走本机 Magpie 网关的实时轮次，用规则词库给用户消息打分，回答「在哪儿被 AI 气到、哪个模型最容易让人返工、当时发生了什么」。

- 指标叫「破防指数」，不是跨用户排行榜。
- 核心是 `rage` CLI；另有 `rage-mcp`、`rage serve`、Claude Code / Codex 接入、macOS / Windows 桌面壳、Linux / Docker（复用 Web）、Magpie 插件。
- 私有仓库：`https://github.com/sabercomo/ai-rage-monitor`。

### 1.2 交付形态与技术栈

所有形态共用同一个 Python 核心和 SQLite；外壳只负责进程管理、窗口 / 托盘 / 页面和协议适配，不复制评分或查询逻辑。下表是当前工作树的交付矩阵；验证状态为 2026-12-12 快照，细节以 [HANDOFF.md](HANDOFF.md) 为准。

| 形态 | 技术栈 | 入口 / 构建 | 数据通道 | 验证状态 |
| :--- | :--- | :--- | :--- | :--- |
| 核心 CLI | Python 3.11+，仅标准库；setuptools / pyproject | `rage`；`pip install -e .`（MCP 见下行） | 本机 SQLite | 全量测试通过 |
| 本地 HTTP 服务 | Python `ThreadingHTTPServer`，HTTP + SSE，127.0.0.1 + token | `rage serve` | SQLite → `/api/*`、页面 | 已实现 |
| MCP server | Python stdio JSON-RPC 2.0（MCP 2024-11-05 风格） | `rage-mcp` | SQLite；只读，`rage_scan` 显式写 | 测试 + 真实 stdio 握手 |
| macOS 菜单栏 | Swift 5.9、AppKit、WKWebView、SwiftPM；macOS 13+ | `apps/macos`；`swift build` / `./build_app.sh` | 本地 `rage serve` HTTP | 已构建 / 启动；原生交互未回归 |
| Windows 托盘 | Rust 2021、Tauri 2、WebView2；Rust 1.94+、MSVC、Tauri CLI 2 | `apps/windows`；`cargo tauri dev/build` | 本地 `rage serve` HTTP；sidecar | 未在 Windows 编译 |
| Linux / Docker | Python 核心 + `rage serve` Web UI；Docker 包装（`deploy/docker/`） | `rage` / `rage serve`；`deploy/docker/Dockerfile` + `compose.yml` | SQLite + HTTP | Linux 核心可用；Dockerfile / compose 已提供；本机 Docker daemon 未运行，构建 / 实跑未验证 |
| Magpie 插件 | Node ESM ≥22、Magpie plugin API、Bun async hooks | `magpie-plugin`；`magpie plugin add`；`npm test` | daemon HTTP；`page/data.js` 快照；`/api/ingest` | 本机已装并 on；工具 / hooks 已验证；Docker 支持显式 API URL/token |
| Magpie（Docker 部署） | Magpie 容器内的 Node ESM 插件 + Bun hooks；跨容器访问 daemon | 插件随 Magpie 镜像安装；`RAGE_API_URL` / `RAGE_API_TOKEN` 或同容器 sidecar | 容器网络 → 宿主 / 同网络 `rage serve` | 已支持显式远程 daemon + compose 示例；容器实跑未验证 |
| Claude Code 插件 | Markdown command / skill + `.mcp.json` | `claude --plugin-dir ...` | `rage-mcp` stdio | `claude plugin validate` 通过 |
| Codex skill | Markdown `SKILL.md` + `rage` CLI；可选 MCP | 复制到 `~/.codex/skills`；`codex mcp add` | CLI / MCP | 已提供 |
| 报告页 | HTML/CSS/JS，Tailwind vendored，双风格 | `/report`、`/report?style=simple`、`/compact` | `/api/*`、`/events` | 已实现；真实数据视觉回归见 HANDOFF |

#### 1.2.1 核心与本地服务

- `src/rage/` 是唯一业务核心：`ingest/` 解析 → `pipeline.py` 过滤 / 评分 → `store.py` SQLite → `aggregate.py` / `query.py` 查询；`lexicon.py` 持有评分口径。
- 入口由 `pyproject.toml` 声明：`rage = rage.cli:main`、`rage-mcp = rage.mcp_server:main`。
- `rage serve` 默认绑 `127.0.0.1` 随机端口，写 `runtime.json`（0600，含 host + port + token）；Docker / sidecar 用 `--host 0.0.0.0` 和 `RAGE_TOKEN` 固定 token；API / SSE 要 token（query 或 `X-Rage-Token`），页面 HTML 可无 token 打开但 API 会 401。
- 进程发现契约：外壳和 Magpie 都读 `runtime.json` → `/health`；没有健康实例就拉起 `rage serve`；`RAGE_DB` 覆盖数据库路径。
- 外壳不直接写 SQLite；所有读写走 CLI / MCP / HTTP。

#### 1.2.2 macOS 原生壳

- 技术栈：Swift 5.9 + AppKit + WKWebView，SwiftPM；`platforms: macOS(.v13)`；`LSUIElement=true`（无 Dock 图标）；bundle id `com.mercury.airagemonitor`。
- 形态：`NSStatusItem` 菜单栏图标 + 左键 popover、右键菜单；固定面板是跨 Space 的 `NSPanel`；完整报告是独立 `NSWindow`；登录启动用 `SMAppService`。
- 运行时：`RuntimeManager` 先读 `runtime.json` + `/health`；找 `rage` 的顺序是 App 包内、`~/.local/bin`、Homebrew、`/usr/local/bin`；最后回退到源码目录 + `python3 -m rage serve`；支持 `RAGE_DB` / `rageDBPath` / `rageSourcePath`。
- 页面：WKWebView 加载 `/compact` 和 `/report`；`style` 参数切换整活 / 简洁；`rage` message handler 处理 openReport / pin / close；报告链接在独立窗口打开。
- 构建：`swift build`；`./build_app.sh` 产出 `dist/RageMonitor.app`（ad-hoc 签名）；签名 / 公证未做。
- 打包缺口：`build_app.sh` 只复制 App 可执行文件，不内嵌 `rage`；运行时依赖本机安装或源码回退，发布前要补 sidecar / 安装包。
- 验证：已构建、启动并请求 `/api/summary`；原生交互（popover 位置、跨 Space、登录启动、菜单栏深浅色图标）未完整回归。

#### 1.2.3 Windows 托盘壳

- 技术栈：Rust 2021 + Tauri 2 + WebView2；`rust-version = "1.94"`；依赖 `tauri`（`tray-icon`）、`tauri-plugin-positioner`、`-single-instance`、`-autostart`、`-dialog`；Tauri CLI 2 + MSVC Build Tools。
- 形态：系统托盘图标 + 菜单；400×640 无边框面板贴托盘；固定窗口 `always_on_top`；1200×900 报告窗口；单实例；开机启动。
- 运行时：找 `rage.exe`（程序同目录 / PATH）或 `python -m rage`（`RAGE_PYTHONPATH`），拉起 `rage serve`；30 秒刷新托盘分数；退出时结束自己拉起的 daemon。
- 页面：`ui/` 只是 Tauri 构建占位；真实窗口加载 `127.0.0.1` 的 `/compact` / `/report`；capability `remote-rage` 允许本地页面发送 `rage-action` 事件（pin / unpin / openReport / close）。
- 打包：`cargo tauri build` → NSIS + MSI；`downloadBootstrapper` 安装 WebView2；`perUser` 安装。
- 打包缺口：当前未把 Python 核心打进安装包；发布时需把签名的 `rage.exe` 放在主程序同目录，或配置 `externalBin` sidecar，并处理 WebView2 与代码签名。
- 验证：代码在 macOS 上编写，**未在 Windows 编译 / 实机运行**；首次构建可能需要按 Tauri 2 最新 API 修配置。

#### 1.2.4 Magpie 插件

- 技术栈：Node ESM（`engines.node >= 22`）+ Magpie plugin API；页面是纯 HTML/CSS/JS（本地资源，不引外网）；实时 hooks 跑在 Magpie 的 Bun async gateway hooks 里。
- 清单：`package.json` 的 `magpie.page`（破防档案）、`magpie.hooks = ./hooks.mjs`、icon；安装 `magpie plugin add <repo>/magpie-plugin`。
- 页面：断网沙箱，只读 `page/data.js`；`index.mjs` 每 15 秒（可配 5–300 秒）拉 `/api/summary` + `/api/status`，原子写 0600 快照；后端不可用时写 `ok:false` 故障快照。
- 工具：`rage_status`、`rage_search`、`rage_case`、`rage_compare`、`rage_scan`；通过 `daemon.mjs` 调用本地 HTTP，`/api/case` 默认脱敏，`rage_scan` 只在用户要求时调用。
- 运行时：`daemon.mjs` 读 `runtime.json` + `/health`；按 `RAGE_BIN`、`~/.local/bin/rage`、Homebrew、PATH、源码 + `python3 -m rage serve` 顺序拉起；只访问 `127.0.0.1`。
- hooks：`onRequest` 直通（Magpie 强制要求），`onResponse` 提取最后一轮人类 user + assistant；只收 `local` / `magpie-key`，默认跳过 subagent、tool_result、`<thinking>` / `<severity>` 等注入；5 分钟去重；POST `/api/ingest`。
- **Docker 部署的 Magpie 已支持显式远程 daemon**：Magpie 容器内的插件和 hooks 用 `RAGE_API_URL`（只写到 origin）+ `RAGE_API_TOKEN` 指向同一网络的 `rage` sidecar 或宿主 daemon；设置后跳过 `runtime.json` 和本地拉起。同容器 / 同网络命名空间仍可用默认 `127.0.0.1`。示例见 [deploy/docker/README.md](deploy/docker/README.md)。
- 测试：`npm test`（node:test）；本机已装且 `on`，工具 / 页面 / hooks 已验证；侧栏真实视觉回归未截图。

#### 1.2.5 Claude Code、Codex 与其他 MCP 客户端

- Claude Code 插件：`integrations/claude-code` 的 `.mcp.json` 注册 `rage` server（`rage-mcp`），`/rage` 命令 + `rage-monitor` skill；`claude --plugin-dir` 加载；`claude plugin validate` 通过。
- Codex：`integrations/codex/rage-monitor/SKILL.md`，用 `rage stats/search/case/explain`；可选 `codex mcp add rage -- rage-mcp`。
- 其他 MCP 客户端：stdio 启动 `rage-mcp`；未安装时 `python3 -m rage.mcp_server` + `PYTHONPATH=src`；工具同 MCP 列表（7 个），默认只读，`rage_scan` 显式写。

#### 1.2.6 本地面板与报告页

- `rage serve` 路由：`/compact`（400px 面板）、`/report`（整活版）、`/report?style=simple` 或 `/report/simple`（简洁版）、`/events`（SSE）、`/api/summary|status|search|case|explain|scan|ingest|index`。
- 页面资产在 `src/rage/web/`；Tailwind 已 vendored，不引 CDN；`compact.html` 由 `tools/build_web.py` 从 `mockups/menubar.html` 生成，改样稿后必须重跑。
- `mockups/` 是设计源，`src/rage/web/` 是部署资产；不要直接改生成产物。
- 验证：路由已实现；两种风格的报告页正在按 design.md 对齐，真实数据视觉回归以 HANDOFF 为准。

#### 1.2.7 Linux 与 Docker

- **不另起技术栈**：Linux 和 Docker 都复用 Python 核心 + `rage serve` 的本地 Web UI / JSON API；不复制评分、查询或存储逻辑。
- Linux 无桌面壳：用 `rage` CLI 或 `rage serve` + 浏览器；数据库默认 `$XDG_DATA_HOME/AIRageMonitor/rage.sqlite`（未设置时 `~/.local/share/AIRageMonitor/rage.sqlite`）。systemd / 开机启动脚本尚未提供。
- Docker 是部署包装，不是新形态：`deploy/docker/` 提供 Python 3.12 slim 镜像（非 root、健康检查）和 `compose.yml`；镜像只装 Python 核心和页面资产，宿主机日志目录（`~/.claude`、`~/.codex` 等）只读挂载，SQLite 目录用 volume 持久化。
- 容器网络约束：`rage serve` 默认仍绑 `127.0.0.1`；容器内用 `--host 0.0.0.0` 并设置 `RAGE_TOKEN` 固定 token，宿主端口只发布到 `127.0.0.1`。不要在宿主机直接把 API 暴露到 `0.0.0.0` / 公网。
- 隐私：容器不得默认联外网；不要用云端 embedding；源日志只读挂载；数据库文件权限、UID/GID 与容器用户（10001）一致，避免 root 写出的库文件。
- **Magpie 跑在 Docker 里（常见部署）**：插件已支持显式远程 daemon，设置 `RAGE_API_URL`（只写到 origin）+ `RAGE_API_TOKEN`（与 `rage serve` 的 `RAGE_TOKEN` 相同）后，`daemon.mjs` 跳过 `runtime.json` 和本地拉起。三种部署：
  1. **同容器 / 同网络命名空间**：把 `rage serve` 放进 Magpie 镜像或 sidecar，插件继续用 `127.0.0.1`。
  2. **独立 rage sidecar**：`deploy/docker/compose.yml` 的 `rage` 服务加入 `ai-rage-monitor` network，Magpie 加入同一 network，用 `http://rage:8787`；这是推荐方案。
  3. **宿主 daemon**：`rage serve --host 0.0.0.0` + `RAGE_TOKEN`，Magpie 用 `host.docker.internal` / `host-gateway`；必须限制网络和端口，能用 sidecar 就不用这个。
- 配置与示例：`deploy/docker/compose.yml`、`.env.example`、`README.md`；`rage serve` 支持 `--host` 和 `RAGE_TOKEN`，插件支持 `RAGE_API_URL` / `RAGE_API_TOKEN`。Docker 镜像构建、容器 + 真实 Magpie 容器实跑尚未在本机验证（本机 Docker daemon 未运行）。
- 状态：Linux 核心 CLI / Web 可用；Dockerfile / compose 已有，Linux 安装包、systemd 未提供。新增时门禁：镜像可构建、容器可启动、`/health` 与 `/api/summary` 可访问、真实日志只读扫描通过、数据库重启后保留。

### 1.3 分层架构与接口契约

```text
ingest → pipeline / lexicon → store (SQLite)
                                  ↓
                        aggregate / query
                                  ↓
              CLI --json / MCP stdio / HTTP + SSE
                                  ↓
     macOS shell / Windows shell / Linux & Docker (web) / Magpie / Claude Code / Codex
```

- **单一事实来源**：解析、评分、聚合、查询只在 Python 核心实现；外壳和插件不得复制算法，也不得直接写 SQLite。
- **接口契约**：CLI 子命令 + `--json`；MCP 工具（`rage_summary` 等 7 个）；HTTP API + SSE；Magpie 快照字段；远程 daemon 用 `RAGE_API_URL` + `RAGE_API_TOKEN`，服务端用 `RAGE_TOKEN`。改任一契约必须同步所有消费方和测试。
- **数据契约**：所有形态共用同一个 SQLite schema 和 `RAGE_DB` 覆盖规则；默认路径 macOS `~/Library/Application Support/AIRageMonitor/rage.sqlite`，Windows `%LOCALAPPDATA%\AIRageMonitor\rage.sqlite`，Linux `$XDG_DATA_HOME/AIRageMonitor/rage.sqlite`（未设置时 `~/.local/share/AIRageMonitor/rage.sqlite`）。
- **安全边界**：默认只绑 `127.0.0.1`；Docker 容器内才用 `--host 0.0.0.0` + `RAGE_TOKEN`，宿主端口只发布到 `127.0.0.1`；`runtime.json` 0600；API token；`rage case` / MCP 默认脱敏；无遥测、无上传；可选 embedding 只允许本机 OpenAI 兼容端点。
- **依赖策略**：Python 核心 stdlib-only；Node ≥22；Swift 5.9；Rust 1.94+ / Tauri 2；新依赖先说明理由并得到用户同意。
- **构建门禁**：Python 测试、Magpie Node 测试、macOS `swift build` / `./build_app.sh`；Windows 实机 `cargo tauri build` 是发布前必须补的验证，不通过不能声称支持 Windows；Docker 至少跑 `docker compose config`，daemon 可用时补 `docker compose build` 和容器健康检查。

## 2. 先读什么

| 文件 | 用途 |
|---|---|
| [README.md](README.md) | 安装、命令、评分口径、已知限制 |
| [HANDOFF.md](HANDOFF.md) | 当前状态、真实扫描数字、验证/未验证项、下一步；**跨会话唯一交接文件** |
| [方案.md](方案.md) | 产品与指标设计 |
| [形态方案.md](形态方案.md) | 菜单栏 / 托盘 / Magpie 等交付形态 |
| [design.md](design.md) | 双风格视觉与交互规范（正常模式 + 简洁模式）；HTML 设计稿仍是最终标准 |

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
| Qoder | macOS `~/Library/Application Support/com.qoder.app.stable/main.sqlite` | 只读普通桌面会话的用户输入和可见助手正文；可用 `--qoder-db` 覆盖 |
| DeepSeek Harness | `~/.dsh/sessions/**/session.v4.jsonl.zstd` | 只读 v4 主会话；Zstandard 用 Python 3.14+ 或本机现成解码器，不新增硬依赖 |
| Pi | `~/.pi/agent/sessions/**/*.jsonl`；可用 `--pi-root` 指定目录 | 读最后保存的分支，跳过复制的 fork 上下文和工具/扩展注入；已用公开原生会话本地验证，样本不进入个人库 |
| Gemini CLI | `~/.gemini/tmp/<项目>/chats/session-*.json[l]` | 只读主会话，重放 JSONL 更新/撤回，剔除工具回执和系统/钩子注入；可用 `--gemini-root` 覆盖 |
| OpenCode | `~/.local/share/opencode/opencode.db` 或 `XDG_DATA_HOME` 下的数据目录 | 只读 v1/v2 SQLite，跳过工具、系统、压缩、自动续跑和子会话，避免迁移重复；可用 `--opencode-db` 覆盖 |
| Claude.ai | 导出 ZIP 里的 `conversations.json` | 导出没有逐条模型，归为「未记录（Claude.ai）」 |
| ChatGPT | 导出 ZIP 里的 `conversations.json` | 从 `mapping` + `current_node` 还原当前分支；尚未用真实导出验证 |
| Magpie | 插件 hooks → `POST /api/ingest` | 只收插件安装后的实时轮次；只认 `local` / `magpie-key`，默认跳过子代理，5 分钟去重；历史不回填 |

### 3.3 本机候选（2026-12-12 核对）

路径只对这台 Mac 成立；换机器要重新摸。结论按 3.1 的四条判断。

| 产品 | 本机证据 | 算不算 / 怎么算 |
|---|---|---|
| WorkBuddy | 本机迁移工具列出 `~/.workbuddy/`、`~/.workbuddy-ai/` 下的 `workbuddy.db` 和 `projects/**.jsonl`；本机未找到这两套历史或自定义目录，WorkBuddy Plus 的状态/用量不算对话 | 独立客户端历史待真实样本验证；走 Magpie 时算作 `magpie` |
| 豆包 / DoubaoWork | 独立 App 的 `sdk_storage/common.db` 只有 settings；聊天不在明文表里 | 走 Magpie 时**算作 `magpie`**；独立 App 历史暂不算源 |
| Orca | `orchestration.db`、`agent-session-domain.db`、`agy-sessions/` | **编排壳**；底层 Claude Code / Codex / Antigravity 已覆盖，避免重复计数 |
| T3 Code | 本机未安装，无会话目录 | 规则上算；有本地日志后再评估 |
| 其他已装 harness | Qwen、iFlow、Kiro、Trae、Roo、Continue、Pochi 等目录存在 | 按 3.1 逐个审计；有可读会话才接，不要凭目录名假定有对话 |

### 3.4 新增一个来源

1. 用真实本机会话确认路径和字段，不要凭产品文档猜格式。
2. 在 `src/rage/ingest/<name>.py` 实现 `iter_conversations(root) -> Iterator[Conversation]`，只产出 `Conversation` / `Message`，不要直接写库。
3. 过滤 harness 注入；拿不准的宁可跳过（项目原则：宁可漏，不误报）。
4. 加 fixture（虚构或脱敏）和测试：至少覆盖一条真实用户消息、一条 harness 注入、assistant 缺失 / 存在。
5. 注册：`pipeline._LOCAL_READERS` / `default_local_paths()`、`aggregate.SOURCE_LABELS`，并同步必要的路径覆盖参数和插件来源字段；CLI、MCP 和 HTTP 共用默认来源。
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

- 软件有两套可切换风格，共用同一份数据、指标和功能：**正常模式（默认，整活狂暴版）** 见 [design.md](design.md) 与 [mockups/index.html](mockups/index.html)；**简洁模式** 见 [mockups/simple.html](mockups/simple.html)（Editorial Paper 明色 / Obsidian Telemetry 暗色，含明暗两套主题）。两套都是一等公民，不能只维护一套，也不能把两套的配色、组件、动效混用。
- **严格按照 HTML 设计稿实现，不得偷懒。** 视觉与交互的最终标准是 `mockups/` 里已确认的 HTML：整活版 `mockups/index.html`、简洁版 `mockups/simple.html`、菜单栏 `mockups/menubar.html`、Windows 托盘 `mockups/windows-tray.html`；`design.md` 是规范说明，两者冲突时以 HTML 设计稿为准，拿不准先问用户。
- 布局、间距、字号、颜色、描边、硬投影、SVG 黄豆、动效、交互状态、空/错/加载状态和响应式断点都要对齐设计稿。不得用占位图、通用组件、「差不多就行」或「以后再说」来简化；做不到的部分要停下来说明原因和替代方案，不能静默省略。
- 实现完成后逐块对照 HTML 设计稿检查，并附实际页面截图；改动涉及共用组件或数据展示时，正常模式和简洁模式都要分别对照、分别截图，只验收一种不算完成。
- 两套报告页都必须保留可见的「设置」入口：界面风格切换 + 自定义词库编辑；风格切换与词库读写共用同一套 API，不能只在一套页面里做。
- 改 `mockups/menubar.html` 后要跑 `python3 tools/build_web.py`，重新生成 `src/rage/web/compact.html`。
- 桌面形态与技术栈见 §1.2：macOS 用 Swift / AppKit + WKWebView；Windows 用 Tauri 2 + WebView2。不要擅自更换；换栈要先给方案并等用户确认。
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
| `magpie-plugin/` | Magpie 页面、`rage_*` 工具、实时 hooks、Docker 远程 daemon 配置 |
| `deploy/docker/` | Dockerfile、compose、`.env.example`、容器部署说明 |
| `mockups/` | 视觉样稿；虚构数据 |
| `tools/` | `build_web.py`、托盘图标、开发服务脚本 |

## 6. 常用命令

以下命令默认在仓库根执行；进入子目录的命令用子 shell，避免改变当前目录。

```bash
# 语法检查 + 全量 Python 测试
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Magpie 插件测试
(cd magpie-plugin && npm test)

# 开发库扫描 / 报告（未安装时用 PYTHONPATH=src python3 -m rage）
PYTHONPATH=src python3 -m rage scan --db .data/rage.sqlite --reset --claude-ai <导出 conversations.json>
PYTHONPATH=src python3 -m rage stats --db .data/rage.sqlite --all

# 本地面板（token 在 runtime.json）
PYTHONPATH=src python3 -m rage serve --db .data/rage.sqlite

# macOS 壳
(cd apps/macos && swift build)

# Docker 核心 + Web（先编辑 deploy/docker/.env 的 RAGE_TOKEN）
(cd deploy/docker && cp -n .env.example .env)
(cd deploy/docker && docker compose up --build -d)

# Magpie / Claude Code / Codex 接入
magpie plugin add "/Users/mercury/AI Rage Monitor/magpie-plugin"
claude --plugin-dir "/Users/mercury/AI Rage Monitor/integrations/claude-code"
mkdir -p ~/.codex/skills
cp -R "/Users/mercury/AI Rage Monitor/integrations/codex/rage-monitor" ~/.codex/skills/
codex mcp add rage -- rage-mcp
```

Windows 壳在 Windows PowerShell 的仓库根执行：

```powershell
cd apps\windows
cargo tauri build
```

- Python 3.11+，核心无第三方运行时依赖；新依赖需要充分理由和用户同意。
- Node 22+，Magpie 插件测试用 `node --test`。
- macOS 13+ / Swift 5.9；Windows 10/11 x64 / Rust 1.94+ / Tauri CLI 2 / WebView2；平台工具链不满足时先补环境，不改技术栈。
- Docker 用 `deploy/docker/` 的 Dockerfile / compose；端口只发布到 `127.0.0.1`，容器内 `--host 0.0.0.0` 必须配 `RAGE_TOKEN`。本机 Docker daemon 未运行时只能校验 compose 配置，镜像构建另验证。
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

- **本机更新必须同时覆盖 macOS 应用和 Magpie 插件。** 用户说「更新」「重新更新电脑里的应用」等，除非明确限定范围，都要重新构建并替换本机安装的 RageMonitor.app，同时在仓库根运行 `node magpie-plugin/build-page.mjs` 同步「破防档案」两套页面和资源，保留私密快照 `page/data.js`。核验应用启动、本地服务、插件启用状态及页面加载，分别汇报；不能只更新其中一端。不要顺带更新其他插件或发布。

- 跑过与本任务相关的测试，并在汇报里给出实际结果；没跑就说没跑。
- 设计实现要逐块对照 HTML 设计稿（布局、间距、字号、颜色、描边、投影、动效、交互、响应式），并附实际截图；涉及共用界面时，正常模式和简洁模式都要验收，没对照不算完成。
- 逐项对照用户的要求或已确认的计划，说明调整和原因。
- 明确列出仍未验证的项：Windows 实机编译、macOS 原生交互、Docker 镜像构建 / 容器实跑、真实 Magpie 侧栏视觉、真实嵌入索引等。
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
- `rage serve` 默认绑 `127.0.0.1`；Docker 用 `--host 0.0.0.0` + `RAGE_TOKEN`，宿主端口只发布到 `127.0.0.1`，不要把 API 暴露到公网。
- Magpie 插件默认走本机 `runtime.json` + `127.0.0.1`；Magpie 装在 Docker 里时设置 `RAGE_API_URL` + `RAGE_API_TOKEN`（同 sidecar / 宿主 daemon），不能只挂载 `runtime.json`——容器里的 127.0.0.1 不是宿主。
