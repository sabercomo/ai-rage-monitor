# AI Rage Monitor · Windows 托盘 App

Tauri 2 + WebView2 的系统托盘壳。它不重新实现面板，只加载本机 `rage serve` 的同一套 HTML；固定窗口用 `always_on_top`，且只保证当前虚拟桌面。

> 这份代码在 macOS 上编写，**尚未在 Windows 上编译验证**。macOS 上没有 Rust/Tauri 工具链；首次在 Windows 上构建时请按下面的版本要求补齐。

## 构建前提

- Windows 10/11 x64
- Rust **1.94+**（`tauri-plugin-positioner` v2 的要求）
- MSVC Build Tools（C++ 桌面开发）
- WebView2 Runtime（安装包用 `downloadBootstrapper`；开发机通常已装）
- Tauri CLI 2：

  ```powershell
  cargo install tauri-cli --version "^2"
  ```

## 开发运行

```powershell
cd apps\windows
cargo tauri dev
```

`cargo tauri` 会先编译 `ui/` 占位页；实际托盘窗口在运行时加载 `http://127.0.0.1:<port>/compact`。

## 打包

```powershell
cargo tauri build
```

产物默认在 `src-tauri\target\release\bundle\`（NSIS + MSI）。安装包会按需下载 WebView2 bootstrapper。

## 核心 sidecar

App 按顺序找本地服务：

1. 程序同目录的 `rage.exe`；
2. `PATH` 里的 `rage`；
3. `python -m rage`（设置 `RAGE_PYTHONPATH` 指向核心的 `src`）。

发布时把签名过的 `rage.exe` 放在主程序同目录，或在 Tauri `externalBin` 中配置 sidecar。当前没有把 Python 核心打进安装包。

## 行为

- 托盘图标：黄豆 + 红色徽标（分数 ≥48 显示），tooltip 显示「本周破防指数 97」。
- 左键：在托盘上方弹出 400×640 面板；失焦自动收起（固定时除外）。
- 右键菜单：打开面板、完整报告、立即扫描、固定到桌面、取消固定、切换开机启动、退出。
- 固定：独立的 `pinned` 窗口，`always_on_top(true)`；只对当前虚拟桌面生效，不做跨桌面承诺。
- 完整报告：1200×900 普通窗口，加载 `/report`。
- 首次启动：提示 Windows 11 会把新托盘图标折进 `∧`，引导用户拖出来常驻。
- 单实例：第二次启动会直接唤起面板。
- 开机启动：`tauri-plugin-autostart` 写当前用户的启动项。

## 与页面的通信

面板页面（`src/rage/web/compact.js`）优先用 macOS 的 `webkit.messageHandlers.rage`，其次用 Tauri 的 `window.__TAURI__.event.emit("rage-action", …)`。`src-tauri/capabilities/remote-rage.json` 只对 `http://127.0.0.1:*` / `http://localhost:*` 开放 `core:event:default`，不暴露其他 Tauri 命令。

## 已知限制

- 没有在本机做过 Windows 编译/实机验证；首次构建可能需要按 Tauri 2 最新 API 修小问题。
- 未签名；发布前需要 Authenticode 签名，否则 SmartScreen 会拦。
- 托盘只有徽标 + tooltip，不显示文字分数（Windows 托盘 16–24px 放不下）。
- 固定窗口不做跨虚拟桌面；Windows 没有公开 API。
