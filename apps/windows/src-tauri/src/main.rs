#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use serde::Deserialize;
use serde_json::Value;
use tauri::image::Image;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Listener, LogicalSize, Manager, PhysicalPosition, PhysicalSize, RunEvent,
    WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use url::Url;

const PANEL_SIZE: LogicalSize<f64> = LogicalSize::new(400.0, 640.0);

#[derive(Default)]
struct AppState {
    runtime: Mutex<Option<Runtime>>,
    daemon: Mutex<Option<Child>>,
}

#[derive(Clone, Deserialize)]
struct Runtime {
    port: u16,
    token: String,
    #[allow(dead_code)]
    pid: u32,
    #[allow(dead_code)]
    db: String,
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_panel(app);
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![]),
        ))
        .setup(|app| {
            app.manage(AppState::default());
            build_tray(app.handle())?;

            let handle = app.handle().clone();
            app.listen("rage-action", move |event| {
                let payload: Value =
                    serde_json::from_str(event.payload()).unwrap_or(Value::Null);
                let action = payload
                    .get("action")
                    .and_then(Value::as_str)
                    .unwrap_or_default();
                match action {
                    "pin" => show_pinned(&handle),
                    "unpin" => hide_pinned(&handle),
                    "quit" if visible_panel(&handle, "panel").is_some()
                        || visible_panel(&handle, "pinned").is_some() => {
                        handle.exit(0);
                    }
                    "drag" => {
                        let label = if payload["pinned"] == true { "pinned" } else { "panel" };
                        if let (Some(window), Some(dx), Some(dy)) = (
                            handle.get_webview_window(label),
                            payload["dx"].as_f64(),
                            payload["dy"].as_f64(),
                        ) {
                            if let Err(error) = drag_panel(&window, dx, dy) {
                                eprintln!("panel drag error: {error}");
                            }
                        }
                    }
                    "close" => {
                        if let Some(window) = handle.get_webview_window("panel") {
                            let _ = window.hide();
                        }
                    }
                    "openReport" => {
                        let url = payload
                            .get("url")
                            .and_then(Value::as_str)
                            .map(str::to_string);
                        show_report(&handle, url);
                    }
                    "prefsChanged" => {
                        let app_handle = handle.clone();
                        thread::spawn(move || {
                            let _ = refresh_score(&app_handle);
                        });
                    }
                    _ => {}
                }
            });

            let worker = app.handle().clone();
            thread::spawn(move || {
                if let Some(runtime) = resolve_runtime(&worker) {
                    *worker.state::<AppState>().runtime.lock().unwrap() = Some(runtime);
                    let _ = refresh_score(&worker);
                    loop {
                        thread::sleep(Duration::from_secs(30));
                        let _ = refresh_score(&worker);
                    }
                } else {
                    eprintln!("AI Rage Monitor: could not start or reach the local daemon");
                }
            });

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building AI Rage Monitor")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Some(mut child) = app.state::<AppState>().daemon.lock().unwrap().take()
                {
                    let _ = child.kill();
                }
            }
        });
}

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let panel = MenuItem::with_id(app, "panel", "打开面板", true, None::<&str>)?;
    let report = MenuItem::with_id(app, "report", "打开完整报告", true, None::<&str>)?;
    let scan = MenuItem::with_id(app, "scan", "立即扫描", true, None::<&str>)?;
    let pin = MenuItem::with_id(app, "pin", "固定到桌面", true, None::<&str>)?;
    let unpin = MenuItem::with_id(app, "unpin", "取消固定", true, None::<&str>)?;
    let autostart = MenuItem::with_id(app, "autostart", "切换开机启动", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "退出", true, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[&panel, &report, &scan, &pin, &unpin, &autostart, &quit],
    )?;

    TrayIconBuilder::with_id("main")
        .icon(tray_image(None))
        .tooltip("AI Rage Monitor · 正在连接本地服务…")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                toggle_panel(tray.app_handle());
            }
        })
        .on_menu_event(|app, event| match event.id.as_ref() {
            "panel" => toggle_panel(app),
            "report" => show_report(app, None),
            "scan" => scan_now(app),
            "pin" => show_pinned(app),
            "unpin" => hide_pinned(app),
            "autostart" => toggle_autostart(app),
            "quit" => app.exit(0),
            _ => {}
        })
        .build(app)?;
    Ok(())
}

fn toggle_panel(app: &AppHandle) {
    if let Some(window) = visible_panel(app, "panel") {
        if let Err(error) = window.hide() {
            eprintln!("panel hide error: {error}");
        }
        return;
    }
    show_panel(app);
}

fn visible_panel(app: &AppHandle, label: &str) -> Option<WebviewWindow> {
    let window = app.get_webview_window(label)?;
    match window.is_visible() {
        Ok(true) => Some(window),
        Ok(false) => None,
        Err(error) => {
            eprintln!("{label} window visibility error: {error}");
            None
        }
    }
}

fn show_panel(app: &AppHandle) {
    if let Some(pinned) = visible_panel(app, "pinned") {
        if let Err(error) = pinned.set_focus() {
            eprintln!("pinned window focus error: {error}");
        }
        return;
    }
    let Some(runtime) = app.state::<AppState>().runtime.lock().unwrap().clone() else {
        return;
    };
    let url = format!(
        "http://127.0.0.1:{}/compact?token={}&style=fun",
        runtime.port, runtime.token
    );
    if let Some(window) = app.get_webview_window("panel") {
        show_tray_window(&window);
        return;
    }
    let parsed = Url::parse(&url).expect("local url");
    match WebviewWindowBuilder::new(app, "panel", WebviewUrl::External(parsed))
        .title("AI Rage Monitor")
        .inner_size(PANEL_SIZE.width, PANEL_SIZE.height)
        .resizable(false)
        .decorations(false)
        .transparent(true)
        .skip_taskbar(true)
        .visible(false)
        .build()
    {
        Ok(window) => {
            let hide_window = window.clone();
            window.on_window_event(move |event| {
                if let tauri::WindowEvent::Focused(false) = event {
                    if let Err(error) = hide_window.hide() {
                        eprintln!("panel hide error: {error}");
                    }
                }
            });
            show_tray_window(&window);
        }
        Err(error) => eprintln!("panel window error: {error}"),
    }
}

fn show_pinned(app: &AppHandle) {
    let Some(runtime) = app.state::<AppState>().runtime.lock().unwrap().clone() else {
        return;
    };
    let mut url = match compact_url(&runtime, app.get_webview_window("panel")) {
        Ok(url) => url,
        Err(error) => {
            eprintln!("panel filter error: {error}");
            return;
        }
    };
    url.query_pairs_mut().append_pair("pinned", "1");
    if let Some(window) = app.get_webview_window("pinned") {
        if let Err(error) = window.navigate(url) {
            eprintln!("pinned window navigation error: {error}");
            return;
        }
        show_tray_window(&window);
        return;
    }
    match WebviewWindowBuilder::new(app, "pinned", WebviewUrl::External(url))
        .title("AI Rage Monitor · 已置顶")
        .inner_size(PANEL_SIZE.width, PANEL_SIZE.height)
        .resizable(false)
        .decorations(false)
        .always_on_top(true)
        .skip_taskbar(true)
        .visible(false)
        .build()
    {
        Ok(window) => show_tray_window(&window),
        Err(error) => eprintln!("pinned window error: {error}"),
    }
}

fn compact_url(runtime: &Runtime, source: Option<WebviewWindow>) -> tauri::Result<Url> {
    let mut target = Url::parse(&format!("http://127.0.0.1:{}/compact", runtime.port))
        .expect("local url");
    target.query_pairs_mut().append_pair("token", &runtime.token);
    if let Some(window) = source {
        let url = window.url()?;
        target.query_pairs_mut().extend_pairs(url.query_pairs().filter(|(key, _)| {
            matches!(key.as_ref(), "style" | "range" | "from" | "to" | "sources")
        }));
    }
    Ok(target)
}

fn drag_panel(window: &WebviewWindow, dx: f64, dy: f64) -> tauri::Result<()> {
    let scale = window.scale_factor()?;
    let origin = window.outer_position()?;
    window.set_position(PhysicalPosition::new(
        origin.x + (dx * scale).round() as i32,
        origin.y + (dy * scale).round() as i32,
    ))
}

fn show_tray_window(window: &WebviewWindow) {
    if let Err(error) = place_tray_window(window) {
        eprintln!("tray window error: {error}");
    }
}

fn place_tray_window(window: &WebviewWindow) -> tauri::Result<()> {
    if window.label() == "pinned" {
        if let Some(panel) = visible_panel(window.app_handle(), "panel") {
            window.set_position(panel.outer_position()?)?;
            window.set_size(panel.inner_size()?)?;
            panel.hide()?;
            window.show()?;
            return window.set_focus();
        }
    }
    // Windows reports the notification icon bounds in physical pixels.
    let tray = window.app_handle().tray_by_id("main").expect("main tray icon");
    let anchor = tray.rect()?.map(|rect| {
        let position = rect.position.to_physical::<i32>(1.0);
        let size = rect.size.to_physical::<i32>(1.0);
        (position.x + size.width / 2, position.y)
    });
    let monitor = match anchor {
        Some((x, y)) => window.monitor_from_point(f64::from(x), f64::from(y))?,
        None => window.current_monitor()?,
    };
    if let Some(monitor) = monitor {
        let area = monitor.work_area();
        let scale = monitor.scale_factor();
        let requested = PANEL_SIZE.to_physical::<u32>(scale);
        let outer = window.outer_size()?;
        let inner = window.inner_size()?;
        // Undecorated Win10 windows can have invisible resize borders.
        let border_width = outer.width - inner.width;
        let border_height = outer.height - inner.height;
        let gap = (8.0 * scale).round() as u32;
        let size = PhysicalSize::new(
            requested.width.min(area.size.width - border_width - 2 * gap),
            requested.height.min(area.size.height - border_height - 2 * gap),
        );
        window.set_size(size)?;
        let left = area.position.x + gap as i32;
        let top = area.position.y + gap as i32;
        let right = area.position.x + area.size.width as i32 - gap as i32;
        let bottom = area.position.y + area.size.height as i32 - gap as i32;
        let width = (size.width + border_width) as i32;
        let height = (size.height + border_height) as i32;
        let (x, y) = anchor.unwrap_or((right, bottom));
        window.set_position(PhysicalPosition::new(
            (x - width / 2).clamp(left, right - width),
            (y - height).clamp(top, bottom - height),
        ))?;
    }
    window.show()?;
    window.set_focus()
}

fn hide_pinned(app: &AppHandle) {
    let Some(pinned) = visible_panel(app, "pinned") else {
        return;
    };
    if let Err(error) = pinned.hide() {
        eprintln!("pinned window hide error: {error}");
        return;
    }
    if let Some(panel) = app.get_webview_window("panel") {
        let runtime = app.state::<AppState>().runtime.lock().unwrap().clone()
            .expect("panel has an active runtime");
        if let Err(error) = compact_url(&runtime, Some(pinned)).and_then(|url| panel.navigate(url)) {
            eprintln!("panel filter restore error: {error}");
        }
    }
}

fn show_report(app: &AppHandle, target: Option<String>) {
    let Some(runtime) = app.state::<AppState>().runtime.lock().unwrap().clone() else {
        return;
    };
    let url = target.unwrap_or_else(|| {
        format!(
            "http://127.0.0.1:{}/report?token={}&style=simple",
            runtime.port, runtime.token
        )
    });
    if let Some(window) = app.get_webview_window("report") {
        let escaped = serde_json::to_string(&url).unwrap_or_else(|_| "\"/\"".into());
        let _ = window.eval(&format!("window.location.href = {escaped}"));
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let Ok(parsed) = Url::parse(&url) else { return };
    let _ = WebviewWindowBuilder::new(app, "report", WebviewUrl::External(parsed))
        .title("AI Rage Monitor · 完整报告")
        .inner_size(1200.0, 900.0)
        .center()
        .build();
}

fn scan_now(app: &AppHandle) {
    let Some(runtime) = app.state::<AppState>().runtime.lock().unwrap().clone() else {
        return;
    };
    let path = format!("/api/scan?token={}", runtime.token);
    let _ = http_request(runtime.port, "POST", &path, Some("{}"));
    for label in ["panel", "pinned", "report"] {
        if let Some(window) = app.get_webview_window(label) {
            let _ = window.eval("window.location.reload()");
        }
    }
    let _ = refresh_score(app);
}

fn toggle_autostart(app: &AppHandle) {
    let manager = app.autolaunch();
    let enabled = manager.is_enabled().unwrap_or(false);
    let _ = if enabled {
        manager.disable()
    } else {
        manager.enable()
    };
}

fn refresh_score(app: &AppHandle) -> Option<i64> {
    let runtime = app.state::<AppState>().runtime.lock().unwrap().clone()?;
    let path = format!(
        "/api/summary?compact=1&badge=1&top_cases=1&token={}",
        runtime.token
    );
    let body = http_request(runtime.port, "GET", &path, None)?;
    let value: Value = serde_json::from_str(&body).ok()?;
    let period_label = value
        .get("period_label")
        .and_then(Value::as_str)
        .unwrap_or("近 7 天");
    let human_messages = value
        .get("human_messages")
        .and_then(Value::as_i64)
        .unwrap_or(0);
    let events = value.get("events").and_then(Value::as_i64).unwrap_or(0);
    let rate = value.get("rate").and_then(Value::as_f64).unwrap_or(0.0);
    let score = if value.get("period_index").is_some() {
        value
            .get("period_index")
            .and_then(Value::as_f64)
            .map(|v| v.round() as i64)
    } else {
        value
            .get("index")
            .and_then(Value::as_f64)
            .map(|v| v.round() as i64)
    };
    if let Some(tray) = app.tray_by_id("main") {
        let _ = tray.set_icon(Some(tray_image(score)));
        let tooltip = match score {
            Some(s) => format!("AI Rage Monitor · {period_label}破防指数 {s}"),
            None if human_messages == 0 => format!("AI Rage Monitor · {period_label}暂无记录"),
            None if human_messages < 5 => {
                format!("AI Rage Monitor · {period_label}样本不足（{human_messages} 条 / {events} 次破防）")
            }
            None => format!("AI Rage Monitor · {period_label}破防率 {rate:.1}%"),
        };
        let _ = tray.set_tooltip(Some(tooltip.as_str()));
    }
    score
}

fn resolve_runtime(app: &AppHandle) -> Option<Runtime> {
    let db = local_app_data()?.join("AIRageMonitor").join("rage.sqlite");
    let runtime_path = db.parent()?.join("runtime.json");
    if let Some(runtime) = read_runtime(&runtime_path) {
        if http_request(runtime.port, "GET", "/health", None).is_some() {
            return Some(runtime);
        }
    }
    if let Some(child) = spawn_daemon(&db) {
        app.state::<AppState>().daemon.lock().unwrap().replace(child);
    }
    for _ in 0..30 {
        thread::sleep(Duration::from_millis(400));
        if let Some(runtime) = read_runtime(&runtime_path) {
            if http_request(runtime.port, "GET", "/health", None).is_some() {
                return Some(runtime);
            }
        }
    }
    None
}

fn local_app_data() -> Option<PathBuf> {
    std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("APPDATA").map(PathBuf::from))
}

fn read_runtime(path: &Path) -> Option<Runtime> {
    let text = fs::read_to_string(path).ok()?;
    serde_json::from_str(&text).ok()
}

fn spawn_daemon(db: &Path) -> Option<Child> {
    if let Some(parent) = db.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(executable) = std::env::current_exe() {
        if let Some(directory) = executable.parent() {
            for name in ["rage.exe", "rage"] {
                let candidate = directory.join(name);
                if candidate.exists() {
                    if let Some(child) = run_daemon(Command::new(candidate), db, false) {
                        return Some(child);
                    }
                }
            }
        }
    }
    if let Some(child) = run_daemon(Command::new("rage"), db, false) {
        return Some(child);
    }
    let mut python = Command::new("python");
    if let Ok(path) = std::env::var("RAGE_PYTHONPATH") {
        python.env("PYTHONPATH", path);
    }
    run_daemon(python, db, true)
}

fn run_daemon(mut command: Command, db: &Path, via_python: bool) -> Option<Child> {
    if via_python {
        command.args(["-m", "rage", "serve", "--db"]);
    } else {
        command.args(["serve", "--db"]);
    }
    command
        .arg(db)
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    command.spawn().ok()
}

fn http_request(port: u16, method: &str, path: &str, body: Option<&str>) -> Option<String> {
    let address = SocketAddr::from(([127, 0, 0, 1], port));
    let mut stream = TcpStream::connect_timeout(&address, Duration::from_millis(700)).ok()?;
    let _ = stream.set_read_timeout(Some(Duration::from_secs(3)));
    let payload = body.unwrap_or("");
    let request = format!(
        "{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\nContent-Length: {}\r\nContent-Type: application/json\r\n\r\n{}",
        payload.len(),
        payload
    );
    stream.write_all(request.as_bytes()).ok()?;
    let mut raw = Vec::new();
    stream.read_to_end(&mut raw).ok()?;
    let text = String::from_utf8_lossy(&raw);
    let (head, body) = text.split_once("\r\n\r\n")?;
    if !head.starts_with("HTTP/1.1 200") && !head.starts_with("HTTP/1.0 200") {
        return None;
    }
    Some(body.to_string())
}

fn tray_image(score: Option<i64>) -> Image<'static> {
    let value = score.unwrap_or(0);
    let body_color: [u8; 4] = if value >= 72 {
        [230, 28, 36, 255]
    } else if value >= 48 {
        [255, 94, 26, 255]
    } else {
        [255, 212, 59, 255]
    };
    let mut pixels = vec![0u8; 32 * 32 * 4];
    for y in 0..32 {
        for x in 0..32 {
            let dx = x as i32 - 14;
            let dy = y as i32 - 17;
            let distance = dx * dx + dy * dy;
            let index = ((y * 32 + x) * 4) as usize;
            if distance <= 12 * 12 {
                pixels[index..index + 4].copy_from_slice(&body_color);
            }
            if distance <= 144 && distance >= 100 {
                pixels[index..index + 4].copy_from_slice(&[20, 20, 20, 255]);
            }
            if (x as i32 - 10).pow(2) + (y as i32 - 15).pow(2) <= 4
                || (x as i32 - 18).pow(2) + (y as i32 - 15).pow(2) <= 4
            {
                pixels[index..index + 4].copy_from_slice(&[20, 20, 20, 255]);
            }
            if (21..=27).contains(&x) && (22..=23).contains(&y) {
                pixels[index..index + 4].copy_from_slice(&[20, 20, 20, 255]);
            }
        }
    }
    if value >= 48 {
        for y in 0..32 {
            for x in 0..32 {
                if (x as i32 - 26).pow(2) + (y as i32 - 7).pow(2) <= 5 * 5 {
                    let index = ((y * 32 + x) * 4) as usize;
                    pixels[index..index + 4].copy_from_slice(&[230, 28, 36, 255]);
                }
            }
        }
    }
    Image::new_owned(pixels, 32, 32)
}
