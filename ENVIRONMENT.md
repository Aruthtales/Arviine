# Environment Verification — Arviine (Fase 0)

Dokumen ini mencatat hasil pengujian dan verifikasi lingkungan desktop Fedora + Niri + Noctalia untuk Arviine.

---

## 1. Fakta & Versi Sistem

| Komponen | Status / Versi | Terverifikasi Lewat | Catatan |
|---|---|---|---|
| **OS** | Fedora release 45 (Rawhide/development) x86_64 | `cat /etc/fedora-release` | Kernel Linux modern |
| **Compositor (Niri)** | `niri 26.04` | `niri --version` | Scrolling tiling Wayland compositor |
| **NIRI_SOCKET** | `/run/user/1000/niri.wayland-1.2457.sock` | `systemctl --user show-environment` | Aktif dan siap menerima IPC socket |
| **Python** | `Python 3.15.2` | `python3 --version` | Runtime Agent Core daemon |
| **Noctalia** | `v5.4.1` (PID 2594) | `noctalia --version`, `ps aux` | Berjalan sebagai binary mandiri (`/usr/bin/noctalia`), bukan `qs -c noctalia-shell` |
| **wpctl** | `/usr/bin/wpctl` (WirePlumber) | `which wpctl` | Kontrol volume audio PipeWire |
| **brightnessctl** | `brightnessctl 0.5` | `which brightnessctl` | Kontrol backlight layar |
| **playerctl** | `playerctl v2.4.1` | `which playerctl` | Kontrol MPRIS media playback |
| **Quickshell (`qs`)** | `Quickshell 0.3.2` | `qs --version` | Terpasang via Fedora COPR (`errornointernet/quickshell`) |
| **pytest** | Belum terpasang di sistem global | `which pytest` (not found) | Bisa dipasang via venv / dnf |

---

## 2. Sintaks Perintah yang Terverifikasi

### 2.1 Niri CLI (`niri msg`)
Socket: Menggunakan `NIRI_SOCKET` dari environment secara otomatis.

- **Daftar Window:**
  ```bash
  niri msg --json windows
  ```
  *Output:* JSON array berisi objek window (`id`, `title`, `app_id`, `pid`, `workspace_id`, `is_focused`, dll.).

- **Daftar Workspace:**
  ```bash
  niri msg --json workspaces
  ```
  *Output:* JSON array berisi objek workspace (`id`, `idx`, `output`, `is_focused`, `is_active`, dll.).

- **Fokus Window:**
  ```bash
  niri msg action focus-window --id <ID>
  ```

- **Tutup Window:**
  ```bash
  niri msg action close-window --id <ID>
  ```
  *(Jika `--id` tidak diberikan, menutup window yang sedang aktif/fokus).*

- **Pindah Window ke Workspace:**
  ```bash
  niri msg action move-window-to-workspace <REFERENCE> --window-id <WINDOW_ID>
  ```
  Contoh: `niri msg action move-window-to-workspace 2 --window-id 5`

- **Spawn Aplikasi:**
  ```bash
  niri msg action spawn -- <COMMAND> [ARGS...]
  ```
  Contoh: `niri msg action spawn -- firefox`

---

### 2.2 Audio (`wpctl`)

- **Baca Volume Sink Default:**
  ```bash
  wpctl get-volume @DEFAULT_AUDIO_SINK@
  ```
  *Output terverifikasi:* `Volume: 0.15` (atau jika mute: `Volume: 0.15 [MUTED]`).

- **Ubah Volume Sink Default:**
  ```bash
  wpctl set-volume @DEFAULT_AUDIO_SINK@ <N>%
  # atau dengan desimal:
  wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 0.30
  ```
  *Catatan:* Opsi `-l 1.0` membatasi agar volume tidak melebihi 100%.

---

### 2.3 Kecerahan Layar (`brightnessctl`)

- **Hak Akses Tanpa Sudo:** **Terverifikasi berhasil.** User dapat membaca dan mengubah kecerahan tanpa `sudo`. Device aktif: `intel_backlight`.
- **Baca Kecerahan (Persentase):**
  ```bash
  brightnessctl -P get
  ```
  *Output terverifikasi:* integer persentase (contoh: `10`).
- **Baca Kecerahan (Format Mesin):**
  ```bash
  brightnessctl -m
  ```
  *Output terverifikasi:* `intel_backlight,backlight,2400,10%,24000` (`device,class,current,percentage,max`).
- **Ubah Kecerahan:**
  ```bash
  brightnessctl set <N>%
  ```
  Contoh: `brightnessctl set 30%`.

---

## 3. Aplikasi yang Sedang Berjalan (Snapshot Fase 0)

Dari hasil eksekusi `niri msg --json windows`, teridentifikasi aplikasi aktif berikut:

| `app_id` | Judul / Kategori | Rekomendasi Policy Tier |
|---|---|---|
| `kitty` | Terminal emulator (`agy ~`) | **`confirm` (Wajib Approve, dilindungi dari salah tutup)** |
| `google-chrome` | Web Browser | Sesuai instruksi interaktif pengguna |
| `org.kde.dolphin` | File Manager | Sesuai instruksi interaktif pengguna |
| `com.ktechpit.whatsie` | WhatsApp Client | Sesuai instruksi interaktif pengguna |

#### Keputusan Alur Penutupan Aplikasi (Disepakati dengan Pengguna):
1. **Langkah 1 (Tampilkan Daftar):** Saat pengguna ingin menutup aplikasi, Arviine terlebih dahulu membaca dan menampilkan daftar window/aplikasi yang sedang aktif secara bernomor dan jelas.
2. **Langkah 2 (Seleksi Pengguna):** Pengguna menyebutkan aplikasi spesifik yang ingin ditutup (contoh: *"tutup dolphin dan chrome saja"*).
3. **Langkah 3 (Eksekusi Otomatis dengan Pengaman):** Arviine mengeksekusi penutupan hanya pada aplikasi yang disebutkan tersebut secara otomatis via `niri msg action close-window --id <ID>`.
4. **Pengaman:** Aksi didahului oleh résumé notifikasi dengan jeda pembatalan (5 detik). Aplikasi krusial (terminal/editor kode) tetap mendapatkan proteksi peringatan.

---

## 4. Status Quickshell & Spike

- **Status Quickshell:** **Terpasang dan terverifikasi** (`Quickshell 0.3.2`).
- **Spike 1 (UI Floating PanelWindow):**
  - **Teruji dan Berhasil 100%** via `qs -p spike/spike1_ui/`.
  - **Analisis & Solusi Bug "Hilang saat Digeser":**
    - *Penyebab:* Mengubah `margins` layer-shell Wayland secara langsung di dalam event `MouseArea` memicu loop umpan balik (feedback loop) koordinat relatif karena latensi sinkronisasi komposit. Akibatnya nilai margin meledak puluhan ribu piksel dan jendela terlempar keluar layar.
    - *Solusi Arsitektur:* Menggunakan `PanelWindow` transparan satu layar penuh yang dipadukan dengan **`mask: Region { item: orb }`**. Jendela layer-shell tetap diam, seluruh desktop di luar orb 100% tembus klik (*click-through*), dan orb digeser menggunakan sistem drag native QML yang dibatasi (*clamped*) oleh batas resolusi layar. Tidak akan pernah bisa terlempar atau hilang.
  - Berjalan di layer `WlrLayer.Top` dengan `ExclusionMode.Ignore`.
  - Terbukti tidak ter-tile oleh Niri dan tidak menggeser atau memperkecil window yang sedang aktif (`kitty`, `google-chrome`, `org.kde.dolphin`, `whatsie`).
- **Spike 2 (Transport Unix Socket NDJSON):**
  - **Teruji dan Berhasil 100%** antara daemon Python (`echo_server.py`) dan klien Quickshell (`shell.qml` via `Socket` + `SplitParser`).
  - Fitur keamanan SO_PEERCRED (verifikasi UID peer = UID daemon) terverifikasi berjalan sempurna (`pid=58266, uid=1000, gid=1000 -> ALLOWED`).
  - File permission socket `0600` terverifikasi.
  - Pertukaran pesan dua arah NDJSON (Quickshell kirim `ping` $\to$ Core balas `echo_response` $\to$ Quickshell parse sukses dan panggil `Qt.quit()`) berjalan sempurna tanpa error.

---

## 5. Keputusan yang Disepakati & Status Akhir Fase 0

1. **Alur Penutupan Aplikasi:** Disepakati model interaktif: Arviine memberikan list window/aplikasi terbuka terlebih dahulu $\to$ pengguna menentukan aplikasi target $\to$ Arviine menutup aplikasi tersebut secara otomatis dengan résumé + jeda 5 detik. Terminal dan editor kode dilindungi dari penutupan tak sengaja.
2. **Transport UI ↔ Core (D1):** Disepakati menggunakan **Unix Domain Socket + NDJSON** di `$XDG_RUNTIME_DIR/arviine/arviine.sock` dengan validasi `SO_PEERCRED`.
3. **Instalasi Quickshell:** Perintah membutuhkan autentikasi `sudo`. Pengguna menjalankan perintah instalasi di terminal lokal.
