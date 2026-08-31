//! 壳装配：窗口、sidecar 启动、backend_port 命令、退出清理。零业务逻辑。

mod sidecar;

use std::sync::Mutex;
use tauri::Manager;

/// 前端 invoke('backend_port') 的命令：从 managed state 取 sidecar 端口。
/// state 在 sidecar 启动完成后才 manage——更早的 invoke 会失败，
/// 前端 platform 层的约定是先等 backend:ready 事件再取。
#[tauri::command]
fn backend_port(state: tauri::State<Mutex<sidecar::Sidecar>>) -> Option<u16> {
    state.lock().unwrap().port()
}

pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let handle = app.handle().clone();
            tauri::async_runtime::spawn(async move {
                let sc = sidecar::Sidecar::start(&handle).await;
                handle.manage(Mutex::new(sc));
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![backend_port])
        .build(tauri::generate_context!())
        .expect("error while building tauri application")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                if let Some(state) = app.try_state::<Mutex<sidecar::Sidecar>>() {
                    state.lock().unwrap().kill();
                }
            }
        });
}
