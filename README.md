<p align="center">
  <img src="./assets/icon.png" width="88" height="88" alt="AI Rage Monitor" />
</p>

<h1 align="center">AI Rage Monitor</h1>

<p align="center">
  <strong>AI 经常把你气到？</strong><br />
  读你本机的 AI 对话日志，算清你和模型到底是谁在消耗谁。
</p>

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="./assets/preview.png" />
    <img src="./assets/preview.gif" width="100%" alt="用演示数据从简洁版切到整活版，点黄豆拍桌，再给案发现场的对话打码" />
  </picture>
</p>

---

### 能看什么

- **破防指数与趋势**：今天比平时更容易破防，还是只是聊得多？选一天或一段时间，按来源筛选，只和自己的历史比。
- **模型气人榜**：看每个模型平均每 100 条用户消息触发几次破防，同时列出样本量和 95% Wilson 置信区间。
- **高危时段与案发现场**：用 7×24 热力图找出最容易红温的时段，回看 AI 上一句说了什么、你为什么被判为破防。
- **双风格和小组件**：简洁版看数据，整活版点黄豆拍桌。不想一直开着报告，也能把小组件固定在桌面上。
- **词库自己定**：支持自定义词条、正则和排除规则，减少技术用语误报。要调整权重，可在命令行指定完整词库。

支持 Claude Code、Codex、Antigravity 的本地日志，Claude.ai、ChatGPT 的导出文件，以及 Magpie 网关启用插件后的新对话。

### 隐私与边界

默认只监听 `127.0.0.1`，在本机分析，不上传对话原文。**本机 SQLite 会保存对话文本**；「分享打码」只模糊页面上的引文和上下文，截图前仍需检查。接入 AI 客户端或跨容器部署前，请先看[数据边界](docs/guide.md#隐私与存储)。

破防指数只供个人复盘，不是临床诊断。模型接到的任务难度不同，榜单不能证明谁导致了你的不满。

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

`rage scan` 默认读取本机 Claude Code、Codex 和 Antigravity 日志。不想读取自己的对话？安装后先用[仓库样例试跑](docs/guide.md#快速开始)。

### 了解更多

核心用 **Python 标准库 + SQLite**，不需要 API Key 或下载模型。桌面端复用同一份 Web 报告：macOS 用 Swift / AppKit，Windows 用 Rust / Tauri 2（已在 Windows 10 x64 实机验证）。Linux 可直接使用命令行和浏览器。

[数据来源](docs/guide.md#数据来源) · [算法与边界](docs/method.md) · [常用命令](docs/guide.md#常用命令) · [技术架构](docs/guide.md#技术栈) · [桌面端、Docker 与插件](docs/guide.md#安装与接入) · [常见问题](docs/guide.md#常见问题)

[MIT](LICENSE) · Copyright © 2026 Mercury
