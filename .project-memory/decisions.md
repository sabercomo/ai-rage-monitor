# 决策记录

## 2026-12-12 — `venting` 只读标记留在数据层，不接入报告页

- 决策：新增 `venting` flag 识别「向 AI 吐槽第三方」，只写 flags，不改 score / is_event；报告页徽标样稿已出，但不接入。
- 理由：用户 2026-12-12 决定不让该标记进入报告界面；先保留可验证的数据层能力。
- 影响：`rage case` / `rage explain` 显示「标记：第三方吐槽」；评分、事件判定不变；后续要做 `rage label` 再校准。
- 依据：HANDOFF 第 4 节；`mockups/venting-badge.html`。
- 可逆性：可逆（接入 UI 只需消费 flags）。

## 既有 — 产品指标叫「破防指数」，不做跨用户排行榜

- 决策：只做个人本地情绪档案与摩擦分析，不做用户之间的排名。
- 理由：产品定位是本地优先的个人复盘工具，不是社交榜单。
- 影响：所有统计围绕个人历史基线、百分位和样本周。
- 依据：`方案.md`、README。
- 可逆性：部分可逆（改定位会影响全部页面与文档）。

## 既有 — 两套视觉风格都是一等公民，HTML 样稿为最终标准

- 决策：整活版（默认）与简洁版共用同一份数据、指标和功能；实现必须逐块对照 `mockups/` 的 HTML，不以 `design.md` 的说明替代样稿。
- 理由：用户已确认两套设计；两套不能混用配色 / 组件 / 动效，也不能只维护一套。
- 影响：任何共用组件或数据展示改动都要分别对照、分别截图验收。
- 依据：`AGENTS.md` §4.3、`design.md`、`mockups/index.html`、`mockups/simple.html`。
- 可逆性：难以逆转（涉及全部前端资产与验收流程）。

## 既有 — macOS 用 Swift / AppKit + WKWebView，Windows 用 Tauri 2 + WebView2

- 决策：保持两套原生壳，不更换技术栈；换栈需先给方案并等用户确认。
- 理由：用户已确认；两套壳都只做进程 / 窗口 / 托盘 / 协议适配，不复制核心逻辑。
- 影响：macOS 用 SwiftPM 构建；Windows 发布前必须补实机 `cargo tauri build` 验证。
- 依据：HANDOFF、`AGENTS.md` §1.2、`apps/macos`、`apps/windows`。
- 可逆性：部分可逆（换栈成本高）。

## 既有 — Python 核心是唯一事实来源，外壳不写 SQLite

- 决策：解析、评分、聚合、查询只在 `src/rage/` 实现；外壳、插件通过 CLI / MCP / HTTP 访问，不直接写库，也不复制算法。
- 理由：多形态共用同一套指标与数据契约，避免口径分叉。
- 影响：改任一契约必须同步所有消费方和测试。
- 依据：`AGENTS.md` §1.3。
- 可逆性：难以逆转。

## 既有 — 本地优先与隐私边界

- 决策：只读本机文件、只写本机 SQLite；不新增网络请求、遥测、上传或云端依赖；可选 embedding 只允许本机 OpenAI 兼容端点。
- 理由：项目核心承诺是原文与统计留在本机。
- 影响：Docker 只做部署包装；Magpie 页面断网；`rage serve` 默认只绑 `127.0.0.1`。
- 依据：`AGENTS.md` 六条红线与 §1.3。
- 可逆性：难以逆转（属于产品承诺）。

## 既有 — Linux / Docker 复用 Web UI，不另起技术栈

- 决策：Linux 无桌面壳，使用 CLI 或 `rage serve` + 浏览器；Docker 只是 Python 核心 + 页面资产的部署包装。
- 理由：避免重复实现评分、查询与存储。
- 影响：Docker 容器内用 `--host 0.0.0.0` 时必须配 `RAGE_TOKEN`，宿主端口只发布到 `127.0.0.1`。
- 依据：`AGENTS.md` §1.2.7、`deploy/docker/`。
- 可逆性：可逆。

## 既有 — Magpie 页面断网只读快照，实时数据走 async hooks

- 决策：侧栏「破防档案」只读 `page/data.js`，不联网；实时 ingest 走 Bun async hooks 的 `onResponse`，`onRequest` 只做直通。
- 理由：Magpie 页面是断网沙箱；同步 gateway middleware 没有 `fetch`。
- 影响：页面必须加载 `_magpie/bridge.js` 并 `await magpie.ready`，否则 10 秒后显示「页面没有响应」。
- 依据：HANDOFF §5.6、`magpie-plugin/`。
- 可逆性：可逆（受 Magpie API 限制）。

## 既有 — 精度策略「宁可漏，不误报」

- 决策：不为提高召回放宽全局词表；误报修正优先；后续用 `rage label` 做标注校准。
- 理由：关键词规则不理解反讽与压抑抱怨，放宽全局词表会污染真实事件。
- 影响：长消息、粘贴文档、创意写作、引用词表都有整条跳过策略，不要随手删。
- 依据：`AGENTS.md` §4.2、HANDOFF §4。
- 可逆性：部分可逆（需评分回归与真实扫描前后对比）。

## 既有 — 未经用户明确同意不提交、不发布

- 决策：不 commit、不打 tag、不 push、不发布、不回 GitHub issue，除非用户明确要求；提交时只显式暂存本任务路径。
- 理由：用户明确要求；工作树可能同时有其他会话的改动。
- 影响：本轮存档未提交任何文件。
- 依据：`AGENTS.md` 红线 4、§4.4；用户全局规则。
- 可逆性：可逆（等用户授权）。
