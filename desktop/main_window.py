import tkinter as tk
from tkinter import ttk, messagebox
import time
from datetime import datetime

from desktop.styles import (
    apply_ttk_theme, switch_theme, set_window_icon, FONT_NAME,
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, BG_STATUS_BAR,
    COLOR_STORE_TITLE, COLOR_STORE_ADDR, COLOR_STORE_PHONE,
    TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL
)
from desktop.locale_id import get_now_wib, format_date_id, format_datetime_id, format_rupiah
from desktop.config import client_config, save_client_config
from desktop.api_client import api_client, run_in_background, start_ui_pump
from desktop.views.login_dialog import LoginDialog
from desktop.views.activation_dialog import ActivationDialog, check_license_status, DEVELOPER_PHONE
from desktop.views.database_config_dialog import DatabaseConfigDialog
from desktop.views.rbac_dialog import RBACDialog
from desktop.views.store_profile_dialog import StoreProfileDialog
from desktop.views.receipt_template_dialog import ReceiptTemplateDialog
from desktop.views.station_config_dialog import StationConfigDialog
from desktop.views.telegram_config_dialog import TelegramConfigDialog
from desktop.views.dashboard_view import DashboardView
from desktop.views.pos_view import POSView
from desktop.views.inventory_view import InventoryView
from desktop.views.master_product_view import MasterProductView
from desktop.views.master_supplier_view import MasterSupplierView
from desktop.views.master_unit_view import MasterUnitView
from desktop.views.master_category_view import MasterCategoryView
from desktop.views.master_rack_view import MasterRackView
from desktop.views.master_promo_view import MasterPromoView
from desktop.views.pricetag_view import PriceTagView
from desktop.views.shift_view import ShiftView
from desktop.views.eod_view import EODView
from desktop.views.procurement_view import ProcurementView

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
        self._build_statusbar()
        self._bind_global_shortcuts()

        # Start live digital clock (Asia/Jakarta / WIB)
        self._update_clock()

        # Load dynamic store profile from database
        self._load_stores()

        # Cek Lisensi & Modal Login on Launch
        self.after(200, self._check_auth)

    def _ensure_maximized(self):
        try:
            self.state("zoomed")
        except Exception:
            pass

    # =========================================================================
    # 1. TOP MENU BAR / TOOLBAR (Aplikasi | Pengaturan | Master Data | Pembelian | Penjualan | Transaksi Lain-lain | Laporan-laporan | About)
    # =========================================================================
    def _build_menu_bar(self):
        menubar = tk.Menu(self, bg="#ffffff", fg="#000000", activebackground=BG_SIDEBAR_TEAL, activeforeground="#ffffff")

        # 1. Aplikasi
        menu_app = tk.Menu(menubar, tearoff=0)
        menu_app.add_command(label="🏠 Halaman Utama / Dashboard", command=lambda: self.switch_to_tab("dashboard"))
        menu_app.add_command(label="🔑 Ganti Kasir / Logout Sesi", command=self._do_logout)
        menu_app.add_command(label="🔐 Aktivasi Aplikasi", command=self._open_activation_dialog)
        menu_app.add_separator()
        menu_app.add_command(label="❌ Keluar Aplikasi", command=self._do_exit_app)
        menubar.add_cascade(label="Aplikasi", menu=menu_app)

        # 2. Pengaturan (Sesuai Referensi EMS SOFT: Database | Hak Akses | Profil Toko | Tampilan Nota)
        menu_setting = tk.Menu(menubar, tearoff=0)
        menu_setting.add_command(label="Database", command=self._open_database_config_dialog)
        menu_setting.add_command(label="Hak Akses", command=self._open_rbac_dialog)
        menu_setting.add_command(label="Profil Toko", command=self._open_store_profile_dialog)
        menu_setting.add_command(label="Tampilan Nota", command=self._open_receipt_template_dialog)
        menu_setting.add_separator()

        # Submenu Pilihan Tema ttkbootstrap
        menu_theme = tk.Menu(menu_setting, tearoff=0)
        menu_theme.add_command(label="🌟 Flatly (Modern Clean Light - Default)", command=lambda: self._change_theme("flatly"))
        menu_theme.add_command(label="🌙 Darkly (Sleek Dark Mode)", command=lambda: self._change_theme("darkly"))
        menu_theme.add_command(label="📖 Litera (Clean Typography Light)", command=lambda: self._change_theme("litera"))
        menu_setting.add_cascade(label="🎨 Tema Tampilan (ttkbootstrap)", menu=menu_theme)

        menu_setting.add_command(label="🖥️ Konfigurasi Station POS", command=self._open_station_config_dialog)
        menu_setting.add_command(label="Setting API Telegram", command=self._open_telegram_config_dialog)
        menu_setting.add_separator()
        menu_setting.add_command(label="🔧 Rekalkulasi & Sinkronisasi Saldo Persediaan", command=self._run_inventory_recalculation)
        menubar.add_cascade(label="Pengaturan", menu=menu_setting)

        # 3. Operasional
        menu_ops = tk.Menu(menubar, tearoff=0)
        menu_ops.add_command(label="🏷️ Cetak Price Tag (Label Rak)", command=lambda: self.switch_to_tab("pricetag"))
        menu_ops.add_command(label="📝 Koreksi Stok (Stock Opname Fisik)", command=lambda: self.switch_to_tab("inventory"))
        menu_ops.add_command(label="📑 Laporan Hasil Stock Opname (KKSO)", command=self._open_kkso_report_dialog)
        menu_ops.add_command(label="📋 Kartu Stok Persediaan Barang", command=self._open_stock_card_dialog)
        menu_ops.add_command(label="📊 Laporan Rekapitulasi Mutasi Stok", command=self._open_movement_summary_dialog)
        menu_ops.add_separator()
        menu_ops.add_command(label="⏱️ Sesi Shift Kasir (Buka/Tutup & X-Report)", command=lambda: self._open_period_closing_tab("shift"))
        menu_ops.add_command(label="📊 Tutup Hari / End of Day (Z-Report)", command=lambda: self._open_period_closing_tab("eod"))
        menu_ops.add_command(label="🗓️ Tutup Bulan / Month End (EOM Report)", command=lambda: self._open_period_closing_tab("eom"))
        menubar.add_cascade(label="Operasional", menu=menu_ops)

        # 4. Master Data
        menu_master = tk.Menu(menubar, tearoff=0)
        menu_master.add_command(label="📦 Master Data Produk", command=lambda: self.switch_to_tab("master_products"))
        menu_master.add_command(label="🏢 Master Data Supplier", command=lambda: self.switch_to_tab("master_suppliers"))
        menu_master.add_command(label="⚖️ Master Data Satuan", command=lambda: self.switch_to_tab("master_units"))
        menu_master.add_command(label="🗂️ Master Data Kategori", command=lambda: self.switch_to_tab("master_categories"))
        menu_master.add_command(label="🗄️ Master Data Rak Display & Gudang", command=lambda: self.switch_to_tab("master_racks"))
        menu_master.add_command(label="🎁 Master Data Promosi & Diskon", command=lambda: self.switch_to_tab("master_promos"))
        menubar.add_cascade(label="Master Data", menu=menu_master)

        # 5. Pembelian & Pengadaan (Supply Chain)
        menu_buy = tk.Menu(menubar, tearoff=0)
        menu_buy.add_command(label="🏢 Master Data Supplier & Pemasok", command=lambda: self.switch_to_tab("master_suppliers"))
        menu_buy.add_separator()
        menu_buy.add_command(label="📋 1. Pengajuan Permintaan Pembelian (PR)", command=lambda: self._open_procurement_tab(0))
        menu_buy.add_command(label="📑 2. Purchase Order (PO Supplier Resmi)", command=lambda: self._open_procurement_tab(1))
        menu_buy.add_command(label="🚚 3. Penerimaan Barang Supplier (BPB / LPB)", command=lambda: self._open_procurement_tab(2))
        menu_buy.add_command(label="↩️ 4. Retur Pembelian ke Supplier", command=lambda: self._open_procurement_tab(3))
        menu_buy.add_separator()
        menu_buy.add_command(label="📊 Monitoring Stok & Mutasi Toko", command=lambda: self.switch_to_tab("inventory"))
        menubar.add_cascade(label="Pembelian", menu=menu_buy)

        # 6. Penjualan
        menu_pos = tk.Menu(menubar, tearoff=0)
        menu_pos.add_command(label="🛒 Layar Transaksi Kasir POS [F1]", command=lambda: self.switch_to_tab("pos"))
        menu_pos.add_command(label="🔄 Retur Penjualan Kasir", command=lambda: self.switch_to_tab("pos"))
        menu_pos.add_separator()
        menu_pos.add_command(label="🧾 Riwayat Penjualan & Cetak Ulang Struk", command=lambda: self.switch_to_tab("dashboard"))
        menubar.add_cascade(label="Penjualan", menu=menu_pos)

        # 7. Pusat Tutup Periode & Tutup Buku (Shift -> EOD -> EOM)
        menu_period = tk.Menu(menubar, tearoff=0)
        menu_period.add_command(label="⏱️ 1. Tutup Shift Kasir (X-Report)", command=lambda: self._open_period_closing_tab("shift"))
        menu_period.add_command(label="📊 2. Tutup Hari / End of Day (Z-Report)", command=lambda: self._open_period_closing_tab("eod"))
        menu_period.add_command(label="🗓️ 3. Tutup Bulan / Month End (EOM Report)", command=lambda: self._open_period_closing_tab("eom"))
        menu_period.add_separator()
        menu_period.add_command(label="📑 4. Arsip Laporan & Riwayat Tutup Periode", command=lambda: self._open_period_closing_tab("archive"))
        menubar.add_cascade(label="Tutup Periode", menu=menu_period)

        # 8. Transaksi Lain-lain
        menu_trx_lain = tk.Menu(menubar, tearoff=0)
        menu_trx_lain.add_command(label="⏱️ Buka Sesi Shift Kasir (Open Shift)", command=lambda: self._open_shift_modal())
        menu_trx_lain.add_command(label="💰 Arus Kas Kasir (Cash Drop / Paid Out)", command=lambda: self._open_cash_movement_modal())
        menu_trx_lain.add_command(label="⏱️ Tutup Sesi Shift & X-Report", command=lambda: self._open_close_shift_modal())
        menu_trx_lain.add_separator()
        menu_trx_lain.add_command(label="📝 Koreksi Stok (Stock Opname Fisik)", command=lambda: self.switch_to_tab("inventory"))
        menu_trx_lain.add_command(label="📑 Laporan Hasil Stock Opname (KKSO)", command=self._open_kkso_report_dialog)
        menu_trx_lain.add_command(label="📋 Kartu Stok Persediaan Barang", command=self._open_stock_card_dialog)
        menu_trx_lain.add_command(label="📊 Laporan Rekapitulasi Mutasi Stok", command=self._open_movement_summary_dialog)
        menu_trx_lain.add_separator()
        menu_trx_lain.add_command(label="📊 Tutup Hari / End of Day (Z-Report)", command=lambda: self._open_period_closing_tab("eod"))
        menu_trx_lain.add_command(label="🗓️ Tutup Bulan / Month End (EOM Report)", command=lambda: self._open_period_closing_tab("eom"))
        menubar.add_cascade(label="Transaksi Lain-lain", menu=menu_trx_lain)

        # 9. Laporan-laporan
        menu_reports = tk.Menu(menubar, tearoff=0)
        menu_reports.add_command(label="📊 Laporan Omset & Penjualan Harian", command=lambda: self.switch_to_tab("dashboard"))
        menu_reports.add_command(label="📦 Laporan Saldo & Mutasi Stok Barang", command=lambda: self.switch_to_tab("inventory"))
        menu_reports.add_command(label="📋 Kartu Stok Persediaan Barang", command=self._open_stock_card_dialog)
        menu_reports.add_command(label="📊 Laporan Rekapitulasi Mutasi Stok", command=self._open_movement_summary_dialog)
        menu_reports.add_command(label="📑 Laporan Hasil Stock Opname (KKSO)", command=self._open_kkso_report_dialog)
        menu_reports.add_separator()
        menu_reports.add_command(label="⏱️ Laporan Sesi Shift Kasir (X-Report Log)", command=lambda: self._open_period_closing_tab("shift"))
        menu_reports.add_command(label="📑 Laporan Tutup Hari (Z-Report Log)", command=lambda: self._open_period_closing_tab("eod"))
        menu_reports.add_command(label="🗓️ Laporan Tutup Bulan (EOM Report Log)", command=lambda: self._open_period_closing_tab("eom"))
        menu_reports.add_command(label="📑 Arsip Laporan Periode Terpadu", command=lambda: self._open_period_closing_tab("archive"))
        menubar.add_cascade(label="Laporan-laporan", menu=menu_reports)

        # 10. About
        menu_about = tk.Menu(menubar, tearoff=0)
        menu_about.add_command(label="ℹ️ Tentang MyToko 2.0.4", command=self._show_about_dialog)
        menu_about.add_command(label="⌨️ Tombol Pintas Keyboard Kasir", command=self._show_shortcuts_dialog)
        menubar.add_cascade(label="About", menu=menu_about)

        self.config(menu=menubar)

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

        # Right Header: Store Selector & Badges (Shift & License)
        right_frame = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        right_frame.pack(side="right", fill="y", padx=10)

        store_box = tk.Frame(right_frame, bg=BG_HEADER_WHITE)
        store_box.pack(anchor="e", pady=(2, 2))

        tk.Label(store_box, text="Cabang Toko:", font=(FONT_NAME, 9, "bold"), fg=TEXT_DARK, bg=BG_HEADER_WHITE).pack(side="left", padx=(0, 6))
        self.cb_store = ttk.Combobox(store_box, state="readonly", width=28)
        self.cb_store.pack(side="left", ipady=2)
        self.cb_store.bind("<<ComboboxSelected>>", self._on_store_change)

        badges_box = tk.Frame(right_frame, bg=BG_HEADER_WHITE)
        badges_box.pack(anchor="e", pady=(3, 0))

        self.lbl_license_badge = tk.Label(
            badges_box, text="🟡 Cek Lisensi...", font=(FONT_NAME, 9, "bold"),
            fg="#b45309", bg="#fef3c7", padx=8, pady=3, relief="solid", bd=1
        )
        self.lbl_license_badge.pack(side="left", padx=(0, 6))

        self.lbl_shift_badge = tk.Label(
            badges_box, text="🟠 Shift Ditutup", font=(FONT_NAME, 9, "bold"),
            fg="#9a3412", bg="#ffedd5", padx=8, pady=3, relief="solid", bd=1
        )
        self.lbl_shift_badge.pack(side="left")

    # =========================================================================
    # 3. BODY LAYOUT: SIDEBAR (KIRI) & MAIN CANVAS (TENGAH / FULL)
    # =========================================================================
    def _build_app_body(self):
        self.body_frame = tk.Frame(self, bg=BG_MAIN_CANVAS)
        self.body_frame.pack(fill="both", expand=True)

        # --- LEFT SIDEBAR (TEAL LEBAR 225PX) ---
        self.sidebar = tk.Frame(self.body_frame, bg=BG_SIDEBAR_TEAL, width=225)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # Menu Buttons Container
        self.btn_container = tk.Frame(self.sidebar, bg=BG_SIDEBAR_TEAL)
        self.btn_container.pack(fill="x", padx=8, pady=8)

        self.nav_buttons = {}
        nav_items = [
            ("login", "👤", "LOGIN", self._toggle_login_action),
            ("pos", "🛒", "PENJUALAN", lambda: self.switch_to_tab("pos")),
            ("retur_sales", "➡️", "RETUR PENJUALAN", lambda: self.switch_to_tab("pos")),
            ("pembelian", "🚚", "PEMBELIAN", lambda: self._open_procurement_tab(2)),
            ("retur_buy", "⬅️", "RETUR PEMBELIAN", lambda: self._open_procurement_tab(3)),
            ("koreksi", "📝", "KOREKSI STOK", lambda: self.switch_to_tab("inventory")),
            ("shift", "⏱️", "SESI SHIFT", lambda: self.switch_to_tab("shift")),
            ("eod", "📊", "TUTUP HARI", lambda: self.switch_to_tab("eod")),
            ("keluar", "❌", "KELUAR", self._do_exit_app)
        ]

        for key, icon, title, cmd in nav_items:
            # Elegant Row Card with Fixed Height
            btn_frame = tk.Frame(self.btn_container, bg=BG_SIDEBAR_TEAL, height=44, cursor="hand2")
            btn_frame.pack(fill="x", pady=2)
            btn_frame.pack_propagate(False)

            # Circular Icon Pill Badge
            icon_canvas = tk.Canvas(btn_frame, width=34, height=34, bg=BG_SIDEBAR_TEAL, highlightthickness=0, cursor="hand2")
            icon_canvas.pack(side="left", padx=(6, 8), pady=5)
            icon_canvas.create_oval(2, 2, 32, 32, fill="#ffffff", outline="#004d4d", width=1)
            icon_canvas.create_text(17, 17, text=icon, font=(FONT_NAME, 13, "bold"), fill=BG_SIDEBAR_TEAL)

            # Symmetrical Bold Text Label
            lbl_txt = tk.Label(
                btn_frame, text=title, font=(FONT_NAME, 9, "bold"),
                bg=BG_SIDEBAR_TEAL, fg="#ffffff", anchor="w", cursor="hand2"
            )
            lbl_txt.pack(side="left", fill="both", expand=True, padx=(0, 6))

            # Bind hover and click events
            for w in (btn_frame, icon_canvas, lbl_txt):
                w.bind("<Button-1>", lambda e, c=cmd: c())
                w.bind("<Enter>", lambda e, f=btn_frame, c_cv=icon_canvas, t=lbl_txt: self._on_btn_hover(f, c_cv, t, True))
                w.bind("<Leave>", lambda e, f=btn_frame, c_cv=icon_canvas, t=lbl_txt: self._on_btn_hover(f, c_cv, t, False))

            self.nav_buttons[key] = (btn_frame, icon_canvas, lbl_txt)

        # Bottom of Sidebar: Live Date & Large Digital Clock
        clock_box = tk.Frame(self.sidebar, bg=BG_SIDEBAR_TEAL)
        clock_box.pack(side="bottom", fill="x", padx=12, pady=(0, 12))

        self.lbl_clock_date = tk.Label(
            clock_box, text=datetime.now().strftime("%d-%m-%Y"),
            font=(FONT_NAME, 11, "bold"), fg="#000000", bg=BG_SIDEBAR_TEAL
        )
        self.lbl_clock_date.pack(anchor="w")

        self.lbl_clock_time = tk.Label(
            clock_box, text=datetime.now().strftime("%H:%M:%S"),
            font=(FONT_NAME, 16, "bold"), fg="#000000", bg=BG_SIDEBAR_TEAL
        )
        self.lbl_clock_time.pack(anchor="w", pady=(2, 0))

        # --- CENTER / MAIN CONTENT CANVAS (LIGHT MINT) ---
        self.content_container = tk.Frame(self.body_frame, bg=BG_MAIN_CANVAS)
        self.content_container.pack(side="right", fill="both", expand=True)

        # Content Topbar (Navigation bar when view is open)
        self.content_topbar = tk.Frame(self.content_container, bg="#aee6e0", height=38)
        self.content_topbar.pack(fill="x", side="top")

        self.btn_back_home = tk.Button(
            self.content_topbar, text="⬅️ Kembali ke Layar Utama", font=(FONT_NAME, 9, "bold"),
            bg=BG_SIDEBAR_TEAL, fg="#ffffff", relief="flat", cursor="hand2", command=self.close_active_view
        )
        self.btn_back_home.pack(side="left", padx=12, pady=5)

        self.lbl_current_view_title = tk.Label(
            self.content_topbar, text="SISTEM POS & INVENTORI", font=(FONT_NAME, 10, "bold"), fg=BG_SIDEBAR_ACTIVE, bg="#aee6e0"
        )
        self.lbl_current_view_title.pack(side="left", padx=5, pady=5)

        # View Stack Container
        self.view_stack = tk.Frame(self.content_container, bg=BG_MAIN_CANVAS)
        self.view_stack.pack(fill="both", expand=True)
        self.view_stack.grid_rowconfigure(0, weight=1)
        self.view_stack.grid_columnconfigure(0, weight=1)

        # Default Empty Mint Canvas Frame
        self.home_canvas = tk.Frame(self.view_stack, bg=BG_MAIN_CANVAS)
        self.home_canvas.grid(row=0, column=0, sticky="nsew")

        # Initialize Sub-Views
        self.views = {
            "dashboard": DashboardView(self.view_stack, self),
            "pos": POSView(self.view_stack, self),
            "inventory": InventoryView(self.view_stack, self),
            "master_products": MasterProductView(self.view_stack, self),
            "master_suppliers": MasterSupplierView(self.view_stack, self),
            "master_units": MasterUnitView(self.view_stack, self),
            "master_categories": MasterCategoryView(self.view_stack, self),
            "master_racks": MasterRackView(self.view_stack, self),
            "master_promos": MasterPromoView(self.view_stack, self),
            "procurement": ProcurementView(self.view_stack, self),
            "pricetag": PriceTagView(self.view_stack, self),
            "shift": ShiftView(self.view_stack, self),
            "eod": EODView(self.view_stack, self)
        }
        self.views["master_data"] = self.views["master_products"]

        for view in self.views.values():
            view.grid(row=0, column=0, sticky="nsew")

        # Start with clean home canvas
        self.close_active_view()

    # =========================================================================
    # 4. STATUS BAR (FOOTER: USER : <NONE>)
    # =========================================================================
    def _build_statusbar(self):
        self.statusbar = tk.Frame(self, bg=BG_STATUS_BAR, padx=15, pady=4, relief="flat")
        self.statusbar.pack(fill="x", side="bottom")

        self.lbl_status_user = tk.Label(
            self.statusbar, text="USER : <NONE>",
            font=(FONT_NAME, 10, "bold"), fg="#000000", bg=BG_STATUS_BAR
        )
        self.lbl_status_user.pack(side="left")

        self.lbl_status_station = tk.Label(
            self.statusbar, text=f"Station: {client_config.get('station_id', 'POS-01')} | Server: Online",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_STATUS_BAR
        )
        self.lbl_status_station.pack(side="right")

    # =========================================================================
    # 5. LIVE CLOCK & HOVER HANDLERS (INDONESIA ASIA/JAKARTA WIB)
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

    def _on_btn_hover(self, frame, canvas, label, is_hover):
        bg_col = BG_SIDEBAR_HOVER if is_hover else BG_SIDEBAR_TEAL
        frame.configure(bg=bg_col)
        canvas.configure(bg=bg_col)
        label.configure(bg=bg_col)

    # =========================================================================
    # 6. VIEW NAVIGATION & ACTIONS
    # =========================================================================
    def _open_procurement_tab(self, sub_tab_idx=0):
        self.switch_to_tab("procurement")
        proc_view = self.views.get("procurement")
        if proc_view and hasattr(proc_view, "notebook"):
            if 0 <= sub_tab_idx < len(proc_view.notebook.tabs()):
                try:
                    proc_view.notebook.select(sub_tab_idx)
                except Exception:
                    pass

    def switch_to_tab(self, tab_name):
        if tab_name not in self.views:
            return

        self.active_view_key = tab_name
        view = self.views[tab_name]
        view.tkraise()

        self.content_topbar.pack(fill="x", side="top", before=self.view_stack)

        titles = {
            "dashboard": "🏠 HALAMAN UTAMA / DASHBOARD OPERASIONAL",
            "pos": "🛒 TERMINAL KASIR PENJUALAN (POS)",
            "inventory": "📦 MANAJEMEN INVENTORI & STOK OPNAME TOKO",
            "master_products": "📦 MASTER DATA PRODUK",
            "master_suppliers": "🏢 MASTER DATA SUPPLIER & PEMASOK",
            "master_units": "⚖️ MASTER DATA SATUAN PRODUK",
            "master_categories": "🗂️ MASTER DATA KATEGORI PRODUK",
            "master_racks": "🗄️ MASTER DATA RAK DISPLAY & GUDANG",
            "master_promos": "🎁 MASTER DATA PROMOSI & DISKON",
            "master_data": "📦 MASTER DATA PRODUK",
            "procurement": "🚚 PENGADAAN & SIKLUS PEMBELIAN BARANG (SUPPLY CHAIN)",
            "pricetag": "🏷️ ANTREAN LABEL HARGA",
            "shift": "⏱️ MANAJEMEN SESI SHIFT KASIR",
            "eod": "📊 TUTUP HARI (Z-REPORT)"
        }
        self.lbl_current_view_title.configure(text=titles.get(tab_name, "TOKOKU SYSTEM"))

        # Tombol kembali hanya ditampilkan di sub-menu (bukan di dashboard)
        if tab_name == "dashboard":
            self.btn_back_home.pack_forget()
        else:
            self.btn_back_home.pack(side="left", padx=12, pady=5)

        # Trigger async data loader (Only loads what is opened!)
        if tab_name == "dashboard":
            self.views["dashboard"].load_data()
        elif tab_name == "pos":
            self.views["pos"].load_catalog()
            self.views["pos"].focus_scanner()
        elif tab_name == "inventory":
            self.views["inventory"].load_data()
        elif tab_name in ("master_products", "master_data"):
            self.views["master_products"].load_data()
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
        elif tab_name == "procurement":
            self.views["procurement"].load_all_data()
        elif tab_name == "pricetag":
            self.views["pricetag"].load_data()
        elif tab_name == "shift":
            self.views["shift"].refresh_shift_ui()
        elif tab_name == "eod":
            self.views["eod"].load_data()

    def close_active_view(self):
        if self.current_user:
            self.switch_to_tab("dashboard")
        else:
            self.active_view_key = None
            self.home_canvas.tkraise()
            self.content_topbar.pack_forget()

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
        messagebox.showinfo(
            "Tentang Aplikasi",
            "TOKOKU Retail POS & Inventory System\n"
            "Versi 2.0.4\n\n"
            "Sistem Kasir Ritel Enterprise Multi-Station & Multi-Store.",
            parent=self
        )

    # =========================================================================
    # 7. SHORTCUTS & AUTHENTICATION
    # =========================================================================
    def _bind_global_shortcuts(self):
        self.bind("<F1>", lambda e: self.switch_to_tab("pos"))
        self.bind("<F2>", lambda e: self._shortcut_scanner())
        self.bind("<F4>", lambda e: self._shortcut_pay())
        self.bind("<F8>", lambda e: self._shortcut_pay_qris())
        self.bind("<Escape>", lambda e: self.close_active_view() if self.active_view_key else None)

    def _shortcut_scanner(self):
        self.switch_to_tab("pos")
        self.views["pos"].focus_scanner()

    def _shortcut_pay(self):
        if self.active_view_key == "pos":
            self.views["pos"].open_checkout()

    def _shortcut_pay_qris(self):
        if self.active_view_key == "pos" and self.views["pos"].cart:
            self.views["pos"].open_checkout()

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
        self._update_statusbar_user()

        # Update login button text to LOGOUT
        if "login" in self.nav_buttons:
            self.nav_buttons["login"][2].configure(text="LOGOUT")

        self._load_stores()
        self.refresh_active_shift()

        # Langsung tampilkan Dashboard di Main Content Tengah!
        self.switch_to_tab("dashboard")

    def _toggle_login_action(self):
        if self.current_user:
            self._do_logout()
        else:
            self._open_login_modal()

    def _do_logout(self):
        self.current_user = None
        api_client.set_token(None, None)
        self._update_statusbar_user()
        if "login" in self.nav_buttons:
            self.nav_buttons["login"][2].configure(text="LOGIN")
        self.close_active_view()
        self._check_auth()

    def _update_statusbar_user(self):
        if self.current_user:
            u_name = self.current_user.get("username", "USER").upper()
            u_role = self.current_user.get("role", "STAFF").upper()
            shift_txt = self.active_shift["shift_number"] if self.active_shift else "<NONE>"
            self.lbl_status_user.configure(text=f"USER : {u_name} [{u_role}] / SHIFT : {shift_txt}")
        else:
            self.lbl_status_user.configure(text="USER : <NONE> / SHIFT : <NONE>")

    def _open_activation_dialog(self, is_mandatory=False):
        def _on_activated(serial):
            lic = check_license_status()
            self._update_license_badge(lic)
            if not self.current_user:
                self._open_login_modal()

        ActivationDialog(self, is_mandatory=is_mandatory, on_success_callback=_on_activated)

    def _open_database_config_dialog(self):
        DatabaseConfigDialog(self)

    def _open_rbac_dialog(self):
        RBACDialog(self)

    def _open_store_profile_dialog(self):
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
        ReceiptTemplateDialog(self)

    def _open_station_config_dialog(self):
        def _on_station_saved(saved_data):
            if hasattr(self, "lbl_status_station"):
                st_id = client_config.get("station_id", "POS-01")
                self.lbl_status_station.configure(text=f"Station: {st_id} | Server: Online")

        StationConfigDialog(self, on_saved=_on_station_saved)

    def _open_telegram_config_dialog(self):
        TelegramConfigDialog(self)

    def _open_shift_modal(self):
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_start_shift_dialog"):
            self.after(200, self.views["shift"]._open_start_shift_dialog)

    def _open_cash_movement_modal(self):
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_cash_movement_dialog"):
            self.after(200, self.views["shift"]._open_cash_movement_dialog)

    def _open_close_shift_modal(self):
        self.switch_to_tab("shift")
        if hasattr(self.views["shift"], "_open_close_shift_dialog"):
            self.after(200, self.views["shift"]._open_close_shift_dialog)

    def _show_shortcuts_dialog(self):
        txt = (
            "⌨️ DAFTAR TOMBOL PINTAS KEYBOARD KASIR:\n\n"
            "• F1  : Buka Layar Kasir Penjualan (POS)\n"
            "• F2  : Fokus ke Scanner Barcode\n"
            "• F4  : Pembayaran Tunai (Cash)\n"
            "• F8  : Pembayaran QRIS\n"
            "• F9  : Pembayaran Kartu Debit / EDC\n"
            "• F12 : Selesaikan Transaksi Pembayaran\n"
            "• Del : Hapus Item Terpilih di Keranjang\n"
            "• Esc : Kembali ke Layar Utama / Tutup Dialog\n"
        )
        messagebox.showinfo("Tombol Pintas Kasir", txt, parent=self)

    def _load_stores(self):
        def _fetch():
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
                client_config["store_name"] = selected_store["name"]

                # SET HEADER SECARA DINAMIS DARI DATABASE MYSQL!
                self.lbl_store_title.configure(text=f"{selected_store['name'].upper()}")
                if selected_store.get("address"):
                    self.lbl_store_addr.configure(text=selected_store["address"].upper())
                if selected_store.get("phone"):
                    self.lbl_store_phone.configure(text=selected_store["phone"])

        run_in_background(_fetch, on_done=_update_ui, root=self)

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
        self.switch_to_tab("eod")
        if "eod" in self.views and hasattr(self.views["eod"], "switch_closing_tab"):
            self.views["eod"].switch_closing_tab(sub_tab)

    def _open_kkso_report_dialog(self):
        from desktop.views.inventory_view import KKSOReportDialog, center_window
        dlg = KKSOReportDialog(self)
        center_window(dlg, 1140, 720, self)

    def _open_stock_card_dialog(self):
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
        from desktop.views.recalculation_dialog import InventoryRecalculationDialog
        store_id = client_config.get("store_id", 1)
        InventoryRecalculationDialog(self, store_id=store_id)

FONT_NAME = "Segoe UI"
