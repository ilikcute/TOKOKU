# BACKEND — TOKOKU (POS Kasir & Inventori Retail)

> **Panduan Developer** — didasarkan pada kode sumber aktual (`code-as-source-of-truth`).
>
> - Proyek: **Desktop App** POS Kasir & Inventori Retail (bukan web app).
> - Stack: Python, FastAPI, SQLAlchemy ORM, PyMySQL, bcrypt, PyJWT, Cryptography (Ed25519).
> - Database: **dual-engine** — MySQL (`pos_inventory_db`) sebagai penyimpanan utama (43 tabel ORM) + SQLite lokal (`tokoku.db`) sebagai mirror offline.
> - Dokumen sejajar: [`PRD.md`](PRD.md) · [`ERD.md`](ERD.md) · [`FRONTEND.md`](FRONTEND.md) · [`ROUTING_MAP.md`](ROUTING_MAP.md).

---

## 1. Ringkasan

TOKOKU adalah sistem POS kasir & manajemen inventori retail *enterprise* yang menargetkan **multi-station** dan **multi-store**. Backend menyajikan REST API dalam satu proses FastAPI. Arsitektur dipilih sedemikian rupa sehingga **satu server utama (MySQL)** bisa melayani banyak terminal kasir di banyak toko, sementara mode **offline** dipertahankan lewat mirror SQLite lokal sehingga transaksi tetap bisa dicatat ketika MySQL tidak terjangkau, lalu di-upload ulang saat koneksi pulih.

Poin-poin kunci:

- **Bootstrap** — satu aplikasi FastAPI di `main.py` dengan *lifespan* (startup) yang memastikan skema 43 tabel terbuat, migrasi idempoten dijalankan, auto-sync master data ke SQLite, lalu registrasi **16 router** (170 endpoint).
- **Error envelope seragam** — semua error dibungkus `{"error": {code, message, details, request_id}}` dengan `request_id` untuk traceability di seluruh layer server.
- **Granular RBAC (100% Migrated)** — otorisasi berbasis hak akses granular lewat dependency `require_permission(...)` mencakup 52 permission keys dalam 9 grup; `require_role` dipertahankan sebagai legacy adapter.
- **Dual-engine DB** — MySQL utama (pool 30 + overflow 50) dengan *fallback* otomatis ke SQLite `tokoku.db` bila MySQL tidak terjangkau.
- **Ledger inventori & Moving Average Costing** — model *stock movement + snapshot harian/bulanan* dengan penguncian baris deterministik (canonical lock ordering) serta tabel `product_avg_costs` untuk penilaian HPP akurat.
- **Mesin Akuntansi & Laporan Keuangan Backoffice** — Full Double-Entry General Ledger, Chart of Accounts standar ritel, Jurnal Otomatis (POS, AP, AR, EOD, EOM, Manual), dan 5 Laporan Keuangan resmi (Neraca, Laba Rugi, Ekuitas, Arus Kas, Catatan).
- **Kepatuhan Pajak PPN 12% Ritel** — Ekstraksi DPP inklusif, rekonsiliasi pembulatan sen, pajak atas barang promosi/hadiah BOGO, dan rekap SPT Masa PPN 1111 (Formulir AB/A2).
- **Idempotensi & Deadlock Resiliency** — endpoint tulis yang rawan retry (checkout, return, goods receipt, purchase return) menerima `idempotency_key` dan dilindungi decorator `retry_on_db_deadlock` dengan bounded exponential backoff.
- **WIB Timezone Helper** — standardisasi penanggalan kanonis Waktu Indonesia Barat (`now_wib()`, `today_wib()`) di `app/utils/timezone.py`.
- **Lisensi Kriptografis Asimetris** — penandatanganan dan verifikasi lisensi `tokoku.lic` menggunakan algoritma **Ed25519** terikat hardware ID (multi-NIC).

---

## 2. Arsitektur Aplikasi

```
main.py  (bootstrap FastAPI)
  ├─ lifespan()          → cek SECRET_KEY produksi, create_all 43 tabel, ensure_schema_migrations, auto-sync SQLite
  ├─ middleware("http")  → add_security_headers (keamanan header HTTP)
  ├─ exception handlers  → HTTPException / RequestValidationError / IntegrityError / OperationalError / Exception (error envelope)
  ├─ 16 Router (app/routers/*.py)  → include_router (170 endpoint)
  └─ endpoint root, health check, & `/mobile/opname` HTML

App layer
  ├─ app/config.py                 → settings berbasis environment variable
  ├─ app/database.py               → engine dual (MySQL/SQLite), SessionLocal, get_db, ensure_schema_migrations
  ├─ app/models.py                 → 43 tabel ORM (rujuk ERD.md)
  ├─ app/schemas.py                → Pydantic request/response + envelope pagination
  ├─ app/auth.py                   → JWT/bcrypt, get_current_user, require_permission, get_user_permissions
  ├─ app/permissions_registry.py   → daftar permission pusat (52 key, 9 grup) untuk RBAC dinamis
  ├─ app/routers/*.py (16 file)    → endpoint & business logic per modul:
  │    auth, store, terminal, product, customer, inventory, procurement,
  │    shift, pos, eod, dashboard, sync, settings, accounting, financial, license
  └─ app/services/
       ├─ inventory_ledger_service.py  → ledger stok, snapshot, recalc, stock card, canonical lock
       ├─ journal_service.py           → SSOT double-entry posting jurnal umum & otomatis
       ├─ financial_report_service.py  → agregasi neraca, laba rugi, ekuitas, arus kas, CALK
       └─ sync_service.py              → mirror master data & upload offline dua arah
Utils
  ├─ run.py                  → entry point launcher (uvicorn)
  ├─ init_db.py              → inisialisasi DB, DDL, master data & seed akun
  ├─ app/utils/db_retry.py   → retry decorator on DB deadlock
  ├─ app/utils/money.py      → kalkulasi moneter presisi desimal (Decimal quantize 2 digit)
  ├─ app/utils/timezone.py   → canonical WIB timezone helper (now_wib, today_wib)
  ├─ migrations/migrate_indexes.py → migration indeks performa MySQL
  └─ tools/*.py              → backup_db.py, generate_routing_map.py, scheduler
```

### 2.1 Bootstrap `main.py`

- **`lifespan`** (main.py): saat startup —
  1. Fail-fast keamanan: jika `not settings.DEBUG` dan `SECRET_KEY` bernilai default yang pernah terekspos, langsung `RuntimeError`.
  2. `Base.metadata.create_all(bind=engine)` + `ensure_schema_migrations()` (migrasi idempoten 43 tabel, penambahan kolom, seeding default CoA).
  3. Jika engine MySQL aktif, jalankan `sync_mysql_to_sqlite_mirror()` (auto-sync master data ke SQLite lokal di background thread).
  4. Log `=== {APP_NAME} Siap Digunakan ===`.
- **Middleware**: `add_security_headers` — menyematkan `X-Content-Type-Options`, `X-Frame-Options`, dan header proteksi klien.
- **Registrasi router**: ke-16 router di-`include_router` secara berurutan:
  `auth`, `store`, `terminal`, `product`, `customer`, `inventory`, `procurement`, `shift`, `pos`, `eod`, `dashboard`, `sync`, `settings`, `accounting`, `financial`, `license`.
- **Endpoint non-router**:
  - `GET /mobile/opname` — antarmuka HTML mandiri untuk pemindaian barcode fisik KKSO via smartphone.
  - `GET /` — informasi status server, nama aplikasi, dan versi.
  - `GET /api/health` — health check konektivitas database & uptime.

---

## 3. Konfigurasi (`app/config.py`)

Setting dibaca dari environment variable (`os.getenv`). Kelas `Settings` menyimpan seluruh nilai konfigurasi aplikasi.

| Var Env | Default | Keterangan |
|---|---|---|
| `SECRET_KEY` | (wajib di-set) | Secret JWT. **Menolak nilai default/insecure** — jika `SECRET_KEY` kosong atau termasuk daftar *insecure*, app gagal saat import config (fail-fast). |
| `ALGORITHM` | `HS256` | Algoritma signing JWT. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Masa berlaku token (1440 menit / 24 jam). |
| `DATABASE_URL` | `mysql+pymysql://root:@localhost:3306/pos_inventory_db` | URL koneksi DB utama (MySQL 8.0+). |
| `HOST` | `0.0.0.0` | Bind host uvicorn. |
| `PORT` | `8000` | Port uvicorn. |
| `DEBUG` | `True` | Mode debug (mengendalikan fail-fast SECRET_KEY di `lifespan`). |
| `APP_NAME` | `TOKOKU POS & Retail Inventory` | Nama aplikasi (dipakai di judul OpenAPI & log startup). |

---

## 4. Database Dual-Engine (`app/database.py`)

TOKOKU berjalan di atas **dua engine** sekaligus:

| Aspek | MySQL (`pos_inventory_db`) | SQLite (`tokoku.db`) |
|---|---|---|
| Peran | **Penyimpanan utama** (Single Source of Truth, 43 tabel) | Mirror master data + buffer transaksi offline stasiun |
| Pool | `pool_size=30`, `max_overflow=50` (total s.d. 80 koneksi), `pool_pre_ping=True`, `pool_recycle=1800`, `pool_timeout=30` | n/a (single-file, `check_same_thread=False`) |
| Auto-create | Ya — jika MySQL aktif, DB dibuat otomatis `CREATE DATABASE IF NOT EXISTS ... CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci` | Failover otomatis bila MySQL gagal ketika `DATABASE_URL` mengarah ke MySQL |

### 4.1 `ensure_schema_migrations()`

Dijalankan setiap startup untuk **memastikan 43 tabel dan kolom baru siap tanpa menghancurkan data eksisting**:

- `Base.metadata.create_all(bind=engine)` — buat tabel yang belum ada (`accounts`, `journal_entries`, `journal_lines`, `product_avg_costs`, `stock_opname_revisions`, dll.).
- Blok `ALTER TABLE` idempoten untuk kolom tambahan: flag pajak `is_taxable`, tarif `tax_rate`, basis pajak `tax_base`, PPN `tax_amount`, status penutupan otomatis `is_auto_closed`, snapshot PPN di `daily_closings` dan `monthly_closings`.
- Inisialisasi seeder akun dasar Bagan Akun Standar (Chart of Accounts / CoA) bila tabel `accounts` masih kosong.
- **DB-004**: pada MySQL, menghapus indeks sekunder redundan pada clustered primary key (`id`).

---

## 5. Autentikasi & RBAC Granular (`app/auth.py` + `app/permissions_registry.py`)

### 5.1 Primitif Auth & Otorisasi Granular (`app/auth.py`)

Arsitektur otorisasi TOKOKU mengadopsi **Granular Permission-Based Access Control (RBAC)** di mana 100% endpoint backend memeriksa *permission key* spesifik, bukan nama peran statis.

| Fungsi / Dependency | Perilaku & Evaluasi |
|---|---|
| `verify_password(plain, hashed)` | Verifikasi kata sandi via `bcrypt.checkpw`. |
| `get_password_hash(password)` | Hashing bcrypt, **dipotong ke 72 byte** mencegah eksploitasi panjang string bcrypt. |
| `create_access_token(data)` | Menghasilkan JWT bertanda tangan HS256 (`exp` = 24 jam). |
| `get_current_user` | Dependency otentikasi wajib — memeriksa validitas Bearer JWT. Mengembalikan objek `User`, memicu **401** bila token hilang/kedaluwarsa, atau **400** bila user dinonaktifkan (`is_active=False`). |
| `get_current_user_optional` | Mengembalikan `User` jika token valid, atau `None` jika tidak ada/rusak (**tanpa melempar error**). Digunakan untuk endpoint hibrida offline/mobile (misal pemindaian KKSO). |
| `get_user_permissions(user)` | Mengambil daftar permission keys aktif user. User role `Admin` otomatis mendapat wildcard `["*"]` dan seluruh permission terdaftar. Untuk role lain, membaca kolom JSON `role.permissions` atau fallback ke default role di registry. |
| `require_permission(perm)` | **Dependency Standar Otorisasi**: Menerima permission key string atau list of keys (`Union[str, List[str]]`). Menjamin akses bila: (1) user adalah `Admin`, (2) user memiliki wildcard `*`, atau (3) user memiliki salah satu permission yang diminta. Gagal = **403 Forbidden**. |
| `require_role(roles: list)` | *Legacy Adapter*: Memeriksa nama role dengan exact match (Super Admin bypass). Dipertahankan demi kompatibilitas mundur. |

### 5.2 Permission Registry Terpusat (`app/permissions_registry.py`)

Registry terpusat (`APP_MODULE_PERMISSIONS`) mendefinisikan **52 permission keys** yang terbagi dalam **9 grup bisnis**:

1. **Penjualan (POS)** (4 keys): `pos`, `pos_return`, `pos_history`, `pos_void`
2. **Sesi Shift Kasir** (4 keys): `shift_open`, `shift_cash_move`, `shift_close`, `shift_history`
3. **Master Data** (7 keys): `master_products`, `master_categories`, `master_units`, `master_racks`, `master_suppliers`, `master_customers`, `master_promos`
4. **Inventori & Gudang** (9 keys): `inventory_stock_view`, `inventory_movement`, `inventory_replenishment`, `inventory_opname_start`, `inventory_opname_count`, `inventory_opname_revision`, `inventory_opname_finalize`, `inventory_opname_cancel`, `inventory_stock_recalc`
5. **Pembelian & Pengadaan** (7 keys): `procurement_pr_create`, `procurement_pr_approve`, `procurement_po_create`, `procurement_gr_create`, `procurement_return_create`, `procurement_history`, `procurement_suppliers`
6. **Akuntansi & Keuangan** (6 keys): `accounting_ap`, `accounting_ar`, `accounting_coa`, `accounting_journal`, `accounting_opening_balance`, `accounting_avg_cost`
7. **Tutup Periode & Audit** (4 keys): `eod_z_report`, `eom_closing`, `audit_log_view`, `period_archive`
8. **Laporan-Laporan** (7 keys): `report_sales`, `report_stock`, `report_procurement`, `report_financial`, `report_tax_recap`, `report_cash_flow`, `report_audit`
9. **Pengaturan Sistem** (4 keys): `settings_store_profile`, `settings_users_roles`, `settings_terminals`, `settings_database_reset`

---

## 6. Error Envelope Seragam (main.py:99-178)

Seluruh error ditangani lewat *exception handler* global dan dibungkus dalam bentuk JSON yang konsisten:

```json
{
  "error": {
    "code": "UNAUTHENTICATED",
    "message": "Not authenticated",
    "details": null,
    "request_id": "req-1a2b3c4d5e6f"
  }
}
```

`request_id` diambil dari header `X-Request-ID`; bila kosong, di-generate (`req-<hex12>`). Ini berguna untuk traceability di log.

| Handler | Status | `code` |
|---|---|---|
| `HTTPException` | sesuai status | `BAD_REQUEST`(400) / `UNAUTHENTICATED`(401) / `FORBIDDEN`(403) / `NOT_FOUND`(404) / `CONFLICT`(409) / `UNPROCESSABLE_ENTITY`(422) / `HTTP_<status>` |
| `RequestValidationError` | 422 | `VALIDATION_ERROR` (detail: daftar `lokasi: pesan`) |
| `IntegrityError` (SQLAlchemy) | 409 | `DATABASE_INTEGRITY_CONFLICT` (duplikasi/violasi referensi) |
| `Exception` (generic) | 500 | `INTERNAL_SERVER_ERROR` (log penuh di server, detail `null` ke klien) |

---

## 7. Konvensi Controller, Pagination & Idempotensi

### 7.1 Konvensi penamaan schema (`app/schemas.py`)

- Suffix **`Create`** / **`Update`** untuk body request, **`Out`** untuk respons, dan **`Schema`** untuk beberapa skema khusus (mis. `OpenShiftSchema`, `POSCheckoutSchema`, `TerminalCreateSchema`).
- Response model memakai `Config.from_attributes = True` (untuk ORM → Pydantic).
- Item bertingkat memakai pola `...ItemSchema` / `...Out`.

### 7.2 Pagination envelope

Belum ada envelope pagination lintas-modul yang generik. Khusus list **AP/AR** memakai envelope:

```json
{
  "total_count": 120,
  "page": 1,
  "limit": 20,
  "total_pages": 6,
  "items": []
}
```

Untuk list AP/AR, bila param pagination tidak dikirim, respons berupa `List[...]` polos (mode non-paginated).

### 7.3 Idempotensi (`idempotency_key`)

Endpoint tulis yang bisa di-retry oleh klien (terutama POS & procurement) menerima `idempotency_key` untuk dedup. Bila terjadi konflik unique, endpoint **mengembalikan record yang sudah ada** (bukan error), sehingga retry aman.

Kolom `idempotency_key` di `app/models.py`:

| Tabel | Kolom | Dipakai oleh |
|---|---|---|
| `Transaction` | `idempotency_key` (`String(36)` unique) | POS checkout / `POST /api/pos/checkout` |
| `SalesReturn` | `idempotency_key` (`String(64)`) | POS sales return / `POST /api/pos/return` |
| `GoodsReceipt` | `idempotency_key` (`String(64)`) | Procurement goods receipt / `POST /api/procurement/receipts` |
| `PurchaseReturn` | `idempotency_key` (`String(64)`) | Procurement purchase return / `POST /api/procurement/returns` |

(Migrasi lama di `app/database.py` juga menambahkan kolom `idempotency_key` dengan index unique ke beberapa tabel.)

---

## 8. Daftar Router & Endpoint

Berikut **seluruh 16 router** yang diregistrasi di `main.py` (total **170 endpoint**), dengan prefix, rute, dan permission keys yang berlaku.

### Pola Auth yang Dipakai

| Pola | Arti | Dipakai di |
|---|---|---|
| *(tanpa dep)* / **public** | Tanpa autentikasi | login (`/api/auth/login`, `/token`), license activate/verify, root `/`, health `/api/health`, `/mobile/opname` |
| `get_current_user` | Sembarang user terautentikasi (Bearer JWT valid) | profil `/me`, permissions list, info dashboard, lookup baca standar |
| `get_current_user_optional` | Token boleh ada/tidak (toleran offline & anonim) | opname KKSO aktif & drafting, balances analitis |
| `require_permission(key)` | **Standar Utama RBAC**: Memeriksa kepemilikan izin spesifik (Admin bypass universal) | seluruh operasi tulis & fitur operasional terproteksi (100% endpoint) |
| `require_role([...])` | *Legacy Adapter*: Memeriksa nama peran statis | backward-compatibility |

---

### 8.1 Auth — `/api/auth` (`auth_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| POST | `/login` | Login JSON (`LoginSchema`) → JWT + profil user | **public** |
| POST | `/token` | Login form OAuth2 (`OAuth2PasswordRequestForm`) | **public** |
| GET | `/me` | Profil user saat ini | `get_current_user` |
| GET | `/permissions/list` | Daftar semua permission RBAC terdaftar (52 keys) | `get_current_user` |
| GET | `/roles` | List role; auto-seed Admin/Supervisor/Cashier/Warehouse bila kosong | `get_current_user` |
| POST | `/roles` | Buat role baru dengan konfigurasi permission keys | `require_permission("settings_users_roles")` |
| PUT | `/roles/{role_id}` | Ubah nama, deskripsi, atau hak akses role | `require_permission("settings_users_roles")` |
| DELETE | `/roles/{role_id}` | Hapus role kustom (role default & aktif dilindungi) | `require_permission("settings_users_roles")` |
| GET | `/users` | List seluruh user terdaftar di toko/sistem | `require_permission("settings_users_roles")` |
| POST | `/users` | Daftarkan user kasir/staf baru (password bcrypt) | `require_permission("settings_users_roles")` |
| PUT | `/users/{user_id}` | Ubah data profil, peran, toko, atau password user | `require_permission("settings_users_roles")` |
| DELETE | `/users/{user_id}` | Hapus user (user `admin` dilindungi dari penghapusan) | `require_permission("settings_users_roles")` |

---

### 8.2 Store — `/api/stores` (`store_router.py`)

> **Route ordering:** subroute statis (`/racks`, `/racks/{rack_id}/planogram`) **WAJIB** dideklarasikan sebelum `/{store_id}`.

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/racks` | List rak (filter store_id, display/gudang, + hitungan produk) | `get_current_user` |
| GET | `/racks/{rack_id}/planogram` | Lembar planogram rak: produk terpajang + stok display/gudang | `get_current_user` |
| POST | `/racks` | Buat rak baru (kode rak unik per toko) | `require_permission("master_racks")` |
| DELETE | `/racks/{rack_id}` | Hapus rak (nullify `product.rack_id` terlebih dahulu) | `require_permission("master_racks")` |
| GET | `` | List cabang/store aktif (filter tipe STORE/WAREHOUSE) | `get_current_user` |
| POST | `` | Daftarkan toko atau gudang baru | `require_permission("settings_store_profile")` |
| GET | `/{store_id}` | Detail profil toko/cabang | `get_current_user` |
| PUT | `/{store_id}` | Perbarui profil, alamat, atau nomor telepon toko | `require_permission("settings_store_profile")` |
| DELETE | `/{store_id}` | Nonaktifkan toko (soft delete `is_active=False`) | `require_permission("settings_store_profile")` |

---

### 8.3 Terminal — `/api/terminals` (`terminal_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `` | List terminal kasir terdaftar (filter store_id) | `get_current_user` |
| GET | `/{id}` | Detail konfigurasi terminal POS | `get_current_user` |
| POST | `` | Daftarkan terminal POS baru (auto kode uppercase) | `require_permission("settings_terminals")` |
| PUT | `/{id}` | Perbarui nama, printer, atau store terminal | `require_permission("settings_terminals")` |
| DELETE | `/{id}` | Hapus pendaftaran terminal POS | `require_permission("settings_terminals")` |

---

### 8.4 Product — `/api/products` (`product_router.py`)

> **Route ordering:** subroute (kategori, unit, price-tags, promotions) sebelum `/{product_id}`.

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/categories` | List kategori produk | `get_current_user` |
| POST | `/categories` | Buat kategori baru | `require_permission("master_categories")` |
| PUT | `/categories/{cat_id}` | Perbarui nama kategori | `require_permission("master_categories")` |
| DELETE | `/categories/{cat_id}` | Hapus kategori (terikat produk dilindungi) | `require_permission("master_categories")` |
| GET | `/units` | List satuan barang | `get_current_user` |
| POST | `/units` | Buat satuan baru | `require_permission("master_units")` |
| PUT | `/units/{unit_id}` | Perbarui satuan | `require_permission("master_units")` |
| DELETE | `/units/{unit_id}` | Hapus satuan | `require_permission("master_units")` |
| GET | `/units/list` | Pintasan list satuan standar | `get_current_user` |
| GET | `/price-tags/queue` | Antrean cetak label harga rak | `require_permission("master_products")` |
| POST | `/price-tags/queue` | Tambah item ke antrean cetak label | `require_permission("master_products")` |
| POST | `/price-tags/mark-printed` | Tandai label harga telah dicetak | `require_permission("master_products")` |
| DELETE | `/price-tags/queue/{queue_id}` | Hapus entri antrean label | `require_permission("master_products")` |
| DELETE | `/price-tags/clear-completed` | Bersihkan antrean yang telah dicetak | `require_permission("master_products")` |
| GET | `/promotions/list` | List promosi dan diskon aktif | `get_current_user` |
| POST | `/promotions/simulate` | Simulasi kalkulasi promo pada keranjang | `get_current_user` |
| POST | `/promotions` | Buat promosi baru (diskon, BOGO, voucher) | `require_permission("master_promos")` |
| PUT | `/promotions/{promo_id}` | Perbarui syarat dan aturan promosi | `require_permission("master_promos")` |
| DELETE | `/promotions/{promo_id}` | Hapus promosi | `require_permission("master_promos")` |
| GET | `` | List & pencarian produk (multi-parameter) | `get_current_user` |
| GET | `/{product_id}` | Detail produk, barcode, dan stok per rak | `get_current_user` |
| POST | `` | Buat produk baru | `require_permission("master_products")` |
| PUT | `/{product_id}` | Perbarui master produk | `require_permission("master_products")` |
| DELETE | `/{product_id}` | Soft delete / hapus produk | `require_permission("master_products")` |
| POST | `/bulk-import` | Import massal Excel/CSV (upsert master & stok awal) | `require_permission("master_products")` |

---

### 8.5 Customer — `/api/customers` (`customer_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `` | List pelanggan dengan paginasi server-side | `get_current_user` |
| GET | `/lookup/search` | Pencarian cepat via telepon, barcode member, atau kode | `get_current_user` |
| GET | `/{customer_id}` | Detail profil, poin, dan histori belanja member | `get_current_user` |
| POST | `` | Daftarkan pelanggan baru | `require_permission("master_customers")` |
| PUT | `/{customer_id}` | Perbarui data pelanggan & tier | `require_permission("master_customers")` |
| DELETE | `/{customer_id}` | Hapus pelanggan | `require_permission("master_customers")` |
| POST | `/{customer_id}/adjust-points` | Penyesuaian manual saldo poin loyalitas | `require_permission("master_customers")` |

---

### 8.6 Inventory — `/api/inventory` (`inventory_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| POST | `/opname/start` | Buka sesi fisik Stock Opname (KKSO) | `require_permission("inventory_opname_start")` |
| GET | `/opname/active` | Sesi KKSO yang sedang aktif di toko | `get_current_user_optional` |
| GET | `/opname/sessions` | Riwayat sesi opname | `get_current_user_optional` |
| GET | `/opname/{session_id}` | Detail sesi opname & progres hitung fisik | `get_current_user_optional` |
| POST | `/opname/{session_id}/count` | Submit batch entri hasil hitung fisik | `require_permission("inventory_opname_count")` |
| POST | `/opname/{session_id}/add-item` | Tambah produk ad-hoc ke lembar opname | `require_permission("inventory_opname_count")` |
| POST | `/opname/{session_id}/lock-draft` | Kunci draft hitungan (mencegah perubahan) | `require_permission("inventory_opname_count")` |
| POST | `/opname/{session_id}/revisions` | Submit pengajuan revisi hasil hitung | `require_permission("inventory_opname_revision")` |
| GET | `/opname/{session_id}/revisions` | Log riwayat revisi KKSO | `require_permission("inventory_opname_revision")` |
| GET | `/opname/{session_id}/reconciliation` | Laporan rekonsiliasi sistem vs fisik | `require_permission("inventory_opname_finalize")` |
| POST | `/opname/{session_id}/finalize` | Finalisasi sesi & posting penyesuaian stok | `require_permission("inventory_opname_finalize")` |
| POST | `/opname/{session_id}/cancel` | Batalkan sesi opname berjalan | `require_permission("inventory_opname_cancel")` |
| POST | `/stock-opname` | Penyesuaian opname instan satu-klik | `require_permission("inventory_opname_finalize")` |
| GET | `/movements` | Log audit mutasi stok lengkap | `require_permission(["inventory_movement", "report_stock"])` |
| GET | `/low-stock-alerts` | Peringatan stok kritis di bawah batas minimum | `get_current_user` |
| GET | `/server-info` | Informasi hostname dan IP server untuk link mobile | `get_current_user` |
| GET | `/stock-card` | Kartu stok pergerakan barang per periode | `require_permission(["inventory_stock_view", "report_stock"])` |
| GET | `/daily-balances` | Rekap matriks saldo stok harian | `require_permission(["inventory_stock_view", "report_stock", "period_archive"])` |
| GET | `/monthly-balances` | Rekap matriks saldo stok bulanan | `require_permission(["inventory_stock_view", "report_stock", "period_archive"])` |
| POST | `/recalculate` | Self-healing ledger inventori & kalkulasi ulang saldo | `require_permission("inventory_stock_recalc")` |

---

### 8.7 Procurement — `/api/procurement` (`procurement_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/suppliers` | List supplier rekanan | `get_current_user` |
| GET | `/suppliers/{supplier_id}` | Detail profil supplier | `get_current_user` |
| POST | `/suppliers` | Daftarkan supplier baru | `require_permission("master_suppliers")` |
| PUT | `/suppliers/{supplier_id}` | Perbarui data supplier | `require_permission("master_suppliers")` |
| DELETE | `/suppliers/{supplier_id}` | Hapus supplier | `require_permission("master_suppliers")` |
| GET | `/requests` | List Purchase Request (PR) | `require_permission(["procurement_pr_create", "procurement_history"])` |
| POST | `/requests` | Buat Purchase Request baru | `require_permission("procurement_pr_create")` |
| PUT | `/requests/{request_id}/approve` | Setujui PR → otomatis siap diterbitkan PO | `require_permission("procurement_pr_approve")` |
| GET | `/orders` | List Purchase Order (PO) | `require_permission(["procurement_po_create", "procurement_history"])` |
| POST | `/orders` | Terbitkan Purchase Order (termin CASH / TEMPO) | `require_permission("procurement_po_create")` |
| GET | `/receipts` | List Bukti Penerimaan Barang (BPB / GR) | `require_permission(["procurement_gr_create", "procurement_history"])` |
| POST | `/receipts` | Proses BPB (stok gudang bertambah, idempoten) | `require_permission("procurement_gr_create")` |
| GET | `/returns` | List Retur Pembelian ke supplier | `require_permission(["procurement_return_create", "procurement_history"])` |
| POST | `/returns` | Proses retur barang ke supplier (idempoten) | `require_permission("procurement_return_create")` |

---

### 8.8 Shift — `/api/shifts` (`shift_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/active` | Shift kasir aktif pengguna + saldo kas berjalan | `get_current_user` |
| POST | `/open` | Buka sesi shift kasir baru (modal awal laci) | `require_permission("shift_open")` |
| POST | `/cash-movement` | Catat mutasi kas laci (`EXPENSE`, `OTHER_INCOME`, `CASH_DROP`, `FLOAT_ADD`) | `require_permission("shift_cash_move")` |
| GET | `/cash-movements/categories` | Preset kategori beban & pendapatan kas non-POS | `get_current_user` |
| GET | `/{shift_id}/cash-movements` | Log mutasi kas pada sesi shift tertentu | `require_permission(["shift_history", "shift_cash_move"])` |
| GET | `/cash-movements/history` | Riwayat mutasi kas seluruh toko (filter periode & tipe) | `require_permission(["shift_history", "report_cash_flow"])` |
| POST | `/close` | Tutup shift kasir + generate laporan X-Report | `require_permission("shift_close")` |
| GET | `/{shift_id}/x-report` | Rincian lengkap dokumen X-Report shift | `require_permission(["shift_history", "report_sales"])` |
| GET | `` | Riwayat seluruh sesi shift kasir | `require_permission("shift_history")` |

---

### 8.9 POS — `/api/pos` (`pos_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/scan` | Pindai barcode produk & cek ketersediaan stok | `require_permission("pos")` |
| POST | `/checkout/preview` | Dry-run kalkulasi keranjang (diskon tier, promo, PPN) | `require_permission("pos")` |
| POST | `/checkout` | Eksekusi transaksi penjualan POS (anti-overselling, auto-journal) | `require_permission("pos")` |
| GET | `/transactions` | List transaksi penjualan (filter tanggal, kasir, pelanggan) | `require_permission(["pos_history", "report_sales"])` |
| GET | `/transactions/{transaction_no}` | Detail transaksi / salinan struk termal | `require_permission(["pos_history", "report_sales"])` |
| POST | `/return` | Proses retur penjualan konsumen (SRET, restock otomatis) | `require_permission("pos_return")` |
| GET | `/returns` | List riwayat retur penjualan konsumen | `require_permission(["pos_return", "report_sales"])` |

---

### 8.10 EOD — `/api/eod` (`eod_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/pending-status` | Cek status shift gantung & kesiapan tutup hari | `get_current_user` |
| POST | `/close-day` | Tutup Hari Toko (Z-Report, auto-close shift, posting GL, kunci hari) | `require_permission("eod_z_report")` |
| GET | `/history` | Riwayat dokumen penutupan hari (Z-Reports) | `require_permission(["eod_z_report", "period_archive"])` |
| GET | `/{closing_no}` | Dokumen detail Z-Report tutup hari | `require_permission(["eod_z_report", "period_archive"])` |
| POST | `/close-month` | Tutup Buku Bulanan (EOM, snapshot saldo bulanan, kunci periode) | `require_permission("eom_closing")` |
| GET | `/monthly/history` | Riwayat penutupan buku bulanan | `require_permission(["eom_closing", "period_archive"])` |
| GET | `/monthly-report/{closing_no}` | Dokumen detail laporan EOM bulanan | `require_permission(["eom_closing", "period_archive"])` |

---

### 8.11 Dashboard — `/api/dashboard` (`dashboard_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/summary` | Ringkasan KPI omset hari ini, split metode bayar, dan grafik 7 hari | `get_current_user` |

---

### 8.12 Sync — `/api/sync` (`sync_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/status` | Status koneksi MySQL, SQLite, dan jumlah antrean offline | `get_current_user` |
| POST | `/mirror-to-sqlite` | Trigger mirror master data dari MySQL ke SQLite | `require_permission("settings_store_profile")` |
| POST | `/upload-offline-trxs` | Upload transaksi offline lokal ke database pusat MySQL | `require_permission("settings_store_profile")` |

---

### 8.13 Settings — `/api/settings` (`settings_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/ppn` | Konfigurasi tarif dan mode PPN retail (12% Inklusif) | `get_current_user` |
| POST | `/factory-reset` | Reset database pabrik (admin-only dengan verifikasi password) | `require_permission("settings_database_reset")` |

---

### 8.14 Accounting (AP/AR) — `/api/accounting` (`accounting_router.py`)

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/payables` | List buku utang usaha ke supplier (Accounts Payable) | `require_permission("accounting_ap")` |
| GET | `/payables/{payable_id}` | Detail faktur utang & riwayat pembayaran cicilan | `require_permission("accounting_ap")` |
| POST | `/payables/{payable_id}/installments` | Catat pembayaran cicilan utang supplier | `require_permission("accounting_ap")` |
| GET | `/receivables` | List buku piutang dagang pelanggan (Accounts Receivable) | `require_permission("accounting_ar")` |
| GET | `/receivables/{receivable_id}` | Detail piutang & riwayat setoran cicilan | `require_permission("accounting_ar")` |
| POST | `/receivables/{receivable_id}/installments` | Catat penerimaan cicilan piutang pelanggan | `require_permission("accounting_ar")` |
| GET | `/summary` | Ringkasan total utang/piutang dan tagihan jatuh tempo | `require_permission(["accounting_ap", "accounting_ar"])` |

---

### 8.15 Financial & General Ledger — `/api/financial` (`financial_router.py`)

Router mesin akuntansi dan pelaporan keuangan resmi:

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| GET | `/coa` | List Bagan Akun Standar (Chart of Accounts / CoA) | `require_permission(["accounting_coa", "accounting_journal"])` |
| POST | `/coa` | Daftarkan akun baru ke CoA | `require_permission("accounting_coa")` |
| PUT | `/coa/{account_id}` | Perbarui kode akun, nama, tipe, atau saldo normal | `require_permission("accounting_coa")` |
| DELETE | `/coa/{account_id}` | Nonaktifkan / hapus akun (akun sistem dilindungi) | `require_permission("accounting_coa")` |
| GET | `/journal` | List Jurnal Umum (General Ledger) dengan filter periode | `require_permission(["accounting_journal", "report_financial"])` |
| GET | `/journal/{entry_id}` | Detail ayat jurnal voucher debit & kredit | `require_permission(["accounting_journal", "report_financial"])` |
| POST | `/journal` | Posting Jurnal Manual / Penyesuaian (Debit = Kredit) | `require_permission("accounting_journal")` |
| POST | `/journal/opening-balance` | Posting saldo awal modal usaha & neraca pembuka | `require_permission("accounting_opening_balance")` |
| GET | `/reports/trial-balance` | Laporan Neraca Saldo (Trial Balance) | `require_permission(["accounting_journal", "report_financial"])` |
| GET | `/reports/balance-sheet` | Laporan Posisi Keuangan (Neraca / Balance Sheet) | `require_permission("report_financial")` |
| GET | `/reports/income-statement` | Laporan Laba Rugi Komprehensif (Income Statement / P&L) | `require_permission("report_financial")` |
| GET | `/reports/equity-statement` | Laporan Perubahan Ekuitas Modal Pemilik | `require_permission("report_financial")` |
| GET | `/reports/cash-flow` | Laporan Arus Kas (Metode Langsung) | `require_permission("report_financial")` |
| GET | `/reports/notes` | Catatan Atas Laporan Keuangan (CALK resmi) | `require_permission("report_financial")` |
| POST | `/recalculate-avg-cost` | Rekalkulasi Moving Average Costing produk | `require_permission("accounting_avg_cost")` |

---

### 8.16 License & Activation — `/api/license` (`license_router.py`)

Router otorisasi dan aktivasi perangkat lunak dengan verifikasi kriptografis Ed25519:

| Method | Path | Fungsi | Otorisasi RBAC |
|---|---|---|---|
| POST | `/activate` | Aktivasi lisensi stasiun kasir (validasi HWID & sign Ed25519) | **public** |
| POST | `/verify` | Verifikasi integritas digital signature lisensi terpasang | **public** |
| GET | `/status` | Cek status lisensi aktif / sisa hari masa trial | `get_current_user` |

---

## 9. Service Utama

### 9.1 `app/services/inventory_ledger_service.py`

Service Single Source of Truth (SSOT) mutasi persediaan:

| Fungsi | Peran | Penguncian Konkurensi |
|---|---|---|
| `record_stock_movement(...)` | Mencatat pergerakan stok + mutasi saldo `ProductStock` | **Canonical lock ordering (INV-004)**: mengurutkan store IDs `[from_id, to_id]` secara ascending untuk mencegah deadlock AB-BA pada transfer multi-store. |
| `generate_daily_stock_snapshot(...)` | Menyusun rekapitulasi saldo harian (`DailyStockBalance`) saat Z-Report. | — |
| `generate_monthly_stock_snapshot(...)` | Menyusun rekapitulasi saldo bulanan (`MonthlyStockBalance`) saat EOM. | — |
| `recalculate_and_heal_inventory_ledger(...)` | Audit self-healing: rekalkulasi runut dari mutasi historis untuk memperbaiki deviasi stok. | Pessimistic row locking `with_for_update()` |
| `get_stock_card_report(...)` | Menghasilkan laporan kartu stok rinci per produk dan periode. | — |

### 9.2 `app/services/journal_service.py`

Service Single Source of Truth (SSOT) pembukuan berpasangan (Double-Entry General Ledger):

| Fungsi | Peran |
|---|---|
| `post_entry(db, payload)` | Validasi `total_debit == total_credit` (selisih = 0), generate nomor voucher unik `JV-YYYYMMDD-XXXX`, dan posting baris debit/kredit ke `journal_entries` dan `journal_lines`. |
| `post_auto_journal_sales(...)` | Posting jurnal otomatis saat checkout POS: Debit Kas/Bank/Piutang, Kredit Penjualan (DPP), Kredit Utang PPN Keluaran. |
| `post_auto_journal_eod(...)` | Posting jurnal rekapitulasi penutupan hari (Z-Report): pengakuan HPP barang terjual, pemindahan persediaan, dan beban operasional harian. |
| `post_opening_balance(...)` | Posting saldo awal akun neraca pembuka dengan validasi keseimbangan modal. |

### 9.3 `app/services/financial_report_service.py`

Service komputasi dan agregasi 5 laporan keuangan backoffice:

| Fungsi | Peran |
|---|---|
| `get_trial_balance(...)` | Kompilasi saldo debit & kredit seluruh akun aktif; memastikan buku besar seimbang. |
| `get_balance_sheet(...)` | Menyajikan Aset (Lancar & Tetap), Kewajiban (Jangka Pendek), dan Ekuitas (Modal & Laba Ditahan) dengan formula kanonis: $\text{Aset} = \text{Kewajiban} + \text{Ekuitas}$. |
| `get_income_statement(...)` | Menghitung Pendapatan Penjualan, HPP (Metode Rata-rata Bergerak), Laba Kotor, Beban Operasional, Beban Non-Operasional, dan Laba/Rugi Bersih. |
| `get_equity_statement(...)` | Melacak saldo modal awal, tambahan modal, laba bersih periode berjalan, prive pemilik, dan modal akhir. |
| `get_cash_flow_statement(...)` | Rekapitulasi arus kas metode langsung (Aktivitas Operasi, Investasi, dan Pendanaan). |
| `get_notes_to_financial_statements(...)` | Menghasilkan Catatan Atas Laporan Keuangan (CALK) lengkap berisi ikhtisar kebijakan akuntansi ritel, basis PPN, dan rincian signifikan. |

### 9.4 `app/sync_service.py`

Sinkronisasi dual-engine MySQL (Pusat) ↔ SQLite (Lokal):

| Fungsi | Peran |
|---|---|
| `get_sync_status()` | Ringkasan engine aktif, konektivitas MySQL, ukuran file `tokoku.db`, dan transaksi tertunda. |
| `sync_mysql_to_sqlite_mirror()` | Mirror master data full-replace dari MySQL ke SQLite saat server menyala. |
| `sync_offline_trxs_to_mysql()` | Upload inkremental transaksi kasir offline ke MySQL berbasis flag `is_synced == False`. |

---

## 10. Konvensi Cross-Cutting Developer

1. **Auth RBAC Granular:** Seluruh endpoint baru **wajib** menggunakan dependency `require_permission("permission_key")`. Hindari penulisan role literal di controller.
2. **Kalkulasi Desimal:** Seluruh nilai mata uang, kuantitas desimal, tarif PPN, dan saldo akun **wajib** menggunakan modul `app/utils/money.py` (`Decimal`, `quantize_money`), dilarang menggunakan tipe `float`.
3. **Standar Waktu WIB:** Seluruh tanggal bisnis, tanggal closing, dan pencatatan audit menggunakan `app/utils/timezone.py` (`now_wib()`, `today_wib()`).
4. **Idempotensi Transaksi:** Setiap mutasi yang rentan pengulangan request (checkout, retur, penerimaan barang) wajib menyediakan kolom dan parameter `idempotency_key`.
5. **Pencegahan Deadlock:** Operasi yang mengunci multiple stores atau multiple rows wajib memanggil `retry_on_db_deadlock` dan mengikuti aturan penguncian kanonis (INV-004).

---

## 11. Snippet Referensi

### 11.1 Contoh Endpoint Terproteksi Granular RBAC

```python
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.auth import get_current_user, require_permission
from app.database import get_db
from app.models import User

router = APIRouter(prefix="/api/contoh", tags=["Contoh Modul"])

@router.get("", summary="List data dengan hak akses granular")
def list_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("inventory_stock_view"))
):
    return {"status": "ok", "user": current_user.username}
```

### 11.2 Contoh Jurnal Otomatis Double-Entry

```python
from app.services.journal_service import post_entry

def catat_transaksi_keuangan(db, store_id, total_bayar):
    lines = [
        {"account_code": "1-1001", "debit": total_bayar, "credit": 0, "desc": "Kas Kasir"},
        {"account_code": "4-1001", "debit": 0, "credit": total_bayar, "desc": "Pendapatan POS"}
    ]
    entry = post_entry(db, {
        "store_id": store_id,
        "entry_date": today_wib(),
        "source_type": "POS_SALES",
        "description": "Penjualan Kasir POS",
        "lines": lines
    })
    return entry
```

---

## 12. Checklist Developer (Sebelum Commit)

- [ ] Endpoint baru terdaftar di router yang benar dengan prefix yang sesuai (16 router aktif).
- [ ] Subroute statis dideklarasikan sebelum route dinamis berparameter `/{id}`.
- [ ] Auth dipilih dengan benar: `require_permission` untuk otorisasi granular, atau `get_current_user_optional` bila toleran offline/anonim.
- [ ] Endpoint tulis idempoten meng-handle `idempotency_key`.
- [ ] Kalkulasi moneter menggunakan `Decimal` dan `quantize_money`.
- [ ] Tanggal dan waktu menggunakan helper `now_wib()` / `today_wib()`.
- [ ] Skema database baru terdaftar di `app/models.py` dan ditangani idempoten di `ensure_schema_migrations`.
- [ ] Jalankan `python tools/generate_routing_map.py` bila ada perubahan rute atau permission.

---

## 13. Status Fitur Backend & Catatan Rilis

- **Mesin Akuntansi & Laporan Keuangan `[COMPLETED]`**: Full Double-Entry General Ledger, Chart of Accounts ritel, Neraca, Laba Rugi, Ekuitas, Arus Kas, dan Catatan Laporan Keuangan aktif di `financial_router.py`.
- **Granular RBAC `[COMPLETED]`**: 100% dari 170 endpoint backend telah beralih ke `require_permission` berbasis 52 permission keys dalam 9 grup.
- **Kepatuhan Pajak PPN 12% `[COMPLETED]`**: Ekstraksi DPP inklusif, penanganan pembulatan sen nota, perlakuan barang cuma-cuma BOGO, dan rekapitulasi SPT Masa PPN 1111 Formulir AB/A2 telah beroperasi penuh.
- **Lisensi Ed25519 `[COMPLETED]`**: Otoritas penandatanganan dan verifikasi lisensi aman server-side di `license_router.py`.
- **WIB Timezone Standar `[COMPLETED]`**: Standardisasi kanonis Waktu Indonesia Barat mencegah anomali tanggal pada pergantian hari EOD.
