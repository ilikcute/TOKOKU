import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
import csv
import re
from datetime import datetime
from desktop.locale_id import get_today_wib
from desktop.export_helper import export_records_to_csv, export_treeview_to_excel

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CARD,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_DANGER,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_PURPLE,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    set_entry_state,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_16
from desktop.design_system import ds_search_entry, ds_filter_label, ds_filter_combobox, ds_filter_button
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline,
    create_btn_save, create_btn_cancel, create_btn_add, create_btn_delete, create_btn_edit,
    create_btn_refresh, create_btn_export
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
            r1, text="MASTER DATA PELANGGAN & LOYALTY MEMBER",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_refresh(r1, command=self.load_data)
        btn_refresh.pack(side="right", padx=(2, 0))

        btn_sync = create_btn_outline(r1, text="Sinkron Belanja & Poin", command=self._recalculate_all_stats)
        btn_sync.pack(side="right", padx=2)

        btn_export = create_btn_export(r1, command=self.export_customers)
        btn_export.pack(side="right", padx=2)

        self.btn_points = create_btn_warning(r1, text="Sesuaikan Poin", command=self.open_adjust_points_dialog)
        self.btn_points.pack(side="right", padx=2)
        self.btn_points.configure(state="disabled")

        self.btn_del = create_btn_danger(r1, text="Hapus", command=self._delete_selected_customer)
        self.btn_del.pack(side="right", padx=2)
        self.btn_del.configure(state="disabled")

        self.btn_edit = create_btn_primary(r1, text="Edit", command=self.open_edit_customer_dialog)
        self.btn_edit.pack(side="right", padx=2)
        self.btn_edit.configure(state="disabled")

        btn_add = create_btn_add(r1, text="Tambah Pelanggan", command=self.open_add_customer_dialog)
        btn_add.pack(side="right", padx=2)

        # Row 2: Search, Tier Filter, Status Filter, Reset, and Live Count
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(2, 4))
        self.ent_search = ds_search_entry(
            r2, placeholder="Nama / No. HP / Kode / NIK / Kota...", width=220,
            on_change=self._on_search_key
        )
        self.ent_search.pack(side="left", padx=(0, 10))

        ds_filter_label(r2, text="Tier Member:").pack(side="left", padx=(0, 4))
        self.cb_filter_tier = ds_filter_combobox(
            r2, width=14,
            values=["Semua Tier", "REGULAR", "SILVER", "GOLD", "PLATINUM"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_tier.pack(side="left", padx=(0, 10))
        self.cb_filter_tier.set("Semua Tier")

        ds_filter_label(r2, text="Status:").pack(side="left", padx=(0, 4))
        self.cb_filter_status = ds_filter_combobox(
            r2, width=13,
            values=["Semua Status", "Hanya Aktif", "Nonaktif"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_status.pack(side="left", padx=(0, 10))
        self.cb_filter_status.set("Hanya Aktif")

        btn_reset_filter = ds_filter_button(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 10))

        self.lbl_sort_indicator = tk.Label(
            r2, text="Urutan: Nama Pelanggan (A-Z)", font=(FONT_NAME, 8, "italic"),
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_sort_indicator.pack(side="left", padx=(4, 8))

        self.lbl_count = tk.Label(
            r2, text="Total: 0 Pelanggan", font=(FONT_NAME, 9, "bold"),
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
        self.tree.tag_configure("tier_platinum", foreground=COLOR_PURPLE)
        self.tree.tag_configure("status_inactive", foreground=COLOR_DANGER)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: self.open_edit_customer_dialog())
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st)
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st)
        if hasattr(self, "btn_points"):
            self.btn_points.configure(state=st)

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
            return
        self._cust_loading = True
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

        def _on_err(err):
            self._cust_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data pelanggan: {err}", parent=self)

        # Indikator urutan disegarkan saat ini juga
        sort_dir_lbl = "Z-A (Menurun)" if self.sort_reverse else "A-Z (Menaik)"
        col_title = self.cols_title.get(self.sort_col, self.sort_col)
        self.lbl_sort_indicator.configure(text=f"Urutan: {col_title} ({sort_dir_lbl})")
        self.lbl_count.configure(text=f"Menampilkan ... dari {cur_total} Pelanggan")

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
        self.lbl_count.configure(text=f"Menampilkan {len(self.customers)} dari {total} Pelanggan")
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
        """⚡ Modern StandardModal: Dialog Pendaftaran Pelanggan & Member Baru."""
        dlg = StandardModal(
            self,
            title="Pendaftaran Pelanggan & Member Baru",
            width=800,
            height=660,
            icon_symbol="",
            subtitle="Daftarkan Identitas Pelanggan, Nomor HP/WA Unik, Tier Loyalty & Hak Diskon",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Pelanggan", size="sm")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=145)
        card.columnconfigure(1, weight=1)
        card.columnconfigure(2, weight=0, minsize=120)
        card.columnconfigure(3, weight=1)

        # Row 0: Nama Lengkap (Spans 1 to 3)
        tk.Label(card, text="Nama Lengkap *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_name.grid(row=0, column=1, columnspan=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_name)

        # Row 1: No. HP / WhatsApp & Jenis Kelamin
        tk.Label(card, text="No. HP / WhatsApp *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ent_phone = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_phone.grid(row=1, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=4)
        attach_focus_lifecycle(ent_phone)

        tk.Label(card, text="Jenis Kelamin", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=2, sticky="w", pady=4)
        cb_gender = ttk.Combobox(card, values=["L - Laki-laki", "P - Perempuan"], state="readonly")
        cb_gender.current(0)
        cb_gender.grid(row=1, column=3, sticky="ew", pady=4, ipady=3)

        # Row 2: No. KTP / NIK & Tanggal Lahir
        tk.Label(card, text="No. KTP / NIK", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        ent_nik = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_nik.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=4)
        attach_focus_lifecycle(ent_nik)

        tk.Label(card, text="Tanggal Lahir", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=2, sticky="w", pady=4)
        f_birth = tk.Frame(card, bg=BG_SURFACE_CARD)
        f_birth.grid(row=2, column=3, sticky="ew", pady=4)

        ent_birth = tk.Entry(f_birth, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_birth.pack(side="left", fill="x", expand=True, ipady=4)
        attach_focus_lifecycle(ent_birth)

        btn_pick_birth = create_btn_primary(
            f_birth, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_birth, ent_birth.get(), title="Pilih Tanggal Lahir")
        )
        btn_pick_birth.pack(side="left", padx=(4, 0))

        btn_clear_birth = create_btn_secondary(
            f_birth, text="Batal", size="sm",
            command=lambda: ent_birth.delete(0, "end")
        )
        btn_clear_birth.pack(side="left", padx=(2, 0))

        # Row 3: Alamat Domisili & Kota
        tk.Label(card, text="Alamat Domisili", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)
        ent_addr = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_addr.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=4)
        attach_focus_lifecycle(ent_addr)

        tk.Label(card, text="Kota Domisili", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=2, sticky="w", pady=4)
        ent_city = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_city.grid(row=3, column=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_city)

        # Row 4: Email
        tk.Label(card, text="Email", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        ent_email = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_email.grid(row=4, column=1, columnspan=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_email)

        # Row 5: Keanggotaan & Loyalty Sub-Card
        sub_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        sub_card.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(8, 6))
        sub_card.columnconfigure(0, weight=0, minsize=140)
        sub_card.columnconfigure(1, weight=1)
        sub_card.columnconfigure(2, weight=0, minsize=115)
        sub_card.columnconfigure(3, weight=1)

        # Sub Row 0: Kode Member & Tgl Daftar
        tk.Label(sub_card, text="Kode / No Member", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=0, column=0, sticky="w", pady=SP_4)
        ent_code = tk.Entry(sub_card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=COLOR_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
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
        ent_code.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_16), pady=SP_4, ipady=3)
        attach_focus_lifecycle(ent_code)

        def _update_code_from_api(server_code):
            try:
                if server_code and ent_code.winfo_exists() and ent_code.get().strip() == fallback_code:
                    ent_code.delete(0, "end")
                    ent_code.insert(0, str(server_code))
            except Exception:
                pass

        run_in_background(api_client.get_next_customer_code, on_done=_update_code_from_api, root=dlg)

        tk.Label(sub_card, text="Tgl Pendaftaran", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=0, column=2, sticky="w", pady=SP_4)
        f_join = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
        f_join.grid(row=0, column=3, sticky="ew", pady=SP_4)

        ent_join = tk.Entry(f_join, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_join.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        ent_join.pack(side="left", fill="x", expand=True, ipady=3)
        attach_focus_lifecycle(ent_join)

        btn_pick_join = create_btn_primary(
            f_join, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_join, ent_join.get(), title="Pilih Tgl Pendaftaran")
        )
        btn_pick_join.pack(side="left", padx=(4, 0))

        # Sub Row 1: Tier Member & Diskon + Poin
        tk.Label(sub_card, text="Tier Member *", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=1, column=0, sticky="w", pady=SP_4)
        cb_tier = ttk.Combobox(sub_card, values=["REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly")
        cb_tier.current(0)
        cb_tier.grid(row=1, column=1, sticky="ew", padx=(SP_0, SP_16), pady=SP_4, ipady=3)

        tk.Label(sub_card, text="Saldo Poin", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=1, column=2, sticky="w", pady=SP_4)
        f_disc_pts = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
        f_disc_pts.grid(row=1, column=3, sticky="ew", pady=SP_4)

        ent_points = tk.Entry(f_disc_pts, font=(FONT_NAME, 9, "bold"), width=8, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_points.insert(0, "0")
        ent_points.pack(side="left", ipady=2)
        ent_points.configure(state="disabled")
        attach_focus_lifecycle(ent_points)

        tk.Label(f_disc_pts, text="(Poin awal: 0)", font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_8, 0))

        # Sub Row 2: Ketentuan Poin (Smart Hybrid: Otomatis dari Tier, bisa di-custom)
        tk.Label(sub_card, text="Ketentuan Poin *", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=2, column=0, sticky="w", pady=SP_4)
        f_spend_pt = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
        f_spend_pt.grid(row=2, column=1, columnspan=3, sticky="ew", pady=SP_4)

        tk.Label(f_spend_pt, text="Belanja per Rp", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        ent_spend_ratio = tk.Entry(f_spend_pt, font=(FONT_NAME, 9, "bold"), width=9, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_spend_ratio.insert(0, "10000")
        ent_spend_ratio.pack(side="left", ipady=2)
        attach_focus_lifecycle(ent_spend_ratio)

        tk.Label(f_spend_pt, text="= 1 Poin (Otomatis dari Tier)", font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_8, 0))

        from desktop.config import DEFAULT_TIER_SPEND_PER_POINT
        def _on_tier_changed(e=None):
            t = cb_tier.get()
            default_val = int(DEFAULT_TIER_SPEND_PER_POINT.get(t, 10000.0))
            ent_spend_ratio.delete(0, "end")
            ent_spend_ratio.insert(0, str(default_val))
        cb_tier.bind("<<ComboboxSelected>>", _on_tier_changed)

        can_manage_pricing = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["customer_pricing_manage"])
        if not can_manage_pricing:
            cb_tier.configure(state="disabled")
            ent_spend_ratio.configure(state="disabled")

        # Diskon member khusus (%), hanya pengguna dengan izin customer_pricing_manage.
        ent_discount = None
        if can_manage_pricing:
            tk.Label(sub_card, text="Diskon Member (%)", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=3, column=0, sticky="w", pady=SP_4)
            f_disc = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
            f_disc.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_16), pady=SP_4)
            ent_discount = tk.Entry(f_disc, font=(FONT_NAME, 9, "bold"), width=8, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
            ent_discount.insert(0, "0")
            ent_discount.pack(side="left", ipady=2)
            attach_focus_lifecycle(ent_discount)
            tk.Label(f_disc, text="(0-20, 0 = pakai default tier)", font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_8, 0))

        # Row 6: Catatan Khusus
        tk.Label(card, text="Catatan Khusus", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=6, column=0, sticky="w", pady=4)
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_notes.grid(row=6, column=1, columnspan=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_notes)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(2, 0))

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
                lbl_loading.configure(text="⚠ Nama dan Nomor HP pelanggan wajib diisi!", fg=COLOR_DANGER)
                (ent_name if not name else ent_phone).focus_set()
                return

            nik_val = ent_nik.get().strip()
            if nik_val and not (nik_val.isdigit() and len(nik_val) == 16):
                messagebox.showerror("Format NIK Salah", "Nomor KTP/NIK harus terdiri dari tepat 16 digit angka!", parent=dlg)
                ent_nik.focus_set()
                return

            try:
                raw_ratio = ent_spend_ratio.get().strip().replace(".", "").replace(",", "")
                spend_ratio_val = float(raw_ratio) if raw_ratio else 10000.0
                if spend_ratio_val < 100.0:
                    raise ValueError()
            except Exception:
                messagebox.showerror("Validasi", "Ketentuan nominal belanja per 1 poin minimal Rp 100!", parent=dlg)
                ent_spend_ratio.focus_set()
                return

            pts = 0  # 🛡️ Poin awal selalu 0; mutasi awal hanya lewat adjust-points

            # Validasi diskon member (%) 0-20
            discount_val = 0.0
            if ent_discount is not None:
                try:
                    raw_disc = ent_discount.get().strip().replace(".", "").replace(",", "")
                    discount_val = float(raw_disc) if raw_disc else 0.0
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
                "tier": cb_tier.get(),
                "discount_percent": discount_val,
                "spend_per_point": spend_ratio_val,
                "points_balance": pts,
                "notes": ent_notes.get().strip() or None
            }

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

        """⚡ Modern StandardModal: Dialog Edit Data Pelanggan."""
        dlg = StandardModal(
            self,
            title=f"Edit Pelanggan: {cust['name']}",
            width=800,
            height=660,
            icon_symbol="",
            subtitle=f"Kode: {cust.get('code', '-')} | Total Belanja: {format_rupiah(float(cust.get('total_spent') or 0.0))} ({int(cust.get('total_transactions') or 0)}x)",
            resizable=True
        )

        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="sm", variant="primary")
        btn_save.pack(side="right", padx=(0, 8))

        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=12)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=145)
        card.columnconfigure(1, weight=1)
        card.columnconfigure(2, weight=0, minsize=120)
        card.columnconfigure(3, weight=1)

        # Row 0: Nama Lengkap (Spans 1 to 3)
        tk.Label(card, text="Nama Lengkap *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_name.insert(0, cust.get("name") or "")
        ent_name.grid(row=0, column=1, columnspan=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_name)

        # Row 1: No. HP / WhatsApp & Jenis Kelamin
        tk.Label(card, text="No. HP / WhatsApp *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        ent_phone = tk.Entry(card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_phone.insert(0, cust.get("phone") or "")
        ent_phone.grid(row=1, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=4)
        attach_focus_lifecycle(ent_phone)

        tk.Label(card, text="Jenis Kelamin", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=2, sticky="w", pady=4)
        cb_gender = ttk.Combobox(card, values=["L - Laki-laki", "P - Perempuan"], state="readonly")
        cb_gender.set("L - Laki-laki" if cust.get("gender") == "L" else "P - Perempuan")
        cb_gender.grid(row=1, column=3, sticky="ew", pady=4, ipady=3)

        # Row 2: No. KTP / NIK & Tanggal Lahir
        tk.Label(card, text="No. KTP / NIK", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        ent_nik = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_nik.insert(0, cust.get("id_card_number") or "")
        ent_nik.grid(row=2, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=4)
        attach_focus_lifecycle(ent_nik)

        tk.Label(card, text="Tanggal Lahir", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=2, sticky="w", pady=4)
        f_birth_edit = tk.Frame(card, bg=BG_SURFACE_CARD)
        f_birth_edit.grid(row=2, column=3, sticky="ew", pady=4)

        ent_birth = tk.Entry(f_birth_edit, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_birth.insert(0, str(cust.get("birth_date") or ""))
        ent_birth.pack(side="left", fill="x", expand=True, ipady=4)
        attach_focus_lifecycle(ent_birth)

        btn_pick_birth_edit = create_btn_primary(
            f_birth_edit, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_birth, ent_birth.get(), title="Pilih Tanggal Lahir")
        )
        btn_pick_birth_edit.pack(side="left", padx=(4, 0))

        btn_clear_birth_edit = create_btn_secondary(
            f_birth_edit, text="Batal", size="sm",
            command=lambda: ent_birth.delete(0, "end")
        )
        btn_clear_birth_edit.pack(side="left", padx=(2, 0))

        # Row 3: Alamat Domisili & Kota
        tk.Label(card, text="Alamat Domisili", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=4)
        ent_addr = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_addr.insert(0, cust.get("address") or "")
        ent_addr.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_16), pady=4, ipady=4)
        attach_focus_lifecycle(ent_addr)

        tk.Label(card, text="Kota Domisili", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=2, sticky="w", pady=4)
        ent_city = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_city.insert(0, cust.get("city") or "")
        ent_city.grid(row=3, column=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_city)

        # Row 4: Email
        tk.Label(card, text="Email", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=4)
        ent_email = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_email.insert(0, cust.get("email") or "")
        ent_email.grid(row=4, column=1, columnspan=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_email)

        # Row 5: Keanggotaan & Loyalty Sub-Card
        sub_card = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        sub_card.grid(row=5, column=0, columnspan=4, sticky="ew", pady=(8, 6))
        sub_card.columnconfigure(0, weight=0, minsize=140)
        sub_card.columnconfigure(1, weight=1)
        sub_card.columnconfigure(2, weight=0, minsize=115)
        sub_card.columnconfigure(3, weight=1)

        # Sub Row 0: Kode Member & Status
        tk.Label(sub_card, text="Kode / No Member", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=0, column=0, sticky="w", pady=SP_4)
        ent_code = tk.Entry(sub_card, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_FIELD, fg=COLOR_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_code.insert(0, cust.get("code") or "")
        ent_code.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_16), pady=SP_4, ipady=3)
        attach_focus_lifecycle(ent_code)

        tk.Label(sub_card, text="Status Pelanggan", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=0, column=2, sticky="w", pady=SP_4)
        cb_status = ttk.Combobox(sub_card, values=["Aktif", "Nonaktif"], state="readonly")
        cb_status.set("Aktif" if cust.get("is_active") is not False else "Nonaktif")
        cb_status.grid(row=0, column=3, sticky="ew", pady=SP_4, ipady=3)

        # Sub Row 1: Tier Member & Diskon + Saldo Poin
        tk.Label(sub_card, text="Tier Member *", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=1, column=0, sticky="w", pady=SP_4)
        cb_tier = ttk.Combobox(sub_card, values=["REGULAR", "SILVER", "GOLD", "PLATINUM"], state="readonly")
        cb_tier.set(cust.get("tier") or "REGULAR")
        cb_tier.grid(row=1, column=1, sticky="ew", padx=(SP_0, SP_16), pady=SP_4, ipady=3)

        tk.Label(sub_card, text="Saldo Poin", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=1, column=2, sticky="w", pady=SP_4)
        f_disc_pts = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
        f_disc_pts.grid(row=1, column=3, sticky="ew", pady=SP_4)

        ent_points = tk.Entry(f_disc_pts, font=(FONT_NAME, 9, "bold"), width=8, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_points.insert(0, str(int(cust.get("points_balance") or 0)))
        ent_points.pack(side="left", ipady=2)
        ent_points.configure(state="disabled")
        attach_focus_lifecycle(ent_points)

        tk.Label(f_disc_pts, text="pts", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_4, 0))

        # Sub Row 2: Ketentuan Poin (Smart Hybrid: Otomatis dari Tier, bisa di-custom)
        tk.Label(sub_card, text="Ketentuan Poin *", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=2, column=0, sticky="w", pady=SP_4)
        f_spend_pt = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
        f_spend_pt.grid(row=2, column=1, columnspan=3, sticky="ew", pady=SP_4)

        tk.Label(f_spend_pt, text="Belanja per Rp", font=(FONT_NAME, 8), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        ent_spend_ratio = tk.Entry(f_spend_pt, font=(FONT_NAME, 9, "bold"), width=9, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        curr_ratio = int(float(cust.get("spend_per_point") or 10000.0))
        ent_spend_ratio.insert(0, str(curr_ratio))
        ent_spend_ratio.pack(side="left", ipady=2)
        attach_focus_lifecycle(ent_spend_ratio)

        tk.Label(f_spend_pt, text="= 1 Poin", font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_8, 0))

        can_manage_pricing = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["customer_pricing_manage"])
        if not can_manage_pricing:
            cb_tier.configure(state="disabled")
            ent_spend_ratio.configure(state="disabled")

        # Diskon member khusus (%), hanya pengguna dengan izin customer_pricing_manage.
        ent_discount = None
        if can_manage_pricing:
            tk.Label(sub_card, text="Diskon Member (%)", font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").grid(row=3, column=0, sticky="w", pady=SP_4)
            f_disc = tk.Frame(sub_card, bg=BG_INPUT_MUTED)
            f_disc.grid(row=3, column=1, sticky="ew", padx=(SP_0, SP_16), pady=SP_4)
            ent_discount = tk.Entry(f_disc, font=(FONT_NAME, 9, "bold"), width=8, justify="center", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
            try:
                ent_discount.insert(0, str(float(cust.get("discount_percent") or 0.0)))
            except Exception:
                ent_discount.insert(0, "0")
            ent_discount.pack(side="left", ipady=2)
            attach_focus_lifecycle(ent_discount)
            tk.Label(f_disc, text="(0-20, 0 = pakai default tier)", font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_8, 0))

        # Row 6: Catatan Khusus
        tk.Label(card, text="Catatan Khusus", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=6, column=0, sticky="w", pady=4)
        ent_notes = tk.Entry(card, font=(FONT_NAME, 10), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        ent_notes.insert(0, cust.get("notes") or "")
        ent_notes.grid(row=6, column=1, columnspan=3, sticky="ew", pady=4, ipady=4)
        attach_focus_lifecycle(ent_notes)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=7, column=0, columnspan=4, sticky="ew", pady=(2, 0))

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
                lbl_loading.configure(text="⚠ Nama dan Nomor HP pelanggan wajib diisi!", fg=COLOR_DANGER)
                (ent_name if not name else ent_phone).focus_set()
                return

            nik_val = ent_nik.get().strip()
            if nik_val and "*" not in nik_val and not (nik_val.isdigit() and len(nik_val) == 16):
                messagebox.showerror("Format NIK Salah", "Nomor KTP/NIK harus terdiri dari tepat 16 digit angka!", parent=dlg)
                ent_nik.focus_set()
                return

            try:
                raw_ratio = ent_spend_ratio.get().strip().replace(".", "").replace(",", "")
                spend_ratio_val = float(raw_ratio) if raw_ratio else 10000.0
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
                    raw_disc = ent_discount.get().strip().replace(".", "").replace(",", "")
                    discount_val = float(raw_disc) if raw_disc else 0.0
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
                "tier": cb_tier.get(),
                "spend_per_point": spend_ratio_val,
                "notes": ent_notes.get().strip() or None,
                "is_active": is_active_val
            }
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

        """⚡ Modern StandardModal: Dialog Penyesuaian Poin Loyalty."""
        dlg = StandardModal(
            self,
            title=f"Penyesuaian Poin: {cust['name']}",
            width=540,
            height=380,
            icon_symbol="",
            subtitle=f"Saldo Poin Saat Ini: {int(cust.get('points_balance') or 0):,} Poin",
            resizable=False
        )

        btn_save = create_btn_success(dlg.bottom_bar, text="Proses Poin", size="sm")
        btn_save.pack(side="right", padx=(0, 8))

        # Card
        card = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=16, pady=SP_16)
        card.pack(fill="both", expand=True)

        r1 = tk.Frame(card, bg=BG_MODAL_CARD)
        r1.pack(fill="x", pady=(0, 8))
        tk.Label(r1, text="Jenis Penyesuaian:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")
        cb_type = ttk.Combobox(r1, values=["(+) Tambah Poin Reward / Bonus", "(-) Kurangi / Tukar Poin Diskon"], state="readonly", width=30)
        cb_type.current(0)
        cb_type.pack(side="left", padx=(8, 0), ipady=2)

        r2 = tk.Frame(card, bg=BG_MODAL_CARD)
        r2.pack(fill="x", pady=(0, 8))
        tk.Label(r2, text="Jumlah Poin *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")
        ent_qty = tk.Entry(r2, font=(FONT_NAME, 11, "bold"), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=12)
        ent_qty.insert(0, "100")
        ent_qty.pack(side="left", padx=(8, 0), ipady=3)

        r3 = tk.Frame(card, bg=BG_MODAL_CARD)
        r3.pack(fill="x", pady=(0, 8))
        tk.Label(r3, text="Alasan Penyesuaian *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="left")
        ent_reason = tk.Entry(r3, font=(FONT_NAME, 10), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_reason.insert(0, "Reward Program Promosi Toko")
        ent_reason.pack(side="left", fill="x", expand=True, padx=(8, 0), ipady=3)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.pack(anchor="w")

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
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()

            def _on_err(err):
                err_msg = str(err)
                if ("poin loyalty" in err_msg.lower() or "piutang" in err_msg.lower()) and "force=true" in err_msg.lower():
                    if messagebox.askyesno(
                        "Konfirmasi Paksa Nonaktifkan",
                        f"{err_msg}\n\nApakah Anda yakin ingin tetap menonaktifkan data pelanggan ini secara paksa (force)?",
                        parent=self
                    ):
                        def _force_task():
                            return api_client.delete_customer(cust["id"], force=True)
                        run_in_background(_force_task, on_done=_on_done, on_error=lambda e: messagebox.showerror("Gagal", str(e), parent=self), root=self)
                        return
                messagebox.showerror("Gagal", err_msg, parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _recalculate_all_stats(self):
        """⚡ Sinkronisasi ulang total akumulasi belanja, frekuensi belanja, dan poin loyalty seluruh member."""
        if hasattr(self.main_app, "has_permission") and not self.main_app.has_permission(["customer_points_adjust"]):
            messagebox.showerror("Akses Ditolak", "Anda tidak memiliki izin 'customer_points_adjust' untuk menjalankan rekalkulasi poin massal!", parent=self)
            return

        def _task():
            return api_client.recalculate_all_customers()

        def _on_done(res):
            msg = res.get("message") if isinstance(res, dict) else "Statistik belanja & poin pelanggan berhasil disinkronkan!"
            messagebox.showinfo("Sinkronisasi Selesai", msg, parent=self)
            self.load_data()

        def _on_err(err):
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
                    float(c.get("spend_per_point") or 10000.0),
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

            if file_path.endswith(".xlsx") and HAS_OPENPYXL:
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
