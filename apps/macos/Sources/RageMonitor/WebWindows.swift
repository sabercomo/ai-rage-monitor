import AppKit
import WebKit

final class ScriptBridge: NSObject, WKScriptMessageHandler {
    weak var controller: RageWebController?

    func userContentController(
        _ userContentController: WKUserContentController,
        didReceive message: WKScriptMessage
    ) {
        controller?.handle(message.body)
    }
}

final class RageWebController: NSObject, WKNavigationDelegate {
    let webView: WKWebView
    private let bridge = ScriptBridge()
    var onAction: ((String, [String: Any]) -> Void)?
    var onReport: ((URL) -> Void)?

    override init() {
        let configuration = WKWebViewConfiguration()
        webView = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        bridge.controller = self
        configuration.userContentController.add(bridge, name: "rage")
        webView.navigationDelegate = self
        webView.allowsMagnification = false
    }

    func load(_ url: URL) {
        // The daemon can pick a different port on launch, so localStorage alone
        // cannot carry the preferred appearance across app restarts.
        let scripts = webView.configuration.userContentController
        scripts.removeAllUserScripts()
        if let tone = UserDefaults.standard.string(forKey: "rageAppearance"),
           ["light", "dark", "auto"].contains(tone) {
            scripts.addUserScript(WKUserScript(source: "window.rageAppearance = '\(tone)'",
                                              injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        webView.load(URLRequest(url: url))
    }

    func reload() {
        webView.reload()
    }

    func handle(_ body: Any) {
        guard
            let payload = body as? [String: Any],
            let action = payload["action"] as? String
        else { return }
        if action == "appearance", let tone = payload["value"] as? String,
           ["light", "dark", "auto"].contains(tone) {
            UserDefaults.standard.set(tone, forKey: "rageAppearance")
            return
        }
        if action == "style", let style = payload["value"] as? String,
           ["fun", "simple"].contains(style) {
            UserDefaults.standard.set(style, forKey: "rageStyle")
            return
        }
        if action == "drag", let panel = webView.window as? RagePanel,
           let dx = payload["dx"] as? Double, let dy = payload["dy"] as? Double {
            let origin = panel.frame.origin
            panel.setFrameOrigin(NSPoint(x: origin.x + dx, y: origin.y - dy))
            return
        }
        if action == "openReport", let raw = payload["url"] as? String, let url = URL(string: raw) {
            onReport?(url)
            return
        }
        onAction?(action, payload)
    }

    func webView(
        _ webView: WKWebView,
        decidePolicyFor navigationAction: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        // Only compact panels forward report links. The report window must load its own URL.
        if let onReport, let url = navigationAction.request.url, url.path.hasPrefix("/report") {
            onReport(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }
}

final class PopoverController {
    let popover = NSPopover()
    let web = RageWebController()

    init() {
        let viewController = NSViewController()
        viewController.view = web.webView
        popover.contentViewController = viewController
        popover.behavior = .transient
        popover.animates = true
        popover.contentSize = NSSize(width: 400, height: 640)
    }

    func show(relativeTo button: NSStatusBarButton, runtime: RageRuntime, style: String) {
        web.load(runtime.url(path: "/compact", query: ["style": style]))
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
    }

    func close() {
        popover.performClose(nil)
    }
}

final class RagePanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

final class PanelController {
    let panel: RagePanel
    let web = RageWebController()

    init() {
        panel = RagePanel(
            contentRect: NSRect(x: 0, y: 0, width: 400, height: 640),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.hidesOnDeactivate = false
        panel.isMovableByWindowBackground = true
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.contentView = web.webView
        web.webView.frame = panel.contentView?.bounds ?? .zero
        web.webView.autoresizingMask = [.width, .height]
    }

    func show(near button: NSStatusBarButton, runtime: RageRuntime, style: String) {
        web.load(runtime.url(path: "/compact", query: ["style": style, "pinned": "1"]))
        if let window = button.window {
            let rect = window.convertToScreen(button.convert(button.bounds, to: nil))
            let screen = window.screen ?? NSScreen.main
            let visible = screen?.visibleFrame ?? .zero
            let width = panel.frame.width
            var x = rect.midX - width / 2
            x = min(max(x, visible.minX + 8), visible.maxX - width - 8)
            let top = rect.minY - 6
            panel.setFrameTopLeftPoint(NSPoint(x: x, y: top))
        }
        panel.orderFrontRegardless()
    }

    func hide() {
        panel.orderOut(nil)
    }
}

final class ReportWindowController: NSWindowController, NSWindowDelegate {
    private let web = RageWebController()

    init() {
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1200, height: 900),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "AI Rage Monitor · 完整报告"
        window.center()
        window.setFrameAutosaveName("RageReportWindow")
        window.isReleasedWhenClosed = false
        super.init(window: window)
        window.contentView = web.webView
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    func show(url: URL) {
        web.load(url)
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
}
