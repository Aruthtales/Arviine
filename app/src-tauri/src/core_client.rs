//! Klien NDJSON ke Arviine Agent Core lewat Unix socket (PRD §6.1–6.3).
//! Transport dipisah dari Tauri agar bisa dites tanpa window.

use std::path::PathBuf;
use std::time::Duration;

use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
use tokio::net::UnixStream;
use tokio::sync::mpsc;

/// Jeda tetap sebelum coba reconnect setelah putus.
const RECONNECT_DELAY: Duration = Duration::from_secs(2);

/// Path socket sesuai PRD §6.3: `$XDG_RUNTIME_DIR/arviine/core.sock`.
pub fn socket_path() -> PathBuf {
    let runtime = std::env::var("XDG_RUNTIME_DIR")
        .unwrap_or_else(|_| format!("/run/user/{}", unsafe { libc::getuid() }));
    PathBuf::from(runtime).join("arviine").join("core.sock")
}

/// Loop koneksi: connect → hello → baca NDJSON + teruskan pesan keluar.
/// `on_message` menerima setiap pesan Core, plus event sintetis `_disconnected`.
/// Berakhir hanya bila channel outbound ditutup (app shutdown).
pub async fn run_connection<F>(path: PathBuf, mut outbound: mpsc::Receiver<Value>, mut on_message: F)
where
    F: FnMut(Value) + Send + 'static,
{
    loop {
        match UnixStream::connect(&path).await {
            Ok(stream) => {
                let (read_half, mut write_half) = stream.into_split();
                let hello = json!({"type": "hello", "v": 1, "client": "arviine-app"});
                if write_line(&mut write_half, &hello).await.is_err() {
                    on_message(json!({"type": "_disconnected"}));
                    tokio::time::sleep(RECONNECT_DELAY).await;
                    continue;
                }
                let mut lines = BufReader::new(read_half).lines();
                loop {
                    tokio::select! {
                        line = lines.next_line() => match line {
                            Ok(Some(l)) => {
                                if let Ok(v) = serde_json::from_str::<Value>(&l) {
                                    on_message(v);
                                }
                            }
                            _ => break, // Core menutup koneksi
                        },
                        msg = outbound.recv() => match msg {
                            Some(v) => {
                                if write_line(&mut write_half, &v).await.is_err() {
                                    break;
                                }
                            }
                            None => return, // channel ditutup → selesai
                        },
                    }
                }
                on_message(json!({"type": "_disconnected"}));
            }
            Err(_) => on_message(json!({"type": "_disconnected"})),
        }
        tokio::time::sleep(RECONNECT_DELAY).await;
    }
}

/// Tulis satu objek JSON sebagai satu baris NDJSON.
async fn write_line(
    writer: &mut tokio::net::unix::OwnedWriteHalf,
    value: &Value,
) -> std::io::Result<()> {
    let mut line = value.to_string();
    line.push('\n');
    writer.write_all(line.as_bytes()).await
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Arc, Mutex};
    use tokio::net::UnixListener;

    /// Uji end-to-end transport: handshake hello, terima pesan Core, kirim chat.
    #[tokio::test]
    async fn handshake_and_bidirectional_ndjson() {
        let sock = std::env::temp_dir().join(format!("arviine-test-{}.sock", std::process::id()));
        let _ = std::fs::remove_file(&sock);
        let listener = UnixListener::bind(&sock).unwrap();

        // Server palsu: jawab hello dengan hello_ok, lalu balas chat dengan token.
        let server = tokio::spawn(async move {
            let (stream, _) = listener.accept().await.unwrap();
            let (read_half, mut write_half) = stream.into_split();
            let mut lines = BufReader::new(read_half).lines();

            let hello: Value = serde_json::from_str(&lines.next_line().await.unwrap().unwrap()).unwrap();
            assert_eq!(hello["type"], "hello");
            write_line(&mut write_half, &json!({"type": "hello_ok", "v": 1, "model": "Z"})).await.unwrap();

            let chat: Value = serde_json::from_str(&lines.next_line().await.unwrap().unwrap()).unwrap();
            assert_eq!(chat["type"], "chat");
            assert_eq!(chat["text"], "halo");
            write_line(&mut write_half, &json!({"type": "token", "text": "hai"})).await.unwrap();
        });

        let received = Arc::new(Mutex::new(Vec::<Value>::new()));
        let sink = received.clone();
        let (tx, rx) = mpsc::channel::<Value>(8);
        let client = tokio::spawn(run_connection(sock.clone(), rx, move |v| {
            sink.lock().unwrap().push(v);
        }));

        tx.send(json!({"type": "chat", "text": "halo"})).await.unwrap();
        server.await.unwrap();

        // Beri waktu client membaca balasan, lalu hentikan loop reconnect-nya.
        tokio::time::sleep(Duration::from_millis(100)).await;
        client.abort();

        let msgs = received.lock().unwrap();
        assert!(msgs.iter().any(|m| m["type"] == "hello_ok"));
        assert!(msgs.iter().any(|m| m["type"] == "token" && m["text"] == "hai"));
        let _ = std::fs::remove_file(&sock);
    }
}
