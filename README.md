# 🌌 Arviine — Desktop Agentic AI Assistant

Arviine adalah asisten AI desktop pintar (*agentic AI desktop assistant*) yang dirancang khusus untuk ekosistem **Fedora Linux** dengan Wayland compositor **Niri** dan shell **Quickshell**.

Visual Arviine tampil sebagai entitas liontin jam magis (*pocket-watch orb*) yang melayang di layar, dengan kupu-kupu biru yang bernapas lembut, disertai panel obrolan modern yang kaya fitur.

---

## 🎯 Fitur Utama

- **ReAct Loop & Tool Calling Mandiri:** Mampu menjalankan rantai penalaran dan pemanggilan tool OpenAI-compatible hingga tuntas.
- **Tingkat Keamanan Berlapis (S1–S16):**
  - **`safe` (Otomatis):** Pembacaan status sistem (`get_time`, `get_volume`, `get_brightness`, `get_windows`, `get_workspaces`, `read_file`, `recall`).
  - **`notify` (Diumumkan + Jeda Batal + Urungkan):** Pengendalian volume (`set_volume`), kecerahan (`set_brightness`), peluncuran aplikasi terverifikasi (`open_app`), pemindahan dan pemfokusan window (`focus_window`, `move_window_to_workspace`), serta penutupan window (`close_window`) dengan jeda batal (grace period) dan tombol *Urungkan* (Undo).
  - **`confirm` (Wajib Persetujuan Pengguna):** Operasi penulisan file (`write_file`), penyimpanan memori jangka panjang (`remember`), penghapusan memori (`forget`), dan eskalasi otomatis jika penutupan window tidak ada dalam allowlist atau berisiko tinggi.
- **Sistem Sesi Lengkap & Persisten:**
  - Database SQLite WAL di `~/.local/state/arviine/arviine.db`.
  - Slash command `/session`, `/sessions`, `/resume <id>`, `/new`, `/clear`.
  - Pemilih sesi grafis (Session Picker Overlay) di panel chat untuk berpindah sesi dan melanjutkan percakapan tanpa kehilangan konteks.
- **Memori Jangka Panjang (Long-Term Memory FTS5):**
  - Penyimpanan preferensi dan fakta permanen dengan pencarian cepat BM25 melalui SQLite FTS5.
  - Injeksi aman ke konteks prompt prompt builder dengan pembungkusan data tak tepercaya (S8 prompt injection prevention).
- **Audit Logging Terstruktur:** Log aksi per giliran di `~/.local/state/arviine/actions.log` (JSONL, permission 0600, dengan rotasi otomatis).
- **Integrasi Systemd User Unit:** Layanan auto-start dan auto-restart berbasis `graphical-session.target`.

---

## 🛠️ Prasyarat Sistem

1. **Sistem Operasi:** Fedora Linux 40/41/Rawhide (Wayland).
2. **Compositor:** [Niri](https://github.com/YaLTeR/niri).
3. **Shell / UI Framework:** [Quickshell](https://outfoxxed.me/quickshell/).
4. **Python:** 3.11+ (disertai paket `python3-pip`, `python3-devel`).
5. **Utilitas Sistem:**
   - `wpctl` (WirePlumber / PipeWire audio control).
   - `brightnessctl` (Pengendalian kecerahan backlight).
   - `niri` (CLI kontrol IPC compositor).

---

## 🚀 Instalasi dari Nol

### 1. Klon Repositori & Buat Virtualenv

```bash
cd /home/aruthtale/Projects/ARPROJECT/Arviine

# Buat virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Instal dependensi dan paket arviine dalam mode editable
pip install --upgrade pip
pip install -e .
pip install pytest pytest-asyncio
```

### 2. Konfigurasi Lingkungan

Salin template konfigurasi dan file `.env`:

```bash
mkdir -p ~/.config/arviine

# Salin file konfigurasi utama
cp config.example.yaml ~/.config/arviine/config.yaml

# Salin dan isi API key model
cp .env.example ~/.config/arviine/.env
```

Edit `~/.config/arviine/config.yaml` dan sesuaikan preset LLM yang digunakan (misal `9router-go` pada port `20130` atau model langsung).

---

## 💻 Menjalankan Arviine

### Mode Pengembangan (Live Output & Hot Reload)

Jalankan script dev runner yang menyalakan daemon Core dan Quickshell UI secara simultan:

```bash
./scripts/dev-run.sh
```

### Mode Background / Systemd User Services

Arviine telah menyediakan unit layanan systemd user untuk start otomatis saat login grafis Niri:

```bash
# Pasang service ke ~/.config/systemd/user/
./scripts/install-services.sh

# Aktifkan dan jalankan
systemctl --user enable --now arviine-core.service
systemctl --user enable --now arviine-ui.service

# Cek status layanan
systemctl --user status arviine-core.service
journalctl --user -u arviine-core -f
```

---

## 💬 Perintah Chat & Pintasan (Slash Commands)

Ketikkan perintah berikut langsung di input chat panel:

- `/sessions` — Membuka antarmuka pemilihan riwayat sesi percakapan sebelumnya.
- `/resume <session_id>` — Melanjutkan percakapan pada ID sesi tertentu.
- `/new [judul]` — Membuat sesi percakapan baru yang bersih.
- `/session` — Menampilkan informasi ringkas dan statistik sesi yang sedang aktif.
- `/compact` — Merangkum riwayat lama menjadi ringkasan agar konteks LLM tetap ringan; pesan asli tetap tersimpan. Compact juga berjalan otomatis saat estimasi token riwayat melewati ambang `agent.compact_threshold_tokens`.
- `/clear` — Membersihkan seluruh riwayat pesan pada sesi saat ini.
- `/model [nama_model]` — Melihat atau mengganti model LLM yang sedang aktif.
- `/models` — Menampilkan daftar model yang tersedia pada endpoint LLM.

---

## 🧪 Pengujian Otomatis

Jalankan rangkaian tes lengkap (Policy Gate, Sesi, FTS5 Memory, Rate Limit, Aksi, Eskalasi Keamanan, dan Kompaksi Konteks):

```bash
source .venv/bin/activate
PYTHONPATH=src pytest -v
```

## 🖥️ Main App Tauri (Fase 6 — slice 1 + settings)

Main app adalah klien NDJSON kedua ke Core yang sama dengan panel Quickshell.

```bash
cd app
pnpm install
pnpm tauri dev
```

Sudah ada: koneksi socket + handshake, streaming token, Stop, daftar sesi (new/resume), slash command (Core yang mem-parsing), autocomplete `/`, dan Settings provider. Settings mendukung 9router, 9router-go, URL custom, Gemini API; ganti preset/model langsung dipakai Core tanpa restart. Tombol **Test Connection** memanggil `GET /models`. API key tidak pernah dikirim balik ke UI — hanya mask `****` — dan disimpan di `~/.config/arviine/.env` dengan izin 0600.

Screenshot dan transcript markdown/kartu tool menyusul.

Untuk launcher desktop, jalankan `pnpm tauri build` sekali. Binary hasil `cargo build --release` biasa masih memuat `devUrl` `localhost:1420` dan akan gagal bila Vite tidak jalan. Launcher otomatis memakai binary hasil `pnpm tauri build` bila tersedia, kalau tidak fall back ke `pnpm tauri dev`.

## 📏 Aturan Wajib

Setiap perubahan kode wajib mengikuti [`docs/CLEAN_CODE.md`](docs/CLEAN_CODE.md): aturan clean code, gerbang verifikasi (`pytest` + Semgrep), dan checklist keamanan OWASP Top 10:2025. Fitur baru di luar PRD harus dibahas dulu, tidak langsung dieksekusi.

## 📦 Status Proyek & Cara Melanjutkan

Snapshot per Desember 2026. Referensi lengkap ada di [`prd-agentic-v2.2.md`](prd-agentic-v2.2.md) dan [`ENVIRONMENT.md`](ENVIRONMENT.md).

**Sudah jalan:** Core daemon (ReAct loop, policy gate S1–S16, audit log), 13 tool, sesi SQLite + slash command, memori FTS5, kompaksi konteks, panel Quickshell, dan main app Tauri (chat, history, settings provider).

**Belum selesai (Fase 6):** tool `take_screenshot` via xdg-desktop-portal, transcript tool-call markdown/kartu di main app, hardening systemd bertahap, kontrol input global.

**Lanjut dari clone:**

```bash
git clone https://github.com/Aruthtales/Arviine.git && cd Arviine
python3 -m venv .venv && source .venv/bin/activate
pip install -e . && pip install pytest pytest-asyncio
cp config.example.yaml ~/.config/arviine/config.yaml
cp .env.example ~/.config/arviine/.env   # isi ARVIINE_LLM_API_KEY
PYTHONPATH=src pytest -v                 # baseline harus hijau
```

Build artefak (`app/src-tauri/target/`, `node_modules`, `.venv`) tidak ikut repo — regenerasi dengan `pnpm install` dan `pnpm tauri build`.
