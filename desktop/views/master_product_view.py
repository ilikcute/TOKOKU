import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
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
        # Lazy load categories & racks if empty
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
                min_qty = int(ent_min_stk.get().strip() or "10")

                payload = {
                    "sku": sku,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit": cb_unit.get(),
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

                payload = {
                    "sku": sku,
                    "barcode": barcode,
                    "name": name,
                    "category_id": cat_id,
                    "unit": cb_unit.get(),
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
