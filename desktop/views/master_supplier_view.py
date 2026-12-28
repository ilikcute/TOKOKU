import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from desktop.export_helper import export_records_to_csv, export_treeview_to_excel, has_openpyxl

HAS_OPENPYXL = has_openpyxl()

from desktop.styles import (
    safe_after,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    set_entry_state,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_16
from desktop.design_system import (
    FONT_BODY,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_SUB_SECTION,
    bind_readonly_combobox,
    build_action_toolbar,
    build_list_header,
    build_page_container,
    build_toolbar,
    build_tree_card,
    create_combobox_input,
    create_text_input,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
    ds_filter_button,
    make_toolbar_button,
    pack_filter_control,
    set_list_count_text,
)
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    create_btn_secondary,
    create_btn_danger,
    create_btn_delete_outline,
    create_btn_save,
    create_btn_add,
    create_btn_refresh,
    create_btn_export,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal, show_error
from desktop.views.view_mixins import SearchDebounceMixin

class MasterSupplierView(SearchDebounceMixin, tk.Frame):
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
        container = build_page_container(self)

        # Unified List Header (tanpa judul di atas toolbar, tanpa Segarkan — pakai F5)
        unified_card, action_bar, grp_primary, grp_selection, grp_data, r2, self.lbl_count = build_list_header(
            container, noun="supplier"
        )

        self.btn_add = make_toolbar_button(
            grp_primary, create_btn_add, text="Tambah Supplier", command=self.open_add_supplier_dialog, size="md"
        )
        if not self._can_manage_suppliers():
            self.btn_add.configure(state="disabled")

        self.btn_edit = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Edit", command=self.open_edit_supplier_dialog, size="md", gap=SP_8
        )
        self.btn_edit.configure(state="disabled")

        self.btn_del = make_toolbar_button(
            grp_selection, create_btn_delete_outline, text="Hapus", command=self._delete_selected_supplier, size="md"
        )
        self.btn_del.configure(state="disabled")

        btn_export = make_toolbar_button(
            grp_data, create_btn_export, command=self.export_suppliers, size="md"
        )

        self._action_bar = action_bar
        self._toolbar_groups = (grp_primary, grp_selection, grp_data)
        self._btn_export = btn_export

        # Row 2: Search, PKP Filter, Payment Terms Filter, Reset (semua 40px)
        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, scale_dpi(SP_4)))
        self.ent_search = pack_filter_control(
            r2, ds_search_entry, placeholder="Kode Supplier / Nama / PIC / Telp / Kota...", width=260,
            on_change=self._on_search_key
        )
        self.ent_search.bind("<Return>", lambda e: self._on_search_enter())
        self.ent_search.bind("<KP_Enter>", lambda e: self._on_search_enter())

        ds_filter_label(r2, text="Status PKP:").pack(side="left", padx=(0, scale_dpi(SP_4)))
        self.cb_filter_pkp = pack_filter_control(
            r2, ds_filter_combobox, width=18,
            values=["Semua PKP", "PKP (Kena Pajak)", "Non-PKP"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_pkp.set("Semua PKP")

        ds_filter_label(r2, text="Termin:").pack(side="left", padx=(0, scale_dpi(SP_4)))
        self.cb_filter_terms = pack_filter_control(
            r2, ds_filter_combobox, width=20,
            values=["Semua Termin", "Cash / COD (0 Hari)", "Tempo"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_terms.set("Semua Termin")

        pack_filter_control(r2, ds_filter_button, text="↺ Reset", command=self._reset_filters)

        self.lbl_sort_indicator = tk.Label(
            r2, text="Urutan: Nama Perusahaan (A-Z)", font=FONT_MICRO,
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_sort_indicator.pack(side="left", padx=(scale_dpi(SP_4), scale_dpi(SP_8)))

        # Main Table Card
        tree_card, tree_box = build_tree_card(container)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=8, pady=(0, 4), before=tree_box)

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

    def _can_manage_suppliers(self):
        return not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["master_suppliers"])

    def _can_manage_bank(self):
        return not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["supplier_bank_manage", "accounting_ap"])

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if (has_sel and self._can_manage_suppliers()) else "disabled"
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
        self._debounce_search(lambda: self.load_data(reset_page=True), delay_ms=300, job_attr="_supp_search_job")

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
                safe_after(self, 50, lambda: self.load_data(reset_page=True))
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
                safe_after(self, 50, lambda: self.load_data(reset_page=True))
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data supplier: {err}", parent=self)

        sort_dir_str = "Z-A (Menurun)" if self.sort_reverse else "A-Z (Menaik)"
        col_title = self.cols_title.get(self.sort_col, self.sort_col)
        self.lbl_sort_indicator.configure(text=f"Urutan: {col_title} ({sort_dir_str})")
        self.lbl_count.configure(text=f"Menampilkan ... dari {cur_total} supplier", fg=TEXT_SECONDARY)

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
        set_list_count_text(self.lbl_count, len(self.suppliers), total, "supplier")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()

    # =========================================================================
    # ADD SUPPLIER DIALOG
    # =========================================================================
    def open_add_supplier_dialog(self):
        """Modern StandardModal: Dialog Tambah Supplier Baru."""
        dlg = StandardModal(
            self,
            title="Tambah Supplier Baru",
            width=780,
            height=680,
            icon_symbol="",
            resizable=True,
            scrollable=True,
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Supplier", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_16), pady=scale_dpi(12))
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=1, uniform="sup_col")
        card.columnconfigure(1, weight=1, uniform="sup_col")

        def _cell(parent, row, col, label_text, columnspan=1, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, pady_bottom=SP_8):
            pad_l = scale_dpi(SP_8) if col == 1 else 0
            pad_r = scale_dpi(SP_8) if (col == 0 and columnspan == 1) else 0
            f = tk.Frame(parent, bg=bg)
            f.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=(pad_l, pad_r), pady=(0, scale_dpi(pady_bottom)))
            tk.Label(f, text=label_text, font=FONT_LABEL, fg=fg, bg=bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
            return f

        # Row 0: Kode & Status PKP
        c00 = _cell(card, 0, 0, "Kode Supplier *")
        w_code, ent_code = create_text_input(c00, font=FONT_EMPHASIS)
        ent_code.configure(fg=COLOR_PRIMARY)
        suggest_code = f"SUP-{(getattr(self, 'total_count', len(self.suppliers)) + 1):03d}"
        ent_code.insert(0, suggest_code)
        w_code.pack(fill="x")

        c01 = _cell(card, 0, 1, "Status PKP *")
        w_pkp, cb_pkp = create_combobox_input(c01, values=["Ya (PKP - Faktur Pajak)", "Tidak (Non-PKP)"], state="readonly", font=FONT_BODY, bg=BG_MODAL_CANVAS)
        cb_pkp.current(1)
        w_pkp.pack(fill="x")

        # Row 1: Nama Perusahaan
        c10 = _cell(card, 1, 0, "Nama Supplier *", columnspan=2)
        w_name, ent_name = create_text_input(c10, font=FONT_BODY)
        w_name.pack(fill="x")

        # Row 2: PIC Sales & No Telepon
        c20 = _cell(card, 2, 0, "Nama PIC / Sales")
        w_pic, ent_pic = create_text_input(c20, font=FONT_BODY)
        w_pic.pack(fill="x")

        c21 = _cell(card, 2, 1, "No. Telp / WA *")
        w_phone, ent_phone = create_text_input(c21, font=FONT_EMPHASIS)
        w_phone.pack(fill="x")

        # Row 3: Email & NPWP
        c30 = _cell(card, 3, 0, "Email Perusahaan")
        w_email, ent_email = create_text_input(c30, font=FONT_BODY)
        w_email.pack(fill="x")

        c31 = _cell(card, 3, 1, "Nomor NPWP")
        w_npwp, ent_npwp = create_text_input(c31, font=FONT_BODY)
        w_npwp.pack(fill="x")

        # Row 4: Alamat Lengkap
        c40 = _cell(card, 4, 0, "Alamat Lengkap", columnspan=2)
        w_addr, ent_addr = create_text_input(c40, font=FONT_BODY)
        w_addr.pack(fill="x")

        # Row 5: Kota & Termin Pembayaran
        c50 = _cell(card, 5, 0, "Kota / Wilayah")
        w_city, ent_city = create_text_input(c50, font=FONT_BODY)
        w_city.pack(fill="x")

        c51 = _cell(card, 5, 1, "Termin Bayar")
        terms_options = [
            "0 - Cash / COD (Bayar Saat Terima)",
            "7 - Tempo 7 Hari",
            "14 - Tempo 14 Hari",
            "30 - Tempo 30 Hari",
            "45 - Tempo 45 Hari",
            "60 - Tempo 60 Hari"
        ]
        w_terms, cb_terms = create_combobox_input(c51, values=terms_options, state="readonly", font=FONT_BODY, bg=BG_MODAL_CANVAS)
        cb_terms.current(0)
        w_terms.pack(fill="x")

        # Row 6: Bank Information Section (flat)
        lbl_bank_hdr = tk.Label(card, text="Informasi Rekening Bank Pembayaran", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w")
        lbl_bank_hdr.grid(row=6, column=0, columnspan=2, sticky="w", pady=(scale_dpi(8), scale_dpi(SP_4)))
        bank_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=scale_dpi(12), pady=scale_dpi(10), relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        bank_frame.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, scale_dpi(SP_8)))
        bank_frame.columnconfigure(0, weight=1, uniform="sup_bcol")
        bank_frame.columnconfigure(1, weight=1, uniform="sup_bcol")

        cb0 = _cell(bank_frame, 0, 0, "Nama Bank", bg=BG_INPUT_MUTED, fg=TEXT_SECONDARY)
        w_bname, cb_bank_name = create_combobox_input(
            cb0, values=["BCA", "MANDIRI", "BRI", "BNI", "BSI", "CIMB NIAGA", "PERMATA", "DANAMON", "LAINNYA"],
            state="normal", font=FONT_BODY, bg=BG_INPUT_MUTED
        )
        cb_bank_name.set("BCA")
        w_bname.pack(fill="x")

        cb1 = _cell(bank_frame, 0, 1, "No. Rekening", bg=BG_INPUT_MUTED, fg=TEXT_SECONDARY)
        w_bno, ent_bank_no = create_text_input(cb1, font=FONT_BODY)
        w_bno.pack(fill="x")

        cb2 = _cell(bank_frame, 1, 0, "Atas Nama (A/N)", columnspan=2, bg=BG_INPUT_MUTED, fg=TEXT_SECONDARY, pady_bottom=SP_0)
        w_ban, ent_bank_an = create_text_input(cb2, font=FONT_BODY)
        w_ban.pack(fill="x")

        can_manage_bank = self._can_manage_bank()
        if not can_manage_bank:
            ent_npwp.configure(state="disabled")
            cb_bank_name.configure(state="disabled")
            ent_bank_no.configure(state="disabled")
            ent_bank_an.configure(state="disabled")
            lbl_bank_hdr.configure(text="Informasi Rekening Bank Pembayaran (Izin Khusus)")

        # Row 8: Catatan
        c80 = _cell(card, 8, 0, "Catatan / Keterangan", columnspan=2, pady_bottom=SP_4)
        w_notes, ent_notes = create_text_input(c80, font=FONT_BODY)
        w_notes.pack(fill="x")

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(4, 0))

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
                    lbl_loading.configure(text="Kode Supplier dan Nama Supplier wajib diisi!", fg=COLOR_DANGER)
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
        """Modern StandardModal: Dialog Edit Data Supplier."""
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
            height=680,
            icon_symbol="",
            resizable=True,
            scrollable=True,
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="md", variant="primary")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_16), pady=scale_dpi(12))
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=1, uniform="sup_col")
        card.columnconfigure(1, weight=1, uniform="sup_col")

        def _cell(parent, row, col, label_text, columnspan=1, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, pady_bottom=SP_8):
            pad_l = scale_dpi(SP_8) if col == 1 else 0
            pad_r = scale_dpi(SP_8) if (col == 0 and columnspan == 1) else 0
            f = tk.Frame(parent, bg=bg)
            f.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=(pad_l, pad_r), pady=(0, scale_dpi(pady_bottom)))
            tk.Label(f, text=label_text, font=FONT_LABEL, fg=fg, bg=bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
            return f

        # Row 0: Kode & Status PKP
        c00 = _cell(card, 0, 0, "Kode Supplier *")
        w_code, ent_code = create_text_input(c00, font=FONT_EMPHASIS)
        ent_code.configure(fg=COLOR_PRIMARY)
        ent_code.insert(0, supp.get("code", ""))
        w_code.pack(fill="x")

        c01 = _cell(card, 0, 1, "Status PKP *")
        w_pkp, cb_pkp = create_combobox_input(c01, values=["Ya (PKP - Faktur Pajak)", "Tidak (Non-PKP)"], state="readonly", font=FONT_BODY, bg=BG_MODAL_CANVAS)
        cb_pkp.current(0 if supp.get("is_pkp") else 1)
        w_pkp.pack(fill="x")

        # Row 1: Nama Perusahaan
        c10 = _cell(card, 1, 0, "Nama Supplier *", columnspan=2)
        w_name, ent_name = create_text_input(c10, font=FONT_BODY)
        ent_name.insert(0, supp.get("name", ""))
        w_name.pack(fill="x")

        # Row 2: PIC Sales & No Telepon
        c20 = _cell(card, 2, 0, "Nama PIC / Sales")
        w_pic, ent_pic = create_text_input(c20, font=FONT_BODY)
        ent_pic.insert(0, supp.get("contact_person") or "")
        w_pic.pack(fill="x")

        c21 = _cell(card, 2, 1, "No. Telp / WA *")
        w_phone, ent_phone = create_text_input(c21, font=FONT_EMPHASIS)
        ent_phone.insert(0, supp.get("phone") or "")
        w_phone.pack(fill="x")

        # Row 3: Email & NPWP
        c30 = _cell(card, 3, 0, "Email Perusahaan")
        w_email, ent_email = create_text_input(c30, font=FONT_BODY)
        ent_email.insert(0, supp.get("email") or "")
        w_email.pack(fill="x")

        c31 = _cell(card, 3, 1, "Nomor NPWP")
        w_npwp, ent_npwp = create_text_input(c31, font=FONT_BODY)
        ent_npwp.insert(0, supp.get("npwp") or "")
        w_npwp.pack(fill="x")

        # Row 4: Alamat Lengkap
        c40 = _cell(card, 4, 0, "Alamat Lengkap", columnspan=2)
        w_addr, ent_addr = create_text_input(c40, font=FONT_BODY)
        ent_addr.insert(0, supp.get("address") or "")
        w_addr.pack(fill="x")

        # Row 5: Kota & Termin Pembayaran
        c50 = _cell(card, 5, 0, "Kota / Wilayah")
        w_city, ent_city = create_text_input(c50, font=FONT_BODY)
        ent_city.insert(0, supp.get("city") or "")
        w_city.pack(fill="x")

        c51 = _cell(card, 5, 1, "Termin Bayar")
        terms_options = [
            "0 - Cash / COD (Bayar Saat Terima)",
            "7 - Tempo 7 Hari",
            "14 - Tempo 14 Hari",
            "30 - Tempo 30 Hari",
            "45 - Tempo 45 Hari",
            "60 - Tempo 60 Hari"
        ]
        w_terms, cb_terms = create_combobox_input(c51, values=terms_options, state="readonly", font=FONT_BODY, bg=BG_MODAL_CANVAS)
        curr_terms = supp.get("payment_terms_days", 0) or 0
        match_idx = 0
        for i, opt in enumerate(terms_options):
            if opt.startswith(f"{curr_terms} - "):
                match_idx = i
                break
        cb_terms.current(match_idx)
        w_terms.pack(fill="x")

        # Row 6: Bank Information Section (flat)
        lbl_bank_hdr = tk.Label(card, text="Informasi Rekening Bank Pembayaran", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w")
        lbl_bank_hdr.grid(row=6, column=0, columnspan=2, sticky="w", pady=(scale_dpi(8), scale_dpi(SP_4)))
        bank_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=scale_dpi(12), pady=scale_dpi(10), relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        bank_frame.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, scale_dpi(SP_8)))
        bank_frame.columnconfigure(0, weight=1, uniform="sup_bcol")
        bank_frame.columnconfigure(1, weight=1, uniform="sup_bcol")

        cb0 = _cell(bank_frame, 0, 0, "Nama Bank", bg=BG_INPUT_MUTED, fg=TEXT_SECONDARY)
        w_bname, cb_bank_name = create_combobox_input(
            cb0, values=["BCA", "MANDIRI", "BRI", "BNI", "BSI", "CIMB NIAGA", "PERMATA", "DANAMON", "LAINNYA"],
            state="normal", font=FONT_BODY, bg=BG_INPUT_MUTED
        )
        cb_bank_name.set(supp.get("bank_name") or "BCA")
        w_bname.pack(fill="x")

        cb1 = _cell(bank_frame, 0, 1, "No. Rekening", bg=BG_INPUT_MUTED, fg=TEXT_SECONDARY)
        w_bno, ent_bank_no = create_text_input(cb1, font=FONT_BODY)
        ent_bank_no.insert(0, supp.get("bank_account_no") or "")
        w_bno.pack(fill="x")

        cb2 = _cell(bank_frame, 1, 0, "Atas Nama (A/N)", columnspan=2, bg=BG_INPUT_MUTED, fg=TEXT_SECONDARY, pady_bottom=SP_0)
        w_ban, ent_bank_an = create_text_input(cb2, font=FONT_BODY)
        ent_bank_an.insert(0, supp.get("bank_account_name") or "")
        w_ban.pack(fill="x")

        can_manage_bank = self._can_manage_bank()
        if not can_manage_bank:
            ent_npwp.configure(state="disabled")
            cb_bank_name.configure(state="disabled")
            ent_bank_no.configure(state="disabled")
            ent_bank_an.configure(state="disabled")
            lbl_bank_hdr.configure(text="Informasi Rekening Bank Pembayaran (Izin Khusus)")

        # Row 8: Catatan
        c80 = _cell(card, 8, 0, "Catatan / Keterangan", columnspan=2, pady_bottom=SP_4)
        w_notes, ent_notes = create_text_input(c80, font=FONT_BODY)
        ent_notes.insert(0, supp.get("notes") or "")
        w_notes.pack(fill="x")

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(4, 0))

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
                    lbl_loading.configure(text="Kode Supplier dan Nama Supplier wajib diisi!", fg=COLOR_DANGER)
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
            if not self.winfo_exists():
                return
            messagebox.showinfo("Sukses", f"Supplier '{supp_name}' berhasil dinonaktifkan!", parent=self)
            self.load_data()

        def _on_force_err(err):
            if self.winfo_exists():
                show_error("Gagal Paksa Nonaktifkan", err, parent=self)

        def _on_err(err):
            if not self.winfo_exists():
                return
            err_msg = str(err)
            curr_user = getattr(self.main_app, "current_user", None)
            role_val = (curr_user.get("role") or curr_user.get("role_name") or "") if isinstance(curr_user, dict) else (getattr(curr_user, "role", None) or getattr(curr_user, "role_name", "") or "")
            is_admin = str(role_val).strip().lower() == "admin"
            if is_admin and ("Purchase Order" in err_msg or "faktur AP" in err_msg or "utang belum lunas" in err_msg):
                if messagebox.askyesno("Paksa Nonaktifkan?", f"{err_msg}\n\nSebagai Admin, apakah Anda ingin MEMAKSA menonaktifkan supplier ini?", parent=self):
                    run_in_background(lambda: api_client.delete_supplier(supp_id, force=True), on_done=_on_done, on_error=_on_force_err, root=self)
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

            headers = [
                "No", "Kode Supplier", "Nama Supplier", "PIC / Kontak", "No. Telepon / WA",
                "Email", "Alamat", "Kota", "NPWP", "Status PKP", "Syarat Bayar (Hari)",
                "Nama Bank", "No. Rekening", "A/N Rekening", "Jumlah Produk", "Catatan"
            ]
            rows = [
                [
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
                    s.get("bank_account_no", "-") or "-",
                    s.get("bank_account_name", "-") or "-",
                    s.get("product_count", 0),
                    s.get("notes", "-") or "-"
                ]
                for idx, s in enumerate(full, 1)
            ]

            out_path = filepath
            if out_path.lower().endswith(".xlsx") and HAS_OPENPYXL:
                export_treeview_to_excel(
                    filepath=out_path,
                    title="Master Supplier",
                    headers=headers,
                    rows=rows
                )
            else:
                if out_path.lower().endswith(".xlsx"):
                    out_path = out_path[:-5] + ".csv"
                export_records_to_csv(out_path, headers, rows)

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
