# PRD — TOKOKU Enterprise Retail POS & Inventory

**Product Requirements Document**

| | |
|---|---|
| **Nama Produk** | TOKOKU — Enterprise Retail POS & Inventory Desktop System |
| **Versi Dokumen** | 3.0 (disinkronkan dengan kode aktual) |
| **Tanggal Audit** | 2026-12-27 |
| **Single Source of Truth** | `main.py`, `app/models.py`, `app/permissions_registry.py`, `desktop/navigation_registry.py`, `desktop/views/*.py` |
| **Platform** | Windows 10/11 (64-bit), Native Desktop (Tkinter/CustomTkinter/ttk) |

---

## 1. Ringkasan Eksekutif

TOKOKU adalah aplikasi **Native Desktop** untuk **Point of Sale (POS) kasir ritel, inventori multi-rak, pengadaan, akuntansi double-entry, dan SDM/kehadiran karyawan**, dengan backend **FastAPI REST API**, basis data utama **MySQL 8.0+ / MariaDB 10.4+ (InnoDB, `pos_inventory_db`)**, serta **SQLite mirror** lokal (`tokoku.db`) untuk resiliensi offline.

Metrik skala kode aktual:
- **62 tabel ORM** (`app/models.py`) + **274** `MigrationStep` idempoten (`MIG-001` s/d `MIG-253-REPORT-COMPOSITE-INDEXES` di `app/migrations.py`).
- **17 router FastAPI** dengan **252 endpoint** (`main.py`).
- **60 permission key** dalam **10 grup modul** (`app/permissions_registry.py`).
- **76 file view/dialog** di `desktop/views/` (di luar `__init__.py`), **71 entri** `FEATURE_REGISTRY`, **11 menu cascade**, dan **8 quick action** dashboard (`desktop/navigation_registry.py`).
- **251 metode publik** di `APIClient` (`desktop/api_client.py`).
- **169 file test** (`tests/test_*.py`).

---

## 2. Arsitektur & Komponen Aktual

```mermaid
graph TD
    subgraph Station["Station Kasir & Back-office (Windows)"]
        UI["Desktop GUI (76 view/dialog)"]
        API_C["APIClient (251 metode, background thread)"]
        LOCAL[("SQLite Mirror tokoku.db")]
    end

    subgraph Server["FastAPI Backend (17 router, 252 endpoint)"]
        API["REST API + Error Envelope"]
        SVC["Services: Ledger, AvgCost, Journal, Report, ROP, DocNo, Payment, Insights, Telegram"]
        BOT["Interactive Telegram Bot (long polling)"]
    end

    subgraph Master["Master DB"]
        DB[("MySQL pos_inventory_db — 62 tabel")]
    end

    UI --> API_C --> API --> SVC --> DB
    API <--> LOCAL
    DB -->|Auto Mirror Master| LOCAL
    BOT --> SVC
```

| Lapisan | Teknologi & Implementasi Aktual |
|---|---|
| Frontend Desktop | Python `tkinter` + `ttk` + `customtkinter`, 76 file di `desktop/views/`, tema datar sesuai `ui-ux-rules` (tanpa pita header berwarna, tanpa `LabelFrame`, 1 primary per area, tepi kontrol `#6B7280`, font piksel negatif terskala DPI, Title Case) |
| Backend API | `fastapi` + `uvicorn`, **17 router** / **252 endpoint**, error envelope JSON dengan `X-Request-ID` |
| ORM & Migrasi | `sqlalchemy` 2.x, **62 tabel** di `app/models.py`, **274** `MigrationStep` di `app/migrations.py` + runtime self-healing (`heal_database_schema_if_needed`) |
| Service Layer | `app/services/`: `inventory_ledger_service.py`, `moving_average_service.py`, `account_seed.py`, `journal_service.py`, `financial_report_service.py`, `document_number_service.py`, `owner_insights_service.py`, `payment_gateway_adapter.py`, `procurement_rop_service.py`, serta paket `telegram/` (`adapter`, `auth`, `exporter`, `manager`, `poller`, `router`) |
| Auth & RBAC | JWT HS256 (fail-fast `SECRET_KEY`), bcrypt (trunc 72B), `require_permission(...)` granular (**60 izin / 10 grup**) |
| Dual-Engine Sync | MySQL ↔ SQLite (`app/sync_service.py`); `product_avg_costs` dilindungi agar tidak tertimpa saat mirror master |
| Presisi & Waktu | `Decimal` (`app/utils/money.py`, `Numeric(15,2)` / `Numeric(15,4)` untuk HPP / `Numeric(12,3)` untuk qty), waktu kanonis WIB (`app/utils/timezone.py`) |
| Cetak & Ekspor | ESC/POS thermal 58/80mm, TSPL label printer, HTML A4 preview, barcode Code-128, CSV (`utf-8-sig`, `;`, sanitasi formula injection), Excel (`openpyxl`) |
| Lisensi | Hardware-locked multi-NIC, Ed25519 asymmetric signature, trial 30 hari, anti-clock-rollback (`desktop/license_core.py`) |

---

## 3. Router Backend Aktual (17 Router, 252 Endpoint)

| Router | Prefix | Jumlah Endpoint |
|---|---|---:|
| `product_router.py` | `/api/products` | 29 |
| `accounting_router.py` | `/api/accounting` | 28 |
| `attendance_router.py` | `/api/attendance` | 25 |
| `inventory_router.py` | `/api/inventory` | 24 |
| `procurement_router.py` | `/api/procurement` | 21 |
| `auth_router.py` | `/api/auth` | 19 |
| `financial_router.py` | `/api/financial` | 16 |
| `pos_router.py` | `/api/pos` | 13 |
| `shift_router.py` | `/api/shifts` | 13 |
| `customer_router.py` | `/api/customers` | 12 |
| `dashboard_router.py` | `/api/dashboard` | 11 |
| `eod_router.py` | `/api/eod` | 11 |
| `store_router.py` | `/api/stores` | 10 |
| `settings_router.py` | `/api/settings` | 7 |
| `sync_router.py` | `/api/sync` | 6 |
| `terminal_router.py` | `/api/terminals` | 5 |
| `license_router.py` | `/api/license` | 2 |
| **Total** | | **252** |

---

## 4. Role & RBAC Aktual (`app/permissions_registry.py`)

4 role bawaan (`Admin`, `Supervisor`, `Cashier`, `Warehouse`) dengan **60 kunci permission** dalam **10 grup**:

| Grup | Jumlah | Kunci Permission |
|---|---:|---|
| Penjualan (POS) | 4 | `pos`, `pos_return`, `pos_history`, `pos_void` |
| Sesi Shift Kasir | 3 | `shift_open`, `shift_cash_move`, `shift_close` |
| SDM & Kehadiran Karyawan | 3 | `attendance_manage`, `hr_leave_request`, `hr_leave_approve` |
| Master Data | 12 | `master_products`, `master_products_price`, `master_customers`, `customer_points_adjust`, `customer_pricing_manage`, `master_suppliers`, `master_units`, `master_categories`, `master_racks`, `master_promos`, `pricetag_manage`, `barcode_print` |
| Pembelian & Pengadaan | 6 | `purchase_request`, `purchase_request_approval`, `purchase_order`, `purchase_receipt`, `purchase_return`, `supplier_bank_manage` |
| Inventori & Gudang | 6 | `inventory_opname`, `inventory_opname_start`, `inventory_opname_count`, `inventory_opname_finalize`, `inventory_opname_cancel`, `inventory_recalculation` |
| Akuntansi & Keuangan | 8 | `accounting_ap`, `accounting_ar`, `report_tax_recap`, `accounting_coa`, `accounting_journal`, `accounting_fixed_asset`, `accounting_opening_balance`, `report_financial` |
| Laporan-Laporan | 8 | `dashboard_analytics`, `report_sales`, `report_sales_return`, `report_purchase_bpb`, `report_purchase_return`, `report_stock_card`, `report_movement_summary`, `inventory_kkso_report` |
| Tutup Periode & Audit | 3 | `eod_z_report`, `eom_closing`, `period_archive` |
| Pengaturan Sistem | 7 | `settings_profile`, `settings_station`, `settings_receipt`, `settings_db`, `settings_rbac`, `settings_telegram`, `settings_database_reset` |

Role `Admin` otomatis mendapat akses penuh (`*`). Role kustom dibuat via dialog RBAC Desktop.

---

## 5. Cakupan Fitur Fungsional (Sesuai Kode)

Semua status `[DONE]` merujuk pada modul/endpoint/view yang benar-benar ada di repo.

### 5.1 Penjualan (POS), Split Payment & Shift
- Checkout barcode cepat (`pos_view.py`), pencarian produk, layar pelanggan (`customer_display_view.py`), mode kiosk.
- Metode bayar: `CASH`, `QRIS`, `DEBIT`, `CREDIT`, `SPLIT` (tabel `transaction_payments`), `POINT`, `TRANSFER`.
- PPN 12% ritel (inklusif/eksklusif), ekstraksi DPP, pembulatan `Decimal` (`ROUND_HALF_UP`).
- Retur penjualan (`pos_sales_return_view.py`, `sales_returns` + `shift_id`), anti-overselling via `SELECT ... FOR UPDATE` dengan canonical lock ordering.
- Shift kasir (`shift_view.py`): buka/tutup shift, mutasi kas laci (`FLOAT_ADD`, `PAID_OUT`, `EXPENSE`, `OTHER_INCOME`, `CASH_DROP`), `is_auto_closed`, rekonsiliasi supervisor, X-Report.
- Tutup Hari (`eod_view.py` / Z-Report), Tutup Bulan (`eom_view.py`), arsip periode (`closing_archive_view.py`).

### 5.2 Master Data, Harga & Promosi
- Produk (`master_product_view.py`): kode 8 digit, barcode, SKU, HPP, harga jual, flag PPN, **harga grosir bertingkat** (Silver/Gold/Platinum), parameter ROP (`lead_time_days`, `safety_stock_days`, `target_coverage_days`, `min_order_qty`, `order_fraction`), **riwayat harga** (`product_price_histories`), bulk import Excel/CSV.
- Kategori (`master_category_view.py` + `category_audit_logs`), Satuan (`master_unit_view.py`, 16 unit standar), Rak & Planogram (`master_rack_view.py`), Supplier (`master_supplier_view.py` + `supplier_audit_logs`).
- Pelanggan & Loyalty (`master_customer_view.py`): tier `REGULAR`/`SILVER`/`GOLD`/`PLATINUM`, mutasi poin (`customer_point_mutations`), audit log (`customer_audit_logs`).
- Promosi (`master_promo_view.py`): `DIRECT_DISCOUNT`, `BUY_X_GET_Y`, `MIN_PURCHASE`, floor price protection, simulasi margin.
- Price Tag Queue per toko (`pricetag_view.py`, `price_tag_queues.store_id`) & Cetak Barcode (`barcode_print_view.py`, thermal/TSPL/A4).

### 5.3 Inventori & Pengadaan (Supply Chain)
- Dual-layer stok Gudang vs Rak Display (`inventory_view.py`, `product_stocks`, `stock_movements`, `daily_stock_balances`, `monthly_stock_balances`).
- Moving Average Costing (`moving_average_service.py`, `product_avg_costs`).
- KKSO bertahap gudang/display (`stock_opname_sessions` dengan `target_rack_id`, `target_category_id`, status per fase, `session_token` mobile opname, `stock_opname_revisions`), rekalkulasi & self-healing (`recalculation_dialog.py`).
- Pengadaan (`procurement_view.py`, PR/PO/BPB/Retur): PR dengan approval Segregation of Duties, PO + draft otomatis berbasis ROP (`procurement_rop_service.py`), BPB/LPB (pembentukan otomatis AP bila `TEMPO`), retur pembelian (`purchase_returns`). `idempotency_key` aktif pada PR, PO, BPB, dan retur.

### 5.4 Akuntansi, Aktiva Tetap & Pajak
- Buku Utang AP & Piutang AR (`accounting_ap_view.py`, `accounting_ar_view.py`, `accounting_shared_view.py`, `accounting_installment_modal.py`), status enum `UNPAID`/`PARTIAL`/`PAID`/`CANCELLED`.
- Bagan Akun CoA (`accounting_coa_view.py`, 5 tipe akun), Jurnal Umum / GL double-entry (`accounting_journal_view.py`, `journal_entries` status `POSTED`/`REVERSED` dengan unique `(store_id, source_type, source_ref)`), Saldo Awal (`accounting_opening_balance_modal.py`).
- **Aktiva Tetap & Penyusutan** (`accounting_fixed_asset_view.py`, `fixed_assets`, `fixed_asset_opname_sessions`, `fixed_asset_opname_items`): akuisisi, penyusutan, pelepasan/disposal, dan opname aset dengan QR scan HP.
- Laporan Keuangan (`report_financial_view.py`): Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, Neraca Saldo, CALK.
- Rekap PPN & e-Faktur CSV (`report_tax_recap_view.py`).

### 5.5 SDM / HRIS & Kehadiran Karyawan *(baru sejak v2.6)*
- Absensi & Scan ID Card QR (`attendance_view.py`, `employee_attendances`): clock-in/clock-out, hitung keterlambatan & durasi kerja, koreksi manual.
- Cetak ID Card QR (`employee_id_card_view.py`): layout vertikal/horizontal, foto 6×8, cetak batch HTML.
- Jadwal Kerja & Shift Roster (`employee_schedule_view.py`, `employee_schedules`): buat jadwal batch, salin minggu lalu, ekspor Excel/CSV.
- Cuti, Izin, Sakit & Lembur SPKL (`employee_leave_view.py`, `employee_leaves`, `employee_overtimes`): pengajuan, lampiran bukti, persetujuan/penolakan, kuota cuti.

### 5.6 Laporan & Owner Insights
Tersedia di `desktop/views/report_*.py` (15 view laporan): Penjualan, Retur Penjualan, Pembelian BPB, Retur Pembelian, Saldo & Posisi Stok (terpadu 3 tab: Posisi, Kartu Stok, Rekap Mutasi LPPTK), Kartu Stok, Rekap Mutasi, KKSO, Keuangan, Rekap Pajak PPN, Absensi, Audit Kinerja Kasir (`report_cashier_audit_view.py`), Barang Mati / Slow-Moving (`report_dead_stock_view.py`), Analisis Pareto ABC (`report_product_abc_view.py`), dan Owner Insights (`report_owner_insights_view.py` + `sales_targets`).

### 5.7 Bot Telegram Interaktif & Notifikasi
- Notifikasi async satu arah (`desktop/telegram_notifier.py`, 11 kategori event).
- **Bot Telegram Interaktif dua arah** (`app/services/telegram/` — long polling di lifespan FastAPI): konfigurasi token terenkripsi (`telegram_bot_config`), pairing user berbasis kode hash (`telegram_pairing_codes`), binding aktif + izin `can_view_hpp` (`telegram_bindings`), dan audit log command (`telegram_audit_logs`).

### 5.8 Operasional, Backup & Utilitas (`tools/`)
- `backup_db.py` (dual-engine MySQL `.sql` + SQLite `.db`, SHA-256 sidecar, safety net pre-restore).
- `scheduled_backup_runner.py` & `windows_task_scheduler.py` (`TOKOKU_Database_AutoBackup`, `TOKOKU_IntegrityCheck_Daily`).
- `integrity_checker.py`, `encrypt_telegram_token.py`, `generate_routing_map.py`.
- Packaging & Studio: `build_all_distributions.py`, `server_installer_wizard.py`, `installer_common.py`, `tutorial_studio.py`, `record_tutorials.py`, `test_printers_io.py`.

---

## 6. Navigasi Desktop & Shortcut

- **Menu Bar (11 cascade)** di `desktop/navigation_registry.py`: `Aplikasi`, `Pengaturan`, `Master Data`, `Pembelian`, `Penjualan`, `Transaksi Lain-lain`, `Operasional`, `Keuangan`, `Tutup Periode`, `Laporan-laporan`, `About`.
- **Shortcut Utama**: `F1` POS Kasir, `F2` Fokus Barcode/Scan, `F4`/`F8`/`F9` Metode Bayar/Pelanggan, `F11` Kiosk Fullscreen, `F12`/`Enter` Bayar, `Delete` Hapus Item, `Esc` Tutup Dialog/Kembali.

---

## 7. Keamanan, Konfigurasi & Akun Seed

- **Environment (`.env`)**: `DATABASE_URL`, `SECRET_KEY` (wajib non-default — fail-fast di `app/config.py` dan `main.py`), `ALGORITHM=HS256`, `ACCESS_TOKEN_EXPIRE_MINUTES=1440`, `DEBUG`.
- **Seed Awal (`app/seed_data.py`)**:
  - Selalu membuat 4 role (`Admin`, `Supervisor`, `Cashier`, `Warehouse`), 3 lokasi awal (`TKO-01`, `TKO-02`, `GDG-01`), rak awal, dan 16 unit standar bila DB kosong.
  - **Produksi** (`DEBUG=False` tanpa `TOKOKU_SEED_DEMO_USERS`): hanya membuat `admin` dengan password dari `TOKOKU_SEED_ADMIN_PASSWORD` (min 8 char) atau password acak + `must_change_password=True`.
  - **Dev / Test** (`DEBUG=True`, `PYTEST`, atau `TOKOKU_SEED_DEMO_USERS=true`): turut membuat akun demo `admin`/`admin123`, `kasir1`/`kasir123`, `spv1`/`spv12345`, `gudang1`/`gudang123`.
- **Kredensial sensitif** dienkripsi di `station_secrets.enc` (Fernet) dan `telegram_bot_config.bot_token_enc`. File rahasia (`.env`, `station_config.json`, `station_secrets.enc`, `tokoku.lic`, `*.db`, `*.sql` non-migrasi, `logs/`, `backups/`, `receipts/`, `journals/`) dilarang di-commit.

---

## 8. Struktur Direktori Aktual

```text
TOKOKU/
├── main.py                      # Bootstrap FastAPI (17 router, lifespan migrasi + mirror + bot Telegram)
├── run.py                       # Launcher uvicorn
├── desktop_app.py               # Launcher Desktop Tkinter (auto-start backend lokal)
├── init_db.py                   # Inisialisasi DB & seeder
├── app/
│   ├── models.py                # 62 tabel ORM + 27 simbol Enum (2 pasang alias)
│   ├── migrations.py            # 274 MigrationStep (MIG-001 s/d MIG-253-REPORT-COMPOSITE-INDEXES)
│   ├── permissions_registry.py  # 60 permission keys dalam 10 grup
│   ├── routers/                 # 17 router REST API (252 endpoint)
│   └── services/                # 9 service modul + paket telegram/ (6 file)
├── desktop/
│   ├── navigation_registry.py   # 71 FEATURE_REGISTRY, 11 menu cascade, 8 quick action
│   ├── api_client.py            # 251 metode publik + background thread queue
│   ├── styles.py  design_system.py  spacing.py  locale_id.py  license_core.py
│   └── views/                   # 76 file view/dialog (termasuk button_helper.py, modal_helper.py, dll.)
├── migrations/                  # 001_add_performance_indexes.sql, 002_export_safety_indexes.sql, migrate_indexes.py
├── tools/                       # Backup, integrity check, installer, Telegram encrypt, routing map, tutorial studio
├── tests/                       # 169 file pytest (test_*.py)
└── docs/                        # ERD.md, PRD.md, ROUTING_MAP.md, USER_MANUAL.md, dll.
```

---

## 9. Backlog / Batasan Aktual

| Item | Status | Keterangan |
|---|---|---|
| Split bill / multi-payment (`transaction_payments`) | `[DONE]` | Sudah aktif di skema & UI pembayaran |
| Riwayat harga produk (`product_price_histories`) | `[DONE]` | Sudah aktif |
| Scope toko pada `price_tag_queues` | `[DONE]` | Kolom `store_id` aktif |
| Aktiva Tetap & HRIS (Absensi, Jadwal, Cuti, Lembur) | `[DONE]` | 7 tabel baru, router `attendance_router.py`, view lengkap |
| Bot Telegram Interaktif dua arah | `[DONE]` | 4 tabel + `app/services/telegram/` |
| `sales_return_details.transaction_detail_id` | `[OPEN]` | Belum ada FK ke `transaction_details` |
| `shift_logs.daily_closing_id` | `[OPEN]` | Belum ada FK langsung ke `daily_closings` |
| `accounts.parent_code` FK & Alembic | `[OPEN]` | Masih memakai `app/migrations.py` idempoten |
| Rekonsiliasi file SQL legacy root (`skema_database_mysql_pos_inventory.sql`) | `[OPEN]` | Runtime tetap bersumber dari `app/models.py` |
| Target OS & akses | Batasan | Native Windows (winspool, Registry, Task Scheduler); mobile web tersedia khusus untuk KKSO |
