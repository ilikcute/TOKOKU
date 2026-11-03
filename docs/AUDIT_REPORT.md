# LAPORAN AUDIT MENYELURUH (COMPREHENSIVE CODEBASE AUDIT) — TOKOKU POS & RETAIL

**Tanggal Audit:** 3 November 2026  
**Auditor:** Senior Full-Stack & Systems Infrastructure Auditor (Ponytail Mode)  
**Lingkup Pemeriksaan:** Seluruh repositori (Backend FastAPI, Database MySQL & SQLite Mirror, Accounting GL, POS Cashier, Inventory Ledger, Procurement, Desktop GUI Tkinter/CustomTkinter)  
**Asumsi Skala & Lingkungan Operasional:** 1 unit toko ritel fisik dengan beberapa mesin/stasiun kerja (1 PC Server/Admin, 2–3 stasiun kasir POS, dan perangkat pemindai opname mobile via LAN lokal). Database pusat berjalan di MySQL (`pos_inventory_db`) dengan cermin lokal SQLite (`tokoku.db`) pada stasiun kasir untuk ketahanan offline (*dual-engine architecture*).

---

## What this repo does
TOKOKU adalah aplikasi desktop enterprise retail Point of Sale (POS), manajemen inventori gudang/rak, pengadaan barang (*procurement*), dan sistem akuntansi berpasangan (*double-entry General Ledger*) terintegrasi. Sistem menangani transaksi multi-kasir, penerimaan barang supplier, kartu stok pergerakan barang perpetually-valued (*Moving Average Costing*), rekonsiliasi kas laci per shift, hingga penutupan periode buku harian (EOD) dan bulanan (EOM).

---

## Temuan Audit Berdasarkan Bukti Kode Nyata

### Must Fix (Kritikal: Bug, Integritas Data, & Masalah Multi-Stasiun)

1. **Pemanggilan `mysql_engine.dispose()` memutus seluruh connection pool global aplikasi** (`app/sync_service.py:90, 393, 625, 998, 1063`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Layanan sinkronisasi data master dan status koneksi dual-engine (MySQL pusat vs SQLite lokal).
   - **Problem:** Fungsi `get_mysql_engine()` mengembalikan singleton global `app.database.engine`. Di dalam blok `finally:` pada `get_sync_status()`, `upload_offline_transactions()`, dan `sync_mysql_to_sqlite_mirror()`, kode memanggil `mysql_engine.dispose()`. Setiap kali status sinkronisasi diperiksa (yang dipanggil berkala oleh dialog backup/database UI), koneksi aktif pool MySQL (`pool_size=30, max_overflow=50`) diputus paksa. Akibatnya, stasiun kasir atau thread lain yang sedang melakukan checkout atau mutasi stok secara konkuren di jaringan LAN mengalami kegagalan koneksi putus tiba-tiba (*Connection reset by peer* / *QueuePool limit reached*).
   - **Fix:** Hapus seluruh baris `mysql_engine.dispose()` pada shared singleton engine di `app/sync_service.py`. Biarkan connection pool dikelola oleh siklus hidup aplikasi FastAPI.
   - **If we skip it:** Stasiun kasir di toko akan sering mengalami timeout atau error koneksi database putus secara acak saat ada dialog UI yang memeriksa status sinkronisasi.

2. **Sinkronisasi transaksi offline menyertakan ID primary key SQLite dan mengabaikan split payments** (`app/sync_service.py:494-508`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Jalur sinkronisasi langsung untuk mengunggah transaksi kasir offline yang tersimpan di SQLite lokal ke server pusat MySQL saat koneksi LAN pulih.
   - **Problem:** Baris 494 mengekstrak kolom transaksi dengan `trx_dict = {col.name: getattr(trx, col.name) for col in Transaction.__table__.columns if col.name != "details"}` tanpa mengecualikan kolom `id`. Saat transaksi offline disalin ke MySQL, sistem mencoba melakukan insert dengan ID dari SQLite lokal (misal `id=1`). Jika di database pusat MySQL sudah ada transaksi dengan ID 1 dari stasiun kasir lain, query melempar `IntegrityError: (1062, "Duplicate entry '1' for key 'transactions.PRIMARY'")` dan seluruh batch upload offline gagal. Selain itu, rincian pembayaran `TransactionPayment` sama sekali tidak disalin pada fungsi ini.
   - **Fix:** Tambahkan pengecualian `"id"` dan `"payments"` pada `trx_dict` (sebagaimana sudah diterapkan pada rute API baris 793), lalu tambahkan loop penyalinan baris anak `TransactionPayment`.
   - **If we skip it:** Stasiun kasir yang sempat offline tidak akan bisa mengunggah transaksi kembali ke server pusat jika nomor ID SQLite bertabrakan dengan ID MySQL di server.

3. **Rekalkulasi shift memotong seluruh nilai retur (termasuk retur kredit/non-tunai) dari kas laci** (`app/routers/shift_router.py:138-150` & `app/models.py:1182-1205`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Perhitungan ulang omset dan uang laci saat kasir melakukan penutupan shift (`close_shift`) atau rekonsiliasi kas fisik.
   - **Problem:** Di baris 139-150, query `recalculate_shift_sales` menjumlahkan seluruh retur dari tabel `sales_returns` tanpa membedakan metode pengembalian, lalu mengurangkan totalnya langsung dari `c_cash` (penjualan tunai laci kasir). Jika konsumen mengembalikan barang yang dibeli dengan tempo kredit (piutang) atau non-tunai sebesar Rp 1.000.000, target kas laci (`expected_cash`) dipotong Rp 1.000.000 padahal kasir tidak mengeluarkan uang tunai fisik sepeser pun. Hal ini terjadi karena tabel `sales_returns` pada model ORM belum memiliki kolom `refund_method`.
   - **Fix:** Tambahkan kolom `refund_method` pada tabel `sales_returns` di `app/models.py` (default `CASH`), simpan metode refund saat endpoint retur dipanggil, dan di `recalculate_shift_sales` hanya kurangkan retur ber-metode `CASH` dari kas tunai laci, serta kurangkan retur `CREDIT` dari saldo omset kredit.
   - **If we skip it:** Kasir akan selalu mengalami selisih kas fisik semu (*false discrepancy*) setiap kali ada retur barang tempo/kredit atau non-tunai.

4. **Penerimaan barang langsung tanpa PO (Direct BPB) tunai mengkredit Utang Usaha (2101), merusak subledger AP** (`app/services/journal_service.py:602-612` & `app/routers/procurement_router.py:1806`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Pembuatan jurnal otomatis akuntansi double-entry saat penerimaan barang dari supplier (BPB).
   - **Problem:** Pada `procurement_router.py:1806`, penerimaan barang tanpa PO yang dibayar tunai (`payment_term="CASH"`) tidak membuat record `AccountsPayable`. Namun pada `journal_service.py:602`, helper `_is_cash_goods_receipt` memiliki pengecekan: `if not getattr(receipt, "po_id", None): return False`. Karena `po_id` bernilai `None`, fungsi selalu mengembalikan `False` dan menganggap BPB tersebut bertempo. Akibatnya, jurnal yang dibuat mengkredit Akun `2101` (Utang Usaha) alih-alih Akun `1101` (Kas). Hal ini membuat saldo akun Utang Usaha di Neraca membesar tanpa ada tagihan di subledger buku pembantu utang (AP), dan pengeluaran kas tunai tidak tercatat di buku besar.
   - **Fix:** Ubah `_is_cash_goods_receipt` agar memeriksa keberadaan record `AccountsPayable` terkait (`has_ap`). Jika tidak ada record AP dan `po_id` kosong, kembalikan `True` agar jurnal mengkredit akun Kas `1101`.
   - **If we skip it:** Laporan Neraca akan menampilkan utang usaha supplier fiktif dan buku pembantu utang (AP) tidak akan pernah klop (*unreconciled*) dengan Buku Besar Umum.

5. **Jurnal penyesuaian Stock Opname melakukan kompensasi selisih (netting) dan membisu saat net selisih Rp 0** (`app/routers/inventory_router.py:1211-1218` & `app/services/journal_service.py:1038-1075`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Pembuatan jurnal penyesuaian nilai persediaan fisik ke General Ledger saat Stock Opname (KKSO) difinalisasi.
   - **Problem:** Di baris 1211, sistem menghitung `total_diff_amt = sum(it.difference_amount)`. Jika terdapat barang hilang/rusak (defisit -Rp 200.000) dan barang berlebih (surplus +Rp 200.000), nilai total neto menjadi Rp 0. Pengecekan `if total_diff_amt != Decimal("0.00"):` mengevaluasi ke `False` sehingga TIDAK ADA jurnal penyesuaian yang diposting sama sekali ke General Ledger. Selain itu, jika neto tidak nol, sistem hanya membukukan satu baris selisih bersih, mengaburkan kerugian beban penyusutan riil (*shrinkage loss*) dan pendapatan surplus persediaan.
   - **Fix:** Pisahkan komputasi total defisit dan total surplus secara independen di `finalize_stock_opname_session`. Buat jurnal yang mendebet Akun 6201 (Beban Defisit) untuk seluruh barang kurang, dan mengkredit Akun 4202 (Pendapatan Surplus) untuk seluruh barang lebih secara simultan.
   - **If we skip it:** Saldo persediaan di GL tidak mencerminkan perubahan fisik di gudang saat opname memiliki defisit dan surplus yang saling meniadakan.

---

### Should Fix (Kualitas, Keandalan Multi-Mesin, & UX Frontend)

6. **Filter Supplier dan Satuan pada Master Produk hanya memeriksa 25 item halaman aktif di memori klien** (`desktop/views/master_product_view.py:157-170, 438-450`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Filter dropdown supplier dan satuan pada tabel data Master Produk di desktop UI.
   - **Problem:** Dropdown `cb_filter_supplier` dan `cb_filter_unit` diikat dengan `on_select=lambda: self._render_table()`. Fungsi `_render_table()` hanya memfilter list `self.products` yang berisi 25 item hasil paginasi server. Dari 18.198 produk di database, jika pengguna memilih supplier tertentu yang kebetulan tidak berada di 25 item halaman pertama, tabel menampilkan "0 produk" padahal produk supplier tersebut ada di database. Parameter `supplier_id` sebenarnya sudah didukung di backend (`GET /api/products?supplier_id=...`), tetapi frontend tidak menggunakannya.
   - **Fix:** Hubungkan `cb_filter_supplier` ke `load_data(reset_page=True)`, kirim `supplier_id` ke endpoint server `api_client.get_products()`, dan hapus filter lokal yang terpotong paginasi.
   - **If we skip it:** Pengguna toko tidak dapat mencari barang berdasarkan supplier atau satuan melalui master produk karena 99.8% data tidak tersaring.

7. **Inkonsistensi zona waktu lokal `datetime.now()` pada default kolom ORM dan nomor nota POS** (`app/models.py:137-1404` & `app/routers/pos_router.py:1075`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Standarisasi pencatatan waktu transaksi dan audit log ke Waktu Indonesia Barat (WIB = UTC+7).
   - **Problem:** Banyak kolom model ORM (seperti `Transaction.created_at`, `StockMovement.created_at`, `ShiftLog.start_time`) menggunakan `default=datetime.now`. Di `pos_router.py:1075`, nomor nota juga dibentuk dengan `datetime.now().strftime(...)`. Jika sistem PC server berjalan dengan pengaturan waktu UTC, transaksi kasir antara pukul 00:00 s.d. 06:59 WIB akan tersimpan dengan tanggal UTC kemarin malam, sehingga tereliminasi dari filter laporan omset harian dan EOD tanggal berjalan.
   - **Fix:** Gunakan `get_now_wib_naive()` dari `app.utils.timezone` sebagai default kolom ORM dan pada pembuatan format string `trx_no`.
   - **If we skip it:** Transaksi yang terjadi dini hari akan salah masuk ke hari sebelumnya pada server dengan clock non-WIB.

8. **HPP Retur Penjualan pada laporan Z-Report menggunakan harga beli master saat ini bukan HPP historis** (`app/routers/eod_router.py:73-82`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Perhitungan margin laba kotor harian pada proses Tutup Hari (Close The Day / EOD Z-Report).
   - **Problem:** Pada perhitungan beban pokok retur (`ret_cogs_q`), sistem mengalikan kuantitas retur dengan `Product.buy_price` saat ini. Jika produk telah mengalami kenaikan/penurunan harga beli pada penerimaan BPB baru, nilai HPP barang yang dikembalikan dihitung menggunakan harga beli terbaru, bukan harga pokok rata-rata saat barang tersebut dijual/diretur.
   - **Fix:** Tambahkan kolom snapshot `unit_cost` pada `SalesReturnDetail` saat retur dicatat, dan gunakan kolom tersebut pada agregasi `ret_cogs_q` di `eod_router.py`.
   - **If we skip it:** Laba kotor pada laporan Z-Report dan penutupan harian akan mengalami distorsi margin jika harga beli master produk telah berubah.

9. **Pemindaian hitungan fisik KKSO mobile tanpa pessimistic lock rentan penimpaan data antar staf** (`app/routers/inventory_router.py:503-506`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
   - **What this is:** Endpoint penerimaan hitungan fisik barang dari pemindai mobile LAN (`POST /api/inventory/opname/{id}/counts`).
   - **Problem:** Pada `submit_stock_opname_counts`, record `StockOpnameItem` diambil dengan query biasa tanpa `.with_for_update()`. Jika dua staf dengan perangkat berbeda memindai produk yang sama dari sisi rak yang berbeda secara hampir bersamaan, pembacaan dan penulisan hitungan fisik dapat saling menimpa (*lost update*).
   - **Fix:** Tambahkan `.with_for_update()` saat mengambil baris `StockOpnameItem` pada `submit_stock_opname_counts`.
   - **If we skip it:** Jumlah fisik hasil hitungan opname salah satu staf dapat hilang tertimpa oleh staf lain.

---

### Nice to Have (Optimalisasi Kinerja & Kebersihan Kode)

10. **Query Laporan Arus Kas memicu temporary table disk pada MySQL karena DISTINCT pada kolom berskala besar** (`app/services/financial_report_service.py:836`) - Selesai di perbaiki
   - **Status:** - Selesai di perbaiki
    - **What this is:** Penyusunan Laporan Arus Kas Metode Langsung (`get_cash_flow_statement`).
    - **Problem:** Pemanggilan `cash_entries_q.distinct().all()` menggabungkan tabel `JournalEntry` dan `JournalLine`. Karena `JournalEntry` memiliki kolom teks bebas (`notes = Column(Text)`), MySQL mengalokasikan temporary table di disk untuk menyelesaikan DISTINCT saat jumlah transaksi jurnal meningkat.
    - **Fix:** Ganti DISTINCT join dengan filter subquery `JournalEntry.id.in_(db.query(JournalLine.journal_entry_id).filter(...))`.
    - **If we skip it:** Pembukaan laporan arus kas sedikit lebih lambat saat data jurnal telah mencapai ratusan ribu baris.

---

## Verdict
Sistem TOKOKU memiliki fondasi transaksi atomik, integritas dokumen, dan skema akuntansi yang sangat baik. Fokus perbaikan pertama wajib diarahkan pada **Temuan 1 (penghapusan `mysql_engine.dispose()` agar koneksi stasiun LAN tidak terputus)**, **Temuan 2 (pencegahan tabrakan ID sinkronisasi offline)**, dan **Temuan 3 & 4 (koreksi perhitungan uang kas laci saat retur non-tunai serta akurasi jurnal direct BPB)**.

## Lean
Perbaikan atas 10 temuan di atas dapat diselesaikan dengan memodifikasi sekitar **~120 baris kode** tanpa menambahkan dependensi baru (`0 dependencies added`).

## Not checked
Pengujian fisik perangkat keras keras riil printer thermal ESC/POS 58mm/80mm via port serial/USB dan customer display Pole VFD pada mesin stasiun fisik (audit dilakukan pada tingkat driver kode software dan simulasi data).
