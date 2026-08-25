import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date, datetime
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW,
    COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE, COLOR_PURPLE_HOVER,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    FONT_NAME, format_rupiah, center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)

class ProcurementView(tk.Frame):
    """
    Studio Manajemen Pengadaan & Pembelian Barang Ritel Enterprise:
    1. Pengajuan Pembelian (Purchase Request / PR)
    2. Purchase Order (PO Supplier Resmi)
    3. Penerimaan Barang (BPB / LPB) -> MENAMBAH STOK
    4. Retur Pembelian (Purchase Return) -> MENGURANGI STOK
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.racks = []
        
        self.pr_list = []
        self.po_list = []
        self.gr_list = []
        self.ret_list = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=15, pady=12)
        container.pack(fill="both", expand=True)

        # Header Title Card
        header_card = ctk.CTkFrame(container, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color="#334155")
        header_card.pack(fill="x", pady=(0, 10))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=15, pady=10)
        head_row.pack(fill="x")

        tk.Label(
            head_row,
            text="🚚 PENGADAAN & SIKLUS PEMBELIAN BARANG (SUPPLY CHAIN)",
            font=(FONT_NAME, 13, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(side="left")

        btn_refresh = create_btn_secondary(
            head_row, text="🔄 Refresh Data", command=self.load_all_data
        )
        btn_refresh.pack(side="right")

        # Sub-Notebook for Procurement Tabs
        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill="both", expand=True)

        self.tab_pr = tk.Frame(self.notebook, bg=BG_MAIN, padx=8, pady=8)
        self.tab_po = tk.Frame(self.notebook, bg=BG_MAIN, padx=8, pady=8)
        self.tab_gr = tk.Frame(self.notebook, bg=BG_MAIN, padx=8, pady=8)
        self.tab_ret = tk.Frame(self.notebook, bg=BG_MAIN, padx=8, pady=8)

        self._build_tab_pr()
        self._build_tab_po()
        self._build_tab_gr()
        self._build_tab_ret()

        self.notebook.add(self.tab_pr, text="  📋 1. Pengajuan Pembelian (PR)  ")
        self.notebook.add(self.tab_po, text="  📑 2. Purchase Order (PO)  ")
        self.notebook.add(self.tab_gr, text="  🚚 3. Penerimaan Barang (BPB)  ")
        self.notebook.add(self.tab_ret, text="  ↩️ 4. Retur Pembelian  ")

    # =========================================================================
    # =========================================================================
    # TAB 1: PURCHASE REQUEST (PR)
    # =========================================================================
    def _build_tab_pr(self):
        f = self.tab_pr
        
        # Toolbar
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=10, pady=8)
        tb.pack(fill="x")

        tk.Label(tb, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_pr_filter = ttk.Combobox(tb, values=["ALL", "PENDING", "APPROVED", "REJECTED", "CONVERTED_TO_PO"], state="readonly", width=12)
        self.cb_pr_filter.current(0)
        self.cb_pr_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_pr_filter.bind("<<ComboboxSelected>>", lambda e: self._render_pr())

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_pr_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=16)
        self.cb_pr_supp_filter.current(0)
        self.cb_pr_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_pr_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_pr())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_pr = ctk.CTkEntry(
            tb, placeholder_text="No. PR / Pemohon / Catatan...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=150
        )
        self.ent_search_pr.pack(side="left", padx=(0, 8))
        self.ent_search_pr.bind("<KeyRelease>", lambda e: self._render_pr())
        attach_focus_lifecycle(self.ent_search_pr)

        btn_reset_pr = create_btn_outline(tb, text="↺ Reset", command=self._reset_pr_filters)
        btn_reset_pr.pack(side="left", padx=(0, 10))

        btn_add = create_btn_success(
            tb, text="+ Buat Pengajuan (PR)", command=self.open_add_pr_dialog
        )
        btn_add.pack(side="left", padx=3)

        btn_appr = create_btn_primary(
            tb, text="✅ Setujui (Approve)", command=self.approve_selected_pr
        )
        btn_appr.pack(side="left", padx=3)

        btn_rej = create_btn_danger(
            tb, text="❌ Tolak PR", command=self.reject_selected_pr
        )
        btn_rej.pack(side="left", padx=3)

        btn_view = create_btn_secondary(
            tb, text="🔍 Detail PR", command=self.view_selected_pr_details
        )
        btn_view.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=10, pady=4)

        cols = ("no", "req_no", "supplier", "req_date", "req_due", "requester", "items_count", "approver", "status", "notes")
        self.tree_pr = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_pr.heading("no", text="No.")
        self.tree_pr.heading("req_no", text="Nomor PR")
        self.tree_pr.heading("supplier", text="Target Supplier")
        self.tree_pr.heading("req_date", text="Tgl Pengajuan")
        self.tree_pr.heading("req_due", text="Tgl Dibutuhkan")
        self.tree_pr.heading("requester", text="Pemohon (Staff)")
        self.tree_pr.heading("items_count", text="Jml Item")
        self.tree_pr.heading("approver", text="Disetujui Oleh")
        self.tree_pr.heading("status", text="Status")
        self.tree_pr.heading("notes", text="Catatan Kebutuhan")

        self.tree_pr.column("no", width=35, anchor="center")
        self.tree_pr.column("req_no", width=130, anchor="center")
        self.tree_pr.column("supplier", width=160, anchor="w")
        self.tree_pr.column("req_date", width=90, anchor="center")
        self.tree_pr.column("req_due", width=90, anchor="center")
        self.tree_pr.column("requester", width=120, anchor="w")
        self.tree_pr.column("items_count", width=65, anchor="center")
        self.tree_pr.column("approver", width=110, anchor="w")
        self.tree_pr.column("status", width=105, anchor="center")
        self.tree_pr.column("notes", width=160, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_pr.yview)
        self.tree_pr.configure(yscrollcommand=sb.set)
        self.tree_pr.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        # Pagination
        self.paginator_pr = TablePaginator(f, self._render_pr, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_pr.pack(fill="x", side="bottom", padx=10, pady=(0, 4))

    def _reset_pr_filters(self):
        self.cb_pr_filter.set("ALL")
        self.cb_pr_supp_filter.set("Semua Supplier")
        self.ent_search_pr.delete(0, "end")
        self._render_pr()

    def _render_pr(self):
        for row in self.tree_pr.get_children():
            self.tree_pr.delete(row)

        flt = self.cb_pr_filter.get()
        supp_flt = self.cb_pr_supp_filter.get()
        q = self.ent_search_pr.get().strip().lower()

        filtered = []
        for r in self.pr_list:
            if flt and flt != "ALL" and r.get("status") != flt:
                continue
            if supp_flt and supp_flt != "Semua Supplier" and r.get("supplier_name") != supp_flt:
                continue
            if q:
                req_no = str(r.get("request_no", "")).lower()
                req_usr = str(r.get("requester_name", "")).lower()
                req_supp = str(r.get("supplier_name", "")).lower()
                req_notes = str(r.get("notes", "")).lower()
                if q not in req_no and q not in req_usr and q not in req_supp and q not in req_notes:
                    continue
            filtered.append(r)

        page_items, start_idx = self.paginator_pr.get_slice(filtered)
        for idx, r in enumerate(page_items):
            self.tree_pr.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r["request_no"],
                r.get("supplier_name", "-"),
                r["request_date"],
                r["required_date"],
                r["requester_name"],
                f"{r['items_count']} Item",
                r["approver_name"],
                r["status"],
                r["notes"]
            ))

    # =========================================================================
    # =========================================================================
    # TAB 2: PURCHASE ORDER (PO)
    # =========================================================================
    def _build_tab_po(self):
        f = self.tab_po
        # Toolbar
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=10, pady=8)
        tb.pack(fill="x")

        tk.Label(tb, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_po_filter = ttk.Combobox(tb, values=["ALL", "ORDERED", "PARTIAL_RECEIVED", "RECEIVED", "CANCELLED"], state="readonly", width=14)
        self.cb_po_filter.current(0)
        self.cb_po_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_po_filter.bind("<<ComboboxSelected>>", lambda e: self._render_po())

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_po_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=16)
        self.cb_po_supp_filter.current(0)
        self.cb_po_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_po_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_po())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_po = ctk.CTkEntry(
            tb, placeholder_text="No. PO / Supplier / Pembuat...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=150
        )
        self.ent_search_po.pack(side="left", padx=(0, 8))
        self.ent_search_po.bind("<KeyRelease>", lambda e: self._render_po())
        attach_focus_lifecycle(self.ent_search_po)

        btn_reset_po = create_btn_outline(tb, text="↺ Reset", command=self._reset_po_filters)
        btn_reset_po.pack(side="left", padx=(0, 10))

        btn_add = create_btn_success(
            tb, text="+ Terbitkan PO Resmi", command=self.open_add_po_dialog
        )
        btn_add.pack(side="left", padx=3)

        btn_print = create_btn_primary(
            tb, text="🖨️ Cetak PO", command=self.print_selected_po
        )
        btn_print.pack(side="left", padx=3)

        btn_view = create_btn_secondary(
            tb, text="🔍 Detail PO", command=self.view_selected_po_details
        )
        btn_view.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=10, pady=4)

        cols = ("no", "po_no", "supplier", "order_date", "exp_date", "term", "due_date", "total", "status", "created_by")
        self.tree_po = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_po.heading("no", text="No.")
        self.tree_po.heading("po_no", text="Nomor PO")
        self.tree_po.heading("supplier", text="Supplier")
        self.tree_po.heading("order_date", text="Tgl Order")
        self.tree_po.heading("exp_date", text="Est. Kirim")
        self.tree_po.heading("term", text="Termin")
        self.tree_po.heading("due_date", text="Jatuh Tempo")
        self.tree_po.heading("total", text="Total Nilai PO")
        self.tree_po.heading("status", text="Status")
        self.tree_po.heading("created_by", text="Pembuat PO")

        self.tree_po.column("no", width=35, anchor="center")
        self.tree_po.column("po_no", width=130, anchor="center")
        self.tree_po.column("supplier", width=180, anchor="w")
        self.tree_po.column("order_date", width=90, anchor="center")
        self.tree_po.column("exp_date", width=90, anchor="center")
        self.tree_po.column("term", width=75, anchor="center")
        self.tree_po.column("due_date", width=90, anchor="center")
        self.tree_po.column("total", width=115, anchor="e")
        self.tree_po.column("status", width=110, anchor="center")
        self.tree_po.column("created_by", width=120, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_po.yview)
        self.tree_po.configure(yscrollcommand=sb.set)
        self.tree_po.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        # Pagination
        self.paginator_po = TablePaginator(f, self._render_po, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_po.pack(fill="x", side="bottom", padx=10, pady=(0, 4))

    def _reset_po_filters(self):
        self.cb_po_filter.set("ALL")
        self.cb_po_supp_filter.set("Semua Supplier")
        self.ent_search_po.delete(0, "end")
        self._render_po()

    def _render_po(self):
        for row in self.tree_po.get_children():
            self.tree_po.delete(row)

        flt = self.cb_po_filter.get()
        supp_flt = self.cb_po_supp_filter.get()
        q = self.ent_search_po.get().strip().lower()

        filtered = []
        for p in self.po_list:
            if flt and flt != "ALL" and p.get("status") != flt:
                continue
            if supp_flt and supp_flt != "Semua Supplier" and p.get("supplier_name") != supp_flt:
                continue
            if q:
                po_no = str(p.get("po_no", "")).lower()
                supp_name = str(p.get("supplier_name", "")).lower()
                created_by = str(p.get("created_by_name", "")).lower()
                notes = str(p.get("notes", "")).lower()
                if q not in po_no and q not in supp_name and q not in created_by and q not in notes:
                    continue
            filtered.append(p)

        page_items, start_idx = self.paginator_po.get_slice(filtered)
        for idx, p in enumerate(page_items):
            self.tree_po.insert("", "end", iid=str(p["id"]), values=(
                start_idx + idx + 1,
                p["po_no"],
                p.get("supplier_name", "-"),
                p["order_date"],
                p.get("expected_delivery_date", "-"),
                p.get("payment_term", p.get("payment_terms", "TEMPO")),
                p.get("payment_due_date", p.get("due_date", "-")),
                format_rupiah(p["grand_total"]),
                p["status"],
                p.get("created_by_name", p.get("created_by", "Admin"))
            ))

    # =========================================================================
    # TAB 3: GOOD RECEIPT / BUKTI PENERIMAAN BARANG (BPB) -> UPDATE STOK
    # =========================================================================
    def _build_tab_gr(self):
        f = self.tab_gr

        # Info Banner
        info = tk.Frame(f, bg="#064e3b", padx=12, pady=6)
        info.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(
            info,
            text="⚡ Bukti Penerimaan Barang (BPB): Saat barang supplier tiba & diverifikasi, stok gudang akan OTOMATIS BERTAMBAH di database.",
            font=(FONT_NAME, 9, "bold"),
            fg="#6ee7b7",
            bg="#064e3b"
        ).pack(anchor="w")

        # Toolbar
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=10, pady=8)
        tb.pack(fill="x")

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_gr_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=16)
        self.cb_gr_supp_filter.current(0)
        self.cb_gr_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_gr_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_gr())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_gr = ctk.CTkEntry(
            tb, placeholder_text="No. BPB / No. PO / Surat Jalan...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=160
        )
        self.ent_search_gr.pack(side="left", padx=(0, 8))
        self.ent_search_gr.bind("<KeyRelease>", lambda e: self._render_gr())
        attach_focus_lifecycle(self.ent_search_gr)

        btn_reset_gr = create_btn_outline(tb, text="↺ Reset", command=self._reset_gr_filters)
        btn_reset_gr.pack(side="left", padx=(0, 10))

        btn_add = create_btn_success(
            tb, text="📥 Terima Barang (BPB)", command=self.open_add_gr_dialog
        )
        btn_add.pack(side="left", padx=3)

        btn_print = create_btn_primary(
            tb, text="🖨️ Cetak BPB", command=self.print_selected_gr
        )
        btn_print.pack(side="left", padx=3)

        btn_view = create_btn_secondary(
            tb, text="🔍 Detail Item", command=self.view_selected_gr_details
        )
        btn_view.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=10, pady=4)

        cols = ("no", "receipt_no", "po_no", "supplier", "surat_jalan", "receipt_date", "total", "received_by", "notes")
        self.tree_gr = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_gr.heading("no", text="No.")
        self.tree_gr.heading("receipt_no", text="Nomor BPB")
        self.tree_gr.heading("po_no", text="No. PO Rujukan")
        self.tree_gr.heading("supplier", text="Supplier")
        self.tree_gr.heading("surat_jalan", text="No. Surat Jalan")
        self.tree_gr.heading("receipt_date", text="Tgl Terima")
        self.tree_gr.heading("total", text="Total Nilai Diterima")
        self.tree_gr.heading("received_by", text="Penerima (Staff)")
        self.tree_gr.heading("notes", text="Keterangan")

        self.tree_gr.column("no", width=35, anchor="center")
        self.tree_gr.column("receipt_no", width=130, anchor="center")
        self.tree_gr.column("po_no", width=130, anchor="center")
        self.tree_gr.column("supplier", width=180, anchor="w")
        self.tree_gr.column("surat_jalan", width=120, anchor="center")
        self.tree_gr.column("receipt_date", width=90, anchor="center")
        self.tree_gr.column("total", width=125, anchor="e")
        self.tree_gr.column("received_by", width=120, anchor="w")
        self.tree_gr.column("notes", width=160, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_gr.yview)
        self.tree_gr.configure(yscrollcommand=sb.set)
        self.tree_gr.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        # Pagination
        self.paginator_gr = TablePaginator(f, self._render_gr, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_gr.pack(fill="x", side="bottom", padx=10, pady=(0, 4))

    def _reset_gr_filters(self):
        self.cb_gr_supp_filter.set("Semua Supplier")
        self.ent_search_gr.delete(0, "end")
        self._render_gr()

    def _render_gr(self):
        for row in self.tree_gr.get_children():
            self.tree_gr.delete(row)

        supp_flt = self.cb_gr_supp_filter.get()
        q = self.ent_search_gr.get().strip().lower()

        filtered = []
        for r in self.gr_list:
            if supp_flt and supp_flt != "Semua Supplier" and r.get("supplier_name") != supp_flt:
                continue
            if q:
                rec_no = str(r.get("receipt_no", "")).lower()
                po_no = str(r.get("po_no", "")).lower()
                supp = str(r.get("supplier_name", "")).lower()
                sj = str(r.get("delivery_note_no", "")).lower()
                notes = str(r.get("notes", "")).lower()
                if q not in rec_no and q not in po_no and q not in supp and q not in sj and q not in notes:
                    continue
            filtered.append(r)

        page_items, start_idx = self.paginator_gr.get_slice(filtered)
        for idx, r in enumerate(page_items):
            self.tree_gr.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r["receipt_no"],
                r["po_no"],
                r.get("supplier_name", "-"),
                r["delivery_note_no"],
                r["receipt_date"],
                format_rupiah(r["total_amount"]),
                r["received_by"],
                r["notes"]
            ))

    # =========================================================================
    # TAB 4: PURCHASE RETURN -> POTONG STOK
    # =========================================================================
    def _build_tab_ret(self):
        f = self.tab_ret

        # Info Box
        info = tk.Frame(f, bg="#7f1d1d", padx=12, pady=6)
        info.pack(fill="x", padx=10, pady=(6, 0))
        tk.Label(
            info,
            text="⚡ Retur Pembelian: Jika ada barang cacat/rusak/expired saat penerimaan, proses retur ini OTOMATIS MENGURANGI STOK & mencatat riwayat retur.",
            font=(FONT_NAME, 9, "bold"),
            fg="#fecaca",
            bg="#7f1d1d"
        ).pack(anchor="w")

        # Toolbar
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=10, pady=8)
        tb.pack(fill="x")

        tk.Label(tb, text="🏢 Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_ret_supp_filter = ttk.Combobox(tb, values=["Semua Supplier"], state="readonly", width=16)
        self.cb_ret_supp_filter.current(0)
        self.cb_ret_supp_filter.pack(side="left", padx=(0, 8), ipady=2)
        self.cb_ret_supp_filter.bind("<<ComboboxSelected>>", lambda e: self._render_ret())

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.ent_search_ret = ctk.CTkEntry(
            tb, placeholder_text="No. Retur / Alasan / Supplier...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=160
        )
        self.ent_search_ret.pack(side="left", padx=(0, 8))
        self.ent_search_ret.bind("<KeyRelease>", lambda e: self._render_ret())
        attach_focus_lifecycle(self.ent_search_ret)

        btn_reset_ret = create_btn_outline(tb, text="↺ Reset", command=self._reset_ret_filters)
        btn_reset_ret.pack(side="left", padx=(0, 10))

        btn_add = create_btn_danger(
            tb, text="📤 Proses Retur", command=self.open_add_ret_dialog
        )
        btn_add.pack(side="left", padx=3)

        btn_print = create_btn_primary(
            tb, text="🖨️ Cetak Retur", command=self.print_selected_ret
        )
        btn_print.pack(side="left", padx=3)

        btn_view = create_btn_secondary(
            tb, text="🔍 Detail Retur", command=self.view_selected_ret_details
        )
        btn_view.pack(side="left", padx=3)

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=10, pady=4)

        cols = ("no", "return_no", "supplier", "return_date", "total", "reason", "processed_by", "notes")
        self.tree_ret = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_ret.heading("no", text="No.")
        self.tree_ret.heading("return_no", text="Nomor Retur")
        self.tree_ret.heading("supplier", text="Supplier")
        self.tree_ret.heading("return_date", text="Tgl Retur")
        self.tree_ret.heading("total", text="Total Nilai Retur")
        self.tree_ret.heading("reason", text="Alasan Retur")
        self.tree_ret.heading("processed_by", text="Petugas Retur")
        self.tree_ret.heading("notes", text="Catatan")

        self.tree_ret.column("no", width=35, anchor="center")
        self.tree_ret.column("return_no", width=130, anchor="center")
        self.tree_ret.column("supplier", width=180, anchor="w")
        self.tree_ret.column("return_date", width=90, anchor="center")
        self.tree_ret.column("total", width=125, anchor="e")
        self.tree_ret.column("reason", width=160, anchor="w")
        self.tree_ret.column("processed_by", width=120, anchor="w")
        self.tree_ret.column("notes", width=160, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_ret.yview)
        self.tree_ret.configure(yscrollcommand=sb.set)
        self.tree_ret.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        # Pagination
        self.paginator_ret = TablePaginator(f, self._render_ret, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_ret.pack(fill="x", side="bottom", padx=10, pady=(0, 4))

    def _reset_ret_filters(self):
        self.cb_ret_supp_filter.set("Semua Supplier")
        self.ent_search_ret.delete(0, "end")
        self._render_ret()

    def _render_ret(self):
        for row in self.tree_ret.get_children():
            self.tree_ret.delete(row)

        supp_flt = self.cb_ret_supp_filter.get()
        q = self.ent_search_ret.get().strip().lower()

        filtered = []
        for r in self.ret_list:
            if supp_flt and supp_flt != "Semua Supplier" and r.get("supplier_name") != supp_flt:
                continue
            if q:
                ret_no = str(r.get("return_no", "")).lower()
                supp = str(r.get("supplier_name", "")).lower()
                rsn = str(r.get("reason", "")).lower()
                notes = str(r.get("notes", "")).lower()
                if q not in ret_no and q not in supp and q not in rsn and q not in notes:
                    continue
            filtered.append(r)

        page_items, start_idx = self.paginator_ret.get_slice(filtered)
        for idx, r in enumerate(page_items):
            self.tree_ret.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r["return_no"],
                r.get("supplier_name", "-"),
                r["return_date"],
                format_rupiah(r["total_amount"]),
                r["reason"],
                r["processed_by"],
                r["notes"]
            ))

    # =========================================================================
    # DATA LOADER
    # =========================================================================
    def load_all_data(self):
        store_id = client_config.get("store_id", 1)

        def _task():
            supps = api_client.get_suppliers()
            prods = api_client.get_products()
            racks = api_client.get_racks(store_id=store_id)
            prs = api_client.get_purchase_requests(store_id=store_id)
            pos = api_client.get_purchase_orders(store_id=store_id)
            grs = api_client.get_goods_receipts(store_id=store_id)
            rets = api_client.get_purchase_returns(store_id=store_id)
            return supps, prods, racks, prs, pos, grs, rets

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.suppliers, self.products, self.racks, self.pr_list, self.po_list, self.gr_list, self.ret_list = res

            # Update Supplier Filter Combobox Values
            supp_names = ["Semua Supplier"] + [s["name"] for s in (self.suppliers or []) if s.get("name")]
            if hasattr(self, "cb_pr_supp_filter"):
                self.cb_pr_supp_filter["values"] = supp_names
                if self.cb_pr_supp_filter.get() not in supp_names:
                    self.cb_pr_supp_filter.set("Semua Supplier")
            if hasattr(self, "cb_po_supp_filter"):
                self.cb_po_supp_filter["values"] = supp_names
                if self.cb_po_supp_filter.get() not in supp_names:
                    self.cb_po_supp_filter.set("Semua Supplier")
            if hasattr(self, "cb_gr_supp_filter"):
                self.cb_gr_supp_filter["values"] = supp_names
                if self.cb_gr_supp_filter.get() not in supp_names:
                    self.cb_gr_supp_filter.set("Semua Supplier")
            if hasattr(self, "cb_ret_supp_filter"):
                self.cb_ret_supp_filter["values"] = supp_names
                if self.cb_ret_supp_filter.get() not in supp_names:
                    self.cb_ret_supp_filter.set("Semua Supplier")

            self._render_pr()
            self._render_po()
            self._render_gr()
            self._render_ret()

        def _on_err(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat data pengadaan: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # =========================================================================
    # DIALOGS & ACTIONS
    # =========================================================================
    # --- PR Actions ---
    def open_add_pr_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Buat Pengajuan Permintaan Pembelian (PR)")
        dlg.geometry("760x570")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📝", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pengajuan Permintaan Pembelian (PR)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Buat Formulir Permintaan Pengadaan Barang Retail ke Purchasing",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Header fields
        top_row = tk.Frame(card, bg="#ffffff")
        top_row.pack(fill="x", pady=(0, 8))

        tk.Label(top_row, text="Target Supplier:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        supp_choices = ["(Bebas / Otomatis Dari Produk)"] + [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_pr_supp = ttk.Combobox(top_row, values=supp_choices, state="readonly", width=28)
        cb_pr_supp.current(0)
        cb_pr_supp.pack(side="left", padx=(6, 15), ipady=2)

        tk.Label(top_row, text="Tgl Dibutuhkan *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_due = tk.Entry(top_row, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=12)
        ent_due.insert(0, date.today().strftime("%Y-%m-%d"))
        ent_due.pack(side="left", padx=(6, 0), ipady=3)

        notes_row = tk.Frame(card, bg="#ffffff")
        notes_row.pack(fill="x", pady=(0, 8))

        tk.Label(notes_row, text="Catatan Keperluan:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_notes = tk.Entry(notes_row, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_notes.insert(0, "Pengisian stok reguler toko")
        ent_notes.pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=3)

        # Item Selector Row
        sel_row = tk.Frame(card, bg="#f1f5f9", padx=10, pady=8, relief="solid", bd=1)
        sel_row.pack(fill="x", pady=(0, 8))

        tk.Label(sel_row, text="Produk *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(4, 4))
        p_vals = [f"{p['id']} - {p['name']} ({p.get('unit','PCS')})" for p in self.products]
        cb_prod = ttk.Combobox(sel_row, values=p_vals, state="readonly", width=28)
        if p_vals: cb_prod.current(0)
        cb_prod.pack(side="left", padx=4, ipady=2)

        lbl_prod_supp = tk.Label(sel_row, text="Supplier: -", font=(FONT_NAME, 8, "italic"), fg="#64748b", bg="#f1f5f9")
        lbl_prod_supp.pack(side="left", padx=(2, 6))

        def _on_prod_select(e=None):
            if cb_prod.get():
                p_id = int(cb_prod.get().split()[0])
                prod = next((p for p in self.products if p["id"] == p_id), None)
                if prod:
                    s_name = prod.get("supplier_name", "-")
                    lbl_prod_supp.configure(text=f"Pemasok: {s_name}")
                    # If target supplier is not selected yet and product has a supplier, auto-select it
                    if cb_pr_supp.current() == 0 and prod.get("supplier_id"):
                        for idx_s, s in enumerate(self.suppliers):
                            if s["id"] == prod["supplier_id"]:
                                cb_pr_supp.current(idx_s + 1)
                                break
        cb_prod.bind("<<ComboboxSelected>>", _on_prod_select)
        _on_prod_select()

        tk.Label(sel_row, text="Qty *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(6, 2))
        ent_qty = tk.Entry(sel_row, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=6)
        ent_qty.insert(0, "10")
        ent_qty.pack(side="left", padx=2, ipady=3)

        items_table_data = []

        def _add_item():
            if not cb_prod.get():
                return
            p_id = int(cb_prod.get().split()[0])
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_qty.get().strip())
                if q <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty permintaan harus bilangan bulat > 0!", parent=dlg)
                return

            existing = next((it for it in items_table_data if it["product_id"] == p_id), None)
            if existing:
                existing["qty"] += q
            else:
                items_table_data.append({
                    "product_id": p_id,
                    "name": prod["name"],
                    "supplier_name": prod.get("supplier_name", "-"),
                    "unit": prod.get("unit", "PCS"),
                    "qty": q
                })

            _refresh_table()

        btn_add_itm = tk.Button(
            sel_row, text="+ Tambah Item", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=_add_item
        )
        btn_add_itm.pack(side="left", padx=8)

        # Table of items to request
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(0, 6))

        cols = ("no", "name", "supplier", "unit", "qty")
        tree_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=6)
        tree_items.heading("no", text="No.")
        tree_items.heading("name", text="Nama Produk")
        tree_items.heading("supplier", text="Pemasok Asal")
        tree_items.heading("unit", text="Satuan")
        tree_items.heading("qty", text="Qty Diminta")

        tree_items.column("no", width=35, anchor="center")
        tree_items.column("name", width=250, anchor="w")
        tree_items.column("supplier", width=150, anchor="w")
        tree_items.column("unit", width=65, anchor="center")
        tree_items.column("qty", width=80, anchor="center")
        tree_items.pack(fill="both", expand=True)

        def _refresh_table():
            for r in tree_items.get_children():
                tree_items.delete(r)
            for idx, it in enumerate(items_table_data):
                tree_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, it["name"], it.get("supplier_name", "-"), it["unit"], it["qty"]
                ))

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_submit = tk.Button(
            bottom_bar, text="Kirim Pengajuan (PR)", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_submit.pack(side="right", padx=(0, 8))

        def _submit():
            if not items_table_data:
                messagebox.showwarning("Peringatan", "Daftar item pengajuan masih kosong!", parent=dlg)
                return

            supp_id = None
            if cb_pr_supp.current() > 0:
                supp_id = int(cb_pr_supp.get().split()[0])

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "required_date": ent_due.get().strip(),
                "notes": ent_notes.get().strip(),
                "items": [{"product_id": it["product_id"], "requested_qty": it["qty"]} for it in items_table_data]
            }

            btn_submit.configure(state="disabled", text="Mengirim PR...")
            lbl_loading.configure(text="Sedang menyimpan permohonan pembelian...")

            def _task(): return api_client.create_purchase_request(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_submit.configure(state="normal", text="Kirim Pengajuan (PR)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_submit.configure(command=_submit)
        center_window(dlg, 760, 570, self.winfo_toplevel())

    def approve_selected_pr(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin disetujui!", parent=self)
            return
        req_id = int(sel[0])
        req = next((r for r in self.pr_list if r["id"] == req_id), None)
        if not req: return

        if req["status"] != "PENDING":
            messagebox.showwarning("Perhatian", f"PR ini sudah berstatus '{req['status']}'!", parent=self)
            return

        if messagebox.askyesno("Konfirmasi Approval", f"Setujui Pengajuan Permintaan Pembelian '{req['request_no']}'?\nSetelah disetujui, PR ini siap diterbitkan menjadi PO Supplier.", parent=self):
            try:
                res = api_client.approve_purchase_request(req_id, status="APPROVED")
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_all_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    def reject_selected_pr(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin ditolak!", parent=self)
            return
        req_id = int(sel[0])
        req = next((r for r in self.pr_list if r["id"] == req_id), None)
        if not req: return

        if messagebox.askyesno("Konfirmasi Tolak PR", f"Yakin ingin menolak Pengajuan '{req['request_no']}'?", parent=self):
            try:
                res = api_client.approve_purchase_request(req_id, status="REJECTED")
                messagebox.showinfo("Sukses", res["message"], parent=self)
                self.load_all_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)

    def view_selected_pr_details(self):
        sel = self.tree_pr.selection()
        if not sel:
            messagebox.showinfo("Pilih PR", "Pilih baris Pengajuan (PR) yang ingin dilihat detailnya!", parent=self)
            return
        req = next((r for r in self.pr_list if r["id"] == int(sel[0])), None)
        if not req: return

        txt = f"=== RINCIAN PENGAJUAN PEMBELIAN (PR) ===\n"
        txt += f"Nomor PR      : {req['request_no']}\n"
        txt += f"Target Supp   : {req.get('supplier_name', '-')}\n"
        txt += f"Tgl Pengajuan : {req['request_date']}\n"
        txt += f"Tgl Kebutuhan : {req['required_date']}\n"
        txt += f"Pemohon       : {req['requester_name']}\n"
        txt += f"Disetujui     : {req['approver_name']}\n"
        txt += f"Status        : {req['status']}\n"
        txt += f"Catatan       : {req['notes']}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<26} {'BARCODE':<14} {'QTY':>6}\n"
        txt += "-" * 50 + "\n"
        for it in req.get("items", []):
            txt += f"{it['product_name'][:25]:<26} {it['barcode']:<14} {it['requested_qty']:>6} {it['unit']}\n"
        txt += "-" * 50 + "\n"
        ReceiptDialog(self, f"Detail PR {req['request_no']}", txt)

    # --- PO Actions ---
    def open_add_po_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Penerbitan Purchase Order (PO Supplier)")
        dlg.geometry("740x560")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📑", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Penerbitan Purchase Order (PO)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Terbitkan Surat Pesanan Resmi PO ke Supplier Mitra",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Row 1: Supplier & Termin
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(r1, text="Pilih Supplier *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        s_vals = [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_supp = ttk.Combobox(r1, values=s_vals, state="readonly", width=30)
        if s_vals: cb_supp.current(0)
        cb_supp.pack(side="left", padx=(6, 12), ipady=2)

        lbl_supp_info = tk.Label(r1, text="", font=(FONT_NAME, 8, "italic"), fg="#0369a1", bg="#ffffff")
        lbl_supp_info.pack(side="left", padx=(0, 15))

        tk.Label(r1, text="Termin Bayar *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_term = ttk.Combobox(r1, values=["CASH", "TEMPO"], state="readonly", width=10)
        cb_term.current(0)
        cb_term.pack(side="left", padx=(6, 0), ipady=2)

        def _on_supp_change(e=None):
            if cb_supp.get():
                s_id = int(cb_supp.get().split()[0])
                supp = next((s for s in self.suppliers if s["id"] == s_id), None)
                if supp:
                    term_days = supp.get("payment_terms_days", 0)
                    pkp_str = "PKP" if supp.get("is_pkp") else "Non-PKP"
                    lbl_supp_info.configure(text=f"({pkp_str} | TOP: {term_days} Hari)")
                    if term_days > 0:
                        cb_term.set("TEMPO")
                    else:
                        cb_term.set("CASH")
        cb_supp.bind("<<ComboboxSelected>>", _on_supp_change)
        _on_supp_change()

        # Row 2: Rujukan PR & Est Kirim
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 8))

        approved_prs = [r for r in self.pr_list if r["status"] == "APPROVED"]
        pr_vals = ["(Tanpa PR - PO Langsung)"] + [f"{r['id']} - {r['request_no']} ({r.get('supplier_name','-')})" for r in approved_prs]
        tk.Label(r2, text="Rujukan PR", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_pr_ref = ttk.Combobox(r2, values=pr_vals, state="readonly", width=32)
        cb_pr_ref.current(0)
        cb_pr_ref.pack(side="left", padx=(6, 15), ipady=2)

        tk.Label(r2, text="Est. Tgl Kirim *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_exp_date = tk.Entry(r2, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=12)
        ent_exp_date.insert(0, date.today().strftime("%Y-%m-%d"))
        ent_exp_date.pack(side="left", padx=(6, 0), ipady=3)

        # Item Selector Row
        sel_row = tk.Frame(card, bg="#f1f5f9", padx=10, pady=8, relief="solid", bd=1)
        sel_row.pack(fill="x", pady=(0, 8))

        tk.Label(sel_row, text="Produk *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(4, 4))
        p_vals = [f"{p['id']} - {p['name']}" for p in self.products]
        cb_prod = ttk.Combobox(sel_row, values=p_vals, state="readonly", width=24)
        if p_vals: cb_prod.current(0)
        cb_prod.pack(side="left", padx=4, ipady=2)

        lbl_po_prod_supp = tk.Label(sel_row, text="Pemasok: -", font=(FONT_NAME, 8, "italic"), fg="#64748b", bg="#f1f5f9")
        lbl_po_prod_supp.pack(side="left", padx=(2, 6))

        tk.Label(sel_row, text="Qty *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(6, 2))
        ent_qty = tk.Entry(sel_row, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=6)
        ent_qty.insert(0, "20")
        ent_qty.pack(side="left", padx=2, ipady=3)

        tk.Label(sel_row, text="Harga Beli *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(6, 2))
        ent_price = tk.Entry(sel_row, font=(FONT_NAME, 10), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=10)
        ent_price.insert(0, "0")
        ent_price.pack(side="left", padx=2, ipady=3)

        def _on_prod_change(e=None):
            if cb_prod.get():
                p_id = int(cb_prod.get().split()[0])
                prod = next((p for p in self.products if p["id"] == p_id), None)
                if prod:
                    lbl_po_prod_supp.configure(text=f"Pemasok: {prod.get('supplier_name', '-')}")
                    ent_price.delete(0, "end")
                    ent_price.insert(0, str(int(float(prod.get("buy_price", 0)))))
        cb_prod.bind("<<ComboboxSelected>>", _on_prod_change)
        _on_prod_change()

        po_items_data = []

        def _on_pr_selected(e=None):
            if cb_pr_ref.current() > 0:
                pr_id = int(cb_pr_ref.get().split()[0])
                pr = next((r for r in self.pr_list if r["id"] == pr_id), None)
                if pr:
                    # Auto-select supplier if PR has supplier_id
                    if pr.get("supplier_id"):
                        for idx_s, s in enumerate(self.suppliers):
                            if s["id"] == pr["supplier_id"]:
                                cb_supp.current(idx_s)
                                _on_supp_change()
                                break
                    po_items_data.clear()
                    for it in pr.get("items", []):
                        po_items_data.append({
                            "product_id": it["product_id"],
                            "name": it["product_name"],
                            "unit": it["unit"],
                            "qty": it["approved_qty"] or it["requested_qty"],
                            "buy_price": it["buy_price"],
                            "subtotal": (it["approved_qty"] or it["requested_qty"]) * it["buy_price"]
                        })
                    _refresh_po_table()

        cb_pr_ref.bind("<<ComboboxSelected>>", _on_pr_selected)

        def _add_po_item():
            if not cb_prod.get(): return
            p_id = int(cb_prod.get().split()[0])
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_qty.get().strip())
                bp = float(ent_price.get().strip())
                if q <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty & Harga Beli harus valid!", parent=dlg)
                return

            po_items_data.append({
                "product_id": p_id,
                "name": prod["name"],
                "unit": prod.get("unit", "PCS"),
                "qty": q,
                "buy_price": bp,
                "subtotal": q * bp
            })
            _refresh_po_table()

        btn_add_line = tk.Button(
            sel_row, text="+ Tambah Item", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=_add_po_item
        )
        btn_add_line.pack(side="left", padx=8)

        # Table
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(0, 4))

        cols = ("no", "name", "qty", "price", "subtotal")
        tree_po_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_po_items.heading("no", text="No.")
        tree_po_items.heading("name", text="Nama Produk")
        tree_po_items.heading("qty", text="Qty Order")
        tree_po_items.heading("price", text="Harga Beli")
        tree_po_items.heading("subtotal", text="Subtotal")

        tree_po_items.column("no", width=35, anchor="center")
        tree_po_items.column("name", width=280, anchor="w")
        tree_po_items.column("qty", width=80, anchor="center")
        tree_po_items.column("price", width=110, anchor="e")
        tree_po_items.column("subtotal", width=120, anchor="e")
        tree_po_items.pack(fill="both", expand=True)

        lbl_total = tk.Label(card, text="Total Estimasi PO: Rp 0", font=(FONT_NAME, 10, "bold"), fg="#0f766e", bg="#ffffff")
        lbl_total.pack(anchor="e", pady=(2, 2))

        def _refresh_po_table():
            for r in tree_po_items.get_children():
                tree_po_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(po_items_data):
                tot += it["subtotal"]
                tree_po_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, it["name"], f"{it['qty']} {it['unit']}",
                    format_rupiah(it["buy_price"]), format_rupiah(it["subtotal"])
                ))
            lbl_total.configure(text=f"Total Estimasi PO: {format_rupiah(tot)}")

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_po = tk.Button(
            bottom_bar, text="Terbitkan Purchase Order (PO)", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save_po.pack(side="right", padx=(0, 8))

        def _submit_po():
            if not po_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang dalam PO masih kosong!", parent=dlg)
                return
            if not cb_supp.get():
                messagebox.showerror("Error", "Pilih Supplier tujuan!", parent=dlg)
                return

            supp_id = int(cb_supp.get().split()[0])
            pr_id = int(cb_pr_ref.get().split()[0]) if cb_pr_ref.current() > 0 else None

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "request_id": pr_id,
                "expected_delivery_date": ent_exp_date.get().strip(),
                "payment_term": cb_term.get(),
                "tax_percent": 0.0,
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
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_po.configure(state="normal", text="Terbitkan Purchase Order (PO)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_po.configure(command=_submit_po)
        center_window(dlg, 740, 560, self.winfo_toplevel())

    def print_selected_po(self):
        sel = self.tree_po.selection()
        if not sel:
            messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dicetak!", parent=self)
            return
        po = next((p for p in self.po_list if p["id"] == int(sel[0])), None)
        if not po: return

        txt = f"==================================================\n"
        txt += f"         SURAT PESANAN / PURCHASE ORDER (PO)     \n"
        txt += f"==================================================\n"
        txt += f"Nomor PO      : {po['po_no']}\n"
        txt += f"Tanggal Order : {po['order_date']}\n"
        txt += f"Est. Kirim    : {po.get('expected_delivery_date', '-')}\n"
        txt += f"Supplier      : {po.get('supplier_name', '-')}\n"
        txt += f"Termin Bayar  : {po.get('payment_term', 'TEMPO')} (Jatuh Tempo: {po.get('payment_due_date', '-')})\n"
        txt += f"Dibuat Oleh   : {po.get('created_by_name', po.get('created_by', 'Admin'))}\n"
        txt += f"Status        : {po['status']}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in po.get("items", []):
            txt += f"{it['product_name'][:20]:<22} {it['ordered_qty']:>6} {it['buy_price']:>10,.0f} {it['subtotal']:>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"GRAND TOTAL   : {format_rupiah(po['grand_total'])}\n"
        txt += "==================================================\n"
        txt += "Harap kirim barang sesuai spesifikasi di atas.\n"
        ReceiptDialog(self, f"Surat Pesanan PO {po['po_no']}", txt)

    def view_selected_po_details(self):
        self.print_selected_po()

    # --- BPB Actions (Penerimaan Barang -> UPDATE STOK) ---
    def open_add_gr_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Penerimaan Barang Supplier (Bukti Penerimaan Barang - BPB)")
        dlg.geometry("760x570")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="📥", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Bukti Penerimaan Barang (BPB)",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Verifikasi Fisik Barang Masuk & Tambah Saldo Stok Otomatis ke Gudang",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Row 1: Pilih PO Rujukan
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 6))

        open_pos = [p for p in self.po_list if p["status"] in ["ORDERED", "PARTIAL_RECEIVED"]]
        po_vals = ["(Penerimaan Langsung Tanpa PO)"] + [f"{p['id']} - {p['po_no']} ({p.get('supplier_name','-')})" for p in open_pos]
        tk.Label(r1, text="Rujukan PO", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_po_ref = ttk.Combobox(r1, values=po_vals, state="readonly", width=30)
        cb_po_ref.current(0)
        cb_po_ref.pack(side="left", padx=(6, 15), ipady=2)

        tk.Label(r1, text="Supplier *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        s_vals = [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_supp = ttk.Combobox(r1, values=s_vals, state="readonly", width=25)
        if s_vals: cb_supp.current(0)
        cb_supp.pack(side="left", padx=(6, 0), ipady=2)

        # Row 2: Surat Jalan & Rak Simpan
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 8))

        tk.Label(r2, text="No. Surat Jalan *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        ent_sj = tk.Entry(r2, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=16)
        ent_sj.insert(0, "SJ-SUP-001")
        ent_sj.pack(side="left", padx=(6, 15), ipady=3)

        tk.Label(r2, text="Rak Tujuan", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        rack_vals = ["(Gudang Belakang Umum)"] + [f"{rk['id']} - {rk['name']}" for rk in self.racks]
        cb_dest_rack = ttk.Combobox(r2, values=rack_vals, state="readonly", width=25)
        cb_dest_rack.current(0)
        cb_dest_rack.pack(side="left", padx=(6, 0), ipady=2)

        # Item Selector Row
        sel_row = tk.Frame(card, bg="#f1f5f9", padx=10, pady=8, relief="solid", bd=1)
        sel_row.pack(fill="x", pady=(0, 8))

        tk.Label(sel_row, text="Produk *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(4, 4))
        p_vals = [f"{p['id']} - {p['name']}" for p in self.products]
        cb_prod = ttk.Combobox(sel_row, values=p_vals, state="readonly", width=24)
        if p_vals: cb_prod.current(0)
        cb_prod.pack(side="left", padx=4, ipady=2)

        lbl_gr_prod_supp = tk.Label(sel_row, text="Pemasok: -", font=(FONT_NAME, 8, "italic"), fg="#64748b", bg="#f1f5f9")
        lbl_gr_prod_supp.pack(side="left", padx=(2, 6))

        def _on_gr_prod_change(e=None):
            if cb_prod.get():
                p_id = int(cb_prod.get().split()[0])
                prod = next((p for p in self.products if p["id"] == p_id), None)
                if prod:
                    lbl_gr_prod_supp.configure(text=f"Pemasok: {prod.get('supplier_name', '-')}")
                    if cb_po_ref.current() == 0 and prod.get("supplier_id"):
                        for idx_s, s in enumerate(self.suppliers):
                            if s["id"] == prod["supplier_id"]:
                                cb_supp.current(idx_s)
                                break
        cb_prod.bind("<<ComboboxSelected>>", _on_gr_prod_change)
        _on_gr_prod_change()

        tk.Label(sel_row, text="Qty Terima *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(6, 2))
        ent_rec_qty = tk.Entry(sel_row, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=6)
        ent_rec_qty.insert(0, "10")
        ent_rec_qty.pack(side="left", padx=2, ipady=3)

        gr_items_data = []

        def _on_po_selected(e=None):
            if cb_po_ref.current() > 0:
                po_id = int(cb_po_ref.get().split()[0])
                po = next((p for p in self.po_list if p["id"] == po_id), None)
                if po:
                    # Set supplier otomatis
                    for idx_s, s in enumerate(self.suppliers):
                        if s["id"] == po["supplier_id"]:
                            cb_supp.current(idx_s)
                            break
                    gr_items_data.clear()
                    for it in po.get("items", []):
                        rem_qty = it.get("remaining_qty", it["ordered_qty"])
                        if rem_qty > 0:
                            gr_items_data.append({
                                "product_id": it["product_id"],
                                "name": it["product_name"],
                                "unit": it["unit"],
                                "qty": rem_qty,
                                "buy_price": it["buy_price"],
                                "subtotal": rem_qty * it["buy_price"]
                            })
                    _refresh_gr_table()

        cb_po_ref.bind("<<ComboboxSelected>>", _on_po_selected)

        def _add_gr_item():
            if not cb_prod.get(): return
            p_id = int(cb_prod.get().split()[0])
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_rec_qty.get().strip())
                if q <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty terima harus bilangan positif!", parent=dlg)
                return

            bp = float(prod.get("buy_price", 0))
            gr_items_data.append({
                "product_id": p_id,
                "name": prod["name"],
                "unit": prod.get("unit", "PCS"),
                "qty": q,
                "buy_price": bp,
                "subtotal": q * bp
            })
            _refresh_gr_table()

        btn_add_line = tk.Button(
            sel_row, text="+ Tambah Item", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=_add_gr_item
        )
        btn_add_line.pack(side="left", padx=8)

        # Table
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(0, 4))

        cols = ("no", "name", "qty", "price", "subtotal")
        tree_gr_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_gr_items.heading("no", text="No.")
        tree_gr_items.heading("name", text="Nama Produk")
        tree_gr_items.heading("qty", text="Qty Diterima")
        tree_gr_items.heading("price", text="Harga Beli")
        tree_gr_items.heading("subtotal", text="Subtotal")

        tree_gr_items.column("no", width=35, anchor="center")
        tree_gr_items.column("name", width=280, anchor="w")
        tree_gr_items.column("qty", width=80, anchor="center")
        tree_gr_items.column("price", width=110, anchor="e")
        tree_gr_items.column("subtotal", width=120, anchor="e")
        tree_gr_items.pack(fill="both", expand=True)

        lbl_total = tk.Label(card, text="Total Nilai BPB: Rp 0", font=(FONT_NAME, 10, "bold"), fg="#059669", bg="#ffffff")
        lbl_total.pack(anchor="e", pady=(2, 2))

        def _refresh_gr_table():
            for r in tree_gr_items.get_children():
                tree_gr_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(gr_items_data):
                tot += it["subtotal"]
                tree_gr_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, it["name"], f"{it['qty']} {it['unit']}",
                    format_rupiah(it["buy_price"]), format_rupiah(it["subtotal"])
                ))
            lbl_total.configure(text=f"Total Nilai BPB: {format_rupiah(tot)}")

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_gr = tk.Button(
            bottom_bar, text="Simpan Penerimaan (BPB)", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save_gr.pack(side="right", padx=(0, 8))

        def _submit_gr():
            if not gr_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diterima masih kosong!", parent=dlg)
                return
            if not cb_supp.get():
                messagebox.showerror("Error", "Pilih Supplier!", parent=dlg)
                return

            po_id = int(cb_po_ref.get().split()[0]) if cb_po_ref.current() > 0 else None
            supp_id = int(cb_supp.get().split()[0])
            dest_rack_id = int(cb_dest_rack.get().split()[0]) if cb_dest_rack.current() > 0 else None

            payload = {
                "po_id": po_id,
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "delivery_note_no": ent_sj.get().strip(),
                "notes": f"Penerimaan BPB dari Supplier",
                "items": [
                    {
                        "product_id": it["product_id"],
                        "rack_shelf_id": dest_rack_id,
                        "received_qty": it["qty"],
                        "buy_price": it["buy_price"]
                    } for it in gr_items_data
                ]
            }

            btn_save_gr.configure(state="disabled", text="Memproses BPB...")
            lbl_loading.configure(text="Sedang mengupdate ProductStock & mencatat Stock Movement...")

            def _task(): return api_client.create_goods_receipt(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_gr.configure(state="normal", text="Simpan Penerimaan (BPB)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_gr.configure(command=_submit_gr)
        center_window(dlg, 760, 570, self.winfo_toplevel())

    def print_selected_gr(self):
        sel = self.tree_gr.selection()
        if not sel:
            messagebox.showinfo("Pilih BPB", "Pilih baris Bukti Penerimaan Barang yang ingin dicetak!", parent=self)
            return
        gr = next((g for g in self.gr_list if g["id"] == int(sel[0])), None)
        if not gr: return

        txt = f"==================================================\n"
        txt += f"        BUKTI PENERIMAAN BARANG (BPB / LPB)       \n"
        txt += f"==================================================\n"
        txt += f"Nomor BPB     : {gr['receipt_no']}\n"
        txt += f"Nomor PO      : {gr.get('po_no', '-')}\n"
        txt += f"Tgl Terima    : {gr['receipt_date']}\n"
        txt += f"Supplier      : {gr.get('supplier_name', '-')}\n"
        txt += f"Surat Jalan   : {gr.get('delivery_note_no', '-')}\n"
        txt += f"Penerima      : {gr.get('received_by', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<20} {'LOKASI':<10} {'QTY':>6} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in gr.get("items", []):
            txt += f"{it['product_name'][:18]:<20} {it['rack_name'][:9]:<10} {it['received_qty']:>6} {it['subtotal']:>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"TOTAL DITERIMA: {format_rupiah(gr['total_amount'])}\n"
        txt += "==================================================\n"
        txt += "Stok telah berhasil diverifikasi dan masuk gudang.\n"
        ReceiptDialog(self, f"Lembar BPB {gr['receipt_no']}", txt)

    def view_selected_gr_details(self):
        self.print_selected_gr()

    # --- Purchase Return Actions (MENGURANGI STOK) ---
    def open_add_ret_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Retur Pembelian Barang ke Supplier")
        dlg.geometry("760x570")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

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
            title_box, text="Retur Pembelian Barang ke Supplier",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pengembalian Barang Rusak/Expired & Pengurangan Stok Gudang",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=20, pady=15, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Row 1: Supplier & Alasan
        r1 = tk.Frame(card, bg="#ffffff")
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(r1, text="Pilih Supplier *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        s_vals = [f"{s['id']} - {s['name']}" for s in self.suppliers]
        cb_supp = ttk.Combobox(r1, values=s_vals, state="readonly", width=28)
        if s_vals: cb_supp.current(0)
        cb_supp.pack(side="left", padx=(6, 15), ipady=2)

        tk.Label(r1, text="Alasan Retur *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_reason = ttk.Combobox(r1, values=["Barang Rusak / Cacat Pabrik", "Barang Kadaluarsa / Expired", "Barang Tidak Sesuai Pesanan", "Kemasan Bocor / Pecah"], state="readonly", width=25)
        cb_reason.current(0)
        cb_reason.pack(side="left", padx=(6, 0), ipady=2)

        # Row 2: Rujukan BPB
        r2 = tk.Frame(card, bg="#ffffff")
        r2.pack(fill="x", pady=(0, 8))

        gr_vals = ["(Retur Bebas / Stok Rusak Toko)"] + [f"{g['id']} - {g['receipt_no']} ({g.get('supplier_name','-')})" for g in self.gr_list]
        tk.Label(r2, text="Rujukan BPB", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").pack(side="left")
        cb_gr_ref = ttk.Combobox(r2, values=gr_vals, state="readonly", width=32)
        cb_gr_ref.current(0)
        cb_gr_ref.pack(side="left", padx=(6, 15), ipady=2)

        # Item Selector Row
        sel_row = tk.Frame(card, bg="#f1f5f9", padx=10, pady=8, relief="solid", bd=1)
        sel_row.pack(fill="x", pady=(0, 8))

        tk.Label(sel_row, text="Produk *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(4, 4))
        p_vals = [f"{p['id']} - {p['name']}" for p in self.products]
        cb_prod = ttk.Combobox(sel_row, values=p_vals, state="readonly", width=25)
        if p_vals: cb_prod.current(0)
        cb_prod.pack(side="left", padx=4, ipady=2)

        lbl_ret_prod_supp = tk.Label(sel_row, text="Pemasok: -", font=(FONT_NAME, 8, "italic"), fg="#64748b", bg="#f1f5f9")
        lbl_ret_prod_supp.pack(side="left", padx=(2, 6))

        def _on_ret_prod_change(e=None):
            if cb_prod.get():
                p_id = int(cb_prod.get().split()[0])
                prod = next((p for p in self.products if p["id"] == p_id), None)
                if prod:
                    lbl_ret_prod_supp.configure(text=f"Pemasok: {prod.get('supplier_name', '-')}")
                    if cb_gr_ref.current() == 0 and prod.get("supplier_id"):
                        for idx_s, s in enumerate(self.suppliers):
                            if s["id"] == prod["supplier_id"]:
                                cb_supp.current(idx_s)
                                break
        cb_prod.bind("<<ComboboxSelected>>", _on_ret_prod_change)
        _on_ret_prod_change()

        tk.Label(sel_row, text="Qty Retur *:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#f1f5f9").pack(side="left", padx=(6, 2))
        ent_ret_qty = tk.Entry(sel_row, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7", width=6)
        ent_ret_qty.insert(0, "1")
        ent_ret_qty.pack(side="left", padx=2, ipady=3)

        ret_items_data = []

        def _on_gr_selected(e=None):
            if cb_gr_ref.current() > 0:
                gr_id = int(cb_gr_ref.get().split()[0])
                gr = next((g for g in self.gr_list if g["id"] == gr_id), None)
                if gr:
                    if gr.get("supplier_id"):
                        for idx_s, s in enumerate(self.suppliers):
                            if s["id"] == gr["supplier_id"]:
                                cb_supp.current(idx_s)
                                break
                    ret_items_data.clear()
                    for it in gr.get("items", []):
                        ret_items_data.append({
                            "product_id": it["product_id"],
                            "name": it["product_name"],
                            "unit": it.get("unit", "PCS"),
                            "qty": it["received_qty"],
                            "buy_price": it["buy_price"],
                            "subtotal": it["received_qty"] * it["buy_price"],
                            "reason": cb_reason.get()
                        })
                    _refresh_ret_table()
        cb_gr_ref.bind("<<ComboboxSelected>>", _on_gr_selected)

        def _add_ret_item():
            if not cb_prod.get(): return
            p_id = int(cb_prod.get().split()[0])
            prod = next((p for p in self.products if p["id"] == p_id), None)
            if not prod: return
            try:
                q = int(ent_ret_qty.get().strip())
                if q <= 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Qty retur harus bilangan positif!", parent=dlg)
                return

            bp = float(prod.get("buy_price", 0))
            ret_items_data.append({
                "product_id": p_id,
                "name": prod["name"],
                "unit": prod.get("unit", "PCS"),
                "qty": q,
                "buy_price": bp,
                "subtotal": q * bp,
                "reason": cb_reason.get()
            })
            _refresh_ret_table()

        btn_add_line = tk.Button(
            sel_row, text="+ Tambah Item", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=_add_ret_item
        )
        btn_add_line.pack(side="left", padx=8)

        # Table
        tbl_frame = tk.Frame(card, bg="#ffffff")
        tbl_frame.pack(fill="both", expand=True, pady=(0, 4))

        cols = ("no", "name", "qty", "price", "subtotal", "reason")
        tree_ret_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=5)
        tree_ret_items.heading("no", text="No.")
        tree_ret_items.heading("name", text="Nama Produk")
        tree_ret_items.heading("qty", text="Qty Retur")
        tree_ret_items.heading("price", text="Harga Beli")
        tree_ret_items.heading("subtotal", text="Subtotal")
        tree_ret_items.heading("reason", text="Alasan")

        tree_ret_items.column("no", width=35, anchor="center")
        tree_ret_items.column("name", width=220, anchor="w")
        tree_ret_items.column("qty", width=70, anchor="center")
        tree_ret_items.column("price", width=95, anchor="e")
        tree_ret_items.column("subtotal", width=105, anchor="e")
        tree_ret_items.column("reason", width=140, anchor="w")
        tree_ret_items.pack(fill="both", expand=True)

        lbl_total = tk.Label(card, text="Total Nilai Retur: Rp 0", font=(FONT_NAME, 10, "bold"), fg="#dc2626", bg="#ffffff")
        lbl_total.pack(anchor="e", pady=(2, 2))

        def _refresh_ret_table():
            for r in tree_ret_items.get_children():
                tree_ret_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(ret_items_data):
                tot += it["subtotal"]
                tree_ret_items.insert("", "end", iid=str(idx), values=(
                    idx + 1, it["name"], f"{it['qty']} {it['unit']}",
                    format_rupiah(it["buy_price"]), format_rupiah(it["subtotal"]),
                    it["reason"]
                ))
            lbl_total.configure(text=f"Total Nilai Retur: {format_rupiah(tot)}")

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.pack(anchor="w", pady=(0, 2))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_ret = tk.Button(
            bottom_bar, text="Proses Retur Pembelian", font=(FONT_NAME, 10, "bold"),
            bg="#dc2626", fg="#ffffff", activebackground="#b91c1c", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save_ret.pack(side="right", padx=(0, 8))

        def _submit_ret():
            if not ret_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diretur masih kosong!", parent=dlg)
                return
            if not cb_supp.get():
                messagebox.showerror("Error", "Pilih Supplier!", parent=dlg)
                return

            supp_id = int(cb_supp.get().split()[0])
            gr_id = int(cb_gr_ref.get().split()[0]) if cb_gr_ref.current() > 0 else None

            payload = {
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "receipt_id": gr_id,
                "reason": cb_reason.get(),
                "notes": f"Retur Pembelian: {cb_reason.get()}",
                "items": [
                    {
                        "product_id": it["product_id"],
                        "return_qty": it["qty"],
                        "buy_price": it["buy_price"],
                        "reason": it["reason"]
                    } for it in ret_items_data
                ]
            }

            btn_save_ret.configure(state="disabled", text="Memproses Retur...")
            lbl_loading.configure(text="Sedang memotong saldo ProductStock & mencatat Retur...")

            def _task(): return api_client.create_purchase_return(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                messagebox.showinfo("Sukses", res["message"], parent=dlg)
                dlg.destroy()
                self.load_all_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_ret.configure(state="normal", text="Proses Retur Pembelian")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_ret.configure(command=_submit_ret)
        center_window(dlg, 760, 570, self.winfo_toplevel())

    def print_selected_ret(self):
        sel = self.tree_ret.selection()
        if not sel:
            messagebox.showinfo("Pilih Retur", "Pilih baris Retur yang ingin dicetak!", parent=self)
            return
        ret = next((r for r in self.ret_list if r["id"] == int(sel[0])), None)
        if not ret: return

        txt = f"==================================================\n"
        txt += f"           NOTA RETUR PEMBELIAN SUPPLIER          \n"
        txt += f"==================================================\n"
        txt += f"Nomor Retur   : {ret['return_no']}\n"
        txt += f"Tgl Retur     : {ret['return_date']}\n"
        txt += f"Supplier      : {ret.get('supplier_name', '-')}\n"
        txt += f"Alasan        : {ret.get('reason', '-')}\n"
        txt += f"Petugas       : {ret.get('processed_by', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in ret.get("items", []):
            txt += f"{it['product_name'][:20]:<22} {it['return_qty']:>6} {it['buy_price']:>10,.0f} {it['subtotal']:>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"TOTAL RETUR   : {format_rupiah(ret['total_amount'])}\n"
        txt += "==================================================\n"
        txt += "Barang telah dipotong dari stok toko.\n"
        ReceiptDialog(self, f"Nota Retur {ret['return_no']}", txt)

    def view_selected_ret_details(self):
        self.print_selected_ret()
