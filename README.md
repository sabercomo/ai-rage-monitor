<p align="center">
  <img src="./assets/icon.png" width="88" height="88" alt="AI Rage Monitor" />
</p>

<h1 align="center">AI Rage Monitor</h1>

<p align="center">
  <strong>AI 经常把你气到？</strong><br />
  平台算你用了多少 token，这里算 AI 耗了你多少耐心。
</p>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="./assets/preview.png" />
    <img src="./assets/preview.gif" width="100%" alt="用演示数据从简洁版切到整活版，点黄豆拍桌，再给案发现场的对话打码" />
  </picture>
</p>

---

### 你的耐心都花哪儿了？

AI Rage Monitor 在本机分析中文 AI 对话，找出你反复纠正、质疑和要求返工的那几轮。基础分析无需 API Key，也不用下载模型。

- **破防趋势**：「我平时真不这样。」选好日期和来源，跟自己的历史记录对个口供。
- **模型气人榜**：谁最擅长把「辛苦你了」聊成「你先别动」？按每百条用户消息里的破防次数比较，同时列出样本量和 95% Wilson 置信区间。
- **案发现场**：「只改个颜色。」「好的，已重构整个项目。」用 7×24 热力图查作案时间，翻上下文查作案手法。
- **双风格与小组件**：简洁版看报告，整活版点黄豆拍桌，小组件可以固定在桌面。拍桌单独计数，不影响指数，放心拍。
- **自定义词库**：「垃圾回收」是技术术语。可以添加词条、正则和排除规则，调整权重则用命令行指定完整词库。

支持 Claude Code、Codex、Antigravity、Qoder、DeepSeek Harness、Pi、Gemini CLI、OpenCode 的本地日志，Claude.ai、ChatGPT 的导出文件，以及 Magpie 网关启用插件后的新对话。

[软件截图](#软件截图) · [快速开始](#快速开始) · [计分原理](#计分原理) · [技术栈与架构](#技术栈与架构) · [隐私与边界](#隐私与边界)

### 软件截图

两张长图展示同一份本机统计数据，对话原文已打码。点击图片查看原图。

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>整活版 · 浅色</strong><br><br>
      <a href="./assets/report-fun.png"><img src="./assets/report-fun.png" width="100%" alt="整活版 · 浅色完整报告长图"></a>
    </td>
    <td width="50%" valign="top">
      <strong>简洁版 · 深色</strong><br><br>
      <a href="./assets/report-simple.png"><img src="./assets/report-simple.png" width="100%" alt="简洁版 · 深色完整报告长图"></a>
    </td>
  </tr>
</table>

### 快速开始

需要 Python 3.11+。以下命令适用于 macOS / Linux，已在仓库目录中可跳过前两行。

```bash
git clone https://github.com/sabercomo/ai-rage-monitor.git
cd ai-rage-monitor
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
rage scan
rage serve --open
```

`rage scan` 会寻找已适配的本地日志，缺失的路径自动跳过。DeepSeek Harness 的压缩日志需要[本机 Zstandard 解码器](docs/guide.md#数据来源)。不想读取自己的对话？安装后先用[仓库样例试跑](docs/guide.md#快速开始)。

## 计分原理

### 一句「重写」就算破防吗？

**只给用户消息打分。** 解析器先过滤系统提示、工具回执等内容，再关联上一条用户输入和上一轮 AI 回复。程序识别爆粗、返工、失望、质疑、重复和标点六类信号，按权重算出 0 到 1 的分数。这个分数表示信号有多强，不是你生气的概率。

下面三句话分别用内置词库单独试算：

| 你发的消息 | 分数 | 算一次破防吗？ |
| --- | ---: | --- |
| 请重写一下。 | 0.00 | 不算，只是请 AI 改稿。 |
| ？？？？ | 0.55 | 不算，只有轻度质疑。 |
| 你又改错了，重写！！！ | 0.80 | 算。返工（权重 3）加标点强调（权重 1），只记一次。 |

**达到 0.5 只是门槛。** 规则还会排除普通请求、针对第三方的吐槽等情况。对于有纠错迹象、规则却难以判定的消息，还可以配置本地模型复核。

**这笔账算在谁头上？** 优先归给上一轮回复你的模型。拿不到上一轮的模型信息时，才用这条消息记录里的模型。

### 破防率 4%，指数为什么是 70？

假设近 7 天你发了 200 条消息，8 条判为破防，**破防率就是 4%**。程序从这 7 天的起点往前数，选相同来源，切成连续、不重叠的 7 天区间。

![演算示例：过去 10 期有 7 期破防率低于本期的 4%，1 期持平，2 期更高，个人破防指数为 70。](./assets/rage-index.svg)

过去 10 期里有 7 期的破防率比本期低，**指数就是 70**。持平不算超过。你超过的是自己过去的 7 期，不是 70% 的用户。

本期和每个可比区间都至少要有 5 条用户消息。历史可比区间不足 4 个时，报告显示破防率；本期只有 1–4 条时显示次数，没消息就显示「暂无记录」。[查看权重、公式与误报边界](docs/method.md)

## 技术栈与架构

命令行、浏览器和桌面端共用一个 Python 核心。**切换整活版和简洁版只换展示方式，不会重新打分。** 本地服务从 SQLite 读取记录，按所选日期和来源汇总，再把结果交给界面。

![架构图：本机日志、导出文件和 Magpie 新对话进入 Python 核心，处理后写入 SQLite，再通过命令行、MCP 和本地服务提供查询。](./assets/architecture.svg)

| 哪一层 | 用什么 | 负责什么 |
| --- | --- | --- |
| [分析核心](src/rage/pipeline.py) | Python 3.11+ 标准库 | 解析日志、关联上下文、调用[计分规则](src/rage/lexicon.py) |
| [数据层](src/rage/aggregate.py) | SQLite（WAL） | 保存消息与命中依据。Python 按日期、来源和模型聚合，计算指数和置信区间 |
| [报告页](src/rage/web/) | Python HTTP 服务、HTML、CSS、原生 JS、SVG | 用 JSON API 取数据，通过 SSE 接收更新通知；Linux 和 Docker 复用此界面 |
| [macOS](apps/macos/) | Swift / AppKit / WKWebView | 菜单栏打开小组件，独立窗口加载完整报告 |
| [Windows](apps/windows/) | Rust / Tauri 2 / WebView2 | 托盘管理窗口，复用本机报告。已在 Windows 10 x64 实机验证 |
| [MCP](src/rage/mcp_server.py) | stdio / JSON-RPC 2.0 | 让 Claude Code、Codex 等客户端直接查询核心，不必先启动 HTTP 服务 |
| [Magpie](magpie-plugin/) | Node.js 22+、Bun 异步钩子 | 网关记录新轮次；插件后台更新本地快照，侧栏只读快照 |

想核对某次判定？用 `rage search` 找到消息 ID，再用 `rage explain "消息ID"` 看命中的规则，或用 `rage case "消息ID" --redact` 看脱敏后的上下文。

## 隐私与边界

默认只监听 `127.0.0.1`，在本机分析，不上传对话原文。**本机 SQLite 会保存对话文本**；「分享打码」只模糊页面上的引文和上下文，截图前仍需检查。接入 AI 客户端或跨容器部署前，请先看[数据边界](docs/guide.md#隐私与存储)。

破防指数只供个人复盘，不是临床诊断。模型接到的任务难度不同，榜单不能证明谁导致了你的不满。

[数据来源](docs/guide.md#数据来源) · [算法与边界](docs/method.md) · [常用命令](docs/guide.md#常用命令) · [架构与源码入口](docs/guide.md#技术栈) · [桌面端、Docker 与插件](docs/guide.md#安装与接入) · [常见问题](docs/guide.md#常见问题)

[MIT](LICENSE) · Copyright © 2026 Mercury
