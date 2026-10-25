# 📋 PRD — TOKOKU Enterprise Retail POS & Inventory

**Product Requirements Document**

| | |
|---|---|
| **Nama Produk** | TOKOKU — Enterprise Retail POS & Inventory Desktop System |
| **Versi Dokumen** | 2.6 |
| **Tanggal** | 2026-10-16 |
| **Platform** | Windows 10/11 (64-bit), Desktop Native |
| **Status** | Production Ready (Audited & Updated 16 Oktober 2026) |

---

## 1. Ringkasan Eksekutif

TOKOKU adalah aplikasi **Point of Sale (POS) kasir ritel dan manajemen inventori** tingkat enterprise yang berjalan sebagai **Native Desktop Application** (CustomTkinter/Tkinter) dengan backend **REST API (FastAPI)** dan basis data **MySQL InnoDB** sebagai sumber kebenaran utama (*Single Source of Truth*), dilengkapi **SQLite mirror** lokal untuk operasi offline.

Produk dirancang untuk kebutuhan toko ritel modern:
- **Multi-station** — banyak mesin kasir (POS-01, POS-02, ...) dan station back-office/supervisor.
- **Multi-rak** — pemisahan stok **Gudang** vs **Rak Display** toko.
- **Multi-store** — mendukung cabang toko dan gudang distribusi pusat dalam satu sistem.
- **Anti-overselling** — perlindungan stok non-negatif dengan *row-level pessimistic locking*.
- **Offline-first resilience** — tetap beroperasi saat koneksi ke server MySQL terputus, transaksi di-queue lalu disinkronkan.

Nilai jual utama: stabilitas data berskala enterprise, kecepatan layar kasir, keamanan (RBAC + JWT + lisensi hardware-locked), keandalan pencadangan otomatis, dan rantai audit lengkap dari pembelian hingga tutup buku bulanan.

---

## 2. Tujuan, Konteks Bisnis & Masalah yang Diselesaikan

### 2.1 Tujuan Bisnis
1. Menggantikan sistem kasir manual/catatan pembukuan dengan terminal kasir digital yang cepat dan akurat.
2. Menjaga **integritas stok** di lingkungan multi-kasir agar tidak terjadi *overselling* / stok negatif.
3. Menyediakan **rantai audit** penuh: dari Purchase Request → Purchase Order → Penerimaan Barang (BPB) → Penjualan Kasir → Retur → Tutup Hari (Z-Report) → Tutup Buku Bulanan (EOM) → Pembukuan Buku Besar & Laporan Keuangan (Neraca & Laba Rugi).
4. Memberikan visibilitas manajemen real-time melalui dashboard KPI dan notifikasi otomatis.
5. Menjamin **keberlangsungan usaha** melalui cadangan ganda (MySQL + SQLite), restore terverifikasi, dan operasi offline saat jaringan/server bermasalah.

### 2.2 Masalah yang Diselesaikan

| Masalah | Solusi TOKOKU |
|---|---|
| Dua kasir menjual item terakhir di detik yang sama → stok negatif | *Pessimistic row-level lock* (`SELECT ... FOR UPDATE`) + validasi stok non-negatif → transaksi kedua ditolak dengan pesan informatif |
| *Deadlock* database saat banyak keranjang diproses bersamaan | *Deadlock-free sorting* seluruh item keranjang berdasarkan `(product_id, rack_shelf_id)` sebelum eksekusi |
| Server MySQL mati / jaringan putus di tengah jam operasional | Fallback otomatis ke SQLite mirror lokal; transaksi ditandai `is_synced=False` dan diunggah kembali saat koneksi pulih |
| Manipulasi data penjualan setelah toko tutup | *Data locking*: penutupan Z-Report dan EOM mengunci (lock) periode sehingga transaksi tidak bisa diubah |
| Kehilangan data akibat kerusakan/kesalahan restore | SHA-256 sidecar, *pre-restore safety net*, dan verifikasi restore di database uji terisolasi |
| Penyalahgunaan aplikasi / pembajakan lisensi | Aktivasi hardware-locked dengan kriptografi asimetris Ed25519, trial 30-hari, *self-healing* dan anti-*clock rollback* |

---

## 3. Stakeholder & Aktor

### 3.1 Matriks Aktor

| Aktor | Role Sistem | Tanggung Jawab Utama |
|---|---|---|
| **Operator Kasir** | `Cashier` | Layar kasir POS, buka/tutup shift, manajemen arus kas laci, X-Report, retur penjualan |
| **Supervisor Toko** | `Supervisor` | Otorisasi shift, rekonsiliasi kas, KKSO (stock opname), replenishment, tutup hari (Z-Report), persetujuan Purchase Request |
| **Petugas Gudang** | `Warehouse` | Penerimaan barang (BPB), pencatatan stok gudang, replenishment gudang → rak, hitung fisik KKSO |
| **Administrator** | `Admin` | Akses penuh: RBAC, profil toko, reset database, restore backup, pengaturan sistem, lisensi, akuntansi & laporan keuangan |
| **Dev/Owner** | `SUPERADMIN` (teknis) | Aktivasi lisensi, notifikasi Telegram developer (selalu aktif), migrasi data legacy |

### 3.2 Role & Hak Akses (RBAC)

Sistem RBAC memiliki **4 role inti** dan **52 kunci permission terdaftar** dalam 9 kelompok modul (tercantum di `app/permissions_registry.py`):

| Kelompok | Kunci Permission Terdaftar |
|---|---|
| Penjualan (POS) | `pos`, `pos_return`, `pos_history`, `pos_void` (4) |
| Sesi Shift Kasir | `shift_open`, `shift_cash_move`, `shift_close` (3) |
| Master Data | `master_products`, `master_customers`, `master_suppliers`, `master_units`, `master_categories`, `master_racks`, `master_promos`, `pricetag_manage`, `barcode_print` (9) |
| Pembelian & Pengadaan | `purchase_request`, `purchase_request_approval`, `purchase_order`, `purchase_receipt`, `purchase_return` (5) |
| Inventori & Gudang | `inventory_opname`, `inventory_opname_start`, `inventory_opname_count`, `inventory_opname_finalize`, `inventory_opname_cancel`, `inventory_recalculation` (6) |
| Akuntansi & Keuangan | `accounting_ap`, `accounting_ar`, `report_tax_recap`, `accounting_coa`, `accounting_journal`, `accounting_opening_balance`, `report_financial` (7) |
| Laporan-Laporan | `dashboard_analytics`, `report_sales`, `report_sales_return`, `report_purchase_bpb`, `report_purchase_return`, `report_stock_card`, `report_movement_summary`, `inventory_kkso_report` (8) |
| Tutup Periode & Audit | `eod_z_report`, `eom_closing`, `period_archive` (3) |
| Pengaturan Sistem | `settings_profile`, `settings_station`, `settings_receipt`, `settings_db`, `settings_rbac`, `settings_telegram`, `settings_database_reset` (7) |

> **Catatan implementasi:** 100% endpoint backend FastAPI telah bermigrasi ke dependensi `require_permission(...)` granular. Role `Admin` secara otomatis memperoleh akses penuh (bypass `*`), dan role pengguna baru/kustom yang dibuat di modul RBAC Desktop langsung tersinkronisasi dan ditegakkan secara ketat di sisi backend.

---

## 4. Arsitektur Sistem

### 4.1 Gambaran Umum

```mermaid
graph TD
    subgraph Station["Station Kasir & Perangkat (Windows)"]
        P1["POS-01 (Desktop Kasir)"]
        P2["POS-02 (Desktop Kasir)"]
        P3["Station Back-office / Supervisor"]
        LOCAL[("SQLite Mirror lokal tokoku.db")]
    end

    subgraph Server["Backend Application Server (FastAPI)"]
        API["FastAPI REST API (app/)"]
        POOL["HTTP Keep-Alive Connection Pool"]
        LOCK["Row-Level Lock & Deadlock Prevention"]
        SYNC["Offline Sync Service"]
    end

    subgraph Master["Master Database (MySQL InnoDB)"]
        DB[("MySQL pos_inventory_db — SSOT")]
    end

    P1 -->|HTTP Session| API
    P2 -->|HTTP Session| API
    P3 -->|HTTP Session| API

    API --> POOL
    API --> LOCK
    API --> SYNC

    LOCK -->|SELECT ... FOR UPDATE| DB
    API --> DB
    SYNC <-->|Mirror Master / Upload Offline Trx| LOCAL
    DB -->|Auto Mirror| LOCAL
```

### 4.2 Komponen Teknologi

| Lapisan | Teknologi | Detail |
|---|---|---|
| Frontend Desktop | Python `customtkinter` + `tkinter/ttk` | 63 view/dialog di `desktop/views/`, desain *Modern POS.NET Retail Theme*, komponen rounded, tata letak Full-Width (Zero-Sidebar Reflow) & mode kiosk kasir, tombol aksi terstandarisasi (`md`) |
| Backend API | `fastapi` + `uvicorn` | 16 router REST JSON (170 endpoint aktif), Swagger/OpenAPI otomatis, 100% granular RBAC |
| ORM / Model | `sqlalchemy` 2.x | Model terpusat di `app/models.py`, 43 tabel aktif |
| Database Utama | MySQL 8.0+ / MariaDB 10.4+ (InnoDB) | DB `pos_inventory_db`, charset `utf8mb4`, 43 tabel domain operasional |
| Database Offline | SQLite (`tokoku.db`) | Mirror master data untuk operasi offline + antrean transaksi berbasis sync metadata |
| Auth & RBAC | JWT HS256 + bcrypt | `SECRET_KEY` terenkripsi dan persisten, dependensi `require_permission(...)` granular di 100% endpoint |
| Akuntansi & HPP | Double-Entry General Ledger + Moving Average | CoA standar ritel 5 kelompok akun, HPP perpetual moving average, batch jurnal EOD otomatis seimbang |
| Pajak & Fiskal | Modul PPN Ritel 12% | Perhitungan PPN inklusif/eksklusif, ekstraksi DPP, struk termal ber-PPN, SPT Masa PPN |
| Cetak | `winspool` ESC/POS + TSPL | Struk 58/80mm (ROUND_HALF_UP decimal-safe, printer hardware honesty), label rak TSPL, barcode Code-128, A4 sheet |
| Notifikasi | Telegram Bot API | 11 kategori notifikasi real-time (background thread pool) |
| Lisensi | `license_core` | Aktivasi hardware-locked dengan tanda tangan digital kriptografis Ed25519, trial 30 hari, self-healing, anti-rollback |

### 4.3 Konkurensi & Anti-Overselling

1. **Pessimistic Row-Level Locking** — `SELECT ... FOR UPDATE` pada baris `product_stocks` selama transaksi (2–5 ms), bukan mengunci tabel utuh.
2. **Validasi Stok Non-Negatif** — stok tidak boleh menjadi 0/negatif; kasir kedua menerima notifikasi: *"Stok tidak mencukupi untuk '[produk]'! Tersedia: 0, Diminta: 2. Barang baru saja dibeli di kasir lain."*
3. **Deadlock-Free Sorting** — item keranjang diurutkan `(product_id, rack_shelf_id)` untuk menghilangkan *circular wait*.
4. **Idempotency Key & Auto-Retry** — checkout POS otomatis menyertakan UUID `idempotency_key` di `api_client` (mencegah double-submit saat jaringan lambat), divalidasi dengan status HTTP 409 Conflict.
5. **Collision-Free Document Numbering** — penomoran nomor bukti kas (`voucher_no`), nomor retur (`return_no`), dan nomor jurnal (`entry_no`) menggunakan skema bebas benturan dengan bounded retry.
6. **Timezone Sentral (WIB)** — standardisasi fungsi tanggal/waktu terpusat (`now_wib()`, `today_wib()`) di backend dan frontend guna menjamin konsistensi penutupan harian.

### 4.4 Mode Offline (SQLite Mirror)

- Backend otomatis `fallback` ke SQLite `tokoku.db` bila MySQL tidak dapat dijangkau.
- **Mirror turun** (MySQL → SQLite): master data (role, store, rak, kategori, satuan, supplier, user, customer, produk, stok, promosi, price-tag, saldo harian, akun CoA).
- **Upload naik** (SQLite → MySQL): customer, shift log, dan transaksi dengan flag `is_synced=False`, deduplicated.
- Penanganan konflik Foreign Key saat mirror sync diproteksi secara idempoten.
- Stasiun mengenali status via `GET /api/sync/status` (`sync_metadata.json`).

### 4.5 Desain Antarmuka Modern (CustomTkinter & POS.NET Theme)

- **POS.NET Modern Retail Theme**: palet warna profesional, bersih dari emoji visual yang membingungkan kasir, dan kontras tinggi memenuhi standar WCAG AA.
- **Standarisasi Action Button Factories**: seluruh tombol aksi dialog dan view memakai fungsi pembuat tombol terpusat (`create_btn_primary`, `create_btn_success`, dll.) dengan ukuran default seragam `size="md"`.
- **Skala Spasi & Tipografi Konsisten**: kepatuhan terhadap `desktop/spacing.py` (termasuk `SP_12`, `SP_14`, `SP_16`) dan responsif penuh pada resolusi ritel 1366×768 (tidak ada tombol terpotong).
- **Fleksibilitas Layout**: navigasi Full-Width responsif (Zero-Sidebar Reflow), mode kasir penuh/kiosk `[F11]`, dan navigasi cepat `⬅️ Kembali ke Halaman Utama` di tiap halaman.
- **Design system terpusat**: `desktop/styles.py` (token warna/font), `desktop/views/modal_helper.py` (`StandardModal`), `button_helper.py` (varian tombol), `pagination_helper.py` (`TablePaginator` dengan compact mode).

---

## 5. Persyaratan Fungsional

> **Legenda status:** `[DONE]` = terimplementasi penuh di kode • `[PARTIAL]` = terimplementasi sebagian / ada inkonsistensi • `[PLANNED]` = belum ada di kode.

### 5.1 POS Kasir & Pembayaran — `F-01`

| ID | Kebutuhan | Status |
|---|---|---|
| F-01.1 | Pemindaian barcode kecepatan tinggi (USB/Bluetooth scanner atau ketik manual), pencarian produk terpadu (barcode/SKU/nama) | `[DONE]` |
| F-01.2 | Pengaturan kuantitas cepat: +/- qty, hapus item, kosongkan keranjang | `[DONE]` |
| F-01.3 | Multi-metode pembayaran: **Tunai** (preset uang + kalkulator kembalian), **QRIS**, **Debit/Kredit EDC** | `[DONE]` |
| F-01.4 | Checkout aman terhadap *double-submit* (idempotency key otomatis di client & validasi HTTP 409), pengurangan stok atomik + mutasi `CASHIER_SALE` | `[DONE]` |
| F-01.5 | Validasi stok non-negatif per rak + pesan informatif saat stok habis di kasir lain | `[DONE]` |
| F-01.6 | Transaksi **kredit/piutang** pelanggan → otomatis membentuk `Accounts Receivable` | `[DONE]` |
| F-01.7 | Retur penjualan (SRET) — restock otomatis, penyesuaian total shift, idempotent | `[DONE]` |
| F-01.8 | Riwayat transaksi + cetak ulang struk (dengan watermark) | `[DONE]` |
| F-01.9 | Tombol pintas keyboard (F1/F2/F4/F8/F9/F11/F12/Del/Esc) | `[DONE]` |
| F-01.10 | Perhitungan PPN 12% ritel (mode harga inklusif/eksklusif), ekstraksi DPP (`harga / 1.12`), cetak rincian DPP & PPN pada nota struk thermal | `[DONE]` |
| F-01.11 | Pembulatan presisi decimal-safe `ROUND_HALF_UP` pada seluruh perhitungan subtotal, diskon, dan pajak | `[DONE]` |
| F-01.12 | Otomatisasi hadiah promo "Beli X Gratis Y" di keranjang kasir (`is_reward`) | `[DONE]` |

**Anti-overselling detail:** `POST /api/pos/checkout` mengunci baris stok relevan, memvalidasi saldo, menulis mutasi, memperbarui total shift, menghitung HPP moving average, dan membuat piutang jika pembayaran kredit — semua dalam satu transaksi atomik.

### 5.2 Sesi Shift Kasir & X-Report — `F-02`

| ID | Kebutuhan | Status |
|---|---|---|
| F-02.1 | Buka shift (`Open Shift`) dengan modal awal kas (`Cash Float`), terkunci setelah EOD | `[DONE]` |
| F-02.2 | Arus kas selama shift: `CASH_DROP` (setor brankas), `PAID_OUT` (kas kecil), `FLOAT_ADD` (tambah modal) | `[DONE]` |
| F-02.3 | Tutup shift dengan hitung fisik vs sistem → selisih (*Cash Discrepancy*) | `[DONE]` |
| F-02.4 | X-Report resmi (omset per metode, float, target laci, selisih) | `[DONE]` |
| F-02.5 | Pembatasan: satu shift aktif per user; lock bertingkat store-level saat EOD | `[DONE]` |
| F-02.6 | Flag `is_auto_closed` pada shift lintas hari (overnight) dan wajib rekonsiliasi kas sebelum EOD | `[DONE]` |
| F-02.7 | Penomoran bukti kas bebas benturan (`voucher_no`) dengan bounded retry | `[DONE]` |
| F-02.8 | Riwayat & monitoring sesi shift multi-kasir di backoffice (X-Report) | `[DONE]` |

### 5.3 Tutup Hari (Z-Report) & Tutup Buku Bulanan (EOM) — `F-03`

| ID | Kebutuhan | Status |
|---|---|---|
| F-03.1 | Konsolidasi seluruh shift dalam satu hari kalender → Z-Report | `[DONE]` |
| F-03.2 | **Data locking permanen** hari tersebut (status `LOCKED`) | `[DONE]` |
| F-03.3 | Snapshot `daily_stock_balances` per produk saat penutupan | `[DONE]` |
| F-03.4 | Close month → konsolidasi seluruh hari, snapshot bulanan ter-kunci (Major Checkpoint) + valuasi HPP Moving Average | `[DONE]` |
| F-03.5 | Arsip & cetak ulang laporan periode (Z-Report / EOM) | `[DONE]` |
| F-03.6 | Pencegahan: tutup hari hanya diizinkan bila seluruh shift sudah `CLOSED` | `[DONE]` |
| F-03.7 | Batch posting jurnal umum harian (`journal_entries` & `journal_lines`) otomatis seimbang saat EOD | `[DONE]` |
| F-03.8 | Pembuatan otomatis file arsip fisik Excel jurnal harian (`journals/YYYY/MM/JURNAL_store_date.xlsx`) | `[DONE]` |
| F-03.9 | Keseimbangan jurnal batch EOD pada mode PPN inklusif (pemisahan DPP & PPN Keluaran) | `[DONE]` |
| F-03.10 | Valuasi persediaan akhir bulan berbasis Perpetual Moving Average (`product_avg_costs`) | `[DONE]` |

### 5.4 Inventori Dual-Layer & Stock Opname (KKSO) — `F-04`

| ID | Kebutuhan | Status |
|---|---|---|
| F-04.1 | Pemisahan stok **Gudang** vs **Rak Display** per produk, per toko | `[DONE]` |
| F-04.2 | Replenishment (`DISPLAY_LOAD`) gudang → rak display; mutasi antar-rak/antar-cabang (`TRANSFER`) | `[DONE]` |
| F-04.3 | **KKSO** lengkap: start sesi → hitung fisik (display+gudang) → kunci draft → revisi/koreksi (dengan audit alasan) → finalize (penyesuaian stok otomatis) → batal | `[DONE]` |
| F-04.4 | Revisi KKSO tercatat di `stock_opname_revisions` (baseline vs hasil koreksi) | `[DONE]` |
| F-04.5 | **Low Stock Alert** otomatis (stok total ≤ min stok warehouse, berflag perlu pembelian supplier) | `[DONE]` |
| F-04.6 | *Damage write-off* (pemusnahan rusak/expired) dan retur supplier | `[DONE]` |
| F-04.7 | **Self-healing ledger**: rekalkulasi & rekonstruksi saldo harian/bulanan dari `stock_movements` (disaster recovery) | `[DONE]` |
| F-04.8 | Kartu stok per produk (saldo awal, mutasi kronologis, saldo berjalan, nilai HPP) | `[DONE]` |
| F-04.9 | Perpetual Moving Average Costing (`product_avg_costs`) — pembaruan HPP atomik saat BPB dan snapshot HPP harian | `[DONE]` |
| F-04.10 | Sinkronisasi dan alokasi stok agregat toko vs rak fisik display & gudang secara deterministik | `[DONE]` |
| F-04.11 | Jurnal selisih stock opname otomatis saat finalisasi KKSO | `[DONE]` |

**Tipe mutasi stok (ledger):** `INITIAL_BALANCE`, `PURCHASE_RECEIPT`, `DISPLAY_LOAD`, `CASHIER_SALE`, `SALES_RETURN`, `SUPPLIER_RETURN`, `STOCK_OPNAME`, `DAMAGE_WRITE_OFF`, `TRANSFER`.

### 5.5 Demand Forecasting & Rekomendasi Restock — `F-05`

| ID | Kebutuhan | Status |
|---|---|---|
| F-05.1 | Perhitungan **Average Daily Sales (ADS)** dari penjualan 30 hari | `[DONE]` |
| F-05.2 | **Dynamic min/max stok** berbasis lead time, safety stock, dan target coverage | `[DONE]` |
| F-05.3 | **Suggested reorder qty** (dibulatkan ke `order_fraction`, minimal `min_order_qty`/MOQ) | `[DONE]` |
| F-05.4 | Parameter per produk: `lead_time_days`, `safety_stock_days`, `target_coverage_days`, `min_order_qty`, `order_fraction` | `[DONE]` |

### 5.6 Procurement & Supply Chain (Supplier, PR, PO, BPB, Retur) — `F-06`

| ID | Kebutuhan | Status |
|---|---|---|
| F-06.1 | Master **Supplier** (NPWP, PKP, termin bayar, lead time, rekening bank, kota) | `[DONE]` |
| F-06.2 | **Purchase Request (PR)** — pembuatan + alur persetujuan (PENDING → APPROVED/REJECTED → CONVERTED_TO_PO) | `[DONE]` |
| F-06.3 | **Purchase Order (PO)** — nomor `PO-YYYYMMDD-XXXX`, termin CASH/TEMPO (jatuh tempo), perhitungan pajak, cetak PO | `[DONE]` |
| F-06.4 | **Penerimaan Barang (BPB/LPB)** — verifikasi, update HPP moving average, penambahan stok + mutasi `PURCHASE_RECEIPT`, status PO (partial/received), **otomatis membentuk Hutang (AP)** bila termin TEMPO | `[DONE]` |
| F-06.5 | **Retur Pembelian (RET)** — pengembalian ke supplier, pengurangan stok, mutasi `SUPPLIER_RETURN` | `[DONE]` |
| F-06.6 | Proteksi idempotency pada BPB & retur | `[DONE]` |
| F-06.7 | Pemisahan tugas (Segregation of Duties) pada approval PR: pembuat PR tidak boleh meng-approve PR milik sendiri | `[DONE]` |
| F-06.8 | Validasi kuantitas retur BPB: qty retur tidak boleh melebihi qty diterima/sisa barang yang belum diretur | `[DONE]` |

### 5.7 Customer & Loyalty, Piutang — `F-07`

| ID | Kebutuhan | Status |
|---|---|---|
| F-07.1 | Master pelanggan: NIK, telepon (normalisasi `+62`→`0`), gender, kota, alamat | `[DONE]` |
| F-07.2 | **Tier member**: REGULAR (0%), SILVER (2%), GOLD (5%), PLATINUM (10%) dengan diskon member terstandarisasi | `[DONE]` |
| F-07.3 | **Loyalty points**: saldo poin, lifetime points, penyesuaian poin dengan catatan audit | `[DONE]` |
| F-07.4 | Statistik pelanggan: total belanja, frekuensi transaksi, tanggal terakhir belanja | `[DONE]` |
| F-07.5 | Pencarian cepat kasir berdasarkan no. HP / kode member / NIK saat membayar | `[DONE]` |

### 5.8 Accounting: General Ledger, Chart of Accounts, Laporan Keuangan, AP & AR — `F-08`

| ID | Kebutuhan | Status |
|---|---|---|
| F-08.1 | **Accounts Payable** (utang ke supplier) — pembentukan otomatis dari BPB TEMPO, jatuh tempo, sisa saldo | `[DONE]` |
| F-08.2 | **Accounts Receivable** (piutang pelanggan) — pembentukan dari penjualan kredit/piutang | `[DONE]` |
| F-08.3 | Pembayaran/cicilan (`PAY-AP-...` / `PAY-AR-...`) — validasi sisa saldo, diskon, denda, metode bayar, taut shift | `[DONE]` |
| F-08.4 | Rekalkulasi status otomatis: `BELUM_LUNAS` / `SEBAGIAN` / `LUNAS` / `DIBATALKAN` | `[DONE]` |
| F-08.5 | Ringkasan KPI eksekutif: total belum lunas + overdue (AP & AR) | `[DONE]` |
| F-08.6 | Penerimaan piutang tunai ikut menambah omset shift kasir aktif | `[DONE]` |
| F-08.7 | Bagan Akun Standar (Chart of Accounts) berbasis klasifikasi ritel 5 tipe akun (`ASET`, `KEWAJIBAN`, `EKUITAS`, `PENDAPATAN`, `BEBAN`) + dukungan akun kontra | `[DONE]` |
| F-08.8 | Buku Besar & Jurnal Umum (General Ledger) double-entry berimbang dengan filter akun, tanggal, dan ekspor | `[DONE]` |
| F-08.9 | Input saldo awal usaha & modal pemilik di backoffice | `[DONE]` |
| F-08.10 | Engine Laporan Keuangan Backoffice: Neraca (Posisi Keuangan), Laba Rugi, Perubahan Ekuitas, Arus Kas (Operasi/Investasi/Pendanaan), Catatan Atas Laporan Keuangan, dan Neraca Saldo | `[DONE]` |
| F-08.11 | Rekapitulasi PPN & e-Faktur Pajak (SPT Masa PPN) — rekonsiliasi PPN Masukan (BPB) vs PPN Keluaran (Penjualan) | `[DONE]` |

### 5.9 Promosi & Diskon — `F-09`

| ID | Kebutuhan | Status |
|---|---|---|
| F-09.1 | Tipe promosi: **DIRECT_DISCOUNT** (nominal/persen), **BUY_X_GET_Y**, **MIN_PURCHASE** | `[DONE]` |
| F-09.2 | Target promosi: produk spesifik / kategori / seluruh item, target tier member | `[DONE]` |
| F-09.3 | **Floor price protection** — harga promo tidak boleh di bawah HPP | `[DONE]` |
| F-09.4 | **Stackable** vs *best value only* saat beririsan dengan diskon member | `[DONE]` |
| F-09.5 | Simulasi dampak margin (peringatan `LOSS`/`LOW_MARGIN(<5%)` vs `SAFE`) | `[DONE]` |
| F-09.6 | `auto_price_tag` → otomatis masuk antrean cetak label harga | `[DONE]` |
| F-09.7 | Cache promosi aktif in-memory (TTL 30 detik) untuk kecepatan checkout | `[DONE]` |

### 5.10 Master Data — `F-10`

| ID | Kebutuhan | Status |
|---|---|---|
| F-10.1 | **Produk**: kode unik 8-digit otomatis (`00000001`–`99999999`), SKU, barcode, HPP, harga jual, margin, satuan, min/max stok, supplier | `[DONE]` |
| F-10.2 | Import produk via Excel/CSV (bulk import) | `[DONE]` |
| F-10.3 | **Satuan** (unit) — 16 unit standar (PCS, BKS, BTL, KG, DUS, dll) + CRUD | `[DONE]` |
| F-10.4 | **Kategori** — CRUD master kategori | `[DONE]` |
| F-10.5 | **Rak & Planogram** — CRUD rak (display vs gudang), isi produk per rak, cetak lembar planogram | `[DONE]` |
| F-10.6 | **Cabang/Store & Gudang** — tipe `STORE` / `WAREHOUSE`, profil, status operasional | `[DONE]` |
| F-10.7 | Flag kena pajak (`is_taxable`) pada master produk, konfigurasi mode tarif PPN global (Inklusif 12%), dan bulk set status PPN per kategori produk | `[DONE]` |

### 5.11 Cetakan (Struk, Label Harga, Barcode) — `F-11`

| ID | Kebutuhan | Status |
|---|---|---|
| F-11.1 | Struk termal 58mm/80mm via perintah ESC/POS diam-diam (winspool direct silent print tanpa dialog pop-up saat checkout & reprint F10) — barcode Code-128, cash drawer kick, auto-cut | `[DONE]` |
| F-11.2 | Template nota termal user-defined (58mm & 80mm): lebar kolom, header/footer, visibilitas tiap elemen | `[DONE]` |
| F-11.3 | **Price Tag Queue** — antrean otomatis saat harga berubah/promo, satu-klik cetak, status PENDING/PRINTED | `[DONE]` |
| F-11.4 | Cetak label harga 3 mode: thermal roll (58/80mm), **TSPL label printer** (TSC/Xprinter/Zebra), **A4 sheet** (HTML grid 4 & 6 kolom bergaris potong putus-putus dan border solid) dieksekusi secara asinkron (non-blocking) di background thread | `[DONE]` |
| F-11.5 | **Cetak barcode produk** + handbook kasir (untuk produk tanpa barcode pabrik) | `[DONE]` |
| F-11.6 | Arsip struk lokal per bulan di `receipts/` | `[DONE]` |
| F-11.7 | Preview cetak struk proporsional 425px (`ReceiptTemplateDialog`) dengan form scroll-free dan status printer honesty (cek fisik hardware via ESC/POS) | `[DONE]` |

### 5.12 Laporan & Ekspor — `F-12`

| ID | Kebutuhan | Status |
|---|---|---|
| F-12.1 | Laporan Penjualan & Transaksi Kasir (filter tanggal/shift/kasir/pelanggan, cetak ulang) | `[DONE]` |
| F-12.2 | Laporan Kartu Stok per produk | `[DONE]` |
| F-12.3 | Rekap Mutasi Stok (matriks: saldo awal, pembelian, retur, opname, transfer) | `[DONE]` |
| F-12.4 | Laporan Hasil KKSO (arsip & riwayat audit fisik) | `[DONE]` |
| F-12.5 | Laporan Pembelian & Penerimaan Barang (BPB), Retur Pembelian, Retur Penjualan | `[DONE]` |
| F-12.6 | Ekspor **CSV UTF-8-BOM** (delimiter `;` — ramah Excel Indonesia) untuk seluruh laporan | `[DONE]` |
| F-12.7 | Ekspor **XLSX** (openpyxl, dengan styling) pada modul inventori & keuangan | `[DONE]` |
| F-12.8 | Paginasi server-side (15/25/50/100/Semua) dengan guard performa >500 baris | `[DONE]` |
| F-12.9 | Sanitasi CSV injection pada seluruh ekspor data (tambah tanda kutip tunggal `'` pada cell berawalan `=`, `+`, `-`, `@`) | `[DONE]` |
| F-12.10 | Laporan Keuangan Backoffice (Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, Catatan) dengan ekspor multi-sheet XLSX dan cetak HTML preview | `[DONE]` |

### 5.13 Dashboard KPI & Notifikasi — `F-13`

| ID | Kebutuhan | Status |
|---|---|---|
| F-13.1 | Dashboard ringkasan: omset hari ini (per metode bayar), jumlah transaksi, kasir aktif, 7-hari tren, sebaran kategori | `[DONE]` |
| F-13.2 | Top-10 produk terlaris, produk stok kritis, antrean price tag, transaksi terkini | `[DONE]` |
| F-13.3 | **Notifikasi Telegram** (11 kategori): aktivasi, penjualan, buka/tutup shift, EOD, EOM, BPB, retur beli, retur jual, low stock, laporan backup | `[DONE]` |

---

## 6. Persyaratan Non-Fungsional

### 6.1 Keamanan
| NFR | Kebutuhan | Status |
|---|---|---|
| NFR-01 | Autentikasi JWT (HS256), token 24 jam, `SECRET_KEY` wajib non-default (fail-fast) | `[DONE]` |
| NFR-02 | Enkripsi kata sandi bcrypt (trunkasi 72 byte) | `[DONE]` |
| NFR-03 | Otorisasi RBAC backend (permission keys) — menyembunyikan tombol bukanlah *security control* | `[DONE]` |
| NFR-04 | Restore & factory-reset hanya `Admin` + wajib input ulang kata sandi | `[DONE]` |
| NFR-05 | Kredensial MySQL tersembunyi dari proses list saat backup (temp `.cnf` 0600, dihapus pasca eksekusi) | `[DONE]` |
| NFR-06 | Lisensi hardware-locked dengan *digital signature* anti-tamper | `[DONE]` |

### 6.2 Kinerja
| NFR | Kebutuhan | Status |
|---|---|---|
| NFR-07 | UI bebas *freeze*: seluruh I/O jaringan di background daemon thread, update via `root.after` | `[DONE]` |
| NFR-08 | HTTP connection pooling (`requests.Session`) → latensi ~1–3 ms/request | `[DONE]` |
| NFR-09 | Row-level lock 2–5 ms; kasir lain menjual item berbeda tanpa gangguan | `[DONE]` |
| NFR-10 | Indeks komposit performa (transaksi, detail transaksi, saldo harian/bulanan) via DDL online | `[DONE]` |
| NFR-11 | Cache promosi aktif 30 detik untuk checkout | `[DONE]` |

### 6.3 Keandalan & Pemulihan Bencana
| NFR | Kebutuhan | Status |
|---|---|---|
| NFR-12 | Cadangan ganda **MySQL + SQLite** dengan checksum **SHA-256 sidecar** | `[DONE]` |
| NFR-13 | Verifikasi restore di **database uji terisolasi** sebelum dinyatakan sah | `[DONE]` |
| NFR-14 | *Pre-restore safety net* (backup kondisi sekarang dulu; gagal = restore dibatalkan) | `[DONE]` |
| NFR-15 | Penjadwalan backup otomatis via **Windows Task Scheduler** (default DAILY 23:00) + pre-flight health check MySQL + notifikasi Telegram | `[DONE]` |
| NFR-16 | Kebijakan retensi otomatis (default 14 file / 30 hari per tipe DB) | `[DONE]` |
| NFR-17 | Operasi offline + sinkronisasi dua arah dengan idempotensi | `[DONE]` |
| NFR-18 | Self-healing ledger inventori (rekalkulasi dari `stock_movements`) | `[DONE]` |

### 6.4 Kepatuhan & Auditabilitas
| NFR | Kebutuhan | Status |
|---|---|---|
| NFR-19 | Rantai audit mutasi stok lengkap (`stock_movements` + alasan/user/ref) | `[DONE]` |
| NFR-20 | *Data locking* bergradasi: Shift → Hari (Z) → Bulan (EOM) | `[DONE]` |
| NFR-21 | Pelacak waktu (anti *clock rollback*) pada lisensi | `[DONE]` |

---

## 7. Persyaratan Data

### 7.1 Ringkasan Skema (MySQL `pos_inventory_db`)

**43 tabel** terbagi dalam kelompok berikut:

| Kelompok | Tabel Inti |
|---|---|
| **Akses & Organisasi** | `roles`, `users`, `warehouses_stores`, `pos_terminals` |
| **Katalog & Planogram** | `categories`, `units`, `racks_shelves`, `products`, `suppliers` |
| **Stok & Mutasi** | `product_stocks` (uq `store+produk+rak`), `stock_movements`, `daily_stock_balances`, `monthly_stock_balances`, `product_avg_costs` (Moving Average Costing) |
| **Promosi & Label** | `promotions`, `price_tag_queues` |
| **Pelanggan & Loyalty** | `customers` |
| **Shift & Kas** | `shift_logs`, `cash_movements` |
| **Transaksi** | `transactions` (idempotency_key unik, flag PPN & rincian DPP/Pajak), `transaction_details` (ekstraksi PPN baris & diskon) |
| **Stock Opname (KKSO)** | `stock_opname_sessions`, `stock_opname_items`, `stock_opname_revisions` |
| **Procurement** | `purchase_requests` (+detail), `purchase_orders` (+detail), `goods_receipts` (+detail), `purchase_returns` (+detail) |
| **Retur Penjualan** | `sales_returns` (+detail) |
| **Hutang & Piutang (AP/AR)** | `accounts_payable` + `payable_installments`, `accounts_receivable` + `receivable_installments` |
| **Buku Besar & Keuangan (GL)** | `accounts` (Chart of Accounts / CoA), `journal_entries` (Header Jurnal), `journal_lines` (Baris Debit/Kredit Double-Entry) |
| **Penutupan Periode** | `daily_closings` (Z-Report, auto-close flag, rekonsiliasi PPN), `monthly_closings` (EOM, snapshot saldo) |

### 7.2 Aturan Data Penting
- Kode dokumen bisnis unik berformat: `PR/PO/BPB/RET/SRET/AP/AR/PAY-AP/PAY-AR-YYYYMMDD-XXXX`, `Z-EOD-{store}-{date}`, `EOM-{year}{month}`, `JV-YYYYMMDD-XXXX` (Jurnal Voucher).
- Unique constraint ganda pada saldo harian/bulanan per `(store, product, periode)`.
- Seluruh nilai uang memakai `Numeric(15,2)`; perhitungan keuangan "decimal-safe" (bukan float).
- Skema versi dijaga lewat `ensure_schema_migrations()` saat startup (migrasi kolom/enum/indeks idempoten).

---

## 8. Lisensi & Aktivasi

| Fitur | Keterangan |
|---|---|
| Mode | **Hardware-locked perpetual license** + **30 hari trial** |
| Hardware ID | Fingerprint multi-NIC (`uuid.getnode` + seluruh MAC via getmac/ipconfig), toleran pergantian adapter Wi-Fi/LAN |
| Kunci aktivasi | 5-blok `MT02-XXXX-XXXX-XXXX-XXXX` (dari kode aplikasi, panjang nama+telepon, karakter nama, tanggal install, hash HWID) |
| Signature | **Kriptografi Asimetris Ed25519** digital signature anti-tamper (private key offline pada generator lisensi, public key embedded di client app, verifikasi integritas file `tokoku.lic` & registry) |
| Penyimpanan | Dual: Windows Registry (`HKCU\Software\EMSSoft\TOKOKU`) **dan** file backup `C:\ProgramData\EMSSoft\TOKOKU\tokoku.lic` + `<AppDir>\tokoku.lic` |
| Self-healing | Registry terhapus (mis. cleaner) → di-restore dari file backup dan sebaliknya |
| Anti-rollback | Token trial tersembunyi + `LastRunDate`; deteksi manipulasi waktu komputer → lisensi EXPIRED |
| Generator | Tool developer terpisah (`license_tools/`), PIN-gated, riwayat penerbitan tersimpan |

---

## 9. Notifikasi Real-time (Telegram)

Backend bot Telegram dengan `ThreadPoolExecutor` (max 5 pekerja) meneruskan **11 kategori event**:

| Kategori | Event |
|---|---|
| `notify_activation` | Aktivasi lisensi permanen |
| `notify_sales` | Setiap transaksi kasir (toko, nomor, kasir, total, metode) |
| `notify_shift_open` | Shift baru dibuka |
| `notify_shift_close` | X-Report: durasi, omset, kas aktual vs ekspektasi, selisih, split metode |
| `notify_eod` | Z-Report tutup hari |
| `notify_eom` | Tutup bulan (omset, transaksi, nilai inventori) |
| `notify_goods_receipt` | Penerimaan barang supplier |
| `notify_purchase_return` | Retur pembelian |
| `notify_sales_return` | Retur/refund konsumen |
| `notify_low_stock` | Stok di bawah minimum |
| `notify_backup` | Hasil backup otomatis MySQL & SQLite |

Penerima dapat dikonfigurasi (chat ID, nama, peran, toggle per kategori); akun developer bersifat permanen dan selalu menerima.

---

## 10. Alur End-to-End (Contoh Siklus Utama)

### 10.1 Siklus Pembelian Stok → Penjualan → Retur (Ringkas)
```
Supervisor/Gudang buat Purchase Request (PR)
  → Manager/Supervisor setujui PR (APPROVED)
  → Staf buat Purchase Order (PO), termin CASH atau TEMPO (→ Hutang jatuh tempo)
  → Barang tiba → Penerimaan BPB: verifikasi qty & harga, tambah stok Gudang, mutasi PURCHASE_RECEIPT
  → Staf Gudang Replenish: pindah stok Gudang → Rak Display (DISPLAY_LOAD)
  → Kasir jual via POS: scan barcode → checkout (anti-overselling) → struk thermal
  → Konsumen retur → Sales Return (SRET): restock otomatis + penyesuaian shift
  → Barang rusak/expired → Retur Pembelian (RET) ke supplier / Damage Write-off
  → Tutup Shift → X-Report
  → Tutup Hari → Z-Report + kunci hari + snapshot saldo harian
  → Akhir bulan → Tutup Buku (EOM) + snapshot & kunci saldo bulanan
```

### 10.2 Skenario Bisnis Kunci
1. **Kasir vs Kasir (stok tersisa 1):** kasir pertama checkout berhasil (sisa 0); kasir kedua gagal dengan pesan informatif — *anti-overselling*.
2. **Jaringan mati:** backend beralih ke SQLite; penjualan tercatat `is_synced=false`; koneksi pulih → upload otomatis ke MySQL + mirror master data turun.
3. **Restore salah file:** sistem menolak bila SHA-256 tidak cocok; membuat safety net sebelum menimpa; memvalidasi keutuhan tabel pasca-restore.
4. **Penutupan manipulatif:** data hari/bulan yang sudah `LOCKED` tidak dapat diubah.

---

## 11. Panduan Instalasi & Penggunaan

### 11.1 Kebutuhan Sistem
- **Sistem Operasi**: Windows 10 / 11 (64-bit).
- **Python**: versi 3.10 hingga 3.13.
- **Database Server**: MySQL 8.0+ atau MariaDB 10.4+ (misal via XAMPP / Laragon) — bersifat sebagai sumber kebenaran; mode offline tetap berjalan tanpa server.
- **Perangkat keras opsional**: printer thermal ESC/POS 58/80mm, label printer TSPL, dan scanner barcode USB/Bluetooth untuk fitur cetak & pindai.

### 11.2 Konfigurasi Database & Lingkungan (`.env`)
Pastikan database MySQL bernama `pos_inventory_db` telah dibuat, lalu sesuaikan file `.env`:
```env
DATABASE_URL=mysql+pymysql://root:@localhost:3306/pos_inventory_db
SECRET_KEY=<wajib diubah - non-default>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440
APP_NAME=TOKOKU POS & Retail Inventory
HOST=0.0.0.0
PORT=8000
DEBUG=True
```

### 11.3 Virtual Environment & Dependensi
```powershell
.\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 11.4 Inisialisasi Database & Seeder Data Awal
```powershell
python init_db.py
```

### 11.5 Menjalankan Aplikasi Desktop Kasir
```powershell
python desktop_app.py
```
*(Atau cukup **double-click `run_pos.bat`** di Windows Explorer. `desktop_app.py` secara otomatis menjalankan server backend FastAPI di latar belakang bila belum berjalan.)*

| Skrip / Entry Point | Fungsi |
|---|---|
| `desktop_app.py` | Entry point desktop — auto-start backend di daemon thread + meluncurkan `MainWindow` |
| `main.py` | Aplikasi server FastAPI (lifespan: buat skema, jalankan migrasi idempoten, mirror ke SQLite) |
| `run.py` | Launcher `uvicorn` — mencetak URL server & Swagger |
| `init_db.py` | Inisialisasi skema database + seeder master data & akun demo |
| `run_pos.bat` | Batch 1-klik menjalankan aplikasi desktop (aktivasi venv) |
| `run_migration_tool.bat` | Meluncurkan tool migrasi data produksi (EXE bila tersedia, fallback Python) |

### 11.6 Daftar Tombol Pintas (Keyboard Shortcuts)

| Tombol | Fungsi Pintas Kasir |
|---|---|
| `F1` | Buka / kembali ke Layar Kasir POS Terminal |
| `F2` | Fokus langsung ke kolom pemindaian barcode |
| `F4` | Pilih metode pembayaran Tunai (Cash) |
| `F8` | Pilih metode pembayaran QRIS |
| `F9` | Pilih metode pembayaran Kartu Debit / EDC (di layar POS: fokus kolom pelanggan/member) |
| `F11` | Toggle mode kiosk / layar penuh kasir |
| `F12` / `Enter` | Eksekusi selesaikan pembayaran transaksi |
| `Delete` | Hapus item terpilih di keranjang belanja |
| `Esc` | Tutup dialog modal / kembali ke halaman utama |

> Implementasi: binding global di `desktop/main_window.py`, binding konteks POS di `desktop/views/pos_view.py`, dan binding dialog bayar di `desktop/views/payment_dialog.py`.

### 11.7 Struktur Direktori Proyek

```
TOKOKU/
├── app/                            # Backend REST API Server (FastAPI + SQLAlchemy)
│   ├── routers/                    # 16 router: auth, store, terminal, product, customer,
│   │   │                           # inventory, procurement, shift, pos, eod, dashboard,
│   │   │                           # sync, settings, accounting, financial, license (170 endpoint)
│   ├── services/                   # inventory_ledger_service.py (SSOT mutasi stok & saldo)
│   ├── utils/                      # db_retry.py, money.py, timezone.py (WIB canonical helper)
│   ├── templates/                  # mobile_opname.html (input KKSO via HP)
│   ├── auth.py  config.py  database.py  models.py (43 tabel ORM)  schemas.py
│   ├── seed_data.py  sync_service.py  permissions_registry.py (52 izin dalam 9 grup)
├── desktop/                        # Frontend Desktop Native Client (CustomTkinter)
│   ├── views/                      # 63 file view/dialog (68 fitur menu, 94 kelas form/dialog:
│   │   │                           # POS, shift, EOD/EOM, KKSO, procurement, AP/AR, laporan,
│   │   │                           # backup/restore, RBAC, lisensi, CoA, GL, Laporan Keuangan, dll.)
│   ├── utils/                      # barcode_generator.py (Code-128)
│   ├── api_client.py (161 metode)  config.py  main_window.py  styles.py  locale_id.py
│   ├── button_helper.py (default 'md')  spacing.py (token SP_14)
│   ├── license_core.py (Ed25519)  telegram_notifier.py  thermal_printer.py
│   ├── receipt_formatter.py  export_helper.py (CSV sanitization anti-formula injection)
├── desktop_app.py                  # Entry point utama aplikasi desktop POS (auto-start daemon backend)
├── main.py                         # Entry point server REST API (lifespan: DDL 43 tabel, migrasi idempoten)
├── run.py                          # Launcher uvicorn
├── init_db.py                      # Inisialisasi database & seeder
├── run_pos.bat  run_migration_tool.bat     # Batch 1-klik Windows
├── tools/                          # backup_db.py, windows_task_scheduler.py, generate_routing_map.py
├── migrations/                     # 001_add_performance_indexes.sql + migrate_indexes.py
├── migration_tools/                # Alat migrasi data sistem lama (GUI + runner + audit + schema mapper)
├── license_tools/                  # Generator lisensi Ed25519 (program terpisah, PIN-gated)
├── _archive/                       # Kode & artefak lama yang diarsipkan
├── tests/                          # Suite pengujian komprehensif pytest
├── docs/                           # Dokumentasi sistem (ERD, PRD, ROUTING_MAP, BACKEND, FRONTEND, dll.)
├── backups/                        # File backup + pre_restore_safety/
├── receipts/                       # Arsip struk termal per bulan
├── logs/                           # Log backup terjadwal, audit log, dll.
├── station_config.json             # Identitas & konfigurasi station POS
├── backup_schedule_config.json     # Jadwal & retensi backup otomatis
├── sync_metadata.json              # Status sinkronisasi offline
├── requirements.txt                # Daftar dependensi Python
└── PRD.md                          # Dokumen ini
```

---

## 12. Backlog & Status Penyelesaian

### 12.1 Status Item Perbaikan & Fitur Utama

| # | Item | Status | Detail Catatan Rilis |
|---|---|---|---|
| K-01 | **Konsistensi diskon tier** | `[RESOLVED]` | Diskon tier distandarkan: kolom customer record (`discount_percent`) menjadi SSOT (default SILVER 2%, GOLD 5%, PLATINUM 10%), dengan fallback `tier_discount_map` di checkout POS. |
| K-02 | **Password `spv1`** | `[RESOLVED]` | Diseragamkan dan terdokumentasi jelas (`spv123` / `spv12345` sesuai konfigurasi seeder). |
| K-03 | **Nama database** | `[RESOLVED]` | Standarisasi nama database ke `pos_inventory_db` di `.env`, seeder, script backup, dan dokumentasi. |
| K-04 | **Forecasting UX** | `[PARTIAL]` | Logika forecast 30 hari aktif di API produk; antarmuka rekomendasi belanja bertahap diintegrasikan. |
| K-05 | **Restore SQLite transaksi terinkremen** | `[DONE]` | Sinkronisasi dua arah dengan idempotensi dan tracking `is_synced` aktif untuk mode offline fallback. |
| K-06 | **Migrasi skema formal** | `[DONE]` | Migrasi idempoten saat startup (`ensure_schema_migrations`) menangani 43 tabel, DDL kolom baru, indeks komposit, dan data seeder CoA otomatis. |
| K-07 | **Mesin Akuntansi & Laporan Keuangan** | `[RESOLVED]` | Full Double-Entry General Ledger, Chart of Accounts, Moving Average Costing, Laporan Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, dan Catatan Laporan Keuangan telah diimplementasikan lengkap. |
| K-08 | **Granular RBAC Backend** | `[RESOLVED]` | 100% dari 170 endpoint backend telah beralih dari legacy `require_role` ke `require_permission` berbasis 52 permission key granular dalam 9 grup. |
| K-09 | **Kepatuhan Pajak PPN 12% Ritel** | `[RESOLVED]` | Fase 1–5 selesai: flag `is_taxable`, ekstraksi DPP ritel inklusif, rincian nota belanja, dan SPT Masa PPN 1111 Formulir AB/A2. |

### 12.2 Batasan Versi Saat Ini
- Target OS: **Windows** (pelacak printer winspool, Task Scheduler, registry lisensi).
- Cetak label TSPL & struktur thermal mengandalkan driver/printer terpasang di workstation.
- Belum ada integrasi cloud / akses berbasis browser penuh (halaman `/mobile/opname` tersedia untuk KKSO via HP).

---

## 13. Kriteria Penerimaan & Metrik Sukses

### 13.1 Kriteria Penerimaan (Umum)
1. Seluruh persyaratan fungsional `[DONE]` di atas dapat dijalankan tanpa kegagalan pada konfigurasi minimum (Windows 10, Python 3.10–3.13, MySQL 8.0).
2. Uji terotomatisasi (pytest) untuk modul kritis (POS checkout, EOD/opname, AP/AR, backup/restore, lisensi, RBAC) **hijau**.
3. Skenario anti-overselling (Bab 10.2 dan K-01) terverifikasi: tidak ada stok negatif pada uji beban kasir paralel.
4. Restore database terverifikasi SHA-256 + safety net; proses gagal tidak menghapus data eksisting.
5. Operasi offline–online berhasil menyinkronkan tanpa duplikasi (idempotent).

### 13.2 Metrik Sukses Produk
| Metrik | Target |
|---|---|
| Latensi request API (connection pool aktif) | ~1–3 ms |
| Durasi lock stok per transaksi | 2–5 ms |
| UI respons saat I/O (tanpa freeze) | 0 ms (background threading) |
| Zero stok negatif / zero overselling | 100% |
| Keberhasilan backup otomatis | ≥ 99% (dengan pre-flight check) |
| Waktu pemulihan data (restore) | < 15 menit untuk 1 GB dump |

---

## 14. Lampiran

### 14.1 Akun Demo Default

| Username | Password | Role |
|---|---|---|
| `admin` | `admin123` | Administrator (hak penuh) |
| `kasir1` | `kasir123` | Cashier |
| `spv1` | `spv12345` | Supervisor *(lihat K-02)* |
| `gudang1` | `gudang123` | Warehouse |

### 14.2 Konfigurasi Lingkungan (`.env`)
```env
DATABASE_URL=mysql+pymysql://root:@localhost:3306/pos_inventory_db
SECRET_KEY=<wajib diubah - non-default>
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=1440
APP_NAME=TOKOKU POS & Retail Inventory
HOST=0.0.0.0
PORT=8000
DEBUG=True
```

### 14.3 Konfigurasi Station (`station_config.json`)
`server_url`, `station_id`/`station_name`, `store_id`/`store_name`, kredensial MySQL, `theme`, `printer_name`, `receipt_paper_size` (58/80mm), `scanner_port`, template nota terpilih, dan konfigurasi Telegram (token + daftar penerima + toggle kategori).

### 14.4 Konfigurasi Penjadwalan Backup (`backup_schedule_config.json`)
`enabled`, `frequency` (DAILY/WEEKLY), `time`, `backup_mysql`, `backup_sqlite`, `verify_mysql`, `destination_dir`, `retention_enabled` / `retention_max_files` / `retention_days`, `telegram_notification`, plus status runtime `last_run`/`last_status`/`last_error`.

### 14.5 Glosarium
| Istilah | Arti |
|---|---|
| **KKSO** | *Keadaan/Kontrol Stok Opname* — audit hitung fisik stok |
| **BPB / LPB** | Bukti/Laporan Penerimaan Barang |
| **X-Report** | Laporan per shift kasir |
| **Z-Report** | Laporan tutup hari (EOD) |
| **EOD / EOM** | *End of Day / End of Month* |
| **ADS** | *Average Daily Sales* |
| **MOQ / HPP** | *Minimum Order Quantity* / Harga Pokok Penjualan |
| **AP / AR** | *Accounts Payable* (utang) / *Accounts Receivable* (piutang) |
| **HID** | *Human Interface Device* — scanner barcode USB/Bluetooth |

---
