import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE, COLOR_PURPLE_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config

class MasterDataView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.products = []
        self.categories = []
        self.racks = []
        self.promotions = []
        self.units = ["PCS", "BKS", "BTL", "KOTAK", "SAK", "POUCH", "KG", "GRAM", "LTR", "PACK", "DUS", "RENCENG", "CUP"]

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=18, pady=15)
        container.pack(fill="both", expand=True)

        # Header Title Card
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(header, text="🗂️ MASTER DATA MANAGEMENT (PRODUK, KATEGORI, RAK, SATUAN & PROMOSI)", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)
        
        btn_refresh_all = ctk.CTkButton(
            header, text="🔄 Segarkan Seluruh Data", font=(FONT_NAME, 10, "bold"),
            fg_color=BG_INPUT_MUTED, hover_color="#cbd5e1", text_color=TEXT_PRIMARY,
            border_width=1, border_color=BORDER_DEFAULT,
            corner_radius=6, height=30, cursor="hand2", command=self.load_all_data
        )
        btn_refresh_all.pack(side="right", padx=15, pady=8)

        # Sub-Notebook for Master Data
        self.sub_notebook = ttk.Notebook(container)
        self.sub_notebook.pack(fill="both", expand=True)

        # Tab 1: Master Produk & Satuan
        self.tab_product = tk.Frame(self.sub_notebook, bg=BG_MAIN, padx=10, pady=10)
        self._build_product_tab()

        # Tab 2: Master Kategori
        self.tab_category = tk.Frame(self.sub_notebook, bg=BG_MAIN, padx=10, pady=10)
        self._build_category_tab()

        # Tab 3: Master Rak & Shelves
        self.tab_rack = tk.Frame(self.sub_notebook, bg=BG_MAIN, padx=10, pady=10)
        self._build_rack_tab()

        # Tab 4: Master Promosi & Diskon
        self.tab_promo = tk.Frame(self.sub_notebook, bg=BG_MAIN, padx=10, pady=10)
        self._build_promo_tab()

        self.sub_notebook.add(self.tab_product, text="  📦 Master Produk & Satuan  ")
        self.sub_notebook.add(self.tab_category, text="  📁 Master Kategori  ")
        self.sub_notebook.add(self.tab_rack, text="  🗄️ Master Rak Display & Gudang  ")
        self.sub_notebook.add(self.tab_promo, text="  🎁 Master Promosi & Diskon  ")

        self.sub_notebook.bind("<<NotebookTabChanged>>", self._on_subtab_changed)

    # =========================================================================
    # TAB 1: MASTER PRODUK & SATUAN
    # =========================================================================
    def _build_product_tab(self):
        bar = ctk.CTkFrame(self.tab_product, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar, text="Cari:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(12, 4), pady=8)
        self.ent_search_prod = ctk.CTkEntry(
            bar, placeholder_text="Filter barcode/nama...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=180
        )
        self.ent_search_prod.pack(side="left", padx=(0, 15))
        self.ent_search_prod.bind("<KeyRelease>", lambda e: self._render_products())
        attach_focus_lifecycle(self.ent_search_prod)

        btn_add = ctk.CTkButton(
            bar, text="➕ Tambah Produk Baru", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_add_product_dialog
        )
        btn_add.pack(side="left", padx=4)

        btn_edit = ctk.CTkButton(
            bar, text="✏️ Edit Produk", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_BLUE, hover_color=COLOR_BLUE_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_edit_product_dialog
        )
        btn_edit.pack(side="left", padx=4)

        btn_del = ctk.CTkButton(
            bar, text="🗑️ Hapus Produk", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self._delete_selected_product
        )
        btn_del.pack(side="left", padx=4)

        tree_card = ctk.CTkFrame(self.tab_product, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "sku", "barcode", "name", "category", "unit", "buy_price", "sell_price", "min_disp", "min_wh")
        self.tree_prod = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree_prod.heading("no", text="No.")
        self.tree_prod.heading("sku", text="SKU / Kode")
        self.tree_prod.heading("barcode", text="Barcode")
        self.tree_prod.heading("name", text="Nama Produk")
        self.tree_prod.heading("category", text="Kategori")
        self.tree_prod.heading("unit", text="Satuan")
        self.tree_prod.heading("buy_price", text="Harga Beli")
        self.tree_prod.heading("sell_price", text="Harga Jual")
        self.tree_prod.heading("min_disp", text="Min Display")
        self.tree_prod.heading("min_wh", text="Min Gudang")

        self.tree_prod.column("no", width=38, anchor="center")
        self.tree_prod.column("sku", width=90, anchor="w")
        self.tree_prod.column("barcode", width=120, anchor="w")
        self.tree_prod.column("name", width=220, anchor="w")
        self.tree_prod.column("category", width=110, anchor="w")
        self.tree_prod.column("unit", width=60, anchor="center")
        self.tree_prod.column("buy_price", width=95, anchor="e")
        self.tree_prod.column("sell_price", width=100, anchor="e")
        self.tree_prod.column("min_disp", width=80, anchor="center")
        self.tree_prod.column("min_wh", width=80, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_prod.yview)
        self.tree_prod.configure(yscrollcommand=scroll_y.set)

        self.tree_prod.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator_prod = TablePaginator(tree_card, self._render_products, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_prod.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def _render_products(self):
        q = self.ent_search_prod.get().strip().lower()
        for row in self.tree_prod.get_children():
            self.tree_prod.delete(row)

        filtered = []
        for p in self.products:
            if q and q not in p["name"].lower() and q not in p["barcode"] and q not in p.get("sku", "").lower():
                continue
            filtered.append(p)

        page_items, start_idx = self.paginator_prod.get_slice(filtered)

        for idx, p in enumerate(page_items):
            self.tree_prod.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p.get("sku", "-"),
                p["barcode"],
                p["name"],
                p.get("category_name", "-"),
                p.get("unit", "PCS"),
                format_rupiah(p.get("buy_price", 0)),
                format_rupiah(p.get("sell_price", 0)),
                p.get("min_display_stock", 5),
                p.get("min_warehouse_stock", 10)
            ))

    # =========================================================================
    # TAB 2: MASTER KATEGORI
    # =========================================================================
    # =========================================================================
    # TAB 2: MASTER KATEGORI
    # =========================================================================
    def _build_category_tab(self):
        bar = ctk.CTkFrame(self.tab_category, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        btn_add = ctk.CTkButton(
            bar, text="➕ Tambah Kategori Baru", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_add_category_dialog
        )
        btn_add.pack(side="left", padx=10, pady=8)

        btn_del = ctk.CTkButton(
            bar, text="🗑️ Hapus Kategori", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self._delete_selected_category
        )
        btn_del.pack(side="left", padx=4)

        tree_card = ctk.CTkFrame(self.tab_category, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "name", "desc", "status")
        self.tree_cat = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree_cat.heading("no", text="No.")
        self.tree_cat.heading("name", text="Nama Kategori")
        self.tree_cat.heading("desc", text="Deskripsi")
        self.tree_cat.heading("status", text="Status")

        self.tree_cat.column("no", width=38, anchor="center")
        self.tree_cat.column("name", width=250, anchor="w")
        self.tree_cat.column("desc", width=400, anchor="w")
        self.tree_cat.column("status", width=100, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_cat.yview)
        self.tree_cat.configure(yscrollcommand=scroll_y.set)

        self.tree_cat.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator_cat = TablePaginator(tree_card, self._render_categories, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_cat.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def _render_categories(self):
        for row in self.tree_cat.get_children():
            self.tree_cat.delete(row)

        page_items, start_idx = self.paginator_cat.get_slice(self.categories)

        for idx, c in enumerate(page_items):
            self.tree_cat.insert("", "end", iid=str(c["id"]), values=(
                start_idx + idx + 1,
                c.get("name", "-"),
                c.get("description", "-") or "-",
                "Aktif" if c.get("is_active", True) else "Nonaktif"
            ))

    # =========================================================================
    # TAB 3: MASTER RAK & SHELVES
    # =========================================================================
    def _build_rack_tab(self):
        bar = ctk.CTkFrame(self.tab_rack, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        btn_add = ctk.CTkButton(
            bar, text="➕ Tambah Rak Baru", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_add_rack_dialog
        )
        btn_add.pack(side="left", padx=10, pady=8)

        btn_del = ctk.CTkButton(
            bar, text="🗑️ Hapus Rak", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self._delete_selected_rack
        )
        btn_del.pack(side="left", padx=4)

        tree_card = ctk.CTkFrame(self.tab_rack, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "type", "desc")
        self.tree_rack = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree_rack.heading("no", text="No.")
        self.tree_rack.heading("code", text="Kode Rak")
        self.tree_rack.heading("name", text="Nama Rak")
        self.tree_rack.heading("type", text="Tipe Rak")
        self.tree_rack.heading("desc", text="Keterangan / Lokasi Lorong")

        self.tree_rack.column("no", width=38, anchor="center")
        self.tree_rack.column("code", width=120, anchor="w")
        self.tree_rack.column("name", width=220, anchor="w")
        self.tree_rack.column("type", width=140, anchor="center")
        self.tree_rack.column("desc", width=280, anchor="w")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_rack.yview)
        self.tree_rack.configure(yscrollcommand=scroll_y.set)

        self.tree_rack.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator_rack = TablePaginator(tree_card, self._render_racks, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_rack.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def _render_racks(self):
        for row in self.tree_rack.get_children():
            self.tree_rack.delete(row)

        page_items, start_idx = self.paginator_rack.get_slice(self.racks)

        for idx, r in enumerate(page_items):
            type_str = "🛒 Rak Display Toko" if r.get("is_display_rack") else "🏢 Rak Gudang Cadangan"
            self.tree_rack.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r["code"],
                r["name"],
                type_str,
                r.get("description", "-") or "-"
            ))

    # =========================================================================
    # TAB 4: MASTER PROMOSI & DISKON
    # =========================================================================
    def _build_promo_tab(self):
        bar = ctk.CTkFrame(self.tab_promo, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        btn_add = ctk.CTkButton(
            bar, text="➕ Tambah Promosi Baru", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self.open_add_promo_dialog
        )
        btn_add.pack(side="left", padx=10, pady=8)

        btn_del = ctk.CTkButton(
            bar, text="🗑️ Hapus Promosi", font=(FONT_NAME, 10, "bold"),
            fg_color=COLOR_RED, hover_color=COLOR_RED_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=6, height=30, cursor="hand2", command=self._delete_selected_promo
        )
        btn_del.pack(side="left", padx=4)

        tree_card = ctk.CTkFrame(self.tab_promo, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "target", "type", "discount", "min_qty", "min_amount", "status")
        self.tree_promo = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree_promo.heading("no", text="No.")
        self.tree_promo.heading("code", text="Kode Promo")
        self.tree_promo.heading("name", text="Nama Promosi")
        self.tree_promo.heading("target", text="Target Produk")
        self.tree_promo.heading("type", text="Tipe Promo")
        self.tree_promo.heading("discount", text="Nilai Diskon")
        self.tree_promo.heading("min_qty", text="Min Qty")
        self.tree_promo.heading("min_amount", text="Min Belanja")
        self.tree_promo.heading("status", text="Status")

        self.tree_promo.column("no", width=38, anchor="center")
        self.tree_promo.column("code", width=100, anchor="w")
        self.tree_promo.column("name", width=180, anchor="w")
        self.tree_promo.column("target", width=160, anchor="w")
        self.tree_promo.column("type", width=120, anchor="center")
        self.tree_promo.column("discount", width=100, anchor="e")
        self.tree_promo.column("min_qty", width=65, anchor="center")
        self.tree_promo.column("min_amount", width=95, anchor="e")
        self.tree_promo.column("status", width=70, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree_promo.yview)
        self.tree_promo.configure(yscrollcommand=scroll_y.set)

        self.tree_promo.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator_promo = TablePaginator(tree_card, self._render_promotions, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_promo.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def _render_promotions(self):
        for row in self.tree_promo.get_children():
            self.tree_promo.delete(row)

        page_items, start_idx = self.paginator_promo.get_slice(self.promotions)

        for idx, pr in enumerate(page_items):
            disc_str = f"{pr['discount_percent']}%" if pr.get("discount_percent") else format_rupiah(pr.get("discount_amount", 0))
            self.tree_promo.insert("", "end", iid=str(pr["id"]), values=(
                start_idx + idx + 1,
                pr["code"],
                pr["name"],
                pr.get("product_name", "Seluruh Produk"),
                pr.get("promo_type", "DIRECT_DISCOUNT"),
                disc_str,
                pr.get("min_purchase_qty", 1),
                format_rupiah(pr.get("min_purchase_amount", 0)),
                "Aktif" if pr.get("is_active", True) else "Nonaktif"
            ))

    def _on_subtab_changed(self, event):
        pass

    # =========================================================================
    # DATA LOADING (ASYNC BACKGROUND)
    # =========================================================================
    def load_all_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            p = api_client.get_products(store_id=store_id)
            c = api_client.get_categories()
            r = api_client.get_racks(store_id=store_id)
            pr = api_client.get_promotions()
            return {"products": p, "categories": c, "racks": r, "promotions": pr}

        def _update_ui(res):
            if not res or not self.winfo_exists():
                return
            self.products = res.get("products", [])
            self.categories = res.get("categories", [])
            self.racks = res.get("racks", [])
            self.promotions = res.get("promotions", [])

            self._render_products()
            self._render_categories()
            self._render_racks()
            self._render_promotions()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    # =========================================================================
    # DIALOGS & ACTIONS
    # =========================================================================
    def open_add_product_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Tambah Master Produk & Stok Awal")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="TAMBAH MASTER PRODUK & STOK AWAL", font=(FONT_NAME, 13, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD).pack(pady=12)

        form = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        # SKU & Barcode
        r1 = ctk.CTkFrame(form, fg_color="transparent")
        r1.pack(fill="x", padx=15, pady=(15, 6))
        tk.Label(r1, text="SKU Produk *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_sku = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_sku.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_sku)

        tk.Label(r1, text="Barcode *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        ent_bc = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_bc.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_bc)

        # Nama
        r2 = ctk.CTkFrame(form, fg_color="transparent")
        r2.pack(fill="x", padx=15, pady=6)
        tk.Label(r2, text="Nama Produk *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_name = ctk.CTkEntry(r2, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_name.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_name)

        # Kategori & Satuan
        r3 = ctk.CTkFrame(form, fg_color="transparent")
        r3.pack(fill="x", padx=15, pady=6)
        tk.Label(r3, text="Kategori *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        cat_vals = [f"{c['id']} - {c['name']}" for c in self.categories]
        cb_cat = ttk.Combobox(r3, values=cat_vals, state="readonly")
        if cat_vals: cb_cat.current(0)
        cb_cat.pack(side="left", fill="x", expand=True, padx=(0, 10), ipady=2)

        tk.Label(r3, text="Satuan *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        cb_unit = ttk.Combobox(r3, values=self.units, state="readonly", width=8)
        cb_unit.current(0)
        cb_unit.pack(side="left", ipady=2)

        # Harga
        r4 = ctk.CTkFrame(form, fg_color="transparent")
        r4.pack(fill="x", padx=15, pady=6)
        tk.Label(r4, text="Harga Beli *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_buy = ctk.CTkEntry(r4, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_buy.insert(0, "0")
        ent_buy.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_buy)

        tk.Label(r4, text="Harga Jual *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        ent_sell = ctk.CTkEntry(r4, font=(FONT_NAME, 11, "bold"), fg_color=BG_INPUT_FIELD, text_color=COLOR_GREEN, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_sell.insert(0, "0")
        ent_sell.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_sell)

        # Min Stocks
        r5 = ctk.CTkFrame(form, fg_color="transparent")
        r5.pack(fill="x", padx=15, pady=6)
        tk.Label(r5, text="Min Gudang:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_min_wh = ctk.CTkEntry(r5, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_wh.insert(0, "10")
        ent_min_wh.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_min_wh)

        tk.Label(r5, text="Min Rak:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        ent_min_disp = ctk.CTkEntry(r5, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_disp.insert(0, "5")
        ent_min_disp.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_min_disp)

        # Initial Stocks Box
        init_box = ctk.CTkFrame(form, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        init_box.pack(fill="x", padx=15, pady=(10, 10))

        tk.Label(init_box, text="Stok Awal Saat Input (Opsional):", font=(FONT_NAME, 10, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=10, pady=(8, 4))

        r_init = ctk.CTkFrame(init_box, fg_color="transparent")
        r_init.pack(fill="x", padx=10, pady=(0, 8))

        tk.Label(r_init, text="Stok Gudang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        ent_init_wh = ctk.CTkEntry(r_init, font=(FONT_NAME, 10), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, width=65, height=28)
        ent_init_wh.insert(0, "50")
        ent_init_wh.pack(side="left", padx=(4, 10))
        attach_focus_lifecycle(ent_init_wh)

        tk.Label(r_init, text="Rak Display:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        disp_racks = [r for r in self.racks if r.get("is_display_rack")]
        rack_vals = [f"{r['id']} - {r['code']}" for r in disp_racks]
        cb_init_rack = ttk.Combobox(r_init, values=rack_vals, state="readonly", width=12)
        if rack_vals: cb_init_rack.current(0)
        cb_init_rack.pack(side="left", padx=(4, 10), ipady=2)

        tk.Label(r_init, text="Stok Rak:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        ent_init_disp = ctk.CTkEntry(r_init, font=(FONT_NAME, 10), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, width=55, height=28)
        ent_init_disp.insert(0, "15")
        ent_init_disp.pack(side="left", padx=(4, 0))
        attach_focus_lifecycle(ent_init_disp)

        # Form Legend
        tk.Label(form, text="* Wajib diisi saat menyimpan data master", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 8))

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = ctk.CTkButton(
            form, text="SIMPAN PRODUK BARU ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(0, 15))

        def _submit():
            try:
                sku = ent_sku.get().strip()
                barcode = ent_bc.get().strip()
                name = ent_name.get().strip()
                if not sku or not barcode or not name:
                    raise Exception("SKU, Barcode, dan Nama Produk wajib diisi!")

                cat_id = int(cb_cat.get().split()[0]) if cb_cat.get() else None
                rack_id = int(cb_init_rack.get().split()[0]) if cb_init_rack.get() else None

                payload = {
                    "sku": sku,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit": cb_unit.get(),
                    "buy_price": float(ent_buy.get().strip() or "0"),
                    "sell_price": float(ent_sell.get().strip() or "0"),
                    "min_display_stock": int(ent_min_disp.get().strip() or "5"),
                    "min_warehouse_stock": int(ent_min_wh.get().strip() or "10"),
                    "initial_warehouse_stock": int(ent_init_wh.get().strip() or "0"),
                    "initial_display_stock": int(ent_init_disp.get().strip() or "0"),
                    "initial_rack_id": rack_id,
                    "store_id": client_config.get("store_id", 1)
                }
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Mendaftarkan Produk...")
            lbl_loading.configure(text="Sedang menyimpan data produk dan saldo awal...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.create_product(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Produk '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN PRODUK BARU ->")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        center_window(dlg, 560, 600, self.winfo_toplevel())

    def open_edit_product_dialog(self):
        selected = self.tree_prod.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin diedit!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        if not prod:
            return

        dlg = ctk.CTkToplevel(self)
        dlg.title("Edit Data Produk")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text=f"EDIT PRODUK: {prod['name']}", font=(FONT_NAME, 13, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD).pack(pady=12)

        form = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        # SKU & Barcode
        r1 = ctk.CTkFrame(form, fg_color="transparent")
        r1.pack(fill="x", padx=15, pady=(15, 6))
        tk.Label(r1, text="SKU Produk *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_sku = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_sku.insert(0, prod.get("sku", ""))
        ent_sku.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_sku)

        tk.Label(r1, text="Barcode *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        ent_bc = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_bc.insert(0, prod["barcode"])
        ent_bc.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_bc)

        # Nama
        r2 = ctk.CTkFrame(form, fg_color="transparent")
        r2.pack(fill="x", padx=15, pady=6)
        tk.Label(r2, text="Nama Produk *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_name = ctk.CTkEntry(r2, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_name.insert(0, prod["name"])
        ent_name.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_name)

        # Kategori & Satuan
        r3 = ctk.CTkFrame(form, fg_color="transparent")
        r3.pack(fill="x", padx=15, pady=6)
        tk.Label(r3, text="Kategori *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        cat_vals = [f"{c['id']} - {c['name']}" for c in self.categories]
        cb_cat = ttk.Combobox(r3, values=cat_vals, state="readonly")
        curr_cat_idx = 0
        for i, c in enumerate(self.categories):
            if c["id"] == prod.get("category_id"):
                curr_cat_idx = i
                break
        if cat_vals: cb_cat.current(curr_cat_idx)
        cb_cat.pack(side="left", fill="x", expand=True, padx=(0, 10), ipady=2)

        tk.Label(r3, text="Satuan *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        cb_unit = ttk.Combobox(r3, values=self.units, state="readonly", width=8)
        if prod.get("unit") in self.units:
            cb_unit.current(self.units.index(prod["unit"]))
        else:
            cb_unit.current(0)
        cb_unit.pack(side="left", ipady=2)

        # Harga
        r4 = ctk.CTkFrame(form, fg_color="transparent")
        r4.pack(fill="x", padx=15, pady=6)
        tk.Label(r4, text="Harga Beli *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_buy = ctk.CTkEntry(r4, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_buy.insert(0, str(prod.get("buy_price", 0)))
        ent_buy.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_buy)

        tk.Label(r4, text="Harga Jual *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        ent_sell = ctk.CTkEntry(r4, font=(FONT_NAME, 11, "bold"), fg_color=BG_INPUT_FIELD, text_color=COLOR_GREEN, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_sell.insert(0, str(prod.get("sell_price", 0)))
        ent_sell.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_sell)

        # Min Stocks
        r5 = ctk.CTkFrame(form, fg_color="transparent")
        r5.pack(fill="x", padx=15, pady=6)
        tk.Label(r5, text="Min Gudang:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_min_wh = ctk.CTkEntry(r5, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_wh.insert(0, str(prod.get("min_warehouse_stock", 10)))
        ent_min_wh.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_min_wh)

        tk.Label(r5, text="Min Rak:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=8, anchor="w").pack(side="left")
        ent_min_disp = ctk.CTkEntry(r5, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_disp.insert(0, str(prod.get("min_display_stock", 5)))
        ent_min_disp.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_min_disp)

        # Form Legend
        tk.Label(form, text="* Wajib diisi saat menyimpan perubahan", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(4, 8))

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = ctk.CTkButton(
            form, text="SIMPAN PERUBAHAN ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_BLUE, hover_color=COLOR_BLUE_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(15, 15))

        def _submit_edit_prod():
            try:
                sku = ent_sku.get().strip()
                barcode = ent_bc.get().strip()
                name = ent_name.get().strip()
                if not barcode or not name:
                    raise Exception("Barcode dan Nama Produk wajib diisi!")

                cat_id = None
                if cb_cat.get():
                    cat_id = int(cb_cat.get().split()[0])

                payload = {
                    "sku": sku,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit": cb_unit.get(),
                    "buy_price": float(ent_buy.get().strip() or "0"),
                    "sell_price": float(ent_sell.get().strip() or "0"),
                    "min_display_stock": int(ent_min_disp.get().strip() or "5"),
                    "min_warehouse_stock": int(ent_min_wh.get().strip() or "10")
                }
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Memperbarui Produk...")
            lbl_loading.configure(text="Sedang menyimpan perubahan data produk...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.update_product(prod["id"], payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Data produk '{name}' berhasil diperbarui!", parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN PERUBAHAN ->")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_edit_prod)
        center_window(dlg, 560, 450, self.winfo_toplevel())

    def _delete_selected_product(self):
        selected = self.tree_prod.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin dinonaktifkan!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        prod_name = prod["name"] if prod else f"ID {prod_id}"

        if messagebox.askyesno("Konfirmasi", f"Anda yakin ingin menonaktifkan produk '{prod_name}'?", parent=self):
            try:
                api_client.delete_product(prod_id)
                messagebox.showinfo("Sukses", f"Produk '{prod_name}' telah dinonaktifkan.", parent=self)
                self.load_all_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    # --- KATEGORI DIALOG ---
    def open_add_category_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Tambah Kategori Produk")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="TAMBAH KATEGORI PRODUK", font=(FONT_NAME, 13, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD).pack(pady=12)

        form = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        tk.Label(form, text="Nama Kategori Produk *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(15, 4))
        ent_name = ctk.CTkEntry(form, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_name.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_name)

        tk.Label(form, text="Deskripsi (Opsional):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_desc = ctk.CTkEntry(form, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_desc.pack(fill="x", padx=15, pady=(0, 15))
        attach_focus_lifecycle(ent_desc)

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = ctk.CTkButton(
            form, text="SIMPAN KATEGORI ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_GREEN, hover_color=COLOR_GREEN_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(0, 15))

        def _submit_cat():
            try:
                name = ent_name.get().strip()
                desc = ent_desc.get().strip()
                if not name:
                    raise Exception("Nama Kategori wajib diisi!")
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Menyimpan Kategori...")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyimpan data kategori...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.create_category(name, desc)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Kategori '{name}' berhasil ditambahkan!", parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN KATEGORI ->")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_cat)
        center_window(dlg, 440, 340, self.winfo_toplevel())

    def _delete_selected_category(self):
        selected = self.tree_cat.selection()
        if not selected:
            messagebox.showinfo("Pilih Kategori", "Pilih kategori yang ingin dihapus!", parent=self)
            return

        cat_id = int(selected[0])
        cat = next((c for c in self.categories if c["id"] == cat_id), None)
        cat_name = cat["name"] if cat else f"ID {cat_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus kategori '{cat_name}'?", parent=self):
            try:
                api_client.delete_category(cat_id)
                messagebox.showinfo("Sukses", f"Kategori '{cat_name}' berhasil dihapus.", parent=self)
                self.load_all_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    # --- RAK DIALOG ---
    def open_add_rack_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Tambah Rak Display / Gudang")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="TAMBAH RAK BARU", font=(FONT_NAME, 13, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD).pack(pady=12)

        form = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        tk.Label(form, text="Kode Rak * (Contoh: RAK-A1, GDG-01):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(15, 4))
        ent_code = ctk.CTkEntry(form, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_code.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_code)

        tk.Label(form, text="Nama Rak *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_name = ctk.CTkEntry(form, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_name.pack(fill="x", padx=15, pady=(0, 10))
        attach_focus_lifecycle(ent_name)

        tk.Label(form, text="Tipe Rak *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        cb_type = ttk.Combobox(form, values=["Rak Display Toko", "Rak Gudang Cadangan"], state="readonly")
        cb_type.current(0)
        cb_type.pack(fill="x", padx=15, pady=(0, 10), ipady=2)

        tk.Label(form, text="Keterangan / Lokasi Lorong:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 4))
        ent_desc = ctk.CTkEntry(form, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_desc.pack(fill="x", padx=15, pady=(0, 15))
        attach_focus_lifecycle(ent_desc)

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = ctk.CTkButton(
            form, text="SIMPAN RAK BARU ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_PRIMARY, hover_color="#0d5d56", text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(0, 15))

        def _submit_rack():
            try:
                code = ent_code.get().strip()
                name = ent_name.get().strip()
                desc = ent_desc.get().strip()
                if not code or not name:
                    raise Exception("Kode dan Nama Rak wajib diisi!")
                is_disp = (cb_type.get() == "Rak Display Toko")
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Mendaftarkan Rak...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            cb_type.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan rak ke database...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.create_rack(client_config.get("store_id", 1), code, name, is_disp, desc)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Rak '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN RAK BARU ->")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                cb_type.configure(state="readonly")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_rack)
        center_window(dlg, 450, 440, self.winfo_toplevel())

    def _delete_selected_rack(self):
        selected = self.tree_rack.selection()
        if not selected:
            messagebox.showinfo("Pilih Rak", "Pilih rak yang ingin dihapus!", parent=self)
            return

        rack_id = int(selected[0])
        rack = next((r for r in self.racks if r["id"] == rack_id), None)
        rack_name = rack["name"] if rack else f"ID {rack_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus rak '{rack_name}'?", parent=self):
            try:
                api_client.delete_rack(rack_id)
                messagebox.showinfo("Sukses", f"Rak '{rack_name}' berhasil dihapus.", parent=self)
                self.load_all_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    # --- PROMO DIALOG ---
    def open_add_promo_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Tambah Master Promosi / Diskon")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="TAMBAH PROMOSI & DISKON BARU", font=(FONT_NAME, 13, "bold"), fg=COLOR_PURPLE, bg=BG_SURFACE_CARD).pack(pady=12)

        form = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        form.pack(fill="both", expand=True, padx=20, pady=15)

        # Kode & Nama Promo
        r1 = ctk.CTkFrame(form, fg_color="transparent")
        r1.pack(fill="x", padx=15, pady=(15, 6))
        tk.Label(r1, text="Kode Promo *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_code = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_code.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_code)

        tk.Label(r1, text="Nama Promo *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_name = ctk.CTkEntry(r1, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_name.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_name)

        # Target Produk & Tipe
        r2 = ctk.CTkFrame(form, fg_color="transparent")
        r2.pack(fill="x", padx=15, pady=6)
        tk.Label(r2, text="Target Produk:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        prod_vals = ["(Semua Produk / Transaksi)"] + [f"{p['id']} - {p['name']}" for p in self.products]
        cb_prod = ttk.Combobox(r2, values=prod_vals, state="readonly")
        cb_prod.current(0)
        cb_prod.pack(side="left", fill="x", expand=True, padx=(0, 10), ipady=2)

        tk.Label(r2, text="Tipe Promo *:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        cb_type = ttk.Combobox(r2, values=["DIRECT_DISCOUNT", "BUY_X_GET_Y", "MIN_PURCHASE"], state="readonly")
        cb_type.current(0)
        cb_type.pack(side="left", fill="x", expand=True, ipady=2)

        # Nilai Diskon
        r3 = ctk.CTkFrame(form, fg_color="transparent")
        r3.pack(fill="x", padx=15, pady=6)
        tk.Label(r3, text="Diskon Persen (%):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=14, anchor="w").pack(side="left")
        ent_pct = ctk.CTkEntry(r3, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_pct.insert(0, "0")
        ent_pct.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_pct)

        tk.Label(r3, text="Diskon Rupiah:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_amt = ctk.CTkEntry(r3, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_amt.insert(0, "0")
        ent_amt.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_amt)

        # Min Qty & Min Belanja
        r4 = ctk.CTkFrame(form, fg_color="transparent")
        r4.pack(fill="x", padx=15, pady=6)
        tk.Label(r4, text="Min Qty (Pcs):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=14, anchor="w").pack(side="left")
        ent_qty = ctk.CTkEntry(r4, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_qty.insert(0, "1")
        ent_qty.pack(side="left", fill="x", expand=True, padx=(0, 10))
        attach_focus_lifecycle(ent_qty)

        tk.Label(r4, text="Min Belanja (Rp):", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_min_spend = ctk.CTkEntry(r4, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_spend.insert(0, "0")
        ent_min_spend.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_min_spend)

        # Legend
        tk.Label(form, text="* Wajib diisi saat menyimpan promosi", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(4, 0))

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = ctk.CTkButton(
            form, text="SIMPAN PROMOSI BARU ->", font=(FONT_NAME, 11, "bold"),
            fg_color=COLOR_PURPLE, hover_color=COLOR_PURPLE_HOVER, text_color=TEXT_ON_DARK,
            corner_radius=8, height=40, cursor="hand2"
        )
        btn_save.pack(fill="x", padx=15, pady=(10, 15))

        def _submit_promo():
            try:
                code = ent_code.get().strip()
                name = ent_name.get().strip()
                if not code or not name:
                    raise Exception("Kode dan Nama Promo wajib diisi!")

                prod_id = None
                if cb_prod.current() > 0:
                    prod_id = int(cb_prod.get().split()[0])

                payload = {
                    "code": code,
                    "name": name,
                    "product_id": prod_id,
                    "promo_type": cb_type.get(),
                    "discount_percent": float(ent_pct.get().strip() or "0"),
                    "discount_amount": float(ent_amt.get().strip() or "0"),
                    "min_purchase_qty": int(ent_qty.get().strip() or "1"),
                    "min_purchase_amount": float(ent_min_spend.get().strip() or "0"),
                    "is_active": True
                }
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="⏳ Menyimpan Promosi...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_pct.configure(state="disabled")
            ent_amt.configure(state="disabled")
            ent_qty.configure(state="disabled")
            ent_min_spend.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan skema promosi...")
            lbl_loading.pack(fill="x", padx=15, pady=(0, 4), before=btn_save)
            progress.pack(fill="x", padx=15, pady=(0, 10), before=btn_save)
            progress.start(10)

            def _task():
                return api_client.create_promotion(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                messagebox.showinfo("Sukses", f"Promosi '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_save.configure(state="normal", text="SIMPAN PROMOSI BARU ->")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_pct.configure(state="normal")
                ent_amt.configure(state="normal")
                ent_qty.configure(state="normal")
                ent_min_spend.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_promo)
        center_window(dlg, 560, 460, self.winfo_toplevel())

    def _delete_selected_promo(self):
        selected = self.tree_promo.selection()
        if not selected:
            messagebox.showinfo("Pilih Promo", "Pilih promosi yang ingin dihapus!", parent=self)
            return

        promo_id = int(selected[0])
        promo = next((pr for pr in self.promotions if pr["id"] == promo_id), None)
        promo_name = promo["name"] if promo else f"ID {promo_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus promosi '{promo_name}'?", parent=self):
            try:
                api_client.delete_promotion(promo_id)
                messagebox.showinfo("Sukses", f"Promosi '{promo_name}' berhasil dihapus.", parent=self)
                self.load_all_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

FONT_NAME = "Segoe UI"
