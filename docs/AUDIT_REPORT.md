# Laporan Audit Gelombang 1: POS & Shift (Baris demi Baris)

- **Tanggal Audit**: 2026-12-12
- **Cakupan**: 19 file inti modul **POS & Shift** (+ hook `journal_service.py` & `pos_sales_return_modal.py`), diaudit **read-only** tanpa mengubah kode sumber repositori.
- **Lensa Audit**: Bug/logika bisnis, integritas data & akuntansi, performa/konkurensi, keamanan, aksesibilitas (A11y/keyboard/grab), dan code bloat/duplikasi (`ponytail-audit`).
- **Catatan Baseline**: Temuan yang sudah diperbaiki sebelumnya (mis. `get_or_create_avg_cost` savepoint di `moving_average_service.py`, `UIButton` hover contrast, `CTkEntry` focus lifecycle, pemblokiran `TRANSFER` pada checkout & retur di `pos_router.py`) tidak diduplikasi ulang di laporan ini.

---

## Must fix

### 1. [Bug] Tombol submit Retur Penjualan terkunci permanen setelah 1 retur berhasil — [SELESAI]
- **Lokasi**: [pos_sales_return_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_view.py#L266-L280), [L495](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_view.py#L495), [L556](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_view.py#L556)
- **Masalah**: `_submit_return()` menonaktifkan tombol (`self.btn_submit_return.configure(state="disabled", text="Memproses Retur...")` di L495). Saat berhasil, `_on_done` memanggil `self._reset_form()` (L556), tetapi `_reset_form()` (L266-280) tidak pernah mengembalikan `state="normal"` dan teks tombol (berbeda dengan `_on_err` di L561).
- **Skenario Gagal**: Kasir memproses 1 retur sukses -> membuka/mencari nota kedua di modal/tab retur yang sama -> tombol **Proses Retur & Pengembalian Dana** tetap `disabled` selamanya sampai view/modal ditutup dan dibuka ulang.
- **Perbaikan Minimal**: Tambahkan `self.btn_submit_return.configure(state="normal", text="Proses Retur & Pengembalian Dana")` di dalam `_reset_form()`.
- **Dampak Jika Dilewati**: Alur retur berturut-turut di kasir macet setelah transaksi retur pertama.

### 2. [Bug / Fiskal] PPN Inklusif menghitung DPP & PPN dari harga sebelum diskon (`line_gross`), bukan harga bayar aktual (`subtotal`) — [SELESAI]
- **Lokasi**: [pos_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L724-L736), [L676-L694](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L676-L694)
- **Masalah**: Komentar kontrak di L676-677 menyatakan DPP harus dihitung setelah seluruh diskon, dan L692-693 sudah mengurangi `it["subtotal"]`. Namun pada cabang `price_includes_tax == True` untuk item non-hadiah (L725-732), kode masih memakai `gross_val = to_decimal(it["line_gross"])` (harga sebelum diskon!), sedangkan mode eksklusif di L734 memakai `to_decimal(it["subtotal"])`.
- **Skenario Gagal**: Dengan `PPN_RATE=12` dan `PRICE_INCLUDES_TAX=true`, item Rp 11.200 diberi diskon 20% (Rp 2.240). Pembeli membayar `grand_total = Rp 8.960`, tetapi server mencatat `DPP = Rp 10.000` & `PPN = Rp 1.200` (seharusnya `DPP = Rp 8.000` & `PPN = Rp 960`). Akibatnya Utang PPN (2103) di jurnal EOD kelebihan Rp 240, laporan net ex-tax di `ex_tax_line_revenue_expr` berkurang Rp 240, dan baris `HARGA JUAL` pada struk ([receipt_formatter.py](file:///D:/KANTOR/Python/TOKOKU/desktop/receipt_formatter.py#L361)) tidak pernah muncul karena `gross_dpp == dpp`.
- **Perbaikan Minimal**: Ubah L725 dari `gross_val = to_decimal(it["line_gross"])` menjadi `gross_val = to_decimal(it["subtotal"])` (pertahankan `line_gross` hanya untuk cabang `it.get("is_reward")` di L715).
- **Dampak Jika Dilewati**: Pelaporan PPN Keluaran (2103) dan margin laba bersih pada transaksi ritel inklusif yang berdiskon menyimpang secara permanen.

### 3. [Bug] Crash `AttributeError` (`set_total_records`) & callback tanpa `winfo_exists()` di Laporan Audit Kasir — [SELESAI]
- **Lokasi**: [report_cashier_audit_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_cashier_audit_view.py#L262-L283) vs [pagination_helper.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pagination_helper.py#L150)
- **Masalah**: `TablePaginator` hanya menyediakan method `update_pagination(total_items)`, tidak memiliki `set_total_records`. Di `report_cashier_audit_view.py:269`, saat API mengembalikan data kosong/non-dict, kode memanggil `self.paginator.set_total_records(0)`. Selain itu `run_in_background` di L283 tidak mengirim `root=self`, dan `on_success`/`on_error` (L262, L278) tidak mengecek `self.winfo_exists()`.
- **Skenario Gagal**: Membuka Laporan Audit Kasir saat response kosong melempar `AttributeError`, atau menutup/berpindah tab saat request berlangsung menimbulkan `TclError`.
- **Perbaikan Minimal**: Ganti L269 menjadi `self.paginator.update_pagination(0)`, kirim `root=self` di L283, dan tambah guard `if not self.winfo_exists(): return` di `on_success` dan `on_error`.
- **Dampak Jika Dilewati**: Halaman audit kasir crash pada dataset kosong atau perpindahan tab cepat.

### 4. [Bug / Data] Export Excel Detail & Fast-Moving di Laporan Penjualan mengabaikan filter Shift spesifik (`shift_id`) — [SELESAI]
- **Lokasi**: [report_sales_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1484-L1512)
- **Masalah**: Saat pengguna memilih sesi shift spesifik (`"Shift 1 [ID #42] ..."`), `sel_shift_id_exp = 42` dan `shift_num_param = None`. Mode `summary` (L1509) sudah mengirim `shift_id=sel_shift_id_exp`, tetapi mode `details` (L1491) dan mode `items` (L1498) lupa mengirim `shift_id=sel_shift_id_exp` (padahal [api_client.py](file:///D:/KANTOR/Python/TOKOKU/desktop/api_client.py#L1202-L1253) mendukung parameter tersebut).
- **Skenario Gagal**: Admin/Supervisor memfilter tab Detail atau Fast-Moving pada satu Shift tertentu -> tabel di layar & KPI sudah menyaring Shift #42, lalu klik **Export Excel** -> file `.xlsx` mengekspor seluruh shift.
- **Perbaikan Minimal**: Tambahkan `shift_id=sel_shift_id_exp` pada argumen `get_all_pos_transactions_details()` dan `get_all_pos_sales_by_items()`.
- **Dampak Jika Dilewati**: Angka Excel yang dilaporkan ke pemilik tidak cocok dengan tampilan layar.

### 5. [Bug] Shortcut `<Alt-t>` di layar POS memilih metode `TRANSFER` yang ditolak backend — [SELESAI]
- **Lokasi**: [pos_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L1707-L1708), [L2615](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L2615) vs [pos_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L1091-L1095)
- **Masalah**: Tombol `TRANSFER` sudah dihapus dari grid metode pembayaran POS dan `POST /api/pos/checkout` menolak `TRANSFER` dengan HTTP 400, tetapi shortcut keyboard `<Alt-t>`/`<Alt-T>` masih aktif mengarahkan kasir ke `set_payment_method("TRANSFER")`.
- **Skenario Gagal**: Kasir tak sengaja menekan `Alt+T` -> seluruh tombol metode menjadi tidak terpilih, judul menjadi `TRANSFER BANK`, dan saat tekan `F12`/`Enter` checkout selalu gagal ditolak server 400.
- **Perbaikan Minimal**: Hapus binding `<Alt-t>`/`<Alt-T>` di L1707-1708 dan entri `"TRANSFER"` di `lbl_titles` (L2615).
- **Dampak Jika Dilewati**: Kasir kebingungan dan gagal bayar saat menekan `Alt+T`.

### 6. [Bug / UX] Jendela Customer Display (CFD) terlempar ke luar layar pada monitor tunggal >1366px & label PPN hardcoded — [SELESAI]
- **Lokasi**: [customer_display_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/customer_display_view.py#L84-L86), [L422](file:///D:/KANTOR/Python/TOKOKU/desktop/views/customer_display_view.py#L422)
- **Masalah**: (a) `x_pos = screen_w if screen_w > 1366 else ...` menaruh jendela pada koordinat `x=1920` di monitor tunggal 1920×1080 sehingga jendela CFD tidak terlihat sama sekali tanpa mengecek `winfo_vrootwidth() > screen_w` (indikasi monitor kedua). (b) L422 menulis teks tetap `"PPN (12% Inklusif): ..."` meskipun `PPN_RATE = 0.0` atau memakai tarif/mode eksklusif.
- **Skenario Gagal**: Kasir mengaktifkan CFD pada laptop/PC 1080p 1-layar -> tombol berubah `CFD: ON`, namun jendela CFD hilang di luar tepi kanan layar.
- **Perbaikan Minimal**: Taruh di `screen_w` hanya jika `self.winfo_vrootwidth() > screen_w + 100`, selain itu posisikan di dalam `[0, screen_w - win_w]`; sembunyikan/sesuaikan `lbl_tax_info` secara dinamis saat `tax_amount <= 0`.
- **Dampak Jika Dilewati**: Fitur Customer Display tidak bisa dipakai di komputer kasir single-monitor Full HD.

### 7. [Bug / Data] Auto-checkout QRIS saat `PAID` menghilangkan `reference_no` Order ID QRIS — [SELESAI]
- **Lokasi**: [pos_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L2863-L2869), [L4000-L4018](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L4000-L4018)
- **Masalah**: Saat polling `/api/pos/qris/status/{order_id}` menerima `PAID`, `_poll_qris_status` memanggil `self._stop_qris_polling()` terlebih dulu (yang mereset `self._active_qris_order_id = None` di L2903), lalu memanggil `_do_execute_checkout()`. Sementara `_process_checkout` hanya mengambil `reference_no` dari `self.ent_ref_code` (kosong), sehingga `Transaction.reference_no` tersimpan `NULL` meskipun transaksi sudah memiliki `order_id` QRIS.
- **Perbaikan Minimal**: Simpan `completed_order_id = order_id` sebelum `_stop_qris_polling()` (atau isi ke `self.ent_ref_code` jika masih kosong) sebelum memanggil `_do_execute_checkout()`.
- **Dampak Jika Dilewati**: Struk pembayaran QRIS otomatis dan audit rekonsiliasi bank kehilangan jejak nomor referensi/Order ID QRIS.

---

## Should fix

### 8. [Performance / Bug] Sorting kolom ReportSalesView hanya mengurutkan 25 baris halaman aktif & Qty desimal (`KG`/`LITER`) terpotong `int()` — [SELESAI]
- **Lokasi**: [report_sales_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1275-L1282), [L1332](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1332), [L1353](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1353), [L1374](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1374), [L1597](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1597), [L1713](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1713), [L1869](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py#L1869)
- **Masalah**: (a) `_sort_by` selalu mengurutkan `self.filtered_data` di memori (hanya 25 baris halaman aktif saat paginasi server aktif), padahal mode `"items"` sudah mendukung `sort_by`/`sort_dir` di server (L883-889). (b) Tampilan tabel & export Excel masih membungkus `qty` dengan `int(...)`, memotong item timbangan/curah `0.5 KG` menjadi `0`.
- **Perbaikan Minimal**: Format qty dengan `:g` (UI) dan `float` (Excel); arahkan `_sort_by` pada mode `"items"` untuk memuat ulang dari server.

### 9. [Bug / Speed] Scrollbar horizontal ReportSalesReturnView hilang, qty desimal terpotong `:,.0f`, & CSV export HTTP sinkron di UI thread — [SELESAI]
- **Lokasi**: [report_sales_return_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_return_view.py#L350-L355), [L404-L427](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_return_view.py#L404-L427), [L457](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_return_view.py#L457), [L577](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_return_view.py#L577)
- **Masalah**: (a) `h_scroll` dibuat tetapi tidak pernah di-`pack()`. (b) `run_in_background` di L427 tanpa `root=self` dan `_on_success` tanpa `self.winfo_exists()`. (c) L457 memformat `return_qty` dengan `:,.0f`. (d) `_export_csv` (L577) memanggil `self._fetch_full_snapshot()` (`get_all_sales_returns`) secara sinkron di UI thread (UI macet saat dataset besar).
- **Perbaikan Minimal**: Pack `h_scroll` di bawah treeview, tambah `root=self` + `winfo_exists()`, format `:g`, dan jalankan `_export_csv` via `run_in_background`.

### 10. [A11y / Lifecycle] 5 Dialog POS & Shift memakai `.destroy()` mem-bypass `close_modal()` & `<Return>` membajak fokus tombol — [SELESAI]
- **Lokasi**: [pos_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L317), [L677](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L677), [L697](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L697), [L704](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L704); [receipt_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_dialog.py#L170); [supervisor_override_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/supervisor_override_dialog.py#L94), [L132](file:///D:/KANTOR/Python/TOKOKU/desktop/views/supervisor_override_dialog.py#L132); [shift_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/shift_view.py#L1836); [standby_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/standby_dialog.py#L54-L65), [L195](file:///D:/KANTOR/Python/TOKOKU/desktop/views/standby_dialog.py#L195)
- **Masalah**: (a) Penutupan sukses pada `ProductSearchModal`, `PromoDetailModal`, `ReceiptDialog`, `SupervisorOverrideDialog`, dan `open_reconcile_dialog` memanggil `.destroy()` alih-alih `StandardModal.close_modal()`, sehingga restorasi `_prev_grab` dan `_prev_focus` dilewati saat modal bertumpuk. (b) `SupervisorOverrideDialog` & `StandbyDialog` mengikat `<Return>` di level `Toplevel`, sehingga menekan `Enter` saat fokus di tombol Batal/Logout tetap menjalankan verifikasi/unlock.
- **Perbaikan Minimal**: Gunakan `close_modal()` di seluruh modal turunan `StandardModal`; pindahkan `<Return>` ke widget `Entry` terkait.

### 11. [UX / Bug] Tombol cetak ReceiptDialog & ReceiptTemplateDialog rawan double-print, regex Struk lupa `_`, & wrapper Z/EOM abaikan 80mm — [SELESAI]
- **Lokasi**: [receipt_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_dialog.py#L47-L61), [L133-L175](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_dialog.py#L133-L175), [L226-L234](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_dialog.py#L226-L234); [receipt_template_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_template_dialog.py#L628-L674)
- **Masalah**: (a) `btn_print` dan tombol tes cetak template tidak di-disable selama spooler berjalan di background -> klik ganda mengirim cetak 2 kali. (b) Regex barcode di `receipt_dialog.py:54` (`[A-Za-z0-9\-]+`) mengabaikan underscore `_` (berbeda dari `thermal_printer.py:378`). (c) `format_z_report_text` dan `format_eom_report_text` fallback ke 58mm jika `col_width` tidak ada, mengabaikan `paper_size == "80mm"`.
- **Perbaikan Minimal**: Simpan referensi tombol print untuk disable sementara; samakan regex `[A-Za-z0-9\-_]+`; selaraskan fallback `col_width` 80mm/58mm.

### 12. [Bug / UX] Pratinjau nominal refund di UI Retur Penjualan menyimpang dari backend pada nota ber-Diskon Nota atau PPN Eksklusif — [SELESAI]
- **Lokasi**: [pos_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L2823-L2824) vs [L3240-L3270](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L3240-L3270); [pos_sales_return_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_view.py#L465), [L548](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_view.py#L548)
- **Masalah**: Endpoint `GET /api/pos/transactions/{transaction_no}` menghitung `net_unit_price` sebelum alokasi `cart_discount` (saat `PPN_RATE=0`) dan sebelum pajak eksklusif, padahal `POST /api/pos/return` memperhitungkan keduanya. Selain itu di `pos_sales_return_view.py:548`, notifikasi Telegram mengirim estimasi `total_refund` UI alih-alih nominal aktual dari respons backend (`cash_refund_amount` + poin).
- **Perbaikan Minimal**: Sertakan `refundable_unit_price` (atau proporsi diskon nota & PPN eksklusif) pada detail `/transactions/{transaction_no}` dan kirim nominal aktual respons backend ke Telegram.

### 13. [Data Integrity] Guard saldo kas laci (`record_cash_movement`) & auto-close lintas hari (`open_shift`) membaca kolom denormalisasi — [SELESAI]
- **Lokasi**: [shift_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/shift_router.py#L438-L445), [L566-L575](file:///D:/KANTOR/Python/TOKOKU/app/routers/shift_router.py#L566-L575)
- **Masalah**: Berbeda dengan `get_active_shift`, `close_shift`, dan `get_x_report` yang memakai `recalculate_shift_sales()`, fungsi `open_shift` (saat auto-close shift lama lintas hari di L440) dan `record_cash_movement` (L570) membaca kolom denormalisasi `shift.total_cash_sales` langsung. Jika terjadi retur tunai/sinkronisasi yang tertunda di kolom denormalisasi, kalkulasi target kas laci bisa berbeda dari realita tabel `transactions` & `sales_returns`.
- **Perbaikan Minimal**: Panggil `recalculate_shift_sales(db, active_shift, persist=True)` sebelum L438 dan `recalculate_shift_sales(db, shift, persist=False)["cash"]` di L570.

### 14. [Reliability] Perbandingan `now > exp` di `SimulatedQRISAdapter` rawan `TypeError` pada timestamp cache naive — [SELESAI]
- **Lokasi**: [payment_gateway_adapter.py](file:///D:/KANTOR/Python/TOKOKU/app/services/payment_gateway_adapter.py#L369)
- **Masalah**: `now_wib()` mengembalikan datetime aware (UTC+7), sehingga membandingkan `now > datetime.fromisoformat(record["expires_at"])` akan melempar `TypeError: can't compare offset-naive and offset-aware datetimes` jika ada record cache ber-format timestamp naive.
- **Perbaikan Minimal**: Pastikan `if exp.tzinfo is None: exp = exp.replace(tzinfo=now.tzinfo)` sebelum perbandingan.

---

## Nice to have

### 15. [Code Quality / Lean] Duplikasi query join & guard duplikat di `pos_router.py` — [SELESAI]
- **Lokasi**: [pos_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L1053-L1068) vs [L1203-L1217](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L1203-L1217), [L2240-L2325](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L2240-L2325)
- **Detail**: Pengecekan mode SQLite + customer wajib untuk pembayaran `POINT` dijalankan dua kali berurutan di `pos_checkout` (L1053 dan L1203). Pada `list_transaction_details` (L2240 dan L2320), rantai `.options(joinedload(...))` dipasang dua kali dan menduplikasi `.outerjoin(...)` pada relasi yang sama.
- **Status**: **Selesai** (2026-12-13) — Guard duplikat `POINT` di `pos_checkout` dan rantai `.options(joinedload(...))` ganda di `list_transaction_details` telah dihapus (`has_point_component` dipertahankan untuk blok Unit-of-Work; `.outerjoin(...)` dipertahankan untuk filter dinamis). Terverifikasi via `py_compile` & 39 passed pada suite `pytest` integrasi.

### 16. [Code Quality / Print] Literal emoji pada string `promo_tag`, status POS, dan placeholder template 80mm — [SELESAI]
- **Lokasi**: [pos_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py#L802), [pos_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py#L503), [thermal_printer.py](file:///D:/KANTOR/Python/TOKOKU/desktop/thermal_printer.py#L626), [receipt_template_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_template_dialog.py#L40)
- **Detail**: Literal emoji (`🎁`, `🏷️`, `⭐`, `📦`) pada `promo_tag` / `item_name` tidak terbaca di printer thermal CP437 (berubah menjadi tanda `?` saat dicetak di struk) dan berisiko menjadi kotak tofu di mesin Windows lama; di `receipt_template_dialog.py:40`, `store_name` default untuk `"80mm"` masih tertulis `"EMS SOFT"`.
- **Status**: **Selesai** (2026-12-13) — Seluruh prefix emoji pada `promo_tag` (`pos_router.py`, `pos_view.py`) dan tombol `Recall Pending` telah dibersihkan agar aman di printer thermal CP437; placeholder `store_name` 80mm di `receipt_template_dialog.py` diubah dari `"EMS SOFT"` menjadi `"TOKOKU SUPERMARKET"`; assertion di `tests/test_wholesale_tiered_pricing.py` diselaraskan.

### 17. [Code Quality] Pembacaan ganda `x_dpp`/`x_tax` pada `format_x_report` — [SELESAI]
- **Lokasi**: [receipt_formatter.py](file:///D:/KANTOR/Python/TOKOKU/desktop/receipt_formatter.py#L533-L547) vs [L580-L584](file:///D:/KANTOR/Python/TOKOKU/desktop/receipt_formatter.py#L580-L584)
- **Detail**: Nilai `PPN Keluaran` (`x_tax`) ditampilkan dua kali dalam X-Report (sekali di blok ringkasan laba L547, sekali lagi di blok omset metode pembayaran L584). Jika memang hanya dibutuhkan satu tempat, salah satunya dapat diringkas agar struk X-Report lebih pendek.
- **Status**: **Selesai** (2026-12-13) — Baris `PPN Keluaran` duplikat di blok ringkasan laba serta deklarasi ulang `x_dpp`/`x_tax` pada `format_x_report` (`desktop/receipt_formatter.py`) telah dihapus, mempertahankan satu blok pemisahan pajak utuh (`DPP` + `PPN Keluaran`) di bawah `OMSET PENJUALAN`.

---

## Status Per File (19 File Gelombang 1 + Hook Terkait)

| No | File | Baris | Status Audit | Catatan Temuan |
|---|---|---|---|---|
| 1 | [desktop/views/pos_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_view.py) | 4.164 | Bersih (Selesai #5, #7, #10, #16) | #5, #7, #10, #16 — Selesai |
| 2 | [desktop/views/pos_sales_return_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_view.py) | 564 | Bersih (Selesai #1, #12) | #1, #12 — Selesai |
| 3 | [desktop/views/shift_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/shift_view.py) | 1.863 | Bersih (Selesai #10) | #10 (`dlg.close_modal()` di rekonsiliasi — Selesai) |
| 4 | [desktop/views/payment_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/payment_dialog.py) | 330 | Bersih (Selesai #10) | #10 (`<Escape>` -> `close_modal()` — Selesai) |
| 5 | [desktop/views/receipt_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_dialog.py) | 279 | Bersih (Selesai #10, #11) | #10, #11 — Selesai |
| 6 | [desktop/views/receipt_template_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/receipt_template_dialog.py) | 674 | Bersih (Selesai #11, #16) | #11, #16 — Selesai |
| 7 | [desktop/views/customer_display_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/customer_display_view.py) | 518 | Bersih (Selesai #6) | #6 (`winfo_vrootwidth()` & label PPN dinamis — Selesai) |
| 8 | [desktop/views/supervisor_override_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/supervisor_override_dialog.py) | 152 | Bersih (Selesai #10) | #10 (`close_modal()` & `<Return>` di Entry — Selesai) |
| 9 | [desktop/views/standby_dialog.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/standby_dialog.py) | 272 | Bersih (Selesai #10) | #10 (`<Return>` di Entry — Selesai) |
| 10 | [desktop/views/report_cashier_audit_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_cashier_audit_view.py) | 396 | Bersih (Selesai #3) | #3 (`update_pagination(0)`, `root=self`, `winfo_exists()` — Selesai) |
| 11 | [desktop/views/report_sales_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_view.py) | 1.953 | Bersih (Selesai #4, #8) | #4, #8 — Selesai |
| 12 | [desktop/views/report_sales_return_view.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/report_sales_return_view.py) | 607 | Bersih (Selesai #9) | #9 (`h_scroll`, `:g`, CSV async, `winfo_exists()` — Selesai) |
| 13 | [desktop/receipt_formatter.py](file:///D:/KANTOR/Python/TOKOKU/desktop/receipt_formatter.py) | 986 | Bersih (Selesai #17) | #17 (`x_tax` tampil ganda di X-Report — Selesai); format moneter & XML/HTML bersih |
| 14 | [desktop/thermal_printer.py](file:///D:/KANTOR/Python/TOKOKU/desktop/thermal_printer.py) | 2.072 | Bersih (POS) | Jalur ESC/POS struk & sanitasi kontrol aman; dead code F&B dicatat audit lalu |
| 15 | [desktop/api_client.py](file:///D:/KANTOR/Python/TOKOKU/desktop/api_client.py) | 2.330 | Bersih | Queue UI pump tunggal, thread-local `Session`, & timeout/retry sudah rapi |
| 16 | [app/routers/pos_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/pos_router.py) | 3.730 | Bersih (Selesai #2, #12, #15, #16) | #2, #12, #15, #16 — Selesai |
| 17 | [app/routers/shift_router.py](file:///D:/KANTOR/Python/TOKOKU/app/routers/shift_router.py) | 1.806 | Bersih (Selesai #13) | #13 (`recalculate_shift_sales()` di `open_shift` & `record_cash_movement` — Selesai) |
| 18 | [app/services/payment_gateway_adapter.py](file:///D:/KANTOR/Python/TOKOKU/app/services/payment_gateway_adapter.py) | 443 | Bersih (Selesai #14) | #14 (normalisasi `tzinfo` sebelum `now > exp` — Selesai) |
| 19 | [app/services/moving_average_service.py](file:///D:/KANTOR/Python/TOKOKU/app/services/moving_average_service.py) | 277 | Bersih | `get_or_create_avg_cost` savepoint, lock ordering, & `Decimal` sudah aman |
| + | [app/services/journal_service.py](file:///D:/KANTOR/Python/TOKOKU/app/services/journal_service.py) & [pos_sales_return_modal.py](file:///D:/KANTOR/Python/TOKOKU/desktop/views/pos_sales_return_modal.py) | 2.195 / 47 | Terhubung | Konsisten (note: #2 memengaruhi nilai 2103 di `post_eod_batch`) |

---

## Audit Gelombang 2: Inventori & KKSO (15 Berkas)

**Status Umum:** Backend (`inventory_router.py`, `product_router.py`, `inventory_ledger_service.py`, `moving_average_service.py`) dan template mobile (`mobile_opname.html`, `mobile_asset_opname.html`) sudah solid (`with_for_update()`, isolasi cabang, RBAC endpoint tulis, sanitasi `escapeHtml`). Ditemukan **4 temuan** di desktop views (2 Must Fix, 2 Should Fix).

### Must Fix
1. **`desktop/views/report_kkso_view.py` (L224?242, L395?404)** ? `run_in_background` pada pemuatan daftar sesi dan detail rekonsiliasi belum menyertakan `root=self` dan callback `_on_done`/`_on_err` belum memiliki guard `self.winfo_exists()`. ? [SELESAI]
2. **`desktop/views/report_stock_card_view.py` (L414?426, L494?503)** ? `run_in_background` pada pencarian produk dropdown (`_do_search`) dan pemuatan kartu stok (`_load_card`) belum menyertakan `root=self` serta guard `self.winfo_exists()` di seluruh callback. ? [SELESAI]

### Should Fix
3. **`desktop/views/inventory_view.py` (L858, L2036)** ? `StartKKSODialog(StandardModal)` dan `KKSORevisionDialog(StandardModal)` memanggil `self.destroy()` alih-alih `self.close_modal()`, sehingga restorasi `_prev_grab`/`_prev_focus` terlewati. ? [SELESAI]
4. **`desktop/views/report_stock_overview_view.py` (L430)** ? KPI total stok memotong kuantitas desimal dengan `int(tot_qty)`. ? [SELESAI]

---

## Audit Gelombang 3: Pengadaan & AP/AR (13 Berkas)

**Status Umum:** Backend (`procurement_router.py`, `procurement_rop_service.py`) sudah solid (15 titik `with_for_update()`, seluruh endpoint tulis ber-RBAC). Ditemukan **3 temuan** di desktop views (1 Must Fix, 2 Should Fix).

### Must Fix
1. **`desktop/views/report_purchase_return_view.py` (L426?430, L498?529, L683)** ? `h_scroll` tidak pernah di-`pack()`, `run_in_background` di L529 tanpa `root=self` dan callback `_on_success` tanpa guard `self.winfo_exists()`, serta `_export_csv` belum berjalan di background thread. ? [SELESAI]

### Should Fix
2. **`desktop/views/report_purchase_return_view.py` (L162, L541, L567)** ? Kuantitas retur desimal terpotong format `:,.0f` di dialog detail, kartu KPI, dan tabel utama. ? [SELESAI]
3. **`desktop/views/procurement_pr_view.py` (L486, L541)** ? Pemotongan stok desimal `soh = int(prod.get("total_stock", 0))` pada perhitungan saran order PR. ? [SELESAI]

---

## Audit Gelombang 4: Akuntansi, GL & EOD/EOM (13 Berkas)

**Status Umum:** Backend inti (`eod_router.py`, `journal_service.py`, `account_seed.py`) serta modul penutupan (`eod_view.py`, `eom_view.py`, `closing_archive_view.py`) bersih tanpa temuan Must Fix. Ditemukan **3 temuan** (2 Should Fix, 1 Nice to Have).

### Should Fix
1. **`app/routers/accounting_router.py` (L2291?2310)** ? Endpoint `decode_asset_opname_image` belum membatasi ukuran payload `image_base64` (`MAX_DECODE_IMAGE_BASE64_CHARS` / `HTTP 413`). ? [SELESAI]
2. **5 Modal Turunan `StandardModal` Memanggil `self.destroy()` Alih-Alih `self.close_modal()` ? [SELESAI]:**
   - `desktop/views/accounting_coa_view.py` (L197 ? `AccountFormModal`)
   - `desktop/views/accounting_fixed_asset_view.py` (L556 ? `DepreciationPostingModal`)
   - `desktop/views/accounting_installment_modal.py` (L218 ? `InstallmentPaymentModal`)
   - `desktop/views/accounting_journal_view.py` (L368 ? `ManualJournalModal`)
   - `desktop/views/accounting_shared_view.py` (L183 ? `AccountingLedgerDetailModal`)

### Nice to Have
3. **`desktop/views/accounting_journal_view.py` (L107?111)** ? `run_in_background` untuk pemuatan COA belum menyertakan `root=self` (meski callback sudah memakai `is_widget_alive(self)`). ? [SELESAI]

---

## Audit Gelombang 5: Master, HRIS, Laporan, & Settings

**Status Umum:** Backend (Auth, Attendance/HRIS, Customer, Store, Settings, License, Financial Report, Owner Insights, Telegram) bersih tanpa temuan Must Fix. Ditemukan **2 temuan** di desktop views (2 Should Fix).

### Should Fix
1. **6 Modal Turunan `StandardModal` di Modul HRIS Memanggil `self.destroy()` Alih-Alih `self.close_modal()` ? [SELESAI]:**
   - `desktop/views/attendance_view.py` (L213 ? `ManualAttendanceModal`)
   - `desktop/views/employee_leave_view.py` (L267 ? `LeaveRequestModal`, L379 ? `OvertimeRequestModal`)
   - `desktop/views/employee_schedule_view.py` (L595 ? `BatchScheduleModal`, L695 ? `CopyWeekModal`, L835 ? `EditScheduleModal`)
2. **`desktop/views/activation_dialog.py` (L572) & `desktop/views/telegram_config_dialog.py` (L947?961)** ? `run_in_background` belum menyertakan `root=self` dan guard `self.winfo_exists()` belum diterapkan di seluruh cabang callback. ? [SELESAI]

---

## Rekapitulasi Total Audit Gelombang 1?5

| Gelombang | Modul | Status | Temuan Tersisa |
| :--- | :--- | :--- | :--- |
| **Gelombang 1** | POS & Shift (19 berkas) | Selesai & Bersih (100%) | 0 (17 temuan + catatan minor telah diperbaiki) |
| **Gelombang 2** | Inventori & KKSO (15 berkas) | Selesai & Bersih (100%) | 0 (4 temuan telah diperbaiki & divalidasi) |
| **Gelombang 3** | Pengadaan & AP/AR (13 berkas) | Selesai & Bersih (100%) | 0 (3 temuan telah diperbaiki & divalidasi) |
| **Gelombang 4** | Akuntansi, GL & EOD/EOM (13 berkas) | Selesai & Bersih (100%) | 0 (3 temuan telah diperbaiki & divalidasi) |
| **Gelombang 5** | Master, HRIS, Laporan & Settings | Selesai & Bersih (100%) | 0 (2 temuan telah diperbaiki & divalidasi) |

---

## Ringkasan Verifikasi Regresi (`pytest`)

Seluruh perbaikan pada Audit Gelombang 2?5 telah divalidasi menggunakan `py_compile` dan pengujian regresi otomatis (`pytest`) pada 13 berkas uji target dengan hasil **76 passed, 1 skipped, 0 failed**:

| Gelombang | Berkas Uji Terverifikasi | Hasil |
| :--- | :--- | :--- |
| **Gelombang 2** | `test_report_stock_overview.py`, `test_report_stock_card.py`, `test_inventory_audit_s1_s4_fixes.py`, `test_report_returns.py` (GUI) | 20 passed, 1 skipped |
| **Gelombang 3** | `test_report_returns.py` (API), `test_procurement_view_gui.py`, `test_procurement_audit_s1_s2_fixes.py` | 6 passed |
| **Gelombang 4** | `test_modal_consistency.py`, `test_fixed_assets.py`, `test_accounting_gui_views.py`, `test_accounting_views_gui.py` | 25 passed |
| **Gelombang 5** | `test_attendance.py`, `test_telegram_config_dialog.py`, `test_license_core.py` | 25 passed |
| **Total Akhir** | **13 berkas uji lintas 4 gelombang** | **76 passed, 1 skipped, 0 failed** |
