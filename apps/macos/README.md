# AI Rage Monitor · macOS 菜单栏 App

Swift/AppKit 菜单栏壳，加载本地 `rage serve` 的紧凑面板和完整报告。没有 Dock 图标，不抢焦点。

## 准备

先安装核心并扫描一次：

```bash
cd "/Users/mercury/AI Rage Monitor"
python3 -m pip install -e .
rage scan
```

App 启动时会读取 `~/Library/Application Support/AIRageMonitor/runtime.json`；没有就自己拉起 `rage serve`。

## 开发运行

```bash
cd apps/macos
swift build
RAGE_DB="/Users/mercury/AI Rage Monitor/.data/rage.sqlite" .build/debug/RageMonitor
```

`RAGE_DB` 只用于开发时指向仓库里的数据库。正式使用不设它，走默认数据库。

## 打包

```bash
cd apps/macos
./build_app.sh
open dist/RageMonitor.app
```

产物是未签名的本地 `.app`，用 ad-hoc 签名；首次运行若被 Gatekeeper 拦住，右键 → 打开。要开机启动，把 App 放进 `/Applications` 再在右键菜单里勾「登录时启动」（`SMAppService` 需要真正的 App bundle）。

## 交互

- 菜单栏：黄豆 + 本周破防指数；左键展开 400×640 popover，右键菜单。
- 面板：点 📌 固定为跨 Space 的浮动 `NSPanel`；面板内「取消固定」收回。
- 完整报告：独立窗口 1200×900，加载 `/report`。
- 右键菜单：打开面板、完整报告、立即扫描、固定/收起、界面风格（整活/简洁）、登录时启动、退出。
- 面板和报告都通过 WebKit 的 `rage` message handler 与原生壳通信；报告链接会被拦截并在独立窗口打开。

## 常见问题

- **找不到 rage**：App 会依次找 App 包内 `Resources/rage`、`~/.local/bin/rage`、`/opt/homebrew/bin/rage`、`/usr/local/bin/rage`，最后回退到 `~/AI Rage Monitor` 的 Python 源码。源码不在默认位置时：

  ```bash
  defaults write com.mercury.airagemonitor rageSourcePath "/path/to/AI Rage Monitor"
  ```

- **启动时报无法启动本地服务**：先在终端跑 `rage serve` 看错误；`daemon.log` 在 `~/Library/Application Support/AIRageMonitor/`。
- 目前没有签名/公证；分发前要 Developer ID 签名 + notarize。

## 隐私

只连 `127.0.0.1` 上的本地 daemon；页面不加载外网资源，Tailwind 已本地 vendored；原始对话不上传。
