# 项目状态

- 最后更新：2026-12-12 23:03 CST
- 项目名称：AI Rage Monitor（AI 破防报告）
- 项目根目录：/Users/mercury/AI Rage Monitor
- 当前阶段：P0 完成；核心、双风格报告页、MCP、Claude Code / Codex / Antigravity 接入、macOS 菜单栏壳、Magpie 插件与实时 hooks 已可用；进入待验收与跨平台打包阶段。

## 项目目标

本地优先的中文「AI 破防」分析器：读取 Claude Code、Codex、Antigravity、Claude.ai、ChatGPT 的本地会话，以及经本机 Magpie 网关的实时轮次，用规则词库给用户消息打分，回答「在哪儿被 AI 气到、哪个模型最容易让人返工、当时发生了什么」。指标叫「破防指数」，不是跨用户排行榜。

## 当前任务

2026-12-12 23:03：为交接给 GPT 建立项目存档。本轮未改业务代码。工作树里已有上一轮完成的 `venting` 只读标记、报告设置 UI、用户词库、Docker 部署文件等未提交改动。

## 当前状态

- Git：`main`，最近提交 `550cd74 Add report settings UI and safe rescore`；工作树有 20 个已修改文件和多组未跟踪文件（`CLAUDE.md`、`design.md`、`deploy/`、`tests/test_serve.py`、`mockups/venting-badge.html`、`.dockerignore`、`.project-memory/`），均未提交。
- 真实库（默认路径 `~/Library/Application Support/AIRageMonitor/rage.sqlite`）：459 会话 / 3,516 用户消息 / 188 事件 / 5.3 每百条；来源为 Claude Code、Codex、Claude.ai、Antigravity、Magpie。
- 测试：Python 77 tests OK，Magpie Node 12 tests OK（2026-12-12 23:03 复跑）。
- 两个报告风格（整活版默认、简洁版）读同一份 `/api/summary`；设置弹窗可切换风格、编辑用户词库、保存并重算。
- `rage serve` 默认绑 `127.0.0.1` + token；macOS 壳已构建启动；Windows 壳未在 Windows 编译；Docker 镜像未构建实跑。

## 已完成并核实

- Python 核心：五个来源解析器（Claude Code、Codex、Antigravity、Claude.ai、ChatGPT）、评分管线、SQLite、聚合、查询、词库 0.3 + 用户词库叠加、`venting` 只读标记。
- CLI / MCP / HTTP：`rage` 子命令、`rage-mcp` 7 个工具、`rage serve` API + SSE、`/api/lexicon`、`/api/rescore`、`/api/ingest`。
- 报告页：整活版 `/report`、简洁版 `/report?style=simple`、compact `/compact`；真实数据下做过 Chrome / Playwright 桌面与手机验证（尚未由用户逐屏签收）。
- 接入：Claude Code 插件、Codex skill、Magpie 插件（页面、5 个工具、async hooks）已装进本机 Magpie 并 on。
- macOS：`swift build` 通过，`./build_app.sh` 产出 `dist/RageMonitor.app`，启动并请求 `/api/summary` 成功。
- 测试：本次存档复跑 77 + 12 全绿；真实 `rage stats --all` 读数已更新到 HANDOFF。

## 关键文件与组件

- `src/rage/`：唯一业务核心（ingest → pipeline / lexicon → store → aggregate / query → CLI / MCP / HTTP）。
- `src/rage/web/`：部署用页面；`compact.html` 由 `tools/build_web.py` 从 `mockups/menubar.html` 生成。
- `mockups/`：视觉设计源（`index.html` 整活版、`simple.html` 简洁版、`menubar.html`、`windows-tray.html`、`venting-badge.html`）；数据全部虚构。
- `apps/macos/`：Swift / AppKit + WKWebView 菜单栏壳。
- `apps/windows/`：Tauri 2 + WebView2 托盘壳（未编译）。
- `magpie-plugin/`：Magpie 页面 / 工具 / hooks；`page/data.js` 为运行时私密快照，已 gitignore。
- `deploy/docker/`：Dockerfile、compose、`.env.example`、README（未构建实跑）。
- `HANDOFF.md`：项目自己的唯一跨会话交接文件，当前状态与真实数字以此为准。
- `AGENTS.md` / `CLAUDE.md`：代理工作规范与六条红线。

## 阻塞与未决问题

- Windows 实机编译与运行未验证（本机无 Windows / Rust 工具链）。
- macOS 原生交互未完整回归（popover 位置、NSPanel 跨 Space、登录启动、菜单栏图标深浅色）。
- 两套报告页尚未由用户逐屏视觉签收。
- Docker daemon 未运行，镜像构建 / 容器实跑未验证。
- 真实本地 embedding 端点未接入，向量检索只用 stub 验证过。
- Antigravity 只持久化用户侧，assistant 正文不可得，该来源的转移率不覆盖。
- `rage label` 校准模式未实现；私人吐槽与对 AI 的不满仍混在 top case。
- 当前工作树未提交；是否提交、如何分组需用户明确同意。

## 下一步

1. 先读 `HANDOFF.md` 与 `.project-memory/handover.md`，确认接手范围。
2. 需要用户决定：先做 Windows 实机验证、macOS 原生回归、双报告真人签收，还是先提交现有改动。
3. 按优先级推进 HANDOFF 第 6 节「未验证/待办」列表。
