import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
import re
from datetime import datetime
from desktop.locale_id import get_today_wib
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
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_YELLOW,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    set_entry_state,
    format_rupiah,
    parse_rupiah_input,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16
from desktop.design_system import (
    FONT_BODY,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_SECTION,
    FONT_SUB_SECTION,
    bind_readonly_combobox,
    build_action_toolbar,
    build_list_header,
    build_page_container,
    build_toolbar,
    build_tree_card,
    create_combobox_input,
    create_text_input,
    fit_modal_height,
    make_toolbar_button,
    pack_filter_control,
    set_list_count_text,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
    ds_filter_button,
)
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    create_btn_primary, create_btn_danger, create_btn_delete_outline,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_add,
    create_btn_refresh, create_btn_export, create_btn_datepicker
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.modal_helper import StandardModal
from desktop.views.view_mixins import SearchDebounceMixin


class MasterCustomerView(SearchDebounceMixin, tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.customers = []

        # Sorting state
        self.sort_col = "name"
        self.sort_reverse = False
        self.cols_title = {
            "no": "No.",
            "code": "Kode Member",
            "name": "Nama Pelanggan",
            "phone": "No. Telp / WA",
            "city": "Kota",
            "tier": "Tier Member",
            "points": "Saldo Poin",
            "spent": "Total Belanja (Rp)",
            "transactions": "Jml Belanja",
            "last_trx": "Terakhir Belanja",
            "status": "Status"
        }

        self._build_ui()

    def _can_manage_customers(self):
        return not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["master_customers"])

    def _can_adjust_points(self):
        return not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["customer_points_adjust"])

    def _build_ui(self):
        container = build_page_container(self)

        # Unified List Header (tanpa judul di atas toolbar, tanpa Segarkan — pakai F5)
        unified_card, action_bar, grp_primary, grp_selection, grp_data, r2, self.lbl_count = build_list_header(
            container, noun="pelanggan"
        )

        self.btn_add = make_toolbar_button(
            grp_primary, create_btn_add, text="Tambah Pelanggan", command=self.open_add_customer_dialog, size="md"
        )
        if not self._can_manage_customers():
            self.btn_add.configure(state="disabled")

        self.btn_edit = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Edit", command=self.open_edit_customer_dialog, size="md", gap=SP_8
        )
        self.btn_edit.configure(state="disabled")

        self.btn_points = make_toolbar_button(
            grp_selection, create_btn_secondary, text="Sesuaikan Poin", command=self.open_adjust_points_dialog, size="md", gap=SP_8
        )
        self.btn_points.configure(state="disabled")

        self.btn_point_history = make_toolbar_button(
            grp_selection, create_btn_outline, text="Riwayat Poin", command=self.open_point_history_dialog, size="md", gap=SP_8
        )
        self.btn_point_history.configure(state="disabled")

        self.btn_del = make_toolbar_button(
            grp_selection, create_btn_delete_outline, text="Hapus", command=self._delete_selected_customer, size="md"
        )
        self.btn_del.configure(state="disabled")

        btn_export = make_toolbar_button(
            grp_data, create_btn_export, command=self.export_customers, size="md", gap=SP_8
        )

        self.btn_sync = make_toolbar_button(
            grp_data, create_btn_outline, text="Sinkron Belanja & Poin", command=self._recalculate_all_stats, size="md"
        )
        if not self._can_adjust_points():
            self.btn_sync.configure(state="disabled")

        self._action_bar = action_bar
        self._toolbar_groups = (grp_primary, grp_selection, grp_data)
        self._btn_export = btn_export

        # Row 2: Search, Tier Filter, Status Filter, Reset (semua 40px)
        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, scale_dpi(SP_4)))
        self.ent_search = pack_filter_control(
            r2, ds_search_entry, placeholder="Nama / No. HP / Kode / NIK / Kota...", width=240,
            on_change=self._on_search_key
        )

        ds_filter_label(r2, text="Tier Member:").pack(side="left", padx=(0, scale_dpi(SP_4)))
        self.cb_filter_tier = pack_filter_control(
            r2, ds_filter_combobox, width=14,
            values=["Semua Tier", "REGULAR", "SILVER", "GOLD", "PLATINUM"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_tier.set("Semua Tier")

        ds_filter_label(r2, text="Status:").pack(side="left", padx=(0, scale_dpi(SP_4)))
        self.cb_filter_status = pack_filter_control(
            r2, ds_filter_combobox, width=14,
            values=["Semua Status", "Hanya Aktif", "Nonaktif"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_status.set("Hanya Aktif")

        pack_filter_control(r2, ds_filter_button, text="↺ Reset", command=self._reset_filters)

        self.lbl_sort_indicator = tk.Label(
            r2, text="Urutan: Nama Pelanggan (A-Z)", font=FONT_MICRO,
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_sort_indicator.pack(side="left", padx=(scale_dpi(SP_4), scale_dpi(SP_8)))

        # Main Table Card
        tree_card, tree_box = build_tree_card(container)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=8, pady=(0, 4), before=tree_box)

        cols = ("no", "code", "name", "phone", "city", "tier", "points", "spent", "transactions", "last_trx", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=10)

        for col in cols:
            self.tree.heading(col, text=self.cols_title[col], command=lambda c=col: self._on_sort_column(c))

        self.tree.column("no", width=35, anchor="center")
        self.tree.column("code", width=105, anchor="w")
        self.tree.column("name", width=190, anchor="w")
        self.tree.column("phone", width=115, anchor="w")
        self.tree.column("city", width=95, anchor="w")
        self.tree.column("tier", width=85, anchor="center")
        self.tree.column("points", width=85, anchor="e")
        self.tree.column("spent", width=115, anchor="e")
        self.tree.column("transactions", width=75, anchor="center")
        self.tree.column("last_trx", width=115, anchor="center")
        self.tree.column("status", width=65, anchor="center")

        # Row tag styles for membership tier & status
        self.tree.tag_configure("tier_regular", foreground=TEXT_MUTED)
        self.tree.tag_configure("tier_silver", foreground=COLOR_BLUE)
        self.tree.tag_configure("tier_gold", foreground=COLOR_AMBER)
        self.tree.tag_configure("tier_platinum", foreground=COLOR_PRIMARY)
        self.tree.tag_configure("status_inactive", foreground=COLOR_DANGER)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _on_tree_double_click(self, event=None):
        if event and hasattr(self.tree, "identify_region"):
            if self.tree.identify_region(event.x, event.y) not in ("tree", "cell"):
                return
        if self.tree.selection() and self._can_manage_customers():
            self.open_edit_customer_dialog()

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st_crud = "normal" if (has_sel and self._can_manage_customers()) else "disabled"
        st_pts = "normal" if (has_sel and self._can_adjust_points()) else "disabled"
        st_hist = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st_crud)
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st_crud)
        if hasattr(self, "btn_points"):
            self.btn_points.configure(state=st_pts)
        if hasattr(self, "btn_point_history"):
            self.btn_point_history.configure(state=st_hist)

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_tier.set("Semua Tier")
        self.cb_filter_status.set("Hanya Aktif")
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

    def _on_search_key(self, event=None):
        if getattr(event, "keysym", "") in ("Return", "Up", "Down"):
            return
        self._debounce_search(lambda: self.load_data(reset_page=True), delay_ms=320, job_attr="_cust_search_job")

    def load_data(self, reset_page=True):
        if getattr(self, "_cust_loading", False):
            self._needs_reload = True
            return
        self._cust_loading = True
        self._needs_reload = False
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        q = self.ent_search.get().strip() or None
        tier_filter = self.cb_filter_tier.get()
        tier = None if tier_filter in ("Semua Tier", "ALL") else tier_filter
        status_filter = self.cb_filter_status.get()
        if status_filter == "Nonaktif":
            is_active = False
        elif status_filter == "Semua Status":
            is_active = None
        else:
            is_active = True
        sort_by = self.sort_col
        sort_dir = "desc" if self.sort_reverse else "asc"
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        cur_total = getattr(self, "total_count", 0)

        def _task():
            resp = api_client.get_customers(
                q=q, tier=tier, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir,
                page=page, limit=eff_limit
            ) or {}
            return resp

        def _on_done(data):
            self._cust_loading = False
            if not self.winfo_exists():
                return
            if isinstance(data, dict):
                self.customers = data.get("items") or []
                self.total_count = data.get("total_count") or len(self.customers)
            elif isinstance(data, list):
                self.customers = data
                self.total_count = len(data)
            else:
                self.customers = []
                self.total_count = 0
            self.paginator.set_loading(False)
            self._render_table()
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                safe_after(self, 50, lambda: self.winfo_exists() and self.load_data(reset_page=True))

        def _on_err(err):
            self._cust_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data pelanggan: {err}", parent=self)
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                safe_after(self, 50, lambda: self.winfo_exists() and self.load_data(reset_page=True))

        # Indikator urutan disegarkan saat ini juga
        sort_dir_lbl = "Z-A (Menurun)" if self.sort_reverse else "A-Z (Menaik)"
        col_title = self.cols_title.get(self.sort_col, self.sort_col)
        self.lbl_sort_indicator.configure(text=f"Urutan: {col_title} ({sort_dir_lbl})")
        self.lbl_count.configure(text=f"Menampilkan ... dari {cur_total} pelanggan", fg=TEXT_SECONDARY)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _render_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, c in enumerate(self.customers):
            tier_str = c.get("tier", "REGULAR") or "REGULAR"
            tag_name = f"tier_{tier_str.lower()}"
            is_act = c.get("is_active", True)
            if is_act is None:
                is_act = True
            if not is_act:
                tag_name = "status_inactive"

            status_str = "Aktif" if is_act else "Nonaktif"
            total_spent = float(c.get("total_spent") or 0.0)
            spent_str = format_rupiah(total_spent)
            pts = int(c.get("points_balance") or 0)
            points_str = f"{pts:,}"
            trx_cnt = int(c.get("total_transactions") or 0)
            trx_str = f"{trx_cnt}x"

            last_trx = c.get("last_transaction_date")
            last_trx_str = str(last_trx)[:10] if last_trx else "-"

            self.tree.insert("", "end", iid=str(c["id"]), values=(
                base_num + idx + 1,
                c.get("code", "-") or "-",
                c.get("name", "-") or "-",
                c.get("phone", "-") or "-",
                c.get("city", "-") or "-",
                tier_str,
                points_str,
                spent_str,
                trx_str,
                last_trx_str,
                status_str
            ), tags=(get_zebra_tag(idx), tag_name))

        total = getattr(self, "total_count", len(self.customers))
        set_list_count_text(self.lbl_count, len(self.customers), total, "pelanggan")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()

    def _get_selected_customer(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Pilih Pelanggan", "Silakan pilih salah satu data pelanggan dari tabel terlebih dahulu!", parent=self)
            return None
        cust_id = int(sel[0])
        return next((c for c in self.customers if c["id"] == cust_id), None)

    # =========================================================================
    # DIALOGS & ACTIONS
    # =========================================================================

    def open_add_customer_dialog(self):
        """Modern StandardModal: Dialog Pendaftaran Pelanggan & Member Baru."""
        dlg = StandardModal(
            self,
            title="Pendaftaran Pelanggan & Member Baru",
            width=800,
            height=680,
            icon_symbol="",
            resizable=True,
            scrollable=True,
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Pelanggan", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_16), pady=scale_dpi(12))
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=1, uniform="cust_col")
        card.columnconfigure(1, weight=1, uniform="cust_col")

        def _cell(parent, row, col, label_text, columnspan=1, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, pady_bottom=SP_8):
            pad_l = scale_dpi(SP_8) if col == 1 else 0
            pad_r = scale_dpi(SP_8) if (col == 0 and columnspan == 1) else 0
            f = tk.Frame(parent, bg=bg)
            f.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=(pad_l, pad_r), pady=(0, scale_dpi(pady_bottom)))
            tk.Label(f, text=label_text, font=FONT_LABEL, fg=fg, bg=bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
            return f

        # Row 0: Nama Lengkap
        c00 = _cell(card, 0, 0, "Nama Lengkap *", columnspan=2)
        w_name, ent_name = create_text_input(c00, font=FONT_BODY)
        w_name.pack(fill="x")

        # Row 1: No. HP / WhatsApp & Jenis Kelamin
        c10 = _cell(card, 1, 0, "No. HP / WhatsApp *")
        w_phone, ent_phone = create_text_input(c10, font=FONT_EMPHASIS)
        w_phone.pack(fill="x")

        c11 = _cell(card, 1, 1, "Jenis Kelamin")
        w_gen, cb_gender = create_combobox_input(c11, values=["L - Laki-laki", "P - Perempuan"], state="readonly", font=FONT_BODY, bg=BG_MODAL_CANVAS)
        cb_gender.current(0)
        w_gen.pack(fill="x")

        # Row 2: No. KTP / NIK & Tanggal Lahir
        c20 = _cell(card, 2, 0, "No. KTP / NIK")
        w_nik, ent_nik = create_text_input(c20, font=FONT_BODY)
        w_nik.pack(fill="x")

        c21 = _cell(card, 2, 1, "Tanggal Lahir")
        f_birth = tk.Frame(c21, bg=BG_MODAL_CANVAS)
        f_birth.pack(fill="x")
        w_birth, ent_birth = create_text_input(f_birth, font=FONT_BODY)
        w_birth.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))

        btn_pick_birth = create_btn_datepicker(
            f_birth, size="md",
            command=lambda: DatePickerModal(dlg, ent_birth, ent_birth.get(), title="Pilih Tanggal Lahir")
        )
        btn_pick_birth.pack(side="left", padx=(0, scale_dpi(SP_4)))

        btn_clear_birth = create_btn_secondary(
            f_birth, text="Batal", size="sm",
            command=lambda: ent_birth.delete(0, "end")
        )
        btn_clear_birth.pack(side="left")

        # Row 3: Alamat Domisili & Kota
        c30 = _cell(card, 3, 0, "Alamat Domisili")
        w_addr, ent_addr = create_text_input(c30, font=FONT_BODY)
        w_addr.pack(fill="x")

        c31 = _cell(card, 3, 1, "Kota Domisili")
        w_city, ent_city = create_text_input(c31, font=FONT_BODY)
        w_city.pack(fill="x")

        # Row 4: Email
        c40 = _cell(card, 4, 0, "Email", columnspan=2)
        w_email, ent_email = create_text_input(c40, font=FONT_BODY)
        w_email.pack(fill="x")

        # Row 5: Keanggotaan & Loyalty Sub-Card
        sub_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=scale_dpi(SP_16), pady=scale_dpi(10), relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        sub_card.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(scale_dpi(SP_4), scale_dpi(SP_8)))
        sub_card.columnconfigure(0, weight=1, uniform="cust_scol")
        sub_card.columnconfigure(1, weight=1, uniform="cust_scol")

        # Sub Row 0: Kode Member & Tgl Daftar
        sc00 = _cell(sub_card, 0, 0, "Kode / No Member", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        w_code, ent_code = create_text_input(sc00, font=FONT_EMPHASIS)
        ent_code.configure(fg=COLOR_PRIMARY)
        max_c = 0
        for c in getattr(self, "customers", []):
            c_str = str(c.get("code") or "").strip()
            m = re.search(r"^CUST-(\d+)", c_str)
            if m:
                try:
                    val = int(m.group(1))
                    if val > max_c:
                        max_c = val
                except ValueError:
                    pass
        fallback_code = f"CUST-{(max_c + 1):04d}"
        ent_code.insert(0, fallback_code)
        w_code.pack(fill="x")

        def _update_code_from_api(server_code):
            try:
                if server_code and ent_code.winfo_exists() and ent_code.get().strip() == fallback_code:
                    ent_code.delete(0, "end")
                    ent_code.insert(0, str(server_code))
            except Exception:
                pass

        run_in_background(api_client.get_next_customer_code, on_done=_update_code_from_api, root=dlg)

        sc01 = _cell(sub_card, 0, 1, "Tgl Pendaftaran", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        w_join, ent_join = create_text_input(sc01, font=FONT_BODY)
        ent_join.insert(0, f"{get_today_wib().strftime('%Y-%m-%d')} (Otomatis)")
        ent_join.configure(state="readonly", fg=TEXT_MUTED)
        w_join.pack(fill="x")

        # Sub Row 1: Tier Member & Saldo Poin
        sc10 = _cell(sub_card, 1, 0, "Tier Member *", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        w_tier, cb_tier = create_combobox_input(sc10, values=["REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly", font=FONT_BODY, bg=BG_INPUT_MUTED)
        cb_tier.current(0)
        w_tier.pack(fill="x")

        sc11 = _cell(sub_card, 1, 1, "Saldo Poin", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        f_disc_pts = tk.Frame(sc11, bg=BG_INPUT_MUTED)
        f_disc_pts.pack(fill="x")
        w_pts, ent_points = create_text_input(f_disc_pts, font=FONT_LABEL, justify="center")
        w_pts.configure(width=scale_dpi(110))
        ent_points.insert(0, "0")
        ent_points.configure(state="disabled")
        w_pts.pack(side="left")
        tk.Label(f_disc_pts, text="(Poin awal: 0)", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(scale_dpi(SP_8), 0))

        # Sub Row 2: Ketentuan Poin
        sc20 = _cell(sub_card, 2, 0, "Ketentuan Poin *", columnspan=2, bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        f_spend_pt = tk.Frame(sc20, bg=BG_INPUT_MUTED)
        f_spend_pt.pack(fill="x")

        tk.Label(f_spend_pt, text="Belanja per Rp", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, scale_dpi(SP_4)))
        from desktop.config import DEFAULT_TIER_SPEND_PER_POINT

        w_sr, ent_spend_ratio = create_text_input(f_spend_pt, font=FONT_LABEL, justify="center")
        w_sr.configure(width=scale_dpi(120))
        ent_spend_ratio.insert(0, str(int(DEFAULT_TIER_SPEND_PER_POINT.get("REGULAR", 1000.0))))
        w_sr.pack(side="left")

        tk.Label(f_spend_pt, text="= 1 Poin (Otomatis dari Tier)", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(scale_dpi(SP_8), 0))

        def _on_tier_changed(e=None):
            t = cb_tier.get()
            default_val = int(DEFAULT_TIER_SPEND_PER_POINT.get(t, 1000.0))
            ent_spend_ratio.delete(0, "end")
            ent_spend_ratio.insert(0, str(default_val))
        cb_tier.bind("<<ComboboxSelected>>", _on_tier_changed, add="+")

        can_manage_pricing = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["customer_pricing_manage"])
        if not can_manage_pricing:
            cb_tier.configure(state="disabled")
            ent_spend_ratio.configure(state="disabled")

        # Diskon member khusus (%), hanya pengguna dengan izin customer_pricing_manage.
        ent_discount = None
        if can_manage_pricing:
            sc30 = _cell(sub_card, 3, 0, "Diskon Member (%)", columnspan=2, bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY, pady_bottom=SP_0)
            f_disc = tk.Frame(sc30, bg=BG_INPUT_MUTED)
            f_disc.pack(fill="x")
            w_disc, ent_discount = create_text_input(f_disc, font=FONT_LABEL, justify="center")
            w_disc.configure(width=scale_dpi(100))
            ent_discount.insert(0, "0")
            w_disc.pack(side="left")
            tk.Label(f_disc, text="(0-20, 0 = pakai default tier)", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(scale_dpi(SP_8), 0))

        # Row 6: Catatan Khusus
        c60 = _cell(card, 6, 0, "Catatan Khusus", columnspan=2, pady_bottom=SP_4)
        w_notes, ent_notes = create_text_input(c60, font=FONT_BODY)
        w_notes.pack(fill="x")

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, 0))

        def _submit():
            name = ent_name.get().strip()
            phone = ent_phone.get().strip()

            has_err = False
            if not name:
                set_entry_state(ent_name, "error")
                has_err = True
            else:
                set_entry_state(ent_name, "normal")

            if not phone:
                set_entry_state(ent_phone, "error")
                has_err = True
            else:
                set_entry_state(ent_phone, "normal")

            if has_err:
                lbl_loading.configure(text="Nama dan Nomor HP pelanggan wajib diisi!", fg=COLOR_DANGER)
                (ent_name if not name else ent_phone).focus_set()
                return

            nik_val = ent_nik.get().strip()
            if nik_val and not (nik_val.isdigit() and len(nik_val) == 16):
                messagebox.showerror("Format NIK Salah", "Nomor KTP/NIK harus terdiri dari tepat 16 digit angka!", parent=dlg)
                ent_nik.focus_set()
                return

            try:
                spend_ratio_val = parse_rupiah_input(ent_spend_ratio.get()) or 1000.0
                if spend_ratio_val < 100.0:
                    raise ValueError()
            except Exception:
                messagebox.showerror("Validasi", "Ketentuan nominal belanja per 1 poin minimal Rp 100!", parent=dlg)
                ent_spend_ratio.focus_set()
                return

            pts = 0  # Poin awal selalu 0; mutasi awal hanya lewat adjust-points

            # Validasi diskon member (%) 0-20
            discount_val = 0.0
            if ent_discount is not None:
                try:
                    disc_str = ent_discount.get().strip().replace(",", ".")
                    discount_val = float(disc_str) if disc_str else 0.0
                    if discount_val < 0.0 or discount_val > 20.0:
                        raise ValueError()
                except Exception:
                    messagebox.showerror("Validasi", "Diskon Member (%) harus angka 0-20!", parent=dlg)
                    if ent_discount.winfo_exists():
                        ent_discount.focus_set()
                    return

            raw_birth = ent_birth.get().strip()
            b_date = None
            if raw_birth:
                for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                    try:
                        b_date = datetime.strptime(raw_birth, fmt).strftime("%Y-%m-%d")
                        break
                    except ValueError:
                        pass
                if not b_date:
                    messagebox.showerror("Format Tanggal Salah", "Format tanggal lahir tidak valid! Gunakan format YYYY-MM-DD atau pilih dari kalender .", parent=dlg)
                    ent_birth.focus_set()
                    return

            gender_val = "L" if "L" in cb_gender.get() else "P"

            payload = {
                "code": ent_code.get().strip() or None,
                "name": name,
                "phone": phone,
                "email": ent_email.get().strip() or None,
                "id_card_number": ent_nik.get().strip() or None,
                "gender": gender_val,
                "birth_date": b_date,
                "address": ent_addr.get().strip() or None,
                "city": ent_city.get().strip() or None,
                "points_balance": pts,
                "notes": ent_notes.get().strip() or None
            }
            if can_manage_pricing:
                payload["tier"] = cb_tier.get()
                payload["discount_percent"] = discount_val
                payload["spend_per_point"] = spend_ratio_val

            btn_save.configure(state="disabled", text="Menyimpan...")
            lbl_loading.configure(text="Sedang mendaftarkan data pelanggan...")

            def _task():
                return api_client.create_customer(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", f"Pelanggan '{res['name']}' ({res['code']}) berhasil didaftarkan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Pelanggan")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)

    def open_edit_customer_dialog(self):
        cust = self._get_selected_customer()
        if not cust: return

        """Modern StandardModal: Dialog Edit Data Pelanggan."""
        dlg = StandardModal(
            self,
            title=f"Edit Pelanggan: {cust['name']}",
            width=800,
            height=680,
            icon_symbol="",
            resizable=True,
            scrollable=True,
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="md", variant="primary")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_16), pady=scale_dpi(12))
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=1, uniform="cust_col")
        card.columnconfigure(1, weight=1, uniform="cust_col")

        def _cell(parent, row, col, label_text, columnspan=1, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, pady_bottom=SP_8):
            pad_l = scale_dpi(SP_8) if col == 1 else 0
            pad_r = scale_dpi(SP_8) if (col == 0 and columnspan == 1) else 0
            f = tk.Frame(parent, bg=bg)
            f.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=(pad_l, pad_r), pady=(0, scale_dpi(pady_bottom)))
            tk.Label(f, text=label_text, font=FONT_LABEL, fg=fg, bg=bg, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
            return f

        # Row 0: Nama Lengkap
        c00 = _cell(card, 0, 0, "Nama Lengkap *", columnspan=2)
        w_name, ent_name = create_text_input(c00, font=FONT_BODY)
        ent_name.insert(0, cust.get("name") or "")
        w_name.pack(fill="x")

        # Row 1: No. HP / WhatsApp & Jenis Kelamin
        c10 = _cell(card, 1, 0, "No. HP / WhatsApp *")
        w_phone, ent_phone = create_text_input(c10, font=FONT_EMPHASIS)
        ent_phone.insert(0, cust.get("phone") or "")
        w_phone.pack(fill="x")

        c11 = _cell(card, 1, 1, "Jenis Kelamin")
        w_gen, cb_gender = create_combobox_input(c11, values=["L - Laki-laki", "P - Perempuan"], state="readonly", font=FONT_BODY, bg=BG_MODAL_CANVAS)
        cb_gender.set("L - Laki-laki" if cust.get("gender") == "L" else "P - Perempuan")
        w_gen.pack(fill="x")

        # Row 2: No. KTP / NIK & Tanggal Lahir
        c20 = _cell(card, 2, 0, "No. KTP / NIK")
        w_nik, ent_nik = create_text_input(c20, font=FONT_BODY)
        ent_nik.insert(0, cust.get("id_card_number") or "")
        w_nik.pack(fill="x")

        c21 = _cell(card, 2, 1, "Tanggal Lahir")
        f_birth_edit = tk.Frame(c21, bg=BG_MODAL_CANVAS)
        f_birth_edit.pack(fill="x")
        w_birth, ent_birth = create_text_input(f_birth_edit, font=FONT_BODY)
        ent_birth.insert(0, str(cust.get("birth_date") or ""))
        w_birth.pack(side="left", fill="x", expand=True, padx=(0, scale_dpi(SP_4)))

        btn_pick_birth_edit = create_btn_datepicker(
            f_birth_edit, size="md",
            command=lambda: DatePickerModal(dlg, ent_birth, ent_birth.get(), title="Pilih Tanggal Lahir")
        )
        btn_pick_birth_edit.pack(side="left", padx=(0, scale_dpi(SP_4)))

        btn_clear_birth_edit = create_btn_secondary(
            f_birth_edit, text="Batal", size="sm",
            command=lambda: ent_birth.delete(0, "end")
        )
        btn_clear_birth_edit.pack(side="left")

        # Row 3: Alamat Domisili & Kota
        c30 = _cell(card, 3, 0, "Alamat Domisili")
        w_addr, ent_addr = create_text_input(c30, font=FONT_BODY)
        ent_addr.insert(0, cust.get("address") or "")
        w_addr.pack(fill="x")

        c31 = _cell(card, 3, 1, "Kota Domisili")
        w_city, ent_city = create_text_input(c31, font=FONT_BODY)
        ent_city.insert(0, cust.get("city") or "")
        w_city.pack(fill="x")

        # Row 4: Email
        c40 = _cell(card, 4, 0, "Email", columnspan=2)
        w_email, ent_email = create_text_input(c40, font=FONT_BODY)
        ent_email.insert(0, cust.get("email") or "")
        w_email.pack(fill="x")

        # Row 5: Keanggotaan & Loyalty Sub-Card
        sub_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=scale_dpi(SP_16), pady=scale_dpi(10), relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        sub_card.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(scale_dpi(SP_4), scale_dpi(SP_8)))
        sub_card.columnconfigure(0, weight=1, uniform="cust_scol")
        sub_card.columnconfigure(1, weight=1, uniform="cust_scol")

        # Sub Row 0: Kode Member & Status
        sc00 = _cell(sub_card, 0, 0, "Kode / No Member", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        w_code, ent_code = create_text_input(sc00, font=FONT_EMPHASIS)
        ent_code.configure(fg=COLOR_PRIMARY)
        ent_code.insert(0, cust.get("code") or "")
        w_code.pack(fill="x")

        sc01 = _cell(sub_card, 0, 1, "Status Pelanggan", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        w_status, cb_status = create_combobox_input(sc01, values=["Aktif", "Nonaktif"], state="readonly", font=FONT_BODY, bg=BG_INPUT_MUTED)
        cb_status.set("Aktif" if cust.get("is_active") is not False else "Nonaktif")
        w_status.pack(fill="x")

        # Sub Row 1: Tier Member & Saldo Poin
        sc10 = _cell(sub_card, 1, 0, "Tier Member *", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        w_tier, cb_tier = create_combobox_input(sc10, values=["REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly", font=FONT_BODY, bg=BG_INPUT_MUTED)
        cb_tier.set(cust.get("tier") or "REGULAR")
        w_tier.pack(fill="x")

        sc11 = _cell(sub_card, 1, 1, "Saldo Poin", bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        f_disc_pts = tk.Frame(sc11, bg=BG_INPUT_MUTED)
        f_disc_pts.pack(fill="x")
        w_pts, ent_points = create_text_input(f_disc_pts, font=FONT_LABEL, justify="center")
        w_pts.configure(width=scale_dpi(110))
        ent_points.insert(0, str(int(cust.get("points_balance") or 0)))
        ent_points.configure(state="disabled")
        w_pts.pack(side="left")
        tk.Label(f_disc_pts, text="pts", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(scale_dpi(SP_4), 0))

        # Sub Row 2: Ketentuan Poin
        sc20 = _cell(sub_card, 2, 0, "Ketentuan Poin *", columnspan=2, bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY)
        f_spend_pt = tk.Frame(sc20, bg=BG_INPUT_MUTED)
        f_spend_pt.pack(fill="x")
        tk.Label(f_spend_pt, text="Belanja per Rp", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, scale_dpi(SP_4)))
        w_sr, ent_spend_ratio = create_text_input(f_spend_pt, font=FONT_LABEL, justify="center")
        w_sr.configure(width=scale_dpi(120))
        curr_ratio = int(float(cust.get("spend_per_point") or 1000.0))
        ent_spend_ratio.insert(0, str(curr_ratio))
        w_sr.pack(side="left")
        tk.Label(f_spend_pt, text="= 1 Poin", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(scale_dpi(SP_8), 0))

        can_manage_pricing = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["customer_pricing_manage"])
        if not can_manage_pricing:
            cb_tier.configure(state="disabled")
            ent_spend_ratio.configure(state="disabled")

        # Diskon member khusus (%), hanya pengguna dengan izin customer_pricing_manage.
        ent_discount = None
        if can_manage_pricing:
            sc30 = _cell(sub_card, 3, 0, "Diskon Member (%)", columnspan=2, bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY, pady_bottom=SP_0)
            f_disc = tk.Frame(sc30, bg=BG_INPUT_MUTED)
            f_disc.pack(fill="x")
            w_disc, ent_discount = create_text_input(f_disc, font=FONT_LABEL, justify="center")
            w_disc.configure(width=scale_dpi(100))
            try:
                ent_discount.insert(0, str(float(cust.get("discount_percent") or 0.0)))
            except Exception:
                ent_discount.insert(0, "0")
            w_disc.pack(side="left")
            tk.Label(f_disc, text="(0-20, 0 = pakai default tier)", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(scale_dpi(SP_8), 0))

        # Row 6: Catatan Khusus
        c60 = _cell(card, 6, 0, "Catatan Khusus", columnspan=2, pady_bottom=SP_4)
        w_notes, ent_notes = create_text_input(c60, font=FONT_BODY)
        ent_notes.insert(0, cust.get("notes") or "")
        w_notes.pack(fill="x")

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(0, 0))

        def _submit():
            name = ent_name.get().strip()
            phone = ent_phone.get().strip()

            has_err = False
            if not name:
                set_entry_state(ent_name, "error")
                has_err = True
            else:
                set_entry_state(ent_name, "normal")

            if not phone:
                set_entry_state(ent_phone, "error")
                has_err = True
            else:
                set_entry_state(ent_phone, "normal")

            if has_err:
                lbl_loading.configure(text="Nama dan Nomor HP pelanggan wajib diisi!", fg=COLOR_DANGER)
                (ent_name if not name else ent_phone).focus_set()
                return

            nik_val = ent_nik.get().strip()
            if nik_val and "*" not in nik_val and not (nik_val.isdigit() and len(nik_val) == 16):
                messagebox.showerror("Format NIK Salah", "Nomor KTP/NIK harus terdiri dari tepat 16 digit angka!", parent=dlg)
                ent_nik.focus_set()
                return

            try:
                spend_ratio_val = parse_rupiah_input(ent_spend_ratio.get()) or 1000.0
                if spend_ratio_val < 100.0:
                    raise ValueError()
            except Exception:
                messagebox.showerror("Validasi", "Ketentuan nominal belanja per 1 poin minimal Rp 100!", parent=dlg)
                ent_spend_ratio.focus_set()
                return

            # Validasi diskon member (%) 0-20
            discount_val = None
            if ent_discount is not None:
                try:
                    disc_str = ent_discount.get().strip().replace(",", ".")
                    discount_val = float(disc_str) if disc_str else 0.0
                    if discount_val < 0.0 or discount_val > 20.0:
                        raise ValueError()
                except Exception:
                    messagebox.showerror("Validasi", "Diskon Member (%) harus angka 0-20!", parent=dlg)
                    if ent_discount.winfo_exists():
                        ent_discount.focus_set()
                    return

            raw_birth = ent_birth.get().strip()
            b_date = None
            if raw_birth:
                for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                    try:
                        b_date = datetime.strptime(raw_birth, fmt).strftime("%Y-%m-%d")
                        break
                    except ValueError:
                        pass
                if not b_date:
                    messagebox.showerror("Format Tanggal Salah", "Format tanggal lahir tidak valid! Gunakan format YYYY-MM-DD atau pilih dari kalender .", parent=dlg)
                    ent_birth.focus_set()
                    return

            gender_val = "L" if "L" in cb_gender.get() else "P"
            is_active_val = (cb_status.get() == "Aktif")

            payload = {
                "code": ent_code.get().strip() or None,
                "name": name,
                "phone": phone,
                "email": ent_email.get().strip() or None,
                "id_card_number": ent_nik.get().strip() or None,
                "gender": gender_val,
                "birth_date": b_date,
                "address": ent_addr.get().strip() or None,
                "city": ent_city.get().strip() or None,
                "notes": ent_notes.get().strip() or None,
                "is_active": is_active_val
            }
            if can_manage_pricing:
                payload["tier"] = cb_tier.get()
                payload["spend_per_point"] = spend_ratio_val
            if ent_discount is not None and discount_val is not None:
                payload["discount_percent"] = discount_val

            btn_save.configure(state="disabled", text="Menyimpan...")
            lbl_loading.configure(text="Sedang memperbarui data pelanggan...")

            def _task():
                return api_client.update_customer(cust["id"], payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", f"Data pelanggan '{res['name']}' berhasil diperbarui!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Perubahan")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)

    def open_adjust_points_dialog(self):
        cust = self._get_selected_customer()
        if not cust: return

        """Modern StandardModal: Dialog Penyesuaian Poin Loyalty."""
        dlg = StandardModal(
            self,
            title=f"Penyesuaian Poin: {cust['name']}",
            width=520,
            height=360,
            icon_symbol="",
            resizable=False,
            scrollable=False,
        )

        btn_save = create_btn_primary(dlg.bottom_bar, text="Proses Poin", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CANVAS, padx=scale_dpi(SP_16), pady=scale_dpi(SP_16))
        card.pack(fill="both", expand=True)

        tk.Label(card, text="Jenis Penyesuaian", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        cb_wrap, cb_type = create_combobox_input(
            card,
            values=["(+) Tambah Poin Reward / Bonus", "(-) Kurangi / Tukar Poin Diskon"],
            state="readonly",
            font=FONT_BODY,
        )
        cb_type.current(0)
        cb_wrap.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        tk.Label(card, text="Jumlah Poin *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        qty_wrap, ent_qty = create_text_input(card, font=FONT_SUB_SECTION)
        ent_qty.insert(0, "100")
        qty_wrap.pack(fill="x", pady=(0, scale_dpi(SP_16)))

        tk.Label(card, text="Alasan Penyesuaian *", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w").pack(fill="x", pady=(0, scale_dpi(SP_4)))
        reason_wrap, ent_reason = create_text_input(card, font=FONT_BODY)
        ent_reason.insert(0, "Reward Program Promosi Toko")
        reason_wrap.pack(fill="x", pady=(0, scale_dpi(SP_8)))

        lbl_loading = tk.Label(card, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.pack(anchor="w")

        fit_modal_height(dlg, card, self)

        def _submit():
            try:
                pts = int(ent_qty.get().strip())
                if pts <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Jumlah poin harus berupa bilangan bulat positif!", parent=dlg)
                return

            reason = ent_reason.get().strip()
            if not reason:
                messagebox.showerror("Error", "Alasan penyesuaian poin wajib diisi!", parent=dlg)
                return

            delta = pts if "Tambah" in cb_type.get() else -pts

            btn_save.configure(state="disabled", text="Memproses...")
            lbl_loading.configure(text="Sedang menyesuaikan saldo poin loyalty...")

            def _task():
                return api_client.adjust_customer_points(cust["id"], delta, reason)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                pts_bal = int(res.get("points_balance") or 0)
                messagebox.showinfo("Sukses", f"Saldo poin pelanggan '{res.get('name', '')}' berhasil diperbarui menjadi {pts_bal:,} poin!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Proses Poin")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)

    def open_point_history_dialog(self):
        """Menampilkan modal rekap riwayat mutasi poin loyalty member terpilih."""
        cust = self._get_selected_customer()
        if not cust:
            return

        dlg = StandardModal(
            self,
            title="Riwayat Mutasi Poin Loyalty Member",
            subtitle=f"{cust.get('code', '-')} - {cust.get('name', '-')} (Tier: {cust.get('tier', 'REGULAR')})",
            icon_symbol="",
            width=780,
            height=500,
            resizable=True,
            scrollable=False,
        )

        pts_now = int(cust.get("points_balance") or 0)
        life_now = int(cust.get("lifetime_points") or 0)

        hdr = tk.Frame(dlg.card_container, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        hdr.pack(fill="x", padx=SP_12, pady=(SP_12, SP_8))

        lbl_bal = tk.Label(
            hdr,
            text=f"Saldo Poin Saat Ini: {pts_now:,} Poin (Senilai {format_rupiah(pts_now)})",
            font=FONT_SECTION, fg=COLOR_GREEN, bg=BG_INPUT_MUTED
        )
        lbl_bal.pack(side="left")
        lbl_life = tk.Label(
            hdr,
            text=f"Total Akumulasi Poin: {life_now:,} Poin",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED
        )
        lbl_life.pack(side="right")

        tbl_f = tk.Frame(dlg.card_container, bg=BG_SURFACE_CARD)
        tbl_f.pack(fill="both", expand=True, padx=SP_12, pady=(SP_0, SP_12))

        cols = ("no", "created_at", "type", "delta", "balance_after", "trx_no", "reason", "user")
        tree = ttk.Treeview(tbl_f, columns=cols, show="headings", selectmode="browse", height=12)
        headings = [
            ("no", "#", 38, "center"),
            ("created_at", "Waktu", 130, "center"),
            ("type", "Tipe", 95, "center"),
            ("delta", "Perubahan", 90, "e"),
            ("balance_after", "Saldo Akhir", 90, "e"),
            ("trx_no", "No. Struk / Ref", 145, "w"),
            ("reason", "Keterangan", 220, "w"),
            ("user", "Petugas", 110, "w"),
        ]
        for col_id, h_text, w_px, anc in headings:
            tree.heading(col_id, text=h_text)
            tree.column(col_id, width=scale_dpi(w_px), anchor=anc)

        tree.tag_configure("plus", foreground=COLOR_GREEN)
        tree.tag_configure("minus", foreground=COLOR_DANGER)

        sy = ttk.Scrollbar(tbl_f, orient="vertical", command=tree.yview)
        sx = ttk.Scrollbar(tbl_f, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=sy.set, xscrollcommand=sx.set)
        setup_treeview_zebra_striping(tree)
        sx.pack(side="bottom", fill="x")
        tree.pack(side="left", fill="both", expand=True)
        sy.pack(side="right", fill="y")

        dlg.btn_cancel.configure(text="Tutup [Esc]")

        paginator = TablePaginator(
            dlg.card_container,
            lambda: _load_mutations(),
            page_size=50,
            bg=BG_MODAL_CANVAS,
            fg=TEXT_PRIMARY,
        )
        # Backend clamps limit <= 200 on /point-mutations, so omit "Semua"
        paginator.cb_page_size.configure(values=["15", "25", "50", "100"])
        paginator.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_8), before=tbl_f)

        type_labels = {
            "EARN": "Reward (+)",
            "REDEEM": "Bayar POS (-)",
            "RETURN": "Retur Poin (+)",
            "EARN_CLAWBACK": "Koreksi Retur (-)",
            "ADJUST": "Penyesuaian",
        }

        def _load_mutations():
            paginator.set_loading(True)
            req_page = paginator.current_page
            req_limit = paginator.page_size

            def _fetch():
                return api_client.get_customer_point_mutations(cust["id"], page=req_page, limit=req_limit)

            def _done(res):
                if not dlg.winfo_exists():
                    return
                for row_id in tree.get_children():
                    tree.delete(row_id)

                cust_meta = (res or {}).get("customer") or {}
                if cust_meta:
                    c_bal = int(cust_meta.get("points_balance") or 0)
                    c_life = int(cust_meta.get("lifetime_points") or 0)
                    lbl_bal.configure(text=f"Saldo Poin Saat Ini: {c_bal:,} Poin (Senilai {format_rupiah(c_bal)})")
                    lbl_life.configure(text=f"Total Akumulasi Poin: {c_life:,} Poin")

                items = (res or {}).get("items") or []
                tot_cnt = int((res or {}).get("total_count") or len(items))
                offset = (req_page - 1) * req_limit

                for idx, m in enumerate(items, start=offset + 1):
                    d_val = int(m.get("points_delta") or 0)
                    d_str = f"+{d_val:,}" if d_val > 0 else f"{d_val:,}"
                    m_type = str(m.get("mutation_type") or "ADJUST").upper()
                    tag = "plus" if d_val >= 0 else "minus"
                    from desktop.locale_id import format_timestamp_short_id
                    tree.insert("", "end", values=(
                        idx,
                        format_timestamp_short_id(m.get("created_at")),
                        type_labels.get(m_type, m_type),
                        d_str,
                        f"{int(m.get('balance_after') or 0):,}",
                        m.get("transaction_no") or "-",
                        m.get("reason") or "-",
                        m.get("user_name") or "-",
                    ), tags=(tag,))

                paginator.update_pagination(tot_cnt)

            def _err(err):
                if dlg.winfo_exists():
                    paginator.set_loading(False)
                    messagebox.showerror("Error", str(err), parent=dlg)

            run_in_background(_fetch, on_done=_done, on_error=_err, root=dlg)

        _load_mutations()

    def _delete_selected_customer(self):
        cust = self._get_selected_customer()
        if not cust: return

        if messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Yakin ingin menonaktifkan data pelanggan '{cust['name']}' ({cust['code']})?\nData riwayat transaksi sebelumnya akan tetap tersimpan.",
            parent=self
        ):
            def _task():
                return api_client.delete_customer(cust["id"])

            def _on_done(res):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()

            def _on_err(err):
                if not self.winfo_exists():
                    return
                err_msg = str(err)
                if ("poin loyalty" in err_msg.lower() or "piutang" in err_msg.lower()) and "force=true" in err_msg.lower():
                    if messagebox.askyesno(
                        "Konfirmasi Paksa Nonaktifkan",
                        f"{err_msg}\n\nApakah Anda yakin ingin tetap menonaktifkan data pelanggan ini secara paksa (force)?",
                        parent=self
                    ):
                        def _force_task():
                            return api_client.delete_customer(cust["id"], force=True)
                        run_in_background(
                            _force_task,
                            on_done=_on_done,
                            on_error=lambda e: self.winfo_exists() and messagebox.showerror("Gagal", str(e), parent=self),
                            root=self
                        )
                        return
                messagebox.showerror("Gagal", err_msg, parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _recalculate_all_stats(self):
        """Sinkronisasi ulang total akumulasi belanja, frekuensi belanja, dan poin loyalty seluruh member."""
        if hasattr(self.main_app, "has_permission") and not self.main_app.has_permission(["customer_points_adjust"]):
            messagebox.showerror("Akses Ditolak", "Anda tidak memiliki izin 'customer_points_adjust' untuk menjalankan rekalkulasi poin massal!", parent=self)
            return

        def _task():
            return api_client.recalculate_all_customers()

        def _on_done(res):
            if not self.winfo_exists():
                return
            msg = res.get("message") if isinstance(res, dict) else "Statistik belanja & poin pelanggan berhasil disinkronkan!"
            messagebox.showinfo("Sinkronisasi Selesai", msg, parent=self)
            self.load_data()

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Sinkronisasi", str(err), parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _fetch_all_customers(self, q=None, tier=None, is_active=None, sort_by="name", sort_dir="asc"):
        items = []
        page = 1
        while True:
            chunk = api_client.get_customers(
                q=q, tier=tier, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir,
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

    def export_customers(self):
        file_types = [("Excel Workbook (*.xlsx)", "*.xlsx"), ("CSV File (*.csv)", "*.csv")] if HAS_OPENPYXL else [("CSV File (*.csv)", "*.csv")]
        default_ext = ".xlsx" if HAS_OPENPYXL else ".csv"

        file_path = filedialog.asksaveasfilename(
            title="Simpan Data Pelanggan & Loyalty",
            defaultextension=default_ext,
            filetypes=file_types,
            initialfile=f"Master_Pelanggan_TOKOKU_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        if not file_path:
            return

        # Ambil nilai filter di UI thread sebelum masuk worker thread
        q = self.ent_search.get().strip() or None
        tier_filter = self.cb_filter_tier.get()
        tier = None if tier_filter in ("Semua Tier", "ALL") else tier_filter
        status_filter = self.cb_filter_status.get()
        is_active = False if status_filter == "Nonaktif" else (None if status_filter == "Semua Status" else True)
        sort_by = self.sort_col
        sort_dir = "desc" if self.sort_reverse else "asc"

        def _task():
            full = self._fetch_all_customers(q=q, tier=tier, is_active=is_active, sort_by=sort_by, sort_dir=sort_dir)
            if not full:
                return 0, None

            headers = [
                "No.", "Kode Member", "Nama Lengkap", "No. HP / WA", "Email", "No. KTP / NIK",
                "Gender", "Tgl Lahir", "Kota", "Alamat", "Tier Member", "Rasio Poin (Rp/Poin)",
                "Saldo Poin", "Total Akumulasi Poin", "Total Belanja (Rp)", "Jml Transaksi",
                "Terakhir Belanja", "Tgl Pendaftaran", "Status", "Catatan"
            ]
            rows = [
                [
                    idx + 1,
                    c.get("code", ""),
                    c.get("name", ""),
                    c.get("phone", ""),
                    c.get("email", "") or "",
                    c.get("id_card_number", "") or "",
                    c.get("gender", "L"),
                    str(c.get("birth_date") or ""),
                    c.get("city", "") or "",
                    c.get("address", "") or "",
                    c.get("tier", "REGULAR") or "REGULAR",
                    float(c.get("spend_per_point") or 1000.0),
                    int(c.get("points_balance") or 0),
                    int(c.get("lifetime_points") or 0),
                    float(c.get("total_spent") or 0.0),
                    int(c.get("total_transactions") or 0),
                    str(c.get("last_transaction_date") or "")[:19],
                    str(c.get("join_date") or ""),
                    "Aktif" if c.get("is_active", True) else "Nonaktif",
                    c.get("notes", "") or ""
                ]
                for idx, c in enumerate(full)
            ]

            if file_path.lower().endswith(".xlsx") and HAS_OPENPYXL:
                export_treeview_to_excel(
                    filepath=file_path,
                    title="Master Pelanggan",
                    headers=headers,
                    rows=rows
                )
            else:
                export_records_to_csv(file_path, headers, rows)
            return len(full), file_path

        def _on_done(res):
            if not self.winfo_exists():
                return
            count, path = res
            if not path:
                messagebox.showinfo("Export", "Tidak ada data pelanggan untuk diekspor!", parent=self)
                return
            messagebox.showinfo("Export Berhasil", f"Berhasil mengekspor {count} data pelanggan ke file:\n{path}", parent=self)

        def _on_err(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Export Gagal", f"Gagal mengekspor data: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
