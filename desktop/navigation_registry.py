"""
Navigation & Permission Registry (Single Source of Truth)
Memusatkan seluruh konfigurasi hak akses (RBAC), judul header, menu cascade,
routing view, serta aturan pintasan Quick Action Dashboard (SSOT RBAC) untuk seluruh modul antarmuka TOKOKU POS Kasir Desktop.
"""

import importlib
import time
from typing import Dict, List, Optional, Any
from desktop.api_client import get_bg_submit_seq
from desktop.logger import get_logger
from desktop.styles import EMOJI_SUPPORTED, strip_emoji

logger = get_logger("tokoku.gui.navigation")


# =============================================================================
# FEATURE REGISTRY: SATU-SATUNYA SUMBER KEBENARAN (SINGLE SOURCE OF TRUTH)
# =============================================================================
FEATURE_REGISTRY: Dict[str, Dict[str, Any]] = {
    # -------------------------------------------------------------------------
    # 1. Menu Aplikasi & Fitur Inti
    # -------------------------------------------------------------------------
    "dashboard": {
        "title": "Halaman Utama / Dashboard",
        "icon": "",
        "perm": ["dashboard_analytics", "pos"],
        "category": "Aplikasi",
        "tab": "dashboard",
        "view": {
            "header_title": "HALAMAN UTAMA / DASHBOARD OPERASIONAL",
            "module": "desktop.views.dashboard_view",
            "class_name": "DashboardView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "logout": {
        "title": "Ganti Kasir / Logout Sesi",
        "icon": "",
        "perm": None,
        "category": "Aplikasi",
        "action": "_do_logout"
    },
    "activation": {
        "title": "Aktivasi Aplikasi",
        "icon": "",
        "perm": None,
        "category": "Aplikasi",
        "action": "_open_activation_dialog"
    },
    "exit": {
        "title": "Keluar Aplikasi",
        "icon": "",
        "perm": None,
        "category": "Aplikasi",
        "separator_before": True,
        "action": "_do_exit_app"
    },

    # -------------------------------------------------------------------------
    # 2. Pengaturan Sistem
    # -------------------------------------------------------------------------
    "settings_db": {
        "title": "Koneksi Database MySQL",
        "icon": "",
        "perm": ["settings_db"],
        "category": "Pengaturan",
        "separator_before": True,
        "action": "_open_database_config_dialog"
    },
    "settings_backup_restore": {
        "title": "Backup & Restore Database",
        "icon": "",
        "perm": ["settings_db"],
        "category": "Pengaturan",
        "action": "_open_backup_restore_dialog"
    },
    "settings_rbac": {
        "title": "Hak Akses & Pengguna",
        "icon": "",
        "perm": ["settings_rbac"],
        "category": "Pengaturan",
        "separator_before": True,
        "action": "_open_rbac_dialog"
    },
    "settings_profile": {
        "title": "Profil Toko",
        "icon": "",
        "perm": ["settings_profile"],
        "category": "Pengaturan",
        "action": "_open_store_profile_dialog"
    },
    "settings_receipt": {
        "title": "Tampilan Nota Struk",
        "icon": "",
        "perm": ["settings_receipt"],
        "category": "Pengaturan",
        "action": "_open_receipt_template_dialog"
    },
    "settings_station": {
        "title": "Konfigurasi Station POS",
        "icon": "",
        "perm": ["settings_station"],
        "category": "Pengaturan",
        "action": "_open_station_config_dialog"
    },
    "inventory_recalculation": {
        "title": "Rekalkulasi & Sinkronisasi Saldo Persediaan",
        "icon": "",
        "perm": ["inventory_recalculation"],
        "category": "Operasional",
        "action": "_run_inventory_recalculation"
    },
    "settings_database_reset": {
        "title": "Reset & Restore Database Toko Baru (Khusus Admin)",
        "icon": "",
        "perm": ["settings_database_reset"],
        "category": "Pengaturan",
        "separator_before": True,
        "action": "_open_database_reset_dialog",
        "admin_only": True
    },
    "settings_telegram": {
        "title": "Konfigurasi Bot Telegram",
        "icon": "",
        "perm": ["settings_telegram"],
        "category": "Pengaturan",
        "action": "_open_telegram_config_dialog"
    },

    # -------------------------------------------------------------------------
    # 3. Operasional Toko
    # -------------------------------------------------------------------------
    "pricetag": {
        "title": "Cetak Price Tag (Label Rak)",
        "icon": "",
        "perm": ["pricetag_manage"],
        "category": "Operasional",
        "separator_before": True,
        "tab": "pricetag",
        "view": {
            "header_title": "ANTREAN LABEL HARGA",
            "module": "desktop.views.pricetag_view",
            "class_name": "PriceTagView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "barcode_print": {
        "title": "Cetak Barcode Produk & Handbook Kasir",
        "icon": "",
        "perm": ["barcode_print"],
        "category": "Operasional",
        "tab": "barcode_print",
        "view": {
            "header_title": "CETAK BARCODE PRODUK & HANDBOOK KASIR",
            "module": "desktop.views.barcode_print_view",
            "class_name": "BarcodePrintView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "inventory": {
        "title": "Stock Opname Fisik (KKSO / Koreksi Stok)",
        "icon": "",
        "perm": ["inventory_opname"],
        "category": "Transaksi Lain-lain",
        "tab": "inventory",
        "view": {
            "header_title": "MANAJEMEN INVENTORI & STOK OPNAME TOKO",
            "module": "desktop.views.inventory_view",
            "class_name": "InventoryView",
            "loader": "load_data",
            "aliases": []
        },
        "sidebar": {
            "order": 7,
            "title": "STOK OPNAME (KKSO)",
            "icon": "📋",
            "action": "inventory"
        }
    },
    "attendance": {
        "title": "Absensi Karyawan [Scan QR]",
        "icon": "",
        "perm": ["attendance_manage", "pos", "settings_rbac"],
        "category": "Operasional",
        "tab": "attendance",
        "view": {
            "header_title": "ABSENSI KARYAWAN & SCAN ID CARD",
            "module": "desktop.views.attendance_view",
            "class_name": "AttendanceView",
            "loader": "load_data",
            "aliases": ["absensi", "absen", "attendance"]
        }
    },
    "employee_id_card": {
        "title": "Cetak ID Card Karyawan [QR Code]",
        "icon": "",
        "perm": ["attendance_manage", "settings_rbac"],
        "category": "Operasional",
        "tab": "employee_id_card",
        "view": {
            "header_title": "CETAK ID CARD KARYAWAN & QR CODE ABSENSI",
            "module": "desktop.views.employee_id_card_view",
            "class_name": "EmployeeIdCardView",
            "loader": "load_data",
            "aliases": ["id_card", "cetak_id_card", "employee_card"]
        }
    },
    "employee_schedule": {
        "title": "Jadwal Kerja Karyawan [Shift Roster]",
        "icon": "",
        "perm": ["attendance_manage", "settings_rbac"],
        "category": "Operasional",
        "separator_before": True,
        "tab": "employee_schedule",
        "view": {
            "header_title": "JADWAL KERJA KARYAWAN & SHIFT ROSTER",
            "module": "desktop.views.employee_schedule_view",
            "class_name": "EmployeeScheduleView",
            "loader": "load_data",
            "aliases": ["jadwal_karyawan", "shift_roster", "schedules"]
        }
    },
    "employee_leave": {
        "title": "Pengajuan Cuti, Izin & Lembur Karyawan",
        "icon": "",
        "perm": ["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"],
        "category": "Operasional",
        "tab": "employee_leave",
        "view": {
            "header_title": "PENGAJUAN CUTI, IZIN, SAKIT & LEMBUR KARYAWAN",
            "module": "desktop.views.employee_leave_view",
            "class_name": "EmployeeLeaveView",
            "loader": "load_data",
            "aliases": ["cuti", "izin", "leave", "lembur"]
        }
    },

    # -------------------------------------------------------------------------
    # 4. Master Data
    # -------------------------------------------------------------------------
    "master_products": {
        "title": "Master Data Produk",
        "icon": "",
        "perm": ["master_products"],
        "category": "Master Data",
        "tab": "master_products",
        "view": {
            "header_title": "MASTER DATA PRODUK",
            "module": "desktop.views.master_product_view",
            "class_name": "MasterProductView",
            "loader": "load_data",
            "aliases": ["master_data"]
        },
        "sidebar": {
            "order": 5,
            "title": "MASTER PRODUK",
            "icon": "📦",
            "action": "master_products"
        }
    },
    "master_customers": {
        "title": "Master Data Pelanggan",
        "icon": "",
        "perm": ["master_customers"],
        "category": "Master Data",
        "separator_before": True,
        "tab": "master_customers",
        "view": {
            "header_title": "MASTER DATA PELANGGAN & LOYALTY MEMBER",
            "module": "desktop.views.master_customer_view",
            "class_name": "MasterCustomerView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "master_suppliers": {
        "title": "Master Data Supplier",
        "icon": "",
        "perm": ["master_suppliers"],
        "category": "Master Data",
        "tab": "master_suppliers",
        "view": {
            "header_title": "MASTER DATA SUPPLIER & PEMASOK",
            "module": "desktop.views.master_supplier_view",
            "class_name": "MasterSupplierView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "master_units": {
        "title": "Master Data Satuan",
        "icon": "",
        "perm": ["master_units"],
        "category": "Master Data",
        "tab": "master_units",
        "view": {
            "header_title": "MASTER DATA SATUAN PRODUK",
            "module": "desktop.views.master_unit_view",
            "class_name": "MasterUnitView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "master_categories": {
        "title": "Master Data Kategori",
        "icon": "",
        "perm": ["master_categories"],
        "category": "Master Data",
        "tab": "master_categories",
        "view": {
            "header_title": "MASTER DATA KATEGORI PRODUK",
            "module": "desktop.views.master_category_view",
            "class_name": "MasterCategoryView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "master_racks": {
        "title": "Master Data Rak Display & Gudang",
        "icon": "",
        "perm": ["master_racks"],
        "category": "Master Data",
        "tab": "master_racks",
        "view": {
            "header_title": "MASTER DATA RAK DISPLAY & GUDANG",
            "module": "desktop.views.master_rack_view",
            "class_name": "MasterRackView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "master_promos": {
        "title": "Master Data Promosi & Diskon",
        "icon": "",
        "perm": ["master_promos"],
        "category": "Master Data",
        "tab": "master_promos",
        "view": {
            "header_title": "MASTER DATA PROMOSI & DISKON",
            "module": "desktop.views.master_promo_view",
            "class_name": "MasterPromoView",
            "loader": "load_data",
            "aliases": []
        },
        "sidebar": {
            "order": 8,
            "title": "PEMBUATAN PROMOSI",
            "icon": "🏷️",
            "action": "master_promos"
        }
    },

    # -------------------------------------------------------------------------
    # 5. Pembelian & Pengadaan (Supply Chain)
    # -------------------------------------------------------------------------
    "procurement_pr": {
        "title": "Pengajuan Permintaan Pembelian (PR)",
        "icon": "",
        "perm": ["purchase_request"],
        "category": "Pembelian",
        "separator_before": True,
        "tab": "procurement_pr",
        "view": {
            "header_title": "PENGAJUAN PERMINTAAN PEMBELIAN (PURCHASE REQUEST / PR)",
            "module": "desktop.views.procurement_pr_view",
            "class_name": "ProcurementPRView",
            "loader": "load_data",
            "aliases": ["purchase_requests"]
        }
    },
    "procurement_po": {
        "title": "Purchase Order (PO Supplier Resmi)",
        "icon": "",
        "perm": ["purchase_order"],
        "category": "Pembelian",
        "tab": "procurement_po",
        "view": {
            "header_title": "PURCHASE ORDER SUPPLIER RESMI (PO)",
            "module": "desktop.views.procurement_po_view",
            "class_name": "ProcurementPOView",
            "loader": "load_data",
            "aliases": ["purchase_orders"]
        }
    },
    "procurement_gr": {
        "title": "Penerimaan Barang Supplier (BPB / LPB)",
        "icon": "",
        "perm": ["purchase_receipt"],
        "category": "Pembelian",
        "tab": "procurement_gr",
        "view": {
            "header_title": "PENERIMAAN BARANG SUPPLIER (BPB / LPB)",
            "module": "desktop.views.procurement_gr_view",
            "class_name": "ProcurementGRView",
            "loader": "load_data",
            "aliases": ["goods_receipts"]
        }
    },
    "procurement_return": {
        "title": "Retur Pembelian ke Supplier",
        "icon": "",
        "perm": ["purchase_return"],
        "category": "Pembelian",
        "tab": "procurement_return",
        "view": {
            "header_title": "RETUR PEMBELIAN KE SUPPLIER (PURCHASE RETURN)",
            "module": "desktop.views.procurement_return_view",
            "class_name": "ProcurementReturnView",
            "loader": "load_data",
            "aliases": ["purchase_returns"]
        }
    },
    "procurement": {
        "title": "Pengadaan & Siklus Pembelian Barang",
        "icon": "",
        "perm": ["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"],
        "category": "Pembelian",
        "tab": "procurement",
        "view": {
            "header_title": "PENGADAAN & SIKLUS PEMBELIAN BARANG (SUPPLY CHAIN)",
            "module": "desktop.views.procurement_view",
            "class_name": "ProcurementView",
            "loader": "load_all_data",
            "aliases": []
        },
        "sidebar": {
            "order": 6,
            "title": "PEMBELIAN & PO",
            "icon": "📥",
            "action": "procurement"
        }
    },

    # -------------------------------------------------------------------------
    # 6. Keuangan & Akuntansi
    # -------------------------------------------------------------------------
    "accounting_ap": {
        "title": "Kelola Utang Usaha (AP & Cicilan)",
        "icon": "",
        "perm": ["accounting_ap"],
        "category": "Keuangan",
        "tab": "accounting_ap",
        "view": {
            "header_title": "BUKU UTANG USAHA (ACCOUNTS PAYABLE)",
            "module": "desktop.views.accounting_ap_view",
            "class_name": "AccountingAPView",
            "loader": "load_data",
            "aliases": ["accounts_payable"]
        }
    },
    "accounting_ar": {
        "title": "Kelola Piutang Dagang (AR & Cicilan)",
        "icon": "",
        "perm": ["accounting_ar"],
        "category": "Keuangan",
        "tab": "accounting_ar",
        "view": {
            "header_title": "BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)",
            "module": "desktop.views.accounting_ar_view",
            "class_name": "AccountingARView",
            "loader": "load_data",
            "aliases": ["accounts_receivable"]
        }
    },
    "report_tax_recap": {
        "title": "Kelola Rekap PPN & e-Faktur Pajak",
        "icon": "",
        "perm": ["report_tax_recap"],
        "category": "Keuangan",
        "tab": "report_tax_recap",
        "view": {
            "header_title": "REKAPITULASI PPN & e-FAKTUR PAJAK (SPT MASA PPN)",
            "module": "desktop.views.report_tax_recap_view",
            "class_name": "ReportTaxRecapView",
            "loader": "load_data",
            "aliases": ["tax_recap", "tax_summary", "efaktur", "report_tax_recap_view"]
        }
    },
    "accounting_coa": {
        "title": "Bagan Akun (Chart of Accounts)",
        "icon": "",
        "perm": ["accounting_coa"],
        "category": "Keuangan",
        "separator_before": True,
        "tab": "accounting_coa",
        "view": {
            "header_title": "BAGAN AKUN STANDAR (CHART OF ACCOUNTS)",
            "module": "desktop.views.accounting_coa_view",
            "class_name": "AccountingCoAView",
            "loader": "load_data",
            "aliases": ["chart_of_accounts", "coa"]
        }
    },
    "accounting_journal": {
        "title": "Buku Besar & Jurnal Umum (General Ledger)",
        "icon": "",
        "perm": ["accounting_journal"],
        "category": "Keuangan",
        "tab": "accounting_journal",
        "view": {
            "header_title": "BUKU BESAR & JURNAL UMUM (GENERAL LEDGER)",
            "module": "desktop.views.accounting_journal_view",
            "class_name": "AccountingJournalView",
            "loader": "load_data",
            "aliases": ["journal", "general_ledger"]
        }
    },
    "accounting_fixed_asset": {
        "title": "Aktiva Tetap (Asset Register)",
        "icon": "",
        "perm": ["accounting_fixed_asset", "accounting_coa", "accounting_journal"],
        "category": "Keuangan",
        "tab": "accounting_fixed_asset",
        "view": {
            "header_title": "DAFTAR AKTIVA TETAP (FIXED ASSET REGISTER)",
            "module": "desktop.views.accounting_fixed_asset_view",
            "class_name": "AccountingFixedAssetView",
            "loader": "load_data",
            "aliases": ["fixed_assets", "assets", "aktiva_tetap"]
        }
    },
    "accounting_opening_balance": {
        "title": "Saldo Awal & Modal Usaha",
        "icon": "",
        "perm": ["accounting_opening_balance"],
        "category": "Keuangan",
        "tab": "accounting_opening_balance",
        "view": {
            "header_title": "SALDO AWAL BUKU BESAR & MODAL PEMILIK",
            "module": "desktop.views.accounting_opening_balance_modal",
            "class_name": "AccountingOpeningBalanceView",
            "loader": "load_data",
            "aliases": ["opening_balance", "saldo_awal"]
        }
    },

    # -------------------------------------------------------------------------
    # 7. Penjualan & Kasir
    # -------------------------------------------------------------------------
    "pos": {
        "title": "Layar Transaksi Kasir POS [F1]",
        "icon": "",
        "perm": ["pos"],
        "category": "Penjualan",
        "tab": "pos",
        "view": {
            "header_title": "TERMINAL KASIR PENJUALAN (POS)",
            "module": "desktop.views.pos_view",
            "class_name": "POSView",
            "loader": "load_catalog",
            "aliases": []
        },
        "sidebar": {
            "order": 1,
            "title": "KASIR PENJUALAN [F1]",
            "icon": "🛒",
            "action": "pos"
        }
    },
    "sales_return": {
        "title": "Retur Penjualan Kasir [F6]",
        "icon": "",
        "perm": ["pos_return"],
        "category": "Penjualan",
        "tab": "sales_return",
        "view": {
            "header_title": "RETUR PENJUALAN KONSUMEN (SALES RETURN)",
            "module": "desktop.views.pos_sales_return_view",
            "class_name": "POSSalesReturnView",
            "loader": "load_data",
            "aliases": ["pos_sales_return", "pos_return"]
        },
        "sidebar": {
            "order": 2,
            "title": "RETUR PENJUALAN [F6]",
            "icon": "↩️",
            "action": "open_pos_sales_return"
        }
    },

    # -------------------------------------------------------------------------
    # 8. Tutup Periode & Tutup Buku
    # -------------------------------------------------------------------------
    "shift": {
        "title": "Riwayat & Monitoring Sesi Shift (X-Report)",
        "icon": "",
        "perm": ["shift_open", "shift_close"],
        "category": "Tutup Periode",
        "tab": "shift",
        "view": {
            "header_title": "MANAJEMEN SESI SHIFT KASIR (X-REPORT)",
            "module": "desktop.views.shift_view",
            "class_name": "ShiftView",
            "loader": "refresh_shift_ui",
            "aliases": []
        },
        "sidebar": {
            "order": 3,
            "title": "BUKA / TUTUP SHIFT",
            "icon": "⏱️",
            "action": "shift"
        }
    },
    "shift_open": {
        "title": "Buka Shift Kasir Baru",
        "icon": "",
        "perm": ["shift_open", "shift_close"],
        "category": "Tutup Periode",
        "action": "_open_shift_modal"
    },
    "shift_close": {
        "title": "Tutup Sesi Shift Kasir",
        "icon": "",
        "perm": ["shift_close"],
        "category": "Tutup Periode",
        "action": "_open_close_shift_modal"
    },
    "eod": {
        "title": "Tutup Hari / End of Day (Z-Report)",
        "icon": "",
        "perm": ["eod_z_report"],
        "category": "Tutup Periode",
        "separator_before": True,
        "tab": "eod",
        "view": {
            "header_title": "PENUTUPAN HARI TOKO (END OF DAY / Z-REPORT)",
            "module": "desktop.views.eod_view",
            "class_name": "EODView",
            "loader": "load_data",
            "aliases": []
        },
        "sidebar": {
            "order": 4,
            "title": "TUTUP HARIAN (EOD)",
            "icon": "📊",
            "action": "eod"
        }
    },
    "eom": {
        "title": "Tutup Bulan / Month End (EOM Report)",
        "icon": "",
        "perm": ["eom_closing"],
        "category": "Tutup Periode",
        "tab": "eom",
        "view": {
            "header_title": "PENUTUPAN BUKU BULANAN TOKO (MONTH END / EOM REPORT)",
            "module": "desktop.views.eom_view",
            "class_name": "EOMView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "closing_archive": {
        "title": "Arsip Riwayat Penutupan Periode",
        "icon": "",
        "perm": ["period_archive"],
        "category": "Tutup Periode",
        "separator_before": True,
        "tab": "closing_archive",
        "view": {
            "header_title": "ARSIP & RIWAYAT LAPORAN PENUTUPAN PERIODE",
            "module": "desktop.views.closing_archive_view",
            "class_name": "ClosingArchiveView",
            "loader": "load_data",
            "aliases": []
        }
    },

    # -------------------------------------------------------------------------
    # 9. Transaksi Lain-lain
    # -------------------------------------------------------------------------
    "cash_movement": {
        "title": "Kas Masuk & Kas Keluar Laci (Non-POS)",
        "icon": "",
        "perm": ["shift_cash_move"],
        "category": "Transaksi Lain-lain",
        "action": "_open_cash_movement_modal"
    },

    # -------------------------------------------------------------------------
    # 10. Laporan-laporan
    # -------------------------------------------------------------------------
    "report_sales": {
        "title": "Laporan Penjualan (Ringkasan per Nota)",
        "icon": "",
        "perm": ["report_sales"],
        "category": "Laporan-laporan",
        "tab": "report_sales",
        "action": "_open_report_sales_summary",
        "view": {
            "header_title": "LAPORAN TRANSAKSI PENJUALAN KASIR",
            "module": "desktop.views.report_sales_view",
            "class_name": "ReportSalesView",
            "loader": "load_data",
            "aliases": ["sales_report", "report_sales_view"]
        }
    },
    "report_sales_detail": {
        "title": "Laporan Penjualan (Detail per Nota)",
        "icon": "",
        "perm": ["report_sales"],
        "category": "Laporan-laporan",
        "action": "_open_report_sales_detail"
    },
    "report_sales_items": {
        "title": "Laporan Penjualan per Items / Produk",
        "icon": "",
        "perm": ["report_sales"],
        "category": "Laporan-laporan",
        "action": "_open_report_sales_items"
    },
    "report_sales_return": {
        "title": "Laporan Retur Penjualan Konsumen",
        "icon": "",
        "perm": ["report_sales_return"],
        "category": "Laporan-laporan",
        "tab": "report_sales_return",
        "view": {
            "header_title": "LAPORAN RETUR PENJUALAN KONSUMEN",
            "module": "desktop.views.report_sales_return_view",
            "class_name": "ReportSalesReturnView",
            "loader": "load_data",
            "aliases": ["sales_return_report", "report_sales_return_view"]
        }
    },
    "report_promo_usage": {
        "title": "Laporan Penggunaan Promosi (Penjualan Promosi)",
        "icon": "",
        "perm": ["report_sales"],
        "category": "Laporan-laporan",
        "tab": "report_promo_usage",
        "action": "_open_report_promo_usage",
        "view": {
            "header_title": "LAPORAN PENGGUNAAN PROMOSI",
            "module": "desktop.views.report_promo_usage_view",
            "class_name": "ReportPromoUsageView",
            "loader": "load_data",
            "aliases": ["promo_usage_report", "report_promo"]
        }
    },
    "report_purchase_bpb": {
        "title": "Laporan Pembelian & Penerimaan Barang (BPB / LPB)",
        "icon": "",
        "perm": ["report_purchase_bpb"],
        "category": "Laporan-laporan",
        "separator_before": True,
        "tab": "report_purchase_bpb",
        "view": {
            "header_title": "LAPORAN PEMBELIAN & PENERIMAAN BARANG (BPB / LPB)",
            "module": "desktop.views.report_purchase_bpb_view",
            "class_name": "ReportPurchaseBPBView",
            "loader": "load_data",
            "aliases": []
        }
    },
    "report_purchase_return": {
        "title": "Laporan Retur Pembelian ke Supplier",
        "icon": "",
        "perm": ["report_purchase_return"],
        "category": "Laporan-laporan",
        "tab": "report_purchase_return",
        "view": {
            "header_title": "LAPORAN RETUR PEMBELIAN KE SUPPLIER",
            "module": "desktop.views.report_purchase_return_view",
            "class_name": "ReportPurchaseReturnView",
            "loader": "load_data",
            "aliases": ["purchase_return_report", "report_purchase_return_view"]
        }
    },
    "report_accounting_ap": {
        "title": "Laporan Utang Usaha ke Supplier (AP)",
        "icon": "",
        "perm": ["accounting_ap"],
        "category": "Laporan-laporan",
        "separator_before": True,
        "tab": "report_accounting_ap",
        "action": "_open_report_accounting_ap"
    },
    "report_accounting_ar": {
        "title": "Laporan Piutang Dagang Konsumen (AR)",
        "icon": "",
        "perm": ["accounting_ar"],
        "category": "Laporan-laporan",
        "tab": "report_accounting_ar",
        "action": "_open_report_accounting_ar"
    },
    "report_tax": {
        "title": "Laporan Rekapitulasi PPN & e-Faktur Pajak",
        "icon": "",
        "perm": ["report_tax_recap"],
        "category": "Laporan-laporan",
        "tab": "report_tax",
        "action": "_open_report_tax_recap"
    },
    "report_stock_overview": {
        "title": "Laporan Saldo, Kartu Stok & Mutasi Persediaan",
        "icon": "",
        "perm": ["report_stock_card", "report_movement_summary", "inventory_opname"],
        "category": "Laporan-laporan",
        "separator_before": True,
        "tab": "report_stock_overview",
        "action": "_open_stock_overview_dialog",
        "view": {
            "header_title": "LAPORAN PERSEDIAAN & MUTASI STOK BARANG",
            "module": "desktop.views.report_stock_overview_view",
            "class_name": "ReportStockOverviewView",
            "loader": "load_data",
            "aliases": ["stock_overview", "report_stock_overview_view"]
        }
    },
    "report_stock_card": {
        "title": "Kartu Stok Persediaan Barang",
        "icon": "",
        "perm": ["report_stock_card"],
        "category": "Laporan-laporan",
        "tab": "report_stock_card",
        "action": "_open_stock_card_dialog",
        "view": {
            "header_title": "KARTU STOK PERSEDIAAN BARANG",
            "module": "desktop.views.report_stock_card_view",
            "class_name": "ReportStockCardView",
            "loader": "load_data",
            "aliases": ["stock_card", "stock_card_report", "report_stock_card_view"]
        }
    },
    "report_movement_summary": {
        "title": "Rekapitulasi Mutasi Stok (Rekap Transaksi / LPPTK)",
        "icon": "",
        "perm": ["report_movement_summary"],
        "category": "Laporan-laporan",
        "tab": "report_movement_summary",
        "action": "_open_movement_summary_dialog",
        "view": {
            "header_title": "LAPORAN REKAPITULASI MUTASI PERSEDIAAN (REKAP TRANSAKSI / LPPTK)",
            "module": "desktop.views.report_movement_summary_view",
            "class_name": "ReportMovementSummaryView",
            "loader": "load_data",
            "aliases": ["movement_summary", "movement_summary_report", "report_movement_summary_view", "rekap_transaksi", "lpptk"]
        }
    },
    "report_kkso": {
        "title": "Laporan Hasil Stock Opname (KKSO)",
        "icon": "",
        "perm": ["inventory_kkso_report"],
        "category": "Laporan-laporan",
        "tab": "report_kkso",
        "view": {
            "header_title": "LAPORAN HASIL STOCK OPNAME (KKSO)",
            "module": "desktop.views.report_kkso_view",
            "class_name": "ReportKKSOView",
            "loader": "load_data",
            "aliases": ["kkso", "kkso_report", "report_kkso_view"]
        }
    },
    "report_financial": {
        "title": "Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, Catatan)",
        "icon": "",
        "perm": ["report_financial"],
        "category": "Laporan-laporan",
        "separator_before": True,
        "tab": "report_financial",
        "view": {
            "header_title": "LAPORAN KEUANGAN BACKOFFICE (NERACA, LABA RUGI, ARUS KAS)",
            "module": "desktop.views.report_financial_view",
            "class_name": "ReportFinancialView",
            "loader": "load_data",
            "aliases": ["financial_reports", "financial_statement"]
        }
    },
    "report_product_abc": {
        "title": "Laporan Analisis Pareto ABC & Kontribusi Margin",
        "icon": "",
        "perm": ["report_sales", "dashboard_analytics"],
        "category": "Laporan-laporan",
        "tab": "report_product_abc",
        "separator_before": True,
        "action": "_open_report_product_abc"
    },
    "report_dead_stock": {
        "title": "Laporan Barang Mati & Slow-Moving (Modal Tertahan)",
        "icon": "",
        "perm": ["report_stock_card", "inventory_opname", "dashboard_analytics"],
        "category": "Laporan-laporan",
        "tab": "report_dead_stock",
        "action": "_open_report_dead_stock"
    },
    "report_cashier_audit": {
        "title": "Laporan Audit Kinerja Kasir & Anomali Transaksi",
        "icon": "",
        "perm": ["shift_close", "eod_z_report", "dashboard_analytics"],
        "category": "Laporan-laporan",
        "tab": "report_cashier_audit",
        "action": "_open_report_cashier_audit"
    },
    "report_cart_void": {
        "title": "Laporan Pembatalan Item & Keranjang POS",
        "icon": "",
        "perm": ["eod_z_report", "report_sales", "report_financial", "settings_rbac"],
        "category": "Laporan-laporan",
        "tab": "report_cart_void",
        "action": "_open_report_cart_void",
        "view": {
            "header_title": "LAPORAN PEMBATALAN ITEM & KERANJANG POS",
            "module": "desktop.views.report_cart_void_view",
            "class_name": "ReportCartVoidView",
            "loader": "load_data",
            "aliases": ["cart_void_report", "report_cancel"]
        }
    },
    "report_attendance": {
        "title": "Laporan Rekapitulasi Absensi & Kehadiran Karyawan",
        "icon": "",
        "perm": ["attendance_manage", "report_sales", "dashboard_analytics"],
        "category": "Laporan-laporan",
        "separator_before": True,
        "tab": "report_attendance",
        "action": "_open_report_attendance",
        "view": {
            "header_title": "LAPORAN REKAPITULASI ABSENSI & KEHADIRAN KARYAWAN",
            "module": "desktop.views.report_attendance_view",
            "class_name": "ReportAttendanceView",
            "loader": "load_data",
            "aliases": ["attendance_report", "report_attendance_view"]
        }
    },
    "report_owner_insights": {
        "title": "Pusat Keputusan Owner (Target, Promo, Jadwal Staf, & Efisiensi Biaya)",
        "icon": "",
        "perm": ["report_financial", "report_sales"],
        "category": "Laporan-laporan",
        "separator_before": True,
        "tab": "report_owner_insights",
        "action": "_open_report_owner_insights"
    },

    # -------------------------------------------------------------------------
    # 11. About & Bantuan
    # -------------------------------------------------------------------------
    "about_app": {
        "title": "Tentang TOKOKU POS",
        "icon": "",
        "perm": None,
        "category": "About",
        "action": "_show_about_dialog"
    },
    "shortcuts": {
        "title": "Tombol Pintas Keyboard Kasir",
        "icon": "",
        "perm": None,
        "category": "About",
        "action": "_show_shortcuts_dialog"
    },
    "log_viewer": {
        "title": "Lihat Log Aktivitas Program",
        "icon": "",
        "perm": None,
        "category": "About",
        "separator_before": True,
        "action": "_show_log_viewer_modal"
    },
    "log_folder": {
        "title": "Buka Folder File Log (logs/)",
        "icon": "",
        "perm": None,
        "category": "About",
        "action": "_open_log_folder"
    }
}


# =============================================================================
# STRUKTUR MENU CASCADES (TOP-LEVEL MENUBAR A - K: URUTAN MY TOKO + MENU BARU)
# =============================================================================
MENU_CASCADES: List[Dict[str, Any]] = [
    {
        "attr": "menu_app",
        "label": "Aplikasi",
        "items": ["dashboard", "logout", "activation", "exit"]
    },
    {
        "attr": "menu_setting",
        "label": "Pengaturan",
        "items": [
            "settings_profile", "settings_receipt", "settings_station",
            "settings_rbac", "settings_telegram",
            "settings_db", "settings_backup_restore", "settings_database_reset"
        ]
    },
    {
        "attr": "menu_master",
        "label": "Master Data",
        "items": [
            "master_products", "master_categories", "master_units", "master_racks",
            "master_promos", "master_customers", "master_suppliers"
        ]
    },
    {
        "attr": "menu_buy",
        "label": "Pembelian",
        "items": ["procurement", "procurement_pr", "procurement_po", "procurement_gr", "procurement_return"]
    },
    {
        "attr": "menu_pos",
        "label": "Penjualan",
        "items": ["pos", "sales_return"]
    },
    {
        "attr": "menu_trx_lain",
        "label": "Transaksi Lain-lain",
        "items": ["cash_movement", "inventory"]
    },
    {
        "attr": "menu_ops",
        "label": "Operasional",
        "items": [
            "inventory_recalculation",
            "pricetag", "barcode_print",
            "employee_schedule", "employee_leave", "employee_id_card", "attendance"
        ]
    },
    {
        "attr": "menu_accounting",
        "label": "Keuangan",
        "items": [
            "accounting_ap", "accounting_ar", "report_tax_recap",
            "accounting_coa", "accounting_journal", "accounting_fixed_asset", "accounting_opening_balance"
        ]
    },
    {
        "attr": "menu_period",
        "label": "Tutup Periode",
        "items": ["shift_open", "shift_close", "shift", "eod", "eom", "closing_archive"]
    },
    {
        "attr": "menu_reports",
        "label": "Laporan-laporan",
        "items": [
            "report_sales", "report_sales_detail", "report_sales_items", "report_sales_return", "report_promo_usage",
            "report_purchase_bpb", "report_purchase_return",
            "report_accounting_ap", "report_accounting_ar", "report_tax",
            "report_stock_overview", "report_kkso",
            "report_financial",
            "report_product_abc", "report_dead_stock", "report_cashier_audit", "report_cart_void",
            "report_attendance",
            "report_owner_insights"
        ]
    },
    {
        "attr": "menu_about",
        "label": "About",
        "items": ["about_app", "shortcuts", "log_viewer", "log_folder"]
    }
]


# =============================================================================
# URUTAN PINTASAN QUICK ACTION DASHBOARD RESMI (8 AKSI UTAMA)
# =============================================================================
DASHBOARD_QUICK_ACTIONS: List[str] = [
    "pos", "sales_return", "shift", "eod",
    "master_products", "procurement", "inventory", "master_promos"
]

# Kompatibilitas ke belakang: alias untuk kode & test lama
SIDEBAR_ORDER: List[str] = DASHBOARD_QUICK_ACTIONS


# =============================================================================
# DERIVED REGISTRIES (DIHASILKAN SECARA OTOMATIS DARI FEATURE_REGISTRY)
# =============================================================================

# 1. TAB_DEFINITIONS: Seluruh view dan konfigurasinya
TAB_DEFINITIONS: Dict[str, Dict[str, Any]] = {}
for feat_key, feat in FEATURE_REGISTRY.items():
    view_meta = feat.get("view")
    if view_meta:
        tab_key = feat.get("tab", feat_key)
        raw_title = view_meta.get("header_title", f"{feat.get('icon', '')} {feat['title']}".strip())
        final_title = raw_title if EMOJI_SUPPORTED else strip_emoji(raw_title)
        TAB_DEFINITIONS[tab_key] = {
            "title": final_title,
            "perm_keys": feat.get("perm"),
            "module": view_meta["module"],
            "class_name": view_meta["class_name"],
            "loader": view_meta.get("loader", "load_data"),
            "aliases": view_meta.get("aliases", [])
        }

# 2. Bangun pemetaan balik dari Alias ke Canonical Key
ALIAS_TO_CANONICAL: Dict[str, str] = {}
for canonical, defn in TAB_DEFINITIONS.items():
    ALIAS_TO_CANONICAL[canonical] = canonical
    for alias in defn.get("aliases", []):
        ALIAS_TO_CANONICAL[alias] = canonical

# 3. TAB_PERMISSION_MAP: Map izin tab datar (kompatibel penuh dengan kode lama)
TAB_PERMISSION_MAP: Dict[str, List[str]] = {}
for canonical, defn in TAB_DEFINITIONS.items():
    perms = defn.get("perm_keys") or []
    TAB_PERMISSION_MAP[canonical] = perms
    for alias in defn.get("aliases", []):
        TAB_PERMISSION_MAP[alias] = perms

# 4. SIDEBAR_RULES: Aturan izin pintasan Quick Action (diambil langsung dari FEATURE_REGISTRY)
SIDEBAR_RULES: Dict[str, Optional[List[str]]] = {
    item: FEATURE_REGISTRY[item].get("sidebar", {}).get("perm", FEATURE_REGISTRY[item].get("perm"))
    for item in SIDEBAR_ORDER
    if item in FEATURE_REGISTRY and "sidebar" in FEATURE_REGISTRY[item]
}


# =============================================================================
# HELPER FUNCTIONS UNTUK RESOLUSI IZIN & FITUR
# =============================================================================
def get_feature(key: str) -> Optional[Dict[str, Any]]:
    """Mengambil dictionary metadata fitur lengkap berdasarkan feature key."""
    return FEATURE_REGISTRY.get(key)


def get_feature_permissions(key: str) -> Optional[List[str]]:
    """Mengambil daftar permission keys untuk fitur tertentu dari FEATURE_REGISTRY."""
    feat = FEATURE_REGISTRY.get(key)
    if feat:
        return feat.get("perm")
    return None


def get_canonical_tab_key(tab_name: str) -> str:
    """Mengembalikan canonical key untuk tab atau alias."""
    return ALIAS_TO_CANONICAL.get(tab_name, tab_name)


def get_tab_permissions(tab_name: str) -> Optional[List[str]]:
    """Mengambil daftar permission keys yang dibutuhkan untuk sebuah tab."""
    canonical = get_canonical_tab_key(tab_name)
    if canonical in FEATURE_REGISTRY and "perm" in FEATURE_REGISTRY[canonical]:
        return FEATURE_REGISTRY[canonical]["perm"]
    if canonical in TAB_DEFINITIONS:
        return TAB_DEFINITIONS[canonical].get("perm_keys")
    return None


def get_tab_title(tab_name: str) -> str:
    """Mengambil judul header lengkap untuk sebuah tab."""
    canonical = get_canonical_tab_key(tab_name)
    title = "TOKOKU SYSTEM"
    if canonical in FEATURE_REGISTRY:
        feat = FEATURE_REGISTRY[canonical]
        if "view" in feat and "header_title" in feat["view"]:
            title = feat["view"]["header_title"]
        elif "title" in feat:
            icon = feat.get("icon", "")
            title = f"{icon} {feat['title']}".strip() if icon else feat["title"]
    elif canonical in TAB_DEFINITIONS:
        title = TAB_DEFINITIONS[canonical].get("title", "TOKOKU SYSTEM")

    return title if EMOJI_SUPPORTED else strip_emoji(title)


def get_tab_breadcrumb(tab_name: str) -> str:
    """
    Mengembalikan teks breadcrumb rapi (misal: '📍 Keuangan  ›  Bagan Akun (Chart of Accounts)')
    untuk bilah navigasi topbar tanpa menduplikasi judul banner kartu di bawahnya (GEMINI.md Bab 8.8).
    """
    canonical = get_canonical_tab_key(tab_name)
    if canonical in FEATURE_REGISTRY:
        feat = FEATURE_REGISTRY[canonical]
        category = feat.get("category", "")
        title = feat.get("title", canonical.replace("_", " ").title())
        if category and category.lower() not in title.lower():
            return f"📍 {category}  ›  {title}"
        return f"📍 {title}"
    return f"📍 {canonical.replace('_', ' ').title()}"



def get_sidebar_item_info(key: str) -> tuple:
    """
    Mengembalikan (icon, title, action) yang sudah disesuaikan dengan dukungan emoji font.
    """
    feat = FEATURE_REGISTRY.get(key, {})
    sb = feat.get("sidebar", {})
    sb_title = sb.get("title", feat.get("title", key.upper()))
    raw_icon = sb.get("icon", feat.get("icon", ""))
    icon = raw_icon if EMOJI_SUPPORTED else strip_emoji(raw_icon)
    action = sb.get("action", key)
    return icon, sb_title, action



# =============================================================================
# LAZY VIEW REGISTRY (ON-DEMAND VIEW INSTANTIATION)
# =============================================================================
class LazyViewRegistry(dict):
    """
    Registry view berbasis dictionary yang menginstansiasi view secara malas (lazy on-demand).
    Hanya membuat instance view saat tab pertama kali dibuka dan menyimpannya di cache.
    Kompatibel 100% dengan antarmuka dict (self.views["key"], "key" in self.views, dsb).
    """
    def __init__(self, view_stack, main_window):
        super().__init__()
        self.view_stack = view_stack
        self.main_window = main_window
        self._instances: Dict[str, Any] = {}

    def resolve_canonical(self, key: str) -> str:
        return ALIAS_TO_CANONICAL.get(key, key)

    def is_instantiated(self, key: str) -> bool:
        canonical = self.resolve_canonical(key)
        return canonical in self._instances

    def get_view_class(self, canonical_key: str):
        defn = TAB_DEFINITIONS.get(canonical_key)
        if not defn:
            raise KeyError(f"Tampilan '{canonical_key}' tidak terdaftar di TAB_DEFINITIONS.")

        module_path = defn["module"]
        class_name = defn["class_name"]

        try:
            mod = importlib.import_module(module_path)
            cls = getattr(mod, class_name)
            return cls
        except Exception as e:
            logger.error(f"Gagal memuat view class {module_path}.{class_name}: {e}", exc_info=True)
            raise

    def __getitem__(self, key: str) -> Any:
        canonical = self.resolve_canonical(key)

        if canonical in self._instances:
            return self._instances[canonical]

        if canonical not in TAB_DEFINITIONS:
            # Fallback jika ada custom key yang dimasukkan manual ke dict
            return super().__getitem__(key)

        # Buat instance baru secara on-demand & deteksi jika __init__ sudah memicu fetch awal (cegah double-fetch)
        logger.info(f"Lazy Instantiating view: '{canonical}' (dipicu oleh akses '{key}')...")
        view_cls = self.get_view_class(canonical)
        seq_before = get_bg_submit_seq()
        instance = view_cls(self.view_stack, self.main_window)
        if get_bg_submit_seq() != seq_before and canonical not in ("pricetag", "pos"):
            instance._last_nav_load_ts = time.time()
        if canonical == "inventory" and hasattr(instance, "set_compact_mode"):
            instance.set_compact_mode(False)
        instance.grid(row=0, column=0, sticky="nsew")

        # Pertahankan stacking order tampilan aktif jika instansiasi terjadi di background (_warmup)
        active_key = getattr(self.main_window, "active_view_key", None)
        active_canonical = self.resolve_canonical(active_key) if active_key else None
        if active_canonical and active_canonical != canonical:
            try:
                instance.grid_remove()
            except Exception:
                pass
            if active_canonical in self._instances:
                try:
                    self._instances[active_canonical].tkraise()
                except Exception:
                    pass

        self._instances[canonical] = instance
        super().__setitem__(canonical, instance)

        # Daftarkan seluruh aliasnya ke dict agar akses direct berikutnya instan
        defn = TAB_DEFINITIONS.get(canonical, {})
        for alias in defn.get("aliases", []):
            super().__setitem__(alias, instance)

        return instance

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        canonical = self.resolve_canonical(key)
        return canonical in TAB_DEFINITIONS or super().__contains__(key)

    def get(self, key: str, default=None) -> Any:
        """
        Mengambil instance view HANYA jika sudah pernah diinstansiasi di memori.
        TIDAK memicu instansiasi on-demand (mencegah view tidak sengaja dibuat / muncul di layar).
        Gunakan self.views[key] jika ingin menginstansiasi secara malas on-demand.
        """
        canonical = self.resolve_canonical(key)
        return self._instances.get(canonical, default)

    def values(self):
        """Mengembalikan hanya view yang saat ini telah terinstansiasi."""
        return list(self._instances.values())

    def items(self):
        """Mengembalikan pasangan key-view yang saat ini telah terinstansiasi."""
        return list(self._instances.items())

    def __len__(self) -> int:
        return len(TAB_DEFINITIONS)
