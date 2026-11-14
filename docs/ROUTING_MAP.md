# ROUTING_MAP.md — Peta Routing & Mapping Form TOKOKU

> **Dibuat otomatis** oleh `tools/generate_routing_map.py` langsung dari analisis AST kode.

**Ringkasan:** 66 fitur menu · 104 kelas form/view · 185 method `api_client` · 188 endpoint di 16 router · 49 model tabel.

## 0. Alur Arsitektur Sistem

```
Menu / Quick Action   desktop/navigation_registry.py   FEATURE_REGISTRY (judul, izin, target)
   │  klik
   ▼
MainWindow            desktop/main_window.py           switch_to_tab() / _open_*_dialog()
   │  cek izin (has_permission) → buat view (LazyViewRegistry) → panggil load_data()
   ▼
View / Dialog         desktop/views/*.py               class ...View / ...Dialog
   │  run_in_background(lambda: api_client.xxx(...))
   ▼
api_client            desktop/api_client.py            def xxx(): self.request('GET','/api/...')
   │  HTTP + Bearer token (JWT)
   ▼
Router FastAPI        app/routers/*_router.py          @router.get('/...') + require_permission(...)
   │  delegasi proses bisnis
   ▼
Service Layer         app/services/*_service.py        fungsi kalkulasi HPP, Jurnal, Stok
   │  akses database ORM
   ▼
Model / Tabel         app/models.py                    class Xxx(Base): __tablename__ = '...'
```

## 1. Peta per Menu (Menu Bar & Quick Action Launcher)

| Menu | Izin (perm) | Form utama | Form anak | Endpoint | Catatan |
|---|---|---|---|---|---|
|  Halaman Utama / Dashboard <br>`dashboard` | `dashboard_analytics`, `pos` | `views/dashboard_view.py:58` **DashboardView** | — | 1 |  |
|  Ganti Kasir / Logout Sesi <br>`logout` | _bebas_ | — | — | — |  |
|  Aktivasi Aplikasi <br>`activation` | _bebas_ | `views/activation_dialog.py:74` **ActivationDialog** | — | 1 |  |
|  Keluar Aplikasi <br>`exit` | _bebas_ | `views/supervisor_override_dialog.py:28` **SupervisorOverrideDialog** | — | 1 |  |
|  Koneksi Database MySQL <br>`settings_db` | `settings_db` | `views/database_config_dialog.py:218` **DatabaseConfigDialog** | — | 1 |  |
|  Backup & Restore Database <br>`settings_backup_restore` | `settings_db` | `views/backup_restore_dialog.py:211` **BackupRestoreDialog** | OperationLoadingModal | 2 |  |
|  Hak Akses & Pengguna <br>`settings_rbac` | `settings_rbac` | `views/rbac_dialog.py:678` **RBACDialog** | RolePermissionDialog, UserFormDialog | 11 |  |
|  Profil Toko <br>`settings_profile` | `settings_profile` | `views/store_profile_dialog.py:70` **StoreProfileDialog** | MultilineEntry | 3 |  |
|  Tampilan Nota Struk <br>`settings_receipt` | `settings_receipt` | `views/receipt_template_dialog.py:81` **ReceiptTemplateDialog** | — | — |  |
|  Tema Tabel & Elemen Native <br>`settings_theme` | `settings_profile`, `settings_station` | — | — | — |  |
|  Konfigurasi Station POS <br>`settings_station` | `settings_station` | `views/station_config_dialog.py:158` **StationConfigDialog** | — | 5 |  |
|  Konfigurasi Bot Telegram <br>`settings_telegram` | `settings_telegram` | `views/telegram_config_dialog.py:42` **TelegramConfigDialog** | — | — |  |
|  Rekalkulasi & Sinkronisasi Saldo Persediaan <br>`inventory_recalculation` | `inventory_recalculation` | `views/recalculation_dialog.py:54` **InventoryRecalculationDialog** | — | 2 |  |
|  Reset & Restore Database Toko Baru (Khusus Admin) <br>`settings_database_reset` | `settings_database_reset` | `views/database_reset_dialog.py:34` **DatabaseResetDialog** | — | 1 | Khusus Admin. |
|  Cetak Price Tag (Label Rak) <br>`pricetag` | `pricetag_manage` | `views/pricetag_view.py:122` **PriceTagView** | AddPriceTagQueueDialog, DashedGridCell, PriceTagPrintPreviewDialog | 9 |  |
|  Cetak Barcode Produk & Handbook Kasir <br>`barcode_print` | `barcode_print` | `views/barcode_print_view.py:67` **BarcodePrintView** | AddManualBarcodeDialog, BarcodePrintPreviewDialog | 3 |  |
|  Stock Opname Fisik (KKSO / Koreksi Stok) <br>`inventory` | `inventory_opname` | `views/inventory_view.py:80` **InventoryView** | KKSODocumentPreviewDialog, KKSOPhysicalCountDialog, KKSOQRCodeDialog, KKSOReconciliationDialog, KKSOReportDialog, KKSORevisionDialog, KKSORevisionHistoryDialog, StartKKSODialog, StockCardDialog, StockMovementSummaryDialog, InventoryRecalculationDialog, SearchableSelect | 23 |  |
|  Master Data Produk <br>`master_products` | `master_products` | `views/master_product_view.py:59` **MasterProductView** | SearchableSelect | 11 |  |
|  Master Data Pelanggan <br>`master_customers` | `master_customers` | `views/master_customer_view.py:58` **MasterCustomerView** | DatePickerModal | 7 |  |
|  Master Data Supplier <br>`master_suppliers` | `master_suppliers` | `views/master_supplier_view.py:50` **MasterSupplierView** | — | 4 |  |
|  Master Data Satuan <br>`master_units` | `master_units` | `views/master_unit_view.py:35` **MasterUnitView** | — | 4 |  |
|  Master Data Kategori <br>`master_categories` | `master_categories` | `views/master_category_view.py:35` **MasterCategoryView** | — | 4 |  |
|  Master Data Rak Display & Gudang <br>`master_racks` | `master_racks` | `views/master_rack_view.py:38` **MasterRackView** | — | 6 |  |
|  Master Data Promosi & Diskon <br>`master_promos` | `master_promos` | `views/master_promo_view.py:51` **MasterPromoView** | DatePickerModal | 8 |  |
|  Pengajuan Permintaan Pembelian (PR) <br>`procurement_pr` | `purchase_request` | `views/procurement_pr_view.py:55` **ProcurementPRView** | DatePickerModal, ReceiptDialog, SearchableSelect | 5 |  |
|  Purchase Order (PO Supplier Resmi) <br>`procurement_po` | `purchase_order` | `views/procurement_po_view.py:72` **ProcurementPOView** | DatePickerModal, ReceiptDialog, SearchableSelect | 6 |  |
|  Penerimaan Barang Supplier (BPB / LPB) <br>`procurement_gr` | `purchase_receipt` | `views/procurement_gr_view.py:67` **ProcurementGRView** | DatePickerModal, ReceiptDialog, SearchableSelect | 6 |  |
|  Retur Pembelian ke Supplier <br>`procurement_return` | `purchase_return` | `views/procurement_return_view.py:60` **ProcurementReturnView** | ReceiptDialog | 5 |  |
|  Pengadaan & Siklus Pembelian Barang <br>`procurement` | `purchase_request`, `purchase_order`, `purchase_receipt`, `purchase_return` | `views/procurement_view.py:38` **ProcurementView** | DatePickerModal, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReceiptDialog, SearchableSelect | 14 |  |
|  Buku Utang Usaha (Accounts Payable) <br>`accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:113` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 |  |
|  Buku Piutang Dagang (Accounts Receivable) <br>`accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:118` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 |  |
|  Rekapitulasi PPN & e-Faktur Pajak <br>`report_tax_recap` | `report_tax_recap` | `views/report_tax_recap_view.py:229` **ReportTaxRecapView** | DatePickerModal, TaxInvoiceStandardModal | 3 |  |
|  Bagan Akun (Chart of Accounts) <br>`accounting_coa` | `accounting_coa` | `views/accounting_coa_view.py:218` **AccountingCoAView** | AccountFormModal | 4 |  |
|  Buku Besar & Jurnal Umum (General Ledger) <br>`accounting_journal` | `accounting_journal` | `views/accounting_journal_view.py:388` **AccountingJournalView** | ManualJournalModal, DatePickerModal, SearchableSelect | 3 |  |
|  Saldo Awal & Modal Usaha <br>`accounting_opening_balance` | `accounting_opening_balance` | `views/accounting_opening_balance_modal.py:34` **AccountingOpeningBalanceModal** | — | 4 |  |
|  Layar Transaksi Kasir POS [F1] <br>`pos` | `pos` | `views/pos_view.py:728` **POSView** | POSSalesReturnModal, ChangeReturnModal, ProductSearchModal, PromoDetailModal, SupervisorOverrideDialog | 11 |  |
|  Retur Penjualan Kasir [F6] <br>`sales_return` | `pos_return` | `views/pos_sales_return_view.py:65` **POSSalesReturnView** | _ReturnStateDict | 2 |  |
|  Buka Shift Kasir Baru <br>`shift_open` | `shift_open`, `shift_close` | — | — | — |  |
|  Tutup Sesi Shift Kasir <br>`shift_close` | `shift_close` | — | — | — |  |
|  Riwayat & Monitoring Sesi Shift (X-Report) <br>`shift` | `shift_open`, `shift_close` | `views/shift_view.py:50` **ShiftView** | DatePickerModal, ReceiptDialog | 9 |  |
|  Tutup Hari / End of Day (Z-Report) <br>`eod` | `eod_z_report` | `views/eod_view.py:53` **EODView** | DatePickerModal, ReceiptDialog | 5 |  |
|  Tutup Bulan / Month End (EOM Report) <br>`eom` | `eom_closing` | `views/eom_view.py:50` **EOMView** | ReceiptDialog | 5 |  |
|  Arsip Riwayat Penutupan Periode <br>`closing_archive` | `period_archive` | `views/closing_archive_view.py:50` **ClosingArchiveView** | ReceiptDialog | 6 |  |
|  Kas Masuk & Kas Keluar Laci (Non-POS) <br>`cash_movement` | `shift_cash_move` | — | — | — |  |
|  Laporan Penjualan (Ringkasan per Nota) <br>`report_sales` | `report_sales` | `views/report_sales_view.py:532` **ReportSalesView** | DatePickerModal, SalesDetailModal | 8 |  |
|  Laporan Penjualan (Detail per Nota) <br>`report_sales_detail` | `report_sales` | — | — | — |  |
|  Laporan Penjualan per Items / Produk <br>`report_sales_items` | `report_sales` | — | — | — |  |
|  Laporan Retur Penjualan Konsumen <br>`report_sales_return` | `report_sales_return` | `views/report_sales_return_view.py:208` **ReportSalesReturnView** | DatePickerModal, SalesReturnDetailModal | 1 |  |
|  Laporan Pembelian & Penerimaan Barang (BPB / LPB) <br>`report_purchase_bpb` | `report_purchase_bpb` | `views/report_purchase_bpb_view.py:493` **ReportPurchaseBPBView** | DatePickerModal, BPBDetailModal | 2 |  |
|  Laporan Retur Pembelian ke Supplier <br>`report_purchase_return` | `report_purchase_return` | `views/report_purchase_return_view.py:287` **ReportPurchaseReturnView** | DatePickerModal, PurchaseReturnDetailModal | 2 |  |
|  Laporan Utang Usaha ke Supplier (AP) <br>`report_accounting_ap` | `accounting_ap` | `views/accounting_ap_view.py:113` **AccountingAPView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ap (menu Keuangan). |
|  Laporan Piutang Dagang Konsumen (AR) <br>`report_accounting_ar` | `accounting_ar` | `views/accounting_ar_view.py:118` **AccountingARView** | InstallmentPaymentModal, DatePickerModal | 3 | Sama dengan tab accounting_ar (menu Keuangan). |
|  Laporan Rekapitulasi PPN & e-Faktur Pajak <br>`report_tax` | `report_tax_recap` | — | — | — |  |
|  Laporan Saldo, Kartu Stok & Mutasi Persediaan <br>`report_stock_overview` | `report_stock_card`, `report_movement_summary`, `inventory_opname` | `views/report_stock_overview_view.py:585` **ReportStockOverviewView** | DatePickerModal, ReportMovementSummaryView, ReportStockCardView, ReportStockPositionTab | 6 |  |
|  Laporan Hasil Stock Opname (KKSO) <br>`report_kkso` | `inventory_kkso_report` | `views/report_kkso_view.py:56` **ReportKKSOView** | KKSODocumentPreviewDialog, KKSOReconciliationDialog, KKSORevisionDialog, KKSORevisionHistoryDialog | 5 |  |
|  Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan) <br>`report_financial` | `report_financial` | `views/report_financial_view.py:92` **ReportFinancialView** | DatePickerModal | 8 |  |
|  Laporan Analisis Pareto ABC & Kontribusi Margin <br>`report_product_abc` | `report_sales`, `dashboard_analytics` | — | — | — |  |
|  Laporan Barang Mati & Slow-Moving (Modal Tertahan) <br>`report_dead_stock` | `report_stock_card`, `inventory_opname`, `dashboard_analytics` | — | — | — |  |
|  Laporan Audit Kinerja Kasir & Anomali Transaksi <br>`report_cashier_audit` | `shift_close`, `eod_z_report`, `dashboard_analytics` | — | — | — |  |
|  Tentang TOKOKU POS <br>`about_app` | _bebas_ | `views/about_dialog.py:26` **AboutDialog** | LogViewerDialog, ShortcutsDialog | — |  |
|  Tombol Pintas Keyboard Kasir <br>`shortcuts` | _bebas_ | `views/shortcuts_dialog.py:22` **ShortcutsDialog** | — | — |  |
|  Lihat Log Aktivitas Program <br>`log_viewer` | _bebas_ | `views/log_viewer_dialog.py:58` **LogViewerDialog** | — | — |  |
|  Buka Folder File Log (logs/) <br>`log_folder` | _bebas_ | — | — | — |  |

## 2. Katalog Form & Tampilan Desktop

### `desktop/main_window.py`

**MainWindow** — Window utama · baris 81 · turunan dari `tk.Tk`
- Membuka: `AboutDialog`, `AccountingOpeningBalanceModal`, `ActivationDialog`, `BackupRestoreDialog`, `DatabaseConfigDialog`, `DatabaseResetDialog`, `LogViewerDialog`, `LoginDialog`, `RBACDialog`, `InventoryRecalculationDialog`, `ReceiptTemplateDialog`, `ShortcutsDialog`, `StandbyDialog`, `StationConfigDialog`, `StoreProfileDialog`, `SupervisorOverrideDialog`, `TelegramConfigDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_active_shift()` | `GET /api/shifts/active` | `shift_router.py:171` get_active_shift() | (semua login) | ShiftStatusEnum, shift_logs |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:658` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `logout()` | `POST /api/auth/logout` | `auth_router.py:147` logout() | (semua login) | — |

### `desktop/views/about_dialog.py`

**AboutDialog** — Dialog / Modal · baris 26 · turunan dari `StandardModal`
_Dialog Informasi Resmi Aplikasi TOKOKU POS & Retail Enterprise System._
- Dibuka dari: `MainWindow`
- Membuka: `LogViewerDialog`, `ShortcutsDialog`

### `desktop/views/accounting_ap_view.py`

**APDetailModal** — Dialog / Modal · baris 45 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Utang Supplier & Histori Pembayaran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingAPView** — Kelas lain · baris 113 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Utang Usaha (Accounts Payable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:631` get_accounting_summary() | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_ar_view.py`

**ARDetailModal** — Dialog / Modal · baris 45 · turunan dari `AccountingLedgerDetailModal`
_Modal Rincian Piutang Pelanggan & Histori Setoran Cicilan._
- Membuka: `InstallmentPaymentModal`

**AccountingARView** — Kelas lain · baris 118 · turunan dari `AccountingLedgerView`
_Tampilan Utama Buku Piutang Dagang (Accounts Receivable)._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:631` get_accounting_summary() | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/accounting_coa_view.py`

**AccountFormModal** — Dialog / Modal · baris 42 · turunan dari `tk.Toplevel`
_Modal Formulir Tambah / Ubah Akun CoA._
- Dibuka dari: `AccountingCoAView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_account()` | `POST /api/financial/coa` | `financial_router.py:123` create_chart_of_account() | accounting_coa | AccountTypeEnum, NormalBalanceEnum, accounts |
| `update_account()` | `PUT /api/financial/coa/{account_id}` | `financial_router.py:177` update_chart_of_account() | accounting_coa | accounts |

**AccountingCoAView** — View (halaman) · baris 218 · turunan dari `KPICardMixin, tk.Frame`
_Tampilan Layar Utama Bagan Akun (Chart of Accounts)._
- Membuka: `AccountFormModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `delete_account()` | `DELETE /api/financial/coa/{account_id}` | `financial_router.py:216` delete_chart_of_account() | accounting_coa | accounts, journal_lines |
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:97` get_chart_of_accounts() | accounting_coa, accounting_journal | accounts |

### `desktop/views/accounting_installment_modal.py`

**InstallmentPaymentModal** — Dialog / Modal · baris 32 · turunan dari `tk.Toplevel`
_Modal Dialog Transaksi Pembayaran Cicilan Utang (AP) atau Penerimaan Setoran Piutang (AR)._
- Dibuka dari: `APDetailModal`, `AccountingAPView`, `ARDetailModal`, `AccountingARView`, `AccountingLedgerDetailModal`, `AccountingLedgerView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `pay_accounts_payable_installment()` | `POST /api/accounting/payables/{payable_id}/installments` | `accounting_router.py:311` pay_accounts_payable_installment() | accounting_ap | CashMovementEnum, DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_payable, cash_movements, payable_installments, shift_logs |
| `pay_accounts_receivable_installment()` | `POST /api/accounting/receivables/{receivable_id}/installments` | `accounting_router.py:511` pay_accounts_receivable_installment() | accounting_ar | CashMovementEnum, DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, cash_movements, receivable_installments, shift_logs |

### `desktop/views/accounting_journal_view.py`

**ManualJournalModal** — Dialog / Modal · baris 60 · turunan dari `tk.Toplevel`
_Modal formulir pembuatan Jurnal Manual / Penyesuaian (MANUAL_ADJUSTMENT)._
- Dibuka dari: `AccountingJournalView`
- Membuka: `DatePickerModal`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_manual_journal()` | `POST /api/financial/journal` | `financial_router.py:331` create_manual_journal() | accounting_journal | JournalSourceTypeEnum, warehouses_stores |
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:97` get_chart_of_accounts() | accounting_coa, accounting_journal | accounts |

**AccountingJournalView** — View (halaman) · baris 388 · turunan dari `KPICardMixin, tk.Frame`
_Tampilan Layar Buku Besar & Jurnal Umum (General Ledger)._
- Membuka: `ManualJournalModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_all_journal()` | `GET /api/financial/journal` | `financial_router.py:245` list_journals() | accounting_journal | journal_entries, journal_lines |
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:97` get_chart_of_accounts() | accounting_coa, accounting_journal | accounts |
| `get_journal()` | `GET /api/financial/journal` | `financial_router.py:245` list_journals() | accounting_journal | journal_entries, journal_lines |

### `desktop/views/accounting_opening_balance_modal.py`

**AccountingOpeningBalanceModal** — Dialog / Modal · baris 34 · turunan dari `tk.Toplevel`
_Dialog modal untuk input dan verifikasi Saldo Awal Tahun Buku._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_coa()` | `GET /api/financial/coa` | `financial_router.py:97` get_chart_of_accounts() | accounting_coa, accounting_journal | accounts |
| `get_opening_balance()` | `GET /api/financial/opening-balance` | `financial_router.py:380` get_opening_balance() | accounting_opening_balance | JournalSourceTypeEnum, journal_entries, journal_lines |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `post_opening_balance()` | `POST /api/financial/opening-balance` | `financial_router.py:413` set_opening_balance() | accounting_opening_balance | — |

### `desktop/views/accounting_shared_view.py`

**AccountingLedgerDetailModal** — Dialog / Modal · baris 61 · turunan dari `tk.Toplevel`
_Base Modal Rincian Utang/Piutang + histori cicilan; teks & kolom dari CONFIG._
- Membuka: `InstallmentPaymentModal`

**AccountingLedgerView** — View (halaman) · baris 206 · turunan dari `KPICardMixin, tk.Frame`
_Base tampilan Buku Utang/Piutang. Selisih AP-AR ditentukan subclass via CONFIG._
- Membuka: `InstallmentPaymentModal`, `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_accounting_summary()` | `GET /api/accounting/summary` | `accounting_router.py:631` get_accounting_summary() | accounting_ap, accounting_ar | DebtStatusEnum, accounts_payable, accounts_receivable |

### `desktop/views/activation_dialog.py`

**ActivationDialog** — Dialog / Modal · baris 74 · turunan dari `StandardModal`
_StandardModal: Dialog Aktivasi Lisensi Aplikasi Hardware-Locked Security._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `activate_license()` | `POST /api/license/activate` | `license_router.py:67` activate_license() | settings_profile | — |

### `desktop/views/backup_restore_dialog.py`

**OperationLoadingModal** — Dialog / Modal · baris 61 · turunan dari `tk.Toplevel`
_Modal Dialog Animasi & Proteksi Multi-Klik:_
- Dibuka dari: `BackupRestoreDialog`

**BackupRestoreDialog** — Dialog / Modal · baris 211 · turunan dari `StandardModal`
_MODAL TERPADU TOKOKU:_
- Dibuka dari: `MainWindow`
- Membuka: `OperationLoadingModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_sync_status()` | `GET /api/sync/status` | `sync_router.py:20` api_get_sync_status() | (semua login) | — |
| `verify_admin()` | `POST /api/auth/verify-admin` | `auth_router.py:185` verify_admin() | settings_database_reset, settings_db | — |

### `desktop/views/barcode_print_view.py`

**BarcodePrintView** — View (halaman) · baris 67 · turunan dari `tk.Frame`
_Modul Cetak Barcode Produk & Handbook Kasir POS_
- Membuka: `AddManualBarcodeDialog`, `BarcodePrintPreviewDialog`

**AddManualBarcodeDialog** — Dialog / Modal · baris 746 · turunan dari `tk.Toplevel`
_Dialog untuk menambahkan produk ke antrean cetak barcode secara manual:_
- Dibuka dari: `BarcodePrintView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_all_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1140` search_products_light() | (semua login) | products |

**BarcodePrintPreviewDialog** — Dialog / Modal · baris 1398 · turunan dari `tk.Toplevel`
_Dialog Preview & Eksekusi Cetak Barcode Produk / Handbook Kasir A4_
- Dibuka dari: `BarcodePrintView`

### `desktop/views/button_helper.py`

**UIButton** — Kelas lain · baris 141 · turunan dari `tk.Button`
_Komponen Button Standar Terpadu TOKOKU POS & Inventory._

### `desktop/views/closing_archive_view.py`

**ClosingArchiveView** — View (halaman) · baris 50 · turunan dari `tk.Frame`
_Halaman Khusus Arsip Laporan & Riwayat Penutupan Periode_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:814` list_daily_closings() | eod_z_report, period_archive | daily_closings |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:1410` list_monthly_closings() | eom_closing, period_archive | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:1455` get_monthly_report() | eom_closing, period_archive | monthly_closings |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:1430` list_shifts() | shift_open, shift_close, eod_z_report, period_archive | ShiftStatusEnum, shift_logs, transactions |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:1253` get_x_report() | (semua login) | ShiftStatusEnum, shift_logs |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:851` get_z_report() | eod_z_report, period_archive | daily_closings, shift_logs, transactions |

### `desktop/views/dashboard_view.py`

**DashboardView** — View (halaman) · baris 58 · turunan dari `tk.Frame`
_Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting_

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_dashboard_summary()` | `GET /api/dashboard/summary` | `dashboard_router.py:20` get_dashboard_summary() | dashboard_analytics | CashMovementEnum, DebtStatusEnum, PaymentMethodEnum, PriceTagStatusEnum, ShiftStatusEnum, accounts_payable, accounts_receivable, cash_movements, categories, goods_receipt_details, price_tag_queues, product_stocks, products, roles, sales_return_details, sales_returns, shift_logs, transaction_details, transaction_payments, transactions |

### `desktop/views/database_config_dialog.py`

**DatabaseConfigDialog** — Dialog / Modal · baris 218 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Pengaturan Koneksi Database MySQL & Sinkronisasi SQLite Lokal (Offline Mirror)._
- Dibuka dari: `MainWindow`, `LoginDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_sync_status()` | `GET /api/sync/status` | `sync_router.py:20` api_get_sync_status() | (semua login) | — |

### `desktop/views/database_reset_dialog.py`

**DatabaseResetDialog** — Dialog / Modal · baris 34 · turunan dari `StandardModal`
_⚡ ADMIN-ONLY MODAL: Reset Database Toko & Restore Default Roles/Users._
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `factory_reset_database()` | `POST /api/settings/factory-reset` | `settings_router.py:70` execute_database_factory_reset() | settings_database_reset | ShiftStatusEnum, accounts, accounts_payable, accounts_receivable, cash_movements, categories, customer_point_mutations, customers, daily_closings, daily_stock_balances, goods_receipt_details, goods_receipts, journal_entries, journal_lines, monthly_closings, monthly_stock_balances, payable_installments, pos_terminals, price_tag_queues, product_avg_costs, product_price_histories, product_stocks, products, promotions, purchase_order_details, purchase_orders, purchase_request_details, purchase_requests, purchase_return_details, purchase_returns, racks_shelves, receivable_installments, roles, sales_return_details, sales_returns, shift_logs, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, suppliers, transaction_details, transaction_payments, transactions, units, users, warehouses_stores |

### `desktop/views/datepicker_modal.py`

**DatePickerModal** — Dialog / Modal · baris 32 · turunan dari `tk.Toplevel`
_Modern, lightweight Tkinter calendar date picker modal._
- Dibuka dari: `AccountingAPView`, `AccountingARView`, `AccountingJournalView`, `ManualJournalModal`, `AccountingLedgerView`, `EODView`, `MasterCustomerView`, `MasterPromoView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ReportCashierAuditView`, `ReportFinancialView`, `ReportMovementSummaryView`, `ReportProductABCView`, `ReportPurchaseBPBView`, `ReportPurchaseReturnView`, `ReportSalesReturnView`, `ReportSalesView`, `ReportStockCardView`, `ReportTaxRecapView`, `ShiftView`

### `desktop/views/eod_view.py`

**EODView** — View (halaman) · baris 53 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Hari Toko (End of Day / EOD / Z-Report)_
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `close_the_day()` | `POST /api/eod/close-day` | `eod_router.py:173` close_the_day() | eod_z_report | CashMovementEnum, ClosingStatusEnum, PaymentMethodEnum, ShiftStatusEnum, cash_movements, daily_closings, sales_returns, shift_logs, transaction_details, transaction_payments, transactions, warehouses_stores |
| `get_eod_history()` | `GET /api/eod/history` | `eod_router.py:814` list_daily_closings() | eod_z_report, period_archive | daily_closings |
| `get_pending_eod_status()` | `GET /api/eod/pending-status` | `eod_router.py:658` get_pending_eod_status() | (semua login) | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions |
| `get_z_report()` | `GET /api/eod/{closing_no}` | `eod_router.py:851` get_z_report() | eod_z_report, period_archive | daily_closings, shift_logs, transactions |
| `reopen_day()` | `POST /api/eod/reopen-day` | `eod_router.py:560` reopen_the_day() | eod_z_report | JournalSourceTypeEnum, daily_closings, daily_stock_balances, journal_entries, transactions, warehouses_stores |

### `desktop/views/eom_view.py`

**EOMView** — View (halaman) · baris 50 · turunan dari `tk.Frame`
_Halaman Khusus Penutupan Bulan Toko (Month End / EOM / Tutup Buku Bulanan)_
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `close_month()` | `POST /api/eod/close-month` | `eod_router.py:1036` close_the_month() | eom_closing | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, shift_logs, transactions, warehouses_stores |
| `get_monthly_closings()` | `GET /api/eod/monthly/history` | `eod_router.py:1410` list_monthly_closings() | eom_closing, period_archive | monthly_closings |
| `get_monthly_report()` | `GET /api/eod/monthly-report/{closing_no}` | `eod_router.py:1455` get_monthly_report() | eom_closing, period_archive | monthly_closings |
| `preview_monthly_closing()` | `GET /api/eod/monthly/preview` | `eod_router.py:923` preview_monthly_closing() | eom_closing, period_archive | daily_closings, monthly_closings, shift_logs, transactions, warehouses_stores |
| `reopen_month()` | `POST /api/eod/reopen-month` | `eod_router.py:1307` reopen_the_month() | eom_closing | JournalSourceTypeEnum, daily_closings, journal_entries, monthly_closings, monthly_stock_balances, warehouses_stores |

### `desktop/views/inventory_view.py`

**InventoryView** — View (halaman) · baris 80 · turunan dari `SearchDebounceMixin, tk.Frame`
- Membuka: `KKSOPhysicalCountDialog`, `KKSOReconciliationDialog`, `KKSOReportDialog`, `StartKKSODialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `InventoryRecalculationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `cancel_stock_opname()` | `POST /api/inventory/opname/{session_id}/cancel` | `inventory_router.py:1240` cancel_stock_opname_session() | inventory_opname_cancel | OpnameStatusEnum, stock_opname_sessions |
| `get_active_stock_opname()` | `GET /api/inventory/opname/active` | `inventory_router.py:260` get_active_stock_opname_session() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |
| `get_low_stock_alerts()` | `GET /api/inventory/low-stock-alerts` | `inventory_router.py:1395` get_low_stock_alerts() | (semua login) | categories, product_stocks, products |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:24` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `stock_opname()` | `POST /api/inventory/stock-opname` | `inventory_router.py:1259` stock_opname() | inventory_opname_finalize | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, stock_movements, stock_opname_sessions |

**StartKKSODialog** — Dialog / Modal · baris 668 · turunan dari `StandardModal`
- Dibuka dari: `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `start_stock_opname()` | `POST /api/inventory/opname/start` | `inventory_router.py:111` start_stock_opname_session() | inventory_opname_start | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions, warehouses_stores |

**KKSOQRCodeDialog** — Dialog / Modal · baris 795 · turunan dari `StandardModal`
- Dibuka dari: `KKSOPhysicalCountDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_server_network_info()` | `GET /api/inventory/server-info` | `inventory_router.py:1463` get_server_network_info() | (semua login) | — |

**KKSOPhysicalCountDialog** — Dialog / Modal · baris 907 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`
- Membuka: `KKSOQRCodeDialog`, `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `add_stock_opname_item()` | `POST /api/inventory/opname/{session_id}/add-item` | `inventory_router.py:570` add_product_to_stock_opname() | (opsional) | OpnameStatusEnum, product_stocks, products, stock_opname_items, stock_opname_sessions |
| `get_stock_opname_detail()` | `GET /api/inventory/opname/{session_id}` | `inventory_router.py:373` get_stock_opname_detail() | (opsional) | products, stock_opname_items, stock_opname_sessions |
| `lock_stock_opname_draft()` | `POST /api/inventory/opname/{session_id}/lock-draft` | `inventory_router.py:663` lock_stock_opname_to_draft() | inventory_opname_count | OpnameStatusEnum, stock_opname_items, stock_opname_sessions |
| `submit_stock_opname_counts()` | `POST /api/inventory/opname/{session_id}/count` | `inventory_router.py:477` submit_stock_opname_counts() | (opsional) | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSORevisionDialog** — Dialog / Modal · baris 1564 · turunan dari `StandardModal`
- Dibuka dari: `KKSOReconciliationDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `submit_stock_opname_revision()` | `POST /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:695` submit_stock_opname_revision() | inventory_opname_count | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSORevisionHistoryDialog** — Dialog / Modal · baris 1749 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `KKSOReportDialog`, `ReportKKSOView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_stock_opname_revisions()` | `GET /api/inventory/opname/{session_id}/revisions` | `inventory_router.py:791` get_stock_opname_revisions() | inventory_opname, inventory_kkso_report | stock_opname_revisions |

**KKSOReconciliationDialog** — Dialog / Modal · baris 1872 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`, `KKSOPhysicalCountDialog`, `KKSOReportDialog`, `ReportKKSOView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSORevisionDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `finalize_stock_opname()` | `POST /api/inventory/opname/{session_id}/finalize` | `inventory_router.py:1044` finalize_stock_opname_session() | inventory_opname_finalize | MovementTypeEnum, OpnameStatusEnum, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions |
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:832` get_stock_opname_reconciliation() | inventory_opname, inventory_kkso_report | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions |

**KKSODocumentPreviewDialog** — Dialog / Modal · baris 2361 · turunan dari `tk.Toplevel`
- Dibuka dari: `KKSOReconciliationDialog`, `KKSOReportDialog`, `StockCardDialog`, `StockMovementSummaryDialog`, `ReportKKSOView`

**KKSOReportDialog** — Dialog / Modal · baris 2516 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:832` get_stock_opname_reconciliation() | inventory_opname, inventory_kkso_report | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:313` list_stock_opname_sessions() | inventory_opname, inventory_kkso_report | stock_opname_items, stock_opname_sessions |

**StockCardDialog** — Dialog / Modal · baris 2847 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`, `StockMovementSummaryDialog`
- Membuka: `KKSODocumentPreviewDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:1493` get_stock_card() | report_stock_card, inventory_opname | — |

**StockMovementSummaryDialog** — Dialog / Modal · baris 3239 · turunan dari `tk.Toplevel`
- Dibuka dari: `InventoryView`
- Membuka: `KKSODocumentPreviewDialog`, `StockCardDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:1525` get_daily_stock_balances_api() | report_stock_card, report_movement_summary, inventory_recalculation | daily_stock_balances, product_stocks, products |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:1780` get_monthly_stock_balances_api() | report_movement_summary, report_stock_card, inventory_recalculation | daily_stock_balances, monthly_stock_balances, products |

### `desktop/views/log_viewer_dialog.py`

**LogViewerDialog** — Dialog / Modal · baris 58 · turunan dari `StandardModal`
_Jendela modal pemeriksa log sistem TOKOKU POS._
- Dibuka dari: `MainWindow`, `AboutDialog`

### `desktop/views/login_dialog.py`

**LoginDialog** — Dialog / Modal · baris 30 · turunan dari `tk.Toplevel`
_Dialog Login Kasir / Staff Toko_
- Dibuka dari: `MainWindow`
- Membuka: `DatabaseConfigDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `login()` | `POST /api/auth/login` | `auth_router.py:29` login() | (publik) | users |

### `desktop/views/master_category_view.py`

**MasterCategoryView** — View (halaman) · baris 35 · turunan dari `tk.Frame`
_⚡ Modul Master Data Kategori Barang Toko:_

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_category()` | `POST /api/products/categories` | `product_router.py:80` create_category() | master_categories | categories, category_audit_logs |
| `delete_category()` | `DELETE /api/products/categories/{cat_id}` | `product_router.py:231` delete_category() | master_categories | categories, category_audit_logs, products |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |
| `update_category()` | `PUT /api/products/categories/{cat_id}` | `product_router.py:136` update_category() | master_categories | categories, category_audit_logs, products |

### `desktop/views/master_customer_view.py`

**MasterCustomerView** — View (halaman) · baris 58 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `adjust_customer_points()` | `POST /api/customers/{customer_id}/adjust-points` | `customer_router.py:569` adjust_customer_points() | customer_points_adjust | customer_point_mutations, customers, users |
| `create_customer()` | `POST /api/customers` | `customer_router.py:204` create_customer() | master_customers | CustomerTierEnum, customer_audit_logs, customers, users |
| `delete_customer()` | `DELETE /api/customers/{customer_id}` | `customer_router.py:518` delete_customer() | master_customers | DebtStatusEnum, accounts_receivable, customer_audit_logs, customers |
| `get_customers()` | `GET /api/customers` | `customer_router.py:75` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_next_customer_code()` | `GET /api/customers/next-code` | `customer_router.py:182` get_next_customer_code() | (semua login) | — |
| `recalculate_all_customers()` | `POST /api/customers/recalculate-all` | `customer_router.py:786` recalculate_all_customers_stats() | customer_points_adjust | — |
| `update_customer()` | `PUT /api/customers/{customer_id}` | `customer_router.py:363` update_customer() | master_customers | CustomerTierEnum, customer_audit_logs, customers |

### `desktop/views/master_product_view.py`

**MasterProductView** — View (halaman) · baris 59 · turunan dari `tk.Frame`
- Membuka: `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `bulk_import_products()` | `POST /api/products/bulk-import` | `product_router.py:2180` bulk_import_products() | master_products | MovementTypeEnum, PriceTagStatusEnum, categories, price_tag_queues, product_price_histories, product_stocks, products, racks_shelves, stock_movements, suppliers, units |
| `create_product()` | `POST /api/products` | `product_router.py:1683` create_product() | master_products | MovementTypeEnum, categories, product_stocks, products, stock_movements, units, warehouses_stores |
| `delete_product()` | `DELETE /api/products/{product_id}` | `product_router.py:2031` delete_product() | master_products | product_stocks, products |
| `get_all_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |
| `get_next_product_code()` | `GET /api/products/next-code` | `product_router.py:1124` get_next_product_code() | (semua login) | products |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:51` get_ppn_config() | (semua login) | — |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:24` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `get_units()` | `GET /api/products/units` | `product_router.py:268` list_units() | (semua login) | units |
| `update_product()` | `PUT /api/products/{product_id}` | `product_router.py:1867` update_product() | master_products | PriceTagStatusEnum, price_tag_queues, product_price_histories, products, units |

### `desktop/views/master_promo_view.py`

**MasterPromoView** — View (halaman) · baris 51 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_promotion()` | `POST /api/products/promotions` | `product_router.py:820` create_promotion() | master_promos | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions |
| `delete_promotion()` | `DELETE /api/products/promotions/{promo_id}` | `product_router.py:1108` delete_promotion() | master_promos | promotions |
| `get_all_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:607` list_promotions() | (semua login) | products, promotions |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1140` search_products_light() | (semua login) | products |
| `simulate_promotion()` | `POST /api/products/promotions/simulate` | `product_router.py:688` simulate_promotion() | (semua login) | products |
| `update_promotion()` | `PUT /api/products/promotions/{promo_id}` | `product_router.py:983` update_promotion() | master_promos | PromotionTypeEnum, products, promotions |

### `desktop/views/master_rack_view.py`

**MasterRackView** — View (halaman) · baris 38 · turunan dari `tk.Frame`
_⚡ Modul Master Data Rak & Planogram Toko/Gudang:_

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_rack()` | `POST /api/stores/racks` | `store_router.py:192` create_rack() | master_racks | racks_shelves, warehouses_stores |
| `delete_rack()` | `DELETE /api/stores/racks/{rack_id}` | `store_router.py:293` delete_rack() | master_racks | goods_receipt_details, product_stocks, products, purchase_return_details, racks_shelves, sales_return_details, stock_movements, transaction_details |
| `get_rack_planogram()` | `GET /api/stores/racks/{rack_id}/planogram` | `store_router.py:98` get_rack_planogram() | (semua login) | product_stocks, products, racks_shelves |
| `get_racks()` | `GET /api/stores/racks` | `store_router.py:24` list_racks() | (semua login) | product_stocks, products, racks_shelves |
| `get_store_profile()` | `GET /api/stores/{store_id}` | `store_router.py:395` get_store() | (semua login) | warehouses_stores |
| `update_rack()` | `PUT /api/stores/racks/{rack_id}` | `store_router.py:240` update_rack() | master_racks | racks_shelves, warehouses_stores |

### `desktop/views/master_supplier_view.py`

**MasterSupplierView** — View (halaman) · baris 50 · turunan dari `tk.Frame`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_supplier()` | `POST /api/procurement/suppliers` | `procurement_router.py:210` create_supplier() | master_suppliers | supplier_audit_logs, suppliers |
| `delete_supplier()` | `DELETE /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:363` delete_supplier() | master_suppliers | DebtStatusEnum, POStatusEnum, accounts_payable, purchase_orders, supplier_audit_logs, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |
| `update_supplier()` | `PUT /api/procurement/suppliers/{supplier_id}` | `procurement_router.py:277` update_supplier() | master_suppliers | supplier_audit_logs, suppliers |

### `desktop/views/master_unit_view.py`

**MasterUnitView** — View (halaman) · baris 35 · turunan dari `tk.Frame`
_⚡ Modul Master Data Satuan Produk:_

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_unit()` | `POST /api/products/units` | `product_router.py:308` create_unit() | master_units | units |
| `delete_unit()` | `DELETE /api/products/units/{unit_id}` | `product_router.py:412` delete_unit() | master_units | products, units |
| `get_units()` | `GET /api/products/units` | `product_router.py:268` list_units() | (semua login) | units |
| `update_unit()` | `PUT /api/products/units/{unit_id}` | `product_router.py:343` update_unit() | master_units | products, units |

### `desktop/views/modal_helper.py`

**StandardModal** — Dialog / Modal · baris 22 · turunan dari `tk.Toplevel`
_⚡ PHASE UI-1: Komponen Modal Standar Terpadu TOKOKU POS & Inventory._

### `desktop/views/pagination_helper.py`

**TablePaginator** — Kelas lain · baris 7
_Komponen Paginasi Selectable (15 / 25 / 50 / 100 / Semua) untuk Seluruh Tabel Treeview TOKOKU POS_

### `desktop/views/payment_dialog.py`

**PaymentDialog** — Dialog / Modal · baris 75 · turunan dari `StandardModal`

### `desktop/views/pos_sales_return_modal.py`

**POSSalesReturnModal** — Dialog / Modal · baris 37 · turunan dari `StandardModal`
_⚡ PHASE UI-2 (UI-001): Antarmuka Resmi Retur Penjualan Kasir (Sales Return Modal)._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:2461` get_transaction_receipt() | pos, pos_history, report_sales | CustomerTierEnum, sales_return_details, sales_returns, transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:2597` pos_sales_return() | pos_return | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, daily_stock_balances, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions |

### `desktop/views/pos_sales_return_view.py`

**_ReturnStateDict** — Kelas lain · baris 40 · turunan dari `dict`
_Dictionary pendukung keying unik per baris struk sekaligus kompatibel pencarian product_id._
- Dibuka dari: `POSSalesReturnView`

**POSSalesReturnView** — View (halaman) · baris 65 · turunan dari `tk.Frame`
_⚡ Halaman Terbuka (Embedded View): Retur Penjualan Konsumen (Sales Return)._
- Membuka: `_ReturnStateDict`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:2461` get_transaction_receipt() | pos, pos_history, report_sales | CustomerTierEnum, sales_return_details, sales_returns, transaction_details, transactions |
| `pos_sales_return()` | `POST /api/pos/return` | `pos_router.py:2597` pos_sales_return() | pos_return | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, daily_stock_balances, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions |

### `desktop/views/pos_view.py`

**ProductSearchModal** — Dialog / Modal · baris 84 · turunan dari `tk.Toplevel`
_Modal Dialog Pencarian Produk & Katalog Luas & Lebar (Tombol Cepat [F1])._
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |

**ChangeReturnModal** — Dialog / Modal · baris 334 · turunan dari `tk.Toplevel`
_Modal Khusus Uang Kembalian Kasir (Font Besar & Tebal Hitam)._
- Dibuka dari: `POSView`

**PromoDetailModal** — Dialog / Modal · baris 477 · turunan dari `tk.Toplevel`
_Modal Dialog Detail & Mekanisme Promosi:_
- Dibuka dari: `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `scan_product()` | `GET /api/pos/scan` | `pos_router.py:84` scan_product() | pos | goods_receipt_details, goods_receipts, product_stocks, products |

**POSView** — View (halaman) · baris 728 · turunan dari `tk.Frame`
_Tampilan Layar POS Utama Terpadu (Inspirasi Standar Ritel Nasional / Indomaret):_
- Membuka: `POSSalesReturnModal`, `ChangeReturnModal`, `ProductSearchModal`, `PromoDetailModal`, `SupervisorOverrideDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `checkout()` | `POST /api/pos/checkout` | `pos_router.py:801` pos_checkout() | pos | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, daily_stock_balances, product_stocks, shift_logs, stock_movements, transaction_details, transaction_payments, transactions |
| `get_customers()` | `GET /api/customers` | `customer_router.py:75` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:51` get_ppn_config() | (semua login) | — |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:607` list_promotions() | (semua login) | products, promotions |
| `lookup_customer()` | `GET /api/customers/lookup/search` | `customer_router.py:155` lookup_customer() | (semua login) | customers |
| `preview_checkout()` | `POST /api/pos/checkout/preview` | `pos_router.py:739` pos_checkout_preview() | pos | — |
| `scan_product()` | `GET /api/pos/scan` | `pos_router.py:84` scan_product() | pos | goods_receipt_details, goods_receipts, product_stocks, products |

### `desktop/views/pricetag_view.py`

**DashedGridCell** — Kelas lain · baris 88 · turunan dari `tk.Canvas`
_Sel Grid Lembar Kertas A4 dengan garis batas putus-putus (dashed grid line)_
- Dibuka dari: `PriceTagPrintPreviewDialog`, `PriceTagView`

**PriceTagView** — View (halaman) · baris 122 · turunan dari `tk.Frame`
_Modul Cetak Price Tag (Label Harga Rak Barang Minimarket & Supermarket)_
- Membuka: `AddPriceTagQueueDialog`, `DashedGridCell`, `PriceTagPrintPreviewDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `clear_completed_price_tags()` | `DELETE /api/products/price-tags/clear-completed` | `product_router.py:575` clear_completed_price_tags() | pricetag_manage | PriceTagStatusEnum, price_tag_queues |
| `delete_price_tag_queue()` | `DELETE /api/products/price-tags/queue/{queue_id}` | `product_router.py:563` delete_price_tag_queue() | pricetag_manage | price_tag_queues |
| `get_customer_tiers_summary()` | `GET /api/customers/tiers/summary` | `customer_router.py:61` get_customer_tiers_summary() | (semua login) | customers |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:51` get_ppn_config() | (semua login) | — |
| `get_price_tag_queue()` | `GET /api/products/price-tags/queue` | `product_router.py:444` get_price_tag_queue() | pricetag_manage | price_tag_queues, products |
| `get_promotions()` | `GET /api/products/promotions/list` | `product_router.py:607` list_promotions() | (semua login) | products, promotions |
| `mark_price_tags_printed()` | `POST /api/products/price-tags/mark-printed` | `product_router.py:540` mark_price_tags_printed() | pricetag_manage | PriceTagStatusEnum, price_tag_queues |

**PriceTagPrintPreviewDialog** — Dialog / Modal · baris 1534 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Preview Cetak Price Tag._
- Dibuka dari: `PriceTagView`
- Membuka: `DashedGridCell`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:51` get_ppn_config() | (semua login) | — |

**AddPriceTagQueueDialog** — Dialog / Modal · baris 2139 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Tambah Produk Manual ke Antrean Cetak Price Tag._
- Dibuka dari: `PriceTagView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `add_to_price_tag_queue()` | `POST /api/products/price-tags/queue` | `product_router.py:513` add_to_price_tag_queue() | pricetag_manage | PriceTagStatusEnum, price_tag_queues, products |
| `get_ppn_config()` | `GET /api/settings/ppn` | `settings_router.py:51` get_ppn_config() | (semua login) | — |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1140` search_products_light() | (semua login) | products |

### `desktop/views/procurement_gr_view.py`

**ProcurementGRView** — View (halaman) · baris 67 · turunan dari `SupplierResolverMixin, SearchDebounceMixin, tk.Frame`
_Halaman Penerimaan Barang Supplier (BPB / LPB)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_goods_receipt()` | `POST /api/procurement/receipts` | `procurement_router.py:1449` create_goods_receipt() | purchase_receipt | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, stock_movements, suppliers |
| `get_goods_receipt()` | `GET /api/procurement/receipts/{receipt_id}` | `procurement_router.py:1430` get_goods_receipt_detail() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:1357` list_goods_receipts() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:986` list_purchase_orders() | purchase_order, purchase_receipt | POStatusEnum, goods_receipts, purchase_order_details, purchase_orders, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_po_view.py`

**ProcurementPOView** — View (halaman) · baris 72 · turunan dari `SupplierResolverMixin, tk.Frame`
_View Manajemen Purchase Order (PO) Supplier dengan Filter, Pagination, & Quick Actions._
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `cancel_purchase_order()` | `PUT /api/procurement/orders/{order_id}/cancel` | `procurement_router.py:1070` cancel_purchase_order() | purchase_order | POStatusEnum, PRStatusEnum, purchase_orders, purchase_requests |
| `create_purchase_order()` | `POST /api/procurement/orders` | `procurement_router.py:1107` create_purchase_order() | purchase_order | POStatusEnum, PRStatusEnum, PaymentTermEnum, products, purchase_order_details, purchase_orders, purchase_requests, suppliers |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_orders()` | `GET /api/procurement/orders` | `procurement_router.py:986` list_purchase_orders() | purchase_order, purchase_receipt | POStatusEnum, goods_receipts, purchase_order_details, purchase_orders, suppliers, users |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:559` list_purchase_requests() | purchase_request, purchase_order | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_pr_view.py`

**ProcurementPRView** — View (halaman) · baris 55 · turunan dari `SupplierResolverMixin, tk.Frame`
_Halaman Terpisah: Pengajuan Permintaan Pembelian (Purchase Request / PR)_
- Dibuka dari: `ProcurementView`
- Membuka: `DatePickerModal`, `ReceiptDialog`, `SearchableSelect`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `approve_purchase_request()` | `PUT /api/procurement/requests/{request_id}/approve` | `procurement_router.py:814` approve_purchase_request() | purchase_request_approval | PRStatusEnum, purchase_requests |
| `create_purchase_request()` | `POST /api/procurement/requests` | `procurement_router.py:681` create_purchase_request() | purchase_request | PRStatusEnum, products, purchase_request_details, purchase_requests |
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_purchase_requests()` | `GET /api/procurement/requests` | `procurement_router.py:559` list_purchase_requests() | purchase_request, purchase_order | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_return_view.py`

**ProcurementReturnView** — View (halaman) · baris 60 · turunan dari `SupplierResolverMixin, SearchDebounceMixin, tk.Frame`
_Halaman Terpisah: Retur Pembelian ke Supplier (Purchase Return)_
- Dibuka dari: `ProcurementView`
- Membuka: `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_purchase_return()` | `POST /api/procurement/returns` | `procurement_router.py:2040` create_purchase_return() | purchase_return | DebtStatusEnum, MovementTypeEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, stock_movements |
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:1357` list_goods_receipts() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_purchase_return()` | `GET /api/procurement/returns/{return_id}` | `procurement_router.py:2023` get_purchase_return_detail() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1926` list_purchase_returns() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/procurement_view.py`

**ProcurementView** — View (halaman) · baris 38 · turunan dari `tk.Frame`
_Kelas agregator terpadu Siklus Pengadaan & Pembelian Barang (Supply Chain Management)._
- Membuka: `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`

### `desktop/views/rbac_dialog.py`

**RolePermissionDialog** — Dialog / Modal · baris 66 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Atur Hak Akses Role & Otoritas Form._
- Dibuka dari: `RBACDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_role()` | `POST /api/auth/roles` | `auth_router.py:467` create_role() | settings_rbac | roles |
| `update_role()` | `PUT /api/auth/roles/{role_id}` | `auth_router.py:500` update_role() | settings_rbac | roles, users |

**UserFormDialog** — Dialog / Modal · baris 296 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Form Tambah / Edit Pengguna._
- Dibuka dari: `RBACDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_user()` | `POST /api/auth/users` | `auth_router.py:605` create_user() | settings_rbac | roles, users, warehouses_stores |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:425` list_roles() | settings_rbac | roles |
| `update_user()` | `PUT /api/auth/users/{user_id}` | `auth_router.py:658` update_user() | settings_rbac | roles, users, warehouses_stores |

**RBACDialog** — Dialog / Modal · baris 678 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Manajemen Hak Akses & Pengguna (RBAC)._
- Dibuka dari: `MainWindow`
- Membuka: `RolePermissionDialog`, `UserFormDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `delete_role()` | `DELETE /api/auth/roles/{role_id}` | `auth_router.py:552` delete_role() | settings_rbac | roles, users |
| `delete_user()` | `DELETE /api/auth/users/{user_id}` | `auth_router.py:812` delete_user() | settings_rbac | roles, users |
| `get_available_permissions()` | `GET /api/auth/permissions/list` | `auth_router.py:420` list_available_permissions() | (semua login) | — |
| `get_roles()` | `GET /api/auth/roles` | `auth_router.py:425` list_roles() | settings_rbac | roles |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `get_users()` | `GET /api/auth/users` | `auth_router.py:574` list_users() | settings_rbac | users |
| `unlock_user()` | `POST /api/auth/users/{user_id}/unlock` | `auth_router.py:796` unlock_user() | settings_rbac | users |

### `desktop/views/recalculation_dialog.py`

**InventoryRecalculationDialog** — Dialog / Modal · baris 54 · turunan dari `KPICardMixin, StandardModal`
_⚡ Modern StandardModal: Dialog UI Engine Rekalkulasi & Sinkronisasi Saldo Persediaan:_
- Dibuka dari: `MainWindow`, `InventoryView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `recalculate_inventory()` | `POST /api/inventory/recalculate` | `inventory_router.py:1968` recalculate_inventory() | inventory_recalculation | ShiftStatusEnum, shift_logs, warehouses_stores |

### `desktop/views/receipt_dialog.py`

**ReceiptDialog** — Dialog / Modal · baris 18 · turunan dari `StandardModal`
- Dibuka dari: `ClosingArchiveView`, `EODView`, `EOMView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`, `ProcurementReturnView`, `ShiftView`

### `desktop/views/receipt_template_dialog.py`

**ReceiptTemplateDialog** — Dialog / Modal · baris 81 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog CRUD Template & Tampilan Nota Kasir Thermal (58mm & 80mm)_
- Dibuka dari: `MainWindow`

### `desktop/views/report_cashier_audit_view.py`

**ReportCashierAuditView** — View (halaman) · baris 54 · turunan dari `tk.Frame`
_🔍 View Laporan Audit Kinerja Kasir & Deteksi Anomali Transaksi (Loss Prevention)._
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_cashier_audit()` | `GET /api/dashboard/analytics/cashier-audit` | `dashboard_router.py:1002` get_cashier_audit_analysis() | dashboard_analytics, shift_close, eod_z_report | shift_logs, transactions, users |

### `desktop/views/report_dead_stock_view.py`

**ReportDeadStockView** — View (halaman) · baris 52 · turunan dari `tk.Frame`
_📦 View Laporan Barang Mati & Slow-Moving Inventory (Modal Tertahan)._

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_dead_stock()` | `GET /api/dashboard/analytics/dead-stock` | `dashboard_router.py:867` get_dead_stock_analysis() | dashboard_analytics, report_stock_card, inventory_stock_view | categories, product_avg_costs, product_stocks, products, racks_shelves, transaction_details, transactions, units |

### `desktop/views/report_financial_view.py`

**ReportFinancialView** — View (halaman) · baris 92 · turunan dari `ctk.CTkFrame`
_Tampilan Layar 5 Laporan Keuangan Pokok & Catatan Berbasis General Ledger._
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_balance_sheet()` | `GET /api/financial/reports/balance-sheet` | `financial_router.py:467` get_balance_sheet_report() | report_financial | — |
| `get_cash_flow_statement()` | `GET /api/financial/reports/cash-flow` | `financial_router.py:526` get_cash_flow_report() | report_financial | — |
| `get_equity_statement()` | `GET /api/financial/reports/equity` | `financial_router.py:514` get_equity_statement_report() | report_financial | — |
| `get_financial_notes()` | `GET /api/financial/reports/notes` | `financial_router.py:554` get_notes_report() | report_financial | — |
| `get_income_statement()` | `GET /api/financial/reports/income-statement` | `financial_router.py:486` get_income_statement_report() | report_financial | — |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `get_trial_balance()` | `GET /api/financial/trial-balance` | `financial_router.py:449` get_trial_balance_report() | accounting_journal, report_financial | — |
| `recalculate_financial_journals()` | `POST /api/financial/recalculate` | `financial_router.py:566` recalculate_financial_reports() | accounting_journal | — |

### `desktop/views/report_kkso_view.py`

**ReportKKSOView** — View (halaman) · baris 56 · turunan dari `KPICardMixin, tk.Frame`
_📑 View Laporan Hasil Stock Opname (KKSO)_
- Membuka: `KKSODocumentPreviewDialog`, `KKSOReconciliationDialog`, `KKSORevisionHistoryDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_stock_opname_reconciliation()` | `GET /api/inventory/opname/{session_id}/reconciliation` | `inventory_router.py:832` get_stock_opname_reconciliation() | inventory_opname, inventory_kkso_report | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions |
| `get_stock_opname_sessions()` | `GET /api/inventory/opname/sessions` | `inventory_router.py:313` list_stock_opname_sessions() | inventory_opname, inventory_kkso_report | stock_opname_items, stock_opname_sessions |

### `desktop/views/report_movement_summary_view.py`

**ReportMovementSummaryView** — View (halaman) · baris 67 · turunan dari `KPICardMixin, tk.Frame`
_📊 View Laporan Rekapitulasi Mutasi Stok Barang (Stock Movement Summary Report)_
- Dibuka dari: `ReportStockOverviewView`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_daily_stock_balances()` | `GET /api/inventory/daily-balances` | `inventory_router.py:1525` get_daily_stock_balances_api() | report_stock_card, report_movement_summary, inventory_recalculation | daily_stock_balances, product_stocks, products |
| `get_monthly_stock_balances()` | `GET /api/inventory/monthly-balances` | `inventory_router.py:1780` get_monthly_stock_balances_api() | report_movement_summary, report_stock_card, inventory_recalculation | daily_stock_balances, monthly_stock_balances, products |

### `desktop/views/report_product_abc_view.py`

**ReportProductABCView** — View (halaman) · baris 48 · turunan dari `tk.Frame`
_📊 View Laporan Analisis Pareto ABC & Kontribusi Margin Produk._
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_abc_analysis()` | `GET /api/dashboard/analytics/abc-analysis` | `dashboard_router.py:726` get_product_abc_analysis() | dashboard_analytics, report_sales | categories, products, transaction_details, transactions, units |

### `desktop/views/report_purchase_bpb_view.py`

**BPBDetailModal** — Dialog / Modal · baris 82 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen BPB / LPB (Read-Only)_
- Dibuka dari: `ReportPurchaseBPBView`

**ReportPurchaseBPBView** — View (halaman) · baris 493 · turunan dari `KPICardMixin, tk.Frame`
_Halaman Laporan Pembelian & Penerimaan Barang (BPB / LPB)_
- Membuka: `DatePickerModal`, `BPBDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_goods_receipts()` | `GET /api/procurement/receipts` | `procurement_router.py:1357` list_goods_receipts() | purchase_receipt, report_purchase_bpb | goods_receipt_details, goods_receipts, purchase_orders, suppliers |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_purchase_return_view.py`

**PurchaseReturnDetailModal** — Dialog / Modal · baris 74 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen Retur Pembelian ke Supplier (Read-Only)._
- Dibuka dari: `ReportPurchaseReturnView`

**ReportPurchaseReturnView** — View (halaman) · baris 287 · turunan dari `tk.Frame`
_📊 View Laporan Retur Pembelian ke Supplier (Purchase Return Report)_
- Membuka: `DatePickerModal`, `PurchaseReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_all_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1926` list_purchase_returns() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users |
| `get_purchase_returns()` | `GET /api/procurement/returns` | `procurement_router.py:1926` list_purchase_returns() | purchase_return, report_purchase_return | purchase_return_details, purchase_returns, suppliers, users |
| `get_suppliers()` | `GET /api/procurement/suppliers` | `procurement_router.py:93` list_suppliers() | (semua login) | POStatusEnum, products, purchase_orders, suppliers |

### `desktop/views/report_sales_return_view.py`

**SalesReturnDetailModal** — Dialog / Modal · baris 71 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Pengembalian Barang Retur Penjualan (Read-Only)._
- Dibuka dari: `ReportSalesReturnView`

**ReportSalesReturnView** — View (halaman) · baris 208 · turunan dari `tk.Frame`
_📊 View Laporan Retur Penjualan Konsumen (Sales Return Report)_
- Membuka: `DatePickerModal`, `SalesReturnDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_all_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:3054` list_sales_returns() | pos_return, report_sales_return | products, sales_return_details, sales_returns, transactions, users |
| `get_sales_returns()` | `GET /api/pos/returns` | `pos_router.py:3054` list_sales_returns() | pos_return, report_sales_return | products, sales_return_details, sales_returns, transactions, users |

### `desktop/views/report_sales_view.py`

**SalesDetailModal** — Dialog / Modal · baris 88 · turunan dari `tk.Toplevel`
_Modal Dialog Rincian Dokumen Struk Transaksi Penjualan (Read-Only)_
- Dibuka dari: `ReportSalesView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:2461` get_transaction_receipt() | pos, pos_history, report_sales | CustomerTierEnum, sales_return_details, sales_returns, transaction_details, transactions |

**ReportSalesView** — View (halaman) · baris 532 · turunan dari `KPICardMixin, ctk.CTkFrame`
_Halaman Laporan Penjualan & Transaksi Kasir Toko_
- Membuka: `DatePickerModal`, `SalesDetailModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_all_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:2069` get_sales_by_items_summary() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:1593` list_transactions() | pos_history, report_sales, pos | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_all_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:1928` list_transaction_details() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |
| `get_customers()` | `GET /api/customers` | `customer_router.py:75` list_customers() | (semua login) | CustomerTierEnum, customers |
| `get_pos_sales_by_items()` | `GET /api/pos/transactions/items-summary` | `pos_router.py:2069` get_sales_by_items_summary() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transaction()` | `GET /api/pos/transactions/{transaction_no}` | `pos_router.py:2461` get_transaction_receipt() | pos, pos_history, report_sales | CustomerTierEnum, sales_return_details, sales_returns, transaction_details, transactions |
| `get_pos_transactions()` | `GET /api/pos/transactions` | `pos_router.py:1593` list_transactions() | pos_history, report_sales, pos | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_details()` | `GET /api/pos/transactions/details` | `pos_router.py:1928` list_transaction_details() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_pos_transactions_summary()` | `GET /api/pos/transactions/summary` | `pos_router.py:1757` get_transactions_summary() | report_sales, pos_history | categories, customers, products, shift_logs, transaction_details, transactions, users |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:1430` list_shifts() | shift_open, shift_close, eod_z_report, period_archive | ShiftStatusEnum, shift_logs, transactions |

### `desktop/views/report_stock_card_view.py`

**ReportStockCardView** — View (halaman) · baris 67 · turunan dari `KPICardMixin, tk.Frame`
_📋 View Laporan Kartu Stok Persediaan Barang (Inventory Stock Card Report)_
- Dibuka dari: `ReportStockOverviewView`
- Membuka: `DatePickerModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_stock_card()` | `GET /api/inventory/stock-card` | `inventory_router.py:1493` get_stock_card() | report_stock_card, inventory_opname | — |
| `search_products_light()` | `GET /api/products/search` | `product_router.py:1140` search_products_light() | (semua login) | products |

### `desktop/views/report_stock_overview_view.py`

**ReportStockPositionTab** — View (halaman) · baris 69 · turunan dari `KPICardMixin, tk.Frame`
_📦 Sub-Tab 1: Posisi & Saldo Stok Barang (Current Stock Balance & Valuation Report)_
- Dibuka dari: `ReportStockOverviewView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `get_all_products()` | `GET /api/products` | `product_router.py:1211` list_products() | (semua login) | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units |
| `get_categories()` | `GET /api/products/categories` | `product_router.py:39` list_categories() | (semua login) | categories |

**ReportStockOverviewView** — View (halaman) · baris 585 · turunan dari `KPICardMixin, tk.Frame`
_🏢 View Laporan Persediaan & Mutasi Stok Terpadu (Unified Inventory & Stock Report)_
- Membuka: `ReportMovementSummaryView`, `ReportStockCardView`, `ReportStockPositionTab`

### `desktop/views/report_tax_recap_view.py`

**TaxInvoiceStandardModal** — Dialog / Modal · baris 61 · turunan dari `tk.Toplevel`
_Modal Dialog Pratinjau & Cetak Dokumen Faktur Pajak Standar / Komersial._
- Dibuka dari: `ReportTaxRecapView`

**ReportTaxRecapView** — View (halaman) · baris 229 · turunan dari `tk.Frame`
_⚡ Layar Khusus Rekapitulasi PPN & Dokumen e-Faktur Pajak (SPT Masa PPN 1111)._
- Membuka: `DatePickerModal`, `TaxInvoiceStandardModal`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `export_efaktur_csv()` | `GET /api/accounting/efaktur/export-csv` | `accounting_router.py:1024` export_efaktur_csv() | report_tax_recap | goods_receipts, transaction_details, transactions |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `get_tax_details()` | `GET /api/accounting/tax-details` | `accounting_router.py:830` get_tax_details() | report_tax_recap | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions |

### `desktop/views/searchable_select.py`

**SearchableSelect** — View (halaman) · baris 29 · turunan dari `tk.Frame`
_Searchable dropdown component with live filtering and debounce._
- Dibuka dari: `ManualJournalModal`, `StockCardDialog`, `MasterProductView`, `ProcurementGRView`, `ProcurementPOView`, `ProcurementPRView`

### `desktop/views/shift_view.py`

**ShiftView** — View (halaman) · baris 50 · turunan dari `tk.Frame`
- Membuka: `DatePickerModal`, `ReceiptDialog`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `close_shift()` | `POST /api/shifts/close` | `shift_router.py:807` close_shift() | shift_close | ShiftStatusEnum, shift_logs, users |
| `get_shift_cash_movements()` | `GET /api/shifts/{shift_id}/cash-movements` | `shift_router.py:559` get_shift_cash_movements() | (semua login) | cash_movements, shift_logs |
| `get_shift_detail()` | `GET /api/shifts/{shift_id}` | `shift_router.py:1334` get_shift_detail() | (semua login) | ShiftStatusEnum, shift_logs, transactions |
| `get_shift_history()` | `GET /api/shifts` | `shift_router.py:1430` list_shifts() | shift_open, shift_close, eod_z_report, period_archive | ShiftStatusEnum, shift_logs, transactions |
| `get_x_report()` | `GET /api/shifts/{shift_id}/x-report` | `shift_router.py:1253` get_x_report() | (semua login) | ShiftStatusEnum, shift_logs |
| `open_shift()` | `POST /api/shifts/open` | `shift_router.py:259` open_shift() | shift_open, shift_close | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores |
| `reconcile_shift()` | `POST /api/shifts/{shift_id}/reconcile` | `shift_router.py:981` reconcile_shift() | shift_close, eod_z_report | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, users |
| `record_cash_movement()` | `POST /api/shifts/cash-movement` | `shift_router.py:440` record_cash_movement() | shift_cash_move, shift_open, shift_close | CashMovementEnum, ShiftStatusEnum, cash_movements, shift_logs |
| `reopen_shift()` | `POST /api/shifts/{shift_id}/reopen` | `shift_router.py:1087` reopen_shift() | shift_close, eod_z_report | ShiftStatusEnum, shift_logs, transactions |

### `desktop/views/shortcuts_dialog.py`

**ShortcutsDialog** — Dialog / Modal · baris 22 · turunan dari `StandardModal`
_Dialog Panduan Lengkap Tombol Pintas Keyboard (Keyboard Shortcuts)_
- Dibuka dari: `MainWindow`, `AboutDialog`

### `desktop/views/standby_dialog.py`

**StandbyDialog** — Dialog / Modal · baris 44 · turunan dari `tk.Toplevel`
_Dialog Mode Siaga / Idle Terminal Lock Screen_
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `verify_self()` | `POST /api/auth/verify-self` | `auth_router.py:263` verify_self() | (semua login) | — |
| `verify_supervisor()` | `POST /api/auth/verify-supervisor` | `auth_router.py:330` verify_supervisor() | (publik) | users |

### `desktop/views/station_config_dialog.py`

**StationConfigDialog** — Dialog / Modal · baris 158 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog CRUD Konfigurasi Station POS & Identifikasi Perangkat Keras_
- Dibuka dari: `MainWindow`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_terminal()` | `POST /api/terminals` | `terminal_router.py:77` create_terminal() | settings_station | pos_terminals, warehouses_stores |
| `delete_terminal()` | `DELETE /api/terminals/{id}` | `terminal_router.py:207` delete_terminal() | settings_station | pos_terminals, shift_logs |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `get_terminals()` | `GET /api/terminals` | `terminal_router.py:15` get_all_terminals() | settings_station | pos_terminals |
| `update_terminal()` | `PUT /api/terminals/{id}` | `terminal_router.py:133` update_terminal() | settings_station | ShiftStatusEnum, pos_terminals, shift_logs, warehouses_stores |

### `desktop/views/store_profile_dialog.py`

**MultilineEntry** — Kelas lain · baris 28 · turunan dari `tk.Text`
_Text Area multi-baris yang kompatibel 100% dengan antarmuka tk.Entry (get, delete, insert)_
- Dibuka dari: `StoreProfileDialog`

**StoreProfileDialog** — Dialog / Modal · baris 70 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Profil Toko & Cabang (Khusus Role Admin)_
- Dibuka dari: `MainWindow`
- Membuka: `MultilineEntry`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `create_store()` | `POST /api/stores` | `store_router.py:369` create_store() | settings_profile | warehouses_stores |
| `get_stores()` | `GET /api/stores` | `store_router.py:355` list_stores() | (semua login) | warehouses_stores |
| `update_store()` | `PUT /api/stores/{store_id}` | `store_router.py:406` update_store() | settings_profile | warehouses_stores |

### `desktop/views/supervisor_override_dialog.py`

**SupervisorOverrideDialog** — Dialog / Modal · baris 28 · turunan dari `tk.Toplevel`
_Dialog Otorisasi Cepat Supervisor / Asisten Toko (Quick Supervisor Override)_
- Dibuka dari: `MainWindow`, `POSView`

| api_client | Endpoint | Fungsi router | Role | Tabel Terkait |
|---|---|---|---|---|
| `verify_supervisor()` | `POST /api/auth/verify-supervisor` | `auth_router.py:330` verify_supervisor() | (publik) | users |

### `desktop/views/telegram_config_dialog.py`

**TelegramConfigDialog** — Dialog / Modal · baris 42 · turunan dari `StandardModal`
_⚡ Modern StandardModal: Dialog Konfigurasi API Telegram & Penerima Notifikasi_
- Dibuka dari: `MainWindow`

### `desktop/views/view_mixins.py`

**KPICardMixin** — Kelas lain · baris 15
_Mixin komponen terpadu untuk membuat kartu ringkasan metrik (KPI Card)_

**SupplierResolverMixin** — Kelas lain · baris 82
_Mixin terpadu untuk konversi label combobox supplier menjadi ID numerik_

**SearchDebounceMixin** — Kelas lain · baris 101
_Mixin terpadu untuk mendebounce kueri input pencarian teks pada tampilan data master & laporan._

## 3. Katalog Endpoint Backend (Dependency Mapping)

### `app/routers/accounting_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/accounting/payables` | `GET` | accounting_ap | `Optional[int]` | accounts_payable, suppliers | — (tidak dipanggil desktop) |
| `/api/accounting/payables/{payable_id}` | `GET` | accounting_ap | `int` | accounts_payable | — (tidak dipanggil desktop) |
| `/api/accounting/payables/{payable_id}/installments` | `POST` | accounting_ap | `int` | CashMovementEnum, DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_payable, cash_movements, payable_installments, shift_logs | InstallmentPaymentModal |
| `/api/accounting/receivables` | `GET` | accounting_ar | `Optional[int]` | accounts_receivable, customers | — (tidak dipanggil desktop) |
| `/api/accounting/receivables/{receivable_id}` | `GET` | accounting_ar | `int` | accounts_receivable | — (tidak dipanggil desktop) |
| `/api/accounting/receivables/{receivable_id}/installments` | `POST` | accounting_ar | `int` | CashMovementEnum, DebtStatusEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, cash_movements, receivable_installments, shift_logs | InstallmentPaymentModal |
| `/api/accounting/summary` | `GET` | accounting_ap, accounting_ar | `Optional[int]` | DebtStatusEnum, accounts_payable, accounts_receivable | AccountingAPView, AccountingARView, AccountingLedgerView |
| `/api/accounting/tax-summary` | `GET` | report_tax_recap | `Optional[int]` | goods_receipts, purchase_returns, sales_returns, transactions | — (tidak dipanggil desktop) |
| `/api/accounting/tax-details` | `GET` | report_tax_recap | `Optional[int]` | goods_receipts, purchase_returns, sales_returns, transaction_details, transactions | ReportTaxRecapView |
| `/api/accounting/efaktur/export-csv` | `GET` | report_tax_recap | `Optional[int]` | goods_receipts, transaction_details, transactions | ReportTaxRecapView |
| `/api/accounting/journals/manual` | `POST` | accounting_journal | `JournalEntryManualCreate` | — | — (tidak dipanggil desktop) |
| `/api/accounting/journals/opening-balance` | `POST` | accounting_opening_balance | `OpeningBalanceCreate` | — | — (tidak dipanggil desktop) |

### `app/routers/auth_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/auth/login` | `POST` | (publik) | `LoginSchema` | users | LoginDialog |
| `/api/auth/token` | `POST` | (publik) | `OAuth2PasswordRequestForm` | — | — (tidak dipanggil desktop) |
| `/api/auth/logout` | `POST` | (semua login) | — | — | MainWindow |
| `/api/auth/me` | `GET` | (semua login) | — | — | — (tidak dipanggil desktop) |
| `/api/auth/verify-admin` | `POST` | settings_database_reset, settings_db | `VerifyAdminSchema` | — | BackupRestoreDialog |
| `/api/auth/verify-self` | `POST` | (semua login) | `VerifySelfSchema` | — | StandbyDialog |
| `/api/auth/verify-supervisor` | `POST` | (publik) | `VerifySupervisorSchema` | users | StandbyDialog, SupervisorOverrideDialog |
| `/api/auth/permissions/list` | `GET` | (semua login) | — | — | RBACDialog |
| `/api/auth/roles` | `GET` | settings_rbac | — | roles | RBACDialog, UserFormDialog |
| `/api/auth/roles` | `POST` | settings_rbac | `RoleCreateSchema` | roles | RolePermissionDialog |
| `/api/auth/roles/{role_id}` | `PUT` | settings_rbac | `int` | roles, users | RolePermissionDialog |
| `/api/auth/roles/{role_id}` | `DELETE` | settings_rbac | `int` | roles, users | RBACDialog |
| `/api/auth/users` | `GET` | settings_rbac | — | users | RBACDialog |
| `/api/auth/users` | `POST` | settings_rbac | `UserCreateSchema` | roles, users, warehouses_stores | UserFormDialog |
| `/api/auth/users/{user_id}` | `PUT` | settings_rbac | `int` | roles, users, warehouses_stores | UserFormDialog |
| `/api/auth/users/{user_id}/unlock` | `POST` | settings_rbac | `int` | users | RBACDialog |
| `/api/auth/users/{user_id}` | `DELETE` | settings_rbac | `int` | roles, users | RBACDialog |

### `app/routers/customer_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/customers/tiers/summary` | `GET` | (semua login) | — | customers | PriceTagView |
| `/api/customers` | `GET` | (semua login) | `Optional[str]` | CustomerTierEnum, customers | MasterCustomerView, POSView, ReportSalesView |
| `/api/customers/lookup/search` | `GET` | (semua login) | `str` | customers | POSView |
| `/api/customers/next-code` | `GET` | (semua login) | — | — | MasterCustomerView |
| `/api/customers/{customer_id}` | `GET` | (semua login) | `int` | customers | — (tidak dipanggil desktop) |
| `/api/customers` | `POST` | master_customers | `CustomerCreate` | CustomerTierEnum, customer_audit_logs, customers, users | MasterCustomerView |
| `/api/customers/{customer_id}` | `PUT` | master_customers | `int` | CustomerTierEnum, customer_audit_logs, customers | MasterCustomerView |
| `/api/customers/{customer_id}` | `DELETE` | master_customers | `int` | DebtStatusEnum, accounts_receivable, customer_audit_logs, customers | MasterCustomerView |
| `/api/customers/{customer_id}/adjust-points` | `POST` | customer_points_adjust | `int` | customer_point_mutations, customers, users | MasterCustomerView |
| `/api/customers/{customer_id}/recalculate-stats` | `POST` | customer_points_adjust | `int` | customers | — (tidak dipanggil desktop) |
| `/api/customers/recalculate-all` | `POST` | customer_points_adjust | `bool` | — | MasterCustomerView |

### `app/routers/dashboard_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/dashboard/summary` | `GET` | dashboard_analytics | `Optional[int]` | CashMovementEnum, DebtStatusEnum, PaymentMethodEnum, PriceTagStatusEnum, ShiftStatusEnum, accounts_payable, accounts_receivable, cash_movements, categories, goods_receipt_details, price_tag_queues, product_stocks, products, roles, sales_return_details, sales_returns, shift_logs, transaction_details, transaction_payments, transactions | DashboardView |
| `/api/dashboard/analytics/abc-analysis` | `GET` | dashboard_analytics, report_sales | `Optional[int]` | categories, products, transaction_details, transactions, units | ReportProductABCView |
| `/api/dashboard/analytics/dead-stock` | `GET` | dashboard_analytics, report_stock_card, inventory_stock_view | `Optional[int]` | categories, product_avg_costs, product_stocks, products, racks_shelves, transaction_details, transactions, units | ReportDeadStockView |
| `/api/dashboard/analytics/cashier-audit` | `GET` | dashboard_analytics, shift_close, eod_z_report | `Optional[int]` | shift_logs, transactions, users | ReportCashierAuditView |
| `/api/dashboard/analytics/expiring-batches` | `GET` | dashboard_analytics, inventory_stock_view | `Optional[int]` | categories, goods_receipt_details, product_stocks, products, units | — (tidak dipanggil desktop) |

### `app/routers/eod_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/eod/close-day` | `POST` | eod_z_report | `CloseTheDaySchema` | CashMovementEnum, ClosingStatusEnum, PaymentMethodEnum, ShiftStatusEnum, cash_movements, daily_closings, sales_returns, shift_logs, transaction_details, transaction_payments, transactions, warehouses_stores | EODView |
| `/api/eod/reopen-day` | `POST` | eod_z_report | `ReopenTheDaySchema` | JournalSourceTypeEnum, daily_closings, daily_stock_balances, journal_entries, transactions, warehouses_stores | EODView |
| `/api/eod/pending-status` | `GET` | (semua login) | `Optional[int]` | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, transactions | EODView, MainWindow |
| `/api/eod/pending-dates` | `GET` | (semua login) | `Optional[int]` | — | — (tidak dipanggil desktop) |
| `/api/eod/history` | `GET` | eod_z_report, period_archive | `Optional[int]` | daily_closings | ClosingArchiveView, EODView |
| `/api/eod/{closing_no}` | `GET` | eod_z_report, period_archive | `str` | daily_closings, shift_logs, transactions | ClosingArchiveView, EODView |
| `/api/eod/monthly/preview` | `GET` | eom_closing, period_archive | `int` | daily_closings, monthly_closings, shift_logs, transactions, warehouses_stores | EOMView |
| `/api/eod/close-month` | `POST` | eom_closing | `CloseTheMonthSchema` | ClosingStatusEnum, daily_closings, monthly_closings, monthly_stock_balances, shift_logs, transactions, warehouses_stores | EOMView |
| `/api/eod/reopen-month` | `POST` | eom_closing | `ReopenTheMonthSchema` | JournalSourceTypeEnum, daily_closings, journal_entries, monthly_closings, monthly_stock_balances, warehouses_stores | EOMView |
| `/api/eod/monthly/history` | `GET` | eom_closing, period_archive | `Optional[int]` | monthly_closings | ClosingArchiveView, EOMView |
| `/api/eod/monthly-report/{closing_no}` | `GET` | eom_closing, period_archive | `str` | monthly_closings | ClosingArchiveView, EOMView |

### `app/routers/financial_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/financial/coa` | `GET` | accounting_coa, accounting_journal | `Optional[str]` | accounts | AccountingCoAView, AccountingJournalView, AccountingOpeningBalanceModal, ManualJournalModal |
| `/api/financial/coa` | `POST` | accounting_coa | `AccountCreate` | AccountTypeEnum, NormalBalanceEnum, accounts | AccountFormModal |
| `/api/financial/coa/{account_id}` | `PUT` | accounting_coa | `int` | accounts | AccountFormModal |
| `/api/financial/coa/{account_id}` | `DELETE` | accounting_coa | `int` | accounts, journal_lines | AccountingCoAView |
| `/api/financial/journal` | `GET` | accounting_journal | `Optional[int]` | journal_entries, journal_lines | AccountingJournalView |
| `/api/financial/journal/{identifier}` | `GET` | accounting_journal | `str` | journal_entries, journal_lines | — (tidak dipanggil desktop) |
| `/api/financial/journal` | `POST` | accounting_journal | `JournalEntryManualCreate` | JournalSourceTypeEnum, warehouses_stores | ManualJournalModal |
| `/api/financial/opening-balance` | `GET` | accounting_opening_balance | `int` | JournalSourceTypeEnum, journal_entries, journal_lines | AccountingOpeningBalanceModal |
| `/api/financial/opening-balance` | `POST` | accounting_opening_balance | `OpeningBalanceCreate` | — | AccountingOpeningBalanceModal |
| `/api/financial/trial-balance` | `GET` | accounting_journal, report_financial | `Optional[str]` | — | ReportFinancialView |
| `/api/financial/reports/balance-sheet` | `GET` | report_financial | `Optional[str]` | — | ReportFinancialView |
| `/api/financial/reports/income-statement` | `GET` | report_financial | `Optional[str]` | — | ReportFinancialView |
| `/api/financial/reports/equity` | `GET` | report_financial | `int` | — | ReportFinancialView |
| `/api/financial/reports/cash-flow` | `GET` | report_financial | `Optional[str]` | — | ReportFinancialView |
| `/api/financial/reports/notes` | `GET` | report_financial | `int` | — | ReportFinancialView |
| `/api/financial/recalculate` | `POST` | accounting_journal | `Optional[int]` | — | ReportFinancialView |

### `app/routers/inventory_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/inventory/opname/start` | `POST` | inventory_opname_start | `StockOpnameStartRequest` | OpnameStatusEnum, OpnameTypeEnum, product_stocks, products, stock_opname_items, stock_opname_sessions, warehouses_stores | StartKKSODialog |
| `/api/inventory/opname/active` | `GET` | (opsional) | `Optional[int]` | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | InventoryView |
| `/api/inventory/opname/sessions` | `GET` | inventory_opname, inventory_kkso_report | `Optional[int]` | stock_opname_items, stock_opname_sessions | KKSOReportDialog, ReportKKSOView |
| `/api/inventory/opname/{session_id}` | `GET` | (opsional) | `int` | products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `/api/inventory/opname/{session_id}/count` | `POST` | (opsional) | `int` | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSOPhysicalCountDialog |
| `/api/inventory/opname/{session_id}/add-item` | `POST` | (opsional) | `int` | OpnameStatusEnum, product_stocks, products, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `/api/inventory/opname/{session_id}/lock-draft` | `POST` | inventory_opname_count | `int` | OpnameStatusEnum, stock_opname_items, stock_opname_sessions | KKSOPhysicalCountDialog |
| `/api/inventory/opname/{session_id}/revisions` | `POST` | inventory_opname_count | `int` | OpnameStatusEnum, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSORevisionDialog |
| `/api/inventory/opname/{session_id}/revisions` | `GET` | inventory_opname, inventory_kkso_report | `int` | stock_opname_revisions | KKSORevisionHistoryDialog |
| `/api/inventory/opname/{session_id}/reconciliation` | `GET` | inventory_opname, inventory_kkso_report | `int` | MovementTypeEnum, products, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions | KKSOReconciliationDialog, KKSOReportDialog, ReportKKSOView |
| `/api/inventory/opname/{session_id}/finalize` | `POST` | inventory_opname_finalize | `int` | MovementTypeEnum, OpnameStatusEnum, product_stocks, stock_movements, stock_opname_items, stock_opname_sessions | KKSOReconciliationDialog |
| `/api/inventory/opname/{session_id}/cancel` | `POST` | inventory_opname_cancel | `int` | OpnameStatusEnum, stock_opname_sessions | InventoryView |
| `/api/inventory/stock-opname` | `POST` | inventory_opname_finalize | `StockOpnameRequest` | MovementTypeEnum, OpnameStatusEnum, product_stocks, products, stock_movements, stock_opname_sessions | InventoryView |
| `/api/inventory/movements` | `GET` | (semua login) | `Optional[int]` | stock_movements | — (tidak dipanggil desktop) |
| `/api/inventory/low-stock-alerts` | `GET` | (semua login) | `Optional[int]` | categories, product_stocks, products | InventoryView |
| `/api/inventory/mobile/opname` | `GET` | (publik) | — | — | — (tidak dipanggil desktop) |
| `/api/inventory/server-info` | `GET` | (semua login) | — | — | KKSOQRCodeDialog |
| `/api/inventory/stock-card` | `GET` | report_stock_card, inventory_opname | `int` | — | ReportStockCardView, StockCardDialog |
| `/api/inventory/daily-balances` | `GET` | report_stock_card, report_movement_summary, inventory_recalculation | `int` | daily_stock_balances, product_stocks, products | ReportMovementSummaryView, StockMovementSummaryDialog |
| `/api/inventory/monthly-balances` | `GET` | report_movement_summary, report_stock_card, inventory_recalculation | `int` | daily_stock_balances, monthly_stock_balances, products | ReportMovementSummaryView, StockMovementSummaryDialog |
| `/api/inventory/recalculate` | `POST` | inventory_recalculation | `int` | ShiftStatusEnum, shift_logs, warehouses_stores | InventoryRecalculationDialog |

### `app/routers/license_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/license/activate` | `POST` | settings_profile | `LicenseActivationRequest` | — | ActivationDialog |
| `/api/license/verify` | `POST` | (publik) | `LicenseVerificationRequest` | — | — (tidak dipanggil desktop) |

### `app/routers/pos_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/pos/scan` | `GET` | pos | `str` | goods_receipt_details, goods_receipts, product_stocks, products | POSView, PromoDetailModal |
| `/api/pos/checkout/preview` | `POST` | pos | `POSCartPreviewSchema` | — | POSView |
| `/api/pos/checkout` | `POST` | pos | `POSCheckoutSchema` | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, daily_stock_balances, product_stocks, shift_logs, stock_movements, transaction_details, transaction_payments, transactions | POSView |
| `/api/pos/transactions` | `GET` | pos_history, report_sales, pos | `Optional[int]` | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `/api/pos/transactions/summary` | `GET` | report_sales, pos_history | `Optional[int]` | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `/api/pos/transactions/details` | `GET` | report_sales, pos_history | `Optional[int]` | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `/api/pos/transactions/items-summary` | `GET` | report_sales, pos_history | `Optional[int]` | categories, customers, products, shift_logs, transaction_details, transactions, users | ReportSalesView |
| `/api/pos/transactions/{transaction_no}` | `GET` | pos, pos_history, report_sales | `str` | CustomerTierEnum, sales_return_details, sales_returns, transaction_details, transactions | POSSalesReturnModal, POSSalesReturnView, ReportSalesView, SalesDetailModal |
| `/api/pos/return` | `POST` | pos_return | `POSReturnSchema` | CustomerTierEnum, DebtStatusEnum, MovementTypeEnum, PaymentMethodEnum, ShiftStatusEnum, accounts_receivable, customers, daily_stock_balances, product_stocks, sales_return_details, sales_returns, shift_logs, stock_movements, transactions | POSSalesReturnModal, POSSalesReturnView |
| `/api/pos/returns` | `GET` | pos_return, report_sales_return | `Optional[int]` | products, sales_return_details, sales_returns, transactions, users | ReportSalesReturnView |

### `app/routers/procurement_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/procurement/suppliers` | `GET` | (semua login) | `Optional[str]` | POStatusEnum, products, purchase_orders, suppliers | MasterProductView, MasterSupplierView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProcurementReturnView, ReportPurchaseBPBView, ReportPurchaseReturnView |
| `/api/procurement/suppliers/{supplier_id}` | `GET` | (semua login) | `int` | POStatusEnum, products, purchase_orders, suppliers | — (tidak dipanggil desktop) |
| `/api/procurement/suppliers` | `POST` | master_suppliers | `SupplierCreate` | supplier_audit_logs, suppliers | MasterSupplierView |
| `/api/procurement/suppliers/{supplier_id}` | `PUT` | master_suppliers | `int` | supplier_audit_logs, suppliers | MasterSupplierView |
| `/api/procurement/suppliers/{supplier_id}` | `DELETE` | master_suppliers | `int` | DebtStatusEnum, POStatusEnum, accounts_payable, purchase_orders, supplier_audit_logs, suppliers | MasterSupplierView |
| `/api/procurement/suppliers/{supplier_id}/audit-logs` | `GET` | master_suppliers | `int` | supplier_audit_logs, suppliers | — (tidak dipanggil desktop) |
| `/api/procurement/requests` | `GET` | purchase_request, purchase_order | `Optional[int]` | PRStatusEnum, products, purchase_request_details, purchase_requests, suppliers, users | ProcurementPOView, ProcurementPRView |
| `/api/procurement/requests` | `POST` | purchase_request | `PRCreateSchema` | PRStatusEnum, products, purchase_request_details, purchase_requests | ProcurementPRView |
| `/api/procurement/requests/{request_id}/approve` | `PUT` | purchase_request_approval | `int` | PRStatusEnum, purchase_requests | ProcurementPRView |
| `/api/procurement/orders` | `GET` | purchase_order, purchase_receipt | `Optional[int]` | POStatusEnum, goods_receipts, purchase_order_details, purchase_orders, suppliers, users | ProcurementGRView, ProcurementPOView |
| `/api/procurement/orders/{order_id}` | `GET` | purchase_order, purchase_receipt | `int` | purchase_order_details, purchase_orders | — (tidak dipanggil desktop) |
| `/api/procurement/orders/{order_id}/cancel` | `PUT` | purchase_order | `int` | POStatusEnum, PRStatusEnum, purchase_orders, purchase_requests | ProcurementPOView |
| `/api/procurement/orders` | `POST` | purchase_order | `POCreateSchema` | POStatusEnum, PRStatusEnum, PaymentTermEnum, products, purchase_order_details, purchase_orders, purchase_requests, suppliers | ProcurementPOView |
| `/api/procurement/receipts` | `GET` | purchase_receipt, report_purchase_bpb | `Optional[int]` | goods_receipt_details, goods_receipts, purchase_orders, suppliers | ProcurementGRView, ProcurementReturnView, ReportPurchaseBPBView |
| `/api/procurement/receipts/{receipt_id}` | `GET` | purchase_receipt, report_purchase_bpb | `int` | goods_receipt_details, goods_receipts | ProcurementGRView |
| `/api/procurement/receipts` | `POST` | purchase_receipt | `GoodsReceiptCreateSchema` | DebtStatusEnum, MovementTypeEnum, POStatusEnum, PaymentTermEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_order_details, purchase_orders, stock_movements, suppliers | ProcurementGRView |
| `/api/procurement/returns` | `GET` | purchase_return, report_purchase_return | `Optional[int]` | purchase_return_details, purchase_returns, suppliers, users | ProcurementReturnView, ReportPurchaseReturnView |
| `/api/procurement/returns/{return_id}` | `GET` | purchase_return, report_purchase_return | `int` | purchase_return_details, purchase_returns | ProcurementReturnView |
| `/api/procurement/returns` | `POST` | purchase_return | `PurchaseReturnCreateSchema` | DebtStatusEnum, MovementTypeEnum, accounts_payable, daily_stock_balances, goods_receipt_details, goods_receipts, product_stocks, products, purchase_return_details, purchase_returns, stock_movements | ProcurementReturnView |

### `app/routers/product_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/products/categories` | `GET` | (semua login) | `Optional[str]` | categories | AddManualBarcodeDialog, InventoryView, MasterCategoryView, MasterProductView, MasterPromoView, ReportSalesView, ReportStockPositionTab |
| `/api/products/categories` | `POST` | master_categories | `CategoryCreate` | categories, category_audit_logs | MasterCategoryView |
| `/api/products/categories/{cat_id}` | `PUT` | master_categories | `int` | categories, category_audit_logs, products | MasterCategoryView |
| `/api/products/categories/{cat_id}` | `DELETE` | master_categories | `int` | categories, category_audit_logs, products | MasterCategoryView |
| `/api/products/units` | `GET` | (semua login) | `Optional[str]` | units | MasterProductView, MasterUnitView |
| `/api/products/units` | `POST` | master_units | `UnitCreate` | units | MasterUnitView |
| `/api/products/units/{unit_id}` | `PUT` | master_units | `int` | products, units | MasterUnitView |
| `/api/products/units/{unit_id}` | `DELETE` | master_units | `int` | products, units | MasterUnitView |
| `/api/products/price-tags/queue` | `GET` | pricetag_manage | `Optional[str]` | price_tag_queues, products | PriceTagView |
| `/api/products/price-tags/queue` | `POST` | pricetag_manage | `PriceTagQueueCreate` | PriceTagStatusEnum, price_tag_queues, products | AddPriceTagQueueDialog |
| `/api/products/price-tags/mark-printed` | `POST` | pricetag_manage | `Union[PriceTagMarkPrintedRequest, List[int]]` | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `/api/products/price-tags/queue/{queue_id}` | `DELETE` | pricetag_manage | `int` | price_tag_queues | PriceTagView |
| `/api/products/price-tags/clear-completed` | `DELETE` | pricetag_manage | `Optional[int]` | PriceTagStatusEnum, price_tag_queues | PriceTagView |
| `/api/products/units/list` | `GET` | (semua login) | — | units | — (tidak dipanggil desktop) |
| `/api/products/promotions/list` | `GET` | (semua login) | `Optional[str]` | products, promotions | MasterPromoView, POSView, PriceTagView |
| `/api/products/promotions/simulate` | `POST` | (semua login) | `PromoSimulationRequest` | products | MasterPromoView |
| `/api/products/promotions` | `POST` | master_promos | `PromotionCreate` | PriceTagStatusEnum, PromotionTypeEnum, price_tag_queues, products, promotions | MasterPromoView |
| `/api/products/promotions/{promo_id}` | `PUT` | master_promos | `int` | PromotionTypeEnum, products, promotions | MasterPromoView |
| `/api/products/promotions/{promo_id}` | `DELETE` | master_promos | `int` | promotions | MasterPromoView |
| `/api/products/next-code` | `GET` | (semua login) | — | products | MasterProductView |
| `/api/products/search` | `GET` | (semua login) | `str` | products | AddManualBarcodeDialog, AddPriceTagQueueDialog, MasterPromoView, ReportStockCardView |
| `/api/products` | `GET` | (semua login) | `Optional[str]` | categories, product_stocks, products, racks_shelves, suppliers, transaction_details, transactions, units | AddManualBarcodeDialog, InventoryView, MasterProductView, MasterPromoView, POSView, ProcurementGRView, ProcurementPOView, ProcurementPRView, ProductSearchModal, ReportStockCardView, ReportStockPositionTab |
| `/api/products/{product_id}` | `GET` | (semua login) | `int` | product_stocks, products, transaction_details, transactions | — (tidak dipanggil desktop) |
| `/api/products` | `POST` | master_products | `ProductCreate` | MovementTypeEnum, categories, product_stocks, products, stock_movements, units, warehouses_stores | MasterProductView |
| `/api/products/{product_id}` | `PUT` | master_products | `int` | PriceTagStatusEnum, price_tag_queues, product_price_histories, products, units | MasterProductView |
| `/api/products/{product_id}` | `DELETE` | master_products | `int` | product_stocks, products | MasterProductView |
| `/api/products/bulk-set-taxable` | `POST` | master_products, master_categories | `ProductTaxableBulkUpdate` | categories, category_audit_logs, products | — (tidak dipanggil desktop) |
| `/api/products/bulk-import` | `POST` | master_products | `BulkImportProductsRequest` | MovementTypeEnum, PriceTagStatusEnum, categories, price_tag_queues, product_price_histories, product_stocks, products, racks_shelves, stock_movements, suppliers, units | MasterProductView |

### `app/routers/settings_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/settings/ppn` | `GET` | (semua login) | — | — | AddPriceTagQueueDialog, MasterProductView, POSView, PriceTagPrintPreviewDialog, PriceTagView |
| `/api/settings/factory-reset` | `POST` | settings_database_reset | `FactoryResetRequest` | ShiftStatusEnum, accounts, accounts_payable, accounts_receivable, cash_movements, categories, customer_point_mutations, customers, daily_closings, daily_stock_balances, goods_receipt_details, goods_receipts, journal_entries, journal_lines, monthly_closings, monthly_stock_balances, payable_installments, pos_terminals, price_tag_queues, product_avg_costs, product_price_histories, product_stocks, products, promotions, purchase_order_details, purchase_orders, purchase_request_details, purchase_requests, purchase_return_details, purchase_returns, racks_shelves, receivable_installments, roles, sales_return_details, sales_returns, shift_logs, stock_movements, stock_opname_items, stock_opname_revisions, stock_opname_sessions, suppliers, transaction_details, transaction_payments, transactions, units, users, warehouses_stores | DatabaseResetDialog |

### `app/routers/shift_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/shifts/active` | `GET` | (semua login) | `Optional[str]` | ShiftStatusEnum, shift_logs | MainWindow |
| `/api/shifts/open` | `POST` | shift_open, shift_close | `OpenShiftSchema` | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, warehouses_stores | ShiftView |
| `/api/shifts/cash-movements/categories` | `GET` | (semua login) | — | — | — (tidak dipanggil desktop) |
| `/api/shifts/cash-movement` | `POST` | shift_cash_move, shift_open, shift_close | `CashMovementSchema` | CashMovementEnum, ShiftStatusEnum, cash_movements, shift_logs | ShiftView |
| `/api/shifts/{shift_id}/cash-movements` | `GET` | (semua login) | `int` | cash_movements, shift_logs | ShiftView |
| `/api/shifts/cash-movements/history` | `GET` | shift_cash_move, shift_open, shift_close | `Optional[int]` | CashMovementEnum, cash_movements, shift_logs | — (tidak dipanggil desktop) |
| `/api/shifts/close` | `POST` | shift_close | `CloseShiftSchema` | ShiftStatusEnum, shift_logs, users | ShiftView |
| `/api/shifts/{shift_id}/reconcile` | `POST` | shift_close, eod_z_report | `int` | ClosingStatusEnum, ShiftStatusEnum, daily_closings, shift_logs, users | ShiftView |
| `/api/shifts/{shift_id}/reopen` | `POST` | shift_close, eod_z_report | `int` | ShiftStatusEnum, shift_logs, transactions | ShiftView |
| `/api/shifts/{shift_id}/adjust-cash-count` | `POST` | shift_close, eod_z_report | `int` | ShiftStatusEnum, shift_logs, transactions | — (tidak dipanggil desktop) |
| `/api/shifts/{shift_id}/x-report` | `GET` | (semua login) | `int` | ShiftStatusEnum, shift_logs | ClosingArchiveView, ShiftView |
| `/api/shifts/{shift_id}` | `GET` | (semua login) | `int` | ShiftStatusEnum, shift_logs, transactions | ShiftView |
| `/api/shifts` | `GET` | shift_open, shift_close, eod_z_report, period_archive | `Optional[int]` | ShiftStatusEnum, shift_logs, transactions | ClosingArchiveView, ReportSalesView, ShiftView |

### `app/routers/store_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/stores/racks` | `GET` | (semua login) | `Optional[int]` | product_stocks, products, racks_shelves | InventoryView, MasterProductView, MasterRackView |
| `/api/stores/racks/{rack_id}/planogram` | `GET` | (semua login) | `int` | product_stocks, products, racks_shelves | MasterRackView |
| `/api/stores/racks` | `POST` | master_racks | `RackCreate` | racks_shelves, warehouses_stores | MasterRackView |
| `/api/stores/racks/{rack_id}` | `PUT` | master_racks | `int` | racks_shelves, warehouses_stores | MasterRackView |
| `/api/stores/racks/{rack_id}` | `DELETE` | master_racks | `int` | goods_receipt_details, product_stocks, products, purchase_return_details, racks_shelves, sales_return_details, stock_movements, transaction_details | MasterRackView |
| `/api/stores` | `GET` | (semua login) | `Optional[str]` | warehouses_stores | AccountingOpeningBalanceModal, InventoryRecalculationDialog, MainWindow, RBACDialog, ReportFinancialView, ReportTaxRecapView, StationConfigDialog, StoreProfileDialog |
| `/api/stores` | `POST` | settings_profile | `StoreCreate` | warehouses_stores | StoreProfileDialog |
| `/api/stores/{store_id}` | `GET` | (semua login) | `int` | warehouses_stores | MasterRackView |
| `/api/stores/{store_id}` | `PUT` | settings_profile | `int` | warehouses_stores | StoreProfileDialog |
| `/api/stores/{store_id}` | `DELETE` | settings_profile | `int` | warehouses_stores | — (tidak dipanggil desktop) |

### `app/routers/sync_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/sync/status` | `GET` | (semua login) | — | — | BackupRestoreDialog, DatabaseConfigDialog |
| `/api/sync/mirror-to-sqlite` | `POST` | settings_db | — | — | — (tidak dipanggil desktop) |
| `/api/sync/delta-to-sqlite` | `POST` | settings_db | — | — | — (tidak dipanggil desktop) |
| `/api/sync/upload-offline-trxs` | `POST` | settings_db, pos | — | — | — (tidak dipanggil desktop) |
| `/api/sync/push-trxs` | `POST` | settings_db, pos | `dict` | — | — (tidak dipanggil desktop) |
| `/api/sync/pull-delta` | `GET` | settings_db, pos | `str` | — | — (tidak dipanggil desktop) |

### `app/routers/terminal_router.py`

| Endpoint | Method | Role | Schema Request | Tabel Terkait | Dipakai Oleh Form |
|---|---|---|---|---|---|
| `/api/terminals` | `GET` | settings_station | `Optional[int]` | pos_terminals | StationConfigDialog |
| `/api/terminals/{id}` | `GET` | settings_station | `int` | pos_terminals | — (tidak dipanggil desktop) |
| `/api/terminals` | `POST` | settings_station | `TerminalCreateSchema` | pos_terminals, warehouses_stores | StationConfigDialog |
| `/api/terminals/{id}` | `PUT` | settings_station | `int` | ShiftStatusEnum, pos_terminals, shift_logs, warehouses_stores | StationConfigDialog |
| `/api/terminals/{id}` | `DELETE` | settings_station | `int` | pos_terminals, shift_logs | StationConfigDialog |

## 4. Temuan Pemeriksaan Integritas Kode

- ✅ **Permission key di menu vs permissions_registry** — Semua permission key yang dipakai menu sudah terdaftar di app/permissions_registry.py.
- ✅ **Aksi menu tanpa handler di MainWindow** — Semua 'action' di FEATURE_REGISTRY punya handler di MainWindow.
- ℹ️ **11 endpoint backend tidak dipanggil oleh desktop/api_client.py** — Bukan error. Melayani web/mobile opname atau disiapkan untuk integrasi eksternal.
    - POST /api/accounting/journals/manual → accounting_router.py:1224 create_manual_journal_entry()
    - POST /api/accounting/journals/opening-balance → accounting_router.py:1237 create_opening_balance_journal()
    - POST /api/auth/token → auth_router.py:143 login_form()
    - GET /api/auth/me → auth_router.py:158 get_me()
    - GET /api/inventory/movements → inventory_router.py:1356 list_stock_movements()
    - GET /api/inventory/mobile/opname → inventory_router.py:1455 get_mobile_opname_page()
    - GET /api/procurement/suppliers/{supplier_id} → procurement_router.py:192 get_supplier()
    - GET /api/products/units/list → product_router.py:597 list_standard_units()
    - GET /api/products/{product_id} → product_router.py:1557 get_product()
    - POST /api/sync/push-trxs → sync_router.py:78 api_push_offline_trxs()
    - GET /api/sync/pull-delta → sync_router.py:96 api_pull_catalog_delta()
- ✅ **Method api_client tanpa endpoint di backend** — Semua 185 method api_client cocok dengan endpoint di app/routers/.
