# 项目交接

- 更新时间：2026-12-12 23:03 CST
- 当前阶段：P0 完成，进入验收与跨平台打包
- 一句话状态：核心、双风格报告页、MCP、Claude Code / Codex / Antigravity、macOS 壳、Magpie 插件与 hooks 已可用；Windows 未编译、macOS 原生 UI 未回归、Docker 未实跑；工作树有未提交改动。

## 目标

本地优先的中文「AI 破防」分析器：读本机 agent 会话与 Magpie 实时轮次，用规则词库给用户消息打分，回答「在哪儿被 AI 气到、哪个模型最容易让人返工、当时发生了什么」。指标是个人「破防指数」，不是跨用户排行榜。

## 已完成

- Python 核心：五来源解析、评分管线、SQLite、聚合查询、词库 0.3、用户词库叠加、`venting` 只读标记。
- CLI / MCP（7 工具）/ `rage serve`（HTTP + SSE + token）。
- 整活版与简洁版报告页、compact 面板、设置弹窗（风格切换、词库编辑、保存并重算）。
- Claude Code 插件、Codex skill、Magpie 插件（页面、5 工具、async hooks）已装并 on。
- macOS Swift 壳已构建启动；Windows Tauri 壳已写未编译。
- 测试：Python 77、Node 12，2026-12-12 23:03 复跑全绿。

## 正在进行

- 本次只做存档，没有正在进行的代码改动；工作树里是上一轮完成的未提交改动。

## 下一步操作

1. 先读 `HANDOFF.md`（项目唯一跨会话交接文件），再读本目录 `state.md`、`todo.md`、`cautions.md`。
2. 问用户选择优先级：Windows 实机验证 / macOS 原生回归 / 双报告真人签收 / 先提交现有改动。
3. 按 `HANDOFF.md` 第 6 节「未验证/待办」推进，优先 Windows 实机 `cargo tauri build`、macOS 原生交互、双报告签收、真实本地 embedding。
4. 任何提交、打 tag、发布、回 GitHub issue 都要用户明确同意；只显式暂存本任务路径。

## 必读文件

- `HANDOFF.md`：当前状态、真实数字、验证 / 未验证项。
- `AGENTS.md` / `CLAUDE.md`：六条红线、架构契约、命令。
- `方案.md`、`形态方案.md`：产品与交付形态设计。
- `design.md` + `mockups/`：视觉规范与最终 HTML 设计稿。
- `README.md`：安装、命令、评分口径、已知限制。

## 关键决策

- 两套视觉风格都是一等公民，HTML 样稿为最终标准。
- macOS 用 Swift / AppKit + WKWebView；Windows 用 Tauri 2 + WebView2。
- Python 核心是唯一事实来源；外壳不复制算法、不直接写 SQLite。
- 本地优先：无网络、无遥测、无云端依赖。
- 精度「宁可漏，不误报」；用 `rage label` 校准，不放宽全局词表。
- `venting` 只留在数据层，不接入报告页徽标。

## 风险与注意

- 不要提交 `.data/`、`*.sqlite*`、`artifacts/`、`page/data.js`、`dist/`；截图可能含真实对话。
- 不要提交、发布或回 issue 而未获用户同意。
- Windows、macOS 原生 UI、Docker、真实 embedding、双报告人工签收均未验证。
- 真实统计：459 会话 / 3,516 用户消息 / 188 事件 / 5.3 每百条；模型榜必须带 n 与 95% 区间。
- `src/rage/web/compact.html` 是生成产物；改 `mockups/menubar.html` 后跑 `tools/build_web.py`。

## 启动提示

下一位执行者首先应：读 `HANDOFF.md` 和本目录 `state.md`，跑一遍 `python3 -m compileall -q src tests` + `PYTHONPATH=src python3 -m unittest discover -s tests` + `(cd magpie-plugin && npm test)`，确认工作树未变，再向用户确认下一步优先级。
