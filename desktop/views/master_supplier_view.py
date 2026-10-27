import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CARD,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    set_entry_state,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import SP_0, SP_8, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline,
    create_btn_save, create_btn_cancel, create_btn_add, create_btn_delete, create_btn_edit,
    create_btn_refresh, create_btn_export
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal, show_error

class MasterSupplierView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.suppliers = []

        # Sorting state
        self.sort_col = "name"
        self.sort_reverse = False
        self.cols_title = {
            "no": "No.",
            "code": "Kode Supplier",
            "name": "Nama Perusahaan / Supplier",
            "contact_person": "PIC / Sales",
            "phone": "No. Telp / WA",
            "city": "Kota",
            "is_pkp": "Status PKP",
            "payment_terms_days": "Termin Bayar",
            "bank_account": "Rekening Bank",
            "product_count": "Jml Produk"
        }

        self._build_ui()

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
            r1, text="MASTER DATA SUPPLIER & PEMASOK",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_refresh(r1, command=self.load_data)
        btn_refresh.pack(side="right", padx=(2, 0))

        btn_export = create_btn_export(r1, command=self.export_suppliers)
        btn_export.pack(side="right", padx=2)

        self.btn_del = create_btn_danger(r1, text="Hapus", command=self._delete_selected_supplier)
        self.btn_del.pack(side="right", padx=2)
        self.btn_del.configure(state="disabled")

        self.btn_edit = create_btn_primary(r1, text="Edit", command=self.open_edit_supplier_dialog)
        self.btn_edit.pack(side="right", padx=2)
        self.btn_edit.configure(state="disabled")

        btn_add = create_btn_add(r1, text="Tambah Supplier", command=self.open_add_supplier_dialog)
        btn_add.pack(side="right", padx=2)

        # Row 2: Search, PKP Filter, Payment Terms Filter, Reset, and Live Count
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(2, 4))
        self.ent_search = ctk.CTkEntry(
            r2, placeholder_text="Cari Kode Supplier / Nama / PIC / Telp / Kota...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=240
        )
        self.ent_search.pack(side="left", padx=(0, 10))
        self.ent_search.bind("<KeyRelease>", self._on_search_key)
        self.ent_search.bind("<Return>", lambda e: self._on_search_enter())
        self.ent_search.bind("<KP_Enter>", lambda e: self._on_search_enter())
        attach_focus_lifecycle(self.ent_search)

        tk.Label(r2, text="Status PKP:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_pkp = ttk.Combobox(r2, state="readonly", width=14, values=["Semua PKP", "PKP (Kena Pajak)", "Non-PKP"])
        self.cb_filter_pkp.pack(side="left", padx=(0, 10))
        self.cb_filter_pkp.set("Semua PKP")
        self.cb_filter_pkp.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        tk.Label(r2, text="Termin:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_terms = ttk.Combobox(r2, state="readonly", width=14, values=["Semua Termin", "Cash / COD (0 Hari)", "Tempo"])
        self.cb_filter_terms.pack(side="left", padx=(0, 10))
        self.cb_filter_terms.set("Semua Termin")
        self.cb_filter_terms.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        btn_reset_filter = create_btn_secondary(r2, text="↺ Reset", size="sm", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 10))

        self.lbl_sort_indicator = tk.Label(
            r2, text="Urutan: Nama Perusahaan (A-Z)", font=(FONT_NAME, 8, "italic"),
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_sort_indicator.pack(side="left", padx=(4, 8))

        self.lbl_count = tk.Label(
            r2, text="Total: 0 Supplier", font=(FONT_NAME, 9, "bold"),
            fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_count.pack(side="right", padx=(0, 2))

        # Main Table Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=10, pady=(0, 6))

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=10, pady=(8, 4))

        cols = ("no", "code", "name", "contact_person", "phone", "city", "is_pkp", "payment_terms_days", "bank_account", "product_count")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=10)

        for col in cols:
            self.tree.heading(col, text=self.cols_title[col], command=lambda c=col: self._on_sort_column(c))

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("code", width=95, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("contact_person", width=130, anchor="w")
        self.tree.column("phone", width=115, anchor="w")
        self.tree.column("city", width=100, anchor="w")
        self.tree.column("is_pkp", width=90, anchor="center")
        self.tree.column("payment_terms_days", width=110, anchor="center")
        self.tree.column("bank_account", width=180, anchor="w")
        self.tree.column("product_count", width=80, anchor="center")

        # Row tag styles
        self.tree.tag_configure("pkp_badge", foreground=COLOR_SUCCESS)
        self.tree.tag_configure("non_pkp_badge", foreground=TEXT_PLACEHOLDER)
        self.tree.tag_configure("tempo_badge", foreground=COLOR_BLUE)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self.open_edit_supplier_dialog())
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st)
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st)

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_pkp.set("Semua PKP")
        self.cb_filter_terms.set("Semua Termin")
        self.sort_col = "name"
        self.sort_reverse = False
        self.load_data(reset_page=True)

    def _on_sort_column(self, col):
        if col == "no":
            return
        if self.sort_col == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_col = col
            self.sort_reverse = False
        self.load_data(reset_page=True)

    def _on_search_enter(self, event=None):
        if getattr(self, "_supp_search_job", None) is not None:
            try:
                self.after_cancel(self._supp_search_job)
            except Exception:
                pass
            self._supp_search_job = None
        self.load_data(reset_page=True)

    def _on_search_key(self, event=None):
        keysym = getattr(event, "keysym", "") if event is not None else ""
        if keysym in ("Up", "Down"):
            return
        if keysym in ("Return", "KP_Enter"):
            self._on_search_enter()
            return
        if getattr(self, "_supp_search_job", None) is not None:
            try:
                self.after_cancel(self._supp_search_job)
            except Exception:
                pass
        self._supp_search_job = self.after(300, lambda: self.load_data(reset_page=True))

    def load_data(self, reset_page=True):
        if getattr(self, "_supp_loading", False):
            self._supp_pending_reload = True
            return
        self._supp_loading = True
        self._supp_pending_reload = False
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        q = self.ent_search.get().strip() or None

        pkp_filter = self.cb_filter_pkp.get()
        is_pkp = None
        if pkp_filter == "PKP (Kena Pajak)":
            is_pkp = True
        elif pkp_filter == "Non-PKP":
            is_pkp = False

        terms_filter = self.cb_filter_terms.get()
        terms_mode = None
        if terms_filter == "Cash / COD (0 Hari)":
            terms_mode = "CASH"
        elif terms_filter == "Tempo":
            terms_mode = "TEMPO"

        sort_by = self.sort_col
        sort_dir = "desc" if self.sort_reverse else "asc"
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        cur_total = getattr(self, "total_count", 0)

        def _fetch():
            return api_client.get_suppliers(
                q=q, is_pkp=is_pkp, terms_mode=terms_mode, sort_by=sort_by, sort_dir=sort_dir,
                page=page, limit=eff_limit
            ) or {}

        def _update_ui(data):
            self._supp_loading = False
            if not self.winfo_exists():
                return
            if getattr(self, "_supp_pending_reload", False):
                self._supp_pending_reload = False
                self.after(50, lambda: self.load_data(reset_page=True))
                return
            if isinstance(data, dict):
                self.suppliers = data.get("items") or []
                self.total_count = data.get("total_count") or len(self.suppliers)
            elif isinstance(data, list):
                self.suppliers = data
                self.total_count = len(data)
            else:
                self.suppliers = []
                self.total_count = 0
            self.paginator.set_loading(False)
            self._render_table()

        def _on_err(err):
            self._supp_loading = False
            if not self.winfo_exists():
                return
            if getattr(self, "_supp_pending_reload", False):
                self._supp_pending_reload = False
                self.after(50, lambda: self.load_data(reset_page=True))
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data supplier: {err}", parent=self)

        sort_dir_str = "Z-A (Menurun)" if self.sort_reverse else "A-Z (Menaik)"
        col_title = self.cols_title.get(self.sort_col, self.sort_col)
        self.lbl_sort_indicator.configure(text=f"Urutan: {col_title} ({sort_dir_str})")
        self.lbl_count.configure(text=f"Total: ... dari {cur_total} Supplier")

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        # Update sort header texts
        for col_name in self.tree["columns"]:
            base_title = self.cols_title.get(col_name, col_name)
            if col_name == self.sort_col:
                arrow = " ▼" if self.sort_reverse else " ▲"
                self.tree.heading(col_name, text=base_title + arrow)
            else:
                self.tree.heading(col_name, text=base_title)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, s in enumerate(self.suppliers):
            pkp_val = s.get("is_pkp", False)
            pkp_label = "PKP" if pkp_val else "Non-PKP"

            terms_days = int(s.get("payment_terms_days", 0) or 0)
            if terms_days == 0:
                terms_label = "Cash / COD"
                row_tag = "pkp_badge" if pkp_val else "non_pkp_badge"
            else:
                terms_label = f"Tempo {terms_days} Hari"
                row_tag = "tempo_badge"

            bank_str = s.get("bank_account") or "-"
            if not bank_str or bank_str == "-":
                b_name = s.get("bank_name") or ""
                b_no = s.get("bank_account_no") or ""
                if b_no:
                    bank_str = f"{b_name} {b_no}"

            self.tree.insert(
                "", "end", iid=str(s["id"]),
                values=(
                    base_num + idx + 1,
                    s.get("code", "-"),
                    s.get("name", "-"),
                    s.get("contact_person", "-") or "-",
                    s.get("phone", "-") or "-",
                    s.get("city", "-") or "-",
                    pkp_label,
                    terms_label,
                    bank_str or "-",
                    s.get("product_count", 0)
                ),
                tags=(get_zebra_tag(idx), row_tag)
            )

        total = getattr(self, "total_count", len(self.suppliers))
        self.lbl_count.configure(text=f"Total: {total} Supplier")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()

    # =========================================================================
    # ADD SUPPLIER DIALOG
    # =========================================================================
    def open_add_supplier_dialog(self):
        """⚡ Modern StandardModal: Dialog Tambah Supplier Baru."""
        dlg = StandardModal(
            self,
            title="Tambah Supplier Baru",
            width=780,
            height=660,
            icon_symbol="",
            subtitle="Daftarkan profil perusahaan rekanan, PIC sales, status PKP, dan rekening pembayaran",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Supplier", size="sm")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)
        card.columnconfigure(2, weight=0, minsize=120)
        card.columnconfigure(3, weight=1)

        # Row 0: Kode & Status PKP
        tk.Label(card, text="Kode Supplier *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        ent_code = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=COLOR_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        suggest_code = f"SUP-{(getattr(self, 'total_count', len(self.suppliers)) + 1):03d}"
        ent_code.insert(0, suggest_code)
        ent_code.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_code)

        tk.Label(card, text="Status PKP *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=2, sticky="w", pady=4)
        cb_pkp = ttk.Combobox(card, values=["Ya (PKP - Faktur Pajak)", "Tidak (Non-PKP)"], state="readonly")
        cb_pkp.current(1)
        cb_pkp.grid(row=0, column=3, sticky="ew", pady=4, ipady=3)

        # Row 1: Nama Perusahaan
        tk.Label(card, text="Nama Supplier *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_name.grid(row=1, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_name)

        # Row 2: PIC Sales & No Telepon
        tk.Label(card, text="Nama PIC / Sales", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        ent_pic = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_pic.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_pic)

        tk.Label(card, text="No. Telp / WA *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=2, sticky="w", pady=4)
        ent_phone = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_phone.grid(row=2, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_phone)

        # Row 3: Email & NPWP
        tk.Label(card, text="Email Perusahaan", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)
        ent_email = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_email.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_email)

        tk.Label(card, text="Nomor NPWP", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=2, sticky="w", pady=4)
        ent_npwp = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_npwp.grid(row=3, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_npwp)

        # Row 4: Alamat Lengkap
        tk.Label(card, text="Alamat Lengkap", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        ent_addr = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_addr.grid(row=4, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_addr)

        # Row 5: Kota & Termin Pembayaran
        tk.Label(card, text="Kota / Wilayah", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=4)
        ent_city = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_city.grid(row=5, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_city)

        tk.Label(card, text="Termin Bayar", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=2, sticky="w", pady=4)
        terms_options = [
            "0 - Cash / COD (Bayar Saat Terima)",
            "7 - Tempo 7 Hari",
            "14 - Tempo 14 Hari",
            "30 - Tempo 30 Hari",
            "45 - Tempo 45 Hari",
            "60 - Tempo 60 Hari"
        ]
        cb_terms = ttk.Combobox(card, values=terms_options, state="readonly")
        cb_terms.current(0)
        cb_terms.grid(row=5, column=3, sticky="ew", pady=4, ipady=3)

        # Row 6: Bank Information Frame
        bank_frame = tk.LabelFrame(card, text="Informasi Rekening Bank Pembayaran", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, padx=12, pady=8, highlightbackground=BORDER_DEFAULT)
        bank_frame.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(8, 4))
        bank_frame.columnconfigure(0, weight=0, minsize=130)
        bank_frame.columnconfigure(1, weight=1)
        bank_frame.columnconfigure(2, weight=0, minsize=110)
        bank_frame.columnconfigure(3, weight=1)

        tk.Label(bank_frame, text="Nama Bank:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", padx=(0, 4), pady=2)
        cb_bank_name = ttk.Combobox(bank_frame, values=["BCA", "MANDIRI", "BRI", "BNI", "BSI", "CIMB NIAGA", "PERMATA", "DANAMON", "LAINNYA"], width=12)
        cb_bank_name.set("BCA")
        cb_bank_name.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=2)

        tk.Label(bank_frame, text="No. Rekening:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w", padx=(0, 4), pady=2)
        ent_bank_no = tk.Entry(bank_frame, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_bank_no.grid(row=0, column=3, sticky="ew", pady=2)
        attach_focus_lifecycle(ent_bank_no)

        tk.Label(bank_frame, text="Atas Nama (A/N):", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", padx=(0, 4), pady=2)
        ent_bank_an = tk.Entry(bank_frame, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_bank_an.grid(row=1, column=1, columnspan=3, sticky="ew", pady=2)
        attach_focus_lifecycle(ent_bank_an)

        can_manage_bank = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["supplier_bank_manage"])
        if not can_manage_bank:
            ent_npwp.configure(state="disabled")
            cb_bank_name.configure(state="disabled")
            ent_bank_no.configure(state="disabled")
            ent_bank_an.configure(state="disabled")
            bank_frame.configure(text="Informasi Rekening Bank Pembayaran (Izin Khusus)")

        # Row 7: Catatan
        tk.Label(card, text="Catatan / Keterangan", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=7, column=0, sticky="w", pady=4)
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_notes.grid(row=7, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_notes)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=8, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        def _submit():
            try:
                code = ent_code.get().strip().upper()
                name = ent_name.get().strip()
                has_err = False
                if not code:
                    set_entry_state(ent_code, "error")
                    has_err = True
                else:
                    set_entry_state(ent_code, "normal")

                if not name:
                    set_entry_state(ent_name, "error")
                    has_err = True
                else:
                    set_entry_state(ent_name, "normal")

                if has_err:
                    lbl_loading.configure(text="⚠ Kode Supplier dan Nama Supplier wajib diisi!", fg=COLOR_DANGER)
                    (ent_code if not code else ent_name).focus_set()
                    return

                phone = ent_phone.get().strip()
                pic = ent_pic.get().strip()
                email = ent_email.get().strip()
                addr = ent_addr.get().strip()
                city = ent_city.get().strip()
                npwp = ent_npwp.get().strip()
                notes = ent_notes.get().strip()

                is_pkp = "Ya" in cb_pkp.get()
                terms_raw = cb_terms.get().split()[0]
                terms_days = int(terms_raw) if terms_raw.isdigit() else 0

                bank_n = cb_bank_name.get().strip()
                bank_no = ent_bank_no.get().strip()
                bank_an = ent_bank_an.get().strip()

                payload = {
                    "code": code,
                    "name": name,
                    "contact_person": pic or None,
                    "phone": phone or None,
                    "email": email or None,
                    "address": addr or None,
                    "city": city or None,
                    "is_pkp": is_pkp,
                    "payment_terms_days": terms_days,
                    "notes": notes or None
                }
                if can_manage_bank:
                    payload["npwp"] = npwp or None
                    payload["bank_name"] = bank_n or None
                    payload["bank_account_no"] = bank_no or None
                    payload["bank_account_name"] = bank_an or None

            except Exception as e:
                show_error("Validasi Gagal", e, parent=dlg)
                return

            lbl_loading.configure(text="Menyimpan supplier ke server...")
            btn_save.configure(state="disabled", text="Menyimpan...")

            def _task():
                return api_client.create_supplier(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Supplier '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Supplier")
                show_error("Gagal Simpan Supplier", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)

    # =========================================================================
    # EDIT SUPPLIER DIALOG
    # =========================================================================
    def open_edit_supplier_dialog(self):
        """⚡ Modern StandardModal: Dialog Edit Data Supplier."""
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih supplier dari tabel yang ingin diedit terlebih dahulu!", parent=self)
            return

        supp_id = int(selected[0])
        supp = next((s for s in self.suppliers if s["id"] == supp_id), None)
        if not supp:
            messagebox.showerror("Error", "Data supplier tidak ditemukan!", parent=self)
            return

        dlg = StandardModal(
            self,
            title=f"Edit Supplier: {supp['name']}",
            width=780,
            height=660,
            icon_symbol="",
            subtitle="Perbarui kode, nama, kontak sales, syarat pembayaran, dan rekening bank",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="sm", variant="primary")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)
        card.columnconfigure(2, weight=0, minsize=120)
        card.columnconfigure(3, weight=1)

        # Row 0: Kode & Status PKP
        tk.Label(card, text="Kode Supplier *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        ent_code = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=COLOR_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_code.insert(0, supp.get("code", ""))
        ent_code.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_code)

        tk.Label(card, text="Status PKP *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=2, sticky="w", pady=4)
        cb_pkp = ttk.Combobox(card, values=["Ya (PKP - Faktur Pajak)", "Tidak (Non-PKP)"], state="readonly")
        cb_pkp.current(0 if supp.get("is_pkp") else 1)
        cb_pkp.grid(row=0, column=3, sticky="ew", pady=4, ipady=3)

        # Row 1: Nama Perusahaan
        tk.Label(card, text="Nama Supplier *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_name.insert(0, supp.get("name", ""))
        ent_name.grid(row=1, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_name)

        # Row 2: PIC Sales & No Telepon
        tk.Label(card, text="Nama PIC / Sales", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        ent_pic = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_pic.insert(0, supp.get("contact_person") or "")
        ent_pic.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_pic)

        tk.Label(card, text="No. Telp / WA *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=2, sticky="w", pady=4)
        ent_phone = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_phone.insert(0, supp.get("phone") or "")
        ent_phone.grid(row=2, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_phone)

        # Row 3: Email & NPWP
        tk.Label(card, text="Email Perusahaan", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)
        ent_email = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_email.insert(0, supp.get("email") or "")
        ent_email.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_email)

        tk.Label(card, text="Nomor NPWP", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=2, sticky="w", pady=4)
        ent_npwp = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_npwp.insert(0, supp.get("npwp") or "")
        ent_npwp.grid(row=3, column=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_npwp)

        # Row 4: Alamat Lengkap
        tk.Label(card, text="Alamat Lengkap", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        ent_addr = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_addr.insert(0, supp.get("address") or "")
        ent_addr.grid(row=4, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_addr)

        # Row 5: Kota & Termin Pembayaran
        tk.Label(card, text="Kota / Wilayah", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=4)
        ent_city = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_city.insert(0, supp.get("city") or "")
        ent_city.grid(row=5, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=3)
        attach_focus_lifecycle(ent_city)

        tk.Label(card, text="Termin Bayar", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=2, sticky="w", pady=4)
        terms_options = [
            "0 - Cash / COD (Bayar Saat Terima)",
            "7 - Tempo 7 Hari",
            "14 - Tempo 14 Hari",
            "30 - Tempo 30 Hari",
            "45 - Tempo 45 Hari",
            "60 - Tempo 60 Hari"
        ]
        cb_terms = ttk.Combobox(card, values=terms_options, state="readonly")
        curr_terms = supp.get("payment_terms_days", 0) or 0
        match_idx = 0
        for i, opt in enumerate(terms_options):
            if opt.startswith(str(curr_terms)):
                match_idx = i
                break
        cb_terms.current(match_idx)
        cb_terms.grid(row=5, column=3, sticky="ew", pady=4, ipady=3)

        # Row 6: Bank Information Frame
        bank_frame = tk.LabelFrame(card, text="Informasi Rekening Bank Pembayaran", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, padx=12, pady=8, highlightbackground=BORDER_DEFAULT)
        bank_frame.grid(row=6, column=0, columnspan=4, sticky="ew", pady=(8, 4))
        bank_frame.columnconfigure(0, weight=0, minsize=130)
        bank_frame.columnconfigure(1, weight=1)
        bank_frame.columnconfigure(2, weight=0, minsize=110)
        bank_frame.columnconfigure(3, weight=1)

        tk.Label(bank_frame, text="Nama Bank:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", padx=(0, 4), pady=2)
        cb_bank_name = ttk.Combobox(bank_frame, values=["BCA", "MANDIRI", "BRI", "BNI", "BSI", "CIMB NIAGA", "PERMATA", "DANAMON", "LAINNYA"], width=12)
        cb_bank_name.set(supp.get("bank_name") or "BCA")
        cb_bank_name.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=2)

        tk.Label(bank_frame, text="No. Rekening:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w", padx=(0, 4), pady=2)
        ent_bank_no = tk.Entry(bank_frame, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_bank_no.insert(0, supp.get("bank_account_no") or "")
        ent_bank_no.grid(row=0, column=3, sticky="ew", pady=2)
        attach_focus_lifecycle(ent_bank_no)

        tk.Label(bank_frame, text="Atas Nama (A/N):", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", padx=(0, 4), pady=2)
        ent_bank_an = tk.Entry(bank_frame, font=(FONT_NAME, 9), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_bank_an.insert(0, supp.get("bank_account_name") or "")
        ent_bank_an.grid(row=1, column=1, columnspan=3, sticky="ew", pady=2)
        attach_focus_lifecycle(ent_bank_an)

        can_manage_bank = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["supplier_bank_manage"])
        if not can_manage_bank:
            ent_npwp.configure(state="disabled")
            cb_bank_name.configure(state="disabled")
            ent_bank_no.configure(state="disabled")
            ent_bank_an.configure(state="disabled")
            bank_frame.configure(text="Informasi Rekening Bank Pembayaran (Izin Khusus)")

        # Row 7: Catatan
        tk.Label(card, text="Catatan / Keterangan", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=7, column=0, sticky="w", pady=4)
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_notes.insert(0, supp.get("notes") or "")
        ent_notes.grid(row=7, column=1, columnspan=3, sticky="ew", pady=4, ipady=3)
        attach_focus_lifecycle(ent_notes)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=8, column=0, columnspan=4, sticky="ew", pady=(4, 0))

        def _submit():
            try:
                code = ent_code.get().strip().upper()
                name = ent_name.get().strip()
                has_err = False
                if not code:
                    set_entry_state(ent_code, "error")
                    has_err = True
                else:
                    set_entry_state(ent_code, "normal")

                if not name:
                    set_entry_state(ent_name, "error")
                    has_err = True
                else:
                    set_entry_state(ent_name, "normal")

                if has_err:
                    lbl_loading.configure(text="⚠ Kode Supplier dan Nama Supplier wajib diisi!", fg=COLOR_DANGER)
                    (ent_code if not code else ent_name).focus_set()
                    return

                phone = ent_phone.get().strip()
                pic = ent_pic.get().strip()
                email = ent_email.get().strip()
                addr = ent_addr.get().strip()
                city = ent_city.get().strip()
                npwp = ent_npwp.get().strip()
                notes = ent_notes.get().strip()

                is_pkp = "Ya" in cb_pkp.get()
                terms_raw = cb_terms.get().split()[0]
                terms_days = int(terms_raw) if terms_raw.isdigit() else 0

                bank_n = cb_bank_name.get().strip()
                bank_no = ent_bank_no.get().strip()
                bank_an = ent_bank_an.get().strip()

                payload = {
                    "code": code,
                    "name": name,
                    "contact_person": pic or None,
                    "phone": phone or None,
                    "email": email or None,
                    "address": addr or None,
                    "city": city or None,
                    "is_pkp": is_pkp,
                    "payment_terms_days": terms_days,
                    "notes": notes or None
                }
                if can_manage_bank:
                    payload["npwp"] = npwp or None
                    payload["bank_name"] = bank_n or None
                    payload["bank_account_no"] = bank_no or None
                    payload["bank_account_name"] = bank_an or None

            except Exception as e:
                show_error("Validasi Gagal", e, parent=dlg)
                return

            lbl_loading.configure(text="Menyimpan perubahan ke server...")
            btn_save.configure(state="disabled", text="Menyimpan...")

            def _task():
                return api_client.update_supplier(supp_id, payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Data supplier '{name}' berhasil diperbarui!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Perubahan")
                show_error("Gagal Simpan Perubahan", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)

    # =========================================================================
    # DELETE SUPPLIER
    # =========================================================================
    def _delete_selected_supplier(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Data", "Pilih supplier dari tabel yang ingin dinonaktifkan!", parent=self)
            return

        supp_id = int(selected[0])
        supp = next((s for s in self.suppliers if s["id"] == supp_id), None)
        supp_name = supp["name"] if supp else f"ID {supp_id}"

        if not messagebox.askyesno("Konfirmasi Hapus", f"Apakah Anda yakin ingin menonaktifkan supplier '{supp_name}'?", parent=self):
            return

        def _task():
            return api_client.delete_supplier(supp_id)

        def _on_done(res):
            messagebox.showinfo("Sukses", f"Supplier '{supp_name}' berhasil dinonaktifkan!", parent=self)
            self.load_data()

        def _on_err(err):
            err_msg = str(err)
            curr_user = getattr(self.main_app, "current_user", None)
            is_admin = getattr(curr_user, "role", None) == "Admin" or getattr(curr_user, "role_name", "") == "Admin"
            if is_admin and ("Purchase Order" in err_msg or "faktur AP" in err_msg or "utang belum lunas" in err_msg):
                if messagebox.askyesno("Paksa Nonaktifkan?", f"{err_msg}\n\nSebagai Admin, apakah Anda ingin MEMAKSA menonaktifkan supplier ini?", parent=self):
                    run_in_background(lambda: api_client.delete_supplier(supp_id, force=True), on_done=_on_done, on_error=lambda e: show_error("Gagal Paksa Nonaktifkan", e, parent=self), root=self)
                    return
            show_error("Gagal Nonaktifkan Supplier", err, parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # =========================================================================
    # EXPORT SUPPLIERS TO EXCEL / CSV
    # =========================================================================
    def _fetch_all_suppliers(self, q=None, is_pkp=None, terms_mode=None, sort_by="name", sort_dir="asc"):
        items = []
        page = 1
        while True:
            chunk = api_client.get_suppliers(
                q=q, is_pkp=is_pkp, terms_mode=terms_mode, sort_by=sort_by, sort_dir=sort_dir,
                page=page, limit=500
            )
            if not chunk:
                break
            if isinstance(chunk, dict):
                batch = chunk.get("items") or []
                items.extend(batch)
                total_count = chunk.get("total_count") or len(batch)
                if not batch or total_count <= len(items):
                    break
            elif isinstance(chunk, list):
                items.extend(chunk)
                if len(chunk) < 500:
                    break
            else:
                break
            page += 1
        return items

    def export_suppliers(self):
        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Export Data Master Supplier",
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV UTF-8 (*.csv)", "*.csv")]
        )
        if not filepath:
            return

        # Ambil nilai filter di UI thread sebelum masuk worker thread
        q = self.ent_search.get().strip() or None
        pkp_filter = self.cb_filter_pkp.get()
        is_pkp = True if pkp_filter == "PKP (Kena Pajak)" else (False if pkp_filter == "Non-PKP" else None)
        terms_filter = self.cb_filter_terms.get()
        terms_mode = "CASH" if terms_filter == "Cash / COD (0 Hari)" else ("TEMPO" if terms_filter == "Tempo" else None)
        sort_by = self.sort_col
        sort_dir = "desc" if self.sort_reverse else "asc"

        def _task():
            full = self._fetch_all_suppliers(q=q, is_pkp=is_pkp, terms_mode=terms_mode, sort_by=sort_by, sort_dir=sort_dir)
            if not full:
                return 0, None

            out_path = filepath
            if out_path.lower().endswith(".xlsx") and HAS_OPENPYXL:
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "Master Supplier"

                headers = [
                    "No", "Kode Supplier", "Nama Supplier", "PIC / Kontak", "No. Telepon / WA",
                    "Email", "Alamat", "Kota", "NPWP", "Status PKP", "Syarat Bayar (Hari)",
                    "Nama Bank", "No. Rekening", "A/N Rekening", "Jumlah Produk", "Catatan"
                ]
                ws.append(headers)

                header_fill = PatternFill(start_color="004D40", end_color="004D40", fill_type="solid")
                header_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")

                for col_idx, h in enumerate(headers, 1):
                    cell = ws.cell(row=1, column=col_idx)
                    cell.fill = header_fill
                    cell.font = header_font
                    cell.alignment = Alignment(horizontal="center", vertical="center")

                for idx, s in enumerate(full, 1):
                    ws.append([
                        idx,
                        s.get("code", "-"),
                        s.get("name", "-"),
                        s.get("contact_person", "-") or "-",
                        s.get("phone", "-") or "-",
                        s.get("email", "-") or "-",
                        s.get("address", "-") or "-",
                        s.get("city", "-") or "-",
                        s.get("npwp", "-") or "-",
                        "PKP" if s.get("is_pkp") else "Non-PKP",
                        s.get("payment_terms_days", 0),
                        s.get("bank_name", "-") or "-",
                        f"'{s.get('bank_account_no', '-')}" if s.get("bank_account_no") else "-",
                        s.get("bank_account_name", "-") or "-",
                        s.get("product_count", 0),
                        s.get("notes", "-") or "-"
                    ])

                for col in ws.columns:
                    max_len = max(len(str(cell.value or '')) for cell in col)
                    col_letter = openpyxl.utils.get_column_letter(col[0].column)
                    ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

                wb.save(out_path)

            else:
                if out_path.lower().endswith(".xlsx"):
                    out_path = out_path[:-5] + ".csv"

                with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
                    writer = csv.writer(f)
                    headers = [
                        "No", "Kode Supplier", "Nama Supplier", "PIC / Kontak", "No. Telepon / WA",
                        "Email", "Alamat", "Kota", "NPWP", "Status PKP", "Syarat Bayar (Hari)",
                        "Nama Bank", "No. Rekening", "A/N Rekening", "Jumlah Produk", "Catatan"
                    ]
                    writer.writerow(headers)
                    for idx, s in enumerate(full, 1):
                        writer.writerow([
                            idx,
                            s.get("code", "-"),
                            s.get("name", "-"),
                            s.get("contact_person", "-") or "-",
                            f"'{s.get('phone', '-')}",
                            s.get("email", "-") or "-",
                            s.get("address", "-") or "-",
                            s.get("city", "-") or "-",
                            s.get("npwp", "-") or "-",
                            "PKP" if s.get("is_pkp") else "Non-PKP",
                            s.get("payment_terms_days", 0),
                            s.get("bank_name", "-") or "-",
                            f"'{s.get('bank_account_no', '-')}" if s.get("bank_account_no") else "-",
                            s.get("bank_account_name", "-") or "-",
                            s.get("product_count", 0),
                            s.get("notes", "-") or "-"
                        ])
            return len(full), out_path

        def _on_done(res):
            if not self.winfo_exists():
                return
            count, path = res
            if not path:
                messagebox.showinfo("Tidak Ada Data", "Tidak ada data supplier untuk diekspor!", parent=self)
                return
            messagebox.showinfo(
                "Export Berhasil",
                f"Berhasil mengekspor {count} data supplier ke:\n{path}",
                parent=self
            )

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Export", f"Terjadi kesalahan saat mengekspor data: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
