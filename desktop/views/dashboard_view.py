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
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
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
from desktop.views.button_helper import create_btn_secondary

FONT_NAME = "Segoe UI"

class DashboardView(tk.Frame):
    """
    Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting
    Full reporting cards, compact linear hourly sales trend chart, category distributions,
    dan tabel transaksi/produk terlaris real-time strictly per current date.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN_CANVAS)
        self.main_app = main_app
        self.cards = {}
        self.hourly_data = []
        self.chart_points = []
        self.current_period = "today"
        self.period_buttons = {}

        self._resize_job = None
        self._last_canvas_width = None
        self._scroll_job = None

        self._build_ui()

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

        # --- 1. QUICK ACTION LAUNCHER CARDS (COMPACT ROW) ---
        self._build_quick_actions(self.scroll_content)

        # --- 3. 5 COMPACT KPI METRICS (INCLUDING RETUR PENJUALAN) ---
        self._build_kpi_metrics(self.scroll_content)

        # --- 4. COMPACT LINEAR CHART & CATEGORY CONTRIBUTION ---
        self._build_charts_section(self.scroll_content)

        # --- 5. DEEP OPERATIONAL REPORTING TABLES ---
        self._build_reporting_tables(self.scroll_content)

    def _on_canvas_resize(self, event):
        """Debounce resize kanvas agar perpindahan sidebar instan tanpa stutter/freeze."""
        if getattr(self, "_last_canvas_width", None) == event.width:
            return
        self._last_canvas_width = event.width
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
        action_container = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        action_container.pack(fill="x", pady=(SP_0, SP_6))

        header_row = tk.Frame(action_container, bg=BG_MAIN_CANVAS)
        header_row.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(
            header_row, text="PINTASAN OPERASIONAL KASIR & TOKO",
            font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_MAIN_CANVAS
        ).pack(side="left")

        # Status Sinkronisasi Realtime & Tombol Segarkan
        sync_frame = tk.Frame(header_row, bg=BG_MAIN_CANVAS)
        sync_frame.pack(side="right")

        self.lbl_last_sync = tk.Label(
            sync_frame, text="Diperbarui: -", font=(FONT_NAME, 8), fg=TEXT_PLACEHOLDER, bg=BG_MAIN_CANVAS
        )
        self.lbl_last_sync.pack(side="left", padx=(SP_0, SP_8))

        self.btn_refresh = create_btn_secondary(
            sync_frame, text="Segarkan [F5]", command=lambda: self.load_data(force=True)
        )
        self.btn_refresh.pack(side="left")

        grid = tk.Frame(action_container, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x")

        # 8 Menu Operasional yang Sering Digunakan (Kompak, Ramping & Hemat Ruang Vertikal)
        actions = [
            {
                "key": "pos",
                "title": "KASIR PENJUALAN [F1]",
                "icon": "🛒",
                "color": COLOR_PRIMARY,
                "bg_card": BG_CARD_PRIMARY,
                "border_color": BORDER_CARD_PRIMARY,
                "is_primary": True,
                "cmd": lambda: self.main_app.switch_to_tab("pos")
            },
            {
                "key": "sales_return",
                "title": "RETUR PENJUALAN",
                "icon": "🔄",
                "color": COLOR_ORANGE,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app.open_pos_sales_return()
            },
            {
                "key": "shift",
                "title": "BUKA / TUTUP SHIFT",
                "icon": "⏱️",
                "color": COLOR_GREEN_ACCENT,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app.switch_to_tab("shift")
            },
            {
                "key": "eod",
                "title": "TUTUP HARIAN (EOD)",
                "icon": "📊",
                "color": COLOR_RED_DARK,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app.switch_to_tab("eod")
            },
            {
                "key": "master_products",
                "title": "MASTER PRODUK",
                "icon": "📦",
                "color": COLOR_SKY_DARK,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app.switch_to_tab("master_products")
            },
            {
                "key": "procurement",
                "title": "PEMBELIAN & PO",
                "icon": "📥",
                "color": COLOR_INDIGO_ACCENT,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app._open_procurement_tab(1)
            },
            {
                "key": "inventory",
                "title": "STOK OPNAME (KKSO)",
                "icon": "📋",
                "color": COLOR_PURPLE_ACCENT,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app.switch_to_tab("inventory")
            },
            {
                "key": "master_promos",
                "title": "PEMBUATAN PROMOSI",
                "icon": "🏷️",
                "color": COLOR_AMBER,
                "bg_card": BG_SURFACE_CARD,
                "border_color": BORDER_DEFAULT,
                "cmd": lambda: self.main_app.switch_to_tab("master_promos")
            },
        ]

        for i, item in enumerate(actions):
            r = i // 4
            c = i % 4
            self._create_quick_action_card(grid, item, r, c)

        for col in range(4):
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

        self.lbl_kpi_title = tk.Label(
            kpi_header, text="INDIKATOR KINERJA UTAMA (KPI) - HARI INI",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_MAIN_CANVAS
        )
        self.lbl_kpi_title.pack(side="left")

        # Period Selector Buttons
        period_frame = tk.Frame(kpi_header, bg=BG_MAIN_CANVAS)
        period_frame.pack(side="right")

        self.period_buttons = {}
        for p_code, p_label in [("today", "Hari Ini"), ("week", "7 Hari"), ("month", "Bulan Ini")]:
            btn = tk.Button(
                period_frame, text=p_label, font=(FONT_NAME, 8, "bold"),
                relief="flat", bd=0, padx=SP_8, pady=SP_2, cursor="hand2",
                command=lambda p=p_code: self._set_period(p)
            )
            btn.pack(side="left", padx=SP_2)
            self.period_buttons[p_code] = btn

        self._update_period_buttons()

        grid = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x", pady=(SP_0, SP_10))

        # Card 1: Omset Penjualan Bersih
        c1 = self._create_metric_card(
            grid, "OMSET PENJUALAN", "today_sales", "Rp 0", COLOR_SUCCESS,
            sub_key="today_sales_sub", sub_default="0 Trx | Avg: Rp 0"
        )
        c1.grid(row=0, column=0, padx=SP_2, pady=SP_2, sticky="nsew")

        # Card 2: Laba Bersih (Estimasi)
        c2 = self._create_metric_card(
            grid, "LABA BERSIH", "net_profit", "Rp 0", COLOR_GREEN_ACCENT,
            sub_key="net_profit_sub", sub_default="Margin: 0.0% | HPP: Rp 0"
        )
        c2.grid(row=0, column=1, padx=SP_2, pady=SP_2, sticky="nsew")

        # Card 3: Retur Penjualan
        c3 = self._create_metric_card(
            grid, "RETUR PENJUALAN", "today_return", "Rp 0", COLOR_DANGER,
            sub_key="today_return_sub", sub_default="0 Kasus Retur"
        )
        c3.grid(row=0, column=2, padx=SP_2, pady=SP_2, sticky="nsew")

        # Card 4: Metode Pembayaran
        c4 = self._create_metric_card(
            grid, "PEMBAYARAN", "pay_breakdown_title", "CASH / QRIS / EDC", COLOR_BLUE,
            sub_key="pay_breakdown_sub", sub_default="Cash: Rp 0 | QRIS: Rp 0"
        )
        c4.grid(row=0, column=3, padx=SP_2, pady=SP_2, sticky="nsew")

        # Card 5: Status Stok & Inventori
        c5 = self._create_metric_card(
            grid, "PERSEDIAAN", "total_products", "0 Item Aktif", COLOR_PRIMARY,
            sub_key="stock_sub", sub_default="Stok Kritis: 0"
        )
        c5.grid(row=0, column=4, padx=SP_2, pady=SP_2, sticky="nsew")

        # Card 6: Sesi Kasir & Operasional
        c6 = self._create_metric_card(
            grid, "OPERASIONAL", "active_shifts", "0 Shift Aktif", COLOR_WARNING,
            sub_key="shift_sub", sub_default=f"Station: {client_config.get('station_id', 'POS-01')}"
        )
        c6.grid(row=0, column=5, padx=SP_2, pady=SP_2, sticky="nsew")

        for c in range(6):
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
            if p_code == cur:
                btn.configure(bg=COLOR_PRIMARY, fg=TEXT_ON_DARK)
            else:
                btn.configure(bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)

    def _create_metric_card(self, parent, title, main_key, default_val, accent_color, sub_key=None, sub_default=""):
        card = tk.Frame(
            parent, bg=BG_SURFACE_CARD,
            highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_DEFAULT, highlightthickness=1,
            padx=SP_10, pady=SP_8
        )
        
        # Color accent strip
        strip = tk.Frame(card, bg=accent_color, height=3)
        strip.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(
            card, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        lbl_main = tk.Label(
            card, text=default_val, font=(FONT_NAME, 11, "bold"), fg=accent_color, bg=BG_SURFACE_CARD
        )
        lbl_main.pack(anchor="w", pady=(SP_2, SP_2))
        self.cards[main_key] = lbl_main

        if sub_key:
            lbl_sub = tk.Label(
                card, text=sub_default, font=(FONT_NAME, 7), fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
            )
            lbl_sub.pack(anchor="w")
            self.cards[sub_key] = lbl_sub

        return card

    def _build_charts_section(self, parent):
        charts_row = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        charts_row.pack(fill="x", pady=(SP_0, SP_10))

        # Left: Compact Linear Hourly Sales Trend Chart (Grafik Garis / Linear Area)
        left_box = tk.LabelFrame(
            charts_row, text="GRAFIK TREN PENJUALAN PER JAM (HARI INI)",
            bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_8, pady=SP_6
        )
        left_box.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_4))

        # Compact Height: 125px (saves ~45px vertical space)
        self.chart_canvas = tk.Canvas(left_box, bg=BG_SURFACE_CARD, height=125, highlightthickness=0)
        self.chart_canvas.pack(fill="both", expand=True)
        self.chart_canvas.bind("<Motion>", self._on_chart_hover)
        self.chart_canvas.bind("<Leave>", self._on_chart_leave)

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

    def _build_reporting_tables(self, parent):
        split_frame = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        split_frame.pack(fill="both", expand=True)

        # Left: Top 10 Best Selling Products Today
        top_box = tk.LabelFrame(
            split_frame, text="10 PRODUK TERLARIS HARI INI",
            bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_6, pady=SP_6
        )
        top_box.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_4))

        cols_top = ("no", "barcode", "name", "category", "sold", "revenue")
        self.tree_top = ttk.Treeview(top_box, columns=cols_top, show="headings", selectmode="browse", height=8)
        self.tree_top.heading("no", text="#")
        self.tree_top.heading("barcode", text="Barcode")
        self.tree_top.heading("name", text="Nama Produk")
        self.tree_top.heading("category", text="Kategori")
        self.tree_top.heading("sold", text="Terjual")
        self.tree_top.heading("revenue", text="Total Omset")

        self.tree_top.column("no", width=25, anchor="center")
        self.tree_top.column("barcode", width=90, anchor="center")
        self.tree_top.column("name", width=160, anchor="w")
        self.tree_top.column("category", width=80, anchor="center")
        self.tree_top.column("sold", width=55, anchor="center")
        self.tree_top.column("revenue", width=90, anchor="e")

        sc_top = ttk.Scrollbar(top_box, orient="vertical", command=self.tree_top.yview)
        sc_top_x = ttk.Scrollbar(top_box, orient="horizontal", command=self.tree_top.xview)
        self.tree_top.configure(yscrollcommand=sc_top.set, xscrollcommand=sc_top_x.set)
        sc_top_x.pack(side="bottom", fill="x")
        self.tree_top.pack(side="left", fill="both", expand=True)
        sc_top.pack(side="right", fill="y")

        # Right: Recent 10 Transactions Live Feed Today
        recent_box = tk.LabelFrame(
            split_frame, text="10 TRANSAKSI PENJUALAN TERAKHIR (HARI INI)",
            bg=BG_SURFACE_CARD, fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 8, "bold"), padx=SP_6, pady=SP_6
        )
        recent_box.pack(side="right", fill="both", expand=True, padx=(SP_4, SP_0))

        cols_rec = ("trx_no", "time", "cashier", "cust", "method", "items", "total")
        self.tree_recent = ttk.Treeview(recent_box, columns=cols_rec, show="headings", selectmode="browse", height=8)
        self.tree_recent.heading("trx_no", text="No. Struk")
        self.tree_recent.heading("time", text="Waktu")
        self.tree_recent.heading("cashier", text="Kasir")
        self.tree_recent.heading("cust", text="Pelanggan")
        self.tree_recent.heading("method", text="Metode")
        self.tree_recent.heading("items", text="Qty")
        self.tree_recent.heading("total", text="Total Bayar")

        self.tree_recent.column("trx_no", width=110, anchor="w")
        self.tree_recent.column("time", width=50, anchor="center")
        self.tree_recent.column("cashier", width=60, anchor="center")
        self.tree_recent.column("cust", width=75, anchor="w")
        self.tree_recent.column("method", width=55, anchor="center")
        self.tree_recent.column("items", width=35, anchor="center")
        self.tree_recent.column("total", width=80, anchor="e")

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
        self.chart_canvas.delete("all")
        self.hourly_data = hourly_data
        self.chart_points = []

        w = self.chart_canvas.winfo_width()
        h = self.chart_canvas.winfo_height()
        if w < 50 or h < 50:
            w, h = 540, 125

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

        for i, item in enumerate(hourly_data):
            sales = float(item.get("sales") or 0.0)
            cx = pad_left + i * slot_w
            cy = pad_top + chart_h - (sales / max_sales * chart_h if max_sales > 0 else 0)
            
            poly_coords.extend([cx, cy])
            line_coords.extend([cx, cy])
            self.chart_points.append((cx, cy, item))

            # Hour label (every 3 hours to stay neat and clean)
            hour_str = item.get("hour", "")
            if i % 3 == 0 or i == n - 1:
                self.chart_canvas.create_text(
                    cx, pad_top + chart_h + 10, text=hour_str, font=(FONT_NAME, 8, "bold"), fill=TEXT_PLACEHOLDER, anchor="center"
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
            text = f"Jam {hovered_item.get('hour')}: {sales_txt} ({count_txt})"
            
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
        self.chart_canvas.delete("tooltip")
        self.chart_canvas.delete("active_node")

    def _render_category_breakdown(self, category_sales, today_sales):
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

            # Set cache timestamp hanya setelah data berhasil diambil
            self._last_fetch_time = time.time()

            now_str = data.get("server_time") or datetime.now().strftime("%H:%M:%S")
            self.lbl_last_sync.configure(text=f"Diperbarui: {now_str} WIB")

            period_lbl = data.get("period_label", "Hari Ini").upper()
            if hasattr(self, "lbl_kpi_title"):
                self.lbl_kpi_title.configure(text=f"INDIKATOR KINERJA UTAMA (KPI) - {period_lbl}")

            today_sales = data.get("today_sales", 0.0)
            today_trxs = data.get("today_transactions", 0)
            avg_basket = data.get("avg_basket_size", 0.0)
            sales_growth = data.get("sales_growth_pct", 0.0)
            growth_sign = "+" if sales_growth > 0 else ""
            growth_str = f" ({growth_sign}{sales_growth}%)" if sales_growth != 0 else ""

            # 1. Update Card 1: Omset
            self.cards["today_sales"].configure(text=format_rupiah(today_sales))
            self.cards["today_sales_sub"].configure(
                text=f"{today_trxs} Trx{growth_str} | Avg: {format_rupiah(avg_basket)}"
            )

            # 2. Update Card 2: Laba Bersih
            net_profit = data.get("net_profit", 0.0)
            net_margin = data.get("net_margin_pct", 0.0)
            cogs_val = data.get("total_cogs", 0.0)
            if "net_profit" in self.cards:
                self.cards["net_profit"].configure(text=format_rupiah(net_profit))
                self.cards["net_profit_sub"].configure(
                    text=f"Margin: {net_margin:.1f}% | HPP: {format_rupiah(cogs_val)}"
                )

            # 3. Update Card 3: Retur Penjualan
            today_return_amt = data.get("today_return_amount", 0.0)
            today_return_cnt = data.get("today_return_count", 0)
            self.cards["today_return"].configure(text=format_rupiah(today_return_amt))
            self.cards["today_return_sub"].configure(
                text=f"{today_return_cnt} Kasus Retur"
            )

            # 4. Update Card 4: Payment (Tunai & Rincian Non-Tunai)
            cash_val = data.get("today_cash", 0)
            qris_val = data.get("today_qris", 0)
            debit_val = data.get("today_debit", 0)
            credit_val = data.get("today_credit", 0)
            non_cash_val = qris_val + debit_val + credit_val
            self.cards["pay_breakdown_title"].configure(text=f"Tunai: {format_rupiah(cash_val)}")
            self.cards["pay_breakdown_sub"].configure(
                text=f"Non-Tunai: {format_rupiah(non_cash_val)}"
            )

            # 5. Update Card 5: Stock & Expiry
            tot_prod = data.get("total_products", 0)
            low_stock = data.get("low_stock_count", 0)
            exp_soon = data.get("expiring_soon_count", 0)
            self.cards["total_products"].configure(text=f"{tot_prod} Item")
            exp_str = f" | Exp: {exp_soon}" if exp_soon > 0 else ""
            self.cards["stock_sub"].configure(
                text=f"Kritis: {low_stock}{exp_str}"
            )

            # 6. Update Card 6: Shifts
            act_shifts = data.get("active_shifts", 0)
            station_id = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
            self.cards["active_shifts"].configure(text=f"{act_shifts} Sesi Shift")
            self.cards["shift_sub"].configure(text=f"Station: {station_id} (Online)")

            # 7. Draw Linear Hourly Chart
            hourly_list = data.get("hourly_sales", [])
            self.after(50, lambda: self._draw_hourly_chart(hourly_list))

            # 8. Render Category Breakdown
            cat_list = data.get("category_sales", [])
            self._render_category_breakdown(cat_list, today_sales)

            # 8. Update Top Selling Table
            for row in self.tree_top.get_children():
                self.tree_top.delete(row)
            for i, p in enumerate(data.get("top_selling_products", []), start=1):
                self.tree_top.insert("", "end", values=(
                    f"#{i}",
                    p.get("barcode", "-"),
                    p.get("name", "-"),
                    p.get("category", "Umum"),
                    f"{p.get('total_sold', 0)} pcs",
                    format_rupiah(p.get("revenue", 0))
                ))

            # 9. Update Recent Transactions Table
            for row in self.tree_recent.get_children():
                self.tree_recent.delete(row)
            for t in data.get("recent_transactions", []):
                self.tree_recent.insert("", "end", values=(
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
            logger.error(f"[Dashboard] Gagal memuat ringkasan KPI bisnis: {err}")
            messagebox.showerror("Gagal Memuat Dashboard", f"Gagal memuat data ringkasan KPI dashboard:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_error, root=self)
