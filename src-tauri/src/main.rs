#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
#[cfg(windows)]
use std::os::windows::process::CommandExt;
use std::net::TcpStream;
use std::sync::atomic::{AtomicU16, AtomicU32, Ordering};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

static CORE_PID: AtomicU32 = AtomicU32::new(0);
static CORE_PORT: AtomicU16 = AtomicU16::new(8765);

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
        &[&PredefinedMenuItem::quit(app, Some("Завершить Ученик"))?],
    )?;
    let file = Submenu::with_items(
        app,
        "Файл",
        true,
        &[
            &PredefinedMenuItem::close_window(app, Some("Закрыть окно"))?,
            &PredefinedMenuItem::quit(app, Some("Завершить Ученик"))?,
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

fn stop_stray_cores() {
    #[cfg(windows)]
    {
        const CREATE_NO_WINDOW: u32 = 0x08000000;
        let me = std::process::id();
        let script = format!(
            "Get-Process | Where-Object {{ $_.ProcessName -like 'uchenik*' -and $_.Id -ne {me} }} | Stop-Process -Force"
        );
        let _ = std::process::Command::new("powershell")
            .args(["-NoProfile", "-Command", &script])
            .creation_flags(CREATE_NO_WINDOW)
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .status();
    }
}

fn port_open(port: u16) -> bool {
    let address = std::net::SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&address, Duration::from_millis(200)).is_ok()
}

fn health_text(port: u16) -> String {
    let address = std::net::SocketAddr::from(([127, 0, 0, 1], port));
    let mut stream = match TcpStream::connect_timeout(&address, Duration::from_millis(400)) {
        Ok(stream) => stream,
        Err(_) => return String::new(),
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(800)));
    if stream
        .write_all(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
        .is_err()
    {
        return String::new();
    }
    let mut body = Vec::new();
    let _ = stream.read_to_end(&mut body);
    String::from_utf8_lossy(&body).into_owned()
}

fn core_is_ours(port: u16, token: &str) -> bool {
    let body = health_text(port);
    let named = body.contains("\"name\": \"uchenik\"") || body.contains("\"name\":\"uchenik\"");
    let stamped = body.contains(&format!("\"token\": \"{token}\"")) || body.contains(&format!("\"token\":\"{token}\""));
    named && stamped
}

fn wait_until_ours(port: u16, token: &str) -> bool {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(8) {
        if core_is_ours(port, token) {
            return true;
        }
        thread::sleep(Duration::from_millis(40));
    }
    false
}

fn free_port() -> u16 {
    std::net::TcpListener::bind("127.0.0.1:0")
        .and_then(|listener| listener.local_addr())
        .map(|addr| addr.port())
        .unwrap_or(8765)
}

fn note_runtime(port: u16, token: &str) {
    let dir = std::env::temp_dir();
    let _ = std::fs::write(dir.join("uchenik-port.txt"), port.to_string());
    let _ = std::fs::write(dir.join("uchenik-token.txt"), token);
}

fn new_token() -> String {
    let mut bytes = [0u8; 16];
    #[cfg(windows)]
    unsafe {
        #[link(name = "advapi32")]
        extern "system" {
            fn SystemFunction036(buffer: *mut u8, length: u32) -> u8;
        }
        SystemFunction036(bytes.as_mut_ptr(), 16);
    }
    #[cfg(not(windows))]
    {
        let _ = std::fs::File::open("/dev/urandom").and_then(|mut file| file.read_exact(&mut bytes));
    }
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

#[cfg(windows)]
fn assign_job(pid: u32) {
    use std::ffi::c_void;
    #[repr(C)]
    struct BasicLimit {
        per_process: i64,
        per_job: i64,
        limit_flags: u32,
        _pad: u32,
        min_ws: usize,
        max_ws: usize,
        active: u32,
        _pad2: u32,
        affinity: usize,
        priority: u32,
        scheduling: u32,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateJobObjectW(attrs: *mut c_void, name: *const u16) -> *mut c_void;
        fn SetInformationJobObject(job: *mut c_void, class: i32, info: *const c_void, len: u32) -> i32;
        fn AssignProcessToJobObject(job: *mut c_void, process: *mut c_void) -> i32;
        fn OpenProcess(access: u32, inherit: i32, pid: u32) -> *mut c_void;
        fn CloseHandle(handle: *mut c_void) -> i32;
    }
    unsafe {
        let job = CreateJobObjectW(std::ptr::null_mut(), std::ptr::null());
        if job.is_null() {
            return;
        }
        let mut info = std::mem::zeroed::<BasicLimit>();
        info.limit_flags = 0x2000;
        SetInformationJobObject(
            job,
            2,
            &info as *const BasicLimit as *const c_void,
            std::mem::size_of::<BasicLimit>() as u32,
        );
        let process = OpenProcess(0x0100 | 0x0001, 0, pid);
        if !process.is_null() {
            AssignProcessToJobObject(job, process);
            CloseHandle(process);
        }
        // Ручка живёт до конца окна: закрытие процесса закрывает её и гасит детей.
        std::mem::forget(job);
    }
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
        .invoke_handler(tauri::generate_handler![pick_folder, open_float, float_compact, float_restore])
        .setup(|app| {
            if !cfg!(debug_assertions) {
                let token = new_token();
                stop_stray_cores();
                thread::sleep(Duration::from_millis(400));
                let mut port = 8765u16;
                if port_open(port) && !core_is_ours(port, &token) {
                    stop_stray_cores();
                    let start = Instant::now();
                    while port_open(port) && start.elapsed() < Duration::from_secs(5) {
                        thread::sleep(Duration::from_millis(100));
                    }
                    if port_open(port) {
                        port = free_port();
                    }
                }
                if !core_is_ours(port, &token) {
                    let command = app
                        .shell()
                        .sidecar("uchenik-core")
                        .map_err(|err| std::io::Error::other(err.to_string()))?
                        .env("NO_PROXY", "*")
                        .env("no_proxy", "*")
                        .env("UCHENIK_TOKEN", &token)
                        .env("UCHENIK_PORT", port.to_string())
                        .env("UCHENIK_PARENT_PID", std::process::id().to_string());
                    let (_events, child) = command.spawn().map_err(|err| std::io::Error::other(err.to_string()))?;
                    let pid = child.pid();
                    CORE_PID.store(pid, Ordering::SeqCst);
                    #[cfg(windows)]
                    assign_job(pid);
                    std::mem::forget(_events);
                    std::mem::forget(child);
                    if !wait_until_ours(port, &token) {
                        eprintln!("Своё ядро не ответило своим секретом.");
                    }
                }
                CORE_PORT.store(port, Ordering::SeqCst);
                note_runtime(port, &token);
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
        .run(|_app, event| {
            if let tauri::RunEvent::Exit = event {
                stop_pid(CORE_PID.load(Ordering::SeqCst));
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
