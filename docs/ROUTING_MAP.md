# ROUTING_MAP.md — Peta Routing & Mapping Form TOKOKU

> **Dibuat otomatis** oleh `tools/generate_routing_map.py` langsung dari kode. Jangan edit manual — jalankan ulang skripnya setelah mengubah form/endpoint.

**Ringkasan:** 68 fitur menu · 91 kelas form/view · 157 method `api_client` · 165 endpoint di 15 router · 43 model tabel.

## 0. Alur satu klik

```
Menu / Sidebar        desktop/navigation_registry.py   FEATURE_REGISTRY  (judul, izin, target)
   │  klik
   ▼
MainWindow            desktop/main_window.py           switch_to_tab(tab) / _open_*_dialog()
   │  cek izin (has_permission) → buat view (LazyViewRegistry) → panggil load_data()
   ▼
View / Dialog         desktop/views/<nama>_view.py     class ...View / ...Dialog
   │  run_in_background(lambda: api_client.xxx(...))
   ▼
api_client            desktop/api_client.py            def xxx(): self.request('GET','/api/...')
   │  HTTP + Bearer token (JWT)
   ▼
Router FastAPI        app/routers/<domain>_router.py   @router.get('/...')  def fungsi()
   │  require_role([...]) → cek ROLE (nama role)
   ▼
Model / Tabel         app/models.py                    class Xxx(Base): __tablename__ = '...'
```

**Dua lapis izin — penting saat menambah role/menu:**

1. *Desktop* memakai **permission key** (`perm` di `FEATURE_REGISTRY`, daftar di `app/permissions_registry.py`) → menentukan menu mana yang tampil / bisa dibuka.
2. *Backend* memakai **nama role** lewat `require_role([...])` di tiap endpoint (Admin selalu lolos). Role kustom yang dibuat lewat form Hak Akses **tidak** otomatis lolos di backend kecuali namanya ada di daftar `require_role` endpoint tsb.

## 1. Peta per menu (Menu bar & Sidebar)

Kolom **Form utama** = kelas yang dibuka; **Form anak** = dialog/modal yang dibuka dari dalamnya; **Endpoint** = jumlah endpoint unik yang bisa dipanggil dari form utama + form anak.

### Aplikasi

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 🏠 Halaman Utama / Dashboard <br>`dashboard` | `dashboard_analytics`, `pos` | `views/dashboard_view.py:25` **DashboardView** | — | 1 |  |
| 🔑 Ganti Kasir / Logout Sesi <br>`logout` | _bebas_ | — (aksi langsung, tanpa form) | — | — |  |
| 🔐 Aktivasi Aplikasi <br>`activation` | _bebas_ | `views/activation_dialog.py:90` **ActivationDialog** | — | — |  |
| ❌ Keluar Aplikasi <br>`exit` | _bebas_ | — (aksi langsung, tanpa form) | — | — |  |

### Pengaturan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 💾 Koneksi Database MySQL <br>`settings_db` | `settings_db` | `views/database_config_dialog.py:205` **DatabaseConfigDialog** | — | 3 |  |
| 📦 Backup & Restore Database <br>`settings_backup_restore` | `settings_db` | `views/backup_restore_dialog.py:298` **BackupRestoreDialog** | OperationLoadingModal | 2 |  |
| 🔐 Hak Akses & Pengguna <br>`settings_rbac` | `settings_rbac` | `views/rbac_dialog.py:515` **RBACDialog** | RolePermissionDialog, UserFormDialog | 11 |  |
| 🏪 Profil Toko <br>`settings_profile` | `settings_profile` | `views/store_profile_dialog.py:26` **StoreProfileDialog** | — | 3 |  |
| 🧾 Tampilan Nota Struk <br>`settings_receipt` | `settings_receipt` | `views/receipt_template_dialog.py:94` **ReceiptTemplateDialog** | — | — |  |
| 🎨 Tema Tabel & Elemen Native <br>`settings_theme` | `settings_profile`, `settings_station` | — | — | — | Sub-menu tema tampilan. |
| ⚙️ Konfigurasi Station POS <br>`settings_station` | `settings_station` | `views/station_config_dialog.py:176` **StationConfigDialog** | — | 5 |  |
| 🤖 Konfigurasi Bot Telegram <br>`settings_telegram` | `settings_telegram` | `views/telegram_config_dialog.py:59` **TelegramConfigDialog** | — | — |  |
| 🔧 Rekalkulasi & Sinkronisasi Saldo Persediaan <br>`inventory_recalculation` | `inventory_recalculation` | `views/recalculation_dialog.py:48` **InventoryRecalculationDialog** | — | 2 |  |
| ⚠️ Reset & Restore Database Toko Baru (Khusus Admin) <br>`settings_database_reset` | `settings_database_reset` | `views/database_reset_dialog.py:40` **DatabaseResetDialog** | — | 1 | Khusus Admin. |

### Operasional

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 🏷️ Cetak Price Tag (Label Rak) <br>`pricetag` | `pricetag_manage` | `views/pricetag_view.py:96` **PriceTagView** | AddPriceTagQueueDialog, DashedGridCell, PriceTagPrintPreviewDialog | 10 |  |
| 📊 Cetak Barcode Produk & Handbook Kasir <br>`barcode_print` | `barcode_print` | `views/barcode_print_view.py:40` **BarcodePrintView** | AddManualBarcodeDialog, BarcodePrintPreviewDialog | 3 |  |
| 📝 Stock Opname Fisik (KKSO / Koreksi Stok) <br>`inventory` | `inventory_opname` | `views/inventory_view.py:47` **InventoryView** | KKSODocumentPreviewDialog, KKSOPhysicalCountDialog, KKSOQRCodeDialog, KKSOReconciliationDialog, KKSOReportDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, StartKKSODialog, StockCardDialog, StockMovementSummaryDialog, InventoryRecalculationDialog | 23 |  |

### Master Data

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 📦 Master Data Produk <br>`master_products` | `master_products` | `views/master_product_view.py:35` **MasterProductView** | — | 9 |  |
| 👥 Master Data Pelanggan <br>`master_customers` | `master_customers` | `views/master_customer_view.py:38` **MasterCustomerView** | DatePickerModal | 6 |  |
| 🏢 Master Data Supplier <br>`master_suppliers` | `master_suppliers` | `views/master_supplier_view.py:32` **MasterSupplierView** | — | 4 |  |
| ⚖️ Master Data Satuan <br>`master_units` | `master_units` | `views/master_unit_view.py:25` **MasterUnitView** | — | 4 |  |
| 📁 Master Data Kategori <br>`master_categories` | `master_categories` | `views/master_category_view.py:25` **MasterCategoryView** | — | 5 |  |
| 🏬 Master Data Rak Display & Gudang <br>`master_racks` | `master_racks` | `views/master_rack_view.py:27` **MasterRackView** | — | 4 |  |
| 🎁 Master Data Promosi & Diskon <br>`master_promos` | `master_promos` | `views/master_promo_view.py:27` **MasterPromoView** | DatePickerModal | 7 |  |

### Pembelian

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 📋 Pengajuan Permintaan Pembelian (PR) <br>`procurement_pr` | `purchase_request` | `views/procurement_pr_view.py:32` **ProcurementPRView** | DatePickerModal, ReceiptDialog | 5 |  |
| 📑 Purchase Order (PO Supplier Resmi) <br>`procurement_po` | `purchase_order` | `views/procurement_po_view.py:35` **ProcurementPOView** | DatePickerModal, ReceiptDialog | 5 |  |
| 🚚 Penerimaan Barang Supplier (BPB / LPB) <br>`procurement_gr` | `purchase_receipt` | `views/procurement_gr_view.py:35` **ProcurementGRView** | DatePickerModal, ReceiptDialog | 6 |  |
| ↩️ Retur Pembelian ke Supplier <br>`procurement_return` | `purchase_return` | `views/procurement_return_view.py:32` **ProcurementReturnView** | ReceiptDialog | 5 |  |
| 🚚 Pengadaan & Siklus Pembelian Barang <br>`procurement` | `purchase_request`, `purchase_order`, `purchase_receipt`, `purchase_return` | `views/procurement_view.py:17` **ProcurementView** | DatePickerModal, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReceiptDialog | 12 |  |

### Keuangan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 📑 Buku Utang Usaha (Accounts Payable) <br>`accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:112` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 |  |
| 💳 Buku Piutang Dagang (Accounts Receivable) <br>`accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:112` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 |  |
| ⚖️ Rekapitulasi PPN & e-Faktur Pajak <br>`report_tax_recap` | `report_tax_recap` | `views/report_tax_recap_view.py:212` **ReportTaxRecapView** | DatePickerModal, TaxInvoiceStandardModal | 3 |  |
| 📒 Bagan Akun (Chart of Accounts) <br>`accounting_coa` | `accounting_coa` | `views/accounting_coa_view.py:200` **AccountingCoAView** | AccountFormModal | 3 |  |
| 📚 Buku Besar & Jurnal Umum (General Ledger) <br>`accounting_journal` | `accounting_journal` | `views/accounting_journal_view.py:331` **AccountingJournalView** | ManualJournalModal, DatePickerModal | 3 |  |
| 💰 Saldo Awal & Modal Usaha <br>`accounting_opening_balance` | `accounting_opening_balance` | `views/accounting_opening_balance_modal.py:34` **AccountingOpeningBalanceModal** | — | 4 |  |

### Penjualan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 🛒 Layar Transaksi Kasir POS [F1] <br>`pos` | `pos` | `views/pos_view.py:662` **POSView** | POSSalesReturnModal, ChangeReturnModal, ProductSearchModal, PromoDetailModal | 9 |  |
| 🔄 Retur Penjualan Kasir [F6] <br>`sales_return` | `pos_return` | `views/pos_sales_return_view.py:54` **POSSalesReturnView** | — | 2 |  |

### Tutup Periode

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| ⏱️ Buka Shift Kasir Baru <br>`shift_open` | `shift_open`, `shift_close` | — (aksi langsung, tanpa form) | — | — |  |
| 🔒 Tutup Sesi Shift Kasir <br>`shift_close` | `shift_close` | — (aksi langsung, tanpa form) | — | — |  |
| ⏱️ Riwayat & Monitoring Sesi Shift (X-Report) <br>`shift` | `shift_open`, `shift_close` | `views/shift_view.py:70` **ShiftView** | ReceiptDialog | 7 |  |
| 📊 Tutup Hari / End of Day (Z-Report) <br>`eod` | `eod_z_report` | `views/eod_view.py:36` **EODView** | DatePickerModal, ReceiptDialog | 4 |  |
| 📅 Tutup Bulan / Month End (EOM Report) <br>`eom` | `eom_closing` | `views/eom_view.py:34` **EOMView** | ReceiptDialog | 3 |  |
| 📑 Arsip Riwayat Penutupan Periode <br>`closing_archive` | `period_archive` | `views/closing_archive_view.py:30` **ClosingArchiveView** | ReceiptDialog | 6 |  |

### Transaksi Lain-lain

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 💰 Kas Masuk & Kas Keluar Laci (Non-POS) <br>`cash_movement` | `shift_cash_move` | — (aksi langsung, tanpa form) | — | — |  |

### Laporan-laporan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 🧾 Laporan Penjualan (Ringkasan per Nota) <br>`report_sales` | `report_sales` | `views/report_sales_view.py:393` **ReportSalesView** | DatePickerModal, SalesDetailModal | 8 |  |
| 📋 Laporan Penjualan (Detail per Nota) <br>`report_sales_detail` | `report_sales` | — (aksi langsung, tanpa form) | — | — |  |
| 📦 Laporan Penjualan per Items / Produk <br>`report_sales_items` | `report_sales` | — (aksi langsung, tanpa form) | — | — |  |
| 🔄 Laporan Retur Penjualan Konsumen <br>`report_sales_return` | `report_sales_return` | `views/report_sales_return_view.py:185` **ReportSalesReturnView** | DatePickerModal, SalesReturnDetailModal | 1 |  |
| 🚚 Laporan Pembelian & Penerimaan Barang (BPB / LPB) <br>`report_purchase_bpb` | `report_purchase_bpb` | `views/report_purchase_bpb_view.py:413` **ReportPurchaseBPBView** | DatePickerModal, BPBDetailModal | 2 |  |
| ↩️ Laporan Retur Pembelian ke Supplier <br>`report_purchase_return` | `report_purchase_return` | `views/report_purchase_return_view.py:251` **ReportPurchaseReturnView** | DatePickerModal, PurchaseReturnDetailModal | 2 |  |
| 📑 Laporan Utang Usaha ke Supplier (AP) <br>`report_accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:112` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ap (menu Keuangan). |
| 💳 Laporan Piutang Dagang Konsumen (AR) <br>`report_accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:112` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ar (menu Keuangan). |
| ⚖️ Laporan Rekapitulasi PPN & e-Faktur Pajak <br>`report_tax` | `report_tax_recap` | — (aksi langsung, tanpa form) | — | — |  |
| 📦 Laporan Saldo & Posisi Stok Barang <br>`report_stock_inventory` | `inventory_opname`, `report_stock_card` | `views/inventory_view.py:47` **InventoryView** | KKSODocumentPreviewDialog, KKSOPhysicalCountDialog, KKSOQRCodeDialog, KKSOReconciliationDialog, KKSOReportDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, StartKKSODialog, StockCardDialog, StockMovementSummaryDialog, InventoryRecalculationDialog | 23 | Membuka tab inventory (halaman Stok & Inventori). |
| 📋 Kartu Stok Persediaan Barang <br>`report_stock_card` | `report_stock_card` | `views/report_stock_card_view.py:37` **ReportStockCardView** | DatePickerModal | 2 |  |
| 📊 Laporan Rekapitulasi Mutasi Stok <br>`report_movement_summary` | `report_movement_summary` | `views/report_movement_summary_view.py:37` **ReportMovementSummaryView** | DatePickerModal | 2 |  |
| 📑 Laporan Hasil Stock Opname (KKSO) <br>`report_kkso` | `inventory_kkso_report` | `views/report_kkso_view.py:29` **ReportKKSOView** | KKSODocumentPreviewDialog, KKSOReconciliationDialog, KKSORevisionDialog, KKSORevisionHistoryDialog | 5 |  |
| 📊 Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan) <br>`report_financial` | `report_financial` | `views/report_financial_view.py:53` **ReportFinancialView** | DatePickerModal | 7 |  |

### About

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| ℹ️ Tentang TOKOKU POS <br>`about_app` | _bebas_ | `views/about_dialog.py:33` **AboutDialog** | LogViewerDialog, ShortcutsDialog | — |  |
| ⌨️ Tombol Pintas Keyboard Kasir <br>`shortcuts` | _bebas_ | `views/shortcuts_dialog.py:26` **ShortcutsDialog** | — | — |  |
| 📋 Lihat Log Aktivitas Program <br>`log_viewer` | _bebas_ | `views/log_viewer_dialog.py:49` **LogViewerDialog** | — | — |  |
| 📂 Buka Folder File Log (logs/) <br>`log_folder` | _bebas_ | — (aksi langsung, tanpa form) | — | — |  |

### Sidebar (urutan tombol kiri)

| # | Tombol | Fitur | Tujuan |
|---|---|---|---|
| 1 | LOGIN | `login` | LoginDialog  |
| 2 | DASHBOARD | `dashboard` | DashboardView  |
| 3 | PENJUALAN [F1] | `pos` | POSView  |
| 4 | RETUR PENJUALAN [F6] | `retur_sales` | POSSalesReturnView — Sidebar 'RETUR PENJUALAN' memanggil open_pos_sales_return() -> tab sales_return. |
| 5 | PEMBELIAN (PO) | `pembelian` | ProcurementView — Sidebar 'PEMBELIAN (PO)' membuka tab Pengadaan lalu memilih sub-tab ke-3 (PO) — lihat MainWindow._open_procurement_tab(2). |
| 6 | RETUR PEMBELIAN | `retur_buy` | ProcurementView — Sidebar 'RETUR PEMBELIAN' membuka tab Pengadaan lalu memilih sub-tab ke-4 (Retur) — lihat MainWindow._open_procurement_tab(3). |
| 7 | STOK & INVENTORI | `inventory` | InventoryView  |
| 8 | MASTER DATA | `master_data` | MasterProductView — Sidebar 'MASTER DATA' langsung membuka tab master_products. |
| 9 | LABEL HARGA | `pricetag` | PriceTagView  |
| 10 | SESI SHIFT | `shift` | ShiftView  |
| 11 | TUTUP HARI (EOD) | `eod` | EODView  |
| 12 | KELUAR | `keluar` | _do_exit_app  |

## 2. Katalog form / view (per kelas)

Setiap form: lokasi file, siapa yang membuka, form anak yang dibuka, dan endpoint yang dipanggil (dari `api_client`).

### `desktop/main_window.py`

**MainWindow** — Window utama · baris 90 · turunan dari `tk.Tk`
- Membuka: `AboutDialog`, `AccountingOpeningBalanceModal`, `ActivationDialog`, `BackupRestoreDialog`, `DatabaseConfigDialog`, `DatabaseResetDialog`, `KKSOReportDialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `LogViewerDialog`, `LoginDialog`, `RBACDialog`, `InventoryRecalculationDialog`, `ReceiptTemplateDialog`, `ShortcutsDialog`, `StationConfigDialog`, `StoreProfileDialog`, `TelegramConfigDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_active_shift()` | `GET /api/shifts/active` | `shift_router.py:64` get_active_shift() | (semua login) | ShiftStatusEnum, shift_logs |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:321` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |

### `desktop/views/about_dialog.py`

**AboutDialog** — Dialog / Modal · baris 33 · turunan dari `StandardModal`
_Dialog Informasi Resmi Aplikasi TOKOKU POS & Retail Enterprise System._
- Dibuka dari: `MainWindow`
- Membuka: `LogViewerDialog`, `ShortcutsDialog`

### `desktop/views/accounting_ap_view.py`

**APDetailModal** — Dialog / Modal · baris 46 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Utang Supplier & Histori Pembayaran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingAPView** — Kelas lain · baris 112 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Utang Usaha (Accounts Payable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:538` get_accounting_summary() | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_ar_view.py`

**ARDetailModal** — Dialog / Modal · baris 46 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Piutang Pelanggan & Histori Setoran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingARView** — Kelas lain · baris 112 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Piutang Dagang (Accounts Receivable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:538` get_accounting_summary() | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_coa_view.py`

**AccountFormModal** — Dialog / Modal · baris 34 · turunan dari `tk.Toplevel`
_Modal Formulir Tambah / Ubah Akun CoA._
- Dibuka dari: `AccountingCoAView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_account()` | `POST /api/financial/coa` | `financial_router.py:121` create_chart_of_account() | Admin | AccountTypeEnum, NormalBalanceEnum, accounts |
| `update_account()` | `PUT /api/financial/coa/{account_id}` | `financial_router.py:161` update_chart_of_account() | Admin | accounts |

**AccountingCoAView** — View (halaman) · baris 200 · turunan dari `ctk.CTkFrame`
_Tampilan Layar Utama Bagan Akun (Chart of Accounts)._
- Membuka: `AccountFormModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:95` get_chart_of_accounts() | Admin, Supervisor, Manager | accounts |

### `desktop/views/accounting_installment_modal.py`

**InstallmentPaymentModal** — Dialog / Modal · baris 51 · turunan dari `tk.Toplevel`
_Modal Dialog Transaksi Pembayaran Cicilan Utang (AP) atau Penerimaan Setoran Piutang (AR)._
- Dibuka dari: `APDetailModal`, `AccountingAPView`, `ARDetailModal`, `AccountingARView`, `AccountingLedgerDetailModal`, `AccountingLedgerView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `pay_accounts_payable_installment()` | `POST /api/accounting/payables/{payable_id}/installments` | `accounting_router.py:297` pay_accounts_payable_installment() | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_payable, payable_installments, shift_logs |
| `pay_accounts_receivable_installment()` | `POST /api/accounting/receivables/{receivable_id}/installments` | `accounting_router.py:455` pay_accounts_receivable_installment() | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, receivable_installments, shift_logs |

### `desktop/views/accounting_journal_view.py`

**ManualJournalModal** — Dialog / Modal · baris 47 · turunan dari `tk.Toplevel`
_Modal formulir pembuatan Jurnal Manual / Penyesuaian (MANUAL_ADJUSTMENT)._
- Dibuka dari: `AccountingJournalView`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_manual_journal()` | `POST /api/financial/journal` | `financial_router.py:300` create_manual_journal() | Admin, Supervisor | JournalSourceTypeEnum |

**AccountingJournalView** — View (halaman) · baris 331 · turunan dari `ctk.CTkFrame`
_Tampilan Layar Buku Besar & Jurnal Umum (General Ledger)._
- Membuka: `ManualJournalModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:95` get_chart_of_accounts() | Admin, Supervisor, Manager | accounts |
| `get_journal()` | `GET /api/financial/journal` | `financial_router.py:214` list_journals() | Admin, Supervisor, Manager | journal_entries, journal_lines |

### `desktop/views/accounting_opening_balance_modal.py`

**AccountingOpeningBalanceModal** — Dialog / Modal · baris 34 · turunan dari `tk.Toplevel`
_Dialog modal untuk input dan verifikasi Saldo Awal Tahun Buku._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:95` get_chart_of_accounts() | Admin, Supervisor, Manager | accounts |
| `get_opening_balance()` | `GET /api/financial/opening-balance` | `financial_router.py:341` get_opening_balance() | Admin, Supervisor, Manager | JournalSourceTypeEnum, journal_entries, journal_lines |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `post_opening_balance()` | `POST /api/financial/opening-balance` | `financial_router.py:374` set_opening_balance() | Admin | — |

### `desktop/views/accounting_shared_view.py`

**AccountingLedgerDetailModal** — Dialog / Modal · baris 48 · turunan dari `tk.Toplevel`
_Base Modal Rincian Utang/Piutang + histori cicilan; teks & kolom dari CONFIG._
- Membuka: `InstallmentPaymentModal`

**AccountingLedgerView** — View (halaman) · baris 188 · turunan dari `tk.Frame`
_Base tampilan Buku Utang/Piutang. Selisih AP-AR ditentukan subclass via CONFIG._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:538` get_accounting_summary() | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/activation_dialog.py`

**ActivationDialog** — Dialog / Modal · baris 90 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`

### `desktop/views/backup_restore_dialog.py`

**OperationLoadingModal** — Dialog / Modal · baris 78 · turunan dari `tk.Toplevel`
_Modal Dialog Animasi & Proteksi Multi-Klik:_
- Dibuka dari: `BackupRestoreDialog`

**BackupRestoreDialog** — Dialog / Modal · baris 298 · turunan dari `StandardModal`
_⚡ MODAL TERPADU TOKOKU:_
- Dibuka dari: `MainWindow`
- Membuka: `OperationLoadingModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `trigger_offline_mirror()` | `POST /api/sync/mirror-to-sqlite` | `sync_router.py:24` api_trigger_mirror_sync() | Admin | — |
| `verify_admin()` | `POST /api/auth/verify-admin` | `auth_router.py:164` verify_admin() | Admin | — |

### `desktop/views/barcode_print_view.py`

**BarcodePrintView** — View (halaman) · baris 40 · turunan dari `tk.Frame`
_Modul Cetak Barcode Produk & Handbook Kasir POS_
- Membuka: `AddManualBarcodeDialog`, `BarcodePrintPreviewDialog`

**AddManualBarcodeDialog** — Dialog / Modal · baris 687 · turunan dari `tk.Toplevel`
_Dialog untuk menambahkan produk ke antrean cetak barcode secara manual:_
- Dibuka dari: `BarcodePrintView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:25` list_categories() | (semua login) | categories |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:785` search_products_light() | (semua login) | products |

**BarcodePrintPreviewDialog** — Dialog / Modal · baris 1308 · turunan dari `tk.Toplevel`
_Dialog Preview & Eksekusi Cetak Barcode Produk / Handbook Kasir A4_
- Dibuka dari: `BarcodePrintView`

### `desktop/views/button_helper.py`

**UIButton** — Kelas lain · baris 123 · turunan dari `tk.Button`
_Komponen Button Standar Terpadu TOKOKU POS & Inventory._

### `desktop/views/closing_archive_view.py`

**ClosingArchiveView** — View (halaman) · baris 30 · turunan dari `tk.Frame`
_Halaman Khusus Arsip Laporan & Riwayat Penutupan Periode_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:465` list_daily_closings() | Admin, Supervisor | daily_closings |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:718` list_monthly_closings() | Admin, Supervisor | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:757` get_monthly_report() | Admin, Supervisor | monthly_closings |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:694` list_shifts() | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:526` get_x_report() | (semua login) | shift_logs, transactions |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:499` get_z_report() | Admin, Supervisor | daily_closings |

### `desktop/views/dashboard_view.py`

**DashboardView** — View (halaman) · baris 25 · turunan dari `tk.Frame`
_Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_dashboard_summary()` | `GET /api/dashboard/summary` | `dashboard_router.py:18` get_dashboard_summary() | Admin, Supervisor | PaymentMethodEnum, PriceTagStatusEnum, ShiftStatusEnum, categories, price_tag_queues, product_stocks, products, shift_logs, transaction_details, transactions |

### `desktop/views/database_config_dialog.py`

**DatabaseConfigDialog** — Dialog / Modal · baris 205 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Pengaturan Koneksi Database MySQL & Sinkronisasi SQLite Lokal (Offline Mirror)._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_sync_status()` | `GET /api/sync/status` | `sync_router.py:16` api_get_sync_status() | (semua login) | — |
| `trigger_offline_mirror()` | `POST /api/sync/mirror-to-sqlite` | `sync_router.py:24` api_trigger_mirror_sync() | Admin | — |
| `upload_offline_transactions()` | `POST /api/sync/upload-offline-trxs` | `sync_router.py:41` api_trigger_upload_offline_trxs() | Admin | — |

### `desktop/views/database_reset_dialog.py`

**DatabaseResetDialog** — Dialog / Modal · baris 40 · turunan dari `StandardModal`
_⚡ ADMIN-ONLY MODAL: Reset Database Toko & Restore Default Roles/Users._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `factory_reset_database()` | `POST /api/settings/factory-reset` | `settings_router.py:65` execute_database_factory_reset() | Admin | accounts_payable, accounts_receivable, cash_movements, categories, customers, daily_closings, daily_stock_balances, goods_receipt_details, goods_receipts, monthly_closings, monthly_stock_balances, payable_installments, pos_terminals, price_tag_queues, product_stocks, products, promotions, purchase_order_details, purchase_orders, purchase_request_details, purchase_requests, purchase_return_details, purchase_returns, racks_shelves, receivable_installments, roles, sales_return_details, sales_returns, shift_logs, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, suppliers, transaction_details, transactions, units, users, warehouses_stores |

### `desktop/views/datepicker_modal.py`

**DatePickerModal** — Dialog / Modal · baris 29 · turunan dari `tk.Toplevel`
_Modern, lightweight Tkinter calendar date picker modal._
- Dibuka dari: `AccountingAPView`, `AccountingARView`, `AccountingJournalView`, `ManualJournalModal`, `AccountingLedgerView`, `EODView`, `MasterCustomerView`, `MasterPromoView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ReportFinancialView`, `ReportMovementSummaryView`, `ReportPurchaseBPBView`, `ReportPurchaseReturnView`, `ReportSalesReturnView`, `ReportSalesView`, `ReportStockCardView`, `ReportTaxRecapView`

### `desktop/views/eod_view.py`

**EODView** — View (halaman) · baris 36 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Hari Toko (End of Day / EOD / Z-Report)_
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_the_day()` | `POST /api/eod/close-day` | `eod_router.py:23` close_the_day() | Admin, Supervisor | CashMovementEnum, ClosingStatusEnum, ShiftStatusEnum, cash_movements, daily_closings, sales_returns, shift_logs, transaction_details, transactions, warehouses_stores |
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:465` list_daily_closings() | Admin, Supervisor | daily_closings |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:321` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:499` get_z_report() | Admin, Supervisor | daily_closings |

### `desktop/views/eom_view.py`

**EOMView** — View (halaman) · baris 34 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Bulan Toko (Month End / EOM / Tutup Buku Bulanan)_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_month()` | `POST /api/eod/close-month` | `eod_router.py:540` close_the_month() | Admin, Supervisor | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, warehouses_stores |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:718` list_monthly_closings() | Admin, Supervisor | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:757` get_monthly_report() | Admin, Supervisor | monthly_closings |

### `desktop/views/inventory_view.py`

**InventoryView** — View (halaman) · baris 47 · turunan dari `tk.Frame`
- Membuka: `KKSOPhysicalCountDialog`, `KKSOReconciliationDialog`, `KKSOReportDialog`, `StartKKSODialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `InventoryRecalculationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `cancel_stock_opname()` | `POST /api/inventory/opname/{session_id}/cancel` | `inventory_router.py:988` cancel_stock_opname_session() | Admin, Supervisor | OpnameStatusEnum, stock_opname_sessions |
| `get_active_stock_opname()` | `GET /api/inventory/opname/active` | `inventory_router.py:156` get_active_stock_opname_session() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:25` list_categories() | (semua login) | categories |
| `get_low_stock_alerts()` | `GET /api/inventory/low-stock-alerts` | `inventory_router.py:1125` get_low_stock_alerts() | (semua login) | categories, product_stocks, products |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `stock_opname()` | `POST /api/inventory/stock-opname` | `inventory_router.py:1007` stock_opname() | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, stock_movements, stock_opname_sessions |

**StartKKSODialog** — Dialog / Modal · baris 603 · turunan dari `StandardModal`
- Dibuka dari: `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `start_stock_opname()` | `POST /api/inventory/opname/start` | `inventory_router.py:35` start_stock_opname_session() | Admin, Supervisor | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions |

**KKSOQRCodeDialog** — Dialog / Modal · baris 730 · turunan dari `StandardModal`
- Dibuka dari: `KKSOPhysicalCountDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_server_network_info()` | `GET /api/inventory/server-info` | `inventory_router.py:1181` get_server_network_info() | (semua login) | — |

**KKSOPhysicalCountDialog** — Dialog / Modal · baris 839 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`
- Membuka: `KKSOQRCodeDialog`, `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `add_stock_opname_item()` | `POST /api/inventory/opname/{session_id}/add-item` | `inventory_router.py:375` add_product_to_stock_opname() | (opsional) | OpnameStatusEnum, product_stocks, products, stock_opname_items, stock_opname_sessions |
| `get_stock_opname_detail()` | `GET /api/inventory/opname/{session_id}` | `inventory_router.py:263` get_stock_opname_detail() | (opsional) | products, stock_opname_items, stock_opname_sessions |
| `lock_stock_opname_draft()` | `POST /api/inventory/opname/{session_id}/lock-draft` | `inventory_router.py:463` lock_stock_opname_to_draft() | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `submit_stock_opname_counts()` | `POST /api/inventory/opname/{session_id}/count` | `inventory_router.py:333` submit_stock_opname_counts() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |

**KKSORevisionDialog** — Dialog / Modal · baris 1496 · turunan dari `StandardModal`
- Dibuka dari: `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `submit_stock_opname_revision()` | `POST /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:495` submit_stock_opname_revision() | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSORevisionHistoryDialog** — Dialog / Modal · baris 1680 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `KKSOReportDialog`, `ReportKKSOView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_revisions()` | `GET /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:591` get_stock_opname_revisions() | (opsional) | stock_opname_revisions |

**KKSOReconciliationDialog** — Dialog / Modal · baris 1803 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`, `KKSOPhysicalCountDialog`, `KKSOReportDialog`, `ReportKKSOView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSORevisionDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `finalize_stock_opname()` | `POST /api/inventory/opname/{session_id}/finalize` | `inventory_router.py:831` finalize_stock_opname_session() | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions, transaction_details, transactions |
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:632` get_stock_opname_reconciliation() | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions |

**KKSODocumentPreviewDialog** — Dialog / Modal · baris 2282 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `KKSOReportDialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `ReportKKSOView`

**KKSOReportDialog** — Dialog / Modal · baris 2437 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`, `InventoryView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:632` get_stock_opname_reconciliation() | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:203` list_stock_opname_sessions() | (opsional) | stock_opname_items, stock_opname_sessions |

**StockCardDialog** — Dialog / Modal · baris 2766 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`, `InventoryView`, `StockMovementSummaryDialog`
- Membuka: `KKSODocumentPreviewDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:1211` get_stock_card() | (opsional) | — |

**StockMovementSummaryDialog** — Dialog / Modal · baris 3149 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`, `InventoryView`
- Membuka: `KKSODocumentPreviewDialog`, `StockCardDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:1243` get_daily_stock_balances_api() | (opsional) | daily_stock_balances |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:1307` get_monthly_stock_balances_api() | Admin, Supervisor, Cashier, Warehouse | daily_stock_balances, monthly_stock_balances, products |

### `desktop/views/log_viewer_dialog.py`

**LogViewerDialog** — Dialog / Modal · baris 49 · turunan dari `StandardModal`
_Jendela modal pemeriksa log sistem TOKOKU POS._
- Dibuka dari: `MainWindow`, `AboutDialog`

### `desktop/views/login_dialog.py`

**LoginDialog** — Dialog / Modal · baris 48 · turunan dari `tk.Toplevel`
_Dialog Login Kasir / Staff Toko_
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `login()` | `POST /api/auth/login` | `auth_router.py:26` login() | (publik) | users |

### `desktop/views/master_category_view.py`

**MasterCategoryView** — View (halaman) · baris 25 · turunan dari `tk.Frame`
_⚡ Modul Master Data Kategori Barang Toko:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `bulk_set_product_taxable()` | `POST /api/products/bulk-set-taxable` | `product_router.py:1491` bulk_set_product_taxable() | Admin, Supervisor | categories, products |
| `create_category()` | `POST /api/products/categories` | `product_router.py:61` create_category() | Admin, Supervisor | categories |
| `delete_category()` | `DELETE /api/products/categories/{cat_id}` | `product_router.py:109` delete_category() | Admin | categories |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:25` list_categories() | (semua login) | categories |
| `update_category()` | `PUT /api/products/categories/{cat_id}` | `product_router.py:81` update_category() | Admin, Supervisor | categories |

### `desktop/views/master_customer_view.py`

**MasterCustomerView** — View (halaman) · baris 38 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `adjust_customer_points()` | `POST /api/customers/{customer_id}/adjust-points` | `customer_router.py:355` adjust_customer_points() | Admin, Supervisor | customers |
| `create_customer()` | `POST /api/customers` | `customer_router.py:172` create_customer() | Admin, Supervisor, Cashier | CustomerTierEnum, customers |
| `delete_customer()` | `DELETE /api/customers/{customer_id}` | `customer_router.py:338` delete_customer() | Admin | customers |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `recalculate_all_customers()` | `POST /api/customers/recalculate-all` | `customer_router.py:448` recalculate_all_customers_stats() | Admin, Supervisor | customers |
| `update_customer()` | `PUT /api/customers/{customer_id}` | `customer_router.py:251` update_customer() | Admin, Supervisor | CustomerTierEnum, customers |

### `desktop/views/master_product_view.py`

**MasterProductView** — View (halaman) · baris 35 · turunan dari `tk.Frame`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `bulk_import_products()` | `POST /api/products/bulk-import` | `product_router.py:1543` bulk_import_products() | Admin, Supervisor | MovementTypeEnum, categories, product_stocks, products, racks_shelves, stock_movements, suppliers, units |
| `create_product()` | `POST /api/products` | `product_router.py:1242` create_product() | Admin, Supervisor | MovementTypeEnum, categories, product_stocks, products, stock_movements, units |
| `delete_product()` | `DELETE /api/products/{product_id}` | `product_router.py:1475` delete_product() | Admin | products |
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:25` list_categories() | (semua login) | categories |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `get_units()` | `GET /api/products/units` | `product_router.py:125` list_units() | (semua login) | units |
| `update_product()` | `PUT /api/products/{product_id}` | `product_router.py:1380` update_product() | Admin, Supervisor | PriceTagStatusEnum, price_tag_queues, products, units |

### `desktop/views/master_promo_view.py`

**MasterPromoView** — View (halaman) · baris 27 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_promotion()` | `POST /api/products/promotions` | `product_router.py:596` create_promotion() | Admin, Supervisor | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions |
| `delete_promotion()` | `DELETE /api/products/promotions/{promo_id}` | `product_router.py:766` delete_promotion() | Admin, Supervisor | promotions |
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:25` list_categories() | (semua login) | categories |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:379` list_promotions() | (semua login) | products, promotions |
| `simulate_promotion()` | `POST /api/products/promotions/simulate` | `product_router.py:462` simulate_promotion() | (semua login) | products |
| `update_promotion()` | `PUT /api/products/promotions/{promo_id}` | `product_router.py:694` update_promotion() | Admin, Supervisor | PromotionTypeEnum, promotions |

### `desktop/views/master_rack_view.py`

**MasterRackView** — View (halaman) · baris 27 · turunan dari `tk.Frame`
_⚡ Modul Master Data Rak & Planogram Toko/Gudang:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_rack()` | `POST /api/stores/racks` | `store_router.py:180` create_rack() | Admin, Supervisor | racks_shelves, warehouses_stores |
| `delete_rack()` | `DELETE /api/stores/racks/{rack_id}` | `store_router.py:209` delete_rack() | Admin, Supervisor | products, racks_shelves |
| `get_rack_planogram()` | `GET /api/stores/racks/{rack_id}/planogram` | `store_router.py:102` get_rack_planogram() | (semua login) | product_stocks, products, racks_shelves |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |

### `desktop/views/master_supplier_view.py`

**MasterSupplierView** — View (halaman) · baris 32 · turunan dari `tk.Frame`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_supplier()` | `POST /api/procurement/suppliers` | `procurement_router.py:192` create_supplier() | Admin, Supervisor, Warehouse | suppliers |
| `delete_supplier()` | `DELETE /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:277` delete_supplier() | Admin | POStatusEnum, purchase_orders, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `update_supplier()` | `PUT /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:231` update_supplier() | Admin, Supervisor | suppliers |

### `desktop/views/master_unit_view.py`

**MasterUnitView** — View (halaman) · baris 25 · turunan dari `tk.Frame`
_⚡ Modul Master Data Satuan Produk:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_unit()` | `POST /api/products/units` | `product_router.py:166` create_unit() | Admin, Supervisor | units |
| `delete_unit()` | `DELETE /api/products/units/{unit_id}` | `product_router.py:234` delete_unit() | Admin | units |
| `get_units()` | `GET /api/products/units` | `product_router.py:125` list_units() | (semua login) | units |
| `update_unit()` | `PUT /api/products/units/{unit_id}` | `product_router.py:201` update_unit() | Admin, Supervisor | units |

### `desktop/views/modal_helper.py`

**StandardModal** — Dialog / Modal · baris 19 · turunan dari `tk.Toplevel`
_⚡ PHASE UI-1: Komponen Modal Standar Terpadu TOKOKU POS & Inventory._

### `desktop/views/pagination_helper.py`

**TablePaginator** — Kelas lain · baris 7
_Komponen Paginasi Selectable (15 / 25 / 50 / 100 / Semua) untuk Seluruh Tabel Treeview TOKOKU POS_

### `desktop/views/payment_dialog.py`

**PaymentDialog** — Dialog / Modal · baris 33 · turunan dari `StandardModal`

### `desktop/views/pos_sales_return_modal.py`

**POSSalesReturnModal** — Dialog / Modal · baris 47 · turunan dari `StandardModal`
_⚡ PHASE UI-2 (UI-001): Antarmuka Resmi Retur Penjualan Kasir (Sales Return Modal)._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:1763` get_transaction_receipt() | Admin, Supervisor, Cashier | transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:1812` pos_sales_return() | Admin, Supervisor, Cashier | MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions |

### `desktop/views/pos_sales_return_view.py`

**POSSalesReturnView** — View (halaman) · baris 54 · turunan dari `tk.Frame`
_⚡ Halaman Terbuka (Embedded View): Retur Penjualan Konsumen (Sales Return)._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:1763` get_transaction_receipt() | Admin, Supervisor, Cashier | transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:1812` pos_sales_return() | Admin, Supervisor, Cashier | MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions |

### `desktop/views/pos_view.py`

**ProductSearchModal** — Dialog / Modal · baris 43 · turunan dari `tk.Toplevel`
_Modal Dialog Pencarian Produk & Katalog Luas & Lebar (Tombol Cepat [F1])._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |

**ChangeReturnModal** — Dialog / Modal · baris 283 · turunan dari `tk.Toplevel`
_Modal Khusus Uang Kembalian Kasir (Font Besar & Tebal Hitam)._
- Dibuka dari: `POSView`

**PromoDetailModal** — Dialog / Modal · baris 423 · turunan dari `tk.Toplevel`
_Modal Dialog Detail & Mekanisme Promosi:_
- Dibuka dari: `POSView`

**POSView** — View (halaman) · baris 662 · turunan dari `tk.Frame`
_Tampilan Layar POS Utama Terpadu (Inspirasi Standar Ritel Nasional / Indomaret):_
- Membuka: `POSSalesReturnModal`, `ChangeReturnModal`, `ProductSearchModal`, `PromoDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `checkout()` | `POST /api/pos/checkout` | `pos_router.py:567` pos_checkout() | (semua login) | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, product_stocks, shift_logs, stock_movements, transaction_details, transactions |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:47` get_ppn_config() | (semua login) | — |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:379` list_promotions() | (semua login) | products, promotions |
| `preview_checkout()` | `POST /api/pos/checkout/preview` | `pos_router.py:506` pos_checkout_preview() | (semua login) | — |
| `scan_product()` | `GET /api/pos/scan` | `pos_router.py:79` scan_product() | Admin, Supervisor, Cashier | product_stocks, products |

### `desktop/views/pricetag_view.py`

**DashedGridCell** — Kelas lain · baris 62 · turunan dari `tk.Canvas`
_Sel Grid Lembar Kertas A4 dengan garis batas putus-putus (dashed grid line)_
- Dibuka dari: `PriceTagPrintPreviewDialog`, `PriceTagView`

**PriceTagView** — View (halaman) · baris 96 · turunan dari `tk.Frame`
_Modul Cetak Price Tag (Label Harga Rak Barang Minimarket & Supermarket)_
- Membuka: `AddPriceTagQueueDialog`, `DashedGridCell`, `PriceTagPrintPreviewDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `clear_completed_price_tags()` | `DELETE /api/products/price-tags/clear-completed` | `product_router.py:362` clear_completed_price_tags() | Admin, Supervisor, Warehouse | PriceTagStatusEnum, price_tag_queues |
| `delete_price_tag_queue()` | `DELETE /api/products/price-tags/queue/{queue_id}` | `product_router.py:350` delete_price_tag_queue() | Admin, Supervisor, Warehouse | price_tag_queues |
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:47` get_ppn_config() | (semua login) | — |
| `get_price_tag_queue()` | `GET /api/products/price-tags/queue` | `product_router.py:251` get_price_tag_queue() | Admin, Supervisor, Warehouse, Cashier | price_tag_queues, products |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:379` list_promotions() | (semua login) | products, promotions |
| `mark_price_tags_printed()` | `POST /api/products/price-tags/mark-printed` | `product_router.py:329` mark_price_tags_printed() | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues |

**PriceTagPrintPreviewDialog** — Dialog / Modal · baris 1487 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Preview Cetak Price Tag._
- Dibuka dari: `PriceTagView`
- Membuka: `DashedGridCell`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:47` get_ppn_config() | (semua login) | — |

**AddPriceTagQueueDialog** — Dialog / Modal · baris 2077 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Tambah Produk Manual ke Antrean Cetak Price Tag._
- Dibuka dari: `PriceTagView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `add_to_price_tag_queue()` | `POST /api/products/price-tags/queue` | `product_router.py:304` add_to_price_tag_queue() | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues, products |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:47` get_ppn_config() | (semua login) | — |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:785` search_products_light() | (semua login) | products |

### `desktop/views/procurement_gr_view.py`

**ProcurementGRView** — View (halaman) · baris 35 · turunan dari `tk.Frame`
_Halaman Terpisah: Penerimaan Barang Supplier (BPB / LPB)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_goods_receipt()` | `POST /api/procurement/receipts` | `procurement_router.py:834` create_goods_receipt() | Admin, Supervisor, Warehouse | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, stock_movements |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:721` list_goods_receipts() | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:537` list_purchase_orders() | Admin, Supervisor, Warehouse | purchase_order_details, purchase_orders, suppliers, users |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_po_view.py`

**ProcurementPOView** — View (halaman) · baris 35 · turunan dari `tk.Frame`
_View Manajemen Purchase Order (PO) Supplier dengan Filter, Pagination, & Quick Actions._
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_purchase_order()` | `POST /api/procurement/orders` | `procurement_router.py:626` create_purchase_order() | Admin, Supervisor, Warehouse | POStatusEnum, PRStatusEnum, PaymentTermEnum, purchase_order_details, purchase_orders, purchase_requests, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:537` list_purchase_orders() | Admin, Supervisor, Warehouse | purchase_order_details, purchase_orders, suppliers, users |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:303` list_purchase_requests() | Admin, Supervisor, Warehouse | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_pr_view.py`

**ProcurementPRView** — View (halaman) · baris 32 · turunan dari `tk.Frame`
_Halaman Terpisah: Pengajuan Permintaan Pembelian (Purchase Request / PR)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `approve_purchase_request()` | `PUT /api/procurement/requests/{request_id}/approve` | `procurement_router.py:458` approve_purchase_request() | Admin, Supervisor | PRStatusEnum, purchase_request_details, purchase_requests |
| `create_purchase_request()` | `POST /api/procurement/requests` | `procurement_router.py:401` create_purchase_request() | Admin, Supervisor, Warehouse, Cashier | PRStatusEnum, products, purchase_request_details, purchase_requests |
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:303` list_purchase_requests() | Admin, Supervisor, Warehouse | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_return_view.py`

**ProcurementReturnView** — View (halaman) · baris 32 · turunan dari `tk.Frame`
_Halaman Terpisah: Retur Pembelian ke Supplier (Purchase Return)_
- Dibuka dari: `ProcurementView`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_purchase_return()` | `POST /api/procurement/returns` | `procurement_router.py:1218` create_purchase_return() | Admin, Supervisor, Warehouse | DebtStatusEnum, MovementTypeEnum, accounts_payable, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, stock_movements |
| `get_all_products()` | `GET /api/products` | `product_router.py:825` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:721` list_goods_receipts() | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1084` list_purchase_returns() | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_view.py`

**ProcurementView** — View (halaman) · baris 17 · turunan dari `tk.Frame`
_Kelas kompatibilitas agregator pengadaan yang menghubungkan keempat sub-view pengadaan._
- Membuka: `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`

### `desktop/views/rbac_dialog.py`

**RolePermissionDialog** — Dialog / Modal · baris 79 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Atur Hak Akses Role & Otoritas Form._
- Dibuka dari: `RBACDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_role()` | `POST /api/auth/roles` | `auth_router.py:292` create_role() | Admin | roles |
| `update_role()` | `PUT /api/auth/roles/{role_id}` | `auth_router.py:313` update_role() | Admin | roles |

**UserFormDialog** — Dialog / Modal · baris 276 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Form Tambah / Edit Pengguna._
- Dibuka dari: `RBACDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_user()` | `POST /api/auth/users` | `auth_router.py:387` create_user() | Admin | users |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:251` list_roles() | (semua login) | roles |
| `update_user()` | `PUT /api/auth/users/{user_id}` | `auth_router.py:412` update_user() | Admin | users |

**RBACDialog** — Dialog / Modal · baris 515 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Manajemen Hak Akses & Pengguna (RBAC)._
- Dibuka dari: `MainWindow`
- Membuka: `RolePermissionDialog`, `UserFormDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `delete_role()` | `DELETE /api/auth/roles/{role_id}` | `auth_router.py:334` delete_role() | Admin | roles, users |
| `delete_user()` | `DELETE /api/auth/users/{user_id}` | `auth_router.py:455` delete_user() | Admin | users |
| `get_available_permissions()` | `GET /api/auth/permissions/list` | `auth_router.py:246` list_available_permissions() | (semua login) | — |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:251` list_roles() | (semua login) | roles |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `get_users()` | `GET /api/auth/users` | `auth_router.py:356` list_users() | Admin, Supervisor | users |
| `unlock_user()` | `POST /api/auth/users/{user_id}/unlock` | `auth_router.py:439` unlock_user() | Admin, Supervisor | users |

### `desktop/views/recalculation_dialog.py`

**InventoryRecalculationDialog** — Dialog / Modal · baris 48 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog UI Engine Rekalkulasi & Sinkronisasi Saldo Persediaan:_
- Dibuka dari: `MainWindow`, `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `recalculate_inventory()` | `POST /api/inventory/recalculate` | `inventory_router.py:1458` recalculate_inventory() | Admin, Supervisor | — |

### `desktop/views/receipt_dialog.py`

**ReceiptDialog** — Dialog / Modal · baris 16 · turunan dari `StandardModal`
- Dibuka dari: `ClosingArchiveView`, `EODView`, `EOMView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`, `ShiftView`

### `desktop/views/receipt_template_dialog.py`

**ReceiptTemplateDialog** — Dialog / Modal · baris 94 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog CRUD Template & Tampilan Nota Kasir Thermal (58mm & 80mm)_
- Dibuka dari: `MainWindow`

### `desktop/views/report_financial_view.py`

**ReportFinancialView** — View (halaman) · baris 53 · turunan dari `ctk.CTkFrame`
_Tampilan Layar 5 Laporan Keuangan Pokok & Catatan Berbasis General Ledger._
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_balance_sheet()` | `GET /api/financial/reports/balance-sheet` | `financial_router.py:428` get_balance_sheet_report() | Admin, Supervisor, Manager | — |
| `get_cash_flow_statement()` | `GET /api/financial/reports/cash-flow` | `financial_router.py:487` get_cash_flow_report() | Admin, Supervisor, Manager | — |
| `get_equity_statement()` | `GET /api/financial/reports/equity` | `financial_router.py:475` get_equity_statement_report() | Admin, Supervisor, Manager | — |
| `get_financial_notes()` | `GET /api/financial/reports/notes` | `financial_router.py:515` get_notes_report() | Admin, Supervisor, Manager | — |
| `get_income_statement()` | `GET /api/financial/reports/income-statement` | `financial_router.py:447` get_income_statement_report() | Admin, Supervisor, Manager | — |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `get_trial_balance()` | `GET /api/financial/trial-balance` | `financial_router.py:410` get_trial_balance_report() | Admin, Supervisor, Manager | — |

### `desktop/views/report_kkso_view.py`

**ReportKKSOView** — View (halaman) · baris 29 · turunan dari `tk.Frame`
_📑 View Laporan Hasil Stock Opname (KKSO)_
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:632` get_stock_opname_reconciliation() | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:203` list_stock_opname_sessions() | (opsional) | stock_opname_items, stock_opname_sessions |

### `desktop/views/report_movement_summary_view.py`

**ReportMovementSummaryView** — View (halaman) · baris 37 · turunan dari `tk.Frame`
_📊 View Laporan Rekapitulasi Mutasi Stok Barang (Stock Movement Summary Report)_
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:1243` get_daily_stock_balances_api() | (opsional) | daily_stock_balances |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:1307` get_monthly_stock_balances_api() | Admin, Supervisor, Cashier, Warehouse | daily_stock_balances, monthly_stock_balances, products |

### `desktop/views/report_purchase_bpb_view.py`

**BPBDetailModal** — Dialog / Modal · baris 40 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen BPB / LPB (Read-Only)_
- Dibuka dari: `ReportPurchaseBPBView`

**ReportPurchaseBPBView** — View (halaman) · baris 413 · turunan dari `tk.Frame`
_Halaman Laporan Pembelian & Penerimaan Barang (BPB / LPB)_
- Membuka: `DatePickerModal`, `BPBDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:721` list_goods_receipts() | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_purchase_return_view.py`

**PurchaseReturnDetailModal** — Dialog / Modal · baris 39 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen Retur Pembelian ke Supplier (Read-Only)._
- Dibuka dari: `ReportPurchaseReturnView`

**ReportPurchaseReturnView** — View (halaman) · baris 251 · turunan dari `tk.Frame`
_📊 View Laporan Retur Pembelian ke Supplier (Purchase Return Report)_
- Membuka: `DatePickerModal`, `PurchaseReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1084` list_purchase_returns() | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1084` list_purchase_returns() | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:36` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_sales_return_view.py`

**SalesReturnDetailModal** — Dialog / Modal · baris 39 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Pengembalian Barang Retur Penjualan (Read-Only)._
- Dibuka dari: `ReportSalesReturnView`

**ReportSalesReturnView** — View (halaman) · baris 185 · turunan dari `tk.Frame`
_📊 View Laporan Retur Penjualan Konsumen (Sales Return Report)_
- Membuka: `DatePickerModal`, `SalesReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:2019` list_sales_returns() | Admin, Supervisor, Cashier | products, sales_return_details, sales_returns, transactions, users |
| `get_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:2019` list_sales_returns() | Admin, Supervisor, Cashier | products, sales_return_details, sales_returns, transactions, users |

### `desktop/views/report_sales_view.py`

**SalesDetailModal** — Dialog / Modal · baris 44 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen Struk Transaksi Penjualan (Read-Only)_
- Dibuka dari: `ReportSalesView`

**ReportSalesView** — View (halaman) · baris 393 · turunan dari `ctk.CTkFrame`
_Halaman Laporan Penjualan & Transaksi Kasir Toko_
- Membuka: `DatePickerModal`, `SalesDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:1409` get_sales_by_items_summary() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:983` list_transactions() | Admin, Supervisor, Cashier | customers, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:1275` list_transaction_details() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:25` list_categories() | (semua login) | categories |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:1409` get_sales_by_items_summary() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:1763` get_transaction_receipt() | Admin, Supervisor, Cashier | transaction_details, transactions |
| `get_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:983` list_transactions() | Admin, Supervisor, Cashier | customers, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:1275` list_transaction_details() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_summary()` | `GET /api/pos/transactions/summary` | `pos_router.py:1111` get_transactions_summary() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:694` list_shifts() | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs |

### `desktop/views/report_stock_card_view.py`

**ReportStockCardView** — View (halaman) · baris 37 · turunan dari `tk.Frame`
_📋 View Laporan Kartu Stok Persediaan Barang (Inventory Stock Card Report)_
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:1211` get_stock_card() | (opsional) | — |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:785` search_products_light() | (semua login) | products |

### `desktop/views/report_tax_recap_view.py`

**TaxInvoiceStandardModal** — Dialog / Modal · baris 42 · turunan dari `tk.Toplevel`
_Modal Dialog Pratinjau & Cetak Dokumen Faktur Pajak Standar / Komersial._
- Dibuka dari: `ReportTaxRecapView`

**ReportTaxRecapView** — View (halaman) · baris 212 · turunan dari `tk.Frame`
_⚡ Layar Khusus Rekapitulasi PPN & Dokumen e-Faktur Pajak (SPT Masa PPN 1111)._
- Membuka: `DatePickerModal`, `TaxInvoiceStandardModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `export_efaktur_csv()` | `GET /api/accounting/efaktur/export-csv` | `accounting_router.py:944` export_efaktur_csv() | Admin, Supervisor | goods_receipts, transaction_details, transactions |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `get_tax_details()` | `GET /api/accounting/tax-details` | `accounting_router.py:754` get_tax_details() | Admin, Supervisor | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions |

### `desktop/views/shift_view.py`

**ShiftView** — View (halaman) · baris 70 · turunan dari `tk.Frame`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_shift()` | `POST /api/shifts/close` | `shift_router.py:401` close_shift() | (semua login) | ShiftStatusEnum, shift_logs, transactions, users |
| `get_shift_cash_movements()` | `GET /api/shifts/{shift_id}/cash-movements` | `shift_router.py:325` get_shift_cash_movements() | (semua login) | cash_movements, shift_logs |
| `get_shift_detail()` | `GET /api/shifts/{shift_id}` | `shift_router.py:622` get_shift_detail() | (semua login) | ShiftStatusEnum, shift_logs, transactions |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:694` list_shifts() | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:526` get_x_report() | (semua login) | shift_logs, transactions |
| `open_shift()` | `POST /api/shifts/open` | `shift_router.py:136` open_shift() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores |
| `record_cash_movement()` | `POST /api/shifts/cash-movement` | `shift_router.py:254` record_cash_movement() | (semua login) | CashMovementEnum, ShiftStatusEnum, cash_movements, shift_logs |

### `desktop/views/shortcuts_dialog.py`

**ShortcutsDialog** — Dialog / Modal · baris 26 · turunan dari `StandardModal`
_Dialog Panduan Lengkap Tombol Pintas Keyboard (Keyboard Shortcuts)_
- Dibuka dari: `MainWindow`, `AboutDialog`

### `desktop/views/station_config_dialog.py`

**StationConfigDialog** — Dialog / Modal · baris 176 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog CRUD Konfigurasi Station POS & Identifikasi Perangkat Keras_
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_terminal()` | `POST /api/terminals` | `terminal_router.py:75` create_terminal() | Admin | pos_terminals, warehouses_stores |
| `delete_terminal()` | `DELETE /api/terminals/{id}` | `terminal_router.py:181` delete_terminal() | Admin | pos_terminals |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `get_terminals()` | `GET /api/terminals` | `terminal_router.py:13` get_all_terminals() | (semua login) | pos_terminals |
| `update_terminal()` | `PUT /api/terminals/{id}` | `terminal_router.py:128` update_terminal() | Admin | pos_terminals, warehouses_stores |

### `desktop/views/store_profile_dialog.py`

**StoreProfileDialog** — Dialog / Modal · baris 26 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Profil Toko & Cabang (Khusus Role Admin)_
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_store()` | `POST /api/stores` | `store_router.py:240` create_store() | Admin | warehouses_stores |
| `get_stores()` | `GET /api/stores` | `store_router.py:229` list_stores() | (semua login) | warehouses_stores |
| `update_store()` | `PUT /api/stores/{store_id}` | `store_router.py:274` update_store() | Admin | warehouses_stores |

### `desktop/views/telegram_config_dialog.py`

**TelegramConfigDialog** — Dialog / Modal · baris 59 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Konfigurasi API Telegram & Penerima Notifikasi_
- Dibuka dari: `MainWindow`

## 3. Katalog endpoint (kebalikan: endpoint → form yang memakainya)

Gunakan ini sebelum mengubah endpoint: kolom **Dipakai oleh** menunjukkan form yang akan terpengaruh. Kolom **Tabel** = model yang disebut langsung di fungsi router (logika di service/helper tidak ditelusuri).

### `app/routers/accounting_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/accounting/payables` | `list_accounts_payable()` :217 | Admin, Supervisor | accounts_payable, suppliers | — (tidak dipanggil desktop) |
| `GET /api/accounting/payables/{payable_id}` | `get_payable_detail()` :279 | Admin, Supervisor | accounts_payable | — (tidak dipanggil desktop) |
| `POST /api/accounting/payables/{payable_id}/installments` | `pay_accounts_payable_installment()` :297 | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_payable, payable_installments, shift_logs | InstallmentPaymentModal |
| `GET /api/accounting/receivables` | `list_accounts_receivable()` :376 | Admin, Supervisor | accounts_receivable | — (tidak dipanggil desktop) |
| `GET /api/accounting/receivables/{receivable_id}` | `get_receivable_detail()` :437 | Admin, Supervisor | accounts_receivable | — (tidak dipanggil desktop) |
| `POST /api/accounting/receivables/{receivable_id}/installments` | `pay_accounts_receivable_installment()` :455 | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, receivable_installments, shift_logs | InstallmentPaymentModal |
| `GET /api/accounting/summary` | `get_accounting_summary()` :538 | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable | AccountingAPView, AccountingARView, AccountingLedgerView |
| `GET /api/accounting/tax-summary` | `get_tax_summary()` :618 | Admin, Supervisor | goods_receipts, purchase_returns, sales_returns, transactions | — (tidak dipanggil desktop) |
| `GET /api/accounting/tax-details` | `get_tax_details()` :754 | Admin, Supervisor | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions | ReportTaxRecapView |
| `GET /api/accounting/efaktur/export-csv` | `export_efaktur_csv()` :944 | Admin, Supervisor | goods_receipts, transaction_details, transactions | ReportTaxRecapView |
| `GET /api/accounting/accounts` | `list_accounts()` :1163 | Admin, Supervisor, Manager | accounts | — (tidak dipanggil desktop) |
| `POST /api/accounting/accounts` | `create_account()` :1189 | Admin | AccountTypeEnum, NormalBalanceEnum, accounts | — (tidak dipanggil desktop) |
| `PUT /api/accounting/accounts/{account_id}` | `update_account()` :1229 | Admin | accounts | — (tidak dipanggil desktop) |
| `GET /api/accounting/journals` | `list_journal_entries()` :1260 | Admin, Supervisor, Manager | journal_entries, journal_lines | — (tidak dipanggil desktop) |
| `GET /api/accounting/journals/{journal_id}` | `get_journal_entry_detail()` :1324 | Admin, Supervisor, Manager | journal_entries, journal_lines | — (tidak dipanggil desktop) |
| `POST /api/accounting/journals/manual` | `create_manual_journal_entry()` :1339 | Admin, Supervisor | JournalSourceTypeEnum | — (tidak dipanggil desktop) |
| `POST /api/accounting/journals/opening-balance` | `create_opening_balance_journal()` :1380 | Admin | — | — (tidak dipanggil desktop) |

### `app/routers/auth_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/auth/login` | `login()` :26 | (publik) | users | LoginDialog |
| `POST /api/auth/token` | `login_form()` :134 | (publik) | — | — (tidak dipanggil desktop) |
| `GET /api/auth/me` | `get_me()` :138 | (semua login) | — | — (tidak dipanggil desktop) |
| `POST /api/auth/verify-admin` | `verify_admin()` :164 | Admin | — | BackupRestoreDialog |
| `GET /api/auth/permissions/list` | `list_available_permissions()` :246 | (semua login) | — | RBACDialog |
| `GET /api/auth/roles` | `list_roles()` :251 | (semua login) | roles | RBACDialog, UserFormDialog |
| `POST /api/auth/roles` | `create_role()` :292 | Admin | roles | RolePermissionDialog |
| `PUT /api/auth/roles/{role_id}` | `update_role()` :313 | Admin | roles | RolePermissionDialog |
| `DELETE /api/auth/roles/{role_id}` | `delete_role()` :334 | Admin | roles, users | RBACDialog |
| `GET /api/auth/users` | `list_users()` :356 | Admin, Supervisor | users | RBACDialog |
| `POST /api/auth/users` | `create_user()` :387 | Admin | users | UserFormDialog |
| `PUT /api/auth/users/{user_id}` | `update_user()` :412 | Admin | users | UserFormDialog |
| `POST /api/auth/users/{user_id}/unlock` | `unlock_user()` :439 | Admin, Supervisor | users | RBACDialog |
| `DELETE /api/auth/users/{user_id}` | `delete_user()` :455 | Admin | users | RBACDialog |

### `app/routers/customer_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/customers` | `list_customers()` :53 | (semua login) | CustomerTierEnum, customers | MasterCustomerView, POSView, PriceTagView, ReportSalesView |
| `GET /api/customers/lookup/search` | `lookup_customer()` :132 | (semua login) | customers | — (tidak dipanggil desktop) |
| `GET /api/customers/{customer_id}` | `get_customer_detail()` :159 | (semua login) | customers | — (tidak dipanggil desktop) |
| `POST /api/customers` | `create_customer()` :172 | Admin, Supervisor, Cashier | CustomerTierEnum, customers | MasterCustomerView |
| `PUT /api/customers/{customer_id}` | `update_customer()` :251 | Admin, Supervisor | CustomerTierEnum, customers | MasterCustomerView |
| `DELETE /api/customers/{customer_id}` | `delete_customer()` :338 | Admin | customers | MasterCustomerView |
| `POST /api/customers/{customer_id}/adjust-points` | `adjust_customer_points()` :355 | Admin, Supervisor | customers | MasterCustomerView |
| `POST /api/customers/{customer_id}/recalculate-stats` | `recalculate_customer_stats()` :432 | Admin, Supervisor | customers | — (tidak dipanggil desktop) |
| `POST /api/customers/recalculate-all` | `recalculate_all_customers_stats()` :448 | Admin, Supervisor | customers | MasterCustomerView |

### `app/routers/dashboard_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/dashboard/summary` | `get_dashboard_summary()` :18 | Admin, Supervisor | PaymentMethodEnum, PriceTagStatusEnum, ShiftStatusEnum, categories, price_tag_queues, product_stocks, products, shift_logs, transaction_details, transactions | DashboardView |

### `app/routers/eod_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/eod/close-day` | `close_the_day()` :23 | Admin, Supervisor | CashMovementEnum, ClosingStatusEnum, ShiftStatusEnum, cash_movements, daily_closings, sales_returns, shift_logs, transaction_details, transactions, warehouses_stores | EODView |
| `GET /api/eod/pending-status` | `get_pending_eod_status()` :321 | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions | EODView, MainWindow |
| `GET /api/eod/pending-dates` | `get_pending_eod_dates()` :453 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/eod/history` | `list_daily_closings()` :465 | Admin, Supervisor | daily_closings | ClosingArchiveView, EODView |
| `GET /api/eod/{closing_no}` | `get_z_report()` :499 | Admin, Supervisor | daily_closings | ClosingArchiveView, EODView |
| `POST /api/eod/close-month` | `close_the_month()` :540 | Admin, Supervisor | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, warehouses_stores | EOMView |
| `GET /api/eod/monthly/history` | `list_monthly_closings()` :718 | Admin, Supervisor | monthly_closings | ClosingArchiveView, EOMView |
| `GET /api/eod/monthly-report/{closing_no}` | `get_monthly_report()` :757 | Admin, Supervisor | monthly_closings | ClosingArchiveView, EOMView |

### `app/routers/financial_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/financial/coa` | `get_chart_of_accounts()` :95 | Admin, Supervisor, Manager | accounts | AccountingCoAView, AccountingJournalView, AccountingOpeningBalanceModal |
| `POST /api/financial/coa` | `create_chart_of_account()` :121 | Admin | AccountTypeEnum, NormalBalanceEnum, accounts | AccountFormModal |
| `PUT /api/financial/coa/{account_id}` | `update_chart_of_account()` :161 | Admin | accounts | AccountFormModal |
| `DELETE /api/financial/coa/{account_id}` | `delete_chart_of_account()` :189 | Admin | accounts, journal_lines | — (tidak dipanggil desktop) |
| `GET /api/financial/journal` | `list_journals()` :214 | Admin, Supervisor, Manager | journal_entries, journal_lines | AccountingJournalView |
| `GET /api/financial/journal/{identifier}` | `get_journal_detail()` :280 | Admin, Supervisor, Manager | journal_entries, journal_lines | — (tidak dipanggil desktop) |
| `POST /api/financial/journal` | `create_manual_journal()` :300 | Admin, Supervisor | JournalSourceTypeEnum | ManualJournalModal |
| `GET /api/financial/opening-balance` | `get_opening_balance()` :341 | Admin, Supervisor, Manager | JournalSourceTypeEnum, journal_entries, journal_lines | AccountingOpeningBalanceModal |
| `POST /api/financial/opening-balance` | `set_opening_balance()` :374 | Admin | — | AccountingOpeningBalanceModal |
| `GET /api/financial/trial-balance` | `get_trial_balance_report()` :410 | Admin, Supervisor, Manager | — | ReportFinancialView |
| `GET /api/financial/reports/balance-sheet` | `get_balance_sheet_report()` :428 | Admin, Supervisor, Manager | — | ReportFinancialView |
| `GET /api/financial/reports/income-statement` | `get_income_statement_report()` :447 | Admin, Supervisor, Manager | — | ReportFinancialView |
| `GET /api/financial/reports/equity` | `get_equity_statement_report()` :475 | Admin, Supervisor, Manager | — | ReportFinancialView |
| `GET /api/financial/reports/cash-flow` | `get_cash_flow_report()` :487 | Admin, Supervisor, Manager | — | ReportFinancialView |
| `GET /api/financial/reports/notes` | `get_notes_report()` :515 | Admin, Supervisor, Manager | — | ReportFinancialView |

### `app/routers/inventory_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/inventory/opname/start` | `start_stock_opname_session()` :35 | Admin, Supervisor | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions | StartKKSODialog |
| `GET /api/inventory/opname/active` | `get_active_stock_opname_session()` :156 | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | InventoryView |
| `GET /api/inventory/opname/sessions` | `list_stock_opname_sessions()` :203 | (opsional) | stock_opname_items, stock_opname_sessions | KKSOReportDialog, ReportKKSOView |
| `GET /api/inventory/opname/{session_id}` | `get_stock_opname_detail()` :263 | (opsional) | products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/count` | `submit_stock_opname_counts()` :333 | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/add-item` | `add_product_to_stock_opname()` :375 | (opsional) | OpnameStatusEnum, product_stocks, products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/lock-draft` | `lock_stock_opname_to_draft()` :463 | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/revisions` | `submit_stock_opname_revision()` :495 | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSORevisionDialog |
| `GET /api/inventory/opname/{session_id}/revisions` | `get_stock_opname_revisions()` :591 | (opsional) | stock_opname_revisions | KKSORevisionHistoryDialog |
| `GET /api/inventory/opname/{session_id}/reconciliation` | `get_stock_opname_reconciliation()` :632 | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions | KKSOReconciliationDialog, KKSOReportDialog, ReportKKSOView |
| `POST /api/inventory/opname/{session_id}/finalize` | `finalize_stock_opname_session()` :831 | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions, transaction_details, transactions | KKSOReconciliationDialog |
| `POST /api/inventory/opname/{session_id}/cancel` | `cancel_stock_opname_session()` :988 | Admin, Supervisor | OpnameStatusEnum, stock_opname_sessions | InventoryView |
| `POST /api/inventory/stock-opname` | `stock_opname()` :1007 | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, stock_movements, stock_opname_sessions | InventoryView |
| `GET /api/inventory/movements` | `list_stock_movements()` :1086 | (semua login) | stock_movements | — (tidak dipanggil desktop) |
| `GET /api/inventory/low-stock-alerts` | `get_low_stock_alerts()` :1125 | (semua login) | categories, product_stocks, products | InventoryView |
| `GET /api/inventory/mobile/opname` | `get_mobile_opname_page()` :1173 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/inventory/server-info` | `get_server_network_info()` :1181 | (semua login) | — | KKSOQRCodeDialog |
| `GET /api/inventory/stock-card` | `get_stock_card()` :1211 | (opsional) | — | ReportStockCardView, StockCardDialog |
| `GET /api/inventory/daily-balances` | `get_daily_stock_balances_api()` :1243 | (opsional) | daily_stock_balances | ReportMovementSummaryView, StockMovementSummaryDialog |
| `GET /api/inventory/monthly-balances` | `get_monthly_stock_balances_api()` :1307 | Admin, Supervisor, Cashier, Warehouse | daily_stock_balances, monthly_stock_balances, products | ReportMovementSummaryView, StockMovementSummaryDialog |
| `POST /api/inventory/recalculate` | `recalculate_inventory()` :1458 | Admin, Supervisor | — | InventoryRecalculationDialog |

### `app/routers/pos_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/pos/scan` | `scan_product()` :79 | Admin, Supervisor, Cashier | product_stocks, products | POSView |
| `POST /api/pos/checkout/preview` | `pos_checkout_preview()` :506 | (semua login) | — | POSView |
| `POST /api/pos/checkout` | `pos_checkout()` :567 | (semua login) | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, product_stocks, shift_logs, stock_movements, transaction_details, transactions | POSView |
| `GET /api/pos/transactions` | `list_transactions()` :983 | Admin, Supervisor, Cashier | customers, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/summary` | `get_transactions_summary()` :1111 | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/details` | `list_transaction_details()` :1275 | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/items-summary` | `get_sales_by_items_summary()` :1409 | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/{transaction_no}` | `get_transaction_receipt()` :1763 | Admin, Supervisor, Cashier | transaction_details, transactions | POSSalesReturnModal, POSSalesReturnView, ReportSalesView |
| `POST /api/pos/return` | `pos_sales_return()` :1812 | Admin, Supervisor, Cashier | MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions | POSSalesReturnModal, POSSalesReturnView |
| `GET /api/pos/returns` | `list_sales_returns()` :2019 | Admin, Supervisor, Cashier | products, sales_return_details, sales_returns, transactions, users | ReportSalesReturnView |

### `app/routers/procurement_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/procurement/suppliers` | `list_suppliers()` :36 | (semua login) | POStatusEnum, products, purchase_orders, suppliers | MasterProductView, MasterSupplierView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReportPurchaseBPBView, ReportPurchaseReturnView |
| `GET /api/procurement/suppliers/{supplier_id}` | `get_supplier()` :152 | (semua login) | POStatusEnum, products, purchase_orders, suppliers | — (tidak dipanggil desktop) |
| `POST /api/procurement/suppliers` | `create_supplier()` :192 | Admin, Supervisor, Warehouse | suppliers | MasterSupplierView |
| `PUT /api/procurement/suppliers/{supplier_id}` | `update_supplier()` :231 | Admin, Supervisor | suppliers | MasterSupplierView |
| `DELETE /api/procurement/suppliers/{supplier_id}` | `delete_supplier()` :277 | Admin | POStatusEnum, purchase_orders, suppliers | MasterSupplierView |
| `GET /api/procurement/requests` | `list_purchase_requests()` :303 | Admin, Supervisor, Warehouse | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users | ProcurementPOView, ProcurementPRView |
| `POST /api/procurement/requests` | `create_purchase_request()` :401 | Admin, Supervisor, Warehouse, Cashier | PRStatusEnum, products, purchase_request_details, purchase_requests | ProcurementPRView |
| `PUT /api/procurement/requests/{request_id}/approve` | `approve_purchase_request()` :458 | Admin, Supervisor | PRStatusEnum, purchase_request_details, purchase_requests | ProcurementPRView |
| `GET /api/procurement/orders` | `list_purchase_orders()` :537 | Admin, Supervisor, Warehouse | purchase_order_details, purchase_orders, suppliers, users | ProcurementGRView, ProcurementPOView |
| `POST /api/procurement/orders` | `create_purchase_order()` :626 | Admin, Supervisor, Warehouse | POStatusEnum, PRStatusEnum, PaymentTermEnum, purchase_order_details, purchase_orders, purchase_requests, suppliers | ProcurementPOView |
| `GET /api/procurement/receipts` | `list_goods_receipts()` :721 | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers | ProcurementGRView, ProcurementReturnView, ReportPurchaseBPBView |
| `POST /api/procurement/receipts` | `create_goods_receipt()` :834 | Admin, Supervisor, Warehouse | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, stock_movements | ProcurementGRView |
| `GET /api/procurement/returns` | `list_purchase_returns()` :1084 | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users | ProcurementReturnView, ReportPurchaseReturnView |
| `POST /api/procurement/returns` | `create_purchase_return()` :1218 | Admin, Supervisor, Warehouse | DebtStatusEnum, MovementTypeEnum, accounts_payable, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, stock_movements | ProcurementReturnView |

### `app/routers/product_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/products/categories` | `list_categories()` :25 | (semua login) | categories | AddManualBarcodeDialog, InventoryView, MasterCategoryView, MasterProductView, MasterPromoView, ReportSalesView |
| `POST /api/products/categories` | `create_category()` :61 | Admin, Supervisor | categories | MasterCategoryView |
| `PUT /api/products/categories/{cat_id}` | `update_category()` :81 | Admin, Supervisor | categories | MasterCategoryView |
| `DELETE /api/products/categories/{cat_id}` | `delete_category()` :109 | Admin | categories | MasterCategoryView |
| `GET /api/products/units` | `list_units()` :125 | (semua login) | units | MasterProductView, MasterUnitView |
| `POST /api/products/units` | `create_unit()` :166 | Admin, Supervisor | units | MasterUnitView |
| `PUT /api/products/units/{unit_id}` | `update_unit()` :201 | Admin, Supervisor | units | MasterUnitView |
| `DELETE /api/products/units/{unit_id}` | `delete_unit()` :234 | Admin | units | MasterUnitView |
| `GET /api/products/price-tags/queue` | `get_price_tag_queue()` :251 | Admin, Supervisor, Warehouse, Cashier | price_tag_queues, products | PriceTagView |
| `POST /api/products/price-tags/queue` | `add_to_price_tag_queue()` :304 | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues, products | AddPriceTagQueueDialog |
| `POST /api/products/price-tags/mark-printed` | `mark_price_tags_printed()` :329 | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `DELETE /api/products/price-tags/queue/{queue_id}` | `delete_price_tag_queue()` :350 | Admin, Supervisor, Warehouse | price_tag_queues | PriceTagView |
| `DELETE /api/products/price-tags/clear-completed` | `clear_completed_price_tags()` :362 | Admin, Supervisor, Warehouse | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `GET /api/products/units/list` | `list_standard_units()` :375 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/products/promotions/list` | `list_promotions()` :379 | (semua login) | products, promotions | MasterPromoView, POSView, PriceTagView |
| `POST /api/products/promotions/simulate` | `simulate_promotion()` :462 | (semua login) | products | MasterPromoView |
| `POST /api/products/promotions` | `create_promotion()` :596 | Admin, Supervisor | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions | MasterPromoView |
| `PUT /api/products/promotions/{promo_id}` | `update_promotion()` :694 | Admin, Supervisor | PromotionTypeEnum, promotions | MasterPromoView |
| `DELETE /api/products/promotions/{promo_id}` | `delete_promotion()` :766 | Admin, Supervisor | promotions | MasterPromoView |
| `GET /api/products/search` | `search_products_light()` :785 | (semua login) | products | AddManualBarcodeDialog, AddPriceTagQueueDialog, ReportStockCardView |
| `GET /api/products` | `list_products()` :825 | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units | AddManualBarcodeDialog, InventoryView, MainWindow, MasterProductView, MasterPromoView, POSView, PriceTagView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ProductSearchModal |
| `GET /api/products/{product_id}` | `get_product()` :1129 | (semua login) | product_stocks, products, transaction_details, transactions | — (tidak dipanggil desktop) |
| `POST /api/products` | `create_product()` :1242 | Admin, Supervisor | MovementTypeEnum, categories, product_stocks, products, stock_movements, units | MasterProductView |
| `PUT /api/products/{product_id}` | `update_product()` :1380 | Admin, Supervisor | PriceTagStatusEnum, price_tag_queues, products, units | MasterProductView |
| `DELETE /api/products/{product_id}` | `delete_product()` :1475 | Admin | products | MasterProductView |
| `POST /api/products/bulk-set-taxable` | `bulk_set_product_taxable()` :1491 | Admin, Supervisor | categories, products | MasterCategoryView |
| `POST /api/products/bulk-import` | `bulk_import_products()` :1543 | Admin, Supervisor | MovementTypeEnum, categories, product_stocks, products, racks_shelves, stock_movements, suppliers, units | MasterProductView |

### `app/routers/settings_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/settings/ppn` | `get_ppn_config()` :47 | (semua login) | — | AddPriceTagQueueDialog, POSView, PriceTagPrintPreviewDialog, PriceTagView |
| `POST /api/settings/factory-reset` | `execute_database_factory_reset()` :65 | Admin | accounts_payable, accounts_receivable, cash_movements, categories, customers, daily_closings, daily_stock_balances, goods_receipt_details, goods_receipts, monthly_closings, monthly_stock_balances, payable_installments, pos_terminals, price_tag_queues, product_stocks, products, promotions, purchase_order_details, purchase_orders, purchase_request_details, purchase_requests, purchase_return_details, purchase_returns, racks_shelves, receivable_installments, roles, sales_return_details, sales_returns, shift_logs, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, suppliers, transaction_details, transactions, units, users, warehouses_stores | DatabaseResetDialog |

### `app/routers/shift_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/shifts/active` | `get_active_shift()` :64 | (semua login) | ShiftStatusEnum, shift_logs | MainWindow |
| `POST /api/shifts/open` | `open_shift()` :136 | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores | ShiftView |
| `GET /api/shifts/cash-movements/categories` | `get_cash_movement_categories()` :230 | (semua login) | — | — (tidak dipanggil desktop) |
| `POST /api/shifts/cash-movement` | `record_cash_movement()` :254 | (semua login) | CashMovementEnum, ShiftStatusEnum, cash_movements, shift_logs | ShiftView |
| `GET /api/shifts/{shift_id}/cash-movements` | `get_shift_cash_movements()` :325 | (semua login) | cash_movements, shift_logs | ShiftView |
| `GET /api/shifts/cash-movements/history` | `list_cash_movements_history()` :354 | Admin, Supervisor, Cashier | CashMovementEnum, cash_movements, shift_logs | — (tidak dipanggil desktop) |
| `POST /api/shifts/close` | `close_shift()` :401 | (semua login) | ShiftStatusEnum, shift_logs, transactions, users | ShiftView |
| `GET /api/shifts/{shift_id}/x-report` | `get_x_report()` :526 | (semua login) | shift_logs, transactions | ClosingArchiveView, ShiftView |
| `GET /api/shifts/{shift_id}` | `get_shift_detail()` :622 | (semua login) | ShiftStatusEnum, shift_logs, transactions | ShiftView |
| `GET /api/shifts` | `list_shifts()` :694 | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs | ClosingArchiveView, ReportSalesView, ShiftView |

### `app/routers/store_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/stores/racks` | `list_racks()` :17 | (semua login) | product_stocks, products, racks_shelves | InventoryView, MasterProductView, MasterRackView, ProcurementGRView |
| `GET /api/stores/racks/{rack_id}/planogram` | `get_rack_planogram()` :102 | (semua login) | product_stocks, products, racks_shelves | MasterRackView |
| `POST /api/stores/racks` | `create_rack()` :180 | Admin, Supervisor | racks_shelves, warehouses_stores | MasterRackView |
| `DELETE /api/stores/racks/{rack_id}` | `delete_rack()` :209 | Admin, Supervisor | products, racks_shelves | MasterRackView |
| `GET /api/stores` | `list_stores()` :229 | (semua login) | warehouses_stores | AccountingOpeningBalanceModal, InventoryRecalculationDialog, MainWindow, RBACDialog, ReportFinancialView, ReportTaxRecapView, StationConfigDialog, StoreProfileDialog |
| `POST /api/stores` | `create_store()` :240 | Admin | warehouses_stores | StoreProfileDialog |
| `GET /api/stores/{store_id}` | `get_store()` :263 | (semua login) | warehouses_stores | — (tidak dipanggil desktop) |
| `PUT /api/stores/{store_id}` | `update_store()` :274 | Admin | warehouses_stores | StoreProfileDialog |
| `DELETE /api/stores/{store_id}` | `delete_store()` :307 | Admin | warehouses_stores | — (tidak dipanggil desktop) |

### `app/routers/sync_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/sync/status` | `api_get_sync_status()` :16 | (semua login) | — | DatabaseConfigDialog |
| `POST /api/sync/mirror-to-sqlite` | `api_trigger_mirror_sync()` :24 | Admin | — | BackupRestoreDialog, DatabaseConfigDialog |
| `POST /api/sync/upload-offline-trxs` | `api_trigger_upload_offline_trxs()` :41 | Admin | — | DatabaseConfigDialog |

### `app/routers/terminal_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/terminals` | `get_all_terminals()` :13 | (semua login) | pos_terminals | StationConfigDialog |
| `GET /api/terminals/{id}` | `get_terminal_detail()` :47 | (semua login) | pos_terminals | — (tidak dipanggil desktop) |
| `POST /api/terminals` | `create_terminal()` :75 | Admin | pos_terminals, warehouses_stores | StationConfigDialog |
| `PUT /api/terminals/{id}` | `update_terminal()` :128 | Admin | pos_terminals, warehouses_stores | StationConfigDialog |
| `DELETE /api/terminals/{id}` | `delete_terminal()` :181 | Admin | pos_terminals | StationConfigDialog |

## 4. Temuan pemeriksaan otomatis

- ✅ **Permission key di menu vs permissions_registry** — Semua permission key yang dipakai menu sudah terdaftar di app/permissions_registry.py.
- ℹ️ **Permission terdaftar tapi tidak dipakai di mana pun** — pos_history — muncul sebagai centang di form Hak Akses, tetapi tidak dicek oleh menu, view, maupun backend. Mencentang/tidak mencentangnya tidak berpengaruh apa pun.
- ✅ **Aksi menu tanpa handler di MainWindow** — Semua 'action' di FEATURE_REGISTRY punya handler (method atau cabang if/elif di MainWindow).
- ⚠️ **Field 'loader' di FEATURE_REGISTRY tidak dipakai** — Field ini hanya disalin ke TAB_DEFINITIONS dan tidak pernah dipanggil. Yang menentukan adalah if/elif di MainWindow.switch_to_tab (pos→load_catalog, shift→refresh_shift_ui, procurement→load_all_data, lainnya→load_data bila ada).
    - `pos`: registry menulis loader `load_pos`, padahal yang dipanggil `switch_to_tab` = `load_catalog` (POSView.load_catalog)
    - `report_stock_card`: ReportStockCardView tidak punya method `load_data()`, jadi tidak ada auto-refresh saat tab dibuka ulang (data hanya dimuat dari __init__ / tombol Refresh)
    - `report_kkso`: ReportKKSOView tidak punya method `load_data()`, jadi tidak ada auto-refresh saat tab dibuka ulang (data hanya dimuat dari __init__ / tombol Refresh)
- ℹ️ **15 endpoint backend tidak dipanggil oleh desktop/api_client.py** — Bukan error. /api/inventory/mobile/opname melayani halaman web mobile (app/templates/mobile_opname.html); sisanya tidak dipakai desktop (cadangan/legacy). Aman diabaikan, atau dihapus bila sudah tidak perlu.
    - GET /api/accounting/accounts → accounting_router.py:1163 list_accounts()
    - POST /api/accounting/accounts → accounting_router.py:1189 create_account()
    - PUT /api/accounting/accounts/{account_id} → accounting_router.py:1229 update_account()
    - GET /api/accounting/journals → accounting_router.py:1260 list_journal_entries()
    - GET /api/accounting/journals/{journal_id} → accounting_router.py:1324 get_journal_entry_detail()
    - POST /api/accounting/journals/manual → accounting_router.py:1339 create_manual_journal_entry()
    - POST /api/accounting/journals/opening-balance → accounting_router.py:1380 create_opening_balance_journal()
    - POST /api/auth/token → auth_router.py:134 login_form()
    - GET /api/auth/me → auth_router.py:138 get_me()
    - GET /api/inventory/movements → inventory_router.py:1086 list_stock_movements()
    - GET /api/inventory/mobile/opname → inventory_router.py:1173 get_mobile_opname_page()
    - GET /api/procurement/suppliers/{supplier_id} → procurement_router.py:152 get_supplier()
    - GET /api/products/units/list → product_router.py:375 list_standard_units()
    - GET /api/products/{product_id} → product_router.py:1129 get_product()
    - GET /api/stores/{store_id} → store_router.py:263 get_store()
- ✅ **Method api_client tanpa endpoint di backend** — Semua 157 method api_client cocok dengan endpoint di app/routers/ (tidak ada 404 karena salah path).
- ℹ️ **Method dialog di MainWindow yang tidak dipanggil siapa pun** — Kemungkinan sisa kode lama (fitur sudah dipindah jadi tab/view sendiri). Aman dihapus setelah dicek.
    - MainWindow._open_kkso_report_dialog() — main_window.py:1377
    - MainWindow._open_stock_card_dialog() — main_window.py:1384
    - MainWindow._open_movement_summary_dialog() — main_window.py:1398

## 5. Checklist menambah form / menu baru

1. **Izin** — tambah entri di `app/permissions_registry.py` (`APP_MODULE_PERMISSIONS`) supaya muncul di form Hak Akses.
2. **Registry** — tambah fitur di `FEATURE_REGISTRY` (`desktop/navigation_registry.py`): `perm`, `tab`, `view{module,class_name}` atau `action`.
3. **Menu** — daftarkan key-nya di `MENU_CASCADES` (menu bar) dan/atau `SIDEBAR_ORDER` + blok `sidebar` (tombol kiri).
4. **View** — buat kelas di `desktop/views/xxx_view.py` (perlu method `load_data()` agar otomatis refresh saat tab dibuka).
5. **api_client** — tambah method di `desktop/api_client.py` (`self.request(METHOD, '/api/...')`).
6. **Router** — tambah endpoint di `app/routers/xxx_router.py` (+ `include_router` di `main.py` bila router baru) dan atur `require_role([...])`.
7. **Model** — bila butuh tabel baru: `app/models.py` + migrasi di `app/database.py::ensure_schema_migrations`.
8. **Verifikasi** — jalankan `pytest tests/test_feature_registry_single_source_of_truth.py` lalu `python tools/generate_routing_map.py` dan cek bagian Temuan.
