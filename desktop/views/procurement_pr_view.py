import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
import math
import uuid
from datetime import datetime
from desktop.locale_id import get_today_wib
from concurrent.futures import ThreadPoolExecutor

from desktop.styles import (
    safe_after,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_SUCCESS,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_CYAN,
    COLOR_CYAN_ACCENT,
    COLOR_GREEN,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    TEXT_SKY_ACCENT,
    TEXT_TEAL_LIGHT,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
    TEXT_SUCCESS,
)
from desktop.spacing import (
    SP_0,
    SP_4,
    SP_8,
    SP_12,
    SP_16,
)
from desktop.design_system import (
    FONT_BODY,
    FONT_CAPTION,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SUB_SECTION,
    build_list_header,
    make_toolbar_button,
    pack_filter_control,
    set_list_count_text,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
    ds_filter_button,
)
from desktop.api_client import api_client, non_blocking_busy, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_delete_outline,
    create_btn_secondary, create_btn_outline, create_btn_cancel,
    create_btn_datepicker
)
from desktop.views.modal_helper import setup_modal_window, show_error
from desktop.views.view_mixins import SupplierResolverMixin
from desktop.views.searchable_select import SearchableSelect
from desktop.views.table_helper import sync_tree_empty_state


_PR_STATUS_LABELS = {
    "ALL": "Semua Status",
    "DRAFT": "Draft",
    "PENDING": "Menunggu",
    "APPROVED": "Disetujui",
    "REJECTED": "Ditolak",
    "CONVERTED_TO_PO": "Jadi PO",
}
_PR_STATUS_BY_LABEL = {v: k for k, v in _PR_STATUS_LABELS.items()}


class ProcurementPRView(SupplierResolverMixin, tk.Frame):
    """
    Halaman Terpisah: Pengajuan Permintaan Pembelian (Purchase Request / PR)
    Fitur:
    - Filter Status & Supplier
    - Pencarian Cepat
    - Buat PR Baru
    - Approval / Reject PR oleh Supervisor/Manager
    - Detail PR & Cetak Lembar PR
    - Tabel Interaktif dengan Pagination
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.pr_list = []
        self.pr_total_count = 0
        self.is_loading = False

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # Header daftar 2 baris (tanpa judul di atas toolbar, padding 16px, tinggi kontrol 40px)
        (
            _hdr_card,
            self._action_bar,
            grp_primary,
            grp_selection,
            _grp_data,
            tb_r2,
            self.lbl_count_pr,
        ) = build_list_header(container, noun="PR")
        self._toolbar_groups = self._action_bar._toolbar_groups

        # Row 1: Tombol Aksi CRUD / Approval
        make_toolbar_button(
            grp_primary,
            create_btn_primary,
            text="Buat Pengajuan (PR)",
            command=self.open_add_pr_dialog,
        )
        self.btn_view = make_toolbar_button(
            grp_selection,
            create_btn_secondary,
            text="Detail PR",
            command=self.view_selected_pr_details,
            gap=SP_8,
        )
        self.btn_view.configure(state="disabled")
        self.btn_appr = make_toolbar_button(
            grp_selection,
            create_btn_secondary,
            text="Setujui (Approve)",
            command=self.approve_selected_pr,
            gap=SP_8,
        )
        self.btn_appr.configure(state="disabled")
        self.btn_rej = make_toolbar_button(
            grp_selection,
            create_btn_delete_outline,
            text="Tolak PR",
            command=self.reject_selected_pr,
        )
        self.btn_rej.configure(state="disabled")

        # Row 2: Filter Status, Supplier, Pencarian & Reset (tinggi seragam 40px)
        ds_filter_label(tb_r2, text="Status:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_pr_filter = pack_filter_control(
            tb_r2,
            ds_filter_combobox,
            values=list(_PR_STATUS_LABELS.values()),
            width=14,
            on_select=lambda: self.load_data(reset_page=True),
            width_px=155,
        )
        self.cb_pr_filter.current(0)

        ds_filter_label(tb_r2, text="Supplier:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_pr_supp_filter = pack_filter_control(
            tb_r2,
            ds_filter_combobox,
            values=["Semua Supplier"],
            width=18,
            on_select=lambda: self.load_data(reset_page=True),
            width_px=180,
        )
        self.cb_pr_supp_filter.current(0)

        ds_filter_label(tb_r2, text="Cari:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search_pr = pack_filter_control(
            tb_r2,
            ds_search_entry,
            placeholder="No. PR / Pemohon / Catatan...",
            width=160,
            on_change=self._on_search_key,
            width_px=210,
        )

        pack_filter_control(
            tb_r2,
            ds_filter_button,
            text="↺ Reset",
            command=self._reset_pr_filters,
            gap=0,
        )

        # Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        f = main_card

        # Pagination Bar (Dipack pertama di bottom card agar tidak terdorong keluar layar)
        self.paginator_pr = TablePaginator(f, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_pr.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_4))

        self.lbl_sod_hint = tk.Label(
            f, text="", font=FONT_CAPTION, fg=TEXT_WARNING, bg=BG_SURFACE_CARD, anchor="w"
        )

        # Table Box (Mengisi sisa ruang yang tersedia di atas paginator)
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=SP_12, pady=SP_4)

        cols = ("no", "req_no", "po_no", "supplier", "req_date", "req_due", "requester", "items_count", "approver", "status", "notes")
        self.tree_pr = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_pr.heading("no", text="No.")
        self.tree_pr.heading("req_no", text="Nomor PR")
        self.tree_pr.heading("po_no", text="Ref. PO")
        self.tree_pr.heading("supplier", text="Target Supplier")
        self.tree_pr.heading("req_date", text="Tgl Pengajuan")
        self.tree_pr.heading("req_due", text="Tgl Dibutuhkan")
        self.tree_pr.heading("requester", text="Pemohon")
        self.tree_pr.heading("items_count", text="Jml Item")
        self.tree_pr.heading("approver", text="Disetujui Oleh")
        self.tree_pr.heading("status", text="Status")
        self.tree_pr.heading("notes", text="Catatan Keperluan")

        self.tree_pr.column("no", width=36, anchor="center")
        self.tree_pr.column("req_no", width=140, anchor="w")
        self.tree_pr.column("po_no", width=130, anchor="w")
        self.tree_pr.column("supplier", width=160, anchor="w")
        self.tree_pr.column("req_date", width=105, anchor="center")
        self.tree_pr.column("req_due", width=105, anchor="center")
        self.tree_pr.column("requester", width=115, anchor="w")
        self.tree_pr.column("items_count", width=65, anchor="center")
        self.tree_pr.column("approver", width=115, anchor="w")
        self.tree_pr.column("status", width=95, anchor="center")
        self.tree_pr.column("notes", width=180, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_pr.yview)
        sb_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree_pr.xview)
        self.tree_pr.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(self.tree_pr)
        sb_x.pack(side="bottom", fill="x")
        self.tree_pr.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_pr.bind("<Double-1>", lambda e: self.view_selected_pr_details())
        self.tree_pr.bind("<<TreeviewSelect>>", lambda e: self._update_pr_action_buttons())

    def _on_search_key(self, event=None):
        if hasattr(self, "_search_timer") and self._search_timer:
            self.after_cancel(self._search_timer)
        self._search_timer = safe_after(self, 300, lambda: self.load_data(reset_page=True))

    def _reset_pr_filters(self):
        if hasattr(self, "_search_timer") and self._search_timer:
            self.after_cancel(self._search_timer)
        self.cb_pr_filter.set("ALL")
        self.cb_pr_supp_filter.set("Semua Supplier")
        self.ent_search_pr.delete(0, "end")
        self.load_data()

    def _render_pr(self):
        for row in self.tree_pr.get_children():
            self.tree_pr.delete(row)

        if self.paginator_pr.current_page_size_str == "Semua":
            start_num = 0
        else:
            start_num = (self.paginator_pr.current_page - 1) * self.paginator_pr.page_size

        for idx, r in enumerate(self.pr_list):
            self.tree_pr.insert("", "end", iid=str(r["id"]), values=(
                start_num + idx + 1,
                r["request_no"],
                r.get("po_no") or "-",
                r.get("supplier_name", "-"),
                r["request_date"],
                r["required_date"],
                r["requester_name"],
                f"{r['items_count']} Item",
                r["approver_name"],
                _PR_STATUS_LABELS.get(r["status"], r["status"]),
                r["notes"]
            ), tags=(get_zebra_tag(idx),))
        total_pr = getattr(self, "pr_total_count", len(self.pr_list))
        self.paginator_pr.update_pagination(total_pr)
        set_list_count_text(self.lbl_count_pr, len(self.pr_list), total_pr, "PR")
        self._update_pr_action_buttons()
        sync_tree_empty_state(self.tree_pr, title='Belum ada Purchase Request', subtitle='Buat permintaan pembelian (PR) baru untuk memulai pengadaan.', action_text='Buat PR Baru', on_action=self.open_add_pr_dialog)

    def _is_own_pr(self, req: dict) -> bool:
        """Pemisahan tugas: pemohon PR tidak boleh menyetujui pengajuannya sendiri."""
        cur = getattr(self.main_app, "current_user", None) or {}
        cur_id = cur.get("id")
        req_user_id = req.get("requester_id") if req.get("requester_id") is not None else req.get("created_by_id")
        if cur_id is not None and req_user_id is not None:
            return str(cur_id) == str(req_user_id)
        req_name = str(req.get("requester_name") or "").strip().lower()
        if not req_name:
            return False
        cur_names = {
            str(cur.get("full_name") or "").strip().lower(),
            str(cur.get("username") or "").strip().lower(),
        }
        cur_names.discard("")
        return req_name in cur_names

    def _set_sod_hint(self, text: str = ""):
        if not hasattr(self, "lbl_sod_hint") or not self.lbl_sod_hint.winfo_exists():
            return
        if text:
            self.lbl_sod_hint.configure(text=text)
            if not self.lbl_sod_hint.winfo_ismapped():
                self.lbl_sod_hint.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_4))
        elif self.lbl_sod_hint.winfo_ismapped():
            self.lbl_sod_hint.pack_forget()

    def _update_pr_action_buttons(self):
        sel = self.tree_pr.selection()
        has_sel = bool(sel)
        if hasattr(self, "btn_view") and self.btn_view.winfo_exists():
            self.btn_view.configure(state="normal" if has_sel else "disabled")

        if not hasattr(self, "btn_appr") or not hasattr(self, "btn_rej"):
            return
        if not self.btn_appr.winfo_exists() or not self.btn_rej.winfo_exists():
            return

        if not has_sel:
            self.btn_appr.configure(state="disabled")
            self.btn_rej.configure(state="disabled")
            self._set_sod_hint("")
            return

        try:
            req_id = int(sel[0])
            req = next((r for r in self.pr_list if r["id"] == req_id), None)
        except Exception:
            req = None

        if not req:
            self.btn_appr.configure(state="disabled")
            self.btn_rej.configure(state="disabled")
            self._set_sod_hint("")
            return

        st = req.get("status", "")
        if st == "PENDING":
            if self._is_own_pr(req):
                self.btn_appr.configure(state="disabled")
                self._set_sod_hint("Pemohon tidak dapat menyetujui PR miliknya sendiri (pemisahan tugas).")
            else:
                self.btn_appr.configure(state="normal")
                self._set_sod_hint("")
            self.btn_rej.configure(state="normal")
        else:
            self.btn_appr.configure(state="disabled")
            self.btn_rej.configure(state="disabled")
            self._set_sod_hint("")



    def load_data(self, reset_page=True):
        """Memuat halaman PR dari backend (server-side pagination) + data pendukung dialog"""
        if getattr(self, "is_loading", False):
            return
        self.is_loading = True

        if reset_page:
            self.paginator_pr.current_page = 1
        self.paginator_pr.set_loading(True)

        store_id = client_config.get("store_id", 1)
        flt = self.cb_pr_filter.get()
        raw_status = _PR_STATUS_BY_LABEL.get(flt, flt)
        status_param = None if raw_status in ("ALL", "", None) else raw_status
        supp_flt = self.cb_pr_supp_filter.get()
        supp_id = self._resolve_supplier_id(supp_flt)
        q = self.ent_search_pr.get().strip()
        page = self.paginator_pr.current_page
        eff_limit = None if self.paginator_pr.current_page_size_str == "Semua" else self.paginator_pr.page_size

        def _task():
            if self.suppliers:
                pr_data = api_client.get_purchase_requests(
                    store_id=store_id, status_filter=status_param, supplier_id=supp_id,
                    q=q or None, page=page, limit=eff_limit,
                )
                return pr_data or {}, self.suppliers
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_pr = pool.submit(
                    api_client.get_purchase_requests,
                    store_id=store_id, status_filter=status_param, supplier_id=supp_id,
                    q=q or None, page=page, limit=eff_limit,
                )
                f_supp = pool.submit(api_client.get_suppliers)
                return f_pr.result() or {}, f_supp.result() or []

        def _on_done(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            pr_resp, supp_data = result
            if isinstance(pr_resp, dict):
                self.pr_list = pr_resp.get("items") or []
                self.pr_total_count = pr_resp.get("total_count") or len(self.pr_list)
            elif isinstance(pr_resp, list):
                self.pr_list = pr_resp
                self.pr_total_count = len(self.pr_list)
            else:
                self.pr_list = []
                self.pr_total_count = 0
            self.suppliers = supp_data
            self.products = []

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_pr_supp_filter.configure(values=supp_names)
            if self.cb_pr_supp_filter.get() not in supp_names:
                self.cb_pr_supp_filter.set("Semua Supplier")

            self.paginator_pr.set_loading(False)
            self._render_pr()

        def _on_err(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator_pr.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat data pengajuan pembelian: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_pr_dialog(self):
        import math
        dlg = tk.Toplevel(self)
        setup_modal_window(
            dlg, getattr(self, "main_app", None) or self.winfo_toplevel(),
            width=1140, height=640, title="Buat Pengajuan Permintaan Pembelian (PR)", resizable=True,
        )
        dlg.minsize(800, 480)
        dlg.configure(bg=BG_MODAL_CANVAS)

        # Asynchronously load suppliers if not yet populated
        if not self.suppliers:
            def _fetch_init_supp():
                return api_client.get_suppliers() or []
            def _on_init_supp(supp_list):
                if not dlg.winfo_exists(): return
                self.suppliers = supp_list or []
                cb_pr_supp.set_items(self.suppliers)
            run_in_background(_fetch_init_supp, on_done=_on_init_supp, root=dlg)

        # Defer maximize to after initial layout is rendered
        def _defer_maximize():
            if not dlg.winfo_exists():
                return
            try:
                dlg.wm_state("zoomed")
            except Exception:
                pass
        dlg.after(120, _defer_maximize)

        # 1. BOTTOM ACTION BUTTONS (flat headerless modal per ui-ux-rules)
        bottom_bar = tk.Frame(dlg, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_8)
        bottom_bar.pack(fill="x", side="bottom")

        lbl_loading = tk.Label(
            bottom_bar, text="", font=FONT_LABEL,
            fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS
        )
        lbl_loading.pack(side="left", padx=SP_4)

        btn_submit = create_btn_primary(
            bottom_bar, text="Kirim Pengajuan (PR)", size="sm"
        )
        btn_submit.pack(side="right")

        btn_cancel = create_btn_cancel(
            bottom_bar, text="Batal [Esc]", size="sm", command=dlg.destroy
        )
        btn_cancel.pack(side="right", padx=(SP_0, SP_8))

        # 2. MAIN FORM CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Header fields
        top_row = tk.Frame(card, bg=BG_SURFACE_CARD)
        top_row.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(top_row, text="Target Supplier *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        cb_pr_supp = SearchableSelect(
            top_row,
            items=self.suppliers,
            search_keys=["code", "name"],
            display_fn=lambda s: f"{s['id']} - {s.get('code', '')} {s['name']}".strip() if isinstance(s, dict) and s.get("code") else (f"{s['id']} - {s['name']}" if isinstance(s, dict) else str(s)),
            value_fn=lambda s: s.get("id") if isinstance(s, dict) else s,
            placeholder="(Pilih Supplier / Bebas)",
            debounce_ms=200,
            width=32
        )
        cb_pr_supp.pack(side="left", padx=(SP_4, SP_4))

        lbl_supp_tax_badge = tk.Label(top_row, text="", font=FONT_LABEL, bg=BG_SURFACE_CARD)
        lbl_supp_tax_badge.pack(side="left", padx=(SP_0, SP_16))

        tk.Label(top_row, text="Tgl Dibutuhkan *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        ent_due = tk.Entry(top_row, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightbackground=BORDER_DEFAULT, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=11, justify="center")
        ent_due.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        ent_due.pack(side="left", padx=(SP_4, SP_4), ipady=3)

        btn_due_cal = create_btn_datepicker(
            top_row, size="sm",
            command=lambda: DatePickerModal(dlg, ent_due, ent_due.get(), title="Pilih Tanggal Dibutuhkan")
        )
        btn_due_cal.pack(side="left", padx=(SP_0, SP_8))

        notes_row = tk.Frame(card, bg=BG_SURFACE_CARD)
        notes_row.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(notes_row, text="Catatan Keperluan:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        ent_notes = tk.Entry(notes_row, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightbackground=BORDER_DEFAULT, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_notes.insert(0, "Pengisian stok reguler toko")
        ent_notes.pack(side="left", fill="x", expand=True, padx=(SP_4, SP_0), ipady=3)

        # -------------------------------------------------------------------
        # Bulk Selection State
        # -------------------------------------------------------------------
        bulk_items = []
        checked_states = {}

        def _calc_suggested(prod):
            suggested = int(prod.get("suggested_order_qty", 0) or 0)
            if suggested > 0:
                return suggested
            moq = int(prod.get("min_order_qty", 1) or 1)
            frac = int(prod.get("order_fraction", 1) or 1)
            soh = float(prod.get("total_stock", 0) or 0)
            dyn_min = int(prod.get("dynamic_min_stock", prod.get("min_warehouse_stock", 10)) or 10)
            max_wh = int(prod.get("max_warehouse_stock", 0) or 0)
            max_disp = int(prod.get("max_display_stock", 0) or 0)
            dyn_max = int(prod.get("dynamic_max_stock", (max_wh + max_disp) or prod.get("max_stock", 150)) or 150)
            if soh <= dyn_min:
                diff = max(0, dyn_max - soh)
                if diff > 0:
                    rounded = math.ceil(diff / frac) * frac if frac > 1 else diff
                    return max(moq, rounded)
                return moq
            return 0

        def _load_supplier_products():
            for r in tree_bulk.get_children():
                tree_bulk.delete(r)
            bulk_items.clear()
            checked_states.clear()

            selected_supp_id = cb_pr_supp.get_selected_value()
            if selected_supp_id is None and cb_pr_supp.current() > 0:
                try:
                    selected_supp_id = int(cb_pr_supp.get().split()[0])
                except Exception:
                    pass

            supp_obj = next((s for s in self.suppliers if s["id"] == selected_supp_id), None) if selected_supp_id else None
            is_pkp = bool(supp_obj.get("is_pkp", False)) if supp_obj else False

            if selected_supp_id:
                if is_pkp:
                    lbl_supp_tax_badge.configure(text="[PKP - Kena PPN 12%]", fg=COLOR_GREEN)
                else:
                    lbl_supp_tax_badge.configure(text="[Non-PKP - Bebas PPN (0%)]", fg=TEXT_MUTED)
            else:
                lbl_supp_tax_badge.configure(text="")

            if not selected_supp_id:
                lbl_status.configure(text="Pilih supplier terlebih dahulu untuk melihat produk yang perlu di-order")
                btn_select_all.configure(state="disabled")
                btn_deselect_all.configure(state="disabled")
                _update_qty_editor(None)
                _refresh_bulk_status()
                return

            def _on_supp_prods_loaded(prods):
                if not dlg.winfo_exists():
                    return
                for r in tree_bulk.get_children():
                    tree_bulk.delete(r)
                bulk_items.clear()
                checked_states.clear()

                skipped_safe = 0
                for prod in prods:
                    soh = float(prod.get("total_stock", 0) or 0)
                    max_wh = int(prod.get("max_warehouse_stock", 0) or 0)
                    max_disp = int(prod.get("max_display_stock", 0) or 0)
                    dyn_max = int(prod.get("dynamic_max_stock", (max_wh + max_disp) or prod.get("max_stock", 150)) or 150)
                    if soh >= dyn_max:
                        skipped_safe += 1
                        continue
                    frac = int(prod.get("order_fraction", 1) or 1)
                    moq = int(prod.get("min_order_qty", 1) or 1)
                    unit = prod.get("unit", "PCS")
                    ads = float(prod.get("avg_daily_sales", 0.0) or 0.0)
                    dyn_min = int(prod.get("dynamic_min_stock", prod.get("min_warehouse_stock", 10)) or 10)
                    dyn_max_val = dyn_max
                    suggested = _calc_suggested(prod)
                    pid = prod["id"]
                    bulk_items.append({
                        "product_id": pid,
                        "name": prod["name"],
                        "supplier_id": selected_supp_id,
                        "unit": unit,
                        "ads": ads,
                        "soh": soh,
                        "dyn_min": dyn_min,
                        "dyn_max": dyn_max_val,
                        "fraction": frac,
                        "moq": moq,
                        "buy_price": float(prod.get("buy_price", 0.0) or 0.0),
                        "is_taxable": bool(prod.get("is_taxable", True)),
                        "qty": suggested if suggested > 0 else moq,
                    })
                    checked_states[pid] = True

                for idx, it in enumerate(bulk_items):
                    soh_v = float(it["soh"] or 0)
                    soh_disp = int(soh_v) if soh_v.is_integer() else soh_v
                    tree_bulk.insert("", "end", iid=str(it["product_id"]), values=(
                        "[V]",
                        idx + 1,
                        it["name"],
                        f"{it['ads']:.1f} {it['unit']}/hr",
                        f"{soh_disp} {it['unit']}",
                        f"{it['dyn_min']} - {it['dyn_max']}",
                        f"Klp {it['fraction']} | MOQ {it['moq']}",
                        it["qty"],
                        it["unit"],
                    ), tags=(get_zebra_tag(idx),))

                btn_select_all.configure(state="normal")
                btn_deselect_all.configure(state="normal")
                _refresh_bulk_status()
                _update_qty_editor(None)

                if skipped_safe > 0:
                    lbl_status.configure(text=f"{len(bulk_items)} produk perlu di-order ({skipped_safe} produk stok aman disembunyikan)")
                else:
                    lbl_status.configure(text=f"{len(bulk_items)} produk perlu di-order dari supplier ini")

            cached_prods = [p for p in getattr(self, "products", []) if p.get("supplier_id") == selected_supp_id]
            if cached_prods:
                _on_supp_prods_loaded(cached_prods)
            else:
                lbl_status.configure(text="Memuat rekomendasi order untuk supplier...")
                btn_select_all.configure(state="disabled")
                btn_deselect_all.configure(state="disabled")

                def _fetch_supp_prods():
                    st_id = client_config.get("store_id", 1)
                    res = api_client.get_products(
                        store_id=st_id, supplier_id=selected_supp_id, limit=None, include_forecasting=True
                    )
                    if isinstance(res, dict):
                        return res.get("items") or []
                    elif isinstance(res, list):
                        return res
                    return []

                def _on_supp_prods_err(err):
                    if dlg.winfo_exists():
                        lbl_status.configure(text=f"Gagal memuat produk: {err}")

                with non_blocking_busy():
                    run_in_background(_fetch_supp_prods, on_done=_on_supp_prods_loaded, on_error=_on_supp_prods_err, root=dlg)

        def _toggle_check(pid):
            if pid in checked_states:
                checked_states[pid] = not checked_states[pid]
                _refresh_bulk_row(pid)
                _refresh_bulk_status()

        def _refresh_bulk_row(pid):
            try:
                vals = list(tree_bulk.item(str(pid), "values"))
                vals[0] = "[V]" if checked_states.get(pid, False) else "[ ]"
                tree_bulk.item(str(pid), values=vals)
            except Exception:
                pass

        def _refresh_bulk_status():
            total = len(bulk_items)
            checked_count = sum(1 for v in checked_states.values() if v)
            lbl_checked.configure(text=f"Dipilih: {checked_count}/{total} item")

            selected_supp_id = cb_pr_supp.get_selected_value()
            if selected_supp_id is None and cb_pr_supp.current() > 0:
                try:
                    selected_supp_id = int(cb_pr_supp.get().split()[0])
                except Exception:
                    pass
            supp_obj = next((s for s in self.suppliers if s["id"] == selected_supp_id), None) if selected_supp_id else None
            is_pkp = bool(supp_obj.get("is_pkp", False)) if supp_obj else False

            tot_sub = 0.0
            tot_dpp = 0.0
            tot_tax = 0.0
            for it in bulk_items:
                if checked_states.get(it["product_id"], False):
                    b_p = it.get("buy_price", 0.0)
                    l_sub = it["qty"] * b_p
                    tot_sub += l_sub
                    if is_pkp and it.get("is_taxable", True):
                        tot_dpp += l_sub
                        tot_tax += round(l_sub * 0.12, 2)

            eff_tax = round(tot_tax, 2) if is_pkp else 0.0
            grand = tot_sub + eff_tax

            if 'lbl_sum_subtotal' in locals() and lbl_sum_subtotal.winfo_exists():
                lbl_sum_subtotal.configure(text=f"Subtotal: {format_rupiah(tot_sub)}")
                lbl_sum_dpp.configure(text=f"DPP (BKP): {format_rupiah(tot_dpp)}")
                lbl_sum_tax.configure(text=f"PPN Masukan (12%): {format_rupiah(eff_tax)}")
                lbl_sum_grand.configure(text=f"Total Estimasi PR: {format_rupiah(grand)}")

        def _on_tree_click(e):
            region = tree_bulk.identify("region", e.x, e.y)
            if region != "cell":
                return
            col = tree_bulk.identify_column(e.x)
            item_id = tree_bulk.identify_row(e.y)
            if not item_id:
                return
            if col == "#1":
                pid = int(item_id)
                _toggle_check(pid)
            else:
                pid = int(item_id)
                _update_qty_editor(pid)

        def _select_all():
            for pid in checked_states:
                checked_states[pid] = True
                _refresh_bulk_row(pid)
            _refresh_bulk_status()

        def _deselect_all():
            for pid in checked_states:
                checked_states[pid] = False
                _refresh_bulk_row(pid)
            _refresh_bulk_status()

        def _uncheck_checked():
            for it in bulk_items:
                pid = it["product_id"]
                if checked_states.get(pid):
                    checked_states[pid] = False
                    _refresh_bulk_row(pid)
            _refresh_bulk_status()

        # Toolbar row
        toolbar = tk.Frame(card, bg=BG_SUCCESS, padx=SP_8, pady=SP_4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        toolbar.pack(fill="x", pady=(SP_0, SP_4))

        btn_select_all = create_btn_primary(
            toolbar, text="Pilih Semua", size="sm", command=_select_all
        )
        btn_select_all.pack(side="left", padx=(SP_0, SP_4))

        btn_deselect_all = create_btn_secondary(
            toolbar, text="Batalkan Semua", size="sm", command=_deselect_all
        )
        btn_deselect_all.pack(side="left", padx=(SP_0, SP_12))

        btn_uncheck = create_btn_outline(
            toolbar, text="Hapus Centang", size="sm", command=_uncheck_checked
        )
        btn_uncheck.pack(side="left", padx=(SP_0, SP_12))

        lbl_checked = tk.Label(
            toolbar, text="Dipilih: 0/0 item",
            font=FONT_EMPHASIS, fg=COLOR_SUCCESS, bg=BG_SUCCESS
        )
        lbl_checked.pack(side="left", padx=(SP_12, SP_0))

        lbl_status = tk.Label(
            toolbar, text="Pilih supplier terlebih dahulu",
            font=FONT_MICRO, fg=TEXT_SUCCESS, bg=BG_SUCCESS
        )
        lbl_status.pack(side="right")

        # Bulk items table
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True, pady=(SP_4, SP_4))

        cols = ("check", "no", "name", "ads", "soh", "buffer", "fraction", "qty", "unit")
        tree_bulk = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=6)
        tree_bulk.heading("check", text="Pilih")
        tree_bulk.heading("no", text="No.")
        tree_bulk.heading("name", text="Nama Produk")
        tree_bulk.heading("ads", text="Laju Sales (ADS)")
        tree_bulk.heading("soh", text="Stok SOH")
        tree_bulk.heading("buffer", text="ROP (Min) - Max")
        tree_bulk.heading("fraction", text="Kelipatan / MOQ")
        tree_bulk.heading("qty", text="Qty Order")
        tree_bulk.heading("unit", text="Satuan")

        tree_bulk.column("check", width=36, minwidth=36, anchor="center")
        tree_bulk.column("no", width=40, minwidth=40, anchor="center")
        tree_bulk.column("name", width=260, minwidth=180, anchor="w")
        tree_bulk.column("ads", width=120, minwidth=100, anchor="center")
        tree_bulk.column("soh", width=100, minwidth=80, anchor="center")
        tree_bulk.column("buffer", width=110, minwidth=90, anchor="center")
        tree_bulk.column("fraction", width=130, minwidth=100, anchor="center")
        tree_bulk.column("qty", width=80, minwidth=60, anchor="e")
        tree_bulk.column("unit", width=60, minwidth=50, anchor="center")

        sb_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_bulk.yview)
        sb_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_bulk.xview)
        tree_bulk.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(tree_bulk)
        sb_x.pack(side="bottom", fill="x")
        sb_y.pack(side="right", fill="y")
        tree_bulk.pack(side="left", fill="both", expand=True)

        tree_bulk.bind("<ButtonRelease-1>", _on_tree_click)

        # Tax & Total Summary Bar
        tax_summary_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        tax_summary_frame.pack(fill="x", pady=(SP_4, SP_4))

        lbl_sum_subtotal = tk.Label(tax_summary_frame, text="Subtotal: Rp 0", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        lbl_sum_subtotal.pack(side="left", padx=(SP_0, SP_12))

        lbl_sum_dpp = tk.Label(tax_summary_frame, text="DPP (BKP): Rp 0", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        lbl_sum_dpp.pack(side="left", padx=(SP_0, SP_12))

        lbl_sum_tax = tk.Label(tax_summary_frame, text="PPN Masukan (12%): Rp 0", font=FONT_MICRO, fg=COLOR_YELLOW, bg=BG_INPUT_MUTED)
        lbl_sum_tax.pack(side="left", padx=(SP_0, SP_12))

        lbl_sum_grand = tk.Label(tax_summary_frame, text="Total Estimasi PR: Rp 0", font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_INPUT_MUTED)
        lbl_sum_grand.pack(side="right", padx=(SP_0, SP_4))

        # Qty editor row
        editor_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_8, pady=SP_4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        editor_frame.pack(fill="x", pady=(SP_4, SP_4))

        lbl_edit_name = tk.Label(
            editor_frame, text="Klik baris untuk edit qty:",
            font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED
        )
        lbl_edit_name.pack(side="left", padx=(SP_0, SP_4))

        lbl_selected_name = tk.Label(
            editor_frame, text="-",
            font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, width=30, anchor="w"
        )
        lbl_selected_name.pack(side="left", padx=(SP_0, SP_8))

        tk.Label(editor_frame, text="Qty:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_4, SP_4))
        ent_edit_qty = tk.Entry(
            editor_frame, font=FONT_EMPHASIS, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightbackground=BORDER_DEFAULT, highlightthickness=1, highlightcolor=BORDER_FOCUS,
            width=8, justify="center"
        )
        ent_edit_qty.insert(0, "0")
        ent_edit_qty.pack(side="left", padx=(SP_0, SP_4), ipady=2)

        lbl_edit_unit = tk.Label(editor_frame, text="PCS", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        lbl_edit_unit.pack(side="left", padx=(SP_0, SP_8))

        _selected_edit_pid = [None]

        def _update_qty_editor(pid):
            _selected_edit_pid[0] = pid
            if pid is None:
                lbl_selected_name.configure(text="-")
                ent_edit_qty.delete(0, "end")
                ent_edit_qty.insert(0, "0")
                ent_edit_qty.configure(state="disabled")
                btn_apply_qty.configure(state="disabled")
                lbl_edit_unit.configure(text="PCS")
                return
            item = next((it for it in bulk_items if it["product_id"] == pid), None)
            if not item:
                return
            lbl_selected_name.configure(text=item["name"])
            ent_edit_qty.configure(state="normal")
            ent_edit_qty.delete(0, "end")
            ent_edit_qty.insert(0, str(item["qty"]))
            lbl_edit_unit.configure(text=item["unit"])
            btn_apply_qty.configure(state="normal")

        def _apply_qty():
            pid = _selected_edit_pid[0]
            if pid is None:
                return
            item = next((it for it in bulk_items if it["product_id"] == pid), None)
            if not item:
                return
            try:
                q = float(ent_edit_qty.get().strip().replace(",", "."))
                if q <= 0:
                    raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty harus angka numerik > 0!", parent=dlg)
                return

            frac = item["fraction"]
            moq = item["moq"]
            unit = item["unit"]

            if q < moq:
                messagebox.showwarning(
                    "MOQ",
                    f"Qty ({q} {unit}) kurang dari MOQ ({moq} {unit})!",
                    parent=dlg
                )
                return

            if frac > 1 and (q % frac != 0):
                rounded_q = math.ceil(q / frac) * frac
                msg = (
                    f"Kelipatan order {frac} {unit}.\n"
                    f"Qty {q} {unit} bukan kelipatan {frac}.\n"
                    f"Bulatkan ke {rounded_q} {unit}?"
                )
                if messagebox.askyesno("Konfirmasi Kelipatan", msg, parent=dlg):
                    q = rounded_q
                    ent_edit_qty.delete(0, "end")
                    ent_edit_qty.insert(0, str(q))
                else:
                    return

            item["qty"] = q
            try:
                vals = list(tree_bulk.item(str(pid), "values"))
                vals[7] = str(q)
                tree_bulk.item(str(pid), values=vals)
            except Exception:
                pass
            _refresh_bulk_status()

        btn_apply_qty = create_btn_primary(
            editor_frame, text="Update Qty", size="sm", command=_apply_qty
        )
        btn_apply_qty.pack(side="left", padx=(SP_8, SP_0))
        btn_apply_qty.configure(state="disabled")

        def _apply_qty_enter(e):
            _apply_qty()
        ent_edit_qty.bind("<Return>", _apply_qty_enter)
        ent_edit_qty.configure(state="disabled")

        # Listen to supplier change
        def _on_target_supplier_change(e=None):
            _load_supplier_products()

        cb_pr_supp.bind("<<ComboboxSelected>>", _on_target_supplier_change)

        # Submit handler
        def _submit():
            selected = [it for it in bulk_items if checked_states.get(it["product_id"], False)]
            if not selected:
                messagebox.showwarning("Peringatan", "Tidak ada item yang dipilih! Centang produk yang ingin diajukan.", parent=dlg)
                return

            supp_id = cb_pr_supp.get_selected_value()
            if supp_id is None and cb_pr_supp.current() > 0:
                try:
                    supp_id = int(cb_pr_supp.get().split()[0])
                except Exception:
                    pass

            supp_obj = next((s for s in self.suppliers if s["id"] == supp_id), None) if supp_id else None
            is_pkp = bool(supp_obj.get("is_pkp", False)) if supp_obj else False

            due_d = ent_due.get().strip()
            notes = ent_notes.get().strip()

            if due_d:
                try:
                    d_val = datetime.strptime(due_d, "%Y-%m-%d").date()
                    if d_val < get_today_wib():
                        messagebox.showwarning("Tanggal Tidak Valid", "Tanggal dibutuhkan tidak boleh di masa lalu!", parent=dlg)
                        return
                except ValueError:
                    pass

            payload = {
                "idempotency_key": uuid.uuid4().hex,
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "tax_percent": 12.0 if is_pkp else 0.0,
                "required_date": due_d,
                "notes": notes,
                "items": [
                    {
                        "product_id": it["product_id"],
                        "requested_qty": it["qty"],
                        "buy_price": it.get("buy_price", 0.0),
                        "notes": f"SOH: {it.get('soh', 0)} {it.get('unit', 'PCS')}"
                    }
                    for it in selected
                ]
            }

            if dlg.winfo_exists() and lbl_loading.winfo_exists():
                lbl_loading.configure(text=f"Mengirim PR ({len(selected)} item)...")
            if dlg.winfo_exists() and btn_submit.winfo_exists():
                btn_submit.configure(state="disabled", text="Memproses...")

            def _task():
                return api_client.create_purchase_request(payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                if self.winfo_exists():
                    self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                if lbl_loading.winfo_exists():
                    lbl_loading.configure(text="")
                if btn_submit.winfo_exists():
                    btn_submit.configure(state="normal", text="Kirim Pengajuan (PR)")
                show_error("Gagal Mengirim Pengajuan", err, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_submit.configure(command=_submit)

    def approve_selected_pr(self):
        if hasattr(self.main_app, "has_permission") and not self.main_app.has_permission(["purchase_request_approval"]):
            messagebox.showwarning("Akses Ditolak", "Anda tidak memiliki hak akses persetujuan PR ('purchase_request_approval').", parent=self)
            return

        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin disetujui!", parent=self)
            return
        req_id = int(sel[0])
        req = next((r for r in self.pr_list if r["id"] == req_id), None)
        if not req: return

        st = req.get("status", "")
        if st == "APPROVED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus APPROVED (Disetujui)!", parent=self)
            return
        if st == "REJECTED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus REJECTED (Ditolak), sehingga tidak dapat disetujui!", parent=self)
            return
        if st == "CONVERTED_TO_PO":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah diterbitkan menjadi PO resmi, status tidak dapat diubah!", parent=self)
            return
        if st != "PENDING":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' berstatus '{_PR_STATUS_LABELS.get(st, st)}' dan tidak dapat diproses!", parent=self)
            return
        if self._is_own_pr(req):
            messagebox.showwarning(
                "Pemisahan Tugas",
                f"Pengajuan '{req['request_no']}' dibuat oleh akun Anda sendiri.\n"
                "Persetujuan PR harus dilakukan oleh atasan/pengguna lain.",
                parent=self,
            )
            return

        if messagebox.askyesno("Konfirmasi Approval", f"Setujui Pengajuan Permintaan Pembelian '{req['request_no']}'?\nSetelah disetujui, PR ini siap diterbitkan menjadi PO Supplier.", parent=self):
            def _task():
                return api_client.approve_purchase_request(req_id, status="APPROVED")

            def _on_done(res):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()

            def _on_err(err):
                if self.winfo_exists():
                    show_error("Gagal Menyetujui PR", err, parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def reject_selected_pr(self):
        if hasattr(self.main_app, "has_permission") and not self.main_app.has_permission(["purchase_request_approval"]):
            messagebox.showwarning("Akses Ditolak", "Anda tidak memiliki hak akses persetujuan PR ('purchase_request_approval').", parent=self)
            return

        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin ditolak!", parent=self)
            return
        req_id = int(sel[0])
        req = next((r for r in self.pr_list if r["id"] == req_id), None)
        if not req: return

        st = req.get("status", "")
        if st == "APPROVED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus APPROVED (Disetujui), sehingga tidak dapat ditolak!", parent=self)
            return
        if st == "REJECTED":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah berstatus REJECTED (Ditolak)!", parent=self)
            return
        if st == "CONVERTED_TO_PO":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' sudah diterbitkan menjadi PO resmi, tidak dapat ditolak!", parent=self)
            return
        if st != "PENDING":
            messagebox.showwarning("Perhatian", f"Pengajuan '{req['request_no']}' berstatus '{_PR_STATUS_LABELS.get(st, st)}' dan tidak dapat diproses!", parent=self)
            return
        if self._is_own_pr(req):
            messagebox.showwarning(
                "Pemisahan Tugas",
                f"Pengajuan '{req['request_no']}' dibuat oleh akun Anda sendiri.\n"
                "Persetujuan PR harus dilakukan oleh atasan/pengguna lain.",
                parent=self,
            )
            return

        if messagebox.askyesno("Konfirmasi Tolak PR", f"Yakin ingin menolak Pengajuan '{req['request_no']}'?\nPengajuan yang ditolak tidak dapat disetujui kembali.", parent=self):
            def _task():
                return api_client.approve_purchase_request(req_id, status="REJECTED")

            def _on_done(res):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_data()

            def _on_err(err):
                if self.winfo_exists():
                    show_error("Gagal Menolak PR", err, parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def view_selected_pr_details(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin dilihat detailnya!", parent=self)
            return
        req = next((r for r in self.pr_list if r["id"] == int(sel[0])), None)
        if not req: return

        items = req.get("items", [])
        total_items_count = len(items)
        total_qty = 0
        total_amount = 0.0

        processed_items = []
        for it in items:
            p_id = it.get("product_id")
            p_name = it.get("product_name", "-")
            bcode = it.get("barcode", "-")
            raw_q = float(it.get("requested_qty", 0) or 0)
            q = int(raw_q) if raw_q == int(raw_q) else raw_q
            unit = it.get("unit", "PCS")

            # Lookup buy_price
            buy_price = float(it.get("buy_price", 0.0) or 0.0)
            if buy_price <= 0 and hasattr(self, "products"):
                prod_obj = next((p for p in self.products if p.get("id") == p_id), None)
                if prod_obj:
                    buy_price = float(prod_obj.get("buy_price", 0.0) or 0.0)

            subtotal = round(float(raw_q) * buy_price, 2)
            total_qty += q
            total_amount += subtotal

            processed_items.append({
                "name": p_name,
                "barcode": bcode,
                "qty": q,
                "unit": unit,
                "buy_price": buy_price,
                "subtotal": subtotal
            })

        # Breakdown summary per satuan
        unit_counts = {}
        for it in processed_items:
            u = it["unit"]
            unit_counts[u] = unit_counts.get(u, 0) + it["qty"]
        unit_summary_str = ", ".join([f"{int(qty) if qty == int(qty) else qty} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty} Unit"

        # Width calculation for columns
        line_w = 94
        sep_double = "=" * line_w
        sep_single = "-" * line_w

        is_pkp = bool(req.get("supplier_is_pkp", False))
        subtotal_val = float(req.get("subtotal", total_amount) or total_amount)
        dpp_val = float(req.get("dpp", 0.0) or 0.0)
        tax_val = float(req.get("tax_amount", 0.0) or 0.0)
        grand_val = float(req.get("grand_total", total_amount + tax_val) or (total_amount + tax_val))

        txt = sep_double + "\n"
        txt += "RINCIAN FORMULIR PENGAJUAN PEMBELIAN (PURCHASE REQUEST)".center(line_w) + "\n"
        txt += sep_double + "\n"
        txt += f"Nomor Dokumen PR : {req['request_no']}\n"
        if req.get("po_no") and req.get("po_no") != "-":
            txt += f"Nomor Hasil PO   : {req['po_no']}\n"
        txt += f"Target Supplier  : {req.get('supplier_name', '-')}\n"
        txt += f"Status Supplier  : {'[PKP - Kena PPN 12%]' if is_pkp else '[Non-PKP - Bebas PPN (0%)]'}\n"
        txt += f"Tgl Pengajuan    : {req['request_date']}\n"
        txt += f"Tgl Dibutuhkan   : {req['required_date']}\n"
        txt += f"Pemohon (Staff)  : {req['requester_name']}\n"
        txt += f"Disetujui Oleh   : {req['approver_name'] or '-'}\n"
        txt += f"Status Dokumen   : {req['status']}\n"
        txt += f"Catatan Keperluan: {req['notes'] or '-'}\n"
        txt += sep_single + "\n"

        # REKAPAN ATAS SESUAI PERMINTAAN USER:
        txt += ">>> REKAPAN ESTIMASI PENGADAAN (TOTAL ITEM, QTY & NILAI RUPIAH):\n"
        txt += f"  • Total Macam Item : {total_items_count} Produk\n"
        txt += f"  • Total Kuantitas  : {int(total_qty) if total_qty == int(total_qty) else total_qty} ({unit_summary_str})\n"
        txt += f"  • Subtotal Nilai   : {format_rupiah(subtotal_val)}\n"
        txt += f"  • DPP (Barang BKP) : {format_rupiah(dpp_val)}\n"
        txt += f"  • PPN Masukan (12%): {format_rupiah(tax_val)}\n"
        txt += f"  • Total Estimasi PR: {format_rupiah(grand_val)}\n"
        txt += sep_single + "\n"

        # TABEL ITEM DENGAN HARGA BELI DAN TOTAL NILAI RUPIAH
        txt += f"{'NO.':<4} {'PRODUK / ITEM':<28} {'BARCODE':<15} {'QTY':<12} {'HARGA BELI':>14} {'TOTAL NILAI (RP)':>16}\n"
        txt += sep_single + "\n"

        for idx, it in enumerate(processed_items):
            p_name_trunc = it["name"][:27]
            qty_str = f"{it['qty']} {it['unit']}"
            price_str = format_rupiah(it["buy_price"])
            subtotal_str = format_rupiah(it["subtotal"])
            txt += f"{idx + 1:<4} {p_name_trunc:<28} {it['barcode']:<15} {qty_str:<12} {price_str:>14} {subtotal_str:>16}\n"

        txt += sep_single + "\n"
        txt += f"{'SUBTOTAL ESTIMASI BELI':<61} {format_rupiah(subtotal_val):>32}\n"
        txt += f"{'DPP (BARANG KENA PAJAK)':<61} {format_rupiah(dpp_val):>32}\n"
        txt += f"{'ESTIMASI PPN MASUKAN':<61} {format_rupiah(tax_val):>32}\n"
        txt += f"{'GRAND TOTAL ESTIMASI PENGADAAN (PR)':<61} {format_rupiah(grand_val):>32}\n"
        txt += sep_double + "\n"
        txt += f"Estimasi nilai dihitung dari acuan Harga Beli master item pada sistem.\n"

        ReceiptDialog(self, f"Detail PR {req['request_no']}", txt, width=820, height=720, open_drawer=False)


# Aliases
PurchaseRequestView = ProcurementPRView
