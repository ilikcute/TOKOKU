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
        self.units = ["PCS", "BKS", "BTL", "KOTAK", "SAK", "POUCH", "KG", "GRAM", "LTR", "PACK", "DUS", "RENCENG", "CUP"]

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
            return api_client.get_products(store_id=store_id)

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
        # Lazy load categories, racks & units if empty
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
        if not self.units:
            try:
                self.units = api_client.get_units() or []
            except Exception:
                self.units = []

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
        unit_vals = [f"{u['code']} - {u['name']}" for u in self.units] if self.units else ["PCS", "BKS", "BTL", "KG", "PACK"]
        cb_unit = ttk.Combobox(r3, values=unit_vals, state="readonly", width=14)
        if unit_vals: cb_unit.current(0)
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
        tk.Label(r5, text="Batas Min Stok:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_min_stk = ctk.CTkEntry(r5, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_stk.insert(0, "10")
        ent_min_stk.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_min_stk)

        # Initial Stocks Box
        init_box = ctk.CTkFrame(form, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        init_box.pack(fill="x", padx=15, pady=(10, 10))

        tk.Label(init_box, text="Stok Awal Produk (Opsional):", font=(FONT_NAME, 10, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED).pack(anchor="w", padx=10, pady=(8, 4))

        r_init = ctk.CTkFrame(init_box, fg_color="transparent")
        r_init.pack(fill="x", padx=10, pady=(0, 8))

        tk.Label(r_init, text="Jumlah Stok:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        ent_init_stock = ctk.CTkEntry(r_init, font=(FONT_NAME, 10), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, width=80, height=28)
        ent_init_stock.insert(0, "50")
        ent_init_stock.pack(side="left", padx=(4, 10))
        attach_focus_lifecycle(ent_init_stock)

        tk.Label(r_init, text="Lokasi Rak:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        rack_vals = [f"{r['id']} - {r['code']} ({r['name']})" for r in self.racks]
        cb_init_rack = ttk.Combobox(r_init, values=rack_vals, state="readonly", width=18)
        if rack_vals: cb_init_rack.current(0)
        cb_init_rack.pack(side="left", padx=(4, 0), ipady=2)

        # Form Legend
        tk.Label(form, text="* Wajib diisi saat menyimpan data master", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(0, 8))

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = create_btn_success(
            form, text="SIMPAN PRODUK BARU ➔", size="lg"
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
                init_qty = int(ent_init_stock.get().strip() or "0")
                unit_raw = cb_unit.get().strip()
                unit_code = unit_raw.split()[0] if unit_raw else "PCS"
                unit_id = None
                for u in self.units:
                    if u.get("code") == unit_code:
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
                    "min_display_stock": min_qty,
                    "min_warehouse_stock": min_qty,
                    "initial_warehouse_stock": init_qty,
                    "initial_display_stock": 0,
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
                self.load_data()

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
        center_window(dlg, 560, 560, self.winfo_toplevel())

    def open_edit_product_dialog(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Produk", "Pilih produk dari tabel yang ingin diedit!", parent=self)
            return

        prod_id = int(selected[0])
        prod = next((p for p in self.products if p["id"] == prod_id), None)
        if not prod:
            return

        if not self.categories:
            try:
                self.categories = api_client.get_categories() or []
            except Exception:
                self.categories = []
        if not self.units:
            try:
                self.units = api_client.get_units() or []
            except Exception:
                self.units = []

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
        unit_vals = [f"{u['code']} - {u['name']}" for u in self.units] if self.units else ["PCS", "BKS", "BTL", "KG", "PACK"]
        cb_unit = ttk.Combobox(r3, values=unit_vals, state="readonly", width=14)
        curr_u_idx = 0
        target_u = prod.get("unit", "PCS")
        for i, u in enumerate(self.units):
            if u.get("code") == target_u or u.get("id") == prod.get("unit_id"):
                curr_u_idx = i
                break
        if unit_vals: cb_unit.current(curr_u_idx)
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
        tk.Label(r5, text="Batas Min Stok:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, width=12, anchor="w").pack(side="left")
        ent_min_stk = ctk.CTkEntry(r5, font=(FONT_NAME, 11), fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=32)
        ent_min_stk.insert(0, str(prod.get("min_warehouse_stock", 10)))
        ent_min_stk.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(ent_min_stk)

        # Form Legend
        tk.Label(form, text="* Wajib diisi saat menyimpan perubahan", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(4, 8))

        lbl_loading = tk.Label(form, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(form, mode="indeterminate")

        btn_save = create_btn_primary(
            form, text="SIMPAN PERUBAHAN ➔", size="lg"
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

                min_val = int(ent_min_stk.get().strip() or "10")
                unit_raw = cb_unit.get().strip()
                unit_code = unit_raw.split()[0] if unit_raw else "PCS"
                unit_id = None
                for u in self.units:
                    if u.get("code") == unit_code:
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
                self.load_data()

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
        dlg = ctk.CTkToplevel(self)
        dlg.title("Import Data Master Produk (Excel / CSV)")
        dlg.configure(fg_color=BG_MAIN)
        dlg.transient(self)
        dlg.grab_set()

        parsed_data = []

        header_box = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=0)
        header_box.pack(fill="x")
        tk.Label(header_box, text="📤 IMPORT MASTER PRODUK DARI EXCEL / CSV", font=(FONT_NAME, 13, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD).pack(pady=12)

        body = ctk.CTkFrame(dlg, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        body.pack(fill="both", expand=True, padx=20, pady=15)

        # File Selection & Template Bar
        ctrl_frame = ctk.CTkFrame(body, fg_color=BG_INPUT_MUTED, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        ctrl_frame.pack(fill="x", padx=15, pady=(15, 10))

        btn_pick = create_btn_primary(
            ctrl_frame, text="📂 Pilih File Excel / CSV...", size="md"
        )
        btn_pick.pack(side="left", padx=10, pady=10)

        btn_dl = create_btn_outline(
            ctrl_frame, text="📋 Unduh Template Contoh", size="md",
            command=lambda: self.download_template(dlg)
        )
        btn_dl.pack(side="left", padx=4, pady=10)

        lbl_file_info = tk.Label(ctrl_frame, text="Belum ada file yang dipilih", font=(FONT_NAME, 9, "italic"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        lbl_file_info.pack(side="left", padx=12, pady=10)

        # Preview Table Section
        tk.Label(body, text="Preview Data Terdeteksi:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", padx=15, pady=(4, 4))

        preview_box = tk.Frame(body, bg=BG_SURFACE_CARD)
        preview_box.pack(fill="both", expand=True, padx=15, pady=(0, 10))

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

        # Status and Action Frame
        act_box = ctk.CTkFrame(body, fg_color="transparent")
        act_box.pack(fill="x", padx=15, pady=(0, 15))

        lbl_summary = tk.Label(act_box, text="Silakan pilih file Excel (.xlsx) atau CSV (.csv) untuk memulai.", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        lbl_summary.pack(anchor="w", pady=(0, 8))

        lbl_loading = tk.Label(act_box, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        progress = ttk.Progressbar(act_box, mode="indeterminate")

        btn_exec = create_btn_success(
            act_box, text="🚀 EKSEKUSI IMPORT PRODUK", size="lg"
        )
        btn_exec.configure(state="disabled")
        btn_exec.pack(fill="x")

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
                    # Find barcode
                    bc = r.get("barcode") or r.get("kode barcode") or r.get("kode_barcode") or ""
                    # strip leading apostrophe if present
                    bc = str(bc).strip().lstrip("'")
                    
                    sku = r.get("sku") or r.get("kode") or r.get("kode produk") or r.get("kode_produk") or bc
                    sku = str(sku).strip()

                    name = r.get("nama produk") or r.get("nama_produk") or r.get("nama") or r.get("name") or ""
                    name = str(name).strip()

                    cat = r.get("kategori") or r.get("category") or r.get("kategori produk") or ""
                    cat = str(cat).strip()

                    unit = r.get("satuan") or r.get("unit") or "PCS"
                    unit = str(unit).strip().upper() or "PCS"

                    # Numeric parsers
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
                btn_exec.configure(state="normal", text=f"🚀 EKSEKUSI IMPORT ({len(parsed_data)} PRODUK)")

            except Exception as e:
                parsed_data = []
                btn_exec.configure(state="disabled")
                messagebox.showerror("Gagal Membaca File", f"Gagal memproses file:\n{e}", parent=dlg)

        btn_pick.configure(command=_pick_file)

        def _execute_import():
            if not parsed_data:
                return

            btn_exec.configure(state="disabled", text="⏳ Sedang Mengimport...")
            btn_pick.configure(state="disabled")
            lbl_loading.configure(text=f"Sedang memproses {len(parsed_data)} produk ke database...")
            lbl_loading.pack(fill="x", pady=(0, 4), before=btn_exec)
            progress.pack(fill="x", pady=(0, 8), before=btn_exec)
            progress.start(10)

            store_id = client_config.get("store_id", 1)

            def _task():
                return api_client.bulk_import_products(parsed_data, store_id=store_id)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                progress.stop()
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
                progress.stop()
                progress.pack_forget()
                lbl_loading.pack_forget()
                btn_exec.configure(state="normal", text=f"🚀 EKSEKUSI IMPORT ({len(parsed_data)} PRODUK)")
                btn_pick.configure(state="normal")
                messagebox.showerror("Gagal Import", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_exec.configure(command=_execute_import)
        center_window(dlg, 780, 580, self.winfo_toplevel())
