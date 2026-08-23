import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator

class MasterProductView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.products = []
        self.categories = []
        self.racks = []
        self.units = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Header Title Card
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(header, text="📦 MASTER DATA PRODUK & SATUAN", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)
        
        btn_refresh = create_btn_secondary(
            header, text="🔄 Segarkan Data", command=self.load_data
        )
        btn_refresh.pack(side="right", padx=15, pady=8)

        # Action Toolbar Card
        bar = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar, text="Cari:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(12, 4), pady=8)
        self.ent_search = ctk.CTkEntry(
            bar, placeholder_text="Filter barcode/nama/SKU...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=200
        )
        self.ent_search.pack(side="left", padx=(0, 15))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        btn_add = create_btn_success(
            bar, text="+ Tambah Produk Baru", command=self.open_add_product_dialog
        )
        btn_add.pack(side="left", padx=4)

        btn_edit = create_btn_primary(
            bar, text="✏️ Edit Produk", command=self.open_edit_product_dialog
        )
        btn_edit.pack(side="left", padx=4)

        btn_del = create_btn_danger(
            bar, text="🗑️ Hapus Produk", command=self._delete_selected_product
        )
        btn_del.pack(side="left", padx=4)

        # Import & Export Buttons
        btn_export = create_btn_outline(
            bar, text="📥 Export Excel/CSV", command=self.export_products
        )
        btn_export.pack(side="left", padx=6)

        btn_import = create_btn_warning(
            bar, text="📤 Import Excel/CSV", command=self.open_import_dialog
        )
        btn_import.pack(side="left", padx=2)

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "sku", "barcode", "name", "category", "unit", "buy_price", "sell_price", "min_stock")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("sku", text="SKU / Kode")
        self.tree.heading("barcode", text="Barcode")
        self.tree.heading("name", text="Nama Produk")
        self.tree.heading("category", text="Kategori")
        self.tree.heading("unit", text="Satuan")
        self.tree.heading("buy_price", text="Harga Beli")
        self.tree.heading("sell_price", text="Harga Jual")
        self.tree.heading("min_stock", text="Batas Min. Stok")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("sku", width=95, anchor="w")
        self.tree.column("barcode", width=130, anchor="w")
        self.tree.column("name", width=250, anchor="w")
        self.tree.column("category", width=130, anchor="w")
        self.tree.column("unit", width=65, anchor="center")
        self.tree.column("buy_price", width=110, anchor="e")
        self.tree.column("sell_price", width=110, anchor="e")
        self.tree.column("min_stock", width=100, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def load_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            prods = api_client.get_products(store_id=store_id)
            try:
                self.categories = api_client.get_categories() or []
            except Exception:
                pass
            try:
                self.racks = api_client.get_racks(store_id=store_id) or []
            except Exception:
                pass
            try:
                self.units = api_client.get_units() or []
            except Exception:
                pass
            return prods

        def _update_ui(prods):
            if not prods and prods != []:
                return
            if not self.winfo_exists():
                return
            self.products = prods
            self._render_table()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for p in self.products:
            if q and q not in p["name"].lower() and q not in p["barcode"] and q not in p.get("sku", "").lower():
                continue
            filtered.append(p)

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, p in enumerate(page_items):
            min_stk = p.get("min_warehouse_stock", p.get("min_stock", 5))
            self.tree.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p.get("sku", "-"),
                p["barcode"],
                p["name"],
                p.get("category_name", "-"),
                p.get("unit", "PCS"),
                format_rupiah(p.get("buy_price", 0)),
                format_rupiah(p.get("sell_price", 0)),
                f"{min_stk} {p.get('unit', 'PCS')}"
            ))

    def open_add_product_dialog(self):
        # Lazy load categories, racks & units if empty or invalid format
        if not self.categories:
            try:
                self.categories = api_client.get_categories() or []
            except Exception:
                self.categories = []
        if not self.racks:
            try:
                self.racks = api_client.get_racks(store_id=client_config.get("store_id", 1)) or []
            except Exception:
                self.racks = []
        if not self.units or not isinstance(self.units[0], dict):
            try:
                self.units = api_client.get_units() or []
            except Exception:
                self.units = []

        dlg = tk.Toplevel(self)
        dlg.title("Tambah Master Produk & Stok Awal")
        dlg.geometry("680x570")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📦", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Tambah Master Produk & Stok Awal",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Daftarkan SKU, Barcode, Kategori, Satuan, Harga, dan Saldo Stok Awal",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=16, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)
        card.columnconfigure(2, weight=0, minsize=100)
        card.columnconfigure(3, weight=1)

        # Row 0: SKU & Barcode
        tk.Label(card, text="SKU Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=5)
        ent_sku = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_sku.grid(row=0, column=1, sticky="ew", padx=(0, 15), pady=5, ipady=4)

        tk.Label(card, text="Barcode *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=2, sticky="w", pady=5)
        ent_bc = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_bc.grid(row=0, column=3, sticky="ew", pady=5, ipady=4)

        # Row 1: Nama Produk (Spans across)
        tk.Label(card, text="Nama Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=5)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_name.grid(row=1, column=1, columnspan=3, sticky="ew", pady=5, ipady=4)

        # Row 2: Kategori & Satuan
        tk.Label(card, text="Kategori Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=5)
        cat_vals = [f"{c['id']} - {c['name']}" for c in self.categories]
        cb_cat = ttk.Combobox(card, values=cat_vals, state="readonly")
        if cat_vals: cb_cat.current(0)
        cb_cat.grid(row=2, column=1, sticky="ew", padx=(0, 15), pady=5, ipady=3)

        tk.Label(card, text="Satuan Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=2, sticky="w", pady=5)
        unit_vals = []
        if self.units:
            for u in self.units:
                if isinstance(u, dict):
                    unit_vals.append(f"{u.get('code', '')} - {u.get('name', '')}")
                else:
                    unit_vals.append(str(u))
        if not unit_vals:
            unit_vals = ["PCS", "BKS", "BTL", "KG", "PACK"]

        cb_unit = ttk.Combobox(card, values=unit_vals, state="readonly")
        if unit_vals: cb_unit.current(0)
        cb_unit.grid(row=2, column=3, sticky="ew", pady=5, ipady=3)

        # Row 3: Harga Beli & Harga Jual
        tk.Label(card, text="Harga Beli (Modal)", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=5)
        ent_buy = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_buy.insert(0, "0")
        ent_buy.grid(row=3, column=1, sticky="ew", padx=(0, 15), pady=5, ipady=4)

        tk.Label(card, text="Harga Jual *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=2, sticky="w", pady=5)
        ent_sell = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#059669", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_sell.insert(0, "0")
        ent_sell.grid(row=3, column=3, sticky="ew", pady=5, ipady=4)

        # Row 4: Batas Min Stok
        tk.Label(card, text="Batas Min Stok", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=4, column=0, sticky="w", pady=5)
        ent_min_stk = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_min_stk.insert(0, "10")
        ent_min_stk.grid(row=4, column=1, sticky="ew", padx=(0, 15), pady=5, ipady=4)

        # Sub-Card: Stok Awal & Rak Display
        sub_card = tk.Frame(card, bg="#f1f5f9", padx=14, pady=10, relief="solid", bd=1)
        sub_card.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(10, 4))
        sub_card.columnconfigure(0, weight=0, minsize=120)
        sub_card.columnconfigure(1, weight=1)
        sub_card.columnconfigure(2, weight=0, minsize=90)
        sub_card.columnconfigure(3, weight=1)

        tk.Label(sub_card, text="Saldo Stok Awal", font=(FONT_NAME, 9, "bold"), fg="#0f766e", bg="#f1f5f9").grid(row=0, column=0, sticky="w", pady=3)
        ent_init_stock = tk.Entry(sub_card, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_init_stock.insert(0, "50")
        ent_init_stock.grid(row=0, column=1, sticky="ew", padx=(0, 15), pady=3, ipady=3)

        tk.Label(sub_card, text="Lokasi Rak", font=(FONT_NAME, 9, "bold"), fg="#0f766e", bg="#f1f5f9").grid(row=0, column=2, sticky="w", pady=3)
        rack_vals = [f"{r['id']} - {r['code']} ({r['name']})" for r in self.racks]
        cb_init_rack = ttk.Combobox(sub_card, values=rack_vals, state="readonly")
        if rack_vals: cb_init_rack.current(0)
        cb_init_rack.grid(row=0, column=3, sticky="ew", pady=3, ipady=3)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Produk", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit():
            try:
                sku = ent_sku.get().strip()
                barcode = ent_bc.get().strip()
                name = ent_name.get().strip()
                if not sku or not barcode or not name:
                    raise Exception("SKU, Barcode, dan Nama Produk wajib diisi!")

                cat_id = int(cb_cat.get().split()[0]) if cb_cat.get() else None
                rack_id = int(cb_init_rack.get().split()[0]) if cb_init_rack.get() else None
                init_qty = int(ent_init_stock.get().strip() or "0")
                unit_raw = cb_unit.get().strip()
                unit_code = unit_raw.split()[0] if unit_raw else "PCS"
                unit_id = None
                for u in self.units:
                    if isinstance(u, dict) and u.get("code") == unit_code:
                        unit_id = u.get("id")
                        break

                payload = {
                    "sku": sku,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit_id": unit_id,
                    "unit": unit_code,
                    "buy_price": float(ent_buy.get().strip() or "0"),
                    "sell_price": float(ent_sell.get().strip() or "0"),
                    "min_display_stock": int(ent_min_stk.get().strip() or "10"),
                    "min_warehouse_stock": int(ent_min_stk.get().strip() or "10"),
                    "initial_warehouse_stock": init_qty,
                    "initial_display_stock": 0,
                    "initial_rack_id": rack_id,
                    "store_id": client_config.get("store_id", 1)
                }
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_sku.configure(state="disabled")
            ent_bc.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_buy.configure(state="disabled")
            ent_sell.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan data produk & stok awal...")

            def _task():
                return api_client.create_product(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Produk '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Produk")
                ent_sku.configure(state="normal")
                ent_bc.configure(state="normal")
                ent_name.configure(state="normal")
                ent_buy.configure(state="normal")
                ent_sell.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        center_window(dlg, 680, 570, self.winfo_toplevel())

    def open_edit_product_dialog(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk yang ingin diedit terlebih dahulu!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        if not prod:
            messagebox.showerror("Error", "Data produk tidak ditemukan!", parent=self)
            return

        if not self.categories:
            try:
                self.categories = api_client.get_categories() or []
            except Exception:
                self.categories = []
        if not self.units or not isinstance(self.units[0], dict):
            try:
                self.units = api_client.get_units() or []
            except Exception:
                self.units = []

        dlg = tk.Toplevel(self)
        dlg.title("Edit Data Produk")
        dlg.geometry("680x520")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="✏️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Edit Produk: {prod['name']}",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Perbarui Informasi SKU, Barcode, Kategori, Satuan, dan Harga",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=16, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)
        card.columnconfigure(2, weight=0, minsize=100)
        card.columnconfigure(3, weight=1)

        # Row 0: SKU & Barcode
        tk.Label(card, text="SKU Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=6)
        ent_sku = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_sku.insert(0, prod.get("sku", ""))
        ent_sku.grid(row=0, column=1, sticky="ew", padx=(0, 15), pady=6, ipady=4)

        tk.Label(card, text="Barcode *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=2, sticky="w", pady=6)
        ent_bc = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_bc.insert(0, prod["barcode"])
        ent_bc.grid(row=0, column=3, sticky="ew", pady=6, ipady=4)

        # Row 1: Nama
        tk.Label(card, text="Nama Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=6)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_name.insert(0, prod["name"])
        ent_name.grid(row=1, column=1, columnspan=3, sticky="ew", pady=6, ipady=4)

        # Row 2: Kategori & Satuan
        tk.Label(card, text="Kategori Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=6)
        cat_vals = [f"{c['id']} - {c['name']}" for c in self.categories]
        cb_cat = ttk.Combobox(card, values=cat_vals, state="readonly")
        curr_cat_idx = 0
        for i, c in enumerate(self.categories):
            if c["id"] == prod.get("category_id"):
                curr_cat_idx = i
                break
        if cat_vals: cb_cat.current(curr_cat_idx)
        cb_cat.grid(row=2, column=1, sticky="ew", padx=(0, 15), pady=6, ipady=3)

        tk.Label(card, text="Satuan Produk *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=2, sticky="w", pady=6)
        unit_vals = []
        if self.units:
            for u in self.units:
                if isinstance(u, dict):
                    unit_vals.append(f"{u.get('code', '')} - {u.get('name', '')}")
                else:
                    unit_vals.append(str(u))
        if not unit_vals:
            unit_vals = ["PCS", "BKS", "BTL", "KG", "PACK"]

        cb_unit = ttk.Combobox(card, values=unit_vals, state="readonly")
        curr_u_idx = 0
        target_u = prod.get("unit", "PCS")
        target_uid = prod.get("unit_id")
        for i, u in enumerate(self.units):
            if isinstance(u, dict):
                if u.get("id") == target_uid or u.get("code") == target_u:
                    curr_u_idx = i
                    break
            elif str(u) == target_u:
                curr_u_idx = i
                break
        if unit_vals:
            cb_unit.current(curr_u_idx if curr_u_idx < len(unit_vals) else 0)
        cb_unit.grid(row=2, column=3, sticky="ew", pady=6, ipady=3)

        # Row 3: Harga Beli & Harga Jual
        tk.Label(card, text="Harga Beli (Modal)", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=6)
        ent_buy = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_buy.insert(0, str(prod.get("buy_price", 0)))
        ent_buy.grid(row=3, column=1, sticky="ew", padx=(0, 15), pady=6, ipady=4)

        tk.Label(card, text="Harga Jual *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=2, sticky="w", pady=6)
        ent_sell = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#059669", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_sell.insert(0, str(prod.get("sell_price", 0)))
        ent_sell.grid(row=3, column=3, sticky="ew", pady=6, ipady=4)

        # Row 4: Min Stok
        tk.Label(card, text="Batas Min Stok", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=4, column=0, sticky="w", pady=6)
        ent_min_stk = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_min_stk.insert(0, str(prod.get("min_warehouse_stock", 10)))
        ent_min_stk.grid(row=4, column=1, sticky="ew", padx=(0, 15), pady=6, ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Perubahan", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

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

                min_val = int(ent_min_stk.get().strip() or "10")
                unit_raw = cb_unit.get().strip()
                unit_code = unit_raw.split()[0] if unit_raw else "PCS"
                unit_id = None
                for u in self.units:
                    if isinstance(u, dict) and u.get("code") == unit_code:
                        unit_id = u.get("id")
                        break

                payload = {
                    "sku": sku,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit_id": unit_id,
                    "unit": unit_code,
                    "buy_price": float(ent_buy.get().strip() or "0"),
                    "sell_price": float(ent_sell.get().strip() or "0"),
                    "min_display_stock": min_val,
                    "min_warehouse_stock": min_val
                }
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_sku.configure(state="disabled")
            ent_bc.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_buy.configure(state="disabled")
            ent_sell.configure(state="disabled")
            lbl_loading.configure(text="Sedang menyimpan perubahan data produk ke server...")

            def _task():
                return api_client.update_product(prod["id"], payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Data produk '{name}' berhasil diperbarui!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Perubahan")
                ent_sku.configure(state="normal")
                ent_bc.configure(state="normal")
                ent_name.configure(state="normal")
                ent_buy.configure(state="normal")
                ent_sell.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_edit_prod)
        center_window(dlg, 680, 520, self.winfo_toplevel())

    def _delete_selected_product(self):
        selected = self.tree.selection()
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
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    # =========================================================================
    # EXPORT PRODUCTS TO EXCEL / CSV
    # =========================================================================
    def export_products(self):
        if not self.products:
            messagebox.showinfo("Tidak Ada Data", "Tidak ada data produk untuk diekspor!", parent=self)
            return

        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Export Data Master Produk",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
        )
        if not filepath:
            return

        try:
            if filepath.lower().endswith(".xlsx") and HAS_OPENPYXL:
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Master Produk"

                headers = ["No", "SKU / Kode", "Barcode", "Nama Produk", "Kategori", "Satuan", "Harga Beli", "Harga Jual", "Batas Min Stok", "Total Stok Fisik"]
                ws.append(headers)

                header_fill = PatternFill(start_color="0284C7", end_color="0284C7", fill_type="solid")
                header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx, h in enumerate(headers, 1):
                    cell = ws.cell(row=1, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")

                for idx, p in enumerate(self.products, 1):
                    min_stk = p.get("min_warehouse_stock", p.get("min_stock", 10))
                    tot_stk = p.get("total_stock", 0)
                    ws.append([
                        idx,
                        str(p.get("sku", "-")),
                        str(p.get("barcode", "-")),
                        str(p.get("name", "-")),
                        str(p.get("category_name", "-")),
                        str(p.get("unit", "PCS")),
                        float(p.get("buy_price", 0)),
                        float(p.get("sell_price", 0)),
                        int(min_stk),
                        int(tot_stk)
                    ])

                for col in ws.columns:
                    max_len = max(len(str(cell.value or '')) for cell in col)
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

                wb.save(filepath)

            else:
                # If chosen .xlsx but openpyxl is not available, ensure file is saved with .csv
                if filepath.lower().endswith(".xlsx"):
                    filepath = filepath[:-5] + ".csv"

                with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.writer(f)
                    headers = ["No", "SKU", "Barcode", "Nama Produk", "Kategori", "Satuan", "Harga Beli", "Harga Jual", "Batas Min Stok", "Total Stok Fisik"]
                    writer.writerow(headers)
                    for idx, p in enumerate(self.products, 1):
                        min_stk = p.get("min_warehouse_stock", p.get("min_stock", 10))
                        tot_stk = p.get("total_stock", 0)
                        writer.writerow([
                            idx,
                            p.get("sku", "-"),
                            f"'{p.get('barcode', '-')}",
                            p.get("name", "-"),
                            p.get("category_name", "-"),
                            p.get("unit", "PCS"),
                            p.get("buy_price", 0),
                            p.get("sell_price", 0),
                            min_stk,
                            tot_stk
                        ])

            messagebox.showinfo(
                "Export Berhasil",
                f"Berhasil mengekspor {len(self.products)} data produk ke:\n{filepath}",
                parent=self
            )
        except Exception as e:
            messagebox.showerror("Gagal Export", f"Terjadi kesalahan saat mengekspor data: {e}", parent=self)

    # =========================================================================
    # DOWNLOAD SAMPLE TEMPLATE (EXCEL / CSV)
    # =========================================================================
    def download_template(self, parent_dlg=None):
        filepath = filedialog.asksaveasfilename(
            parent=parent_dlg or self,
            title="Unduh Template Import Produk",
            initialfile="Template_Import_Produk.xlsx" if HAS_OPENPYXL else "Template_Import_Produk.csv",
            defaultextension=".xlsx" if HAS_OPENPYXL else ".csv",
            filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
        )
        if not filepath:
            return

        headers = ["SKU", "Barcode", "Nama Produk", "Kategori", "Satuan", "Harga Beli", "Harga Jual", "Min Stok", "Stok Awal"]
        samples = [
            ["BRG-001", "8991001100110", "Indomie Goreng Spesial 85g", "Makanan & Snack", "PCS", 2800, 3500, 10, 50],
            ["BRG-002", "8992002200220", "Ultra Milk Cokelat 250ml", "Minuman & Juice", "BTL", 5500, 7000, 10, 30],
            ["BRG-003", "8993003300330", "Minyak Goreng Bimoli 2L", "Sembako & Dapur", "POUCH", 32000, 38000, 5, 20],
            ["BRG-004", "8994004400440", "Sabun Lifebuoy Total 10 85g", "Perawatan & Rumah Tangga", "PCS", 3500, 4500, 12, 40],
        ]

        try:
            if filepath.lower().endswith(".xlsx") and HAS_OPENPYXL:
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Template Import"

                ws.append(headers)
                header_fill = PatternFill(start_color="16A34A", end_color="16A34A", fill_type="solid")
                header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=1, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")

                for row in samples:
                    ws.append(row)

                for col in ws.columns:
                    max_len = max(len(str(cell.value or '')) for cell in col)
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    ws.column_dimensions[col_letter].width = max(max_len + 4, 14)

                wb.save(filepath)
            else:
                if filepath.lower().endswith(".xlsx"):
                    filepath = filepath[:-5] + ".csv"

                with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                    for row in samples:
                        writer.writerow([row[0], f"'{row[1]}"] + row[2:])

            messagebox.showinfo(
                "Template Berhasil Disimpan",
                f"Template import contoh berhasil disimpan ke:\n{filepath}\n\nSilakan isi data produk sesuai kolom yang tersedia lalu gunakan tombol 'Pilih File' pada dialog Import.",
                parent=parent_dlg or self
            )
        except Exception as e:
            messagebox.showerror("Gagal Simpan Template", f"Terjadi kesalahan saat menyimpan template: {e}", parent=parent_dlg or self)

    # =========================================================================
    # IMPORT PRODUCTS DIALOG (EXCEL / CSV)
    # =========================================================================
    def open_import_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Import Data Master Produk (Excel / CSV)")
        dlg.geometry("860x600")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        parsed_data = []

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📤", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Import Data Master Produk (Excel / CSV)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Unggah File Spreadsheet .xlsx atau .csv untuk Menambah & Memperbarui Produk",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # File Selection & Template Bar
        ctrl_frame = tk.Frame(card, bg="#f1f5f9", padx=12, pady=10, relief="solid", bd=1)
        ctrl_frame.pack(fill="x", pady=(0, 10))

        btn_pick = tk.Button(
            ctrl_frame, text="📂 Pilih File Excel / CSV...", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4
        )
        btn_pick.pack(side="left", padx=(0, 10))

        btn_dl = tk.Button(
            ctrl_frame, text="📋 Unduh Template Contoh", font=(FONT_NAME, 9, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4,
            command=lambda: self.download_template(dlg)
        )
        btn_dl.pack(side="left", padx=(0, 10))

        lbl_file_info = tk.Label(ctrl_frame, text="Belum ada file yang dipilih", font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg="#f1f5f9")
        lbl_file_info.pack(side="left", padx=4)

        # Preview Table Section
        tk.Label(card, text="Preview Data Terdeteksi:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(anchor="w", pady=(0, 4))

        preview_box = tk.Frame(card, bg="#ffffff")
        preview_box.pack(fill="both", expand=True, pady=(0, 8))

        prev_cols = ("no", "sku", "barcode", "name", "category", "unit", "buy_price", "sell_price", "min_stock", "init_stock")
        tree_prev = ttk.Treeview(preview_box, columns=prev_cols, show="headings", selectmode="browse", height=9)
        tree_prev.heading("no", text="No.")
        tree_prev.heading("sku", text="SKU")
        tree_prev.heading("barcode", text="Barcode")
        tree_prev.heading("name", text="Nama Produk")
        tree_prev.heading("category", text="Kategori")
        tree_prev.heading("unit", text="Satuan")
        tree_prev.heading("buy_price", text="Harga Beli")
        tree_prev.heading("sell_price", text="Harga Jual")
        tree_prev.heading("min_stock", text="Min Stok")
        tree_prev.heading("init_stock", text="Stok Awal")

        tree_prev.column("no", width=35, anchor="center")
        tree_prev.column("sku", width=80, anchor="w")
        tree_prev.column("barcode", width=110, anchor="w")
        tree_prev.column("name", width=200, anchor="w")
        tree_prev.column("category", width=110, anchor="w")
        tree_prev.column("unit", width=55, anchor="center")
        tree_prev.column("buy_price", width=85, anchor="e")
        tree_prev.column("sell_price", width=85, anchor="e")
        tree_prev.column("min_stock", width=65, anchor="center")
        tree_prev.column("init_stock", width=65, anchor="center")

        scroll_prev_y = ttk.Scrollbar(preview_box, orient="vertical", command=tree_prev.yview)
        tree_prev.configure(yscrollcommand=scroll_prev_y.set)

        tree_prev.pack(side="left", fill="both", expand=True)
        scroll_prev_y.pack(side="right", fill="y")

        lbl_summary = tk.Label(card, text="Silakan pilih file Excel (.xlsx) atau CSV (.csv) untuk memulai.", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg="#ffffff")
        lbl_summary.pack(anchor="w", pady=(0, 2))

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_exec = tk.Button(
            bottom_bar, text="🚀 Eksekusi Import Produk", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_exec.configure(state="disabled")
        btn_exec.pack(side="right", padx=(0, 8))

        def _pick_file():
            nonlocal parsed_data
            fp = filedialog.askopenfilename(
                parent=dlg,
                title="Pilih File Excel / CSV Master Produk",
                filetypes=[("Semua Format Didukung", "*.xlsx;*.csv"), ("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
            )
            if not fp:
                return

            try:
                raw_rows = []
                if fp.lower().endswith(".xlsx"):
                    if not HAS_OPENPYXL:
                        raise Exception("Modul 'openpyxl' belum terpasang di environment Python untuk membaca file .xlsx.\n\nSilakan pilih file dengan format .CSV (dapat disimpan dari Excel: Save As -> CSV UTF-8) atau jalankan 'pip install openpyxl' di terminal.")
                    wb = openpyxl.load_workbook(fp, data_only=True)
                    ws = wb.active
                    all_rows = list(ws.iter_rows(values_only=True))
                    if not all_rows or len(all_rows) < 2:
                        raise Exception("File Excel kosong atau tidak memiliki baris data!")
                    
                    headers = [str(h or "").strip().lower() for h in all_rows[0]]
                    for r in all_rows[1:]:
                        if not any(r):
                            continue
                        row_dict = {}
                        for idx, h in enumerate(headers):
                            if idx < len(r):
                                row_dict[h] = r[idx]
                        raw_rows.append(row_dict)
                else:
                    # CSV Reader
                    with open(fp, "r", encoding="utf-8-sig", errors="replace") as f:
                        sample = f.read(2048)
                        f.seek(0)
                        delim = ";" if ";" in sample and "," not in sample else ","
                        reader = csv.DictReader(f, delimiter=delim)
                        for r in reader:
                            if not any(r.values()):
                                continue
                            clean_r = {str(k or "").strip().lower(): v for k, v in r.items()}
                            raw_rows.append(clean_r)

                # Normalize keys
                parsed_data = []
                for r in raw_rows:
                    bc = r.get("barcode") or r.get("kode barcode") or r.get("kode_barcode") or ""
                    bc = str(bc).strip().lstrip("'")
                    
                    sku = r.get("sku") or r.get("kode") or r.get("kode produk") or r.get("kode_produk") or bc
                    sku = str(sku).strip()

                    name = r.get("nama produk") or r.get("nama_produk") or r.get("nama") or r.get("name") or ""
                    name = str(name).strip()

                    cat = r.get("kategori") or r.get("category") or r.get("kategori produk") or ""
                    cat = str(cat).strip()

                    unit = r.get("satuan") or r.get("unit") or "PCS"
                    unit = str(unit).strip().upper() or "PCS"

                    def _parse_num(v, default=0.0):
                        if v is None or v == "": return default
                        s = str(v).strip().replace("Rp", "").replace(".", "").replace(",", ".")
                        try:
                            return float(s)
                        except Exception:
                            return default

                    buy_p = _parse_num(r.get("harga beli") or r.get("harga_beli") or r.get("buy_price") or 0)
                    sell_p = _parse_num(r.get("harga jual") or r.get("harga_jual") or r.get("sell_price") or 0)
                    min_stk = int(_parse_num(r.get("min stok") or r.get("min_stok") or r.get("min stock") or 10, default=10))
                    init_stk = int(_parse_num(r.get("stok awal") or r.get("stok_awal") or r.get("initial stock") or 0, default=0))

                    if bc or name:
                        parsed_data.append({
                            "sku": sku or bc,
                            "barcode": bc,
                            "name": name,
                            "category_name": cat,
                            "unit": unit,
                            "buy_price": buy_p,
                            "sell_price": sell_p,
                            "min_stock": min_stk,
                            "initial_stock": init_stk
                        })

                # Populate Preview
                for row in tree_prev.get_children():
                    tree_prev.delete(row)

                for idx, p in enumerate(parsed_data[:100]):
                    tree_prev.insert("", "end", values=(
                        idx + 1,
                        p["sku"],
                        p["barcode"],
                        p["name"],
                        p["category_name"] or "-",
                        p["unit"],
                        format_rupiah(p["buy_price"]),
                        format_rupiah(p["sell_price"]),
                        p["min_stock"],
                        p["initial_stock"]
                    ))

                filename = fp.split("/")[-1].split("\\")[-1]
                lbl_file_info.configure(text=f"📄 {filename} ({len(parsed_data)} baris)")
                lbl_summary.configure(
                    text=f"✅ Siap mengimport {len(parsed_data)} produk. Produk baru akan didaftarkan, produk dengan barcode/SKU sama akan diperbarui.",
                    fg=COLOR_GREEN
                )
                btn_exec.configure(state="normal", text=f"🚀 Eksekusi Import ({len(parsed_data)} Produk)")

            except Exception as e:
                parsed_data = []
                btn_exec.configure(state="disabled")
                messagebox.showerror("Gagal Membaca File", f"Gagal memproses file:\n{e}", parent=dlg)

        btn_pick.configure(command=_pick_file)

        def _execute_import():
            if not parsed_data:
                return

            btn_exec.configure(state="disabled", text="Sedang Mengimport...")
            btn_pick.configure(state="disabled")
            lbl_loading.configure(text=f"Sedang memproses {len(parsed_data)} produk ke database...")

            store_id = client_config.get("store_id", 1)

            def _task():
                return api_client.bulk_import_products(parsed_data, store_id=store_id)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                created = res.get("created_count", 0)
                updated = res.get("updated_count", 0)
                errors = res.get("errors", [])

                err_msg = ""
                if errors:
                    err_msg = "\n\nCatatan Peringatan:\n" + "\n".join(errors[:5])
                    if len(errors) > 5:
                        err_msg += f"\n... dan {len(errors) - 5} kesalahan lainnya."

                messagebox.showinfo(
                    "Import Berhasil!",
                    f"🎉 Berhasil memproses data import!\n\n"
                    f"• Produk Baru Dibuat: {created}\n"
                    f"• Produk Diperbarui: {updated}"
                    f"{err_msg}",
                    parent=dlg
                )
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_exec.configure(state="normal", text=f"🚀 Eksekusi Import ({len(parsed_data)} Produk)")
                btn_pick.configure(state="normal")
                messagebox.showerror("Gagal Import", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_exec.configure(command=_execute_import)
        center_window(dlg, 860, 600, self.winfo_toplevel())
