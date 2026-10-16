# BUKU PANDUAN PENGGUNA (USER MANUAL)
# TOKOKU — RETAIL POS & INVENTORY MANAGEMENT SYSTEM

**Versi Aplikasi:** 2.6 (Production Baseline)  
**Terakhir Diperbarui:** 16 Oktober 2026  
**Platform:** Desktop Client (Windows) & Mobile Opname Scanner (Web LAN)

---

## DAFTAR ISI

1. [Pendahuluan & Arsitektur Peran (Role)](#1-pendahuluan--arsitektur-peran-role)
2. [Panduan Operasional: CASHIER / KASIR](#2-panduan-operasional-cashier--kasir)
   - 2.1 [Alur Kerja Harian Kasir](#21-alur-kerja-harian-kasir)
   - 2.2 [Buka Sesi Shift (Modal Awal Kas)](#22-buka-sesi-shift-modal-awal-kas)
   - 2.3 [Terminal Kasir POS (Pencarian & Scan Barcode)](#23-terminal-kasir-pos-pencarian--scan-barcode)
   - 2.4 [Manajemen Pelanggan, Member, & Promosi Otomatis](#24-manajemen-pelanggan-member--promosi-otomatis)
   - 2.5 [Transaksi Pending / Parkir Keranjang](#25-transaksi-pending--parkir-keranjang)
   - 2.6 [Proses Pembayaran & Transparansi PPN 12% Ritel](#26-proses-pembayaran-tunai-debit-qris-transfer-kredit-ar)
   - 2.7 [Cetak & Cetak Ulang Struk (Reprint)](#27-cetak--cetak-ulang-struk-reprint)
   - 2.8 [Retur Penjualan Konsumen (Sales Return)](#28-retur-penjualan-konsumen-sales-return)
   - 2.9 [Mutasi Kas Kasir (Petty Cash & Setoran)](#29-mutasi-kas-kasir-petty-cash--setoran)
   - 2.10 [Tutup Shift Kasir (Rekonsiliasi Kas & X-Report)](#210-tutup-shift-kasir-rekonsiliasi-kas--x-report)
3. [Panduan Operasional: WAREHOUSE / STAFF GUDANG](#3-panduan-operasional-warehouse--staff-gudang)
   - 3.1 [Alur Kerja Harian Staff Gudang](#31-alur-kerja-harian-staff-gudang)
   - 3.2 [Pengajuan Pembelian Barang (Purchase Request / PR)](#32-pengajuan-pembelian-barang-purchase-request--pr)
   - 3.3 [Penerimaan Barang dari Supplier (Goods Receipt / BPB)](#33-penerimaan-barang-dari-supplier-goods-receipt--bpb)
   - 3.4 [Retur Pembelian ke Supplier (Purchase Return)](#34-retur-pembelian-ke-supplier-purchase-return)
   - 3.5 [Replenishment (Pemindahan Gudang ke Rak Display)](#35-replenishment-pemindahan-gudang-ke-rak-display)
   - 3.6 [Pelaksanaan Stock Opname Fisik (Desktop & Web Mobile LAN)](#36-pelaksanaan-stock-opname-fisik-desktop--web-mobile-lan)
4. [Panduan Operasional: SUPERVISOR](#4-panduan-operasional-supervisor)
   - 4.1 [Monitoring KPI & Dashboard Penjualan Real-Time](#41-monitoring-kpi--dashboard-penjualan-real-time)
   - 4.2 [Persetujuan Pengajuan Pembelian (Approval PR -> PO)](#42-persetujuan-pengajuan-pembelian-approval-pr---po)
   - 4.3 [Otorisasi Transaksi Khusus (Void / Diskon / Plafon Kredit)](#43-otorisasi-transaksi-khusus-void--diskon--plafon-kredit)
   - 4.4 [Monitoring Shift Aktif & Mengatasi Sesi Gantung](#44-monitoring-shift-aktif--mengatasi-sesi-gantung)
   - 4.5 [Pengawasan Utang Supplier & Piutang Pelanggan](#45-pengawasan-utang-supplier--piutang-pelanggan)
5. [Panduan Operasional: ADMIN / OWNER](#5-panduan-operasional-admin--owner)
   - 5.1 [Inisialisasi & Pengaturan Toko](#51-inisialisasi--pengaturan-toko)
   - 5.2 [Manajemen Pengguna & Pengaturan Hak Akses (RBAC)](#52-manajemen-pengguna--pengaturan-hak-akses-rbac)
   - 5.3 [Manajemen Master Data](#53-manajemen-master-data)
   - 5.4 [Manajemen Keuangan Usaha (AP & AR Buku Besar)](#54-manajemen-keuangan-usaha-ap--ar-buku-besar)
   - 5.5 [Cetak Label Barcode & Price Tag Rak](#55-cetak-label-barcode--price-tag-rak)
   - 5.6 [Tutup Buku Harian (EOD) & Bulanan (EOM)](#56-tutup-buku-harian-eod--bulanan-eom)
   - 5.7 [Backup & Restore Database (Prosedur Otorisasi Admin)](#57-backup--restore-database-prosedur-otorisasi-admin)
   - 5.8 [Laporan & Ekspor Data Analitik](#58-laporan--ekspor-data-analitik)
   - 5.9 [Bagan Akun (CoA) & Buku Besar / Jurnal Umum (GL)](#59-bagan-akun-coa--buku-besar--jurnal-umum-gl)
   - 5.10 [Laporan Keuangan Backoffice (Neraca, Laba Rugi, Ekuitas, Arus Kas, CALK)](#510-laporan-keuangan-backoffice)
   - 5.11 [Rekapitulasi PPN 12% & e-Faktur Pajak SPT Masa 1111](#511-rekapitulasi-ppn-12--e-faktur-pajak-spt-masa-1111)
   - 5.12 [Aktivasi Lisensi Aplikasi (Ed25519 Hardware-Locked)](#512-aktivasi-lisensi-aplikasi-ed25519)
6. [Tabel Lengkap Tombol Pintas (Shortcut Keyboard)](#6-tabel-lengkap-tombol-pintas-shortcut-keyboard)
7. [Panduan Pemecahan Masalah (Troubleshooting & FAQ)](#7-panduan-pemecahan-masalah-troubleshooting--faq)

---

## 1. Pendahuluan & Arsitektur Peran (Role)

Aplikasi **TOKOKU POS & Retail Inventory** adalah sistem kasir dan manajemen persediaan ritel terintegrasi yang menghubungkan kasir di garis depan (*front-office*), gudang (*warehouse*), bagian keuangan (*accounting*), dan pengambil keputusan (*back-office*) dalam satu basis data terpusat (43 tabel ORM, 16 router API, 52 hak akses RBAC terdaftar).

### 1.1 Matriks Hak Akses Per-Role

Sistem menerapkan model **Granular Permission-Based Access Control (RBAC)** ketat untuk mencegah kecurangan dan kesalahan operasional:

| Modul / Fitur Sistem | Cashier (Kasir) | Warehouse (Gudang) | Supervisor | Admin / Owner |
|---|:---:|:---:|:---:|:---:|
| **Transaksi Kasir POS & Scan Barcode** | ✅ Penuh | ❌ | ✅ | ✅ |
| **Buka/Tutup Shift Sendiri (X-Report)** | ✅ Penuh | ❌ | ✅ | ✅ |
| **Retur Penjualan Konsumen** | ✅ (Sesuai Nota) | ❌ | ✅ Approval | ✅ |
| **Penerimaan Barang (Goods Receipt / BPB)** | ❌ | ✅ Penuh | ✅ | ✅ |
| **Pengajuan Pembelian (Purchase Request / PR)** | ❌ | ✅ Buat Draft | ✅ Approval | ✅ |
| **Penerbitan PO Supplier** | ❌ | ❌ | ✅ Penuh | ✅ |
| **Replenishment (Gudang ke Rak)** | ❌ | ✅ Penuh | ✅ | ✅ |
| **Input Hitung Fisik Stock Opname (KKSO)** | ❌ | ✅ Penuh | ✅ | ✅ |
| **Finalisasi & Rekonsiliasi Opname** | ❌ | ❌ | ✅ | ✅ |
| **Buku Utang (AP) & Piutang (AR)** | ❌ (403) | ❌ (403) | ✅ Baca & Input | ✅ Penuh |
| **Bagan Akun (CoA) & Jurnal Umum (GL)** | ❌ (403) | ❌ (403) | ❌ (403) | ✅ Penuh |
| **Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, CALK)** | ❌ (403) | ❌ (403) | ✅ Baca | ✅ Penuh |
| **Rekapitulasi PPN 12% & e-Faktur Pajak** | ❌ (403) | ❌ (403) | ✅ Baca | ✅ Penuh |
| **Master Data (Produk, Harga, Supplier)** | ❌ Baca Saja | ❌ Baca Saja | ⚠️ Baca/Ubah Terbatas | ✅ Penuh |
| **Tutup Hari (EOD) & Tutup Bulan (EOM)** | ❌ | ❌ | ❌ | ✅ Penuh |
| **Backup & Restore Database** | ❌ (403) | ❌ (403) | ❌ (403) | ✅ Wajib Sandi |
| **Aktivasi Lisensi Ed25519** | ❌ (403) | ❌ (403) | ❌ (403) | ✅ Penuh |

### 1.2 Kebijakan Keamanan Akun
- **Lockout 5x Percobaan Gagal**: Jika pengguna salah memasukkan password sebanyak 5 kali berturut-turut, akun akan dikunci otomatis selama **15 menit** (`HTTP 423 Locked`).
- **Sesi Shift Unik**: Satu terminal kasir hanya boleh memiliki 1 sesi shift aktif dalam satu waktu. Pembayaran kasir tidak dapat diproses jika kasir belum membuka shift.

---

## 2. Panduan Operasional: CASHIER / KASIR

Peran **Cashier** bertugas melayani transaksi konsumen secara cepat, tepat, dan ramah di meja kasir.

```mermaid
graph TD
    A[Masuk Toko & Login] --> B[Buka Shift Kasir & Input Kas Awal]
    B --> C[Transaksi POS / Scan Barcode Produk]
    C --> D{Jenis Pembayaran}
    D -->|Tunai| E[Input Nominal Uang & Hitung Kembalian]
    D -->|Non-Tunai| F[Debit / QRIS / Transfer / Cicilan Piutang]
    E --> G[Selesai Checkout & Cetak Struk]
    F --> G
    G --> H{Ada Pembeli Lain?}
    H -->|Ya| C
    H -->|Tidak / Akhir Shift| I[Tutup Shift & Hitung Uang Fisik Drawer]
    I --> J[Cetak Rekap X-Report & Serahkan Kas]
```

### 2.1 Alur Kerja Harian Kasir
1. Pastikan komputer kasir, barcode scanner, dan printer struk thermal menyala dan kertas terpasang.
2. Login menggunakan **Username** dan **Password** kasir Anda.
3. Buka Shift Kasir dengan menghitung uang modal awal (*cash float*) di laci kasir (*cash drawer*).
4. Layani transaksi penjualan konsumen menggunakan scanner atau shortcut keyboard.
5. Bila ada uang keluar (misal beli plastik/operasional toko), catat di **Mutasi Kas**.
6. Di akhir jam kerja, lakukan **Tutup Shift**, hitung uang tunai fisik di drawer, cetak struk rekap **X-Report**, dan serahkan uang kasir ke Supervisor/Admin.

---

### 2.2 Buka Sesi Shift (Modal Awal Kas)

Sebelum dapat memindai barang di kasir, Anda **wajib** membuka sesi kerja:
1. Klik menu **Tutup Periode > Buka Shift Kasir Baru** (atau via **Riwayat & Monitoring Sesi Shift (X-Report)** / tombol navigasi **SESI SHIFT**).
2. Klik tombol **[🔓 Buka Shift Baru]**.
3. Sistem akan mendeteksi nomor register kasir (misal: `POS-01`).
4. Masukkan **Modal Kas Awal** (contoh: `Rp 200.000` sebagai uang kembalian pecahan kecil).
5. Masukkan catatan jika ada (misal: *"Pecahan 2rb, 5rb, 10rb lengkap"*).
6. Klik **[Buka Shift Sekarang]**. Indikator status di kanan atas layar kasir akan berubah hijau: `Shift: Terbuka`.

---

### 2.3 Terminal Kasir POS (Pencarian & Scan Barcode)

Masuk ke layar kasir dengan mengklik tab **PENJUALAN** atau tekan tombol **[F1]**.

#### A. Input Barang Menggunakan Scanner Barcode
1. Arahkan barcode barang tepat di depan sinar scanner. Pastikan kursor berada di kotak input (tekan **[F2]** jika kursor keluar dari kotak scan).
2. Scanner akan berbunyi beep dan item otomatis masuk ke daftar belanja (keranjang).
3. Jika barang yang sama di-scan berulang kali, jumlah (*Qty*) akan otomatis bertambah 1.

#### B. Pencarian Produk Manual (F1)
Gunakan jika kemasan barang rusak atau tidak memiliki barcode:
1. Tekan tombol **[F1]** untuk membuka jendela pencarian produk.
2. Ketik nama barang, kode SKU, atau kategori (contoh: `"Minyak Goreng Sania"`).
3. Gunakan panah keyboard `[Atas]` / `[Bawah]` untuk memilih barang.
4. Tekan **[Enter]** untuk memasukkannya ke keranjang kasir.

#### C. Mengubah Jumlah (Qty) Barang
- **Tambah 1**: Pilih baris barang di keranjang, tekan **[Ctrl] + [+]** (atau `Ctrl` + `Num+`).
- **Kurang 1**: Pilih baris barang di keranjang, tekan **[Ctrl] + [-]** (atau `Ctrl` + `Num-`).
- **Ubah Manual**: Klik ganda pada angka kolom Qty di tabel keranjang, ketik jumlah baru, lalu tekan `Enter`.

#### D. Menghapus Barang dari Keranjang
- Tekan tombol **[Delete]** pada keyboard untuk membatalkan baris barang yang dipilih.
- Jika tidak sengaja terhapus, tekan **[Ctrl] + [Z]** untuk memulihkan (*Undo*) barang tersebut.
- Tekan **[F5]** jika ingin membatalkan **seluruh keranjang** belanjaan pembeli (akan muncul konfirmasi).

---

### 2.4 Manajemen Pelanggan, Member, & Promosi Otomatis

Sistem secara otomatis menghitung diskon promosi bertingkat dan keuntungan member toko.

1. Tekan **[F9]** untuk memindahkan kursor ke kolom **Pelanggan**.
2. Masukkan nomor HP pelanggan, nama, atau scan kartu member toko.
3. Begitu nama pelanggan terpilih, sistem akan membaca **Tier Member** (Reguler / Bronze / Silver / Gold / Platinum):
   - **Diskon Member** akan terhitung otomatis di struk belanja.
   - Poin belanja pelanggan akan bertambah otomatis setelah transaksi selesai.
4. Jika terdapat promo toko aktif (misal: *"Beli 2 Diskon 10%"* atau *"Tebus Murah"*), sistem POS akan menampilkan label promo hijau secara otomatis tanpa perlu kasir menghitung manual.

---

### 2.5 Transaksi Pending / Parkir Keranjang (F3)

Gunakan fitur ini jika pembeli sedang antre tiba-tiba ingin mengambil barang tambahan yang tertinggal, agar antrean di belakangnya tidak macet:
1. Tekan tombol **[F3]** (Tahan / Parkir Transaksi).
2. Keranjang belanja pembeli saat ini akan disimpan sementara ke memori kasir, dan layar kasir kembali bersih untuk melayani pembeli berikutnya.
3. Setelah pembeli tadi kembali, tekan tombol **[F3]** kembali.
4. Pilih transaksi pembeli dari daftar pending, lalu klik **[Panggil Transaksi]**. Keranjang belanjaan awal akan kembali utuh.

---

### 2.6 Proses Pembayaran (Checkout F12)

Setelah seluruh belanjaan selesai di-scan, tekan tombol **[F12]** untuk membuka jendela dialog pembayaran.

> [!NOTE]
> **Kepatuhan Pajak PPN 12% Ritel (UU HPP)**:
> Sistem TOKOKU mengadopsi skema harga ritel **Inklusif PPN 12%**. Harga jual pada rak pajang sudah mencakup PPN sehingga konsumen membayar tepat sesuai harga label. Pada struk belanja konsumen, sistem secara otomatis mengekstrak dan mencantumkan rincian Dasar Pengenaan Pajak (DPP) dan nilai PPN 12% secara transparan sebagai bukti faktur pajak digunggung yang sah.

#### A. Pembayaran Tunai (CASH - F4)
1. Tekan **[F4]** (atau klik tab Tunai).
2. Ketik nominal uang yang diterima dari pembeli (atau klik tombol pecahan cepat: `Rp 50.000`, `Rp 100.000`, `Uang Pas`).
3. Sistem secara otomatis menghitung dan menampilkan nilai **Kembalian** dengan font besar dan jelas.
4. Tekan **[Enter]** untuk menyelesaikan transaksi. Laci kasir (*drawer*) akan otomatis terbuka dan struk belanja langsung tercetak tanpa pop-up dialog (*Silent ESC/POS Print*).

#### B. Pembayaran Kartu Debit / EDC (F7)
1. Tekan **[F7]** (atau klik tab Debit).
2. Gesek/masukkan kartu pembeli di mesin EDC bank.
3. Masukkan **Nama Bank** (BCA/Mandiri/BRI) dan **Nomor Referensi / Trace Number** dari mesin EDC ke kolom POS.
4. Tekan **[Enter]** untuk cetak struk.

#### C. Pembayaran QRIS Dinamis (F8)
1. Tekan **[F8]**.
2. Layar akan menampilkan kode QRIS sesuai total belanjaan.
3. Minta pembeli memindai QRIS melalui aplikasi e-wallet / mobile banking mereka.
4. Setelah dana masuk dan terkonfirmasi, klik **[Konfirmasi Sukses]** atau tekan **[Enter]**.

#### D. Penjualan Kredit / Tempo Pelanggan (Alt + K)
Hanya untuk pelanggan langganan yang telah disetujui memiliki akun Piutang (AR):
1. Pastikan nama pelanggan sudah dipilih pada **[F9]** (bukan Pelanggan Umum).
2. Tekan **[Alt] + [K]**.
3. Sistem akan memvalidasi **Sisa Plafon Kredit** pelanggan:
   - Jika total belanja masih dalam batas limit kredit, transaksi disetujui dan otomatis masuk ke Buku Piutang Dagang (AR).
   - Jika melebihi limit, transaksi ditolak dan membutuhkan otorisasi Supervisor.

---

### 2.7 Cetak & Cetak Ulang Struk (Reprint F10)
- Printer thermal default akan langsung mencetak nota belanja segera setelah kasir menekan `Enter` pada proses pembayaran (**Direct Silent Printing** — tanpa memunculkan dialog pop-up yang memperlambat kasir).
- Jika kertas printer macet, habis kertas, atau pembeli meminta cetak nota ulang:
  - Tekan tombol **[F10]** untuk mencetak ulang struk transaksi terakhir secara instan.
  - Untuk mencari dan mencetak salinan transaksi lama, kasir atau supervisor dapat membuka menu **Penjualan > Riwayat Transaksi**, pilih nomor nota, dan klik **[🖨️ Cetak Salinan Struk]**.
- Nomor transaksi pada footer struk dicetak dalam bentuk barcode Code-128 untuk memudahkan pemindaian retur belanja konsumen.

---

### 2.8 Retur Penjualan Konsumen (Sales Return F6)

Digunakan apabila konsumen mengembalikan barang rusak atau salah beli:
1. Tekan tombol **[F6]** atau klik menu **Penjualan > Retur Penjualan Kasir**.
2. Masukkan **Nomor Transaksi Struk** pembelian (contoh: `TRX-20260910-0012`).
3. Sistem memunculkan rincian barang yang dibeli pada struk tersebut.
4. Centang barang yang ingin diretur, masukkan jumlah (*Qty Retur*), dan pilih alasan retur (*Kemasan Rusak / Cacat Pabrik / Salah Varian*).
5. Tentukan bentuk pengembalian:
   - **Ganti Barang Serupa**: Mengeluarkan barang baru dari display.
   - **Kembalikan Uang Kas (Cash Refund)**: Mengambil uang dari laci kasir (mengurangi omset kas fisik).
6. Klik **[Proses Retur Penjualan]**. Struk nota retur akan tercetak.

---

### 2.9 Mutasi Kas Kasir (Petty Cash & Setoran)

Mencatat seluruh arus uang tunai yang masuk atau keluar selain dari transaksi penjualan:
1. Masuk ke menu **Operasional > Sesi Shift Kasir**.
2. Pilih tab **Mutasi Kas Kecil**:
   - **Kas Masuk (Inflow)**: Misal penambahan uang receh kembalian dari brankas toko.
   - **Kas Keluar (Outflow)**: Misal pembayaran operasional kecil toko (beli kantong kresek, galon air, sabun pel).
3. Masukkan nominal uang dan keterangan alasan secara jelas.
4. Klik **[Simpan Mutasi Kas]**. Catatan ini akan otomatis merekonsiliasi nilai kas akhir saat tutup shift.

---

### 2.10 Tutup Shift Kasir (Rekonsiliasi Kas & X-Report)

Wajib dilakukan saat kasir berganti shift atau saat toko tutup:
1. Masuk ke menu **Tutup Periode > Tutup Sesi Shift Kasir** (atau via **Riwayat & Monitoring Sesi Shift (X-Report)**).
2. Klik tombol **[🔒 Tutup Shift Sekarang]**.
3. **Hitung Uang Fisik di Laci**: Hitung seluruh lembaran dan koin uang tunai yang ada di dalam laci kasir (*cash in drawer*).
4. Masukkan angka total uang fisik pada kolom **Kas Fisik Aktual (Drawer)**.
5. Sistem akan membandingkan Kas Fisik dengan Kas Tercatat di Komputer:
   - **Seimbang (Balance)**: Selisih Rp 0.
   - **Lebih (Over)**: Uang fisik lebih banyak dari sistem.
   - **Kurang (Short)**: Uang fisik lebih sedikit dari sistem.
6. Masukkan catatan jika terdapat selisih.
7. Klik **[Konfirmasi Tutup Shift & Cetak X-Report]**.
8. Printer akan mencetak laporan **X-Report** (total penjualan tunai, non-tunai, mutasi kas kecil, dan rincian selisih).
9. Tanda tangani struk X-Report dan serahkan uang kas kepada Supervisor/Admin.

---

## 3. Panduan Operasional: WAREHOUSE / STAFF GUDANG

Peran **Warehouse** bertanggung jawab atas keluar masuknya fisik persediaan barang, tata letak rak, verifikasi kedatangan supplier, dan akurasi stok fisik.

```mermaid
graph TD
    A[Barang Datang dari Supplier] --> B[Cek Fisik & Cocokkan dengan PO Toko]
    B --> C{Sesuai PO & Surat Jalan?}
    C -->|Ya| D[Input Penerimaan Barang / BPB]
    C -->|Barang Cacat/Rusak| E[Input Retur Pembelian Supplier]
    D --> F[Simpan Barang di Rak Gudang Umum]
    F --> G[Cek Stok Display Toko Menipis?]
    G -->|Ya| H[Lakukan Replenishment ke Rak Display]
    G -->|Tidak| I[Rutinitas Harian / Stock Opname]
    I --> J[Hitung Fisik via Web Mobile LAN / KKSO]
```

### 3.1 Alur Kerja Harian Staff Gudang
1. Memeriksa stok barang di rak display toko yang berstatus menipis / di bawah stok aman (*Safety Stock*).
2. Menerima kiriman barang dari armada supplier berdasarkan dokumen pesanan (**Purchase Order / PO**).
3. Memeriksa kondisi kemasan, tanggal kedaluwarsa (*expiry date*), dan jumlah fisik barang dibanding Surat Jalan.
4. Menginput Bukti Penerimaan Barang (**Goods Receipt / BPB**) ke sistem.
5. Memindahkan stok dari gudang utama ke rak pajangan toko (**Replenishment**).
6. Melakukan penghitungan fisik berkala (**Stock Opname**) menggunakan HP atau scanner terminal.

---

### 3.2 Pengajuan Pembelian Barang (Purchase Request / PR)

Jika stok barang habis atau menipis, gudang dapat mengajukan permintaan order ke bagian pengadaan:
1. Masuk ke menu **Pembelian > Pengajuan Pembelian (PR)**.
2. Klik tombol **[➕ Tambah Pengajuan PR Baru]**.
3. Pilih nama **Supplier** (atau biarkan kosong untuk sistem memilih otomatis).
4. Tambahkan produk yang dibutuhkan dan isi kolom **Jumlah Diajukan (Qty)**.
5. Masukkan tanggal batas kebutuhan (*Required Date*) dan catatan urgensi.
6. Klik **[Kirim Pengajuan PR]**. Status PR menjadi `MENUNGGU_PERSETUJUAN` untuk ditinjau oleh Supervisor/Admin.

---

### 3.3 Penerimaan Barang dari Supplier (Goods Receipt / BPB)

Dokumen ini menjadi bukti sah bahwa barang supplier telah diterima dan menjadi dasar timbulnya utang toko:
1. Masuk ke menu **Pembelian > Penerimaan Barang (BPB)**.
2. Klik tombol **[📥 Catat Penerimaan Barang (BPB)]**.
3. Pilih nomor **Purchase Order (PO)** yang bersangkutan (hanya PO berstatus `DIPESAN` atau `SEBAGIAN_DITERIMA` yang tampil).
4. Masukkan **Nomor Surat Jalan / Faktur Supplier** (contoh: `SJ-99821/IND`).
5. Pada tabel daftar barang:
   - Masukkan jumlah barang fisik yang benar-benar diterima pada kolom **Qty Diterima**.
   - Jika ada barang rusak/pecah saat pengiriman, masukkan ke kolom **Qty Rusak/Reject**.
   - Masukkan **Nomor Batch** dan **Tanggal Kedaluwarsa (Expired Date)** bila produk makanan/minuman/obat.
6. Pilih lokasi rak penyimpanan awal (Default: `Gudang Utama`).
7. Klik **[Simpan Bukti Penerimaan Barang]**.
8. **Dampak Otomatis**:
   - Stok produk di sistem otomatis bertambah secara *real-time*.
   - Riwayat mutasi tercatat di kartu stok.
   - Tagihan utang supplier otomatis tercipta di modul **Accounts Payable (AP)**.

---

### 3.4 Retur Pembelian ke Supplier (Purchase Return)

Dilakukan jika barang yang sudah diterima ternyata cacat tersembunyi, rusak kemasan, atau menjelang kedaluwarsa:
1. Masuk ke menu **Pembelian > Retur Pembelian Supplier**.
2. Klik **[➕ Buat Retur Pembelian]**.
3. Pilih **Supplier** tujuan dan nomor **BPB** acuan asal barang.
4. Pilih produk yang ingin dikembalikan dan ketik jumlah fisik retur (*Qty*).
5. Pilih alasan retur (*Barang Rusak / Expired / Salah Kirim*).
6. Klik **[Proses Retur Pembelian]**.
7. **Dampak Otomatis**:
   - Stok fisik di gudang otomatis berkurang.
   - Tagihan utang toko kepada supplier bersangkutan otomatis dipotong senilai retur.

---

### 3.5 Replenishment (Pemindahan Gudang ke Rak Display)

Menjaga agar rak display di area penjualan tidak pernah kosong:
1. Buka menu **Operasional > Katalog Stok & Mutasi**.
2. Periksa produk yang memiliki indikator tanda peringatan kuning/merah (*Stok Display Menipis*).
3. Klik kanan pada barang tersebut, pilih **Pindahkan Stok (Gudang -> Rak Display)**.
4. Masukkan jumlah unit barang yang dipindahkan dari kardus gudang ke rak depan.
5. Klik **[Konfirmasi Mutasi Rak]**. Stok display bertambah dan kasir siap menjual tanpa kendala stok kosong.

---

### 3.6 Pelaksanaan Stock Opname Fisik (Desktop & Web Mobile LAN)

Stock Opname dilakukan untuk mencocokkan stok buku di komputer dengan stok fisik di rak toko:

#### Opsi A: Menggunakan Desktop (Kertas Kerja KKSO)
1. Buka menu **Laporan > Laporan Stock Opname (KKSO)**.
2. Klik **[Mulai Sesi Opname Baru]** (bisa pilih seluruh toko atau per-rak tertentu).
3. Cetak lembar formulir fisik KKSO dan bagikan ke tim penghitung.
4. Tim gudang mencatat hitungan fisik di kertas.
5. Input hasil hitungan ke menu input opname desktop.

#### Opsi B: Menggunakan Smartphone / Scanner Mobile (Web LAN)
Gudang dapat menghitung cepat menggunakan kamera HP tanpa kertas:
1. Hubungkan smartphone Android/iOS ke jaringan Wi-Fi toko yang sama dengan server.
2. Buka browser HP (Chrome/Safari) dan ketik alamat:
   ```text
   http://192.168.x.x:8000/mobile-opname
   ```
   *(Alamat IP server dapat dilihat pada layar instalasi server).*
3. Pilih rak yang sedang dihitung.
4. Klik **[Scan Barcode Kamera]** untuk mengaktifkan scanner kamera HP.
5. Jika area rak gelap, tekan tombol **[💡 Flash]** untuk menyalakan lampu senter HP.
6. Arahkan kamera ke barcode barang. Sistem akan berbunyi beep dan bergetar saat barcode terbaca.
7. Masukkan angka hitungan fisik lalu tekan **[Simpan Hitungan]**. Data langsung masuk ke server pusat tanpa perlu input ulang.

---

## 4. Panduan Operasional: SUPERVISOR

Peran **Supervisor** bertindak sebagai pengendali operasional toko, penjamin kepatuhan prosedur, dan pemegang otorisasi transaksi berisiko.

### 4.1 Monitoring KPI & Dashboard Penjualan Real-Time
1. Buka menu **Aplikasi > Halaman Utama / Dashboard**.
2. Pantau metrik eksekutif harian:
   - **Total Omset Toko Hari Ini** (rupiah dan jumlah transaksi).
   - **Margin Keuntungan Bersih** dan **Rata-rata Nilai Belanja (Basket Size)**.
   - **Top 5 Produk Terlaris** (*Fast-Moving*).
   - **Peringatan Stok Kritis** (barang yang mendekati batas minimum).

---

### 4.2 Persetujuan Pengajuan Pembelian (Approval PR -> PO)
1. Buka menu **Pembelian > Pengajuan Pembelian (PR)**.
2. Filter status: `MENUNGGU_PERSETUJUAN`.
3. Klik pada pengajuan pembelian yang diajukan oleh staff gudang.
4. Tinjau jumlah barang yang diminta dan riwayat penjualannya:
   - Klik **[Setujui (Approve)]** jika pengadaan disetujui (dapat mengubah kuantitas yang disetujui jika diperlukan).
   - Klik **[Tolak (Reject)]** dan masukkan alasan penolakan jika anggaran belum tersedia.
5. PR yang disetujui dapat langsung dikonversi menjadi dokumen resmi **Purchase Order (PO)** untuk dikirimkan ke supplier via WhatsApp/Email.

---

### 4.3 Otorisasi Transaksi Khusus (Void / Diskon / Plafon Kredit)
- **Void Struk / Hapus Transaksi**: Kasir tidak memiliki akses menghapus transaksi yang sudah selesai. Hanya Supervisor/Admin yang dapat memberikan persetujuan pembatalan struk penjualan.
- **Diskon Manual Khusus**: Jika ada program negosiasi borongan atau barang mendekati *expired*, Supervisor dapat memasukkan diskon khusus di luar promo otomatis melalui dialog otorisasi kasir.
- **Bypass Batas Kredit (AR Override)**: Jika member terpercaya ingin berbelanja sedikit di atas plafon limit kredit, Supervisor dapat memvalidasi override limit di dialog pembayaran.

---

### 4.4 Monitoring Shift Aktif & Mengatasi Sesi Gantung
Jika seorang kasir lupa menutup shift saat pergantian jam kerja:
1. Buka menu **Tutup Periode > Riwayat & Monitoring Sesi Shift (X-Report)**.
2. Tinjau seluruh sesi shift kasir:
   - Sistem menandai shift yang aktif lebih dari 24 jam dengan peringatan kuning/merah.
3. Supervisor dapat melakukan rekonsiliasi paksa bersama kasir pengganti agar pembukuan hari tersebut tidak tumpang tindih.

---

### 4.5 Pengawasan Utang Supplier & Piutang Pelanggan
1. Buka menu **Keuangan > Utang Supplier (AP)** dan **Piutang Pelanggan (AR)**.
2. Periksa kartu indikator ringkasan (*KPI Cards*):
   - **Utang Jatuh Tempo (Overdue AP)**: Memastikan toko tidak terkena denda keterlambatan bayar ke supplier.
   - **Piutang Macet (Overdue AR)**: Mengidentifikasi pelanggan yang pembayarannya menunggak agar segera ditindaklanjuti tim penagihan.

---

## 5. Panduan Operasional: ADMIN / OWNER

Peran **Admin / Owner** memiliki kendali mutlak atas seluruh data usaha, konfigurasi sistem, kebijakan harga, hak akses, dan manajemen basis data.

### 5.1 Inisialisasi & Pengaturan Toko
1. Buka menu **Pengaturan > Profil Toko**:
   - Masukkan Nama Toko, Alamat Lengkap, Nomor Telepon, Nomor NPWP (jika PKP), dan Pesan Kaki Nota (*Footer Struk*, misal: *"Barang yang sudah dibeli tidak dapat ditukar"*).
2. Buka menu **Pengaturan > Tampilan Nota Struk**:
   - Sesuaikan lebar kertas thermal (58mm atau 80mm).
   - Atur pemotongan kertas otomatis (*Auto-Cutter*) dan pembukaan laci kasir (*Cash Drawer Kick*).
3. Buka menu **Pengaturan > Terminal Kasir (Station ID)**:
   - Tetapkan identitas komputer lokal (contoh: `POS-01`, `KASIR-LANTAI-1`).

---

### 5.2 Manajemen Pengguna & Pengaturan Hak Akses (RBAC)
1. Buka menu **Pengaturan > Hak Akses & Pengguna**.
2. Untuk menambah kasir/staff baru:
   - Klik **[Tambah Pengguna Baru]**.
   - Isi Username, Nama Lengkap, dan Password awal.
   - Tentukan Role: `Cashier`, `Warehouse`, `Supervisor`, atau `Admin`.
   - Tetapkan Cabang Toko bertugas.
3. Untuk mereset akun kasir yang terkunci (akibat 5x salah password):
   - Buka data user kasir, klik **[Buka Kunci Akun (Unlock)]**.

---

### 5.3 Manajemen Master Data

#### A. Master Produk & Barcode
- Masuk ke **Master > Data Produk [F2]**.
- **Tambah Produk Baru**:
  - Kode Produk 8 digit (otomatis di-generate sistem: `00000001` s/d `99999999`).
  - Barcode pabrik (scan dari kemasan barang).
  - Harga Beli (*HPP*) dan Harga Jual (sistem memvalidasi non-negatif `≥ 0`).
  - Stok Minimum Display & Stok Minimum Gudang (untuk peringatan otomatis restock).
- **Pencarian Cepat Server-Side**:
  - Kolom pencarian mendukung pencarian instan nama, kode, SKU, atau barcode dengan kapasitas katalog hingga puluhan ribu barang tanpa lag.

#### B. Master Pelanggan & Member
- Masuk ke **Master > Pelanggan & Member**.
- Tentukan Tier Member: `Reguler`, `Bronze`, `Silver`, `Gold`, `Platinum`.
- Tetapkan batas plafon kredit piutang (*Credit Limit*) dan persentase diskon bawaan.

#### C. Master Promosi & Diskon
- Masuk ke **Master > Promosi & Diskon**.
- Tambah jenis promo:
  - **Potongan Persentase (Diskon %)**: contoh 10% untuk produk snack.
  - **Potongan Nominal (Diskon Rp)**: contoh potongan Rp 5.000 setiap pembelian susu.
  - **Beli X Dapat Y (Buy X Get Y)**: Beli 2 Teh Kotak Gratis 1 Wafer.
- Tetapkan tanggal berlaku promo (*Start Date* s/d *End Date*). Promo otomatis aktif dan mati sendiri sesuai tanggal.

---

### 5.4 Manajemen Keuangan Usaha (AP & AR Buku Besar)

#### A. Pembayaran Cicilan Utang Supplier (AP)
1. Buka menu **Keuangan > Buku Utang Dagang (AP)**.
2. Cari supplier yang ingin dibayarkan faktur tagihannya.
3. Klik tombol **[💵 Catat Pembayaran Cicilan]**.
4. Masukkan nominal uang yang ditransfer, nama bank pengirim, dan nomor bukti transfer bank.
5. Jika ada potongan diskon pelunasan cepat (*Cash Discount*), masukkan pada kolom diskon.
6. Klik **[Simpan Pembayaran]**. Sisa utang otomatis berkurang. Jika sisa Rp 0, status berubah menjadi `LUNAS`.

#### B. Penerimaan Pembayaran Piutang Pelanggan (AR)
1. Buka menu **Keuangan > Buku Piutang Dagang (AR)**.
2. Cari nama pelanggan yang menyetor pembayaran utang belanja.
3. Klik tombol **[💵 Catat Setoran Piutang]**.
4. Masukkan nominal setoran kas atau bukti transfer.
5. Klik **[Simpan Pembayaran]**. Bukti kas masuk otomatis tercetak dan sisa piutang konsumen terpotong.

---

### 5.5 Cetak Label Barcode & Price Tag Rak Toko
1. Buka menu **Operasional > Cetak Label Barcode** atau **Cetak Label Harga Rak**.
2. **Cetak Label Barcode Produk**:
   - Pilih ukuran kertas label barcode (label stiker 3-kolom Tom & Jerry 108 atau 2-kolom).
   - Pilih produk yang belum memiliki barcode pabrik atau cetak Buku Handbook Barcode Kasir.
3. **Cetak Label Harga Rak (Price Tag)**:
   - Pilih format cetak:
     - **Lembar A4 (Grid 6 Kolom / Grid 4 Kolom)**: Menggunakan kertas HVS A4 standar dengan garis potong putus-putus (*dashed line*) di luar sel dan batas garis solid hitam di dalam kartu.
     - **Label Thermal Stiker (TSPL)**: Untuk printer barcode/label industri (Xprinter/TSC/Zebra).
     - **Roll Kertas Thermal (58/80mm)**: Cetak langsung pada printer thermal kasir.
   - **Harga Member Resmi**: Sistem secara otomatis mencantumkan diskon tier resmi toko (Silver 2%, Gold 5%, Platinum 10%) sebagai acuan harga member di rak pajang, mencegah distorsi dari diskon khusus pelanggan individu.
   - **Pencetakan Asinkron (Non-Blocking)**: Pengiriman cetakan lembar A4 diproses di latar belakang (*background worker*) sehingga aplikasi tidak membeku (*freeze*) selama proses konversi dokumen.
4. Klik **[🖨️ Kirim ke Printer & Tandai Selesai]**. Label rak yang berhasil dicetak otomatis ditandai selesai pada antrean.

---

### 5.6 Tutup Buku Harian (EOD) & Bulanan (EOM)

#### A. Tutup Buku Harian (End of Day / EOD)
Dilakukan setiap malam setelah seluruh terminal kasir menyelesaikan tutup shift:
1. Buka menu **Tutup Periode > Tutup Hari (End of Day)**.
2. Periksa rekap transaksi harian:
   - Total omset kotor, total retur, total kas masuk, total biaya operasional, dan laba kotor harian.
3. Klik **[🔒 Jalankan Tutup Hari (EOD)]**.
4. Sistem mengunci seluruh transaksi tanggal tersebut (mencegah manipulasi tanggal lampau).

#### B. Tutup Buku Bulanan (End of Month / EOM)
Dilakukan di hari terakhir setiap bulan:
1. Buka menu **Tutup Periode > Tutup Bulan (End of Month)**.
2. Sistem akan mengalkulasi nilai valuasi persediaan akhir (*Ending Inventory Value*) berdasarkan metode rata-rata tertimbang (*Moving Average*).
3. Menghasilkan ringkasan laporan laba rugi kotor ritel bulanan.

---

### 5.7 Backup & Restore Database (Prosedur Otorisasi Admin)

Modul ini memegang peranan krusial dalam mitigasi bencana kehilangan data (kebakaran, hard disk rusak, atau serangan malware).

> [!CAUTION]
> **OPERASI SENSITIF**: Restore database akan mengganti seluruh isi database aktif dengan data arsip cadangan. Operasi ini dilindungi oleh **Role Gate Admin** dan verifikasi password tingkat tinggi. Kasir atau Supervisor tidak dapat mengakses fitur ini.

#### A. Membuat Cadangan Data (Backup Database)
1. Buka menu **Pengaturan > Backup & Restore Database**.
2. Tentukan folder tujuan penyimpanan (disarankan di Flashdisk eksternal atau Google Drive/Cloud sync).
3. Klik tombol **[📦 Mulai Backup Database Sekarang]**.
4. Sistem akan menghasilkan berkas `.sql` terkompresi lengkap dengan file sidecar `.sha256` untuk verifikasi integritas data anti-korupsi.

#### B. Memulihkan Data Cadangan (Restore Database)
1. Buka menu **Pengaturan > Backup & Restore Database**.
2. Pilih berkas backup `.sql` atau `.db` yang valid melalui tombol browse.
3. Sistem akan memvalidasi *checksum* SHA-256 berkas.
4. Klik **[Pulihkan Database (Restore)]**.
5. **Jendela Verifikasi Admin Muncul**:
   - Masukkan **Password Akun Administrator** aktif Anda.
   - Sistem memeriksa password langsung ke server backend (`POST /api/auth/verify-admin`).
   - *(Jika password salah 5 kali, akun admin akan dikunci sementara selama 15 menit demi keamanan).*
6. Jika otorisasi lolos, sistem akan menjalankan restore database secara atomik dan aman.

---

### 5.8 Laporan & Ekspor Data Analitik
Seluruh laporan transaksi, mutasi stok, dan retur dapat diekspor ke Microsoft Excel (`.xlsx`) atau format teks (`.csv`):
- Ekspor laporan penjualan telah dilengkapi teknologi **Safe Chunked Fetching** (maksimal 500 baris per paket).
- Seluruh ekspor CSV dilengkapi proteksi sanitasi karakter formula injection (`'`, mencegah eksekusi formula Excel pada cell berawalan `=`, `+`, `-`, `@`).
- Anda dapat mengekspor ratusan ribu data historis penjualan tanpa risiko komputer kasir menjadi *hang*, *freeze*, atau kehabisan memori (*Out-of-Memory*).

---

### 5.9 Bagan Akun (CoA) & Buku Besar / Jurnal Umum (GL)

Sistem TOKOKU telah dilengkapi mesin akuntansi *Double-Entry General Ledger* terintegrasi:
1. **Bagan Akun (Chart of Accounts / CoA)**:
   - Buka menu **Keuangan > Bagan Akun (Chart of Accounts)**.
   - Menampilkan struktur hierarkis akun standar ritel: Aset (`1-XXXX`), Kewajiban (`2-XXXX`), Ekuitas (`3-XXXX`), Pendapatan (`4-XXXX`), Beban Pokok Penjualan (`5-XXXX`), dan Beban Operasional (`6-XXXX`).
   - Admin dapat menambah akun kustom atau mengubah saldo normal (Debit/Kredit).
2. **Jurnal Umum & Jurnal Penyesuaian**:
   - Buka menu **Keuangan > Buku Besar & Jurnal Umum**.
   - Sistem mencatat jurnal otomatis dari transaksi POS, penerimaan barang, pelunasan utang, dan penutupan harian (EOD).
   - Untuk mencatat penyesuaian manual (mis. beban penyusutan alat atau sewa dibayar di muka), klik tombol **[+ Jurnal Manual]**, masukkan baris debit dan kredit dengan total yang seimbang (*Balance*), lalu simpan voucher jurnal (`JV-YYYYMMDD-XXXX`).
3. **Saldo Awal & Modal Usaha**:
   - Klik menu **Keuangan > Saldo Awal & Modal Usaha** untuk memasukkan posisi neraca pembuka toko saat pertama kali sistem dioperasikan.

---

### 5.10 Laporan Keuangan Backoffice

Menyajikan 5 laporan keuangan formal berstandar akuntansi ritel Indonesia:
1. Buka menu **Laporan-laporan > Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan)**.
2. Pilih tab laporan yang diinginkan:
   - **Neraca (Balance Sheet)**: Menampilkan posisi keuangan Aset (Kas, Piutang, Persediaan Barang Dagang) vs Kewajiban (Utang Dagang) + Ekuitas Modal.
   - **Laba Rugi (Income Statement)**: Menghitung omset bruto, diskon member/promo, HPP berbasis *Moving Average Costing*, beban operasional laci, dan laba bersih usaha.
   - **Perubahan Ekuitas**: Melacak penambahan modal pemilik, laba bersih ditahan, dan pengambilan prive.
   - **Laporan Arus Kas (Direct Method)**: Memetakan arus kas dari aktivitas operasi, investasi, dan pendanaan.
   - **Catatan Atas Laporan Keuangan (CALK)**: Rangkuman kebijakan akuntansi, pengakuan pendapatan, dan catatan material.
3. Gunakan filter periode (Tahun / Rentang Tanggal) dan opsi konsolidasi cabang.
4. Klik **[Cetak / Preview HTML]** untuk mencetak laporan resmi atau **[Export Excel (XLSX)]** untuk unduhan multi-sheet.

---

### 5.11 Rekapitulasi PPN 12% & e-Faktur Pajak SPT Masa 1111

Bagi Pengusaha Kena Pajak (PKP):
1. Buka menu **Laporan-laporan > Rekapitulasi PPN & e-Faktur Pajak**.
2. Sistem menyajikan ringkasan:
   - **Penyerahan Dalam Negeri (DPP)**.
   - **PPN Keluaran Terutang (12%)**.
   - **Rincian Pajak atas Hadiah Promo / Pemberian Cuma-cuma (BOGO)** berdasarkan nilai pasar.
3. **SPT Masa PPN 1111**:
   - Laporan Formulir Induk, Formulir AB (Rekapitulasi Penyerahan), dan Formulir A2 (Daftar Pajak Keluaran).
4. **Ekspor CSV e-Faktur DJP**:
   - Klik **[Ekspor CSV e-Faktur DJP]** untuk mengunduh berkas impor yang langsung siap diunggah ke aplikasi e-Faktur Direktorat Jenderal Pajak tanpa pengetikan ulang.

---

### 5.12 Aktivasi Lisensi Aplikasi (Ed25519 Hardware-Locked)

Aplikasi TOKOKU dilindungi oleh sistem lisensi permanen terikat perangkat keras:
1. Saat masa uji coba (Trial 30 hari) berakhir atau ingin aktivasi permanen:
   - Buka menu **About > Aktivasi Lisensi Aplikasi** (atau via dialog aktivasi otomatis saat startup).
2. Sistem menampilkan **Hardware ID** unik komputer kasir (format: `HW-XXXX-XXXX`).
3. Kirimkan Hardware ID, Nama Toko, dan Nomor Telepon pendaftaran ke tim pengembang untuk menerbitkan Kode Serial Aktivasi (5 blok `MT02-XXXX-XXXX-XXXX-XXXX`).
4. Masukkan Kode Serial ke dalam kotak dialog dan klik **[Aktivasi Sekarang]**.
5. Server backend memvalidasi dan menerbitkan tanda tangan digital asimetris **Ed25519** yang tersimpan aman pada file `tokoku.lic` dan Windows Registry.
6. Status lisensi akan berubah menjadi `PERMANEN / TERAKTIVASI`.

---

## 6. Tabel Lengkap Tombol Pintas (Shortcut Keyboard)

Untuk kecepatan operasional kasir tanpa menyentuh mouse:

| Tombol Shortcut | Fungsi di Terminal Kasir POS |
|---|---|
| **`[F1]`** | Buka Jendela Pencarian Produk Manual (Katalog) |
| **`[F2]`** | Fokuskan Kursor Langsung ke Kotak Scanner Barcode |
| **`[F3]`** | Tahan / Parkir Transaksi Sementara (Pending Sales) |
| **`[F4]`** | Pilih Metode Pembayaran **TUNAI (CASH)** |
| **`[F5]`** | Bersihkan Keranjang / Batalkan Belanjaan Saat Ini |
| **`[F6]`** | Buka Jendela Retur Penjualan Konsumen (Sales Return) |
| **`[F7]`** | Pilih Metode Pembayaran **KARTU DEBIT** |
| **`[F8]`** | Pilih Metode Pembayaran **QRIS DINAMIS** |
| **`[F9]`** | Fokuskan Kursor ke Pemilihan Pelanggan / Member Toko |
| **`[F10]`** | Cetak Ulang Struk Transaksi Terakhir (Reprint) |
| **`[F12]`** | Eksekusi Selesai / Buka Dialog Pembayaran (Checkout) |
| **`[Delete]`** | Hapus Baris Barang yang Dipilih dari Keranjang |
| **`[Ctrl] + [+]`** | Tambah Jumlah (*Qty*) Barang Terpilih (+1) |
| **`[Ctrl] + [-]`** | Kurang Jumlah (*Qty*) Barang Terpilih (-1) |
| **`[Ctrl] + [Z]`** | Batalkan Penghapusan Barang (*Undo Delete*) |
| **`[Alt] + [T]`** | Pilih Pembayaran **TRANSFER BANK** |
| **`[Alt] + [K]`** | Pilih Pembayaran **KREDIT / TEMPO (PIUTANG AR)** |
| **`[Enter]`** | Konfirmasi Pilihan / Eksekusi Tombol Dialog Aktif |
| **`[Esc]`** | Tutup Jendela Popup Modal yang Sedang Terbuka |

---

## 7. Panduan Pemecahan Masalah (Troubleshooting & FAQ)

### 1. Barcode Scanner Tidak Merespons atau Huruf Berantakan
- **Penyebab**: Kabel USB scanner kendor, atau kursor kasir tidak aktif di input scan.
- **Solusi**: Tekan tombol **[F2]** pada keyboard untuk mengembalikan fokus kursor ke kotak barcode. Jika huruf muncul aneh, cabut kabel USB scanner selama 3 detik lalu pasang kembali. Pastikan tombol *Caps Lock* pada keyboard dalam keadaan mati.

### 2. Muncul Peringatan "Sesi Shift Kasir Tidak Aktif atau Sudah Ditutup"
- **Penyebab**: Kasir langsung mencoba memindai belanjaan di layar POS tanpa membuka shift terlebih dahulu.
- **Solusi**: Masuk ke menu **Tutup Periode > Buka Shift Kasir Baru** (atau via **Riwayat & Monitoring Sesi Shift (X-Report)** > klik **[Buka Shift Baru]**), masukkan modal kas awal, lalu kembali ke layar POS [F1].

### 3. Akun Terkunci "423 Locked: Coba Lagi Dalam 15 Menit"
- **Penyebab**: Terjadi 5 kali kesalahan memasukkan password akun secara berturut-turut.
- **Solusi**: Tunggu 15 menit hingga sistem membuka penguncian otomatis, atau minta Administrator toko untuk membuka kunci akun kasir Anda melalui menu **Pengaturan > Hak Akses & Pengguna > [Buka Kunci Akun]**.

### 4. Jaringan Kasir Client Terputus / "Gagal Terhubung ke Server"
- **Penyebab**: Komputer server utama mati, service MySQL berhenti, kabel LAN lepas, atau alamat IP server berubah.
- **Solusi**:
  1. Pastikan komputer server utama dalam kondisi menyala dan aplikasi server aktif.
  2. Pastikan lampu indikator MySQL di server berwarna hijau (Running di port 3306).
  3. Cek apakah firewall Windows memblokir port 8000 (jalankan file `ALLOW_FIREWALL_PORT_8000.bat` pada folder instalasi server sebagai Administrator).
  4. Jalankan pengujian koneksi pada kasir client melalui menu **Pengaturan > Koneksi Database**.

### 5. Selisih Uang Fisik Kasir Saat Tutup Shift (Over / Short)
- **Penyebab**: Salah memberi uang kembalian ke pembeli, atau ada pengeluaran kas kecil yang lupa dicatat di menu Mutasi Kas.
- **Solusi**: Hitung ulang uang fisik drawer dengan tenang. Periksa apakah ada nota pembelian plastik/galon toko yang belum diinput di mutasi kas kecil. Masukkan angka riil fisik apa adanya pada sistem, dan catat penjelasan di kolom catatan X-Report agar transparan bagi Supervisor/Owner.

### 6. Kamera HP Tidak Menyala Saat Buka Web Mobile Opname
- **Penyebab**: Izin akses kamera (*Camera Permission*) pada browser smartphone belum diizinkan.
- **Solusi**: Saat browser meminta izin *"Izinkan browser mengakses kamera"*, pilih **Izinkan (Allow)**. Jika memakai koneksi HTTP biasa, gunakan tombol foto instan (*Take Photo Mode*) yang telah disediakan sistem secara otomatis.

---

*Buku panduan ini merupakan dokumentasi operasional resmi sistem TOKOKU POS & Retail Inventory. Selalu simpan salinan dokumen ini di meja kasir dan kantor administrasi toko sebagai pedoman kerja harian standar (SOP).*
