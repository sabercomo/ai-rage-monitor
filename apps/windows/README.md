# AI Rage Monitor · Windows 托盘 App

Tauri 2 + WebView2 的系统托盘壳。它不重新实现面板，只加载本机 `rage serve` 的同一套 HTML；固定窗口用 `always_on_top`，且只保证当前虚拟桌面。

已在 Windows 10 x64（19045、200% 缩放）上构建并运行，验证了普通和置顶面板的拖动、关闭与单实例唤起。

## 构建前提

- Windows 10/11 x64
- Rust **1.94+**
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

默认构建只打包托盘程序。此次 Windows 测试包使用 PyInstaller 的 `--onedir` 模式打包 `rage.cli:main`，保留 `rage/data` 和 `rage/web`。通过 `tauri bundle --config` 的 `bundle.resources` 把 `rage.exe` 和 `_internal/` 放在主程序同目录。直接运行解包版本时，请保留整个目录。

## 行为

- 托盘图标：黄豆 + 红色徽标（分数 ≥48 显示）。悬停可查看对应周期的指数、破防率或样本状态，统计周期可在设置里调整。
- 左键：在托盘附近弹出 400×640 面板，并限制在屏幕可用区域内。拖动顶部横条可移动面板；未固定时失焦自动收起。
- 右键菜单：打开面板、完整报告、立即扫描、固定到桌面、取消固定、切换开机启动、退出。
- 固定：独立的 `pinned` 窗口在当前虚拟桌面置顶，保留浮窗位置、时间区间、来源和界面风格。右上角关闭按钮收起面板，两种状态下的「退出应用」均会关闭托盘及其启动的服务。
- 完整报告：1200×900 普通窗口，加载 `/report`。
- 单实例：第二次启动会直接唤起面板。
- 开机启动：`tauri-plugin-autostart` 写当前用户的启动项。

## 与页面的通信

面板页面（`src/rage/web/compact.js`）优先用 macOS 的 `webkit.messageHandlers.rage`，其次用 Tauri 的 `window.__TAURI__.event.emit("rage-action", …)`。`src-tauri/capabilities/remote-rage.json` 只对 `http://127.0.0.1:*` / `http://localhost:*` 开放 `core:event:default`，不暴露其他 Tauri 命令。

## 已知限制

- 本地测试包未签名。Windows 11、混合缩放多屏、安装和卸载流程待验证。
- 托盘只有徽标 + tooltip，不显示文字分数（Windows 托盘 16–24px 放不下）。
- 固定窗口不做跨虚拟桌面；Windows 没有公开 API。
