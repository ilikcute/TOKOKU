# BACKEND — TOKOKU (POS Kasir & Inventori Retail)

> **Panduan Developer** — didasarkan pada kode sumber aktual (`code-as-source-of-truth`).
>
> - Proyek: **Desktop App** POS Kasir & Inventori Retail (bukan web app).
> - Stack: Python, FastAPI, SQLAlchemy ORM, PyMySQL, bcrypt, PyJWT.
> - Database: **dual-engine** — MySQL (`pos_inventory_db`) sebagai penyimpanan utama + SQLite lokal (`tokoku.db`) sebagai mirror offline.
> - Dokumen sejajar: [`PRD.md`](PRD.md) · [`ERD.md`](ERD.md) · [`FRONTEND.md`](FRONTEND.md).

---

## 1. Ringkasan

TOKOKU adalah sistem POS kasir & manajemen inventori retail *enterprise* yang menargetkan **multi-station** dan **multi-store**. Backend menyajikan REST API dalam satu proses FastAPI. Arsitektur dipilih sedemikian rupa sehingga **satu server utama (MySQL)** bisa melayani banyak terminal kasir di banyak toko, sementara mode **offline** dipertahankan lewat mirror SQLite lokal sehingga transaksi tetap bisa dicatat ketika MySQL tidak terjangkau, lalu di-upload ulang saat koneksi pulih.

Poin-poin kunci:

- **Bootstrap** — satu aplikasi FastAPI di `main.py` dengan *lifespan* (startup) yang memastikan skema terbuat, melakukan auto-sync master data ke SQLite, lalu registrasi **14 router**.
- **Error envelope seragam** — semua error dibungkus `{"error": {code, message, details, request_id}}` dengan `request_id` untuk traceability.
- **Auth & RBAC** — JWT Bearer (HS256) + bcrypt, dengan tiga pola dependency (`get_current_user`, `get_current_user_optional`, `require_role`).
- **Dual-engine DB** — MySQL utama (pool 30 + overflow 50) dengan *fallback* otomatis ke SQLite `tokoku.db` bila MySQL tidak terjangkau.
- **Ledger inventori** — model *stock movement + snapshot harian/bulanan* dengan penguncian baris deterministik (canonical lock ordering) untuk mencegah deadlock pada transfer multi-store.
- **Idempotensi** — endpoint tulis yang rawan retry (checkout, return, goods receipt, purchase return) menerima `idempotency_key`.
- **Sinkronisasi** — `sync_mysql_to_sqlite_mirror` (master data full-replace dari MySQL → SQLite) dan `sync_offline_trxs_to_mysql` (upload inkremental berbasis flag `is_synced`).

---

## 2. Arsitektur Aplikasi

```
main.py  (bootstrap FastAPI)
  ├─ lifespan()          → cek SECRET_KEY produksi, create_all, ensure_schema_migrations, auto-sync SQLite
  ├─ middleware("http")  → add_security_headers (keamanan header)
  ├─ exception handlers  → HTTPException / RequestValidationError / IntegrityError / Exception (error envelope)
  ├─ 14 Router (app/routers/*.py)  → include_router (main.py:181-194)
  └─ endpoint root & health & `/mobile/opname` HTML

App layer
  ├─ app/config.py                 → settings berbasis env
  ├─ app/database.py               → engine dual (MySQL/SQLite), SessionLocal, get_db, ensure_schema_migrations
  ├─ app/models.py                 → 39 tabel ORM (rujuk ERD.md)
  ├─ app/schemas.py                → Pydantic request/response + envelope pagination
  ├─ app/auth.py                   → JWT/bcrypt, get_current_user(+optional), require_role
  ├─ app/permissions_registry.py   → daftar permission pusat (36 key) untuk RBAC dinamis
  ├─ app/routers/*.py (14 file)    → endpoint & business logic per modul
  └─ app/services/
       ├─ inventory_ledger_service.py  → ledger stok, snapshot, recalc, stock card
       └─ sync_service.py              → mirror master data & upload offline
Utils
  ├─ run.py                  → entry point (uvicorn)
  ├─ init_db.py              → inisialisasi DB + seed
  ├─ app/utils/db_retry.py   → retry on DB deadlock
  ├─ migrations/migrate_indexes.py → migration indeks
  └─ tools/*.py              → utilitas tambahan backend
```

### 2.1 Bootstrap `main.py`

- **`lifespan`** (main.py:33-66): saat startup —
  1. Fail-fast keamanan: jika `not settings.DEBUG` dan `SECRET_KEY` bernilai default yang pernah terekspos, langsung `RuntimeError`.
  2. `Base.metadata.create_all(bind=engine)` + `ensure_schema_migrations()`.
  3. Jika engine MySQL aktif, jalankan `sync_mysql_to_sqlite_mirror()` (auto-sync master data ke SQLite lokal).
  4. Log `=== {APP_NAME} Siap Digunakan ===`.
- **Middleware** (main.py:80-81): `add_security_headers` — menambahkan header keamanan di respons HTTP.
- **Registrasi router** (main.py:181-194): ke-14 router di-`include_router` secara berurutan.
- **Endpoint non-router**:
  - `GET /mobile/opname` (main.py:197) — halaman HTML untuk scanning opname mobile.
  - `GET /` (main.py:207) — root/selamat datang.
  - `GET /api/health` (main.py:217) — health check.
  - Startup uvicorn dengan `settings.HOST` / `settings.PORT` (main.py:229-230).

---

## 3. Konfigurasi (`app/config.py`)

Setting dibaca dari environment variable (`os.getenv`). Kelas `Settings` menyimpan seluruh nilai konfigurasi aplikasi.

| Var Env | Default | Keterangan |
|---|---|---|
| `SECRET_KEY` | (wajib di-set) | Secret JWT. **Menolak nilai default/insecure** — jika `SECRET_KEY` kosong atau termasuk daftar *insecure*, app gagal saat import config (fail-fast). |
| `ALGORITHM` | `HS256` | Algoritma signing JWT. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `1440` | Masa berlaku token (menit). |
| `DATABASE_URL` | `mysql+pymysql://root:@localhost:3306/pos_inventory_db` | URL koneksi DB utama. |
| `HOST` | `0.0.0.0` | Bind host uvicorn. |
| `PORT` | `8000` | Port uvicorn. |
| `DEBUG` | — | Mode debug (mengendalikan fail-fast SECRET_KEY di `lifespan`). |
| `APP_NAME` | — | Nama aplikasi (dipakai di judul OpenAPI & log startup). |

> **Keamanan:** baris komentar pada `app/config.py` menekankan bahwa *default secret pernah terekspos di riwayat kode* — karena itu nilai-nilai lama (`tokoku_super_secure_key_2026_default`, dsb.) di-blacklist dan memicu `RuntimeError` di `lifespan` ketika `DEBUG` non-aktif.

---

## 4. Database Dual-Engine (`app/database.py`)

TOKOKU berjalan di atas **dua engine** sekaligus:

| Aspek | MySQL (`pos_inventory_db`) | SQLite (`tokoku.db`) |
|---|---|---|
| Peran | **Penyimpanan utama** (source of truth) | Mirror master data + buffer transaksi offline |
| Pool | `pool_size=30`, `max_overflow=50` (total s.d. 80 koneksi), `pool_pre_ping=True`, `pool_recycle=1800`, `pool_timeout=30` | n/a (single-file, `check_same_thread=False`) |
| Auto-create | Ya — jika MySQL aktif, DB dibuat otomatis `CREATE DATABASE IF NOT EXISTS ... CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci` | Failover otomatis bila MySQL gagal ketika `DATABASE_URL` mengarah ke MySQL |

Perilaku di `app/database.py`:

1. Jika `DATABASE_URL` berawalan `mysql`, coba buat database bila belum ada, lalu `create_engine(...)` dengan pool MySQL yang sudah di-tune (**LOAD-002**).
2. Jika koneksi MySQL gagal (`Exception`), **fallback otomatis** ke `sqlite:///./tokoku.db` dan lanjut hidup — aplikasi tetap berjalan offline.
3. `SessionLocal = sessionmaker(...)` — sesi ORM.
4. `Base = declarative_base()`.

### 4.1 `ensure_schema_migrations()` (database.py:52-356)

Dijalankan setiap startup untuk **menambahkan kolom/tabel baru tanpa menghancurkan data**:

- `Base.metadata.create_all(bind=engine)` — buat tabel yang belum ada (termasuk `stock_opname_revisions`).
- Blok `ALTER TABLE` untuk kolom/field tambahan yang tidak ada di model pertama (mis. kolom daily stock, supplier, promo, dsb.).
- **DB-004**: pada MySQL, menghapus indeks sekunder redundan pada clustered primary key (`id`).

### 4.2 `get_db` (database.py:358)

Generator dependency FastAPI — membuka sesi (`SessionLocal`), `yield`, lalu menutup/men-rollback sesi.

---

## 5. Autentikasi & RBAC (`app/auth.py` + `app/permissions_registry.py`)

### 5.1 Primitif auth (`app/auth.py`)

| Fungsi | Perilaku |
|---|---|
| `verify_password(plain, hashed)` | `bcrypt.checkpw` untuk verifikasi. |
| `get_password_hash(password)` | bcrypt hash, **truncate ke 72 byte** untuk keamanan bcrypt. |
| `create_access_token(data)` | Encode JWT (HS256, `exp` = `ACCESS_TOKEN_EXPIRE_MINUTES`). |
| `get_current_user` | Dependency — butuh Bearer JWT valid (lewat `OAuth2PasswordBearer`). **401** bila token hilang/rusak; **400** bila user non-aktif. Pola standar "user terautentikasi". |
| `get_current_user_optional` | Mengembalikan `User` bila token valid, `None` bila tidak ada/tidak valid (**tanpa error**). Dipakai untuk akses baca/offline anonim — misalnya scanning opname mobile. |
| `require_role(roles: list)` | **Factory** dependency. Membungkus `get_current_user`, lalu memeriksa role dengan **exact match** terhadap `roles`. Bypass hanya untuk role literal `"Admin"`. Bila gagal → **403** dengan pesan hak akses. |

> **Catatan penting `require_role`:** pemeriksaan memakai *exact match* (`user_role != "Admin" and user_role not in allowed`), **bukan** substring — ini menghindari bypass lewat role seperti `"Sub-Admin"` yang mengandung kata `Admin`. Hanya role literal `"Admin"` yang lolos tanpa harus terdaftar.

### 5.2 Permission registry (`app/permissions_registry.py`)

Registry terpusat (`APP_MODULE_PERMISSIONS`) berisi **36 key permission** yang dikelompokkan per modul (Penjualan/POS, Sesi Shift Kasir, Master Data, Inventori, Pengadaan, Laporan, Pengaturan, dsb.). Setiap entri berisi `key`, `label`, `group`, dan `default_roles`.

Daftar permission ini bersifat **dinamis**:
- `GET /api/auth/permissions/list` otomatis menyajikannya.
- Form "Hak Akses (RBAC)" di Desktop otomatis merender checklist & grup baru.
- Role **Admin** otomatis mendapat hak akses penuh.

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

Berikut **seluruh 14 router** yang diregistrasi di `main.py:181-194`, dengan prefix dan endpoint lengkapnya.

### Pola Auth yang Dipakai (ringkas)

| Pola | Arti | Dipakai di |
|---|---|---|
| *(tanpa dep)* / **public** | Tanpa autentikasi | login, root, health, mobile HTML page |
| `get_current_user` | Sembarang user terautentikasi | sebagian besar GET |
| `get_current_user_optional` | Token boleh ada/tidak (anonim/offline) | opname mobile, stock-card, daily/monthly balances |
| `require_role([...])` | Hanya role tertentu (`Admin` selalu lolos) | endpoint tulis sensitif |

---

### 8.1 Auth — `/api/auth` (`auth_router.py`)

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| POST | `/login` | Login JSON (`LoginSchema`) → JWT + profil user | **public** |
| POST | `/token` | Login form OAuth2 (`OAuth2PasswordRequestForm`) | **public** |
| GET | `/me` | Profil user saat ini | `get_current_user` |
| GET | `/permissions/list` | Daftar semua permission RBAC terdaftar | `get_current_user` |
| GET | `/roles` | List role; auto-seed Admin/Supervisor/Cashier/Warehouse bila kosong | `get_current_user` |
| POST | `/roles` | Buat role dengan permission keys | `require_role(["Admin"])` |
| PUT | `/roles/{role_id}` | Ubah nama/deskripsi/permission role | `require_role(["Admin"])` |
| DELETE | `/roles/{role_id}` | Hapus role (default / sedang dipakai dilindungi) | `require_role(["Admin"])` |
| GET | `/users` | List semua user | `require_role(["Admin","Supervisor"])` |
| POST | `/users` | Daftarkan user (password di-hash) | `require_role(["Admin"])` |
| PUT | `/users/{user_id}` | Ubah profil/role/store/password | `require_role(["Admin"])` |
| DELETE | `/users/{user_id}` | Hapus user (tidak bisa hapus `admin`) | `require_role(["Admin"])` |

---

### 8.2 Store — `/api/stores` (`store_router.py`)

> **Route ordering:** subroute statis (`/racks`, `/racks/{rack_id}/planogram`) **WAJIB** dideklarasikan sebelum `/{store_id}`.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/racks` | List rack (filter store_id / is_display_rack, + product count) | `get_current_user` |
| GET | `/racks/{rack_id}/planogram` | Planogram rack: produk + stok display/warehouse | `get_current_user` |
| POST | `/racks` | Buat rack (kode duplikat ditolak) | `require_role(["Admin","Supervisor"])` |
| DELETE | `/racks/{rack_id}` | Hapus rack (nullify `product.rack_id` dulu) | `require_role(["Admin","Supervisor"])` |
| GET | `` | List toko aktif (filter tipe) | `get_current_user` |
| POST | `` | Buat toko/warehouse | `require_role(["Admin"])` |
| GET | `/{store_id}` | Detail toko | `get_current_user` |
| PUT | `/{store_id}` | Ubah toko (cek kode duplikat) | `require_role(["Admin"])` |
| DELETE | `/{store_id}` | Soft delete toko (`is_active=False`) | `require_role(["Admin"])` |

---

### 8.3 Terminal — `/api/terminals` (`terminal_router.py`)

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `` | List terminal POS / station (filter store_id) | `get_current_user` |
| GET | `/{id}` | Detail terminal | `get_current_user` |
| POST | `` | Daftarkan terminal POS (kode uppercase, 201) | `require_role(["Admin"])` |
| PUT | `/{id}` | Ubah konfigurasi terminal | `require_role(["Admin"])` |
| DELETE | `/{id}` | Hapus terminal | `require_role(["Admin"])` |

---

### 8.4 Product — `/api/products` (`product_router.py`)

> **Route ordering:** subroute (kategori, unit, price-tags, promotions) sebelum `/{product_id}`.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/categories` | List kategori | `get_current_user` |
| POST | `/categories` | Buat kategori | `require_role(["Admin","Supervisor"])` |
| PUT | `/categories/{cat_id}` | Ubah kategori | `require_role(["Admin","Supervisor"])` |
| DELETE | `/categories/{cat_id}` | Hapus kategori | `require_role(["Admin"])` |
| GET | `/units` | List satuan | `get_current_user` |
| POST | `/units` | Buat satuan | `require_role(["Admin","Supervisor"])` |
| PUT | `/units/{unit_id}` | Ubah satuan | `require_role(["Admin","Supervisor"])` |
| DELETE | `/units/{unit_id}` | Hapus satuan | `require_role(["Admin"])` |
| GET | `/units/list` | Pintasan list satuan standar | `get_current_user` |
| GET | `/price-tags/queue` | List antrian cetak label harga | `require_role(["Admin","Supervisor","Warehouse","Cashier"])` |
| POST | `/price-tags/queue` | Tambah produk ke antrian label harga | `require_role(["Admin","Supervisor","Warehouse","Cashier"])` |
| POST | `/price-tags/mark-printed` | Tandai label harga queue sebagai sudah cetak | `require_role(["Admin","Supervisor","Warehouse","Cashier"])` |
| DELETE | `/price-tags/queue/{queue_id}` | Hapus satu entri antrian | `require_role(["Admin","Supervisor","Warehouse"])` |
| DELETE | `/price-tags/clear-completed` | Bersihkan entri antrian selesai | `require_role(["Admin","Supervisor","Warehouse"])` |
| GET | `/promotions/list` | List promosi | `get_current_user` |
| POST | `/promotions/simulate` | Simulasi promo pada keranjang | `get_current_user` |
| POST | `/promotions` | Buat promosi | `require_role(["Admin","Supervisor"])` |
| PUT | `/promotions/{promo_id}` | Ubah promosi | `require_role(["Admin","Supervisor"])` |
| DELETE | `/promotions/{promo_id}` | Hapus promosi | `require_role(["Admin","Supervisor"])` |
| GET | `` | List/cari produk | `get_current_user` |
| GET | `/{product_id}` | Detail produk | `get_current_user` |
| POST | `` | Buat produk | `require_role(["Admin","Supervisor"])` |
| PUT | `/{product_id}` | Ubah produk | `require_role(["Admin","Supervisor"])` |
| DELETE | `/{product_id}` | Hapus produk | `require_role(["Admin"])` |
| POST | `/bulk-import` | Import massal Excel/CSV (upsert, auto kategori/satuan, stok awal via movement `PURCHASE_RECEIPT`) | `require_role(["Admin","Supervisor"])` |

---

### 8.5 Customer — `/api/customers` (`customer_router.py`)

> Helpers: `normalize_phone` (normalisasi nomor), `generate_customer_code` → `CUST-XXXX`.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `` | List pelanggan | `get_current_user` |
| GET | `/lookup/search` | Cari via telepon/barcode/kode | `get_current_user` |
| GET | `/{customer_id}` | Detail pelanggan | `get_current_user` |
| POST | `` | Buat pelanggan (poin/tier loyalitas) | `require_role(["Admin","Supervisor","Cashier"])` |
| PUT | `/{customer_id}` | Ubah pelanggan | `require_role(["Admin","Supervisor"])` |
| DELETE | `/{customer_id}` | Hapus pelanggan | `require_role(["Admin"])` |
| POST | `/{customer_id}/adjust-points` | Sesuaikan poin loyalitas | `require_role(["Admin","Supervisor"])` |

---

### 8.6 Inventory — `/api/inventory` (`inventory_router.py`)

> **Catatan:** endpoint opname / stock-card / balances memakai `get_current_user_optional` agar kompatibel dengan scanning offline/mobile KASIR. Endpoint finalize/cancel/recalculate tetap role-gated ketat.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| POST | `/opname/start` | Mulai sesi stock opname (KKSO) | `require_role(["Admin","Supervisor"])` |
| GET | `/opname/active` | Sesi opname aktif | `get_current_user_optional` |
| GET | `/opname/sessions` | List sesi opname | `get_current_user_optional` |
| GET | `/opname/{session_id}` | Detail sesi opname | `get_current_user_optional` |
| POST | `/opname/{session_id}/count` | Submit batch jumlah fisik | `get_current_user_optional` |
| POST | `/opname/{session_id}/add-item` | Tambah produk ke sesi opname | `get_current_user_optional` |
| POST | `/opname/{session_id}/lock-draft` | Kunci draft (melarang edit lanjut) | `get_current_user_optional` |
| POST | `/opname/{session_id}/revisions` | Submit revisi | `get_current_user_optional` |
| GET | `/opname/{session_id}/revisions` | List revisi | `get_current_user_optional` |
| GET | `/opname/{session_id}/reconciliation` | Laporan rekonsiliasi (sistem vs fisik) | `get_current_user_optional` |
| POST | `/opname/{session_id}/finalize` | Finalisasi sesi (posting penyesuaian stok) | `get_current_user_optional` |
| POST | `/opname/{session_id}/cancel` | Batalkan sesi | `require_role(["Admin","Supervisor"])` |
| POST | `/stock-opname` | Entri opname satu-kali sederhana | `require_role(["Admin","Supervisor"])` |
| GET | `/movements` | List stock movements | `get_current_user` |
| GET | `/low-stock-alerts` | Alert stok rendah / min-max | `get_current_user` |
| GET | `/mobile/opname` | Halaman HTML scanning opname mobile | `get_current_user` |
| GET | `/server-info` | Info server/jaringan | `get_current_user` |
| GET | `/stock-card` | Kartu stok (pergerakan per produk) | `get_current_user_optional` |
| GET | `/daily-balances` | Saldo stok harian | `get_current_user_optional` |
| GET | `/monthly-balances` | Saldo stok bulanan | `get_current_user_optional` |
| POST | `/recalculate` | Recalc self-healing ledger (`recalculate_and_heal_inventory_ledger`) | `require_role(["Admin","Supervisor"])` |

---

### 8.7 Procurement — `/api/procurement` (`procurement_router.py`)

> Memakai `retry_on_db_deadlock` untuk pembuatan order/receipt/return. `idempotency_key` untuk dedup pada GoodsReceipt & PurchaseReturn.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/suppliers` | List supplier | `get_current_user` |
| GET | `/suppliers/{supplier_id}` | Detail supplier | `get_current_user` |
| POST | `/suppliers` | Buat supplier | `require_role(["Admin","Supervisor","Warehouse"])` |
| PUT | `/suppliers/{supplier_id}` | Ubah supplier | `require_role(["Admin","Supervisor"])` |
| DELETE | `/suppliers/{supplier_id}` | Hapus supplier | `require_role(["Admin"])` |
| GET | `/requests` | List PR (purchase request) | `require_role(["Admin","Supervisor","Warehouse"])` |
| POST | `/requests` | Buat PR | `require_role(["Admin","Supervisor","Warehouse","Cashier"])` |
| PUT | `/requests/{request_id}/approve` | Approve PR → PO | `require_role(["Admin","Supervisor"])` |
| GET | `/orders` | List PO (purchase order) | `require_role(["Admin","Supervisor","Warehouse"])` |
| POST | `/orders` | Buat PO | `require_role(["Admin","Supervisor","Warehouse"])` |
| GET | `/receipts` | List goods receipts (BPB) | `require_role(["Admin","Supervisor","Warehouse"])` |
| POST | `/receipts` | Buat goods receipt (idempoten via `idempotency_key`) | `require_role(["Admin","Supervisor","Warehouse"])` |
| GET | `/returns` | List purchase returns | `require_role(["Admin","Supervisor","Warehouse"])` |
| POST | `/returns` | Buat purchase return (idempoten via `idempotency_key`) | `require_role(["Admin","Supervisor","Warehouse"])` |

---

### 8.8 Shift — `/api/shifts` (`shift_router.py`)

> **Formula Rekonsiliasi Kas Laci Kasir:**
> $$\text{Expected Cash} = \text{Initial Float} + \text{Cash Sales} + \text{Float Adds} + \text{Other Incomes} - \text{Expenses} - \text{Cash Drops}$$
> **Penomoran Bukti Kas Otomatis:**
> - Kas Keluar (Beban Operasional): `KK-YYYYMMDD-XXXX`
> - Kas Masuk (Penerimaan Non-POS): `KM-YYYYMMDD-XXXX`
> - Setor Brankas: `CD-YYYYMMDD-XXXX`
> - Tambah Modal: `FA-YYYYMMDD-XXXX`

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/active` | Shift kasir aktif user + breakdown arus kas & ekspektasi laci berjalan | `get_current_user` |
| POST | `/open` | Buka shift (Level-0 store lock `with_for_update`, cek lockout EOD) | `get_current_user` |
| POST | `/cash-movement` | Catat `EXPENSE` / `OTHER_INCOME` / `CASH_DROP` / `FLOAT_ADD` + auto voucher | `get_current_user` |
| GET | `/cash-movements/categories` | List preset kategori beban operasional & pendapatan non-POS | `get_current_user` |
| GET | `/{shift_id}/cash-movements` | Log riwayat mutasi kas per sesi shift kasir | `get_current_user` |
| GET | `/cash-movements/history` | Riwayat mutasi kas seluruh toko (filter date range & tipe) | `require_role(["Admin","Supervisor"])` |
| POST | `/close` | Tutup shift + generate X-Report terpadu (rekonsiliasi fisik vs target kas) | `get_current_user` |
| GET | `/{shift_id}/x-report` | Detail X-Report shift (lengkap dengan mutasi kas) | `get_current_user` |
| GET | `` | List riwayat shift kasir toko | `require_role(["Admin","Supervisor","Cashier"])` |

---

### 8.9 POS — `/api/pos` (`pos_router.py`)

> Checkout & return memakai `idempotency_key` dedup. Snapshot promo di-cache dengan TTL 30 detik.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/scan` | Scan produk via barcode/kode | `require_role(["Admin","Supervisor","Cashier"])` |
| POST | `/checkout` | Proses penjualan POS (resolve promo, decrement stok, loyalitas, idempoten) | `get_current_user` |
| GET | `/transactions` | List transaksi POS | `require_role(["Admin","Supervisor","Cashier"])` |
| GET | `/transactions/{transaction_no}` | Detail transaksi/struk | `require_role(["Admin","Supervisor","Cashier"])` |
| POST | `/return` | Proses retur/refund penjualan (idempoten) | `require_role(["Admin","Supervisor","Cashier"])` |
| GET | `/returns` | List retur penjualan | `require_role(["Admin","Supervisor","Cashier"])` |

---

### 8.10 EOD — `/api/eod` (`eod_router.py`)

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| POST | `/close-day` | Tutup hari (Z-report, Level-0 store lock `with_for_update`, kunci mutasi lanjutan) | `require_role(["Admin","Supervisor"])` |
| GET | `/history` | List daily closings | `require_role(["Admin","Supervisor"])` |
| GET | `/{closing_no}` | Detail daily closing (Z-report) | `require_role(["Admin","Supervisor"])` |
| POST | `/close-month` | Tutup akhir bulan (EOM report) | `require_role(["Admin","Supervisor"])` |
| GET | `/monthly/history` | List monthly closings | `require_role(["Admin","Supervisor"])` |
| GET | `/monthly-report/{closing_no}` | Detail monthly closing report | `require_role(["Admin","Supervisor"])` |

---

### 8.11 Dashboard — `/api/dashboard` (`dashboard_router.py`)

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/summary` | Ringkasan penjualan/retur hari ini, split metode bayar, KPI (aggregasi SQL sisi server) | `get_current_user` |

---

### 8.12 Sync — `/api/sync` (`sync_router.py`)

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/status` | Konektifitas MySQL, ukuran file SQLite, jumlah offline tx pending | `get_current_user` |
| POST | `/mirror-to-sqlite` | Pemicu `sync_mysql_to_sqlite_mirror` (mirror master data) | `get_current_user` |
| POST | `/upload-offline-trxs` | Pemicu `sync_offline_trxs_to_mysql` (upload inkremental) | `get_current_user` |

---

### 8.13 Settings — `/api/settings` (`settings_router.py`)

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| POST | `/factory-reset` | Reset pabrik (khusus admin): purge data transaksi/operasional + restore role/user/store/profile/seed default (perlu verifikasi ulang password admin) | `require_role(["Admin"])` |

---

### 8.14 Accounting — `/api/accounting` (`accounting_router.py`)

> List AP/AR memakai envelope pagination `PaginatedAccountsPayableOut` / `PaginatedAccountsReceivableOut` (`{total_count, page, limit, total_pages, items}`) atau `List[...]` polos ketika tanpa param pagination.

| Method | Path | Fungsi | Autentikasi |
|---|---|---|---|
| GET | `/payables` | List AP (paginated/list, filter overdue/status) | `get_current_user` |
| GET | `/payables/{payable_id}` | Detail AP + cicilan | `get_current_user` |
| POST | `/payables/{payable_id}/installments` | Catat pembayaran cicilan AP | `require_role(["Admin","Supervisor","Warehouse","Cashier"])` |
| GET | `/receivables` | List AR (paginated/list, filter) | `get_current_user` |
| GET | `/receivables/{receivable_id}` | Detail AR + cicilan | `get_current_user` |
| POST | `/receivables/{receivable_id}/installments` | Catat pembayaran cicilan AR | `require_role(["Admin","Supervisor","Warehouse","Cashier"])` |
| GET | `/summary` | Ringkasan AP/AR (total, overdue, jumlah) | `get_current_user` |

---

## 9. Service Utama

### 9.1 `app/services/inventory_ledger_service.py`

Service inti untuk ledger inventori — merekonsiliasi pergerakan stok dengan snapshot.

| Fungsi | Peran | Penguncian |
|---|---|---|
| `record_stock_movement(...)` | Mencatat stock movement + menerapkan ke `ProductStock` | **Canonical lock ordering (INV-004)**: sort `[from_store_id, to_store_id]` ascending & pre-lock tiap baris store (`with_for_update().first()`), lalu lock baris stok dalam urutan kanonik untuk mencegah deadlock AB-BA pada transfer multi-store |
| `generate_daily_stock_snapshot(db, store_id, closing_date)` | Bangun snapshot harian (`DailyStockBalance`), `is_locked` saat close | — |
| `generate_monthly_stock_snapshot(...)` | Bangun snapshot bulanan (`MonthlyStockBalance`) | — |
| `recalculate_and_heal_inventory_ledger(db, store_id, start_from_date)` | Recalc self-healing: hitung ulang movement + saldo, tandai locked | `with_for_update()` sesuai kebutuhan |
| `get_stock_card_report(...)` | Kartu stok (in/out/saldo akhir per produk/periode) | — |

**Prinsip penguncian:** pessimistic row locks via SQLAlchemy `with_for_update()`, dengan **urutan pengambilan kunci deterministik (canonical/sorted)** untuk menghindari deadlock — terutama penting untuk transfer stok lintas toko (INV-004).

### 9.2 `app/sync_service.py`

Menangani dua arah sinkronisasi dual-engine.

| Fungsi | Peran |
|---|---|
| `get_sync_status()` | Laporan status: `current_engine` (sqlite/mysql), `is_offline_mode`, `mysql_connected`, `sqlite_exists`, `sqlite_size_kb`, `last_sync_time`, `status`, `pending_offline_trxs` (jumlah `transactions WHERE is_synced=0` di SQLite), `tables_summary` |
| `sync_mysql_to_sqlite_mirror(mysql_session=None)` | Mirror **master data** MySQL → SQLite (full-replace per tabel, dijalankan di background thread saat startup server). Jamin skema via `Base.metadata.create_all` + `ensure_sqlite_schema_migrations` (ALTER TABLE kolom hilang). Master tables sinkron dalam urutan dependensi: `roles, warehouses_stores, racks_shelves, categories, units, suppliers, users, customers, products, product_stocks, promotions, price_tag_queues`. Tiap tabel: hapus semua baris SQLite → `bulk_insert_mappings` (**konsistensi 100% / full replace**). Tulis `sync_metadata.json`. Catatan: `daily_stock_balances` sengaja tidak disertakan karena berstatus tabel ledger analitis historis jutaan baris, bukan master lookup kasir offline. |

| `sync_offline_trxs_to_mysql()` | Upload **inkremental** SQLite → MySQL untuk baris `is_synced == False`: (1) Customer baru (dedup `phone`/`code`), (2) ShiftLog offline (dedup `shift_number`), (3) Transactions offline (dedup `transaction_no`) + cascade `TransactionDetails`. Memakai flag `is_synced` sebagai marker dedup; commit ke kedua DB. |

**Helper engine:** `get_sqlite_engine()`, `get_mysql_engine()`, `get_last_sync_info()`, `save_last_sync_info(info_dict)`, `ensure_sqlite_schema_migrations(sqlite_engine)`.

### 9.3 Flag sinkronisasi & kolom idempotensi (di `app/models.py`)

Kolom **`is_synced`** (Boolean, default `True`, indexed) menandai offline-sync:

| Tabel |
|---|
| `Customer` |
| `ShiftLog` |
| `CashMovement` |
| `Transaction` |
| `DailyClosing` |

(Migrasi lama di `database.py` backfill `customers, shift_logs, cash_movements, transactions, daily_closings` dengan kolom `is_synced`.)

---

## 10. Konvensi Cross-Cutting yang Perlu Diketahui Developer

1. **Auth — tiga pola:** `get_current_user` (sembarang login), `get_current_user_optional` (baca anonim-tolerant, dipakai opname inventori), `require_role([...])` (gating exact-match role, `"Admin"` bypass universal). Jangan keliru memakai `require_role` untuk endpoint yang butuh toleransi anonim/offline.
2. **Idempotensi:** endpoint tulis yang dapat di-retry (POS checkout/return, goods receipt, purchase return) menerima `idempotency_key`; pada konflik unique, kembalikan record yang sudah ada, bukan error.
3. **Konkurensi/penguncian:**
   - **Level-0 global store lock** — `with_for_update()` pada `WarehouseStore` untuk close EOD & buka shift (mengunci mutasi store saat penutupan).
   - **Canonical lock ordering (INV-004)** — transfer stok multi-store mengunci store dalam urutan terurut untuk mencegah deadlock AB-BA.
   - **`retry_on_db_deadlock`** — dipakai pada pembuatan order/receipt/return untuk menangani deadlock DB.
4. **Route ordering:** subroute statis WAJIB dideklarasikan sebelum route dinamis `/{id}` / `/{store_id}` (ada komentar eksplisit di `store_router.py`, `product_router.py` untuk units/price-tags/promotions).
5. **Gaya dokumentasi/pesan:** semua pesan respons & error memakai bahasa Indonesia (user-facing).
6. **Error:** selalu lewat exception handler global — jangan kembalikan error struktural ad-hoc di luar envelope.

---

## 11. Snippet Referensi

### 11.1 Contoh endpoint dengan `require_role`

```python
from fastapi import APIRouter, Depends
from app.auth import get_current_user, require_role
from app.database import get_db

router = APIRouter(prefix="/api/example", tags=["Example"])

@router.get("", summary="Contoh endpoint role-gated")
def example_list(db: Session = Depends(get_db),
                 current_user: User = Depends(require_role(["Admin", "Supervisor"]))):
    return {...}
```

### 11.2 Contoh endpoint anonim-tolerant (offline/mobile)

```python
@router.get("/records", summary="Bisa diakses anonim/offline")
def records(db: Session = Depends(get_db),
            current_user: Optional[User] = Depends(get_current_user_optional)):
    # current_user mungkin None; tetap boleh baca
    ...
```

### 11.3 Memakai `idempotency_key`

```python
class POSCheckoutSchema(BaseModel):
    idempotency_key: str
    ...

@router.post("/checkout")
def checkout(payload: POSCheckoutSchema, db: Session = Depends(get_db), ...):
    existing = db.query(Transaction).filter(
        Transaction.idempotency_key == payload.idempotency_key
    ).first()
    if existing:
        return existing  # retry aman
    ...
```

---

## 12. Checklist Developer (Sebelum Commit)

- [ ] Endpoint baru terdaftar di router yang benar dengan prefix yang sesuai (lihat §8).
- [ ] Subroute statis dideklarasikan sebelum route dinamis `/{id}`.
- [ ] Auth dipilih dengan benar: `get_current_user` (wajib login) vs `get_current_user_optional` (anonim/offline) vs `require_role` (role-gated).
- [ ] Endpoint tulis idempoten menerima & meng-handle `idempotency_key`.
- [ ] Operasi yang menyentuh stok multi-store memakai `record_stock_movement` (pegangan canonical lock).
- [ ] Pesan error & respons user-facing berbahasa Indonesia; error dilempar berupa `HTTPException` (dibungkus otomatis).
- [ ] Skema baru ditambahkan via `ensure_schema_migrations` (ALTER TABLE) untuk DB yang sudah ada.

---

## 13. Roadmap & Catatan

- **ERP/keuangan:** `accounting_router` sudah menyediakan AP/AR & cicilan; perluasan ke jurnal akuntansi penuh dapat dilekatkan pada snapshot EOD.
- **Sinkronisasi:** saat ini mirror master data *full-replace* + upload inkremental berbasis `is_synced`; dapat ditingkatkan ke sinkronisasi delta/CDC untuk master data berukuran besar.
- **Pagination generik:** envelope `{total_count,page,limit,total_pages,items}` baru dipakai AP/AR; dapat diseragamkan lintas modul.
- **Keamanan:** penegakan `SECRET_KEY` fail-fast sudah ada; pastikan nilai default lama tidak dipakai pada mode non-DEBUG.
