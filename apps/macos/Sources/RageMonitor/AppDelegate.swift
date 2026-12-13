import AppKit
import ServiceManagement

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private var popoverController: PopoverController?
    private var panelController: PanelController?
    private var reportController: ReportWindowController?
    private var refreshTimer: Timer?
    private var runtime: RageRuntime?
    private var lastScore: Int?

    private var style: String {
        UserDefaults.standard.string(forKey: "rageStyle") ?? "fun"
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        setupStatusItem()
        RuntimeManager.shared.ensure { [weak self] runtime in
            guard let self else { return }
            self.runtime = runtime
            if runtime == nil {
                self.showDaemonError()
            }
            self.refreshScore()
        }
        refreshTimer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in
            self?.refreshScore()
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        refreshTimer?.invalidate()
        RuntimeManager.shared.stopOwnedDaemon()
    }

    private func setupStatusItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        guard let button = statusItem.button else { return }
        button.image = BeanIcon.image(score: nil)
        button.imagePosition = .imageLeading
        button.target = self
        button.action = #selector(statusItemClicked(_:))
        button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        button.toolTip = "AI Rage Monitor"
    }

    @objc private func statusItemClicked(_ sender: NSStatusBarButton) {
        if NSApp.currentEvent?.type == .rightMouseUp {
            showMenu()
            return
        }
        if let panel = panelController, panel.panel.isVisible {
            panel.hide()
            return
        }
        togglePopover()
    }

    private func togglePopover() {
        if popoverController?.popover.isShown == true {
            popoverController?.close()
            return
        }
        guard let runtime = runtime ?? RuntimeManager.shared.loadRuntime() else {
            RuntimeManager.shared.ensure { [weak self] runtime in
                guard let self, let runtime else { self?.showDaemonError(); return }
                self.runtime = runtime
                self.showPopover(runtime: runtime)
            }
            return
        }
        self.runtime = runtime
        showPopover(runtime: runtime)
    }

    private func showPopover(runtime: RageRuntime) {
        guard let button = statusItem.button else { return }
        if popoverController == nil {
            let controller = PopoverController()
            controller.web.onAction = { [weak self] action, _ in self?.handle(action: action) }
            controller.web.onReport = { [weak self] url in self?.showReport(url: url) }
            popoverController = controller
        }
        popoverController?.show(relativeTo: button, runtime: runtime, style: style)
    }

    private func handle(action: String) {
        switch action {
        case "pin":
            popoverController?.close()
            showPinnedPanel()
        case "close":
            popoverController?.close()
            panelController?.hide()
        case "unpin":
            panelController?.hide()
        case "openReport":
            showReport(url: nil)
        case "prefsChanged":
            refreshScore()
        case "quit":
            quit()
        default:
            break
        }
    }

    private func showPinnedPanel() {
        guard let button = statusItem.button else { return }
        guard let runtime = runtime ?? RuntimeManager.shared.loadRuntime() else {
            showDaemonError()
            return
        }
        if panelController == nil {
            let controller = PanelController()
            controller.web.onAction = { [weak self] action, _ in
                if action == "quit" { self?.quit() }
                else { self?.handle(action: action) }
            }
            controller.web.onReport = { [weak self] url in self?.showReport(url: url) }
            panelController = controller
        }
        panelController?.show(near: button, runtime: runtime, style: style)
    }

    private func showReport(url: URL?) {
        guard let runtime = runtime ?? RuntimeManager.shared.loadRuntime() else {
            showDaemonError()
            return
        }
        if reportController == nil {
            let controller = ReportWindowController()
            controller.web.onAction = { [weak self] action, _ in self?.handle(action: action) }
            reportController = controller
        }
        let target = url ?? runtime.url(path: "/report", query: ["style": style])
        reportController?.show(url: target)
    }

    private func refreshScore() {
        guard let runtime = runtime ?? RuntimeManager.shared.loadRuntime() else { return }
        self.runtime = runtime
        var request = URLRequest(url: runtime.url(path: "/api/summary", query: [
            "compact": "1", "badge": "1", "top_cases": "1",
        ]))
        request.timeoutInterval = 3
        URLSession.shared.dataTask(with: request) { [weak self] data, _, _ in
            guard
                let data,
                let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            else { return }
            let periodLabel = (object["period_label"] as? String) ?? "近 7 天"
            let humanMessages = (object["human_messages"] as? NSNumber)?.intValue ?? 0
            let events = (object["events"] as? NSNumber)?.intValue ?? 0
            let rate = (object["rate"] as? NSNumber)?.doubleValue ?? 0.0
            let periodIndex = (object["period_index"] as? NSNumber)?.doubleValue
            let legacyIndex = object["period_index"] == nil ? (object["index"] as? NSNumber)?.doubleValue : nil
            let resolvedIndex = periodIndex ?? legacyIndex
            DispatchQueue.main.async {
                self?.applyBadge(
                    score: resolvedIndex.map { Int($0.rounded()) },
                    periodLabel: periodLabel,
                    humanMessages: humanMessages,
                    events: events,
                    rate: rate
                )
            }
        }.resume()
    }

    private func applyBadge(score: Int?, periodLabel: String, humanMessages: Int, events: Int, rate: Double) {
        lastScore = score
        guard let button = statusItem.button else { return }
        button.image = BeanIcon.image(score: score)
        if let score {
            button.title = " \(score)"
            button.toolTip = "AI Rage Monitor · \(periodLabel)破防指数 \(score)"
        } else if humanMessages == 0 {
            button.title = " —"
            button.toolTip = "AI Rage Monitor · \(periodLabel)暂无记录"
        } else if humanMessages < 5 {
            button.title = " \(events)次"
            button.toolTip = "AI Rage Monitor · \(periodLabel)样本不足（\(humanMessages) 条 / \(events) 次破防）"
        } else {
            let formatted = String(format: "%.1f", rate)
            button.title = " \(formatted)%"
            button.toolTip = "AI Rage Monitor · \(periodLabel)破防率 \(formatted)%"
        }
    }

    private func showMenu() {
        let menu = NSMenu()
        menu.addItem(menuItem("打开面板", #selector(openPanelFromMenu)))
        menu.addItem(menuItem("打开完整报告", #selector(openReportFromMenu)))
        menu.addItem(menuItem("立即扫描", #selector(scanNow)))
        menu.addItem(.separator())
        let pinTitle = panelController?.panel.isVisible == true ? "收起置顶面板" : "固定到桌面"
        menu.addItem(menuItem(pinTitle, #selector(togglePinnedPanelFromMenu)))
        menu.addItem(.separator())

        let styleMenu = NSMenu()
        let fun = menuItem("整活", #selector(chooseStyle(_:)))
        fun.tag = 0
        fun.state = style == "fun" ? .on : .off
        let simple = menuItem("简洁", #selector(chooseStyle(_:)))
        simple.tag = 1
        simple.state = style == "simple" ? .on : .off
        styleMenu.addItem(fun)
        styleMenu.addItem(simple)
        let styleItem = NSMenuItem(title: "界面风格", action: nil, keyEquivalent: "")
        styleItem.submenu = styleMenu
        menu.addItem(styleItem)

        let launch = menuItem("登录时启动", #selector(toggleLaunchAtLogin))
        if #available(macOS 13.0, *) {
            launch.state = SMAppService.mainApp.status == .enabled ? .on : .off
        } else {
            launch.isEnabled = false
        }
        menu.addItem(launch)
        menu.addItem(.separator())
        menu.addItem(menuItem("退出", #selector(quit)))
        menu.popUp(positioning: nil, at: NSPoint(x: 0, y: 0), in: statusItem.button)
    }

    private func menuItem(_ title: String, _ action: Selector) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        return item
    }

    @objc private func openPanelFromMenu() {
        togglePopover()
    }

    @objc private func openReportFromMenu() {
        showReport(url: nil)
    }

    @objc private func togglePinnedPanelFromMenu() {
        if let panel = panelController, panel.panel.isVisible {
            panel.hide()
        } else {
            showPinnedPanel()
        }
    }

    @objc private func chooseStyle(_ sender: NSMenuItem) {
        UserDefaults.standard.set(sender.tag == 1 ? "simple" : "fun", forKey: "rageStyle")
        popoverController?.close()
        popoverController = nil
        panelController?.hide()
        panelController = nil
        reportController?.close()
        reportController = nil
    }

    @objc private func scanNow() {
        guard let runtime = runtime ?? RuntimeManager.shared.loadRuntime() else { return }
        var request = URLRequest(url: runtime.url(path: "/api/scan"))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = Data("{}".utf8)
        URLSession.shared.dataTask(with: request) { [weak self] _, _, _ in
            DispatchQueue.main.async {
                self?.popoverController?.web.reload()
                self?.panelController?.web.reload()
                self?.refreshScore()
            }
        }.resume()
    }

    @objc private func toggleLaunchAtLogin() {
        guard #available(macOS 13.0, *) else { return }
        let service = SMAppService.mainApp
        do {
            if service.status == .enabled {
                try service.unregister()
            } else {
                try service.register()
            }
        } catch {
            let alert = NSAlert()
            alert.messageText = "无法设置登录启动"
            alert.informativeText = "请先把 RageMonitor 打包成 .app 并放进「应用程序」文件夹。\n\(error.localizedDescription)"
            alert.runModal()
        }
    }

    @objc private func quit() {
        NSApp.terminate(nil)
    }

    private func showDaemonError() {
        let alert = NSAlert()
        alert.messageText = "无法启动本地服务"
        alert.informativeText = "确认已安装核心：\ncd \"AI Rage Monitor\" && python3 -m pip install -e .\n然后重开菜单栏 App。"
        alert.addButton(withTitle: "好")
        alert.runModal()
    }
}
