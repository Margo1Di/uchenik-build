use std::net::TcpStream;
use std::thread;
use std::time::{Duration, Instant};

use tauri::Manager;
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_shell::ShellExt;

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

fn open_start_page(app: &tauri::App) {
    let Ok(page) = std::env::var("UCHENIK_START_PAGE") else {
        return;
    };
    if !matches!(
        page.as_str(),
        "home" | "connect" | "learning" | "notes" | "settings" | "activity" | "chat" | "knowledge" | "skills" | "development"
    ) {
        return;
    }
    let Some(window) = app.get_webview_window("main") else {
        return;
    };
    if let Ok(url) = format!("http://127.0.0.1:8765/?page={page}").parse() {
        let _ = window.navigate(url);
    }
}

fn main() {
    #[cfg(target_os = "macos")]
    prefer_russian_menus();
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![pick_folder])
        .setup(|app| {
            if !cfg!(debug_assertions) {
                let command = app.shell().sidecar("uchenik-core").map_err(|err| std::io::Error::other(err.to_string()))?;
                let (_events, child) = command.spawn().map_err(|err| std::io::Error::other(err.to_string()))?;
                std::mem::forget(child);
                if !wait_for_core() {
                    eprintln!("Ядро не открыло порт 8765 за 8 секунд.");
                }
            }
            open_start_page(app);
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("не удалось открыть окно Ученика");
}
