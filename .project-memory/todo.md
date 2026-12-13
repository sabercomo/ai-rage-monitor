# 代办事项

## 现在

- [ ] 用户确认交接范围与下一步优先级：Windows 实机、macOS 原生回归、双报告签收、先提交现有改动，四选一或排序
- [ ] 决定是否提交当前工作树改动（需用户明确同意；只显式暂存相关路径，禁止 `git add -A` / `git add .`）

## 下一步

- [ ] Windows 实机 `cargo tauri build` + 运行，按 Tauri 2 最新 API / 配置修兼容问题
- [ ] macOS 原生交互回归：popover 位置、NSPanel 跨 Space、登录启动、状态栏图标在深浅色菜单栏的可见性
- [ ] 两套报告页逐屏视觉签收（整活版 + 简洁版，桌面与手机断点）
- [ ] `rage label` 校准模式；把 top case 里的私人吐槽与对 AI 的不满分开
- [ ] 接真实本地 embedding（Ollama / Magpie `/v1/embeddings`），不使用云端
- [ ] 打包：macOS 签名 / 公证 / Homebrew；Windows Authenticode + NSIS/MSI + WebView2；Python sidecar

## 稍后

- [ ] Qoder parser：`~/Library/Application Support/com.qoder.app.stable/main.sqlite` 的 `chat_sessions` / `chat_session_messages`
- [ ] DeepSeek Harness 会话：`~/.dsh/sessions/**/session.v4.jsonl.zstd`，需要 zstd 解码方案，保持核心 stdlib-only
- [ ] 用真实导出验证 ChatGPT parser；Claude.ai 导出没有逐条模型
- [ ] Antigravity 若以后暴露 assistant 正文，再补「AI 防御后的下一轮」
- [ ] Docker 镜像构建 / 容器实跑（daemon 可用时），验证 `/health`、`/api/summary`、只读挂载与重启后数据保留
- [ ] 其他已装 harness 按 AGENTS 3.1 审计：Gemini CLI、Qwen、iFlow、Kiro、Trae、Roo、Continue、Pochi

## 阻塞

- [ ] Windows 实机验证 — 阻塞原因：本机没有 Windows / Rust / Tauri 工具链
- [ ] Docker 构建与实跑 — 阻塞原因：本机 Docker daemon 未运行
- [ ] 真实本地 embedding 检索 — 阻塞原因：尚未确定 / 启动本地 OpenAI 兼容端点

## 已完成

- [x] 词库 0.3 与 `venting` 只读标记 — 完成日期：2026-12-12；验证：真实库只读回放零差异，77 tests OK
- [x] 双风格报告页 + 设置 UI + 用户词库 + `/api/rescore` — 完成日期：2026-12-12；验证：真实 DB 的 Chrome / Playwright 桌面与手机
- [x] Magpie 插件页面 / 工具 / hooks + 远程 daemon 配置 — 完成日期：2026-12-12；验证：Node 12 tests、本机 Magpie 已装并 on、真实网关 ingest
- [x] macOS 壳构建与启动 — 完成日期：2026-12-12；验证：`swift build`、`./build_app.sh`、请求 `/api/summary`
- [x] Dockerfile / compose / 文档 — 完成日期：2026-12-12；验证：compose 配置检查，镜像未构建
