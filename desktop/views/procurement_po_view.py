import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date, timedelta
from desktop.locale_id import get_today_wib
import math
from concurrent.futures import ThreadPoolExecutor

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_MODAL_CANVAS,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW,
    COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE, COLOR_PURPLE_HOVER, COLOR_YELLOW_HOVER,
    BG_INFO, BG_INFO_CONTAINER, TEXT_INFO, COLOR_SKY, TEXT_SKY_ACCENT, TEXT_TEAL_LIGHT,
    BG_SUCCESS, TEXT_SUCCESS, BG_WARNING, BG_ERROR,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    FONT_NAME, format_rupiah, center_window, attach_focus_lifecycle,
    setup_treeview_zebra_striping, get_zebra_tag, scale_dpi
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline,
    create_btn_save, create_btn_cancel
)


class ProcurementPOView(tk.Frame):
    """View Manajemen Purchase Order (PO) Supplier dengan Filter, Pagination, & Quick Actions."""
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.pr_list = []
        self.po_list = []
        self.po_total_count = 0
        self.is_loading = False

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Header Title Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", pady=(SP_0, SP_10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        tk.Label(
            head_row,
            text="PURCHASE ORDER SUPPLIER RESMI (PO)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(side="left")

        btn_refresh = create_btn_secondary(
            head_row, text="Refresh Data", command=self.load_data
        )
        btn_refresh.pack(side="right")

        # 2. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        f = main_card
        # Toolbar (2 Baris Kompak agar seluruh tombol aksi muat di layar 1366x768)
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        # Row 1: Tombol Aksi CRUD PO
        tb_r1 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r1.pack(fill="x", pady=(0, 4))

        btn_add = create_btn_success(
            tb_r1, text="+ Terbitkan PO Resmi", command=self.open_add_po_dialog, size="sm"
        )
        btn_add.pack(side="left", padx=(0, SP_4))

        self.btn_view = create_btn_primary(
            tb_r1, text="Detail PO", command=self.view_selected_po_details, size="sm"
        )
        self.btn_view.pack(side="left", padx=SP_4)
        self.btn_view.configure(state="disabled")

        self.btn_print = create_btn_secondary(
            tb_r1, text="Cetak PO", command=self.print_selected_po, size="sm"
        )
        self.btn_print.pack(side="left", padx=SP_4)
        self.btn_print.configure(state="disabled")

        self.btn_create_bpb = create_btn_success(
            tb_r1, text="+ Terima Barang (BPB)", command=self.open_bpb_for_selected_po, size="sm"
        )
        self.btn_create_bpb.pack(side="left", padx=SP_4)
        self.btn_create_bpb.configure(state="disabled")

        # Row 2: Filter Pencarian & Status
        tb_r2 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r2.pack(fill="x")

        tk.Label(tb_r2, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        po_statuses = [
            "ALL",
            "NOT_FINISHED (Perlu Diterima)",
            "ORDERED (Belum Diterima)",
            "PARTIAL_RECEIVED (Diterima Sebagian)",
            "RECEIVED (Selesai Diterima)",
            "CANCELLED (Dibatalkan)"
        ]
        self.cb_po_filter = ttk.Combobox(tb_r2, values=po_statuses, state="readonly", width=22)
        self.cb_po_filter.current(0)
        self.cb_po_filter.pack(side="left", padx=(SP_0, SP_8), ipady=SP_2)
        self.cb_po_filter.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        tk.Label(tb_r2, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_po_supp_filter = ttk.Combobox(tb_r2, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_po_supp_filter.current(0)
        self.cb_po_supp_filter.pack(side="left", padx=(SP_0, SP_8), ipady=SP_2)
        self.cb_po_supp_filter.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        tk.Label(tb_r2, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_search_po = ctk.CTkEntry(
            tb_r2, placeholder_text="No. PO / Ref PR / Ref BPB / Supplier...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=170
        )
        self.ent_search_po.pack(side="left", padx=(SP_0, SP_8))
        self.ent_search_po.bind("<KeyRelease>", lambda e: self.load_data(reset_page=True))
        attach_focus_lifecycle(self.ent_search_po)

        btn_reset_po = create_btn_outline(tb_r2, text="↺ Reset", command=self._reset_po_filters, size="sm")
        btn_reset_po.pack(side="left", padx=(SP_0, SP_10))

        # Pagination Bar (Dipack pertama di bottom card)
        self.paginator_po = TablePaginator(f, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_po.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_6))

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=SP_12, pady=SP_4)

        cols = (
            "no", "po_no", "pr_no", "supplier", "order_date", "total",
            "qty_summary", "status", "receipt_status", "bpb_no",
            "term", "due_date", "created_by"
        )
        self.tree_po = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_po.heading("no", text="No.")
        self.tree_po.heading("po_no", text="Nomor PO")
        self.tree_po.heading("pr_no", text="Ref. PR")
        self.tree_po.heading("supplier", text="Supplier")
        self.tree_po.heading("order_date", text="Tgl Order")
        self.tree_po.heading("total", text="Total Nilai PO")
        self.tree_po.heading("qty_summary", text="Qty (Pesan/Masuk/Sisa)")
        self.tree_po.heading("status", text="Status PO")
        self.tree_po.heading("receipt_status", text="Status Penerimaan")
        self.tree_po.heading("bpb_no", text="Ref. BPB")
        self.tree_po.heading("term", text="Term")
        self.tree_po.heading("due_date", text="Jatuh Tempo")
        self.tree_po.heading("created_by", text="Dibuat Oleh")

        self.tree_po.column("no", width=36, anchor="center")
        self.tree_po.column("po_no", width=140, anchor="w")
        self.tree_po.column("pr_no", width=120, anchor="w")
        self.tree_po.column("supplier", width=150, anchor="w")
        self.tree_po.column("order_date", width=95, anchor="center")
        self.tree_po.column("total", width=115, anchor="e")
        self.tree_po.column("qty_summary", width=135, anchor="center")
        self.tree_po.column("status", width=95, anchor="center")
        self.tree_po.column("receipt_status", width=130, anchor="center")
        self.tree_po.column("bpb_no", width=140, anchor="w")
        self.tree_po.column("term", width=65, anchor="center")
        self.tree_po.column("due_date", width=95, anchor="center")
        self.tree_po.column("created_by", width=110, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_po.yview)
        sb_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree_po.xview)
        self.tree_po.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(self.tree_po)
        self.tree_po.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_po.bind("<Double-1>", lambda e: self.view_selected_po_details())
        self.tree_po.bind("<<TreeviewSelect>>", lambda e: self._update_po_action_buttons())

    def _update_po_action_buttons(self):
        has_sel = bool(self.tree_po.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_view") and self.btn_view.winfo_exists():
            self.btn_view.configure(state=st)
        if hasattr(self, "btn_print") and self.btn_print.winfo_exists():
            self.btn_print.configure(state=st)

        can_bpb = False
        if has_sel:
            sel_id = self.tree_po.selection()[0]
            po = next((p for p in self.po_list if str(p.get("id")) == str(sel_id)), None)
            if po and (po.get("status") in ("ORDERED", "PARTIAL_RECEIVED") or po.get("can_bpb")):
                can_bpb = True
        if hasattr(self, "btn_create_bpb") and self.btn_create_bpb.winfo_exists():
            self.btn_create_bpb.configure(state="normal" if can_bpb else "disabled")

    def open_bpb_for_selected_po(self, po=None):
        """Buka proses Penerimaan Barang (BPB) untuk PO terpilih, baik via switch tab atau instansiasi view"""
        if not po:
            sel = self.tree_po.selection()
            if not sel:
                messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin diproses penerimaan barangnya (BPB)!", parent=self)
                return
            po = next((p for p in self.po_list if str(p.get("id")) == str(sel[0])), None)
            if not po:
                return

        if po.get("status") not in ("ORDERED", "PARTIAL_RECEIVED") and not po.get("can_bpb"):
            messagebox.showinfo(
                "Status PO",
                f"Purchase Order {po.get('po_no', '-')} berstatus '{po.get('status', '-')}' dan sudah tidak dapat diproses penerimaan barangnya.",
                parent=self
            )
            return

        po_id = po.get("id")
        if hasattr(self, "main_app") and hasattr(self.main_app, "switch_to_tab"):
            self.main_app.switch_to_tab("procurement_gr")
            gr_view = getattr(self.main_app, "views", {}).get("procurement_gr")
            if gr_view and hasattr(gr_view, "open_add_gr_dialog"):
                self.after(100, lambda: gr_view.open_add_gr_dialog(preferred_po_id=po_id))
        else:
            from desktop.views.procurement_gr_view import ProcurementGRView
            gr_view = ProcurementGRView(self, getattr(self, "main_app", None))
            gr_view.open_add_gr_dialog(preferred_po_id=po_id)

    def _reset_po_filters(self):
        self.cb_po_filter.current(0)
        self.cb_po_supp_filter.set("Semua Supplier")
        self.ent_search_po.delete(0, "end")
        self.load_data()

    def _render_po(self):
        for row in self.tree_po.get_children():
            self.tree_po.delete(row)

        if self.paginator_po.current_page_size_str == "Semua":
            start_num = 0
        else:
            start_num = (self.paginator_po.current_page - 1) * self.paginator_po.page_size

        for idx, p in enumerate(self.po_list):
            items = p.get("items", []) or []
            tot_q = p.get("total_qty")
            rec_q = p.get("total_received_qty")
            rem_q = p.get("total_remaining_qty")
            if tot_q is None:
                tot_q = sum(int(it.get("ordered_qty", 0) or 0) for it in items)
            if rec_q is None:
                rec_q = sum(int(it.get("received_qty", 0) or 0) for it in items)
            if rem_q is None:
                rem_q = max(0, tot_q - rec_q)

            qty_summary_str = f"{tot_q} / {rec_q} / {rem_q}"

            rec_stat = p.get("receipt_status")
            if not rec_stat:
                st = str(p.get("status", "")).upper()
                if st == "RECEIVED":
                    rec_stat = "Selesai Diterima"
                elif st == "PARTIAL_RECEIVED" or (rec_q > 0 and rem_q > 0):
                    rec_stat = "Diterima Sebagian"
                elif st == "ORDERED":
                    rec_stat = "Belum Diterima"
                elif st == "CANCELLED":
                    rec_stat = "Dibatalkan"
                else:
                    rec_stat = st or "-"
            else:
                if rec_stat == "RECEIVED":
                    rec_stat = "Selesai Diterima"
                elif rec_stat == "PARTIAL":
                    rec_stat = "Diterima Sebagian"
                elif rec_stat == "PENDING":
                    rec_stat = "Belum Diterima"

            bpb_str = p.get("bpb_no") or "-"
            if bpb_str == "-" and p.get("bpb_list"):
                bpb_str = ", ".join(p.get("bpb_list"))

            self.tree_po.insert("", "end", iid=str(p["id"]), values=(
                start_num + idx + 1,
                p["po_no"],
                p.get("pr_no") or p.get("request_no") or "-",
                p.get("supplier_name", "-"),
                p["order_date"],
                format_rupiah(p["grand_total"]),
                qty_summary_str,
                p["status"],
                rec_stat,
                bpb_str,
                p.get("payment_term", p.get("payment_terms", "TEMPO")),
                p.get("payment_due_date", p.get("due_date", "-")),
                p.get("created_by_name", p.get("created_by", "Admin"))
            ), tags=(get_zebra_tag(idx),))

        self.paginator_po.update_pagination(getattr(self, "po_total_count", len(self.po_list)))
        self._update_po_action_buttons()

    def _resolve_supplier_id(self, supplier_label):
        """Ubah label combobox supplier menjadi ID numerik (None bila 'Semua Supplier')."""
        if not supplier_label or supplier_label == "Semua Supplier":
            return None
        head = str(supplier_label).split("-", 1)[0].strip()
        if head.isdigit():
            return int(head)
        return next((s["id"] for s in self.suppliers if s.get("name") == supplier_label), None)

    def load_data(self, reset_page=True):
        """Memuat halaman PO dari backend (server-side pagination) + data pendukung dialog"""
        if getattr(self, "is_loading", False):
            return
        self.is_loading = True

        if reset_page:
            self.paginator_po.current_page = 1
        self.paginator_po.set_loading(True)

        store_id = client_config.get("store_id", 1)
        flt = self.cb_po_filter.get()
        flt_key = flt.split()[0] if flt else "ALL"
        supp_flt = self.cb_po_supp_filter.get()
        q = self.ent_search_po.get().strip()
        page = self.paginator_po.current_page
        eff_limit = None if self.paginator_po.current_page_size_str == "Semua" else self.paginator_po.page_size
        supp_id = self._resolve_supplier_id(supp_flt)
        status_param = flt_key if flt_key and flt_key != "ALL" else None

        def _task():
            # Data utama + master supplier diambil paralel; get_suppliers() di-cache (TTL 60s).
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_po = pool.submit(
                    api_client.get_purchase_orders,
                    store_id=store_id, supplier_id=supp_id, status_filter=status_param,
                    q=q or None, page=page, limit=eff_limit,
                )
                f_supp = pool.submit(api_client.get_suppliers)
                return f_po.result() or {}, f_supp.result() or []

        def _on_done(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            po_resp, supp_data = result
            if isinstance(po_resp, dict):
                self.po_list = po_resp.get("items") or []
                self.po_total_count = po_resp.get("total_count") or len(self.po_list)
            elif isinstance(po_resp, list):
                self.po_list = po_resp
                self.po_total_count = len(self.po_list)
            else:
                self.po_list = []
                self.po_total_count = 0
            self.suppliers = supp_data
            self.products = []

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_po_supp_filter.configure(values=supp_names)
            if self.cb_po_supp_filter.get() not in supp_names:
                self.cb_po_supp_filter.set("Semua Supplier")

            self.paginator_po.set_loading(False)
            self._render_po()

        def _on_err(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator_po.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat data Purchase Order: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_po_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Penerbitan Purchase Order (PO Supplier)")

        # Terapkan High-DPI scaling & batas aman layar (muat nyaman di 1024x768 & 1280x720)
        w = scale_dpi(960)
        h = scale_dpi(600)
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            max_safe_w = max(scale_dpi(480), sw - scale_dpi(40))
            max_safe_h = max(scale_dpi(360), sh - scale_dpi(85))
            w = min(w, max_safe_w)
            h = min(h, max_safe_h)
        except Exception:
            pass

        dlg.geometry(f"{w}x{h}")
        dlg.minsize(min(w, scale_dpi(800)), min(h, scale_dpi(480)))
        dlg.resizable(True, True)
        dlg.configure(bg=BG_MODAL_HEADER)
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, w, h, getattr(self, "main_app", None) or self.winfo_toplevel())

        # 1. HEADER
        header = tk.Frame(dlg, bg=BG_MODAL_HEADER, height=60, padx=SP_20, pady=SP_10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="", font=(FONT_NAME, 16),
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Penerbitan Purchase Order (PO)",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Terbitkan Surat Pesanan Resmi PO ke Supplier Mitra",
            font=(FONT_NAME, 9), fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. BOTTOM ACTION BUTTONS (PINNED TO BOTTOM)
        bottom_bar = tk.Frame(dlg, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = create_btn_cancel(
            bottom_bar, text="Batal", size="sm", command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_po = create_btn_success(
            bottom_bar, text="Terbitkan Purchase Order (PO)", size="sm"
        )
        btn_save_po.pack(side="right", padx=(SP_0, SP_10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Row 1: Supplier & Termin Bayar & PPN
        r1 = tk.Frame(card, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(r1, text="Pilih Supplier *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        s_vals = [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_supp = ttk.Combobox(r1, values=s_vals, state="readonly", width=28)
        if s_vals: cb_supp.current(0)
        cb_supp.pack(side="left", padx=(SP_6, SP_6), ipady=SP_2)

        lbl_supp_tax_badge = tk.Label(r1, text="", font=(FONT_NAME, 9, "bold"), bg=BG_SURFACE_CARD)
        lbl_supp_tax_badge.pack(side="left", padx=(SP_0, SP_12))

        tk.Label(r1, text="PPN (%):", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        ent_tax_percent = tk.Entry(r1, font=(FONT_NAME, 10, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, width=5, justify="center")
        ent_tax_percent.insert(0, "12.0")
        ent_tax_percent.pack(side="left", padx=(SP_4, SP_12), ipady=SP_2)

        tk.Label(r1, text="Termin Bayar *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        cb_term = ttk.Combobox(r1, values=["CASH", "TEMPO"], state="readonly", width=9)
        cb_term.current(0)
        cb_term.pack(side="left", padx=(SP_6, SP_12), ipady=SP_2)

        lbl_supp_info = tk.Label(r1, text="", font=(FONT_NAME, 8, "italic"), fg=TEXT_INFO, bg=BG_SURFACE_CARD)
        lbl_supp_info.pack(side="left")

        # Row 2: Referensi PR & Estimasi Tgl Kirim (dengan DatePicker)
        r2 = tk.Frame(card, bg=BG_SURFACE_CARD)
        r2.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(r2, text="Ref. PR Pengajuan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        pr_vals = ["(Tanpa PR - PO Langsung)"] + [f"{p['id']} - {p['request_no']} ({p.get('supplier_name','-')})" for p in self.pr_list if p.get("status") == "APPROVED"]
        cb_pr_ref = ttk.Combobox(r2, values=pr_vals, state="readonly", width=34)
        cb_pr_ref.current(0)
        cb_pr_ref.pack(side="left", padx=(SP_6, SP_16), ipady=SP_2)

        tk.Label(r2, text="Est. Tgl Kirim *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left")
        ent_exp_date = tk.Entry(r2, font=(FONT_NAME, 10), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=11, justify="center")
        ent_exp_date.insert(0, (get_today_wib() + timedelta(days=3)).strftime("%Y-%m-%d"))
        ent_exp_date.pack(side="left", padx=(SP_6, SP_2), ipady=3)

        btn_exp_cal = create_btn_outline(
            r2, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_exp_date, ent_exp_date.get(), title="Pilih Tanggal Estimasi Kirim")
        )
        btn_exp_cal.pack(side="left", padx=(SP_0, SP_10))

        cached_supp_prods = {}
        active_prod_tok = [0]

        def _apply_supplier_products(filtered_prods):
            self.products = filtered_prods
            if filtered_prods:
                p_vals = [f"{p['id']} - {p['name']} ({p.get('unit','PCS')})" for p in filtered_prods]
                cb_prod.configure(values=p_vals, state="readonly")
                cb_prod.current(0)
                btn_add_itm.configure(state="normal")
                _on_prod_select()
            else:
                cb_prod.configure(values=["(Tidak ada produk untuk supplier ini)"], state="disabled")
                cb_prod.set("(Tidak ada produk untuk supplier ini)")
                ent_price.delete(0, "end")
                ent_price.insert(0, "0")
                lbl_unit.configure(text="PCS")
                lbl_lead_note.configure(text="")
                btn_add_itm.configure(state="disabled")

        def _refresh_po_product_list():
            selected_supp_id = None
            if cb_supp.get():
                try:
                    selected_supp_id = int(cb_supp.get().split()[0])
                except Exception:
                    pass

            if not selected_supp_id:
                self.products = []
                cb_prod.configure(values=["(Pilih supplier terlebih dahulu)"], state="disabled")
                cb_prod.set("(Pilih supplier terlebih dahulu)")
                btn_add_itm.configure(state="disabled")
                return

            in_mem = [p for p in (self.products or []) if p.get("supplier_id") == selected_supp_id]
            if in_mem:
                _apply_supplier_products(in_mem)
                return

            if selected_supp_id in cached_supp_prods:
                _apply_supplier_products(cached_supp_prods[selected_supp_id])
                return

            cb_prod.configure(values=["Memuat produk supplier..."], state="disabled")
            cb_prod.set("Memuat produk supplier...")
            btn_add_itm.configure(state="disabled")

            active_prod_tok[0] += 1
            cur_tok = active_prod_tok[0]

            def _fetch_p():
                st_id = client_config.get("store_id", 1)
                res = api_client.get_products(store_id=st_id, supplier_id=selected_supp_id, limit=500, include_forecasting=False)
                if isinstance(res, dict):
                    return res.get("items") or []
                elif isinstance(res, list):
                    return res
                return []

            def _done_p(prods):
                if not dlg.winfo_exists() or active_prod_tok[0] != cur_tok:
                    return
                cached_supp_prods[selected_supp_id] = prods
                _apply_supplier_products(prods)

            def _err_p(err):
                if dlg.winfo_exists() and active_prod_tok[0] == cur_tok:
                    cb_prod.configure(values=["(Gagal memuat produk)"], state="disabled")
                    cb_prod.set("(Gagal memuat produk)")

            run_in_background(_fetch_p, on_done=_done_p, on_error=_err_p, root=dlg)

        _refresh_po_table = None

        def _on_supp_change(e=None, from_pr=False):
            if cb_supp.get():
                try:
                    s_id = int(cb_supp.get().split()[0])
                except Exception:
                    s_id = None
                s = next((x for x in self.suppliers if x["id"] == s_id), None) if s_id else None
                is_pkp = bool(s.get("is_pkp", False)) if s else False
                if s:
                    lt = s.get("lead_time_days", 3)
                    lbl_supp_info.configure(text=f"{s.get('contact_person','-')} ({s.get('phone','-')}) | Lead Time: {lt} Hari")
                    if is_pkp:
                        lbl_supp_tax_badge.configure(text="[PKP - Kena PPN]", fg=COLOR_GREEN)
                        ent_tax_percent.configure(state="normal")
                        ent_tax_percent.delete(0, "end")
                        ent_tax_percent.insert(0, "12.0")
                    else:
                        lbl_supp_tax_badge.configure(text="[Non-PKP - Bebas PPN (0%)]", fg=TEXT_MUTED)
                        ent_tax_percent.configure(state="normal")
                        ent_tax_percent.delete(0, "end")
                        ent_tax_percent.insert(0, "0.0")
                        ent_tax_percent.configure(state="disabled")
                else:
                    lbl_supp_info.configure(text="")
                    lbl_supp_tax_badge.configure(text="")

                if not from_pr:
                    # Update daftar pilihan PR yang sesuai dengan supplier terpilih
                    matching_prs = [
                        p for p in (self.pr_list or [])
                        if p.get("status") == "APPROVED" and (not s_id or p.get("supplier_id") == s_id or not p.get("supplier_id"))
                    ]
                    new_pr_vals = ["(Tanpa PR - PO Langsung)"] + [
                        f"{p['id']} - {p['request_no']} ({p.get('supplier_name','-')})"
                        for p in matching_prs
                    ]
                    cb_pr_ref.configure(values=new_pr_vals)
                    if cb_pr_ref.get() not in new_pr_vals:
                        cb_pr_ref.current(0)

            _refresh_po_product_list()
            if _refresh_po_table is not None:
                _refresh_po_table()

        cb_supp.bind("<<ComboboxSelected>>", _on_supp_change)
        ent_tax_percent.bind("<KeyRelease>", lambda e: _refresh_po_table() if _refresh_po_table is not None else None)

        def _load_approved_prs():
            st_id = client_config.get("store_id", 1)
            prs = api_client.get_purchase_requests(store_id=st_id, status_filter="APPROVED", limit=100) or []
            if isinstance(prs, dict):
                self.pr_list = prs.get("items") or []
            elif isinstance(prs, list):
                self.pr_list = prs
            if dlg.winfo_exists():
                _on_supp_change(from_pr=False)

        run_in_background(_load_approved_prs, root=dlg)

        def _on_pr_ref_select(e=None):
            val = cb_pr_ref.get().strip()
            if not val or val.startswith("("):
                return
            try:
                pr_id = int(val.split()[0])
            except Exception:
                return

            selected_pr = next((p for p in self.pr_list if p["id"] == pr_id), None)
            if not selected_pr:
                return

            # 1. Otomatis sinkronisasi Supplier jika tertera di PR
            pr_supp_id = selected_pr.get("supplier_id")
            if pr_supp_id:
                for idx, s_opt in enumerate(cb_supp["values"]):
                    if s_opt.startswith(f"{pr_supp_id} - ") or s_opt.startswith(f"{pr_supp_id} "):
                        cb_supp.current(idx)
                        _on_supp_change(from_pr=True)
                        break

            # 2. Otomatis isi tanggal jika ada required_date
            req_due = selected_pr.get("required_date")
            if req_due and req_due != "-" and len(req_due) == 10:
                ent_exp_date.delete(0, "end")
                ent_exp_date.insert(0, req_due)

            # 3. Otomatis muat detail item dan Qty PR ke tabel PO
            pr_items = selected_pr.get("items", [])
            if pr_items:
                po_items_data.clear()
                for it in pr_items:
                    p_id = it["product_id"]
                    prod = next((p for p in self.products if p["id"] == p_id), None)
                    q = int(it.get("approved_qty") or it.get("requested_qty") or 1)
                    prc = float(it.get("buy_price") or (prod.get("buy_price", 0) if prod else 0))
                    p_name = it.get("product_name") or (prod.get("name", "Produk") if prod else "Produk")
                    unit = it.get("unit") or (prod.get("unit", "PCS") if prod else "PCS")
                    moq = int(prod.get("min_order_qty", 1) or 1) if prod else 1
                    frac = int(prod.get("order_fraction", 1) or 1) if prod else 1
                    is_taxable = bool(it.get("is_taxable", getattr(prod, "is_taxable", True) if prod else True))

                    po_items_data.append({
                        "product_id": p_id,
                        "name": p_name,
                        "unit": unit,
                        "qty": q,
                        "buy_price": prc,
                        "subtotal": q * prc,
                        "min_order_qty": moq,
                        "order_fraction": frac,
                        "is_taxable": is_taxable
                    })
                _refresh_po_table()

        cb_pr_ref.bind("<<ComboboxSelected>>", _on_pr_ref_select)

        # Row 3: Product Selector Frame
        prod_box = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="solid", bd=1)
        prod_box.pack(fill="x", pady=(SP_0, SP_6))

        pr_r1 = tk.Frame(prod_box, bg=BG_INPUT_MUTED)
        pr_r1.pack(fill="x", pady=(SP_0, SP_4))

        tk.Label(pr_r1, text="Pilih Produk *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        cb_prod = ttk.Combobox(pr_r1, values=[], state="readonly", width=32)
        cb_prod.pack(side="left", padx=(SP_6, SP_12), ipady=SP_2)

        lbl_lead_note = tk.Label(pr_r1, text="", font=(FONT_NAME, 8, "bold"), fg=COLOR_BLUE, bg=BG_INPUT_MUTED)
        lbl_lead_note.pack(side="left", fill="x", expand=True)

        pr_r2 = tk.Frame(prod_box, bg=BG_INPUT_MUTED)
        pr_r2.pack(fill="x")

        tk.Label(pr_r2, text="Qty Order *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        ent_qty = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=8)
        ent_qty.insert(0, "10")
        ent_qty.pack(side="left", padx=(SP_6, SP_4), ipady=3)

        lbl_unit = tk.Label(pr_r2, text="PCS", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        lbl_unit.pack(side="left", padx=(SP_0, SP_12))

        tk.Label(pr_r2, text="Harga Beli Satuan (Rp) *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
        ent_price = tk.Entry(pr_r2, font=(FONT_NAME, 10), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=14)
        ent_price.insert(0, "0")
        ent_price.pack(side="left", padx=(SP_6, SP_12), ipady=3)

        def _on_prod_select(e=None):
            if cb_prod.get() and not cb_prod.get().startswith("("):
                try:
                    p_id = int(cb_prod.get().split()[0])
                except Exception:
                    p_id = None
                prod = next((p for p in self.products if p["id"] == p_id), None) if p_id else None
                if prod:
                    ent_price.delete(0, "end")
                    ent_price.insert(0, str(int(prod.get("buy_price", 0))))
                    lbl_unit.configure(text=prod.get("unit", "PCS"))
                    lt = prod.get("lead_time_days", 3)
                    moq = int(prod.get("min_order_qty", 1) or 1)
                    frac = int(prod.get("order_fraction", 1) or 1)
                    unit = prod.get("unit", "PCS")
                    lbl_lead_note.configure(text=f"Lead Time: {lt} Hari | Min Order: {moq} {unit} | Kelipatan: {frac} {unit}")
                    ent_qty.delete(0, "end")
                    ent_qty.insert(0, str(max(1, moq)))
        cb_prod.bind("<<ComboboxSelected>>", _on_prod_select)

        po_items_data = []

        def _add_po_item():
            if not cb_prod.get() or cb_prod.get().startswith("("): return
            try:
                p_id = int(cb_prod.get().split()[0])
            except Exception:
                return
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_qty.get().strip())
                prc = float(ent_price.get().strip())
                if q <= 0 or prc < 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty harus > 0 dan Harga Beli valid!", parent=dlg)
                return

            moq = int(prod.get("min_order_qty", 1) or 1)
            frac = int(prod.get("order_fraction", 1) or 1)
            unit = prod.get("unit", "PCS")

            # 1. Validasi Batas Minimal (MOQ)
            if q < moq:
                messagebox.showwarning(
                    "Batas Minimum Order (MOQ)",
                    f"Jumlah order ({q} {unit}) kurang dari batas minimal pemesanan supplier ({moq} {unit})!",
                    parent=dlg
                )
                return

            # 2. Validasi Kelipatan / Fraction
            if frac > 1 and (q % frac != 0):
                rounded_q = math.ceil(q / frac) * frac
                msg = (
                    f"Produk '{prod['name']}' memiliki kelipatan pemesanan/kemasan {frac} {unit}.\n\n"
                    f"Qty yang Anda input ({q} {unit}) bukan kelipatan {frac}.\n"
                    f"Apakah Anda ingin membulatkan Qty ke {rounded_q} {unit}?"
                )
                if messagebox.askyesno("Konfirmasi Kelipatan Order", msg, parent=dlg):
                    q = rounded_q
                    ent_qty.delete(0, "end")
                    ent_qty.insert(0, str(q))
                else:
                    return

            sub = q * prc
            existing = next((it for it in po_items_data if it["product_id"] == p_id), None)
            if existing:
                existing["qty"] += q
                existing["buy_price"] = prc
                existing["subtotal"] = existing["qty"] * prc
            else:
                po_items_data.append({
                    "product_id": p_id,
                    "name": prod["name"],
                    "unit": unit,
                    "qty": q,
                    "buy_price": prc,
                    "subtotal": sub,
                    "min_order_qty": moq,
                    "order_fraction": frac,
                    "is_taxable": bool(prod.get("is_taxable", True))
                })
            _refresh_po_table()

        btn_add_itm = create_btn_primary(
            pr_r2, text="+ Tambahkan ke PO", size="sm", command=_add_po_item
        )
        btn_add_itm.pack(side="right")

        _on_supp_change()

        # Table of PO items with Scrollbar
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True, pady=(SP_2, SP_4))

        cols = ("no", "name", "qty", "buy_price", "subtotal")
        tree_po_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_po_items.heading("no", text="No.")
        tree_po_items.heading("name", text="Nama Produk")
        tree_po_items.heading("qty", text="Qty Order")
        tree_po_items.heading("buy_price", text="Harga Satuan")
        tree_po_items.heading("subtotal", text="Subtotal Estimasi")

        tree_po_items.column("no", width=35, minwidth=35, anchor="center")
        tree_po_items.column("name", width=250, minwidth=180, anchor="w")
        tree_po_items.column("qty", width=95, minwidth=80, anchor="center")
        tree_po_items.column("buy_price", width=120, minwidth=100, anchor="e")
        tree_po_items.column("subtotal", width=140, minwidth=110, anchor="e")

        sb_po_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_po_items.yview)
        sb_po_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_po_items.xview)
        tree_po_items.configure(yscrollcommand=sb_po_y.set, xscrollcommand=sb_po_x.set)
        setup_treeview_zebra_striping(tree_po_items)
        sb_po_x.pack(side="bottom", fill="x")
        tree_po_items.pack(side="left", fill="both", expand=True)
        sb_po_y.pack(side="right", fill="y")

        def _edit_po_item_qty():
            sel = tree_po_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Baris", "Pilih baris produk yang ingin diubah Qty-nya pada tabel!", parent=dlg)
                return
            idx = int(sel[0])
            if not (0 <= idx < len(po_items_data)):
                return
            it = po_items_data[idx]
            p_id = it["product_id"]
            prod = next((p for p in self.products if p["id"] == p_id), None)
            moq = int(it.get("min_order_qty") or (prod.get("min_order_qty", 1) if prod else 1) or 1)
            frac = int(it.get("order_fraction") or (prod.get("order_fraction", 1) if prod else 1) or 1)
            unit = it.get("unit", "PCS")
            cur_qty = it.get("qty", 1)

            edit_dlg = tk.Toplevel(dlg)
            edit_dlg.title(f"Ubah Qty - {it['name']}")
            edit_dlg.geometry("440x260")
            edit_dlg.resizable(False, False)
            edit_dlg.configure(bg=BG_INPUT_MUTED)
            edit_dlg.transient(dlg)
            try:
                edit_dlg.grab_set()
            except Exception:
                pass
            center_window(edit_dlg, 440, 260, dlg)

            # Header
            ed_header = tk.Frame(edit_dlg, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_10)
            ed_header.pack(fill="x")
            tk.Label(
                ed_header, text="Ubah Kuantitas (Qty) Pesanan PO",
                font=(FONT_NAME, 11, "bold"), fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
            ).pack(anchor="w")
            tk.Label(
                ed_header, text=f"{it['name']} ({unit})",
                font=(FONT_NAME, 9), fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
            ).pack(anchor="w")

            # Body
            ed_body = tk.Frame(edit_dlg, bg=BG_INPUT_MUTED, padx=SP_20, pady=SP_12)
            ed_body.pack(fill="both", expand=True)

            # Info box
            info_box = tk.Frame(ed_body, bg=BG_INFO_CONTAINER, padx=SP_10, pady=SP_6, relief="solid", bd=1)
            info_box.pack(fill="x", pady=(SP_0, SP_10))
            tk.Label(
                info_box,
                text=f"Batas Min. Order (MOQ): {moq} {unit} | Kelipatan: {frac} {unit}\nHarga Satuan: {format_rupiah(it['buy_price'])}",
                font=(FONT_NAME, 8, "bold"), fg=TEXT_INFO, bg=BG_INFO_CONTAINER, justify="left"
            ).pack(anchor="w")

            # Input field
            ed_row = tk.Frame(ed_body, bg=BG_INPUT_MUTED)
            ed_row.pack(fill="x", pady=SP_6)
            tk.Label(ed_row, text="Qty Order Baru *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")
            ent_edit_qty = tk.Entry(
                ed_row, font=(FONT_NAME, 11, "bold"), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
                relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=10, justify="center"
            )
            ent_edit_qty.insert(0, str(cur_qty))
            ent_edit_qty.pack(side="left", padx=(SP_8, SP_4), ipady=3)
            tk.Label(ed_row, text=unit, font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(side="left")
            ent_edit_qty.focus_set()
            ent_edit_qty.selection_range(0, "end")

            def _save_edit():
                try:
                    new_q = int(ent_edit_qty.get().strip())
                    if new_q <= 0: raise Exception()
                except Exception:
                    messagebox.showerror("Error", "Qty order harus bilangan bulat > 0!", parent=edit_dlg)
                    return

                # 1. Validasi Batas Minimal (MOQ)
                if new_q < moq:
                    messagebox.showwarning(
                        "Batas Minimum Order (MOQ)",
                        f"Jumlah order ({new_q} {unit}) kurang dari batas minimal pemesanan supplier ({moq} {unit})!",
                        parent=edit_dlg
                    )
                    return

                # 2. Validasi Kelipatan / Fraction
                if frac > 1 and (new_q % frac != 0):
                    rounded_q = math.ceil(new_q / frac) * frac
                    msg = (
                        f"Produk '{it['name']}' memiliki kelipatan pemesanan/kemasan {frac} {unit}.\n\n"
                        f"Qty yang Anda input ({new_q} {unit}) bukan kelipatan {frac}.\n"
                        f"Apakah Anda ingin membulatkan Qty ke {rounded_q} {unit}?"
                    )
                    if messagebox.askyesno("Konfirmasi Kelipatan Order", msg, parent=edit_dlg):
                        new_q = rounded_q
                    else:
                        return

                it["qty"] = new_q
                it["subtotal"] = new_q * it["buy_price"]
                _refresh_po_table()
                edit_dlg.destroy()

            # Buttons
            ed_btns = tk.Frame(ed_body, bg=BG_INPUT_MUTED)
            ed_btns.pack(fill="x", pady=(SP_12, SP_0))
            create_btn_save(
                ed_btns, text="Simpan Qty", size="sm", command=_save_edit
            ).pack(side="right", padx=(SP_6, SP_0))

            create_btn_cancel(
                ed_btns, text="Batal", size="sm", command=edit_dlg.destroy
            ).pack(side="right")

            ent_edit_qty.bind("<Return>", lambda e: _save_edit())
            edit_dlg.bind("<Escape>", lambda e: edit_dlg.destroy())

        tree_po_items.bind("<Double-1>", lambda e: _edit_po_item_qty())

        def _remove_po_item():
            sel = tree_po_items.selection()
            if sel:
                idx = int(sel[0])
                if 0 <= idx < len(po_items_data):
                    del po_items_data[idx]
                    _refresh_po_table()

        tbl_ctrl = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_ctrl.pack(fill="x", pady=(SP_2, SP_2))

        btn_edit_item = create_btn_outline(
            tbl_ctrl, text="Ubah Qty Order", size="sm",
            command=_edit_po_item_qty
        )
        btn_edit_item.pack(side="left", padx=(SP_0, SP_6))

        btn_del_item = create_btn_danger(
            tbl_ctrl, text="Hapus Baris Terpilih", size="sm",
            command=_remove_po_item
        )
        btn_del_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        lbl_loading.pack(side="left", padx=SP_10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Estimasi PO: Rp 0", font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD)
        lbl_total.pack(side="right")

        def _refresh_po_table():
            for r in tree_po_items.get_children():
                tree_po_items.delete(r)

            subtotal = sum(it["subtotal"] for it in po_items_data)

            s_id = None
            if cb_supp.get():
                try:
                    s_id = int(cb_supp.get().split()[0])
                except Exception:
                    s_id = None
            s = next((x for x in self.suppliers if x["id"] == s_id), None) if s_id else None
            is_pkp = bool(s.get("is_pkp", False)) if s else False

            try:
                tax_rate = float(ent_tax_percent.get().strip()) if is_pkp else 0.0
            except Exception:
                tax_rate = 12.0 if is_pkp else 0.0

            dpp = 0.0
            tax_amount = 0.0
            for idx, it in enumerate(po_items_data):
                it_sub = it["subtotal"]
                is_taxable = bool(it.get("is_taxable", True))
                if is_pkp and is_taxable:
                    dpp += it_sub
                    tax_amount += it_sub * (tax_rate / 100.0)

                tax_badge = ""
                if is_pkp:
                    tax_badge = " (PPN)" if is_taxable else " (Bebas PPN)"
                tree_po_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, f"{it['name']}{tax_badge}", f"{it['qty']} {it['unit']}",
                    format_rupiah(it["buy_price"]), format_rupiah(it["subtotal"])
                ), tags=(get_zebra_tag(idx),))

            grand_total = subtotal + tax_amount
            if is_pkp:
                lbl_total.configure(text=f"Subtotal: {format_rupiah(subtotal)} | DPP: {format_rupiah(dpp)} | PPN ({tax_rate:g}%): {format_rupiah(tax_amount)} | Grand Total: {format_rupiah(grand_total)}")
            else:
                lbl_total.configure(text=f"Total Estimasi PO (Non-PKP): {format_rupiah(subtotal)}")

        _refresh_po_table()

        def _submit_po():
            if not po_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang dalam PO masih kosong!", parent=dlg)
                return
            if not cb_supp.get():
                messagebox.showerror("Error", "Pilih Supplier tujuan!", parent=dlg)
                return

            supp_id = int(cb_supp.get().split()[0])
            pr_id = int(cb_pr_ref.get().split()[0]) if cb_pr_ref.current() > 0 else None

            s = next((x for x in self.suppliers if x["id"] == supp_id), None)
            is_pkp = bool(s.get("is_pkp", False)) if s else False
            try:
                tax_rate = float(ent_tax_percent.get().strip()) if is_pkp else 0.0
            except Exception:
                tax_rate = 12.0 if is_pkp else 0.0

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "request_id": pr_id,
                "expected_delivery_date": ent_exp_date.get().strip(),
                "payment_term": cb_term.get(),
                "tax_percent": tax_rate,
                "notes": f"PO Pengadaan Toko ({cb_term.get()})",
                "items": [{"product_id": it["product_id"], "ordered_qty": it["qty"], "buy_price": it["buy_price"]} for it in po_items_data]
            }

            btn_save_po.configure(state="disabled", text="Menerbitkan PO...")
            lbl_loading.configure(text="Sedang membuat nomor Purchase Order resmi...")

            def _task(): return api_client.create_purchase_order(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_po.configure(state="normal", text="Terbitkan Purchase Order (PO)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_po.configure(command=_submit_po)
        center_window(dlg, 980, 680, getattr(self, "main_app", None) or self.winfo_toplevel())

    def print_selected_po(self, target_po=None):
        if target_po:
            po = target_po
        else:
            sel = self.tree_po.selection()
            if not sel:
                messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dicetak!", parent=self)
                return
            po = next((p for p in self.po_list if p["id"] == int(sel[0])), None)
            if not po: return

        subtotal = float(po.get("subtotal") or sum(float(it.get("subtotal", 0) or 0) for it in po.get("items", [])))
        dpp = float(po.get("dpp", 0) or 0)
        tax_amt = float(po.get("tax_amount", 0) or 0)
        tax_pct = float(po.get("tax_percent", 0) or 0)
        g_total = float(po.get("grand_total") or (subtotal + tax_amt))

        txt = f"==================================================\n"
        txt += f"         SURAT PESANAN / PURCHASE ORDER (PO)     \n"
        txt += f"==================================================\n"
        txt += f"Nomor PO      : {po.get('po_no', '-')}\n"
        txt += f"Ref. PR       : {po.get('pr_no') or po.get('request_no') or '-'}\n"
        txt += f"Tanggal Order : {po.get('order_date', '-')}\n"
        txt += f"Est. Kirim    : {po.get('expected_delivery_date', '-')}\n"
        txt += f"Supplier      : {po.get('supplier_name', '-')}\n"
        txt += f"Termin Bayar  : {po.get('payment_term', 'TEMPO')} (Jatuh Tempo: {po.get('payment_due_date', '-')})\n"
        txt += f"Dibuat Oleh   : {po.get('created_by_name', po.get('created_by', 'Admin'))}\n"
        txt += f"Status        : {po.get('status', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in po.get("items", []):
            q_str = f"{it.get('ordered_qty', 0)} {it.get('unit', '')}".strip()
            txt += f"{it.get('product_name', '-')[:20]:<22} {q_str:>6} {it.get('buy_price', 0):>10,.0f} {it.get('subtotal', 0):>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"Subtotal      : {format_rupiah(subtotal):>34}\n"
        if tax_amt > 0 or dpp > 0:
            txt += f"DPP (BKP)     : {format_rupiah(dpp):>34}\n"
            txt += f"PPN ({tax_pct:g}%)     : {format_rupiah(tax_amt):>34}\n"
        txt += f"GRAND TOTAL   : {format_rupiah(g_total):>34}\n"
        txt += "==================================================\n"
        txt += "Harap kirim barang sesuai spesifikasi di atas.\n"
        ReceiptDialog(self, f"Surat Pesanan PO {po['po_no']}", txt)

    def view_selected_po_details(self):
        sel = self.tree_po.selection()
        if not sel:
            messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dilihat detailnya!", parent=self)
            return
        po = next((p for p in self.po_list if p["id"] == int(sel[0])), None)
        if not po:
            return

        self.open_view_po_detail_dialog(po)

    def open_view_po_detail_dialog(self, po):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Purchase Order - {po.get('po_no', '-')}")

        # Terapkan High-DPI scaling & batas aman layar (muat nyaman di 1024x768 & 1280x720)
        w = scale_dpi(960)
        h = scale_dpi(600)
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            max_safe_w = max(scale_dpi(480), sw - scale_dpi(40))
            max_safe_h = max(scale_dpi(360), sh - scale_dpi(85))
            w = min(w, max_safe_w)
            h = min(h, max_safe_h)
        except Exception:
            pass

        dlg.geometry(f"{w}x{h}")
        dlg.minsize(min(w, scale_dpi(800)), min(h, scale_dpi(480)))
        dlg.resizable(True, True)
        dlg.configure(bg=BG_MODAL_HEADER)
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, w, h, getattr(self, "main_app", None) or self.winfo_toplevel())

        # 1. HEADER
        header = tk.Frame(dlg, bg=BG_MODAL_HEADER, height=60, padx=SP_20, pady=SP_10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="Barang", font=(FONT_NAME, 16),
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Detail Purchase Order: {po.get('po_no', '-')}",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian Dokumen Resmi Surat Pesanan Barang ke Supplier Mitra",
            font=(FONT_NAME, 9), fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup", size="sm", command=dlg.destroy
        )
        btn_close.pack(side="right")

        btn_print_inside = create_btn_primary(
            bottom_bar, text="Cetak Lembar PO", size="sm",
            command=lambda: self.print_selected_po(po)
        )
        btn_print_inside.pack(side="right", padx=(SP_0, SP_10))

        if po.get("status") in ("ORDERED", "PARTIAL_RECEIVED") or po.get("can_bpb"):
            btn_bpb_in = create_btn_success(
                bottom_bar, text="+ Terima Barang (BPB)", size="sm",
                command=lambda: [dlg.destroy(), self.open_bpb_for_selected_po(po)]
            )
            btn_bpb_in.pack(side="right", padx=(SP_0, SP_10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_16, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Information Section (3 columns grid layout)
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_10))

        info_frame.columnconfigure(0, weight=1)
        info_frame.columnconfigure(1, weight=1)
        info_frame.columnconfigure(2, weight=1)

        # Status badge color mapping
        status_colors = {
            "ORDERED": (BG_INFO_CONTAINER, TEXT_INFO),
            "RECEIVED": (BG_SUCCESS, COLOR_GREEN_HOVER),
            "PARTIAL": (BG_WARNING, COLOR_YELLOW_HOVER),
            "CANCELLED": (BG_ERROR, COLOR_RED_HOVER)
        }
        st_bg, st_fg = status_colors.get(po.get("status"), (BG_MODAL_CANVAS, TEXT_MUTED))

        # Column 1: Dokumen & Tanggal
        col1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col1.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))

        c1_r1 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r1.pack(fill="x", pady=SP_2)
        tk.Label(c1_r1, text="Nomor PO:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1, text=po.get("po_no", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r1_b = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r1_b.pack(fill="x", pady=SP_2)
        tk.Label(c1_r1_b, text="Ref. PR:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1_b, text=po.get("pr_no") or po.get("request_no") or "-", font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        bpb_ref_str = po.get("bpb_no") or "-"
        if bpb_ref_str == "-" and po.get("bpb_list"):
            bpb_ref_str = ", ".join(po.get("bpb_list"))
        c1_r1_c = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r1_c.pack(fill="x", pady=SP_2)
        tk.Label(c1_r1_c, text="Ref. BPB:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1_c, text=bpb_ref_str, font=(FONT_NAME, 9, "bold"), fg=COLOR_CYAN, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r2 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r2.pack(fill="x", pady=SP_2)
        tk.Label(c1_r2, text="Tgl Order:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r2, text=po.get("order_date", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r3 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r3.pack(fill="x", pady=SP_2)
        tk.Label(c1_r3, text="Est. Kirim:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r3, text=po.get("expected_delivery_date", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Column 2: Supplier & Termin
        col2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col2.grid(row=0, column=1, sticky="nsew", padx=(SP_0, SP_16))

        c2_r1 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r1.pack(fill="x", pady=SP_2)
        tk.Label(c2_r1, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r1, text=po.get("supplier_name", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c2_r2 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r2.pack(fill="x", pady=SP_2)
        tk.Label(c2_r2, text="Termin:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        term_txt = f"{po.get('payment_term', 'CASH')} (Tempo: {po.get('payment_due_date', '-')})"
        tk.Label(c2_r2, text=term_txt, font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c2_r3 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r3.pack(fill="x", pady=SP_2)
        tk.Label(c2_r3, text="Catatan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r3, text=po.get("notes", "-"), font=(FONT_NAME, 9, "italic"), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Column 3: Status PO & Pembuat PO
        col3 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col3.grid(row=0, column=2, sticky="nsew")

        c3_r1 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        c3_r1.pack(fill="x", pady=SP_2)
        tk.Label(c3_r1, text="Status PO:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=12, anchor="w").pack(side="left")
        lbl_status = tk.Label(
            c3_r1, text=f"  {po.get('status', '-')}  ",
            font=(FONT_NAME, 9, "bold"), fg=st_fg, bg=st_bg, relief="solid", bd=1, padx=SP_6, pady=SP_2
        )
        lbl_status.pack(side="left")

        rec_stat = po.get("receipt_status")
        if not rec_stat:
            st = str(po.get("status", "")).upper()
            if st == "RECEIVED":
                rec_stat = "Selesai Diterima"
            elif st == "PARTIAL_RECEIVED":
                rec_stat = "Diterima Sebagian"
            elif st == "ORDERED":
                rec_stat = "Belum Diterima"
            else:
                rec_stat = st or "-"
        else:
            if rec_stat == "RECEIVED":
                rec_stat = "Selesai Diterima"
            elif rec_stat == "PARTIAL":
                rec_stat = "Diterima Sebagian"
            elif rec_stat == "PENDING":
                rec_stat = "Belum Diterima"

        rec_colors = {
            "Selesai Diterima": (BG_SUCCESS, COLOR_GREEN_HOVER),
            "Diterima Sebagian": (BG_WARNING, COLOR_YELLOW_HOVER),
            "Belum Diterima": (BG_INFO_CONTAINER, TEXT_INFO)
        }
        r_bg, r_fg = rec_colors.get(rec_stat, (BG_MODAL_CANVAS, TEXT_MUTED))

        c3_r1_b = tk.Frame(col3, bg=BG_INPUT_MUTED)
        c3_r1_b.pack(fill="x", pady=SP_2)
        tk.Label(c3_r1_b, text="Penerimaan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=12, anchor="w").pack(side="left")
        lbl_rec_status = tk.Label(
            c3_r1_b, text=f"  {rec_stat}  ",
            font=(FONT_NAME, 9, "bold"), fg=r_fg, bg=r_bg, relief="solid", bd=1, padx=SP_6, pady=SP_2
        )
        lbl_rec_status.pack(side="left")

        c3_r2 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        c3_r2.pack(fill="x", pady=SP_2)
        tk.Label(c3_r2, text="Pembuat PO:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=12, anchor="w").pack(side="left")
        tk.Label(c3_r2, text=po.get("created_by_name", po.get("created_by", "Admin")), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Rekapan Summary Box
        items = po.get("items", [])
        total_items_count = len(items)
        total_qty = sum(int(it.get("ordered_qty", 0) or 0) for it in items)
        unit_counts = {}
        for it in items:
            u = it.get("unit", "PCS")
            unit_counts[u] = unit_counts.get(u, 0) + int(it.get("ordered_qty", 0) or 0)
        unit_summary_str = ", ".join([f"{qty} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty} Unit"

        subtotal_val = float(po.get('subtotal') or sum(float(it.get('subtotal', 0) or 0) for it in items))
        dpp_val = float(po.get('dpp', 0) or 0)
        tax_amt_val = float(po.get('tax_amount', 0) or 0)
        tax_pct_val = float(po.get('tax_percent', 0) or 0)
        grand_total_val = float(po.get('grand_total') or (subtotal_val + tax_amt_val))

        recap_box = tk.Frame(card, bg=BG_SUCCESS, padx=SP_16, pady=SP_8, relief="solid", bd=1)
        recap_box.pack(fill="x", pady=(SP_0, SP_10))

        tk.Label(
            recap_box,
            text=f"REKAPAN ORDER: {total_items_count} Macam Produk | Total Qty: {unit_summary_str}",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_SUCCESS, bg=BG_SUCCESS
        ).pack(side="left")

        if tax_amt_val > 0 or dpp_val > 0:
            summary_tot_str = f"Subtotal: {format_rupiah(subtotal_val)}  |  DPP: {format_rupiah(dpp_val)}  |  PPN ({tax_pct_val:g}%): {format_rupiah(tax_amt_val)}  |  Grand Total: {format_rupiah(grand_total_val)}"
        else:
            summary_tot_str = f"Total Nilai PO (Non-PKP): {format_rupiah(grand_total_val)}"

        tk.Label(
            recap_box,
            text=summary_tot_str,
            font=(FONT_NAME, 10, "bold"), fg=COLOR_GREEN_HOVER, bg=BG_SUCCESS
        ).pack(side="right")

        # Table of Items
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "qty", "received_qty", "remaining_qty", "price", "subtotal")
        tree_dtl = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_dtl.heading("no", text="No.")
        tree_dtl.heading("barcode", text="Barcode")
        tree_dtl.heading("name", text="Nama Produk")
        tree_dtl.heading("qty", text="Qty Order")
        tree_dtl.heading("received_qty", text="Qty Diterima (BPB)")
        tree_dtl.heading("remaining_qty", text="Qty Sisa")
        tree_dtl.heading("price", text="Harga Satuan")
        tree_dtl.heading("subtotal", text="Subtotal Estimasi")

        tree_dtl.column("no", width=36, minwidth=36, anchor="center")
        tree_dtl.column("barcode", width=120, minwidth=100, anchor="center")
        tree_dtl.column("name", width=250, minwidth=180, anchor="w")
        tree_dtl.column("qty", width=95, minwidth=75, anchor="center")
        tree_dtl.column("received_qty", width=110, minwidth=85, anchor="center")
        tree_dtl.column("remaining_qty", width=95, minwidth=75, anchor="center")
        tree_dtl.column("price", width=120, minwidth=95, anchor="e")
        tree_dtl.column("subtotal", width=135, minwidth=110, anchor="e")

        sb_dtl_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_dtl.yview)
        sb_dtl_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_dtl.xview)
        tree_dtl.configure(yscrollcommand=sb_dtl_y.set, xscrollcommand=sb_dtl_x.set)
        setup_treeview_zebra_striping(tree_dtl)
        sb_dtl_x.pack(side="bottom", fill="x")
        tree_dtl.pack(side="left", fill="both", expand=True)
        sb_dtl_y.pack(side="right", fill="y")

        for idx, it in enumerate(items):
            u = it.get("unit", "PCS")
            q_ord = it.get("ordered_qty", 0)
            q_rec = it.get("received_qty", 0)
            q_rem = it.get("remaining_qty", max(0, q_ord - q_rec))
            qty_str = f"{q_ord} {u}"
            rec_str = f"{q_rec} {u}"
            rem_str = f"{q_rem} {u}"
            tree_dtl.insert("", "end", values=(
                idx + 1,
                it.get("barcode", "-"),
                it.get("product_name", "-"),
                qty_str,
                rec_str,
                rem_str,
                format_rupiah(it.get("buy_price", 0)),
                format_rupiah(it.get("subtotal", 0))
            ), tags=(get_zebra_tag(idx),))


# Aliases
PurchaseOrderView = ProcurementPOView
