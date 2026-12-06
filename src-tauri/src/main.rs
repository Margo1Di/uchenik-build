#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::sync::atomic::{AtomicU32, Ordering};
use std::thread;
use std::time::{Duration, Instant};

static CORE_PID: AtomicU32 = AtomicU32::new(0);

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
        let _ = std::process::Command::new("powershell")
            .args([
                "-NoProfile",
                "-Command",
                "Get-Process | Where-Object { $_.ProcessName -like 'uchenik-core*' } | Stop-Process -Force",
            ])
            .creation_flags(CREATE_NO_WINDOW)
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .status();
    }
}

fn wait_for_core() -> bool {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(8) {
        if TcpStream::connect("127.0.0.1:8765").is_ok() {
            return true;
        }
        thread::sleep(Duration::from_millis(40));
    }
    false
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
    let url = match page.as_str() {
        "ready" => "http://127.0.0.1:8765/?page=home&ready=1".to_string(),
        "shtirlits" => "http://127.0.0.1:8765/?page=learning&open=01-shtirlits".to_string(),
        "opis" => "http://127.0.0.1:8765/?page=learning&kurs=opis".to_string(),
        "predlozheniya" => "http://127.0.0.1:8765/?page=learning&kurs=predlozheniya".to_string(),
        "home" | "connect" | "learning" | "notes" | "settings" | "activity" | "chat" | "knowledge"
        | "skills" | "development" | "telegram" => format!("http://127.0.0.1:8765/?page={page}"),
        _ => return,
    };
    let Some(window) = app.get_webview_window("main") else {
        return;
    };
    if let Ok(url) = url.parse() {
        let _ = window.navigate(url);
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
        .invoke_handler(tauri::generate_handler![pick_folder])
        .setup(|app| {
            if !cfg!(debug_assertions) {
                stop_stray_cores();
                thread::sleep(Duration::from_millis(300));
                let busy = std::net::TcpStream::connect_timeout(
                    &"127.0.0.1:8765".parse().unwrap(),
                    Duration::from_millis(200),
                )
                .is_ok();
                if !busy {
                    let command = app
                        .shell()
                        .sidecar("uchenik-core")
                        .map_err(|err| std::io::Error::other(err.to_string()))?
                        .env("NO_PROXY", "*")
                        .env("no_proxy", "*")
                        .env("UCHENIK_PARENT_PID", std::process::id().to_string());
                    let (_events, child) = command.spawn().map_err(|err| std::io::Error::other(err.to_string()))?;
                    CORE_PID.store(child.pid(), Ordering::SeqCst);
                    std::mem::forget(_events);
                    std::mem::forget(child);
                    if !wait_for_core() {
                        eprintln!("Ядро не открыло порт 8765 за 8 секунд.");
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
