import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
import time
from desktop.logger import get_logger

logger = get_logger("tokoku.gui.dashboard")

from desktop.styles import (
    BG_CARD_PRIMARY,
    BG_HOVER_CARD,
    BG_HOVER_PRIMARY,
    BG_MAIN,
    BG_MAIN_CANVAS,
    BG_SIDEBAR_ACTIVE,
    BG_SIDEBAR_TEAL,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BORDER_CARD_PRIMARY,
    BORDER_DEFAULT,
    CHART_PALETTE,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_GREEN_ACCENT,
    COLOR_GREEN_HOVER,
    COLOR_INDIGO_ACCENT,
    COLOR_ORANGE,
    COLOR_PRIMARY,
    COLOR_PURPLE_ACCENT,
    COLOR_RED_DARK,
    COLOR_SKY,
    COLOR_SKY_DARK,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_NAME,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    setup_treeview_zebra_striping,
    get_zebra_tag,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_16,
    SP_2,
    SP_20,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import create_btn_secondary, UIButton

class DashboardView(tk.Frame):
    """
    Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting
    Full reporting cards, compact linear hourly sales trend chart, category distributions,
    dan tabel transaksi terakhir (khusus kasir) strictly per current date.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN_CANVAS)
        self.main_app = main_app
        self.cards = {}
        self.hourly_data = []
        self.chart_points = []
        self.current_period = "today"
        self.period_buttons = {}
        self._rendered_is_manager = None

        self._resize_job = None
        self._last_canvas_width = None
        self._scroll_job = None

        self._build_ui()

    def _is_manager(self) -> bool:
        """Level manajerial mengikuti flag is_manager pada tabel roles (dikirim saat login)."""
        if not self.main_app or not getattr(self.main_app, "current_user", None):
            return True
        return bool(self.main_app.current_user.get("is_manager"))

    def _build_ui(self):
        # Outer Scrollable Canvas Container (Debounced & Zero-Freeze Resizing)
        self.canvas_bg = tk.Canvas(self, bg=BG_MAIN_CANVAS, highlightthickness=0)
        self.v_scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas_bg.yview)
        self.scroll_content = tk.Frame(self.canvas_bg, bg=BG_MAIN_CANVAS, padx=SP_16, pady=SP_10)

        self.canvas_win = self.canvas_bg.create_window((0, 0), window=self.scroll_content, anchor="nw")

        self.canvas_bg.bind("<Configure>", self._on_canvas_resize)
        self.scroll_content.bind("<Configure>", self._on_scroll_content_configure)
        self.canvas_bg.configure(yscrollcommand=self.v_scrollbar.set)

        self.canvas_bg.pack(side="left", fill="both", expand=True)
        self.v_scrollbar.pack(side="right", fill="y")

        # Smooth MouseWheel scrolling
        self.bind_all("<MouseWheel>", self._on_mousewheel, add="+")

        self._render_dashboard_content()

    def _render_dashboard_content(self):
        for child in self.scroll_content.winfo_children():
            child.destroy()

        self.cards.clear()
        self._rendered_is_manager = self._is_manager()

        # --- 1. QUICK ACTION LAUNCHER CARDS (COMPACT ROW) ---
        self._build_quick_actions(self.scroll_content)

        # --- 2. COMPACT KPI METRICS (ROLE-BASED SEPARATION) ---
        self._build_kpi_metrics(self.scroll_content)

        # --- 3. CHARTS / KEYBOARD SHORTCUT GUIDE ---
        self._build_charts_section(self.scroll_content)

        # --- 4. OPERATIONAL REPORTING TABLES ---
        self._build_reporting_tables(self.scroll_content)

    def _on_canvas_resize(self, event):
        """Sesuaikan lebar kanvas secara instan saat dibuka, dan debounce saat drag resize."""
        if getattr(self, "_last_canvas_width", None) == event.width:
            return
        is_first = getattr(self, "_last_canvas_width", None) is None
        self._last_canvas_width = event.width
        if is_first:
            self._apply_canvas_width(event.width)
            return
        if getattr(self, "_resize_job", None) is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(25, lambda w=event.width: self._apply_canvas_width(w))

    def _apply_canvas_width(self, w):
        self._resize_job = None
        if self.winfo_exists() and hasattr(self, "canvas_bg") and self.canvas_bg.winfo_exists():
            self.canvas_bg.itemconfig(self.canvas_win, width=w)
            h = max(self.scroll_content.winfo_reqheight(), self.canvas_bg.winfo_height())
            self.canvas_bg.configure(scrollregion=(0, 0, w, h))

    def _on_scroll_content_configure(self, event):
        """Hitung scrollregion berbasis reqheight langsung tanpa query bbox(all) yang berat."""
        if getattr(self, "_scroll_job", None) is not None:
            self.after_cancel(self._scroll_job)

        def _do_update_sr():
            self._scroll_job = None
            if self.winfo_exists() and hasattr(self, "canvas_bg") and self.canvas_bg.winfo_exists():
                w = self.canvas_bg.winfo_width()
                h = max(self.scroll_content.winfo_reqheight(), self.canvas_bg.winfo_height())
                self.canvas_bg.configure(scrollregion=(0, 0, w, h))

        self._scroll_job = self.after_idle(_do_update_sr)

    def _on_mousewheel(self, event):
        if self.winfo_exists() and hasattr(self, "canvas_bg") and self.canvas_bg.winfo_exists():
            # Scroll hanya jika kursor mouse berada di dalam area Dashboard
            try:
                x, y = self.winfo_pointerxy()
                widget = self.winfo_containing(x, y)
                if widget and (widget == self or str(widget).startswith(str(self))):
                    self.canvas_bg.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

    def destroy(self):
        if getattr(self, "_resize_job", None) is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        if getattr(self, "_scroll_job", None) is not None:
            try:
                self.after_cancel(self._scroll_job)
            except Exception:
                pass
        super().destroy()

    def _build_quick_actions(self, parent):
        is_mgr = self._is_manager()
        action_container = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        action_container.pack(fill="x", pady=(SP_0, SP_6))

        title_text = "PINTASAN CEPAT EKSEKUTIF & MANAJEMEN" if is_mgr else "PINTASAN CEPAT OPERASIONAL KASIR"
        tk.Label(
            action_container, text=title_text,
            font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_MAIN_CANVAS
        ).pack(anchor="w", pady=(SP_0, SP_4))

        grid = tk.Frame(action_container, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x")

        # Menu Pintasan - Sesuai peran pengguna & hak akses RBAC
        if is_mgr:
            all_actions = [
                {
                    "key": "report_sales",
                    "title": "LAPORAN PENJUALAN",
                    "icon": "📈",
                    "color": COLOR_PRIMARY,
                    "bg_card": BG_CARD_PRIMARY,
                    "border_color": BORDER_CARD_PRIMARY,
                    "is_primary": True,
                    "cmd": lambda: self.main_app.switch_to_tab("report_sales") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": "report_sales"
                },
                {
                    "key": "financial",
                    "title": "LABA RUGI & NERACA",
                    "icon": "📑",
                    "color": COLOR_GREEN_ACCENT,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("financial") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": "report_financial"
                },
                {
                    "key": "eod",
                    "title": "TUTUP HARIAN (EOD)",
                    "icon": "📊",
                    "color": COLOR_RED_DARK,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("eod") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": "eod_z_report"
                },
                {
                    "key": "inventory",
                    "title": "STOK OPNAME (KKSO)",
                    "icon": "📋",
                    "color": COLOR_PURPLE_ACCENT,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("inventory") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": ["inventory_opname_start", "inventory_stock_view"]
                },
                {
                    "key": "procurement",
                    "title": "PENERIMAAN BARANG",
                    "icon": "📥",
                    "color": COLOR_INDIGO_ACCENT,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app._open_procurement_tab(3) if hasattr(self.main_app, "_open_procurement_tab") else (self.main_app.switch_to_tab("procurement") if hasattr(self.main_app, "switch_to_tab") else None),
                    "perm": "procurement_gr_create"
                },
                {
                    "key": "accounting_ap",
                    "title": "BUKU UTANG (AP)",
                    "icon": "💳",
                    "color": COLOR_WARNING,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("accounting_ap") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": "accounting_ap"
                },
                {
                    "key": "accounting_ar",
                    "title": "BUKU PIUTANG (AR)",
                    "icon": "💰",
                    "color": COLOR_SKY,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("accounting_ar") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": "accounting_ar"
                },
                {
                    "key": "master_products",
                    "title": "MASTER PRODUK",
                    "icon": "📦",
                    "color": COLOR_SKY_DARK,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("master_products") if hasattr(self.main_app, "switch_to_tab") else None,
                    "perm": "master_products"
                },
            ]
        else:
            all_actions = [
                {
                    "key": "pos",
                    "title": "KASIR PENJUALAN [F1]",
                    "icon": "🛒",
                    "color": COLOR_PRIMARY,
                    "bg_card": BG_CARD_PRIMARY,
                    "border_color": BORDER_CARD_PRIMARY,
                    "is_primary": True,
                    "cmd": lambda: self.main_app.switch_to_tab("pos"),
                    "perm": "pos"
                },
                {
                    "key": "sales_return",
                    "title": "RETUR PENJUALAN [F4]",
                    "icon": "🔄",
                    "color": COLOR_ORANGE,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.open_pos_sales_return() if hasattr(self.main_app, "open_pos_sales_return") else None,
                    "perm": "pos_return"
                },
                {
                    "key": "shift",
                    "title": "BUKA / TUTUP SHIFT [F2]",
                    "icon": "⏱️",
                    "color": COLOR_GREEN_ACCENT,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("shift"),
                    "perm": ["shift_open", "shift_close", "shift_history"]
                },
                {
                    "key": "cash_movement",
                    "title": "KAS LACI (BKK/BKM)",
                    "icon": "💵",
                    "color": COLOR_AMBER,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app._open_cash_movement_modal() if hasattr(self.main_app, "_open_cash_movement_modal") else None,
                    "perm": "shift_cash_move"
                },
                {
                    "key": "master_customers",
                    "title": "PELANGGAN / MEMBER [F3]",
                    "icon": "👥",
                    "color": COLOR_SKY,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("master_customers"),
                    "perm": "master_customers"
                },
                {
                    "key": "master_products",
                    "title": "MASTER PRODUK",
                    "icon": "📦",
                    "color": COLOR_SKY_DARK,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("master_products"),
                    "perm": "master_products"
                },
                {
                    "key": "eod",
                    "title": "TUTUP HARIAN (EOD)",
                    "icon": "📊",
                    "color": COLOR_RED_DARK,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("eod"),
                    "perm": "eod_z_report"
                },
                {
                    "key": "procurement",
                    "title": "PEMBELIAN & PO",
                    "icon": "📥",
                    "color": COLOR_INDIGO_ACCENT,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app._open_procurement_tab(1) if hasattr(self.main_app, "_open_procurement_tab") else None,
                    "perm": ["procurement_po_create", "procurement_history"]
                },
                {
                    "key": "inventory",
                    "title": "STOK OPNAME (KKSO)",
                    "icon": "📋",
                    "color": COLOR_PURPLE_ACCENT,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("inventory"),
                    "perm": ["inventory_opname_start", "inventory_stock_view"]
                },
                {
                    "key": "master_promos",
                    "title": "PEMBUATAN PROMOSI",
                    "icon": "🏷️",
                    "color": COLOR_AMBER,
                    "bg_card": BG_SURFACE_CARD,
                    "border_color": BORDER_DEFAULT,
                    "cmd": lambda: self.main_app.switch_to_tab("master_promos"),
                    "perm": "master_promos"
                },
            ]

        # Saring aksi yang diizinkan untuk pengguna aktif
        actions = []
        for item in all_actions:
            perm = item.get("perm")
            if perm is None:
                actions.append(item)
            elif hasattr(self.main_app, "has_permission"):
                if self.main_app.has_permission(perm):
                    actions.append(item)
            else:
                actions.append(item)

        actions = actions[:8]

        cols_count = min(4, max(1, len(actions)))
        for i, item in enumerate(actions):
            r = i // cols_count
            c = i % cols_count
            self._create_quick_action_card(grid, item, r, c)

        for col in range(cols_count):
            grid.columnconfigure(col, weight=1)

    def _create_quick_action_card(self, parent, item, r, c):
        card_bg = item.get("bg_card", BG_SURFACE_CARD)
        border_col = item.get("border_color", BORDER_DEFAULT)
        accent_col = item.get("color", COLOR_PRIMARY)
        cmd = item.get("cmd")

        card = tk.Frame(
            parent, bg=card_bg, cursor="hand2",
            highlightbackground=border_col, highlightcolor=accent_col, highlightthickness=1,
            padx=SP_8, pady=SP_4
        )
        card.grid(row=r, column=c, padx=SP_2, pady=SP_2, sticky="nsew")

        content = tk.Frame(card, bg=card_bg, cursor="hand2")
        content.pack(fill="x", anchor="w")

        icon_lbl = tk.Label(
            content, text=item["icon"], font=("Segoe UI Emoji", 10),
            fg=accent_col, bg=card_bg, cursor="hand2"
        )
        icon_lbl.pack(side="left", padx=(0, SP_4))

        title_font = (FONT_NAME, 8, "bold")
        title_lbl = tk.Label(
            content, text=item["title"], font=title_font,
            fg=accent_col if item.get("is_primary") else TEXT_PRIMARY,
            bg=card_bg, anchor="w", cursor="hand2"
        )
        title_lbl.pack(side="left", fill="x", expand=True)

        hover_bg = BG_HOVER_PRIMARY if item.get("is_primary") else BG_HOVER_CARD
        def _on_enter(e):
            card.configure(bg=hover_bg, highlightbackground=accent_col)
            content.configure(bg=hover_bg)
            icon_lbl.configure(bg=hover_bg)
            title_lbl.configure(bg=hover_bg)

        def _on_leave(e):
            card.configure(bg=card_bg, highlightbackground=border_col)
            content.configure(bg=card_bg)
            icon_lbl.configure(bg=card_bg)
            title_lbl.configure(bg=card_bg)

        for w in (card, content, icon_lbl, title_lbl):
            w.bind("<Button-1>", lambda e, c=cmd: c() if c else None)
            w.bind("<Enter>", _on_enter)
            w.bind("<Leave>", _on_leave)

    def _build_kpi_metrics(self, parent):
        kpi_header = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        kpi_header.pack(fill="x", pady=(SP_0, SP_4))

        is_mgr = self._is_manager()
        kpi_title = "INDIKATOR KINERJA UTAMA (KPI) - HARI INI" if is_mgr else "RINGKASAN PENJUALAN & SHIFT SAYA - HARI INI"
        self.lbl_kpi_title = tk.Label(
            kpi_header, text=kpi_title,
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN_CANVAS
        )
        self.lbl_kpi_title.pack(side="left")

        # Period Selector Buttons (Khusus Manager / Supervisor) & Refresh Control
        self.period_buttons = {}
        controls_frame = tk.Frame(kpi_header, bg=BG_MAIN_CANVAS)
        controls_frame.pack(side="right")

        self.lbl_last_sync = tk.Label(
            controls_frame, text="",
            font=(FONT_NAME, 7), fg=TEXT_PLACEHOLDER, bg=BG_MAIN_CANVAS
        )
        self.lbl_last_sync.pack(side="left", padx=(0, SP_8))

        if is_mgr:
            for p_code, p_label in [("today", "Hari Ini"), ("week", "7 Hari"), ("month", "Bulan Ini")]:
                btn = UIButton(
                    controls_frame, text=p_label, variant="outline", size="sm",
                    command=lambda p=p_code: self._set_period(p)
                )
                btn.pack(side="left", padx=SP_2)
                self.period_buttons[p_code] = btn

            self._update_period_buttons()

        btn_refresh = UIButton(
            controls_frame, text="🔄 Segarkan [F5]", variant="outline", size="sm",
            command=lambda: self.load_data(force=True)
        )
        btn_refresh.pack(side="left", padx=(SP_4, 0))

        grid = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x", pady=(SP_0, SP_10))

        if is_mgr:
            # Baris 1: Kinerja Finansial Real-Time (Omset, Laba Bersih, Rasio Retur, Kas Laci Aktual)
            # Card 1: Omset Penjualan Bersih Toko + Indikator Pertumbuhan
            def _on_click_sales():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("report_sales"):
                    self.main_app.switch_to_tab("report_sales")

            c1 = self._create_metric_card(
                grid, "OMSET PENJUALAN", "today_sales", "Rp 0", COLOR_SUCCESS,
                sub_key="today_sales_sub", sub_default="0 Trx | Avg: Rp 0",
                growth_key="today_sales_growth",
                on_click=_on_click_sales
            )
            c1.grid(row=0, column=0, padx=SP_2, pady=SP_2, sticky="nsew")

            # Card 2: Laba Bersih & Margin Real-Time
            def _on_click_profit():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("report_financial"):
                    self.main_app.switch_to_tab("financial")

            c2 = self._create_metric_card(
                grid, "LABA BERSIH", "net_profit", "Rp 0", COLOR_GREEN_ACCENT,
                sub_key="net_profit_sub", sub_default="Margin: 0.0% | HPP: Rp 0",
                on_click=_on_click_profit
            )
            c2.grid(row=0, column=1, padx=SP_2, pady=SP_2, sticky="nsew")

            # Card 3: Retur Penjualan & Rasio Retur
            def _on_click_return():
                if hasattr(self.main_app, "open_pos_sales_return") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("pos_return"):
                    self.main_app.open_pos_sales_return()

            c3 = self._create_metric_card(
                grid, "RETUR PENJUALAN", "today_return", "Rp 0", COLOR_DANGER,
                sub_key="today_return_sub", sub_default="0 Kasus Retur | Rasio: 0.0%",
                on_click=_on_click_return
            )
            c3.grid(row=0, column=2, padx=SP_2, pady=SP_2, sticky="nsew")

            # Card 4: Posisi Kas Laci Aktual (Cash in Drawer: Modal + Masuk - Keluar)
            def _on_click_cash_drawer():
                if hasattr(self.main_app, "_open_cash_movement_modal") and (
                    not hasattr(self.main_app, "has_permission") or self.main_app.has_permission("shift_cash_move")
                ):
                    self.main_app._open_cash_movement_modal()
                elif hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("shift")

            c4 = self._create_metric_card(
                grid, "KAS LACI AKTUAL (FISIK)", "cash_in_drawer", "Rp 0", COLOR_AMBER,
                sub_key="cash_in_drawer_sub", sub_default="Modal: Rp 0 + Masuk: Rp 0 - Keluar: Rp 0",
                on_click=_on_click_cash_drawer
            )
            c4.grid(row=0, column=3, padx=SP_2, pady=SP_2, sticky="nsew")

            # Baris 2: Likuiditas, Persediaan & Operasional Toko
            # Card 5: Rincian Non-Tunai (Rekonsiliasi Bank: QRIS, EDC Debit, Kredit)
            def _on_click_non_cash():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission("report_sales"):
                    self.main_app.switch_to_tab("report_sales")

            c5 = self._create_metric_card(
                grid, "PEMBAYARAN NON-TUNAI", "pay_breakdown_title", "Rp 0", COLOR_BLUE,
                sub_key="pay_breakdown_sub", sub_default="QRIS: Rp 0 | EDC: Rp 0 | Bon: Rp 0",
                on_click=_on_click_non_cash
            )
            c5.grid(row=1, column=0, padx=SP_2, pady=SP_2, sticky="nsew")

            # Card 6: Status Persediaan & Peringatan Stok Kritis (Clickable)
            def _on_click_stock():
                if hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("inventory")

            c6 = self._create_metric_card(
                grid, "STATUS PERSEDIAAN", "total_products", "0 Item Aktif", COLOR_PRIMARY,
                sub_key="stock_sub", sub_default="Stok Kritis: 0 (Klik untuk cek ➔)",
                on_click=_on_click_stock
            )
            c6.grid(row=1, column=1, padx=SP_2, pady=SP_2, sticky="nsew")

            # Card 7: Peringatan Jatuh Tempo Tagihan Supplier / Piutang (Clickable)
            def _on_click_due_debt():
                if hasattr(self.main_app, "switch_to_tab"):
                    if hasattr(self.main_app, "has_permission") and self.main_app.has_permission("accounting_ap"):
                        self.main_app.switch_to_tab("accounting_ap")
                    elif hasattr(self.main_app, "has_permission") and self.main_app.has_permission("accounting_ar"):
                        self.main_app.switch_to_tab("accounting_ar")

            c7 = self._create_metric_card(
                grid, "TAGIHAN & PIUTANG TEMPO", "due_alerts_title", "Semua Lancar", COLOR_WARNING,
                sub_key="due_alerts_sub", sub_default="Tidak ada tagihan jatuh tempo hari ini",
                on_click=_on_click_due_debt
            )
            c7.grid(row=1, column=2, padx=SP_2, pady=SP_2, sticky="nsew")

            # Card 8: Sesi Kasir & Stasiun (Clickable ke Shift)
            def _on_click_shift():
                if hasattr(self.main_app, "switch_to_tab") and hasattr(self.main_app, "has_permission") and self.main_app.has_permission(["shift_history", "shift_open"]):
                    self.main_app.switch_to_tab("shift")

            c8 = self._create_metric_card(
                grid, "OPERASIONAL SHIFT", "active_shifts", "0 Shift Aktif", COLOR_SKY_DARK,
                sub_key="shift_sub", sub_default=f"Station: {client_config.get('station_id', 'POS-01')}",
                on_click=_on_click_shift
            )
            c8.grid(row=1, column=3, padx=SP_2, pady=SP_2, sticky="nsew")

            for c in range(4):
                grid.columnconfigure(c, weight=1)
        else:
            # Layout 4 Kartu Bersih untuk Kasir (ZERO Laba Bersih / HPP / Margin Sensitif)
            def _on_click_my_sales():
                if hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("pos")

            def _on_click_my_shift():
                if hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("shift")

            def _on_click_my_return():
                if hasattr(self.main_app, "open_pos_sales_return"):
                    self.main_app.open_pos_sales_return()

            def _on_click_my_cash():
                if hasattr(self.main_app, "_open_cash_movement_modal"):
                    self.main_app._open_cash_movement_modal()
                elif hasattr(self.main_app, "switch_to_tab"):
                    self.main_app.switch_to_tab("shift")

            c1 = self._create_metric_card(
                grid, "PENJUALAN SAYA", "today_sales", "Rp 0", COLOR_SUCCESS,
                sub_key="today_sales_sub", sub_default="0 Trx | Avg: Rp 0",
                on_click=_on_click_my_sales
            )
            c1.grid(row=0, column=0, padx=SP_4, pady=SP_2, sticky="nsew")

            c2 = self._create_metric_card(
                grid, "SESI SHIFT SAYA", "cashier_shift_title", "Shift Aktif", COLOR_SKY,
                sub_key="cashier_shift_sub", sub_default="Register: POS-01",
                on_click=_on_click_my_shift
            )
            c2.grid(row=0, column=1, padx=SP_4, pady=SP_2, sticky="nsew")

            c3 = self._create_metric_card(
                grid, "RETUR PENJUALAN SAYA", "today_return", "Rp 0", COLOR_DANGER,
                sub_key="today_return_sub", sub_default="0 Kasus Retur",
                on_click=_on_click_my_return
            )
            c3.grid(row=0, column=2, padx=SP_4, pady=SP_2, sticky="nsew")

            c4 = self._create_metric_card(
                grid, "PENERIMAAN KAS LACI", "pay_breakdown_title", "Rp 0", COLOR_BLUE,
                sub_key="pay_breakdown_sub", sub_default="Non-Tunai: Rp 0",
                on_click=_on_click_my_cash
            )
            c4.grid(row=0, column=3, padx=SP_4, pady=SP_2, sticky="nsew")

            for c in range(4):
                grid.columnconfigure(c, weight=1)

    def _set_period(self, period):
        if getattr(self, "current_period", "today") == period:
            return
        self.current_period = period
        self._update_period_buttons()
        self.load_data(force=True)

    def _update_period_buttons(self):
        cur = getattr(self, "current_period", "today")
        for p_code, btn in getattr(self, "period_buttons", {}).items():
            btn.set_variant("primary" if p_code == cur else "outline")

    def _create_metric_card(self, parent, title, main_key, default_val, accent_color, sub_key=None, sub_default="", growth_key=None, on_click=None):
        card = tk.Frame(
            parent, bg=BG_SURFACE_CARD,
            highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_DEFAULT, highlightthickness=1,
            padx=SP_10, pady=SP_8
        )
        
        # Color accent strip
        strip = tk.Frame(card, bg=accent_color, height=3)
        strip.pack(fill="x", pady=(SP_0, SP_4))

        lbl_title = tk.Label(
            card, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        )
        lbl_title.pack(anchor="w")

        lbl_main = tk.Label(
            card, text=default_val, font=(FONT_NAME, 12, "bold"), fg=accent_color, bg=BG_SURFACE_CARD
        )
        lbl_main.pack(anchor="w", pady=(SP_2, SP_2))
        self.cards[main_key] = lbl_main

        if growth_key:
            lbl_growth = tk.Label(
                card, text="", font=(FONT_NAME, 7, "bold"), fg=COLOR_SUCCESS, bg=BG_SURFACE_CARD
            )
            lbl_growth.pack(anchor="w", pady=(0, SP_2))
            self.cards[growth_key] = lbl_growth

        if sub_key:
            lbl_sub = tk.Label(
                card, text=sub_default, font=(FONT_NAME, 7), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
            )
            lbl_sub.pack(anchor="w")
            self.cards[sub_key] = lbl_sub

        if on_click:
            interactive_widgets = [card, strip, lbl_title, lbl_main]
            if sub_key:
                interactive_widgets.append(lbl_sub)
            if growth_key:
                interactive_widgets.append(lbl_growth)
                
            for w in interactive_widgets:
                w.configure(cursor="hand2")
                w.bind("<Button-1>", lambda e, cb=on_click: cb())
                w.bind("<Enter>", lambda e: card.configure(bg=BG_HOVER_CARD, highlightbackground=accent_color))
                w.bind("<Leave>", lambda e: card.configure(bg=BG_SURFACE_CARD, highlightbackground=BORDER_DEFAULT))

        return card

    def _build_charts_section(self, parent):
        if not self._is_manager():
            self.chart_canvas = None
            self.category_container = None
            self.lbl_peak_hour = None
            return

        charts_row = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        charts_row.pack(fill="x", pady=(SP_0, SP_10))

        # Manager View: Hourly Sales Trend & Category Contribution Breakdown
        left_box = tk.LabelFrame(
            charts_row, text="GRAFIK TREN PENJUALAN PER JAM (HARI INI)",
            bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_8, pady=SP_6
        )
        left_box.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_4))
        self.chart_box = left_box

        # Header bar for Peak Hour insight
        self.lbl_peak_hour = tk.Label(
            left_box, text="", font=(FONT_NAME, 8, "bold"), fg=COLOR_AMBER, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_peak_hour.pack(fill="x", pady=(0, SP_2))

        # Compact Height: 125px (saves ~45px vertical space)
        self.chart_canvas = tk.Canvas(left_box, bg=BG_SURFACE_CARD, height=125, highlightthickness=0)
        self.chart_canvas.pack(fill="both", expand=True)
        self.chart_canvas.bind("<Motion>", self._on_chart_hover)
        self.chart_canvas.bind("<Leave>", self._on_chart_leave)
        self.chart_canvas.bind("<Configure>", self._on_chart_canvas_resize)

        # Right: Category Distribution
        right_box = tk.LabelFrame(
            charts_row, text="KONTRIBUSI KATEGORI TERLARIS (HARI INI)",
            bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_8, pady=SP_6, width=320
        )
        right_box.pack(side="right", fill="both", padx=(SP_4, SP_0))
        right_box.pack_propagate(False)

        self.category_container = tk.Frame(right_box, bg=BG_SURFACE_CARD)
        self.category_container.pack(fill="both", expand=True)

        self.lbl_cat_placeholder = tk.Label(
            self.category_container, text="Memuat data kategori...",
            font=(FONT_NAME, 8), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        )
        self.lbl_cat_placeholder.pack(pady=SP_16)

    def _on_chart_canvas_resize(self, event):
        """Redraw grafik saat kontainer grafik berubah ukuran secara signifikan."""
        if abs(event.width - getattr(self, "_last_rendered_chart_w", 0)) > 15:
            if getattr(self, "hourly_data", None):
                self._draw_hourly_chart(self.hourly_data)

    def _build_reporting_tables(self, parent):
        split_frame = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        split_frame.pack(fill="both", expand=True)

        if self._is_manager():
            # Manager View: Tabel 10 Produk Terlaris Toko
            self.tree_recent = None
            top_box = tk.LabelFrame(
                split_frame, text="10 PRODUK TERLARIS SESUAI PERIODE",
                bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_6, pady=SP_6
            )
            top_box.pack(side="left", fill="both", expand=True)

            cols_top = ("no", "barcode", "name", "category", "sold", "revenue", "pct")
            self.tree_top = ttk.Treeview(top_box, columns=cols_top, show="headings", selectmode="browse", height=7)
            self.tree_top.heading("no", text="#")
            self.tree_top.heading("barcode", text="Barcode")
            self.tree_top.heading("name", text="Nama Produk")
            self.tree_top.heading("category", text="Kategori")
            self.tree_top.heading("sold", text="Terjual")
            self.tree_top.heading("revenue", text="Total Omset")
            self.tree_top.heading("pct", text="Kontribusi (%)")

            self.tree_top.column("no", width=30, anchor="center")
            self.tree_top.column("barcode", width=100, anchor="center")
            self.tree_top.column("name", width=220, anchor="w")
            self.tree_top.column("category", width=90, anchor="center")
            self.tree_top.column("sold", width=65, anchor="center")
            self.tree_top.column("revenue", width=110, anchor="e")
            self.tree_top.column("pct", width=85, anchor="center")

            setup_treeview_zebra_striping(self.tree_top)
            sc_top = ttk.Scrollbar(top_box, orient="vertical", command=self.tree_top.yview)
            sc_top_x = ttk.Scrollbar(top_box, orient="horizontal", command=self.tree_top.xview)
            self.tree_top.configure(yscrollcommand=sc_top.set, xscrollcommand=sc_top_x.set)
            sc_top_x.pack(side="bottom", fill="x")
            self.tree_top.pack(side="left", fill="both", expand=True)
            sc_top.pack(side="right", fill="y")
        else:
            # Cashier View: Tabel Transaksi Terakhir Kasir Full Width
            self.tree_top = None
            recent_box = tk.LabelFrame(
                split_frame, text="10 TRANSAKSI PENJUALAN TERAKHIR SAYA (HARI INI)",
                bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_6, pady=SP_6
            )
            recent_box.pack(side="left", fill="both", expand=True)

            cols_rec = ("trx_no", "time", "cashier", "cust", "method", "items", "total")
            self.tree_recent = ttk.Treeview(recent_box, columns=cols_rec, show="headings", selectmode="browse", height=8)
            self.tree_recent.heading("trx_no", text="No. Struk")
            self.tree_recent.heading("time", text="Waktu")
            self.tree_recent.heading("cashier", text="Kasir")
            self.tree_recent.heading("cust", text="Pelanggan")
            self.tree_recent.heading("method", text="Metode")
            self.tree_recent.heading("items", text="Qty")
            self.tree_recent.heading("total", text="Total Bayar")

            self.tree_recent.column("trx_no", width=120, anchor="w")
            self.tree_recent.column("time", width=60, anchor="center")
            self.tree_recent.column("cashier", width=70, anchor="center")
            self.tree_recent.column("cust", width=100, anchor="w")
            self.tree_recent.column("method", width=70, anchor="center")
            self.tree_recent.column("items", width=45, anchor="center")
            self.tree_recent.column("total", width=95, anchor="e")

            setup_treeview_zebra_striping(self.tree_recent)
            sc_rec = ttk.Scrollbar(recent_box, orient="vertical", command=self.tree_recent.yview)
            sc_rec_x = ttk.Scrollbar(recent_box, orient="horizontal", command=self.tree_recent.xview)
            self.tree_recent.configure(yscrollcommand=sc_rec.set, xscrollcommand=sc_rec_x.set)
            sc_rec_x.pack(side="bottom", fill="x")
            self.tree_recent.pack(side="left", fill="both", expand=True)
            sc_rec.pack(side="right", fill="y")

    def _draw_hourly_chart(self, hourly_data):
        """
        Menggambar Grafik Garis / Linear Area Chart Penjualan per Jam secara halus dan kompak.
        """
        if not getattr(self, "chart_canvas", None) or not self.chart_canvas.winfo_exists():
            return
        self.chart_canvas.delete("all")
        self.hourly_data = hourly_data
        self.chart_points = []

        w = self.chart_canvas.winfo_width()
        h = self.chart_canvas.winfo_height()
        if w < 50 or h < 50:
            parent_w = getattr(self, "_last_canvas_width", None) or (self.canvas_bg.winfo_width() if hasattr(self, "canvas_bg") else 0)
            w = max(540, parent_w - 380) if parent_w > 400 else 540
            h = 125
        self._last_rendered_chart_w = w

        pad_left = 50
        pad_right = 16
        pad_top = 16
        pad_bottom = 22

        chart_w = w - pad_left - pad_right
        chart_h = h - pad_top - pad_bottom

        max_sales = max([float(d.get("sales") or 0.0) for d in hourly_data] + [100000.0])

        # Draw Grid lines (3 horizontal dashed lines)
        for i in range(3):
            y = pad_top + chart_h * (i / 2)
            val = max_sales * (1 - i / 2)
            self.chart_canvas.create_line(pad_left, y, w - pad_right, y, fill=BG_MAIN_CANVAS, dash=(3, 3))
            
            val_text = f"Rp {int(val/1000)}k" if val >= 1000 else f"Rp {int(val)}"
            self.chart_canvas.create_text(
                pad_left - 6, y, text=val_text, font=(FONT_NAME, 7), fill=TEXT_PLACEHOLDER, anchor="e"
            )

        # Baseline
        self.chart_canvas.create_line(pad_left, pad_top + chart_h, w - pad_right, pad_top + chart_h, fill=BORDER_DEFAULT, width=1)

        n = len(hourly_data)
        if n == 0:
            return

        slot_w = chart_w / max(1, n - 1)
        poly_coords = [pad_left, pad_top + chart_h]
        line_coords = []

        # Tentukan interval penulisan label sumbu X agar rapi
        step = 1 if n <= 7 else (2 if n <= 14 else max(1, n // 8))

        for i, item in enumerate(hourly_data):
            sales = float(item.get("sales") or 0.0)
            cx = pad_left + i * slot_w
            cy = pad_top + chart_h - (sales / max_sales * chart_h if max_sales > 0 else 0)
            
            poly_coords.extend([cx, cy])
            line_coords.extend([cx, cy])
            self.chart_points.append((cx, cy, item))

            # Label jam atau tanggal (multi-period support)
            lbl_str = item.get("hour") or item.get("date") or ""
            if i % step == 0 or i == n - 1:
                self.chart_canvas.create_text(
                    cx, pad_top + chart_h + 10, text=lbl_str, font=(FONT_NAME, 8, "bold"), fill=TEXT_PLACEHOLDER, anchor="center"
                )

        # Close polygon under the line for soft green area fill
        poly_coords.extend([pad_left + (n - 1) * slot_w, pad_top + chart_h])
        if len(poly_coords) >= 6:
            self.chart_canvas.create_polygon(poly_coords, fill=BG_SUCCESS, outline="", smooth=True)

        # Smooth Linear Polyline
        if len(line_coords) >= 4:
            self.chart_canvas.create_line(line_coords, fill=COLOR_GREEN_HOVER, width=2, smooth=True, capstyle="round", joinstyle="round")

        # Circular Node Points on each hour
        for cx, cy, item in self.chart_points:
            sales = float(item.get("sales") or 0.0)
            node_fill = COLOR_GREEN_HOVER if sales > 0 else BORDER_DEFAULT
            ix, iy = int(cx), int(cy)
            self.chart_canvas.create_oval(ix - 3, iy - 3, ix + 3, iy + 3, fill=BG_SURFACE_CARD, outline=node_fill, width=2)

    def _on_chart_hover(self, event):
        if not getattr(self, "chart_canvas", None) or not self.chart_canvas.winfo_exists():
            return
        x, y = event.x, event.y
        hovered_item = None
        closest_dist = 25.0
        active_cx, active_cy = 0, 0

        for cx, cy, item in getattr(self, "chart_points", []):
            dist = ((x - cx)**2 + (y - cy)**2)**0.5
            if dist < closest_dist:
                closest_dist = dist
                hovered_item = item
                active_cx, active_cy = int(cx), int(cy)

        self.chart_canvas.delete("tooltip")
        self.chart_canvas.delete("active_node")

        if hovered_item:
            # Highlight Active Node
            self.chart_canvas.create_oval(
                active_cx - 5, active_cy - 5, active_cx + 5, active_cy + 5,
                fill=COLOR_SKY, outline=BG_SIDEBAR_ACTIVE, width=2, tags="active_node"
            )

            sales_txt = format_rupiah(hovered_item.get("sales") or 0)
            count_txt = f"{hovered_item.get('count') or 0} trx"
            time_lbl = hovered_item.get("hour") or hovered_item.get("date") or ""
            prefix = "Jam " if ":" in time_lbl else "Tgl "
            text = f"{prefix}{time_lbl}: {sales_txt} ({count_txt})"
            
            box_x = int(min(max(active_cx, 65), self.chart_canvas.winfo_width() - 80))
            box_y = int(max(18, active_cy - 20))

            self.chart_canvas.create_rectangle(
                box_x - 65, box_y - 12, box_x + 65, box_y + 12,
                fill=BG_SIDEBAR_ACTIVE, outline=COLOR_SKY, width=1, tags="tooltip"
            )
            self.chart_canvas.create_text(
                box_x, box_y, text=text, font=(FONT_NAME, 8, "bold"), fill=TEXT_ON_DARK, justify="center", tags="tooltip"
            )

    def _on_chart_leave(self, event):
        if not getattr(self, "chart_canvas", None) or not self.chart_canvas.winfo_exists():
            return
        self.chart_canvas.delete("tooltip")
        self.chart_canvas.delete("active_node")

    def _render_category_breakdown(self, category_sales, today_sales):
        if not getattr(self, "category_container", None) or not self.category_container.winfo_exists():
            return
        for child in self.category_container.winfo_children():
            child.destroy()

        if not category_sales:
            tk.Label(
                self.category_container, text="Belum ada transaksi kategori hari ini.",
                font=(FONT_NAME, 8, "italic"), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
            ).pack(pady=SP_20)
            return

        total_base = sum(float(item.get("revenue") or 0.0) for item in category_sales)
        today_sales_f = float(today_sales or 0.0)
        if total_base <= 0:
            total_base = today_sales_f if today_sales_f > 0 else 1.0

        cat_colors = CHART_PALETTE

        for i, item in enumerate(category_sales[:4]):
            cat_name = item.get("category", "Umum")
            rev = float(item.get("revenue") or 0.0)
            pct = (rev / total_base * 100) if total_base > 0 else 0.0
            color = cat_colors[i % len(cat_colors)]

            row_frame = tk.Frame(self.category_container, bg=BG_SURFACE_CARD)
            row_frame.pack(fill="x", pady=SP_2)

            top_line = tk.Frame(row_frame, bg=BG_SURFACE_CARD)
            top_line.pack(fill="x")

            tk.Label(
                top_line, text=f"• {cat_name}", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
            ).pack(side="left")

            tk.Label(
                top_line, text=f"{format_rupiah(rev)} ({pct:.1f}%)", font=(FONT_NAME, 7), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
            ).pack(side="right")

            # Mini Progress bar
            bar_bg = tk.Frame(row_frame, bg=BG_MAIN, height=4)
            bar_bg.pack(fill="x", pady=(SP_2, SP_4))
            bar_fill = tk.Frame(bar_bg, bg=color, height=4)
            bar_fill.place(relx=0, rely=0, relwidth=max(0.02, min(1.0, pct / 100)), relheight=1.0)

    def load_data(self, force=False):
        now = time.time()
        # TTL Cache 30 Detik: Jika baru dimuat < 30 detik lalu dan bukan force refresh, lewati fetch agar instan
        if not force and getattr(self, "_last_fetch_time", 0) and (now - self._last_fetch_time < 30):
            return

        store_id = client_config.get("store_id", 1)
        period = getattr(self, "current_period", "today")

        def _fetch():
            return api_client.get_dashboard_summary(store_id=store_id, period=period)

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return

            # Cek apakah layout role perlu di-rebuild (misal pergantian user kasir <-> admin)
            curr_mgr = bool(data.get("is_manager", self._is_manager()))
            if curr_mgr != getattr(self, "_rendered_is_manager", None):
                self._rendered_is_manager = curr_mgr
                self._render_dashboard_content()

            # Set cache timestamp hanya setelah data berhasil diambil
            self._last_fetch_time = time.time()

            now_str = data.get("server_time") or datetime.now().strftime("%H:%M:%S")
            if hasattr(self, "lbl_last_sync") and self.lbl_last_sync and self.lbl_last_sync.winfo_exists():
                self.lbl_last_sync.configure(text=f"Diperbarui: {now_str} WIB")
            if hasattr(self.main_app, "set_topbar_sync_time"):
                self.main_app.set_topbar_sync_time(f"{now_str} WIB")

            period_lbl = data.get("period_label", "Hari Ini").upper()
            if hasattr(self, "lbl_kpi_title"):
                if curr_mgr:
                    self.lbl_kpi_title.configure(text=f"INDIKATOR KINERJA UTAMA (KPI) - {period_lbl}")
                else:
                    self.lbl_kpi_title.configure(text="RINGKASAN PENJUALAN & SHIFT SAYA - HARI INI")

            today_sales = data.get("today_sales", 0.0) or 0.0
            today_trxs = data.get("today_transactions", 0) or 0
            avg_basket = data.get("avg_basket_size", 0.0) or 0.0
            sales_growth = data.get("sales_growth_pct")
            sales_growth_text = data.get("sales_growth_text")

            # 1. Update Card 1: Omset Penjualan
            if "today_sales" in self.cards:
                self.cards["today_sales"].configure(text=format_rupiah(today_sales))
            if "today_sales_sub" in self.cards:
                self.cards["today_sales_sub"].configure(
                    text=f"{today_trxs} Trx | Avg: {format_rupiah(avg_basket)}"
                )
            if "today_sales_growth" in self.cards:
                if sales_growth_text:
                    col = COLOR_SUCCESS if (sales_growth or 0) > 0 else (COLOR_DANGER if (sales_growth or 0) < 0 else TEXT_PLACEHOLDER)
                    self.cards["today_sales_growth"].configure(text=sales_growth_text, fg=col)
                elif sales_growth is not None:
                    growth_sign = "+" if sales_growth > 0 else ""
                    col = COLOR_SUCCESS if sales_growth > 0 else (COLOR_DANGER if sales_growth < 0 else TEXT_PLACEHOLDER)
                    self.cards["today_sales_growth"].configure(text=f"({growth_sign}{sales_growth}%)", fg=col)
                else:
                    self.cards["today_sales_growth"].configure(text="")

            # 2. Update Card 2: Laba Bersih (Manager) vs Shift Kasir Aktif (Kasir)
            if curr_mgr:
                net_profit = data.get("net_profit", 0.0) or 0.0
                net_margin = data.get("net_margin_pct", 0.0) or 0.0
                cogs_val = data.get("total_cogs", 0.0) or 0.0
                if "net_profit" in self.cards:
                    self.cards["net_profit"].configure(text=format_rupiah(net_profit))
                if "net_profit_sub" in self.cards:
                    self.cards["net_profit_sub"].configure(
                        text=f"Margin: {net_margin:.1f}% | HPP: {format_rupiah(cogs_val)}"
                    )
            else:
                cashier_shift = data.get("cashier_shift")
                if "cashier_shift_title" in self.cards:
                    if cashier_shift:
                        shift_no = cashier_shift.get("shift_number", "SH-01")
                        reg_no = cashier_shift.get("register_no", "POS-01")
                        self.cards["cashier_shift_title"].configure(text=f"{shift_no} ({reg_no})")
                    else:
                        self.cards["cashier_shift_title"].configure(text="Belum Ada Shift")
                if "cashier_shift_sub" in self.cards:
                    if cashier_shift:
                        modal_val = cashier_shift.get("starting_cash", 0.0)
                        open_time = cashier_shift.get("opened_at", "-")
                        self.cards["cashier_shift_sub"].configure(
                            text=f"Modal: {format_rupiah(modal_val)} | Buka: {open_time}"
                        )
                    else:
                        self.cards["cashier_shift_sub"].configure(text="Buka shift di menu [F2]")

            # 3. Update Card 3: Retur Penjualan & Rasio Retur
            today_return_amt = data.get("today_return_amount", 0.0) or 0.0
            today_return_cnt = data.get("today_return_count", 0) or 0
            ret_ratio = data.get("return_ratio_pct")
            ratio_str = f" | Rasio: {ret_ratio:.1f}%" if ret_ratio is not None else ""
            if "today_return" in self.cards:
                self.cards["today_return"].configure(text=format_rupiah(today_return_amt))
            if "today_return_sub" in self.cards:
                self.cards["today_return_sub"].configure(
                    text=f"{today_return_cnt} Kasus Retur{ratio_str}"
                )

            # 4. Update Card 4: Posisi Kas Laci Aktual (Cash in Drawer: Modal + Masuk - Keluar)
            if curr_mgr and "cash_in_drawer" in self.cards:
                cid = data.get("cash_in_drawer") or {}
                exp_cash = cid.get("expected_cash", 0.0) or 0.0
                init_cash = cid.get("initial_cash", 0.0) or 0.0
                cash_in = cid.get("cash_sales", 0.0) or 0.0
                cash_out = cid.get("cash_out", 0.0) or 0.0
                self.cards["cash_in_drawer"].configure(text=format_rupiah(exp_cash))
                if "cash_in_drawer_sub" in self.cards:
                    self.cards["cash_in_drawer_sub"].configure(
                        text=f"Modal: {format_rupiah(init_cash)} + Masuk: {format_rupiah(cash_in)} - Keluar: {format_rupiah(cash_out)}"
                    )

            # 5. Update Card 5: Payment (Non-Tunai untuk Manager, Kas Laci untuk Kasir)
            qris_val = data.get("today_qris", 0) or 0.0
            debit_val = data.get("today_debit", 0) or 0.0
            credit_val = data.get("today_credit", 0) or 0.0
            non_cash_val = qris_val + debit_val + credit_val
            if curr_mgr:
                if "pay_breakdown_title" in self.cards:
                    self.cards["pay_breakdown_title"].configure(text=f"Non-Tunai: {format_rupiah(non_cash_val)}")
                if "pay_breakdown_sub" in self.cards:
                    self.cards["pay_breakdown_sub"].configure(
                        text=f"QRIS: {format_rupiah(qris_val)} | EDC: {format_rupiah(debit_val)} | Bon: {format_rupiah(credit_val)}"
                    )
            else:
                cash_val = data.get("today_cash", 0) or 0.0
                if "pay_breakdown_title" in self.cards:
                    self.cards["pay_breakdown_title"].configure(text=f"Tunai: {format_rupiah(cash_val)}")
                if "pay_breakdown_sub" in self.cards:
                    self.cards["pay_breakdown_sub"].configure(
                        text=f"Non-Tunai: {format_rupiah(non_cash_val)}"
                    )

            # 6. Update Card 6: Status Persediaan & Peringatan Stok Kritis (Khusus Manager)
            if "total_products" in self.cards:
                tot_prod = data.get("total_products", 0) or 0
                low_stock = data.get("low_stock_count", 0) or 0
                tot_prod_str = f"{tot_prod:,}".replace(",", ".")
                self.cards["total_products"].configure(
                    text=f"{tot_prod_str} Item, Kritis: {low_stock}"
                )
                if low_stock > 0:
                    self.cards["total_products"].configure(fg=COLOR_DANGER)
                else:
                    self.cards["total_products"].configure(fg=COLOR_PRIMARY)
            if "stock_sub" in self.cards:
                exp_soon = data.get("expiring_soon_count") or 0
                exp_str = f" | Exp <30hr: {exp_soon}" if exp_soon > 0 else ""
                self.cards["stock_sub"].configure(text=f"Kritis: {low_stock}{exp_str} (Cek ➔)")

            # 7. Update Card 7: Peringatan Jatuh Tempo Tagihan Supplier / Piutang (Khusus Manager)
            if curr_mgr and "due_alerts_title" in self.cards:
                da = data.get("due_alerts") or {}
                ap_cnt = da.get("ap_due_count", 0) or 0
                ap_amt = da.get("ap_due_amount", 0.0) or 0.0
                ar_cnt = da.get("ar_due_count", 0) or 0
                ar_amt = da.get("ar_due_amount", 0.0) or 0.0
                tot_due = ap_cnt + ar_cnt
                if tot_due > 0:
                    self.cards["due_alerts_title"].configure(
                        text=f"Hutang: {ap_cnt} | Piutang: {ar_cnt}", fg=COLOR_DANGER
                    )
                    if "due_alerts_sub" in self.cards:
                        self.cards["due_alerts_sub"].configure(
                            text=f"Jatuh Tempo: {format_rupiah(ap_amt + ar_amt)} (Klik di sini ➔)"
                        )
                else:
                    self.cards["due_alerts_title"].configure(
                        text="Semua Lancar", fg=COLOR_SUCCESS
                    )
                    if "due_alerts_sub" in self.cards:
                        self.cards["due_alerts_sub"].configure(
                            text="Tidak ada tagihan jatuh tempo hari ini"
                        )

            # 8. Update Card 8: Operasional Shift (Khusus Manager)
            if "active_shifts" in self.cards:
                act_shifts = data.get("active_shifts", 0) or 0
                self.cards["active_shifts"].configure(text=f"{act_shifts} Shift Aktif")
            if "shift_sub" in self.cards:
                void_cnt = data.get("today_void_count", 0) or 0
                void_amt = data.get("today_void_amount", 0.0) or 0.0
                if void_cnt > 0:
                    self.cards["shift_sub"].configure(text=f"⚠️ Void: {void_cnt} Trx ({format_rupiah(void_amt)})", fg=COLOR_DANGER)
                else:
                    station_id = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
                    self.cards["shift_sub"].configure(text=f"Station: {station_id} (Online)", fg=TEXT_PLACEHOLDER)

            # Jam Sibuk / Puncak Transaksi
            curr_period = getattr(self, "current_period", "today")
            if curr_mgr and hasattr(self, "lbl_peak_hour") and self.lbl_peak_hour:
                if curr_period == "today":
                    peak_h = data.get("peak_hour")
                    if peak_h:
                        self.lbl_peak_hour.configure(
                            text=f"🔥 Jam Sibuk / Puncak Transaksi: Jam {peak_h.get('hour')} ({format_rupiah(peak_h.get('sales', 0))}, {peak_h.get('count', 0)} Trx)"
                        )
                    else:
                        self.lbl_peak_hour.configure(text="")
                else:
                    self.lbl_peak_hour.configure(text="")

            # 7. Draw Linear Trend Chart (Jam jika Hari Ini, Harian jika 7 Hari / Bulan Ini)
            if curr_mgr and getattr(self, "chart_canvas", None) is not None:
                if curr_period == "today":
                    trend_list = data.get("hourly_sales", [])
                    box_title = "GRAFIK TREN PENJUALAN PER JAM (HARI INI)"
                elif curr_period == "week":
                    trend_list = data.get("daily_trend", [])
                    box_title = "GRAFIK TREN PENJUALAN HARIAN (7 HARI TERAKHIR)"
                else:
                    trend_list = data.get("daily_trend", [])
                    box_title = "GRAFIK TREN PENJUALAN HARIAN (BULAN INI)"

                if hasattr(self, "chart_box") and self.chart_box and self.chart_box.winfo_exists():
                    self.chart_box.configure(text=box_title)

                self._draw_hourly_chart(trend_list)

            # 8. Render Category Breakdown (Khusus Manager)
            if curr_mgr and getattr(self, "category_container", None) is not None:
                cat_list = data.get("category_sales", [])
                self._render_category_breakdown(cat_list, today_sales)

            # 9. Update Top Selling Products Table (Khusus Manager)
            if curr_mgr and getattr(self, "tree_top", None) is not None:
                for row in self.tree_top.get_children():
                    self.tree_top.delete(row)
                top_prods = data.get("top_selling_products", [])
                if not top_prods:
                    self.tree_top.insert("", "end", values=(
                        "-", "-", "Belum ada penjualan produk pada periode ini", "-", "0 pcs", "Rp 0", "0%"
                    ))
                else:
                    for i, p in enumerate(top_prods, start=1):
                        self.tree_top.insert("", "end", tags=(get_zebra_tag(i),), values=(
                            f"#{i}",
                            p.get("barcode", "-"),
                            p.get("name", "-"),
                            p.get("category", "Umum"),
                            f"{p.get('total_sold', 0)} pcs",
                            format_rupiah(p.get("revenue", 0)),
                            f"{p.get('pct', 0.0)}%"
                        ))

            # 9. Update Recent Transactions Table (Khusus Kasir)
            if getattr(self, "tree_recent", None) is not None:
                for row in self.tree_recent.get_children():
                    self.tree_recent.delete(row)
                rec_trxs = data.get("recent_transactions", [])
                if not rec_trxs:
                    self.tree_recent.insert("", "end", values=(
                        "-", "-", "-", "Belum ada transaksi pada shift ini [F1: Mulai Kasir]", "-", "-", "Rp 0"
                    ))
                else:
                    for idx, t in enumerate(rec_trxs):
                        self.tree_recent.insert("", "end", tags=(get_zebra_tag(idx),), values=(
                            t.get("transaction_no", "-"),
                            t.get("time", "-"),
                            t.get("cashier", "-"),
                            t.get("customer", "Umum"),
                            t.get("method", "CASH"),
                            f"{t.get('items_count', 1)} item",
                            format_rupiah(t.get("grand_total", 0))
                        ))

        def _on_error(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "lbl_last_sync") and self.lbl_last_sync and self.lbl_last_sync.winfo_exists():
                self.lbl_last_sync.configure(text="Gagal memuat data")
            logger.error(f"[Dashboard] Gagal memuat ringkasan KPI bisnis: {err}")
            messagebox.showerror("Gagal Memuat Dashboard", f"Gagal memuat data ringkasan KPI dashboard:\n{err}", parent=self)

        if hasattr(self, "lbl_last_sync") and self.lbl_last_sync and self.lbl_last_sync.winfo_exists():
            self.lbl_last_sync.configure(text="Memuat...")

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)
