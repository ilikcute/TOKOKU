import tkinter as tk
from tkinter import ttk
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_RED, COLOR_PURPLE,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config

class DashboardView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN_CANVAS)
        self.main_app = main_app
        self.cards = {}

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN_CANVAS, padx=18, pady=12)
        container.pack(fill="both", expand=True)

        # --- 1. WELCOME BANNER CARD ---
        welcome_card = ctk.CTkFrame(container, fg_color="#ffffff", corner_radius=8, border_width=1, border_color="#cbd5e1")
        welcome_card.pack(fill="x", pady=(0, 12))

        top_welcome = ctk.CTkFrame(welcome_card, fg_color="transparent")
        top_welcome.pack(fill="x", padx=16, pady=(10, 2))

        self.lbl_welcome = tk.Label(
            top_welcome, text="SELAMAT DATANG DI SISTEM POS & INVENTORI",
            font=(FONT_NAME, 13, "bold"), fg=BG_SIDEBAR_TEAL, bg="#ffffff"
        )
        self.lbl_welcome.pack(side="left")

        self.btn_refresh = ctk.CTkButton(
            top_welcome, text="🔄 Segarkan Data", font=(FONT_NAME, 10, "bold"),
            fg_color="#f1f5f9", hover_color="#e2e8f0", text_color="#0f172a",
            border_width=1, border_color="#cbd5e1",
            corner_radius=6, height=28, width=120, cursor="hand2", command=self.load_data
        )
        self.btn_refresh.pack(side="right")

        self.lbl_subwelcome = tk.Label(
            welcome_card, text="Silakan pilih menu operasional di bawah atau gunakan tombol menu di bilah navigasi kiri.",
            font=FONT_REGULAR, fg="#475569", bg="#ffffff"
        )
        self.lbl_subwelcome.pack(anchor="w", padx=16, pady=(0, 10))

        # --- 2. QUICK ACTION TILES (MAIN MENU SHORTCUTS) ---
        tk.Label(container, text="📌 MENU UTAMA OPERASIONAL CEPAT", font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg=BG_MAIN_CANVAS).pack(anchor="w", pady=(0, 6))

        tiles_frame = tk.Frame(container, bg=BG_MAIN_CANVAS)
        tiles_frame.pack(fill="x", pady=(0, 12))

        menu_tiles = [
            ("⚡ KASIR POS [F1]", "Layar transaksi kasir, scan barcode & checkout", "#059669", "#047857", lambda: self.main_app.switch_to_tab("pos")),
            ("⏱️ SESI SHIFT", "Buka/tutup shift kasir & cetak X-Report", "#0284c7", "#0369a1", lambda: self.main_app.switch_to_tab("shift")),
            ("📦 INVENTORI & RAK", "Stok gudang vs rak display & replenishment", "#008080", "#006666", lambda: self.main_app.switch_to_tab("inventory")),
            ("🗂️ MASTER DATA", "Kelola produk, kategori, satuan, rak & promosi", "#7c3aed", "#6d28d9", lambda: self.main_app.switch_to_tab("master_data")),
            ("🏷️ LABEL HARGA", "Antrean cetak price tag rak display", "#d97706", "#b45309", lambda: self.main_app.switch_to_tab("pricetag")),
            ("📊 TUTUP HARI (EOD)", "Konsolidasi harian Z-Report & lock data", "#dc2626", "#b91c1c", lambda: self.main_app.switch_to_tab("eod")),
        ]

        for i, (title, desc, color, hover_c, cmd) in enumerate(menu_tiles):
            card = ctk.CTkFrame(tiles_frame, fg_color="#ffffff", corner_radius=8, border_width=1, border_color="#cbd5e1")
            card.grid(row=0, column=i, padx=3, pady=2, sticky="nsew")

            # Colored Indicator Line
            ind = ctk.CTkFrame(card, fg_color=color, height=4, corner_radius=2)
            ind.pack(fill="x", padx=8, pady=(8, 6))

            lbl_t = tk.Label(card, text=title, font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff")
            lbl_t.pack(anchor="w", padx=10)

            lbl_d = tk.Label(card, text=desc, font=(FONT_NAME, 8), fg="#64748b", bg="#ffffff", wraplength=145, justify="left")
            lbl_d.pack(anchor="w", padx=10, pady=(3, 8))

            btn_go = ctk.CTkButton(
                card, text="Buka Menu ➔", font=(FONT_NAME, 9, "bold"),
                fg_color=color, hover_color=hover_c, text_color="#ffffff",
                corner_radius=6, height=26, cursor="hand2", command=cmd
            )
            btn_go.pack(anchor="w", padx=10, pady=(0, 8))

            tiles_frame.columnconfigure(i, weight=1)

        # --- 3. REALTIME KPI METRICS ---
        tk.Label(container, text="📊 RINGKASAN OMSET & TRANSAKSI HARI INI", font=(FONT_NAME, 10, "bold"), fg="#0f172a", bg=BG_MAIN_CANVAS).pack(anchor="w", pady=(0, 6))

        kpi_grid = tk.Frame(container, bg=BG_MAIN_CANVAS)
        kpi_grid.pack(fill="x", pady=(0, 12))

        kpis = [
            ("OMSET PENJUALAN", "today_sales", "#059669"),
            ("TOTAL TRANSAKSI", "today_trxs", "#0f172a"),
            ("PENERIMAAN CASH", "today_cash", "#0f172a"),
            ("PENERIMAAN QRIS", "today_qris", "#0284c7"),
            ("PENERIMAAN EDC", "today_edc", "#d97706"),
            ("KASIR AKTIF", "active_shifts", "#008080"),
            ("STOK KRITIS", "low_stock", "#dc2626"),
            ("LABEL PENDING", "pending_tags", "#d97706"),
        ]

        for i, (title, key, color) in enumerate(kpis):
            box = ctk.CTkFrame(kpi_grid, fg_color="#ffffff", corner_radius=6, border_width=1, border_color="#cbd5e1")
            row, col = divmod(i, 4)
            box.grid(row=row, column=col, padx=3, pady=3, sticky="nsew")

            tk.Label(box, text=title, font=FONT_SMALL, fg="#64748b", bg="#ffffff").pack(anchor="w", padx=10, pady=(6, 0))
            lbl_val = tk.Label(box, text="-", font=(FONT_NAME, 12, "bold"), fg=color, bg="#ffffff")
            lbl_val.pack(anchor="w", padx=10, pady=(2, 6))
            self.cards[key] = lbl_val

        for c in range(4):
            kpi_grid.columnconfigure(c, weight=1)

        # --- 4. TOP PRODUCTS & RECENT TRANSACTIONS ---
        split_frame = tk.Frame(container, bg=BG_MAIN_CANVAS)
        split_frame.pack(fill="both", expand=True)

        # Left: Top 5 Products
        top_box = tk.LabelFrame(split_frame, text="  🔥 5 PRODUK TERLARIS  ", bg="#ffffff", fg=BG_SIDEBAR_TEAL, font=FONT_SUBTITLE, padx=8, pady=8)
        top_box.pack(side="left", fill="both", expand=True, padx=(0, 6))

        cols_top = ("no", "name", "sold", "revenue")
        self.tree_top = ttk.Treeview(top_box, columns=cols_top, show="headings", selectmode="none", height=5)
        self.tree_top.heading("no", text="#")
        self.tree_top.heading("name", text="Produk")
        self.tree_top.heading("sold", text="Terjual")
        self.tree_top.heading("revenue", text="Omset")

        self.tree_top.column("no", width=30, anchor="center")
        self.tree_top.column("name", width=180, anchor="w")
        self.tree_top.column("sold", width=70, anchor="center")
        self.tree_top.column("revenue", width=100, anchor="e")
        self.tree_top.pack(fill="both", expand=True)

        # Right: Recent 5 Transactions
        recent_box = tk.LabelFrame(split_frame, text="  🕒 5 TRANSAKSI TERAKHIR  ", bg="#ffffff", fg=BG_SIDEBAR_TEAL, font=FONT_SUBTITLE, padx=8, pady=8)
        recent_box.pack(side="right", fill="both", expand=True, padx=(6, 0))

        cols_rec = ("trx_no", "time", "cust", "method", "total")
        self.tree_recent = ttk.Treeview(recent_box, columns=cols_rec, show="headings", selectmode="none", height=5)
        self.tree_recent.heading("trx_no", text="No. Trx")
        self.tree_recent.heading("time", text="Waktu")
        self.tree_recent.heading("cust", text="Pelanggan")
        self.tree_recent.heading("method", text="Metode")
        self.tree_recent.heading("total", text="Total")

        self.tree_recent.column("trx_no", width=130, anchor="w")
        self.tree_recent.column("time", width=65, anchor="center")
        self.tree_recent.column("cust", width=80, anchor="w")
        self.tree_recent.column("method", width=65, anchor="center")
        self.tree_recent.column("total", width=90, anchor="e")
        self.tree_recent.pack(fill="both", expand=True)

    def load_data(self):
        user = self.main_app.current_user
        if user:
            self.lbl_welcome.configure(text=f"SELAMAT DATANG, {user['full_name'].upper()}!")
            store_name = client_config.get("store_name", "EMS SOFT")
            station = client_config.get("station_id", "POS-01")
            self.lbl_subwelcome.configure(text=f"Station Aktif: {station} | Toko: {store_name} | Hak Akses: {user['role'].upper()}")

        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_dashboard_summary(store_id=store_id)

        def _update_ui(data):
            if not data or not self.winfo_exists():
                return
            self.cards["today_sales"].configure(text=format_rupiah(data.get("today_sales", 0)))
            self.cards["today_trxs"].configure(text=f"{data.get('today_transactions', 0)} Trx")
            self.cards["today_cash"].configure(text=format_rupiah(data.get("today_cash", 0)))
            self.cards["today_qris"].configure(text=format_rupiah(data.get("today_qris", 0)))
            self.cards["today_edc"].configure(text=format_rupiah(data.get("today_edc", 0)))
            self.cards["active_shifts"].configure(text=f"{data.get('active_shifts', 0)} Aktif")
            self.cards["low_stock"].configure(text=f"{data.get('low_stock_count', 0)} Produk")
            self.cards["pending_tags"].configure(text=f"{data.get('pending_price_tags', 0)} Label")

            # Top selling
            for row in self.tree_top.get_children():
                self.tree_top.delete(row)
            for i, p in enumerate(data.get("top_selling_products", []), start=1):
                self.tree_top.insert("", "end", values=(
                    f"#{i}",
                    p["name"],
                    f"{p['total_sold']} pcs",
                    format_rupiah(p["revenue"])
                ))

            # Recent trxs
            for row in self.tree_recent.get_children():
                self.tree_recent.delete(row)
            for t in data.get("recent_transactions", []):
                self.tree_recent.insert("", "end", values=(
                    t["transaction_no"],
                    t["time"],
                    t["customer"],
                    t["method"],
                    format_rupiah(t["grand_total"])
                ))

        run_in_background(_fetch, on_done=_update_ui, root=self)

FONT_NAME = "Segoe UI"
