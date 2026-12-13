# 注意事项

## 用户明确要求

- **六条红线**（`AGENTS.md`）：
  1. 本地优先：只读本机文件、只写本机 SQLite；不新增网络请求、遥测、上传或云端依赖。
  2. 真实数据：界面和报告只显示 SQLite 真实值；`mockups/` 里的分数和 `+41%` 都是虚构，不得当成结论。
  3. 先样稿后实施：任何设计 / 布局 / 视觉 / 交互改动，先给可查看样稿；用户明确同意后才改源码，并按确认的 HTML 设计稿逐项实现。
  4. 未经同意不发布：不 commit、不打 tag、不 push、不发布、不回 GitHub issue，除非用户明确要求。
  5. 覆盖所有本地 agent：按 `AGENTS.md` 第 3 节四条标准判断，有可读会话就接入。
  6. 500k 交接：上下文到约 500k tokens 时，先原地更新 `HANDOFF.md`，再开新会话。
- 提交时只显式暂存本任务路径，禁止 `git add -A` / `git add .`。
- 工作树可能同时有其他会话的改动；不要回滚或覆盖不属于本任务的修改。
- 设计实现完成后要逐块对照 HTML 设计稿并附实际截图；共用界面改动时，整活版与简洁版都要分别验收。
- 用户说「更新存档」时，更新项目交接记录并完成校验；本项目使用 `.project-memory/` 作为存档，`HANDOFF.md` 仍是项目自己的唯一跨会话交接文件。

## 已知陷阱

- `src/rage/web/compact.html` 是 `tools/build_web.py` 从 `mockups/menubar.html` 生成的；改样稿后必须重跑，不要手改产物。
- Magpie 页面是断网沙箱，只读 `page/data.js`；页面必须加载 `_magpie/bridge.js` 并 `await magpie.ready`，否则 10 秒后「页面没有响应」。
- Magpie 同步 gateway middleware 没有 `fetch`；实时数据必须走 async hooks，写入在 `onResponse`。
- `rage serve` 默认只绑 `127.0.0.1`；Docker 容器内才用 `--host 0.0.0.0` + `RAGE_TOKEN`，宿主端口只发布到 `127.0.0.1`，不要把 API 暴露到公网。
- Magpie 装在 Docker 里时，容器里的 `127.0.0.1` 不是宿主；必须设置 `RAGE_API_URL` + `RAGE_API_TOKEN`，不能只挂载 `runtime.json`。
- Claude.ai 导出没有逐条模型；ChatGPT parser 尚未用真实导出验证。
- Antigravity 只有用户侧文本可靠，assistant 回复不完整；不要拿它算「AI 防御后的下一轮」。
- 关键词规则不懂反讽和压抑的抱怨；不要用放宽全局词表来补，应做 `rage label` 校准。
- 模型对比必须带样本量 `n` 和 95% 区间；n 小不能排第一。
- 长消息、粘贴文档、创意写作、引用词表的过滤规则是有意为之，不要随手删。
- `venting` 是只读标记，不改 score / is_event；按用户决定不接入报告页徽标。

## 禁止或高风险操作

- 不提交 `.data/`、`*.sqlite*`、`artifacts/`、`magpie-plugin/page/data.js`、`dist/`、构建产物。
- `artifacts/` 里的截图可能含真实对话，只作本地验证，不提交、不外发。
- 不把真实对话原文粘进 commit、PR、issue、回复或存档。
- 不新增第三方运行时依赖（Python 核心保持 stdlib-only；Node ≥22）；新依赖需先说明理由并得到用户同意。
- 不把真实日志、数据库或运行时 token 上传到任何外部服务。
- 不保存密码、API key、访问令牌、私钥、Cookie、恢复码；只记录 `[REDACTED]` 和配置位置（`deploy/docker/.env` 已 gitignore）。
- 未经用户同意不改技术栈（macOS Swift、Windows Tauri 2、Linux/Docker 复用 Web）。

## 待核实事实

- Windows 实机编译与运行：未验证（本机无 Windows / Rust 工具链）。
- macOS 原生交互：popover 位置、NSPanel 跨 Space、登录启动、状态栏图标深浅色可见性未完整回归。
- 两套报告页：自动截图与交互验证已过，但尚未由用户逐屏视觉签收。
- Docker：Dockerfile / compose 已有，本机 daemon 未运行，镜像构建与容器实跑未验证。
- 真实本地 embedding：只用 stub 端点验证过索引与检索；Ollama / Magpie `/v1/embeddings` 未接。
- ChatGPT parser：尚无真实导出验证。
- Antigravity assistant 正文：当前格式不可得。
- 当前真实统计是 2026-12-12 23:03 的 `stats` 读数，不是重新 `--reset` 扫描；与当天早些时候的 reset 扫描之间，本机日志和 Magpie 实时轮次又写入了新数据。

## 隐私与凭据

- 默认库和 `runtime.json` 都在本机；`runtime.json` 权限 0600，含 API token，不要读出或写入任何文档。
- `rage case` 与 MCP 默认脱敏（邮箱、电话、链接、本地路径）；`raw=true` 才返回原文。
- 测试 fixture 用虚构或脱敏数据，测试不访问网络。
- 发现凭据时只记录 `[REDACTED]` 及配置位置，不记录值。
