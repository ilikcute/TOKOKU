# GEMINI.md — Master Blueprint, Alur Kerja AI Coding Agent, Design System UX/UI, & Standar Engineering TOKOKU (Super Final Edition)

> **Dokumen Acuan Tunggal (*Single Source of Truth*) untuk AI Coding Agent (Gemini CLI / Antigravity CLI & MCP)**
>
> * **Proyek**: **TOKOKU** — Aplikasi **Desktop** Enterprise Retail POS Kasir, Inventori, Pengadaan, & Akuntansi Berpasangan (*Double-Entry General Ledger*). **Bukan web app**.
> * **Stack Utama**: Python 3, FastAPI, SQLAlchemy 2.0 ORM, PyMySQL + SQLite Mirror, bcrypt, PyJWT, Cryptography (Ed25519 & Fernet), Tkinter + CustomTkinter + ttkbootstrap, openpyxl.
> * **Prinsip Tertinggi**: **`code-as-source-of-truth`**. Selalu verifikasi klaim terhadap kode sumber aktual dan skema database nyata melalui MCP/CLI; jangan pernah menebak atau mengandalkan asumsi.
> * **Cakupan Terpadu**: Dokumen ini merupakan sintesis terbaik dan terlengkap dari `WORKFLOW.md`, `GEMINI.md`, `BACKEND.md`, `FRONTEND.md`, `DESIGN_SYSTEM.md`, `ISTILAHAKUNTANSI.md`, `PLAN_LAPORAN_KEUANGAN_BACKOFFICE.md`, dan `BACKUP_RESTORE_RUNBOOK.md`.

## 1. Goal Utama Penulisan, Edit, & Pengembangan Kode (Core Engineering Mandate)

Setiap penulisan kode baru, *refactoring*, perbaikan *bug*, maupun penambahan fitur pada repositori **TOKOKU** wajib berorientasi pada **3 Goal Utama** berikut:

1. **Performa Program Cepat & Responsif (High Performance & Low Latency)**:
   * **Optimasi Query & Database ($O(1)$ Query Round-Trips)**: Dilarang keras melakukan *N+1 query* di dalam perulangan Python. Gunakan operasi *set-based SQL* (`UPDATE ... JOIN`, agregasi `SUM/CASE WHEN` di tingkat database), *batch pre-fetching* (`WHERE id IN (...)`), serta streaming `yield_per(1000)` untuk tabel berskala besar (100.000+ SKU dan jutaan baris mutasi stok/jurnal). Pastikan setiap filter memanfaatkan indeks komposit yang tersedia (`migrations/migrate_indexes.py`).
   * **Antarmuka Desktop Non-Blocking**: Seluruh komunikasi HTTP (`APIClient`), pembacaan/penulisan file, ekspor Excel (`openpyxl`), dan pencetakan struk/label wajib dieksekusi di *background thread* via `run_in_background()`. Pada `ttk.Treeview`, hanya render baris yang tampil pada halaman aktif (`TablePaginator`), jangan pernah memuat ribuan baris sekaligus ke memori widget UI.
   * **Lazy Loading & Caching Cerdas**: Pertahankan pola `LazyViewRegistry` (komponen halaman hanya diinisialisasi saat pertama kali dibuka), manfaatkan `TTLCache` pada `APIClient` untuk data master, dan hindari *polling* berulang yang tidak perlu saat jendela tidak aktif.

2. **Kode Ramping, Bersih, & Tidak Gemuk (Lean, DRY, & Zero Code Bloat)**:
   * **Prinsip DRY (*Don't Repeat Yourself*)**: Dilarang menduplikasi blok kode, fungsi format, atau konstruksi widget yang sama di banyak file. Gunakan komponen dan builder terpusat yang sudah ada (`UIButton`, `StandardModal`, `TablePaginator`, `DatePickerModal`, `ds_label`, `ds_entry`, `build_page_container`, `build_card`, `card_inner`, `build_toolbar`, `build_tree_card`, `format_rupiah`, `parse_rupiah_input`).
   * **Modular & Fokus (*Single Responsibility*)**: Tulis fungsi yang ringkas, langsung ke tujuan, dan mudah dibaca. Hindari *over-engineering*, abstraksi berlapis yang tidak perlu, atau penulisan kode bertele-tele.
   * **Eliminasi Kode Mati (*Zero Dead Code*)**: Setiap kali memperbaiki atau mengganti logika lama, langsung bersihkan impor yang tidak terpakai, variabel yatim, fungsi duplikat, dan komentar kode usang agar ukuran file tetap ramping.

3. **Kepatuhan Penuh pada Best Practice Industri (Clean Architecture & Enterprise Reliability)**:
   * **Pemisahan Tanggung Jawab (*Separation of Concerns*)**: Lapisan View (`desktop/views/*.py`) hanya menangani tampilan & interaksi pengguna; `APIClient` (`desktop/api_client.py`) menangani transport HTTP, *retry*, & antrian thread UI; Router (`app/routers/*.py`) menangani validasi request/response & otorisasi RBAC; Service (`app/services/*.py`) menangani logika bisnis, akuntansi, dan buku besar; Model (`app/models.py`) menangani skema & relasi data.
   * **Transaksi Atomik & Idempotensi**: Semua mutasi multi-tabel (Checkout POS, BPB, Retur, Buka/Tutup Shift, EOD/EOM, Jurnal Akuntansi) wajib dieksekusi dalam satu transaksi atomik (`commit` tunggal di akhir atau `rollback` utuh saat terjadi error) dan dilindungi `idempotency_key` atau unique constraint `(store_id, source_type, source_ref)` untuk mencegah duplikasi transaksi.
   * **Keamanan & Ketahanan Data**: Gunakan *parameterized query* (dilarang menyusun SQL mentah dengan *f-string* dari input pengguna), terapkan pemeriksaan izin RBAC granular (`require_permission` di backend dan `self.has_permission` / `self._guard` di desktop), gunakan `Decimal` (`app/utils/money.py`) untuk seluruh kalkulasi uang, serta tangani error secara eksplisit dan informatif.

## 2. Alur Kerja Wajib AI Coding Agent (6 Langkah dari Baseline hingga Commit)

AI Coding Agent wajib mengikuti **6 langkah kerja berurutan** ini pada setiap tugas tanpa melompati satu langkah pun:

### Langkah 1 — Cek Baseline Git & Lingkungan
Sebelum menyentuh file apa pun, jalankan:
```bash
git status -s
git diff --stat
```
* Ketahui file mana yang sudah *dirty* (sedang dikerjakan user) agar tidak tertimpa atau ter-revert tanpa sengaja.
* Jangan pernah menjalankan `git reset --hard`, `git checkout -- .`, atau menghapus perubahan yang tidak Anda buat.
* **Aturan Interpreter Python (Windows)**: Di lingkungan pengembangan Windows proyek ini, selalu gunakan **`D:\laragon\bin\python\python-3.13\python.exe`** (virtualenv lokal di repo) karena `python` global sistem mungkin tidak memiliki paket lengkap (`fastapi`, `sqlalchemy`, `pytest`, `customtkinter`, `cryptography`).

### Langkah 2 — Pahami Scope & Baca Kode Sumber End-to-End
1. **Telusuri Rantai Pemanggilan Utuh**: Jangan melakukan tambal sulam hanya di satu file. Periksa aliran data dari hulu ke hilir:
   **Desktop View (`desktop/views/*.py`) -> `APIClient` (`desktop/api_client.py`) -> FastAPI Router (`app/routers/*.py`) -> Service Layer (`app/services/*.py`) -> ORM Model & Migrations (`app/models.py` & `app/migrations.py`)**.
2. **Gunakan MCP & Log untuk Verifikasi Fakta Aktual**:
   * Jika terhubung ke MCP Database/MySQL, periksa struktur tabel aktual (`SHOW COLUMNS FROM <tabel>`), riwayat `schema_migrations`, dan data transaksi terkait sebelum menyimpulkan penyebab masalah.
   * Periksa baris error terbaru di `logs/tokoku.log` dan `logs/error.log` untuk melihat *request ID*, *endpoint*, kode error MySQL (`1054`, `1062`, `1146`, `1205`), dan *traceback* lengkap.
3. **Panduan Rujukan Cepat per Domain**:
   * **Backend / API / RBAC**: Lihat Bagian 4 dokumen ini + kode di `app/routers/*.py`, `app/auth.py`, `app/permissions_registry.py`.
   * **Database / Migrasi / Costing / Akuntansi**: Lihat Bagian 5 & 6 dokumen ini + `app/models.py`, `app/migrations.py`, `app/services/inventory_ledger_service.py`, `app/services/moving_average_service.py`, `app/services/journal_service.py`, `app/services/financial_report_service.py`.
   * **Frontend Desktop / UX-UI / Shortcut / Cetak**: Lihat Bagian 7 & 8 dokumen ini + `desktop/styles.py`, `desktop/design_system.py`, `desktop/spacing.py`, `desktop/navigation_registry.py`, `desktop/main_window.py`.
   * **Backup / Restore / Disaster Recovery**: Lihat Bagian 9 dokumen ini + `tools/backup_db.py`, `tools/scheduled_backup_runner.py`, `tools/integrity_checker.py`.

### Langkah 3 — Rencanakan Perubahan Minimal & Terukur
* Buat daftar file yang akan disentuh beserta alasan perubahannya.
* Pastikan tidak menambah dependency baru di luar `requirements.txt` tanpa persetujuan eksplisit dari user.
* Jika mengubah struktur database di `app/models.py`, siapkan `MigrationStep` idempoten baru di `app/migrations.py` dan sinkronkan `ERD.md` jika relevan.
* Jika mengubah rute endpoint atau permission RBAC, jalankan `Scripts\python.exe tools/generate_routing_map.py` untuk memperbarui `ROUTING_MAP.md`.

### Langkah 4 — Implementasi Sesuai Konvensi & Invarian
* Tulis kode yang mematuhi seluruh konvensi Backend (Bagian 4–6), Frontend & Design System UX/UI (Bagian 7–8), serta Backup & Restore (Bagian 9).
* Dilarang keras menelan exception secara senyap (`except Exception: pass`). Selalu lakukan `db.rollback()` pada sesi SQLAlchemy saat terjadi exception sebelum melempar ulang atau menangani error.

### Langkah 5 — Verifikasi Wajib (Compile Check + Pytest + Audit UI)
Sebelum menyatakan pekerjaan selesai, jalankan:
```bash
# 1. Cek kompilasi sintaks seluruh file yang disentuh
Scripts\python.exe -m py_compile main.py app/database.py app/migrations.py app/models.py desktop/api_client.py desktop/main_window.py

# 2. Jalankan test yang relevan dengan perubahan (cepat & terarah)
Scripts\python.exe -m pytest tests/test_<area_terkait>.py -v

# 3. Jika menyentuh navigasi, RBAC, atau skema/restore, jalankan test invarian inti
Scripts\python.exe -m pytest tests/test_feature_registry_single_source_of_truth.py tests/test_endpoint_auth_guards.py tests/test_migration_runner.py -q
```
> **Catatan Penting `tests/conftest.py`**: Test suite mengarahkan `DATABASE_URL` ke database MySQL khusus `pos_inventory_test_db` dan melakukan **`DROP DATABASE`** di awal & akhir sesi test. Jangan pernah mengarahkan `TEST_DATABASE_URL` ke database produksi `pos_inventory_db`!

### Langkah 6 — Review Diff & Keamanan Git Sebelum Commit
* Periksa `git status -s` dan `git diff` untuk memastikan tidak ada *debug print* yang tertinggal, tidak ada perubahan tak sengaja, dan **tidak ada file sensitif** yang ikut ter-stage:
  * **DILARANG KERAS COMMIT**: `.env`, `station_config.json`, `station_secrets.enc`, `tokoku.lic`, `*.db`, `*.sqlite`, `*.sql` (kecuali `migrations/*.sql`), `logs/`, `backups/`, `receipts/`, `journals/`.

## 3. Peta Arsitektur Sistem & Struktur Direktori

```text
TOKOKU/
├─ main.py                      # Bootstrap FastAPI: lifespan, security headers, error envelope, 16 router (170 endpoint)
├─ run.py                       # Launcher server backend (uvicorn main:app)
├─ desktop_app.py               # Launcher Desktop: cek dependensi, auto-start backend bila localhost, buka MainWindow
├─ init_db.py                   # Inisialisasi DB, create_all 43+ tabel ORM, seed data awal & CoA
├─ requirements.txt             # Daftar paket resmi (FastAPI, SQLAlchemy, PyMySQL, CustomTkinter, ttkbootstrap, dll.)
├─ app/                         # LAYER BACKEND (FastAPI)
│  ├─ config.py                 # Settings berbasis env (fail-fast menolak SECRET_KEY default/insecure)
│  ├─ database.py               # Dual-engine: MySQL utama (pool 30+50) & SQLite mirror (tokoku.db) + self-healing schema
│  ├─ models.py                 # 43+ tabel ORM (Master, POS, Shift, Inventori, Pengadaan, AP/AR, GL/CoA, AvgCost)
│  ├─ migrations.py             # Idempotent Migration Runner (MIG-001 s/d MIG-164+) & ensure_orm_columns_exist()
│  ├─ schemas.py                # Skema Pydantic request/response (Create/Update/Out & envelope paginasi)
│  ├─ auth.py                   # JWT HS256, bcrypt (trunc 72B), get_current_user, require_permission (Granular RBAC)
│  ├─ permissions_registry.py   # Single Source of Truth 52 permission keys dalam 9 grup bisnis
│  ├─ seed_data.py              # Seeder role, user admin, store, unit, kategori
│  ├─ sync_service.py           # Sinkronisasi dua arah: mirror master MySQL->SQLite & upload transaksi offline->MySQL
│  ├─ routers/                  # 16 Router API: auth, store, terminal, product, customer, inventory, procurement,
│  │                            # shift, pos, eod, dashboard, sync, settings, accounting, financial, license
│  ├─ services/
│  │  ├─ inventory_ledger_service.py # SSOT mutasi stok, canonical lock ordering (INV-004), snapshot harian/bulanan, recalc
│  │  ├─ moving_average_service.py   # Perhitungan HPP rata-rata bergerak (receive_cost, relieve_cost, get_avg_cost)
│  │  ├─ account_seed.py             # Seeder Chart of Accounts (CoA) standar ritel beserta akun kontra & pajak
│  │  ├─ journal_service.py          # SSOT Double-Entry General Ledger (batch EOD, real-time hooks, EOM, recalc/heal)
│  │  └─ financial_report_service.py # Komputasi Trial Balance, Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, CALK
│  └─ utils/
│     ├─ db_retry.py            # Decorator @retry_on_db_deadlock dengan bounded exponential backoff
│     ├─ money.py               # Kalkulasi moneter Decimal presisi tinggi (quantize_money 2 desimal)
│     └─ timezone.py            # Helper standar Waktu Indonesia Barat (now_wib, today_wib)
├─ desktop/                     # LAYER FRONTEND (Desktop GUI Tkinter + CustomTkinter + ttkbootstrap)
│  ├─ main_window.py            # MainWindow(tk.Tk): menubar 11 cascade, full-width kanvas (zero-sidebar), LazyViewRegistry, singleton report
│  ├─ navigation_registry.py    # FEATURE_REGISTRY (68+ fitur), MENU_CASCADES (11), SIDEBAR_ORDER/RULES (12), TAB_PERMISSION_MAP
│  ├─ api_client.py             # APIClient (161+ metode HTTP), Retry session, run_in_background(), _UI_QUEUE & _pump()
│  ├─ styles.py                 # Semantic color tokens WCAG, typography tokens, focus lifecycle, zebra striping
│  ├─ design_system.py          # Reusable UI builders (build_page_container, build_card, ds_label, ds_entry, DashedGridCell)
│  ├─ spacing.py                # Skala spasi standar (SP_0 s/d SP_32, PAGE_PADDING, CARD_PADDING, FORM_ROW_PADY)
│  ├─ config.py                 # Konfigurasi stasiun kasir (station_config.json) & enkripsi Fernet (station_secrets.enc)
│  ├─ locale_id.py              # Formatter Rupiah (format_rupiah, parse_rupiah_input), tanggal Indonesia, & WIB
│  ├─ license_core.py           # Verifikasi lisensi asimetris Ed25519, multi-NIC HWID fingerprint, anti-clock-rollback
│  ├─ thermal_printer.py        # Cetak struk ESC/POS silent print, label TSPL, A4 HTML print preview
│  ├─ receipt_formatter.py      # Formatter teks struk 58mm (32 char) & 80mm (48 char), X-Report, Z-Report, BKK/BKM
│  ├─ export_helper.py          # Ekspor CSV (utf-8-sig, delimiter ';', sanitasi formula injection) & Excel (.xlsx)
│  ├─ telegram_notifier.py      # Notifikasi Telegram async (11 kategori event operasional)
│  └─ views/                    # 63+ file view & dialog (button_helper, modal_helper, pagination_helper, datepicker_modal, dll.)
└─ tools/                       # UTILITAS OPERASIONAL & PEMELIHARAAN
   ├─ backup_db.py              # Engine Backup & Restore Dual-Engine (MySQL .sql + SQLite .db), SHA-256 sidecar, Safety Net
   ├─ scheduled_backup_runner.py# CLI runner Task Scheduler harian dengan pre-flight ping MySQL & notifikasi Telegram
   ├─ integrity_checker.py      # Audit integritas 5 lapis (stok vs ledger, keranjang yatim, shift gantung, duplikat, jurnal)
   ├─ windows_task_scheduler.py # Wrapper schtasks OS Windows (TOKOKU_Database_AutoBackup & TOKOKU_IntegrityCheck_Daily)
   └─ generate_routing_map.py   # Generator otomatis dokumentasi ROUTING_MAP.md
```

## 4. Standar Arsitektur Backend (FastAPI, RBAC, & Konkurensi)

### 4.1 Bootstrap, Lifespan, & Error Envelope Seragam (`main.py`)
1. **Urutan Startup (`lifespan`)**:
   * Validasi keamanan `SECRET_KEY` (menolak nilai default/insecure saat `not settings.DEBUG`).
   * Inisialisasi skema `Base.metadata.create_all(bind=engine)` diikuti `ensure_schema_migrations()` (menjalankan seluruh `MigrationStep` di `app/migrations.py`, `ensure_orm_columns_exist()`, dan seeding CoA standar).
   * Jika MySQL aktif, jalankan auto-sync master data ke SQLite lokal (`sync_mysql_to_sqlite_mirror()`) di background thread.
2. **Error Envelope Seragam**:
   Semua exception di seluruh router dibungkus menjadi JSON konsisten dengan `request_id` (dari header `X-Request-ID` atau auto-generate `req-<hex12>`):
   ```json
   {
     "error": {
       "code": "BAD_REQUEST | UNAUTHENTICATED | FORBIDDEN | NOT_FOUND | CONFLICT | VALIDATION_ERROR | DATABASE_INTEGRITY_CONFLICT | INTERNAL_SERVER_ERROR",
       "message": "Pesan bahasa Indonesia yang jelas untuk pengguna",
       "details": null,
       "request_id": "req-1a2b3c4d5e6f"
     }
   }
   ```
   Di dalam router, selalu lempar `raise HTTPException(status_code=..., detail="Pesan bahasa Indonesia")` — global handler di `main.py` otomatis membungkusnya ke dalam envelope di atas.

### 4.2 Autentikasi & Granular RBAC (52 Permission Keys dalam 9 Grup)
1. **Aturan Otorisasi Endpoint**:
   * Seluruh endpoint terproteksi **wajib** menggunakan dependency `Depends(require_permission("permission_key"))` atau `Depends(require_permission(["key_a", "key_b"]))` dari `app/auth.py`.
   * Jangan menulis pengecekan nama role secara *hardcode* di dalam fungsi router. User dengan role `Admin` atau wildcard `["*"]` otomatis lolos di dalam `require_permission`.
   * Gunakan `get_current_user` hanya untuk endpoint profil/lookup umum yang boleh diakses semua staf login, dan `get_current_user_optional` khusus untuk endpoint hibrida offline/mobile (seperti pemindaian KKSO mobile).
2. **Daftar 9 Grup Permission (`app/permissions_registry.py`)**:
   * **Penjualan (POS)** (4): `pos`, `pos_return`, `pos_history`, `pos_void`
   * **Sesi Shift Kasir** (4): `shift_open`, `shift_cash_move`, `shift_close`, `shift_history`
   * **Master Data** (7): `master_products`, `master_categories`, `master_units`, `master_racks`, `master_suppliers`, `master_customers`, `master_promos`
   * **Inventori & Gudang** (9): `inventory_stock_view`, `inventory_movement`, `inventory_replenishment`, `inventory_opname_start`, `inventory_opname_count`, `inventory_opname_revision`, `inventory_opname_finalize`, `inventory_opname_cancel`, `inventory_stock_recalc`
   * **Pembelian & Pengadaan** (7): `procurement_pr_create`, `procurement_pr_approve`, `procurement_po_create`, `procurement_gr_create`, `procurement_return_create`, `procurement_history`, `procurement_suppliers`
   * **Akuntansi & Keuangan** (6): `accounting_ap`, `accounting_ar`, `accounting_coa`, `accounting_journal`, `accounting_opening_balance`, `accounting_avg_cost`
   * **Tutup Periode & Audit** (4): `eod_z_report`, `eom_closing`, `audit_log_view`, `period_archive`
   * **Laporan-Laporan** (7): `report_sales`, `report_stock`, `report_procurement`, `report_financial`, `report_tax_recap`, `report_cash_flow`, `report_audit`
   * **Pengaturan Sistem** (4): `settings_store_profile`, `settings_users_roles`, `settings_terminals`, `settings_database_reset`

### 4.3 Daftar 16 Router API & Aturan Urutan Rute (Route Ordering)
> **Aturan Mutlak FastAPI Route Ordering**: Di setiap router, **subroute statis** (seperti `/racks`, `/categories`, `/units`, `/price-tags/queue`, `/promotions/list`, `/lookup/search`, `/active`, `/history`, `/pending-status`, `/monthly/history`) **WAJIB dideklarasikan sebelum route berparameter dinamis** (`/{id}`, `/{store_id}`, `/{product_id}`, `/{closing_no}`, `/{entry_id}`) agar path statis tidak tertelan sebagai parameter ID.

| No | Prefix Router | File Router (`app/routers/`) | Cakupan Fitur Utama |
|---|---|---|---|
| 1 | `/api/auth` | `auth_router.py` | Login JWT, `/me`, `/permissions/list`, CRUD Role & User |
| 2 | `/api/stores` | `store_router.py` | CRUD Toko/Cabang, CRUD Rak (`/racks`), Lembar Planogram (`/racks/{id}/planogram`) |
| 3 | `/api/terminals` | `terminal_router.py` | CRUD pendaftaran Terminal Kasir POS (`POS-01`, printer, scanner) |
| 4 | `/api/products` | `product_router.py` | CRUD Produk, Kategori, Satuan, Antrean Cetak Price Tag, Promosi & Simulasi, Bulk Import |
| 5 | `/api/customers` | `customer_router.py` | CRUD Pelanggan/Member, Lookup cepat, Penyesuaian poin loyalitas |
| 6 | `/api/inventory` | `inventory_router.py` | Siklus Stock Opname (KKSO), Mutasi Stok, Kartu Stok, Saldo Harian/Bulanan, Recalculate & Heal |
| 7 | `/api/procurement` | `procurement_router.py` | CRUD Supplier, Purchase Request (PR), Purchase Order (PO), Penerimaan Barang (BPB/GR), Retur Beli |
| 8 | `/api/shifts` | `shift_router.py` | Shift Aktif, Buka Shift, Mutasi Kas Laci (BKK/BKM), Tutup Shift, X-Report |
| 9 | `/api/pos` | `pos_router.py` | Scan Barcode, Preview Keranjang, Checkout (Tunai/QRIS/Debit/Kredit/Split Bill), Riwayat, Retur Jual |
| 10 | `/api/eod` | `eod_router.py` | Cek Pending Shift, Tutup Hari (`close-day` / Z-Report), Tutup Bulan (`close-month` / EOM) |
| 11 | `/api/dashboard` | `dashboard_router.py` | Ringkasan KPI Omset Harian, Breakdown Metode Bayar, Tren 7 Hari |
| 12 | `/api/sync` | `sync_router.py` | Status Koneksi Dual-Engine, Mirror Master ke SQLite, Upload Transaksi Offline ke MySQL |
| 13 | `/api/settings` | `settings_router.py` | Konfigurasi PPN Ritel (12% Inklusif) & Factory Reset Database (Admin + verifikasi password) |
| 14 | `/api/accounting` | `accounting_router.py` | Buku Utang Supplier (AP) + Cicilan, Buku Piutang Pelanggan (AR) + Cicilan, Rekap Pajak PPN & e-Faktur |
| 15 | `/api/financial` | `financial_router.py` | CRUD CoA, Jurnal Umum (GL), Saldo Awal, Trial Balance, 5 Laporan Keuangan, Recalc Avg Cost |
| 16 | `/api/license` | `license_router.py` | Aktivasi Lisensi Stasiun, Verifikasi Signature Ed25519, Status Masa Aktif/Trial |

### 4.4 Presisi Uang, Zona Waktu WIB, Idempotensi, & Anti-Deadlock
1. **Presisi Moneter (`app/utils/money.py`)**:
   * Dilarang menggunakan `float` untuk harga, diskon, PPN, HPP, atau saldo akun. Gunakan `Decimal` dan `quantize_money(val)` (`Decimal("0.01")`, `ROUND_HALF_UP`).
   * Pada model ORM, gunakan `Numeric(15, 2)` untuk nominal uang dan `Numeric(15, 4)` untuk harga pokok rata-rata per unit (`avg_cost`, `unit_cost`).
2. **Standar Waktu WIB (`app/utils/timezone.py`)**:
   * Seluruh pencatatan waktu transaksi, pembukaan/penutupan shift, dan tanggal tutup buku wajib memanggil `now_wib()` atau `today_wib()` (zona waktu `Asia/Jakarta` UTC+7), bukan `datetime.utcnow()` atau `date.today()` mentah.
3. **Idempotensi Endpoint Mutasi**:
   * Endpoint `POST /api/pos/checkout`, `POST /api/pos/return`, `POST /api/procurement/receipts`, dan `POST /api/procurement/returns` menerima `idempotency_key`. Jika terjadi retry dengan `idempotency_key` yang sudah tercatat, kembalikan record yang sudah ada tanpa menggandakan stok atau jurnal.
4. **Canonical Lock Ordering & Deadlock Retry (`INV-004`)**:
   * Saat mengunci beberapa baris stok toko/rak (`with_for_update()`), selalu urutkan ID secara deterministik (*ascending*, misal `sorted([from_id, to_id])`) seperti di `record_stock_movement()` (`app/services/inventory_ledger_service.py`) untuk mencegah *AB-BA deadlock*.
   * Gunakan decorator `@retry_on_db_deadlock` (`app/utils/db_retry.py`) pada transaksi tulis yang padat konkurensi.

## 5. Invarian Database, Migrasi, Costing, & Logika Bisnis Kritis

### 5.1 Skema Database, Migrasi Idempoten, & Self-Healing Runtime
* **Sinkronisasi `app/models.py` & `app/migrations.py`**: Setiap penambahan tabel, kolom, indeks, atau nilai `ENUM` pada `app/models.py` **wajib** diikuti penambahan `MigrationStep` baru (`MIG-XXX`) di `app/migrations.py` yang idempoten di MySQL maupun SQLite (periksa keberadaan tabel/kolom terlebih dahulu sebelum `ALTER TABLE`).
* **Self-Healing Runtime**: Jangan pernah menghapus mekanisme `heal_database_schema_if_needed()`, `ensure_orm_columns_exist()`, dan `is_restore_in_progress()` di `app/database.py`, `app/auth.py`, dan `main.py`. Jika server mendeteksi error MySQL `1054 (Unknown column)` atau `1146 (Table doesn't exist)` saat runtime (misalnya sesaat setelah restore backup versi lama), server otomatis menjalankan migrasi penyembuhan tanpa perlu restart manual.
* **Aturan Mirror Sync SQLite (`app/sync_service.py`)**:
  * Fungsi `sync_mysql_to_sqlite_mirror()` wajib memanggil `ensure_orm_columns_exist` pada MySQL dan `ensure_sqlite_schema_migrations` pada SQLite sebelum menyalin tabel master.
  * **Guard Tabel `product_avg_costs`**: Tabel `product_avg_costs` **DILARANG** dimasukkan ke dalam daftar `master_models` full-replace di `app/sync_service.py` agar riwayat rata-rata bergerak per toko tidak terhapus saat sinkronisasi master.

### 5.2 Mesin HPP Moving Average Costing (`app/services/moving_average_service.py`)
1. **Penyimpanan Biaya Historis**:
   * Tabel `product_avg_costs` menyimpan `(store_id, product_id, qty_on_hand, avg_cost DECIMAL(15,4), total_value DECIMAL(15,2))`.
   * Tabel `transaction_details` menyimpan snapshot `unit_cost` dan `line_cost` (`qty * unit_cost`) pada saat transaksi terjadi.
   * Tabel `stock_movements` menyimpan `unit_cost` pada setiap pergerakan stok.
2. **Rumus Mutasi Biaya**:
   * **Barang Masuk** (BPB/GR pembelian, retur jual pelanggan, surplus opname, stok awal):
     `new_qty = qty + delta`; `new_value = total_value + (delta * unit_price_inbound)`; `avg_cost = new_value / new_qty` (bila `qty <= 0` sebelum masuk, fallback `avg_cost = unit_price_inbound`).
   * **Barang Keluar** (Penjualan POS, retur beli ke supplier, defisit opname):
     Ambil snapshot `unit_cost = avg_cost` saat ini; `new_qty = qty - delta`; `new_value = avg_cost * new_qty` (`avg_cost` tidak berubah saat barang keluar).
3. **Sumber Pembacaan HPP (COGS)**:
   * Seluruh perhitungan HPP pada Laporan Penjualan, Laba Rugi, dan Batch Jurnal EOD wajib membaca **`SUM(transaction_details.line_cost)`** (atau fallback `qty * unit_cost` tersimpan), **bukan** mengalikan dengan `Product.buy_price` saat ini.

### 5.3 Resiliensi Shift Kasir, Station ID, & Split Bill POS
* **Penyelarasan `station_id` dan `register_no`**: Pada `station_config.json` dan `client_config`, identitas kasir harus selalu membaca `client_config.get("station_id") or client_config.get("register_no") or "POS-01"`, dan menyinkronkan kedua key tersebut saat shift dibuka atau konfigurasi station disimpan.
* **Fallback Endpoint `/api/shifts/active`**: Pada `app/routers/shift_router.py`, jika pencarian shift berstatus `OPEN` untuk `register_no` tertentu tidak ditemukan, backend wajib melakukan *fallback* mencari shift berstatus `OPEN` milik `current_user.id` di toko aktif (`store_id`) agar perbedaan konfigurasi `POS-01` vs `POS-02` tidak mengunci kasir di luar layar POS.
* **Proteksi State `active_shift` Saat Gangguan Jaringan**: Pada `MainWindow.refresh_active_shift()`, apabila `res is None` (terjadi error jaringan/server sementara), jangan pernah menimpa `self.active_shift = None`. Hanya kosongkan `self.active_shift = None` jika server secara eksplisit mengembalikan dictionary dengan `"has_active_shift": False`.
* **Pembaruan Header POS Reaktif**: Setiap kali tab POS dibuka atau `refresh_active_shift()` selesai, panggil `pos_view.update_shift_header()` agar informasi nomor shift, nama kasir, dan station pada banner POS selalu mutakhir.
* **Split Bill Multi-Metode (`PaymentMethodEnum.SPLIT`)**:
  * Rincian komponen bayar disimpan di `transaction_payments` (`TransactionPayment`) dan jumlah `amount` wajib sama dengan `grand_total`.
  * Akumulasi `ShiftLog` dan `DailyClosing` wajib memisahkan porsi `CASH` (dikurangi `change_amount`), `QRIS`, `DEBIT`, dan `CREDIT` dari baris `TransactionPayment`.
  * Jika ada komponen `CREDIT` pada Split Bill, sistem wajib membuat record `AccountsReceivable` sebesar porsi `CREDIT` tersebut dan mewajibkan pemilihan `customer_id`.

### 5.4 Invarian Rekapitulasi Saldo Stok Harian/Bulanan (Live Daily Balance & Anti-Truncation)
1. **Sinkronisasi Real-Time Hari Berjalan (`sync_today_daily_stock_balances`)**:
   * Tabel `daily_stock_balances` (`DailyStockBalance`) mencatat histori saldo harian per produk. Pada jam operasional aktif sebelum penutupan harian (EOD), baris saldo hari berjalan (`balance_date = today_wib()`) otomatis disinkronkan secara inkremental real-time saat transaksi penjualan POS (`create_transaction`), retur penjualan (`process_sales_return`), serta auto-synced saat API `get_daily_stock_balances_api` dan `get_monthly_stock_balances_api` diakses.
   * Mutasi penjualan (`sales_qty`), penerimaan pembelian (`purchase_qty`), retur beli, retur jual, dan penyesuaian opname wajib langsung tercermin *live* pada Laporan Rekapitulasi Mutasi Stok tanpa menunggu proses Tutup Harian (EOD).
2. **Invarian Keseimbangan Kuantitas Stok**:
   * Rumus invarian matematis: `opening_qty + total_in_qty - total_out_qty == closing_qty` wajib selalu bernilai benar secara matematis dan konsisten antara laporan harian, multi-hari, dan bulanan.
3. **Anti-Truncation & Prioritas Produk Bergerak**:
   * **DILARANG KERAS** membatasi query rekapitulasi mutasi stok dengan limit kecil statis (seperti `limit=200` atau `limit=500`) yang berisiko menenggelamkan/memotong SKU yang memiliki penjualan di katalog retail dengan puluhan ribu item. Gunakan `limit: Optional[int] = None` untuk menyajikan seluruh data relevan.
   * Seluruh query rekapitulasi stok wajib mengurutkan produk yang bergerak (`(total_in_qty + total_out_qty) > 0`) di urutan teratas (*descending*), sehingga produk yang terjual hari ini selalu muncul di baris terdepan pada tabel antarmuka maupun hasil ekspor CSV/Excel.

## 6. Standar Akuntansi Berpasangan (Double-Entry GL), PPN, & 5 Laporan Keuangan

Bagian ini menyatukan kaidah akuntansi baku (`ISTILAHAKUNTANSI.md`), spesifikasi mesin jurnal (`PLAN_LAPORAN_KEUANGAN_BACKOFFICE.md`), dan implementasi aktual di `app/services/account_seed.py`, `app/services/journal_service.py`, serta `app/services/financial_report_service.py`.

### 6.1 Bagan Akun Standar (Chart of Accounts / CoA) & Posisi Saldo Normal
Setiap akun di tabel `accounts` memiliki `account_type` (`ASET`, `KEWAJIBAN`, `EKUITAS`, `PENDAPATAN`, `BEBAN`), `normal_balance` (`DEBIT` atau `KREDIT`), dan `report_group` yang **wajib** sesuai dengan sub-kelas standar akuntansi. **Akun Kontra (⚠️)** memiliki `normal_balance` yang berlawanan dengan tipe akun induknya sehingga otomatis mengurangi nilai bersih (*neto*) kelompoknya:

| Kode | Nama Akun | Tipe (`account_type`) | Saldo Normal | Kelompok Laporan (`report_group`) | `is_cash` | Peran & Invarian Kritis |
|---|---|---|---|---|---|---|
| `1101` | Kas Tunai | `ASET` | `DEBIT` | `Aset Lancar` | Ya (`1`) | Kas laci/toko untuk penjualan tunai, BKK/BKM, bayar AP/AR tunai |
| `1102` | Bank | `ASET` | `DEBIT` | `Aset Lancar` | Ya (`1`) | Rekening bank toko, setoran/penarikan kas, pinjaman bank |
| `1103` | Settlement QRIS | `ASET` | `DEBIT` | `Aset Lancar` | Ya (`1`) | Penerimaan pembayaran QRIS (termasuk Kas & Setara Kas) |
| `1104` | Piutang Kartu Debit/Kredit | `ASET` | `DEBIT` | `Aset Lancar` | Tidak | Kliring pembayaran kartu EDC Debit/Kredit |
| `1201` | Piutang Usaha (Pelanggan Tempo) | `ASET` | `DEBIT` | `Aset Lancar` | Tidak | Penjualan kredit/tempo POS & pelunasan cicilan AR |
| `1202` | Cadangan Kerugian Piutang ⚠️ | `ASET` | **`KREDIT`** | `Aset Kontra` | Tidak | Pengurang nilai Piutang Usaha di Neraca |
| `1301` | Persediaan Barang Dagang | `ASET` | `DEBIT` | `Aset Lancar` | Tidak | Persediaan metode *perpetual moving average* |
| `1401` | PPN Masukan (Pajak Dibayar di Muka) | `ASET` | `DEBIT` | `Aset Lancar` | Tidak | **Khusus PPN pembelian (BPB/GR) & retur beli** |
| `1501` | Peralatan / Perlengkapan | `ASET` | `DEBIT` | `Aset Tetap` | Tidak | Aset tetap operasional toko |
| `1502` | Akumulasi Penyusutan Peralatan ⚠️ | `ASET` | **`KREDIT`** | `Aset Kontra` | Tidak | **Khusus penyusutan aset tetap (DILARANG untuk PPN!)** |
| `2101` | Utang Usaha (Supplier) | `KEWAJIBAN` | `KREDIT` | `Liabilitas Jangka Pendek` | Tidak | Pembelian barang tempo (BPB) & pelunasan cicilan AP |
| `2102` | Utang Gaji & Penggajian | `KEWAJIBAN` | `KREDIT` | `Liabilitas Jangka Pendek` | Tidak | Kewajiban gaji karyawan yang belum dibayar |
| `2103` | Utang Pajak (PPN Keluaran) | `KEWAJIBAN` | `KREDIT` | `Liabilitas Jangka Pendek` | Tidak | **Khusus PPN Keluaran dari penjualan POS & retur jual** |
| `2201` | Utang Bank (Jangka Panjang) | `KEWAJIBAN` | `KREDIT` | `Liabilitas Jangka Panjang` | Tidak | Pinjaman bank jangka panjang (Arus Kas Pendanaan) |
| `3101` | Modal Pemilik | `EKUITAS` | `KREDIT` | `Modal` | Tidak | Setoran modal awal (`OPENING_BALANCE`) & tambahan modal |
| `3201` | Ikhtisar Laba Rugi | `EKUITAS` | `KREDIT` | `Ikhtisar LR` | Tidak | Akun perantara penutupan buku bulanan (`EOM_CLOSING`) |
| `3301` | Laba Ditahan | `EKUITAS` | `KREDIT` | `Laba Ditahan` | Tidak | Akumulasi laba/rugi bersih yang telah ditutup |
| `3401` | Prive Pemilik ⚠️ | `EKUITAS` | **`DEBIT`** | `Modal` | Tidak | Pengambilan pribadi pemilik (pengurang ekuitas / Dividen PSE) |
| `3402` | Bagi Laba / Dividen Pemilik ⚠️ | `EKUITAS` | **`DEBIT`** | `Modal` | Tidak | Pembagian laba kepada pemilik (baris Dividen PSE) |
| `4101` | Penjualan Barang | `PENDAPATAN` | `KREDIT` | `Pendapatan Usaha` | Tidak | Pendapatan penjualan bruto (DPP sebelum diskon) |
| `4102` | Retur Penjualan ⚠️ | `PENDAPATAN` | **`DEBIT`** | `Pendapatan Kontra` | Tidak | Pengurang pendapatan dari barang yang dikembalikan pelanggan |
| `4103` | Diskon Penjualan ⚠️ | `PENDAPATAN` | **`DEBIT`** | `Pendapatan Kontra` | Tidak | Potongan harga/promo penjualan (diposting saat batch EOD) |
| `4104` | Potongan Penjualan ⚠️ | `PENDAPATAN` | **`DEBIT`** | `Pendapatan Kontra` | Tidak | Potongan penjualan tambahan |
| `4201` | Pendapatan Lain-lain | `PENDAPATAN` | `KREDIT` | `Pendapatan Lain` | Tidak | Kas masuk `OTHER_INCOME` pada shift kasir |
| `4202` | Pendapatan Selisih Kas (lebih) | `PENDAPATAN` | `KREDIT` | `Pendapatan Lain` | Tidak | Selisih kas laci lebih (*overage*) & surplus Stock Opname |
| `5101` | Harga Pokok Penjualan (HPP) | `BEBAN` | `DEBIT` | `HPP` | Tidak | Beban pokok barang terjual (`SUM(line_cost)`) |
| `6101` | Beban Gaji | `BEBAN` | `DEBIT` | `Beban Usaha` | Tidak | Beban gaji staf & operasional SDM |
| `6102` | Beban Sewa | `BEBAN` | `DEBIT` | `Beban Usaha` | Tidak | Beban sewa gedung/toko |
| `6103` | Beban Listrik & Air | `BEBAN` | `DEBIT` | `Beban Usaha` | Tidak | Beban utilitas listrik, air, internet |
| `6104` | Beban Lain-lain | `BEBAN` | `DEBIT` | `Beban Lain` | Tidak | Kas keluar `EXPENSE` / `PAID_OUT` pada shift kasir |
| `6105` | Beban Penyusutan | `BEBAN` | `DEBIT` | `Beban Usaha` | Tidak | Beban penyusutan bulanan (pasangan Debit dari `1502`) |
| `6201` | Beban Selisih Kas (kurang) | `BEBAN` | `DEBIT` | `Beban Lain` | Tidak | Selisih kas laci kurang (*shortage*) & defisit Stock Opname |

### 6.2 Aturan Posting Jurnal Hybrid & Arsip Jurnal Harian EOD
1. **Batch Harian EOD (`source_type='EOD_SALES'`) + Arsip XLSX Otomatis**:
   * Saat `POST /api/eod/close-day` dieksekusi, sistem membuat 1 batch jurnal agregat di `journal_entries` & `journal_lines` yang terikat pada `daily_closing_id` dalam transaksi DB yang sama.
   * **Sumber Baris Kas EOD**: Wajib dihitung dari agregat **`SUM(Transaction.grand_total)` per metode bayar** (`CASH` -> `1101`, `QRIS` -> `1103`, `DEBIT` -> `1104`, `CREDIT` -> `1201`), **bukan** dari `shift.total_*_sales` (karena total shift sudah dikurangi retur harian, sedangkan retur penjualan diposting secara real-time).
   * **Keseimbangan Penjualan, Diskon, & PPN**: Debit Kas/Piutang (`grand_total`) + Debit Diskon Penjualan (`4103`) = Kredit Penjualan Barang (`4101`, sebesar DPP bruto) + Kredit Utang Pajak (`2103`, sebesar `tax_amount`).
   * **Pengakuan HPP Harian**: Debit HPP (`5101`), Kredit Persediaan Barang Dagang (`1301`) sebesar `SUM(TransactionDetail.line_cost)`.
   * **Arsip File Fisik EOD (Best-Effort Setelah Commit)**: Setelah transaksi EOD berhasil di-`commit`, sistem otomatis mengekspor file arsip jurnal harian ke `journals/<tahun>/<bulan>/JURNAL_<store_id>_<YYYYMMDD>.xlsx`. Kegagalan penulisan file disk **tidak boleh** membatalkan status closing di database (cukup dicatat ke `logger.error`).
2. **Posting Real-Time (Non-POS)**:
   * **BPB / Goods Receipt (`PURCHASE_RECEIPT`)**: Debit Persediaan (`1301`) + Debit PPN Masukan (`1401` bila kena pajak), Kredit Utang Usaha (`2101` bila tempo) atau Kas/Bank (`1101`/`1102` bila tunai).
   * **Retur Pembelian (`PURCHASE_RETURN`)**: Debit Utang Usaha (`2101` / Kas), Kredit Persediaan (`1301`) + Kredit PPN Masukan (`1401`).
   * **Retur Penjualan (`SALES_RETURN`)**: Debit Retur Penjualan (`4102`, DPP) + Debit Utang Pajak (`2103`, PPN), Kredit Kas/Piutang (`1101`/`1201`); disertai jurnal balik HPP: Debit Persediaan (`1301`), Kredit HPP (`5101`).
   * **Cicilan AP (`AP_PAYMENT`) & Cicilan AR (`AR_PAYMENT`)**: Diposting real-time saat cicilan dibayar/diterima.
   * **Finalisasi Stock Opname (`STOCK_OPNAME`)**: Defisit -> Debit `6201`, Kredit `1301`; Surplus -> Debit `1301`, Kredit `4202`.
3. **Rekonstruksi & Self-Healing Jurnal Historis (`recalculate_and_heal_financial_journals`)**:
   * Saat pengguna menjalankan **Rekalkulasi & Sinkronisasi Saldo**, engine memindai seluruh dokumen sumber sejak awal transaksi toko (*Full Inception*) hingga tanggal akhir audit (`DailyClosing`, `Transaction` pada hari yang belum EOD, `GoodsReceipt`, `PurchaseReturn`, `SalesReturn`, `CashMovement`, `StockOpnameSession`, `PayableInstallment`, `ReceivableInstallment`) dan merekonstruksi jurnal yang belum terbentuk secara idempoten.

### 6.3 Rumus & Invarian 5 Laporan Keuangan (`financial_report_service.py`)
Seluruh laporan keuangan dihitung secara *read-only* dari `journal_entries` (`status='POSTED'`) + `journal_lines`:
* **Rumus Saldo Normal Akun**:
  * Jika `normal_balance == 'DEBIT'`, maka `saldo_normal = SUM(debit) - SUM(credit)`.
  * Jika `normal_balance == 'KREDIT'`, maka `saldo_normal = SUM(credit) - SUM(debit)`.
  * Dengan rumus ini, **akun kontra** otomatis menghasilkan nilai negatif terhadap kelompok induknya.
* **1. Laporan Posisi Keuangan / Neraca (`/reports/balance-sheet`)**:
  * Menyajikan `ASET` (Aset Lancar + Aset Tetap neto dikurangi Aset Kontra), `LIABILITAS` (`KEWAJIBAN`), dan `EKUITAS` (Modal + Laba Ditahan + Laba/Rugi berjalan dikurangi Prive/Dividen).
  * **Invarian Wajib**: `Total Aset == Total Liabilitas + Total Ekuitas` (selisih wajib `0.00`).
* **2. Laporan Laba Rugi (`/reports/income-statement`)**:
  * `Pendapatan Usaha Netto` (`4101` dikurangi kontra `4102`, `4103`, `4104`) `- HPP` (`5101`) `= Laba Kotor` `+ Pendapatan Lain` (`4201`, `4202`) `- Beban Usaha` (`6101..6105`) `- Beban Lain` (`6104`, `6201`) `= Laba/Rugi Bersih`.
* **3. Laporan Perubahan Ekuitas (`/reports/equity`)**:
  * Wajib menampilkan 5 komponen baku: **Modal Awal**, **Tambahan Modal**, **Laba/Rugi Tahun Berjalan**, **Dividen / Prive** (`3401` + `3402`), dan **Modal Akhir**.
  * **Invarian Wajib**: `Modal Akhir` wajib sama persis dengan total `EKUITAS` pada Neraca akhir periode.
* **4. Laporan Arus Kas Metode Langsung (`/reports/cash-flow`)**:
  * Mengelompokkan mutasi pada akun ber-flag `is_cash = True` (`1101`, `1102`, `1103`) ke dalam 3 aktivitas: **Arus Kas Operasi**, **Arus Kas Investasi** (pembelian/pelepasan aset tetap `1501`), dan **Arus Kas Pendanaan** (setoran modal `3101`, pinjaman/angsuran bank `2201`).
  * **Invarian Wajib**: `Arus Kas Operasi + Investasi + Pendanaan == Saldo Kas Akhir - Saldo Kas Awal`.
* **5. Catatan Atas Laporan Keuangan / CALK (`/reports/notes`)**:
  * Wajib memuat 3 bagian utama: **Kebijakan Akuntansi** (metode *Moving Average* perpetual & PPN ritel), **Rincian Akun** (persediaan, AP, AR, kas & setara kas, jurnal koreksi manual), dan **Informasi Penting Lainnya** (status verifikasi keseimbangan neraca & arus kas).

## 7. Arsitektur Frontend Desktop, Navigasi, Thread-Safety, & Shortcut

### 7.1 Invarian Navigasi & Registri Fitur (`desktop/navigation_registry.py` & `desktop/main_window.py`)
> **PERINGATAN KERAS TEST INVARIAN (`tests/test_feature_registry_single_source_of_truth.py`)**:
> * Jumlah cascade menubar atas **WAJIB tetap 11** (`len(MENU_CASCADES) == 11`).
> * Jumlah entri aturan navigasi/hak akses cepat **WAJIB tetap 12** (`len(SIDEBAR_ORDER) == len(SIDEBAR_RULES) == 12`) untuk menjaga integritas pemetaan izin RBAC.
> * Saat menambah fitur/halaman baru, daftarkan ke `FEATURE_REGISTRY` dan sisipkan sebagai sub-item di salah satu dari 11 cascade yang sudah ada (misal `menu_accounting` atau `menu_reports`). **Jangan pernah menambah cascade ke-12 atau entri ke-13 pada aturan navigasi!**

* **Kontrak View Standar**: Setiap halaman adalah subclass `tk.Frame` (atau `ctk.CTkFrame`) dengan signature `__init__(self, parent, main_app)`, metode `_build_ui()`, dan metode `load_data()` yang dipanggil otomatis oleh `switch_to_tab()` melalui `LazyViewRegistry`.
* **Granular Menu Lockout**: `AutoNumberedMenuBar` dan `AutoNumberedMenu` mengevaluasi `self.has_permission(perm_keys)`. Item menu yang tidak diizinkan untuk role aktif otomatis diset `state="disabled"` (abu-abu). Jika seluruh sub-item dalam sebuah cascade tidak diizinkan, cascade utama tersebut otomatis dinonaktifkan.

### 7.2 Thread-Safety Tkinter & `APIClient` (`desktop/api_client.py`)
1. **Aturan Emas Asinkronitas UI**:
   * **DILARANG KERAS** memanggil `api_client.*` secara sinkron di main thread UI. Selalu bungkus dengan `run_in_background(task_fn, on_done=..., on_error=..., root=self)`.
   * **DILARANG KERAS** menyentuh widget Tkinter/CustomTkinter (`configure`, `insert`, `destroy`, `messagebox`) dari dalam fungsi worker `task_fn`. Seluruh manipulasi UI wajib berada di dalam callback `on_done` atau `on_error` setelah memeriksa `if not self.winfo_exists(): return`.
2. **Kompatibilitas Signature Callback di `_pump()`**:
   * Callback `on_done` di berbagai view memiliki dua variasi signature: `on_done(res)` (1 argumen) dan `on_done(res, exc)` (2 argumen). Saat *background task* tanpa handler `on_error` mengalami kegagalan, worker mengirim tuple 2 elemen `(None, exc)` ke `_UI_QUEUE`. Di `_pump()`, pemeriksaan `inspect.signature(cb)` dan fallback `elif len(call_args) == 2: cb(call_args[0])` wajib dipertahankan agar tidak pernah memicu `TypeError: ... takes 1 positional argument but 2 were given`.
3. **Konfigurasi Retry & Timeout HTTP**:
   * Pada `APIClient._configure_session()`, objek `urllib3.util.retry.Retry` wajib menggunakan `raise_on_status=False` (`Retry(total=2, backoff_factor=0.3, status_forcelist=(500, 502, 503, 504), raise_on_status=False)`).
   * Endpoint berat seperti `POST /api/inventory/recalculate` dan `POST /api/financial/recalculate-avg-cost` wajib dipanggil dengan `timeout=300` detik.

### 7.3 Pintasan Keyboard (Shortcuts), Percetakan, Ekspor, & Keamanan Kredensial Lokal
* **Pintasan Keyboard Global & POS**:
  * Global (`MainWindow`): `F1` (Buka POS), `F2` (Fokus Scanner Barcode), `F4` (Bayar Tunai), `F5` (Segarkan Dashboard), `F8` (Bayar QRIS), `F11` (Toggle Kiosk Fullscreen), `Ctrl+L` (Kunci Layar / Logout Cepat), `Escape` (Tutup View/Modal Aktif).
  * POS & Dialog Pembayaran (`pos_view.py` & `payment_dialog.py`): `F4` (Tunai), `F7` / `F9` (Debit/EDC), `F8` (QRIS), `Alt+K` (Kredit/Tempo AR), `F12` / `Enter` (Selesaikan Pembayaran), `Delete` (Hapus baris keranjang).
* **Percetakan Struk & Label (`thermal_printer.py` & `receipt_formatter.py`)**:
  * Pencetakan ke spooler Windows (`print_receipt_silent`) wajib dijalankan di thread background.
  * Lebar karakter struk: `CHARS_58 = 32` dan `CHARS_80 = 48`.
  * Cetak laporan keuangan / dokumen A4 menggunakan template HTML CSS `@page { size: A4 ... }` dengan `window.onload = () => window.print()` (tanpa menambah library PDF eksternal).
* **Ekspor CSV & Excel (`export_helper.py`)**:
  * Ekspor CSV wajib menggunakan encoding `utf-8-sig`, delimiter `;` (standar Excel Indonesia), dan sanitasi *formula injection* (`=`, `+`, `-`, `@` di awal sel).
* **Penyimpanan Rahasia Lokal (`station_secrets.enc`)**:
  * Token Bot Telegram dan rahasia stasiun disimpan terenkripsi dengan **Fernet** di `station_secrets.enc` (kunci diturunkan dari hardware fingerprint via SHA-256), bukan plaintext di `station_config.json`.

## 8. Standar Baku UX/UI & Konsistensi Antar Halaman (Mandatory Design System)

Seluruh halaman (*view*), jendela laporan *standalone*, dan dialog *modal* di `desktop/views/*.py` **wajib 100% seragam** mengikuti spesifikasi numerik dan visual dari `desktop/styles.py`, `desktop/design_system.py`, `desktop/spacing.py`, dan `desktop/views/button_helper.py`. **Dilarang keras menulis hardcoded hex color, font tuple acak, atau angka padding sembarangan.**

### 8.1 Palet Warna Semantik & Token Domain Cetak Fisik (`desktop/styles.py`)

| Kategori / Elemen UI | Nama Token (`desktop/styles.py`) | Nilai Hex | Aturan Penggunaan Wajib |
|---|---|---|---|
| **Latar Belakang Halaman / Window** | `BG_MAIN` / `BG_APP_CANVAS` / `BG_MODAL_CANVAS` | `#f1f5f9` | Latar kanvas utama di belakang kartu pada seluruh halaman dan modal (Slate-100). |
| **Kartu Kontainer / Form / Tabel** | `BG_SURFACE_CARD` / `BG_CARD` / `BG_MODAL_CARD` | `#ffffff` | Latar kartu header halaman, kartu filter, kartu tabel, dan kartu form (Pure White). |
| **Header Utama, Modal, & Aksen Brand** | `BG_SIDEBAR_TEAL` / `BG_MODAL_HEADER` / `COLOR_PRIMARY` | `#0f766e` | Latar header modal, seleksi baris aktif Treeview, dan warna aksen judul halaman (Deep Emerald Teal). |
| **Hover & Active State** | `BG_SIDEBAR_HOVER` / `BG_SIDEBAR_ACTIVE` | `#115e59` / `#134e4a` | Efek sorot tombol aksi navigasi dan badge pada header gelap. |
| **Latar Input Field Aktif** | `BG_INPUT_FIELD` | `#ffffff` | Latar dalam `CTkEntry`, `tk.Entry`, dan `ttk.Combobox` aktif. |
| **Latar Grup / Baris Genap Tabel** | `BG_INPUT_MUTED` / `BG_ROW_EVEN` | `#f8fafc` | Latar kontainer ringkasan sekunder dan baris genap tabel (Slate-50). |
| **Latar Input Disabled / Header Tabel** | `BG_INPUT_DISABLED` / `BG_STATUS_BAR` | `#e2e8f0` | Latar field `disabled` dan header kolom `Treeview.Heading` (Slate-200). |
| **Teks Utama / Sekunder / Muted** | `TEXT_PRIMARY` / `TEXT_SECONDARY` / `TEXT_MUTED` | `#0f172a` / `#1e293b` / `#475569` | Hirarki warna teks dengan kontras WCAG AA di atas latar terang. |
| **Border Normal & Fokus Input** | `BORDER_DEFAULT` / `BORDER_FOCUS` | `#cbd5e1` / `#0284c7` | Garis tepi kartu (`1px`) & ring fokus biru (`2px`) saat input aktif. |
| **Border & Latar Validasi Error** | `BORDER_ERROR` / `BG_ERROR` / `TEXT_ERROR` | `#dc2626` / `#fef2f2` / `#991b1b` | Garis tepi (`2px`), latar, dan teks pesan saat validasi input gagal. |
| **Warna Aksi & Status Semantik** | `COLOR_BLUE` / `COLOR_SUCCESS` / `COLOR_WARNING` / `COLOR_DANGER` | `#0284c7` / `#059669` / `#d97706` / `#dc2626` | Warna indikator KPI, badge status, dan teks nominal positif/negatif. |
| **Semantic Tint Containers** | `BG_SUCCESS` / `BG_WARNING_LIGHT` / `BG_INFO` / `BG_TEAL_TINT` | `#f0fdf4` / `#fffbeb` / `#f0f9ff` / `#f0fdfa` | Latar lembut untuk kartu KPI, banner informasi, dan kotak status. |
| **Palet Grafik Analitik** | `CHART_PALETTE` | `["#0f766e", "#0284c7", ...]` | Urutan warna resmi untuk grafik tren penjualan & dashboard. |
| **Token Cetak Fisik & Hardware** | `PRINT_INK_BLACK` / `PRINT_PAPER_WHITE` / `PRINT_PAPER_YELLOW` / `PRINT_BANNER_RED` | `#000000` / `#ffffff` / `#ffeb3b` / `#dc2626` | Khusus kanvas preview cetak struk thermal, barcode, dan price tag rak agar tidak terdistorsi tema UI. |

### 8.2 Skala Tipografi & Pencegahan Teks Terpotong (`desktop/design_system.py`)
* **Font Family**: `FONT_NAME` (`"Segoe UI"` di Windows, fallback otomatis `"Roboto"` -> `"Helvetica Neue"` -> `"Arial"`) untuk seluruh teks antarmuka; `FONT_MONO_NAME` (`"Consolas"`) untuk angka total kasir, SKU/Barcode, dan struk.
* **Skala Ukuran & Ketebalan Huruf Wajib**:

| Tingkat Tipografi | Token / Konstanta | Spesifikasi Tuple `(Family, Size, Weight)` | Token Warna Default | Penggunaan Wajib |
|---|---|---|---|---|
| **Judul Besar Halaman** | `FONT_PAGE_TITLE` / `FONT_TITLE` | `(FONT_NAME, 16, "bold")` | `TEXT_PRIMARY` (`#0f172a`) | Judul utama dashboard atau layar informasi utama. |
| **Judul Banner Halaman / Modal** | `FONT_SECTION` | `(FONT_NAME, 12, "bold")` | `COLOR_PRIMARY` (`#0f766e`) / `TEXT_ON_DARK` | Judul di kartu header halaman (**HURUF KAPITAL**) dan judul header modal. |
| **Sub-Judul Seksi / Kartu** | `FONT_SUB_SECTION` / `FONT_SUBTITLE` | `(FONT_NAME, 11, "bold")` | `TEXT_PRIMARY` (`#0f172a`) | Judul sub-bagian di dalam kartu form atau panel rincian. |
| **Label Form & Header Tabel** | `FONT_LABEL` / `FONT_BOLD` / `FONT_EMPHASIS` | `(FONT_NAME, 10, "bold")` | `TEXT_SECONDARY` (`#1e293b`) | Label field input form, judul kolom `Treeview.Heading`, dan ringkasan total bawah. |
| **Teks Isi Tabel & Input Utama** | `FONT_BODY` / `FONT_REGULAR` | `(FONT_NAME, 10)` | `TEXT_PRIMARY` (`#0f172a`) | Seluruh baris data di dalam `ttk.Treeview` dan teks input form modal. |
| **Label Filter, Input Filter, & Meta** | `FONT_CAPTION` / `FONT_SMALL` | `(FONT_NAME, 9)` atau `(FONT_NAME, 9, "bold")` | `TEXT_SECONDARY` / `TEXT_MUTED` | Label bar pencarian/filter (`Periode:`, `Kategori:`), isi `CTkEntry` filter/tanggal, dan subjudul halaman. |
| **Teks Mikro / Badge Status** | `FONT_MICRO` | `(FONT_NAME, 8)` atau `(FONT_NAME, 8, "bold")` | `TEXT_MUTED` (`#475569`) | Keterangan waktu berjalan, badge status topbar, dan teks bantuan kecil. |
| **Nominal Grand Total Kasir** | `FONT_LARGE_TOTAL` | `("Consolas", 22, "bold")` | `POSNET_YELLOW` / `TEXT_PRIMARY` | Angka Grand Total pada layar kasir POS dan dialog pembayaran. |

* **Anti-Teks-Terpotong & Anti-Komponen-Terpotong pada Dialog / Modal (Wajib)**:
  1. **Dynamic Wrap**: Gunakan `ds_label(..., auto_wrap=True)` atau panggil `auto_wrap_label(lbl)` pada seluruh label deskripsi/peringatan panjang agar `wraplength` mengikuti lebar kontainer secara dinamis.
  2. **Padding Tepi Kiri Label Form**: Pada form grid 2 kolom di modal (`StandardModal`), label di kolom 0 wajib memiliki padding horizontal `padx=(scale_dpi(6), scale_dpi(10))` (atau `padx=(SP_6, SP_10)`) dan lebar kolom minimum `minsize=FORM_LABEL_WIDTH` (160px). Dilarang keras menempatkan label pada pixel 0 (`padx=0`) tanpa margin karena menyebabkan pemotongan huruf kapital/tebal terdepan (*left-side glyph clipping*, seperti huruf 'I' pada "IP Server / Host").
  3. **Tinggi Dialog & Konten Panjang (Overflow / Scrollable Guard)**: Pada modal dengan konten vertikal panjang yang berpotensi melebihi batas layar (seperti dialog konfigurasi database, sinkronisasi, atau form bertingkat), dialog WAJIB mengaktifkan `scrollable=True` pada `StandardModal` serta menetapkan tinggi awal yang proporsional (misal `height=scale_dpi(660)` hingga `680`), sehingga baris status terbawah dan tombol aksi sinkronisasi/eksekusi tidak pernah terpotong atau terdorong keluar layar (*hidden overflow*).
  4. **Pencegahan Teks Terpotong Vertikal pada Card / Status Banner**: Setiap kartu indikator atau status banner bertingkat (seperti kartu status engine / antrean transaksi) wajib memiliki padding vertikal internal dan eksternal (`pady=SP_8` atau `SP_10`) yang memadai sehingga baris teks terbawah tidak terpotong garis batas bawah kartu.

### 8.3 Skala Spasi, Padding, & Struktur Tata Letak Kartu (`desktop/spacing.py`)
* **Token Spasi Dasar**: `SP_0 = 0`, `SP_2 = 2`, `SP_4 = 4`, `SP_6 = 6`, `SP_8 = 8`, `SP_10 = 10`, `SP_12 = 12`, `SP_14 = 14`, `SP_16 = 16`, `SP_20 = 20`, `SP_24 = 24`, `SP_32 = 32`.
* **Konstanta Layout Standar**:
  * `PAGE_PADDING = (16, 12)` — padding tepi luar halaman view.
  * `CARD_PADDING = (12, 10)` — padding dalam kartu putih.
  * `SECTION_GAP_Y = (0, 8)` — jarak vertikal antar kartu.
  * `TREE_VIEW_PADDING = (12, (12, 4))` — padding pembungkus tabel Treeview.
  * `FORM_ROW_PADY = 8`, `FORM_LABEL_WIDTH = 160`, `FIELD_GAP_X = 10` — standar grid form 2 kolom di dalam `StandardModal`.
* **Struktur Halaman Standar (3–4 Kartu Bertumpuk Vertikal)**:
  1. **Wrapper Luar (`container`)**: `tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)`, `pack(fill="both", expand=True)`.
  2. **Kartu 1 — Header Halaman (`head_card`)**: `ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)` dengan `pack(fill="x", pady=(SP_0, SP_10))`. Kiri: Judul kapital `FONT_SECTION` (`fg=COLOR_PRIMARY`) + subjudul `FONT_CAPTION` (`fg=TEXT_MUTED`). Kanan: Tombol aksi utama halaman (`size="md"`, `padx=(SP_0, SP_8)`).
  3. **Kartu 2 — Filter & Pencarian (`filt_card`)**: `ctk.CTkFrame` putih di bawah header untuk input periode tanggal, dropdown filter, dan kolom pencarian.
  4. **Kartu 3 — Ringkasan KPI (`kpi_frame`, opsional)**: Baris kartu indikator ringkasan di atas tabel.
  5. **Kartu 4 — Tabel Data (`table_card`)**: `ctk.CTkFrame` putih dengan `pack(fill="both", expand=True)` berisi `ttk.Treeview`, scrollbar, dan `TablePaginator`.

### 8.4 Standar Ukuran & Varian Tombol (`desktop/views/button_helper.py`)
Seluruh tombol wajib dibuat menggunakan `UIButton` atau factory helper `create_btn_*`:

| Ukuran (`size`) | Font Tombol | Padding Horizontal (`padx`) | Padding Vertikal (`pady`) | Lokasi Penggunaan Wajib |
|---|---|---|---|---|
| **`"sm"`** | `(FONT_NAME, 9, "bold")` | `scale_dpi(10)` | `scale_dpi(5)` | Tombol di dalam bar filter (`Pilih Tgl`, `Filter`, `Hari Ini`, `Bulan Ini`, `Reset`), tombol navigasi paginasi (`Awal`, `◀ Prev`, `Next ▶`, `Akhir`), tombol aksi baris, dan topbar. |
| **`"md"`** *(Default)* | `(FONT_NAME, 10, "bold")` | `scale_dpi(14)` | `scale_dpi(8)` | Tombol utama di kanan Header Halaman (`Segarkan Data`, `Export ke Excel`, `Tambah Produk`, `Cetak`) serta tombol aksi di bagian bawah modal (`Simpan`, `Tutup`). |
| **`"lg"`** | `(FONT_NAME, 11, "bold")` | `scale_dpi(18)` | `scale_dpi(10)` | Tombol CTA utama berprioritas tinggi (seperti `LOGIN`, `BAYAR [F2]`, `PROSES TUTUP HARI`). |
| **`"xl"`** | `(FONT_NAME, 12, "bold")` | `scale_dpi(22)` | `scale_dpi(12)` | Tombol layar sentuh utama pada terminal kasir POS. |

* **Varian Warna Tombol**:
  * `create_btn_primary` (biru `#0284c7`): Aksi utama halaman, simpan perubahan, cetak ulang struk, proses data.
  * `create_btn_success` (hijau emerald `#059669`): Tambah data baru (`+ Tambah ...`), Export ke Excel, Buka Shift, Otorisasi/Setujui.
  * `create_btn_danger` (merah `#dc2626`): Hapus data, Batalkan/Void transaksi, Retur, Reset database.
  * `create_btn_warning` (amber `#d97706`): Edit/Ubah data, Koreksi/Revisi stok, Rekalkulasi.
  * `create_btn_secondary` (slate `#64748b`, berlatar belakang warna abu-abu solid dengan teks putih kontras): `Segarkan Data`, `Filter`, `Tutup`, `Batal [Esc]`, `Kosongkan`, `↺ Reset`. Seluruh tombol Reset wajib menggunakan varian ini agar memiliki latar belakang warna solid yang konsisten dengan tombol aksi lainnya (dilarang menggunakan `create_btn_outline` transparan untuk tombol Reset).
  * `create_btn_outline` (putih ber-border `#cbd5e1`): `Pilih Tgl`, preset periode (`Hari Ini`, `Bulan Ini`), tombol tab sekunder, dan paginasi.

### 8.5 Standar Ukuran Form Pencarian, Form Tanggal, & Dropdown Filter
1. **Form Input Tanggal (`ent_start_date`, `ent_end_date`)**:
   * Komponen: `ctk.CTkEntry` dengan **`width=95`**, **`height=28`**, **`font=(FONT_NAME, 9)`**, **`corner_radius=4`**, `fg_color=BG_INPUT_FIELD`, `text_color=TEXT_PRIMARY`, `border_color=BORDER_DEFAULT`, `border_width=1`.
   * Format nilai tanggal wajib `YYYY-MM-DD` dan dipasangi `attach_focus_lifecycle(entry)`.
   * Tepat di sebelah kanan `CTkEntry` tanggal (`padx=(SP_0, SP_2)`), pasang tombol kalender `create_btn_outline(parent, text="Pilih Tgl", size="sm", command=lambda: DatePickerModal(...))` dengan `padx=(SP_0, SP_4)`.
   * Gunakan label pemisah `tk.Label(parent, text="s.d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)` dengan `padx=SP_2`.
2. **Form Input Pencarian Kata Kunci (`ent_search`)**:
   * Komponen: `ctk.CTkEntry` dengan **`width=260`** (rentang `170`–`260`), **`height=28`**, **`font=(FONT_NAME, 9)`**, **`corner_radius=4`** (subtle rounding, bukan melingkar lonjong), `fg_color=BG_INPUT_FIELD`, `text_color=TEXT_PRIMARY`, `placeholder_text_color=TEXT_PLACEHOLDER`, `border_color=BORDER_DEFAULT`, `border_width=1`.
   * Wajib memiliki `placeholder_text` yang jelas, mengikat `<Return>` atau `<KeyRelease>` ke pemfilteran data, dan memanggil `attach_focus_lifecycle(self.ent_search)`.
   * Di sebelah kanannya letakkan tombol aksi pemfilteran / `Terapkan` (`create_btn_primary`) dan tombol `↺ Reset` (`create_btn_secondary`, dengan background warna solid).
3. **Dropdown Filter (`ttk.Combobox`)**:
   * Gunakan `state="readonly"`, **`font=(FONT_NAME, 9)`**, **`width=14`** (rentang `11`–`18`), **`ipady=2`**, `padx=(SP_0, SP_10)`, dan ikat `<<ComboboxSelected>>` ke pemfilteran data.
   * Gaya visual combobox diatur melalui tema terpusat (`TCombobox` di `desktop/styles.py`) dengan border `1px solid BORDER_DEFAULT` (`#cbd5e1`), `relief="solid"`, `borderwidth=1`, dan latar `BG_INPUT_FIELD` agar selaras sempurna dengan komponen `ctk.CTkEntry` di sebelahnya.

### 8.6 Standar Data Table (`ttk.Treeview`), Header Kolom, Alignment, & Paginasi
1. **Gaya Visual Tabel & Header**:
   * `Treeview`: `rowheight = scale_dpi(30)`, `font = (FONT_NAME, 10)`, `show="headings"`, `selectmode="browse"`, latar baris dipilih `BG_SIDEBAR_TEAL` (`#0f766e`) dengan teks `#ffffff`.
   * `Treeview.Heading`: Latar `#e2e8f0`, teks `#0f172a`, `font = (FONT_NAME, 10, "bold")`, `relief = "flat"`.
   * **Zebra Striping Wajib**: Panggil `setup_treeview_zebra_striping(self.tree)` saat inisialisasi dan sertakan `tags=(get_zebra_tag(idx),)` pada setiap `self.tree.insert(...)`.
2. **Aturan Alignment (`anchor`) & Lebar Kolom (`width`)**:
   * **Rata Tengah (`anchor="center"`)**: Nomor urut (`#` / `no`, `width=36`), Tanggal & Jam (`width=115`–`125`), Qty, Satuan, Shift, Metode Bayar, Status Badge, Persentase (`width=55`–`95`).
   * **Rata Kiri (`anchor="w"`)**: Nomor Dokumen / SKU / Barcode (`width=115`–`130`), Nama Produk / Barang (`width=220`–`360`), Kategori / Kasir / Pelanggan / Supplier / Keterangan (`width=100`–`160`).
   * **Rata Kanan (`anchor="e"`) — WAJIB UNTUK SELURUH NOMINAL UANG / RUPIAH**: Seluruh kolom harga, diskon, DPP, PPN, HPP, subtotal, grand total, saldo kas, utang/piutang, debit, kredit, dan nilai valuasi stok **wajib `anchor="e"`**, `width=105`–`135`, dan diformat dengan `format_rupiah(val)`.
3. **Paginasi (`TablePaginator`)**:
   * Wajib dipasang di bagian bawah `table_card` dengan opsi ukuran halaman `15/25/50/100/Semua` (dilengkapi guard konfirmasi performa bila memilih `Semua` untuk `> 500` baris).

### 8.7 Aturan Pembukaan Menu Laporan: Standalone Full Screen & Singleton Guard (Anti-Buka 2 Kali)
1. **Khusus Menu J. Laporan-laporan (Analysis & Audit Documents)**:
   * Setiap menu di bawah **Menu J. Laporan-laporan** (`report_*`) dibuka di dalam jendela *standalone* (`tk.Toplevel`) yang otomatis tampil **Full Screen / Maximized** (`win.state("zoomed")` pada Windows dengan fallback `win.attributes("-zoomed", True)`, ukuran minimum `minsize(scale_dpi(1024), scale_dpi(680))`, ikon aplikasi `set_window_icon(win)`, dan latar `BG_MAIN`).
   * Dilengkapi topbar konsisten utilitas berisi tombol **Tutup Laporan [Esc]**, badge penanda modul `📊 JENDELA LAPORAN RESMI (STANDALONE)`, serta instance view laporan yang mengisi penuh area jendela (`fill="both", expand=True`).
2. **Pengecekan Singleton (`_open_report_windows` — Tidak Bisa Dibuka 2 Kali)**:
   * `MainWindow` memelihara dictionary `self._open_report_windows: Dict[str, tk.Toplevel] = {}`.
   * Saat pengguna mengklik menu laporan dengan kunci `report_key` (seperti `"report_sales"`, `"report_sales_return"`, `"report_purchase_bpb"`, `"report_purchase_return"`, `"report_accounting_ap"`, `"report_accounting_ar"`, `"report_tax_recap"`, `"report_stock_inventory"`, `"report_stock_card"`, `"report_movement_summary"`, `"report_kkso"`, `"report_financial"`, `"report_product_abc"`, `"report_dead_stock"`, `"report_cashier_audit"`):
     * **Jika `report_key` SUDAH TERBUKA** (`is_widget_alive(existing_win)` bernilai `True`): Sistem **dilarang membuat jendela baru**. Sistem memfokuskan jendela yang sudah ada ke paling depan (`existing_win.deiconify()`, `existing_win.state("zoomed")`, `existing_win.lift()`, `existing_win.focus_force()`) dan memperbarui mode laporan bila diperlukan.
     * **Jika `report_key` BELUM TERBUKA**: Sistem membuat `tk.Toplevel` baru dalam mode `state("zoomed")`, menyimpannya di `self._open_report_windows[report_key] = win`, dan mengikat `WM_DELETE_WINDOW` serta `<Escape>` untuk menghapus key tersebut saat jendela ditutup.


### 8.8 Standar Klasifikasi Antarmuka: Kanvas Operasional, Modal Dialog, Jendela Laporan, & Anti-Redundansi (Wajib)

Arsitektur antarmuka TOKOKU POS Desktop membagi seluruh interaksi antarmuka ke dalam **3 (tiga) kategori baku** yang memiliki peran, siklus hidup (*lifecycle*), dan perilaku jendela yang terpisah secara tegas:

1. **Kategori 1: Ruang Kerja Operasional Utama (Workspaces — Wajib Embedded di `MainWindow.view_stack`)**:
   * **Cakupan Modul**:
     * **Menu A. Aplikasi**: `dashboard` (Halaman Utama / Dashboard Operasional).
     * **Menu C. Operasional**: `pricetag` (Antrean Label Rak), `barcode_print` (Cetak Barcode Produk), `inventory` (Stok & Penyesuaian Inventori).
     * **Menu D. Master Data**: Seluruh 7 sub-menu master (`master_products`, `master_customers`, `master_suppliers`, `master_units`, `master_categories`, `master_racks`, `master_promos`).
     * **Menu E. Pembelian**: Seluruh siklus pengadaan (`procurement_pr`, `procurement_po`, `procurement_gr`, `procurement_return`, `procurement`).
     * **Menu F. Keuangan**: Seluruh modul pembukuan operasional harian (`accounting_ap` / Buku Utang Usaha, `accounting_ar` / Buku Piutang Dagang, `report_tax_recap` / Rekapitulasi PPN & e-Faktur, `accounting_coa` / Bagan Akun Standar, dan `accounting_journal` / Buku Besar & Jurnal Umum).
     * **Menu G. Penjualan**: `pos` (Terminal Kasir [F1]) dan `sales_return` (Retur Penjualan Konsumen [F6]).
     * **Menu H. Tutup Periode**: `shift` (Riwayat Sesi Shift / X-Report), `eod` (Tutup Hari Z-Report), `eom` (Tutup Bulan EOM), dan `closing_archive` (Arsip Penutupan Periode).
   * **Perilaku Wajib**: Seluruh modul di atas adalah **ruang kerja harian berkelanjutan** yang **WAJIB DIBUKA SECARA EMBEDDED DI DALAM KANVAS UTAMA (`MainWindow.view_stack`)**. Dilarang keras membuka modul-modul ini sebagai jendela popup/standalone yang berceceran (*anti-window sprawl*), karena pengguna membutuhkan navigasi menubar & launcher terpadu, status bar kasir, live clock, dan perpindahan tab instan tanpa kehilangan sesi kerja.

2. **Kategori 2: Dialog Konfigurasi, Form Input Data, & Utilitas Administratif (Wajib Modal Dialog `StandardModal`)**:
   * **Cakupan Modul**:
     * **Menu A. Aplikasi**: `LoginDialog` (Autentikasi Kasir / Login Sesi), `ActivationDialog` (Registrasi Lisensi Stasiun POS).
     * **Menu B. Pengaturan Sistem**: Seluruh sub-menu pengaturan sistem:
       1. `settings_db` (`DatabaseConfigDialog` — Konfigurasi Host/User MySQL & Sinkronisasi Dual-Engine).
       2. `settings_backup_restore` (`BackupRestoreDialog` — Pencadangan & Pemulihan Database).
       3. `settings_rbac` (`RBACDialog` — Manajemen Pengguna, Sandi, & Matriks Izin Akses).
       4. `settings_profile` (`StoreProfileDialog` — Identitas Cabang Toko, Alamat, & Telepon).
       5. `settings_receipt` (`ReceiptTemplateDialog` — Pengaturan Template & Kustomisasi Nota Struk).
       6. `settings_theme` (Aksi ganti tema visual instan).
       7. `settings_station` (`StationConfigDialog` — Pengaturan Register POS-01 & Periferal Kasir).
       8. `settings_telegram` (`TelegramConfigDialog` — Token Bot Telegram & Notifikasi Owner).
       9. `inventory_recalculation` (`InventoryRecalculationDialog` — Dialog Progress Rekalkulasi Persediaan).
       10. `settings_database_reset` (`DatabaseResetDialog` — Factory Reset Database Khusus Admin).
     * **Menu F. Keuangan**: `accounting_opening_balance` (`AccountingOpeningBalanceModal` — Wizard Pengisian Modal Awal).
     * **Menu I. Transaksi Lain-lain**: `cash_movement` (`CashMovementDialog` — Kas Masuk / Kas Keluar Non-POS).
     * **Formulir Input / Edit Data Master & Transaksi**: Form Tambah/Ubah Produk, Form Pelanggan, Form Supplier, Form Rak/Kategori, Form Bayar Cicilan Hutang/Piutang, Form Buka/Tutup Shift Kasir, DatePickerModal.
   * **Perilaku Wajib**: Modul-modul ini adalah aksi administratif, formulir input terfokus, atau utilitas sesaat yang **WAJIB BERUPA MODAL DIALOG (`StandardModal`)** dengan `transient(parent)` dan `grab_set()`. Dilarang menjadikannya tab kanvas penuh, karena:
     - Jika pengaturan sistem dibuka sebagai tab kanvas utama, kasir yang sedang melayani transaksi di POS atau staf yang sedang menginput faktur akan terlempar dari halamannya dan berisiko kehilangan data keranjang belanja yang belum disimpan.
     - Pengguna memerlukan alur kerja terfokus: dialog terbuka di tengah layar, konfigurasi disesuaikan atau data disimpan, dialog tertutup, dan pengguna langsung kembali ke konteks layar kerja sebelumnya.
     - Seluruh dialog ini mematuhi standar form grid 2 kolom Bab 8.2 & 8.3 (`FORM_ROW_PADY = 8, FORM_LABEL_WIDTH = 160, FIELD_GAP_X = 10`), serta divalidasi oleh test suite `test_auxiliary_dialogs_inherit_standard_modal`.

3. **Kategori 3: Laporan Analitis Formal & Dokumen Audit Cetak (Wajib Standalone Full Screen via `_open_report_windows`)**:
   * **Cakupan Modul**: Khusus **Menu J. Laporan-laporan**:
     - Laporan Transaksi & Pajak: `report_sales` (Summary/Details/Items), `report_sales_return`, `report_purchase_bpb`, `report_purchase_return`, `report_tax`.
     - Laporan Buku Pembantu & Persediaan: `report_accounting_ap`, `report_accounting_ar`, `report_stock_card`, `report_movement_summary`, `report_kkso`.
     - Laporan Keuangan SAK EMKM: `report_financial` (Neraca, Laba Rugi, Ekuitas, Arus Kas, CALK).
     - **Laporan Analitis & Pengambilan Keputusan Bisnis Retail (Business Intelligence)**:
       1. `report_product_abc` (`ReportProductABCView` — Analisis Pareto ABC Omset & Margin Laba Kotor).
       2. `report_dead_stock` (`ReportDeadStockView` — Analisis Barang Mati & Slow-Moving Inventory / Modal Tertahan).
       3. `report_cashier_audit` (`ReportCashierAuditView` — Audit Kinerja Kasir, Selisih Kas Laci, Void, & Loss Prevention).
   * **Perilaku Wajib**: Dibuka sebagai jendela mandiri `tk.Toplevel` berlayar penuh (`state("zoomed")`) dengan *Singleton Guard* (Bab 8.7), sehingga dokumen analitis dan tabel audit berkolom lebar dapat ditinjau secara mendalam atau ditempatkan di layar monitor kedua tanpa mengganggu operasi kasir pada layar utama.

4. **Aturan Baku Pencegahan Redundansi Header Judul (Anti-Title Redundancy)**:
   * **Pada Jendela Standalone (`open_standalone_report`)**:
     * Bilah atas jendela (`topbar`) berfungsi murni sebagai bilah utilitas kontrol jendela: berisi tombol `Tutup Laporan [Esc]` di kanan dan badge penanda modul `📊 JENDELA LAPORAN RESMI (STANDALONE)` di kiri.
     * Bilah kontrol atas **DILARANG KERAS** menduplikasi teks judul laporan lengkap, karena identitas resmi laporan (judul besar `FONT_SECTION`, subjudul deskriptif `FONT_CAPTION`, dan kartu KPI ringkasan) sudah disajikan secara anggun di dalam Kartu Header View (`head_card` / `top_container`) di bawahnya.
   * **Pada Bilah Navigasi Kanvas Utama (`MainWindow.content_topbar`)**:
     * Label pada bilah navigasi atas tab aktif berfungsi sebagai **Breadcrumb Navigasi** (`📍 <Kategori Menu>  ›  <Nama Fitur>`), misalnya `📍 Keuangan  ›  Bagan Akun (Chart of Accounts)` atau `📍 Keuangan  ›  Buku Besar & Jurnal Umum (General Ledger)`.
     * Tombol navigasi (`[Menu]` dan `[⬅ Menu Penjualan (POS)]`) ditempatkan berurutan di sisi kiri sebelum teks breadcrumb. Teks breadcrumb tidak boleh mengulang verbatim teks judul banner kartu putih di bawahnya (`BAGAN AKUN STANDAR ...`).
     * Kartu putih di dalam view (`head_card`) tetap menjadi pemegang tunggal (*Single Source of Truth*) untuk judul resmi modul, deskripsi operasional, dan tombol aksi utama.

5. **Standar Tata Letak Split 2-Panel Antrean & Pratinjau Cetak (`barcode_print_view.py` & `pricetag_view.py`)**:
   * **Struktur Kontainer & Margin**: Kontainer utama ber-padding `padx=SP_16, pady=10`. Kartu header toolbar menggunakan `corner_radius=8, border_width=1, border_color=BORDER_DEFAULT, pady=(0, 8)`.
   * **Grid Pembagian 2 Panel (Split Statis)**:
     * `body_split = tk.Frame(container, bg=BG_MAIN)` dengan `rowconfigure(0, weight=1)`.
     * `columnconfigure(0, weight=1, minsize=480)` untuk Panel Kiri (Tabel Antrean).
     * `columnconfigure(1, weight=1, minsize=420)` untuk Panel Kanan (Studio Pratinjau Kertas & Kontrol Cetak).
     * Penataan grid simetris: Panel Kiri di `grid(row=0, column=0, sticky="nsew", padx=(0, 8))` dan Panel Kanan di `grid(row=0, column=1, sticky="nsew", padx=(8, 0))`.
   * **Harmonisasi Komponen & Input Form**:
     * Seluruh kartu kontainer panel kiri dan kanan wajib bersudut seragam `corner_radius=8, border_width=1, border_color=BORDER_DEFAULT`.
     * Input pencarian filter antrean menggunakan `ctk.CTkEntry` dengan `corner_radius=4, border_width=1, border_color=BORDER_DEFAULT` (Bab 8.5).
     * Seluruh Treeview tabel antrean wajib memanggil `setup_treeview_zebra_striping(self.tree)` dengan pewarnaan selang-seling `tags=(get_zebra_tag(idx),)`.

6. **Standar Jendela Utama Close-Only & Anti-Minimize / Anti-Restore (`MainWindow`)**:
   * **Tujuan Operasional Stasiun POS**: Terminal kasir TOKOKU POS beroperasi sebagai stasiun point-of-sale khusus toko di mana jendela aplikasi harus selalu memenuhi layar (`zoomed` / layar penuh bermenu) agar kasir tidak terdistraksi oleh desktop OS atau aplikasi latar belakang lainnya, serta mencegah jendela kasir terminimize secara tidak sengaja saat melayani pelanggan.
   * **Pencabutan Tombol Minimize & Maximize**: Pada `MainWindow`, tombol minimize (`_`) dan maximize (`[]`) di pojok kanan atas titlebar Windows dicabut secara permanen menggunakan Win32 API (`GetWindowLongPtrW` / `SetWindowLongPtrW` dengan meniadakan bit style `WS_MINIMIZEBOX (0x00020000)` dan `WS_MAXIMIZEBOX (0x00010000)`). Hanya tombol Close (`X`) yang tersisa di pojok kanan atas.
   * **Pencegahan Double-Click Titlebar & Menu Sistem (Alt+Space) via WNDPROC Subclassing**: Menghapus perintah `SC_MINIMIZE`, `SC_MAXIMIZE`, dan `SC_RESTORE` dari menu sistem Windows via `DeleteMenu`. Memasang subclass `WNDPROC` (`SetWindowLongPtrW` dengan `GWLP_WNDPROC`) yang mencegat langsung pesan kernel OS:
     - `WM_NCLBUTTONDBLCLK` pada `HTCAPTION` dihentikan (return 0), sehingga aksi double-click pada toolbar/titlebar atas **100% diabaikan oleh Windows** dan jendela tidak akan mengecil/un-maximize.
     - `WM_SYSCOMMAND` untuk `SC_RESTORE`, `SC_MINIMIZE`, dan `SC_MAXIMIZE` dihentikan (return 0).
     - `WM_NCLBUTTONDOWN` pada `HTMINBUTTON`/`HTMAXBUTTON` dihentikan (return 0) dan hit-test dinetralkan.
   * **State Guard Zoomed Otomatis**: Binding event `<Configure>` (`_guard_window_state`) dan jadwal berlapis (100ms, 250ms, 500ms) secara aktif mengawasi status jendela; jika sistem mendeteksi jendela berpindah ke status `normal` di luar mode kiosk, jendela akan seketika dikembalikan secara otomatis ke status `zoomed`.
   * **Protokol Penutupan Aplikasi**: Tombol Close (`X`) tetap aktif dan terikat ke protokol `WM_DELETE_WINDOW` yang memicu dialog konfirmasi keluar terverifikasi (`_do_exit_app`), memastikan kasir tidak keluar tanpa sengaja atau meninggalkan sesi aktif tanpa logout/tutup shift. Saat jendela ditutup, `destroy()` merestorasi window procedure asli secara bersih.

7. **Standar Tata Letak Layar Penuh (Full-Width), Quick Action Launcher Kompak, & TTL Cache 30 Detik (`MainWindow` & `DashboardView`)**:
   * **Arsitektur Tanpa Sidebar Fisik (Zero-Sidebar Reflow)**: Sidebar kiri permanen ditiadakan untuk memberikan ruang pandang 100% penuh (Full-Width) bagi monitor kasir (1366x768). Seluruh navigasi hierarkis lengkap dipusatkan di **Top Menu Bar** (11 kategori menu berkode angka), sedangkan tombol `[⬅ Menu Utama (Dashboard)]` di content topbar memfasilitasi alur kerja kembali yang seragam.
   * **Eliminasi Banner Header Toko Duplikat**: Banner judul toko di dalam kanvas dashboard ditiadakan karena nama toko, station POS, operator kasir, dan jam aktif telah tersaji permanen di bilah atas aplikasi (`MainWindow.header_bar`), menghemat ruang vertikal sebesar **~70 px**.
   * **Quick Action Launcher Kompak (Hemat Ruang Vertikal)**:
     * Menyajikan 8 menu operasional paling sering digunakan dalam format kartu horizontal ramping (*single-line pill*, tinggi **~26 px**, menghemat **~55 px**):
       1. 🛒 `pos` (**Kasir Penjualan [F1]**)
       2. 🔄 `sales_return` (**Retur Penjualan**)
       3. ⏱️ `shift` (**Buka / Tutup Shift**)
       4. 📊 `eod` (**Tutup Harian / EOD**)
       5. 📦 `master_products` (**Master Produk**)
       6. 📥 `procurement` (**Pembelian & PO**)
       7. 📋 `inventory` (**Stok Opname KKSO**)
       8. 🏷️ `master_promos` (**Pembuatan Promosi**)
     * Status sinkronisasi (*"Diperbarui: [Waktu] WIB"*) dan tombol `"Segarkan [F5]"` diintegrasikan langsung pada sisi kanan baris header Quick Launcher (0 baris vertikal tambahan).
     * **Total Penghematan Ruang Vertikal: >125 px**, memastikan grafik tren penjualan linear dan tabel 8 baris produk terlaris / transaksi kasir tampil utuh tanpa terpotong pada monitor standar.
   * **TTL Cache 30 Detik & Pintasan Segarkan [F5]**:
     * Pemanggilan `DashboardView.load_data(force=False)` menerapkan TTL cache 30 detik: jika pengguna beralih bolak-balik antara POS dan Dashboard dalam rentang <30 detik, data analitik tidak di-fetch ulang ke database sehingga perpindahan terjadi instan dalam **<45 ms**.
     * Tombol `"Segarkan [F5]"` dan pintasan keyboard global `<F5>` disediakan untuk memicu pembaruan paksa (`load_data(force=True)`) kapan saja dibutuhkan.
   * **Debouncing Event Resize Canvas Kompleks**:
     * Perhitungan area gulung (`scrollregion`) berbasis formula langsung berbobot ringan $O(1)$: `(0, 0, w, max(scroll_content.winfo_reqheight(), canvas_bg.winfo_height()))` dan dijadwalkan via `after_idle` (`_on_scroll_content_configure`).
     * Kanvas analitis dashboard mendukung pengguliran roda mouse (`<MouseWheel>`) dengan deteksi pembatas koordinat kursor pointer `winfo_pointerxy()` dan `winfo_containing()`.

## 9. Standar Backup, Restore, Pemulihan Bencana, & Audit Integritas (`BACKUP_RESTORE_RUNBOOK.md`)

1. **Arsitektur Backup Zero-Data-Loss (`tools/backup_db.py`)**:
   * **Kredensial Terisolasi**: `mysqldump` dan `mysql` dieksekusi menggunakan file konfigurasi sementara `.cnf` yang langsung dihapus di blok `finally` sehingga password DB tidak pernah bocor ke command line / Process Manager OS.
   * **Dual-Engine + Sidecar SHA-256**: Mencadangkan MySQL (`pos_inventory_db` -> `.sql`) dan SQLite (`tokoku.db` -> `.db`), masing-masing disertai file sidecar `.sha256` dan verifikasi uji restore otomatis pada database sementara (*disposable test DB*) untuk memastikan keutuhan seluruh 43+ tabel.
2. **Prosedur Restore Aman & Migrasi Otomatis Pasca-Restore**:
   * **Verifikasi Checksum & Safety Net**: Sebelum menimpa database aktif, sistem memvalidasi kecocokan `.sha256` dan otomatis mem-backup database saat ini ke `backups/pre_restore_safety/`.
   * **Auto-Migration Pasca-Restore (Wajib)**: Setelah dump SQL atau file SQLite dari versi lama selesai di-restore, fungsi `restore_mysql_database` dan `restore_sqlite_database` **wajib** langsung memanggil `run_all_migrations(..., force_recheck=True)` dan `ensure_orm_columns_exist()` sebelum mengembalikan status `SUCCESS`.
3. **Penjadwalan Otomatis & Audit Integritas Harian**:
   * `TOKOKU_Database_AutoBackup` (`tools/scheduled_backup_runner.py`): Jalan setiap hari pukul **23:00 WIB**. Melakukan *pre-flight ping* MySQL (timeout 4 detik); jika MySQL mati (misal Laragon belum dinyalakan), backup SQLite tetap jalan dan sistem mengirim peringatan ke Telegram Owner/Admin. Retensi default: maksimal **14 file** per tipe DB atau **30 hari**.
   * `TOKOKU_IntegrityCheck_Daily` (`tools/integrity_checker.py`): Jalan setiap hari pukul **06:30 WIB** untuk memeriksa 5 invarian (kecocokan stok vs ledger, detail transaksi yatim, shift gantung >24 jam, duplikasi nomor dokumen, dan keseimbangan jurnal umum).

## 10. Jebakan Umum (Anti-Patterns) & Checklist Verifikasi Akhir

### 10.1 Daftar Larangan Keras (Anti-Patterns)
* ❌ **Jangan** menganggap TOKOKU sebagai aplikasi web (HTML/React/CSS); seluruh UI desktop adalah Tkinter/CustomTkinter di `desktop/`.
* ❌ **Jangan** memanggil `api_client.*` secara sinkron di thread utama Tkinter atau memodifikasi widget UI dari dalam thread background `_fetch`.
* ❌ **Jangan** menulis warna hex literal, font tuple acak, atau angka padding manual di `desktop/views/*.py`; selalu gunakan token dari `desktop/styles.py`, `desktop/design_system.py`, dan `desktop/spacing.py`.
* ❌ **Jangan** menggunakan `float` untuk uang/pajak/HPP; selalu gunakan `Decimal` & `quantize_money`.
* ❌ **Jangan** menghitung HPP penjualan dari `Product.buy_price` saat ini; selalu gunakan `TransactionDetail.line_cost` / `product_avg_costs.avg_cost`.
* ❌ **Jangan** menggunakan akun `1502` (Akumulasi Penyusutan) untuk PPN; gunakan `1401` untuk PPN Masukan dan `2103` untuk Utang Pajak (PPN Keluaran).
* ❌ **Jangan** memasukkan `product_avg_costs` ke dalam `master_models` full-replace di `app/sync_service.py`.
* ❌ **Jangan** mengubah jumlah `MENU_CASCADES` (wajib 11) atau entri `SIDEBAR_ORDER`/`SIDEBAR_RULES` (wajib 12) di `desktop/navigation_registry.py`.
* ❌ **Jangan** mendeklarasikan route dinamis `/{id}` di atas subroute statis pada router FastAPI.

### 10.2 Checklist Verifikasi Sebelum Menyelesaikan Tugas
1. [ ] **Performa & Kerampingan**: Tidak ada *N+1 query* di dalam loop, tidak ada duplikasi kode (menggunakan helper standar), dan tidak ada *dead code* / impor tak terpakai.
2. [ ] **Kompilasi Sintaks Bersih**: `Scripts\python.exe -m py_compile <file_yang_diubah>` berjalan tanpa error.
3. [ ] **Kepatuhan UX/UI & Laporan**:
   * Semua tombol memakai `UIButton` / `create_btn_*` (`size="sm"` di bar filter/paginasi, `size="md"` di header/modal).
   * Input tanggal berukuran `width=95, height=28, font=(FONT_NAME, 9), corner_radius=6` + tombol `"Pilih Tgl"` (`size="sm"`), dan input cari berukuran `width=260, height=28, font=(FONT_NAME, 9), corner_radius=6` + `attach_focus_lifecycle()`.
   * Semua `ttk.Treeview` memanggil `setup_treeview_zebra_striping()`, kolom nominal Rupiah memakai `anchor="e"`, dan dilengkapi `TablePaginator`.
   * Pembukaan laporan menggunakan jendela *Standalone Fullscreen* (`state("zoomed")`) dengan *Singleton Guard* (`_open_report_windows`) sehingga tidak dapat dibuka 2 kali.
4. [ ] **Database, Migrasi, & Akuntansi**: Perubahan model disertai `MigrationStep` idempoten di `app/migrations.py`, jurnal seimbang (`total_debit == total_credit`), dan restore backup lama otomatis memicu migrasi terbaru.
5. [ ] **Test Suite Hijau**: Seluruh unit test dan invarian test terkait lulus (`Scripts\python.exe -m pytest ...`).