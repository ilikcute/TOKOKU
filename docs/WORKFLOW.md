# WORKFLOW — TOKOKU (Panduan Alur Kerja Pengembangan untuk AI Coding Agent)

> **Panduan Developer / AI Coding Agent** — apa yang harus dibaca, bagaimana alur kerja, dan aturan apa saja yang harus dipatuhi sebelum, selama, dan sesudah menulis kode untuk project **TOKOKU POS Kasir & Inventori Retail**.
>
> - Proyek: **Desktop App** POS Kasir & Inventori Retail (bukan web app) — GUI Tkinter/CustomTkinter di `desktop/` + backend FastAPI di `app/` + `main.py`.
> - Prinsip utama: **code-as-source-of-truth**. Selalu verifikasi klaim terhadap kode aktual; jangan menebak, jangan mengandalkan ingatan.
> - Dokumen sejajar: [`PRD.md`](PRD.md) · [`ERD.md`](ERD.md) · [`FRONTEND.md`](FRONTEND.md) · [`BACKEND.md`](BACKEND.md) · [`docs/BACKUP_RESTORE_RUNBOOK.md`](docs/BACKUP_RESTORE_RUNBOOK.md)

---

## 1. Tujuan & Cara Pakai

`WORKFLOW.md` adalah panduan **proses** (bukan dokumentasi teknis). Tujuannya membimbing AI coding agent agar bekerja dengan cara yang konsisten, hati-hati, dan sesuai keputusan arsitektur project:

1. **Apa yang wajib dibaca** sebelum mulai coding (sesuai jenis task).
2. **Langkah kerja wajib** (definition of done) — dari baseline git sampai commit.
3. **Konvensi implementasi** backend, frontend/desktop, dan database.
4. **Aturan pengujian** yang harus dipenuhi sebelum pekerjaan dianggap selesai.
5. **Jebakan & anti-pattern** yang sering terjadi.

### 1.1 Kapan dokumen ini wajib dipakai

`WORKFLOW.md` adalah **dokumen proses pertama yang harus dibaca oleh AI coding agent** di project ini — bahkan sebelum membaca dokumen teknis, karena dokumen ini menentukan *urutan dan cara* membaca dokumen teknis.

### 1.2 Tabel keputusan: jenis task → dokumen yang harus dibaca

| Jenis Task | Wajib dibaca | Catatan |
|---|---|---|
| **Semua task** | `WORKFLOW.md` (ini) | Tentukan scope & baseline dulu. |
| Backend (endpoint, router, service, auth) | `BACKEND.md` + source di `app/` | Pastikan pola auth/idempotency/locking benar. |
| Frontend/Desktop (view, dialog, wizard) | `FRONTEND.md` + `desktop/api_client.py`, `desktop/views/*.py` | Ikuti pola view & helper yang sudah ada. |
| Skema/tabel/kolom baru (model) | `ERD.md` + `app/models.py` | Update `app/models.py`, pastikan migrasi aman (`ensure_schema_migrations`), **sinkronkan `ERD.md`**. |
| Keputusan bisnis/prioritas/ruang lingkup | `PRD.md` | PRD adalah sumber kebutuhan bisnis. |
| Backup/restore/jadwal | `docs/BACKUP_RESTORE_RUNBOOK.md` | Hanya jika menyentuh `tools/backup_db.py`, scheduler. |
| Migrasi data dari sistem lama | `migration_tools/` + runbook | Cakupan khusus, tooling terpisah. |
| Perilaku/license/ekspor/koneksi Telegram | source di `desktop/` (`license_core.py`, `telegram_notifier.py`, `export_helper.py`) | Rujukan langsung, bukan dokumen. |

### 1.3 Aturan emas

- **`code-as-source-of-truth`** — jika dokumen menyebut X tetapi source mengatakan Y, yang benar adalah source. Laporkan ketidaksesuaian; jangan diam-diam mempercayai dokumen.
- **`jangan mengubah dokumen kanonik (PRD/ERD/FRONTEND/BACKEND/WORKFLOW) tanpa diminta`** — kecuali dokumen tersebut memang bagian dari task (mis. sinkronisasi `ERD.md` saat menambah tabel).
- **Jangan mencampur konvensi dari framework/proyek lain** — semua yang ada di repo ini murni Python (FastAPI + Tkinter).
- **Jangan menambah dependency baru tanpa izin** — cek `requirements.txt` dulu; jika membutuhkan library baru, konfirmasi ke user.
- **Selalu jalankan verifikasi** sebelum menyatakan selesai: minimal test yang relevan + cek sintaks/import.

---

## 2. Peta Proyek

```
TOKOKU/
├─ main.py                     # Bootstrap FastAPI: lifespan, middleware, exception handler, 16 router (170 endpoint), root/health
├─ run.py                      # Entry server: uvicorn main:app (HOST:PORT dari app/config.py)
├─ desktop_app.py              # Entry Desktop: cek dependensi, auto-start server background bila localhost, buka GUI
├─ init_db.py                  # create_all 43 tabel + seed data awal & CoA
├─ run_production_migrator.py  # Entry migrasi data produksi (legacy)
├─ run_migration_tool.bat      # Jalankan migrasi produksi (exe bila ada, fallback python)
├─ run_pos.bat                 # Jalankan desktop station (activate venv + desktop_app.py)
├─ requirements.txt            # Dependensi runtime + dev (pytest, pyinstaller, httpx, openpyxl, cryptography)
├─ .env / .env.example         # Konfigurasi (TIDAK boleh di-commit; .env ter-ignore)
├─ .gitignore                  # Whitelist file sensitif & artefak (DB, log, backup, lisensi, config lokal)
│
├─ app/                        # BACKEND (FastAPI)
│  ├─ config.py                # Settings env: SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES, DATABASE_URL, HOST, PORT, DEBUG, APP_NAME
│  ├─ database.py              # Dual-engine: MySQL utama (pool 30+50) fallback SQLite tokoku.db; SessionLocal; get_db; ensure_schema_migrations()
│  ├─ models.py                # 43 tabel ORM (rujuk ERD.md — termasuk CoA, GL, Moving Average Costing)
│  ├─ schemas.py               # Pydantic request/response (Create/Update/Out; envelope pagination AP/AR & GL)
│  ├─ auth.py                  # bcrypt hash/verify, JWT HS256, get_current_user, require_permission (RBAC), get_user_permissions
│  ├─ permissions_registry.py  # 52 key permission terpusat dalam 9 grup (RBAC dinamis, /api/auth/permissions/list)
│  ├─ seed_data.py             # Seed awal (role, user, store, kategori, CoA default, dsb.)
│  ├─ routers/                 # 16 router API: auth, store, terminal, product, customer, inventory, procurement,
│  │                           # shift, pos, eod, dashboard, sync, settings, accounting, financial, license (170 endpoint)
│  ├─ services/
│  │  ├─ inventory_ledger_service.py  # record_stock_movement (canonical lock), daily/monthly snapshot, recalc, stock card
│  │  ├─ journal_service.py           # SSOT Double-Entry General Ledger auto/manual journal posting
│  │  ├─ financial_report_service.py  # Komputasi Neraca, Laba Rugi, Ekuitas, Arus Kas, CALK
│  │  └─ (sync_service di app/sync_service.py)  # mirror MySQL→SQLite & upload offline→MySQL
│  ├─ sync_service.py          # get_sync_status, sync_mysql_to_sqlite_mirror, sync_offline_trxs_to_mysql
│  ├─ utils/
│  │  ├─ db_retry.py           # retry_on_db_deadlock (exponential backoff)
│  │  ├─ money.py              # Decimal-safe math & quantize_money (2 digit desimal)
│  │  └─ timezone.py           # Canonical WIB timezone helper (now_wib, today_wib)
│  ├─ templates/               # HTML (mobile_opname.html)
│  └─ __init__.py
│
├─ desktop/                    # FRONTEND (Desktop App Tkinter/CustomTkinter)
│  ├─ api_client.py            # APIClient (requests/urllib fallback), 161 method, error mapping 401/403/409/503/504
│  ├─ config.py                # client_config: server_url (default http://localhost:8000)
│  ├─ styles.py                # Design tokens (FONT_*, BG_*, TEXT_*, COLOR_*, BORDER_*) + helper styling
│  ├─ spacing.py               # Skala spasi standar (SP_0 s.d. SP_32, SP_14 = 14px)
│  ├─ locale_id.py             # Label/format Indonesia (Rupiah, tanggal, WIB)
│  ├─ main_window.py           # MainWindow + navigasi sidebar (225/54px) & menu bar 10 cascade
│  ├─ export_helper.py         # Ekspor Excel/CSV (+ sanitasi formula injection)
│  ├─ license_core.py          # Validasi lisensi Ed25519 & hardware fingerprint multi-NIC
│  ├─ telegram_notifier.py     # Notifikasi Telegram (11 kategori event bisnis)
│  ├─ thermal_printer.py / receipt_formatter.py  # Cetak struk (thermal silent print ESC/POS, TSPL)
│  ├─ utils/barcode_generator.py # Barcode Code-128
│  └─ views/                   # 63 view/dialog file (68 fitur menu, 94 kelas form/dialog; lihat FRONTEND.md)
│
├─ migrations/
│  ├─ 001_add_performance_indexes.sql
│  └─ migrate_indexes.py       # Tambah composite index (idempoten, MySQL Online DDL + SQLite)
│
├─ tools/
│  ├─ backup_db.py             # Backup/restore dual (MySQL .sql + SQLite .db) + SHA-256 sidecar
│  ├─ scheduled_backup_runner.py  # Runner Task Scheduler Windows
│  ├─ integrity_checker.py     # Invariant check data harian (read-only; Task TOKOKU_IntegrityCheck_Daily)
│  ├─ generate_routing_map.py  # Generator peta rute & relasi UI-Router-Database (ROUTING_MAP.md & html)
│  └─ windows_task_scheduler.py   # Daftar/konfigurasi task backup & integrity check
│
├─ license_tools/              # Generator lisensi Ed25519 (program terpisah, PIN-gated)
│  ├─ license_key_generator.py / .spec  # Generator lisensi
│  └─ (build/dist output)      # TOKOKU_License_Generator.exe
│
├─ migration_tools/            # Alat migrasi data sistem lama (program terpisah)
│  └─ GUI + runner + audit + schema mapper
│
├─ tests/                      # pytest (suite pengujian komprehensif)
│  ├─ conftest.py              # Auto drop+build DB tes 'pos_inventory_test' (MySQL), seed, reset admin/admin123
│  └─ test_*.py                # Berkas uji per modul
│
├─ docs/
│  ├─ BACKUP_RESTORE_RUNBOOK.md # Runbook backup & pemulihan bencana
│  ├─ ROUTING_MAP.md / routing_map.html # Peta navigasi rute lengkap
│  ├─ PRD.md / ERD.md / FRONTEND.md / BACKEND.md / WORKFLOW.md / DESIGN_SYSTEM.md / USER_MANUAL.md
│  └─ PLAN_LAPORAN_KEUANGAN_BACKOFFICE.md / AUDIT_REPORT.md
└─ File runtime lokal (di-ignore git): tokoku.db, station_config.json, backup_schedule_config.json, *.lic, sync_metadata.json, backups/, logs/, receipts/, scratch/
```

### 2.1 Dual-engine database

- **MySQL `pos_inventory_db`** = penyimpanan utama (source of truth), dibuat otomatis bila belum ada (`app/database.py`: `CREATE DATABASE IF NOT EXISTS ... utf8mb4`).
- **SQLite `tokoku.db`** = mirror master data + buffer transaksi offline. Saat startup (MySQL aktif), `sync_mysql_to_sqlite_mirror()` menyalin master data full-replace. Transaksi offline ditandai `is_synced=False` lalu di-upload inkremental saat koneksi pulih.
- Bila `DATABASE_URL` mengarah ke MySQL tetapi koneksi gagal, aplikasi **fallback otomatis** ke SQLite (`sqlite:///./tokoku.db`) dan tetap hidup.

> **Implikasi untuk developer:** perubahan skema harus bekerja di **kedua engine**. Hindari SQL MySQL-only di kode ORM; uji juga di SQLite (test suite sudah memakai SQLite untuk beberapa path).

---

## 3. Setup & Perintah Standar (Sangat Detail)

### 3.1 Environment

Project memakai virtual environment lokal Windows (folder `Lib/`, `Scripts/`, `pyvenv.cfg`). Aktifkan sebelum menjalankan apa pun:

```bat
:: Terminal (cmd) di root project
Scripts\activate.bat
```

Atau langsung kelola via `Scripts\python.exe`:

```bat
Scripts\python.exe --version
```

Dependensi dipasang dari `requirements.txt` (berisi runtime + dev `pytest`, `pytest-timeout`, `httpx`, `pyinstaller`):

```bat
Scripts\pip install -r requirements.txt
```

> Jangan menambah paket ke `requirements.txt` tanpa konfirmasi user (lihat anti-pattern §10).

### 3.2 Menjalankan server backend

```bat
Scripts\python.exe run.py
```

- Membaca `HOST`/`PORT` dari `app/config.py` (default `0.0.0.0:8000`).
- `reload=settings.DEBUG` — auto-reload saat `.env` `DEBUG=True`.
- Akses:
  - POS & UI: `http://localhost:8000`
  - Swagger/OpenAPI: `http://localhost:8000/docs`
  - Health check: `http://localhost:8000/api/health` → `{"status": "Healthy", "app": "...", "database": "..."}`
- Contoh output sehat saat startup:
  ```
  INFO:     Uvicorn running on http://0.0.0.0:8000
  === TOKOKU POS & Retail Inventory Siap Digunakan ===
  ```

**Troubleshooting:**
| Gejala | Penyebab | Solusi |
|---|---|---|
| `RuntimeError: FATAL SECURITY CONFIGURATION` | `SECRET_KEY` kosong/default ter-pakai & `DEBUG` non-aktif | Set `SECRET_KEY` kuat acak di `.env` (≥32 byte) |
| `Koneksi MySQL gagal` → otomatis SQLite | MySQL tidak aktif / kredensial salah | Nyalakan MySQL (Laragon/XAMPP), perbaiki `DATABASE_URL`; atau pakai SQLite secara sadar |
| Port 8000 dipakai | App lain menempati port | Ubah `PORT` di `.env` dan `desktop/config.py` (`server_url`) |

### 3.3 Menjalankan Desktop App (station kasir)

```bat
Scripts\python.exe desktop_app.py
```
atau sekali klik:
```bat
run_pos.bat
```

Alur `desktop_app.py`:
1. `check_dependencies()` — verifikasi 12 modul inti; bila ada yang kurang, tampilkan pesan dan keluar.
2. Jika `server_url` memuat `localhost`/`127.0.0.1` dan server belum hidup (`/api/health` tidak online) → **jalankan backend FastAPI di thread background** (`uvicorn main:app`, `log_level="warning"`), lalu tunggu siap (max 50×0.3s = 15s).
3. Jika `server_url` mengarah ke server remote, abaikan langkah 2.
4. Buka `MainWindow` (GUI Tkinter/CustomTkinter).

> **Untuk pengembangan:** bila mengerjakan backend, biasa lebih nyaman menjalankan `python run.py` (server foreground dengan log penuh) lalu `desktop_app.py` untuk GUI, daripada membiarkan GUI menyalakan server background yang lognya ditekan.

### 3.4 Inisialisasi database (manual)

```bat
Scripts\python.exe init_db.py
```
- Menjalankan `Base.metadata.create_all` + `seed_initial_data(db, include_sample_products=False)`.
- Biasanya tidak perlu jika server sudah jalan (startup otomatis `create_all` + `ensure_schema_migrations` di `main.py::lifespan`). Dipakai untuk fresh install / sebelum test manual.

### 3.5 Menjalankan pengujian (pytest)

Persyaratan: MySQL aktif (test `conftest.py` membuat database terisolasi `pos_inventory_test` secara otomatis saat sesi test).

```bat
:: Seluruh suite
Scripts\python.exe -m pytest -q

:: Satu file
Scripts\python.exe -m pytest tests/test_pos_eod_opname_integration.py -q

:: Satu file dengan verbose & waktu
Scripts\python.exe -m pytest tests/test_xxx.py -v --timeout=120

:: Menskip GUI-heavy test bila tanpa display (jika ada) — lihat skippp di conftest
```

`tests/conftest.py` menjalankan otomatis per sesi:
1. `DROP DATABASE IF EXISTS pos_inventory_test` + `CREATE DATABASE ... utf8mb4_unicode_ci`.
2. `DATABASE_URL` diset ke `pos_inventory_test` (bisa di-override via env `TOKOKU_TEST_DATABASE_URL`).
3. `Base.metadata.create_all`, seed data dengan sample produk, dan reset password admin → `admin123`.

**Troubleshooting:**
| Gejala | Penyebab | Solusi |
|---|---|---|
| `Can't connect to MySQL server` | MySQL tidak aktif | Nyalakan MySQL; jangan jalankan suite tanpa MySQL kecuali memang path SQLite-only |
| Test GUI error `no display` / `TclError` | Environment headless | Pakai `pytest-timeout` & hanya jalankan subset non-GUI; perhatikan skip di `conftest.py` (jika `tkinter` tidak ter-import) |

### 3.6 Migrasi database / indeks

Kolom/tabel baru → otomatis via `ensure_schema_migrations()` saat startup (ALTER TABLE non-destruktif). Untuk **indeks kinerja** (online DDL MySQL, aman SQLite):

```bat
Scripts\python.exe migrations\migrate_indexes.py
```
- Idempoten (cek keberadaan indeks dulu via inspector).
- Contoh di dalamnya: `idx_trx_created_id`, `idx_td_trx_prod`, dll.

Menyentuh data produksi / pindah dari sistem lama → `run_migration_tool.bat` atau `Scripts\python.exe run_production_migrator.py` (buka GUI `migration_tools/migration_tool_gui.py`). **Jangan** menjalankan migrasi legacy pada database dev tanpa memahami schema_mapper.

### 3.7 Backup / restore / scheduler

```bat
:: Backup manual (dipakai backup_db dari tools/)
Scripts\python.exe tools/backup_db.py --help   :: lihat opsi yang tersedia di source

:: Runner untuk Task Scheduler Windows
Scripts\python.exe tools/scheduled_backup_runner.py

:: (Re)daftarkan task otomatis
Scripts\python.exe tools/windows_task_scheduler.py
```
- Detail lengkap di `docs/BACKUP_RESTORE_RUNBOOK.md`.
- Output backup: `backups/tokoku_mysql_YYYYMMDD_HHMMSS.sql` + `tokoku_sqlite_*.db` + sidecar `.sha256`.
- Log scheduler: `logs/scheduled_backup.log`.

### 3.8 Invariant check data harian (read-only)

Auditor integritas data yang **tidak mengubah data**, via Task `TOKOKU_IntegrityCheck_Daily` (pukul 06:30).

```bat
Scripts\python.exe tools/integrity_checker.py          :: jalankan sekali (tulis laporan JSON)
Scripts\python.exe tools/integrity_checker.py --notify :: + kirim Telegram bila ada anomali
:: (Re)daftarkan task harian:
Scripts\python.exe -c "from tools.windows_task_scheduler import register_integrity_scheduled_task as f; print(f())"
```

- Invariant yang diverifikasi:
  - **INV-01** transaksi `COMPLETED` tanpa baris detail (dihitung `baru` sejak eksekusi terakhir)
  - **INV-02** `grand_total` ≠ `SUM(subtotal)` detail (dihitung `baru` sejak eksekusi terakhir)
  - **INV-03** duplikat `transaction_no` · **INV-04** duplikat `idempotency_key`
  - **INV-05** referensi shift yatim · **INV-06** total GR ≠ grand_total PO · **INV-07** stock movement `CASHIER_SALE` yatim
- Exit code: `0` = OK, `2` = anomali terdeteksi, `1` = error operasional.
- Laporan: `integrity_reports/integrity_*.json` (di-ignore git) · log: `logs/integrity_check.log` · state perbandingan: `integrity_reports/integrity_state.json`.
- **Kondisi saat ini (baseline 2026-09-02):** INV-01 = 34 (anomali diketahui), INV-02 = 213 (anomali diketahui), sisanya 0. Selama baseline anomali belum dituntaskan, exit code tetap `2` — ini disengaja sebagai trip-wire sampai data direkonsiliasi.

---

## 4. Alur Kerja Wajib (Definition of Done)

Ikuti urutan ini. **Jangan lompati langkah** untuk task yang mengubah kode.

### 4.1 Langkah 1 — Git baseline

Sebelum task besar/audit:

```bash
git fetch origin
git branch --show-current
git rev-parse HEAD
git rev-parse origin/main
git status --short
```

- Catat SHA baseline (`HEAD` & `origin/main`). Semua temuan/verifikasi diinterpretasikan relatif terhadap SHA itu.
- **Jangan mencampur evidence dari SHA lama dengan source yang sudah berubah** di tengah task.
- Perhatikan `git status` untuk file sensitif yang mungkin ter-track secara tidak sengaja (lihat §8).

### 4.2 Langkah 2 — Baca dokumen relevan

Gunakan tabel §1.2. Baca dokumen teknis **dulu** sebelum menulis kode, lalu verifikasi klaim penting langsung ke source.

### 4.3 Langkah 3 — Definisikan scope secara tertulis

Sebelum mengeksekusi edit, definisikan minimal:
1. **Masalah** yang diselesaikan (konteks task).
2. **File yang boleh disentuh** (whitelist).
3. **Invariant yang harus dipertahankan** (mis. skema `idempotency_key` unique, error envelope, pesan bahasa Indonesia, dual-engine, RBAC).
4. **Test yang harus PASS** setelah selesai.
5. **Out-of-scope** (hal yang sengaja tidak dikerjakan).

Aturan scope:
- **No unrelated refactor** — jangan rapikan kode di luar task.
- **No dependency baru** tanpa izin.
- **No test weakening** — jangan menghapus/melonggarkan test yang ada agar lulus.
- **Match existing gold-standard feature** — jika fitur sejenis sudah ada, ikuti pola-nya.
- **Jangan invent endpoint/schema/permission** jika source bisa diperiksa — selalu grep dulu.

### 4.4 Langkah 4 — Implementasi

Ikuti konvensi §5 (backend), §6 (frontend), §7 (database). Kerjakan dalam unit kecil dan verifikasi setiap unit.

### 4.5 Langkah 5 — Test & verifikasi

- Jalankan test yang relevan minimum (§7): `pytest tests/<file yang tersentuh>`.
- Cek import/sintaks: `Scripts\python.exe -c "import main; import desktop.api_client"` dsb. (atau biarkan test mengimpor).
- Jika fitur desktop: cek konsistensi dengan `api_client` & `styles.py`/`locale_id.py`.
- Jika fitur UI: clock path di `desktop/views/`, pastikan menangani semua UX states (§6.3).

### 4.6 Langkah 6 — Commit (hanya jika diminta)

- **Jangan commit tanpa diminta user.**
- Jika diminta: `git status` + `git diff` dulu; stage file yang relevan **saja**; jangan pernah stage file sensitif (lihat §8).
- Gaya commit mengikuti riwayat repo:
  - `feat:` fitur baru; `fix:` perbaikan bug; `docs:` dokumentasi; `test:` test; `perf:` kinerja; `chore:`/`refactor:` sesuai konteks.
  - Pesan singkat & deskriptif, gabungkan scope bila berguna (mis. `fix(auth): ...`).
- Contoh riwayat: `752d724 docs: consolidate project documentation into comprehensive PRD`, `adbf25d feat: enhance startup pre-flight checks, refactor accounting views, update return workflows, and expand documentation`.

---

## 5. Konvensi Backend

Rincian lengkap: [`BACKEND.md`](BACKEND.md). Poin-poin yang wajib dipatuhi:

### 5.1 Autentikasi & RBAC Granular

| Pola | Kapan dipakai | Perilaku |
|---|---|---|
| `Depends(get_current_user)` | Endpoint yang wajib login (profil `/me`, dashboard, lookup baca) | 401 bila token hilang/rusak; 400 bila user non-aktif |
| `Depends(get_current_user_optional)` | Baca anonim/offline (opname mobile, stock-card, daily/monthly balances) | `None` bila token tidak valid — tanpa error |
| `Depends(require_permission(key))` | **Standar Utama Otorisasi**: Seluruh operasi tulis & modul terproteksi (100% endpoint) | Memeriksa kepemilikan izin spesifik (52 keys, 9 grup); role `Admin` bypass universal |
| `Depends(require_role([...]))` | *Legacy Adapter*: Kompatibilitas mundur | Exact-match role; hanya literal `"Admin"` yang bypass |

Aturan:
- **Jangan invent permission key baru di endpoint.** Semua permission didaftarkan dulu di `app/permissions_registry.py` (52 keys dalam 9 grup) supaya muncul di `GET /api/auth/permissions/list` dan form RBAC desktop otomatis.
- **Wajib gunakan `require_permission`** untuk seluruh endpoint baru, bukan `require_role`.
- **Waktu & Tanggal:** selalu gunakan helper kanonis `app/utils/timezone.py` (`now_wib()`, `today_wib()`) untuk pencatatan tanggal bisnis dan audit.
- **Kalkulasi Moneter:** wajib menggunakan `app/utils/money.py` (`Decimal`, `quantize_money`), dilarang menggunakan `float`.

### 5.2 Idempotency

Endpoint tulis yang rawan retry **menerima dan meng-handle `idempotency_key`**:
- `POST /api/pos/checkout` (kolom `Transaction.idempotency_key`, unique)
- `POST /api/pos/return` (kolom `SalesReturn.idempotency_key`)
- `POST /api/procurement/receipts` (kolom `GoodsReceipt.idempotency_key`)
- `POST /api/procurement/returns` (kolom `PurchaseReturn.idempotency_key`)

Pola: cek `db.query(...).filter(idempotency_key == key).first()`; bila sudah ada, **kembalikan record existing** (bukan error).

### 5.3 Konkurensi & penguncian

- **Level-0 global store lock** — `with_for_update()` pada `WarehouseStore` saat EOD close-day & open shift (mengunci mutasi store).
- **Canonical lock ordering (INV-004)** — `record_stock_movement` mengunci store `[from_store_id, to_store_id]` dalam urutan terurut (ascending) sebelum operasi multi-store agar tidak deadlock (AB-BA). **Jangan menulis penguncian stok manual** yang urutannya tidak deterministik.
- **`retry_on_db_deadlock`** — dipakai untuk pembuatan purchase order/receipt/return (`app/utils/db_retry.py`).

### 5.4 Error envelope seragam

Semua error melewati exception handler global (`main.py:99-178`):

```json
{ "error": { "code": "CONFLICT", "message": "...", "details": null, "request_id": "req-..." } }
```

- Throwing lewat `HTTPException(status_code=...)`; jangan return struktur error ad-hoc.
- `request_id` dari header `X-Request-ID` (atau auto-generate). Log memakai `request_id` untuk trace.

### 5.5 Route ordering & naming

- **Subroute statis WAJIB sebelum route dinamis** `/{id}` / `/{store_id}` (mis. `/racks`, `/racks/{rack_id}/planogram` di `store_router.py`; `/price-tags/...`, `/promotions/...` di `product_router.py`).
- Nama fungsi endpoint deskriptif (`get_active_shift`, `finalize_stock_opname_session`).
- Schema Pydantic: suffix `Create`/`Update` (request), `Out` (response), `Schema` untuk kasus khusus; `Config.from_attributes = True` pada response.
- Pagination envelope (`{total_count, page, limit, total_pages, items}`) saat ini dipakai khusus list AP/AR.

### 5.6 Pesan user-facing berbahasa Indonesia

Semua `detail` error, log user-facing, dan deskripsi endpoint memakai Bahasa Indonesia (konsisten dengan seluruh UI).

---

## 6. Konvensi Frontend/Desktop

Rincian lengkap: [`FRONTEND.md`](FRONTEND.md). Poin wajib:

### 6.1 Pola view baru

Wizard 6 langkah (ringkas): pelajari view sejenis → gunakan helper (`button_helper.py`, `modal_helper.py`, `pagination_helper.py`, `datepicker_modal.py`, `locale_id.py`) → desain dengan token `styles.py` → panggil `api_client` → wiring ke `main_window.py` navigasi → verifikasi.

### 6.2 Komunikasi backend lewat `api_client`

- Selalu gunakan `desktop/api_client.py` (bukan `requests` langsung di view).
- `api_client.request(method, path, data, params)` menangani `Authorization: Bearer`, error mapping (`401→UnauthenticatedError`, `403→ForbiddenError`, `409→ConflictError`, timeout→504, connect→503) dan callback session-expired.
- Konstanta `server_url` default `http://localhost:8000` (bisa diganti di `desktop/config.py` / `station_config.json`).

### 6.3 UX states yang wajib ditangani di setiap fitur

```
loading · empty · success · validation · 403 (forbidden) · 409 (conflict) ·
503 (server down) · 504 (timeout) · network error
```
- Gunakan backend abilities (403/409/SCAN result dsb.) sebagai *action guard* UI — jangan hitung sendiri status yang seharusnya dari server.
- Jangan lupa import `print_receipt_silent` secara lokal di dialog (pola dari `fix(receipt)` commit `176f8ed`), untuk menghindari circular import.

### 6.4 Konvensi khusus desktop

- **Design token** — semua warna/ukuran/font dari `desktop/styles.py` (keluarga `FONT_*`, `BG_*`, `TEXT_*`, `COLOR_*`, `BORDER_*`); jangan hardcode warna di view.
- **Skala Spasi Standar** — gunakan konstanta dari `desktop/spacing.py` (`SP_0` s.d. `SP_32`, `SP_14 = 14px`, `PAGE_PADDING`, `CARD_PADDING`, `FORM_ROW_PADY`). Dilarang memakai nilai margin/padding acak.
- **Tombol Standar** — gunakan pabrik tombol di `desktop/views/button_helper.py` (`create_btn_primary`, `create_btn_success`, dll.) dengan ukuran default `size="md"`.
- **Locale** — label, format angka/tanggal, dan mata uang via `desktop/locale_id.py` (`format_rupiah`, `format_date_id`).
- **Ekspor** — `export_helper.py` untuk Excel/CSV (termasuk proteksi sanitasi karakter awal `=`, `+`, `-`, `@` anti CSV Formula Injection).
- **Cetak** — `thermal_printer.py` / `receipt_formatter.py`; sertakan opsi PCL/thermal sesuai `desktop/views/receipt_template_dialog.py`.
- **Lisensi** — validasi lewat `license_core.py` berbasis kriptografi asimetris Ed25519; jangan menonaktifkan mekanisme lisensi tanpa izin.
- **Telegram** — fungsi notifikasi di `telegram_notifier.py` (11 kategori event bisnis; konfigurasi via `telegram_config_dialog.py`).
- **Kredensial station (sekuritas)** — Telegram Bot Token TIDAK disimpan plaintext di `station_config.json`. Token tersimpan terenkripsi (Fernet) di `station_secrets.enc` (git-ignored), kunci `TELEGRAM_ENCRYPTION_KEY` dari `.env`. Kelola lewat `python -m tools.encrypt_telegram_token [--set TOKEN | --show | --clear]`.
- **Desktop App, bukan web** — jangan membuat halaman web/SPA; tidak ada framework SPA di repo ini.

---

## 7. Aturan Pengujian

### 7.1 Wajib untuk setiap fitur (terutama backend)

Tambahkan/ubah test yang mencakup:
- **Happy path** — alur normal sukses.
- **Authorization** — user tanpa role berhak → 403; tanpa token → 401.
- **State transition invalid** — memanggil endpoint pada status yang melanggar aturan (mis. finalize opname yang belum di-lock, close shift orang lain).
- **Rollback** — transaksi gagal tidak menyisakan data (stok/tabel lain tidak korup).
- **Idempotency / double-submit** — `idempotency_key` yang sama tidak membuat duplikat.
- **Concurrency** bila applicable — mis. transfer stok multi-store (canonical lock).
- **Presisi edge** — kuantitas desimal, nilai batas, negative-zero canonical.

### 7.2 Konvensi file & fixture

- Letakkan di `tests/test_<nama>.py`; ikuti pola file test yang paling mirip.
- `conftest.py` otomatis menyediakan DB terisolasi `pos_inventory_test` + seed + user `admin` (`admin123`).
- Jangan memodifikasi `conftest.py` untuk kebutuhan lintas test tanpa kebutuhan nyata.
- Fitur GUI diuji dengan pattern yang ada di `test_*_gui.py` / `test_ui_*` (bila di environment tanpa display, hormati skip/`pytest-timeout`).

### 7.3 Verifikasi minimal sebelum "selesai"

```bash
Scripts\python.exe -m pytest tests/test_<tersentuh>.py -q
```

Bila lint/typecheck tidak dikonfigurasi di repo, verifikasi sintaks via import:

```bash
Scripts\python.exe -c "import main; import app.models; import desktop.api_client"
```

---

## 8. Keamanan & Pemisahan Data Sensitif

### 8.1 SECRET_KEY

- Wajib di-set di `.env` dengan nilai kuat acak.
- Fail-fast: config menolak nilai default yang pernah terekspos; `lifespan` juga melempar `RuntimeError` di mode non-DEBUG bila `SECRET_KEY` memakai default lama.
- **Jangan pernah mencatat `SECRET_KEY` ke file/code/commit.**

### 8.2 File yang tidak boleh ter-track git

`.gitignore` sudah menutup sebagian besar; periksa `git status` sebelum commit:

| File/Folder | Catatan |
|---|---|
| `.env`, `.env.*` | Kredensial & secret |
| `station_config.json` | Konfigurasi station sensitif (ada `.example` di repo) |
| `backup_schedule_config.json` | Kredensial backup (ada `.example` di repo) |
| `*.lic`, `tokoku.lic` | File lisensi |
| `license_tools/license_issued_log.json`, `license_tools/.dev_config.json` | Log lisensi/PIN |
| `sync_metadata.json` | Metadata sinkronisasi lokal |
| `*.db`, `*.sqlite*`, `*.log`, `*.sha256`, `backups/`, `logs/`, `receipts/`, `scratch/` | Data runtime |

### 8.3 Aturan lain

- **Jangan hardcode kredensial** di kode (lihat commit `a60a286` yang membersihkan kredensial hardcoded).
- Backup memakai temp `.cnf` yang dihapus; ikuti pola itu bila menambah perintah mysqldump.
- Jangan menonaktifkan validasi lisensi/password tanpa izin eksplisit.

---

## 9. Checklist Verifikasi Akhir (Sebelum "Selesai")

Gunakan sebelum melaporkan task selesai:

- [ ] Git baseline tercatat (SHA HEAD & origin/main) dan status bersih dari file sensitif.
- [ ] Dokumen relevan sudah dibaca (§1.2) dan klaim penting diverifikasi ke source.
- [ ] Scope tidak meleset: hanya file whitelist yang disentuh; tidak ada refactor tak terkait.
- [ ] Tidak ada dependency baru tanpa izin.
- [ ] Endpoint baru: auth yang tepat, subroute statis di depan route dinamis, error via `HTTPException`, pesan Indonesia.
- [ ] Permission baru (jika ada) didaftarkan di `app/permissions_registry.py`.
- [ ] Endpoint tulis idempoten menerima `idempotency_key` dan mengembalikan record existing pada konflik.
- [ ] Operasi stok multi-store memakai `record_stock_movement` (canonical lock), bukan locking manual.
- [ ] Skema baru (tabel/kolom) ada di `app/models.py`, aman di `ensure_schema_migrations()`, **`ERD.md` disinkronkan**.
- [ ] Perubahan bekerja di kedua engine (MySQL + SQLite) — tidak ada SQL MySQL-only di kode ORM.
- [ ] Frontend: menggunakan `api_client` + helper + token styles/locale; semua UX states ditangani.
- [ ] Test relevan ditambahkan/diubah dan `pytest` untuk file tersentuh PASS.
- [ ] Tidak ada file sensitif yang terbawa `git status`.

---

## 10. Anti-Pattern & Jebakan Sering Terjadi

| # | Jebakan | Solusi |
|---|---|---|
| 1 | **Invent endpoint/schema/permission** tanpa mengecek source karena yakin sudah ada | Selalu `grep`/baca `app/routers`, `app/schemas.py`, `permissions_registry.py` terlebih dahulu |
| 2 | **Refactor tak terkait** di file yang sama | Kerjakan hanya sesuai scope; pisahkan task bila perlu |
| 3 | **Menambah dependency** ke `requirements.txt` tanpa izin | Tanya user; arahkan ke library yang sudah ada |
| 4 | **Float untuk uang** (mis. `round(x, 2)` dari float, `x == 0.1 + 0.2`) | Gunakan `Decimal` / `DECIMAL(14,4)` di DB; pola aritmetika desimal seperti `_safe_float`/Decimal di `shift_router.py`; uji nilai pecahan & batas |
| 5 | **Update skema tanpa ALTER migrasi** — kolom baru hanya di model, DB lama gagal | Rely pada `ensure_schema_migrations()`; pastikan ALTER idempoten & non-destruktif; update `ERD.md` |
| 6 | **Lupa SQLite mirror** — menjalankan SQL/DDL MySQL-only atau menguji hanya MySQL | Uji di SQLite; gunakan ORM portable; jangan andalkan fitur DB-eksklusif |
| 7 | **Hardcode URL/token/secret** di kode | Pakai `app/config.py` env + `desktop/config.py`; token via `api_client.set_token` |
| 8 | **Pesan user-facing bukan Indonesia** | UI/error/log user-facing wajib Bahasa Indonesia |
| 9 | **Commit file sensitif** (`.env`, `station_config.json`, `*.lic`, dll.) karena `git add .` | Selalu cek `git status`; stage file spesifik; ikuti whitelist §8.2 |
| 10 | **Meniru konvensi framework/proyek web lain** | Repo ini murni Python (FastAPI + Tkinter) — **Desktop App**; jangan campur konvensi web app |
| 11 | **Menonaktifkan/melonggarkan perlindungan** (lisensi, SECRET_KEY fail-fast, RBAC, idempotency) | Anggap sebagai invariant keamanan; konfirmasi dulu bila ada usulan mengubah |
| 12 | **Menulis kembali solver manual** saat fitur serupa sudah ada (promo engine, ledger, paginator) | Reuse: `app/services/inventory_ledger_service.py`, `pos_router._get_active_promotions_snapshot`, `pagination_helper.py` |
| 13 | **Gagal mengalami UI tanpa display** → test error `TclError` | Gunakan timeout & subset; hormati skip tkinter di `conftest.py` |
| 14 | **Auto-sync SQLite saat fooling** — mengubah struktur tabel master lalu lupa mirror | Setelah mengubah master data, pemicu `POST /api/sync/mirror-to-sqlite` atau restart server untuk sinkron |

---

## 11. Definisi "Selesai" (Ringkas)

Task dinyatakan selesai jika **semua** terpenuhi:

1. Kode berjalan (server/desktop hidup tanpa error).
2. Test relevan **PASS** (tidak ada test lama yang dilonggarkan/dihapus).
3. Konvensi §5–§7 dipatuhi (auth, idempotency, locking, error envelope, UX states, dual-engine).
4. Skema (jika berubah) sinkron di `models.py` + `ensure_schema_migrations()` + `ERD.md`.
5. Tidak ada file sensitif terbawa git; tidak ada dependency baru tanpa izin.
6. `git status`/`git diff` bersih & sesuai scope.