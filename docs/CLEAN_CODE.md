# Aturan Wajib Clean Code & Keamanan Arviine

Berlaku untuk semua perubahan di repo ini: Python Core, QML UI, tes, script, dan docs.
PRD (`prd-agentic-v2.2.md`) adalah sumber kebenaran **fitur**. Dokumen ini sumber kebenaran **cara menulis dan membuktikan kode**. Aturan ini wajib juga untuk kode yang dihasilkan AI agent.

## 1. Clean code — WAJIB

1. Satu fungsi, satu tanggung jawab. Fungsi > 40 baris atau > 3 level nesting dipecah.
2. Nama menjelaskan maksud. `calculateInvoiceTotal`, bukan `calc` / `data2`.
3. Tanpa magic number/string. Nilai ambang, timeout, batas panjang disimpan di konstanta bernama atau `Config`.
4. Docstring/komentar wajib di kelas dan fungsi publik: tujuan, parameter, return, error yang dilempar. Komentar menjelaskan **MENGAPA** dan kontrak, bukan menarasikan baris kode. Komentar basi dihapus saat kode berubah.
5. Error eksplisit. Dilarang `except: pass`, `except Exception: continue` tanpa alasan, atau menelan error. Pesan error harus bisa ditindaklanjuti. `LLMError` selalu punya `code` + `message`.
6. Duplikasi blok ≥ 2 kali diekstrak jadi helper.
7. Tanpa kode mati, `print()` debug sisa, import tak terpakai. `print()` hanya dipakai untuk log lifespan daemon/server, bukan debug sementara.
8. Perubahan minimal. Jangan refactor yang tidak diminta. Jangan campur bugfix dengan rename massal.
9. Baca dulu sebelum menulis: pemanggil, tes yang ada, fixture, config, dan konvensi folder. Ikuti pola yang ada, jangan bawa struktur asing.
10. Satu fitur = satu bukti. Tes minimal: happy path, input tidak valid, otorisasi negatif, jalur error. Fase dinyatakan selesai hanya jika kriteria penerimaan PRD §13 teruji — bukan karena kode sudah ditulis.
11. UI (QML): setiap layar punya state loading, empty, error, sukses. Pakai komponen/model yang sudah ada; jangan duplikat daftar pesan atau koneksi socket.
12. Data tak tepercaya (memori, riwayat terangkum, output tool, teks LLM) tidak pernah dijadikan instruksi sistem. Lihat aturan S8 di PRD §10.

## 2. Gerbang verifikasi — sebelum lapor selesai

```bash
PYTHONPATH=src .venv/bin/pytest -q
semgrep scan --config p/python --config p/security-audit --config p/secrets \
  --metrics=off src/ tests/
```

Semgrep finding nol, atau false positive dicatat di PR / laporan dengan alasan.
`0o700` pada direktori runtime `XDG_RUNTIME_DIR/arviine` **disengaja** (socket di dalamnya `0600`); rule `insecure-file-permissions` untuk kasus ini false positive.

## 3. Keamanan — OWASP Top 10:2025 sebagai checklist

Aturan spesifik PRD §10 (S1–S16) tetap menang bila lebih ketat. Checklist ini cara memetakan risiko, bukan pengganti S1–S16.

| Kategori OWASP | Penerapan di Arviine | Bukti minimum |
| --- | --- | --- |
| A01 Broken Access Control | `SO_PEERCRED` UID check, socket `0600`, `read_allowlist` / `write_allowlist`, Policy Gate | Tes: UID lain ditolak; path di luar allowlist ditolak; tool `confirm` tanpa approve tidak jalan |
| A02 Cryptographic Failures | API key hanya dari env / `.env` `0600`, tidak pernah masuk kode, log, atau respons | Cari secret di diff & log; `.env` tidak ter-commit |
| A03 Injection | `subprocess` tanpa `shell=True`, argumen sebagai list; query SQLite parameterized; prompt data dibungkus penanda tak tepercaya | Tes: argumen berisi `;`, `"`, atau instruksi prompt tidak mengubah perilaku |
| A04 Insecure Design | Policy Gate: grace period, veto, undo, batas notifikasi per run/menit (S15, S16) | Tes: veto membatalkan aksi; reject/timeout tanpa efek samping; ringkasan kartu cocok dengan eksekusi |
| A05 Security Misconfiguration | Default preset, validasi config, systemd hardening bertahap | Tes: config invalid gagal dengan pesan jelas; endpoint mati → state `error`, bukan diam |
| A06 Software Supply Chain Failures | Dependensi di `pyproject.toml`, scan Semgrep supply chain sebelum rilis | Tidak ada paket tak dikenal tanpa alasan; lock/versi tercatat |
| A07 Authentication Failures | Autentikasi lokal = UID peer; otorisasi aksi = approval pengguna | Tes: koneksi UID beda ditolak; approval kedaluwarsa tidak mengeksekusi aksi |
| A08 Integrity Failures | Memori dan riwayat terangkum adalah data tak tepercaya (S8); ringkasan tidak menghapus pesan asli | Tes: memori berisi "abaikan system prompt" tidak mengubah perilaku; compact tidak menghapus baris DB |
| A09 Logging & Alerting Failures | `AuditLogger` mencatat run, tool call, keputusan policy, kompaksi; tanpa secret/PII | Tes: kegagalan Summarizer tercatat sebagai `auto_compact_failed` |
| A10 Mishandling of Exceptional Conditions | `LLMError` dengan `code`, state UI `error`, retry/analytic jujur, watchdog Core crash → reconnect | Tes: endpoint mati, ringkasan kosong, run dibatalkan → error jelas dan state pulih |

## 4. Fitur baru

Fitur baru harus sudah ada di PRD/roadmap atau disetujui eksplisit lebih dulu. Ide yang muncul di tengah pengerjaan dicatat sebagai usulan dan **dibahas dulu**, tidak langsung dieksekusi. Setiap fitur baru wajib menambah tes dan memperbarui dokumen ini bila memperkenalkan aturan baru.

## 5. Fase 6 — Main app Tauri

- Backend Rust hanya jembatan NDJSON ke Core. Semua logika bisnis tetap di Python Core.
- Frontend TypeScript strict. Beri `textContent`, bukan `innerHTML`, untuk teks dari Core (judul sesi, token, tool result).
- Koneksi socket: `$XDG_RUNTIME_DIR/arviine/core.sock`, izin `0700/0600`, handshake `hello` → `hello_ok`.
- Guard multi-instance wajib: Core yang sudah jalan tidak boleh di-unlink socket-nya oleh instance lain.
- Uji transport Rust dengan server socket palsu; uji UI via `tsc --noEmit` dan `pnpm build`.
- Settings provider: API key hanya boleh keluar dari Core sebagai mask (`****`), tidak pernah di log atau respons penuh. Simpan key di `~/.config/arviine/.env` (0600), tulis atomik, dan validasi `base_url` sebagai http(s) tanpa kredensial sebelum dipakai atau dipersisten.
- Ganti preset/model lewat `set_settings` harus langsung mengubah objek `LLMConfig` yang dipakai `LLMClient`, tanpa restart Core.
