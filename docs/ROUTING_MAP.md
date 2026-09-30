# ROUTING_MAP.md — Peta Routing & Mapping Form TOKOKU

> **Dibuat otomatis** oleh `tools/generate_routing_map.py` langsung dari kode. Jangan edit manual — jalankan ulang skripnya setelah mengubah form/endpoint.

**Ringkasan:** 62 fitur menu · 82 kelas form/view · 134 method `api_client` · 136 endpoint di 14 router · 39 model tabel.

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
| 💾 Koneksi Database MySQL <br>`settings_db` | `settings_db` | `views/database_config_dialog.py:200` **DatabaseConfigDialog** | — | 3 |  |
| 📦 Backup & Restore Database <br>`settings_backup_restore` | `settings_db` | `views/backup_restore_dialog.py:298` **BackupRestoreDialog** | OperationLoadingModal | 1 |  |
| 🔐 Hak Akses & Pengguna <br>`settings_rbac` | `settings_rbac` | `views/rbac_dialog.py:515` **RBACDialog** | RolePermissionDialog, UserFormDialog | 11 |  |
| 🏪 Profil Toko <br>`settings_profile` | `settings_profile` | `views/store_profile_dialog.py:26` **StoreProfileDialog** | — | 3 |  |
| 🧾 Tampilan Nota Struk <br>`settings_receipt` | `settings_receipt` | `views/receipt_template_dialog.py:92` **ReceiptTemplateDialog** | — | — |  |
| 🎨 Tema Tabel & Elemen Native <br>`settings_theme` | `settings_profile`, `settings_station` | — | — | — | Sub-menu tema tampilan. |
| ⚙️ Konfigurasi Station POS <br>`settings_station` | `settings_station` | `views/station_config_dialog.py:176` **StationConfigDialog** | — | 5 |  |
| 🤖 Konfigurasi Bot Telegram <br>`settings_telegram` | `settings_telegram` | `views/telegram_config_dialog.py:59` **TelegramConfigDialog** | — | — |  |
| 🔧 Rekalkulasi & Sinkronisasi Saldo Persediaan <br>`inventory_recalculation` | `inventory_recalculation` | `views/recalculation_dialog.py:48` **InventoryRecalculationDialog** | — | 2 |  |
| ⚠️ Reset & Restore Database Toko Baru (Khusus Admin) <br>`settings_database_reset` | `settings_database_reset` | `views/database_reset_dialog.py:40` **DatabaseResetDialog** | — | 1 | Khusus Admin. |

### Operasional

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 🏷️ Cetak Price Tag (Label Rak) <br>`pricetag` | `pricetag_manage` | `views/pricetag_view.py:74` **PriceTagView** | AddPriceTagQueueDialog, DashedGridCell, PriceTagPrintPreviewDialog | 9 |  |
| 📊 Cetak Barcode Produk & Handbook Kasir <br>`barcode_print` | `barcode_print` | `views/barcode_print_view.py:40` **BarcodePrintView** | AddManualBarcodeDialog, BarcodePrintPreviewDialog | 3 |  |
| 📝 Stock Opname Fisik (KKSO / Koreksi Stok) <br>`inventory` | `inventory_opname` | `views/inventory_view.py:47` **InventoryView** | KKSODocumentPreviewDialog, KKSOPhysicalCountDialog, KKSOQRCodeDialog, KKSOReconciliationDialog, KKSOReportDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, StartKKSODialog, StockCardDialog, StockMovementSummaryDialog, InventoryRecalculationDialog | 23 |  |

### Master Data

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 📦 Master Data Produk <br>`master_products` | `master_products` | `views/master_product_view.py:34` **MasterProductView** | — | 9 |  |
| 👥 Master Data Pelanggan <br>`master_customers` | `master_customers` | `views/master_customer_view.py:38` **MasterCustomerView** | DatePickerModal | 5 |  |
| 🏢 Master Data Supplier <br>`master_suppliers` | `master_suppliers` | `views/master_supplier_view.py:32` **MasterSupplierView** | — | 4 |  |
| ⚖️ Master Data Satuan <br>`master_units` | `master_units` | `views/master_unit_view.py:25` **MasterUnitView** | — | 4 |  |
| 📁 Master Data Kategori <br>`master_categories` | `master_categories` | `views/master_category_view.py:25` **MasterCategoryView** | — | 4 |  |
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

### Penjualan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| 🛒 Layar Transaksi Kasir POS [F1] <br>`pos` | `pos` | `views/pos_view.py:423` **POSView** | POSSalesReturnModal, ChangeReturnModal, ProductSearchModal | 8 |  |
| 🔄 Retur Penjualan Kasir [F6] <br>`sales_return` | `pos_return` | `views/pos_sales_return_view.py:54` **POSSalesReturnView** | — | 2 |  |

### Tutup Periode

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
| ⏱️ Buka Shift Kasir Baru <br>`shift_open` | `shift_open`, `shift_close` | — (aksi langsung, tanpa form) | — | — |  |
| 🔒 Tutup Sesi Shift Kasir <br>`shift_close` | `shift_close` | — (aksi langsung, tanpa form) | — | — |  |
| ⏱️ Sesi Shift Kasir (Buka/Tutup & X-Report) <br>`shift` | `shift_open`, `shift_close` | `views/shift_view.py:70` **ShiftView** | ReceiptDialog | 7 |  |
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
| ↩️ Laporan Retur Pembelian ke Supplier <br>`report_purchase_return` | `report_purchase_return` | `views/report_purchase_return_view.py:239` **ReportPurchaseReturnView** | DatePickerModal, PurchaseReturnDetailModal | 2 |  |
| 📑 Laporan Utang Usaha ke Supplier (AP) <br>`report_accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:112` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ap (menu Keuangan). |
| 💳 Laporan Piutang Dagang Konsumen (AR) <br>`report_accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:112` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ar (menu Keuangan). |
| 📦 Laporan Saldo & Posisi Stok Barang <br>`report_stock_inventory` | `inventory_opname`, `report_stock_card` | `views/inventory_view.py:47` **InventoryView** | KKSODocumentPreviewDialog, KKSOPhysicalCountDialog, KKSOQRCodeDialog, KKSOReconciliationDialog, KKSOReportDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, StartKKSODialog, StockCardDialog, StockMovementSummaryDialog, InventoryRecalculationDialog | 23 | Membuka tab inventory (halaman Stok & Inventori). |
| 📋 Kartu Stok Persediaan Barang <br>`report_stock_card` | `report_stock_card` | `views/report_stock_card_view.py:37` **ReportStockCardView** | DatePickerModal | 2 |  |
| 📊 Laporan Rekapitulasi Mutasi Stok <br>`report_movement_summary` | `report_movement_summary` | `views/report_movement_summary_view.py:37` **ReportMovementSummaryView** | DatePickerModal | 2 |  |
| 📑 Laporan Hasil Stock Opname (KKSO) <br>`report_kkso` | `inventory_kkso_report` | `views/report_kkso_view.py:29` **ReportKKSOView** | KKSODocumentPreviewDialog, KKSOReconciliationDialog, KKSORevisionDialog, KKSORevisionHistoryDialog | 5 |  |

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
- Membuka: `AboutDialog`, `ActivationDialog`, `BackupRestoreDialog`, `DatabaseConfigDialog`, `DatabaseResetDialog`, `KKSOReportDialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `LogViewerDialog`, `LoginDialog`, `RBACDialog`, `InventoryRecalculationDialog`, `ReceiptTemplateDialog`, `ShortcutsDialog`, `StationConfigDialog`, `StoreProfileDialog`, `TelegramConfigDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_active_shift()` | `GET /api/shifts/active` | `shift_router.py:64` get_active_shift() | (semua login) | ShiftStatusEnum, shift_logs |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:295` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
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
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:516` get_accounting_summary() | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_ar_view.py`

**ARDetailModal** — Dialog / Modal · baris 46 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Piutang Pelanggan & Histori Setoran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingARView** — Kelas lain · baris 112 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Piutang Dagang (Accounts Receivable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:516` get_accounting_summary() | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_installment_modal.py`

**InstallmentPaymentModal** — Dialog / Modal · baris 51 · turunan dari `tk.Toplevel`
_Modal Dialog Transaksi Pembayaran Cicilan Utang (AP) atau Penerimaan Setoran Piutang (AR)._
- Dibuka dari: `APDetailModal`, `AccountingAPView`, `ARDetailModal`, `AccountingARView`, `AccountingLedgerDetailModal`, `AccountingLedgerView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `pay_accounts_payable_installment()` | `POST /api/accounting/payables/{payable_id}/installments` | `accounting_router.py:281` pay_accounts_payable_installment() | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_payable, payable_installments, shift_logs |
| `pay_accounts_receivable_installment()` | `POST /api/accounting/receivables/{receivable_id}/installments` | `accounting_router.py:436` pay_accounts_receivable_installment() | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, receivable_installments, shift_logs |

### `desktop/views/accounting_shared_view.py`

**AccountingLedgerDetailModal** — Dialog / Modal · baris 48 · turunan dari `tk.Toplevel`
_Base Modal Rincian Utang/Piutang + histori cicilan; teks & kolom dari CONFIG._
- Membuka: `InstallmentPaymentModal`

**AccountingLedgerView** — View (halaman) · baris 188 · turunan dari `tk.Frame`
_Base tampilan Buku Utang/Piutang. Selisih AP-AR ditentukan subclass via CONFIG._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:516` get_accounting_summary() | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable |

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
| `get_all_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:24` list_categories() | (semua login) | categories |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:771` search_products_light() | (semua login) | products |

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
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:439` list_daily_closings() | Admin, Supervisor | daily_closings |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:655` list_monthly_closings() | Admin, Supervisor | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:694` get_monthly_report() | Admin, Supervisor | monthly_closings |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:652` list_shifts() | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:526` get_x_report() | (semua login) | shift_logs, transactions |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:470` get_z_report() | Admin, Supervisor | daily_closings |

### `desktop/views/dashboard_view.py`

**DashboardView** — View (halaman) · baris 25 · turunan dari `tk.Frame`
_Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_dashboard_summary()` | `GET /api/dashboard/summary` | `dashboard_router.py:18` get_dashboard_summary() | Admin, Supervisor | PaymentMethodEnum, PriceTagStatusEnum, ShiftStatusEnum, categories, price_tag_queues, product_stocks, products, shift_logs, transaction_details, transactions |

### `desktop/views/database_config_dialog.py`

**DatabaseConfigDialog** — Dialog / Modal · baris 200 · turunan dari `StandardModal`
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
| `factory_reset_database()` | `POST /api/settings/factory-reset` | `settings_router.py:37` execute_database_factory_reset() | Admin | accounts_payable, accounts_receivable, cash_movements, categories, customers, daily_closings, daily_stock_balances, goods_receipt_details, goods_receipts, monthly_closings, monthly_stock_balances, payable_installments, pos_terminals, price_tag_queues, product_stocks, products, promotions, purchase_order_details, purchase_orders, purchase_request_details, purchase_requests, purchase_return_details, purchase_returns, racks_shelves, receivable_installments, roles, sales_return_details, sales_returns, shift_logs, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, suppliers, transaction_details, transactions, units, users, warehouses_stores |

### `desktop/views/datepicker_modal.py`

**DatePickerModal** — Dialog / Modal · baris 29 · turunan dari `tk.Toplevel`
_Modern, lightweight Tkinter calendar date picker modal._
- Dibuka dari: `AccountingAPView`, `AccountingARView`, `AccountingLedgerView`, `EODView`, `MasterCustomerView`, `MasterPromoView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ReportMovementSummaryView`, `ReportPurchaseBPBView`, `ReportPurchaseReturnView`, `ReportSalesReturnView`, `ReportSalesView`, `ReportStockCardView`

### `desktop/views/eod_view.py`

**EODView** — View (halaman) · baris 36 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Hari Toko (End of Day / EOD / Z-Report)_
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_the_day()` | `POST /api/eod/close-day` | `eod_router.py:67` close_the_day() | Admin, Supervisor | CashMovementEnum, ClosingStatusEnum, ShiftStatusEnum, cash_movements, daily_closings, shift_logs, transactions, warehouses_stores |
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:439` list_daily_closings() | Admin, Supervisor | daily_closings |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:295` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:470` get_z_report() | Admin, Supervisor | daily_closings |

### `desktop/views/eom_view.py`

**EOMView** — View (halaman) · baris 34 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Bulan Toko (Month End / EOM / Tutup Buku Bulanan)_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_month()` | `POST /api/eod/close-month` | `eod_router.py:506` close_the_month() | Admin, Supervisor | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, warehouses_stores |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:655` list_monthly_closings() | Admin, Supervisor | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:694` get_monthly_report() | Admin, Supervisor | monthly_closings |

### `desktop/views/inventory_view.py`

**InventoryView** — View (halaman) · baris 47 · turunan dari `tk.Frame`
- Membuka: `KKSOPhysicalCountDialog`, `KKSOReconciliationDialog`, `KKSOReportDialog`, `StartKKSODialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `InventoryRecalculationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `cancel_stock_opname()` | `POST /api/inventory/opname/{session_id}/cancel` | `inventory_router.py:965` cancel_stock_opname_session() | Admin, Supervisor | OpnameStatusEnum, stock_opname_sessions |
| `get_active_stock_opname()` | `GET /api/inventory/opname/active` | `inventory_router.py:153` get_active_stock_opname_session() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `get_all_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:24` list_categories() | (semua login) | categories |
| `get_low_stock_alerts()` | `GET /api/inventory/low-stock-alerts` | `inventory_router.py:1090` get_low_stock_alerts() | (semua login) | categories, product_stocks, products |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `stock_opname()` | `POST /api/inventory/stock-opname` | `inventory_router.py:984` stock_opname() | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, stock_movements, stock_opname_sessions |

**StartKKSODialog** — Dialog / Modal · baris 582 · turunan dari `StandardModal`
- Dibuka dari: `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `start_stock_opname()` | `POST /api/inventory/opname/start` | `inventory_router.py:32` start_stock_opname_session() | Admin, Supervisor | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions |

**KKSOQRCodeDialog** — Dialog / Modal · baris 709 · turunan dari `StandardModal`
- Dibuka dari: `KKSOPhysicalCountDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_server_network_info()` | `GET /api/inventory/server-info` | `inventory_router.py:1146` get_server_network_info() | (semua login) | — |

**KKSOPhysicalCountDialog** — Dialog / Modal · baris 818 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`
- Membuka: `KKSOQRCodeDialog`, `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `add_stock_opname_item()` | `POST /api/inventory/opname/{session_id}/add-item` | `inventory_router.py:372` add_product_to_stock_opname() | (opsional) | OpnameStatusEnum, product_stocks, products, stock_opname_items, stock_opname_sessions |
| `get_stock_opname_detail()` | `GET /api/inventory/opname/{session_id}` | `inventory_router.py:260` get_stock_opname_detail() | (opsional) | products, stock_opname_items, stock_opname_sessions |
| `lock_stock_opname_draft()` | `POST /api/inventory/opname/{session_id}/lock-draft` | `inventory_router.py:460` lock_stock_opname_to_draft() | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `submit_stock_opname_counts()` | `POST /api/inventory/opname/{session_id}/count` | `inventory_router.py:330` submit_stock_opname_counts() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |

**KKSORevisionDialog** — Dialog / Modal · baris 1475 · turunan dari `StandardModal`
- Dibuka dari: `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `submit_stock_opname_revision()` | `POST /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:492` submit_stock_opname_revision() | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSORevisionHistoryDialog** — Dialog / Modal · baris 1659 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `KKSOReportDialog`, `ReportKKSOView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_revisions()` | `GET /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:588` get_stock_opname_revisions() | (opsional) | stock_opname_revisions |

**KKSOReconciliationDialog** — Dialog / Modal · baris 1782 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`, `KKSOPhysicalCountDialog`, `KKSOReportDialog`, `ReportKKSOView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSORevisionDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `finalize_stock_opname()` | `POST /api/inventory/opname/{session_id}/finalize` | `inventory_router.py:828` finalize_stock_opname_session() | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions, transaction_details, transactions |
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:629` get_stock_opname_reconciliation() | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions |

**KKSODocumentPreviewDialog** — Dialog / Modal · baris 2261 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `KKSOReportDialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `ReportKKSOView`

**KKSOReportDialog** — Dialog / Modal · baris 2416 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`, `InventoryView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:629` get_stock_opname_reconciliation() | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:200` list_stock_opname_sessions() | (opsional) | stock_opname_items, stock_opname_sessions |

**StockCardDialog** — Dialog / Modal · baris 2745 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`, `InventoryView`, `StockMovementSummaryDialog`
- Membuka: `KKSODocumentPreviewDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:1176` get_stock_card() | (opsional) | — |

**StockMovementSummaryDialog** — Dialog / Modal · baris 3128 · turunan dari `tk.Toplevel`
- Dibuka dari: `MainWindow`, `InventoryView`
- Membuka: `KKSODocumentPreviewDialog`, `StockCardDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:1208` get_daily_stock_balances_api() | (opsional) | daily_stock_balances |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:1272` get_monthly_stock_balances_api() | Admin, Supervisor, Cashier, Warehouse | daily_stock_balances, monthly_stock_balances, products |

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
| `create_category()` | `POST /api/products/categories` | `product_router.py:60` create_category() | Admin, Supervisor | categories |
| `delete_category()` | `DELETE /api/products/categories/{cat_id}` | `product_router.py:102` delete_category() | Admin | categories |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:24` list_categories() | (semua login) | categories |
| `update_category()` | `PUT /api/products/categories/{cat_id}` | `product_router.py:76` update_category() | Admin, Supervisor | categories |

### `desktop/views/master_customer_view.py`

**MasterCustomerView** — View (halaman) · baris 38 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `adjust_customer_points()` | `POST /api/customers/{customer_id}/adjust-points` | `customer_router.py:355` adjust_customer_points() | Admin, Supervisor | customers |
| `create_customer()` | `POST /api/customers` | `customer_router.py:172` create_customer() | Admin, Supervisor, Cashier | CustomerTierEnum, customers |
| `delete_customer()` | `DELETE /api/customers/{customer_id}` | `customer_router.py:338` delete_customer() | Admin | customers |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `update_customer()` | `PUT /api/customers/{customer_id}` | `customer_router.py:251` update_customer() | Admin, Supervisor | CustomerTierEnum, customers |

### `desktop/views/master_product_view.py`

**MasterProductView** — View (halaman) · baris 34 · turunan dari `tk.Frame`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `bulk_import_products()` | `POST /api/products/bulk-import` | `product_router.py:1451` bulk_import_products() | Admin, Supervisor | MovementTypeEnum, categories, product_stocks, products, stock_movements, units |
| `create_product()` | `POST /api/products` | `product_router.py:1222` create_product() | Admin, Supervisor | MovementTypeEnum, product_stocks, products, stock_movements, units |
| `delete_product()` | `DELETE /api/products/{product_id}` | `product_router.py:1435` delete_product() | Admin | products |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:24` list_categories() | (semua login) | categories |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `get_units()` | `GET /api/products/units` | `product_router.py:118` list_units() | (semua login) | units |
| `update_product()` | `PUT /api/products/{product_id}` | `product_router.py:1342` update_product() | Admin, Supervisor | PriceTagStatusEnum, price_tag_queues, products, units |

### `desktop/views/master_promo_view.py`

**MasterPromoView** — View (halaman) · baris 27 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_promotion()` | `POST /api/products/promotions` | `product_router.py:582` create_promotion() | Admin, Supervisor | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions |
| `delete_promotion()` | `DELETE /api/products/promotions/{promo_id}` | `product_router.py:752` delete_promotion() | Admin, Supervisor | promotions |
| `get_all_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:24` list_categories() | (semua login) | categories |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:372` list_promotions() | (semua login) | products, promotions |
| `simulate_promotion()` | `POST /api/products/promotions/simulate` | `product_router.py:448` simulate_promotion() | (semua login) | products |
| `update_promotion()` | `PUT /api/products/promotions/{promo_id}` | `product_router.py:680` update_promotion() | Admin, Supervisor | PromotionTypeEnum, promotions |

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
| `create_supplier()` | `POST /api/procurement/suppliers` | `procurement_router.py:189` create_supplier() | Admin, Supervisor, Warehouse | suppliers |
| `delete_supplier()` | `DELETE /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:274` delete_supplier() | Admin | POStatusEnum, purchase_orders, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `update_supplier()` | `PUT /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:228` update_supplier() | Admin, Supervisor | suppliers |

### `desktop/views/master_unit_view.py`

**MasterUnitView** — View (halaman) · baris 25 · turunan dari `tk.Frame`
_⚡ Modul Master Data Satuan Produk:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_unit()` | `POST /api/products/units` | `product_router.py:159` create_unit() | Admin, Supervisor | units |
| `delete_unit()` | `DELETE /api/products/units/{unit_id}` | `product_router.py:227` delete_unit() | Admin | units |
| `get_units()` | `GET /api/products/units` | `product_router.py:118` list_units() | (semua login) | units |
| `update_unit()` | `PUT /api/products/units/{unit_id}` | `product_router.py:194` update_unit() | Admin, Supervisor | units |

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
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:1453` get_transaction_receipt() | Admin, Supervisor, Cashier | transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:1499` pos_sales_return() | Admin, Supervisor, Cashier | MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions |

### `desktop/views/pos_sales_return_view.py`

**POSSalesReturnView** — View (halaman) · baris 54 · turunan dari `tk.Frame`
_⚡ Halaman Terbuka (Embedded View): Retur Penjualan Konsumen (Sales Return)._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:1453` get_transaction_receipt() | Admin, Supervisor, Cashier | transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:1499` pos_sales_return() | Admin, Supervisor, Cashier | MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions |

### `desktop/views/pos_view.py`

**ProductSearchModal** — Dialog / Modal · baris 43 · turunan dari `tk.Toplevel`
_Modal Dialog Pencarian Produk & Katalog Luas & Lebar (Tombol Cepat [F1])._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |

**ChangeReturnModal** — Dialog / Modal · baris 283 · turunan dari `tk.Toplevel`
_Modal Khusus Uang Kembalian Kasir (Font Besar & Tebal Hitam)._
- Dibuka dari: `POSView`

**POSView** — View (halaman) · baris 423 · turunan dari `tk.Frame`
_Tampilan Layar POS Utama Terpadu (Inspirasi Standar Ritel Nasional / Indomaret):_
- Membuka: `POSSalesReturnModal`, `ChangeReturnModal`, `ProductSearchModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `checkout()` | `POST /api/pos/checkout` | `pos_router.py:377` pos_checkout() | (semua login) | DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, product_stocks, shift_logs, stock_movements, transaction_details, transactions |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:372` list_promotions() | (semua login) | products, promotions |
| `preview_checkout()` | `POST /api/pos/checkout/preview` | `pos_router.py:326` pos_checkout_preview() | (semua login) | — |
| `scan_product()` | `GET /api/pos/scan` | `pos_router.py:74` scan_product() | Admin, Supervisor, Cashier | product_stocks, products |

### `desktop/views/pricetag_view.py`

**DashedGridCell** — Kelas lain · baris 40 · turunan dari `tk.Canvas`
_Sel Grid Lembar Kertas A4 dengan garis batas putus-putus (dashed grid line)_
- Dibuka dari: `PriceTagPrintPreviewDialog`, `PriceTagView`

**PriceTagView** — View (halaman) · baris 74 · turunan dari `tk.Frame`
_Modul Cetak Price Tag (Label Harga Rak Barang Minimarket & Supermarket)_
- Membuka: `AddPriceTagQueueDialog`, `DashedGridCell`, `PriceTagPrintPreviewDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `clear_completed_price_tags()` | `DELETE /api/products/price-tags/clear-completed` | `product_router.py:355` clear_completed_price_tags() | Admin, Supervisor, Warehouse | PriceTagStatusEnum, price_tag_queues |
| `delete_price_tag_queue()` | `DELETE /api/products/price-tags/queue/{queue_id}` | `product_router.py:343` delete_price_tag_queue() | Admin, Supervisor, Warehouse | price_tag_queues |
| `get_all_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_price_tag_queue()` | `GET /api/products/price-tags/queue` | `product_router.py:244` get_price_tag_queue() | Admin, Supervisor, Warehouse, Cashier | price_tag_queues, products |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:372` list_promotions() | (semua login) | products, promotions |
| `mark_price_tags_printed()` | `POST /api/products/price-tags/mark-printed` | `product_router.py:322` mark_price_tags_printed() | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues |

**PriceTagPrintPreviewDialog** — Dialog / Modal · baris 1386 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Preview Cetak Price Tag._
- Dibuka dari: `PriceTagView`
- Membuka: `DashedGridCell`

**AddPriceTagQueueDialog** — Dialog / Modal · baris 1887 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Tambah Produk Manual ke Antrean Cetak Price Tag._
- Dibuka dari: `PriceTagView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `add_to_price_tag_queue()` | `POST /api/products/price-tags/queue` | `product_router.py:297` add_to_price_tag_queue() | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues, products |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:771` search_products_light() | (semua login) | products |

### `desktop/views/procurement_gr_view.py`

**ProcurementGRView** — View (halaman) · baris 35 · turunan dari `tk.Frame`
_Halaman Terpisah: Penerimaan Barang Supplier (BPB / LPB)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_goods_receipt()` | `POST /api/procurement/receipts` | `procurement_router.py:828` create_goods_receipt() | Admin, Supervisor, Warehouse | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, stock_movements |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:718` list_goods_receipts() | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:534` list_purchase_orders() | Admin, Supervisor, Warehouse | purchase_order_details, purchase_orders, suppliers, users |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:17` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_po_view.py`

**ProcurementPOView** — View (halaman) · baris 35 · turunan dari `tk.Frame`
_View Manajemen Purchase Order (PO) Supplier dengan Filter, Pagination, & Quick Actions._
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_purchase_order()` | `POST /api/procurement/orders` | `procurement_router.py:623` create_purchase_order() | Admin, Supervisor, Warehouse | POStatusEnum, PRStatusEnum, PaymentTermEnum, purchase_order_details, purchase_orders, purchase_requests, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:534` list_purchase_orders() | Admin, Supervisor, Warehouse | purchase_order_details, purchase_orders, suppliers, users |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:300` list_purchase_requests() | Admin, Supervisor, Warehouse | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_pr_view.py`

**ProcurementPRView** — View (halaman) · baris 32 · turunan dari `tk.Frame`
_Halaman Terpisah: Pengajuan Permintaan Pembelian (Purchase Request / PR)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `approve_purchase_request()` | `PUT /api/procurement/requests/{request_id}/approve` | `procurement_router.py:455` approve_purchase_request() | Admin, Supervisor | PRStatusEnum, purchase_request_details, purchase_requests |
| `create_purchase_request()` | `POST /api/procurement/requests` | `procurement_router.py:398` create_purchase_request() | Admin, Supervisor, Warehouse, Cashier | PRStatusEnum, products, purchase_request_details, purchase_requests |
| `get_all_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:300` list_purchase_requests() | Admin, Supervisor, Warehouse | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_return_view.py`

**ProcurementReturnView** — View (halaman) · baris 32 · turunan dari `tk.Frame`
_Halaman Terpisah: Retur Pembelian ke Supplier (Purchase Return)_
- Dibuka dari: `ProcurementView`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_purchase_return()` | `POST /api/procurement/returns` | `procurement_router.py:1163` create_purchase_return() | Admin, Supervisor, Warehouse | MovementTypeEnum, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, stock_movements |
| `get_all_products()` | `GET /api/products` | `product_router.py:809` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:718` list_goods_receipts() | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1042` list_purchase_returns() | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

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
| `recalculate_inventory()` | `POST /api/inventory/recalculate` | `inventory_router.py:1423` recalculate_inventory() | Admin, Supervisor | — |

### `desktop/views/receipt_dialog.py`

**ReceiptDialog** — Dialog / Modal · baris 16 · turunan dari `StandardModal`
- Dibuka dari: `ClosingArchiveView`, `EODView`, `EOMView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`, `ShiftView`

### `desktop/views/receipt_template_dialog.py`

**ReceiptTemplateDialog** — Dialog / Modal · baris 92 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog CRUD Template & Tampilan Nota Kasir Thermal (58mm & 80mm)_
- Dibuka dari: `MainWindow`

### `desktop/views/report_kkso_view.py`

**ReportKKSOView** — View (halaman) · baris 29 · turunan dari `tk.Frame`
_📑 View Laporan Hasil Stock Opname (KKSO)_
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:629` get_stock_opname_reconciliation() | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:200` list_stock_opname_sessions() | (opsional) | stock_opname_items, stock_opname_sessions |

### `desktop/views/report_movement_summary_view.py`

**ReportMovementSummaryView** — View (halaman) · baris 37 · turunan dari `tk.Frame`
_📊 View Laporan Rekapitulasi Mutasi Stok Barang (Stock Movement Summary Report)_
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:1208` get_daily_stock_balances_api() | (opsional) | daily_stock_balances |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:1272` get_monthly_stock_balances_api() | Admin, Supervisor, Cashier, Warehouse | daily_stock_balances, monthly_stock_balances, products |

### `desktop/views/report_purchase_bpb_view.py`

**BPBDetailModal** — Dialog / Modal · baris 40 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen BPB / LPB (Read-Only)_
- Dibuka dari: `ReportPurchaseBPBView`

**ReportPurchaseBPBView** — View (halaman) · baris 413 · turunan dari `tk.Frame`
_Halaman Laporan Pembelian & Penerimaan Barang (BPB / LPB)_
- Membuka: `DatePickerModal`, `BPBDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:718` list_goods_receipts() | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_purchase_return_view.py`

**PurchaseReturnDetailModal** — Dialog / Modal · baris 39 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen Retur Pembelian ke Supplier (Read-Only)._
- Dibuka dari: `ReportPurchaseReturnView`

**ReportPurchaseReturnView** — View (halaman) · baris 239 · turunan dari `tk.Frame`
_📊 View Laporan Retur Pembelian ke Supplier (Purchase Return Report)_
- Membuka: `DatePickerModal`, `PurchaseReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1042` list_purchase_returns() | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1042` list_purchase_returns() | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:33` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_sales_return_view.py`

**SalesReturnDetailModal** — Dialog / Modal · baris 39 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Pengembalian Barang Retur Penjualan (Read-Only)._
- Dibuka dari: `ReportSalesReturnView`

**ReportSalesReturnView** — View (halaman) · baris 185 · turunan dari `tk.Frame`
_📊 View Laporan Retur Penjualan Konsumen (Sales Return Report)_
- Membuka: `DatePickerModal`, `SalesReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:1693` list_sales_returns() | Admin, Supervisor, Cashier | products, sales_return_details, sales_returns, transactions, users |
| `get_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:1693` list_sales_returns() | Admin, Supervisor, Cashier | products, sales_return_details, sales_returns, transactions, users |

### `desktop/views/report_sales_view.py`

**SalesDetailModal** — Dialog / Modal · baris 44 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen Struk Transaksi Penjualan (Read-Only)_
- Dibuka dari: `ReportSalesView`

**ReportSalesView** — View (halaman) · baris 393 · turunan dari `ctk.CTkFrame`
_Halaman Laporan Penjualan & Transaksi Kasir Toko_
- Membuka: `DatePickerModal`, `SalesDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:1104` get_sales_by_items_summary() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:711` list_transactions() | Admin, Supervisor, Cashier | customers, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:970` list_transaction_details() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:24` list_categories() | (semua login) | categories |
| `get_customers()` | `GET /api/customers` | `customer_router.py:53` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:1104` get_sales_by_items_summary() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:1453` get_transaction_receipt() | Admin, Supervisor, Cashier | transaction_details, transactions |
| `get_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:711` list_transactions() | Admin, Supervisor, Cashier | customers, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:970` list_transaction_details() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_summary()` | `GET /api/pos/transactions/summary` | `pos_router.py:838` get_transactions_summary() | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:652` list_shifts() | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs |

### `desktop/views/report_stock_card_view.py`

**ReportStockCardView** — View (halaman) · baris 37 · turunan dari `tk.Frame`
_📋 View Laporan Kartu Stok Persediaan Barang (Inventory Stock Card Report)_
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:1176` get_stock_card() | (opsional) | — |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:771` search_products_light() | (semua login) | products |

### `desktop/views/shift_view.py`

**ShiftView** — View (halaman) · baris 70 · turunan dari `tk.Frame`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_shift()` | `POST /api/shifts/close` | `shift_router.py:401` close_shift() | (semua login) | ShiftStatusEnum, shift_logs, transactions, users |
| `get_shift_cash_movements()` | `GET /api/shifts/{shift_id}/cash-movements` | `shift_router.py:325` get_shift_cash_movements() | (semua login) | cash_movements, shift_logs |
| `get_shift_detail()` | `GET /api/shifts/{shift_id}` | `shift_router.py:580` get_shift_detail() | (semua login) | ShiftStatusEnum, shift_logs, transactions |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:652` list_shifts() | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs |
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
| `GET /api/accounting/payables` | `list_accounts_payable()` :201 | Admin, Supervisor | accounts_payable, suppliers | — (tidak dipanggil desktop) |
| `GET /api/accounting/payables/{payable_id}` | `get_payable_detail()` :263 | Admin, Supervisor | accounts_payable | — (tidak dipanggil desktop) |
| `POST /api/accounting/payables/{payable_id}/installments` | `pay_accounts_payable_installment()` :281 | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_payable, payable_installments, shift_logs | InstallmentPaymentModal |
| `GET /api/accounting/receivables` | `list_accounts_receivable()` :357 | Admin, Supervisor | accounts_receivable | — (tidak dipanggil desktop) |
| `GET /api/accounting/receivables/{receivable_id}` | `get_receivable_detail()` :418 | Admin, Supervisor | accounts_receivable | — (tidak dipanggil desktop) |
| `POST /api/accounting/receivables/{receivable_id}/installments` | `pay_accounts_receivable_installment()` :436 | Admin, Supervisor | DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, receivable_installments, shift_logs | InstallmentPaymentModal |
| `GET /api/accounting/summary` | `get_accounting_summary()` :516 | Admin, Supervisor | DebtStatusEnum, accounts_payable, accounts_receivable | AccountingAPView, AccountingARView, AccountingLedgerView |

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

### `app/routers/dashboard_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/dashboard/summary` | `get_dashboard_summary()` :18 | Admin, Supervisor | PaymentMethodEnum, PriceTagStatusEnum, ShiftStatusEnum, categories, price_tag_queues, product_stocks, products, shift_logs, transaction_details, transactions | DashboardView |

### `app/routers/eod_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/eod/close-day` | `close_the_day()` :67 | Admin, Supervisor | CashMovementEnum, ClosingStatusEnum, ShiftStatusEnum, cash_movements, daily_closings, shift_logs, transactions, warehouses_stores | EODView |
| `GET /api/eod/pending-status` | `get_pending_eod_status()` :295 | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions | EODView, MainWindow |
| `GET /api/eod/pending-dates` | `get_pending_eod_dates()` :427 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/eod/history` | `list_daily_closings()` :439 | Admin, Supervisor | daily_closings | ClosingArchiveView, EODView |
| `GET /api/eod/{closing_no}` | `get_z_report()` :470 | Admin, Supervisor | daily_closings | ClosingArchiveView, EODView |
| `POST /api/eod/close-month` | `close_the_month()` :506 | Admin, Supervisor | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, warehouses_stores | EOMView |
| `GET /api/eod/monthly/history` | `list_monthly_closings()` :655 | Admin, Supervisor | monthly_closings | ClosingArchiveView, EOMView |
| `GET /api/eod/monthly-report/{closing_no}` | `get_monthly_report()` :694 | Admin, Supervisor | monthly_closings | ClosingArchiveView, EOMView |

### `app/routers/inventory_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/inventory/opname/start` | `start_stock_opname_session()` :32 | Admin, Supervisor | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions | StartKKSODialog |
| `GET /api/inventory/opname/active` | `get_active_stock_opname_session()` :153 | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | InventoryView |
| `GET /api/inventory/opname/sessions` | `list_stock_opname_sessions()` :200 | (opsional) | stock_opname_items, stock_opname_sessions | KKSOReportDialog, ReportKKSOView |
| `GET /api/inventory/opname/{session_id}` | `get_stock_opname_detail()` :260 | (opsional) | products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/count` | `submit_stock_opname_counts()` :330 | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/add-item` | `add_product_to_stock_opname()` :372 | (opsional) | OpnameStatusEnum, product_stocks, products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/lock-draft` | `lock_stock_opname_to_draft()` :460 | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/revisions` | `submit_stock_opname_revision()` :492 | Admin, Supervisor | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSORevisionDialog |
| `GET /api/inventory/opname/{session_id}/revisions` | `get_stock_opname_revisions()` :588 | (opsional) | stock_opname_revisions | KKSORevisionHistoryDialog |
| `GET /api/inventory/opname/{session_id}/reconciliation` | `get_stock_opname_reconciliation()` :629 | (opsional) | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, transaction_details, transactions | KKSOReconciliationDialog, KKSOReportDialog, ReportKKSOView |
| `POST /api/inventory/opname/{session_id}/finalize` | `finalize_stock_opname_session()` :828 | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions, transaction_details, transactions | KKSOReconciliationDialog |
| `POST /api/inventory/opname/{session_id}/cancel` | `cancel_stock_opname_session()` :965 | Admin, Supervisor | OpnameStatusEnum, stock_opname_sessions | InventoryView |
| `POST /api/inventory/stock-opname` | `stock_opname()` :984 | Admin, Supervisor | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, stock_movements, stock_opname_sessions | InventoryView |
| `GET /api/inventory/movements` | `list_stock_movements()` :1051 | (semua login) | stock_movements | — (tidak dipanggil desktop) |
| `GET /api/inventory/low-stock-alerts` | `get_low_stock_alerts()` :1090 | (semua login) | categories, product_stocks, products | InventoryView |
| `GET /api/inventory/mobile/opname` | `get_mobile_opname_page()` :1138 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/inventory/server-info` | `get_server_network_info()` :1146 | (semua login) | — | KKSOQRCodeDialog |
| `GET /api/inventory/stock-card` | `get_stock_card()` :1176 | (opsional) | — | ReportStockCardView, StockCardDialog |
| `GET /api/inventory/daily-balances` | `get_daily_stock_balances_api()` :1208 | (opsional) | daily_stock_balances | ReportMovementSummaryView, StockMovementSummaryDialog |
| `GET /api/inventory/monthly-balances` | `get_monthly_stock_balances_api()` :1272 | Admin, Supervisor, Cashier, Warehouse | daily_stock_balances, monthly_stock_balances, products | ReportMovementSummaryView, StockMovementSummaryDialog |
| `POST /api/inventory/recalculate` | `recalculate_inventory()` :1423 | Admin, Supervisor | — | InventoryRecalculationDialog |

### `app/routers/pos_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/pos/scan` | `scan_product()` :74 | Admin, Supervisor, Cashier | product_stocks, products | POSView |
| `POST /api/pos/checkout/preview` | `pos_checkout_preview()` :326 | (semua login) | — | POSView |
| `POST /api/pos/checkout` | `pos_checkout()` :377 | (semua login) | DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, product_stocks, shift_logs, stock_movements, transaction_details, transactions | POSView |
| `GET /api/pos/transactions` | `list_transactions()` :711 | Admin, Supervisor, Cashier | customers, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/summary` | `get_transactions_summary()` :838 | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/details` | `list_transaction_details()` :970 | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/items-summary` | `get_sales_by_items_summary()` :1104 | Admin, Supervisor, Cashier | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/{transaction_no}` | `get_transaction_receipt()` :1453 | Admin, Supervisor, Cashier | transaction_details, transactions | POSSalesReturnModal, POSSalesReturnView, ReportSalesView |
| `POST /api/pos/return` | `pos_sales_return()` :1499 | Admin, Supervisor, Cashier | MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions | POSSalesReturnModal, POSSalesReturnView |
| `GET /api/pos/returns` | `list_sales_returns()` :1693 | Admin, Supervisor, Cashier | products, sales_return_details, sales_returns, transactions, users | ReportSalesReturnView |

### `app/routers/procurement_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/procurement/suppliers` | `list_suppliers()` :33 | (semua login) | POStatusEnum, products, purchase_orders, suppliers | MasterProductView, MasterSupplierView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReportPurchaseBPBView, ReportPurchaseReturnView |
| `GET /api/procurement/suppliers/{supplier_id}` | `get_supplier()` :149 | (semua login) | POStatusEnum, products, purchase_orders, suppliers | — (tidak dipanggil desktop) |
| `POST /api/procurement/suppliers` | `create_supplier()` :189 | Admin, Supervisor, Warehouse | suppliers | MasterSupplierView |
| `PUT /api/procurement/suppliers/{supplier_id}` | `update_supplier()` :228 | Admin, Supervisor | suppliers | MasterSupplierView |
| `DELETE /api/procurement/suppliers/{supplier_id}` | `delete_supplier()` :274 | Admin | POStatusEnum, purchase_orders, suppliers | MasterSupplierView |
| `GET /api/procurement/requests` | `list_purchase_requests()` :300 | Admin, Supervisor, Warehouse | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users | ProcurementPOView, ProcurementPRView |
| `POST /api/procurement/requests` | `create_purchase_request()` :398 | Admin, Supervisor, Warehouse, Cashier | PRStatusEnum, products, purchase_request_details, purchase_requests | ProcurementPRView |
| `PUT /api/procurement/requests/{request_id}/approve` | `approve_purchase_request()` :455 | Admin, Supervisor | PRStatusEnum, purchase_request_details, purchase_requests | ProcurementPRView |
| `GET /api/procurement/orders` | `list_purchase_orders()` :534 | Admin, Supervisor, Warehouse | purchase_order_details, purchase_orders, suppliers, users | ProcurementGRView, ProcurementPOView |
| `POST /api/procurement/orders` | `create_purchase_order()` :623 | Admin, Supervisor, Warehouse | POStatusEnum, PRStatusEnum, PaymentTermEnum, purchase_order_details, purchase_orders, purchase_requests, suppliers | ProcurementPOView |
| `GET /api/procurement/receipts` | `list_goods_receipts()` :718 | Admin, Supervisor, Warehouse | goods_receipt_details, goods_receipts, purchase_orders, suppliers | ProcurementGRView, ProcurementReturnView, ReportPurchaseBPBView |
| `POST /api/procurement/receipts` | `create_goods_receipt()` :828 | Admin, Supervisor, Warehouse | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, stock_movements | ProcurementGRView |
| `GET /api/procurement/returns` | `list_purchase_returns()` :1042 | Admin, Supervisor, Warehouse | purchase_return_details, purchase_returns, suppliers, users | ProcurementReturnView, ReportPurchaseReturnView |
| `POST /api/procurement/returns` | `create_purchase_return()` :1163 | Admin, Supervisor, Warehouse | MovementTypeEnum, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, stock_movements | ProcurementReturnView |

### `app/routers/product_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/products/categories` | `list_categories()` :24 | (semua login) | categories | AddManualBarcodeDialog, InventoryView, MasterCategoryView, MasterProductView, MasterPromoView, ReportSalesView |
| `POST /api/products/categories` | `create_category()` :60 | Admin, Supervisor | categories | MasterCategoryView |
| `PUT /api/products/categories/{cat_id}` | `update_category()` :76 | Admin, Supervisor | categories | MasterCategoryView |
| `DELETE /api/products/categories/{cat_id}` | `delete_category()` :102 | Admin | categories | MasterCategoryView |
| `GET /api/products/units` | `list_units()` :118 | (semua login) | units | MasterProductView, MasterUnitView |
| `POST /api/products/units` | `create_unit()` :159 | Admin, Supervisor | units | MasterUnitView |
| `PUT /api/products/units/{unit_id}` | `update_unit()` :194 | Admin, Supervisor | units | MasterUnitView |
| `DELETE /api/products/units/{unit_id}` | `delete_unit()` :227 | Admin | units | MasterUnitView |
| `GET /api/products/price-tags/queue` | `get_price_tag_queue()` :244 | Admin, Supervisor, Warehouse, Cashier | price_tag_queues, products | PriceTagView |
| `POST /api/products/price-tags/queue` | `add_to_price_tag_queue()` :297 | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues, products | AddPriceTagQueueDialog |
| `POST /api/products/price-tags/mark-printed` | `mark_price_tags_printed()` :322 | Admin, Supervisor, Warehouse, Cashier | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `DELETE /api/products/price-tags/queue/{queue_id}` | `delete_price_tag_queue()` :343 | Admin, Supervisor, Warehouse | price_tag_queues | PriceTagView |
| `DELETE /api/products/price-tags/clear-completed` | `clear_completed_price_tags()` :355 | Admin, Supervisor, Warehouse | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `GET /api/products/units/list` | `list_standard_units()` :368 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/products/promotions/list` | `list_promotions()` :372 | (semua login) | products, promotions | MasterPromoView, POSView, PriceTagView |
| `POST /api/products/promotions/simulate` | `simulate_promotion()` :448 | (semua login) | products | MasterPromoView |
| `POST /api/products/promotions` | `create_promotion()` :582 | Admin, Supervisor | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions | MasterPromoView |
| `PUT /api/products/promotions/{promo_id}` | `update_promotion()` :680 | Admin, Supervisor | PromotionTypeEnum, promotions | MasterPromoView |
| `DELETE /api/products/promotions/{promo_id}` | `delete_promotion()` :752 | Admin, Supervisor | promotions | MasterPromoView |
| `GET /api/products/search` | `search_products_light()` :771 | (semua login) | products | AddManualBarcodeDialog, AddPriceTagQueueDialog, ReportStockCardView |
| `GET /api/products` | `list_products()` :809 | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units | AddManualBarcodeDialog, InventoryView, MainWindow, MasterProductView, MasterPromoView, POSView, PriceTagView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ProductSearchModal |
| `GET /api/products/{product_id}` | `get_product()` :1110 | (semua login) | product_stocks, products, transaction_details, transactions | — (tidak dipanggil desktop) |
| `POST /api/products` | `create_product()` :1222 | Admin, Supervisor | MovementTypeEnum, product_stocks, products, stock_movements, units | MasterProductView |
| `PUT /api/products/{product_id}` | `update_product()` :1342 | Admin, Supervisor | PriceTagStatusEnum, price_tag_queues, products, units | MasterProductView |
| `DELETE /api/products/{product_id}` | `delete_product()` :1435 | Admin | products | MasterProductView |
| `POST /api/products/bulk-import` | `bulk_import_products()` :1451 | Admin, Supervisor | MovementTypeEnum, categories, product_stocks, products, stock_movements, units | MasterProductView |

### `app/routers/settings_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/settings/factory-reset` | `execute_database_factory_reset()` :37 | Admin | accounts_payable, accounts_receivable, cash_movements, categories, customers, daily_closings, daily_stock_balances, goods_receipt_details, goods_receipts, monthly_closings, monthly_stock_balances, payable_installments, pos_terminals, price_tag_queues, product_stocks, products, promotions, purchase_order_details, purchase_orders, purchase_request_details, purchase_requests, purchase_return_details, purchase_returns, racks_shelves, receivable_installments, roles, sales_return_details, sales_returns, shift_logs, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, suppliers, transaction_details, transactions, units, users, warehouses_stores | DatabaseResetDialog |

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
| `GET /api/shifts/{shift_id}` | `get_shift_detail()` :580 | (semua login) | ShiftStatusEnum, shift_logs, transactions | ShiftView |
| `GET /api/shifts` | `list_shifts()` :652 | Admin, Supervisor, Cashier | ShiftStatusEnum, shift_logs | ClosingArchiveView, ReportSalesView, ShiftView |

### `app/routers/store_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/stores/racks` | `list_racks()` :17 | (semua login) | product_stocks, products, racks_shelves | InventoryView, MasterProductView, MasterRackView, ProcurementGRView |
| `GET /api/stores/racks/{rack_id}/planogram` | `get_rack_planogram()` :102 | (semua login) | product_stocks, products, racks_shelves | MasterRackView |
| `POST /api/stores/racks` | `create_rack()` :180 | Admin, Supervisor | racks_shelves, warehouses_stores | MasterRackView |
| `DELETE /api/stores/racks/{rack_id}` | `delete_rack()` :209 | Admin, Supervisor | products, racks_shelves | MasterRackView |
| `GET /api/stores` | `list_stores()` :229 | (semua login) | warehouses_stores | InventoryRecalculationDialog, MainWindow, RBACDialog, StationConfigDialog, StoreProfileDialog |
| `POST /api/stores` | `create_store()` :240 | Admin | warehouses_stores | StoreProfileDialog |
| `GET /api/stores/{store_id}` | `get_store()` :263 | (semua login) | warehouses_stores | — (tidak dipanggil desktop) |
| `PUT /api/stores/{store_id}` | `update_store()` :274 | Admin | warehouses_stores | StoreProfileDialog |
| `DELETE /api/stores/{store_id}` | `delete_store()` :307 | Admin | warehouses_stores | — (tidak dipanggil desktop) |

### `app/routers/sync_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/sync/status` | `api_get_sync_status()` :16 | (semua login) | — | DatabaseConfigDialog |
| `POST /api/sync/mirror-to-sqlite` | `api_trigger_mirror_sync()` :24 | Admin | — | DatabaseConfigDialog |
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
- ℹ️ **8 endpoint backend tidak dipanggil oleh desktop/api_client.py** — Bukan error. /api/inventory/mobile/opname melayani halaman web mobile (app/templates/mobile_opname.html); sisanya tidak dipakai desktop (cadangan/legacy). Aman diabaikan, atau dihapus bila sudah tidak perlu.
    - POST /api/auth/token → auth_router.py:134 login_form()
    - GET /api/auth/me → auth_router.py:138 get_me()
    - GET /api/inventory/movements → inventory_router.py:1051 list_stock_movements()
    - GET /api/inventory/mobile/opname → inventory_router.py:1138 get_mobile_opname_page()
    - GET /api/procurement/suppliers/{supplier_id} → procurement_router.py:149 get_supplier()
    - GET /api/products/units/list → product_router.py:368 list_standard_units()
    - GET /api/products/{product_id} → product_router.py:1110 get_product()
    - GET /api/stores/{store_id} → store_router.py:263 get_store()
- ✅ **Method api_client tanpa endpoint di backend** — Semua 134 method api_client cocok dengan endpoint di app/routers/ (tidak ada 404 karena salah path).
- ℹ️ **Method dialog di MainWindow yang tidak dipanggil siapa pun** — Kemungkinan sisa kode lama (fitur sudah dipindah jadi tab/view sendiri). Aman dihapus setelah dicek.
    - MainWindow._open_kkso_report_dialog() — main_window.py:1325
    - MainWindow._open_stock_card_dialog() — main_window.py:1332
    - MainWindow._open_movement_summary_dialog() — main_window.py:1346

## 5. Checklist menambah form / menu baru

1. **Izin** — tambah entri di `app/permissions_registry.py` (`APP_MODULE_PERMISSIONS`) supaya muncul di form Hak Akses.
2. **Registry** — tambah fitur di `FEATURE_REGISTRY` (`desktop/navigation_registry.py`): `perm`, `tab`, `view{module,class_name}` atau `action`.
3. **Menu** — daftarkan key-nya di `MENU_CASCADES` (menu bar) dan/atau `SIDEBAR_ORDER` + blok `sidebar` (tombol kiri).
4. **View** — buat kelas di `desktop/views/xxx_view.py` (perlu method `load_data()` agar otomatis refresh saat tab dibuka).
5. **api_client** — tambah method di `desktop/api_client.py` (`self.request(METHOD, '/api/...')`).
6. **Router** — tambah endpoint di `app/routers/xxx_router.py` (+ `include_router` di `main.py` bila router baru) dan atur `require_role([...])`.
7. **Model** — bila butuh tabel baru: `app/models.py` + migrasi di `app/database.py::ensure_schema_migrations`.
8. **Verifikasi** — jalankan `pytest tests/test_feature_registry_single_source_of_truth.py` lalu `python tools/generate_routing_map.py` dan cek bagian Temuan.
