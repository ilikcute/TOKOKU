# 📊 PLAN — Backoffice Laporan Keuangan (Financial Statements)

**Rencana Implementasi Fitur Akuntansi & Laporan Keuangan TOKOKU**

| | |
|---|---|
| **Fitur** | CoA, Jurnal Umum (GL), Laporan Posisi Keuangan (Neraca), Laporan Laba Rugi, Laporan Perubahan Ekuitas, Laporan Arus Kas, Catatan Atas Laporan Keuangan |
| **Tanggal** | 2026-10-01 |
| **Revisi** | 2026-10-01 — diselaraskan dengan [`ISTILAHAKUNTANSI.md`](ISTILAHAKUNTANSI.md) (akun kontra, saldo normal, komponen laporan) + keputusan EOD menghasilkan **file arsip jurnal harian**; **perbaikan konsistensi posting**: 4103 Diskon diposting di batch EOD (bukan real-time), sumber baris kas EOD = `Σ Transaction.grand_total` per metode (bukan total shift, hindari dobel-retur) |
| **Status** | ✅ SELESAI / IMPLEMENTED (Milestones 1–5 Berhasil Diimplementasikan Penuh di Codebase) |
| **Tipe** | Greenfield — 4 tabel ORM baru, router `financial_router.py`, views CoA/Journal/Financial, 100% Granular RBAC |
| **Dokumen terkait** | [`PRD.md`](PRD.md) · [`BACKEND.md`](BACKEND.md) · [`ERD.md`](ERD.md) · [`FRONTEND.md`](FRONTEND.md) · [`WORKFLOW.md`](WORKFLOW.md) · [`ISTILAHAKUNTANSI.md`](ISTILAHAKUNTANSI.md) · [`ROUTING_MAP.md`](ROUTING_MAP.md) |

---

> [!NOTE]
> **Status Pelaksanaan (Oktober 2026)**:
> Seluruh arsitektur, skema tabel (`accounts`, `journal_entries`, `journal_lines`, `product_avg_costs`), router API (`financial_router.py`), services (`journal_service.py`, `financial_report_service.py`), serta antarmuka desktop (`accounting_coa_view.py`, `accounting_journal_view.py`, `accounting_opening_balance_modal.py`, `report_financial_view.py`) telah selesai dibangun, terintegrasi penuh ke dalam sistem TOKOKU, dan lulus pengujian otomatis. Dokumen ini dipertahankan sebagai referensi spesifikasi teknis dan perancangan awal.

## 1. Ringkasan & Pertanyaan Awal

### 1.1 Pertanyaan yang memicu plan ini

> *"Apakah setiap selesai End Day nanti akan terbentuk satu file berisi jurnalan atas transaksi yang terjadi dalam satu hari atau seperti apa?"*

### 1.2 Jawaban (keputusan desain)

**Ya — dua bentuk sekaligus: (a) *file arsip fisik* yang terbentuk otomatis tiap EOD, dan (b) *batch jurnal di database*:**

1. Setiap **Tutup Hari (EOD)**, sistem otomatis membuat **satu batch "Jurnal Harian"** di tabel `journal_entries` + `journal_lines`, terkait `daily_closings.id` (`daily_closing_id`), berisi jurnal **agregat** hari itu:
   - Penjualan per metode bayar (Kas/QRIS/Debit/Kredit) → Debit akun kas/bank/piutang kartu, Credit Penjualan (bruto) + Debit Diskon Penjualan (kontra pendapatan).
   - HPP → Debit HPP, Credit Persediaan (dari biaya tersimpan *moving average*).
   - Beban shift, pendapatan lain, selisih kas.
2. Setiap batch dijamin **seimbang** (`SUM(debit) = SUM(kredit)`) dan **idempoten** (unique key anti-dobel; retry/gagal tidak menggandakan jurnal).
3. **File arsip fisik (XLSX)** juga dibuat **otomatis saat EOD** ke folder `journals/<tahun>/<bulan>/JURNAL_<toko>_<tanggal>.xlsx` (proses **best-effort** setelah commit — gagal menulis file **tidak** membatalkan closing, cukup ter-log & bisa di-regenerate). Selain itu tersedia tombol **Ekspor Jurnal Harian** manual dari layar Backoffice untuk kapan pun dibutuhkan.
4. **Laporan keuangan tidak membaca file** — mereka membaca GL (buku besar umum) di database yang sudah terakumulasi dari semua batch EOD + jurnal real-time. File = arsip/audit trail, bukan sumber hitung.

**Jadi: EOD = "pembukuan harian otomatis" yang menghasilkan *jurnal di DB + file arsip*, bukan sekadar Z-Report.**

### 1.3 Keputusan Desain (hasil konfirmasi pemilik fitur)

| # | Aspek | Keputusan |
|---|---|---|
| 1 | Pendekatan laporan | **Hybrid: GL (jurnal umum) + snapshot EOD** |
| 2 | Waktu posting jurnal | **Hybrid** — penjualan POS dibatch saat EOD; pembelian/AP/AR/kas/opname real-time |
| 3 | Scope fase 1 | **Semua 5 laporan sekaligus** (Neraca, Laba Rugi, Ekuitas, Arus Kas, Catatan) |
| 4 | Sumber modal/ekuitas | **Input saldo awal manual** di backoffice |
| 5 | Metode HPP/persediaan | **Perbaiki costing dulu → Moving Average** (bukan `buy_price` saat ini) |
| 6 | Output laporan | **Layar + ekspor XLSX + cetak/PDF** (tanpa library PDF baru → pola HTML `window.print()`) |

### 1.4 Kesesuaian Terminologi dengan [`ISTILAHAKUNTANSI.md`](ISTILAHAKUNTANSI.md)

Plan ini **mengacu penuh** pada dokumen istilah akuntansi (Dewi Malini) sebagai rujukan penamaan & klasifikasi. Pemetaan:

| Istilah `ISTILAHAKUNTANSI.md` | Padanan dalam plan/sistem | Catatan |
|---|---|---|
| Laporan Posisi Keuangan (Neraca) | endpoint `/reports/balance-sheet`, layar "Neraca" | Judul laporan cetak memakai nama resmi penuh |
| **Liabilitas** | `account_type = 'KEWAJIBAN'` | Istilah sama (Liabilitas = Kewajiban); ENUM tetap `KEWAJIBAN` agar konsisten kode |
| Sub-kelas (Aset Lancar/Tetap/Kontra, Liabilitas Jangka Pendek/Panjang, dst.) | kolom `accounts.report_group` | Nilai `report_group` **wajib** memakai sub-kelas persis dokumen §3 |
| **Akun Kontra** (Aset Kontra, Pendapatan Kontra, Beban Kontra, Ekuitas Kontra) | `normal_balance` berlawanan dari `account_type`-nya | Lihat §5.2 — didukung penuh oleh skema; saldo normal jadi dasar perhitungan tanda di Neraca & Laba Rugi |
| Komponen PSE: **Modal Awal, Tambahan Modal, Laba/Rugi Tahun Berjalan, Dividen, Modal Akhir** | baris Laporan Perubahan Ekuitas §6.2.C | Persis 5 baris dokumen; "Dividen" untuk usaha perorangan = **Prive + Bagi Laba** (akun 3401/3402) |
| Komponen Arus Kas: **Operasi, Investasi, Pendanaan** | klasifikasi `source_type` §6.2.D | Setoran modal & pinjaman → Pendanaan; beli aset jangka panjang → Investasi |
| Komponen Catatan: **Kebijakan Akuntansi, Rincian Akun, Informasi Penting Lainnya** | struktur `/reports/notes` §6.2.E | Tiga bagian utama persis dokumen §1.5 |
| Saldo Normal per kelas (§3) | validasi seed CoA §5.2 | Uji test: `normal_balance` tiap akun = saldo normal dokumen |

**Implikasi desain dari dokumen (ditambahkan pada revisi ini):**

1. **Akun kontra wajib tersedia di seed CoA** — minimal: *Akumulasi Penyusutan* (Aset Kontra), *Cadangan Kerugian Piutang* (Aset Kontra opsional), *Retur Penjualan* & *Diskon Penjualan* (Pendapatan Kontra), *Prive/Dividen* (Ekuitas kontra-terhadap-laba). *(Diskonto Utang & Saham Treasuri tidak relevan untuk ritel perorangan → dicatat, tidak diseed.)*
2. **Penyusutan** masuk siklus: akun **Beban Penyusutan** + **Akumulasi Penyusutan**, jurnal bulanan (manual/terjadwal) saat EOM → Neraca Aset Tetap disajikan **neto**.
3. **Utang Pajak** disediakan (bila `Transaction.tax > 0`, baris jurnal kredit ke Utang Pajak).
4. **Utang Bank** disediakan → mendukung klasifikasi Arus Kas **Pendanaan** (pinjaman/angsuran bank).
5. **Retur Pembelian**: karena sistem **perpetual + moving average**, retur beli mengurangi **Persediaan** langsung (bukan akun Retur Pembelian) — keputusan dicatat di §5.3.B; akun kontra pembelian disediakan opsional untuk mode laporan periodik.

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
    normal_balance ENUM('DEBIT','KREDIT') NOT NULL, -- saldo normal per ISTILAHAKUNTANSI.md §3;
                                                    -- AKUN KONTRA = normal_balance berlawanan
                                                    -- dgn account_type (mis. ASET + KREDIT = Akum. Penyusutan)
    report_group  VARCHAR(60) NOT NULL,            -- sub-kelas PERSIS ISTILAHAKUNTANSI.md §3:
                                                    -- "Aset Lancar"|"Aset Tetap"|"Aset Kontra"|
                                                    -- "Liabilitas Jangka Pendek"|"Liabilitas Jangka Panjang"|
                                                    -- "Modal"|"Laba Ditahan"|"Ikhtisar LR"|
                                                    -- "Pendapatan Usaha"|"Pendapatan Kontra"|"Pendapatan Lain"|
                                                    -- "HPP"|"Beban Usaha"|"Beban Lain"
    is_cash      TINYINT(1) NOT NULL DEFAULT 0,    -- 1 = akun Kas & Setara Kas (1101-1103);
                                                    -- dipakai Laporan Arus Kas & Catatan (tanpa hardcode kode)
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

### 5.2 CoA Bawaan (Seed — selaras `ISTILAHAKUNTANSI.md` §2-§4)

> `report_group` memakai **sub-kelas persis dokumen §3**; ⚠️ = akun **kontra** (`normal_balance` berlawanan dengan `account_type`).

| Kode | Nama | Tipe | Saldo Normal | report_group | is_cash | Keterangan |
|---|---|---|---|---|---|---|
| 1101 | Kas Tunai | ASET | DEBIT | Aset Lancar | ✔ | |
| 1102 | Bank | ASET | DEBIT | Aset Lancar | ✔ | |
| 1103 | Settlement QRIS | ASET | DEBIT | Aset Lancar | ✔ | |
| 1104 | Piutang Kartu Debit/Kredit | ASET | DEBIT | Aset Lancar | | kliring kartu |
| 1201 | Piutang Usaha (Pelanggan Tempo) | ASET | DEBIT | Aset Lancar | | |
| 1202 | Cadangan Kerugian Piutang ⚠️ | ASET | **KREDIT** | **Aset Kontra** | | diisi manual bila ada piutang ragu-ragu; Neraca neto |
| 1301 | Persediaan Barang Dagang | ASET | DEBIT | Aset Lancar | | |
| 1401 | PPN Masukan | ASET | DEBIT | Aset Lancar | | faktur pajak masukan supplier BPB |
| 1501 | Peralatan / Perlengkapan | ASET | DEBIT | Aset Tetap | | |
| 1502 | Akumulasi Penyusutan Peralatan ⚠️ | ASET | **KREDIT** | **Aset Kontra** | | penyusutan → Neraca neto |
| 2101 | Utang Usaha (Supplier) | KEWAJIBAN | KREDIT | Liabilitas Jangka Pendek | | |
| 2102 | Utang Gaji & Penggajian | KEWAJIBAN | KREDIT | Liabilitas Jangka Pendek | | |
| 2103 | Utang Pajak | KEWAJIBAN | KREDIT | Liabilitas Jangka Pendek | | dari `Transaction.tax` |
| 2201 | Utang Bank (Jangka Panjang) | KEWAJIBAN | KREDIT | Liabilitas Jangka Panjang | | pinjaman → Arus Kas Pendanaan |
| 3101 | Modal Pemilik | EKUITAS | KREDIT | Modal | | saldo awal manual |
| 3201 | Ikhtisar Laba Rugi | EKUITAS | KREDIT | Ikhtisar LR | | akun antara tutup buku |
| 3301 | Laba Ditahan | EKUITAS | KREDIT | Laba Ditahan | | |
| 3401 | Prive Pemilik | EKUITAS | DEBIT | Modal (kontra) | | "Dividen" pada PSE untuk usaha perorangan |
| 3402 | Bagi Laba / Dividen Pemilik | EKUITAS | DEBIT | Modal (kontra) | | baris **Dividen** PSE (opsional) |
| 4101 | Penjualan Barang | PENDAPATAN | KREDIT | Pendapatan Usaha | | bruto |
| 4102 | Retur Penjualan ⚠️ | PENDAPATAN | **DEBIT** | **Pendapatan Kontra** | | |
| 4103 | Diskon Penjualan ⚠️ | PENDAPATAN | **DEBIT** | **Pendapatan Kontra** | | diskon promo/less |
| 4104 | Potongan Penjualan ⚠️ | PENDAPATAN | **DEBIT** | **Pendapatan Kontra** | | barang tidak sesuai (opsional) |
| 4201 | Pendapatan Lain-lain | PENDAPATAN | KREDIT | Pendapatan Lain | | OTHER_INCOME shift |
| 4202 | Pendapatan Selisih Kas (lebih) | PENDAPATAN | KREDIT | Pendapatan Lain | | pasangan 6201 |
| 5101 | Harga Pokok Penjualan (HPP) | BEBAN | DEBIT | HPP | | |
| 6101 | Beban Gaji | BEBAN | DEBIT | Beban Usaha | | |
| 6102 | Beban Sewa | BEBAN | DEBIT | Beban Usaha | | |
| 6103 | Beban Listrik & Air | BEBAN | DEBIT | Beban Usaha | | |
| 6104 | Beban Lain-lain | BEBAN | DEBIT | Beban Lain | | expense/paid_out shift |
| 6105 | Beban Penyusutan | BEBAN | DEBIT | Beban Usaha | | jurnal bulanan → 1502 |
| 6201 | Beban Selisih Kas (kurang) | BEBAN | DEBIT | Beban Lain | | pasangan 4202 |

**Catatan penting:**

- **Akun kontra (⚠️)** memenuhi dokumen §2: Aset Kontra (1202, 1502), Pendapatan Kontra (4102, 4103, 4104), Ekuitas kontra-terhadap-laba (3401, 3402). **Diskonto Utang Obligasi / Diskonto Wesel Bayar / Saham Treasuri tidak diseed** — tidak relevan untuk ritel perorangan; skema tetap mengizinkan Admin menambahkannya (cek normal-balance per dokumen §3).
- **Retur/Potongan Pembelian (Beban Kontra)**: karena sistem **perpetual + moving average**, retur beli diposting langsung **D: Utang Usaha · K: Persediaan** (lihat §5.3.B) — akun kontra pembelian tersedia opsional bila sewaktu-waktu dipakai siklus periodik.
- **Selisih kas** dipecah dua akun (6201 kurang / 4202 lebih) agar keduanya tetap punya **saldo normal sesuai dokumen §3** (Beban=Debit, Pendapatan=Kredit) — tidak ada akun dengan saldo normal berlawanan kecuali akun kontra.
- *(Detail akun disesuaikan saat implementasi; semua `is_system=1`, Admin bisa menambah akun turunan sendiri.)*

### 5.3 Aturan Posting (Posting Rules)

#### A. Batch EOD — `source_type='EOD_SALES'` (dibuat dalam transaksi `close_the_day`)

Dari **query agregat atas `Transaction` hari ini** (bukan total shift): `Σ grand_total GROUP BY payment_method`, `Σ subtotal`, `Σ discount_promo`, `Σ tax` — pola query sudah ada di `eod_router.py:136-163` (rebuild shift dari transaksi). Rincian HPP dari `TransactionDetail`:

| Baris | Debit | Kredit |
|---|---|---|
| Penjualan tunai (Σ `grand_total` metode CASH) | 1101 Kas Tunai | — |
| Penjualan QRIS (Σ metode QRIS) | 1103 Settlement QRIS | — |
| Penjualan debit (Σ metode DEBIT) | 1104 Piutang Kartu | — |
| Penjualan kredit/tempo (Σ metode CREDIT) | 1201 Piutang Usaha | — |
| **Diskon penjualan** (Σ `discount_promo` = Σ diskon baris `transaction_details` + diskon nota) — *Pendapatan Kontra* | 4103 Diskon Penjualan | — |
| **Penjualan bruto** (Σ `Transaction.subtotal` = Σ qty × harga jual, **sebelum** diskon) | — | 4101 Penjualan Barang |
| **Pajak transaksi** (Σ `tax`, bila > 0 — POS saat ini menghardcode `tax = 0`, `pos_router.py:505`) | — | 2103 Utang Pajak |
| HPP hari ini | 5101 HPP | — |
| **Persediaan keluar** | — | 1301 Persediaan *(Σ line_cost)* |
| Beban shift (PAID_OUT/EXPENSE) | 6104 Beban Lain-lain | 1101 Kas |
| Pendapatan lain (OTHER_INCOME) | 1101 Kas | 4201 Pendapatan Lain |
| Float add / cash drop | 1101 ↔ 1102 (antar akun kas) | — |
| Selisih kas *(kurang)* | 6201 Beban Selisih Kas | 1101 Kas |
| Selisih kas *(lebih)* | 1101 Kas | 4202 Pendapatan Selisih Kas |

> **Keseimbangan (identitas per transaksi):** `grand_total = subtotal − discount_promo + tax` (`pos_router.py:307`, `503-506`) → Σ Debit (kas per metode + diskon) = Σ Kredit (bruto + pajak). Diskon **hanya** diposting di batch EOD ini (4103), **tidak** diposting real-time. Baris pajak hanya muncul bila `Σ tax > 0`.
>
> ⚠️ **Baris kas wajib dari `Σ Transaction.grand_total` per metode, BUKAN `shift.total_*_sales`.** Total shift sudah dikurangi retur harian (`pos_router.py:1654-1661`), sedangkan retur sudah diposting real-time (§5.3.B) → memakai total shift = retur terhitung 2× dan batch EOD tidak seimbang. Total shift tetap dipakai untuk tampilan Z-Report/hitungan fisik kas (perilaku lama tidak berubah).

**Integrasi di `close_the_day` (`eod_router.py:66-292`):**
1. Setelah `new_closing` dibuat & `flush()` (baris 229-230), panggil `journal_service.post_eod_batch(db, store_id, target_date, new_closing.id, current_user.id, <agregat>)`.
2. **Dalam transaksi yang sama** sebelum `db.commit()` baris 245 → atomik: *hari closed ⟺ jurnal ada*. Karena baris jurnal sedikit (±14 baris), biaya komputasi negligible.
3. Jika ternyata butuh isolasi: fallback best-effort setelah commit seperti stock snapshot (`eod_router.py:257-268`), **TETAPI** dengan status `journal_status` di `daily_closings` + endpoint retry — *keputusan implementasi: utamakan atomik*.
4. **File arsip jurnal harian (best-effort, SETELAH commit — pola sama dengan stock snapshot):** tulis XLSX ke `journals/<tahun>/<bulan>/JURNAL_<store_id>_<YYYYMMDD>.xlsx` berisi sheet "Jurnal Harian" (entry_no, tanggal, akun, debit, kredit, keterangan) + sheet "Rekap" (ΣD=ΣK). **Kegagalan menulis file TIDAK membatalkan closing** — hanya `logger.error` + bisa di-regenerate lewat tombol **Ekspor Jurnal Harian** di layar Backoffice.

#### B. Real-time — Non-POS

| Kejadian | source_type / source_ref | Baris jurnal |
|---|---|---|
| GR/PB (tempo) | `PURCHASE_RECEIPT` / `receipt_no` | D: 1301 Persediaan · D: 1401 PPN Masukan (bila ada) · K: 2101 Utang Usaha |
| GR/PB (tunai) | sama | D: 1301 · D: 1401 (bila ada) · K: 1101/1102 |
| Bayar AP (cicilan) | `AP_PAYMENT` / `installment_no` | D: 2101 · K: 1101/1102 |
| Penerimaan AR | `AR_PAYMENT` / `installment_no` | D: 1101/1102 · K: 1201 |
| Retur beli | `PURCHASE_RETURN` / `return_no` | D: 2101 · K: 1301 · K: 1401 PPN Masukan (bila ada) *(perpetual — lihat catatan §5.2)* |
| Retur jual | `SALES_RETURN` / `return_no` | D: 4102 Retur Penjualan *(Pendapatan Kontra)* · K: akun penerimaan sesuai `refund_method` (default 1101 Kas; `pos_router.py:1653-1661`); **HPP balik**: D: 1301 · K: 5101 |
| Kas keluar (expense/paid_out) | `CASH_MOVEMENT` / `movement_no` | D: 6104 · K: 1101 |
| Kas masuk (other income) | `CASH_MOVEMENT` / `movement_no` | D: 1101 · K: 4201 |
| Opname **defisit** | `STOCK_OPNAME` / `session_no` | D: 6201 Beban Selisih Kas · K: 1301 Persediaan |
| Opname **surplus** | `STOCK_OPNAME` / `session_no` | D: 1301 Persediaan · K: 4202 Pendapatan Selisih Kas |
| **Penyusutan bulanan** (terjadwal/manual) | `MANUAL_ADJUSTMENT` / `DEPR-<YYYYMM>` | D: 6105 Beban Penyusutan · K: 1502 Akumulasi Penyusutan |
| Pinjaman bank masuk / angsuran | `MANUAL_ADJUSTMENT` / `BANK-<ref>` | masuk: D: 1102 Bank · K: 2201 Utang Bank — angsuran: kebalikannya *(Arus Kas Pendanaan)* |
| Cadangan kerugian piutang (bila dipakai) | `MANUAL_ADJUSTMENT` / `ADA-<YYYYMM>` | D: (beban/4201) · K: 1202 Cadangan Kerugian Piutang |

> **Aturan anti-double**: kejadian yang **sudah** tercakup batch EOD (penjualan, diskon, expense shift, other income, discrepancy) **tidak** diposting real-time — hanya diposting via EOD. CashMovement `EXPENSE`/`PAID_OUT`/`OTHER_INCOME` diposting **saat EOD** (bukan real-time) karena sudah diagregasi di `daily_closings`. Kejadian non-shift (utang, piutang, pembelian, **retur jual**, opname) real-time. **Retur jual TIDAK punya baris di Tabel A** — konsisten dengan sumber baris kas EOD yang bruto (lihat catatan §5.3.A), sehingga retur harian tercatat persis sekali.

#### C. Saldo Awal — `source_type='OPENING_BALANCE'`

Layar backoffice (input manual, keputusan #4):
- Satu entry per toko per tahun buku: baris Debit/Kredit per akun (Kas, Bank, Persediaan, Piutang, Peralatan, Utang, **Modal Pemilik 3101**; + Akumulasi Penyusutan bila aset sudah menyusut).
- Validasi: Debit = Kredit; hanya boleh dibuat **sebelum** ada jurnal periode berjalan; bisa direvisi via `MANUAL_ADJUSTMENT` (tidak dihapus).

#### D. Jurnal Koreksi Manual — `source_type='MANUAL_ADJUSTMENT'`

- Input backoffice (Admin/Supervisor): pilih akun, debit/kredit, keterangan, tanggal.
- Ditandai `is_adjustment=1` → tampil di Catatan (Notes) sebagai "Jurnal Koreksi".

#### E. Jurnal Penutupan EOM — `source_type='EOM_CLOSING'`

Saat `close_month` (`eod_router.py:505`):
1. Validasi: semua hari dalam bulan sudah punya batch `EOD_SALES`.
2. Tutup pendapatan (termasuk **Pendapatan Kontra**) & beban → 3201 Ikhtisar Laba Rugi:
   - D: 4101 / K: 3201 (penjualan bruto); K: 4102, 4103, 4104 / D: 3201 (retur & diskon — kontra ditutup terbalik);
   - D: 3201 / K: 5101, 6101-6105, 6201 (HPP & beban).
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
| GET | `/journal/export` | Ekspor Jurnal Harian ke XLSX (param `date`, `store_id`) | **Opsional** — jalur utama: arsip otomatis EOD + ekspor desktop (§6.4) |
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
saldo_normal(account, as_of) =
    (Σ debit − Σ credit)  jika normal_balance = DEBIT
    (Σ credit − Σ debit)  jika normal_balance = KREDIT
  → akun KONTRA otomatis bernilai NEGATIF thd kelasnya (Akum. Penyusutan menurunkan Aset Tetap,
    Retur/Diskon menurunkan Pendapatan) — sesuai ISTILAHAKUNTANSI.md §2.

Trial Balance: daftar semua akun + saldo_normal (baris juga menampilkan saldo mutasi D/K mentah);
               TOTAL mutasi debit == TOTAL mutasi credit (assert).

Neraca (as_of) — disajikan per report_group (sub-kelas ISTILAHAKUNTANSI.md §3):
  ASET      = Σ saldo_normal akun tipe ASET        (Aset Lancar + Aset Tetap + Aset Kontra*)
  LIABILITAS(KEWAJIBAN) = Σ saldo_normal akun tipe KEWAJIBAN
  EKUITAS   = Σ saldo_normal akun tipe EKUITAS     (Modal + Laba Ditahan + Ikhtisar LR bila blm tutup buku
                                                    + Prive/Dividen [negatif])
  SELISIH   = ASET − (LIABILITAS + EKUITAS)        → wajib 0 (dibulatkan 2 desimal)
  *Aset Tetap disajikan NETO: 1501 − 1502 (otomatis thx saldo_normal kontra negatif).
```

#### B. Laporan Laba Rugi (`/reports/income-statement`, periode `start..end`)
```
Pendapatan Usaha Netto = Σ saldo_normal (4101 + 4102 + 4103 + 4104)
    → 4101 Penjualan bruto; 4102 Retur, 4103 Diskon, 4104 Potongan = Pendapatan Kontra
      (saldo_normal NEGATIF — tampil sebagai baris pengurang, penjumlahan langsung netto)
− HPP (5101)
= Laba Kotor
+ Σ saldo_normal Pendapatan Lain (4201, 4202)
− Σ saldo_normal Beban Usaha (6101, 6102, 6103, 6105)
− Σ saldo_normal Beban Lain (6104, 6201)
= Laba/Rugi Bersih   ← baris akhir "Laba/Rugi Bersih" persis ISTILAHAKUNTANSI.md §1.2
```
Semua dari `saldo_normal` akun tipe PENDAPATAN/BEBAN pada periode (`entry_date` antara start & end). Karena akun kontra sudah negatif, penjumlahan kelompok otomatis netto — tanpa pengurangan manual ganda.

#### C. Laporan Perubahan Ekuitas (`/reports/equity`, tahun `Y`)
Baris **persis komponen ISTILAHAKUNTANSI.md §1.3**:

```
1. Modal Awal (1 Jan Y)          = Σ saldo_normal akun EKUITAS per 31-12-(Y-1)
2. (+) Tambahan Modal            = Σ (kredit − debit) mutasi akun 3101 Modal selama Y
                                   (setoran modal; jurnal OPENING_BALANCE / MANUAL_ADJUSTMENT)
3. (+/−) Laba/Rugi Tahun Berjalan = hasil Laporan Laba Rugi periode Y
4. (−) Dividen                   = Σ (debit − kredit) mutasi akun 3401 Prive + 3402 Bagi Laba
                                   selama Y  (usaha perorangan: "Dividen" = prive/bagi laba pemilik)
5. = Modal Akhir (31-12 Y)       = Σ saldo_normal akun EKUITAS per 31-12-Y
   → WAJIB == EKUITAS pada Neraca as_of 31-12-Y (assert; valid setelah EOM Desember — 3201 = 0)
```

#### D. Laporan Arus Kas (`/reports/cash-flow`, periode, **metode langsung**)
Tiga komponen **persis ISTILAHAKUNTANSI.md §1.4**:
```
Sumber kas = pergerakan akun dgn accounts.is_cash = 1 (1101, 1102, 1103) dari journal_lines
klasifikasi per source_type:
  OPERASI    : EOD_SALES, SALES_RETURN, CASH_MOVEMENT, AP/AR (bagian usaha), PURCHASE_*
  INVESTASI  : pembelian/pelepasan aset jangka panjang (akun 1501 Peralatan)
  PENDANAAN  : setoran modal tambahan (3101), pinjaman/angsuran bank (2201),
               OPENING_BALANCE (hanya bila mencakup kas periode berjalan)
Mutasi kas periode = Σ Operasi + Σ Investasi + Σ Pendanaan
                     WAJIB == (saldo kas akhir − saldo kas awal)  (assert)
```
*(Metode tidak langsung — laba bersih + penyesuaian non-kas — opsional sebagai bagian Catatan; tidak di fase 1.)*

#### E. Catatan Atas Laporan Keuangan (`/reports/notes`)
Tiga bagian **utama persis ISTILAHAKUNTANSI.md §1.5** (JSON → dirender jadi tabel di layar & HTML cetak):

**1. Kebijakan Akuntansi** (teks)
- Dasar penyusunan (PSAK/standar ritel), periode pelaporan.
- Persediaan & HPP: **metode rata-rata bergerak (Moving Average)**, sistem perpetual.
- Pendapatan diakui saat transaksi (neto diskon/retur).
- Penyusutan: garis lurus atas masa manfaat (bila dipakai).
- Kas & setara kas: definisi akun `is_cash`.

**2. Rincian Akun** (tabel auto)
- Rincian Persediaan — dari `monthly_stock_balances` (top-N + total `total_cost_value`).
- Rincian Utang Usaha — dari `accounts_payable` (jatuh tempo/tertunggak).
- Rincian Piutang Usaha — dari `accounts_receivable` (+ Cadangan Kerugian Piutang bila ada).
- Rincian Kas & Setara Kas — saldo per akun `is_cash`.
- Rincian akun material lain (Aset Tetap neto, Utang Bank, Utang Pajak).
- Jurnal Koreksi & Ajustemen periode — daftar `MANUAL_ADJUSTMENT` (is_adjustment=1).

**3. Informasi Penting Lainnya**
- Hasil tes integritas (Neraca `A=L+E`, arus kas = Δkas, ekuitas rollforward) — bila ada selisih tampil sebagai warning.
- Catatan periode transisi costing (HPP sebelum go-live memakai `buy_price` bootstrap).
- Catatan transaksi offline yang ter-upload setelah EOD (bila ada).

### 6.3 Schema Pydantic (`app/schemas.py`)

`AccountOut`, `AccountCreate`, `AccountUpdate`, `JournalEntryOut`, `JournalLineOut`, `PaginatedJournalEntryOut`, `ManualJournalCreate`, `TrialBalanceRowOut`, `BalanceSheetOut`, `IncomeStatementOut`, `EquityStatementOut`, `CashFlowStatementOut`, `NotesOut`, `OpeningBalanceCreate` — semua `Config.from_attributes = True`.

### 6.4 File Arsip Jurnal Harian & Ekspor XLSX

Dua jalur (keduanya didukung):

1. **Otomatis saat EOD** — backend menulis `journals/<tahun>/<bulan>/JURNAL_<store>_<YYYYMMDD>.xlsx` **best-effort setelah commit** closing (lihat §5.3.A langkah 4). Kegagalan menulis file hanya di-log, tidak membatalkan EOD, dan bisa di-regenerate.
2. **Manual dari Backoffice** — tombol **Ekspor Jurnal Harian** (dan ekspor tiap laporan keuangan) di desktop: fetch data via endpoint `/journal` (chunked bila >500 baris) → `openpyxl` lokal, mengikuti pola 11 report view yang sudah ada — **konsisten, tanpa endpoint export server-side khusus**.
   - *(Opsional, di luar minimum: endpoint `GET /api/financial/journal/export` untuk unduh langsung dari server — bila dibutuhkan mode tanpa GUI.)*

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
| `accounting_journal_view.py` | List jurnal + filter + drill-down baris + tombol **Jurnal Koreksi** (modal input) + tombol **Ekspor Jurnal Harian** (XLSX; regenerate arsip) | `accounting_ap_view.py` (`AccountingLedgerView` subclass + CONFIG) |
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
| `test_journal_posting.py` | Batch EOD seimbang (ΣD=ΣK) **dan** jumlah baris benar per metode bayar; **pembagian bruto/diskon/pajak** (Σ kas + diskon = penjualan bruto + pajak); **retur di hari yang sama**: baris kas EOD dari `Σ Transaction.grand_total` (bruto) → batch tetap seimbang & akun kas bersih = retur real-time; **idempoten** (close-day sama 2× → 1 batch, uq_source); HPP entry = Σ`line_cost`; **file arsip XLSX terbentuk / kegagalan menulis file tidak membatalkan EOD**; hook real-time PB/retur/opname/AP/AR; jurnal manual tolak jika Debit≠Kredit; tolak posting ke periode terkunci EOM |
| `test_financial_reports.py` | **Seed CoA sesuai saldo normal `ISTILAHAKUNTANSI.md` §3** (akun kontra berlawanan); **akun kontra menurunkan netto** (Aset Tetap − Akum. Penyusutan; Pendapatan − Retur/Diskon); Trial balance seimbang; **Neraca `A = L + E`**; Laba Rugi = Σ P − Σ B dgn baris **Laba/Rugi Bersih**; **PSE = 5 baris persis dokumen** (Modal Awal, Tambahan Modal, Laba/Rugi, Dividen, Modal Akhir) & rollforward == Neraca akhir; **Arus kas 3 komponen** (Operasi/Investasi/Pendanaan) Σ = Δsaldo `is_cash`; **Catatan = 3 bagian** (Kebijakan Akuntansi, Rincian Akun, Informasi Penting Lainnya); consolidated vs per-toko; 401 tanpa token / 403 tanpa role |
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
- [ ] Seed CoA & `report_group` sesuai [`ISTILAHAKUNTANSI.md`](ISTILAHAKUNTANSI.md) §2-§3 (akun kontra ber-saldo normal benar)
- [ ] Penulisan arsip `journals/` bersifat best-effort setelah commit (tidak membatalkan EOD)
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
| **M2** | Besar (engine + 10+ hook) | `close-day` menghasilkan batch seimbang & idempoten **+ file arsip `journals/` terbentuk (best-effort)**; PB/retur/opname ter-posting real-time; EOM menutup periode |
| **M3** | Sedang (query read-only di atas GL) | 4 tes invariant laporan hijau (A=L+E, arus kas=Δkas, ekuitas rollforward, TB seimbang) |
| **M4** | Sedang (4 view + registrasi) | Feature registry test hijau; ekspor XLSX & cetak HTML jalan |
| **M5** | Kecil–sedang (test & dokumen) | Seluruh `python -m pytest -q` hijau; docs lengkap |

---

## 10. Risiko & Catatan

| # | Risiko | Mitigasi |
|---|---|---|
| 1 | **Data legacy tanpa riwayat biaya** → HPP hari-hari sebelum go-live tidak akurat | Bootstrap `avg_cost = buy_price`; **go-live ditandai tahun buku baru** dengan `OPENING_BALANCE`; sebelumnya Catatan menyebut "periode transisi" |
| 2 | **9 titik tulis stok inline** (bukan lewat `record_stock_movement`) | Hook langsung di tiap titik (daftar §4.3) — **tanpa refactor besar** ke service tunggal (opsi refactor dicatat sebagai perbaikan lanjutan) |
| 3 | **EOD gagal di tengah jalan** → hari terkunci tanpa jurnal | Mode **atomik** (jurnal dibuat sebelum commit closing); bila dipilih mode best-effort → kolom `journal_status` + endpoint retry + warning di layar EOD |
| 4 | **Sync mirror menghapus data biaya** | `product_avg_costs` di luar `master_models`; kolom baru hanya di tabel transaksi (bukan master) — terverifikasi riset §2.2 #7 |
| 5 | **Periode salah tutup / butuh buka ulang** | Fase 1: periode terkunci final (kebijakan EOD/EOM yang ada). Buka kembali periode (reopen) = **di luar scope**, butuh jurnal balik `REVERSED` — catat sebagai enhancement |
| 6 | **Multi-store konsolidasi vs per-toko** | `store_id` di setiap baris jurnal + parameter `consolidated` di semua laporan |
| 7 | **Kartu stok & valuasi vs fisik berbeda** (opname) | Opname tetap menang di qty; valuasi menyesuaikan via jurnal `STOCK_OPNAME` |
| 8 | **Performa agregasi GL periode panjang** | Index `idx_je_period`, `idx_jl_account`; laporan tahunan tetap agregasi jutaan baris → pertimbangkan view/materialisasi periode (enhancement bila perlu) |
| 9 | **Offline mode**: transaksi offline di-upload belakangan setelah EOD | Batch EOD dibuat dari data **saat itu**; transaksi telat (upload `sync_offline_trxs_to_mysql`) masuk hari sudah closed → kebijakan: posting sebagai `MANUAL_ADJUSTMENT`/EOD susulan untuk hari terkunci — **perlu keputusan saat implementasi M2** |
| 10 | Klaim docs (Moving Average) selama ini tidak sesuai kode | Diperbaiki di M1 + update `USER_MANUAL.md` |
| 11 | **Menulis file arsip `journals/` gagal** (disk penuh/hak akses) saat EOD | Best-effort **setelah commit** (pola stock snapshot) — closing tetap sah; error di-log + tombol Ekspor untuk regenerate; monitor di log viewer |
| 12 | **Salah klasifikasi akun kontra / saldo normal** (mis. Akumulasi Penyusutan ber-tipe ASET tapi DEBIT) | Seed CoA diuji test terhadap `ISTILAHAKUNTANSI.md` §3; validasi di `post_entry`: `normal_balance` wajib sesuai kelompok akun; akun baru non-sistem wajib pilih saldo normal |

---

## 11. Out of Scope (Fase Ini)

- Metode arus kas **tidak langsung** (indirect) sebagai laporan utama — baru opsional di Catatan.
- Laporan konsolidasi multi-entitas (hanya multi-store dalam satu entitas).
- Fiscal year non-kalender (Feb–Jan) — tetap kalender (`period_year`/`period_month` yang ada).
- Buka kembali periode (reopen) & reversal otomatis.
- Laporan pajak (PPh/PPN) & e-Faktur.
- Materialisasi/caching laporan periodik (*materialized view*).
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
**Folder arsip baru:** `journals/<tahun>/<bulan>/JURNAL_<toko>_<tanggal>.xlsx` — file jurnal harian otomatis tiap EOD (best-effort)
**CoA seed:** ±30 akun termasuk **akun kontra** (Akumulasi Penyusutan, Cadangan Kerugian Piutang, Retur/Diskon/Potongan Penjualan, Prive/Dividen) + Utang Pajak/Utang Bank — selaras [`ISTILAHAKUNTANSI.md`](ISTILAHAKUNTANSI.md) §2-§4
