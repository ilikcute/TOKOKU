# 📊 PLAN — Backoffice Laporan Keuangan (Financial Statements)

**Rencana Implementasi Fitur Akuntansi & Laporan Keuangan TOKOKU**

| | |
|---|---|
| **Fitur** | CoA, Jurnal Umum (GL), Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, Catatan Atas Laporan Keuangan |
| **Tanggal** | 2026-10-01 |
| **Status** | 📝 RENCANA (belum diimplementasikan) |
| **Tipe** | Greenfield (tidak ada F-row PRD sebelumnya; hanya catatan roadmap `docs/BACKEND.md:597`) |
| **Dokumen terkait** | [`PRD.md`](PRD.md) · [`BACKEND.md`](BACKEND.md) · [`ERD.md`](ERD.md) · [`FRONTEND.md`](FRONTEND.md) · [`WORKFLOW.md`](WORKFLOW.md) . [`ISTILAHAKUNTANSI.md`](ISTILAHAKUNTANSI.md) |

---

## 1. Ringkasan & Pertanyaan Awal

### 1.1 Pertanyaan yang memicu plan ini

> *"Apakah setiap selesai End Day nanti akan terbentuk satu file berisi jurnalan atas transaksi yang terjadi dalam satu hari atau seperti apa?"*

### 1.2 Jawaban (keputusan desain)

**Ya, secara konsep — berbentuk  file lepas, dan juga sebagai  *batch jurnal di database*:**

1. Setiap **Tutup Hari (EOD)**, sistem otomatis membuat **satu batch "Jurnal Harian"** di tabel `journal_entries` + `journal_lines`, terkait `daily_closings.id` (`daily_closing_id`), berisi jurnal **agregat** hari itu:
   - Penjualan per metode bayar (Kas/QRIS/Debit/Kredit) → Debit akun kas/bank/piutang kartu, Credit Penjualan.
   - HPP → Debit HPP, Credit Persediaan (dari biaya tersimpan *moving average*).
   - Beban shift, pendapatan lain, selisih kas.
2. Setiap batch dijamin **seimbang** (`SUM(debit) = SUM(kredit)`) dan **idempoten** (unique key anti-dobel; retry/gagal tidak menggandakan jurnal).
3. **File fisik (XLSX)** hanya terbentuk saat user menekan tombol **Ekspor Jurnal Harian** — untuk arsip/audit.
4. **Laporan keuangan tidak membaca file** — mereka membaca GL (buku besar umum) yang sudah terakumulasi dari semua batch EOD + jurnal real-time.

**Jadi: EOD = "pembukuan harian otomatis", bukan sekadar Z-Report.**

### 1.3 Keputusan Desain (hasil konfirmasi pemilik fitur)

| # | Aspek | Keputusan |
|---|---|---|
| 1 | Pendekatan laporan | **Hybrid: GL (jurnal umum) + snapshot EOD** |
| 2 | Waktu posting jurnal | **Hybrid** — penjualan POS dibatch saat EOD; pembelian/AP/AR/kas/opname real-time |
| 3 | Scope fase 1 | **Semua 5 laporan sekaligus** (Neraca, Laba Rugi, Ekuitas, Arus Kas, Catatan) |
| 4 | Sumber modal/ekuitas | **Input saldo awal manual** di backoffice |
| 5 | Metode HPP/persediaan | **Perbaiki costing dulu → Moving Average** (bukan `buy_price` saat ini) |
| 6 | Output laporan | **Layar + ekspor XLSX + cetak/PDF** (tanpa library PDF baru → pola HTML `window.print()`) |

---

## 2. Kondisi Eksisting (Temuan Riset — Code as Source of Truth)

### 2.1 Yang sudah ada & bisa ditumpuk

| Komponen | Lokasi | Relevansi |
|---|---|---|
| EOD `close-day` (Z-Report) | `app/routers/eod_router.py:66` | Membuat `daily_closings`, mengunci hari, mengaitkan transaksi via `daily_closing_id` (`app/models.py:597`) — **titik lampiran batch jurnal harian** |
| EOM `close-month` | `app/routers/eod_router.py:505` | Membuat `monthly_closings`; valuasi persediaan `total_inventory_cost_value` (`eod_router.py:577-607`) — **titik jurnal penutupan** |
| Snapshot stok harian/bulanan | `app/services/inventory_ledger_service.py:129,368` | `daily_stock_balances` / `monthly_stock_balances` sudah punya kolom valuasi (`buy_price`, `total_cost_value`) |
| AP/AR + cicilan | `app/routers/accounting_router.py` (prefix `/api/accounting`) | Sudah ada accounting module — **CoA/jurnal bisa melekat di sini** |
| Roadmap | `docs/BACKEND.md:597` | *"perluasan ke jurnal akuntansi penuh dapat dilekatkan pada snapshot EOD"* — plan ini adalah konkretisasi roadmap tersebut |

### 2.2 Keterbatasan yang harus diselesaikan lebih dulu

| # | Masalah | Bukti (file:baris) | Dampak ke Laporan Keuangan |
|---|---|---|---|
| 1 | **HPP tidak historis** — COGS dihitung `qty × Product.buy_price` (harga saat ini) | `pos_router.py:926,1199,1230,1273`; `inventory_ledger_service.py:256,428,757` | Laba Rugi & Neraca tidak kredibel |
| 2 | **Tidak ada kolom biaya di pipeline transaksi** — `transaction_details`, `stock_movements`, `product_stocks` hanya berisi qty | `app/models.py:626-643,327-348,310-325` | Tidak ada jejak HPP per transaksi |
| 3 | **`record_stock_movement()` tidak pernah dipanggil** — 9 titik penulis stok inline | `inventory_ledger_service.py:17` (definisi, 0 caller) | Tidak ada choke point tunggal untuk hook biaya |
| 4 | **`Product.buy_price` ditimpa GR/CRUD/import** = "harga beli terakhir", bukan rata-rata | `procurement_router.py:905-907`; `product_router.py:1396-1397,1546` | Valuasi snapshot retroaktif salah |
| 5 | **Snapshot memakai harga saat ini** — regenerasi menimpa hari-hari lampau dengan harga hari ini | `inventory_ledger_service.py:256,428` | Riwayat valuasi tidak konsisten |
| 6 | **Tidak ada data modal/ekuitas** | Tabel `customers/suppliers/...` tidak punya entitas modal | Perubahan Ekuitas must input manual |
| 7 | **Sync master `Product` + `ProductStock` full-replace** (wipe & reinsert semua kolom) | `app/sync_service.py:172-185,188-209` | **Kolom biaya baru di `products`/`product_stocks` akan ikut ter-sync → harus tabel baru terpisah** |
| 8 | Docs mengklaim Moving Average, kode tidak | `docs/USER_MANUAL.md:521` vs kode | Mismatch dokumentasi → benahi bersama M1 |

### 2.3 Batasan pola yang harus diikuti

- **Tidak ada library PDF** (`requirements.txt`: hanya `openpyxl` untuk XLSX) → cetak/PDF memakai pola **HTML `@page` + `window.print()`** yang sudah ada (`desktop/thermal_printer.py:960-1026`, fallback `webbrowser.open`).
- **Tidak ada permission-key check di backend** — hanya `require_role(["Admin","Supervisor"])` (`app/auth.py:76-88`); permission key (`report_financial` dkk.) di-enforce client-side (`main_window.py:621-688`).
- **Invarian test registry** (`tests/test_feature_registry_single_source_of_truth.py`): `len(MENU_CASCADES) == 11`, `SIDEBAR_ORDER == SIDEBAR_RULES == 12`, `len(FEATURE_REGISTRY) >= 50` → **tambah item ke cascade yang ada, jangan tambah cascade/sidebar baru**.

---

## 3. Arsitektur Target

```
                         ┌────────────────────────────────────────────┐
                         │         SUMBER KEJADIAN (Sumber Data)      │
                         └────────────────────────────────────────────┘
   POS Checkout        GR/PB            Bayar AP/AR        Opname       Kas/Expense
       │                 │                  │                │              │
       │ (unit_cost      │ (re-average      │ (real-time)    │ (surplus/    │ (real-time)
       │  disimpan)      │  moving avg)     │                │  defisit)    │
       ▼                 ▼                  ▼                ▼              ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│  M1: MOVING AVERAGE ENGINE  —  product_avg_costs (toko×produk) + unit_cost        │
└──────────────────────────────────────────────────────────────────────────────────┘
       │                                    │
       │  ┌──────────── EOD ─────────────┐  │  real-time
       ▼  ▼                              ▼  ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│  M2: GENERAL LEDGER                                                              │
│  accounts (CoA) ← journal_entries (batch EOD + jurnal real-time + manual)         │
│                   └ journal_lines (Debit=Kredit, unique anti-dobel)              │
│  EOM: jurnal penutupan (Pendapatan/Beban → Ikhtisar LR → Laba Ditahan)            │
└──────────────────────────────────────────────────────────────────────────────────┘
       │
       ▼  (baca saja, tanpa kalkulasi sumber ulang)
┌──────────────────────────────────────────────────────────────────────────────────┐
│  M3: LAPORAN (read-only query atas GL)                                           │
│  Trial Balance → Neraca · Laba Rugi · Perubahan Ekuitas · Arus Kas · Catatan     │
└──────────────────────────────────────────────────────────────────────────────────┘
       │
       ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│  M4: FRONTEND DESKTOP                                                            │
│  Layar 5 laporan + CoA + Jurnal + Saldo Awal  →  Ekspor XLSX  →  Cetak/PDF(HTML) │
└──────────────────────────────────────────────────────────────────────────────────┘
```

**Prinsip:**
1. **Satu-satunya sumber laporan keuangan = GL.** Laporan tidak pernah membaca `transactions`/`cash_movements` langsung (kecuali untuk Catatan yang butuh rincian pendukung).
2. **Posting hybrid**: kejadian non-POS diposting real-time; penjualan POS dibatch atomik saat EOD (sejalan model penguncian hari yang sudah ada).
3. **Biaya disimpan saat kejadian** (`unit_cost`), tidak dihitung ulang saat dibaca.
4. **Idempoten**: batch EOD & jurnal real-time punya unique key `(source_type, source_ref)` — aman terhadap retry.

---

## 4. Milestone 1 — Moving Average Costing (Fundasi)

> **Kenapa duluan:** Laba Rugi & Neraca bergantung HPP akurat. Tanpa M1, M2–M4 memposting angka yang salah.

### 4.1 Skema Database Baru

```sql
-- T1: Rata-rata bergerak per toko × produk (TIDAK dimasukkan ke master_models sync!)
CREATE TABLE product_avg_costs (
    id            INT PRIMARY KEY AUTO_INCREMENT,
    store_id      INT NOT NULL,            -- FK warehouses_stores.id
    product_id    INT NOT NULL,            -- FK products.id
    qty_on_hand   INT NOT NULL DEFAULT 0,  -- konsisten dengan total qty product_stocks per toko
    avg_cost      DECIMAL(15,4) NOT NULL DEFAULT 0.0000,
    total_value   DECIMAL(15,2) NOT NULL DEFAULT 0.00,
    updated_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_store_product (store_id, product_id)
);

-- T2: biaya per baris penjualan (snapshot saat kejadian)
ALTER TABLE transaction_details ADD COLUMN unit_cost DECIMAL(15,4) NOT NULL DEFAULT 0.0000;
ALTER TABLE transaction_details ADD COLUMN line_cost  DECIMAL(15,2) NOT NULL DEFAULT 0.00;  -- qty × unit_cost

-- T3: biaya per mutasi stok (untuk rebuild riwayat & audit)
ALTER TABLE stock_movements ADD COLUMN unit_cost DECIMAL(15,4) NOT NULL DEFAULT 0.0000;
```

> **Migrasi**: `MigrationStep("MIG-098..")` di `app/migrations.py:150-267` (runner dipanggil `app/database.py:82-88`). SQLite mirror otomatis via `ensure_sqlite_schema_migrations` (`app/sync_service.py:103-138`).
> **Sync guard**: `product_avg_costs` **tidak** ditambahkan ke `master_models` (`app/sync_service.py:172-185`) agar tidak ter-wipe oleh mirror.

### 4.2 Rumus Moving Average

```
MASUK (GR/pembelian, retur jual, surplus opname, stok awal):
  new_qty    = qty + Δ
  new_value  = total_value + (Δ × unit_price_inbound)
  avg_cost   = new_value / new_qty            (jika new_qty > 0; Δ×price=0 jika bootstrap)

KELUAR (penjualan, retur beli, defisit opname):
  unit_cost  = avg_cost                      ← di-SNAPSHOT ke baris transaksi/mutasi
  new_qty    = qty − Δ
  new_value  = avg_cost × new_qty            (avg_cost tidak berubah)
```

**Kebijakan fallback bila `qty=0` saat masuk**: `avg_cost = unit_price_inbound` (harga pembelian terakhir).

### 4.3 Daftar Titik Hook (Wajib Disentuh)

| # | Kejadian | File & Baris (anchor) | Aksi |
|---|---|---|---|
| 1 | **GR/PB masuk** (re-average) | `app/routers/procurement_router.py:905-920` | Setelah `prod.buy_price = b_price`, panggil service `receive_cost(store, product, qty, price)` |
| 2 | **Penjualan** (konsumsi @avg) | `app/routers/pos_router.py:527-535` (insert detail), `:563` (decrement stok) | Ambil `avg_cost` sekali per produk → tulis `unit_cost`/`line_cost` di `TransactionDetail` |
| 3 | **Retur jual** (masuk kembali @avg saat ini) | `app/routers/pos_router.py:1598-1625` | `receive_cost` dengan `avg_cost` terkini (bukan harga jual) |
| 4 | **Retur beli** (keluar @avg) | `app/routers/procurement_router.py:1229-1263` | `relieve_cost` @avg; `Product.buy_price` TIDAK diubah |
| 5 | **Opname finalize** (surplus/defisit) | `app/routers/inventory_router.py:883-947` | `diff_amount = diff_qty × avg_cost`; surplus → `receive_cost`, defisit → `relieve_cost` |
| 6 | **Opname legacy single-item** | `app/routers/inventory_router.py:1014-1038` | Sama seperti #5 |
| 7 | **Stok awal produk** (bootstrap) | `app/routers/product_router.py:1295-1336` | `avg_cost = Product.buy_price` saat create |
| 8 | **Bulk import** | `app/routers/product_router.py:1574-1591` | Bootstrap @`buy_price` |
| 9 | **Floor-price promo (HPP guard)** | `app/routers/pos_router.py:197,248-251` | Baca dari `avg_cost`, bukan `Product.buy_price` |

### 4.4 Pengalihan Semua Pembaca COGS/Valuasi

| Lokasi | Perubahan |
|---|---|
| `pos_router.py:926,935,953,1194,1199,1230,1273,1298,1316,1434` | `SUM(td.qty × buy_price)` → `SUM(td.line_cost)` (kolom tersimpan) |
| `desktop/views/report_sales_view.py:972,1064-1093,1149` | HPP dari field `line_cost` baru dari API |
| `inventory_ledger_service.py:256,282,323,346` (snapshot harian) | `buy_p = Product.buy_price` → baca `product_avg_costs.avg_cost` |
| `inventory_ledger_service.py:428,452,493,519` (snapshot bulanan) | Sama |
| `inventory_ledger_service.py:748,757` (kartu stok) | `total_cost_value = closing_qty × avg_cost` |
| `inventory_router.py:119-120,419-420,515,692,883` (opname cost preview) | Baca `avg_cost` |
| `eod_router.py:577-607` (valuasi EOM) | Tidak berubah struktur — angkanya kini berasal dari snapshot yang benar |

### 4.5 Rebuild & Bootstrap

- **Bootstrap migrasi**: saat MIG pertama kali jalan → semua baris `product_avg_costs` diisi `avg_cost = products.buy_price` × stok saat ini (satu kali, untuk data legacy).
- **Rebuild riwayat**: perluas `recalculate_and_heal_inventory_ledger` (`inventory_ledger_service.py:542-614`) + endpoint `POST /api/inventory/recalculate` (`inventory_router.py:1422`) untuk me-replay `stock_movements` + `goods_receipt_details` (harga per GR bisa dipulihkan via `reference_no = receipt_no`) → membangun ulang `product_avg_costs` dan snapshot valuasi.
  - **Catatan**: rekonsiliasi fisik (qty) tetap menang; valuasi mengikuti hasil replay.

### 4.6 File yang Diubah (M1)

| File | Aksi |
|---|---|
| `app/models.py` | Tambah model `ProductAvgCost`; kolom `unit_cost`/`line_cost` di `TransactionDetail`; `unit_cost` di `StockMovement` |
| `app/services/moving_average_service.py` | **BARU** — `receive_cost()`, `relieve_cost()`, `get_avg_cost()`, `bootstrap_costs()` |
| `app/migrations.py` | `MigrationStep` baru (tabel + kolom + bootstrap) |
| `app/routers/procurement_router.py` | Hook #1, #4 |
| `app/routers/pos_router.py` | Hook #2, #3, #9 + pengalihan baca COGS |
| `app/routers/inventory_router.py` | Hook #5, #6 + baca opname cost |
| `app/routers/product_router.py` | Hook #7, #8 |
| `app/services/inventory_ledger_service.py` | Perbaiki valuasi snapshot (#4.4) + rebuild |
| `desktop/views/report_sales_view.py` | Sumber HPP → `line_cost` |
| `tests/test_moving_average_costing.py` | **BARU** — lihat §8 |

---

## 5. Milestone 2 — CoA & Jurnal Umum (General Ledger)

### 5.1 Skema Database Baru

```sql
-- T4: Chart of Accounts
CREATE TABLE accounts (
    id            INT PRIMARY KEY AUTO_INCREMENT,
    code          VARCHAR(20) NOT NULL UNIQUE,     -- "1101", "4101", dst.
    name          VARCHAR(120) NOT NULL,           -- "Kas Tunai", "Penjualan Barang"
    account_type  ENUM('ASET','KEWAJIBAN','EKUITAS','PENDAPATAN','BEBAN') NOT NULL,
    normal_balance ENUM('DEBIT','KREDIT') NOT NULL,
    report_group  VARCHAR(60) NOT NULL,            -- grup baris di laporan, mis. "Kas & Setara Kas"
    is_active     TINYINT(1) NOT NULL DEFAULT 1,
    is_system     TINYINT(1) NOT NULL DEFAULT 1,   -- CoA bawaan tidak bisa dihapus
    parent_code   VARCHAR(20) NULL,                -- opsional untuk header sub-jenis
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- T5: Header jurnal (satu baris = satu batch/kejadian)
CREATE TABLE journal_entries (
    id                INT PRIMARY KEY AUTO_INCREMENT,
    entry_no          VARCHAR(40) NOT NULL UNIQUE,   -- "JE-<STORE>-<YYYYMMDD>-<seq>" / "JE-<STORE>-ADJ-<seq>"
    store_id          INT NOT NULL,                  -- FK warehouses_stores
    entry_date        DATE NOT NULL,
    period_year       INT NOT NULL,
    period_month      INT NOT NULL,
    source_type       ENUM('EOD_SALES','PURCHASE_RECEIPT','PURCHASE_RETURN','SALES_RETURN',
                           'AP_PAYMENT','AR_PAYMENT','CASH_MOVEMENT','STOCK_OPNAME',
                           'OPENING_BALANCE','MANUAL_ADJUSTMENT','EOM_CLOSING') NOT NULL,
    source_ref        VARCHAR(60) NOT NULL,          -- closing_no / receipt_no / payment_no / "EOD-<store>-<date>"
    daily_closing_id  INT NULL,                      -- FK daily_closings (batch EOD)
    description       VARCHAR(255) NOT NULL,
    total_debit       DECIMAL(15,2) NOT NULL,
    total_credit      DECIMAL(15,2) NOT NULL,
    status            ENUM('POSTED','REVERSED') NOT NULL DEFAULT 'POSTED',
    is_adjustment     TINYINT(1) NOT NULL DEFAULT 0,
    created_by        INT NOT NULL,                  -- FK users
    created_at        DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_source (store_id, source_type, source_ref),   -- ← IDEMPOTENSI
    INDEX idx_je_period (store_id, period_year, period_month),
    INDEX idx_je_date (store_id, entry_date)
);

-- T6: Baris jurnal
CREATE TABLE journal_lines (
    id                INT PRIMARY KEY AUTO_INCREMENT,
    journal_entry_id  INT NOT NULL,                  -- FK journal_entries (ON DELETE CASCADE)
    account_id        INT NOT NULL,                  -- FK accounts
    store_id          INT NOT NULL,                  -- disimpan untuk query cepat per toko
    debit             DECIMAL(15,2) NOT NULL DEFAULT 0.00,
    credit            DECIMAL(15,2) NOT NULL DEFAULT 0.00,
    description       VARCHAR(255) NULL,
    INDEX idx_jl_entry (journal_entry_id),
    INDEX idx_jl_account (account_id, store_id)
);
```

**Integritas (divalidasi di service, bukan DB):**
- `total_debit = total_credit` per entry (dicek sebelum commit; mismatch → rollback).
- Baris tidak boleh `debit>0 AND credit>0`; minimal 2 baris per entry.
- `uq_source` mencegah double-posting (EOD yang sama diproses 2×, GR dengan idempotency_key sama, dsb.).

### 5.2 CoA Bawaan (Seed — grup ritel Indonesia)

| Kode | Nama | Tipe | Normal | report_group |
|---|---|---|---|---|
| 1101 | Kas Tunai | ASET | DEBIT | Kas & Setara Kas |
| 1102 | Bank | ASET | DEBIT | Kas & Setara Kas |
| 1103 | Settlement QRIS | ASET | DEBIT | Kas & Setara Kas |
| 1104 | Piutang Kartu Debit/Kredit | ASET | DEBIT | Piutang Usaha |
| 1201 | Piutang Usaha (Pelanggan Tempo) | ASET | DEBIT | Piutang Usaha |
| 1301 | Persediaan Barang Dagang | ASET | DEBIT | Persediaan |
| 1501 | Peralatan / Perlengkapan | ASET | DEBIT | Tetap |
| 2101 | Utang Usaha (Supplier) | KEWAJIBAN | KREDIT | Utang Usaha |
| 2102 | Utang Gaji & Penggajian | KEWAJIBAN | KREDIT | Utang Lancar Lain |
| 3101 | Modal Pemilik | EKUITAS | KREDIT | Modal |
| 3201 | Ikhtisar Laba Rugi | EKUITAS | KREDIT | Ikhtisar LR |
| 3301 | Laba Ditahan | EKUITAS | KREDIT | Laba Ditahan |
| 3401 | Prive Pemilik | EKUITAS | DEBIT | Prive |
| 4101 | Penjualan Barang | PENDAPATAN | KREDIT | Pendapatan Usaha |
| 4102 | Retur Penjualan | PENDAPATAN | DEBIT | Pendapatan Usaha (kontra) |
| 4103 | Diskon Penjualan | PENDAPATAN | DEBIT | Pendapatan Usaha (kontra) |
| 4201 | Pendapatan Lain-lain | PENDAPATAN | KREDIT | Pendapatan Lain |
| 5101 | Harga Pokok Penjualan (HPP) | BEBAN | DEBIT | HPP |
| 6101 | Beban Gaji | BEBAN | DEBIT | Beban Operasional |
| 6102 | Beban Sewa | BEBAN | DEBIT | Beban Operasional |
| 6103 | Beban Listrik & Air | BEBAN | DEBIT | Beban Operasional |
| 6104 | Beban Lain-lain | BEBAN | DEBIT | Beban Operasional |
| 6201 | Selisih Kas (Opname) | BEBAN | DEBIT | Beban Lain (kredit bila lebih) |

*(detail akun disesuaikan saat implementasi; semua akun `is_system=1`, Admin bisa menambah akun turunan sendiri.)*

### 5.3 Aturan Posting (Posting Rules)

#### A. Batch EOD — `source_type='EOD_SALES'` (dibuat dalam transaksi `close_the_day`)

Dari agregat yang **sudah dihitung untuk Z-Report** (`eod_router.py:165-200`) + rincian `TransactionDetail`:

| Baris | Debit | Kredit |
|---|---|---|
| Penjualan tunai | 1101 Kas Tunai | — |
| Penjualan QRIS | 1103 Settlement QRIS | — |
| Penjualan debit | 1104 Piutang Kartu | — |
| Penjualan kredit (tempo → AR) | 1201 Piutang Usaha | — |
| **Rekap penjualan** | — | 4101 Penjualan Barang *(bruto, sebelum retur/diskon yang diposting real-time)* |
| HPP hari ini | 5101 HPP | — |
| **Persediaan keluar** | — | 1301 Persediaan *(Σ line_cost)* |
| Beban shift (PAID_OUT/EXPENSE) | 6104 Beban Lain-lain | 1101 Kas |
| Pendapatan lain (OTHER_INCOME) | 1101 Kas | 4201 Pendapatan Lain |
| Float add / cash drop | 1101 ↔ 1102 (antar akun kas) | — |
| Selisih kas (discrepancy) | 6201 Selisih Kas *(kurang)* | 1101 Kas *(lebih)* |

**Integrasi di `close_the_day` (`eod_router.py:66-292`):**
1. Setelah `new_closing` dibuat & `flush()` (baris 229-230), panggil `journal_service.post_eod_batch(db, store_id, target_date, new_closing.id, current_user.id, <agregat>)`.
2. **Dalam transaksi yang sama** sebelum `db.commit()` baris 245 → atomik: *hari closed ⟺ jurnal ada*. Karena baris jurnal sedikit (±12 baris), biaya komputasi negligible.
3. Jika ternyata butuh isolasi: fallback best-effort setelah commit seperti stock snapshot (`eod_router.py:257-268`), **TETAPI** dengan status `journal_status` di `daily_closings` + endpoint retry — *keputusan implementasi: utamakan atomik*.

#### B. Real-time — Non-POS

| Kejadian | source_type / source_ref | Baris jurnal |
|---|---|---|
| GR/PB (tempo) | `PURCHASE_RECEIPT` / `receipt_no` | D: 1301 Persediaan · K: 2101 Utang Usaha |
| GR/PB (tunai) | sama | D: 1301 · K: 1101/1102 |
| Bayar AP (cicilan) | `AP_PAYMENT` / `installment_no` | D: 2101 · K: 1101/1102 |
| Penerimaan AR | `AR_PAYMENT` / `installment_no` | D: 1101/1102 · K: 1201 |
| Retur beli | `PURCHASE_RETURN` / `return_no` | D: 2101 · K: 1301 |
| Retur jual | `SALES_RETURN` / `return_no` | D: 4102 Retur Penjualan · K: 1101 *(kas)*; **HPP balik**: D: 1301 · K: 5101 |
| Kas keluar (expense/paid_out) | `CASH_MOVEMENT` / `movement_no` | D: 6104 · K: 1101 |
| Kas masuk (other income) | `CASH_MOVEMENT` / `movement_no` | D: 1101 · K: 4201 |
| Opname finalisasi | `STOCK_OPNAME` / `session_no` | D: 6201 *(defisit)* / K: 1301 — surplus: D: 1301 / K: 6201 |

> **Aturan anti-double**: kejadian yang **sudah** tercakup batch EOD (penjualan, expense shift, other income, discrepancy) **tidak** diposting real-time — hanya diposting via EOD. CashMovement `EXPENSE`/`PAID_OUT`/`OTHER_INCOME` diposting **saat EOD** (bukan real-time) karena sudah diagregasi di `daily_closings`. Kejadian non-shift (utang, piutang, pembelian, retur, opname) real-time.

#### C. Saldo Awal — `source_type='OPENING_BALANCE'`

Layar backoffice (input manual, keputusan #4):
- Satu entry per toko per tahun buku: baris Debit/Kredit per akun (Kas, Bank, Persediaan, Piutang, Peralatan, Utang, **Modal Pemilik 3101**).
- Validasi: Debit = Kredit; hanya boleh dibuat **sebelum** ada jurnal periode berjalan; bisa direvisi via `MANUAL_ADJUSTMENT` (tidak dihapus).

#### D. Jurnal Koreksi Manual — `source_type='MANUAL_ADJUSTMENT'`

- Input backoffice (Admin/Supervisor): pilih akun, debit/kredit, keterangan, tanggal.
- Ditandai `is_adjustment=1` → tampil di Catatan (Notes) sebagai "Jurnal Koreksi".

#### E. Jurnal Penutupan EOM — `source_type='EOM_CLOSING'`

Saat `close_month` (`eod_router.py:505`):
1. Validasi: semua hari dalam bulan sudah punya batch `EOD_SALES`.
2. Tutup pendapatan & beban → 3201 Ikhtisar Laba Rugi:
   - D: 4101 / K: 3201 (penjualan netto); D: 3201 / K: 5101, 6101-6104 (beban).
3. Ikhtisar → 3301 Laba Ditahan: D: 3201 / K: 3301 (laba) atau kebalikan (rugi).
4. Period dikunci (`monthly_closings.status = LOCKED` sudah ada) → jurnal periode tsb tidak boleh berubah (validasi di service: tolak post ke periode yang sudah `EOM_CLOSING`).

### 5.4 Service: `app/services/journal_service.py` (BARU)

```python
def post_entry(db, store_id, entry_date, source_type, source_ref, description,
               lines, created_by, daily_closing_id=None, is_adjustment=False) -> JournalEntry
    # - validasi Debit=Kredit, ≥2 baris, akun aktif
    # - cek periode belum terkunci (EOM_CLOSING)
    # - insert entry + lines; tangkap IntegrityError uq_source → return existing (idempoten)

def post_eod_batch(db, store_id, closing_date, daily_closing_id, user_id) -> JournalEntry
    # agregat dari Z-report + Σ TransactionDetail.line_cost → lines → post_entry(source_type='EOD_SALES')

def post_from_goods_receipt(db, receipt) / post_from_ap_payment(...) / ... (hooks real-time)
def post_opening_balance(db, store_id, year, lines, user_id)
def post_eom_closing(db, store_id, year, month, user_id)
def get_trial_balance(db, store_id, as_of_date) -> List[TrialBalanceRow]
def rebuild_entry_for_day(...)   # dipanggil retry bila batch EOD gagal (jika mode non-atomik)
```

### 5.5 File yang Diubah (M2)

| File | Aksi |
|---|---|
| `app/models.py` | Model `Account`, `JournalEntry`, `JournalLine` |
| `app/services/journal_service.py` | **BARU** — engine posting + validasi |
| `app/services/account_seed.py` | **BARU** — seed CoA bawaan (dipanggil saat migrasi/startup) |
| `app/migrations.py` | Migrasi tabel + insert CoA |
| `app/routers/eod_router.py` | Hook batch EOD di `close_the_day` (+ validasi jurnal lengkap di `close_month`, posting EOM) |
| `app/routers/procurement_router.py` | Hook PB, retur beli, bayar AP |
| `app/routers/pos_router.py` | Hook retur jual |
| `app/routers/shift_router.py` | (cek) hook cash movement non-shift — expense shift masuk batch EOD |
| `app/routers/inventory_router.py` | Hook opname |
| `app/routers/accounting_router.py` | Hook bayar AR (cicilan) |
| `tests/test_journal_posting.py` | **BARU** — lihat §8 |

---

## 6. Milestone 3 — Backend 5 Laporan Keuangan

### 6.1 Router Baru: `app/routers/financial_router.py`

Prefix `/api/financial`, tag `["Backoffice - Laporan Keuangan"]`, semua endpoint `Depends(require_role(["Admin","Supervisor"]))` + `Depends(get_db)`.

| Method | Path | Fungsi | Catatan |
|---|---|---|---|
| GET | `/coa` | Daftar akun (filter tipe/aktif) | |
| POST | `/coa` | Tambah akun non-sistem | Admin only |
| PUT | `/coa/{id}` | Edit akun non-sistem | |
| DELETE | `/coa/{id}` | Hapus (tolak `is_system` & akun terpakai) | |
| GET | `/journal` | List jurnal (filter tanggal, toko, source_type, search) | envelope pagination `{total_count,page,limit,total_pages,items}` (pola `accounting_router.py:246`) |
| GET | `/journal/{entry_no}` | Detail baris jurnal | **subroute statis sebelum `/{id}` dinamis** |
| POST | `/journal` | Jurnal koreksi manual (`MANUAL_ADJUSTMENT`) | validasi Debit=Kredit |
| GET | `/journal/export` | **Ekspor Jurnal Harian ke XLSX** (param `date`, `store_id`) | openpyxl di server? → lihat §6.4 |
| GET | `/trial-balance` | Neraca Saldo per `as_of` | dasar konsultasi sebelum Neraca |
| GET | `/opening-balance` | Saldo awal tahun berjalan per toko | |
| POST | `/opening-balance` | Input saldo awal (modal & akun awal) | satu entry `OPENING_BALANCE` |
| GET | `/reports/balance-sheet` | **Neraca** — param `as_of`, `store_id`, `consolidated` | |
| GET | `/reports/income-statement` | **Laba Rugi** — param `start_date`, `end_date`, `store_id`, `consolidated` | |
| GET | `/reports/equity` | **Perubahan Ekuitas** — param `year`, `store_id` | |
| GET | `/reports/cash-flow` | **Arus Kas** — param `start`, `end`, `store_id`, `method=direct` | |
| GET | `/reports/notes` | **Catatan Atas Laporan Keuangan** — param `year`, `store_id` | |

> `consolidated=true` → gabung semua toko (SUM per akun tanpa filter store).
> Registrasi router: import + `include_router` di `main.py:12-27` dan `main.py:238`.

### 6.2 Definisi Perhitungan Laporan

#### A. Neraca Saldo & Neraca (`/trial-balance`, `/reports/balance-sheet`)
```
saldo(account, as_of) = Σ debit − Σ credit   (asal normal balance dikoreksi otomatis)
Trial Balance: daftar semua akun + saldo; TOTAL debit == TOTAL credit (assert).
Neraca (as_of):
  ASET            = Σ saldo akun tipe ASET
  KEWAJIBAN       = Σ saldo akun tipe KEWAJIBAN
  EKUITAS         = Σ saldo akun tipe EKUITAS  (Modal + Laba Ditahan + Ikhtisar LR (bila blm tutup buku) − Prive)
  SELISIH         = ASET − (KEWAJIBAN + EKUIKUITAS)  → wajib 0 (dibulatkan 2 desimal)
```
Kelompokkan per `accounts.report_group` → baris Neraca standar (Aset Lancar → Aset Tetap; Utang Lancar → Utang Panjang; dst.).

#### B. Laba Rugi (`/reports/income-statement`, periode `start..end`)
```
Pendapatan Usaha Netto = Penjualan − Retur − Diskon
Laba Kotor             = Pendapatan Netto − HPP
Laba Bersih            = Laba Kotor + Pendapatan Lain − Beban Operasional − Beban Lain
```
Semua dari saldo akun tipe PENDAPATAN/BEBAN pada periode (entry_date antara start & end).

#### C. Laporan Perubahan Ekuitas (`/reports/equity`, tahun `Y`)
```
Saldo Awal Ekuitas (1 Jan Y)   = Σ saldo akun EKUITAS per 31-12-(Y-1)
  + Laba Bersih periode Y       = hasil Laba Rugi Y
  − Prive Pemilik Y             = saldo akun 3401 pada Y
  ± Mutasi Modal (jurnal MANUAL_ADJUSTMENT / OPENING_BALANCE pada akun EKUITAS)
= Saldo Akhir Ekuitas (31-12 Y) → WAJIB == Neraca as_of 31-12-Y (assert)
```

#### D. Laporan Arus Kas (`/reports/cash-flow`, periode, **metode langsung**)
```
Sumber kas = pergerakan Σ akun 1101+1102+1103 (Kas & Setara Kas) dari journal_lines
klasifikasi per source_type:
  OPERASI    : EOD_SALES, SALES_RETURN, CASH_MOVEMENT, AP/AR (bagian usaha), PURCHASE_*
  PENDANAAN  : OPENING_BALANCE (modal), MANUAL_ADJUSTMENT ke akun EKUITAS/UTANG PANJANG
  INVESTASI  : pembelian peralatan (akun 1501)
Mutasi kas periode = Σ operasi + Σ pendanaan + Σ investasi
                     WAJIB == (saldo kas akhir − saldo kas awal)  (assert)
```
*(Metode tidak langsung — laba bersih + penyesuaian non-kas — opsional sebagai bagian Catatan; tidak di fase 1.)*

#### E. Catatan Atas Laporan Keuangan (`/reports/notes`)
Bagian otomatis (JSON → dirender jadi tabel di layar & HTML cetak):
1. **Dasar Penyusunan & Kebijakan Akuntansi** (teks statis: persediaan *moving average*, pendapatan diakui saat transaksi, dsb.).
2. **Rincian Persediaan** — dari `monthly_stock_balances` (top-N produk + total `total_cost_value`).
3. **Rincian Utang Usaha** — dari `accounts_payable` (jatuh tempo/tertunggak).
4. **Rincian Piutang Usaha** — dari `accounts_receivable`.
5. **Rincian Kas & Setara Kas** — saldo per akun 1101/1102/1103.
6. **Jurnal Koreksi & Ajustemen periode** — list `MANUAL_ADJUSTMENT`.
7. **Selisih Rekonsiliasi** (bila ada selisih tes: Neraca, arus kas, ekuitas — tampil sebagai warning).

### 6.3 Schema Pydantic (`app/schemas.py`)

`AccountOut`, `AccountCreate`, `AccountUpdate`, `JournalEntryOut`, `JournalLineOut`, `PaginatedJournalEntryOut`, `ManualJournalCreate`, `TrialBalanceRowOut`, `BalanceSheetOut`, `IncomeStatementOut`, `EquityStatementOut`, `CashFlowStatementOut`, `NotesOut`, `OpeningBalanceCreate` — semua `Config.from_attributes = True`.

### 6.4 Ekspor XLSX Jurnal Harian

- **Preferensi**: ekspor **server-side** (`/journal/export`) mengembalikan file via `Response(content=..., media_type=...)` agar bisa juga dipakai tanpa GUI — **ATAU** ikuti pola desktop (fetch data → `openpyxl` lokal, seperti semua report view).
- **Keputusan implementasi**: ikuti pola yang sudah ada → **fetch di desktop + openpyxl lokal** (konsisten dengan 11 report view lainnya; tidak perlu endpoint export khusus). Endpoint `/journal` dengan filter tanggal sudah cukup (chunked `get_all_*` bila >500 baris).

### 6.5 File yang Diubah (M3)

| File | Aksi |
|---|---|
| `app/routers/financial_router.py` | **BARU** — semua endpoint §6.1 |
| `app/schemas.py` | Schema Pydantic §6.3 |
| `main.py` | Import + `include_router` (baris 12-27, 238) |
| `tests/test_financial_reports.py` | **BARU** — lihat §8 |

---

## 7. Milestone 4 — Frontend Desktop

### 7.1 Views Baru (`desktop/views/`)

| File | Isi | Pola yang ditiru |
|---|---|---|
| `report_financial_view.py` | **5 sub-tab laporan**: Neraca · Laba Rugi · Perubahan Ekuitas · Arus Kas · Catatan. Filter: tanggal/periode, toko (atau "Gabung Semua"), tombol Segarkan/Ekspor XLSX/Cetak | `report_sales_view.py:393` (`ctk.CTkFrame`, header card, KPI cards, Treeview zebra + `TablePaginator`, `run_in_background`) |
| `accounting_coa_view.py` | CRUD CoA (tabel akun, form tambah/edit non-sistem) | `accounting_shared_view.py` (CONFIG-driven) |
| `accounting_journal_view.py` | List jurnal + filter + drill-down baris + tombol **Jurnal Koreksi** (modal input) | `accounting_ap_view.py` (`AccountingLedgerView` subclass + CONFIG) |
| `accounting_opening_balance_modal.py` | Form input saldo awal (grid akun → debit/kredit, validasi balance) | pola `accounting_installment_modal.py` |

**Catatan laziness**: view dimuat via `LazyViewRegistry` — cukup deklarasi `module` + `class_name` di `FEATURE_REGISTRY` (`desktop/navigation_registry.py:1006-1046`); tidak perlu impor di `main_window.py` kecuali butuh action method khusus.

### 7.2 Registrasi Fitur (`desktop/navigation_registry.py`)

```python
# FEATURE_REGISTRY — tambahkan:
"accounting_coa":     { title: "Bagan Akun (CoA)", icon: "📒", perm: ["accounting_coa"],
                        category: "Keuangan",
                        view: { header_title: "📒 CHART OF ACCOUNTS",
                                module: "desktop.views.accounting_coa_view",
                                class_name: "AccountingCoAView", loader: "load_data" } },
"accounting_journal": { title: "Buku Besar / Jurnal Umum", icon: "📚", perm: ["accounting_journal"],
                        category: "Keuangan",
                        view: { ... class_name: "AccountingJournalView", loader: "load_data" } },
"accounting_opening_balance": { title: "Saldo Awal & Modal", icon: "💰", perm: ["accounting_opening_balance"],
                        action: "_open_opening_balance", category: "Keuangan" },   # modal → butuh action method
"report_financial":   { title: "Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan)",
                        icon: "📊", perm: ["report_financial"], category: "Laporan",
                        tab: "report_financial",
                        view: { header_title: "📊 LAPORAN KEUANGAN",
                                module: "desktop.views.report_financial_view",
                                class_name: "ReportFinancialView", loader: "load_data" } },
```

**MENU_CASCADES** (tambah item ke cascade yang sudah ada — **jumlah cascade tetap 11**):
- `menu_accounting` (Keuangan): `["accounting_ap", "accounting_ar", "accounting_coa", "accounting_journal", "accounting_opening_balance"]`
- `menu_reports` (Laporan-laporan): `+ "report_financial"`

> ⚠️ **Jangan tambah sidebar baru** — `SIDEBAR_ORDER == SIDEBAR_RULES == 12` di-assert test.

### 7.3 Permission (`app/permissions_registry.py`)

Tambah ke grup yang sesuai (sebelum baris 228), pola sama seperti `report_sales` (`:185-190`):

```python
{ "key": "accounting_coa",           "label": "Bagan Akun (CoA)",                    "group": "Pembukuan & Laporan Keuangan", "default_roles": ["Admin", "Supervisor"] },
{ "key": "accounting_journal",       "label": "Buku Besar / Jurnal Umum",            "group": "Pembukuan & Laporan Keuangan", "default_roles": ["Admin", "Supervisor"] },
{ "key": "accounting_opening_balance","label": "Input Saldo Awal & Modal",           "group": "Pembukuan & Laporan Keuangan", "default_roles": ["Admin"] },
{ "key": "report_financial",         "label": "Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan)",
                                                                                "group": "Pembukuan & Laporan Keuangan", "default_roles": ["Admin", "Supervisor"] },
```
Backend endpoint tetap `require_role(["Admin","Supervisor"])` (tidak ada mekanisme permission-key server-side — lihat §2.3).

### 7.4 API Client (`desktop/api_client.py`)

Metode baru (pola `get_accounts_payable` `:1188-1199`):
`get_coa()`, `create_account()`, `update_account()`, `delete_account()`,
`get_journal(store_id, start_date, end_date, source_type, q, page, limit)`, `get_journal_entry(entry_no)`, `create_manual_journal(payload)`,
`get_trial_balance(store_id, as_of)`, `get_opening_balance(store_id)`, `post_opening_balance(payload)`,
`get_balance_sheet(store_id, as_of, consolidated)`, `get_income_statement(...)`, `get_equity_statement(...)`, `get_cash_flow(...)`, `get_financial_notes(...)`,
plus chunked `get_all_journal(..., chunk_size=500)` (pola `:659-680`) untuk ekspor XLSX penuh.

### 7.5 Ekspor XLSX & Cetak/PDF

- **XLSX**: guarded import openpyxl (pola `report_sales_view.py:8-15`), workbook per laporan — sheet "Neraca", header biru `1E3A8A`, baris TOTAL, autofit kolom (pola `:1265-1701`).
- **Cetak/PDF tanpa library baru**: generate string HTML dengan CSS `@page { size: A4 portrait; margin: 12mm; }` + kop laporan + tabel + `window.onload = () => window.print()` → tulis `receipts/laporan_keuangan_<jenis>_<ts>.html` → `webbrowser.open(f"file:///{path}")` (pola persis `desktop/thermal_printer.py:960-1026` fallback). User memakai dialog Print browser → "Save as PDF".

### 7.6 File yang Diubah (M4)

| File | Aksi |
|---|---|
| `desktop/views/report_financial_view.py` | **BARU** |
| `desktop/views/accounting_coa_view.py` | **BARU** |
| `desktop/views/accounting_journal_view.py` | **BARU** |
| `desktop/views/accounting_opening_balance_modal.py` | **BARU** |
| `desktop/navigation_registry.py` | FEATURE_REGISTRY + MENU_CASCADES |
| `desktop/main_window.py` | Action method `_open_opening_balance` (pola `:1373`) |
| `desktop/api_client.py` | Metode §7.4 |
| `desktop/receipt_formatter.py` / helper baru | Template HTML cetak laporan keuangan |
| `app/permissions_registry.py` | 4 key baru |

---

## 8. Milestone 5 — Testing, Migrasi & Dokumentasi

### 8.1 Rencana Test (`tests/`)

| File | Skenario |
|---|---|
| `test_moving_average_costing.py` | GR re-average (qty×avg + beli×harga); penjualan snapshot `unit_cost` & `line_cost`; retur jual masuk @avg; retur beli keluar @avg; opname surplus/defisit valuasi; bootstrap dari `buy_price`; fallback qty=0; COGS laporan memakai `line_cost` |
| `test_journal_posting.py` | Batch EOD seimbang (ΣD=ΣK) **dan** jumlah baris benar per metode bayar; **idempoten** (close-day sama 2× → 1 batch, uq_source); HPP entry = Σ`line_cost`; hook real-time PB/retur/opname/AP/AR; jurnal manual tolak jika Debit≠Kredit; tolak posting ke periode terkunci EOM |
| `test_financial_reports.py` | Trial balance seimbang; **Neraca `A = L + E`**; Laba Rugi = Σ P − Σ B; **Ekuitas rollforward konsisten dengan Neraca akhir**; **Arus kas Σ = Δsaldo kas**; Catatan ter-render + bagian wajib ada; consolidated vs per-toko; 401 tanpa token / 403 tanpa role |
| `test_endpoint_auth_guards.py` | Tambah URL `/api/financial/*` ke parametrized PROTECTED |
| `test_feature_registry_single_source_of_truth.py` | Pastikan tetap lulus (11 cascade, 12 sidebar, perm sync) — **tidak diubah, hanya diverifikasi** |

**Perintah**: `python -m pytest -q` (butuh MySQL test lokal, lihat `tests/conftest.py:6-10`) atau `python -m pytest tests/test_<file>.py -v`.

### 8.2 Dokumentasi yang Diperbarui

| Dok | Penambahan |
|---|---|
| `docs/BACKEND.md` | §8 router baru `### 8.15 Financial — /api/financial (financial_router.py)` + tabel endpoint; update jumlah router di §1 (baris 18, 35); §5.2 jumlah permission key; **hapus/centang roadmap baris 597** |
| `docs/PRD.md` | Baris F baru di §5.12 (mis. `F-12.9 Laporan Keuangan`, `F-13 CoA & Jurnal`, `F-14 Moving Average Costing`) + status |
| `docs/ERD.md` | Blok ERD baru: `accounts`, `journal_entries`, `journal_lines`, `product_avg_costs` + baris kamus tabel + relasi `daily_closings ||--o{ journal_entries` |
| `docs/FRONTEND.md` | §6.5 kamus ApiClient + §8.2 catatan export/cetak laporan keuangan |
| `docs/WORKFLOW.md` | Alur Tutup Hari → Jurnal → Tutup Bulan → Laporan |
| `docs/USER_MANUAL.md` | §laporan: sinkronkan klaim Moving Average (baris 521) dengan implementasi baru |
| `docs/ROUTING_MAP.md` | Regenerasi: `python tools/generate_routing_map.py` |

### 8.3 Checklist Pra-Commit (mengikuti `docs/BACKEND.md` §12)

- [ ] Endpoint terdaftar di `main.py` (import + include_router), subroute statis sebelum `/{id}`
- [ ] Auth `require_role(["Admin","Supervisor"])` semua endpoint tulis/baca finansial
- [ ] `idempotency_key` / unique `uq_source` ditangani (tidak double-post)
- [ ] Pesan error berbahasa Indonesia, `HTTPException`
- [ ] Skema baru via `MigrationStep` (MySQL) + auto-ALTER SQLite terverifikasi
- [ ] `product_avg_costs` **tidak** di `master_models` sync
- [ ] `python -m pytest -q` hijau
- [ ] Docs & routing map diperbarui

---

## 9. Urutan Eksekusi & Ketergantungan

```
M1 Moving Average Costing ──┐
                            ├─→ M2 CoA + Jurnal (butuh unit_cost untuk HPP entry)
                            │        │
                            │        ├─→ M3 Backend 5 Laporan (baca GL)
                            │        │        │
                            │        │        └─→ M4 Frontend (butuh endpoint)
                            │        │                 │
                            └────────┴─────────────────┴─→ M5 Test + Docs (paralel tiap M, finalisasi di akhir)
```

| Milestone | Estimasi relatif | Titik Periksa (Definition of Done) |
|---|---|---|
| **M1** | Besar (9 hook + pembacaan ulang) | Test MA hijau; laporan penjualan HPP = Σ`line_cost`; snapshot valuasi memakai `avg_cost` |
| **M2** | Besar (engine + 10+ hook) | `close-day` menghasilkan batch seimbang & idempoten; PB/retur/opname ter-posting real-time; EOM menutup periode |
| **M3** | Sedang (query read-only di atas GL) | 4 tes invariant laporan hijau (A=L+E, arus kas=Δkas, ekuitas rollforward, TB seimbang) |
| **M4** | Sedang (4 view + registrasi) | Feature registry test hijau; ekspor XLSX & cetak HTML jalan |
| **M5** | Kecil–sedang (peruangan) | Seluruh `python -m pytest -q` hijau; docs lengkap |

---

## 10. Risiko & Catatan

| # | Risiko | Mitigasi |
|---|---|---|
| 1 | **Data legacy tanpa riwayat biaya** → HPP hari-hari sebelum go-live tidak akurat | Bootstrap `avg_cost = buy_price`; **go-live ditandai tahun buku baru** dengan `OPENING_BALANCE`; sebelumnya Catatan menyebut "periode transisi" |
| 2 | **9 titik tulis stok inline** (bukan lewat `record_stock_movement`) | Hook langsung di tiap titik (daftar §4.3) — **tanpa refactor besar** ke service tunggal (opsi refactor dicatat sebagai perbaikan lanjutan) |
| 3 | **EOD gagal di tengah jalan** → hari terkunci tanpa jurnal | Mode **atomik** (jurnal dibuat sebelum commit closing); bila dipilih mode best-effort → kolom `journal_status` + endpoint retry + warning di layar EOD |
| 4 | **Sync mirror menghapus data biaya** | `product_avg_costs` di luar `master_models`; kolom baru hanya di tabel transaksi (bukan master) — terverifikasi riset §2.2 #7 |
| 5 | **Periode salah tutup / butuh buka ulang** | Fase 1: periode terkunci final (kebijakan EOD/EOM yang ada). Buka-uang (reopen) = **di luar scope**, butuh jurnal balik `REVERSED` — catat sebagai enhancement |
| 6 | **Multi-store konsolidasi vs per-toko** | `store_id` di setiap baris jurnal + parameter `consolidated` di semua laporan |
| 7 | **Kartu stok & valuasi vs fisik berbeda** (opname) | Opname tetap menang di qty; valuasi menyesuaikan via jurnal `STOCK_OPNAME` |
| 8 | **Performa agregasi GL periode panjang** | Index `idx_je_period`, `idx_jl_account`; laporan tahunan tetap agregasi jutaan baris → pertimbangkan view/materialisasi periode (enhancement bila perlu) |
| 9 | **Offline mode**: transaksi offline di-upload belakangan setelah EOD | Batch EOD dibuat dari data **saat itu**; transaksi telat (upload `sync_offline_trxs_to_mysql`) masuk hari sudah closed → kebijakan: posting sebagai `MANUAL_ADJUSTMENT`/EOD susulan untuk hari terkunci — **perlu keputusan saat implementasi M2** |
| 10 | Klaim docs (Moving Average) selama ini tidak sesuai kode | Diperbaiki di M1 + update `USER_MANUAL.md` |

---

## 11. Out of Scope (Fase Ini)

- Metode arus kas **tidak langsung** (indirect) sebagai laporan utama — baru opsional di Catatan.
- Laporan konsolidasi multi-entitas (hanya multi-store dalam satu entitas).
- Fiscal year non-kalender (Feb–Jan) — tetap kalender (`period_year`/`period_month` yang ada).
- Buka kembali periode (reopen) & reversal otomatis.
- Laporan pajak (PPh/PPN) & e-Faktur.
- Materialisasi/caching laporan periodik (MaterIALIZED VIEW).
- Refactor 9 titik tulis stok ke `record_stock_movement` tunggal.

---

## 12. Lampiran: Ringkasan Artefak Baru

**Tabel baru (4):** `accounts`, `journal_entries`, `journal_lines`, `product_avg_costs`
**Kolom baru (3):** `transaction_details.unit_cost`, `transaction_details.line_cost`, `stock_movements.unit_cost`
**Service baru (3):** `app/services/moving_average_service.py`, `app/services/journal_service.py`, `app/services/account_seed.py`
**Router baru (1):** `app/routers/financial_router.py` (±17 endpoint)
**View baru (4):** `report_financial_view.py`, `accounting_coa_view.py`, `accounting_journal_view.py`, `accounting_opening_balance_modal.py`
**Permission key baru (4):** `accounting_coa`, `accounting_journal`, `accounting_opening_balance`, `report_financial`
**Test baru (3):** `test_moving_average_costing.py`, `test_journal_posting.py`, `test_financial_reports.py`
