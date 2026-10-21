import csv
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk

from desktop.locale_id import get_today_wib, format_date_id
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_PRIMARY,
    COLOR_SKY_DARK,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_CAPTION,
    FONT_NAME,
    FONT_SECTION,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator


class ReportProductABCView(tk.Frame):
    """
    📊 View Laporan Analisis Pareto ABC & Kontribusi Margin Produk.
    Menganalisis kontribusi omset dan margin laba kotor per SKU barang untuk pengambilan keputusan merchandising:
    - Kelas A: Produk pilar utama (80% omset toko)
    - Kelas B: Produk pendukung (15% omset toko)
    - Kelas C: Produk ekor panjang / long-tail (5% omset toko)
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.raw_items = []
        self.filtered_items = []
        self.summary_data = {}
        self.is_loading = False

        self._build_ui()
        self._init_defaults()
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
            text="ANALISIS PARETO ABC & KONTRIBUSI MARGIN PRODUK",
            font=FONT_SECTION,
            fg=COLOR_PRIMARY,
            bg=BG_SURFACE_CARD
        ).pack(anchor="w")

        tk.Label(
            head_left,
            text="Klasifikasi Kontribusi Omset & Laba Kotor: Kelas A (Pilar 80%), Kelas B (Pendukung 15%), Kelas C (Long-Tail 5%)",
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

        tk.Label(filt_inner, text="Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_6))

        self.ent_start_date = ctk.CTkEntry(
            filt_inner, width=95, height=28, font=(FONT_NAME, 9),
            corner_radius=4, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, border_width=1
        )
        self.ent_start_date.pack(side="left", padx=(SP_0, SP_2))

        create_btn_outline(
            filt_inner, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(self, target_entry=self.ent_start_date, companion_entry=self.ent_end_date)
        ).pack(side="left", padx=(SP_0, SP_4))

        tk.Label(filt_inner, text="s.d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)

        self.ent_end_date = ctk.CTkEntry(
            filt_inner, width=95, height=28, font=(FONT_NAME, 9),
            corner_radius=4, fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY,
            border_color=BORDER_DEFAULT, border_width=1
        )
        self.ent_end_date.pack(side="left", padx=(SP_0, SP_2))

        create_btn_outline(
            filt_inner, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(self, target_entry=self.ent_end_date, companion_entry=self.ent_start_date)
        ).pack(side="left", padx=(SP_0, SP_8))

        create_btn_primary(
            filt_inner, text="Terapkan Filter", size="sm", command=self.load_data
        ).pack(side="left", padx=(SP_0, SP_8))

        # Filter Kelas ABC
        tk.Label(filt_inner, text="Kelas:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_8, SP_4))
        self.cb_class = ttk.Combobox(filt_inner, values=["Semua Kelas", "Kelas A (80%)", "Kelas B (15%)", "Kelas C (5%)"], state="readonly", width=14, font=(FONT_NAME, 9))
        self.cb_class.current(0)
        self.cb_class.bind("<<ComboboxSelected>>", lambda e: self._apply_client_filter())
        self.cb_class.pack(side="left", padx=(SP_0, SP_10))

        # Search box
        tk.Label(filt_inner, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_4, SP_4))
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
        for i in range(5):
            kpi_grid.columnconfigure(i, weight=1)

        self.kpi_labels = {}
        cards_def = [
            (0, "TOTAL OMSET PENJUALAN", "sales", "Rp 0", COLOR_PRIMARY),
            (1, "PPN TERPUNGUT (KELUARAN)", "tax", "Rp 0", COLOR_BLUE),
            (2, "LABA KOTOR & MARGIN", "profit", "Rp 0 (0.0%)", COLOR_SUCCESS),
            (3, "PRODUK KELAS A (PILAR)", "class_a", "0 SKU (0%)", COLOR_BLUE),
            (4, "PRODUK KELAS B & C", "class_bc", "0 SKU (0%)", COLOR_WARNING),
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

        cols = ("no", "abc", "barcode", "name", "category", "unit", "qty", "sales", "tax", "cogs", "profit", "margin", "cum_pct")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse")

        self.tree.heading("no", text="#")
        self.tree.heading("abc", text="Kelas")
        self.tree.heading("barcode", text="Barcode / SKU")
        self.tree.heading("name", text="Nama Produk / Barang")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("qty", text="Qty Jual")
        self.tree.heading("sales", text="Omset Penjualan")
        self.tree.heading("tax", text="PPN (Rp)")
        self.tree.heading("cogs", text="Total HPP")
        self.tree.heading("profit", text="Laba Kotor")
        self.tree.heading("margin", text="Margin %")
        self.tree.heading("cum_pct", text="Kumulatif %")

        self.tree.column("no", width=36, anchor="center")
        self.tree.column("abc", width=55, anchor="center")
        self.tree.column("barcode", width=120, anchor="w")
        self.tree.column("name", width=230, anchor="w")
        self.tree.column("category", width=100, anchor="w")
        self.tree.column("unit", width=55, anchor="center")
        self.tree.column("qty", width=65, anchor="center")
        self.tree.column("sales", width=115, anchor="e")
        self.tree.column("tax", width=100, anchor="e")
        self.tree.column("cogs", width=110, anchor="e")
        self.tree.column("profit", width=110, anchor="e")
        self.tree.column("margin", width=70, anchor="center")
        self.tree.column("cum_pct", width=80, anchor="center")

        setup_treeview_zebra_striping(self.tree)

        # Style tags for ABC classes
        self.tree.tag_configure("tag_a", foreground=COLOR_PRIMARY, font=(FONT_NAME, 9, "bold"))
        self.tree.tag_configure("tag_b", foreground=COLOR_SKY_DARK)
        self.tree.tag_configure("tag_c", foreground=TEXT_PLACEHOLDER)

        sc_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        sc_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sc_y.set, xscrollcommand=sc_x.set)

        self.tree.pack(side="top", fill="both", expand=True)
        sc_y.pack(side="right", fill="y", before=self.tree)
        sc_x.pack(side="bottom", fill="x")

        # 5. Table Paginator
        self.paginator = TablePaginator(table_card, on_page_changed_callback=self._render_table_page, page_size=25)
        self.paginator.frame.pack(fill="x", padx=SP_10, pady=(SP_0, SP_8))

    def _init_defaults(self):
        today = get_today_wib()
        first_day = today.replace(day=1)
        self.ent_start_date.delete(0, "end")
        self.ent_start_date.insert(0, first_day.strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, "end")
        self.ent_end_date.insert(0, today.strftime("%Y-%m-%d"))

    def load_data(self):
        if self.is_loading:
            return
        self.is_loading = True
        self.btn_refresh.configure(state="disabled")

        s_date = self.ent_start_date.get().strip()
        e_date = self.ent_end_date.get().strip()
        store_id = client_config.get("store_id", 1)

        def _task():
            return api_client.get_abc_analysis(store_id=store_id, start_date=s_date, end_date=e_date)

        def _on_done(res):
            self.is_loading = False
            self.btn_refresh.configure(state="normal")
            if not self.winfo_exists():
                return
            if not res or not isinstance(res, dict):
                messagebox.showerror("Gagal", "Gagal mengambil data Analisis Pareto ABC dari server.", parent=self)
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
        tot_sales = s.get("total_sales", 0.0)
        tot_tax = s.get("total_tax", 0.0)
        tot_profit = s.get("total_profit", 0.0)
        margin_pct = s.get("overall_margin_pct", 0.0)
        ca_count = s.get("class_a_count", 0)
        ca_pct = s.get("class_a_pct", 0.0)
        cb_count = s.get("class_b_count", 0)
        cc_count = s.get("class_c_count", 0)
        cbc_pct = round(100.0 - ca_pct, 1)

        self.kpi_labels["sales"].configure(text=format_rupiah(tot_sales))
        self.kpi_labels["tax"].configure(text=format_rupiah(tot_tax))
        self.kpi_labels["profit"].configure(text=f"{format_rupiah(tot_profit)} ({margin_pct:.1f}%)")
        self.kpi_labels["class_a"].configure(text=f"{ca_count} SKU ({ca_pct:.1f}% Omset)")
        self.kpi_labels["class_bc"].configure(text=f"{cb_count + cc_count} SKU ({cbc_pct:.1f}% Omset)")

    def _apply_client_filter(self):
        q = self.ent_search.get().strip().lower()
        sel_class = self.cb_class.get()

        target_class = None
        if "Kelas A" in sel_class:
            target_class = "A"
        elif "Kelas B" in sel_class:
            target_class = "B"
        elif "Kelas C" in sel_class:
            target_class = "C"

        filtered = []
        for it in self.raw_items:
            if target_class and it.get("abc_class") != target_class:
                continue
            if q:
                bcode = str(it.get("barcode") or "").lower()
                name = str(it.get("name") or "").lower()
                cat = str(it.get("category") or "").lower()
                if q not in bcode and q not in name and q not in cat:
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
            abc = it.get("abc_class", "C")
            tag_class = f"tag_{abc.lower()}"
            zebra = get_zebra_tag(idx)

            self.tree.insert(
                "", "end",
                values=(
                    idx,
                    f"Kelas {abc}",
                    it.get("barcode", "-"),
                    it.get("name", "-"),
                    it.get("category", "-"),
                    it.get("unit", "-"),
                    it.get("qty_sold", 0),
                    format_rupiah(it.get("gross_sales", 0.0)),
                    format_rupiah(it.get("total_tax", 0.0)),
                    format_rupiah(it.get("total_cogs", 0.0)),
                    format_rupiah(it.get("gross_profit", 0.0)),
                    f"{it.get('margin_pct', 0.0):.1f}%",
                    f"{it.get('cum_pct', 0.0):.1f}%"
                ),
                tags=(zebra, tag_class)
            )

    def _export_csv(self):
        if not self.filtered_items:
            messagebox.showwarning("Perhatian", "Tidak ada data untuk diekspor!", parent=self)
            return

        now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Ekspor Analisis Pareto ABC ke CSV",
            defaultextension=".csv",
            initialfile=f"Analisis_Pareto_ABC_{now_str}.csv",
            filetypes=[("CSV Files (*.csv)", "*.csv"), ("All Files (*.*)", "*.*")]
        )
        if not filepath:
            return

        try:
            with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow([
                    "No", "Kelas ABC", "Barcode", "Nama Produk", "Kategori", "Satuan",
                    "Qty Terjual", "Omset Penjualan", "PPN (Rp)", "Total HPP", "Laba Kotor", "Margin %", "Kumulatif %"
                ])
                for idx, it in enumerate(self.filtered_items, start=1):
                    writer.writerow([
                        idx,
                        f"Kelas {it.get('abc_class')}",
                        it.get("barcode", ""),
                        it.get("name", ""),
                        it.get("category", ""),
                        it.get("unit", ""),
                        it.get("qty_sold", 0),
                        it.get("gross_sales", 0.0),
                        it.get("total_tax", 0.0),
                        it.get("total_cogs", 0.0),
                        it.get("gross_profit", 0.0),
                        it.get("margin_pct", 0.0),
                        it.get("cum_pct", 0.0)
                    ])
            messagebox.showinfo("Sukses", f"Data berhasil diekspor ke:\n{filepath}", parent=self)
        except Exception as e:
            messagebox.showerror("Error", f"Gagal mengekspor data: {e}", parent=self)
