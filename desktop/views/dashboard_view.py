import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
from datetime import datetime

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_HEADER_WHITE,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_RED, COLOR_PURPLE,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    format_rupiah
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import create_btn_secondary

FONT_NAME = "Segoe UI"

class DashboardView(tk.Frame):
    """
    Halaman Dashboard Utama - Executive Analytics & Live Operational Reporting
    Full reporting cards, hourly sales trend charts, category distributions,
    dan tabel transaksi/produk terlaris real-time tanpa quick menu redundan.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN_CANVAS)
        self.main_app = main_app
        self.cards = {}
        self.hourly_data = []
        self.tooltip_window = None

        self._build_ui()

    def _build_ui(self):
        # Outer Scrollable Canvas Container
        canvas_bg = tk.Canvas(self, bg=BG_MAIN_CANVAS, highlightthickness=0)
        v_scrollbar = ttk.Scrollbar(self, orient="vertical", command=canvas_bg.yview)
        self.scroll_content = tk.Frame(canvas_bg, bg=BG_MAIN_CANVAS, padx=18, pady=12)

        self.scroll_content.bind(
            "<Configure>",
            lambda e: canvas_bg.configure(scrollregion=canvas_bg.bbox("all"))
        )
        canvas_win = canvas_bg.create_window((0, 0), window=self.scroll_content, anchor="nw")

        def _on_canvas_resize(event):
            canvas_bg.itemconfig(canvas_win, width=event.width)
        canvas_bg.bind("<Configure>", _on_canvas_resize)
        canvas_bg.configure(yscrollcommand=v_scrollbar.set)

        canvas_bg.pack(side="left", fill="both", expand=True)
        v_scrollbar.pack(side="right", fill="y")

        # --- 1. EXECUTIVE HEADER BANNER ---
        self._build_header_banner(self.scroll_content)

        # --- 2. 4 EXECUTIVE KPI SUMMARY CARDS ---
        self._build_kpi_metrics(self.scroll_content)

        # --- 3. CHARTS & ANALYTICS SECTION ---
        self._build_charts_section(self.scroll_content)

        # --- 4. DEEP OPERATIONAL REPORTING TABLES ---
        self._build_reporting_tables(self.scroll_content)

    def _build_header_banner(self, parent):
        header_card = tk.Frame(
            parent, bg="#ffffff",
            highlightbackground="#cbd5e1", highlightcolor="#cbd5e1", highlightthickness=1,
            padx=16, pady=12
        )
        header_card.pack(fill="x", pady=(0, 12))

        top_row = tk.Frame(header_card, bg="#ffffff")
        top_row.pack(fill="x")

        # Left Info
        info_left = tk.Frame(top_row, bg="#ffffff")
        info_left.pack(side="left", fill="x", expand=True)

        self.lbl_title = tk.Label(
            info_left, text="🏢 DASHBOARD EKSEKUTIF & LAPORAN REALTIME",
            font=(FONT_NAME, 13, "bold"), fg=BG_SIDEBAR_TEAL, bg="#ffffff"
        )
        self.lbl_title.pack(anchor="w")

        self.lbl_subinfo = tk.Label(
            info_left,
            text="Monitoring Penjualan, Tren Transaksi Kasir, Arus Kas & Analisis Inventori Toko",
            font=(FONT_NAME, 9), fg="#64748b", bg="#ffffff"
        )
        self.lbl_subinfo.pack(anchor="w", pady=(2, 0))

        # Right Action
        action_right = tk.Frame(top_row, bg="#ffffff")
        action_right.pack(side="right")

        self.lbl_last_sync = tk.Label(
            action_right, text="Diperbarui: -", font=(FONT_NAME, 8), fg="#94a3b8", bg="#ffffff"
        )
        self.lbl_last_sync.pack(side="left", padx=(0, 12))

        self.btn_refresh = create_btn_secondary(
            action_right, text="🔄 Segarkan Data", command=self.load_data
        )
        self.btn_refresh.pack(side="left")

    def _build_kpi_metrics(self, parent):
        tk.Label(
            parent, text="📊 INDIKATOR KINERJA UTAMA (KPI) HARI INI",
            font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg=BG_MAIN_CANVAS
        ).pack(anchor="w", pady=(0, 6))

        grid = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        grid.pack(fill="x", pady=(0, 12))

        # Card 1: Omset Penjualan
        c1 = self._create_metric_card(
            grid, "💰 OMSET PENJUALAN", "today_sales", "Rp 0", "#059669",
            sub_key="today_sales_sub", sub_default="0 Transaksi | Avg: Rp 0"
        )
        c1.grid(row=0, column=0, padx=3, pady=3, sticky="nsew")

        # Card 2: Metode Pembayaran
        c2 = self._create_metric_card(
            grid, "💳 METODE PEMBAYARAN", "pay_breakdown_title", "CASH / QRIS / EDC", "#0284c7",
            sub_key="pay_breakdown_sub", sub_default="Cash: Rp 0 | QRIS: Rp 0 | EDC: Rp 0"
        )
        c2.grid(row=0, column=1, padx=3, pady=3, sticky="nsew")

        # Card 3: Status Stok & Inventori
        c3 = self._create_metric_card(
            grid, "📦 STATUS PERSEDIAAN", "total_products", "0 Produk Aktif", "#008080",
            sub_key="stock_sub", sub_default="Stok Kritis: 0 | Label Pending: 0"
        )
        c3.grid(row=0, column=2, padx=3, pady=3, sticky="nsew")

        # Card 4: Sesi Kasir & Operasional
        c4 = self._create_metric_card(
            grid, "⏱️ OPERASIONAL KASIR", "active_shifts", "0 Shift Aktif", "#d97706",
            sub_key="shift_sub", sub_default="Toko: EMS SOFT | Station: POS-01"
        )
        c4.grid(row=0, column=3, padx=3, pady=3, sticky="nsew")

        for c in range(4):
            grid.columnconfigure(c, weight=1)

    def _create_metric_card(self, parent, title, main_key, default_val, accent_color, sub_key=None, sub_default=""):
        card = tk.Frame(
            parent, bg="#ffffff",
            highlightbackground="#cbd5e1", highlightcolor="#cbd5e1", highlightthickness=1,
            padx=12, pady=10
        )
        
        # Color accent strip
        strip = tk.Frame(card, bg=accent_color, height=3)
        strip.pack(fill="x", pady=(0, 6))

        tk.Label(
            card, text=title, font=(FONT_NAME, 8, "bold"), fg="#64748b", bg="#ffffff"
        ).pack(anchor="w")

        lbl_main = tk.Label(
            card, text=default_val, font=(FONT_NAME, 13, "bold"), fg=accent_color, bg="#ffffff"
        )
        lbl_main.pack(anchor="w", pady=(2, 2))
        self.cards[main_key] = lbl_main

        if sub_key:
            lbl_sub = tk.Label(
                card, text=sub_default, font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff"
            )
            lbl_sub.pack(anchor="w")
            self.cards[sub_key] = lbl_sub

        return card

    def _build_charts_section(self, parent):
        charts_row = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        charts_row.pack(fill="x", pady=(0, 12))

        # Left: Hourly Sales Trend Canvas (Chart)
        left_box = tk.LabelFrame(
            charts_row, text="  📈 GRAFIK TREN PENJUALAN PER JAM (HARI INI)  ",
            bg="#ffffff", fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 9, "bold"), padx=10, pady=8
        )
        left_box.pack(side="left", fill="both", expand=True, padx=(0, 6))

        self.chart_canvas = tk.Canvas(left_box, bg="#ffffff", height=170, highlightthickness=0)
        self.chart_canvas.pack(fill="both", expand=True)
        self.chart_canvas.bind("<Motion>", self._on_chart_hover)
        self.chart_canvas.bind("<Leave>", self._on_chart_leave)

        # Right: Category Distribution & Payment Mix
        right_box = tk.LabelFrame(
            charts_row, text="  🍩 KONTRIBUSI KATEGORI & PEMBAYARAN  ",
            bg="#ffffff", fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 9, "bold"), padx=10, pady=8, width=360
        )
        right_box.pack(side="right", fill="both", padx=(6, 0))
        right_box.pack_propagate(False)

        self.category_container = tk.Frame(right_box, bg="#ffffff")
        self.category_container.pack(fill="both", expand=True)

        self.lbl_cat_placeholder = tk.Label(
            self.category_container, text="Memuat data kategori...",
            font=(FONT_NAME, 8), fg="#94a3b8", bg="#ffffff"
        )
        self.lbl_cat_placeholder.pack(pady=20)

    def _build_reporting_tables(self, parent):
        split_frame = tk.Frame(parent, bg=BG_MAIN_CANVAS)
        split_frame.pack(fill="both", expand=True)

        # Left: Top 10 Best Selling Products
        top_box = tk.LabelFrame(
            split_frame, text="  🔥 10 PRODUK TERLARIS HARI INI  ",
            bg="#ffffff", fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 9, "bold"), padx=8, pady=8
        )
        top_box.pack(side="left", fill="both", expand=True, padx=(0, 6))

        cols_top = ("no", "barcode", "name", "category", "sold", "revenue")
        self.tree_top = ttk.Treeview(top_box, columns=cols_top, show="headings", selectmode="browse", height=8)
        self.tree_top.heading("no", text="#")
        self.tree_top.heading("barcode", text="Barcode")
        self.tree_top.heading("name", text="Nama Produk")
        self.tree_top.heading("category", text="Kategori")
        self.tree_top.heading("sold", text="Terjual")
        self.tree_top.heading("revenue", text="Total Omset")

        self.tree_top.column("no", width=30, anchor="center")
        self.tree_top.column("barcode", width=95, anchor="center")
        self.tree_top.column("name", width=180, anchor="w")
        self.tree_top.column("category", width=85, anchor="center")
        self.tree_top.column("sold", width=65, anchor="center")
        self.tree_top.column("revenue", width=95, anchor="e")

        sc_top = ttk.Scrollbar(top_box, orient="vertical", command=self.tree_top.yview)
        self.tree_top.configure(yscrollcommand=sc_top.set)
        self.tree_top.pack(side="left", fill="both", expand=True)
        sc_top.pack(side="right", fill="y")

        # Right: Recent 10 Transactions Live Feed
        recent_box = tk.LabelFrame(
            split_frame, text="  🕒 10 TRANSAKSI PENJUALAN TERAKHIR  ",
            bg="#ffffff", fg=BG_SIDEBAR_TEAL, font=(FONT_NAME, 9, "bold"), padx=8, pady=8
        )
        recent_box.pack(side="right", fill="both", expand=True, padx=(6, 0))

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
        self.tree_recent.column("time", width=55, anchor="center")
        self.tree_recent.column("cashier", width=65, anchor="center")
        self.tree_recent.column("cust", width=80, anchor="w")
        self.tree_recent.column("method", width=60, anchor="center")
        self.tree_recent.column("items", width=40, anchor="center")
        self.tree_recent.column("total", width=85, anchor="e")

        sc_rec = ttk.Scrollbar(recent_box, orient="vertical", command=self.tree_recent.yview)
        self.tree_recent.configure(yscrollcommand=sc_rec.set)
        self.tree_recent.pack(side="left", fill="both", expand=True)
        sc_rec.pack(side="right", fill="y")

    def _draw_hourly_chart(self, hourly_data):
        self.chart_canvas.delete("all")
        self.hourly_data = hourly_data
        self.bar_regions = []

        w = self.chart_canvas.winfo_width()
        h = self.chart_canvas.winfo_height()
        if w < 50 or h < 50:
            w, h = 580, 170

        pad_left = 55
        pad_right = 20
        pad_top = 20
        pad_bottom = 28

        chart_w = w - pad_left - pad_right
        chart_h = h - pad_top - pad_bottom

        max_sales = max([d.get("sales", 0.0) for d in hourly_data] + [100000.0])

        # Draw Grid lines (3 horizontal lines)
        for i in range(4):
            y = pad_top + chart_h * (i / 3)
            val = max_sales * (1 - i / 3)
            self.chart_canvas.create_line(pad_left, y, w - pad_right, y, fill="#f1f5f9", dash=(3, 3))
            
            val_text = f"Rp {int(val/1000)}k" if val >= 1000 else f"Rp {int(val)}"
            self.chart_canvas.create_text(
                pad_left - 8, y, text=val_text, font=(FONT_NAME, 7), fill="#94a3b8", anchor="e"
            )

        # Baseline
        self.chart_canvas.create_line(pad_left, pad_top + chart_h, w - pad_right, pad_top + chart_h, fill="#cbd5e1", width=1)

        n = len(hourly_data)
        if n == 0:
            return

        bar_slot = chart_w / n
        bar_w = max(10, bar_slot * 0.65)

        for i, item in enumerate(hourly_data):
            sales = item.get("sales", 0.0)
            cnt = item.get("count", 0)
            bar_height = (sales / max_sales) * chart_h if max_sales > 0 else 0
            cx = pad_left + i * bar_slot + bar_slot / 2
            x0 = cx - bar_w / 2
            x1 = cx + bar_w / 2
            y1 = pad_top + chart_h
            y0 = y1 - max(2, bar_height)

            # Color bar according to activity
            fill_color = "#059669" if sales > 0 else "#e2e8f0"
            outline_color = "#047857" if sales > 0 else "#cbd5e1"

            tag = f"bar_{i}"
            rect = self.chart_canvas.create_rectangle(x0, y0, x1, y1, fill=fill_color, outline=outline_color, tags=(tag, "bar"))
            self.bar_regions.append((x0, y0, x1, y1, item))

            # Hour label (every 2 hours to avoid overlap)
            hour_str = item.get("hour", "")
            if i % 2 == 0 or i == n - 1:
                self.chart_canvas.create_text(
                    cx, y1 + 12, text=hour_str, font=(FONT_NAME, 7, "bold"), fill="#64748b", anchor="center"
                )

    def _on_chart_hover(self, event):
        x, y = event.x, event.y
        hovered_item = None
        for x0, y0, x1, y1, item in getattr(self, "bar_regions", []):
            if x0 <= x <= x1 and min(y0, y1) - 10 <= y <= max(y0, y1) + 10:
                hovered_item = item
                break

        if hovered_item:
            sales_txt = format_rupiah(hovered_item.get("sales", 0))
            count_txt = f"{hovered_item.get('count', 0)} transaksi"
            text = f"Jam {hovered_item.get('hour')}\n{sales_txt}\n{count_txt}"
            self.chart_canvas.delete("tooltip")
            self.chart_canvas.create_rectangle(
                x + 10, y - 45, x + 120, y + 5, fill="#004d40", outline="#38bdf8", width=1, tags="tooltip"
            )
            self.chart_canvas.create_text(
                x + 65, y - 20, text=text, font=(FONT_NAME, 8, "bold"), fill="#ffffff", justify="center", tags="tooltip"
            )
        else:
            self.chart_canvas.delete("tooltip")

    def _on_chart_leave(self, event):
        self.chart_canvas.delete("tooltip")

    def _render_category_breakdown(self, category_sales, today_sales):
        for child in self.category_container.winfo_children():
            child.destroy()

        if not category_sales:
            tk.Label(
                self.category_container, text="Belum ada transaksi per kategori.",
                font=(FONT_NAME, 8, "italic"), fg="#94a3b8", bg="#ffffff"
            ).pack(pady=25)
            return

        total_base = sum(item.get("revenue", 0.0) for item in category_sales)
        if total_base <= 0:
            total_base = today_sales if today_sales > 0 else 1.0

        cat_colors = ["#059669", "#0284c7", "#7c3aed", "#d97706", "#dc2626", "#0891b2"]

        for i, item in enumerate(category_sales[:5]):
            cat_name = item.get("category", "Umum")
            rev = item.get("revenue", 0.0)
            pct = (rev / total_base * 100) if total_base > 0 else 0.0
            color = cat_colors[i % len(cat_colors)]

            row_frame = tk.Frame(self.category_container, bg="#ffffff")
            row_frame.pack(fill="x", pady=2)

            top_line = tk.Frame(row_frame, bg="#ffffff")
            top_line.pack(fill="x")

            tk.Label(
                top_line, text=f"• {cat_name}", font=(FONT_NAME, 8, "bold"), fg="#1e293b", bg="#ffffff"
            ).pack(side="left")

            tk.Label(
                top_line, text=f"{format_rupiah(rev)} ({pct:.1f}%)", font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff"
            ).pack(side="right")

            # Mini Progress bar
            bar_bg = tk.Frame(row_frame, bg="#f1f5f9", height=5)
            bar_bg.pack(fill="x", pady=(2, 4))
            bar_fill = tk.Frame(bar_bg, bg=color, height=5)
            bar_fill.place(relx=0, rely=0, relwidth=max(0.02, min(1.0, pct / 100)), relheight=1.0)

    def load_data(self):
        user = self.main_app.current_user
        if user:
            store_name = client_config.get("store_name", "EMS SOFT")
            station = client_config.get("station_id", "POS-01")
            self.lbl_title.configure(text=f"🏢 {store_name.upper()} - DASHBOARD EKSEKUTIF & ANALITIK")
            self.lbl_subinfo.configure(
                text=f"Station Aktif: {station} | Operator: {user['full_name']} ({user['role'].upper()}) | Live Monitoring"
            )

        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_dashboard_summary(store_id=store_id)

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return

            now_str = datetime.now().strftime("%H:%M:%S")
            self.lbl_last_sync.configure(text=f"Diperbarui: {now_str} WIB")

            today_sales = data.get("today_sales", 0.0)
            today_trxs = data.get("today_transactions", 0)
            avg_basket = data.get("avg_basket_size", 0.0)

            # 1. Update Card 1: Omset
            self.cards["today_sales"].configure(text=format_rupiah(today_sales))
            self.cards["today_sales_sub"].configure(
                text=f"{today_trxs} Transaksi | Rata-rata: {format_rupiah(avg_basket)}/Trx"
            )

            # 2. Update Card 2: Payment
            cash_val = data.get("today_cash", 0)
            qris_val = data.get("today_qris", 0)
            edc_val = data.get("today_edc", 0)
            self.cards["pay_breakdown_title"].configure(text=f"Tunai: {format_rupiah(cash_val)}")
            self.cards["pay_breakdown_sub"].configure(
                text=f"QRIS: {format_rupiah(qris_val)} | EDC: {format_rupiah(edc_val)}"
            )

            # 3. Update Card 3: Stock
            tot_prod = data.get("total_products", 0)
            low_stock = data.get("low_stock_count", 0)
            pending_tags = data.get("pending_price_tags", 0)
            self.cards["total_products"].configure(text=f"{tot_prod} Item Aktif")
            self.cards["stock_sub"].configure(
                text=f"⚠️ Stok Kritis: {low_stock} Item | Label: {pending_tags} Antrean"
            )

            # 4. Update Card 4: Shifts
            act_shifts = data.get("active_shifts", 0)
            self.cards["active_shifts"].configure(text=f"{act_shifts} Sesi Shift Kasir")
            self.cards["shift_sub"].configure(text=f"Status: Terkoneksi ke Server Cloud / Lokal")

            # 5. Draw Hourly Chart
            hourly_list = data.get("hourly_sales", [])
            self.after(50, lambda: self._draw_hourly_chart(hourly_list))

            # 6. Render Category Breakdown
            cat_list = data.get("category_sales", [])
            self._render_category_breakdown(cat_list, today_sales)

            # 7. Update Top Selling Table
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

            # 8. Update Recent Transactions Table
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

        run_in_background(_fetch, on_done=_update_ui, root=self)
