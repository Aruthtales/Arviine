//! Arviine main app: window Tauri + jembatan NDJSON ke Agent Core.
//! Semua logika bisnis tetap di Core; app ini hanya klien (PRD §7.3).

mod core_client;

use serde_json::{json, Value};
use std::sync::Arc;
use tauri::{AppHandle, Emitter, Manager, State};
use tokio::sync::{mpsc, Mutex};

/// Kanal pesan keluar ke Core; None berarti belum connect.
struct CoreState {
    tx: Arc<Mutex<Option<mpsc::Sender<Value>>>>,
}

/// Mulai loop koneksi sekali; pesan Core di-emit ke webview sebagai `core://message`.
async fn ensure_connected(app: AppHandle, tx: Arc<Mutex<Option<mpsc::Sender<Value>>>>) {
    let mut guard = tx.lock().await;
    if let Some(sender) = guard.as_ref() {
        // Frontend baru pasang listener; minta hello_ok lagi supaya statusnya segar.
        let _ = sender.send(json!({"type": "hello", "v": 1, "client": "arviine-app"})).await;
        return;
    }
    let (sender, receiver) = mpsc::channel::<Value>(32);
    *guard = Some(sender);
    let path = core_client::socket_path();
    eprintln!("[Arviine] Connecting to Core at {}", path.display());
    tauri::async_runtime::spawn(async move {
        core_client::run_connection(path, receiver, move |msg| {
            let _ = app.emit("core://message", msg);
        })
        .await;
    });
}

/// Dipanggil frontend; idempoten karena koneksi juga dimulai dari setup Rust.
#[tauri::command]
async fn core_connect(app: AppHandle, state: State<'_, CoreState>) -> Result<(), String> {
    ensure_connected(app, state.tx.clone()).await;
    Ok(())
}

/// Kirim satu pesan NDJSON ke Core (chat, cancel, approval, dst).
#[tauri::command]
async fn core_send(state: State<'_, CoreState>, msg: Value) -> Result<(), String> {
    let guard = state.tx.lock().await;
    match guard.as_ref() {
        Some(tx) => tx.send(msg).await.map_err(|e| e.to_string()),
        None => Err("Belum terhubung ke Core".into()),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .manage(CoreState { tx: Arc::new(Mutex::new(None)) })
        .setup(|app| {
            let handle = app.handle().clone();
            let tx = app.state::<CoreState>().tx.clone();
            tauri::async_runtime::spawn(async move {
                ensure_connected(handle, tx).await;
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![core_connect, core_send])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
