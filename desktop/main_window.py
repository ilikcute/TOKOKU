import tkinter as tk
from tkinter import ttk, messagebox
import time
from datetime import datetime

from desktop.styles import (
    apply_ttk_theme, switch_theme, set_window_icon, FONT_NAME,
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, BG_STATUS_BAR, BG_SURFACE_CARD, BORDER_DEFAULT, COLOR_PRIMARY,
    COLOR_STORE_TITLE, COLOR_STORE_ADDR, COLOR_STORE_PHONE,
    TEXT_DARK, TEXT_WHITE, TEXT_MUTED, TEXT_PRIMARY, TEXT_SECONDARY,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL
)
from desktop.views.button_helper import (
    UIButton, create_btn_dark, create_btn_primary, create_btn_success,
    create_btn_secondary, create_btn_danger, create_btn_outline
)
from desktop.locale_id import get_now_wib, format_date_id, format_datetime_id, format_rupiah
from desktop.config import client_config, save_client_config
from desktop.logger import get_logger, open_log_folder
from desktop.api_client import api_client, run_in_background, start_ui_pump
from desktop.views.login_dialog import LoginDialog
from desktop.views.activation_dialog import ActivationDialog, check_license_status, DEVELOPER_PHONE
from desktop.views.database_config_dialog import DatabaseConfigDialog
from desktop.views.rbac_dialog import RBACDialog
from desktop.views.store_profile_dialog import StoreProfileDialog
from desktop.views.receipt_template_dialog import ReceiptTemplateDialog
from desktop.views.station_config_dialog import StationConfigDialog
from desktop.views.telegram_config_dialog import TelegramConfigDialog
from desktop.views.shortcuts_dialog import ShortcutsDialog
from desktop.views.about_dialog import AboutDialog

logger = get_logger("tokoku.gui.main_window")

from desktop.views.dashboard_view import DashboardView
from desktop.views.pos_view import POSView
from desktop.views.inventory_view import InventoryView
from desktop.views.master_product_view import MasterProductView
from desktop.views.master_customer_view import MasterCustomerView
from desktop.views.master_supplier_view import MasterSupplierView
from desktop.views.master_unit_view import MasterUnitView
from desktop.views.master_category_view import MasterCategoryView
from desktop.views.master_rack_view import MasterRackView
from desktop.views.master_promo_view import MasterPromoView
from desktop.views.pricetag_view import PriceTagView
from desktop.views.barcode_print_view import BarcodePrintView
from desktop.views.shift_view import ShiftView
from desktop.views.eod_view import EODView
from desktop.views.eom_view import EOMView
from desktop.views.closing_archive_view import ClosingArchiveView
from desktop.views.procurement_pr_view import ProcurementPRView
from desktop.views.procurement_po_view import ProcurementPOView
from desktop.views.procurement_gr_view import ProcurementGRView
from desktop.views.procurement_return_view import ProcurementReturnView
from desktop.views.procurement_view import ProcurementView
from desktop.views.report_purchase_bpb_view import ReportPurchaseBPBView
from desktop.views.report_sales_view import ReportSalesView
from desktop.views.report_sales_return_view import ReportSalesReturnView
from desktop.views.report_purchase_return_view import ReportPurchaseReturnView
from desktop.views.report_stock_card_view import ReportStockCardView
from desktop.views.report_movement_summary_view import ReportMovementSummaryView
from desktop.views.report_kkso_view import ReportKKSOView
from desktop.views.pos_sales_return_view import POSSalesReturnView
from desktop.views.accounting_ap_view import AccountingAPView
from desktop.views.accounting_ar_view import AccountingARView

# =============================================================================
# GRANULAR RBAC PERMISSION MAPPING PER TAB / VIEW
# =============================================================================
TAB_PERMISSION_MAP = {
    "dashboard": ["dashboard_analytics", "pos"],
    "pos": ["pos"],
    "sales_return": ["pos_return"],
    "pos_sales_return": ["pos_return"],
    "pos_return": ["pos_return"],
    "shift": ["shift_open", "shift_close"],
    "inventory": ["inventory_opname"],
    "master_products": ["master_products"],
    "master_data": ["master_products"],
    "master_customers": ["master_customers"],
    "master_suppliers": ["master_suppliers"],
    "master_units": ["master_units"],
    "master_categories": ["master_categories"],
    "master_racks": ["master_racks"],
    "master_promos": ["master_promos"],
    "pricetag": ["pricetag_manage"],
    "barcode_print": ["barcode_print"],
    "procurement_pr": ["purchase_request"],
    "purchase_requests": ["purchase_request"],
    "procurement_po": ["purchase_order"],
    "purchase_orders": ["purchase_order"],
    "procurement_gr": ["purchase_receipt"],
    "goods_receipts": ["purchase_receipt"],
    "procurement_return": ["purchase_return"],
    "purchase_returns": ["purchase_return"],
    "procurement": ["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"],
    "eod": ["eod_z_report"],
    "eom": ["eom_closing"],
    "closing_archive": ["period_archive"],
    "accounting_ap": ["accounting_ap"],
    "accounts_payable": ["accounting_ap"],
    "accounting_ar": ["accounting_ar"],
    "accounts_receivable": ["accounting_ar"],
    "report_sales": ["report_sales"],
    "sales_report": ["report_sales"],
    "report_sales_return": ["report_sales_return"],
    "report_purchase_bpb": ["report_purchase_bpb"],
    "report_purchase_return": ["report_purchase_return"],
    "report_stock_card": ["report_stock_card"],
    "stock_card": ["report_stock_card"],
    "stock_card_report": ["report_stock_card"],
    "report_movement_summary": ["report_movement_summary"],
    "movement_summary": ["report_movement_summary"],
    "movement_summary_report": ["report_movement_summary"],
    "report_kkso": ["inventory_kkso_report"],
    "kkso": ["inventory_kkso_report"],
    "kkso_report": ["inventory_kkso_report"]
}





class AutoNumberedMenuBar(tk.Menu):
    """
    Menubar tingkat atas (Top-level Menubar) yang mendukung penomoran abjad dinamis (A., B., C...)
    secara otomatis untuk setiap cascade menu utama yang ditambahkan, serta mendukung evaluasi
    izin RBAC granular (update_permissions) untuk mengaktifkan/menonaktifkan cascade.
    """
    def __init__(self, master=None, **kwargs):
        kwargs.setdefault("tearoff", 0)
        super().__init__(master, **kwargs)
        self._cascades = []  # List of dict: {idx, label, raw_label, menu, perm_keys}

    def add_cascade_menu(self, label, menu, perm_keys=None, **kwargs):
        entry_idx = len(self._cascades)
        letter = chr(ord('A') + entry_idx)
        full_label = f"{letter}. {label}"
        self.add_cascade(label=full_label, menu=menu, **kwargs)
        self._cascades.append({
            "idx": entry_idx,
            "label": full_label,
            "raw_label": label,
            "menu": menu,
            "perm_keys": perm_keys
        })

    def update_permissions(self, has_perm_func, is_logged_in: bool):
        """
        Memperbarui status aktif (normal/disabled) setiap cascade menu berdasarkan hak akses pengguna
        dan ketersediaan submenu yang bisa diakses di dalamnya.
        """
        for cascade in self._cascades:
            entry_idx = cascade["idx"]
            menu = cascade["menu"]
            perm_keys = cascade.get("perm_keys")
            raw_label = cascade.get("raw_label", "")

            # Update seluruh aksi & submenu di dalam menu anak terlebih dahulu
            sub_active = False
            if hasattr(menu, "update_permissions"):
                sub_active = menu.update_permissions(has_perm_func, is_logged_in)
            else:
                sub_active = is_logged_in

            if not is_logged_in:
                # Saat logout: hanya menu Aplikasi & About yang cascade utamanya bisa diklik
                can_access = (raw_label in ("Aplikasi", "About"))
            else:
                # Saat login:
                if raw_label in ("Aplikasi", "About"):
                    can_access = True
                elif perm_keys is not None:
                    can_access = has_perm_func(perm_keys) and sub_active
                else:
                    # Cascade aktif hanya jika ada minimal 1 submenu aktif di dalamnya
                    can_access = sub_active

            try:
                self.entryconfig(entry_idx, state="normal" if can_access else "disabled")
            except Exception:
                pass


class AutoNumberedMenu(tk.Menu):
    """
    Subclass tk.Menu yang mendukung penomoran otomatis (1., 2., 3...)
    secara dinamis untuk setiap aksi menu dan cascade submenu,
    serta menyimpan metadata izin RBAC (perm_keys) untuk granular disable/enable per item.
    """
    def __init__(self, master=None, **kwargs):
        kwargs.setdefault("tearoff", 0)
        super().__init__(master, **kwargs)
        self._item_index = 0
        self._items = []  # List of dict: {idx, type, perm_keys, menu, label}

    def add_action(self, icon, label, command=None, accelerator=None, perm_keys=None, **kwargs):
        self._item_index += 1
        num_str = f"{self._item_index}. "
        full_label = f"{icon} {num_str}{label}" if icon else f"{num_str}{label}"
        if accelerator:
            self.add_command(label=full_label, command=command, accelerator=accelerator, **kwargs)
        else:
            self.add_command(label=full_label, command=command, **kwargs)
        entry_idx = self.index("end")
        self._items.append({
            "idx": entry_idx,
            "type": "command",
            "perm_keys": perm_keys,
            "label": full_label
        })

    def add_cascade_menu(self, icon, label, menu, perm_keys=None, **kwargs):
        self._item_index += 1
        num_str = f"{self._item_index}. "
        full_label = f"{icon} {num_str}{label}" if icon else f"{num_str}{label}"
        self.add_cascade(label=full_label, menu=menu, **kwargs)
        entry_idx = self.index("end")
        self._items.append({
            "idx": entry_idx,
            "type": "cascade",
            "perm_keys": perm_keys,
            "menu": menu,
            "label": full_label
        })

    def add_sub_action(self, icon, sub_code, label, command=None, perm_keys=None, **kwargs):
        full_label = f"{icon} {sub_code} {label}" if icon else f"{sub_code} {label}"
        self.add_command(label=full_label, command=command, **kwargs)
        entry_idx = self.index("end")
        self._items.append({
            "idx": entry_idx,
            "type": "command",
            "perm_keys": perm_keys,
            "label": full_label
        })

    def update_permissions(self, has_perm_func, is_logged_in: bool) -> bool:
        """
        Memperbarui status state="normal" / state="disabled" untuk setiap item pada menu ini
        berdasarkan hak akses akun yang login. Mengembalikan True jika ada minimal 1 item aktif.
        """
        any_enabled = False
        for item in self._items:
            entry_idx = item["idx"]
            perm_keys = item.get("perm_keys")
            itype = item.get("type", "command")

            if itype == "cascade" and "menu" in item:
                sub_menu = item["menu"]
                sub_active = False
                if hasattr(sub_menu, "update_permissions"):
                    sub_active = sub_menu.update_permissions(has_perm_func, is_logged_in)
                else:
                    sub_active = is_logged_in

                if not is_logged_in:
                    can_access = False
                elif perm_keys is not None:
                    can_access = has_perm_func(perm_keys) and sub_active
                else:
                    can_access = sub_active

                state = "normal" if can_access else "disabled"
                try:
                    self.entryconfig(entry_idx, state=state)
                except Exception:
                    pass
                if state == "normal":
                    any_enabled = True
            else:
                if not is_logged_in:
                    # Item publik saat logout (seperti 'Keluar Aplikasi' atau 'Login')
                    label_str = item.get("label", "")
                    if "Keluar" in label_str or "Login" in label_str or "Tentang" in label_str or "Pintas" in label_str:
                        can_access = True
                    else:
                        can_access = False
                else:
                    if perm_keys is None:
                        can_access = True  # Item umum bagi user yang sudah login
                    else:
                        can_access = has_perm_func(perm_keys)

                state = "normal" if can_access else "disabled"
                try:
                    self.entryconfig(entry_idx, state=state)
                except Exception:
                    pass
                if state == "normal":
                    any_enabled = True

        return any_enabled


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("TOKOKU POS KASIR & Inventory")

        # Resolusi Fullscreen Adaptif
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        self.geometry(f"{screen_w}x{screen_h}+0+0")
        self.minsize(1024, 640)
        self.configure(bg=BG_MAIN_CANVAS)

        # Fullscreen Maximized on Launch
        try:
            self.state("zoomed")
        except Exception:
            pass
        self.after(50, self._ensure_maximized)

        # Terapkan Tema ttkbootstrap (flatly / darkly / litera) & Shopping Cart Icon
        current_theme = client_config.get("theme", "flatly")
        apply_ttk_theme(self, theme_name=current_theme)
        set_window_icon(self)
        start_ui_pump(self)

        self.current_user = None
        self.active_shift = None
        self.stores = []
        self.active_view_key = None

        self._build_menu_bar()
        self._build_header()
        self._build_app_body()
        self._bind_global_shortcuts()

        # Update initial auth UI state (menus disabled when logged out)
        self._update_auth_ui_state()

        # Start live digital clock (Asia/Jakarta / WIB)
        self._update_clock()

        # Load dynamic store profile from database
        self._load_stores()

        # Cek Lisensi & Modal Login on Launch
        self.after(200, self._check_auth)

    def _ensure_maximized(self):
        try:
            self.attributes("-fullscreen", True)
        except Exception:
            try:
                self.state("zoomed")
            except Exception:
                pass

    def enter_kiosk_mode(self):
        """Aktifkan mode Kiosk Fullscreen (layar penuh tanpa titlebar/taskbar OS khusus kasir)."""
        try:
            self.attributes("-fullscreen", True)
        except Exception:
            try:
                self.state("zoomed")
            except Exception:
                pass
        if hasattr(self, "btn_kiosk_toggle"):
            self.btn_kiosk_toggle.configure(text="🗗 Keluar Kiosk [F11]")

    def exit_kiosk_mode(self):
        """Keluar dari mode Kiosk Fullscreen kembali ke jendela maximized biasa."""
        try:
            self.attributes("-fullscreen", False)
            self.state("zoomed")
        except Exception:
            pass
        if hasattr(self, "btn_kiosk_toggle"):
            self.btn_kiosk_toggle.configure(text="🗖 Kiosk [F11]")

    def toggle_kiosk_fullscreen(self, event=None):
        """Beralih (toggle) antara mode Kiosk Fullscreen dan mode Jendela Biasa."""
        try:
            is_full = bool(self.attributes("-fullscreen"))
            if is_full:
                self.exit_kiosk_mode()
            else:
                self.enter_kiosk_mode()
        except Exception:
            try:
                self.state("zoomed")
            except Exception:
                pass

    # =========================================================================
    # 1. TOP MENU BAR / TOOLBAR (Aplikasi | Pengaturan | Master Data | Pembelian | Penjualan | Transaksi Lain-lain | Laporan-laporan | About)
    # =========================================================================
    def _build_menu_bar(self):
        self.menubar = AutoNumberedMenuBar(self, bg="#ffffff", fg="#000000", activebackground=BG_SIDEBAR_TEAL, activeforeground="#ffffff")

        # 1. Aplikasi
        self.menu_app = AutoNumberedMenu(self.menubar)
        self.menu_app.add_action("🏠", "Halaman Utama / Dashboard", command=lambda: self.switch_to_tab("dashboard"), perm_keys=["dashboard_analytics", "pos"])
        self.menu_app.add_action("🔑", "Ganti Kasir / Logout Sesi", command=self._do_logout, perm_keys=None)
        self.menu_app.add_action("🔐", "Aktivasi Aplikasi", command=self._open_activation_dialog, perm_keys=None)
        self.menu_app.add_separator()
        self.menu_app.add_action("❌", "Keluar Aplikasi", command=self._do_exit_app, perm_keys=None)
        self.menubar.add_cascade_menu("Aplikasi", menu=self.menu_app)

        # 2. Pengaturan
        self.menu_setting = AutoNumberedMenu(self.menubar)
        self.menu_setting.add_action("💾", "Koneksi Database MySQL", command=self._open_database_config_dialog, perm_keys=["settings_db"])
        self.menu_setting.add_action("📦", "Backup & Restore Database", command=self._open_backup_restore_dialog, perm_keys=["settings_db"])
        self.menu_setting.add_action("🔐", "Hak Akses & Pengguna", command=self._open_rbac_dialog, perm_keys=["settings_rbac"])
        self.menu_setting.add_action("🏪", "Profil Toko", command=self._open_store_profile_dialog, perm_keys=["settings_profile"])
        self.menu_setting.add_action("🧾", "Tampilan Nota Struk", command=self._open_receipt_template_dialog, perm_keys=["settings_receipt"])
        self.menu_setting.add_separator()

        # Submenu Pilihan Tema ttkbootstrap
        self.menu_theme = AutoNumberedMenu(self.menu_setting)
        self.menu_theme.add_sub_action("🌟", "5.a", "Flatly (Modern Clean Light - Default)", command=lambda: self._change_theme("flatly"), perm_keys=["settings_profile", "settings_station"])
        self.menu_theme.add_sub_action("🌙", "5.b", "Darkly (Sleek Dark Mode)", command=lambda: self._change_theme("darkly"), perm_keys=["settings_profile", "settings_station"])
        self.menu_theme.add_sub_action("📖", "5.c", "Litera (Clean Typography Light)", command=lambda: self._change_theme("litera"), perm_keys=["settings_profile", "settings_station"])
        self.menu_setting.add_cascade_menu("🎨", "Tema Tampilan (ttkbootstrap)", menu=self.menu_theme, perm_keys=["settings_profile", "settings_station"])

        self.menu_setting.add_action("⚙️", "Konfigurasi Station POS", command=self._open_station_config_dialog, perm_keys=["settings_station"])
        self.menu_setting.add_action("🔧", "Rekalkulasi & Sinkronisasi Saldo Persediaan", command=self._run_inventory_recalculation, perm_keys=["inventory_recalculation"])
        self.menu_setting.add_separator()
        self.menu_setting.add_action("⚠️", "Reset & Restore Database Toko Baru (Khusus Admin)", command=self._open_database_reset_dialog, perm_keys=["settings_database_reset"])
        self.menubar.add_cascade_menu("Pengaturan", menu=self.menu_setting)

        # 3. Operasional
        self.menu_ops = AutoNumberedMenu(self.menubar)
        self.menu_ops.add_action("🏷️", "Cetak Price Tag (Label Rak)", command=lambda: self.switch_to_tab("pricetag"), perm_keys=["pricetag_manage"])
        self.menu_ops.add_action("📊", "Cetak Barcode Produk & Handbook Kasir", command=lambda: self.switch_to_tab("barcode_print"), perm_keys=["barcode_print"])
        self.menu_ops.add_action("📝", "Stock Opname Fisik (KKSO / Koreksi Stok)", command=lambda: self.switch_to_tab("inventory"), perm_keys=["inventory_opname"])
        self.menubar.add_cascade_menu("Operasional", menu=self.menu_ops)

        # 4. Master Data
        self.menu_master = AutoNumberedMenu(self.menubar)
        self.menu_master.add_action("📦", "Master Data Produk", command=lambda: self.switch_to_tab("master_products"), perm_keys=["master_products"])
        self.menu_master.add_action("👥", "Master Data Pelanggan", command=lambda: self.switch_to_tab("master_customers"), perm_keys=["master_customers"])
        self.menu_master.add_action("🏢", "Master Data Supplier", command=lambda: self.switch_to_tab("master_suppliers"), perm_keys=["master_suppliers"])
        self.menu_master.add_action("⚖️", "Master Data Satuan", command=lambda: self.switch_to_tab("master_units"), perm_keys=["master_units"])
        self.menu_master.add_action("📁", "Master Data Kategori", command=lambda: self.switch_to_tab("master_categories"), perm_keys=["master_categories"])
        self.menu_master.add_action("🏬", "Master Data Rak Display & Gudang", command=lambda: self.switch_to_tab("master_racks"), perm_keys=["master_racks"])
        self.menu_master.add_action("🎁", "Master Data Promosi & Diskon", command=lambda: self.switch_to_tab("master_promos"), perm_keys=["master_promos"])
        self.menubar.add_cascade_menu("Master Data", menu=self.menu_master)

        # 5. Pembelian & Pengadaan (Supply Chain)
        self.menu_buy = AutoNumberedMenu(self.menubar)
        self.menu_buy.add_action("📋", "Pengajuan Permintaan Pembelian (PR)", command=lambda: self.switch_to_tab("procurement_pr"), perm_keys=["purchase_request"])
        self.menu_buy.add_action("📑", "Purchase Order (PO Supplier Resmi)", command=lambda: self.switch_to_tab("procurement_po"), perm_keys=["purchase_order"])
        self.menu_buy.add_action("🚚", "Penerimaan Barang Supplier (BPB / LPB)", command=lambda: self.switch_to_tab("procurement_gr"), perm_keys=["purchase_receipt"])
        self.menu_buy.add_action("↩️", "Retur Pembelian ke Supplier", command=lambda: self.switch_to_tab("procurement_return"), perm_keys=["purchase_return"])
        self.menubar.add_cascade_menu("Pembelian", menu=self.menu_buy)

        # 6. Keuangan & Utang-Piutang
        self.menu_accounting = AutoNumberedMenu(self.menubar)
        self.menu_accounting.add_action("📑", "Buku Utang Usaha (Accounts Payable)", command=lambda: self.switch_to_tab("accounting_ap"), perm_keys=["accounting_ap"])
        self.menu_accounting.add_action("💳", "Buku Piutang Dagang (Accounts Receivable)", command=lambda: self.switch_to_tab("accounting_ar"), perm_keys=["accounting_ar"])
        self.menubar.add_cascade_menu("Keuangan", menu=self.menu_accounting)

        # 7. Penjualan
        self.menu_pos = AutoNumberedMenu(self.menubar)
        self.menu_pos.add_action("🛒", "Layar Transaksi Kasir POS [F1]", command=lambda: self.switch_to_tab("pos"), perm_keys=["pos"])
        self.menu_pos.add_action("🔄", "Retur Penjualan Kasir [F6]", command=lambda: self.switch_to_tab("pos_sales_return"), perm_keys=["pos_return"])
        self.menubar.add_cascade_menu("Penjualan", menu=self.menu_pos)

        # 8. Tutup Periode & Tutup Buku
        self.menu_period = AutoNumberedMenu(self.menubar)
        self.menu_period.add_action("⏱️", "Sesi Shift Kasir (Buka/Tutup & X-Report)", command=lambda: self.switch_to_tab("shift"), perm_keys=["shift_open", "shift_close"])
        self.menu_period.add_action("📊", "Tutup Hari / End of Day (Z-Report)", command=lambda: self.switch_to_tab("eod"), perm_keys=["eod_z_report"])
        self.menu_period.add_action("📅", "Tutup Bulan / Month End (EOM Report)", command=lambda: self.switch_to_tab("eom"), perm_keys=["eom_closing"])
        self.menu_period.add_separator()
        self.menu_period.add_action("📑", "Arsip Riwayat Penutupan Periode", command=lambda: self.switch_to_tab("closing_archive"), perm_keys=["period_archive"])
        self.menubar.add_cascade_menu("Tutup Periode", menu=self.menu_period)

        # 9. Transaksi Lain-lain
        self.menu_trx_lain = AutoNumberedMenu(self.menubar)
        self.menu_trx_lain.add_action("💰", "Kas Masuk & Kas Keluar Laci (Non-POS)", command=self._open_cash_movement_modal, perm_keys=["shift_cash_move"])
        self.menubar.add_cascade_menu("Transaksi Lain-lain", menu=self.menu_trx_lain)

        # 10. Laporan-laporan
        self.menu_reports = AutoNumberedMenu(self.menubar)
        self.menu_reports.add_action("📊", "Laporan Penjualan & Transaksi Kasir", command=lambda: self.switch_to_tab("report_sales"), perm_keys=["report_sales"])
        self.menu_reports.add_action("🔄", "Laporan Retur Penjualan Konsumen", command=lambda: self.switch_to_tab("report_sales_return"), perm_keys=["report_sales_return"])
        self.menu_reports.add_action("🚚", "Laporan Pembelian & Penerimaan Barang (BPB / LPB)", command=lambda: self.switch_to_tab("report_purchase_bpb"), perm_keys=["report_purchase_bpb"])
        self.menu_reports.add_action("↩️", "Laporan Retur Pembelian ke Supplier", command=lambda: self.switch_to_tab("report_purchase_return"), perm_keys=["report_purchase_return"])
        self.menu_reports.add_action("📑", "Laporan Utang Usaha ke Supplier (AP)", command=lambda: self.switch_to_tab("accounting_ap"), perm_keys=["accounting_ap"])
        self.menu_reports.add_action("💳", "Laporan Piutang Dagang Konsumen (AR)", command=lambda: self.switch_to_tab("accounting_ar"), perm_keys=["accounting_ar"])
        self.menu_reports.add_action("📦", "Laporan Saldo & Posisi Stok Barang", command=lambda: self.switch_to_tab("inventory"), perm_keys=["inventory_opname", "report_stock_card"])
        self.menu_reports.add_action("📋", "Kartu Stok Persediaan Barang", command=lambda: self.switch_to_tab("report_stock_card"), perm_keys=["report_stock_card"])
        self.menu_reports.add_action("📊", "Laporan Rekapitulasi Mutasi Stok", command=lambda: self.switch_to_tab("report_movement_summary"), perm_keys=["report_movement_summary"])
        self.menu_reports.add_action("📑", "Laporan Hasil Stock Opname (KKSO)", command=lambda: self.switch_to_tab("report_kkso"), perm_keys=["inventory_kkso_report"])
        self.menubar.add_cascade_menu("Laporan-laporan", menu=self.menu_reports)

        # 11. About
        self.menu_about = AutoNumberedMenu(self.menubar)
        self.menu_about.add_action("ℹ️", "Tentang TOKOKU POS", command=self._show_about_dialog, perm_keys=None)
        self.menu_about.add_action("⌨️", "Tombol Pintas Keyboard Kasir", command=self._show_shortcuts_dialog, perm_keys=None)
        self.menu_about.add_separator()
        self.menu_about.add_action("📋", "Lihat Log Aktivitas Program", command=self._show_log_viewer_modal, perm_keys=None)
        self.menu_about.add_action("📂", "Buka Folder File Log (logs/)", command=self._open_log_folder, perm_keys=None)
        self.menubar.add_cascade_menu("About", menu=self.menu_about)


        self.config(menu=self.menubar)

    # =========================================================================
    # 2. TOP HEADER (Identitas Toko Dinamis dari Database MySQL)
    # =========================================================================
    def _build_header(self):
        self.header = tk.Frame(self, bg=BG_HEADER_WHITE, padx=20, pady=10, relief="flat")
        self.header.pack(fill="x", side="top")

        # Left Info: Store Name, Address, Telp (Loaded dynamically from database)
        info_frame = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        info_frame.pack(side="left", fill="y")

        self.lbl_store_title = tk.Label(
            info_frame, text="EMS SOFT",
            font=(FONT_NAME, 18, "bold"), fg=COLOR_STORE_TITLE, bg=BG_HEADER_WHITE
        )
        self.lbl_store_title.pack(anchor="w")

        self.lbl_store_addr = tk.Label(
            info_frame, text="GRIYA BERINGIN ASRI BLOCK E, NO 29 RT 02 RW 13 SEMARANG",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_STORE_ADDR, bg=BG_HEADER_WHITE
        )
        self.lbl_store_addr.pack(anchor="w", pady=(1, 1))

        self.lbl_store_phone = tk.Label(
            info_frame, text="Telp. 082243311441",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_STORE_PHONE, bg=BG_HEADER_WHITE
        )
        self.lbl_store_phone.pack(anchor="w")

        # Center Header: Live Date & Large Digital Clock (Persis di Tengah Header)
        center_clock_box = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        center_clock_box.place(relx=0.5, rely=0.5, anchor="center")

        self.lbl_clock_time = tk.Label(
            center_clock_box, text=datetime.now().strftime("%H:%M:%S") + " WIB",
            font=(FONT_NAME, 16, "bold"), fg=BG_SIDEBAR_TEAL, bg=BG_HEADER_WHITE
        )
        self.lbl_clock_time.pack(anchor="center")

        self.lbl_clock_date = tk.Label(
            center_clock_box, text=datetime.now().strftime("%d-%m-%Y"),
            font=(FONT_NAME, 9, "bold"), fg="#64748b", bg=BG_HEADER_WHITE
        )
        self.lbl_clock_date.pack(anchor="center", pady=(1, 0))

        # Right Header: Store Selector & Badges (Uniform borderless grid)
        right_frame = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        right_frame.pack(side="right", fill="y", padx=10)

        store_box = tk.Frame(right_frame, bg=BG_HEADER_WHITE)
        store_box.pack(anchor="e", pady=(0, 4))

        tk.Label(store_box, text="Cabang Toko:", font=(FONT_NAME, 9, "bold"), fg=TEXT_DARK, bg=BG_HEADER_WHITE).pack(side="left", padx=(0, 6))
        self.cb_store = ttk.Combobox(store_box, state="readonly", width=28)
        self.cb_store.pack(side="left", ipady=2)
        self.cb_store.bind("<<ComboboxSelected>>", self._on_store_change)

        # Uniform 2x2 Status Badge Grid (Rata, simetris, tanpa border)
        badge_grid = tk.Frame(right_frame, bg=BG_HEADER_WHITE)
        badge_grid.pack(anchor="e", fill="x")

        badge_grid.columnconfigure(0, weight=1, uniform="status_badge")
        badge_grid.columnconfigure(1, weight=1, uniform="status_badge")

        # Row 0, Col 0: License Badge
        self.lbl_license_badge = tk.Label(
            badge_grid, text="🟡 Cek Lisensi...", font=(FONT_NAME, 8, "bold"),
            fg="#b45309", bg="#fef3c7", padx=8, pady=3, relief="flat"
        )
        self.lbl_license_badge.grid(row=0, column=0, padx=2, pady=2, sticky="nsew")

        # Row 0, Col 1: Shift Badge
        self.lbl_shift_badge = tk.Label(
            badge_grid, text="🟠 Shift Ditutup", font=(FONT_NAME, 8, "bold"),
            fg="#9a3412", bg="#ffedd5", padx=8, pady=3, relief="flat"
        )
        self.lbl_shift_badge.grid(row=0, column=1, padx=2, pady=2, sticky="nsew")

        # Row 1, Col 0: User Aktif
        self.lbl_status_user = tk.Label(
            badge_grid, text="👤 USER : <NONE>", font=(FONT_NAME, 8, "bold"),
            fg="#64748b", bg="#f1f5f9", padx=8, pady=3, relief="flat"
        )
        self.lbl_status_user.grid(row=1, column=0, padx=2, pady=2, sticky="nsew")

        # Row 1, Col 1: Station POS / Server
        self.lbl_status_station = tk.Label(
            badge_grid, text=f"🖥️ {client_config.get('station_id', 'POS-01')} (Online)", font=(FONT_NAME, 8, "bold"),
            fg="#0f766e", bg="#f0fdfa", padx=8, pady=3, relief="flat"
        )
        self.lbl_status_station.grid(row=1, column=1, padx=2, pady=2, sticky="nsew")

    # =========================================================================
    # 3. BODY LAYOUT: SIDEBAR (KIRI) & MAIN CANVAS (TENGAH / FULL)
    # =========================================================================
    def _build_app_body(self):
        self.body_frame = tk.Frame(self, bg=BG_MAIN_CANVAS)
        self.body_frame.pack(fill="both", expand=True)

        # --- LEFT SIDEBAR (TEAL LEBAR 225PX / COLLAPSIBLE) ---
        self.is_sidebar_collapsed = client_config.get("sidebar_collapsed", False)
        self.sidebar_width_expanded = 225
        self.sidebar_width_collapsed = 54

        self.sidebar = tk.Frame(self.body_frame, bg=BG_SIDEBAR_TEAL, width=self.sidebar_width_expanded)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # Sidebar Top Collapse/Expand Toggle Header
        self.sidebar_header = tk.Frame(self.sidebar, bg="#004d40", height=36)
        self.sidebar_header.pack(fill="x", side="top")
        self.sidebar_header.pack_propagate(False)

        self.lbl_sidebar_title = tk.Label(
            self.sidebar_header, text="📌 MENU UTAMA", font=(FONT_NAME, 8, "bold"),
            bg="#004d40", fg="#38bdf8", padx=8
        )
        self.lbl_sidebar_title.pack(side="left", fill="y")

        self.btn_toggle_sidebar = tk.Button(
            self.sidebar_header, text="◀◀", font=(FONT_NAME, 8, "bold"),
            bg="#00382f", fg="#ffffff", activebackground="#002b24", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=6, pady=2,
            command=self.toggle_sidebar
        )
        self.btn_toggle_sidebar.pack(side="right", padx=4, pady=4)

        # Menu Buttons Container
        self.btn_container = tk.Frame(self.sidebar, bg=BG_SIDEBAR_TEAL)
        self.btn_container.pack(fill="x", padx=8, pady=8)

        self.nav_buttons = {}
        self.nav_items_def = [
            ("login", "👤", "LOGIN", self._toggle_login_action),
            ("dashboard", "🏠", "DASHBOARD", lambda: self.switch_to_tab("dashboard")),
            ("pos", "🛒", "PENJUALAN [F1]", lambda: self.switch_to_tab("pos")),
            ("retur_sales", "↩️", "RETUR PENJUALAN [F6]", self.open_pos_sales_return),
            ("pembelian", "🚚", "PEMBELIAN (PO)", lambda: self._open_procurement_tab(2)),
            ("retur_buy", "↪️", "RETUR PEMBELIAN", lambda: self._open_procurement_tab(3)),
            ("inventory", "📦", "STOK & INVENTORI", lambda: self.switch_to_tab("inventory")),
            ("master_data", "📁", "MASTER DATA", lambda: self.switch_to_tab("master_products")),
            ("pricetag", "🏷️", "LABEL HARGA", lambda: self.switch_to_tab("pricetag")),
            ("shift", "⏱️", "SESI SHIFT", lambda: self.switch_to_tab("shift")),
            ("eod", "📊", "TUTUP HARI (EOD)", lambda: self.switch_to_tab("eod")),
            ("keluar", "🚪", "KELUAR", self._do_exit_app)
        ]

        for key, icon, title, cmd in self.nav_items_def:
            # Elegant Compact Pill Row Card
            btn_frame = tk.Frame(self.btn_container, bg=BG_SIDEBAR_TEAL, height=36, cursor="hand2")
            btn_frame.pack(fill="x", pady=1)
            btn_frame.pack_propagate(False)

            # Crisp Unified Icon Badge (No clipping white canvas)
            icon_lbl = tk.Label(
                btn_frame, text=icon, font=("Segoe UI Emoji", 11),
                bg="#004d4d", fg="#ffffff", width=3, anchor="center", cursor="hand2"
            )
            icon_lbl.pack(side="left", padx=(6, 8), pady=3)

            # Symmetrical Bold Text Label
            lbl_txt = tk.Label(
                btn_frame, text=title, font=(FONT_NAME, 8, "bold"),
                bg=BG_SIDEBAR_TEAL, fg="#ffffff", anchor="w", cursor="hand2"
            )
            lbl_txt.pack(side="left", fill="both", expand=True, padx=(0, 4))

            # Bind hover and click events
            for w in (btn_frame, icon_lbl, lbl_txt):
                w.bind("<Button-1>", lambda e, k=key, c=cmd: self._on_nav_btn_click(k, c))
                w.bind("<Enter>", lambda e, k=key, f=btn_frame, ic=icon_lbl, t=lbl_txt: self._on_btn_hover(k, f, ic, t, True))
                w.bind("<Leave>", lambda e, k=key, f=btn_frame, ic=icon_lbl, t=lbl_txt: self._on_btn_hover(k, f, ic, t, False))

            self.nav_buttons[key] = (btn_frame, icon_lbl, lbl_txt)

        # --- CENTER / MAIN CONTENT CANVAS (LIGHT MINT) ---
        self.content_container = tk.Frame(self.body_frame, bg=BG_MAIN_CANVAS)
        self.content_container.pack(side="right", fill="both", expand=True)

        # Content Topbar (Navigation bar when view is open)
        self.content_topbar = tk.Frame(
            self.content_container, bg=BG_SURFACE_CARD, height=42,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        self.content_topbar.pack(fill="x", side="top")

        # Topbar Sidebar Toggle Button
        self.btn_topbar_sidebar_toggle = create_btn_dark(
            self.content_topbar, text="☰ Menu", size="sm", command=self.toggle_sidebar
        )
        self.btn_topbar_sidebar_toggle.pack(side="left", padx=(8, 4), pady=5)

        self.btn_back_home = create_btn_dark(
            self.content_topbar, text="⬅️ Menu Penjualan (POS)", size="sm", command=self.close_active_view
        )
        self.btn_back_home.pack(side="left", padx=6, pady=5)

        self.lbl_current_view_title = tk.Label(
            self.content_topbar, text="SISTEM POS & INVENTORI", font=(FONT_NAME, 10, "bold"),
            fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_current_view_title.pack(side="left", padx=8, pady=5)

        # Tombol Toggle Kiosk Fullscreen di Kanan Topbar
        self.btn_kiosk_toggle = create_btn_dark(
            self.content_topbar, text="🗖 Kiosk [F11]", size="sm", command=self.toggle_kiosk_fullscreen
        )
        self.btn_kiosk_toggle.pack(side="right", padx=(4, 8), pady=5)

        # View Stack Container
        self.view_stack = tk.Frame(self.content_container, bg=BG_MAIN_CANVAS)
        self.view_stack.pack(fill="both", expand=True)
        self.view_stack.grid_rowconfigure(0, weight=1)
        self.view_stack.grid_columnconfigure(0, weight=1)

        # Default Empty Mint Canvas Frame with Centered Lock Screen Card
        self.home_canvas = tk.Frame(self.view_stack, bg=BG_MAIN_CANVAS)
        self.home_canvas.grid(row=0, column=0, sticky="nsew")
        self._build_lock_screen()

        # Apply saved sidebar state if collapsed
        if self.is_sidebar_collapsed:
            self.is_sidebar_collapsed = False
            self.toggle_sidebar()

        # Initialize Sub-Views
        self.views = {
            "dashboard": DashboardView(self.view_stack, self),
            "pos": POSView(self.view_stack, self),
            "inventory": InventoryView(self.view_stack, self),
            "master_products": MasterProductView(self.view_stack, self),
            "master_customers": MasterCustomerView(self.view_stack, self),
            "master_suppliers": MasterSupplierView(self.view_stack, self),
            "master_units": MasterUnitView(self.view_stack, self),
            "master_categories": MasterCategoryView(self.view_stack, self),
            "master_racks": MasterRackView(self.view_stack, self),
            "master_promos": MasterPromoView(self.view_stack, self),
            "procurement_pr": ProcurementPRView(self.view_stack, self),
            "procurement_po": ProcurementPOView(self.view_stack, self),
            "procurement_gr": ProcurementGRView(self.view_stack, self),
            "procurement_return": ProcurementReturnView(self.view_stack, self),
            "procurement": ProcurementView(self.view_stack, self),
            "pricetag": PriceTagView(self.view_stack, self),
            "barcode_print": BarcodePrintView(self.view_stack, self),
            "shift": ShiftView(self.view_stack, self),
            "eod": EODView(self.view_stack, self),
            "eom": EOMView(self.view_stack, self),
            "closing_archive": ClosingArchiveView(self.view_stack, self),
            "report_purchase_bpb": ReportPurchaseBPBView(self.view_stack, self),
            "report_sales": ReportSalesView(self.view_stack, self),
            "report_sales_return": ReportSalesReturnView(self.view_stack, self),
            "report_purchase_return": ReportPurchaseReturnView(self.view_stack, self),
            "report_stock_card": ReportStockCardView(self.view_stack, self),
            "report_movement_summary": ReportMovementSummaryView(self.view_stack, self),
            "report_kkso": ReportKKSOView(self.view_stack, self),
            "sales_return": POSSalesReturnView(self.view_stack, self),
            "accounting_ap": AccountingAPView(self.view_stack, self),
            "accounting_ar": AccountingARView(self.view_stack, self)
        }
        self.views["master_data"] = self.views["master_products"]
        self.views["purchase_requests"] = self.views["procurement_pr"]
        self.views["purchase_orders"] = self.views["procurement_po"]
        self.views["goods_receipts"] = self.views["procurement_gr"]
        self.views["purchase_returns"] = self.views["procurement_return"]
        self.views["sales_report"] = self.views["report_sales"]
        self.views["report_sales_view"] = self.views["report_sales"]
        self.views["sales_return_report"] = self.views["report_sales_return"]
        self.views["report_sales_return_view"] = self.views["report_sales_return"]
        self.views["purchase_return_report"] = self.views["report_purchase_return"]
        self.views["report_purchase_return_view"] = self.views["report_purchase_return"]
        self.views["stock_card"] = self.views["report_stock_card"]
        self.views["stock_card_report"] = self.views["report_stock_card"]
        self.views["report_stock_card_view"] = self.views["report_stock_card"]
        self.views["movement_summary"] = self.views["report_movement_summary"]
        self.views["movement_summary_report"] = self.views["report_movement_summary"]
        self.views["report_movement_summary_view"] = self.views["report_movement_summary"]
        self.views["kkso"] = self.views["report_kkso"]
        self.views["kkso_report"] = self.views["report_kkso"]
        self.views["report_kkso_view"] = self.views["report_kkso"]
        self.views["pos_sales_return"] = self.views["sales_return"]
        self.views["pos_return"] = self.views["sales_return"]
        self.views["accounts_payable"] = self.views["accounting_ap"]
        self.views["accounts_receivable"] = self.views["accounting_ar"]



        for view in self.views.values():
            view.grid(row=0, column=0, sticky="nsew")

        # Start with clean home canvas
        self.close_active_view()

    # =========================================================================
    # 4. LIVE CLOCK & HOVER HANDLERS (INDONESIA ASIA/JAKARTA WIB)
    # =========================================================================
    def _update_clock(self):
        now_wib = get_now_wib()
        date_str = format_date_id(now_wib)
        time_str = now_wib.strftime("%H:%M:%S")
        self.lbl_clock_date.configure(text=date_str)
        self.lbl_clock_time.configure(text=f"{time_str} WIB")
        self.after(1000, self._update_clock)

    def _change_theme(self, theme_name):
        try:
            switch_theme(self, theme_name=theme_name)
            client_config["theme"] = theme_name
            save_client_config(client_config)
            messagebox.showinfo("Tema Berhasil Diubah", f"Tema antarmuka berhasil diubah ke [{theme_name.upper()}].", parent=self)
        except Exception as e:
            messagebox.showerror("Error Tema", f"Gagal mengubah tema: {e}", parent=self)

    def _on_btn_hover(self, key, frame, icon_lbl, label, is_hover):
        if key not in ("login", "keluar") and not self.current_user:
            return
        bg_col = BG_SIDEBAR_HOVER if is_hover else BG_SIDEBAR_TEAL
        icon_bg = "#005959" if is_hover else "#004d4d"
        frame.configure(bg=bg_col)
        icon_lbl.configure(bg=icon_bg)
        label.configure(bg=bg_col)

    def _on_nav_btn_click(self, key, cmd):
        if key == "login":
            self._toggle_login_action()
            return
        elif key == "keluar":
            self._do_exit_app()
            return

        if not self.current_user:
            messagebox.showwarning(
                "Akses Ditolak",
                "Silakan login terlebih dahulu untuk mengakses menu dan transaksi kasir!",
                parent=self
            )
            self._open_login_modal()
            return

        cmd()

    def _build_lock_screen(self):
        # Container for Lock Screen inside home_canvas
        self.lock_screen_frame = tk.Frame(self.home_canvas, bg=BG_MAIN_CANVAS)
        self.lock_screen_frame.place(relx=0.5, rely=0.48, anchor="center")

        lock_card = tk.Frame(
            self.lock_screen_frame, bg="#ffffff",
            highlightbackground="#94a3b8", highlightcolor="#94a3b8", highlightthickness=1,
            width=540, height=320, padx=24, pady=24
        )
        lock_card.pack(padx=20, pady=20)
        lock_card.pack_propagate(False)

        lbl_icon = tk.Label(lock_card, text="🔒", font=(FONT_NAME, 40), bg="#ffffff", fg="#0f766e")
        lbl_icon.pack(pady=(4, 2))

        tk.Label(
            lock_card, text="SISTEM POS TOKOKU TERKUNCI",
            font=(FONT_NAME, 15, "bold"), fg="#004d40", bg="#ffffff"
        ).pack(pady=(0, 4))

        tk.Label(
            lock_card,
            text="Seluruh menu dan transaksi kasir dinonaktifkan sementara.\nSilakan login menggunakan akun kasir / supervisor / admin yang terdaftar.",
            font=(FONT_NAME, 10), fg="#64748b", bg="#ffffff", justify="center"
        ).pack(pady=(0, 16))

        btn_login_center = create_btn_success(
            lock_card, text="🔑 KLIK DISINI UNTUK LOGIN", size="lg", command=self._open_login_modal
        )
        btn_login_center.pack(pady=(0, 10))

        tk.Label(
            lock_card, text="💡 Hubungi Administrator Toko jika Anda belum memiliki akun akses.",
            font=(FONT_NAME, 8, "italic"), fg="#94a3b8", bg="#ffffff"
        ).pack()

    def has_permission(self, perm_keys):
        """
        Memeriksa apakah akun pengguna saat ini memiliki izin untuk modul yang diminta.
        Role 'Admin' selalu memiliki hak akses penuh (100%).
        """
        if not self.current_user:
            return False

        role_str = str(self.current_user.get("role") or self.current_user.get("role_name") or "").lower()
        if "admin" in role_str:
            return True

        user_perms = self.current_user.get("permissions")
        if user_perms is None:
            from app.permissions_registry import get_default_role_permissions
            user_perms = get_default_role_permissions(self.current_user.get("role") or "Cashier")

        if isinstance(perm_keys, str):
            perm_keys = [perm_keys]

        return any(k in user_perms for k in perm_keys)

    def _update_auth_ui_state(self):
        is_logged_in = self.current_user is not None

        # 1. Update Menubar Cascades & Menu Commands based on Granular Permissions
        if hasattr(self, "menubar") and hasattr(self.menubar, "update_permissions"):
            try:
                self.menubar.update_permissions(self.has_permission, is_logged_in)
            except Exception as e:
                logger.error(f"Error updating menubar permissions: {e}")

        # Update login/logout button on menu_app
        if hasattr(self, "menu_app"):
            try:
                if is_logged_in:
                    self.menu_app.entryconfig(1, label="🔑 2. Ganti Kasir / Logout Sesi", command=self._do_logout, state="normal")
                else:
                    self.menu_app.entryconfig(1, label="🔑 2. Login ke Sistem", command=self._open_login_modal, state="normal")
            except Exception:
                pass

        # 2. Update Sidebar Navigation Buttons (HANYA TAMPILKAN MENU YANG MASUK KE ROLE DIA!)
        sidebar_rules = {
            "login": None,  # Selalu tampil
            "keluar": None, # Selalu tampil
            "dashboard": ["dashboard_analytics", "pos"],
            "pos": ["pos"],
            "retur_sales": ["pos_return"],
            "pembelian": ["purchase_order", "purchase_receipt", "purchase_request"],
            "retur_buy": ["purchase_return"],
            "inventory": ["inventory_opname"],
            "master_data": ["master_products", "master_customers", "master_suppliers", "master_units", "master_categories", "master_racks", "master_promos"],
            "pricetag": ["pricetag_manage"],
            "shift": ["shift_open", "shift_close"],
            "eod": ["eod_z_report"]
        }

        if hasattr(self, "nav_buttons") and hasattr(self, "nav_items_def"):
            for key, icon, title, cmd in self.nav_items_def:
                if key not in self.nav_buttons:
                    continue
                btn_frame, icon_lbl, lbl = self.nav_buttons[key]
                if key == "login":
                    lbl.configure(text="LOGOUT" if is_logged_in else "LOGIN")
                    btn_frame.pack(fill="x", pady=1)
                elif key == "keluar":
                    btn_frame.pack(fill="x", pady=1)
                else:
                    req_perms = sidebar_rules.get(key)
                    can_show = is_logged_in and (req_perms is None or self.has_permission(req_perms))
                    if can_show:
                        btn_frame.pack(fill="x", pady=1)
                        bg_col = BG_SIDEBAR_TEAL
                        icon_bg = "#004d4d"
                        fg_col = "#ffffff"
                        cur_style = "hand2"
                        btn_frame.configure(bg=bg_col, cursor=cur_style)
                        icon_lbl.configure(bg=icon_bg, fg=fg_col, cursor=cur_style)
                        lbl.configure(bg=bg_col, fg=fg_col, cursor=cur_style)
                    else:
                        btn_frame.pack_forget()

        # 3. Update Statusbar User Display
        self._update_statusbar_user()

        # 4. Lock Screen Frame on Home Canvas
        if hasattr(self, "lock_screen_frame"):
            if not is_logged_in:
                self.lock_screen_frame.place(relx=0.5, rely=0.48, anchor="center")
            else:
                self.lock_screen_frame.place_forget()

    # =========================================================================
    # 6. VIEW NAVIGATION & ACTIONS
    # =========================================================================
    def _open_procurement_tab(self, sub_tab_idx=0):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki izin untuk mengakses modul Pengadaan & Pembelian!", parent=self)
            return
        self.switch_to_tab("procurement")
        proc_view = self.views.get("procurement")
        if proc_view and hasattr(proc_view, "notebook"):
            if 0 <= sub_tab_idx < len(proc_view.notebook.tabs()):
                try:
                    proc_view.notebook.select(sub_tab_idx)
                except Exception:
                    pass

    def switch_to_tab(self, tab_name):
        if not self.current_user and tab_name != "home":
            messagebox.showwarning(
                "Akses Ditolak",
                "Silakan login terlebih dahulu untuk mengakses menu dan transaksi kasir!",
                parent=self
            )
            self._open_login_modal()
            return

        # RBAC Permission Guard
        if tab_name in TAB_PERMISSION_MAP and self.current_user:
            req_perms = TAB_PERMISSION_MAP[tab_name]
            if not self.has_permission(req_perms):
                role_name = self.current_user.get("role") or self.current_user.get("role_name") or "Pengguna"
                messagebox.showwarning(
                    "Akses Ditolak",
                    f"Role akun Anda [{role_name}] tidak memiliki izin untuk mengakses menu '{tab_name}'.\n\n"
                    f"Silakan hubungi Administrator Toko jika Anda membutuhkan akses ke fitur ini.",
                    parent=self
                )
                return

        if tab_name not in self.views:
            return

        self.active_view_key = tab_name
        logger.info(f"Navigasi ke tampilan tab: '{tab_name}'")
        view = self.views[tab_name]
        view.tkraise()

        self.content_topbar.pack(fill="x", side="top", before=self.view_stack)

        titles = {
            "dashboard": "🏠 HALAMAN UTAMA / DASHBOARD OPERASIONAL",
            "pos": "🛒 TERMINAL KASIR PENJUALAN (POS)",
            "inventory": "📦 MANAJEMEN INVENTORI & STOK OPNAME TOKO",
            "master_products": "📦 MASTER DATA PRODUK",
            "master_customers": "👥 MASTER DATA PELANGGAN & LOYALTY MEMBER",
            "master_suppliers": "🏢 MASTER DATA SUPPLIER & PEMASOK",
            "master_units": "⚖️ MASTER DATA SATUAN PRODUK",
            "master_categories": "📁 MASTER DATA KATEGORI PRODUK",
            "master_racks": "🏬 MASTER DATA RAK DISPLAY & GUDANG",
            "master_promos": "🎁 MASTER DATA PROMOSI & DISKON",
            "master_data": "📦 MASTER DATA PRODUK",
            "procurement_pr": "📋 PENGAJUAN PERMINTAAN PEMBELIAN (PURCHASE REQUEST / PR)",
            "procurement_po": "📑 PURCHASE ORDER SUPPLIER RESMI (PO)",
            "procurement_gr": "🚚 PENERIMAAN BARANG SUPPLIER (BPB / LPB)",
            "procurement_return": "↩️ RETUR PEMBELIAN KE SUPPLIER (PURCHASE RETURN)",
            "purchase_requests": "📋 PENGAJUAN PERMINTAAN PEMBELIAN (PURCHASE REQUEST / PR)",
            "purchase_orders": "📑 PURCHASE ORDER SUPPLIER RESMI (PO)",
            "goods_receipts": "🚚 PENERIMAAN BARANG SUPPLIER (BPB / LPB)",
            "purchase_returns": "↩️ RETUR PEMBELIAN KE SUPPLIER (PURCHASE RETURN)",
            "procurement": "🚚 PENGADAAN & SIKLUS PEMBELIAN BARANG (SUPPLY CHAIN)",
            "pricetag": "🏷️ ANTREAN LABEL HARGA",
            "barcode_print": "📊 CETAK BARCODE PRODUK & HANDBOOK KASIR",
            "shift": "⏱️ MANAJEMEN SESI SHIFT KASIR (X-REPORT)",
            "eod": "📊 PENUTUPAN HARI TOKO (END OF DAY / Z-REPORT)",
            "eom": "📅 PENUTUPAN BUKU BULANAN TOKO (MONTH END / EOM REPORT)",
            "closing_archive": "📑 ARSIP & RIWAYAT LAPORAN PENUTUPAN PERIODE",
            "report_purchase_bpb": "🚚 LAPORAN PEMBELIAN & PENERIMAAN BARANG (BPB / LPB)",
            "report_sales": "📊 LAPORAN TRANSAKSI PENJUALAN KASIR",
            "sales_report": "📊 LAPORAN TRANSAKSI PENJUALAN KASIR",
            "sales_return": "🔄 RETUR PENJUALAN KONSUMEN (SALES RETURN)",
            "pos_sales_return": "🔄 RETUR PENJUALAN KONSUMEN (SALES RETURN)",
            "pos_return": "🔄 RETUR PENJUALAN KONSUMEN (SALES RETURN)",
            "accounting_ap": "📑 BUKU UTANG USAHA (ACCOUNTS PAYABLE)",
            "accounting_ar": "💳 BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)",
            "accounts_payable": "📑 BUKU UTANG USAHA (ACCOUNTS PAYABLE)",
            "accounts_receivable": "💳 BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)"
        }
        self.lbl_current_view_title.configure(text=titles.get(tab_name, "TOKOKU SYSTEM"))

        # Tombol kembali hanya ditampilkan di sub-menu (bukan di Menu Penjualan POS atau dashboard)
        if tab_name in ("pos", "dashboard"):
            self.btn_back_home.pack_forget()
        else:
            self.btn_back_home.pack(side="left", padx=12, pady=5)

        # Trigger async data loader (Only loads what is opened!)
        if tab_name == "pos":
            # Mode Penjualan: Otomatis aktifkan Kiosk Fullscreen & lipat sidebar agar area kasir full-width maksimal & fokus
            self.enter_kiosk_mode()
            if not getattr(self, "is_sidebar_collapsed", False):
                self.toggle_sidebar()
            self.views["pos"].load_catalog()
            self.views["pos"].focus_scanner()
        elif tab_name == "dashboard":
            self.views["dashboard"].load_data()
        elif tab_name == "inventory":
            self.views["inventory"].load_data()
        elif tab_name in ("master_products", "master_data"):
            self.views["master_products"].load_data()
        elif tab_name == "master_customers":
            self.views["master_customers"].load_data()
        elif tab_name == "master_suppliers":
            self.views["master_suppliers"].load_data()
        elif tab_name == "master_units":
            self.views["master_units"].load_data()
        elif tab_name == "master_categories":
            self.views["master_categories"].load_data()
        elif tab_name == "master_racks":
            self.views["master_racks"].load_data()
        elif tab_name == "master_promos":
            self.views["master_promos"].load_data()
        elif tab_name in ("procurement_pr", "purchase_requests"):
            self.views["procurement_pr"].load_data()
        elif tab_name in ("procurement_po", "purchase_orders"):
            self.views["procurement_po"].load_data()
        elif tab_name in ("procurement_gr", "goods_receipts"):
            self.views["procurement_gr"].load_data()
        elif tab_name in ("procurement_return", "purchase_returns"):
            self.views["procurement_return"].load_data()
        elif tab_name == "procurement":
            self.views["procurement"].load_all_data()
        elif tab_name == "pricetag":
            self.views["pricetag"].load_data()
        elif tab_name == "shift":
            self.views["shift"].refresh_shift_ui()
        elif tab_name == "eod":
            self.views["eod"].load_data()
        elif tab_name == "eom":
            self.views["eom"].load_data()
        elif tab_name == "closing_archive":
            self.views["closing_archive"].load_data()
        elif tab_name == "report_purchase_bpb":
            self.views["report_purchase_bpb"].load_data()
        elif tab_name in ("report_sales", "sales_report"):
            self.views["report_sales"].load_data()
        elif tab_name in ("sales_return", "pos_sales_return", "pos_return"):
            self.views["sales_return"].load_data()
        elif tab_name in ("accounting_ap", "accounts_payable"):
            self.views["accounting_ap"].load_data()
        elif tab_name in ("accounting_ar", "accounts_receivable"):
            self.views["accounting_ar"].load_data()



    def open_pos_sales_return(self):
        """⚡ UI-001: Membuka halaman resmi Retur Penjualan Kasir."""
        self.switch_to_tab("sales_return")

    def _open_cash_movement_modal(self):
        """Membuka modal pencatatan Kas Masuk / Kas Keluar Non-POS."""
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.active_shift:
            messagebox.showwarning("Perhatian", "Tidak ada sesi shift kasir yang aktif!\nSilakan buka shift kasir terlebih dahulu.", parent=self)
            self.switch_to_tab("shift")
            return
        shift_view = self.views.get("shift")
        if shift_view and hasattr(shift_view, "open_cash_movement_dialog"):
            shift_view.open_cash_movement_dialog()

    def close_active_view(self):
        if self.current_user:
            self.switch_to_tab("pos")
        else:
            self.active_view_key = None
            self.home_canvas.tkraise()
            self.content_topbar.pack_forget()
            if hasattr(self, "lock_screen_frame"):
                self.lock_screen_frame.place(relx=0.5, rely=0.48, anchor="center")

    def _toggle_login_action(self):
        if self.current_user:
            if messagebox.askyesno("Logout", f"Keluar dari sesi {self.current_user['full_name']}?", parent=self):
                self._do_logout()
        else:
            self._open_login_modal()

    def _open_login_modal(self):
        LoginDialog(self, on_success_callback=self._on_login_success)

    def _do_exit_app(self):
        if messagebox.askyesno("Keluar", "Anda yakin ingin menutup aplikasi POS?", parent=self):
            self.destroy()

    def _show_about_dialog(self):
        AboutDialog(self)

    def _show_log_viewer_modal(self):
        from desktop.views.log_viewer_dialog import LogViewerDialog
        logger.info("Membuka jendela LogViewerDialog dari menu bar.")
        LogViewerDialog(self)

    def _open_log_folder(self):
        from desktop.logger import open_log_folder
        logger.info("Membuka direktori logs di file explorer.")
        open_log_folder()


    # =========================================================================
    # 7. SIDEBAR COLLAPSE / EXPAND CONTROLLER
    # =========================================================================
    def toggle_sidebar(self):
        """
        Beralih antara mode Sidebar Penuh (225px) dan Mode Kompak / Minimize (54px).
        Canvas utama (home_canvas) dan view_stack secara otomatis menyesuaikan lebar (auto-adjust).
        """
        self.is_sidebar_collapsed = not getattr(self, "is_sidebar_collapsed", False)
        client_config["sidebar_collapsed"] = self.is_sidebar_collapsed
        save_client_config(client_config)

        if self.is_sidebar_collapsed:
            # Mode Minimize (Lebar 54px - Icon Only Center)
            self.sidebar.configure(width=self.sidebar_width_collapsed)
            if hasattr(self, "lbl_sidebar_title"):
                self.lbl_sidebar_title.pack_forget()
            if hasattr(self, "btn_toggle_sidebar"):
                self.btn_toggle_sidebar.configure(text="▶")
            if hasattr(self, "btn_topbar_sidebar_toggle"):
                self.btn_topbar_sidebar_toggle.configure(text="▶ Menu")
            if hasattr(self, "btn_container"):
                self.btn_container.configure(padx=3)

            for key, (frame, icon_lbl, lbl_txt) in self.nav_buttons.items():
                lbl_txt.pack_forget()
                icon_lbl.pack_configure(padx=(3, 3))
        else:
            # Mode Maximize (Lebar 225px - Full Icon & Text)
            self.sidebar.configure(width=self.sidebar_width_expanded)
            if hasattr(self, "lbl_sidebar_title"):
                self.lbl_sidebar_title.pack(side="left", fill="y")
            if hasattr(self, "btn_toggle_sidebar"):
                self.btn_toggle_sidebar.configure(text="◀◀")
            if hasattr(self, "btn_topbar_sidebar_toggle"):
                self.btn_topbar_sidebar_toggle.configure(text="☰ Menu")
            if hasattr(self, "btn_container"):
                self.btn_container.configure(padx=8)

            for key, (frame, icon_lbl, lbl_txt) in self.nav_buttons.items():
                icon_lbl.pack_configure(padx=(6, 8))
                lbl_txt.pack(side="left", fill="both", expand=True, padx=(0, 4))

    # =========================================================================
    # 8. SHORTCUTS & AUTHENTICATION
    # =========================================================================
    def _bind_global_shortcuts(self):
        self.bind("<F1>", lambda e: self._shortcut_f1())
        self.bind("<F2>", lambda e: self._shortcut_scanner())
        # ⚡ UI-003: Toggle sidebar menggunakan Ctrl+B (standar desktop) agar F3 eksklusif untuk Pending Sales POS
        self.bind("<Control-b>", lambda e: self.toggle_sidebar())
        self.bind("<F4>", lambda e: self._shortcut_pay())
        self.bind("<F8>", lambda e: self._shortcut_pay_qris())
        self.bind("<F11>", lambda e: self.toggle_kiosk_fullscreen())
        self.bind("<Escape>", lambda e: self.close_active_view() if self.active_view_key else None)

    def _shortcut_f1(self):
        # Guard: Saat tab POS aktif, biarkan pos_view yang menangani [F1] (Pencarian Produk)
        if self.active_view_key == "pos":
            return
        if not self.current_user:
            self._open_login_modal()
            return
        self.switch_to_tab("pos")

    def _shortcut_scanner(self):
        # Guard: Saat tab POS aktif, biarkan pos_view yang menangani [F2] (Fokus Scanner Barcode)
        if self.active_view_key == "pos":
            return
        if not self.current_user:
            self._open_login_modal()
            return
        self.switch_to_tab("pos")
        self.views["pos"].focus_scanner()

    def _shortcut_pay(self):
        # Guard: Saat tab POS aktif, biarkan pos_view yang menangani [F4] (Pilih Metode Tunai / CASH)
        if self.active_view_key == "pos":
            return
        if not self.current_user:
            self._open_login_modal()
            return

    def _shortcut_pay_qris(self):
        # Guard: Saat tab POS aktif, biarkan pos_view yang menangani [F8] (Pilih Metode QRIS)
        if self.active_view_key == "pos":
            return
        if not self.current_user:
            self._open_login_modal()
            return

    def _check_auth(self):
        lic = check_license_status()
        self._update_license_badge(lic)

        if lic["status"] == "EXPIRED":
            messagebox.showerror(
                "Masa Percobaan Habis",
                f"Masa Percobaan (Trial 30 Hari) Aplikasi Telah Habis!\n\n"
                f"Aplikasi terkunci dan tidak dapat digunakan sebelum diaktivasi.\n\n"
                f"Silakan hubungi Developer di nomor {DEVELOPER_PHONE} untuk dibuatkan Key Lisensi Resmi.",
                parent=self
            )
            self._open_activation_dialog(is_mandatory=True)
            return

        if not self.current_user:
            self._open_login_modal()

    def _update_license_badge(self, lic=None):
        if not lic:
            lic = check_license_status()
        if hasattr(self, "lbl_license_badge"):
            if lic["status"] == "ACTIVATED":
                self.lbl_license_badge.configure(
                    text="🟢 Full Version",
                    fg="#15803d", bg="#dcfce7"
                )
            elif lic["status"] == "TRIAL":
                self.lbl_license_badge.configure(
                    text=f"🟡 Trial: Sisa {lic['days_remaining']} Hari",
                    fg="#b45309", bg="#fef3c7"
                )
            else:
                self.lbl_license_badge.configure(
                    text=f"🔴 Trial Habis (Hub: {DEVELOPER_PHONE})",
                    fg="#991b1b", bg="#fee2e2"
                )

    def _on_login_success(self, user):
        self.current_user = user
        u_name = user.get("username", "unknown")
        u_role = user.get("role", "Cashier")
        logger.info(f"User berhasil login: username='{u_name}', role='{u_role}'")
        self._update_auth_ui_state()
        self._load_stores()
        self.refresh_active_shift()

        # Otomatis aktifkan Kiosk Fullscreen
        self.enter_kiosk_mode()

        # Buka Halaman Utama / Dashboard atau POS sesuai hak akses role
        if self.has_permission(["dashboard_analytics"]):
            self.switch_to_tab("dashboard")
        elif self.has_permission(["pos"]):
            self.switch_to_tab("pos")
        elif self.has_permission(["shift_open", "shift_close"]):
            self.switch_to_tab("shift")
        elif self.has_permission(["inventory_opname"]):
            self.switch_to_tab("inventory")
        elif self.has_permission(["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"]):
            self.switch_to_tab("procurement")
        else:
            self.switch_to_tab("pos")

    def _do_logout(self):
        prev_user = self.current_user.get("username", "unknown") if self.current_user else "none"
        logger.info(f"User logout: username='{prev_user}'")
        self.current_user = None
        self.active_shift = None
        api_client.set_token(None, None)
        self._update_auth_ui_state()
        self.close_active_view()
        self.after(200, self._open_login_modal)


    def _update_statusbar_user(self):
        if hasattr(self, "lbl_status_user"):
            if self.current_user:
                u_name = self.current_user.get("username", "USER").upper()
                u_role = self.current_user.get("role", "STAFF").upper()
                self.lbl_status_user.configure(
                    text=f"👤 {u_name} [{u_role}]",
                    fg="#0f766e", bg="#f0fdfa"
                )
            else:
                self.lbl_status_user.configure(
                    text="👤 USER : <NONE>",
                    fg="#64748b", bg="#f1f5f9"
                )

        if hasattr(self, "lbl_status_station"):
            station = client_config.get("station_id", "POS-01")
            self.lbl_status_station.configure(
                text=f"🖥️ {station} (Online)",
                fg="#0f766e", bg="#f0fdfa"
            )

    def _open_activation_dialog(self, is_mandatory=False):
        def _on_activated(serial):
            lic = check_license_status()
            self._update_license_badge(lic)
            if not self.current_user:
                self._open_login_modal()

        ActivationDialog(self, is_mandatory=is_mandatory, on_success_callback=_on_activated)

    def _open_database_config_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["settings_db"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Pengaturan Database MySQL!", parent=self)
            return
        DatabaseConfigDialog(self)

    def _open_database_reset_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return

        role_str = str(self.current_user.get("role") or self.current_user.get("role_name") or "").lower()
        if "admin" not in role_str:
            messagebox.showerror(
                "Akses Ditolak (Khusus Admin)",
                "Menu Reset Database hanya dapat diakses dan dijalankan oleh pengguna dengan Role Administrator / Pemilik Toko!",
                parent=self
            )
            return

        from desktop.views.database_reset_dialog import DatabaseResetDialog
        DatabaseResetDialog(self, main_app=self)

    def _open_rbac_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["settings_rbac"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Manajemen Pengguna & Hak Akses (RBAC)!", parent=self)
            return
        RBACDialog(self)

    def _open_store_profile_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["settings_profile"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Pengaturan Profil Toko!", parent=self)
            return

        def _on_profile_saved(updated_data):
            if "name" in updated_data and hasattr(self, "lbl_store_title"):
                self.lbl_store_title.configure(text=updated_data["name"])
            if "address" in updated_data and hasattr(self, "lbl_store_addr"):
                self.lbl_store_addr.configure(text=f"Alamat: {updated_data.get('address') or '-'}")
            if "phone" in updated_data and hasattr(self, "lbl_store_phone"):
                self.lbl_store_phone.configure(text=f"Telp: {updated_data.get('phone') or '-'}")
            self._load_stores()

        StoreProfileDialog(self, current_user=self.current_user, on_saved=_on_profile_saved)

    def _open_receipt_template_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["settings_receipt"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Pengaturan Nota Struk!", parent=self)
            return
        ReceiptTemplateDialog(self)

    def _open_station_config_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["settings_station"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Konfigurasi Station POS!", parent=self)
            return

        def _on_station_saved(saved_data):
            if hasattr(self, "lbl_status_station"):
                st_id = client_config.get("station_id", "POS-01")
                self.lbl_status_station.configure(text=f"Station: {st_id} | Server: Online")

        StationConfigDialog(self, on_saved=_on_station_saved)

    def _open_telegram_config_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["settings_telegram"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Konfigurasi Bot Telegram!", parent=self)
            return
        TelegramConfigDialog(self)

    def _open_shift_modal(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["shift_open", "shift_close"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Manajemen Shift Kasir!", parent=self)
            return
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_start_shift_dialog"):
            self.after(200, self.views["shift"]._open_start_shift_dialog)

    def _open_cash_movement_modal(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["shift_cash_move"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Transaksi Arus Kas Kasir (Cash Drop / Paid Out)!", parent=self)
            return
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_cash_movement_dialog"):
            self.after(200, self.views["shift"]._open_cash_movement_dialog)

    def _open_close_shift_modal(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        if not self.has_permission(["shift_close"]):
            messagebox.showwarning("Akses Ditolak", "Role akun Anda tidak memiliki hak akses ke Tutup Sesi Shift Kasir!", parent=self)
            return
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_close_shift_dialog"):
            self.after(200, self.views["shift"]._open_close_shift_dialog)

    def _show_shortcuts_dialog(self):
        ShortcutsDialog(self)

    def _load_stores(self):
        def _fetch():
            if not api_client.token:
                # Jika belum login, ambil profil toko dari SQLite mirror lokal 'tokoku.db'
                try:
                    import sqlite3
                    conn = sqlite3.connect("tokoku.db")
                    conn.row_factory = sqlite3.Row
                    cur = conn.cursor()
                    cur.execute("SELECT id, code, name, address, phone FROM warehouses_stores WHERE is_active = 1;")
                    rows = [dict(r) for r in cur.fetchall()]
                    conn.close()
                    if rows:
                        return rows
                except Exception:
                    pass
                return []
            return api_client.get_stores()

        def _update_ui(stores):
            if not stores or not self.winfo_exists():
                return
            self.stores = stores
            vals = [f"{s['id']} - {s['name']}" for s in self.stores]
            self.cb_store.configure(values=vals)

            cur_store_id = client_config.get("store_id", 1)
            selected_idx = next((i for i, s in enumerate(self.stores) if s["id"] == cur_store_id), 0)
            if self.stores:
                self.cb_store.current(selected_idx)
                selected_store = self.stores[selected_idx]
                client_config["store_id"] = selected_store["id"]
                client_config["store_name"] = selected_store["name"]
                save_client_config(client_config)

                # SET HEADER SECARA DINAMIS DARI DATABASE!
                self.lbl_store_title.configure(text=f"{selected_store['name'].upper()}")
                if selected_store.get("address"):
                    self.lbl_store_addr.configure(text=selected_store["address"].upper())
                if selected_store.get("phone"):
                    self.lbl_store_phone.configure(text=selected_store["phone"])

        run_in_background(_fetch, on_done=_update_ui, on_error=lambda e: None, root=self)

    def _on_store_change(self, event):
        selected_txt = self.cb_store.get()
        if selected_txt:
            new_store_id = int(selected_txt.split()[0])
            client_config["store_id"] = new_store_id
            selected_store = next((s for s in self.stores if s["id"] == new_store_id), None)
            if selected_store:
                client_config["store_name"] = selected_store["name"]
                self.lbl_store_title.configure(text=f"{selected_store['name'].upper()}")
                if selected_store.get("address"):
                    self.lbl_store_addr.configure(text=selected_store["address"].upper())
                if selected_store.get("phone"):
                    self.lbl_store_phone.configure(text=selected_store["phone"])
            save_client_config(client_config)

            self.refresh_active_shift()
            if self.active_view_key == "pos":
                self.views["pos"].load_catalog()

    def refresh_active_shift(self):
        station_id = client_config.get("station_id", "POS-01")

        def _fetch():
            return api_client.get_active_shift(register_no=station_id)

        def _update_ui(res):
            if not self.winfo_exists():
                return
            if res and res.get("has_active_shift"):
                self.active_shift = res["shift"]
                self.lbl_shift_badge.configure(
                    text=f"🟢 {self.active_shift['shift_number']} ({self.active_shift['register_no']})",
                    fg="#15803d", bg="#dcfce7"
                )
            else:
                self.active_shift = None
                self.lbl_shift_badge.configure(text="🟠 Shift Ditutup", fg="#9a3412", bg="#ffedd5")

            self._update_statusbar_user()

            if "shift" in self.views and self.active_view_key == "shift":
                self.views["shift"].refresh_shift_ui()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _open_period_closing_tab(self, sub_tab="eod"):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        tab_key = sub_tab if sub_tab in self.views else "eod"
        self.switch_to_tab(tab_key)

    def _open_kkso_report_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        from desktop.views.inventory_view import KKSOReportDialog, center_window
        dlg = KKSOReportDialog(self)
        center_window(dlg, 1140, 720, self)

    def _open_stock_card_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        from desktop.views.inventory_view import StockCardDialog, center_window
        store_id = client_config.get("store_id", 1)
        prods = []
        try:
            prods = api_client.get_products(store_id=store_id) or []
        except Exception:
            prods = []
        dlg = StockCardDialog(self, products=prods)
        center_window(dlg, 1140, 740, self)

    def _open_movement_summary_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        from desktop.views.inventory_view import StockMovementSummaryDialog, center_window
        store_id = client_config.get("store_id", 1)
        prods = []
        try:
            prods = api_client.get_products(store_id=store_id) or []
        except Exception:
            prods = []
        dlg = StockMovementSummaryDialog(self, products=prods)
        center_window(dlg, 1240, 760, self)

    def _run_inventory_recalculation(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        from desktop.views.recalculation_dialog import InventoryRecalculationDialog
        store_id = client_config.get("store_id", 1)
        InventoryRecalculationDialog(self, store_id=store_id)

    def _open_backup_restore_dialog(self):
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return
        from desktop.views.backup_restore_dialog import BackupRestoreDialog
        BackupRestoreDialog(self, main_app=self)

FONT_NAME = "Segoe UI"
