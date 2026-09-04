"""
Navigation & Permission Registry (Single Source of Truth)
Memusatkan konfigurasi hak akses, judul header, routing view, dan navigasi sidebar
untuk seluruh modul antarmuka TOKOKU POS Kasir Desktop.
"""

import importlib
from typing import Dict, List, Optional, Any
from desktop.logger import get_logger

logger = get_logger("tokoku.gui.navigation")

# =============================================================================
# DEFINISI UTAMA SELURUH TAB / TAMPILAN SISTEM (SINGLE SOURCE OF TRUTH)
# =============================================================================
TAB_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    # 1. Dashboard & POS
    "dashboard": {
        "title": "🏠 HALAMAN UTAMA / DASHBOARD OPERASIONAL",
        "perm_keys": ["dashboard_analytics", "pos"],
        "module": "desktop.views.dashboard_view",
        "class_name": "DashboardView",
        "loader": "load_data",
        "aliases": []
    },
    "pos": {
        "title": "🛒 TERMINAL KASIR PENJUALAN (POS)",
        "perm_keys": ["pos"],
        "module": "desktop.views.pos_view",
        "class_name": "POSView",
        "loader": "load_pos",
        "aliases": []
    },
    "sales_return": {
        "title": "🔄 RETUR PENJUALAN KONSUMEN (SALES RETURN)",
        "perm_keys": ["pos_return"],
        "module": "desktop.views.pos_sales_return_view",
        "class_name": "POSSalesReturnView",
        "loader": "load_data",
        "aliases": ["pos_sales_return", "pos_return"]
    },

    # 2. Shift & Operasional
    "shift": {
        "title": "⏱️ MANAJEMEN SESI SHIFT KASIR (X-REPORT)",
        "perm_keys": ["shift_open", "shift_close"],
        "module": "desktop.views.shift_view",
        "class_name": "ShiftView",
        "loader": "refresh_shift_ui",
        "aliases": []
    },
    "inventory": {
        "title": "📦 MANAJEMEN INVENTORI & STOK OPNAME TOKO",
        "perm_keys": ["inventory_opname"],
        "module": "desktop.views.inventory_view",
        "class_name": "InventoryView",
        "loader": "load_data",
        "aliases": []
    },
    "pricetag": {
        "title": "🏷️ ANTREAN LABEL HARGA",
        "perm_keys": ["pricetag_manage"],
        "module": "desktop.views.pricetag_view",
        "class_name": "PriceTagView",
        "loader": "load_data",
        "aliases": []
    },
    "barcode_print": {
        "title": "📊 CETAK BARCODE PRODUK & HANDBOOK KASIR",
        "perm_keys": ["barcode_print"],
        "module": "desktop.views.barcode_print_view",
        "class_name": "BarcodePrintView",
        "loader": "load_data",
        "aliases": []
    },

    # 3. Master Data
    "master_products": {
        "title": "📦 MASTER DATA PRODUK",
        "perm_keys": ["master_products"],
        "module": "desktop.views.master_product_view",
        "class_name": "MasterProductView",
        "loader": "load_data",
        "aliases": ["master_data"]
    },
    "master_customers": {
        "title": "👥 MASTER DATA PELANGGAN & LOYALTY MEMBER",
        "perm_keys": ["master_customers"],
        "module": "desktop.views.master_customer_view",
        "class_name": "MasterCustomerView",
        "loader": "load_data",
        "aliases": []
    },
    "master_suppliers": {
        "title": "🏢 MASTER DATA SUPPLIER & PEMASOK",
        "perm_keys": ["master_suppliers"],
        "module": "desktop.views.master_supplier_view",
        "class_name": "MasterSupplierView",
        "loader": "load_data",
        "aliases": []
    },
    "master_units": {
        "title": "⚖️ MASTER DATA SATUAN PRODUK",
        "perm_keys": ["master_units"],
        "module": "desktop.views.master_unit_view",
        "class_name": "MasterUnitView",
        "loader": "load_data",
        "aliases": []
    },
    "master_categories": {
        "title": "📁 MASTER DATA KATEGORI PRODUK",
        "perm_keys": ["master_categories"],
        "module": "desktop.views.master_category_view",
        "class_name": "MasterCategoryView",
        "loader": "load_data",
        "aliases": []
    },
    "master_racks": {
        "title": "🏬 MASTER DATA RAK DISPLAY & GUDANG",
        "perm_keys": ["master_racks"],
        "module": "desktop.views.master_rack_view",
        "class_name": "MasterRackView",
        "loader": "load_data",
        "aliases": []
    },
    "master_promos": {
        "title": "🎁 MASTER DATA PROMOSI & DISKON",
        "perm_keys": ["master_promos"],
        "module": "desktop.views.master_promo_view",
        "class_name": "MasterPromoView",
        "loader": "load_data",
        "aliases": []
    },

    # 4. Pengadaan & Pembelian (Procurement)
    "procurement": {
        "title": "🚚 PENGADAAN & SIKLUS PEMBELIAN BARANG (SUPPLY CHAIN)",
        "perm_keys": ["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"],
        "module": "desktop.views.procurement_view",
        "class_name": "ProcurementView",
        "loader": "load_all_data",
        "aliases": []
    },
    "procurement_pr": {
        "title": "📋 PENGAJUAN PERMINTAAN PEMBELIAN (PURCHASE REQUEST / PR)",
        "perm_keys": ["purchase_request"],
        "module": "desktop.views.procurement_pr_view",
        "class_name": "ProcurementPRView",
        "loader": "load_data",
        "aliases": ["purchase_requests"]
    },
    "procurement_po": {
        "title": "📑 PURCHASE ORDER SUPPLIER RESMI (PO)",
        "perm_keys": ["purchase_order"],
        "module": "desktop.views.procurement_po_view",
        "class_name": "ProcurementPOView",
        "loader": "load_data",
        "aliases": ["purchase_orders"]
    },
    "procurement_gr": {
        "title": "🚚 PENERIMAAN BARANG SUPPLIER (BPB / LPB)",
        "perm_keys": ["purchase_receipt"],
        "module": "desktop.views.procurement_gr_view",
        "class_name": "ProcurementGRView",
        "loader": "load_data",
        "aliases": ["goods_receipts"]
    },
    "procurement_return": {
        "title": "↩️ RETUR PEMBELIAN KE SUPPLIER (PURCHASE RETURN)",
        "perm_keys": ["purchase_return"],
        "module": "desktop.views.procurement_return_view",
        "class_name": "ProcurementReturnView",
        "loader": "load_data",
        "aliases": ["purchase_returns"]
    },

    # 5. Penutupan Periode & Arsip
    "eod": {
        "title": "📊 PENUTUPAN HARI TOKO (END OF DAY / Z-REPORT)",
        "perm_keys": ["eod_z_report"],
        "module": "desktop.views.eod_view",
        "class_name": "EODView",
        "loader": "load_data",
        "aliases": []
    },
    "eom": {
        "title": "📅 PENUTUPAN BUKU BULANAN TOKO (MONTH END / EOM REPORT)",
        "perm_keys": ["eom_closing"],
        "module": "desktop.views.eom_view",
        "class_name": "EOMView",
        "loader": "load_data",
        "aliases": []
    },
    "closing_archive": {
        "title": "📑 ARSIP & RIWAYAT LAPORAN PENUTUPAN PERIODE",
        "perm_keys": ["period_archive"],
        "module": "desktop.views.closing_archive_view",
        "class_name": "ClosingArchiveView",
        "loader": "load_data",
        "aliases": []
    },

    # 6. Keuangan & Akuntansi
    "accounting_ap": {
        "title": "📑 BUKU UTANG USAHA (ACCOUNTS PAYABLE)",
        "perm_keys": ["accounting_ap"],
        "module": "desktop.views.accounting_ap_view",
        "class_name": "AccountingAPView",
        "loader": "load_data",
        "aliases": ["accounts_payable"]
    },
    "accounting_ar": {
        "title": "💳 BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)",
        "perm_keys": ["accounting_ar"],
        "module": "desktop.views.accounting_ar_view",
        "class_name": "AccountingARView",
        "loader": "load_data",
        "aliases": ["accounts_receivable"]
    },

    # 7. Laporan-laporan
    "report_purchase_bpb": {
        "title": "🚚 LAPORAN PEMBELIAN & PENERIMAAN BARANG (BPB / LPB)",
        "perm_keys": ["report_purchase_bpb"],
        "module": "desktop.views.report_purchase_bpb_view",
        "class_name": "ReportPurchaseBPBView",
        "loader": "load_data",
        "aliases": []
    },
    "report_sales": {
        "title": "📊 LAPORAN TRANSAKSI PENJUALAN KASIR",
        "perm_keys": ["report_sales"],
        "module": "desktop.views.report_sales_view",
        "class_name": "ReportSalesView",
        "loader": "load_data",
        "aliases": ["sales_report", "report_sales_view"]
    },
    "report_sales_return": {
        "title": "🔄 LAPORAN RETUR PENJUALAN KONSUMEN",
        "perm_keys": ["report_sales_return"],
        "module": "desktop.views.report_sales_return_view",
        "class_name": "ReportSalesReturnView",
        "loader": "load_data",
        "aliases": ["sales_return_report", "report_sales_return_view"]
    },
    "report_purchase_return": {
        "title": "↩️ LAPORAN RETUR PEMBELIAN KE SUPPLIER",
        "perm_keys": ["report_purchase_return"],
        "module": "desktop.views.report_purchase_return_view",
        "class_name": "ReportPurchaseReturnView",
        "loader": "load_data",
        "aliases": ["purchase_return_report", "report_purchase_return_view"]
    },
    "report_stock_card": {
        "title": "📋 KARTU STOK PERSEDIAAN BARANG",
        "perm_keys": ["report_stock_card"],
        "module": "desktop.views.report_stock_card_view",
        "class_name": "ReportStockCardView",
        "loader": "load_data",
        "aliases": ["stock_card", "stock_card_report", "report_stock_card_view"]
    },
    "report_movement_summary": {
        "title": "📊 LAPORAN REKAPITULASI MUTASI STOK",
        "perm_keys": ["report_movement_summary"],
        "module": "desktop.views.report_movement_summary_view",
        "class_name": "ReportMovementSummaryView",
        "loader": "load_data",
        "aliases": ["movement_summary", "movement_summary_report", "report_movement_summary_view"]
    },
    "report_kkso": {
        "title": "📑 LAPORAN HASIL STOCK OPNAME (KKSO)",
        "perm_keys": ["inventory_kkso_report"],
        "module": "desktop.views.report_kkso_view",
        "class_name": "ReportKKSOView",
        "loader": "load_data",
        "aliases": ["kkso", "kkso_report", "report_kkso_view"]
    }
}

# Bangun pemetaan balik dari Alias ke Canonical Key
ALIAS_TO_CANONICAL: Dict[str, str] = {}
for canonical, defn in TAB_DEFINITIONS.items():
    ALIAS_TO_CANONICAL[canonical] = canonical
    for alias in defn.get("aliases", []):
        ALIAS_TO_CANONICAL[alias] = canonical

# Map izin tab datar (kompatibel penuh dengan kode lama TAB_PERMISSION_MAP)
TAB_PERMISSION_MAP: Dict[str, List[str]] = {}
for canonical, defn in TAB_DEFINITIONS.items():
    perms = defn.get("perm_keys", [])
    TAB_PERMISSION_MAP[canonical] = perms
    for alias in defn.get("aliases", []):
        TAB_PERMISSION_MAP[alias] = perms


def get_canonical_tab_key(tab_name: str) -> str:
    """Mengembalikan canonical key untuk tab atau alias."""
    return ALIAS_TO_CANONICAL.get(tab_name, tab_name)


def get_tab_permissions(tab_name: str) -> Optional[List[str]]:
    """Mengambil daftar permission keys yang dibutuhkan untuk sebuah tab."""
    canonical = get_canonical_tab_key(tab_name)
    if canonical in TAB_DEFINITIONS:
        return TAB_DEFINITIONS[canonical].get("perm_keys")
    return None


def get_tab_title(tab_name: str) -> str:
    """Mengambil judul header lengkap untuk sebuah tab."""
    canonical = get_canonical_tab_key(tab_name)
    if canonical in TAB_DEFINITIONS:
        return TAB_DEFINITIONS[canonical].get("title", "TOKOKU SYSTEM")
    return "TOKOKU SYSTEM"


# =============================================================================
# DEFINISI NAVIGASI SIDEBAR TERPADU
# =============================================================================
SIDEBAR_RULES: Dict[str, Optional[List[str]]] = {
    "login": None,       # Selalu tampil (login/logout toggle)
    "keluar": None,      # Selalu tampil
    "dashboard": TAB_DEFINITIONS["dashboard"]["perm_keys"],
    "pos": TAB_DEFINITIONS["pos"]["perm_keys"],
    "retur_sales": TAB_DEFINITIONS["sales_return"]["perm_keys"],
    "pembelian": ["purchase_order", "purchase_receipt", "purchase_request"],
    "retur_buy": TAB_DEFINITIONS["procurement_return"]["perm_keys"],
    "inventory": TAB_DEFINITIONS["inventory"]["perm_keys"],
    "master_data": [
        "master_products", "master_customers", "master_suppliers",
        "master_units", "master_categories", "master_racks", "master_promos"
    ],
    "pricetag": TAB_DEFINITIONS["pricetag"]["perm_keys"],
    "shift": TAB_DEFINITIONS["shift"]["perm_keys"],
    "eod": TAB_DEFINITIONS["eod"]["perm_keys"]
}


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

        # Buat instance baru secara on-demand
        logger.info(f"⚡ Lazy Instantiating view: '{canonical}' (dipicu oleh akses '{key}')...")
        view_cls = self.get_view_class(canonical)
        instance = view_cls(self.view_stack, self.main_window)
        instance.grid(row=0, column=0, sticky="nsew")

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
        try:
            return self[key]
        except (KeyError, ModuleNotFoundError, AttributeError):
            return default

    def values(self):
        """Mengembalikan hanya view yang saat ini telah terinstansiasi."""
        return list(self._instances.values())

    def items(self):
        """Mengembalikan pasangan key-view yang saat ini telah terinstansiasi."""
        return list(self._instances.items())

    def __len__(self) -> int:
        return len(TAB_DEFINITIONS)
