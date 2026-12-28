# ROUTING_MAP.md — Peta Routing & Mapping Form TOKOKU

> **Dibuat otomatis** oleh `tools/generate_routing_map.py` langsung dari kode. Jangan edit manual — jalankan ulang skripnya setelah mengubah form/endpoint.

**Ringkasan:** 73 fitur menu · 129 kelas form/view · 248 method `api_client` · 255 endpoint di 17 router · 62 model tabel.

## 0. Alur satu klik

```
Menu / Quick Action   desktop/navigation_registry.py   FEATURE_REGISTRY  (judul, izin, target)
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
   │  require_permission(...) → cek izin granular RBAC
   ▼
Model / Tabel         app/models.py                    class Xxx(Base): __tablename__ = '...'
```

**Sinkronisasi Hak Akses (RBAC Granular Terpadu):**

1. *Desktop* memakai **permission key** (`perm` di `FEATURE_REGISTRY`, daftar di `app/permissions_registry.py`) → menentukan menu & form mana yang tampil / aktif.
2. *Backend* menegakkan **permission key** yang sama lewat `require_permission(...)` di tiap endpoint (Role Admin otomatis memiliki hak akses penuh). Pengguna dan role kustom yang dikonfigurasi melalui modul Hak Akses Desktop langsung berlaku secara granular di backend API.

## 1. Peta per menu (Menu bar & Quick Action Launcher)

Kolom **Form utama** = kelas yang dibuka; **Form anak** = dialog/modal yang dibuka dari dalamnya; **Endpoint** = jumlah endpoint unik yang bisa dipanggil dari form utama + form anak.

### Aplikasi

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Halaman Utama / Dashboard <br>`dashboard` | `dashboard_analytics`, `pos` | `views/dashboard_view.py:117` **DashboardView** | _DashboardPanelCard | 1 |  |
|  Ganti Kasir / Logout Sesi <br>`logout` | _bebas_ | — (aksi langsung, tanpa form) | — | — |  |
|  Aktivasi Aplikasi <br>`activation` | _bebas_ | `views/activation_dialog.py:108` **ActivationDialog** | — | 1 |  |
|  Keluar Aplikasi <br>`exit` | _bebas_ | `views/supervisor_override_dialog.py:53` **SupervisorOverrideDialog** | — | 1 |  |

### Pengaturan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Profil Toko <br>`settings_profile` | `settings_profile` | `views/store_profile_dialog.py:96` **StoreProfileDialog** | MultilineEntry | 3 |  |
|  Tampilan Nota Struk <br>`settings_receipt` | `settings_receipt` | `views/receipt_template_dialog.py:95` **ReceiptTemplateDialog** | — | — |  |
|  Konfigurasi Station POS <br>`settings_station` | `settings_station` | `views/station_config_dialog.py:170` **StationConfigDialog** | — | 5 |  |
|  Hak Akses & Pengguna <br>`settings_rbac` | `settings_rbac` | `views/rbac_dialog.py:1106` **RBACDialog** | RolePermissionDialog, UserFormDialog | 11 |  |
|  Konfigurasi Bot Telegram <br>`settings_telegram` | `settings_telegram` | `views/telegram_config_dialog.py:240` **TelegramConfigDialog** | — | 5 |  |
|  Koneksi Database MySQL <br>`settings_db` | `settings_db` | `views/database_config_dialog.py:321` **DatabaseConfigDialog** | — | 1 |  |
|  Backup & Restore Database <br>`settings_backup_restore` | `settings_db` | `views/backup_restore_dialog.py:397` **BackupRestoreDialog** | OperationLoadingModal | 2 |  |
|  Reset & Restore Database Toko Baru (Khusus Admin) <br>`settings_database_reset` | `settings_database_reset` | `views/database_reset_dialog.py:29` **DatabaseResetDialog** | — | 1 | Khusus Admin. |

### Master Data

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Master Data Produk <br>`master_products` | `master_products` | `views/master_product_view.py:93` **MasterProductView** | SearchableSelect | 11 |  |
|  Master Data Kategori <br>`master_categories` | `master_categories` | `views/master_category_view.py:55` **MasterCategoryView** | — | 4 |  |
|  Master Data Satuan <br>`master_units` | `master_units` | `views/master_unit_view.py:55` **MasterUnitView** | — | 4 |  |
|  Master Data Rak Display & Gudang <br>`master_racks` | `master_racks` | `views/master_rack_view.py:64` **MasterRackView** | — | 6 |  |
|  Master Data Promosi & Diskon <br>`master_promos` | `master_promos` | `views/master_promo_view.py:84` **MasterPromoView** | DatePickerModal | 8 |  |
|  Master Data Pelanggan <br>`master_customers` | `master_customers` | `views/master_customer_view.py:77` **MasterCustomerView** | DatePickerModal | 8 |  |
|  Master Data Supplier <br>`master_suppliers` | `master_suppliers` | `views/master_supplier_view.py:69` **MasterSupplierView** | — | 4 |  |

### Pembelian

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Pengadaan & Siklus Pembelian Barang <br>`procurement` | `purchase_request`, `purchase_order`, `purchase_receipt`, `purchase_return` | `views/procurement_view.py:31` **ProcurementView** | DatePickerModal, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReceiptDialog, SearchableSelect | 16 |  |
|  Pengajuan Permintaan Pembelian (PR) <br>`procurement_pr` | `purchase_request` | `views/procurement_pr_view.py:78` **ProcurementPRView** | DatePickerModal, ReceiptDialog, SearchableSelect | 5 |  |
|  Purchase Order (PO Supplier Resmi) <br>`procurement_po` | `purchase_order` | `views/procurement_po_view.py:91` **ProcurementPOView** | DatePickerModal, ReceiptDialog, SearchableSelect | 8 |  |
|  Penerimaan Barang Supplier (BPB / LPB) <br>`procurement_gr` | `purchase_receipt` | `views/procurement_gr_view.py:85` **ProcurementGRView** | DatePickerModal, ReceiptDialog, SearchableSelect | 6 |  |
|  Retur Pembelian ke Supplier <br>`procurement_return` | `purchase_return` | `views/procurement_return_view.py:71` **ProcurementReturnView** | ReceiptDialog | 5 |  |

### Penjualan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Layar Transaksi Kasir POS [F1] <br>`pos` | `pos` | `views/pos_view.py:774` **POSView** | CustomerDisplayWindow, POSSalesReturnModal, POSSalesReturnView, _ReturnStateDict, ChangeReturnModal, ProductSearchModal, PromoDetailModal, SupervisorOverrideDialog | 14 |  |
|  Retur Penjualan Kasir [F6] <br>`sales_return` | `pos_return` | `views/pos_sales_return_view.py:78` **POSSalesReturnView** | _ReturnStateDict | 2 |  |

### Transaksi Lain-lain

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Kas Masuk & Kas Keluar Laci (Non-POS) <br>`cash_movement` | `shift_cash_move` | `views/shift_view.py:92` **ShiftView** | ReceiptDialog | 9 | Membuka dialog arus kas laci (ShiftView.open_cash_movement_dialog) pada sesi shift aktif. |
|  Stock Opname Fisik (KKSO / Koreksi Stok) <br>`inventory` | `inventory_opname` | `views/inventory_view.py:134` **InventoryView** | KKSODocumentPreviewDialog, KKSOPhysicalCountDialog, KKSOQRCodeDialog, KKSOReconciliationDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, StartKKSODialog, InventoryRecalculationDialog, SupervisorOverrideDialog | 22 |  |

### Operasional

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Rekalkulasi & Sinkronisasi Saldo Persediaan <br>`inventory_recalculation` | `inventory_recalculation` | `views/recalculation_dialog.py:60` **InventoryRecalculationDialog** | — | 2 |  |
|  Cetak Price Tag (Label Rak) <br>`pricetag` | `pricetag_manage` | `views/pricetag_view.py:444` **PriceTagView** | AddPriceTagQueueDialog, PriceTagPrintPreviewDialog | 13 |  |
|  Cetak Barcode Produk & Handbook Kasir <br>`barcode_print` | `barcode_print` | `views/barcode_print_view.py:115` **BarcodePrintView** | AddManualBarcodeDialog, BarcodePrintPreviewDialog | 5 |  |
|  Jadwal Kerja Karyawan [Shift Roster] <br>`employee_schedule` | `attendance_manage`, `settings_rbac` | `views/employee_schedule_view.py:885` **EmployeeScheduleView** | BatchScheduleModal, CopyWeekModal, EditScheduleModal | 5 |  |
|  Pengajuan Cuti, Izin & Lembur Karyawan <br>`employee_leave` | `hr_leave_request`, `hr_leave_approve`, `attendance_manage`, `settings_rbac` | `views/employee_leave_view.py:421` **EmployeeLeaveView** | LeaveRequestModal, OvertimeRequestModal | 11 |  |
|  Cetak ID Card Karyawan [QR Code] <br>`employee_id_card` | `attendance_manage`, `settings_rbac` | `views/employee_id_card_view.py:123` **EmployeeIdCardView** | — | 4 |  |
|  Absensi Karyawan [Scan QR] <br>`attendance` | `attendance_manage`, `pos`, `settings_rbac` | `views/attendance_view.py:239` **AttendanceView** | ManualAttendanceModal | 7 |  |

### Keuangan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Kelola Utang Usaha (AP & Cicilan) <br>`accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:114` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 |  |
|  Kelola Piutang Dagang (AR & Cicilan) <br>`accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:119` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 |  |
|  Kelola Rekap PPN & e-Faktur Pajak <br>`report_tax_recap` | `report_tax_recap` | `views/report_tax_recap_view.py:223` **ReportTaxRecapView** | DatePickerModal, TaxInvoiceStandardModal | 3 |  |
|  Bagan Akun (Chart of Accounts) <br>`accounting_coa` | `accounting_coa` | `views/accounting_coa_view.py:216` **AccountingCoAView** | AccountFormModal | 4 |  |
|  Buku Besar & Jurnal Umum (General Ledger) <br>`accounting_journal` | `accounting_journal` | `views/accounting_journal_view.py:416` **AccountingJournalView** | ManualJournalModal, DatePickerModal, SearchableSelect | 3 |  |
|  Aktiva Tetap (Asset Register) <br>`accounting_fixed_asset` | `accounting_fixed_asset`, `accounting_coa`, `accounting_journal` | `views/accounting_fixed_asset_view.py:821` **AccountingFixedAssetView** | AssetDisposalModal, AssetLabelPrintModal, AssetOpnameDialog, DepreciationPostingModal, FixedAssetFormModal | 14 |  |
|  Saldo Awal & Modal Usaha <br>`accounting_opening_balance` | `accounting_opening_balance` | `views/accounting_opening_balance_modal.py:552` **AccountingOpeningBalanceView** | — | 4 |  |

### Tutup Periode

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Buka Shift Kasir Baru <br>`shift_open` | `shift_open`, `shift_close` | `views/shift_view.py:92` **ShiftView** | ReceiptDialog | 9 | Berpindah ke tab shift lalu memanggil ShiftView.open_shift_dialog(). |
|  Tutup Sesi Shift Kasir <br>`shift_close` | `shift_close` | `views/shift_view.py:92` **ShiftView** | ReceiptDialog | 9 | Membuka dialog tutup shift (ShiftView.open_close_shift_dialog) pada sesi shift aktif. |
|  Riwayat & Monitoring Sesi Shift (X-Report) <br>`shift` | `shift_open`, `shift_close` | `views/shift_view.py:92` **ShiftView** | ReceiptDialog | 9 |  |
|  Tutup Hari / End of Day (Z-Report) <br>`eod` | `eod_z_report` | `views/eod_view.py:60` **EODView** | DatePickerModal, ReceiptDialog | 5 |  |
|  Tutup Bulan / Month End (EOM Report) <br>`eom` | `eom_closing` | `views/eom_view.py:52` **EOMView** | ReceiptDialog | 5 |  |
|  Arsip Riwayat Penutupan Periode <br>`closing_archive` | `period_archive` | `views/closing_archive_view.py:44` **ClosingArchiveView** | ReceiptDialog | 6 |  |

### Laporan-laporan

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Laporan Penjualan (Ringkasan per Nota) <br>`report_sales` | `report_sales` | `views/report_sales_view.py:515` **ReportSalesView** | SalesDetailModal | 8 |  |
|  Laporan Penjualan (Detail per Nota) <br>`report_sales_detail` | `report_sales` | `views/report_sales_view.py:515` **ReportSalesView** | SalesDetailModal | 8 | Membuka ReportSalesView dalam mode Detail per Nota (initial_mode='details'). |
|  Laporan Penjualan per Items / Produk <br>`report_sales_items` | `report_sales` | `views/report_sales_view.py:515` **ReportSalesView** | SalesDetailModal | 8 | Membuka ReportSalesView dalam mode Rekap per Produk/SKU (initial_mode='items'). |
|  Laporan Retur Penjualan Konsumen <br>`report_sales_return` | `report_sales_return` | `views/report_sales_return_view.py:183` **ReportSalesReturnView** | DatePickerModal, SalesReturnDetailModal | 1 |  |
|  Laporan Penggunaan Promosi (Penjualan Promosi) <br>`report_promo_usage` | `report_sales` | `views/report_promo_usage_view.py:74` **ReportPromoUsageView** | — | 1 |  |
|  Laporan Pembelian & Penerimaan Barang (BPB / LPB) <br>`report_purchase_bpb` | `report_purchase_bpb` | `views/report_purchase_bpb_view.py:475` **ReportPurchaseBPBView** | BPBDetailModal | 2 |  |
|  Laporan Retur Pembelian ke Supplier <br>`report_purchase_return` | `report_purchase_return` | `views/report_purchase_return_view.py:257` **ReportPurchaseReturnView** | DatePickerModal, PurchaseReturnDetailModal | 2 |  |
|  Laporan Utang Usaha ke Supplier (AP) <br>`report_accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:114` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ap (menu Keuangan). |
|  Laporan Piutang Dagang Konsumen (AR) <br>`report_accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:119` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ar (menu Keuangan). |
|  Laporan Rekapitulasi PPN & e-Faktur Pajak <br>`report_tax` | `report_tax_recap` | `views/report_tax_recap_view.py:223` **ReportTaxRecapView** | DatePickerModal, TaxInvoiceStandardModal | 3 | Membuka jendela laporan mandiri ReportTaxRecapView. |
|  Laporan Saldo, Kartu Stok & Mutasi Persediaan <br>`report_stock_overview` | `report_stock_card`, `report_movement_summary`, `inventory_opname` | `views/report_stock_overview_view.py:693` **ReportStockOverviewView** | DatePickerModal, ReportMovementSummaryView, ReportStockCardView, ReportStockPositionTab | 6 | Laporan gabungan Saldo & Posisi Stok, Kartu Riwayat Stok, dan Rekapitulasi Mutasi (LPPTK). |
|  Laporan Hasil Stock Opname (KKSO) <br>`report_kkso` | `inventory_kkso_report` | `views/report_kkso_view.py:50` **ReportKKSOView** | KKSODocumentPreviewDialog, KKSOReconciliationDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, SupervisorOverrideDialog | 6 |  |
|  Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan) <br>`report_financial` | `report_financial` | `views/report_financial_view.py:97` **ReportFinancialView** | — | 8 |  |
|  Laporan Analisis Pareto ABC & Kontribusi Margin <br>`report_product_abc` | `report_sales`, `dashboard_analytics` | `views/report_product_abc_view.py:55` **ReportProductABCView** | — | 1 |  |
|  Laporan Barang Mati & Slow-Moving (Modal Tertahan) <br>`report_dead_stock` | `report_stock_card`, `inventory_opname`, `dashboard_analytics` | `views/report_dead_stock_view.py:47` **ReportDeadStockView** | — | 1 |  |
|  Laporan Audit Kinerja Kasir & Anomali Transaksi <br>`report_cashier_audit` | `shift_close`, `eod_z_report`, `dashboard_analytics` | `views/report_cashier_audit_view.py:62` **ReportCashierAuditView** | DatePickerModal | 1 |  |
|  Laporan Pembatalan Item & Keranjang POS <br>`report_cart_void` | `eod_z_report`, `report_sales`, `report_financial`, `settings_rbac` | `views/report_cart_void_view.py:76` **ReportCartVoidView** | — | 1 |  |
|  Laporan Rekapitulasi Absensi & Kehadiran Karyawan <br>`report_attendance` | `attendance_manage`, `report_sales`, `dashboard_analytics` | `views/report_attendance_view.py:118` **ReportAttendanceView** | AttendanceDetailModal | 4 |  |
|  Pusat Keputusan Owner (Target, Promo, Jadwal Staf, & Efisiensi Biaya) <br>`report_owner_insights` | `report_financial`, `report_sales` | `views/report_owner_insights_view.py:60` **ReportOwnerInsightsView** | — | 6 |  |

### About

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Tentang TOKOKU POS <br>`about_app` | _bebas_ | `views/about_dialog.py:27` **AboutDialog** | LogViewerDialog, ShortcutsDialog | — |  |
|  Tombol Pintas Keyboard Kasir <br>`shortcuts` | _bebas_ | `views/shortcuts_dialog.py:24` **ShortcutsDialog** | — | — |  |
|  Lihat Log Aktivitas Program <br>`log_viewer` | _bebas_ | `views/log_viewer_dialog.py:52` **LogViewerDialog** | — | — |  |
|  Buka Folder File Log (logs/) <br>`log_folder` | _bebas_ | — (aksi langsung, tanpa form) | — | — |  |

### Shortcut Quick Action Dashboard (8 Aturan Hak Akses Cepat)

> Catatan: Sidebar navigasi fisik ditiadakan (Zero-Sidebar Reflow). 8 entri ini menjadi pintasan cepat (Quick Action) di Dashboard utama serta Single Source of Truth penguncian RBAC pintasan.

| # | Pintasan Quick Action | Fitur | Tujuan |
|---|---|---|---|
| 1 | KASIR PENJUALAN [F1] | `pos` | POSView  |
| 2 | RETUR PENJUALAN [F6] | `sales_return` | POSSalesReturnView  |
| 3 | BUKA / TUTUP SHIFT | `shift` | ShiftView  |
| 4 | TUTUP HARIAN (EOD) | `eod` | EODView  |
| 5 | MASTER PRODUK | `master_products` | MasterProductView  |
| 6 | PEMBELIAN & PO | `procurement` | ProcurementView  |
| 7 | STOK OPNAME (KKSO) | `inventory` | InventoryView  |
| 8 | PEMBUATAN PROMOSI | `master_promos` | MasterPromoView  |

## 2. Katalog form / view (per kelas)

Setiap form: lokasi file, siapa yang membuka, form anak yang dibuka, dan endpoint yang dipanggil (dari `api_client`).

### `desktop/main_window.py`

**MainWindow** — Window utama · baris 108 · turunan dari `tk.Tk`
- Membuka: `AboutDialog`, `ActivationDialog`, `BackupRestoreDialog`, `DatabaseConfigDialog`, `DatabaseResetDialog`, `LogViewerDialog`, `LoginDialog`, `RBACDialog`, `InventoryRecalculationDialog`, `ReceiptTemplateDialog`, `ShortcutsDialog`, `StandbyDialog`, `StationConfigDialog`, `StoreProfileDialog`, `SupervisorOverrideDialog`, `TelegramConfigDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `change_password()` | `POST /api/auth/change-password` | `auth_router.py:298` change_own_password() | (semua login) | — |
| `get_active_shift()` | `GET /api/shifts/active` | `shift_router.py:266` get_active_shift() | (semua login) | ShiftStatusEnum, shift_logs |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:844` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |

### `desktop/views/about_dialog.py`

**AboutDialog** — Dialog / Modal · baris 27 · turunan dari `StandardModal`
_Dialog Informasi Aplikasi TOKOKU POS & Retail Enterprise System._
- Dibuka dari: `MainWindow`
- Membuka: `LogViewerDialog`, `ShortcutsDialog`

### `desktop/views/accounting_ap_view.py`

**APDetailModal** — Dialog / Modal · baris 46 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Utang Supplier & Histori Pembayaran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingAPView** — Kelas lain · baris 114 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Utang Usaha (Accounts Payable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:641` get_accounting_summary() | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_ar_view.py`

**ARDetailModal** — Dialog / Modal · baris 46 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Piutang Pelanggan & Histori Setoran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingARView** — Kelas lain · baris 119 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Piutang Dagang (Accounts Receivable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:641` get_accounting_summary() | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_coa_view.py`

**AccountFormModal** — Dialog / Modal · baris 55 · turunan dari `StandardModal`
_Modal Formulir Tambah / Ubah Akun CoA._
- Dibuka dari: `AccountingCoAView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_account()` | `POST /api/financial/coa` | `financial_router.py:130` create_chart_of_account() | accounting_coa | AccountTypeEnum, NormalBalanceEnum, accounts |
| `update_account()` | `PUT /api/financial/coa/{account_id}` | `financial_router.py:188` update_chart_of_account() | accounting_coa | accounts |

**AccountingCoAView** — View (halaman) · baris 216 · turunan dari `tk.Frame`
_Tampilan Layar Utama Bagan Akun (Chart of Accounts)._
- Membuka: `AccountFormModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `delete_account()` | `DELETE /api/financial/coa/{account_id}` | `financial_router.py:227` delete_chart_of_account() | accounting_coa | accounts, journal_lines |
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:100` get_chart_of_accounts() | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts |

### `desktop/views/accounting_fixed_asset_view.py`

**FixedAssetFormModal** — Dialog / Modal · baris 96 · turunan dari `StandardModal`
_Modal Formulir Tambah / Ubah Aktiva Tetap (Seragam dengan Design System TOKOKU)._
- Dibuka dari: `AccountingFixedAssetView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_fixed_asset()` | `POST /api/accounting/fixed-assets` | `accounting_router.py:1743` create_fixed_asset() | (publik) | DebtStatusEnum, FixedAssetStatusEnum, JournalSourceTypeEnum, accounts_payable, fixed_assets, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `update_fixed_asset()` | `PUT /api/accounting/fixed-assets/{asset_id}` | `accounting_router.py:2535` update_fixed_asset() | (publik) | FixedAssetStatusEnum, fixed_assets |

**DepreciationPostingModal** — Dialog / Modal · baris 508 · turunan dari `StandardModal`
_Modal Posting Beban Penyusutan Bulanan ke Jurnal Umum._
- Dibuka dari: `AccountingFixedAssetView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `post_fixed_assets_depreciation()` | `POST /api/accounting/fixed-assets/depreciation/post` | `accounting_router.py:1650` post_fixed_assets_depreciation() | (publik) | — |

**AssetDisposalModal** — Dialog / Modal · baris 607 · turunan dari `StandardModal`
_Modal Pelepasan / Penghapusan Aktiva Tetap (Rusak, Hilang, Afkir, atau Dijual)._
- Dibuka dari: `AccountingFixedAssetView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `dispose_fixed_asset()` | `POST /api/accounting/fixed-assets/{asset_id}/dispose` | `accounting_router.py:2598` dispose_fixed_asset() | (publik) | fixed_assets |

**AssetLabelPrintModal** — Dialog / Modal · baris 744 · turunan dari `StandardModal`
_Modal Cetak Label QR & Identitas Aktiva Tetap (A4 HTML / Printer Label Thermal TSPL)._
- Dibuka dari: `AccountingFixedAssetView`

**AccountingFixedAssetView** — View (halaman) · baris 821 · turunan dari `tk.Frame, SearchDebounceMixin`
_Tampilan Layar Utama Aktiva Tetap (Fixed Asset Register)._
- Membuka: `AssetDisposalModal`, `AssetLabelPrintModal`, `AssetOpnameDialog`, `DepreciationPostingModal`, `FixedAssetFormModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `delete_fixed_asset()` | `DELETE /api/accounting/fixed-assets/{asset_id}` | `accounting_router.py:2635` delete_fixed_asset() | (publik) | JournalSourceTypeEnum, fixed_assets, journal_entries |
| `get_fixed_assets()` | `GET /api/accounting/fixed-assets` | `accounting_router.py:1678` list_fixed_assets() | (publik) | FixedAssetStatusEnum, fixed_assets |

**AssetOpnameDialog** — Dialog / Modal · baris 1224 · turunan dari `StandardModal`
_Dialog Opname Aktiva Tetap (Desktop & QR Scanner HP) dengan opsi hapus buku & jurnal otomatis._
- Dibuka dari: `AccountingFixedAssetView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `cancel_asset_opname()` | `POST /api/accounting/fixed-assets/opname/{session_id}/cancel` | `accounting_router.py:2505` cancel_asset_opname_session() | (publik) | AssetOpnameStatusEnum, fixed_asset_opname_sessions |
| `finalize_asset_opname()` | `POST /api/accounting/fixed-assets/opname/{session_id}/finalize` | `accounting_router.py:2402` finalize_asset_opname_session() | (publik) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, fixed_assets |
| `get_active_asset_opname()` | `GET /api/accounting/fixed-assets/opname/active` | `accounting_router.py:2121` get_active_asset_opname_session() | (opsional) | AssetOpnameStatusEnum, fixed_asset_opname_sessions |
| `get_asset_opname_detail()` | `GET /api/accounting/fixed-assets/opname/{session_id}` | `accounting_router.py:2268` get_asset_opname_detail() | (opsional) | AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions |
| `get_server_network_info()` | `GET /api/inventory/server-info` | `inventory_router.py:2401` get_server_network_info() | (semua login) | — |
| `scan_asset_opname_item()` | `POST /api/accounting/fixed-assets/opname/{session_id}/scan` | `accounting_router.py:2307` scan_asset_opname_item() | (opsional) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, fixed_assets |
| `start_asset_opname()` | `POST /api/accounting/fixed-assets/opname/start` | `accounting_router.py:2183` start_asset_opname_session() | (publik) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, fixed_assets, warehouses_stores |

### `desktop/views/accounting_installment_modal.py`

**InstallmentPaymentModal** — Dialog / Modal · baris 40 · turunan dari `StandardModal`
_Modal Dialog Transaksi Pembayaran Cicilan Utang (AP) atau Penerimaan Setoran Piutang (AR)._
- Dibuka dari: `APDetailModal`, `AccountingAPView`, `ARDetailModal`, `AccountingARView`, `AccountingLedgerDetailModal`, `AccountingLedgerView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `pay_accounts_payable_installment()` | `POST /api/accounting/payables/{payable_id}/installments` | `accounting_router.py:525` pay_accounts_payable_installment() | accounting_ap | — |
| `pay_accounts_receivable_installment()` | `POST /api/accounting/receivables/{receivable_id}/installments` | `accounting_router.py:625` pay_accounts_receivable_installment() | accounting_ar | — |

### `desktop/views/accounting_journal_view.py`

**ManualJournalModal** — Dialog / Modal · baris 78 · turunan dari `StandardModal`
_Modal formulir pembuatan Jurnal Manual / Penyesuaian (MANUAL_ADJUSTMENT)._
- Dibuka dari: `AccountingJournalView`
- Membuka: `DatePickerModal`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_manual_journal()` | `POST /api/financial/journal` | `financial_router.py:350` create_manual_journal() | accounting_journal | JournalSourceTypeEnum, warehouses_stores |
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:100` get_chart_of_accounts() | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts |

**AccountingJournalView** — View (halaman) · baris 416 · turunan dari `tk.Frame, SearchDebounceMixin`
_Tampilan Layar Buku Besar & Jurnal Umum (General Ledger)._
- Membuka: `ManualJournalModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_journal()` | `GET /api/financial/journal` | `financial_router.py:256` list_journals() | accounting_journal | JournalSourceTypeEnum, journal_entries, journal_lines |
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:100` get_chart_of_accounts() | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts |
| `get_journal()` | `GET /api/financial/journal` | `financial_router.py:256` list_journals() | accounting_journal | JournalSourceTypeEnum, journal_entries, journal_lines |

### `desktop/views/accounting_opening_balance_modal.py`

**OpeningBalanceLogicMixin** — Kelas lain · baris 68
_Mixin bersama untuk logika pemuatan, kalkulasi real-time, dan penyimpanan saldo awal._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:100` get_chart_of_accounts() | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts |
| `get_opening_balance()` | `GET /api/financial/opening-balance` | `financial_router.py:409` get_opening_balance() | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, journal_lines |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `post_opening_balance()` | `POST /api/financial/opening-balance` | `financial_router.py:455` set_opening_balance() | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, warehouses_stores |

**AccountingOpeningBalanceView** — View (halaman) · baris 552 · turunan dari `OpeningBalanceLogicMixin, tk.Frame`
_Tampilan Layar Utama Saldo Awal & Modal Usaha (Embedded Canvas View)._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:100` get_chart_of_accounts() | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts |
| `get_opening_balance()` | `GET /api/financial/opening-balance` | `financial_router.py:409` get_opening_balance() | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, journal_lines |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `post_opening_balance()` | `POST /api/financial/opening-balance` | `financial_router.py:455` set_opening_balance() | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, warehouses_stores |

**AccountingOpeningBalanceModal** — Dialog / Modal · baris 655 · turunan dari `StandardModal, OpeningBalanceLogicMixin`
_Dialog modal standar untuk input dan verifikasi Saldo Awal Pembukaan Toko._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:100` get_chart_of_accounts() | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts |
| `get_opening_balance()` | `GET /api/financial/opening-balance` | `financial_router.py:409` get_opening_balance() | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, journal_lines |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `post_opening_balance()` | `POST /api/financial/opening-balance` | `financial_router.py:455` set_opening_balance() | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, warehouses_stores |

### `desktop/views/accounting_shared_view.py`

**AccountingLedgerDetailModal** — Dialog / Modal · baris 78 · turunan dari `StandardModal`
_Base Modal Rincian Utang/Piutang + histori cicilan; teks & kolom dari CONFIG._
- Membuka: `InstallmentPaymentModal`

**AccountingLedgerView** — View (halaman) · baris 212 · turunan dari `tk.Frame, SearchDebounceMixin`
_Base tampilan Buku Utang/Piutang. Selisih AP-AR ditentukan subclass via CONFIG._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:641` get_accounting_summary() | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/activation_dialog.py`

**ActivationDialog** — Dialog / Modal · baris 108 · turunan dari `StandardModal`
_StandardModal: Dialog Aktivasi Lisensi (Hardware-Locked Security)._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `activate_license()` | `POST /api/license/activate` | `license_router.py:70` activate_license() | settings_profile | — |

### `desktop/views/attendance_view.py`

**ManualAttendanceModal** — Dialog / Modal · baris 88 · turunan dari `StandardModal`
_Modal Input / Koreksi Absensi Manual oleh Supervisor & Admin._
- Dibuka dari: `AttendanceView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `record_manual_attendance()` | `POST /api/attendance/manual` | `attendance_router.py:552` upsert_manual_attendance() | attendance_manage, hr_leave_approve, settings_rbac | AttendanceStatusEnum, employee_attendances, users |

**AttendanceView** — View (halaman) · baris 239 · turunan dari `tk.Frame`
_Tampilan Layar Utama Absensi Karyawan & Scan ID Card QR Code._
- Membuka: `ManualAttendanceModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_attendance_history()` | `GET /api/attendance/history` | `attendance_router.py:651` get_attendance_history() | (semua login) | AttendanceStatusEnum, employee_attendances, users |
| `get_attendance_staff_options()` | `GET /api/attendance/staff-options` | `attendance_router.py:260` get_hr_staff_options() | attendance_manage, hr_leave_request, hr_leave_approve, settings_rbac | roles, users, warehouses_stores |
| `get_attendance_today_summary()` | `GET /api/attendance/today-summary` | `attendance_router.py:745` get_today_attendance_summary() | (semua login) | AttendanceStatusEnum, employee_attendances, users |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `get_users()` | `GET /api/auth/users` | `auth_router.py:693` list_users() | settings_rbac | users |
| `scan_attendance()` | `POST /api/attendance/scan` | `attendance_router.py:383` scan_employee_attendance() | (semua login) | AttendanceStatusEnum, employee_attendances, employee_schedules |

### `desktop/views/backup_restore_dialog.py`

**OperationLoadingModal** — Dialog / Modal · baris 192 · turunan dari `tk.Toplevel`
_Modal Dialog Animasi & Proteksi Multi-Klik selama operasi I/O database berat._
- Dibuka dari: `BackupRestoreDialog`

**BackupRestoreDialog** — Dialog / Modal · baris 397 · turunan dari `StandardModal`
_Modal terpadu: Backup Manual, Restore Aman (Safety Net + RBAC), & Jadwal Otomatis OS._
- Dibuka dari: `MainWindow`
- Membuka: `OperationLoadingModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_sync_status()` | `GET /api/sync/status` | `sync_router.py:20` api_get_sync_status() | (semua login) | — |
| `verify_admin()` | `POST /api/auth/verify-admin` | `auth_router.py:328` verify_admin() | settings_database_reset | — |

### `desktop/views/barcode_print_view.py`

**BarcodePrintView** — View (halaman) · baris 115 · turunan dari `tk.Frame`
_Modul Cetak Barcode Produk & Handbook Kasir POS_
- Membuka: `AddManualBarcodeDialog`, `BarcodePrintPreviewDialog`

**AddManualBarcodeDialog** — Dialog / Modal · baris 897 · turunan dari `ManualQueuePickerMixin, StandardModal`
_ Modern StandardModal: Dialog Tambah Produk ke Antrean Cetak Barcode._
- Dibuka dari: `BarcodePrintView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:716` list_promotions() | (semua login) | PromotionTypeEnum, products, promotions |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:29` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1318` search_products_light() | (semua login) | products |

**BarcodePrintPreviewDialog** — Dialog / Modal · baris 2071 · turunan dari `tk.Toplevel`
_Dialog Preview & Eksekusi Cetak Barcode Produk / Handbook Kasir A4_
- Dibuka dari: `BarcodePrintView`

### `desktop/views/button_helper.py`

**UIButton** — Kelas lain · baris 176 · turunan dari `tk.Button`
_Komponen Button Standar Terpadu TOKOKU POS & Inventory._

### `desktop/views/closing_archive_view.py`

**ClosingArchiveView** — View (halaman) · baris 44 · turunan dari `tk.Frame`
_Halaman Khusus Arsip Laporan & Riwayat Penutupan Periode_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:1026` list_daily_closings() | eod_z_report, period_archive | daily_closings |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:1707` list_monthly_closings() | eom_closing, period_archive | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:1753` get_monthly_report() | eom_closing, period_archive | monthly_closings |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:1630` list_shifts() | shift_open, shift_close, eod_z_report, period_archive | PaymentMethodEnum, ShiftStatusEnum, sales_returns, shift_logs, transaction_payments, transactions |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:1433` get_x_report() | (semua login) | ShiftStatusEnum, shift_logs |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:1064` get_z_report() | eod_z_report, period_archive | daily_closings, shift_logs, transactions |

### `desktop/views/customer_display_view.py`

**CustomerDisplayWindow** — Dialog / Modal · baris 43 · turunan dari `tk.Toplevel`
_Jendela Layar Kedua Pelanggan (CFD)._
- Dibuka dari: `POSView`

### `desktop/views/dashboard_view.py`

**_DashboardPanelCard** — View (halaman) · baris 71 · turunan dari `tk.Frame`
_Kartu panel dashboard flat dengan judul wrap dinamis agar tidak pernah terpotong._
- Dibuka dari: `DashboardView`

**DashboardView** — View (halaman) · baris 117 · turunan dari `tk.Frame`
_Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting_
- Membuka: `_DashboardPanelCard`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_dashboard_summary()` | `GET /api/dashboard/summary` | `dashboard_router.py:380` get_dashboard_summary() | dashboard_analytics | CashMovementEnum, DebtStatusEnum, PriceTagStatusEnum, ShiftStatusEnum, accounts_payable, accounts_receivable, cash_movements, categories, goods_receipt_details, goods_receipts, price_tag_queues, product_stocks, products, roles, sales_returns, shift_logs, transaction_details, transactions |

### `desktop/views/database_config_dialog.py`

**DatabaseConfigDialog** — Dialog / Modal · baris 321 · turunan dari `StandardModal`
_StandardModal: Dialog Pengaturan Koneksi Database MySQL & Sinkronisasi SQLite Lokal._
- Dibuka dari: `MainWindow`, `LoginDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_sync_status()` | `GET /api/sync/status` | `sync_router.py:20` api_get_sync_status() | (semua login) | — |

### `desktop/views/database_reset_dialog.py`

**DatabaseResetDialog** — Dialog / Modal · baris 29 · turunan dari `StandardModal`
_Modal khusus Admin: Reset Database Toko & Restore Default Roles/Users._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `factory_reset_database()` | `POST /api/settings/factory-reset` | `settings_router.py:72` execute_database_factory_reset() | settings_database_reset | ShiftStatusEnum, shift_logs |

### `desktop/views/datepicker_modal.py`

**DatePickerModal** — Dialog / Modal · baris 40 · turunan dari `tk.Toplevel`
_Modal pemilih tanggal kalender Tkinter tanpa dependensi eksternal._
- Dibuka dari: `AccountingAPView`, `AccountingARView`, `AccountingJournalView`, `ManualJournalModal`, `AccountingLedgerView`, `EODView`, `MasterCustomerView`, `MasterPromoView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ReportCashierAuditView`, `ReportMovementSummaryView`, `ReportPurchaseReturnView`, `ReportSalesReturnView`, `ReportStockCardView`, `ReportTaxRecapView`

### `desktop/views/employee_id_card_view.py`

**EmployeeIdCardView** — View (halaman) · baris 123 · turunan dari `tk.Frame`
_Tampilan Layar Utama Cetak ID Card Karyawan ISO/KTP ber-QR Code & Foto 6x8._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_attendance_staff_options()` | `GET /api/attendance/staff-options` | `attendance_router.py:260` get_hr_staff_options() | attendance_manage, hr_leave_request, hr_leave_approve, settings_rbac | roles, users, warehouses_stores |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `get_users()` | `GET /api/auth/users` | `auth_router.py:693` list_users() | settings_rbac | users |
| `update_user_photo()` | `PUT /api/auth/users/{user_id}/photo` | `auth_router.py:1017` update_user_photo() | attendance_manage, settings_rbac | users |

### `desktop/views/employee_leave_view.py`

**LeaveRequestModal** — Dialog / Modal · baris 99 · turunan dari `StandardModal`
_Modal Pengajuan Cuti, Izin, & Sakit Karyawan._
- Dibuka dari: `EmployeeLeaveView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_leave()` | `POST /api/attendance/leaves` | `attendance_router.py:1489` create_leave_request() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | LeaveTypeEnum, RequestStatusEnum, employee_leaves, users |
| `get_leave_quota()` | `GET /api/attendance/leaves/quota/{user_id}` | `attendance_router.py:1433` get_user_leave_quota() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | users |

**OvertimeRequestModal** — Dialog / Modal · baris 301 · turunan dari `StandardModal`
_Modal Pengajuan Lembur Terencana (SPKL)._
- Dibuka dari: `EmployeeLeaveView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_overtime()` | `POST /api/attendance/overtimes` | `attendance_router.py:1742` create_overtime_request() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | RequestStatusEnum, employee_overtimes, users |

**EmployeeLeaveView** — View (halaman) · baris 421 · turunan dari `tk.Frame`
_Halaman Terpadu Manajemen Cuti, Izin, Sakit & Lembur Karyawan (Menu C Operasional)._
- Membuka: `LeaveRequestModal`, `OvertimeRequestModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `approve_leave()` | `POST /api/attendance/leaves/{leave_id}/approve` | `attendance_router.py:1573` approve_leave_request() | hr_leave_approve, settings_rbac | LeaveTypeEnum, RequestStatusEnum, employee_leaves, users |
| `approve_overtime()` | `POST /api/attendance/overtimes/{ot_id}/approve` | `attendance_router.py:1795` approve_overtime_request() | hr_leave_approve, settings_rbac | RequestStatusEnum, employee_overtimes |
| `cancel_leave()` | `POST /api/attendance/leaves/{leave_id}/cancel` | `attendance_router.py:1646` cancel_leave_request() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | RequestStatusEnum, employee_leaves |
| `get_leave_quota()` | `GET /api/attendance/leaves/quota/{user_id}` | `attendance_router.py:1433` get_user_leave_quota() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | users |
| `get_leaves()` | `GET /api/attendance/leaves` | `attendance_router.py:1373` get_leaves() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | employee_leaves, users |
| `get_overtimes()` | `GET /api/attendance/overtimes` | `attendance_router.py:1685` get_overtimes() | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | employee_overtimes, users |
| `reject_leave()` | `POST /api/attendance/leaves/{leave_id}/reject` | `attendance_router.py:1617` reject_leave_request() | hr_leave_approve, settings_rbac | RequestStatusEnum, employee_leaves |
| `reject_overtime()` | `POST /api/attendance/overtimes/{ot_id}/reject` | `attendance_router.py:1826` reject_overtime_request() | hr_leave_approve, settings_rbac | RequestStatusEnum, employee_overtimes |
| `update_leave_quota()` | `PUT /api/attendance/leaves/quota/{user_id}` | `attendance_router.py:1462` update_user_leave_quota() | hr_leave_approve, settings_rbac | users |

### `desktop/views/employee_schedule_view.py`

**BatchScheduleModal** — Dialog / Modal · baris 152 · turunan dari `StandardModal`
_Dialog Modal untuk Pembuatan Jadwal Kerja Shift secara Massal._
- Dibuka dari: `EmployeeScheduleView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_batch_schedules()` | `POST /api/attendance/schedules` | `attendance_router.py:1002` create_batch_schedules() | attendance_manage, settings_rbac | employee_schedules, users |
| `get_schedules()` | `GET /api/attendance/schedules` | `attendance_router.py:886` get_schedules() | (semua login) | employee_schedules, users |

**CopyWeekModal** — Dialog / Modal · baris 627 · turunan dari `StandardModal`
_Dialog Modal untuk Menyalin Jadwal Roster 1 Minggu Penuh._
- Dibuka dari: `EmployeeScheduleView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `copy_schedules_week()` | `POST /api/attendance/schedules/copy-week` | `attendance_router.py:1092` copy_week_schedules() | attendance_manage, settings_rbac | employee_schedules |

**EditScheduleModal** — Dialog / Modal · baris 735 · turunan dari `StandardModal`
_Dialog Modal untuk Mengedit 1 Jadwal Shift yang Sudah Tersetting (Karyawan & Tanggal Tetap)._
- Dibuka dari: `EmployeeScheduleView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `update_schedule()` | `PUT /api/attendance/schedules/{schedule_id}` | `attendance_router.py:1162` update_schedule() | attendance_manage, settings_rbac | employee_schedules |

**EmployeeScheduleView** — View (halaman) · baris 885 · turunan dari `tk.Frame`
_Halaman Utama Pengelolaan Jadwal Kerja & Shift Roster Karyawan._
- Membuka: `BatchScheduleModal`, `CopyWeekModal`, `EditScheduleModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `batch_delete_schedules()` | `POST /api/attendance/schedules/batch-delete` | `attendance_router.py:1223` batch_delete_schedules() | attendance_manage, settings_rbac | employee_schedules |
| `get_schedules()` | `GET /api/attendance/schedules` | `attendance_router.py:886` get_schedules() | (semua login) | employee_schedules, users |

### `desktop/views/eod_view.py`

**EODView** — View (halaman) · baris 60 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Hari Toko (End of Day / EOD / Z-Report)_
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_the_day()` | `POST /api/eod/close-day` | `eod_router.py:318` close_the_day() | eod_z_report | CashMovementEnum, ClosingStatusEnum, PaymentMethodEnum, ShiftStatusEnum, cash_movements, daily_closings, sales_returns, shift_logs, transaction_details, transactions, warehouses_stores |
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:1026` list_daily_closings() | eod_z_report, period_archive | daily_closings |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:844` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:1064` get_z_report() | eod_z_report, period_archive | daily_closings, shift_logs, transactions |
| `reopen_day()` | `POST /api/eod/reopen-day` | `eod_router.py:730` reopen_the_day() | eod_z_report | JournalSourceTypeEnum, daily_closings, daily_stock_balances, journal_entries, transactions, warehouses_stores |

### `desktop/views/eom_view.py`

**EOMView** — View (halaman) · baris 52 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Bulan Toko (Month End / EOM / Tutup Buku Bulanan)_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_month()` | `POST /api/eod/close-month` | `eod_router.py:1253` close_the_month() | eom_closing | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, shift_logs, transactions, warehouses_stores |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:1707` list_monthly_closings() | eom_closing, period_archive | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:1753` get_monthly_report() | eom_closing, period_archive | monthly_closings |
| `preview_monthly_closing()` | `GET /api/eod/monthly/preview` | `eod_router.py:1139` preview_monthly_closing() | eom_closing, period_archive | daily_closings, monthly_closings, shift_logs, transactions, warehouses_stores |
| `reopen_month()` | `POST /api/eod/reopen-month` | `eod_router.py:1556` reopen_the_month() | eom_closing | FixedAssetStatusEnum, JournalSourceTypeEnum, daily_closings, fixed_assets, journal_entries, monthly_closings, monthly_stock_balances, warehouses_stores |

### `desktop/views/inventory_view.py`

**InventoryView** — View (halaman) · baris 134 · turunan dari `SearchDebounceMixin, tk.Frame`
- Membuka: `KKSOPhysicalCountDialog`, `KKSOReconciliationDialog`, `StartKKSODialog`, `InventoryRecalculationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `cancel_stock_opname()` | `POST /api/inventory/opname/{session_id}/cancel` | `inventory_router.py:1968` cancel_stock_opname_session() | inventory_opname_cancel | OpnameStatusEnum, stock_opname_sessions |
| `get_active_stock_opname()` | `GET /api/inventory/opname/active` | `inventory_router.py:584` get_active_stock_opname_session() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_low_stock_alerts()` | `GET /api/inventory/low-stock-alerts` | `inventory_router.py:2230` get_low_stock_alerts() | (semua login) | product_stocks, products |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:29` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `stock_opname()` | `POST /api/inventory/stock-opname` | `inventory_router.py:1994` stock_opname() | inventory_opname_finalize | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, racks_shelves, stock_movements, stock_opname_sessions, warehouses_stores |

**StartKKSODialog** — Dialog / Modal · baris 707 · turunan dari `StandardModal`
- Dibuka dari: `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `start_stock_opname()` | `POST /api/inventory/opname/start` | `inventory_router.py:398` start_stock_opname_session() | inventory_opname_start | OpnameStatusEnum, OpnameTypeEnum, categories, product_stocks, products, racks_shelves, stock_opname_items, stock_opname_sessions, warehouses_stores |

**KKSOQRCodeDialog** — Dialog / Modal · baris 861 · turunan dari `StandardModal`
- Dibuka dari: `KKSOPhysicalCountDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_server_network_info()` | `GET /api/inventory/server-info` | `inventory_router.py:2401` get_server_network_info() | (semua login) | — |

**KKSOPhysicalCountDialog** — Dialog / Modal · baris 974 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`
- Membuka: `KKSOQRCodeDialog`, `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `add_stock_opname_item()` | `POST /api/inventory/opname/{session_id}/add-item` | `inventory_router.py:1049` add_product_to_stock_opname() | (opsional) | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions |
| `complete_stock_opname_display()` | `POST /api/inventory/opname/{session_id}/complete-display` | `inventory_router.py:1281` complete_display_opname_phase() | (opsional) | — |
| `complete_stock_opname_warehouse()` | `POST /api/inventory/opname/{session_id}/complete-warehouse` | `inventory_router.py:1263` complete_warehouse_opname_phase() | (opsional) | — |
| `get_stock_opname_detail()` | `GET /api/inventory/opname/{session_id}` | `inventory_router.py:772` get_stock_opname_detail() | (opsional) | categories, products, stock_opname_items, stock_opname_sessions |
| `lock_stock_opname_draft()` | `POST /api/inventory/opname/{session_id}/lock-draft` | `inventory_router.py:1299` lock_stock_opname_to_draft() | inventory_opname_count | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `submit_stock_opname_counts()` | `POST /api/inventory/opname/{session_id}/count` | `inventory_router.py:874` submit_stock_opname_counts() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSORevisionDialog** — Dialog / Modal · baris 1830 · turunan dari `StandardModal`
- Dibuka dari: `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `submit_stock_opname_revision()` | `POST /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:1337` submit_stock_opname_revision() | inventory_opname_count | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSORevisionHistoryDialog** — Dialog / Modal · baris 2015 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `ReportKKSOView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_revisions()` | `GET /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:1464` get_stock_opname_revisions() | inventory_opname, inventory_kkso_report | stock_opname_revisions, stock_opname_sessions |

**KKSOReconciliationDialog** — Dialog / Modal · baris 2128 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`, `KKSOPhysicalCountDialog`, `ReportKKSOView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSORevisionDialog`, `KKSORevisionHistoryDialog`, `SupervisorOverrideDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `finalize_stock_opname()` | `POST /api/inventory/opname/{session_id}/finalize` | `inventory_router.py:1717` finalize_stock_opname_session() | inventory_opname_finalize | MovementTypeEnum, OpnameStatusEnum, daily_stock_balances, product_avg_costs, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions |
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:1511` get_stock_opname_reconciliation() | inventory_opname, inventory_kkso_report | OpnameStatusEnum, products, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSODocumentPreviewDialog** — Dialog / Modal · baris 2678 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `ReportKKSOView`

### `desktop/views/log_viewer_dialog.py`

**LogViewerDialog** — Dialog / Modal · baris 52 · turunan dari `StandardModal`
_Jendela modal pemeriksa log sistem TOKOKU POS._
- Dibuka dari: `MainWindow`, `AboutDialog`

### `desktop/views/login_dialog.py`

**LoginDialog** — Dialog / Modal · baris 31 · turunan dari `tk.Toplevel`
_Dialog Login Kasir / Staff Toko_
- Dibuka dari: `MainWindow`
- Membuka: `DatabaseConfigDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `login()` | `POST /api/auth/login` | `auth_router.py:129` login() | (publik) | users |

### `desktop/views/master_category_view.py`

**MasterCategoryView** — View (halaman) · baris 55 · turunan dari `SearchDebounceMixin, tk.Frame`
_Modul Master Data Kategori Barang Toko:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_category()` | `POST /api/products/categories` | `product_router.py:82` create_category() | master_categories | categories, category_audit_logs |
| `delete_category()` | `DELETE /api/products/categories/{cat_id}` | `product_router.py:231` delete_category() | master_categories | categories, category_audit_logs, products |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `update_category()` | `PUT /api/products/categories/{cat_id}` | `product_router.py:138` update_category() | master_categories | categories, category_audit_logs, products |

### `desktop/views/master_customer_view.py`

**MasterCustomerView** — View (halaman) · baris 77 · turunan dari `SearchDebounceMixin, tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `adjust_customer_points()` | `POST /api/customers/{customer_id}/adjust-points` | `customer_router.py:622` adjust_customer_points() | customer_points_adjust | customer_point_mutations, customers, users |
| `create_customer()` | `POST /api/customers` | `customer_router.py:209` create_customer() | master_customers | CustomerTierEnum, customer_audit_logs, customers, users |
| `delete_customer()` | `DELETE /api/customers/{customer_id}` | `customer_router.py:564` delete_customer() | master_customers | DebtStatusEnum, accounts_receivable, customer_audit_logs, customers |
| `get_customer_point_mutations()` | `GET /api/customers/{customer_id}/point-mutations` | `customer_router.py:681` get_customer_point_mutations() | master_customers, pos | customer_point_mutations, customers |
| `get_customers()` | `GET /api/customers` | `customer_router.py:77` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_next_customer_code()` | `GET /api/customers/next-code` | `customer_router.py:187` get_next_customer_code() | (semua login) | — |
| `recalculate_all_customers()` | `POST /api/customers/recalculate-all` | `customer_router.py:980` recalculate_all_customers_stats() | customer_points_adjust | — |
| `update_customer()` | `PUT /api/customers/{customer_id}` | `customer_router.py:368` update_customer() | master_customers | CustomerTierEnum, DebtStatusEnum, accounts_receivable, customer_audit_logs, customer_point_mutations, customers |

### `desktop/views/master_product_view.py`

**MasterProductView** — View (halaman) · baris 93 · turunan dari `SearchDebounceMixin, tk.Frame`
- Membuka: `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `bulk_import_products()` | `POST /api/products/bulk-import` | `product_router.py:2540` bulk_import_products() | master_products | MovementTypeEnum, PriceTagStatusEnum, categories, price_tag_queues, product_price_histories, product_stocks, products, racks_shelves, stock_movements, suppliers, units |
| `create_product()` | `POST /api/products` | `product_router.py:1982` create_product() | master_products | MovementTypeEnum, categories, product_stocks, products, stock_movements, units, warehouses_stores |
| `delete_product()` | `DELETE /api/products/{product_id}` | `product_router.py:2391` delete_product() | master_products | product_stocks, products |
| `get_all_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_next_product_code()` | `GET /api/products/next-code` | `product_router.py:1302` get_next_product_code() | (semua login) | products |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:53` get_ppn_config() | (semua login) | — |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:29` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `get_units()` | `GET /api/products/units` | `product_router.py:268` list_units() | (semua login) | units |
| `update_product()` | `PUT /api/products/{product_id}` | `product_router.py:2207` update_product() | master_products | PriceTagStatusEnum, price_tag_queues, product_price_histories, products, units |

### `desktop/views/master_promo_view.py`

**MasterPromoView** — View (halaman) · baris 84 · turunan dari `SearchDebounceMixin, tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_promotion()` | `POST /api/products/promotions` | `product_router.py:977` create_promotion() | master_promos | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions |
| `delete_promotion()` | `DELETE /api/products/promotions/{promo_id}` | `product_router.py:1286` delete_promotion() | master_promos | promotions |
| `get_all_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:716` list_promotions() | (semua login) | PromotionTypeEnum, products, promotions |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1318` search_products_light() | (semua login) | products |
| `simulate_promotion()` | `POST /api/products/promotions/simulate` | `product_router.py:804` simulate_promotion() | master_promos, master_products_price | products |
| `update_promotion()` | `PUT /api/products/promotions/{promo_id}` | `product_router.py:1149` update_promotion() | master_promos | PromotionTypeEnum, products, promotions |

### `desktop/views/master_rack_view.py`

**MasterRackView** — View (halaman) · baris 64 · turunan dari `SearchDebounceMixin, tk.Frame`
_Modul Master Data Rak & Planogram Toko/Gudang:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_rack()` | `POST /api/stores/racks` | `store_router.py:204` create_rack() | master_racks | racks_shelves, warehouses_stores |
| `delete_rack()` | `DELETE /api/stores/racks/{rack_id}` | `store_router.py:317` delete_rack() | master_racks | goods_receipt_details, product_stocks, products, purchase_return_details, racks_shelves, sales_return_details, stock_movements, transaction_details |
| `get_rack_planogram()` | `GET /api/stores/racks/{rack_id}/planogram` | `store_router.py:107` get_rack_planogram() | (semua login) | product_stocks, products, racks_shelves |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:29` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_store_profile()` | `GET /api/stores/{store_id}` | `store_router.py:459` get_store() | (semua login) | warehouses_stores |
| `update_rack()` | `PUT /api/stores/racks/{rack_id}` | `store_router.py:253` update_rack() | master_racks | product_stocks, racks_shelves, warehouses_stores |

### `desktop/views/master_supplier_view.py`

**MasterSupplierView** — View (halaman) · baris 69 · turunan dari `SearchDebounceMixin, tk.Frame`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_supplier()` | `POST /api/procurement/suppliers` | `procurement_router.py:223` create_supplier() | master_suppliers | supplier_audit_logs, suppliers |
| `delete_supplier()` | `DELETE /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:376` delete_supplier() | master_suppliers | DebtStatusEnum, POStatusEnum, accounts_payable, purchase_orders, supplier_audit_logs, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `update_supplier()` | `PUT /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:290` update_supplier() | master_suppliers | supplier_audit_logs, suppliers |

### `desktop/views/master_unit_view.py`

**MasterUnitView** — View (halaman) · baris 55 · turunan dari `SearchDebounceMixin, tk.Frame`
_Modul Master Data Satuan Produk:_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_unit()` | `POST /api/products/units` | `product_router.py:308` create_unit() | master_units | units |
| `delete_unit()` | `DELETE /api/products/units/{unit_id}` | `product_router.py:421` delete_unit() | master_units | products, units |
| `get_units()` | `GET /api/products/units` | `product_router.py:268` list_units() | (semua login) | units |
| `update_unit()` | `PUT /api/products/units/{unit_id}` | `product_router.py:348` update_unit() | master_units | products, units |

### `desktop/views/modal_helper.py`

**ModalCardFrame** — View (halaman) · baris 22 · turunan dari `tk.Frame`
_Kartu kontainer modal polos (tanpa bingkai card secara default)._

**ScrollableCardFrame** — View (halaman) · baris 43 · turunan dari `tk.Frame`
_Kontainer scroll modal terpadu (tk.Canvas + ttk.Scrollbar) dengan bingkai kotak tegas 1px._

**StandardModal** — Dialog / Modal · baris 193 · turunan dari `tk.Toplevel`
_PHASE UI-1: Komponen Modal Standar Terpadu TOKOKU POS & Inventory._

### `desktop/views/pagination_helper.py`

**TablePaginator** — Kelas lain · baris 17
_Komponen Paginasi Selectable (15 / 25 / 50 / 100 / Semua) untuk Seluruh Tabel Treeview TOKOKU POS_

### `desktop/views/payment_dialog.py`

**PaymentDialog** — Dialog / Modal · baris 65 · turunan dari `StandardModal`

### `desktop/views/pos_sales_return_modal.py`

**POSSalesReturnModal** — Dialog / Modal · baris 10 · turunan dari `StandardModal`
_Antarmuka dialog pop-up Retur Penjualan Kasir (Sales Return Modal)._
- Dibuka dari: `POSView`
- Membuka: `POSSalesReturnView`

### `desktop/views/pos_sales_return_view.py`

**_ReturnStateDict** — Kelas lain · baris 53 · turunan dari `dict`
_Dictionary pendukung keying unik per baris struk sekaligus kompatibel pencarian product_id._
- Dibuka dari: `POSSalesReturnView`

**POSSalesReturnView** — View (halaman) · baris 78 · turunan dari `tk.Frame`
_Halaman Terbuka (Embedded View): Retur Penjualan Konsumen (Sales Return)._
- Dibuka dari: `POSSalesReturnModal`
- Membuka: `_ReturnStateDict`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:3251` get_transaction_receipt() | pos, pos_history, report_sales | PaymentMethodEnum, sales_return_details, sales_returns, transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:3409` pos_sales_return() | pos_return | DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customer_point_mutations, customers, daily_stock_balances, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transaction_details, transactions |

### `desktop/views/pos_view.py`

**ProductSearchModal** — Dialog / Modal · baris 128 · turunan dari `StandardModal`
_Modal Dialog Pencarian Produk & Katalog Luas & Lebar (Tombol Cepat [F1])._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |

**ChangeReturnModal** — Dialog / Modal · baris 358 · turunan dari `StandardModal`
_Modal Khusus Uang Kembalian Kasir (Font Besar & Tebal Hitam)._
- Dibuka dari: `POSView`

**PromoDetailModal** — Dialog / Modal · baris 477 · turunan dari `StandardModal`
_Modal Dialog Detail & Mekanisme Promosi (StandardModal scrollable dengan ttk.Scrollbar terpadu)._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `scan_product()` | `GET /api/pos/scan` | `pos_router.py:144` scan_product() | pos | goods_receipt_details, goods_receipts, product_stocks, products |

**POSView** — View (halaman) · baris 774 · turunan dari `tk.Frame`
_Tampilan Layar POS Utama Terpadu (Inspirasi Standar Ritel Nasional / Indomaret):_
- Membuka: `CustomerDisplayWindow`, `POSSalesReturnModal`, `ChangeReturnModal`, `ProductSearchModal`, `PromoDetailModal`, `SupervisorOverrideDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `check_pos_qris_status()` | `GET /api/pos/qris/status/{order_id}` | `pos_router.py:926` check_pos_qris_status() | pos | — |
| `checkout()` | `POST /api/pos/checkout` | `pos_router.py:956` pos_checkout() | pos | DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customer_point_mutations, customers, daily_stock_balances, product_stocks, shift_logs, stock_movements, transaction_details, transaction_payments, transactions |
| `generate_pos_qris()` | `POST /api/pos/qris/generate` | `pos_router.py:894` generate_pos_qris() | pos | warehouses_stores |
| `get_customers()` | `GET /api/customers` | `customer_router.py:77` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:53` get_ppn_config() | (semua login) | — |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:716` list_promotions() | (semua login) | PromotionTypeEnum, products, promotions |
| `log_pos_cart_void()` | `POST /api/pos/cart-void-log` | `pos_router.py:2651` create_pos_cart_void_log() | (semua login) | audit_logs |
| `lookup_customer()` | `GET /api/customers/lookup/search` | `customer_router.py:157` lookup_customer() | (semua login) | customers |
| `preview_checkout()` | `POST /api/pos/checkout/preview` | `pos_router.py:826` pos_checkout_preview() | pos | — |
| `scan_product()` | `GET /api/pos/scan` | `pos_router.py:144` scan_product() | pos | goods_receipt_details, goods_receipts, product_stocks, products |

### `desktop/views/pricetag_view.py`

**DashedGridCell** — Kelas lain · baris 410 · turunan dari `tk.Canvas`
_Sel Grid Lembar Kertas A4 dengan garis batas putus-putus (dashed grid line)_

**PriceTagView** — View (halaman) · baris 444 · turunan dari `tk.Frame`
_Modul Cetak Price Tag (Label Harga Rak Barang Minimarket & Supermarket)_
- Membuka: `AddPriceTagQueueDialog`, `PriceTagPrintPreviewDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `clear_completed_price_tags()` | `DELETE /api/products/price-tags/clear-completed` | `product_router.py:679` clear_completed_price_tags() | pricetag_manage | PriceTagStatusEnum, price_tag_queues |
| `delete_price_tag_queue()` | `DELETE /api/products/price-tags/queue/{queue_id}` | `product_router.py:666` delete_price_tag_queue() | pricetag_manage | price_tag_queues |
| `get_customer_tiers_summary()` | `GET /api/customers/tiers/summary` | `customer_router.py:63` get_customer_tiers_summary() | (semua login) | customers |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:53` get_ppn_config() | (semua login) | — |
| `get_price_tag_queue()` | `GET /api/products/price-tags/queue` | `product_router.py:453` get_price_tag_queue() | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:716` list_promotions() | (semua login) | PromotionTypeEnum, products, promotions |
| `mark_price_tags_printed()` | `POST /api/products/price-tags/mark-printed` | `product_router.py:634` mark_price_tags_printed() | pricetag_manage | PriceTagStatusEnum, price_tag_queues |

**PriceTagPrintPreviewDialog** — Dialog / Modal · baris 1417 · turunan dari `StandardModal`
_Modern StandardModal: Dialog Preview Cetak Price Tag._
- Dibuka dari: `PriceTagView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:53` get_ppn_config() | (semua login) | — |

**AddPriceTagQueueDialog** — Dialog / Modal · baris 1665 · turunan dari `ManualQueuePickerMixin, StandardModal`
_Modern StandardModal: Dialog Tambah Produk ke Antrean Cetak Price Tag (Scan Satuan, Kategori, Rak, & Promosi Aktif)._
- Dibuka dari: `PriceTagView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `add_batch_to_price_tag_queue()` | `POST /api/products/price-tags/queue-batch` | `product_router.py:562` add_batch_to_price_tag_queue() | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products |
| `add_to_price_tag_queue()` | `POST /api/products/price-tags/queue` | `product_router.py:531` add_to_price_tag_queue() | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:53` get_ppn_config() | (semua login) | — |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:716` list_promotions() | (semua login) | PromotionTypeEnum, products, promotions |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:29` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1318` search_products_light() | (semua login) | products |

### `desktop/views/procurement_gr_view.py`

**ProcurementGRView** — View (halaman) · baris 85 · turunan dari `SupplierResolverMixin, SearchDebounceMixin, tk.Frame`
_Halaman Penerimaan Barang Supplier (BPB / LPB)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_goods_receipt()` | `POST /api/procurement/receipts` | `procurement_router.py:1632` create_goods_receipt() | purchase_receipt | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, racks_shelves, stock_movements, suppliers, warehouses_stores |
| `get_goods_receipt()` | `GET /api/procurement/receipts/{receipt_id}` | `procurement_router.py:1612` get_goods_receipt_detail() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:1536` list_goods_receipts() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:1041` list_purchase_orders() | purchase_order, purchase_receipt | POStatusEnum, goods_receipts, purchase_order_details, purchase_orders, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_po_view.py`

**ProcurementPOView** — View (halaman) · baris 91 · turunan dari `SupplierResolverMixin, tk.Frame`
_View Manajemen Purchase Order (PO) Supplier dengan Filter, Pagination, & Quick Actions._
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `cancel_purchase_order()` | `PUT /api/procurement/orders/{order_id}/cancel` | `procurement_router.py:1163` cancel_purchase_order() | purchase_order | POStatusEnum, PRStatusEnum, purchase_orders, purchase_requests |
| `create_purchase_order()` | `POST /api/procurement/orders` | `procurement_router.py:1245` create_purchase_order() | purchase_order | POStatusEnum, PRStatusEnum, PaymentTermEnum, products, purchase_order_details, purchase_orders, purchase_requests, suppliers, warehouses_stores |
| `generate_draft_pos()` | `POST /api/procurement/orders/generate-draft` | `procurement_router.py:1114` generate_smart_rop_draft_pos() | purchase_order | — |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:1041` list_purchase_orders() | purchase_order, purchase_receipt | POStatusEnum, goods_receipts, purchase_order_details, purchase_orders, suppliers, users |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:581` list_purchase_requests() | purchase_request, purchase_order | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `submit_draft_purchase_order()` | `PUT /api/procurement/orders/{order_id}/submit` | `procurement_router.py:1208` submit_draft_purchase_order() | purchase_order | POStatusEnum, purchase_orders |

### `desktop/views/procurement_pr_view.py`

**ProcurementPRView** — View (halaman) · baris 78 · turunan dari `SupplierResolverMixin, tk.Frame`
_Halaman Terpisah: Pengajuan Permintaan Pembelian (Purchase Request / PR)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `approve_purchase_request()` | `PUT /api/procurement/requests/{request_id}/approve` | `procurement_router.py:857` approve_purchase_request() | purchase_request_approval | PRStatusEnum, purchase_requests |
| `create_purchase_request()` | `POST /api/procurement/requests` | `procurement_router.py:710` create_purchase_request() | purchase_request | PRStatusEnum, products, purchase_request_details, purchase_requests |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:581` list_purchase_requests() | purchase_request, purchase_order | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_return_view.py`

**ProcurementReturnView** — View (halaman) · baris 71 · turunan dari `SupplierResolverMixin, SearchDebounceMixin, tk.Frame`
_Halaman Terpisah: Retur Pembelian ke Supplier (Purchase Return)_
- Dibuka dari: `ProcurementView`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_purchase_return()` | `POST /api/procurement/returns` | `procurement_router.py:2350` create_purchase_return() | purchase_return | DebtStatusEnum, MovementTypeEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, racks_shelves, stock_movements, suppliers |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:1536` list_goods_receipts() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_purchase_return()` | `GET /api/procurement/returns/{return_id}` | `procurement_router.py:2332` get_purchase_return_detail() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:2228` list_purchase_returns() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_view.py`

**ProcurementView** — View (halaman) · baris 31 · turunan dari `tk.Frame`
_Kelas agregator terpadu Siklus Pengadaan & Pembelian Barang (Supply Chain Management)._
- Membuka: `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`

### `desktop/views/rbac_dialog.py`

**RolePermissionDialog** — Dialog / Modal · baris 257 · turunan dari `StandardModal`
_StandardModal: Dialog Atur Hak Akses Role & Otoritas Form._
- Dibuka dari: `RBACDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_role()` | `POST /api/auth/roles` | `auth_router.py:576` create_role() | settings_rbac | roles |
| `update_role()` | `PUT /api/auth/roles/{role_id}` | `auth_router.py:613` update_role() | settings_rbac | roles, users |

**UserFormDialog** — Dialog / Modal · baris 568 · turunan dari `StandardModal`
_StandardModal: Dialog Form Tambah / Edit Pengguna (non-scrollable, 2 kolom berkelompok)._
- Dibuka dari: `RBACDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_user()` | `POST /api/auth/users` | `auth_router.py:734` create_user() | settings_rbac | roles, users, warehouses_stores |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:527` list_roles() | settings_rbac | roles |
| `update_user()` | `PUT /api/auth/users/{user_id}` | `auth_router.py:869` update_user() | settings_rbac | roles, users, warehouses_stores |

**RBACDialog** — Dialog / Modal · baris 1106 · turunan dari `StandardModal`
_StandardModal: Dialog Manajemen Hak Akses & Pengguna (RBAC)._
- Dibuka dari: `MainWindow`
- Membuka: `RolePermissionDialog`, `UserFormDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `delete_role()` | `DELETE /api/auth/roles/{role_id}` | `auth_router.py:668` delete_role() | settings_rbac | roles, users |
| `delete_user()` | `DELETE /api/auth/users/{user_id}` | `auth_router.py:1059` delete_user() | settings_rbac | roles, users |
| `get_available_permissions()` | `GET /api/auth/permissions/list` | `auth_router.py:522` list_available_permissions() | (semua login) | — |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:527` list_roles() | settings_rbac | roles |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `get_users()` | `GET /api/auth/users` | `auth_router.py:693` list_users() | settings_rbac | users |
| `unlock_user()` | `POST /api/auth/users/{user_id}/unlock` | `auth_router.py:1040` unlock_user() | settings_rbac | users |

### `desktop/views/recalculation_dialog.py`

**InventoryRecalculationDialog** — Dialog / Modal · baris 60 · turunan dari `KPICardMixin, StandardModal`
_Dialog UI Engine Rekalkulasi & Sinkronisasi Saldo Persediaan._
- Dibuka dari: `MainWindow`, `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `recalculate_inventory()` | `POST /api/inventory/recalculate` | `inventory_router.py:3070` recalculate_inventory() | inventory_recalculation | ShiftStatusEnum, shift_logs, warehouses_stores |

### `desktop/views/receipt_dialog.py`

**ReceiptDialog** — Dialog / Modal · baris 17 · turunan dari `StandardModal`
- Dibuka dari: `ClosingArchiveView`, `EODView`, `EOMView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`, `ShiftView`

### `desktop/views/receipt_template_dialog.py`

**ReceiptTemplateDialog** — Dialog / Modal · baris 95 · turunan dari `StandardModal`
_StandardModal: Dialog Pengaturan Tampilan Nota Kasir Thermal (58mm & 80mm)._
- Dibuka dari: `MainWindow`

### `desktop/views/report_attendance_view.py`

**AttendanceDetailModal** — Dialog / Modal · baris 78 · turunan dari `StandardModal`
_Dialog Modal Detail Log Absensi Karyawan._
- Dibuka dari: `ReportAttendanceView`

**ReportAttendanceView** — View (halaman) · baris 118 · turunan dari `tk.Frame`
_Halaman Laporan Rekapitulasi Absensi & Kehadiran Karyawan Retail._
- Membuka: `AttendanceDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_attendance_history()` | `GET /api/attendance/history` | `attendance_router.py:651` get_attendance_history() | (semua login) | AttendanceStatusEnum, employee_attendances, users |
| `get_attendance_staff_options()` | `GET /api/attendance/staff-options` | `attendance_router.py:260` get_hr_staff_options() | attendance_manage, hr_leave_request, hr_leave_approve, settings_rbac | roles, users, warehouses_stores |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:527` list_roles() | settings_rbac | roles |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |

### `desktop/views/report_cart_void_view.py`

**ReportCartVoidView** — View (halaman) · baris 76 · turunan dari `tk.Frame`
_Laporan Read-Only Pembatalan Item / Pengurangan Qty / Batal Keranjang / Hapus Pending POS._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_cart_void_report()` | `GET /api/pos/reports/cart-voids` | `pos_router.py:2711` get_pos_cart_void_report() | eod_z_report, report_sales, report_financial, settings_rbac | audit_logs, users |
| `get_cart_void_report()` | `GET /api/pos/reports/cart-voids` | `pos_router.py:2711` get_pos_cart_void_report() | eod_z_report, report_sales, report_financial, settings_rbac | audit_logs, users |

### `desktop/views/report_cashier_audit_view.py`

**ReportCashierAuditView** — View (halaman) · baris 62 · turunan dari `tk.Frame`
_🔍 View Laporan Audit Kinerja Kasir & Deteksi Anomali Transaksi (Loss Prevention)._
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_cashier_audit()` | `GET /api/dashboard/analytics/cashier-audit` | `dashboard_router.py:1267` get_cashier_audit_analysis() | eod_z_report, report_sales, report_financial, settings_rbac | audit_logs, shift_logs, transactions, users |

### `desktop/views/report_dead_stock_view.py`

**ReportDeadStockView** — View (halaman) · baris 47 · turunan dari `tk.Frame`
_View Laporan Barang Mati & Slow-Moving Inventory (Modal Tertahan)._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_dead_stock()` | `GET /api/dashboard/analytics/dead-stock` | `dashboard_router.py:1096` get_dead_stock_analysis() | report_stock_card, inventory_opname, report_financial | categories, product_avg_costs, product_stocks, products, racks_shelves, transaction_details, transactions, units |

### `desktop/views/report_financial_view.py`

**ReportFinancialView** — View (halaman) · baris 97 · turunan dari `tk.Frame`
_Tampilan Layar 5 Laporan Keuangan Pokok & Catatan Berbasis General Ledger._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_balance_sheet()` | `GET /api/financial/reports/balance-sheet` | `financial_router.py:544` get_balance_sheet_report() | report_financial | — |
| `get_cash_flow_statement()` | `GET /api/financial/reports/cash-flow` | `financial_router.py:606` get_cash_flow_report() | report_financial | — |
| `get_equity_statement()` | `GET /api/financial/reports/equity` | `financial_router.py:593` get_equity_statement_report() | report_financial | — |
| `get_financial_notes()` | `GET /api/financial/reports/notes` | `financial_router.py:635` get_notes_report() | report_financial | — |
| `get_income_statement()` | `GET /api/financial/reports/income-statement` | `financial_router.py:564` get_income_statement_report() | report_financial | — |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `get_trial_balance()` | `GET /api/financial/trial-balance` | `financial_router.py:525` get_trial_balance_report() | accounting_journal, report_financial | — |
| `recalculate_financial_journals()` | `POST /api/financial/recalculate` | `financial_router.py:648` recalculate_financial_reports() | accounting_journal | — |

### `desktop/views/report_kkso_view.py`

**ReportKKSOView** — View (halaman) · baris 50 · turunan dari `KPICardMixin, tk.Frame`
_📑 View Laporan Hasil Stock Opname (KKSO)_
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:1511` get_stock_opname_reconciliation() | inventory_opname, inventory_kkso_report | OpnameStatusEnum, products, stock_opname_items, stock_opname_revisions, stock_opname_sessions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:664` list_stock_opname_sessions() | inventory_opname, inventory_kkso_report | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |

### `desktop/views/report_movement_summary_view.py`

**ReportMovementSummaryView** — View (halaman) · baris 64 · turunan dari `KPICardMixin, tk.Frame`
_📊 View Laporan Rekapitulasi Mutasi Stok Barang (Stock Movement Summary Report)_
- Dibuka dari: `ReportStockOverviewView`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:2587` get_daily_stock_balances_api() | report_stock_card, report_movement_summary, inventory_recalculation | daily_stock_balances, product_stocks, products |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:2884` get_monthly_stock_balances_api() | report_movement_summary, report_stock_card, inventory_recalculation | daily_stock_balances, monthly_stock_balances, products |

### `desktop/views/report_owner_insights_view.py`

**ReportOwnerInsightsView** — View (halaman) · baris 60 · turunan dari `tk.Frame`
_Pusat Keputusan Owner: Target & Event, Promo & Bundling, Jam Sibuk Staf, dan Efisiensi Biaya._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_owner_cost_efficiency()` | `GET /api/dashboard/analytics/cost-efficiency` | `dashboard_router.py:1631` get_owner_cost_efficiency() | report_financial | — |
| `get_owner_promo_advisor()` | `GET /api/dashboard/analytics/promo-advisor` | `dashboard_router.py:1583` get_owner_promo_advisor() | report_sales, report_financial, master_promos | — |
| `get_owner_staffing_heatmap()` | `GET /api/dashboard/analytics/staffing-heatmap` | `dashboard_router.py:1608` get_owner_staffing_heatmap() | report_sales, report_financial, attendance_manage | — |
| `get_owner_target_planner()` | `GET /api/dashboard/analytics/target-planner` | `dashboard_router.py:1560` get_owner_target_planner() | report_sales, report_financial | — |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `save_sales_target()` | `PUT /api/dashboard/analytics/sales-targets` | `dashboard_router.py:1504` upsert_sales_target() | report_financial, settings_profile | sales_targets, warehouses_stores |

### `desktop/views/report_product_abc_view.py`

**ReportProductABCView** — View (halaman) · baris 55 · turunan dari `tk.Frame`
_View Laporan Analisis Pareto ABC & Kontribusi Margin Produk._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_abc_analysis()` | `GET /api/dashboard/analytics/abc-analysis` | `dashboard_router.py:948` get_product_abc_analysis() | report_sales, report_financial | categories, products, transaction_details, transactions, units |

### `desktop/views/report_promo_usage_view.py`

**ReportPromoUsageView** — View (halaman) · baris 74 · turunan dari `tk.Frame`
_Laporan Read-Only Penggunaan Promosi berdasarkan Jenis Promosi & Rentang Tanggal._

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_promo_usage_report()` | `GET /api/pos/reports/promo-usage` | `pos_router.py:2417` get_promo_usage_report() | report_sales | PromotionTypeEnum, customers, products, promotions, transaction_details, transactions, users |
| `get_promo_usage_report()` | `GET /api/pos/reports/promo-usage` | `pos_router.py:2417` get_promo_usage_report() | report_sales | PromotionTypeEnum, customers, products, promotions, transaction_details, transactions, users |

### `desktop/views/report_purchase_bpb_view.py`

**BPBDetailModal** — Dialog / Modal · baris 76 · turunan dari `StandardModal`
_Modal Dialog Rincian Dokumen BPB / LPB (Read-Only)_
- Dibuka dari: `ReportPurchaseBPBView`

**ReportPurchaseBPBView** — View (halaman) · baris 475 · turunan dari `KPICardMixin, tk.Frame`
_Halaman Laporan Pembelian & Penerimaan Barang (BPB / LPB)_
- Membuka: `BPBDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:1536` list_goods_receipts() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_purchase_return_view.py`

**PurchaseReturnDetailModal** — Dialog / Modal · baris 73 · turunan dari `StandardModal`
_Modal Dialog Rincian Dokumen Retur Pembelian ke Supplier (Read-Only)._
- Dibuka dari: `ReportPurchaseReturnView`

**ReportPurchaseReturnView** — View (halaman) · baris 257 · turunan dari `tk.Frame`
_📊 View Laporan Retur Pembelian ke Supplier (Purchase Return Report)_
- Membuka: `DatePickerModal`, `PurchaseReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:2228` list_purchase_returns() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:2228` list_purchase_returns() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:98` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_sales_return_view.py`

**SalesReturnDetailModal** — Dialog / Modal · baris 65 · turunan dari `StandardModal`
_Modal Dialog Rincian Pengembalian Barang Retur Penjualan (Read-Only)._
- Dibuka dari: `ReportSalesReturnView`

**ReportSalesReturnView** — View (halaman) · baris 183 · turunan dari `tk.Frame`
_📊 View Laporan Retur Penjualan Konsumen (Sales Return Report)_
- Membuka: `DatePickerModal`, `SalesReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:4092` list_sales_returns() | pos_return, report_sales_return | products, sales_return_details, sales_returns, transactions, users |
| `get_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:4092` list_sales_returns() | pos_return, report_sales_return | products, sales_return_details, sales_returns, transactions, users |

### `desktop/views/report_sales_view.py`

**SalesDetailModal** — Dialog / Modal · baris 84 · turunan dari `StandardModal`
_Modal Dialog Rincian Dokumen Struk Transaksi Penjualan (Read-Only)_
- Dibuka dari: `ReportSalesView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:3251` get_transaction_receipt() | pos, pos_history, report_sales | PaymentMethodEnum, sales_return_details, sales_returns, transaction_details, transactions |

**ReportSalesView** — View (halaman) · baris 515 · turunan dari `KPICardMixin, ctk.CTkFrame`
_Halaman Laporan Penjualan & Transaksi Kasir Toko_
- Membuka: `SalesDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_all_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:2837` get_sales_by_items_summary() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:1920` list_transactions() | pos_history, report_sales, pos | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:2270` list_transaction_details() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_customers()` | `GET /api/customers` | `customer_router.py:77` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:2837` get_sales_by_items_summary() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:3251` get_transaction_receipt() | pos, pos_history, report_sales | PaymentMethodEnum, sales_return_details, sales_returns, transaction_details, transactions |
| `get_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:1920` list_transactions() | pos_history, report_sales, pos | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:2270` list_transaction_details() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_summary()` | `GET /api/pos/transactions/summary` | `pos_router.py:2087` get_transactions_summary() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:1630` list_shifts() | shift_open, shift_close, eod_z_report, period_archive | PaymentMethodEnum, ShiftStatusEnum, sales_returns, shift_logs, transaction_payments, transactions |

### `desktop/views/report_stock_card_view.py`

**ReportStockCardView** — View (halaman) · baris 70 · turunan dari `KPICardMixin, tk.Frame`
_📋 View Laporan Kartu Stok Persediaan Barang (Inventory Stock Card Report)_
- Dibuka dari: `ReportStockOverviewView`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:2432` get_stock_card() | report_stock_card, inventory_opname | — |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1318` search_products_light() | (semua login) | products |

### `desktop/views/report_stock_overview_view.py`

**ReportStockPositionTab** — View (halaman) · baris 66 · turunan dari `KPICardMixin, tk.Frame`
_📦 Sub-Tab 1: Posisi & Saldo Stok Barang (Current Stock Balance & Valuation Report)_
- Dibuka dari: `ReportStockOverviewView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_categories()` | `GET /api/products/categories` | `product_router.py:41` list_categories() | (semua login) | categories |
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |

**ReportStockOverviewView** — View (halaman) · baris 693 · turunan dari `KPICardMixin, tk.Frame`
_🏢 View Laporan Persediaan & Mutasi Stok Terpadu (Unified Inventory & Stock Report)_
- Membuka: `ReportMovementSummaryView`, `ReportStockCardView`, `ReportStockPositionTab`

### `desktop/views/report_tax_recap_view.py`

**TaxInvoiceStandardModal** — Dialog / Modal · baris 72 · turunan dari `StandardModal`
_Modal Dialog Pratinjau & Cetak Dokumen Faktur Pajak Standar / Komersial._
- Dibuka dari: `ReportTaxRecapView`

**ReportTaxRecapView** — View (halaman) · baris 223 · turunan dari `tk.Frame`
_⚡ Layar Khusus Rekapitulasi PPN & Dokumen e-Faktur Pajak (SPT Masa PPN 1111)._
- Membuka: `DatePickerModal`, `TaxInvoiceStandardModal`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `export_efaktur_csv()` | `GET /api/accounting/efaktur/export-csv` | `accounting_router.py:1045` export_efaktur_csv() | report_tax_recap | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `get_tax_details()` | `GET /api/accounting/tax-details` | `accounting_router.py:848` get_tax_details() | report_tax_recap | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions |

### `desktop/views/searchable_select.py`

**SearchableSelect** — View (halaman) · baris 33 · turunan dari `tk.Frame`
_Searchable dropdown component with live filtering and debounce._
- Dibuka dari: `ManualJournalModal`, `MasterProductView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`

### `desktop/views/shift_view.py`

**ShiftView** — View (halaman) · baris 92 · turunan dari `tk.Frame`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `close_shift()` | `POST /api/shifts/close` | `shift_router.py:932` close_shift() | shift_close | ShiftStatusEnum, shift_logs |
| `get_shift_cash_movements()` | `GET /api/shifts/{shift_id}/cash-movements` | `shift_router.py:654` get_shift_cash_movements() | (semua login) | cash_movements, shift_logs |
| `get_shift_detail()` | `GET /api/shifts/{shift_id}` | `shift_router.py:1525` get_shift_detail() | (semua login) | ShiftStatusEnum, shift_logs, transactions |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:1630` list_shifts() | shift_open, shift_close, eod_z_report, period_archive | PaymentMethodEnum, ShiftStatusEnum, sales_returns, shift_logs, transaction_payments, transactions |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:1433` get_x_report() | (semua login) | ShiftStatusEnum, shift_logs |
| `open_shift()` | `POST /api/shifts/open` | `shift_router.py:356` open_shift() | shift_open, shift_close | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores |
| `reconcile_shift()` | `POST /api/shifts/{shift_id}/reconcile` | `shift_router.py:1097` reconcile_shift() | shift_close, eod_z_report | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores |
| `record_cash_movement()` | `POST /api/shifts/cash-movement` | `shift_router.py:548` record_cash_movement() | shift_cash_move, shift_open, shift_close | CashMovementEnum, ShiftStatusEnum, cash_movements, shift_logs |
| `reopen_shift()` | `POST /api/shifts/{shift_id}/reopen` | `shift_router.py:1203` reopen_shift() | shift_close, eod_z_report | ShiftStatusEnum, daily_closings, shift_logs, transactions, warehouses_stores |

### `desktop/views/shortcuts_dialog.py`

**ShortcutsDialog** — Dialog / Modal · baris 24 · turunan dari `StandardModal`
_Dialog panduan tombol pintas keyboard kasir POS & navigasi sistem._
- Dibuka dari: `MainWindow`, `AboutDialog`

### `desktop/views/standby_dialog.py`

**StandbyDialog** — Dialog / Modal · baris 44 · turunan dari `tk.Toplevel`
_Dialog Mode Siaga / Idle Terminal Lock Screen._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `verify_self()` | `POST /api/auth/verify-self` | `auth_router.py:353` verify_self() | (semua login) | — |
| `verify_supervisor()` | `POST /api/auth/verify-supervisor` | `auth_router.py:490` verify_supervisor() | (semua login) | — |

### `desktop/views/station_config_dialog.py`

**StationConfigDialog** — Dialog / Modal · baris 170 · turunan dari `StandardModal`
_StandardModal: Dialog CRUD Konfigurasi Station POS & Identifikasi Perangkat Keras._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_terminal()` | `POST /api/terminals` | `terminal_router.py:80` create_terminal() | settings_station | pos_terminals, warehouses_stores |
| `delete_terminal()` | `DELETE /api/terminals/{id}` | `terminal_router.py:223` delete_terminal() | settings_station | pos_terminals, shift_logs |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `get_terminals()` | `GET /api/terminals` | `terminal_router.py:16` get_all_terminals() | settings_station | pos_terminals |
| `update_terminal()` | `PUT /api/terminals/{id}` | `terminal_router.py:142` update_terminal() | settings_station | ShiftStatusEnum, pos_terminals, shift_logs, warehouses_stores |

### `desktop/views/store_profile_dialog.py`

**MultilineEntry** — Kelas lain · baris 44 · turunan dari `tk.Text`
_Text Area multi-baris yang kompatibel 100% dengan antarmuka tk.Entry (get, delete, insert)_
- Dibuka dari: `StoreProfileDialog`

**StoreProfileDialog** — Dialog / Modal · baris 96 · turunan dari `StandardModal`
_StandardModal: Dialog Profil Toko & Cabang (Khusus Role Admin / settings_profile)._
- Dibuka dari: `MainWindow`
- Membuka: `MultilineEntry`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `create_store()` | `POST /api/stores` | `store_router.py:410` create_store() | settings_profile | warehouses_stores |
| `get_stores()` | `GET /api/stores` | `store_router.py:380` list_stores() | (semua login) | StoreTypeEnum, warehouses_stores |
| `update_store()` | `PUT /api/stores/{store_id}` | `store_router.py:471` update_store() | settings_profile | warehouses_stores |

### `desktop/views/supervisor_override_dialog.py`

**SupervisorOverrideDialog** — Dialog / Modal · baris 53 · turunan dari `StandardModal`
_Dialog Otorisasi Cepat Supervisor / Asisten Toko._
- Dibuka dari: `MainWindow`, `KKSOReconciliationDialog`, `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `verify_supervisor()` | `POST /api/auth/verify-supervisor` | `auth_router.py:490` verify_supervisor() | (semua login) | — |

### `desktop/views/telegram_config_dialog.py`

**TelegramConfigDialog** — Dialog / Modal · baris 240 · turunan dari `StandardModal`
_StandardModal: Dialog Konfigurasi API Telegram & Penerima Notifikasi._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `generate_telegram_pair_code()` | `POST /api/settings/telegram/pair-code` | `settings_router.py:455` create_telegram_pair_code() | settings_telegram | users |
| `get_telegram_bindings()` | `GET /api/settings/telegram/bindings` | `settings_router.py:418` list_telegram_bindings() | settings_telegram | roles, telegram_bindings, users, warehouses_stores |
| `get_telegram_bot_config()` | `GET /api/settings/telegram/config` | `settings_router.py:345` get_telegram_bot_config() | settings_telegram | roles, users, warehouses_stores |
| `save_telegram_bot_config()` | `PUT /api/settings/telegram/config` | `settings_router.py:378` save_telegram_bot_config() | settings_telegram | telegram_bot_config |
| `toggle_telegram_binding()` | `POST /api/settings/telegram/bindings/{binding_id}/toggle` | `settings_router.py:506` toggle_telegram_binding() | settings_telegram | telegram_bindings, users |

### `desktop/views/view_mixins.py`

**KPICardMixin** — Kelas lain · baris 21
_Mixin komponen terpadu untuk membuat kartu ringkasan metrik (KPI Card)_

**SupplierResolverMixin** — Kelas lain · baris 88
_Mixin terpadu untuk konversi label combobox supplier menjadi ID numerik_

**SearchDebounceMixin** — Kelas lain · baris 107
_Mixin terpadu untuk mendebounce kueri input pencarian teks pada tampilan data master & laporan._

**ManualQueuePickerMixin** — Kelas lain · baris 143
_Mixin bersama untuk modal pilih produk 4-5 tab (AddManualBarcodeDialog &_

| api_client | Endpoint | Fungsi router | Role | Tabel |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:1381` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores |

## 3. Katalog endpoint (kebalikan: endpoint → form yang memakainya)

Gunakan ini sebelum mengubah endpoint: kolom **Dipakai oleh** menunjukkan form yang akan terpengaruh. Kolom **Tabel** = model yang disebut langsung di fungsi router (logika di service/helper tidak ditelusuri).

### `app/routers/accounting_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/accounting/payables` | `list_accounts_payable()` :442 | accounting_ap | accounts_payable, suppliers | — (tidak dipanggil desktop) |
| `GET /api/accounting/payables/{payable_id}` | `get_payable_detail()` :506 | accounting_ap | accounts_payable | — (tidak dipanggil desktop) |
| `POST /api/accounting/payables/{payable_id}/installments` | `pay_accounts_payable_installment()` :525 | accounting_ap | — | InstallmentPaymentModal |
| `GET /api/accounting/receivables` | `list_accounts_receivable()` :541 | accounting_ar | accounts_receivable, customers | — (tidak dipanggil desktop) |
| `GET /api/accounting/receivables/{receivable_id}` | `get_receivable_detail()` :606 | accounting_ar | accounts_receivable | — (tidak dipanggil desktop) |
| `POST /api/accounting/receivables/{receivable_id}/installments` | `pay_accounts_receivable_installment()` :625 | accounting_ar | — | InstallmentPaymentModal |
| `GET /api/accounting/summary` | `get_accounting_summary()` :641 | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable | AccountingAPView, AccountingARView, AccountingLedgerView |
| `GET /api/accounting/tax-summary` | `get_tax_summary()` :696 | report_tax_recap | goods_receipts, purchase_returns, sales_returns, transactions | — (tidak dipanggil desktop) |
| `GET /api/accounting/tax-details` | `get_tax_details()` :848 | report_tax_recap | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions | ReportTaxRecapView |
| `GET /api/accounting/efaktur/export-csv` | `export_efaktur_csv()` :1045 | report_tax_recap | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions | ReportTaxRecapView |
| `POST /api/accounting/journals/manual` | `create_manual_journal_entry()` :1368 | accounting_journal | — | — (tidak dipanggil desktop) |
| `POST /api/accounting/journals/opening-balance` | `create_opening_balance_journal()` :1381 | accounting_opening_balance | — | — (tidak dipanggil desktop) |
| `GET /api/accounting/fixed-assets/summary` | `get_fixed_assets_summary()` :1428 | (publik) | — | — (tidak dipanggil desktop) |
| `POST /api/accounting/fixed-assets/depreciation/post` | `post_fixed_assets_depreciation()` :1650 | (publik) | — | DepreciationPostingModal |
| `GET /api/accounting/fixed-assets` | `list_fixed_assets()` :1678 | (publik) | FixedAssetStatusEnum, fixed_assets | AccountingFixedAssetView |
| `POST /api/accounting/fixed-assets` | `create_fixed_asset()` :1743 | (publik) | DebtStatusEnum, FixedAssetStatusEnum, JournalSourceTypeEnum, accounts_payable, fixed_assets, suppliers | FixedAssetFormModal |
| `GET /api/accounting/fixed-assets/opname/mobile` | `mobile_asset_opname_page()` :2056 | (publik) | — | — (tidak dipanggil desktop) |
| `GET /api/accounting/fixed-assets/opname/sessions` | `list_asset_opname_sessions()` :2068 | (publik) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, warehouses_stores | — (tidak dipanggil desktop) |
| `GET /api/accounting/fixed-assets/opname/active` | `get_active_asset_opname_session()` :2121 | (opsional) | AssetOpnameStatusEnum, fixed_asset_opname_sessions | AssetOpnameDialog |
| `POST /api/accounting/fixed-assets/opname/start` | `start_asset_opname_session()` :2183 | (publik) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, fixed_assets, warehouses_stores | AssetOpnameDialog |
| `GET /api/accounting/fixed-assets/opname/{session_id}` | `get_asset_opname_detail()` :2268 | (opsional) | AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions | AssetOpnameDialog |
| `POST /api/accounting/fixed-assets/opname/{session_id}/scan` | `scan_asset_opname_item()` :2307 | (opsional) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, fixed_assets | AssetOpnameDialog |
| `POST /api/accounting/fixed-assets/opname/{session_id}/decode-image` | `decode_asset_opname_image()` :2378 | (opsional) | AssetOpnameStatusEnum, fixed_asset_opname_sessions | — (tidak dipanggil desktop) |
| `POST /api/accounting/fixed-assets/opname/{session_id}/finalize` | `finalize_asset_opname_session()` :2402 | (publik) | AssetConditionEnum, AssetOpnameStatusEnum, fixed_asset_opname_items, fixed_asset_opname_sessions, fixed_assets | AssetOpnameDialog |
| `POST /api/accounting/fixed-assets/opname/{session_id}/cancel` | `cancel_asset_opname_session()` :2505 | (publik) | AssetOpnameStatusEnum, fixed_asset_opname_sessions | AssetOpnameDialog |
| `PUT /api/accounting/fixed-assets/{asset_id}` | `update_fixed_asset()` :2535 | (publik) | FixedAssetStatusEnum, fixed_assets | FixedAssetFormModal |
| `POST /api/accounting/fixed-assets/{asset_id}/dispose` | `dispose_fixed_asset()` :2598 | (publik) | fixed_assets | AssetDisposalModal |
| `DELETE /api/accounting/fixed-assets/{asset_id}` | `delete_fixed_asset()` :2635 | (publik) | JournalSourceTypeEnum, fixed_assets, journal_entries | AccountingFixedAssetView |

### `app/routers/attendance_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/attendance/staff-options` | `get_hr_staff_options()` :260 | attendance_manage, hr_leave_request, hr_leave_approve, settings_rbac | roles, users, warehouses_stores | AttendanceView, EmployeeIdCardView, ReportAttendanceView |
| `POST /api/attendance/scan` | `scan_employee_attendance()` :383 | (semua login) | AttendanceStatusEnum, employee_attendances, employee_schedules | AttendanceView |
| `POST /api/attendance/manual` | `upsert_manual_attendance()` :552 | attendance_manage, hr_leave_approve, settings_rbac | AttendanceStatusEnum, employee_attendances, users | ManualAttendanceModal |
| `GET /api/attendance/history` | `get_attendance_history()` :651 | (semua login) | AttendanceStatusEnum, employee_attendances, users | AttendanceView, ReportAttendanceView |
| `GET /api/attendance/today-summary` | `get_today_attendance_summary()` :745 | (semua login) | AttendanceStatusEnum, employee_attendances, users | AttendanceView |
| `GET /api/attendance/qr-code/{user_id}` | `generate_user_qr_code()` :795 | (semua login) | users | — (tidak dipanggil desktop) |
| `GET /api/attendance/shifts/presets` | `get_shift_presets()` :831 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/attendance/schedules/conflicts` | `get_schedule_conflicts()` :837 | attendance_manage, hr_leave_approve, settings_rbac | RequestStatusEnum, employee_leaves, employee_schedules | — (tidak dipanggil desktop) |
| `GET /api/attendance/schedules` | `get_schedules()` :886 | (semua login) | employee_schedules, users | BatchScheduleModal, EmployeeScheduleView |
| `POST /api/attendance/schedules` | `create_batch_schedules()` :1002 | attendance_manage, settings_rbac | employee_schedules, users | BatchScheduleModal |
| `POST /api/attendance/schedules/copy-week` | `copy_week_schedules()` :1092 | attendance_manage, settings_rbac | employee_schedules | CopyWeekModal |
| `PUT /api/attendance/schedules/{schedule_id}` | `update_schedule()` :1162 | attendance_manage, settings_rbac | employee_schedules | EditScheduleModal |
| `DELETE /api/attendance/schedules/{schedule_id}` | `delete_schedule()` :1206 | attendance_manage, settings_rbac | employee_schedules | — (tidak dipanggil desktop) |
| `POST /api/attendance/schedules/batch-delete` | `batch_delete_schedules()` :1223 | attendance_manage, settings_rbac | employee_schedules | EmployeeScheduleView |
| `GET /api/attendance/leaves` | `get_leaves()` :1373 | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | employee_leaves, users | EmployeeLeaveView |
| `GET /api/attendance/leaves/quota/{user_id}` | `get_user_leave_quota()` :1433 | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | users | EmployeeLeaveView, LeaveRequestModal |
| `PUT /api/attendance/leaves/quota/{user_id}` | `update_user_leave_quota()` :1462 | hr_leave_approve, settings_rbac | users | EmployeeLeaveView |
| `POST /api/attendance/leaves` | `create_leave_request()` :1489 | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | LeaveTypeEnum, RequestStatusEnum, employee_leaves, users | LeaveRequestModal |
| `POST /api/attendance/leaves/{leave_id}/approve` | `approve_leave_request()` :1573 | hr_leave_approve, settings_rbac | LeaveTypeEnum, RequestStatusEnum, employee_leaves, users | EmployeeLeaveView |
| `POST /api/attendance/leaves/{leave_id}/reject` | `reject_leave_request()` :1617 | hr_leave_approve, settings_rbac | RequestStatusEnum, employee_leaves | EmployeeLeaveView |
| `POST /api/attendance/leaves/{leave_id}/cancel` | `cancel_leave_request()` :1646 | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | RequestStatusEnum, employee_leaves | EmployeeLeaveView |
| `GET /api/attendance/overtimes` | `get_overtimes()` :1685 | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | employee_overtimes, users | EmployeeLeaveView |
| `POST /api/attendance/overtimes` | `create_overtime_request()` :1742 | hr_leave_request, hr_leave_approve, attendance_manage, settings_rbac | RequestStatusEnum, employee_overtimes, users | OvertimeRequestModal |
| `POST /api/attendance/overtimes/{ot_id}/approve` | `approve_overtime_request()` :1795 | hr_leave_approve, settings_rbac | RequestStatusEnum, employee_overtimes | EmployeeLeaveView |
| `POST /api/attendance/overtimes/{ot_id}/reject` | `reject_overtime_request()` :1826 | hr_leave_approve, settings_rbac | RequestStatusEnum, employee_overtimes | EmployeeLeaveView |

### `app/routers/auth_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/auth/login` | `login()` :129 | (publik) | users | LoginDialog |
| `POST /api/auth/token` | `login_form()` :215 | (publik) | — | — (tidak dipanggil desktop) |
| `POST /api/auth/logout` | `logout()` :219 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/auth/me` | `get_me()` :230 | (semua login) | — | — (tidak dipanggil desktop) |
| `POST /api/auth/change-password` | `change_own_password()` :298 | (semua login) | — | MainWindow |
| `POST /api/auth/verify-admin` | `verify_admin()` :328 | settings_database_reset | — | BackupRestoreDialog |
| `POST /api/auth/verify-self` | `verify_self()` :353 | (semua login) | — | StandbyDialog |
| `POST /api/auth/verify-supervisor` | `verify_supervisor()` :490 | (semua login) | — | StandbyDialog, SupervisorOverrideDialog |
| `GET /api/auth/permissions/list` | `list_available_permissions()` :522 | (semua login) | — | RBACDialog |
| `GET /api/auth/roles` | `list_roles()` :527 | settings_rbac | roles | RBACDialog, ReportAttendanceView, UserFormDialog |
| `POST /api/auth/roles` | `create_role()` :576 | settings_rbac | roles | RolePermissionDialog |
| `PUT /api/auth/roles/{role_id}` | `update_role()` :613 | settings_rbac | roles, users | RolePermissionDialog |
| `DELETE /api/auth/roles/{role_id}` | `delete_role()` :668 | settings_rbac | roles, users | RBACDialog |
| `GET /api/auth/users` | `list_users()` :693 | settings_rbac | users | AttendanceView, EmployeeIdCardView, RBACDialog |
| `POST /api/auth/users` | `create_user()` :734 | settings_rbac | roles, users, warehouses_stores | UserFormDialog |
| `PUT /api/auth/users/{user_id}` | `update_user()` :869 | settings_rbac | roles, users, warehouses_stores | UserFormDialog |
| `PUT /api/auth/users/{user_id}/photo` | `update_user_photo()` :1017 | attendance_manage, settings_rbac | users | EmployeeIdCardView |
| `POST /api/auth/users/{user_id}/unlock` | `unlock_user()` :1040 | settings_rbac | users | RBACDialog |
| `DELETE /api/auth/users/{user_id}` | `delete_user()` :1059 | settings_rbac | roles, users | RBACDialog |

### `app/routers/customer_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/customers/tiers/summary` | `get_customer_tiers_summary()` :63 | (semua login) | customers | PriceTagView |
| `GET /api/customers` | `list_customers()` :77 | (semua login) | CustomerTierEnum, customers | MasterCustomerView, POSView, ReportSalesView |
| `GET /api/customers/lookup/search` | `lookup_customer()` :157 | (semua login) | customers | POSView |
| `GET /api/customers/next-code` | `get_next_customer_code()` :187 | (semua login) | — | MasterCustomerView |
| `GET /api/customers/{customer_id}` | `get_customer_detail()` :196 | (semua login) | customers | — (tidak dipanggil desktop) |
| `POST /api/customers` | `create_customer()` :209 | master_customers | CustomerTierEnum, customer_audit_logs, customers, users | MasterCustomerView |
| `PUT /api/customers/{customer_id}` | `update_customer()` :368 | master_customers | CustomerTierEnum, DebtStatusEnum, accounts_receivable, customer_audit_logs, customer_point_mutations, customers | MasterCustomerView |
| `DELETE /api/customers/{customer_id}` | `delete_customer()` :564 | master_customers | DebtStatusEnum, accounts_receivable, customer_audit_logs, customers | MasterCustomerView |
| `POST /api/customers/{customer_id}/adjust-points` | `adjust_customer_points()` :622 | customer_points_adjust | customer_point_mutations, customers, users | MasterCustomerView |
| `GET /api/customers/{customer_id}/point-mutations` | `get_customer_point_mutations()` :681 | master_customers, pos | customer_point_mutations, customers | MasterCustomerView |
| `POST /api/customers/{customer_id}/recalculate-stats` | `recalculate_customer_stats()` :819 | customer_points_adjust | customers | — (tidak dipanggil desktop) |
| `POST /api/customers/recalculate-all` | `recalculate_all_customers_stats()` :980 | customer_points_adjust | — | MasterCustomerView |

### `app/routers/dashboard_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/dashboard/summary` | `get_dashboard_summary()` :380 | dashboard_analytics | CashMovementEnum, DebtStatusEnum, PriceTagStatusEnum, ShiftStatusEnum, accounts_payable, accounts_receivable, cash_movements, categories, goods_receipt_details, goods_receipts, price_tag_queues, product_stocks, products, roles, sales_returns, shift_logs, transaction_details, transactions | DashboardView |
| `GET /api/dashboard/analytics/abc-analysis` | `get_product_abc_analysis()` :948 | report_sales, report_financial | categories, products, transaction_details, transactions, units | ReportProductABCView |
| `GET /api/dashboard/analytics/dead-stock` | `get_dead_stock_analysis()` :1096 | report_stock_card, inventory_opname, report_financial | categories, product_avg_costs, product_stocks, products, racks_shelves, transaction_details, transactions, units | ReportDeadStockView |
| `GET /api/dashboard/analytics/cashier-audit` | `get_cashier_audit_analysis()` :1267 | eod_z_report, report_sales, report_financial, settings_rbac | audit_logs, shift_logs, transactions, users | ReportCashierAuditView |
| `GET /api/dashboard/analytics/expiring-batches` | `get_expiring_batches_report()` :1449 | report_stock_card, inventory_opname, report_financial | — | — (tidak dipanggil desktop) |
| `GET /api/dashboard/analytics/sales-targets` | `get_sales_targets()` :1470 | dashboard_analytics, report_sales, report_financial | sales_targets | — (tidak dipanggil desktop) |
| `PUT /api/dashboard/analytics/sales-targets` | `upsert_sales_target()` :1504 | report_financial, settings_profile | sales_targets, warehouses_stores | ReportOwnerInsightsView |
| `GET /api/dashboard/analytics/target-planner` | `get_owner_target_planner()` :1560 | report_sales, report_financial | — | ReportOwnerInsightsView |
| `GET /api/dashboard/analytics/promo-advisor` | `get_owner_promo_advisor()` :1583 | report_sales, report_financial, master_promos | — | ReportOwnerInsightsView |
| `GET /api/dashboard/analytics/staffing-heatmap` | `get_owner_staffing_heatmap()` :1608 | report_sales, report_financial, attendance_manage | — | ReportOwnerInsightsView |
| `GET /api/dashboard/analytics/cost-efficiency` | `get_owner_cost_efficiency()` :1631 | report_financial | — | ReportOwnerInsightsView |

### `app/routers/eod_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/eod/close-day` | `close_the_day()` :318 | eod_z_report | CashMovementEnum, ClosingStatusEnum, PaymentMethodEnum, ShiftStatusEnum, cash_movements, daily_closings, sales_returns, shift_logs, transaction_details, transactions, warehouses_stores | EODView |
| `POST /api/eod/reopen-day` | `reopen_the_day()` :730 | eod_z_report | JournalSourceTypeEnum, daily_closings, daily_stock_balances, journal_entries, transactions, warehouses_stores | EODView |
| `GET /api/eod/pending-status` | `get_pending_eod_status()` :844 | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions | EODView, MainWindow |
| `GET /api/eod/pending-dates` | `get_pending_eod_dates()` :1014 | (semua login) | — | — (tidak dipanggil desktop) |
| `GET /api/eod/history` | `list_daily_closings()` :1026 | eod_z_report, period_archive | daily_closings | ClosingArchiveView, EODView |
| `GET /api/eod/{closing_no}` | `get_z_report()` :1064 | eod_z_report, period_archive | daily_closings, shift_logs, transactions | ClosingArchiveView, EODView |
| `GET /api/eod/monthly/preview` | `preview_monthly_closing()` :1139 | eom_closing, period_archive | daily_closings, monthly_closings, shift_logs, transactions, warehouses_stores | EOMView |
| `POST /api/eod/close-month` | `close_the_month()` :1253 | eom_closing | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, shift_logs, transactions, warehouses_stores | EOMView |
| `POST /api/eod/reopen-month` | `reopen_the_month()` :1556 | eom_closing | FixedAssetStatusEnum, JournalSourceTypeEnum, daily_closings, fixed_assets, journal_entries, monthly_closings, monthly_stock_balances, warehouses_stores | EOMView |
| `GET /api/eod/monthly/history` | `list_monthly_closings()` :1707 | eom_closing, period_archive | monthly_closings | ClosingArchiveView, EOMView |
| `GET /api/eod/monthly-report/{closing_no}` | `get_monthly_report()` :1753 | eom_closing, period_archive | monthly_closings | ClosingArchiveView, EOMView |

### `app/routers/financial_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/financial/coa` | `get_chart_of_accounts()` :100 | accounting_coa, accounting_journal, accounting_opening_balance | AccountTypeEnum, accounts | AccountingCoAView, AccountingJournalView, AccountingOpeningBalanceModal, AccountingOpeningBalanceView, ManualJournalModal, OpeningBalanceLogicMixin |
| `POST /api/financial/coa` | `create_chart_of_account()` :130 | accounting_coa | AccountTypeEnum, NormalBalanceEnum, accounts | AccountFormModal |
| `PUT /api/financial/coa/{account_id}` | `update_chart_of_account()` :188 | accounting_coa | accounts | AccountFormModal |
| `DELETE /api/financial/coa/{account_id}` | `delete_chart_of_account()` :227 | accounting_coa | accounts, journal_lines | AccountingCoAView |
| `GET /api/financial/journal` | `list_journals()` :256 | accounting_journal | JournalSourceTypeEnum, journal_entries, journal_lines | AccountingJournalView |
| `GET /api/financial/journal/{identifier}` | `get_journal_detail()` :329 | accounting_journal | journal_entries, journal_lines | — (tidak dipanggil desktop) |
| `POST /api/financial/journal` | `create_manual_journal()` :350 | accounting_journal | JournalSourceTypeEnum, warehouses_stores | ManualJournalModal |
| `GET /api/financial/opening-balance` | `get_opening_balance()` :409 | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, journal_lines | AccountingOpeningBalanceModal, AccountingOpeningBalanceView, OpeningBalanceLogicMixin |
| `POST /api/financial/opening-balance` | `set_opening_balance()` :455 | accounting_opening_balance | JournalEntryStatusEnum, JournalSourceTypeEnum, journal_entries, warehouses_stores | AccountingOpeningBalanceModal, AccountingOpeningBalanceView, OpeningBalanceLogicMixin |
| `GET /api/financial/trial-balance` | `get_trial_balance_report()` :525 | accounting_journal, report_financial | — | ReportFinancialView |
| `GET /api/financial/reports/balance-sheet` | `get_balance_sheet_report()` :544 | report_financial | — | ReportFinancialView |
| `GET /api/financial/reports/income-statement` | `get_income_statement_report()` :564 | report_financial | — | ReportFinancialView |
| `GET /api/financial/reports/equity` | `get_equity_statement_report()` :593 | report_financial | — | ReportFinancialView |
| `GET /api/financial/reports/cash-flow` | `get_cash_flow_report()` :606 | report_financial | — | ReportFinancialView |
| `GET /api/financial/reports/notes` | `get_notes_report()` :635 | report_financial | — | ReportFinancialView |
| `POST /api/financial/recalculate` | `recalculate_financial_reports()` :648 | accounting_journal | — | ReportFinancialView |

### `app/routers/inventory_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/inventory/opname/start` | `start_stock_opname_session()` :398 | inventory_opname_start | OpnameStatusEnum, OpnameTypeEnum, categories, product_stocks, products, racks_shelves, stock_opname_items, stock_opname_sessions, warehouses_stores | StartKKSODialog |
| `GET /api/inventory/opname/active` | `get_active_stock_opname_session()` :584 | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | InventoryView |
| `GET /api/inventory/opname/sessions` | `list_stock_opname_sessions()` :664 | inventory_opname, inventory_kkso_report | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | ReportKKSOView |
| `GET /api/inventory/opname/{session_id}` | `get_stock_opname_detail()` :772 | (opsional) | categories, products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/count` | `submit_stock_opname_counts()` :874 | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/add-item` | `add_product_to_stock_opname()` :1049 | (opsional) | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/complete-warehouse` | `complete_warehouse_opname_phase()` :1263 | (opsional) | — | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/complete-display` | `complete_display_opname_phase()` :1281 | (opsional) | — | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/lock-draft` | `lock_stock_opname_to_draft()` :1299 | inventory_opname_count | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `POST /api/inventory/opname/{session_id}/revisions` | `submit_stock_opname_revision()` :1337 | inventory_opname_count | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSORevisionDialog |
| `GET /api/inventory/opname/{session_id}/revisions` | `get_stock_opname_revisions()` :1464 | inventory_opname, inventory_kkso_report | stock_opname_revisions, stock_opname_sessions | KKSORevisionHistoryDialog |
| `GET /api/inventory/opname/{session_id}/reconciliation` | `get_stock_opname_reconciliation()` :1511 | inventory_opname, inventory_kkso_report | OpnameStatusEnum, products, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSOReconciliationDialog, ReportKKSOView |
| `POST /api/inventory/opname/{session_id}/finalize` | `finalize_stock_opname_session()` :1717 | inventory_opname_finalize | MovementTypeEnum, OpnameStatusEnum, daily_stock_balances, product_avg_costs, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions | KKSOReconciliationDialog |
| `POST /api/inventory/opname/{session_id}/cancel` | `cancel_stock_opname_session()` :1968 | inventory_opname_cancel | OpnameStatusEnum, stock_opname_sessions | InventoryView |
| `POST /api/inventory/stock-opname` | `stock_opname()` :1994 | inventory_opname_finalize | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, racks_shelves, stock_movements, stock_opname_sessions, warehouses_stores | InventoryView |
| `GET /api/inventory/movements` | `list_stock_movements()` :2106 | report_stock_card, report_movement_summary, inventory_opname, inventory_recalculation | MovementTypeEnum, stock_movements | — (tidak dipanggil desktop) |
| `GET /api/inventory/low-stock-alerts` | `get_low_stock_alerts()` :2230 | (semua login) | product_stocks, products | InventoryView |
| `POST /api/inventory/opname/{session_id}/decode-image` | `decode_opname_barcode_image()` :2370 | (opsional) | stock_opname_sessions | — (tidak dipanggil desktop) |
| `GET /api/inventory/mobile/opname` | `get_mobile_opname_page()` :2390 | (publik) | — | — (tidak dipanggil desktop) |
| `GET /api/inventory/server-info` | `get_server_network_info()` :2401 | (semua login) | — | AssetOpnameDialog, KKSOQRCodeDialog |
| `GET /api/inventory/stock-card` | `get_stock_card()` :2432 | report_stock_card, inventory_opname | — | ReportStockCardView |
| `GET /api/inventory/daily-balances` | `get_daily_stock_balances_api()` :2587 | report_stock_card, report_movement_summary, inventory_recalculation | daily_stock_balances, product_stocks, products | ReportMovementSummaryView |
| `GET /api/inventory/monthly-balances` | `get_monthly_stock_balances_api()` :2884 | report_movement_summary, report_stock_card, inventory_recalculation | daily_stock_balances, monthly_stock_balances, products | ReportMovementSummaryView |
| `POST /api/inventory/recalculate` | `recalculate_inventory()` :3070 | inventory_recalculation | ShiftStatusEnum, shift_logs, warehouses_stores | InventoryRecalculationDialog |

### `app/routers/license_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `POST /api/license/activate` | `activate_license()` :70 | settings_profile | — | ActivationDialog |
| `POST /api/license/verify` | `verify_license()` :144 | (publik) | — | — (tidak dipanggil desktop) |

### `app/routers/pos_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/pos/scan` | `scan_product()` :144 | pos | goods_receipt_details, goods_receipts, product_stocks, products | POSView, PromoDetailModal |
| `POST /api/pos/checkout/preview` | `pos_checkout_preview()` :826 | pos | — | POSView |
| `POST /api/pos/qris/generate` | `generate_pos_qris()` :894 | pos | warehouses_stores | POSView |
| `GET /api/pos/qris/status/{order_id}` | `check_pos_qris_status()` :926 | pos | — | POSView |
| `POST /api/pos/qris/simulate/{order_id}` | `simulate_pos_qris_pay()` :937 | pos | — | — (tidak dipanggil desktop) |
| `POST /api/pos/checkout` | `pos_checkout()` :956 | pos | DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customer_point_mutations, customers, daily_stock_balances, product_stocks, shift_logs, stock_movements, transaction_details, transaction_payments, transactions | POSView |
| `GET /api/pos/transactions` | `list_transactions()` :1920 | pos_history, report_sales, pos | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/summary` | `get_transactions_summary()` :2087 | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/details` | `list_transaction_details()` :2270 | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/reports/promo-usage` | `get_promo_usage_report()` :2417 | report_sales | PromotionTypeEnum, customers, products, promotions, transaction_details, transactions, users | ReportPromoUsageView |
| `POST /api/pos/cart-void-log` | `create_pos_cart_void_log()` :2651 | (semua login) | audit_logs | POSView |
| `GET /api/pos/reports/cart-voids` | `get_pos_cart_void_report()` :2711 | eod_z_report, report_sales, report_financial, settings_rbac | audit_logs, users | ReportCartVoidView |
| `GET /api/pos/transactions/items-summary` | `get_sales_by_items_summary()` :2837 | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `GET /api/pos/transactions/{transaction_no}` | `get_transaction_receipt()` :3251 | pos, pos_history, report_sales | PaymentMethodEnum, sales_return_details, sales_returns, transaction_details, transactions | POSSalesReturnView, ReportSalesView, SalesDetailModal |
| `POST /api/pos/return` | `pos_sales_return()` :3409 | pos_return | DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customer_point_mutations, customers, daily_stock_balances, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transaction_details, transactions | POSSalesReturnView |
| `GET /api/pos/returns` | `list_sales_returns()` :4092 | pos_return, report_sales_return | products, sales_return_details, sales_returns, transactions, users | ReportSalesReturnView |

### `app/routers/procurement_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/procurement/suppliers` | `list_suppliers()` :98 | (semua login) | POStatusEnum, products, purchase_orders, suppliers | FixedAssetFormModal, MasterProductView, MasterSupplierView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReportPurchaseBPBView, ReportPurchaseReturnView |
| `GET /api/procurement/suppliers/{supplier_id}` | `get_supplier()` :205 | (semua login) | POStatusEnum, products, purchase_orders, suppliers | — (tidak dipanggil desktop) |
| `POST /api/procurement/suppliers` | `create_supplier()` :223 | master_suppliers | supplier_audit_logs, suppliers | MasterSupplierView |
| `PUT /api/procurement/suppliers/{supplier_id}` | `update_supplier()` :290 | master_suppliers | supplier_audit_logs, suppliers | MasterSupplierView |
| `DELETE /api/procurement/suppliers/{supplier_id}` | `delete_supplier()` :376 | master_suppliers | DebtStatusEnum, POStatusEnum, accounts_payable, purchase_orders, supplier_audit_logs, suppliers | MasterSupplierView |
| `GET /api/procurement/suppliers/{supplier_id}/audit-logs` | `get_supplier_audit_logs()` :429 | master_suppliers | supplier_audit_logs, suppliers | — (tidak dipanggil desktop) |
| `GET /api/procurement/requests` | `list_purchase_requests()` :581 | purchase_request, purchase_order | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users | ProcurementPOView, ProcurementPRView |
| `POST /api/procurement/requests` | `create_purchase_request()` :710 | purchase_request | PRStatusEnum, products, purchase_request_details, purchase_requests | ProcurementPRView |
| `PUT /api/procurement/requests/{request_id}/approve` | `approve_purchase_request()` :857 | purchase_request_approval | PRStatusEnum, purchase_requests | ProcurementPRView |
| `GET /api/procurement/orders` | `list_purchase_orders()` :1041 | purchase_order, purchase_receipt | POStatusEnum, goods_receipts, purchase_order_details, purchase_orders, suppliers, users | ProcurementGRView, ProcurementPOView |
| `POST /api/procurement/orders/generate-draft` | `generate_smart_rop_draft_pos()` :1114 | purchase_order | — | ProcurementPOView |
| `GET /api/procurement/orders/{order_id}` | `get_purchase_order_detail()` :1144 | purchase_order, purchase_receipt | purchase_order_details, purchase_orders | — (tidak dipanggil desktop) |
| `PUT /api/procurement/orders/{order_id}/cancel` | `cancel_purchase_order()` :1163 | purchase_order | POStatusEnum, PRStatusEnum, purchase_orders, purchase_requests | ProcurementPOView |
| `PUT /api/procurement/orders/{order_id}/submit` | `submit_draft_purchase_order()` :1208 | purchase_order | POStatusEnum, purchase_orders | ProcurementPOView |
| `POST /api/procurement/orders` | `create_purchase_order()` :1245 | purchase_order | POStatusEnum, PRStatusEnum, PaymentTermEnum, products, purchase_order_details, purchase_orders, purchase_requests, suppliers, warehouses_stores | ProcurementPOView |
| `GET /api/procurement/receipts` | `list_goods_receipts()` :1536 | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers | ProcurementGRView, ProcurementReturnView, ReportPurchaseBPBView |
| `GET /api/procurement/receipts/{receipt_id}` | `get_goods_receipt_detail()` :1612 | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts | ProcurementGRView |
| `POST /api/procurement/receipts` | `create_goods_receipt()` :1632 | purchase_receipt | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, racks_shelves, stock_movements, suppliers, warehouses_stores | ProcurementGRView |
| `GET /api/procurement/returns` | `list_purchase_returns()` :2228 | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users | ProcurementReturnView, ReportPurchaseReturnView |
| `GET /api/procurement/returns/{return_id}` | `get_purchase_return_detail()` :2332 | purchase_return, report_purchase_return | purchase_return_details, purchase_returns | ProcurementReturnView |
| `POST /api/procurement/returns` | `create_purchase_return()` :2350 | purchase_return | DebtStatusEnum, MovementTypeEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, racks_shelves, stock_movements, suppliers | ProcurementReturnView |

### `app/routers/product_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/products/categories` | `list_categories()` :41 | (semua login) | categories | AddManualBarcodeDialog, AddPriceTagQueueDialog, InventoryView, MasterCategoryView, MasterProductView, MasterPromoView, ReportSalesView, ReportStockPositionTab |
| `POST /api/products/categories` | `create_category()` :82 | master_categories | categories, category_audit_logs | MasterCategoryView |
| `PUT /api/products/categories/{cat_id}` | `update_category()` :138 | master_categories | categories, category_audit_logs, products | MasterCategoryView |
| `DELETE /api/products/categories/{cat_id}` | `delete_category()` :231 | master_categories | categories, category_audit_logs, products | MasterCategoryView |
| `GET /api/products/units` | `list_units()` :268 | (semua login) | units | MasterProductView, MasterUnitView |
| `POST /api/products/units` | `create_unit()` :308 | master_units | units | MasterUnitView |
| `PUT /api/products/units/{unit_id}` | `update_unit()` :348 | master_units | products, units | MasterUnitView |
| `DELETE /api/products/units/{unit_id}` | `delete_unit()` :421 | master_units | products, units | MasterUnitView |
| `GET /api/products/price-tags/queue` | `get_price_tag_queue()` :453 | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products | PriceTagView |
| `POST /api/products/price-tags/queue` | `add_to_price_tag_queue()` :531 | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products | AddPriceTagQueueDialog |
| `POST /api/products/price-tags/queue-batch` | `add_batch_to_price_tag_queue()` :562 | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products | AddPriceTagQueueDialog |
| `POST /api/products/price-tags/mark-printed` | `mark_price_tags_printed()` :634 | pricetag_manage | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `DELETE /api/products/price-tags/queue/{queue_id}` | `delete_price_tag_queue()` :666 | pricetag_manage | price_tag_queues | PriceTagView |
| `DELETE /api/products/price-tags/clear-completed` | `clear_completed_price_tags()` :679 | pricetag_manage | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `GET /api/products/units/list` | `list_standard_units()` :706 | (semua login) | units | — (tidak dipanggil desktop) |
| `GET /api/products/promotions/list` | `list_promotions()` :716 | (semua login) | PromotionTypeEnum, products, promotions | AddManualBarcodeDialog, AddPriceTagQueueDialog, MasterPromoView, POSView, PriceTagView |
| `POST /api/products/promotions/simulate` | `simulate_promotion()` :804 | master_promos, master_products_price | products | MasterPromoView |
| `POST /api/products/promotions` | `create_promotion()` :977 | master_promos | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions | MasterPromoView |
| `PUT /api/products/promotions/{promo_id}` | `update_promotion()` :1149 | master_promos | PromotionTypeEnum, products, promotions | MasterPromoView |
| `DELETE /api/products/promotions/{promo_id}` | `delete_promotion()` :1286 | master_promos | promotions | MasterPromoView |
| `GET /api/products/next-code` | `get_next_product_code()` :1302 | (semua login) | products | MasterProductView |
| `GET /api/products/search` | `search_products_light()` :1318 | (semua login) | products | AddManualBarcodeDialog, AddPriceTagQueueDialog, MasterPromoView, ReportStockCardView |
| `GET /api/products` | `list_products()` :1381 | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, units, warehouses_stores | AddManualBarcodeDialog, AddPriceTagQueueDialog, InventoryView, ManualQueuePickerMixin, MasterProductView, MasterPromoView, POSView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProductSearchModal, ReportStockCardView, ReportStockPositionTab |
| `GET /api/products/{product_id}` | `get_product()` :1972 | (semua login) | — | — (tidak dipanggil desktop) |
| `POST /api/products` | `create_product()` :1982 | master_products | MovementTypeEnum, categories, product_stocks, products, stock_movements, units, warehouses_stores | MasterProductView |
| `PUT /api/products/{product_id}` | `update_product()` :2207 | master_products | PriceTagStatusEnum, price_tag_queues, product_price_histories, products, units | MasterProductView |
| `DELETE /api/products/{product_id}` | `delete_product()` :2391 | master_products | product_stocks, products | MasterProductView |
| `POST /api/products/bulk-set-taxable` | `bulk_set_product_taxable()` :2442 | master_products, master_categories | categories, category_audit_logs, products | — (tidak dipanggil desktop) |
| `POST /api/products/bulk-import` | `bulk_import_products()` :2540 | master_products | MovementTypeEnum, PriceTagStatusEnum, categories, price_tag_queues, product_price_histories, product_stocks, products, racks_shelves, stock_movements, suppliers, units | MasterProductView |

### `app/routers/settings_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/settings/ppn` | `get_ppn_config()` :53 | (semua login) | — | AddPriceTagQueueDialog, MasterProductView, POSView, PriceTagPrintPreviewDialog, PriceTagView |
| `POST /api/settings/factory-reset` | `execute_database_factory_reset()` :72 | settings_database_reset | ShiftStatusEnum, shift_logs | DatabaseResetDialog |
| `GET /api/settings/telegram/config` | `get_telegram_bot_config()` :345 | settings_telegram | roles, users, warehouses_stores | TelegramConfigDialog |
| `PUT /api/settings/telegram/config` | `save_telegram_bot_config()` :378 | settings_telegram | telegram_bot_config | TelegramConfigDialog |
| `GET /api/settings/telegram/bindings` | `list_telegram_bindings()` :418 | settings_telegram | roles, telegram_bindings, users, warehouses_stores | TelegramConfigDialog |
| `POST /api/settings/telegram/pair-code` | `create_telegram_pair_code()` :455 | settings_telegram | users | TelegramConfigDialog |
| `POST /api/settings/telegram/bindings/{binding_id}/toggle` | `toggle_telegram_binding()` :506 | settings_telegram | telegram_bindings, users | TelegramConfigDialog |

### `app/routers/shift_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/shifts/active` | `get_active_shift()` :266 | (semua login) | ShiftStatusEnum, shift_logs | MainWindow |
| `POST /api/shifts/open` | `open_shift()` :356 | shift_open, shift_close | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores | ShiftView |
| `GET /api/shifts/cash-movements/categories` | `get_cash_movement_categories()` :524 | (semua login) | — | — (tidak dipanggil desktop) |
| `POST /api/shifts/cash-movement` | `record_cash_movement()` :548 | shift_cash_move, shift_open, shift_close | CashMovementEnum, ShiftStatusEnum, cash_movements, shift_logs | ShiftView |
| `GET /api/shifts/{shift_id}/cash-movements` | `get_shift_cash_movements()` :654 | (semua login) | cash_movements, shift_logs | ShiftView |
| `GET /api/shifts/cash-movements/history` | `list_cash_movements_history()` :694 | shift_cash_move, shift_open, shift_close | CashMovementEnum, cash_movements, shift_logs | — (tidak dipanggil desktop) |
| `POST /api/shifts/close` | `close_shift()` :932 | shift_close | ShiftStatusEnum, shift_logs | ShiftView |
| `POST /api/shifts/{shift_id}/reconcile` | `reconcile_shift()` :1097 | shift_close, eod_z_report | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores | ShiftView |
| `POST /api/shifts/{shift_id}/reopen` | `reopen_shift()` :1203 | shift_close, eod_z_report | ShiftStatusEnum, daily_closings, shift_logs, transactions, warehouses_stores | ShiftView |
| `POST /api/shifts/{shift_id}/adjust-cash-count` | `adjust_shift_cash_count()` :1328 | shift_close, eod_z_report | ShiftStatusEnum, daily_closings, shift_logs, transactions, warehouses_stores | — (tidak dipanggil desktop) |
| `GET /api/shifts/{shift_id}/x-report` | `get_x_report()` :1433 | (semua login) | ShiftStatusEnum, shift_logs | ClosingArchiveView, ShiftView |
| `GET /api/shifts/{shift_id}` | `get_shift_detail()` :1525 | (semua login) | ShiftStatusEnum, shift_logs, transactions | ShiftView |
| `GET /api/shifts` | `list_shifts()` :1630 | shift_open, shift_close, eod_z_report, period_archive | PaymentMethodEnum, ShiftStatusEnum, sales_returns, shift_logs, transaction_payments, transactions | ClosingArchiveView, ReportSalesView, ShiftView |

### `app/routers/store_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/stores/racks` | `list_racks()` :29 | (semua login) | product_stocks, products, racks_shelves | AddManualBarcodeDialog, AddPriceTagQueueDialog, InventoryView, MasterProductView, MasterRackView |
| `GET /api/stores/racks/{rack_id}/planogram` | `get_rack_planogram()` :107 | (semua login) | product_stocks, products, racks_shelves | MasterRackView |
| `POST /api/stores/racks` | `create_rack()` :204 | master_racks | racks_shelves, warehouses_stores | MasterRackView |
| `PUT /api/stores/racks/{rack_id}` | `update_rack()` :253 | master_racks | product_stocks, racks_shelves, warehouses_stores | MasterRackView |
| `DELETE /api/stores/racks/{rack_id}` | `delete_rack()` :317 | master_racks | goods_receipt_details, product_stocks, products, purchase_return_details, racks_shelves, sales_return_details, stock_movements, transaction_details | MasterRackView |
| `GET /api/stores` | `list_stores()` :380 | (semua login) | StoreTypeEnum, warehouses_stores | AccountingOpeningBalanceModal, AccountingOpeningBalanceView, AttendanceView, EmployeeIdCardView, InventoryRecalculationDialog, MainWindow, OpeningBalanceLogicMixin, RBACDialog, ReportAttendanceView, ReportFinancialView, ReportOwnerInsightsView, ReportTaxRecapView, StationConfigDialog, StoreProfileDialog |
| `POST /api/stores` | `create_store()` :410 | settings_profile | warehouses_stores | StoreProfileDialog |
| `GET /api/stores/{store_id}` | `get_store()` :459 | (semua login) | warehouses_stores | MasterRackView |
| `PUT /api/stores/{store_id}` | `update_store()` :471 | settings_profile | warehouses_stores | StoreProfileDialog |
| `DELETE /api/stores/{store_id}` | `delete_store()` :544 | settings_profile | warehouses_stores | — (tidak dipanggil desktop) |

### `app/routers/sync_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/sync/status` | `api_get_sync_status()` :20 | (semua login) | — | BackupRestoreDialog, DatabaseConfigDialog |
| `POST /api/sync/mirror-to-sqlite` | `api_trigger_mirror_sync()` :28 | settings_db | — | — (tidak dipanggil desktop) |
| `POST /api/sync/delta-to-sqlite` | `api_trigger_delta_sync()` :44 | settings_db | — | — (tidak dipanggil desktop) |
| `POST /api/sync/upload-offline-trxs` | `api_trigger_upload_offline_trxs()` :60 | settings_db, pos | — | — (tidak dipanggil desktop) |
| `POST /api/sync/push-trxs` | `api_push_offline_trxs()` :77 | settings_db, pos | — | — (tidak dipanggil desktop) |
| `GET /api/sync/pull-delta` | `api_pull_catalog_delta()` :95 | settings_db, pos | — | — (tidak dipanggil desktop) |

### `app/routers/terminal_router.py`

| Endpoint | Fungsi | Role | Tabel | Dipakai oleh |
|---|---|---|---|---|
| `GET /api/terminals` | `get_all_terminals()` :16 | settings_station | pos_terminals | StationConfigDialog |
| `GET /api/terminals/{id}` | `get_terminal_detail()` :51 | settings_station | pos_terminals | — (tidak dipanggil desktop) |
| `POST /api/terminals` | `create_terminal()` :80 | settings_station | pos_terminals, warehouses_stores | StationConfigDialog |
| `PUT /api/terminals/{id}` | `update_terminal()` :142 | settings_station | ShiftStatusEnum, pos_terminals, shift_logs, warehouses_stores | StationConfigDialog |
| `DELETE /api/terminals/{id}` | `delete_terminal()` :223 | settings_station | pos_terminals, shift_logs | StationConfigDialog |

## 4. Temuan pemeriksaan otomatis

- ✅ **Permission key di menu vs permissions_registry** — Semua permission key yang dipakai menu sudah terdaftar di app/permissions_registry.py.
- ℹ️ **Permission tidak dipakai menu, tapi dicek langsung di kode** — customer_points_adjust, customer_pricing_manage, inventory_opname_cancel, inventory_opname_count, inventory_opname_finalize, inventory_opname_start, master_products_price, pos_history, pos_void, purchase_request_approval, supplier_bank_manage — bukan lewat FEATURE_REGISTRY (mis. dicek di dalam view).
- ✅ **Aksi menu tanpa handler di MainWindow** — Semua 'action' di FEATURE_REGISTRY punya handler (method atau cabang if/elif di MainWindow).
- ℹ️ **17 endpoint backend tidak dipanggil oleh desktop/api_client.py** — Bukan error. Endpoint mobile (/api/inventory/mobile/opname, /api/accounting/fixed-assets/opname/mobile, QR code, & auth token) melayani web/integrasi; sisanya cadangan/legacy.
    - POST /api/accounting/journals/manual → accounting_router.py:1368 create_manual_journal_entry()
    - POST /api/accounting/journals/opening-balance → accounting_router.py:1381 create_opening_balance_journal()
    - GET /api/accounting/fixed-assets/opname/mobile → accounting_router.py:2056 mobile_asset_opname_page()
    - POST /api/accounting/fixed-assets/opname/{session_id}/decode-image → accounting_router.py:2378 decode_asset_opname_image()
    - GET /api/attendance/qr-code/{user_id} → attendance_router.py:795 generate_user_qr_code()
    - POST /api/auth/token → auth_router.py:215 login_form()
    - POST /api/auth/logout → auth_router.py:219 logout()
    - GET /api/auth/me → auth_router.py:230 get_me()
    - GET /api/dashboard/analytics/sales-targets → dashboard_router.py:1470 get_sales_targets()
    - GET /api/inventory/movements → inventory_router.py:2106 list_stock_movements()
    - POST /api/inventory/opname/{session_id}/decode-image → inventory_router.py:2370 decode_opname_barcode_image()
    - GET /api/inventory/mobile/opname → inventory_router.py:2390 get_mobile_opname_page()
    - GET /api/procurement/suppliers/{supplier_id} → procurement_router.py:205 get_supplier()
    - GET /api/products/units/list → product_router.py:706 list_standard_units()
    - GET /api/products/{product_id} → product_router.py:1972 get_product()
    - POST /api/sync/push-trxs → sync_router.py:77 api_push_offline_trxs()
    - GET /api/sync/pull-delta → sync_router.py:95 api_pull_catalog_delta()
- ✅ **Method api_client tanpa endpoint di backend** — Semua 248 method api_client cocok dengan endpoint di app/routers/ (tidak ada 404 karena salah path).

## 5. Checklist menambah form / menu baru

1. **Izin** — tambah entri di `app/permissions_registry.py` (`APP_MODULE_PERMISSIONS`) supaya muncul di form Hak Akses.
2. **Registry** — tambah fitur di `FEATURE_REGISTRY` (`desktop/navigation_registry.py`): `perm`, `tab`, `view{module,class_name}` atau `action`.
3. **Menu** — daftarkan key-nya di `MENU_CASCADES` (menu bar) dan/atau `SIDEBAR_ORDER` + blok `sidebar` (pintasan Quick Action Dashboard).
4. **View** — buat kelas di `desktop/views/xxx_view.py` (perlu method `load_data()` agar otomatis refresh saat tab dibuka).
5. **api_client** — tambah method di `desktop/api_client.py` (`self.request(METHOD, '/api/...')`).
6. **Router** — tambah endpoint di `app/routers/xxx_router.py` (+ `include_router` di `main.py` bila router baru) dan atur `require_permission(...)`.
7. **Model** — bila butuh tabel baru: `app/models.py` + `MigrationStep` idempoten di `app/migrations.py`.
8. **Verifikasi** — jalankan `pytest tests/test_feature_registry_single_source_of_truth.py` lalu `python tools/generate_routing_map.py` dan cek bagian Temuan.
