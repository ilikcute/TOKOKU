import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_CYAN,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_NAME,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SUCCESS,
    TEXT_WARNING,
    attach_focus_lifecycle,
    format_rupiah,
    get_zebra_tag,
    set_entry_state,
    setup_treeview_zebra_striping,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline,
    create_btn_save, create_btn_cancel, create_btn_add, create_btn_delete, create_btn_edit
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.modal_helper import StandardModal, show_error

class MasterPromoView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.promotions = []
        self.products = []
        self.categories = []

        self._build_ui()
        self._metadata_loading = False
        self._metadata_callbacks = []
        self._load_metadata()

    def _load_metadata(self, callback=None):
        if not api_client.token:
            return
        if not hasattr(self, "_metadata_callbacks"):
            self._metadata_callbacks = []
        if callback:
            self._metadata_callbacks.append(callback)

        if getattr(self, "_metadata_loading", False):
            return

        # Jika sudah memiliki data, panggil callback langsung secara asinkron via after
        if getattr(self, "products", None) and getattr(self, "categories", None) and callback:
            try:
                self.after(0, lambda: callback(self.products, self.categories))
            except Exception:
                pass

        self._metadata_loading = True

        def _fetch():
            st_id = client_config.get("store_id", 1)
            prods = None
            if hasattr(api_client, "get_products"):
                res = api_client.get_products(store_id=st_id, limit=200, include_forecasting=False)
                if isinstance(res, dict):
                    prods = res.get("items") or []
                elif isinstance(res, list):
                    prods = res
            if prods is None and hasattr(api_client, "get_all_products"):
                res = api_client.get_all_products(store_id=st_id)
                if isinstance(res, list):
                    prods = res
            if not isinstance(prods, list):
                prods = []
            cats = api_client.get_categories() or []
            if not isinstance(cats, list):
                cats = []
            return prods, cats

        def _done(res):
            self._metadata_loading = False
            if not self.winfo_exists():
                return
            prods, cats = res
            self.products = prods
            self.categories = cats
            cbs = list(getattr(self, "_metadata_callbacks", []))
            self._metadata_callbacks = []
            for cb in cbs:
                try:
                    cb(self.products, self.categories)
                except Exception as e:
                    print(f"[MasterPromoView] Metadata callback error: {e}")

        def _on_err(err):
            self._metadata_loading = False
            self._metadata_callbacks = []
            print(f"[MasterPromoView] Gagal load metadata: {err}")

        run_in_background(_fetch, on_done=_done, on_error=_on_err, root=self)

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Single Unified Control Toolbar Card
        unified_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        unified_card.pack(fill="x", pady=(0, 8))

        u_inner = tk.Frame(unified_card, bg=BG_SURFACE_CARD, padx=12, pady=SP_8)
        u_inner.pack(fill="x")

        # Row 1: Title & Action CRUD Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="MASTER DATA PROMOSI & DISKON",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_secondary(r1, text="Segarkan", command=self.load_data)
        btn_refresh.pack(side="right", padx=(2, 0))

        self.btn_del = create_btn_danger(r1, text="Hapus Promosi", command=self._delete_selected_promo)
        self.btn_del.pack(side="right", padx=2)
        self.btn_del.configure(state="disabled")

        self.btn_edit = create_btn_primary(r1, text="Edit Promosi", command=self._edit_selected_promo)
        self.btn_edit.pack(side="right", padx=2)
        self.btn_edit.configure(state="disabled")

        btn_add = create_btn_add(r1, text="Tambah Promosi", command=self.open_add_promo_dialog)
        btn_add.pack(side="right", padx=2)

        # Row 2: Search, Filter Type, Status Filter, Reset, and Live Count Info
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(2, 4))
        self.ent_search = ctk.CTkEntry(
            r2, placeholder_text="Filter kode / nama promosi...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=200
        )
        self.ent_search.pack(side="left", padx=(0, 8))
        self.ent_search.bind("<KeyRelease>", self._on_search_key)
        attach_focus_lifecycle(self.ent_search)

        tk.Label(r2, text="Tipe:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_type = ttk.Combobox(r2, state="readonly", width=18, values=[
            "Semua Tipe", "Potongan Langsung", "Beli X Gratis Y", "Minimal Belanja"
        ])
        self.cb_filter_type.pack(side="left", padx=(0, 8))
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_type.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        tk.Label(r2, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_status = ttk.Combobox(r2, state="readonly", width=12, values=["Semua Status", "Aktif", "Nonaktif"])
        self.cb_filter_status.pack(side="left", padx=(0, 8))
        self.cb_filter_status.set("Semua Status")
        self.cb_filter_status.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        btn_reset_filter = create_btn_secondary(r2, text="↺ Reset", size="sm", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 8))

        self.lbl_count_info = tk.Label(
            r2, text="Total: 0 promosi", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_count_info.pack(side="right", padx=(0, 4))

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "target", "type", "discount", "min_qty", "min_amount", "stacking", "period", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Promo")
        self.tree.heading("name", text="Nama Promosi")
        self.tree.heading("target", text="Target Item/Kategori")
        self.tree.heading("type", text="Tipe Promo")
        self.tree.heading("discount", text="Nilai Diskon")
        self.tree.heading("min_qty", text="Min Qty")
        self.tree.heading("min_amount", text="Min Belanja")
        self.tree.heading("stacking", text="Stacking / Tier")
        self.tree.heading("period", text="Periode Berlaku")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("code", width=95, anchor="w")
        self.tree.column("name", width=170, anchor="w")
        self.tree.column("target", width=160, anchor="w")
        self.tree.column("type", width=120, anchor="center")
        self.tree.column("discount", width=95, anchor="e")
        self.tree.column("min_qty", width=60, anchor="center")
        self.tree.column("min_amount", width=95, anchor="e")
        self.tree.column("stacking", width=100, anchor="center")
        self.tree.column("period", width=150, anchor="center")
        self.tree.column("status", width=75, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self._edit_selected_promo())
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st)
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st)

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_status.set("Semua Status")
        self.load_data(reset_page=True)

    def _on_search_key(self, event=None):
        keysym = getattr(event, "keysym", "") if event is not None else ""
        if keysym in ("Return", "Up", "Down"):
            return
        if getattr(self, "_promo_search_job", None) is not None:
            try:
                self.after_cancel(self._promo_search_job)
            except Exception:
                pass
        self._promo_search_job = self.after(320, lambda: self.load_data(reset_page=True))

    def load_data(self, reset_page=True):
        if not api_client.token:
            return
        if getattr(self, "_promo_loading", False):
            return
        self._promo_loading = True
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        q = self.ent_search.get().strip() or None

        ft = self.cb_filter_type.get() if hasattr(self, "cb_filter_type") else "Semua Tipe"
        if ft == "Potongan Langsung":
            promo_type = "DIRECT_DISCOUNT"
        elif ft == "Beli X Gratis Y":
            promo_type = "BUY_X_GET_Y"
        elif ft == "Minimal Belanja":
            promo_type = "MIN_PURCHASE"
        else:
            promo_type = None

        st = self.cb_filter_status.get() if hasattr(self, "cb_filter_status") else "Semua Status"
        if st == "Aktif":
            is_active = True
        elif st == "Nonaktif":
            is_active = False
        else:
            is_active = None

        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _fetch():
            return api_client.get_promotions(q=q, promo_type=promo_type, is_active=is_active, page=page, limit=eff_limit) or {}

        def _update_ui(res):
            self._promo_loading = False
            if not self.winfo_exists():
                return
            if isinstance(res, dict):
                self.promotions = res.get("items") or []
                self.total_count = res.get("total_count") or len(self.promotions)
            elif isinstance(res, list):
                self.promotions = res
                self.total_count = len(res)
            else:
                self.promotions = []
                self.total_count = 0
            self.paginator.set_loading(False)
            self._render_table()

        def _on_err(err):
            self._promo_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data promosi: {err}", parent=self)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)
        self._load_metadata()

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, pr in enumerate(self.promotions):
            ptype = pr.get("promo_type", "DIRECT_DISCOUNT")
            if ptype == "DIRECT_DISCOUNT":
                disc_str = f"{pr['discount_percent']}%" if pr.get("discount_percent") else format_rupiah(pr.get("discount_amount", 0))
                type_label = "Potongan Langsung"
            elif ptype == "BUY_X_GET_Y":
                rew_name = pr.get("reward_product_name") or "Item Sama"
                disc_str = f"Gratis {pr.get('reward_qty', 1)} {rew_name}"
                type_label = "Beli X Gratis Y"
            elif ptype == "MIN_PURCHASE":
                disc_str = f"{pr['discount_percent']}%" if pr.get("discount_percent") else format_rupiah(pr.get("discount_amount", 0))
                type_label = "Minimal Belanja"
            else:
                disc_str = format_rupiah(pr.get("discount_amount", 0))
                type_label = ptype

            stack_str = "Stackable" if pr.get("is_stackable") else "Best Value"
            tier_str = pr.get("target_tier", "ALL")
            if tier_str != "ALL":
                stack_str += f" ({tier_str})"

            sd = pr.get("start_date") or "-"
            ed = pr.get("end_date") or "-"
            period_str = f"{sd} s.d {ed}" if (sd != "-" or ed != "-") else "Selamanya"
            is_act = pr.get("is_active", True)

            self.tree.insert("", "end", iid=str(pr["id"]), values=(
                base_num + idx + 1,
                pr.get("code", "-"),
                pr.get("name", "-"),
                pr.get("product_name", "Seluruh Produk"),
                type_label,
                disc_str,
                pr.get("min_purchase_qty", 1),
                format_rupiah(pr.get("min_purchase_amount", 0)),
                stack_str,
                period_str,
                "Aktif" if is_act else "Nonaktif"
            ), tags=(get_zebra_tag(idx),))

        total = getattr(self, "total_count", len(self.promotions))
        if hasattr(self, "lbl_count_info"):
            self.lbl_count_info.configure(text=f"Total: {total} promosi")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()

    def _delete_selected_promo(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Promo", "Silakan pilih promosi yang ingin dihapus!", parent=self)
            return

        promo_id = int(selected[0])
        promo = next((pr for pr in self.promotions if pr["id"] == promo_id), None)
        promo_name = promo["name"] if promo else f"ID {promo_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus promosi '{promo_name}'?", parent=self):
            try:
                api_client.delete_promotion(promo_id)
                messagebox.showinfo("Sukses", f"Promosi '{promo_name}' berhasil dinonaktifkan.", parent=self)
                self.load_data()
                # Sinkronkan update promosi ke POSView jika sedang berjalan
                pos_v = getattr(self.main_app, "views", {}).get("pos") if hasattr(self.main_app, "views") else None
                if pos_v and hasattr(pos_v, "load_active_promotions"):
                    pos_v.load_active_promotions()
            except Exception as e:
                show_error("Gagal Menonaktifkan Promosi", e, parent=self)

    def _edit_selected_promo(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Promo", "Silakan pilih promosi yang ingin diedit!", parent=self)
            return
        promo_id = int(selected[0])
        promo = next((pr for pr in self.promotions if pr["id"] == promo_id), None)
        if promo:
            self._open_promo_form_dialog(promo=promo)

    def open_add_promo_dialog(self):
        self._open_promo_form_dialog(promo=None)

    def _open_promo_form_dialog(self, promo=None):
        """⚡ Modern StandardModal: Dialog Parameter Promosi & Diskon."""
        is_edit = promo is not None
        dlg = StandardModal(
            self,
            title="Edit Promosi & Diskon" if is_edit else "Tambah Promosi & Diskon Baru",
            width=860,
            height=720,
            icon_symbol="",
            subtitle="Konfigurasi target item, tipe diskon, jagaan margin, dan integrasi price tag POS",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Promosi" if not is_edit else "Simpan Perubahan", size="sm")
        btn_save.pack(side="right", padx=(0, 8))

        btn_simulate = create_btn_primary(dlg.bottom_bar, text="Jalankan Simulasi Margin", size="sm")
        btn_simulate.pack(side="left", padx=8)

        # 3. SCROLLABLE / EXPANDABLE CONTENT CARD
        content_frame = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=10)
        content_frame.pack(fill="both", expand=True)

        # --- Sub-Card 1: Basic Promo Info ---
        card1 = tk.LabelFrame(content_frame, text=" 1. INFORMASI & TARGET PROMOSI ", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, padx=12, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card1.pack(fill="x", pady=(0, 8))
        card1.columnconfigure(0, weight=0, minsize=120)
        card1.columnconfigure(1, weight=1)
        card1.columnconfigure(2, weight=0, minsize=110)
        card1.columnconfigure(3, weight=1)

        # Row 0: Kode & Nama
        tk.Label(card1, text="Kode Promo *", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
        ent_code = tk.Entry(card1, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_code.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=SP_4, ipady=3)
        attach_focus_lifecycle(ent_code)
        if is_edit:
            ent_code.insert(0, promo.get("code", ""))
            ent_code.configure(state="disabled")
        else:
            # Auto-suggest
            next_num = getattr(self, "total_count", len(self.promotions)) + 1
            ent_code.insert(0, f"PRM-{next_num:04d}")

        tk.Label(card1, text="Nama Promosi *", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_4)
        ent_name = tk.Entry(card1, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_name.grid(row=0, column=3, sticky="ew", pady=SP_4, ipady=3)
        attach_focus_lifecycle(ent_name)
        if is_edit:
            ent_name.insert(0, promo.get("name", ""))

        # Row 1: Tipe Promo & Target Scope
        tk.Label(card1, text="Tipe Promo *", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
        cb_type = ttk.Combobox(card1, values=[
            "Potongan Langsung (Direct Discount)",
            "Beli X Gratis Y (Buy X Get Y)",
            "Minimal Belanja (Min Spending)"
        ], state="readonly", font=(FONT_NAME, 9))
        cb_type.grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=SP_4, ipady=3)

        ptype_val = promo.get("promo_type", "DIRECT_DISCOUNT") if is_edit else "DIRECT_DISCOUNT"
        if ptype_val == "BUY_X_GET_Y":
            cb_type.current(1)
        elif ptype_val == "MIN_PURCHASE":
            cb_type.current(2)
        else:
            cb_type.current(0)

        tk.Label(card1, text="Target Promo *", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_4)
        cb_target_scope = ttk.Combobox(card1, values=[
            "Produk Spesifik (Pilih SKU)",
            "Per Kategori Produk",
            "Seluruh Produk Toko"
        ], state="readonly", font=(FONT_NAME, 9))
        cb_target_scope.grid(row=1, column=3, sticky="ew", pady=SP_4, ipady=3)

        if is_edit and promo.get("product_id"):
            cb_target_scope.current(0)
        elif is_edit and promo.get("category_id"):
            cb_target_scope.current(1)
        elif is_edit:
            cb_target_scope.current(2)
        else:
            cb_target_scope.current(0)

        # Row 2: Dynamic Target Selector & Search
        tk.Label(card1, text="Pilih Produk Target", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_4)

        # Search Box Container for Target Product (Name, Barcode, SKU, Code)
        f_search_prod = tk.Frame(card1, bg=BG_INPUT_FIELD, relief="solid", bd=1, highlightthickness=1, highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_FOCUS)
        f_search_prod.grid(row=2, column=1, sticky="ew", padx=(0, 10), pady=SP_4)

        PROD_SEARCH_HINT = "Cari Nama / Barcode / SKU / Kode..."
        ent_search_prod = tk.Entry(f_search_prod, font=(FONT_NAME, 8), bg=BG_INPUT_FIELD, fg=TEXT_MUTED, relief="flat", bd=0)
        ent_search_prod.insert(0, PROD_SEARCH_HINT)
        ent_search_prod.pack(side="left", fill="x", expand=True, padx=(6, 2), ipady=3)

        btn_clear_prod = UIButton(f_search_prod, text="Batal", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_FIELD, activebackground=BG_INPUT_FIELD, activeforeground=TEXT_PRIMARY, bd=0, relief="flat", cursor="hand2")
        btn_clear_prod.pack(side="right", padx=(2, 6))

        has_prods = bool(self.products)
        prod_placeholder = ["-- Pilih Produk --"] if has_prods else ["-- Memuat produk dari server... --"]
        prod_items = ["-- Pilih Produk --"] + [f"{p['id']} | {p.get('barcode','-')} | {p['name']} | Rp {p.get('sell_price',0):,.0f}" for p in self.products] if has_prods else prod_placeholder
        cb_product = ttk.Combobox(card1, values=prod_items, state="readonly", font=(FONT_NAME, 8))
        cb_product.grid(row=2, column=2, columnspan=2, sticky="ew", pady=SP_4, ipady=3)
        cb_product.current(0)

        if is_edit and promo.get("product_id") and has_prods:
            target_pid = promo["product_id"]
            for idx, p in enumerate(self.products):
                if p["id"] == target_pid:
                    cb_product.current(idx + 1)
                    break

        # Row 3: Category / Reward Product Selector & Search
        lbl_cat_rew = tk.Label(card1, text="Kategori / Hadiah", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        lbl_cat_rew.grid(row=3, column=0, sticky="w", pady=SP_4)

        has_cats = bool(self.categories)
        cat_placeholder = ["-- Pilih Kategori --"] if has_cats else ["-- Memuat kategori... --"]
        cat_items = ["-- Pilih Kategori --"] + [f"{c['id']} | {c['name']}" for c in self.categories] if has_cats else cat_placeholder
        cb_category = ttk.Combobox(card1, values=cat_items, state="readonly", font=(FONT_NAME, 8))
        cb_category.grid(row=3, column=1, sticky="ew", padx=(0, 10), pady=SP_4, ipady=3)
        cb_category.current(0)
        if is_edit and promo.get("category_id") and has_cats:
            target_cid = promo["category_id"]
            for idx, c in enumerate(self.categories):
                if c["id"] == target_cid:
                    cb_category.current(idx + 1)
                    break

        lbl_rew_prod = tk.Label(card1, text="Item Hadiah (Gratis)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD)
        lbl_rew_prod.grid(row=3, column=2, sticky="w", pady=SP_4)

        f_rew_box = tk.Frame(card1, bg=BG_SURFACE_CARD)
        f_rew_box.grid(row=3, column=3, sticky="ew", pady=SP_4)

        f_search_rew = tk.Frame(f_rew_box, bg=BG_INPUT_FIELD, relief="solid", bd=1, highlightthickness=1, highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_FOCUS)
        f_search_rew.pack(side="left", padx=(0, 4))

        REW_SEARCH_HINT = "Cari..."
        ent_search_rew = tk.Entry(f_search_rew, font=(FONT_NAME, 8), bg=BG_INPUT_FIELD, fg=TEXT_MUTED, relief="flat", bd=0, width=11)
        ent_search_rew.insert(0, REW_SEARCH_HINT)
        ent_search_rew.pack(side="left", fill="x", expand=True, padx=(4, 2), ipady=3)

        btn_clear_rew = UIButton(f_search_rew, text="Batal", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_FIELD, activebackground=BG_INPUT_FIELD, activeforeground=TEXT_PRIMARY, bd=0, relief="flat", cursor="hand2")
        btn_clear_rew.pack(side="right", padx=(2, 4))

        cb_reward_prod = ttk.Combobox(f_rew_box, values=prod_items, state="readonly", font=(FONT_NAME, 8))
        cb_reward_prod.pack(side="left", fill="x", expand=True, ipady=3)
        cb_reward_prod.current(0)
        if is_edit and promo.get("reward_product_id") and has_prods:
            target_rid = promo["reward_product_id"]
            for idx, p in enumerate(self.products):
                if p["id"] == target_rid:
                    cb_reward_prod.current(idx + 1)
                    break

        # --- Sub-Card 2: Discount Value & Threshold ---
        card2 = tk.LabelFrame(content_frame, text=" 2. NILAI DISKON & SYARAT BELANJA ", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, padx=12, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card2.pack(fill="x", pady=(0, 8))
        card2.columnconfigure(0, weight=0, minsize=120)
        card2.columnconfigure(1, weight=1)
        card2.columnconfigure(2, weight=0, minsize=110)
        card2.columnconfigure(3, weight=1)

        # Row 0: Diskon % & Diskon Rp
        tk.Label(card2, text="Diskon Persen (%)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
        ent_disc_pct = tk.Entry(card2, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_disc_pct.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=SP_4, ipady=3)
        ent_disc_pct.insert(0, str(promo.get("discount_percent", 0.0)) if is_edit else "0")
        attach_focus_lifecycle(ent_disc_pct)

        tk.Label(card2, text="Diskon Nominal (Rp)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=2, sticky="w", pady=SP_4)
        ent_disc_amt = tk.Entry(card2, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_disc_amt.grid(row=0, column=3, sticky="ew", pady=SP_4, ipady=3)
        ent_disc_amt.insert(0, str(int(promo.get("discount_amount", 0))) if is_edit else "0")
        attach_focus_lifecycle(ent_disc_amt)

        # Row 1: Min Qty & Min Spend
        tk.Label(card2, text="Min Beli (Qty)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
        ent_min_qty = tk.Entry(card2, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_min_qty.grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=SP_4, ipady=3)
        ent_min_qty.insert(0, str(promo.get("min_purchase_qty", 1)) if is_edit else "1")
        attach_focus_lifecycle(ent_min_qty)

        tk.Label(card2, text="Min Belanja (Rp)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=2, sticky="w", pady=SP_4)
        ent_min_spend = tk.Entry(card2, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_min_spend.grid(row=1, column=3, sticky="ew", pady=SP_4, ipady=3)
        ent_min_spend.insert(0, str(int(promo.get("min_purchase_amount", 0))) if is_edit else "0")
        attach_focus_lifecycle(ent_min_spend)

        # Row 2: Dates with Calendar Picker
        tk.Label(card2, text="Tanggal Mulai", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_4)
        f_start = tk.Frame(card2, bg=BG_SURFACE_CARD)
        f_start.grid(row=2, column=1, sticky="ew", padx=(0, 10), pady=SP_4)
        ent_start_date = tk.Entry(f_start, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_start_date.pack(side="left", fill="x", expand=True, ipady=3)
        attach_focus_lifecycle(ent_start_date)
        if is_edit and promo.get("start_date") and promo["start_date"] != "-":
            ent_start_date.insert(0, str(promo["start_date"]))
        btn_pick_start = create_btn_primary(
            f_start, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_start_date, ent_start_date.get(), title="Pilih Tanggal Mulai Promo")
        )
        btn_pick_start.pack(side="right", padx=(4, 0))

        tk.Label(card2, text="Tanggal Berakhir", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=2, sticky="w", pady=SP_4)
        f_end = tk.Frame(card2, bg=BG_SURFACE_CARD)
        f_end.grid(row=2, column=3, sticky="ew", pady=SP_4)
        ent_end_date = tk.Entry(f_end, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_end_date.pack(side="left", fill="x", expand=True, ipady=3)
        attach_focus_lifecycle(ent_end_date)
        if is_edit and promo.get("end_date") and promo["end_date"] != "-":
            ent_end_date.insert(0, str(promo["end_date"]))
        btn_pick_end = create_btn_primary(
            f_end, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_end_date, ent_end_date.get(), title="Pilih Tanggal Berakhir Promo")
        )
        btn_pick_end.pack(side="right", padx=(4, 0))

        # --- Sub-Card 3: Stacking Policy & Jagaan Margin ---
        card3 = tk.LabelFrame(content_frame, text=" 3. KEBIJAKAN STACKING, TIER MEMBER & JAGAAN MARGIN ", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, padx=12, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card3.pack(fill="x", pady=(0, 8))

        # Row 1: Kebijakan Stacking & Floor Price Protection
        f_stack1 = tk.Frame(card3, bg=BG_SURFACE_CARD)
        f_stack1.pack(fill="x", pady=2)

        var_stackable = tk.BooleanVar(value=bool(promo.get("is_stackable", False)) if is_edit else False)
        chk_stackable = tk.Checkbutton(
            f_stack1, text="Boleh Digabung dengan Diskon Member (Stackable)",
            variable=var_stackable, font=(FONT_NAME, 8, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_SURFACE_CARD
        )
        chk_stackable.pack(side="left")

        var_floor = tk.BooleanVar(value=bool(promo.get("floor_price_protection", True)) if is_edit else True)
        chk_floor = tk.Checkbutton(
            f_stack1, text="Proteksi Floor Price (Batas bawah harga tidak boleh di bawah HPP modal)",
            variable=var_floor, font=(FONT_NAME, 8, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_SURFACE_CARD
        )
        chk_floor.pack(side="left", padx=(SP_16, SP_0))

        # Row 2: Integrasi Price Tag POS
        f_stack2 = tk.Frame(card3, bg=BG_SURFACE_CARD)
        f_stack2.pack(fill="x", pady=(4, 2))

        var_auto_pt = tk.BooleanVar(value=bool(promo.get("auto_price_tag", True)) if is_edit else True)
        chk_auto_pt = tk.Checkbutton(
            f_stack2, text="Otomatis Antrean Cetak Price Tag Promo",
            variable=var_auto_pt, font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_SURFACE_CARD
        )
        chk_auto_pt.pack(side="left")

        # Row 3: Target Member Tier & Simulation Test Tier
        f_tier = tk.Frame(card3, bg=BG_SURFACE_CARD)
        f_tier.pack(fill="x", pady=(4, 0))
        tk.Label(f_tier, text="Target Tier Member:", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 6))
        cb_tier = ttk.Combobox(f_tier, values=["ALL", "REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly", width=12, font=(FONT_NAME, 8))
        cb_tier.pack(side="left", padx=(SP_0, SP_16))
        cb_tier.set(promo.get("target_tier", "ALL") if is_edit else "ALL")

        tk.Label(f_tier, text="Uji Simulasi Konsumen:", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 6))
        cb_sim_tier = ttk.Combobox(f_tier, values=["REGULAR (0%)", "SILVER (2%)", "GOLD (5%)", "PLATINUM (10%)"], state="readonly", width=16, font=(FONT_NAME, 8))
        cb_sim_tier.pack(side="left")
        cb_sim_tier.set("PLATINUM (10%)")

        # --- Sub-Card 4: Live Interactive Price & Margin Simulator ---
        card4 = tk.LabelFrame(content_frame, text=" 4. LIVE SIMULATOR HARGA & PROTEKSI MARGIN KONSUMEN ", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, padx=12, pady=8, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card4.pack(fill="both", expand=True)

        self.lbl_sim_status = tk.Label(
            card4, text="Status Margin: AMAN (Siap Disimulasikan)", font=(FONT_NAME, 9, "bold"),
            fg=COLOR_GREEN, bg=BG_SUCCESS, padx=8, pady=4, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT
        )
        self.lbl_sim_status.pack(fill="x", pady=(0, 6))

        # Simulation Grid Display
        f_sim_grid = tk.Frame(card4, bg=BG_INPUT_MUTED)
        f_sim_grid.pack(fill="x")
        for i in range(5):
            f_sim_grid.columnconfigure(i, weight=1)

        # Col 0: HPP Modal
        tk.Label(f_sim_grid, text="HPP Modal", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w")
        lbl_sim_hpp = tk.Label(f_sim_grid, text="Rp 0", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED)
        lbl_sim_hpp.grid(row=1, column=0, sticky="w")

        # Col 1: Harga Normal & Margin
        tk.Label(f_sim_grid, text="Harga Normal & Margin", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=1, sticky="w")
        lbl_sim_normal = tk.Label(f_sim_grid, text="Rp 0 (Margin: 0%)", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED)
        lbl_sim_normal.grid(row=1, column=1, sticky="w")

        # Col 2: Total Diskon
        tk.Label(f_sim_grid, text="Potongan Promo / Member", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w")
        lbl_sim_disc = tk.Label(f_sim_grid, text="- Rp 0", font=(FONT_NAME, 9, "bold"), fg=COLOR_RED, bg=BG_INPUT_MUTED)
        lbl_sim_disc.grid(row=1, column=2, sticky="w")

        # Col 3: Harga Akhir Konsumen
        tk.Label(f_sim_grid, text="Harga Akhir Konsumen", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=3, sticky="w")
        lbl_sim_final = tk.Label(f_sim_grid, text="Rp 0", font=(FONT_NAME, 11, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED)
        lbl_sim_final.grid(row=1, column=3, sticky="w")

        # Col 4: Sisa Margin Baru
        tk.Label(f_sim_grid, text="Sisa Margin Promo", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=4, sticky="w")
        lbl_sim_margin = tk.Label(f_sim_grid, text="Rp 0 (0%)", font=(FONT_NAME, 10, "bold"), fg=COLOR_GREEN, bg=BG_INPUT_MUTED)
        lbl_sim_margin.grid(row=1, column=4, sticky="w")

        lbl_sim_warning = tk.Label(card4, text="", font=(FONT_NAME, 8, "bold"), fg=COLOR_RED, bg=BG_INPUT_MUTED)
        lbl_sim_warning.pack(anchor="w", pady=(4, 0))

        # --- Helper Ekstraksi ID Combobox & Dynamic Filter ---
        def _get_combo_id(combobox):
            """Mengekstrak ID numerik bersih dari pilihan combobox berformat 'id | ...'"""
            val = combobox.get().strip()
            if val and "|" in val and not val.startswith("--"):
                try:
                    return int(val.split("|")[0].strip())
                except Exception:
                    return None
            return None

        def _match_products_filter(prods, query):
            """Memfilter daftar produk berdasarkan nama, barcode, sku, code, atau id."""
            q = (query or "").strip().lower()
            if not q:
                return list(prods)
            exact = []
            partial = []
            for p in prods:
                p_bc = str(p.get("barcode") or "").strip().lower()
                p_sku = str(p.get("sku") or "").strip().lower()
                p_code = str(p.get("code") or "").strip().lower()
                p_id = str(p.get("id") or "").strip().lower()
                p_name = str(p.get("name") or "").strip().lower()

                if q in (p_bc, p_sku, p_code, p_id):
                    exact.append(p)
                elif q in p_name or (p_bc and q in p_bc) or (p_sku and q in p_sku) or (p_code and q in p_code) or q == p_id:
                    partial.append(p)

            return exact + [p for p in partial if p not in exact]

        def _get_prod_search_query():
            try:
                txt = ent_search_prod.get().strip()
                return "" if txt == PROD_SEARCH_HINT else txt
            except Exception:
                return ""

        def _get_rew_search_query():
            try:
                txt = ent_search_rew.get().strip()
                return "" if txt == REW_SEARCH_HINT else txt
            except Exception:
                return ""

        def _render_product_matches(matches, q, auto_select):
            if not dlg.winfo_exists():
                return
            if matches:
                p_list = [f"-- {len(matches)} Produk Cocok (Pilih) --"] + [
                    f"{p['id']} | {p.get('barcode','-')} | {p['name']} | Rp {p.get('sell_price',0):,.0f}"
                    for p in matches
                ]
                cb_product.configure(values=p_list)

                first_p = matches[0]
                first_bc = str(first_p.get("barcode") or "").strip().lower()
                first_sku = str(first_p.get("sku") or "").strip().lower()
                first_code = str(first_p.get("code") or "").strip().lower()
                first_id = str(first_p.get("id") or "").strip().lower()
                is_exact = q.lower() in (first_bc, first_sku, first_code, first_id)

                if (auto_select or len(matches) == 1 or is_exact) and len(p_list) > 1:
                    cb_product.current(1)
                    _sync_form_state("product")
                    if auto_select:
                        if "Potongan Langsung" in cb_type.get():
                            ent_disc_pct.focus_set()
                        elif "Beli X" in cb_type.get():
                            ent_min_qty.focus_set()
                else:
                    cb_product.current(0)
            else:
                cb_product.configure(values=["-- Tidak ada produk yang cocok --"])
                cb_product.current(0)

        def _apply_product_search(auto_select=False, preserve_id=None, prods_list=None):
            """Memfilter opsi produk pada cb_product secara instan berdasarkan pencarian."""
            if not dlg.winfo_exists():
                return
            prods = list(prods_list if prods_list is not None else getattr(self, "products", []) or [])
            q = _get_prod_search_query()
            current_pid = preserve_id or _get_combo_id(cb_product)

            if not q:
                p_list = ["-- Pilih Produk --"] + [
                    f"{p['id']} | {p.get('barcode','-')} | {p['name']} | Rp {p.get('sell_price',0):,.0f}"
                    for p in prods
                ] if prods else ["-- Memuat produk dari server... --"]
                cb_product.configure(values=p_list)
                sel_p_idx = 0
                if current_pid:
                    for idx, p in enumerate(prods):
                        if p["id"] == current_pid:
                            sel_p_idx = idx + 1
                            break
                cb_product.current(sel_p_idx)
                return

            matches = _match_products_filter(prods, q)
            if matches:
                _render_product_matches(matches, q, auto_select)
                return

            if q and len(q.strip()) >= 2:
                cb_product.configure(values=["-- Mencari di server... --"])
                cb_product.current(0)
                search_q = q.strip()
                dlg._latest_prod_search_q = search_q

                def _on_server_done(server_matches):
                    if not dlg.winfo_exists() or getattr(dlg, "_latest_prod_search_q", None) != search_q:
                        return
                    all_prods = getattr(self, "products", []) or []
                    if server_matches:
                        for sm in server_matches:
                            if not any(p["id"] == sm["id"] for p in all_prods):
                                all_prods.append(sm)
                    _render_product_matches(server_matches or [], search_q, auto_select)

                run_in_background(
                    lambda: api_client.search_products_light(query=search_q, limit=30) or [],
                    on_done=_on_server_done,
                    on_error=lambda err: _render_product_matches([], search_q, auto_select),
                    root=dlg
                )
            else:
                _render_product_matches([], q, auto_select)

        def _render_reward_matches(matches, q, auto_select):
            if not dlg.winfo_exists():
                return
            if matches:
                val_list = [f"-- {len(matches)} Item Hadiah Cocok --"] + [
                    f"{p['id']} | {p.get('barcode','-')} | {p['name']} | Rp {p.get('sell_price',0):,.0f}"
                    for p in matches
                ]
                cb_reward_prod.configure(values=val_list)

                first_p = matches[0]
                first_bc = str(first_p.get("barcode") or "").strip().lower()
                first_sku = str(first_p.get("sku") or "").strip().lower()
                first_code = str(first_p.get("code") or "").strip().lower()
                first_id = str(first_p.get("id") or "").strip().lower()
                is_exact = q.lower() in (first_bc, first_sku, first_code, first_id)

                if auto_select or len(matches) == 1 or is_exact:
                    cb_reward_prod.current(1)
                    _sync_form_state("reward")
                else:
                    cb_reward_prod.current(0)
            else:
                cb_reward_prod.configure(values=["-- Tidak ada item hadiah cocok --"])
                cb_reward_prod.current(0)

        def _apply_reward_search(auto_select=False, preserve_product_id=None):
            """Memfilter item hadiah di cb_reward_prod berdasarkan kategori dan kata kunci cari."""
            if not dlg.winfo_exists():
                return
            prods = getattr(self, "products", []) or []
            selected_cat_id = _get_combo_id(cb_category)
            if selected_cat_id is not None:
                candidates = [p for p in prods if p.get("category_id") == selected_cat_id]
            else:
                candidates = list(prods)

            q = _get_rew_search_query()
            current_chosen = preserve_product_id or _get_combo_id(cb_reward_prod)

            if not q:
                val_list = ["-- Pilih Produk Hadiah --"] + [
                    f"{p['id']} | {p.get('barcode','-')} | {p['name']} | Rp {p.get('sell_price',0):,.0f}"
                    for p in candidates
                ] if candidates else ["-- Tidak ada produk di kategori ini --"]
                cb_reward_prod.configure(values=val_list)

                sel_idx = 0
                if current_chosen:
                    for idx, p in enumerate(candidates):
                        if p["id"] == current_chosen:
                            sel_idx = idx + 1
                            break
                cb_reward_prod.current(sel_idx)
                return

            matches = _match_products_filter(candidates, q)
            if matches:
                _render_reward_matches(matches, q, auto_select)
                return

            if q and len(q.strip()) >= 2:
                cb_reward_prod.configure(values=["-- Mencari di server... --"])
                cb_reward_prod.current(0)
                search_q = q.strip()
                dlg._latest_rew_search_q = search_q

                def _on_rew_server_done(server_matches):
                    if not dlg.winfo_exists() or getattr(dlg, "_latest_rew_search_q", None) != search_q:
                        return
                    all_prods = getattr(self, "products", []) or []
                    if server_matches:
                        for sm in server_matches:
                            if not any(p["id"] == sm["id"] for p in all_prods):
                                all_prods.append(sm)
                        if selected_cat_id is not None:
                            server_matches = [p for p in server_matches if p.get("category_id") == selected_cat_id]
                    _render_reward_matches(server_matches or [], search_q, auto_select)

                run_in_background(
                    lambda: api_client.search_products_light(query=search_q, limit=30) or [],
                    on_done=_on_rew_server_done,
                    on_error=lambda err: _render_reward_matches([], search_q, auto_select),
                    root=dlg
                )
            else:
                _render_reward_matches([], q, auto_select)

        def _filter_reward_products(selected_cat_id=None, preserve_product_id=None):
            _apply_reward_search(auto_select=False, preserve_product_id=preserve_product_id)

        def _clear_prod_search():
            cur_st = ent_search_prod.cget("state")
            if cur_st == "disabled":
                ent_search_prod.configure(state="normal")
            ent_search_prod.delete(0, "end")
            ent_search_prod.insert(0, PROD_SEARCH_HINT)
            ent_search_prod.configure(fg=TEXT_MUTED)
            if cur_st == "disabled":
                ent_search_prod.configure(state="disabled")
            _apply_product_search()
            if cur_st != "disabled":
                ent_search_prod.focus_set()

        def _clear_rew_search():
            cur_st = ent_search_rew.cget("state")
            if cur_st == "disabled":
                ent_search_rew.configure(state="normal")
            ent_search_rew.delete(0, "end")
            ent_search_rew.insert(0, REW_SEARCH_HINT)
            ent_search_rew.configure(fg=TEXT_MUTED)
            if cur_st == "disabled":
                ent_search_rew.configure(state="disabled")
            _apply_reward_search()
            if cur_st != "disabled":
                ent_search_rew.focus_set()

        def _on_search_prod_focus_in(e):
            if ent_search_prod.get() == PROD_SEARCH_HINT:
                ent_search_prod.delete(0, "end")
                ent_search_prod.configure(fg=TEXT_PRIMARY)

        def _on_search_prod_focus_out(e):
            if not ent_search_prod.get().strip():
                ent_search_prod.delete(0, "end")
                ent_search_prod.insert(0, PROD_SEARCH_HINT)
                ent_search_prod.configure(fg=TEXT_MUTED)

        def _on_search_rew_focus_in(e):
            if ent_search_rew.get() == REW_SEARCH_HINT:
                ent_search_rew.delete(0, "end")
                ent_search_rew.configure(fg=TEXT_PRIMARY)

        def _on_search_rew_focus_out(e):
            if not ent_search_rew.get().strip():
                ent_search_rew.delete(0, "end")
                ent_search_rew.insert(0, REW_SEARCH_HINT)
                ent_search_rew.configure(fg=TEXT_MUTED)

        def _on_search_prod_key(event=None):
            if event and event.keysym in ("Return", "Up", "Down", "Escape"):
                return
            if getattr(dlg, "_prod_search_timer", None):
                try:
                    dlg.after_cancel(dlg._prod_search_timer)
                except Exception:
                    pass
            dlg._prod_search_timer = dlg.after(250, lambda: _apply_product_search(auto_select=False))

        def _on_search_prod_return(event=None):
            if getattr(dlg, "_prod_search_timer", None):
                try:
                    dlg.after_cancel(dlg._prod_search_timer)
                except Exception:
                    pass
            _apply_product_search(auto_select=True)

        def _on_search_rew_key(event=None):
            if event and event.keysym in ("Return", "Up", "Down", "Escape"):
                return
            if getattr(dlg, "_rew_search_timer", None):
                try:
                    dlg.after_cancel(dlg._rew_search_timer)
                except Exception:
                    pass
            dlg._rew_search_timer = dlg.after(250, lambda: _apply_reward_search(auto_select=False))

        def _on_search_rew_return(event=None):
            if getattr(dlg, "_rew_search_timer", None):
                try:
                    dlg.after_cancel(dlg._rew_search_timer)
                except Exception:
                    pass
            _apply_reward_search(auto_select=True)

        ent_search_prod.bind("<FocusIn>", _on_search_prod_focus_in)
        ent_search_prod.bind("<FocusOut>", _on_search_prod_focus_out)
        ent_search_prod.bind("<KeyRelease>", _on_search_prod_key)
        ent_search_prod.bind("<Return>", _on_search_prod_return)
        btn_clear_prod.configure(command=_clear_prod_search)
        ent_search_prod._trigger_search = _apply_product_search

        ent_search_rew.bind("<FocusIn>", _on_search_rew_focus_in)
        ent_search_rew.bind("<FocusOut>", _on_search_rew_focus_out)
        ent_search_rew.bind("<KeyRelease>", _on_search_rew_key)
        ent_search_rew.bind("<Return>", _on_search_rew_return)
        btn_clear_rew.configure(command=_clear_rew_search)
        ent_search_rew._trigger_search = _apply_reward_search

        def _populate_dropdown_items(prods=None, cats=None):
            """Mengisi ulang opsi produk dan kategori ke combobox secara dinamis & reaktif."""
            if not dlg.winfo_exists():
                return
            if prods is not None and isinstance(prods, list):
                self.products = prods
            if cats is not None and isinstance(cats, list):
                self.categories = cats
            prods = prods if prods is not None else getattr(self, "products", [])
            cats = cats if cats is not None else getattr(self, "categories", [])

            curr_pid = promo.get("product_id") if (is_edit and not _get_combo_id(cb_product)) else _get_combo_id(cb_product)
            curr_cid = promo.get("category_id") if (is_edit and not _get_combo_id(cb_category)) else _get_combo_id(cb_category)
            curr_rid = promo.get("reward_product_id") if (is_edit and not _get_combo_id(cb_reward_prod)) else _get_combo_id(cb_reward_prod)

            if prods:
                _apply_product_search(auto_select=False, preserve_id=curr_pid, prods_list=prods)

            if cats:
                c_list = ["-- Pilih Kategori --"] + [f"{c['id']} | {c['name']}" for c in cats]
                cb_category.configure(values=c_list)
                sel_c_idx = 0
                if curr_cid:
                    for idx, c in enumerate(cats):
                        if c["id"] == curr_cid:
                            sel_c_idx = idx + 1
                            break
                cb_category.current(sel_c_idx)

            _filter_reward_products(selected_cat_id=curr_cid, preserve_product_id=curr_rid)

        # Pasang postcommand agar list opsi produk & kategori selalu segar sebelum dropdown dibuka pengguna
        cb_product.configure(postcommand=lambda: (
            _populate_dropdown_items(self.products, self.categories) if (self.products and len(cb_product["values"]) <= 1)
            else (self._load_metadata(callback=lambda p, c: dlg.after(0, lambda: _populate_dropdown_items(p, c))) if not self.products else None)
        ))
        cb_category.configure(postcommand=lambda: (
            _populate_dropdown_items(self.products, self.categories) if (self.categories and len(cb_category["values"]) <= 1)
            else (self._load_metadata(callback=lambda p, c: dlg.after(0, lambda: _populate_dropdown_items(p, c))) if not self.categories else None)
        ))
        cb_reward_prod.configure(postcommand=lambda: _apply_reward_search())

        # Simulation runner function
        def _run_live_simulation():
            try:
                sel_pid = _get_combo_id(cb_product)
                sel_cid = _get_combo_id(cb_category)
                sel_rid = _get_combo_id(cb_reward_prod)

                ptype_str = cb_type.get()
                if "BUY_X_GET_Y" in ptype_str or "Gratis" in ptype_str:
                    clean_type = "BUY_X_GET_Y"
                elif "MIN_PURCHASE" in ptype_str or "Belanja" in ptype_str:
                    clean_type = "MIN_PURCHASE"
                else:
                    clean_type = "DIRECT_DISCOUNT"

                sim_payload = {
                    "product_id": sel_pid,
                    "category_id": sel_cid,
                    "reward_product_id": sel_rid,
                    "promo_type": clean_type,
                    "discount_percent": float(ent_disc_pct.get().strip().replace(",", ".") or "0"),
                    "discount_amount": float(ent_disc_amt.get().strip().replace(",", ".") or "0"),
                    "min_purchase_qty": float(ent_min_qty.get().strip().replace(",", ".") or "1"),
                    "is_stackable": var_stackable.get(),
                    "customer_tier": cb_sim_tier.get().split()[0]
                }

                def _sim_task():
                    return api_client.simulate_promotion(sim_payload)

                def _sim_done(res):
                    if not dlg.winfo_exists():
                        return
                    items = res.get("items") or []
                    if not items:
                        self.lbl_sim_status.configure(
                            text="ℹ Pilih produk atau kategori untuk melihat simulasi margin realtime",
                            fg=TEXT_MUTED, bg=BG_MODAL_CANVAS
                        )
                        return

                    first_item = items[0]
                    lbl_sim_hpp.configure(text=format_rupiah(first_item["buy_price"]))
                    lbl_sim_normal.configure(text=f"{format_rupiah(first_item['normal_sell_price'])} ({first_item['normal_margin_pct']}%)")
                    lbl_sim_disc.configure(text=f"- {format_rupiah(first_item['total_discount_rp'])}")
                    lbl_sim_final.configure(text=format_rupiah(first_item["final_sell_price"]))
                    lbl_sim_margin.configure(text=f"{format_rupiah(first_item['new_margin_rp'])} ({first_item['new_margin_pct']}%)")

                    st = first_item["margin_status"]
                    if st == "LOSS":
                        self.lbl_sim_status.configure(
                            text=f"{first_item['margin_status_label']} - Toko Merugi!",
                            fg=TEXT_ON_DARK, bg=COLOR_DANGER
                        )
                        lbl_sim_margin.configure(fg=COLOR_DANGER)
                        lbl_sim_warning.configure(text=first_item.get("warning_message") or "Peringatan: Harga jual di bawah modal HPP!")
                    elif st == "LOW_MARGIN":
                        self.lbl_sim_status.configure(
                            text=f"{first_item['margin_status_label']} - Laba Sangat Rendah",
                            fg=TEXT_WARNING, bg=BG_WARNING
                        )
                        lbl_sim_margin.configure(fg=COLOR_WARNING)
                        lbl_sim_warning.configure(text=first_item.get("warning_message") or "")
                    else:
                        self.lbl_sim_status.configure(
                            text=f"{first_item['margin_status_label']} - Margin Profit Memadai (≥ 5%)",
                            fg=TEXT_SUCCESS, bg=BG_SUCCESS
                        )
                        lbl_sim_margin.configure(fg=COLOR_SUCCESS)
                        lbl_sim_warning.configure(text="")

                def _sim_error(err):
                    if not dlg.winfo_exists():
                        return
                    self.lbl_sim_status.configure(
                        text=f"Gagal simulasi: {err}",
                        fg=TEXT_ERROR, bg=BG_ERROR
                    )

                run_in_background(_sim_task, on_done=_sim_done, on_error=_sim_error, root=dlg)
            except Exception:
                pass

        btn_simulate.configure(command=_run_live_simulation)

        # --- ORKESTRASI REAKTIF: DEPENDENT DROPDOWNS & SMART AUTO-FILL ---
        def _sync_form_state(trigger=None, is_initial=False):
            """
            Menyinkronkan status dropdown dan field otomatis berdasarkan pilihan Tipe Promo,
            Target Promo, Produk Target, dan Kategori/Hadiah.
            """
            ptype_str = cb_type.get()
            is_buy_x = ("BUY_X_GET_Y" in ptype_str or "Gratis" in ptype_str)
            is_min_spend = ("MIN_PURCHASE" in ptype_str or "Belanja" in ptype_str)
            is_direct = (not is_buy_x and not is_min_spend)

            scope_str = cb_target_scope.get()

            # -------------------------------------------------------------
            # Skenario 1: Beli X Gratis Y (Buy X Get Y)
            # -------------------------------------------------------------
            if is_buy_x:
                lbl_cat_rew.configure(text="Kategori / Filter Hadiah:")

                # Promo BOGO selalu menargetkan SKU produk spesifik
                if trigger == "type" and "Produk Spesifik" not in scope_str:
                    cb_target_scope.set("Produk Spesifik (Pilih SKU)")

                cb_product.configure(state="readonly")
                set_entry_state(ent_search_prod, "normal")
                btn_clear_prod.configure(state="normal")

                cb_category.configure(state="readonly")
                cb_reward_prod.configure(state="readonly")
                set_entry_state(ent_search_rew, "normal")
                btn_clear_rew.configure(state="normal")

                # Saat Produk Target dipilih
                if trigger == "product":
                    prod_id = _get_combo_id(cb_product)
                    if prod_id:
                        sel_p = next((p for p in self.products if p["id"] == prod_id), None)
                        if sel_p:
                            # Auto-suggest Nama Promosi
                            curr_n = ent_name.get().strip()
                            if not curr_n or curr_n.startswith("BELI") or curr_n.startswith("PRM-") or curr_n.startswith("DISKON"):
                                ent_name.delete(0, "end")
                                ent_name.insert(0, f"BELI 1 GRATIS 1 {sel_p['name']}")

                            # Auto-pilih kategori produk target jika belum ada kategori hadiah terpilih
                            p_cat_id = sel_p.get("category_id")
                            if _get_combo_id(cb_category) is None and p_cat_id:
                                for c_idx, c in enumerate(self.categories):
                                    if c["id"] == p_cat_id:
                                        cb_category.current(c_idx + 1)
                                        break
                                _filter_reward_products(selected_cat_id=p_cat_id, preserve_product_id=prod_id)

                            # Default hadiah ke produk yang sama jika belum dipilih
                            if _get_combo_id(cb_reward_prod) is None:
                                _filter_reward_products(selected_cat_id=_get_combo_id(cb_category), preserve_product_id=prod_id)

                # Saat Kategori Hadiah dipilih -> filter daftar produk hadiah
                if trigger == "category":
                    cat_id = _get_combo_id(cb_category)
                    _filter_reward_products(selected_cat_id=cat_id)

                # Bagian 2 (Nilai Diskon & Syarat Belanja):
                # BOGO tidak memakai Diskon Persen / Rupiah / Min Belanja
                if not is_initial or not is_edit:
                    set_entry_state(ent_disc_pct, "disabled")
                    ent_disc_pct.delete(0, "end")
                    ent_disc_pct.insert(0, "0")

                    set_entry_state(ent_disc_amt, "disabled")
                    ent_disc_amt.delete(0, "end")
                    ent_disc_amt.insert(0, "0")

                    set_entry_state(ent_min_qty, "normal")
                    if not ent_min_qty.get().strip() or ent_min_qty.get().strip() == "0":
                        ent_min_qty.delete(0, "end")
                        ent_min_qty.insert(0, "1")

                    set_entry_state(ent_min_spend, "disabled")
                    ent_min_spend.delete(0, "end")
                    ent_min_spend.insert(0, "0")

                # Bagian 3 (Kebijakan Stacking, Tier Member & Jagaan Margin)
                if (trigger in ("type", "product") or not is_initial) and not is_edit:
                    var_stackable.set(False)      # BOGO tidak boleh ditumpuk diskon member
                    var_floor.set(True)          # Proteksi Floor Price HPP wajib aktif
                    var_auto_pt.set(True)        # Otomatis antrean cetak price tag
                    cb_tier.set("ALL")
                    cb_sim_tier.set("PLATINUM (10%)")

            # -------------------------------------------------------------
            # Skenario 2: Potongan Langsung (Direct Discount)
            # -------------------------------------------------------------
            elif is_direct:
                lbl_cat_rew.configure(text="Kategori Produk:")

                if "Produk Spesifik" in scope_str:
                    cb_product.configure(state="readonly")
                    set_entry_state(ent_search_prod, "normal")
                    btn_clear_prod.configure(state="normal")

                    cb_category.configure(state="disabled")
                    cb_category.current(0)

                    # Pastikan list produk langsung terisi otomatis jika belum siap sebelumnya
                    if len(cb_product["values"]) <= 1:
                        if self.products:
                            _populate_dropdown_items(self.products, self.categories)
                        else:
                            self._load_metadata(callback=lambda p, c: dlg.after(0, lambda: _populate_dropdown_items(p, c)))

                    if trigger == "target":
                        ent_search_prod.focus_set()
                        ent_search_prod.selection_range(0, "end")

                    if trigger == "product":
                        prod_id = _get_combo_id(cb_product)
                        if prod_id:
                            sel_p = next((p for p in self.products if p["id"] == prod_id), None)
                            if sel_p:
                                curr_n = ent_name.get().strip()
                                if not curr_n or curr_n.startswith("BELI") or curr_n.startswith("PRM-") or curr_n.startswith("DISKON"):
                                    ent_name.delete(0, "end")
                                    ent_name.insert(0, f"DISKON {sel_p['name']}")
                elif "Per Kategori" in scope_str:
                    cb_product.configure(state="disabled")
                    cb_product.current(0)
                    set_entry_state(ent_search_prod, "disabled")
                    btn_clear_prod.configure(state="disabled")
                    cb_category.configure(state="readonly")

                    # Pastikan list kategori langsung terisi otomatis jika belum siap sebelumnya
                    if len(cb_category["values"]) <= 1:
                        if self.categories:
                            _populate_dropdown_items(self.products, self.categories)
                        else:
                            self._load_metadata(callback=lambda p, c: dlg.after(0, lambda: _populate_dropdown_items(p, c)))

                    if trigger == "target":
                        cb_category.focus_set()

                    if trigger == "category":
                        cat_id = _get_combo_id(cb_category)
                        if cat_id:
                            sel_c = next((c for c in self.categories if c["id"] == cat_id), None)
                            if sel_c:
                                curr_n = ent_name.get().strip()
                                if not curr_n or curr_n.startswith("BELI") or curr_n.startswith("PRM-") or curr_n.startswith("DISKON"):
                                    ent_name.delete(0, "end")
                                    ent_name.insert(0, f"DISKON KATEGORI {sel_c['name']}")
                else:  # Seluruh Produk Toko
                    cb_product.configure(state="disabled")
                    cb_product.current(0)
                    set_entry_state(ent_search_prod, "disabled")
                    btn_clear_prod.configure(state="disabled")
                    cb_category.configure(state="disabled")
                    cb_category.current(0)

                # Hadiah dinonaktifkan untuk potongan langsung
                cb_reward_prod.configure(state="disabled")
                cb_reward_prod.current(0)
                set_entry_state(ent_search_rew, "disabled")
                btn_clear_rew.configure(state="disabled")

                # Bagian 2
                if not is_initial or not is_edit:
                    set_entry_state(ent_disc_pct, "normal")
                    set_entry_state(ent_disc_amt, "normal")
                    set_entry_state(ent_min_qty, "normal")
                    if not ent_min_qty.get().strip() or ent_min_qty.get().strip() == "0":
                        ent_min_qty.delete(0, "end")
                        ent_min_qty.insert(0, "1")

                    set_entry_state(ent_min_spend, "disabled")
                    ent_min_spend.delete(0, "end")
                    ent_min_spend.insert(0, "0")

                # Bagian 3
                if (trigger in ("type", "target") or not is_initial) and not is_edit:
                    var_stackable.set(False)
                    var_floor.set(True)
                    var_auto_pt.set(True)
                    cb_tier.set("ALL")
                    cb_sim_tier.set("PLATINUM (10%)")

            # -------------------------------------------------------------
            # Skenario 3: Minimal Belanja (Min Spending)
            # -------------------------------------------------------------
            else:
                lbl_cat_rew.configure(text="Kategori Produk:")

                if trigger == "type" and "Produk Spesifik" in scope_str:
                    cb_target_scope.set("Seluruh Produk Toko")
                    scope_str = "Seluruh Produk Toko"

                if "Per Kategori" in scope_str:
                    cb_product.configure(state="disabled")
                    cb_product.current(0)
                    set_entry_state(ent_search_prod, "disabled")
                    btn_clear_prod.configure(state="disabled")
                    cb_category.configure(state="readonly")
                else:
                    cb_product.configure(state="disabled")
                    cb_product.current(0)
                    set_entry_state(ent_search_prod, "disabled")
                    btn_clear_prod.configure(state="disabled")
                    cb_category.configure(state="disabled")
                    cb_category.current(0)

                cb_reward_prod.configure(state="disabled")
                cb_reward_prod.current(0)
                set_entry_state(ent_search_rew, "disabled")
                btn_clear_rew.configure(state="disabled")

                # Bagian 2
                if not is_initial or not is_edit:
                    set_entry_state(ent_min_spend, "normal")
                    curr_spend = ent_min_spend.get().strip()
                    if not curr_spend or curr_spend == "0":
                        ent_min_spend.delete(0, "end")
                        ent_min_spend.insert(0, "100000")

                    set_entry_state(ent_min_qty, "normal")
                    if not ent_min_qty.get().strip() or ent_min_qty.get().strip() == "0":
                        ent_min_qty.delete(0, "end")
                        ent_min_qty.insert(0, "1")

                    set_entry_state(ent_disc_pct, "normal")
                    set_entry_state(ent_disc_amt, "normal")

                # Bagian 3
                if (trigger in ("type", "target") or not is_initial) and not is_edit:
                    var_stackable.set(False)
                    var_floor.set(True)
                    var_auto_pt.set(False)
                    cb_tier.set("ALL")
                    cb_sim_tier.set("PLATINUM (10%)")

            # Update kalkulasi margin realtime di live simulator
            _run_live_simulation()

        # Inisialisasi filter hadiah dan state awal
        init_cat_id = promo.get("category_id") if is_edit else None
        init_rew_id = promo.get("reward_product_id") if is_edit else None
        if init_cat_id:
            _filter_reward_products(selected_cat_id=init_cat_id, preserve_product_id=init_rew_id)

        _sync_form_state(trigger=None, is_initial=True)

        # Jika metadata produk/kategori belum siap saat dialog dibuka, muat secara reaktif dan isi otomatis
        if not self.products or not self.categories:
            self._load_metadata(callback=lambda p, c: dlg.after(0, lambda: _populate_dropdown_items(p, c)))

        # Bind live change events
        ent_disc_pct.bind("<KeyRelease>", lambda e: dlg.after(300, _run_live_simulation))
        ent_disc_amt.bind("<KeyRelease>", lambda e: dlg.after(300, _run_live_simulation))
        ent_min_qty.bind("<KeyRelease>", lambda e: dlg.after(300, _run_live_simulation))
        ent_min_spend.bind("<KeyRelease>", lambda e: dlg.after(300, _run_live_simulation))

        cb_type.bind("<<ComboboxSelected>>", lambda e: _sync_form_state("type"))
        cb_target_scope.bind("<<ComboboxSelected>>", lambda e: _sync_form_state("target"))
        cb_product.bind("<<ComboboxSelected>>", lambda e: _sync_form_state("product"))
        cb_category.bind("<<ComboboxSelected>>", lambda e: _sync_form_state("category"))
        cb_reward_prod.bind("<<ComboboxSelected>>", lambda e: _sync_form_state("reward"))

        cb_tier.bind("<<ComboboxSelected>>", lambda e: _run_live_simulation())
        cb_sim_tier.bind("<<ComboboxSelected>>", lambda e: _run_live_simulation())
        chk_stackable.configure(command=_run_live_simulation)
        chk_floor.configure(command=_run_live_simulation)

        # Trigger initial simulation
        dlg.after(350, _run_live_simulation)

        # Submit Action
        def _submit_promo():
            try:
                code = ent_code.get().strip()
                name = ent_name.get().strip()
                if not name:
                    raise Exception("Nama Promosi wajib diisi!")

                ptype_str = cb_type.get()
                if "BUY_X_GET_Y" in ptype_str or "Gratis" in ptype_str:
                    clean_type = "BUY_X_GET_Y"
                elif "MIN_PURCHASE" in ptype_str or "Belanja" in ptype_str:
                    clean_type = "MIN_PURCHASE"
                else:
                    clean_type = "DIRECT_DISCOUNT"

                sel_pid = _get_combo_id(cb_product)
                sel_cid = _get_combo_id(cb_category)
                sel_rid = _get_combo_id(cb_reward_prod)
                scope_str = cb_target_scope.get()

                # Validasi target & hadiah sesuai tipe promo
                if clean_type == "BUY_X_GET_Y":
                    if not sel_pid:
                        raise Exception("Pilih Produk Target yang harus dibeli untuk promosi Beli X Gratis Y!")
                    if not sel_rid:
                        raise Exception("Pilih Item Hadiah (Gratis) untuk promosi Beli X Gratis Y!")
                    final_pid = sel_pid
                    final_cid = None  # Pada BOGO, produk target yang diikat, kategori tadi hanya filter hadiah
                    final_rid = sel_rid
                elif "Per Kategori" in scope_str:
                    if not sel_cid:
                        raise Exception("Pilih Kategori Produk target untuk promosi ini!")
                    final_pid = None
                    final_cid = sel_cid
                    final_rid = None
                elif "Produk Spesifik" in scope_str:
                    if not sel_pid:
                        raise Exception("Pilih Produk Target untuk promosi ini!")
                    final_pid = sel_pid
                    final_cid = None
                    final_rid = None
                else:  # Seluruh Produk Toko
                    final_pid = None
                    final_cid = None
                    final_rid = None

                payload = {
                    "code": code,
                    "name": name,
                    "promo_type": clean_type,
                    "product_id": final_pid,
                    "category_id": final_cid,
                    "reward_product_id": final_rid,
                    "discount_percent": float(ent_disc_pct.get().strip().replace(",", ".") or "0"),
                    "discount_amount": float(ent_disc_amt.get().strip().replace(",", ".") or "0"),
                    "min_purchase_qty": float(ent_min_qty.get().strip().replace(",", ".") or "1"),
                    "min_purchase_amount": float(ent_min_spend.get().strip().replace(",", ".") or "0"),
                    "start_date": ent_start_date.get().strip() or None,
                    "end_date": ent_end_date.get().strip() or None,
                    "is_stackable": var_stackable.get(),
                    "floor_price_protection": var_floor.get(),
                    "target_tier": cb_tier.get(),
                    "auto_price_tag": var_auto_pt.get(),
                    "is_active": True
                }
            except Exception as e:
                show_error("Validasi Input", e, parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")

            def _task():
                if is_edit:
                    return api_client.update_promotion(promo["id"], payload)
                else:
                    return api_client.create_promotion(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                msg = f"Promosi '{name}' berhasil diperbarui!" if is_edit else f"Promosi '{name}' berhasil didaftarkan!"
                messagebox.showinfo("Sukses", msg, parent=dlg)
                dlg.close_modal()
                self.load_data()
                # Sinkronkan update promosi ke POSView jika sedang berjalan
                pos_v = getattr(self.main_app, "views", {}).get("pos") if hasattr(self.main_app, "views") else None
                if pos_v and hasattr(pos_v, "load_active_promotions"):
                    pos_v.load_active_promotions()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                btn_save.configure(state="normal", text="Simpan Perubahan" if is_edit else "Simpan Promosi")
                show_error("Gagal Simpan Promosi", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_promo)
