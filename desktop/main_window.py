import tkinter as tk
from tkinter import ttk, messagebox
import time
from datetime import datetime
import os

try:
    import customtkinter as ctk
    ctk.deactivate_automatic_dpi_awareness()
except Exception:
    pass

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
from desktop.config import client_config, save_client_config, SQLITE_DB_PATH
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

# RBAC Menu & Centralized Navigation Registry
from desktop.widgets.rbac_menu import AutoNumberedMenu, AutoNumberedMenuBar
from desktop.navigation_registry import (
    TAB_PERMISSION_MAP,
    TAB_DEFINITIONS,
    SIDEBAR_RULES,
    LazyViewRegistry,
    get_tab_permissions,
    get_tab_title
)

logger = get_logger("tokoku.gui.main_window")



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

        # Initialize Sub-Views lazily on-demand (Memory & Startup Optimization)
        self.views = LazyViewRegistry(self.view_stack, self)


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

    def _guard(self, perm_keys=None, deny_msg=None, admin_only=False) -> bool:
        """
        Helper terpadu untuk memeriksa autentikasi dan otorisasi sebelum membuka dialog/fitur.
        Mengembalikan True jika aksi diizinkan, False jika diblokir.
        """
        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return False

        if admin_only:
            role_str = str(self.current_user.get("role") or self.current_user.get("role_name") or "").lower()
            if "admin" not in role_str:
                messagebox.showerror(
                    "Akses Ditolak (Khusus Admin)",
                    deny_msg or "Menu ini hanya dapat diakses dan dijalankan oleh pengguna dengan Role Administrator / Pemilik Toko!",
                    parent=self
                )
                return False
            return True

        if perm_keys and not self.has_permission(perm_keys):
            messagebox.showwarning(
                "Akses Ditolak",
                deny_msg or "Role akun Anda tidak memiliki hak akses ke menu ini!",
                parent=self
            )
            return False

        return True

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
            logger.warning(
                f"Field 'permissions' tidak ditemukan pada objek current_user '{self.current_user.get('username')}'. "
                f"Menggunakan fallback default role permissions. Pastikan API backend mengembalikan data permission eksplisit."
            )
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
            except Exception as e:
                logger.debug(f"Gagal update auth label menu_app: {e}")

        # 2. Update Sidebar Navigation Buttons (Berdasarkan Single Source of Truth SIDEBAR_RULES)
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
                    req_perms = SIDEBAR_RULES.get(key)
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
        if not self._guard(
            ["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"],
            "Role akun Anda tidak memiliki izin untuk mengakses modul Pengadaan & Pembelian!"
        ):
            return
        self.switch_to_tab("procurement")
        proc_view = self.views.get("procurement")
        if proc_view and hasattr(proc_view, "notebook"):
            if 0 <= sub_tab_idx < len(proc_view.notebook.tabs()):
                try:
                    proc_view.notebook.select(sub_tab_idx)
                except Exception as e:
                    logger.debug(f"Gagal memilih sub-tab procurement idx {sub_tab_idx}: {e}")

    def switch_to_tab(self, tab_name):
        if not self.current_user and tab_name != "home":
            messagebox.showwarning(
                "Akses Ditolak",
                "Silakan login terlebih dahulu untuk mengakses menu dan transaksi kasir!",
                parent=self
            )
            self._open_login_modal()
            return

        # RBAC Permission Guard dari Single Source of Truth
        req_perms = get_tab_permissions(tab_name)
        if req_perms and self.current_user:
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
            logger.warning(f"Tab '{tab_name}' tidak ditemukan di registry tampilan.")
            return

        # Guard: Jika kasir mencoba masuk ke POS namun memiliki shift lintas hari, TOLAK sebelum render view!
        if tab_name == "pos":
            if self.active_shift and self.active_shift.get("is_cross_day"):
                start_d = self.active_shift.get("start_date") or self.active_shift.get("start_time") or "hari sebelumnya"
                days = self.active_shift.get("days_open", 1)
                messagebox.showerror(
                    "Akses POS Dikunci (Shift Lintas Hari)",
                    f"⛔ AKSES KE LAYAR KASIR POS DITOLAK!\n\n"
                    f"Sesi shift Anda #{self.active_shift.get('shift_number')} dibuka pada {start_d} ({days} hari yang lalu) dan telah melewati pergantian hari operasional.\n\n"
                    f"Untuk menjaga keakuratan rekonsiliasi kas laci, laporan Z-Report, dan Tutup Hari (EOD), "
                    f"Anda WAJIB menutup shift ini terlebih dahulu sebelum dapat membuka transaksi baru.\n\n"
                    f"Sistem akan mengarahkan Anda ke menu Shift Kasir [F7] untuk proses penutupan.",
                    parent=self
                )
                self.switch_to_tab("shift")
                return

        self.active_view_key = tab_name
        logger.info(f"Navigasi ke tampilan tab: '{tab_name}'")
        view = self.views[tab_name]
        view.tkraise()

        self.content_topbar.pack(fill="x", side="top", before=self.view_stack)
        self.lbl_current_view_title.configure(text=get_tab_title(tab_name))

        # Tombol kembali hanya ditampilkan di sub-menu (bukan di Menu Penjualan POS atau dashboard)
        if tab_name in ("pos", "dashboard"):
            self.btn_back_home.pack_forget()
        else:
            self.btn_back_home.pack(side="left", padx=12, pady=5)

        # Trigger async data loader on-demand
        if tab_name == "pos":
            # Mode Penjualan: Otomatis aktifkan Kiosk Fullscreen & lipat sidebar agar area kasir full-width maksimal
            self.enter_kiosk_mode()
            if not getattr(self, "is_sidebar_collapsed", False):
                self.toggle_sidebar()
            if hasattr(view, "load_catalog"):
                view.load_catalog()
            if hasattr(view, "focus_scanner"):
                view.focus_scanner()
        elif tab_name == "shift":
            if hasattr(view, "refresh_shift_ui"):
                view.refresh_shift_ui()
        elif tab_name == "procurement":
            if hasattr(view, "load_all_data"):
                view.load_all_data()
        elif hasattr(view, "load_data"):
            view.load_data()




    def open_pos_sales_return(self):
        """⚡ UI-001: Membuka halaman resmi Retur Penjualan Kasir."""
        self.switch_to_tab("sales_return")

    def _open_cash_movement_modal(self):
        """Membuka modal pencatatan Kas Masuk / Kas Keluar Non-POS."""
        if not self._guard(["shift_cash_move"], "Role akun Anda tidak memiliki hak akses ke Transaksi Arus Kas Kasir (Cash Drop / Paid Out)!"):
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
        if "permissions" not in user or user.get("permissions") is None:
            logger.warning(
                f"Login payload untuk user '{u_name}' tidak menyertakan field 'permissions' eksplisit. "
                f"Sistem akan menggunakan fallback default permissions untuk role '{u_role}'."
            )
        self._update_auth_ui_state()
        self._load_stores()
        self.refresh_active_shift()
        self.check_pending_eod_notification()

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
        if not self._guard(["settings_db"], "Role akun Anda tidak memiliki hak akses ke Pengaturan Database MySQL!"):
            return
        DatabaseConfigDialog(self)

    def _open_database_reset_dialog(self):
        if not self._guard(
            admin_only=True,
            deny_msg="Menu Reset Database hanya dapat diakses dan dijalankan oleh pengguna dengan Role Administrator / Pemilik Toko!"
        ):
            return

        from desktop.views.database_reset_dialog import DatabaseResetDialog
        DatabaseResetDialog(self, main_app=self)

    def _open_rbac_dialog(self):
        if not self._guard(["settings_rbac"], "Role akun Anda tidak memiliki hak akses ke Manajemen Pengguna & Hak Akses (RBAC)!"):
            return
        RBACDialog(self)

    def _open_store_profile_dialog(self):
        if not self._guard(["settings_profile"], "Role akun Anda tidak memiliki hak akses ke Pengaturan Profil Toko!"):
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
        if not self._guard(["settings_receipt"], "Role akun Anda tidak memiliki hak akses ke Pengaturan Nota Struk!"):
            return
        ReceiptTemplateDialog(self)

    def _open_station_config_dialog(self):
        if not self._guard(["settings_station"], "Role akun Anda tidak memiliki hak akses ke Konfigurasi Station POS!"):
            return

        def _on_station_saved(saved_data):
            if hasattr(self, "lbl_status_station"):
                st_id = client_config.get("station_id", "POS-01")
                self.lbl_status_station.configure(text=f"Station: {st_id} | Server: Online")

        StationConfigDialog(self, on_saved=_on_station_saved)

    def _open_telegram_config_dialog(self):
        if not self._guard(["settings_telegram"], "Role akun Anda tidak memiliki hak akses ke Konfigurasi Bot Telegram!"):
            return
        TelegramConfigDialog(self)

    def _open_shift_modal(self):
        if not self._guard(["shift_open", "shift_close"], "Role akun Anda tidak memiliki hak akses ke Manajemen Shift Kasir!"):
            return
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_start_shift_dialog"):
            self.after(200, self.views["shift"]._open_start_shift_dialog)

    def _open_close_shift_modal(self):
        if not self._guard(["shift_close"], "Role akun Anda tidak memiliki hak akses ke Tutup Sesi Shift Kasir!"):
            return
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_close_shift_dialog"):
            self.after(200, self.views["shift"]._open_close_shift_dialog)


    def _show_shortcuts_dialog(self):
        ShortcutsDialog(self)

    def _load_stores(self):
        def _fetch():
            if not api_client.token:
                # Jika belum login, ambil profil toko dari SQLite mirror lokal
                try:
                    import sqlite3
                    if not os.path.exists(SQLITE_DB_PATH):
                        logger.warning(f"File database SQLite lokal '{SQLITE_DB_PATH}' tidak ditemukan.")
                        return []
                    conn = sqlite3.connect(SQLITE_DB_PATH)
                    conn.row_factory = sqlite3.Row
                    cur = conn.cursor()
                    cur.execute("SELECT id, code, name, address, phone FROM warehouses_stores WHERE is_active = 1;")
                    rows = [dict(r) for r in cur.fetchall()]
                    conn.close()
                    if rows:
                        logger.info(f"Berhasil memuat {len(rows)} toko dari SQLite lokal mirror ({SQLITE_DB_PATH}).")
                        return rows
                except Exception as e:
                    logger.warning(f"Gagal memuat profil toko dari SQLite lokal mirror ({SQLITE_DB_PATH}): {e}")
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
                if self.active_shift.get("is_cross_day"):
                    days = self.active_shift.get("days_open", 1)
                    self.lbl_shift_badge.configure(
                        text=f"⚠️ Shift Lintas Hari (+{days}h) - Segera Tutup!",
                        fg="#b91c1c", bg="#fee2e2"
                    )
                else:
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

    def check_pending_eod_notification(self):
        """Memeriksa apakah ada hari operasional lampau yang belum Tutup Hari (EOD) dan menampilkan notifikasi."""
        if not self.current_user:
            return
        store_id = client_config.get("store_id", 1)
        today_str = datetime.now().strftime("%Y-%m-%d")
        if getattr(self, "_eod_warned_today", None) == today_str:
            return

        def _fetch():
            return api_client.get_pending_eod_status(store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists() or not res or not res.get("has_pending_eod"):
                return

            self._eod_warned_today = today_str
            unclosed_dates = res.get("unclosed_dates", [])
            stale_shifts_count = res.get("stale_shifts_count", 0)

            msg_lines = ["⚠️ PERINGATAN PENUTUPAN HARIAN (END OF DAY):"]
            if unclosed_dates:
                msg_lines.append(f"\n• Ditemukan {len(unclosed_dates)} tanggal transaksi lampau yang belum dilakukan Tutup Hari (Z-Report):")
                for d in unclosed_dates[:3]:
                    msg_lines.append(f"   - Tanggal: {d}")
                if len(unclosed_dates) > 3:
                    msg_lines.append(f"   - dan {len(unclosed_dates) - 3} tanggal lainnya...")
            if stale_shifts_count > 0:
                msg_lines.append(f"\n• Ditemukan {stale_shifts_count} sesi shift kasir dari hari sebelumnya yang masih berstatus OPEN.")

            msg_lines.append("\nHarap segera lakukan Tutup Hari di menu Tutup Buku (EOD) untuk menyelesaikan rekonsiliasi kas laci dan mengunci pembukuan harian.")

            role = (self.current_user.get("role") or "").lower()
            if role in ("admin", "supervisor") or self.has_permission(["eod_z_report"]):
                msg_lines.append("\nApakah Anda ingin membuka menu Tutup Hari (EOD) sekarang?")
                if messagebox.askyesno("Pemberitahuan Tutup Harian", "\n".join(msg_lines), parent=self):
                    self.switch_to_tab("eod")
            else:
                messagebox.showwarning("Pemberitahuan Tutup Harian", "\n".join(msg_lines), parent=self)

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _open_period_closing_tab(self, sub_tab="eod"):
        if not self._guard():
            return
        tab_key = sub_tab if sub_tab in self.views else "eod"
        self.switch_to_tab(tab_key)

    def _open_kkso_report_dialog(self):
        if not self._guard(["inventory_kkso_report"], "Role akun Anda tidak memiliki hak akses ke Laporan Hasil Stock Opname (KKSO)!"):
            return
        from desktop.views.inventory_view import KKSOReportDialog, center_window
        dlg = KKSOReportDialog(self)
        center_window(dlg, 1140, 720, self)

    def _open_stock_card_dialog(self):
        if not self._guard(["report_stock_card"], "Role akun Anda tidak memiliki hak akses ke Kartu Stok Persediaan Barang!"):
            return
        from desktop.views.inventory_view import StockCardDialog, center_window
        store_id = client_config.get("store_id", 1)
        prods = []
        try:
            prods = api_client.get_products(store_id=store_id) or []
        except Exception as e:
            logger.warning(f"Gagal memuat daftar produk untuk StockCardDialog: {e}")
            prods = []
        dlg = StockCardDialog(self, products=prods)
        center_window(dlg, 1140, 740, self)

    def _open_movement_summary_dialog(self):
        if not self._guard(["report_movement_summary"], "Role akun Anda tidak memiliki hak akses ke Laporan Rekapitulasi Mutasi Stok!"):
            return
        from desktop.views.inventory_view import StockMovementSummaryDialog, center_window
        store_id = client_config.get("store_id", 1)
        prods = []
        try:
            prods = api_client.get_products(store_id=store_id) or []
        except Exception as e:
            logger.warning(f"Gagal memuat daftar produk untuk StockMovementSummaryDialog: {e}")
            prods = []
        dlg = StockMovementSummaryDialog(self, products=prods)
        center_window(dlg, 1240, 760, self)

    def _run_inventory_recalculation(self):
        if not self._guard(["inventory_recalculation"], "Role akun Anda tidak memiliki hak akses ke Rekalkulasi & Sinkronisasi Saldo Persediaan!"):
            return
        from desktop.views.recalculation_dialog import InventoryRecalculationDialog
        store_id = client_config.get("store_id", 1)
        InventoryRecalculationDialog(self, store_id=store_id)

    def _open_backup_restore_dialog(self):
        if not self._guard(["settings_db"], "Role akun Anda tidak memiliki hak akses ke Backup & Restore Database!"):
            return
        from desktop.views.backup_restore_dialog import BackupRestoreDialog
        BackupRestoreDialog(self, main_app=self)

FONT_NAME = "Segoe UI"
