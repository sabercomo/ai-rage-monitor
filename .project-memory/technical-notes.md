# 技术沉淀

## 架构与数据流

- 单一 Python 核心：`src/rage/`。数据流：
  `ingest/` 解析 → `pipeline.py` 过滤 / 评分 → `store.py` SQLite → `aggregate.py` / `query.py` → CLI / MCP / HTTP → 外壳与插件。
- 入口：`rage = rage.cli:main`、`rage-mcp = rage.mcp_server:main`（`pyproject.toml`，版本 0.1.0，Python ≥3.11，运行时无第三方依赖）。
- 评分：六类信号加权，`score = 1 - exp(-Σw / 2.5)`；`score >= 0.5` 记为事件；词库 0.3，评分版本 0.3。
- 数据库：macOS 默认 `~/Library/Application Support/AIRageMonitor/rage.sqlite`；`RAGE_DB` / `--db` 可覆盖；Linux 用 `$XDG_DATA_HOME/AIRageMonitor/rage.sqlite`。
- 本地服务：`rage serve` 默认 `127.0.0.1` 随机端口，写 `runtime.json`（0600，含 host / port / token）；API / SSE 要 token（query 或 `X-Rage-Token`），页面 HTML 可无 token 打开但 API 会 401。
- 外壳发现进程：读 `runtime.json` → `/health`；没有健康实例就拉起 `rage serve`。macOS 依次找 App 包内 `rage`、`~/.local/bin`、Homebrew、`/usr/local/bin`，最后回退到源码目录 + `python3 -m rage serve`。
- Magpie 插件：页面只读 `page/data.js` 快照；tools 通过 `daemon.mjs` 调本地 HTTP；hooks 走 async `onResponse` POST `/api/ingest`。Docker 部署用 `RAGE_API_URL`（只写到 origin）+ `RAGE_API_TOKEN` 指向 sidecar / 宿主 daemon，跳过 `runtime.json` 与本地拉起。

## 可复用命令与流程

```bash
cd "/Users/mercury/AI Rage Monitor"

# 语法 + 全量 Python 测试
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v

# Magpie 插件测试
(cd magpie-plugin && npm test)

# 真实统计（只读默认库）
PYTHONPATH=src python3 -m rage stats --all
PYTHONPATH=src python3 -m rage stats --all --source magpie --json

# 本地扫描 / 报告
PYTHONPATH=src python3 -m rage scan --db .data/rage.sqlite --reset
PYTHONPATH=src python3 -m rage serve --db .data/rage.sqlite   # token 在 runtime.json

# 生成 compact 模板（改 mockups/menubar.html 后必须跑）
python3 tools/build_web.py

# macOS 壳
(cd apps/macos && swift build)
(cd apps/macos && ./build_app.sh)

# Docker（先复制 .env.example，填 RAGE_TOKEN）
(cd deploy/docker && cp -n .env.example .env)
(cd deploy/docker && docker compose up --build -d)
```

- 未安装时用 `PYTHONPATH=src python3 -m rage ...`；`pip install -e .` 后可直接用 `rage` / `rage-mcp`。
- 提交前看 `git status`，只显式暂存本任务路径；不要用 `git add -A` / `git add .`。

## Bug、原因与修复

- **Magpie 页面「此页面已停止工作 / 页面没有响应」**：页面没有加载 `_magpie/bridge.js` 或没有 `await magpie.ready`，Magpie 10 秒内收不到 hello。修复：页面加载 bridge 并等待 ready；清单里保留 `magpie-page` 关键字。
- **Magpie 实时 hook 不生效**：同步 gateway middleware 没有 `fetch` / timers。修复：实时路径改 async hooks，真正的写入在 `onResponse`；`onRequest` 只做直通（Magpie 强制要求导出）。
- **Magpie hooks 误收工具续轮 / harness 注入**：只处理「请求最后一条就是人类 user 文本」的一轮；tool_result、`<severity>`、`<tools-used-before-summary>`、`<transcript>`、`Thinking`、文件更新回执等跳过。5 分钟去重，只认 `local` / `magpie-key`，默认跳过 subagent。
- **跨容器访问 daemon 失败**：容器里的 `127.0.0.1` 不是宿主。修复：`RAGE_API_URL`（只写到 origin）+ `RAGE_API_TOKEN`；服务端用 `RAGE_TOKEN`；能同网络 sidecar 就不用宿主 `0.0.0.0`。
- **误报修正（词库 0.3）**：`靠` / `滚` 不再匹配「可靠」「回滚」「主要靠」「滚动」；`计算了` / `积累了` / `预算` 不再命中「算了」；`第一遍写进去` 不算复读；`不是这个子域名` / `按要求生成` 不算返工；专名（司马光、曹操等）排除。创意写作、粘贴文档、引用词表有整条跳过策略。
- **Codex 附件头 / 图片标签污染**：`# Files mentioned by the user: … ## My request:` 被剥掉，`<image>` 清洗。
- **Claude Code agent 间提示被当用户消息**：auto-mode 提示、`Background (from the session…)`、`Task (from the session…)` 等跳过。
- **compact.html 与样稿不一致**：`src/rage/web/compact.html` 是生成产物，必须用 `tools/build_web.py` 从 `mockups/menubar.html` 重新生成，不要手改产物。

## 验证方法

- Python：`compileall` + `unittest discover`；当前 77 tests（含五来源 fixture、评分回归、MCP、ingest 去重、bigram / embedding、用户词库、`venting`）。
- Node / Magpie：`npm test`，当前 12 tests（远程 daemon 配置、请求形状、工具续轮 / harness / 内部块过滤、`turnFrom`、快照字段）。
- 真实数据：`rage stats --all` 核对会话 / 消息 / 事件 / 来源 / 模型榜 / 转移率；模型对比必须带 `n` 与 95% 区间，n 小不排第一。
- 报告页：在真实 DB 上跑 `rage serve`，从 `runtime.json` 取 token，用 Chrome / Playwright 看桌面 1440px 与手机 390px；检查无 console error、无外网请求、无横向溢出；整活版与简洁版分别验收。
- macOS：`swift build` + `./build_app.sh` + 启动后请求 `/api/summary`；原生交互需另做真机回归。
- Docker：至少 `docker compose config`；daemon 可用时补 `docker compose build`、容器 `/health`、`/api/summary`、只读挂载与重启后数据保留。

## 环境与兼容性

- 本机：macOS（Darwin 24.6.0），Python 3.11+（系统 `python3`），Node ≥22，Swift 5.9（macOS 13+）。
- Windows 壳：Rust 2021 + Tauri 2 + WebView2，Rust 1.94+，MSVC Build Tools，Tauri CLI 2；**尚未在 Windows 编译**。
- 本机 Docker daemon 未运行，镜像构建 / 容器实跑未验证。
- Magpie 插件装在 `/Users/mercury/AI Rage Monitor/magpie-plugin`，`magpie plugin list` 显示 on。
- `runtime.json` 与 `page/data.js` 是本机运行时文件；后者已 gitignore。
- 许可：本项目 MIT；TokenMonitor GPL-3.0 只学架构，不抄业务代码；pane 许可未声明，不抄。
