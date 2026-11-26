# Panduan Lengkap & Video Tutorial Aplikasi TOKOKU POS

> Tersedia **10 Video Tutorial** terstruktur sesuai pengelompokan Menu Utama aplikasi desktop TOKOKU lengkap dengan narasi suara Bahasa Indonesia, highlight visual, keterangan di layar, dan langkah penggunaan tertulis.

## Daftar Modul & Video Tutorial

| No | Kelompok Menu | Judul Tutorial | Durasi | File Video |
|---|---|---|---|---|
| 1 | **1. Aplikasi** | Halaman Utama, Mode Siaga & Sesi Aplikasi | 49.9 dtk | [videos/01_aplikasi.mp4](videos/01_aplikasi.mp4) |
| 2 | **2. Penjualan** | Transaksi Kasir POS, Shift & Retur Pembeli | 53.6 dtk | [videos/02_penjualan.mp4](videos/02_penjualan.mp4) |
| 3 | **3. Operasional** | Inventori KKSO, Price Tag, Barcode & Modul HRIS | 90.4 dtk | [videos/03_operasional.mp4](videos/03_operasional.mp4) |
| 4 | **4. Pembelian** | Siklus Pengadaan & Supply Chain (PR → PO → BPB → Retur) | 57.7 dtk | [videos/04_pembelian.mp4](videos/04_pembelian.mp4) |
| 5 | **5. Master Data** | Katalog Produk, Satuan, Rak, Promosi, Member & Supplier | 85.7 dtk | [videos/05_master_data.mp4](videos/05_master_data.mp4) |
| 6 | **6. Keuangan** | Utang/Piutang, Pajak PPN, CoA, Jurnal Umum & Aktiva Tetap | 72.9 dtk | [videos/06_keuangan.mp4](videos/06_keuangan.mp4) |
| 7 | **7. Tutup Periode** | Tutup Hari (EOD Z-Report), Tutup Bulan (EOM) & Arsip | 35.7 dtk | [videos/07_tutup_periode.mp4](videos/07_tutup_periode.mp4) |
| 8 | **8. Laporan-laporan** | Laporan Penjualan, Pembelian, Stok, Keuangan & Audit | 73.1 dtk | [videos/08_laporan.mp4](videos/08_laporan.mp4) |
| 9 | **9. Pengaturan** | Profil Toko, Struk, Station POS, RBAC, Bot Telegram & DB | 68.0 dtk | [videos/09_pengaturan.mp4](videos/09_pengaturan.mp4) |
| 10 | **10. About** | Informasi Aplikasi, Tombol Pintas & Pemantau Log | 37.1 dtk | [videos/10_about.mp4](videos/10_about.mp4) |

---

## 1. 1. Aplikasi — Halaman Utama, Mode Siaga & Sesi Aplikasi
**Video:** `videos/01_aplikasi.mp4` (49.9 detik)

Pengenalan antarmuka utama, Dashboard KPI & pintasan cepat, penguncian layar Ctrl+L, serta aktivasi dan manajemen sesi pengguna.

### Langkah 1: Antarmuka Utama & Bilah Menu
- **Ringkasan Layar:** Menu utama A sampai J, profil toko cabang, jam WIB, dan indikator status Shift serta Station POS.
- **Penjelasan Lengkap:** Selamat datang di tutorial aplikasi TOKOKU POS. Di bagian atas tersedia sepuluh kelompok menu utama, identitas toko aktif, jam WIB real-time, serta status shift dan terminal kasir.
- **Tangkapan Layar:** ![Antarmuka Utama & Bilah Menu](stills/01_aplikasi/01_antarmuka_utama___bilah_menu.png)

### Langkah 2: Dashboard & Pintasan Cepat
- **Ringkasan Layar:** Ringkasan omset harian, grafik tren penjualan, serta 8 kartu pintasan cepat operasional.
- **Penjelasan Lengkap:** Halaman Dashboard merangkum omset hari ini, rincian metode pembayaran, grafik tren tujuh hari, dan delapan kartu pintasan cepat untuk akses harian tanpa membuka menu berulang kali.
- **Tangkapan Layar:** ![Dashboard & Pintasan Cepat](stills/01_aplikasi/02_dashboard___pintasan_cepat.png)

### Langkah 3: Mode Siaga Terminal [Ctrl+L]
- **Ringkasan Layar:** Kunci layar cepat [Ctrl+L]: mencegah akses tidak sah tanpa memutus sesi kasir aktif.
- **Penjelasan Lengkap:** Jika kasir meninggalkan meja sementara, tekan Ctrl L atau klik tombol Siaga untuk mengunci layar tanpa menutup transaksi maupun sesi shift.
- **Tangkapan Layar:** ![Mode Siaga Terminal [Ctrl+L]](stills/01_aplikasi/03_mode_siaga_terminal__ctrl_l.png)

### Langkah 4: Aktivasi Lisensi & Ganti Kasir
- **Ringkasan Layar:** Aktivasi lisensi per perangkat, ganti sesi kasir (Logout), serta keluar aplikasi aman.
- **Penjelasan Lengkap:** Dari menu Aplikasi Anda juga dapat mengecek lisensi perangkat pada menu Aktivasi Aplikasi, mengganti sesi kasir melalui Logout, atau menutup aplikasi dengan aman.
- **Tangkapan Layar:** ![Aktivasi Lisensi & Ganti Kasir](stills/01_aplikasi/04_aktivasi_lisensi___ganti_kasir.png)

---

## 2. 2. Penjualan — Transaksi Kasir POS, Shift & Retur Pembeli
**Video:** `videos/02_penjualan.mp4` (53.6 detik)

Alur lengkap harian kasir mulai buka shift, kas masuk/keluar laci, transaksi cepat POS [F1], hingga pengembalian barang [F6].

### Langkah 1: Manajemen Shift Kasir (X-Report)
- **Ringkasan Layar:** Buka Shift dengan modal kas awal, pantau penjualan tunai/QRIS, dan cetak X-Report.
- **Penjelasan Lengkap:** Pada menu Penjualan, kasir wajib membuka shift terlebih dahulu dengan mengisi modal kas awal laci. Layar ini menampilkan ringkasan penjualan per metode bayar dan riwayat shift secara langsung.
- **Tangkapan Layar:** ![Manajemen Shift Kasir (X-Report)](stills/02_penjualan/01_manajemen_shift_kasir__x_report.png)

### Langkah 2: Kas Masuk & Kas Keluar Laci (BKM/BKK)
- **Ringkasan Layar:** Catat mutasi kas non-POS (Cash Drop / Paid Out) agar kas diharapkan selalu klop.
- **Penjelasan Lengkap:** Catat penambahan uang kembalian atau pengeluaran kas kecil non-penjualan seperti pembelian alat tulis melalui dialog Kas Masuk dan Kas Keluar agar saldo laci tetap akurat.
- **Tangkapan Layar:** ![Kas Masuk & Kas Keluar Laci (BKM/BKK)](stills/02_penjualan/02_kas_masuk___kas_keluar_laci__bkm_bkk.png)

### Langkah 3: Layar Transaksi Kasir POS [F1]
- **Ringkasan Layar:** Mode kasir penuh [F1]: scan barcode [F2], bayar Tunai [F4] / QRIS [F8], cetak struk otomatis.
- **Penjelasan Lengkap:** Tekan F1 untuk membuka mode kasir layar penuh. Scan barcode barang ke kolom cari, tekan F4 untuk pembayaran tunai atau F8 untuk QRIS, lalu struk thermal tercetak otomatis.
- **Tangkapan Layar:** ![Layar Transaksi Kasir POS [F1]](stills/02_penjualan/03_layar_transaksi_kasir_pos__f1.png)

### Langkah 4: Retur Penjualan Konsumen [F6]
- **Ringkasan Layar:** Cari nomor struk, pilih item retur, stok kembali ke rak dan pengembalian dana tercatat.
- **Penjelasan Lengkap:** Untuk pengembalian barang pembeli, buka menu Retur Penjualan atau tekan F6. Cari nomor struk transaksi, tentukan jumlah retur, lalu stok dan kas refund otomatis tercatat.
- **Tangkapan Layar:** ![Retur Penjualan Konsumen [F6]](stills/02_penjualan/04_retur_penjualan_konsumen__f6.png)

---

## 3. 3. Operasional — Inventori KKSO, Price Tag, Barcode & Modul HRIS
**Video:** `videos/03_operasional.mp4` (90.4 detik)

Operasional harian toko: Stock Opname (KKSO), cetak label harga & barcode, jadwal shift karyawan, cuti/izin/lembur, cetak ID Card 6x8 QR, dan absensi.

### Langkah 1: Stock Opname Fisik (KKSO)
- **Ringkasan Layar:** Stock Opname KKSO: hitung stok fisik gudang & display serta koreksi selisih teraudit.
- **Penjelasan Lengkap:** Di menu Operasional, modul Inventori mengelola sesi Stock Opname fisik. Mulai sesi KKSO, input hitung fisik gudang maupun rak display, lalu finalisasi penyesuaian selisih.
- **Tangkapan Layar:** ![Stock Opname Fisik (KKSO)](stills/03_operasional/01_stock_opname_fisik__kkso.png)

### Langkah 2: Cetak Price Tag (Label Rak)
- **Ringkasan Layar:** Antrean cetak label rak otomatis dari update harga jual & promo toko aktif.
- **Penjelasan Lengkap:** Antrean Price Tag menampung perubahan harga dan promo aktif. Centang barang lalu cetak label harga rak secara massal maupun individual.
- **Tangkapan Layar:** ![Cetak Price Tag (Label Rak)](stills/03_operasional/02_cetak_price_tag__label_rak.png)

### Langkah 3: Cetak Barcode Produk & Handbook Kasir
- **Ringkasan Layar:** Cetak label stiker barcode produk (TSPL/A4) dan handbook barcode cepat kasir.
- **Penjelasan Lengkap:** Halaman Cetak Barcode digunakan untuk membuat stiker barcode produk eceran serta mencetak buku katalog barcode cepat untuk meja kasir.
- **Tangkapan Layar:** ![Cetak Barcode Produk & Handbook Kasir](stills/03_operasional/03_cetak_barcode_produk___handbook_kasi.png)

### Langkah 4: Jadwal Kerja Karyawan (Shift Roster)
- **Ringkasan Layar:** Atur jadwal shift kerja karyawan per toko & salin pola jadwal antar minggu.
- **Penjelasan Lengkap:** Kelola penugasan shift pagi, siang, malam, atau libur mingguan setiap karyawan melalui tabel roster, termasuk fitur salin jadwal antar minggu.
- **Tangkapan Layar:** ![Jadwal Kerja Karyawan (Shift Roster)](stills/03_operasional/04_jadwal_kerja_karyawan__shift_roster.png)

### Langkah 5: Pengajuan Cuti, Izin, Sakit & Lembur
- **Ringkasan Layar:** Pengajuan & persetujuan Cuti, Izin, Sakit, serta Lembur (SPKL) karyawan.
- **Penjelasan Lengkap:** Karyawan dapat mengajukan cuti tahunan, izin, sakit, maupun surat perintah lembur, lalu Supervisor menyetujui atau menolak sambil memantau kuota cuti.
- **Tangkapan Layar:** ![Pengajuan Cuti, Izin, Sakit & Lembur](stills/03_operasional/05_pengajuan_cuti__izin__sakit___lembur.png)

### Langkah 6: Cetak ID Card Karyawan (ISO/KTP + QR)
- **Ringkasan Layar:** Cetak kartu identitas karyawan vertikal/horizontal ukuran ISO KTP + foto 6x8 + QR absensi.
- **Penjelasan Lengkap:** Modul Cetak ID Card menampilkan pratinjau kartu ukuran standar ISO delapan koma lima kali lima koma empat sentimeter dengan foto enam kali delapan dan kode QR absensi.
- **Tangkapan Layar:** ![Cetak ID Card Karyawan (ISO/KTP + QR)](stills/03_operasional/06_cetak_id_card_karyawan__iso_ktp___qr.png)

### Langkah 7: Absensi Karyawan Scan QR
- **Ringkasan Layar:** Presensi masuk/pulang real-time dengan QR ID Card & monitoring keterlambatan.
- **Penjelasan Lengkap:** Karyawan cukup men-scan QR ID Card pada halaman Absensi untuk mencatat jam masuk dan pulang otomatis, atau Supervisor dapat melakukan koreksi kehadiran manual.
- **Tangkapan Layar:** ![Absensi Karyawan Scan QR](stills/03_operasional/07_absensi_karyawan_scan_qr.png)

### Langkah 8: Rekalkulasi & Sinkronisasi Saldo Stok
- **Ringkasan Layar:** Rekalkulasi ulang saldo stok aktual berdasarkan seluruh riwayat kartu stok.
- **Penjelasan Lengkap:** Gunakan utilitas Rekalkulasi Persediaan bila perlu menghitung ulang saldo stok real-time dari buku mutasi persediaan.
- **Tangkapan Layar:** ![Rekalkulasi & Sinkronisasi Saldo Stok](stills/03_operasional/08_rekalkulasi___sinkronisasi_saldo_sto.png)

---

## 4. 4. Pembelian — Siklus Pengadaan & Supply Chain (PR → PO → BPB → Retur)
**Video:** `videos/04_pembelian.mp4` (57.7 detik)

Proses pengadaan resmi dari permintaan stok PR, pemesanan PO ke pemasok, penerimaan barang & HPP di BPB, hingga retur supplier.

### Langkah 1: Siklus Pengadaan & Supply Chain Terpadu
- **Ringkasan Layar:** Pusat alur supply chain: pantau seluruh PR, PO, Penerimaan Barang, dan Retur Supplier.
- **Penjelasan Lengkap:** Menu Pembelian memandu pengadaan barang dari pemasok secara terurut, mulai dari permintaan pembelian PR, penerbitan PO resmi, penerimaan barang BPB, hingga retur pemasok.
- **Tangkapan Layar:** ![Siklus Pengadaan & Supply Chain Terpadu](stills/04_pembelian/01_siklus_pengadaan___supply_chain_terp.png)

### Langkah 2: Permintaan Pembelian (Purchase Request)
- **Ringkasan Layar:** Buat daftar rencana belanja barang (PR) dan lakukan persetujuan sebelum dibuat PO.
- **Penjelasan Lengkap:** Buat pengajuan kebutuhan barang berdasarkan stok minimum pada tab PR, lalu Supervisor atau Admin menyetujui item yang siap dipesan.
- **Tangkapan Layar:** ![Permintaan Pembelian (Purchase Request)](stills/04_pembelian/02_permintaan_pembelian__purchase_reque.png)

### Langkah 3: Purchase Order (PO Supplier Resmi)
- **Ringkasan Layar:** Terbitkan PO resmi dari PR disetujui beserta syarat termin pembayaran tunai/tempo.
- **Penjelasan Lengkap:** Terbitkan dokumen Purchase Order resmi ke supplier lengkap dengan harga beli kesepakatan, estimasi tanggal kirim, dan termin pembayaran tunai atau tempo.
- **Tangkapan Layar:** ![Purchase Order (PO Supplier Resmi)](stills/04_pembelian/03_purchase_order__po_supplier_resmi.png)

### Langkah 4: Penerimaan Barang Supplier (BPB / LPB)
- **Ringkasan Layar:** Input penerimaan fisik, batch & expired date; otomatis perbarui stok, HPP rata-rata, & Utang AP.
- **Penjelasan Lengkap:** Saat barang tiba dari supplier, input jumlah terima, nomor batch, dan tanggal kedaluwarsa di BPB. Stok gudang, HPP rata-rata bergerak, dan utang supplier langsung terupdate.
- **Tangkapan Layar:** ![Penerimaan Barang Supplier (BPB / LPB)](stills/04_pembelian/04_penerimaan_barang_supplier__bpb___lp.png)

### Langkah 5: Retur Pembelian ke Supplier
- **Ringkasan Layar:** Catat pengembalian barang ke pemasok untuk memotong stok dan saldo utang supplier.
- **Penjelasan Lengkap:** Jika ditemukan barang rusak atau kedaluwarsa saat terima barang, catat retur pembelian agar stok berkurang dan nilai utang usaha ke supplier ikut terpotong.
- **Tangkapan Layar:** ![Retur Pembelian ke Supplier](stills/04_pembelian/05_retur_pembelian_ke_supplier.png)

---

## 5. 5. Master Data — Katalog Produk, Satuan, Rak, Promosi, Member & Supplier
**Video:** `videos/05_master_data.mp4` (85.7 detik)

Pengelolaan data referensi utama ritel: produk & harga grosir, kategori, satuan, rak, promosi dengan live simulator, member, dan pemasok.

### Langkah 1: Master Data Produk & Harga Grosir
- **Ringkasan Layar:** Kelola katalog SKU, barcode, HPP, harga eceran, stok minimum, serta harga bertingkat.
- **Penjelasan Lengkap:** Menu Master Data diawali dari Master Produk untuk mengelola kode SKU, barcode, kategori, harga modal, harga jual eceran, hingga tingkatan harga grosir.
- **Tangkapan Layar:** ![Master Data Produk & Harga Grosir](stills/05_master_data/01_master_data_produk___harga_grosir.png)

### Langkah 2: Master Kategori & Pengelompokan
- **Ringkasan Layar:** Atur kategori barang untuk pengelompokan katalog & laporan penjualan.
- **Penjelasan Lengkap:** Kelompokkan produk berdasarkan kategori barang guna memudahkan filter pencarian barang dan analisis kontribusi penjualan per kategori.
- **Tangkapan Layar:** ![Master Kategori & Pengelompokan](stills/05_master_data/02_master_kategori___pengelompokan.png)

### Langkah 3: Master Data Satuan Kemasan
- **Ringkasan Layar:** Standarisasi kode & nama satuan jual/beli produk (PCS, BKS, BTL, DUS).
- **Penjelasan Lengkap:** Kelola daftar satuan unit barang seperti Pcs, Bungkus, Botol, Pack, maupun Dus agar konsisten antara penerimaan gudang dan penjualan kasir.
- **Tangkapan Layar:** ![Master Data Satuan Kemasan](stills/05_master_data/03_master_data_satuan_kemasan.png)

### Langkah 4: Master Rak Display & Gudang
- **Ringkasan Layar:** Atur rak display dan rak gudang serta penataan item planogram.
- **Penjelasan Lengkap:** Daftarkan kode rak area display toko maupun rak gudang belakang sehingga pergerakan stok antar rak dapat dilacak per lokasi.
- **Tangkapan Layar:** ![Master Rak Display & Gudang](stills/05_master_data/04_master_rak_display___gudang.png)

### Langkah 5: Master Data Promosi & Diskon
- **Ringkasan Layar:** Kelola promosi toko aktif dengan filter seragam: Potongan Langsung & Beli X Gratis Y.
- **Penjelasan Lengkap:** Pada halaman Master Promosi, admin dapat memfilter dan memantau promosi aktif bertipe Potongan Langsung maupun Beli X Gratis Y secara seragam.
- **Tangkapan Layar:** ![Master Data Promosi & Diskon](stills/05_master_data/05_master_data_promosi___diskon.png)

### Langkah 6: Form Promosi & Live Simulator Margin
- **Ringkasan Layar:** Pilih/scan target & hadiah terpisah, cek proteksi margin real-time sebelum simpan promo.
- **Penjelasan Lengkap:** Pada dialog Tambah Promosi, pilih atau scan item target maupun item hadiah secara independen lalu lihat Live Simulator untuk memastikan promo tidak rugi di bawah HPP modal.
- **Tangkapan Layar:** ![Form Promosi & Live Simulator Margin](stills/05_master_data/06_form_promosi___live_simulator_margin.png)

### Langkah 7: Master Data Pelanggan & Poin Member
- **Ringkasan Layar:** Kelola database member pelanggan, tier keanggotaan, dan saldo poin loyalitas.
- **Penjelasan Lengkap:** Daftarkan pelanggan setia dalam tingkatan Regular, Silver, Gold, hingga Platinum beserta pencatatan poin belanja loyalitas mereka.
- **Tangkapan Layar:** ![Master Data Pelanggan & Poin Member](stills/05_master_data/07_master_data_pelanggan___poin_member.png)

### Langkah 8: Master Data Supplier & Pemasok
- **Ringkasan Layar:** Kelola profil pemasok, NPWP/PKP, rekening bank, dan termin jatuh tempo (TOP).
- **Penjelasan Lengkap:** Simpan kontak, status PKP pajak, nomor rekening, dan jangka waktu jatuh tempo setiap pemasok untuk modul pembelian dan pelunasan utang.
- **Tangkapan Layar:** ![Master Data Supplier & Pemasok](stills/05_master_data/08_master_data_supplier___pemasok.png)

---

## 6. 6. Keuangan — Utang/Piutang, Pajak PPN, CoA, Jurnal Umum & Aktiva Tetap
**Video:** `videos/06_keuangan.mp4` (72.9 detik)

Siklus akuntansi ritel terintegrasi: AP/AR, rekap PPN & e-Faktur, Bagan Akun, Jurnal Berpasangan, Aktiva Tetap, dan Saldo Awal.

### Langkah 1: Kelola Utang Usaha Supplier (AP)
- **Ringkasan Layar:** Pantau tagihan jatuh tempo supplier (AP), catat cicilan, dan potong retur pembelian.
- **Penjelasan Lengkap:** Di menu Keuangan, modul Utang Usaha memantau tagihan tempo penerimaan barang dari pemasok beserta pencatatan pembayaran atau cicilan utang hingga lunas.
- **Tangkapan Layar:** ![Kelola Utang Usaha Supplier (AP)](stills/06_keuangan/01_kelola_utang_usaha_supplier__ap.png)

### Langkah 2: Kelola Piutang Dagang Konsumen (AR)
- **Ringkasan Layar:** Kelola faktur piutang pelanggan kredit (AR) serta catat pelunasan bertahap.
- **Penjelasan Lengkap:** Modul Piutang Dagang mencatat tagihan penjualan kredit pelanggan beserta penerimaan angsuran piutang dan status keterlambatan.
- **Tangkapan Layar:** ![Kelola Piutang Dagang Konsumen (AR)](stills/06_keuangan/02_kelola_piutang_dagang_konsumen__ar.png)

### Langkah 3: Rekapitulasi PPN & e-Faktur Pajak
- **Ringkasan Layar:** Rekapitulasi PPN Keluaran, PPN Masukan, dan DPP masa pajak siap pelaporan.
- **Penjelasan Lengkap:** Lihat ringkasan PPN Keluaran dari penjualan kena pajak dibandingkan dengan PPN Masukan dari pembelian faktur pajak supplier.
- **Tangkapan Layar:** ![Rekapitulasi PPN & e-Faktur Pajak](stills/06_keuangan/03_rekapitulasi_ppn___e_faktur_pajak.png)

### Langkah 4: Bagan Akun (Chart of Accounts)
- **Ringkasan Layar:** Kelola struktur kode akun pembukuan (CoA) berpasangan untuk seluruh transaksi.
- **Penjelasan Lengkap:** Bagan Akun menyediakan daftar akun akuntansi standar ritel mulai dari Aset, Liabilitas, Ekuitas, Pendapatan, HPP, hingga Beban Operasional.
- **Tangkapan Layar:** ![Bagan Akun (Chart of Accounts)](stills/06_keuangan/04_bagan_akun__chart_of_accounts.png)

### Langkah 5: Buku Besar & Jurnal Umum (Double-Entry)
- **Ringkasan Layar:** Audit jurnal otomatis maupun jurnal manual dengan keseimbangan Debit & Kredit.
- **Penjelasan Lengkap:** Seluruh penjualan POS, BPB, pelunasan AP maupun AR, dan transaksi kas otomatis menghasilkan jurnal berpasangan seimbang di Buku Besar ini.
- **Tangkapan Layar:** ![Buku Besar & Jurnal Umum (Double-Entry)](stills/06_keuangan/05_buku_besar___jurnal_umum__double_ent.png)

### Langkah 6: Daftar Aktiva Tetap & Penyusutan
- **Ringkasan Layar:** Inventaris aktiva tetap toko, nilai perolehan, buku bersih, & posting penyusutan.
- **Penjelasan Lengkap:** Catat aset toko seperti rak gondola atau perangkat komputer kasir, hitung nilai buku bersih, serta jalankan penyusutan bulanan otomatis.
- **Tangkapan Layar:** ![Daftar Aktiva Tetap & Penyusutan](stills/06_keuangan/06_daftar_aktiva_tetap___penyusutan.png)

### Langkah 7: Saldo Awal & Modal Usaha
- **Ringkasan Layar:** Input saldo pembuka neraca (Kas, Bank, Utang/Piutang awal, dan Modal Pemilik).
- **Penjelasan Lengkap:** Gunakan Saldo Awal untuk menginput posisi kas, saldo bank, persediaan, serta modal awal pemilik ketika pertama kali mulai memakai TOKOKU.
- **Tangkapan Layar:** ![Saldo Awal & Modal Usaha](stills/06_keuangan/07_saldo_awal___modal_usaha.png)

---

## 7. 7. Tutup Periode — Tutup Hari (EOD Z-Report), Tutup Bulan (EOM) & Arsip
**Video:** `videos/07_tutup_periode.mp4` (35.7 detik)

Penutupan buku harian Z-Report, penutupan buku bulanan EOM beserta penguncian jurnal, serta peninjauan riwayat arsip.

### Langkah 1: Tutup Hari / End of Day (Z-Report)
- **Ringkasan Layar:** Rekonsiliasi harian toko: verifikasi semua shift tertutup lalu proses EOD & cetak Z-Report.
- **Penjelasan Lengkap:** Di menu Tutup Periode, lakukan Tutup Harian di penghujung jam operasional toko untuk mengunci transaksi harian, merangkum Z-Report, dan memposting ringkasan jurnal harian.
- **Tangkapan Layar:** ![Tutup Hari / End of Day (Z-Report)](stills/07_tutup_periode/01_tutup_hari___end_of_day__z_report.png)

### Langkah 2: Tutup Bulan / Month End Closing (EOM)
- **Ringkasan Layar:** Kunci buku bulanan (EOM), amankan periode pembukuan, dan finalisasi laporan bulanan.
- **Penjelasan Lengkap:** Pada akhir bulan, jalankan Tutup Bulan EOM untuk mengunci periode akuntansi bulanan, menjalankan penyusutan aset tetap, dan memastikan laporan keuangan konsisten.
- **Tangkapan Layar:** ![Tutup Bulan / Month End Closing (EOM)](stills/07_tutup_periode/02_tutup_bulan___month_end_closing__eom.png)

### Langkah 3: Arsip Riwayat Penutupan Periode
- **Ringkasan Layar:** Riwayat arsip Z-Report harian dan closing bulanan siap tinjau & ekspor ulang.
- **Penjelasan Lengkap:** Semua dokumen hasil penutupan harian EOD maupun bulanan EOM tersimpan rapi di Arsip Periode untuk ditinjau ulang atau dicetak kembali kapan pun dibutuhkan.
- **Tangkapan Layar:** ![Arsip Riwayat Penutupan Periode](stills/07_tutup_periode/03_arsip_riwayat_penutupan_periode.png)

---

## 8. 8. Laporan-laporan — Laporan Penjualan, Pembelian, Stok, Keuangan & Audit
**Video:** `videos/08_laporan.mp4` (73.1 detik)

Eksplorasi seluruh laporan analitik layar penuh: penjualan, retur, BPB, kartu stok & mutasi, 5 laporan keuangan, Pareto ABC, & absensi.

### Langkah 1: Laporan Penjualan (Nota, Detail & Item)
- **Ringkasan Layar:** Laporan penjualan kasir: filter periode, lihat rincian nota, dan ekspor Excel/CSV.
- **Penjelasan Lengkap:** Menu Laporan membuka jendela laporan layar penuh dengan filter tanggal serta ekspor Excel. Laporan Penjualan tersedia dalam mode ringkasan per nota, detail item, hingga rekap SKU.
- **Tangkapan Layar:** ![Laporan Penjualan (Nota, Detail & Item)](stills/08_laporan/01_laporan_penjualan__nota__detail___it.png)

### Langkah 2: Laporan Retur Penjualan Konsumen
- **Ringkasan Layar:** Audit seluruh transaksi pengembalian barang konsumen dan nilai refund.
- **Penjelasan Lengkap:** Pantau seluruh nota retur pelanggan beserta nilai pengembalian dana dan alasan retur pada Laporan Retur Penjualan.
- **Tangkapan Layar:** ![Laporan Retur Penjualan Konsumen](stills/08_laporan/02_laporan_retur_penjualan_konsumen.png)

### Langkah 3: Laporan Pembelian & Penerimaan Barang (BPB)
- **Ringkasan Layar:** Rekap histori penerimaan barang supplier (BPB/LPB) per periode & pemasok.
- **Penjelasan Lengkap:** Tinjau rekap pembelian barang dari seluruh supplier lengkap dengan nilai DPP, PPN masukan, dan total faktur.
- **Tangkapan Layar:** ![Laporan Pembelian & Penerimaan Barang (BPB)](stills/08_laporan/03_laporan_pembelian___penerimaan_baran.png)

### Langkah 4: Laporan Saldo, Kartu Stok & Mutasi LPPTK
- **Ringkasan Layar:** Pantau saldo persediaan terkini, rincian Kartu Stok per SKU, dan rekap mutasi LPPTK.
- **Penjelasan Lengkap:** Laporan Persediaan menampilkan saldo stok terkini seluruh produk, Kartu Stok per barang, hingga rekapitulasi mutasi masuk dan keluar.
- **Tangkapan Layar:** ![Laporan Saldo, Kartu Stok & Mutasi LPPTK](stills/08_laporan/04_laporan_saldo__kartu_stok___mutasi_l.png)

### Langkah 5: Laporan Keuangan Backoffice (Neraca & Laba Rugi)
- **Ringkasan Layar:** 5 Laporan Keuangan lengkap (Neraca, Laba Rugi, Ekuitas, Arus Kas, CALK).
- **Penjelasan Lengkap:** Laporan Keuangan menyajikan Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, dan Catatan Atas Laporan Keuangan langsung dari Buku Besar.
- **Tangkapan Layar:** ![Laporan Keuangan Backoffice (Neraca & Laba Rugi)](stills/08_laporan/05_laporan_keuangan_backoffice__neraca_.png)

### Langkah 6: Analisis Pareto ABC & Barang Mati
- **Ringkasan Layar:** Identifikasi produk paling laris (Pareto ABC), stok lambat, dan anomali transaksi kasir.
- **Penjelasan Lengkap:** Gunakan Laporan Analisis Pareto ABC untuk menemukan produk penyumbang omset terbesar, serta laporan Barang Mati dan Audit Kasir untuk pengawasan toko.
- **Tangkapan Layar:** ![Analisis Pareto ABC & Barang Mati](stills/08_laporan/06_analisis_pareto_abc___barang_mati.png)

### Langkah 7: Laporan Rekapitulasi Absensi Karyawan
- **Ringkasan Layar:** Rekap kehadiran, keterlambatan, serta status cuti/izin karyawan terfilter tanggal.
- **Penjelasan Lengkap:** Pantau tingkat kehadiran, keterlambatan, izin, sakit, cuti, dan jam kerja karyawan per periode dalam Laporan Absensi.
- **Tangkapan Layar:** ![Laporan Rekapitulasi Absensi Karyawan](stills/08_laporan/07_laporan_rekapitulasi_absensi_karyawa.png)

---

## 9. 9. Pengaturan — Profil Toko, Struk, Station POS, RBAC, Bot Telegram & DB
**Video:** `videos/09_pengaturan.mp4` (68.0 detik)

Konfigurasi sistem toko: identitas cabang & logo, nota struk, terminal POS, hak akses RBAC + foto staf, Telegram, dan database MySQL.

### Langkah 1: Profil Toko & Logo Cabang
- **Ringkasan Layar:** Ubah nama toko, alamat, telepon, dan logo cabang yang terhubung ke struk & ID Card.
- **Penjelasan Lengkap:** Di menu Pengaturan, atur identitas toko, alamat, nomor telepon, serta unggah logo usaha yang tampil pada aplikasi, struk kasir, dan ID Card karyawan.
- **Tangkapan Layar:** ![Profil Toko & Logo Cabang](stills/09_pengaturan/01_profil_toko___logo_cabang.png)

### Langkah 2: Pengaturan Tampilan Nota Struk
- **Ringkasan Layar:** Konfigurasi header, footer pesan konsumen, & ukuran cetak nota struk thermal.
- **Penjelasan Lengkap:** Sesuaikan catatan kaki struk seperti ucapan terima kasih maupun informasi garansi retur untuk ukuran kertas thermal lima puluh delapan maupun delapan puluh milimeter.
- **Tangkapan Layar:** ![Pengaturan Tampilan Nota Struk](stills/09_pengaturan/02_pengaturan_tampilan_nota_struk.png)

### Langkah 3: Konfigurasi Station POS & Hardware
- **Ringkasan Layar:** Pilih station register POS, pengaturan printer kasir, dan koneksi jaringan lokal.
- **Penjelasan Lengkap:** Pilih identitas terminal kasir seperti POS-01, port printer thermal, serta sinkronisasi mode jaringan client maupun server.
- **Tangkapan Layar:** ![Konfigurasi Station POS & Hardware](stills/09_pengaturan/03_konfigurasi_station_pos___hardware.png)

### Langkah 4: Hak Akses Pengguna (RBAC) & Foto Staf
- **Ringkasan Layar:** Manajemen pengguna, role & permission granular, plus unggah foto profil karyawan 6x8.
- **Penjelasan Lengkap:** Kelola akun pengguna, role izin akses per modul, NIK, dan unggah foto karyawan enam kali delapan yang langsung tersinkron dengan modul cetak ID Card.
- **Tangkapan Layar:** ![Hak Akses Pengguna (RBAC) & Foto Staf](stills/09_pengaturan/04_hak_akses_pengguna__rbac____foto_sta.png)

### Langkah 5: Konfigurasi Notifikasi Bot Telegram
- **Ringkasan Layar:** Konfigurasi Bot Telegram untuk notifikasi EOD, stok minimum, & aktivitas penting toko.
- **Penjelasan Lengkap:** Hubungkan token Bot Telegram dan daftar ID penerima untuk mengirimkan laporan otomatis penjualan harian, peringatan stok kritis, maupun anomali kasir.
- **Tangkapan Layar:** ![Konfigurasi Notifikasi Bot Telegram](stills/09_pengaturan/05_konfigurasi_notifikasi_bot_telegram.png)

### Langkah 6: Koneksi Database MySQL & Backup / Restore
- **Ringkasan Layar:** Pengaturan koneksi server MySQL, sinkronisasi offline, dan cadangan database.
- **Penjelasan Lengkap:** Atur koneksi database pusat MySQL, jalankan sinkronisasi mirror SQLite offline, serta kelola pencadangan maupun pemulihan database secara terenkripsi.
- **Tangkapan Layar:** ![Koneksi Database MySQL & Backup / Restore](stills/09_pengaturan/06_koneksi_database_mysql___backup___re.png)

---

## 10. 10. About — Informasi Aplikasi, Tombol Pintas & Pemantau Log
**Video:** `videos/10_about.mp4` (37.1 detik)

Informasi versi dan lisensi TOKOKU, panduan shortcut keyboard kasir lengkap, serta pemantau log aktivitas sistem.

### Langkah 1: Tentang TOKOKU POS
- **Ringkasan Layar:** Informasi versi aplikasi, status lisensi hardware, dan ringkasan arsitektur sistem.
- **Penjelasan Lengkap:** Menu About menyediakan informasi versi resmi TOKOKU, profil station terminal, status lisensi perangkat, dan tombol pintas menuju alat diagnosa.
- **Tangkapan Layar:** ![Tentang TOKOKU POS](stills/10_about/01_tentang_tokoku_pos.png)

### Langkah 2: Daftar Tombol Pintas Keyboard Kasir
- **Ringkasan Layar:** Referensi lengkap shortcut F1–F12, Ctrl+B Dashboard, Ctrl+L Siaga, & F5 Refresh.
- **Penjelasan Lengkap:** Buka panduan Tombol Pintas untuk melihat seluruh shortcut keyboard kasir dan sistem seperti F1 ke POS, F2 fokus barcode, F4 bayar tunai, F8 QRIS, hingga F11 mode layar penuh.
- **Tangkapan Layar:** ![Daftar Tombol Pintas Keyboard Kasir](stills/10_about/02_daftar_tombol_pintas_keyboard_kasir.png)

### Langkah 3: Pemantau Log Aktivitas & Folder Log
- **Ringkasan Layar:** Tinjau catatan log operasional langsung di layar atau buka folder logs/ untuk troubleshooting.
- **Penjelasan Lengkap:** Pemantau Log menampilkan catatan aktivitas aplikasi maupun galat teknis secara real-time, dan menu Folder Log membuka direktori file log untuk tim dukungan teknis.
- **Tangkapan Layar:** ![Pemantau Log Aktivitas & Folder Log](stills/10_about/03_pemantau_log_aktivitas___folder_log.png)
