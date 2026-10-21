import csv
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

from desktop.locale_id import get_today_wib
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_WARNING,
    FONT_CAPTION,
    FONT_NAME,
    FONT_SECTION,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator


class ReportDeadStockView(tk.Frame):
    """
    📦 View Laporan Barang Mati & Slow-Moving Inventory (Modal Tertahan).
    Menganalisis barang dengan persediaan fisik > 0 yang tidak bergerak selama N hari,
    disertai rekomendasi tindakan bisnis untuk membebaskan modal kerja toko.
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.raw_items = []
        self.filtered_items = []
        self.summary_data = {}
        self.is_loading = False

        self._build_ui()
        self.load_data()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Card
        head_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        head_card.pack(fill="x", pady=(SP_0, SP_10))

        head_inner = tk.Frame(head_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        head_inner.pack(fill="x")

        head_left = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        head_left.pack(side="left")

        tk.Label(
            head_left,
            text="ANALISIS BARANG MATI & SLOW-MOVING INVENTORY",
            font=FONT_SECTION,
            fg=COLOR_DANGER,
            bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            head_left,
            text="Identifikasi Persediaan Tertahan Tanpa Penjualan & Rekomendasi Tindakan (Clearance, Bundle Promo, Retur Supplier)",
            font=FONT_CAPTION,
            fg=TEXT_MUTED,
            bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(1, 0))

        head_right = tk.Frame(head_inner, bg=BG_SURFACE_CARD)
        head_right.pack(side="right")

        self.btn_export_csv = create_btn_outline(
            head_right, text="Ekspor CSV", size="sm", command=self._export_csv
        )
        self.btn_export_csv.pack(side="left", padx=(SP_0, SP_8))

        self.btn_refresh = create_btn_secondary(
            head_right, text="Segarkan Data", size="sm", command=self.load_data
        )
        self.btn_refresh.pack(side="left")

        # 2. Filter Bar Card
        filt_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        filt_card.pack(fill="x", pady=(SP_0, SP_10))

        filt_inner = tk.Frame(filt_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_8)
        filt_inner.pack(fill="x")

        tk.Label(filt_inner, text="Batas Umur Diam:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))

        self.cb_preset = ttk.Combobox(
            filt_inner,
            values=["> 30 Hari Tanpa Penjualan", "> 60 Hari Tanpa Penjualan", "> 90 Hari Tanpa Penjualan", "> 180 Hari Tanpa Penjualan"],
            state="readonly", width=26, font=(FONT_NAME, 9)
        )
        self.cb_preset.current(1)  # Default > 60 hari
        self.cb_preset.pack(side="left", padx=(SP_0, SP_8))

        create_btn_primary(
            filt_inner, text="Terapkan Filter", size="sm", command=self.load_data
        ).pack(side="left", padx=(SP_0, SP_12))

        # Search box
        tk.Label(filt_inner, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_8, SP_4))
        self.ent_search = ctk.CTkEntry(
            filt_inner, width=220, height=28, font=(FONT_NAME, 9),
            placeholder_text="Ketik SKU / Barcode / Nama...", corner_radius=4,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, border_width=1
        )
        self.ent_search.pack(side="left", padx=(SP_0, SP_6))
        self.ent_search.bind("<KeyRelease>", lambda e: self._apply_client_filter())

        # 3. KPI Summary Row Card
        kpi_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        kpi_card.pack(fill="x", pady=(SP_0, SP_10))

        kpi_grid = tk.Frame(kpi_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        kpi_grid.pack(fill="x")
        for i in range(4):
            kpi_grid.columnconfigure(i, weight=1)

        self.kpi_labels = {}
        cards_def = [
            (0, "TOTAL MODAL TERTAHAN", "capital", "Rp 0", COLOR_DANGER),
            (1, "SKU BARANG MATI", "skus", "0 SKU", COLOR_WARNING),
            (2, "TOTAL FISIK TERTAHAN", "qty", "0 Pcs", COLOR_BLUE),
            (3, "KATEGORI PALING TERTINGGI", "category", "-", COLOR_PRIMARY),
        ]
        for col, title, key, default_val, color in cards_def:
            box = tk.Frame(kpi_grid, bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1, padx=SP_10, pady=SP_6)
            box.grid(row=0, column=col, padx=SP_4, sticky="nsew")

            tk.Label(box, text=title, font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            lbl_val = tk.Label(box, text=default_val, font=(FONT_NAME, 11, "bold"), fg=color, bg=BG_INPUT_MUTED)
            lbl_val.pack(anchor="w", pady=(2, 0))
            self.kpi_labels[key] = lbl_val

        # 4. Table Card
        table_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(table_card, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_10)
        tree_box.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "category", "rack", "qty", "unit_cost", "trapped", "last_sold", "inactive", "action")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="#")
        self.tree.heading("barcode", text="Barcode / SKU")
        self.tree.heading("name", text="Nama Produk / Barang")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("rack", text="Rak / Lokasi")
        self.tree.heading("qty", text="Stok Fisik")
        self.tree.heading("unit_cost", text="Harga Pokok (HPP)")
        self.tree.heading("trapped", text="Modal Tertahan (Rp)")
        self.tree.heading("last_sold", text="Terakhir Terjual")
        self.tree.heading("inactive", text="Hari Diam")
        self.tree.heading("action", text="Rekomendasi Tindakan")

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=250, anchor="w")
        self.tree.column("category", width=110, anchor="w")
        self.tree.column("rack", width=80, anchor="center")
        self.tree.column("qty", width=65, anchor="center")
        self.tree.column("unit_cost", width=110, anchor="e")
        self.tree.column("trapped", width=125, anchor="e")
        self.tree.column("last_sold", width=105, anchor="center")
        self.tree.column("inactive", width=75, anchor="center")
        self.tree.column("action", width=190, anchor="w")

        setup_treeview_zebra_striping(self.tree)

        self.tree.tag_configure("tag_urgent", foreground=COLOR_DANGER, font=(FONT_NAME, 9, "bold"))
        self.tree.tag_configure("tag_warning", foreground=COLOR_AMBER)
        self.tree.tag_configure("tag_normal", foreground=TEXT_PRIMARY)

        sc_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        sc_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)

        self.tree.pack(side="top", fill="both", expand=True)
        sc_y.pack(side="right", fill="y", before=self.tree)
        sc_x.pack(side="bottom", fill="x")

        # 5. Table Paginator
        self.paginator = TablePaginator(table_card, on_page_changed_callback=self._render_table_page, page_size=25)
        self.paginator.frame.pack(fill="x", padx=SP_10, pady=(SP_0, SP_8))

    def load_data(self):
        if self.is_loading:
            return
        self.is_loading = True
        self.btn_refresh.configure(state="disabled")

        preset_text = self.cb_preset.get()
        if "> 30" in preset_text:
            days = 30
        elif "> 90" in preset_text:
            days = 90
        elif "> 180" in preset_text:
            days = 180
        else:
            days = 60

        store_id = client_config.get("store_id", 1)

        def _task():
            return api_client.get_dead_stock(store_id=store_id, days_threshold=days)

        def _on_done(res):
            self.is_loading = False
            self.btn_refresh.configure(state="normal")
            if not self.winfo_exists():
                return
            if not res or not isinstance(res, dict):
                messagebox.showerror("Gagal", "Gagal mengambil data Analisis Barang Mati dari server.", parent=self)
                return

            self.raw_items = res.get("items", [])
            self.summary_data = res.get("summary", {})
            self._update_kpi_cards()
            self._apply_client_filter()

        def _on_err(err):
            self.is_loading = False
            self.btn_refresh.configure(state="normal")
            if self.winfo_exists():
                messagebox.showerror("Error", f"Terjadi kesalahan saat memuat laporan:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _update_kpi_cards(self):
        s = self.summary_data
        tot_cap = s.get("total_trapped_capital", 0.0)
        tot_skus = s.get("total_dead_skus", 0)
        tot_qty = s.get("total_dead_qty", 0)
        top_cat = s.get("top_trapped_category", "-")

        self.kpi_labels["capital"].configure(text=format_rupiah(tot_cap))
        self.kpi_labels["skus"].configure(text=f"{tot_skus} SKU Tertahan")
        self.kpi_labels["qty"].configure(text=f"{tot_qty} Pcs Barang")
        self.kpi_labels["category"].configure(text=str(top_cat)[:18])

    def _apply_client_filter(self):
        q = self.ent_search.get().strip().lower()

        filtered = []
        for it in self.raw_items:
            if q:
                bcode = str(it.get("barcode") or "").lower()
                name = str(it.get("name") or "").lower()
                cat = str(it.get("category") or "").lower()
                rack = str(it.get("rack_code") or "").lower()
                if q not in bcode and q not in name and q not in cat and q not in rack:
                    continue
            filtered.append(it)

        self.filtered_items = filtered
        self.paginator.current_page = 1
        self._render_table_page()

    def _render_table_page(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_data, start_idx = self.paginator.get_slice(self.filtered_items)

        for idx, it in enumerate(page_data, start=start_idx + 1):
            days = it.get("days_inactive", 0)
            if days >= 90:
                tag = "tag_urgent"
            elif days >= 60:
                tag = "tag_warning"
            else:
                tag = "tag_normal"
            zebra = get_zebra_tag(idx)

            self.tree.insert(
                "", "end",
                values=(
                    idx,
                    it.get("barcode", "-"),
                    it.get("name", "-"),
                    it.get("category", "-"),
                    it.get("rack_code", "-"),
                    it.get("stock_qty", 0),
                    format_rupiah(it.get("unit_cost", 0.0)),
                    format_rupiah(it.get("trapped_capital", 0.0)),
                    it.get("last_sold_date", "-"),
                    f"{days} Hari",
                    it.get("recommendation", "-")
                ),
                tags=(zebra, tag)
            )

    def _export_csv(self):
        if not self.filtered_items:
            messagebox.showwarning("Perhatian", "Tidak ada data untuk diekspor!", parent=self)
            return

        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Ekspor Analisis Barang Mati ke CSV",
            defaultextension=".csv",
            initialfile=f"Analisis_Barang_Mati_{now_str}.csv",
            filetypes=[("CSV Files (*.csv)", "*.csv"), ("All Files (*.*)", "*.*")]
        )
        if not filepath:
            return

        try:
            with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow([
                    "No", "Barcode", "Nama Produk", "Kategori", "Rak", "Stok Fisik",
                    "Harga Pokok (HPP)", "Modal Tertahan", "Terakhir Terjual", "Hari Diam", "Rekomendasi Tindakan"
                ])
                for idx, it in enumerate(self.filtered_items, start=1):
                    writer.writerow([
                        idx,
                        it.get("barcode", ""),
                        it.get("name", ""),
                        it.get("category", ""),
                        it.get("rack_code", ""),
                        it.get("stock_qty", 0),
                        it.get("unit_cost", 0.0),
                        it.get("trapped_capital", 0.0),
                        it.get("last_sold_date", ""),
                        it.get("days_inactive", 0),
                        it.get("recommendation", "")
                    ])
            messagebox.showinfo("Sukses", f"Data berhasil diekspor ke:\n{filepath}", parent=self)
        except Exception as e:
            messagebox.showerror("Error", f"Gagal mengekspor data: {e}", parent=self)
