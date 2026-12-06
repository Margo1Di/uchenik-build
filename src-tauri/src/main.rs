#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::net::TcpStream;
use std::sync::atomic::{AtomicBool, AtomicU16, AtomicU32, Ordering};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

static CORE_PID: AtomicU32 = AtomicU32::new(0);
static CORE_PORT: AtomicU16 = AtomicU16::new(8765);
static QUITTING: AtomicBool = AtomicBool::new(false);

struct FloatPlace {
    x: f64,
    y: f64,
}

static FLOAT_PLACE: Mutex<Option<FloatPlace>> = Mutex::new(None);

fn float_on_top_allowed() -> bool {
    // «Поверх окон» только после живой проверки на Windows и Mac. Без неё флаг выключен.
    matches!(
        std::env::var("UCHENIK_FLOAT_ONTOP_PROVEN").ok().as_deref(),
        Some("win+mac")
    )
}

fn remember_float(window: &tauri::WebviewWindow) {
    let scale = window.scale_factor().unwrap_or(1.0);
    if scale <= 0.0 {
        return;
    }
    let Ok(size) = window.inner_size() else {
        return;
    };
    if size.height as f64 / scale < 160.0 {
        return;
    }
    let Ok(pos) = window.outer_position() else {
        return;
    };
    *FLOAT_PLACE.lock().expect("float place") = Some(FloatPlace {
        x: pos.x as f64 / scale,
        y: pos.y as f64 / scale,
    });
}

fn place_float(window: &tauri::WebviewWindow) {
    if let Some(place) = FLOAT_PLACE.lock().expect("float place").as_ref() {
        let _ = window.set_position(tauri::Position::Logical(tauri::LogicalPosition {
            x: place.x,
            y: place.y,
        }));
        return;
    }
    let Ok(Some(monitor)) = window.current_monitor() else {
        return;
    };
    let area = monitor.work_area();
    let scale = monitor.scale_factor();
    if scale <= 0.0 {
        return;
    }
    let x = area.position.x as f64 / scale + area.size.width as f64 / scale - 320.0 - 16.0;
    let y = area.position.y as f64 / scale + 72.0;
    let _ = window.set_position(tauri::Position::Logical(tauri::LogicalPosition { x, y }));
}

use tauri::Manager;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_shell::ShellExt;

fn install_russian_menu(app: &tauri::AppHandle) -> tauri::Result<()> {
    // На Mac первый пункт меню система оставляет за именем программы.
    // «Файл» должен быть вторым, иначе он пропадает.
    let application = Submenu::with_items(
        app,
        "Ученик",
        true,
        &[&MenuItem::with_id(app, "app-exit", "Выход", true, None::<&str>)?],
    )?;
    let file = Submenu::with_items(
        app,
        "Файл",
        true,
        &[
            &PredefinedMenuItem::close_window(app, Some("Закрыть окно"))?,
            &MenuItem::with_id(app, "file-exit", "Выход", true, None::<&str>)?,
        ],
    )?;
    let edit = Submenu::with_items(
        app,
        "Правка",
        true,
        &[
            &PredefinedMenuItem::undo(app, Some("Отменить"))?,
            &PredefinedMenuItem::redo(app, Some("Повторить"))?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::cut(app, Some("Вырезать"))?,
            &PredefinedMenuItem::copy(app, Some("Скопировать"))?,
            &PredefinedMenuItem::paste(app, Some("Вставить"))?,
            &PredefinedMenuItem::select_all(app, Some("Выделить всё"))?,
        ],
    )?;
    let view = Submenu::with_items(
        app,
        "Вид",
        true,
        &[&PredefinedMenuItem::fullscreen(app, Some("На весь экран"))?],
    )?;
    let window = Submenu::with_items(
        app,
        "Окно",
        true,
        &[
            &PredefinedMenuItem::minimize(app, Some("Свернуть"))?,
            &PredefinedMenuItem::maximize(app, Some("Развернуть"))?,
        ],
    )?;
    let about = MenuItem::with_id(app, "about-uchenik", "Об Ученике", true, None::<&str>)?;
    let help = Submenu::with_items(app, "Справка", true, &[&about])?;
    let menu = Menu::with_items(app, &[&application, &file, &edit, &view, &window, &help])?;
    app.set_menu(menu)?;
    Ok(())
}

#[cfg(target_os = "macos")]
fn prefer_russian_menus() {
    // Стандартные пункты File/Edit/View/Window/Help берёт система из языка приложения.
    // Ставим русский до создания NSApplication, иначе меню останется английским.
    use objc2::runtime::AnyObject;
    use objc2_foundation::{NSArray, NSString, NSUserDefaults};

    let language = NSString::from_str("ru");
    let languages: objc2::rc::Retained<NSArray<NSString>> = NSArray::from_slice(&[&*language]);
    let key = NSString::from_str("AppleLanguages");
    let value: &AnyObject = &*languages;
    unsafe {
        NSUserDefaults::standardUserDefaults().setObject_forKey(Some(value), &key);
    }
}

fn show_float(app: &tauri::AppHandle) {
    let port = CORE_PORT.load(Ordering::SeqCst);
    let url = format!("http://127.0.0.1:{port}/float.html");
    if let Some(window) = app.get_webview_window("float") {
        if let Ok(parsed) = url.parse() {
            let _ = window.navigate(parsed);
        }
        let _ = window.set_always_on_top(float_on_top_allowed());
        let _ = window.show();
        let _ = window.set_focus();
        return;
    }
    let Ok(parsed) = url.parse() else {
        return;
    };
    let Ok(window) = tauri::WebviewWindowBuilder::new(app, "float", tauri::WebviewUrl::External(parsed))
        .title("Ученик · Учимся вместе")
        .inner_size(320.0, 460.0)
        .min_inner_size(320.0, 96.0)
        .max_inner_size(320.0, 640.0)
        .decorations(false)
        .resizable(false)
        .always_on_top(float_on_top_allowed())
        .skip_taskbar(false)
        .build()
    else {
        return;
    };
    let _ = window.set_always_on_top(float_on_top_allowed());
    place_float(&window);
    let watched = window.clone();
    window.on_window_event(move |event| {
        if let tauri::WindowEvent::Moved(_) = event {
            remember_float(&watched);
        }
    });
    let _ = window.show();
    let _ = window.set_focus();
}

#[tauri::command]
fn open_float(app: tauri::AppHandle) {
    show_float(&app);
}

#[tauri::command]
fn float_compact(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("float") {
        remember_float(&window);
        let _ = window.set_size(tauri::Size::Logical(tauri::LogicalSize { width: 320.0, height: 132.0 }));
    }
}

#[tauri::command]
fn float_restore(app: tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("float") {
        let _ = window.set_size(tauri::Size::Logical(tauri::LogicalSize { width: 320.0, height: 460.0 }));
        place_float(&window);
        let _ = window.show();
        let _ = window.set_focus();
    }
}

#[tauri::command]
fn pick_folder(app: tauri::AppHandle) -> Option<String> {
    app.dialog()
        .file()
        .set_title("Выберите папку с учебными материалами")
        .blocking_pick_folder()
        .map(|path| path.to_string())
}

fn stop_pid(pid: u32) {
    if pid == 0 {
        return;
    }
    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        let _ = std::process::Command::new("taskkill")
            .args(["/F", "/PID", &pid.to_string()])
            .creation_flags(CREATE_NO_WINDOW)
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .status();
    }
    #[cfg(not(windows))]
    {
        let _ = std::process::Command::new("kill")
            .args(["-TERM", &pid.to_string()])
            .status();
    }
}

fn port_open(port: u16) -> bool {
    let address = std::net::SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&address, Duration::from_millis(200)).is_ok()
}

fn data_dir() -> std::path::PathBuf {
    if let Ok(home) = std::env::var("UCHENIK_HOME") {
        if !home.is_empty() {
            return std::path::PathBuf::from(home);
        }
    }
    #[cfg(windows)]
    {
        return std::path::PathBuf::from(std::env::var("APPDATA").unwrap_or_default()).join("Uchenik");
    }
    #[cfg(target_os = "macos")]
    {
        return std::path::PathBuf::from(std::env::var("HOME").unwrap_or_default())
            .join("Library")
            .join("Application Support")
            .join("Uchenik");
    }
    #[cfg(not(any(windows, target_os = "macos")))]
    {
        std::path::PathBuf::from(std::env::var("HOME").unwrap_or_default())
            .join(".local")
            .join("share")
            .join("uchenik")
    }
}

fn read_token(role: &str) -> String {
    std::fs::read_to_string(data_dir().join("runtime").join(format!("{role}.token")))
        .unwrap_or_default()
        .trim()
        .to_string()
}

fn http_exchange(method: &str, port: u16, path: &str, token: &str, body: &str) -> String {
    let address = std::net::SocketAddr::from(([127, 0, 0, 1], port));
    let mut stream = match TcpStream::connect_timeout(&address, Duration::from_millis(800)) {
        Ok(stream) => stream,
        Err(_) => return String::new(),
    };
    let _ = stream.set_read_timeout(Some(Duration::from_secs(3)));
    let host = format!("127.0.0.1:{port}");
    let mut headers = format!("{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n");
    if !token.is_empty() {
        headers.push_str(&format!("Authorization: Bearer {token}\r\n"));
    }
    if method != "GET" {
        headers.push_str("Content-Type: application/json\r\n");
        headers.push_str(&format!("Content-Length: {}\r\n", body.len()));
    }
    headers.push_str("\r\n");
    if stream.write_all(headers.as_bytes()).is_err() || (method != "GET" && stream.write_all(body.as_bytes()).is_err()) {
        return String::new();
    }
    let mut raw = Vec::new();
    let _ = stream.read_to_end(&mut raw);
    let text = String::from_utf8_lossy(&raw);
    text.split_once("\r\n\r\n").map(|(_, found)| found.to_string()).unwrap_or_default()
}

fn health_of(port: u16, token: &str) -> Option<serde_json::Value> {
    let body = http_exchange("GET", port, "/health", token, "");
    serde_json::from_str(&body).ok()
}

fn version_matches(health: &serde_json::Value) -> bool {
    health.get("name").and_then(|item| item.as_str()) == Some("uchenik")
        && health.get("version").and_then(|item| item.as_str()) == Some(env!("CARGO_PKG_VERSION"))
        && health.get("token").is_none()
}

fn command_line(pid: u32) -> String {
    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        let script = format!(
            "(Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\" -ErrorAction SilentlyContinue).CommandLine"
        );
        let output = std::process::Command::new("powershell")
            .args(["-NoProfile", "-Command", &script])
            .creation_flags(CREATE_NO_WINDOW)
            .output();
        return output
            .ok()
            .map(|found| String::from_utf8_lossy(&found.stdout).into_owned())
            .unwrap_or_default();
    }
    #[cfg(not(windows))]
    {
        std::fs::read(format!("/proc/{pid}/cmdline"))
            .unwrap_or_default()
            .iter()
            .map(|byte| if *byte == 0 { ' ' } else { *byte as char })
            .collect()
    }
}

fn is_bridge(pid: u32) -> bool {
    command_line(pid)
        .split(|ch: char| ch.is_whitespace())
        .any(|part| part.eq_ignore_ascii_case("mcp"))
}

fn lock_pid() -> Option<u32> {
    let text = std::fs::read_to_string(data_dir().join("runtime").join("instance.json")).ok()?;
    let value: serde_json::Value = serde_json::from_str(&text).ok()?;
    let pid = value.get("pid").and_then(|item| item.as_u64())? as u32;
    if pid == 0 || is_bridge(pid) {
        None
    } else {
        Some(pid)
    }
}

fn listener_pid(port: u16) -> Option<u32> {
    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        let script = format!(
            "(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)"
        );
        let output = std::process::Command::new("powershell")
            .args(["-NoProfile", "-Command", &script])
            .creation_flags(CREATE_NO_WINDOW)
            .output()
            .ok()?;
        String::from_utf8_lossy(&output.stdout).trim().parse().ok()
    }
    #[cfg(not(windows))]
    {
        let output = std::process::Command::new("lsof")
            .args(["-nP", &format!("-iTCP:{port}"), "-sTCP:LISTEN", "-t"])
            .output()
            .ok()?;
        String::from_utf8_lossy(&output.stdout).lines().next()?.trim().parse().ok()
    }
}

fn release_listener(port: u16) {
    let token = read_token("human");
    if !token.is_empty() {
        let _ = http_exchange("POST", port, "/v1/runtime/stop", &token, "{\"confirmation\":true}");
        thread::sleep(Duration::from_millis(250));
    }
    if !port_open(port) {
        return;
    }
    // Только PID из замка ядра. Мост `uchenik-core mcp` сюда не попадает.
    if let Some(pid) = lock_pid() {
        stop_pid(pid);
        return;
    }
    if let Some(pid) = listener_pid(port) {
        if !is_bridge(pid) {
            stop_pid(pid);
        }
    }
}

fn ensure_core(app: &tauri::App) -> Result<(), std::io::Error> {
    let port = 8765u16;
    if let Some(health) = health_of(port, &read_token("human")) {
        if version_matches(&health) && health.get("role").and_then(|item| item.as_str()) == Some("human") {
            CORE_PORT.store(port, Ordering::SeqCst);
            return Ok(());
        }
        if health.get("name").and_then(|item| item.as_str()) == Some("uchenik") {
            release_listener(port);
            let start = Instant::now();
            while port_open(port) && start.elapsed() < Duration::from_secs(5) {
                thread::sleep(Duration::from_millis(100));
            }
        }
    }
    if port_open(port) {
        return Err(std::io::Error::other("Порт ядра занят. Второе ядро не запускаю."));
    }
    let command = app
        .shell()
        .sidecar("uchenik-core")
        .map_err(|err| std::io::Error::other(err.to_string()))?
        .env("NO_PROXY", "*")
        .env("no_proxy", "*")
        .env("UCHENIK_PORT", port.to_string());
    let (_events, child) = command.spawn().map_err(|err| std::io::Error::other(err.to_string()))?;
    CORE_PID.store(child.pid(), Ordering::SeqCst);
    std::mem::forget(_events);
    std::mem::forget(child);
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(8) {
        if let Some(health) = health_of(port, &read_token("human")) {
            if version_matches(&health) && health.get("role").and_then(|item| item.as_str()) == Some("human") {
                CORE_PORT.store(port, Ordering::SeqCst);
                return Ok(());
            }
        }
        thread::sleep(Duration::from_millis(40));
    }
    Err(std::io::Error::other("Своё ядро не ответило своей версией."))
}

fn explicit_exit(app: &tauri::AppHandle) {
    if QUITTING.swap(true, Ordering::SeqCst) {
        return;
    }
    let port = CORE_PORT.load(Ordering::SeqCst);
    let token = read_token("human");
    if port != 0 && !token.is_empty() {
        let _ = http_exchange("POST", port, "/v1/runtime/stop", &token, "{\"confirmation\":true}");
        thread::sleep(Duration::from_millis(200));
    }
    if port != 0 && port_open(port) {
        if let Some(pid) = lock_pid() {
            stop_pid(pid);
        } else {
            let spawned = CORE_PID.load(Ordering::SeqCst);
            if !is_bridge(spawned) {
                stop_pid(spawned);
            }
        }
    }
    app.exit(0);
}

fn install_tray(app: &tauri::AppHandle) -> tauri::Result<()> {
    use tauri::tray::TrayIconBuilder;
    let open = MenuItem::with_id(app, "tray-open", "Открыть", true, None::<&str>)?;
    let exit = MenuItem::with_id(app, "tray-exit", "Выход", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&open, &exit])?;
    let mut builder = TrayIconBuilder::with_id("uchenik-tray")
        .tooltip("Ученик")
        .menu(&menu)
        .show_menu_on_left_click(true)
        .on_menu_event(|app, event| dispatch_menu(app, event.id.as_ref()));
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone().to_owned());
    }
    builder.build(app)?;
    Ok(())
}

fn dispatch_menu(app: &tauri::AppHandle, id: &str) {
    if id == "tray-open" {
        if let Some(window) = app.get_webview_window("main") {
            let _ = window.show();
            let _ = window.set_focus();
        }
        return;
    }
    if id == "tray-exit" || id == "app-exit" || id == "file-exit" {
        explicit_exit(app);
    }
}

#[tauri::command]
fn session_token() -> String {
    read_token("human")
}

#[tauri::command]
fn pick_import(app: tauri::AppHandle) -> Option<String> {
    let picked = app
        .dialog()
        .file()
        .set_title("Выберите папку с учебными материалами")
        .blocking_pick_folder()?;
    let port = CORE_PORT.load(Ordering::SeqCst);
    let token = read_token("picker");
    if port == 0 || token.is_empty() {
        return None;
    }
    let body = serde_json::json!({ "path": picked.to_string() }).to_string();
    let raw = http_exchange("POST", port, "/v1/grants", &token, &body);
    let parsed: serde_json::Value = serde_json::from_str(&raw).ok()?;
    parsed.get("grant").and_then(|item| item.as_str()).map(str::to_string)
}

fn core_origin() -> String {
    format!("http://127.0.0.1:{}", CORE_PORT.load(Ordering::SeqCst))
}

fn apply_shot_size(window: &tauri::WebviewWindow, page: &str) {
    let from_env = std::env::var("UCHENIK_WINDOW").unwrap_or_default();
    let spec = if page == "home-1024" { "1024x640" } else { from_env.as_str() };
    let Some((width, height)) = spec.split_once('x') else {
        return;
    };
    let Ok(width) = width.parse::<f64>() else {
        return;
    };
    let Ok(height) = height.parse::<f64>() else {
        return;
    };
    if !(320.0..=4000.0).contains(&width) || !(240.0..=4000.0).contains(&height) {
        return;
    }
    let _ = window.set_size(tauri::Size::Logical(tauri::LogicalSize { width, height }));
}

fn fit_work_area(app: &tauri::App) {
    let Some(window) = app.get_webview_window("main") else {
        return;
    };
    let Ok(Some(monitor)) = window.current_monitor() else {
        return;
    };
    let area = monitor.work_area();
    let scale = monitor.scale_factor();
    if scale <= 0.0 {
        return;
    }
    let max_width = area.size.width as f64 / scale;
    let max_height = area.size.height as f64 / scale;
    let width = 1200_f64.min((max_width - 24.0).max(640.0));
    let height = 800_f64.min((max_height - 24.0).max(480.0));
    let _ = window.set_size(tauri::Size::Logical(tauri::LogicalSize { width, height }));
}

fn open_start_page(app: &tauri::App) {
    let Ok(page) = std::env::var("UCHENIK_START_PAGE") else {
        return;
    };
    let origin = core_origin();
    let url = match page.as_str() {
        "ready" => format!("{origin}/?page=home&ready=1"),
        "wizard" => format!("{origin}/?page=home&wizard=1"),
        "home-dark" => format!("{origin}/?page=home&ready=1&theme=dark"),
        "home-1024" => format!("{origin}/?page=home&ready=1"),
        "float" => format!("{origin}/float.html"),
        "shtirlits" => format!("{origin}/?page=learning&open=01-shtirlits"),
        "opis" => format!("{origin}/?page=learning&kurs=opis"),
        "predlozheniya" => format!("{origin}/?page=learning&kurs=predlozheniya"),
        "home" | "connect" | "learning" | "notes" | "settings" | "activity" | "chat" | "knowledge"
        | "skills" | "development" | "telegram" => format!("{origin}/?page={page}"),
        _ => return,
    };
    let Some(window) = app.get_webview_window("main") else {
        return;
    };
    if let Ok(url) = url.parse() {
        let _ = window.navigate(url);
    }
    apply_shot_size(&window, &page);
    if page == "float" {
        show_float(app.handle());
    }
}

fn main() {
    #[cfg(target_os = "macos")]
    prefer_russian_menus();
    tauri::Builder::default()
        .on_permission_request(|webview, kind| {
            // Windows (WebView2) и Mac спрашивают разрешение у окна.
            // Микрофон разрешаем только своей странице на этом компьютере.
            use tauri::webview::{PermissionKind, PermissionResponse};
            if kind != PermissionKind::Microphone {
                return PermissionResponse::Default;
            }
            match webview.url() {
                Ok(url) if matches!(url.host_str(), Some("127.0.0.1") | Some("localhost")) => {
                    PermissionResponse::Allow
                }
                _ => PermissionResponse::Deny,
            }
        })
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .on_menu_event(|app, event| dispatch_menu(app, event.id.as_ref()))
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" && !QUITTING.load(Ordering::SeqCst) {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .invoke_handler(tauri::generate_handler![pick_folder, pick_import, session_token, open_float, float_compact, float_restore])
        .setup(|app| {
            install_tray(app.handle())?;
            if !cfg!(debug_assertions) {
                ensure_core(app)?;
                if let Some(window) = app.get_webview_window("main") {
                    if let Ok(url) = core_origin().parse() {
                        let _ = window.navigate(url);
                    }
                }
            }
            fit_work_area(app);
            open_start_page(app);
            #[cfg(target_os = "macos")]
            install_russian_menu(app.handle())?;
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("не удалось открыть окно Ученика")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if !QUITTING.swap(true, Ordering::SeqCst) {
                    let port = CORE_PORT.load(Ordering::SeqCst);
                    let token = read_token("human");
                    if port != 0 && !token.is_empty() {
                        let _ = http_exchange("POST", port, "/v1/runtime/stop", &token, "{\"confirmation\":true}");
                    }
                }
            }
        });
}

#[cfg(test)]
mod tests {
    use super::float_on_top_allowed;

    #[test]
    fn float_is_not_on_top_without_native_proof() {
        std::env::remove_var("UCHENIK_FLOAT_ONTOP_PROVEN");
        assert!(!float_on_top_allowed());
        std::env::set_var("UCHENIK_FLOAT_ONTOP_PROVEN", "win+mac");
        assert!(float_on_top_allowed());
        std::env::remove_var("UCHENIK_FLOAT_ONTOP_PROVEN");
    }
}
