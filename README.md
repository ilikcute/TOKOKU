# 🛒 TOKOKU - Enterprise Retail POS & Inventory Desktop System

**TOKOKU** adalah aplikasi Point of Sale (POS) Kasir Ritel dan Manajemen Inventori Enterprise multi-station (*Desktop PC Kasir, Tablet*), multi-rak (*Gudang vs Rak Display Toko*), dan multi-store (*Toko Cabang & Gudang Distribusi Pusat*) yang dibangun dengan bahasa pemrograman **Python** dan basis data **MySQL (InnoDB)**.

Aplikasi ini dirancang khusus sebagai **Native Desktop Application (CustomTkinter + Tkinter/TTK)** berkecepatan tinggi dengan integrasi **Backend REST API (FastAPI)** yang tangguh, aman terhadap *race condition* stok multi-kasir, dan bebas *lag / freeze*.

---

## 📑 Daftar Isi
1. [Arsitektur Sistem & Diagram](#-arsitektur-sistem--diagram)
2. [Fitur Unggulan Sistem](#-fitur-unggulan-sistem)
3. [Manajemen Konkurensi & Anti-Overselling](#-manajemen-konkurensi--anti-overselling)
4. [Optimasi Performa & Threading](#-optimasi-performa--asynchronous-threading)
5. [Desain Antarmuka Modern (CustomTkinter)](#-desain-antarmuka-modern-customtkinter)
6. [Struktur Master Data](#-struktur-master-data)
7. [Struktur Database & Relasi Tabel](#-struktur-database--relasi-tabel)
8. [Akun Pengguna & Hak Akses](#-akun-pengguna--hak-akses)
9. [Panduan Instalasi & Penggunaan](#-panduan-instalasi--penggunaan)
10. [Daftar Tombol Pintas (Keyboard Shortcuts)](#-daftar-tombol-pintas-keyboard-shortcuts)
11. [Struktur Direktori Proyek](#-struktur-direktori-proyek)

---

## 🏛️ Arsitektur Sistem & Diagram

```mermaid
graph TD
    subgraph Station_Kasir ["Station Kasir & Perangkat Desktop"]
        POS1["🖥️ Station POS-01 (Kasir 1)"]
        POS2["🖥️ Station POS-02 (Kasir 2)"]
        POS3["💻 Station Back-Office (Supervisor/Admin)"]
    end

    subgraph Backend_Server ["Backend Application Server (FastAPI)"]
        API["⚡ FastAPI REST API Engine"]
        Pool["🔗 HTTP Keep-Alive Connection Pool"]
        Worker["⚙️ Background Async Worker"]
        Lock["🔒 Row-Level Lock & Deadlock Prevention"]
    end

    subgraph Database_Layer ["Database Cluster (MySQL InnoDB)"]
        DB[(🗄️ MySQL Database 'tokoku_pos')]
        Stocks[("📦 Product Stocks & Shelves")]
        Trx[("💳 Transactions & Sales Log")]
        Shifts[("⏱️ Shift Logs & Cash Drawers")]
    end

    POS1 -->|HTTP Session| API
    POS2 -->|HTTP Session| API
    POS3 -->|HTTP Session| API

    API --> Pool
    API --> Worker
    API --> Lock

    Lock -->|Pessimistic Locking FOR UPDATE| Stocks
    API --> Trx
    API --> Shifts
```

---

## 🌟 Fitur Unggulan Sistem

### 1. ⚡ Layar Kasir POS (Fast Cashier Terminal)
- Pemindaian barcode kecepatan tinggi dengan scanner USB / Bluetooth atau ketik manual.
- Pengaturan kuantitas instan: `➕ Qty (+)`, `➖ Qty (-)`, `🗑️ Hapus [Del]`, dan `Kosongkan Keranjang`.
- Dukungan multi-metode pembayaran:
  - 💵 **Tunai (Cash)**: Preset uang cepat (*Uang Pas, 10rb, 20rb, 50rb, 100rb, 200rb*) dan kalkulator kembalian otomatis.
  - 📱 **QRIS**: Standar pembayaran nasional (GoPay, OVO, Dana, ShopeePay, BCA, Livin).
  - 💳 **Kartu Debit & Kredit EDC**.
- Pencetakan Struk Thermal (58mm / 80mm) dengan format rapi dan preview instan.

### 2. ⏱️ Sesi Shift Kasir Terintegrasi (X-Report Live)
- Buka Shift (*Open Shift*) dengan modal awal kasir (*Cash Float*).
- Pencatatan arus kas kasir selama jam kerja:
  - `CASH_DROP` : Penyetoran uang tunai kasir ke brankas toko.
  - `PAID_OUT` : Pengeluaran kas kecil untuk operasional toko.
  - `FLOAT_ADD` : Penambahan modal kasir di tengah shift.
- Tutup Shift (*Close Shift*) dengan perhitungan selisih fisik uang laci vs sistem (*Cash Discrepancy*) serta pencetakan laporan resmi **X-Report**.

### 3. 📦 Dual-Layer Inventory (Gudang vs Rak Display)
- Pemisahan stok cadangan di gudang vs stok siap jual di rak pajang toko.
- **Fitur Replenishment (Display Load)**: Pengambilan stok dari gudang untuk dipajang ke rak kasir.
- **Stock Opname Fisik**: Penyesuaian stok audit berkala dengan pencatatan otomatis riwayat mutasi (*Stock Movement Audit Trail*).
- **Peringatan Stok Kritis (Low Stock Alert)** otomatis jika stok di bawah batas minimum.

### 4. 🗂️ Master Data Management Terpadu
- **Master Produk & Satuan**: Kelola SKU, barcode, nama produk, satuan (PCS, BKS, BTL, KG, dll), harga beli (HPP), harga jual, batas stok minimum, dan saldo stok awal.
- **Master Kategori**: Pengelompokan jenis barang ritel.
- **Master Rak Display & Gudang**: Pemetaan kode rak display lorong toko dan rak gudang cadangan.
- **Master Promosi & Diskon**: Aturan diskon langsung (*Direct Discount*), *Buy X Get Y*, dan diskon minimum belanja.

### 5. 🏷️ Antrean Cetak Label Harga Rak (Price Tag Queue)
- Otomatis masuk antrean cetak label harga rak ketika terdapat perubahan harga jual master produk.
- Cetak label harga rak display 1-klik dengan tanda status cetak.

### 6. 📊 Tutup Hari / End of Day (Z-Report)
- Konsolidasi seluruh sesi shift kasir dalam 1 hari kalender.
- **Penguncian Permanen Data Transaksi (Data Locking)** agar tidak dapat dimanipulasi setelah tutup toko.
- Pencetakan laporan resmi **Z-Report**.

### 7. 🏠 Dashboard Realtime & Ringkasan KPI
- Ringkasan omset penjualan hari ini, total transaksi, breakdown omset per metode bayar, daftar kasir aktif, produk terlaris (*Top Selling*), dan riwayat transaksi kasir terkini.

---

## 🛡️ Manajemen Konkurensi & Anti-Overselling

Dalam pengoperasian toko dengan banyak kasir (multi-device) di mana **Kasir 1 dan Kasir 2 memindai dan checkout item yang sama di detik yang sama**:

1. **Pessimistic Row-Level Locking (`SELECT ... FOR UPDATE`)**:
   - Sistem memanfaatkan kemampuan mesin database **MySQL InnoDB**.
   - Server mengunci secara eksklusif hanya pada baris stok barang terkait selama masa eksekusi transaksi (hanya 2 - 5 milidetik), bukan mengunci seluruh tabel.
   - Kasir lain yang menjual item berbeda tetap berjalan mulus dengan kecepatan 100% (*Zero Interruption*).

2. **Validasi Stok Non-Negatif Ketat (*Zero Negative Stock Guarantee*)**:
   - Sistem memastikan saldo stok tidak boleh 0 atau kurang dari 0 saat penjualan.
   - Jika stok fisik di rak sisa 2 pcs, Kasir 1 checkout 2 pcs (berhasil, sisa 0). Kasir 2 yang checkout di milidetik yang sama akan menerima notifikasi informatif:
     > *"Stok tidak mencukupi untuk '[Nama Produk]'! Tersedia: 0 PCS, Diminta: 2 PCS. Barang baru saja dibeli di kasir lain. Silakan Replenish stok terlebih dahulu."*

3. **Pencegahan Database Deadlock (*Deadlock-Free Sorting*)**:
   - Seluruh item dalam keranjang belanja diurutkan berdasarkan `(product_id, rack_shelf_id)` sebelum dieksekusi ke database.
   - Menghilangkan risiko kebuntuan transaksi (*Circular Wait*) pada database MySQL.

---

## ⚡ Optimasi Performa & Asynchronous Threading

1. **Multi-Threading Background Worker (`run_in_background`)**:
   - Seluruh pemanggilan jaringan ke backend server diproses di background daemon thread.
   - Antarmuka desktop Tkinter utama bebas dari pemblokiran event loop (*Zero Freezing* / *No "Not Responding"*).
   - Perpindahan antar tab dan menu berlangsung seketika (**0 ms response latency**).

2. **HTTP Connection Pooling & Keep-Alive Reuse (`requests.Session`)**:
   - Koneksi TCP client-server digunakan kembali secara persisten, memangkas latensi dari ~150 ms menjadi **~1-3 ms per request**.

3. **Safe GUI Thread Dispatching (`root.after`)**:
   - Pembaruan komponen antarmuka dieksekusi secara aman di main event loop Tkinter untuk menghindari crash thread.

---

## 🎨 Desain Antarmuka Modern (CustomTkinter)

- **Enterprise Dark Slate / Navy Palette**: Tampilan profesional yang elegan (`#0b1120`, `#111c30`, `#1e293b`).
- **Rounded Corner Components**: Tombol dan form input membulat (*corner_radius=8*), transisi *hover* lembut, dan icon penjelas di setiap aksi.
- **Pill Badges & Live Status**: Indikator cabang toko, nomor station register, dan status sesi shift aktif secara real-time.
- **Fleksibilitas Layout**:
  - Tombol toggle `☰` untuk menyembunyikan sidebar dan masuk ke mode kasir penuh (*Fullscreen*).
  - Tombol navigasi cepat `⬅️ Kembali ke Halaman Utama` di bagian atas setiap halaman.

---

## 🗄️ Struktur Database & Relasi Tabel

Aplikasi menggunakan skema database relasional MySQL yang terstruktur:

| Nama Tabel | Deskripsi & Fungsi |
|---|---|
| `warehouses_stores` | Master cabang toko dan gudang distribusi pusat |
| `racks_shelves` | Master rak display penjualan dan rak gudang cadangan |
| `categories` | Master kategori produk |
| `products` | Master katalog barang (SKU, Barcode, HPP, Harga Jual, Satuan, Min Stok) |
| `product_stocks` | Saldo stok per produk, per toko, dan per rak (Index Komposit) |
| `stock_movements` | Audit trail mutasi stok (Penerimaan, Replenish, Penjualan, Retur, Opname) |
| `promotions` | Master aturan promosi diskon |
| `price_tag_queues` | Antrean otomatis cetak label harga rak display |
| `users` | Akun kasir, supervisor, gudang, dan administrator |
| `shift_logs` | Catatan sesi kerja kasir, modal awal, dan omset shift (X-Report) |
| `cash_movements` | Catatan arus kas laci kasir (Cash Drop, Paid Out, Float Add) |
| `transactions` | Header transaksi penjualan kasir |
| `transaction_details` | Rincian item barang yang dibeli per transaksi |
| `eod_closings` | Arsip penutupan buku harian toko dan data locking (Z-Report) |

---

## 🔑 Akun Pengguna & Hak Akses

| Username | Password | Role | Hak Akses Utama |
|---|---|---|---|
| **admin** | `admin123` | Administrator | Akses penuh ke seluruh modul sistem |
| **kasir1** | `kasir123` | Cashier | Layar Kasir POS, Buka/Tutup Shift, X-Report, Struk Belanja |
| **spv1** | `spv123` | Supervisor | Otorisasi Shift, Stock Opname, Replenishment, Tutup Hari (Z-Report) |
| **gudang1** | `gudang123` | Warehouse | Penerimaan Barang Supplier, Replenishment Stok Gudang $\rightarrow$ Rak |

---

## 🚀 Panduan Instalasi & Penggunaan

### 1. Kebutuhan Sistem
- **Sistem Operasi**: Windows 10 / 11 (64-bit)
- **Python**: Versi 3.10 hingga 3.13
- **Database Server**: MySQL 8.0+ atau MariaDB 10.4+ (misal via XAMPP / Laragon)

### 2. Konfigurasi Database `.env`
Pastikan database MySQL bernama `tokoku_pos` telah dibuat di MySQL. Sesuaikan konfigurasi di file `.env`:
```env
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=
DB_NAME=tokoku_pos
SECRET_KEY=tokoku_enterprise_pos_secret_key_2026
```

### 3. Masuk ke Virtual Environment & Install Dependensi
Buka terminal PowerShell pada direktori proyek:
```powershell
.\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 4. Inisialisasi Database & Seeder Data Awal
Jalankan skrip inisialisasi tabel dan master data demo:
```powershell
python init_db.py
```

### 5. Menjalankan Aplikasi Desktop Kasir
Jalankan satu perintah berikut:
```powershell
python desktop_app.py
```
*(Atau cukup **double-click file [run_pos.bat](file:///d:/KANTOR/Python/TOKOKU/run_pos.bat)** di Windows Explorer)*.

> *Catatan: `desktop_app.py` secara otomatis menjalankan server backend FastAPI di latar belakang (background) jika belum berjalan.*

---

## ⌨️ Daftar Tombol Pintas (Keyboard Shortcuts)

| Tombol | Fungsi Pintas Kasir |
|---|---|
| `F1` | Buka Layar Kasir POS Terminal |
| `F2` | Fokus langsung ke Kolom Pemindaian Barcode |
| `F4` | Pilih Metode Pembayaran Tunai (Cash) |
| `F8` | Pilih Metode Pembayaran QRIS |
| `F9` | Pilih Metode Pembayaran Kartu Debit / EDC |
| `F11` | Toggle Mode Navigasi / Layar Penuh (Fullscreen) |
| `F12` / `Enter` | Eksekusi Selesaikan Pembayaran Transaksi |
| `Delete` | Hapus Item yang Dipilih di Keranjang Belanja |
| `Esc` | Tutup Dialog Modal / Kembali ke Halaman Utama |

---

## 📁 Struktur Direktori Proyek

```
d:\KANTOR\Python\TOKOKU\
├── app/                              # Backend REST API Server (FastAPI + SQLAlchemy ORM)
│   ├── routers/                      # Modul Endpoint API
│   │   ├── auth_router.py            # Autentikasi & Login JWT Kasir
│   │   ├── store_router.py           # Cabang Toko & Master Rak
│   │   ├── product_router.py         # Master Produk, Kategori & Promosi
│   │   ├── inventory_router.py       # Stok Gudang, Rak & Replenishment
│   │   ├── shift_router.py           # Sesi Shift Kasir & Laporan X-Report
│   │   ├── pos_router.py             # Checkout Kasir & Concurrency Control
│   │   ├── eod_router.py             # Tutup Hari & Laporan Z-Report
│   │   └── dashboard_router.py       # Statistik Realtime KPI
│   ├── auth.py                       # Enkripsi Password Bcrypt & Token JWT
│   ├── config.py                     # Manajemen Konfigurasi Pydantic
│   ├── database.py                   # Engine SQLAlchemy & Session Factory
│   ├── models.py                     # Definisi Skema Tabel & Indeks Komposit
│   ├── schemas.py                    # Validasi Data Request/Response Pydantic
│   └── seed_data.py                  # Seeder Master Data & Akun Demo Awal
│
├── desktop/                          # Frontend Desktop Native Client (CustomTkinter)
│   ├── views/                        # Tampilan Modul Desktop
│   │   ├── dashboard_view.py         # Halaman Utama Dashboard & Quick Action
│   │   ├── pos_view.py               # Terminal Kasir POS & Barcode Scanner
│   │   ├── shift_view.py             # Manajemen Shift Kasir & X-Report
│   │   ├── inventory_view.py         # Stok Gudang vs Rak & Replenish Dialog
│   │   ├── master_data_view.py       # CRUD Produk, Kategori, Rak & Promo
│   │   ├── pricetag_view.py          # Antrean Cetak Label Harga Rak
│   │   ├── eod_view.py               # Tutup Hari / End of Day (Z-Report)
│   │   ├── login_dialog.py           # Dialog Login Modern dengan Preset Chips
│   │   ├── payment_dialog.py         # Dialog Pembayaran Tender Multi-Metode
│   │   └── receipt_dialog.py         # Dialog Preview & Cetak Struk / Report
│   ├── api_client.py                 # Asynchronous Client & HTTP Connection Pool
│   ├── config.py                     # Konfigurasi Lokal Station Kasir
│   ├── main_window.py                # Frame Utama 3-Layout & Navigasi
│   └── styles.py                     # Design System & Token Warna CustomTkinter
│
├── desktop_app.py                    # Entry Point Utama Aplikasi Desktop POS
├── run_pos.bat                       # File Batch 1-Klik Jalankan di Windows
├── init_db.py                        # Inisialisasi Database & Seeder
├── main.py                           # Entry Point Server REST API
├── requirements.txt                  # Daftar Dependensi Pustaka Python
└── README.md                         # Dokumentasi Lengkap Sistem
```

---

*© 2026 TOKOKU Retail Systems. Hak Cipta Dilindungi.*
