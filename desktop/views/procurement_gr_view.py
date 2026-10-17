import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date
from desktop.locale_id import get_today_wib
from concurrent.futures import ThreadPoolExecutor

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_MODAL_CANVAS,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER, COLOR_YELLOW,
    COLOR_RED, COLOR_RED_HOVER, COLOR_PURPLE, COLOR_PURPLE_HOVER,
    BG_DARK_TEAL, TEXT_EMERALD_LIGHT, COLOR_SKY, TEXT_SKY_ACCENT,
    BG_INFO_CONTAINER, TEXT_INFO, BG_SUCCESS, COLOR_SUCCESS,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    FONT_NAME, format_rupiah, center_window, attach_focus_lifecycle,
    setup_treeview_zebra_striping, get_zebra_tag, scale_dpi
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20,
)
from desktop.design_system import auto_wrap_label
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_cancel
)


class ProcurementGRView(tk.Frame):
    """
    Halaman Terpisah: Penerimaan Barang Supplier (BPB / LPB)
    Fitur:
    - Input & Verifikasi Barang Masuk dari Supplier (Menambah Stok Gudang)
    - Filter Supplier & Pencarian Cepat
    - Rujukan PO / Penerimaan Langsung
    - Alokasi Rak Simpan Gudang
    - Cetak Lembar BPB / LPB
    - Detail Dokumen BPB
    - Tabel Interaktif dengan Pagination
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.racks = []
        self.po_list = []
        self.gr_list = []
        self.gr_total_count = 0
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
            text="PENERIMAAN BARANG SUPPLIER (BPB / LPB)",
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

        # Info Banner
        info = tk.Frame(f, bg=BG_DARK_TEAL, padx=SP_12, pady=SP_6)
        info.pack(fill="x", padx=SP_12, pady=(SP_10, SP_0))
        lbl_info = tk.Label(
            info,
            text=" Bukti Penerimaan Barang (BPB): Saat barang supplier tiba & diverifikasi, saldo stok gudang otomatis bertambah di database.",
            font=(FONT_NAME, 9, "bold"),
            fg=TEXT_EMERALD_LIGHT,
            bg=BG_DARK_TEAL
        )
        lbl_info.pack(anchor="w")
        auto_wrap_label(lbl_info)

        # Toolbar (2 Baris agar responsif pada resolusi 1366x768)
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        tb.pack(fill="x")

        # Baris 1: Tombol Aksi Utama
        tb_actions = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_actions.pack(fill="x", pady=(0, SP_4))

        btn_add = create_btn_success(
            tb_actions, text=" Terima Barang (BPB)", command=self.open_add_gr_dialog
        )
        btn_add.pack(side="left", padx=(0, SP_6))

        self.btn_view = create_btn_primary(
            tb_actions, text="Detail BPB", command=self.view_selected_gr_details
        )
        self.btn_view.pack(side="left", padx=SP_4)
        self.btn_view.configure(state="disabled")

        self.btn_print = create_btn_secondary(
            tb_actions, text="Cetak BPB", command=self.print_selected_gr
        )
        self.btn_print.pack(side="left", padx=SP_4)
        self.btn_print.configure(state="disabled")

        # Baris 2: Filter Data
        tb_filters = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_filters.pack(fill="x")

        tk.Label(tb_filters, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_gr_supp_filter = ttk.Combobox(tb_filters, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_gr_supp_filter.current(0)
        self.cb_gr_supp_filter.pack(side="left", padx=(SP_0, SP_8), ipady=SP_2)
        self.cb_gr_supp_filter.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        tk.Label(tb_filters, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_search_gr = ctk.CTkEntry(
            tb_filters, placeholder_text="No. BPB / No. PO / Surat Jalan...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=170
        )
        self.ent_search_gr.pack(side="left", padx=(SP_0, SP_8))
        self.ent_search_gr.bind("<KeyRelease>", lambda e: self.load_data(reset_page=True))
        attach_focus_lifecycle(self.ent_search_gr)

        btn_reset_gr = create_btn_outline(tb_filters, text="↺ Reset", command=self._reset_gr_filters)
        btn_reset_gr.pack(side="left", padx=(SP_0, SP_10))

        # Pagination (Dipasang lebih dulu ke sisi bawah agar tidak terpotong di layar 1366x768)
        self.paginator_gr = TablePaginator(f, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_gr.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_8))

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=SP_12, pady=SP_4)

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
        self.tree_gr.column("surat_jalan", width=130, anchor="center")
        self.tree_gr.column("receipt_date", width=95, anchor="center")
        self.tree_gr.column("total", width=130, anchor="e")
        self.tree_gr.column("received_by", width=120, anchor="w")
        self.tree_gr.column("notes", width=180, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_gr.yview)
        sb_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree_gr.xview)
        self.tree_gr.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(self.tree_gr)
        self.tree_gr.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_gr.bind("<Double-1>", lambda e: self.view_selected_gr_details())
        self.tree_gr.bind("<<TreeviewSelect>>", lambda e: self._update_gr_action_buttons())

    def _update_gr_action_buttons(self):
        has_sel = bool(self.tree_gr.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_view") and self.btn_view.winfo_exists():
            self.btn_view.configure(state=st)
        if hasattr(self, "btn_print") and self.btn_print.winfo_exists():
            self.btn_print.configure(state=st)

    def _reset_gr_filters(self):
        self.cb_gr_supp_filter.set("Semua Supplier")
        self.ent_search_gr.delete(0, "end")
        self.load_data()

    def _render_gr(self):
        for row in self.tree_gr.get_children():
            self.tree_gr.delete(row)

        if self.paginator_gr.current_page_size_str == "Semua":
            start_num = 0
        else:
            start_num = (self.paginator_gr.current_page - 1) * self.paginator_gr.page_size

        for idx, r in enumerate(self.gr_list):
            self.tree_gr.insert("", "end", iid=str(r["id"]), values=(
                start_num + idx + 1,
                r["receipt_no"],
                r.get("po_no", "-"),
                r.get("supplier_name", "-"),
                r.get("delivery_note_no", "-"),
                r["receipt_date"],
                format_rupiah(r["total_amount"]),
                r.get("received_by", "-"),
                r.get("notes", "-")
            ), tags=(get_zebra_tag(idx),))

        self.paginator_gr.update_pagination(getattr(self, "gr_total_count", len(self.gr_list)))
        self._update_gr_action_buttons()

    def _resolve_supplier_id(self, supplier_label):
        """Ubah label combobox supplier menjadi ID numerik (None bila 'Semua Supplier')."""
        if not supplier_label or supplier_label == "Semua Supplier":
            return None
        head = str(supplier_label).split("-", 1)[0].strip()
        if head.isdigit():
            return int(head)
        return next((s["id"] for s in self.suppliers if s.get("name") == supplier_label), None)

    def load_data(self, reset_page=True):
        """Memuat halaman BPB dari backend (server-side pagination) + data pendukung dialog"""
        if getattr(self, "is_loading", False):
            return
        self.is_loading = True

        if reset_page:
            self.paginator_gr.current_page = 1
        self.paginator_gr.set_loading(True)

        store_id = client_config.get("store_id", 1)
        supp_flt = self.cb_gr_supp_filter.get()
        supp_id = self._resolve_supplier_id(supp_flt)
        q = self.ent_search_gr.get().strip()
        page = self.paginator_gr.current_page
        eff_limit = None if self.paginator_gr.current_page_size_str == "Semua" else self.paginator_gr.page_size

        def _task():
            # Data utama + master supplier diambil paralel; get_suppliers() di-cache (TTL 60s).
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_gr = pool.submit(
                    api_client.get_goods_receipts,
                    store_id=store_id, supplier_id=supp_id, q=q or None,
                    page=page, limit=eff_limit,
                )
                f_supp = pool.submit(api_client.get_suppliers)
                return f_gr.result() or {}, f_supp.result() or []

        def _on_done(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            gr_resp, supp_data = result
            if isinstance(gr_resp, dict):
                self.gr_list = gr_resp.get("items") or []
                self.gr_total_count = gr_resp.get("total_count") or len(self.gr_list)
            elif isinstance(gr_resp, list):
                self.gr_list = gr_resp
                self.gr_total_count = len(self.gr_list)
            else:
                self.gr_list = []
                self.gr_total_count = 0
            self.suppliers = supp_data

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_gr_supp_filter.configure(values=supp_names)
            if self.cb_gr_supp_filter.get() not in supp_names:
                self.cb_gr_supp_filter.set("Semua Supplier")

            self.paginator_gr.set_loading(False)
            self._render_gr()

        def _on_err(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator_gr.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat data BPB: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_gr_dialog(self):
        store_id = client_config.get("store_id", 1)

        # Muat daftar PO terbuka (status ORDERED, PARTIAL_RECEIVED, APPROVED)
        open_pos = [p for p in getattr(self, "po_list", []) if p.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
        if not open_pos:
            try:
                r = api_client.get_purchase_orders(store_id=store_id, limit=500) or []
                items = r.get("items", []) if isinstance(r, dict) else (r if isinstance(r, list) else [])
                fetched = [it for it in items if it.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
                if fetched:
                    self.po_list = fetched
                    open_pos = fetched
            except Exception:
                pass

        if not getattr(self, "suppliers", None):
            try:
                self.suppliers = api_client.get_suppliers() or []
            except Exception:
                self.suppliers = []

        if not getattr(self, "racks", None):
            try:
                self.racks = api_client.get_racks(store_id=store_id) or []
            except Exception:
                self.racks = []

        if not open_pos:
            messagebox.showwarning(
                "Tidak Ada PO Aktif",
                "Tidak ada Purchase Order (PO) aktif yang dapat diterima (Status ORDERED / PARTIAL_RECEIVED / APPROVED)!\n\n"
                "Penerimaan barang (BPB) wajib merujuk ke PO resmi supplier yang telah disetujui.\n"
                "Silakan buat dan terbitkan PO terlebih dahulu di menu Purchase Order.",
                parent=self
            )
            return

        # Sinkronkan dengan filter supplier yang sedang aktif di halaman utama
        supp_flt = self.cb_gr_supp_filter.get() if hasattr(self, "cb_gr_supp_filter") else "Semua Supplier"
        supp_id = self._resolve_supplier_id(supp_flt)
        display_pos = [p for p in open_pos if (not supp_id or p.get("supplier_id") == supp_id)]
        if not display_pos and open_pos:
            display_pos = open_pos

        dlg = tk.Toplevel(self)
        dlg.title("Penerimaan Barang Supplier (BPB)")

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
            title_box, text="Bukti Penerimaan Barang (BPB)",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Catat Masuknya Pasokan Barang dari PO Resmi Supplier ke Stok Umum Gudang",
            font=(FONT_NAME, 9), fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. BOTTOM ACTION BUTTONS (PINNED TO BOTTOM)
        bottom_bar = tk.Frame(dlg, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = create_btn_cancel(
            bottom_bar, text="Batal", size="sm", command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_gr = create_btn_save(
            bottom_bar, text="Simpan Penerimaan (BPB)", size="sm"
        )
        btn_save_gr.pack(side="right", padx=(SP_0, SP_10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Info Frame (Rujukan PO & Data Surat Jalan)
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_10))

        # Row 1: Rujukan PO (Wajib), Tombol Refresh, Supplier PO, Ref. PR
        r1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        r1.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(r1, text="Rujukan PO *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        cb_po_ref = ttk.Combobox(r1, state="readonly", width=38)
        cb_po_ref.pack(side="left", padx=(SP_0, SP_4), ipady=SP_2)

        btn_refresh_pos = create_btn_outline(r1, text="Segarkan", size="sm")
        btn_refresh_pos.pack(side="left", padx=(SP_0, SP_12))

        tk.Label(r1, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=8, anchor="w").pack(side="left")
        ent_supp = tk.Entry(r1, font=(FONT_NAME, 9, "bold"), bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, relief="solid", bd=1, state="readonly", width=22)
        ent_supp.pack(side="left", padx=(SP_0, SP_12), ipady=3)

        tk.Label(r1, text="Ref. PR:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=8, anchor="w").pack(side="left")
        ent_pr = tk.Entry(r1, font=(FONT_NAME, 9, "bold"), bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, relief="solid", bd=1, state="readonly", width=18)
        ent_pr.pack(side="left", ipady=3)

        # Row 2: No Surat Jalan, Tgl Terima, & Penempatan Stok
        r2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        r2.pack(fill="x", pady=(SP_0, SP_2))

        tk.Label(r2, text="No. Surat Jalan *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        ent_sj = tk.Entry(r2, font=(FONT_NAME, 10), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=22)
        ent_sj.insert(0, f"SJ-{get_today_wib().strftime('%Y%m%d')}-01")
        ent_sj.pack(side="left", padx=(SP_0, SP_16), ipady=3)

        tk.Label(r2, text="Tgl Terima *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        ent_rec_date = tk.Entry(r2, font=(FONT_NAME, 10), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=12)
        ent_rec_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        ent_rec_date.pack(side="left", ipady=3)

        btn_cal = create_btn_outline(
            r2, text="Pilih Tgl", size="sm",
            command=lambda: DatePickerModal(dlg, ent_rec_date, ent_rec_date.get(), title="Pilih Tanggal Terima")
        )
        btn_cal.pack(side="left", padx=(SP_2, SP_16))

        # ⚡ PPN-001 (FASE 5): PPN MASUKAN dari faktur pajak supplier.
        tk.Label(r2, text="PPN Masukan (%):", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=15, anchor="w").pack(side="left")
        ent_ppn = tk.Entry(r2, font=(FONT_NAME, 10, "bold"), bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=6, justify="center")
        ent_ppn.insert(0, "0")
        ent_ppn.pack(side="left", padx=(SP_0, SP_4), ipady=3)

        lbl_gr_tax_badge = tk.Label(r2, text="", font=(FONT_NAME, 8, "bold"), bg=BG_INPUT_MUTED)
        lbl_gr_tax_badge.pack(side="left", padx=(SP_0, SP_16))

        tk.Label(r2, text="Penempatan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        lbl_lokasi = tk.Label(r2, text="Stok Umum Gudang (Wajib)", font=(FONT_NAME, 9, "bold"), bg=BG_INFO_CONTAINER, fg=TEXT_INFO, relief="solid", bd=1, padx=SP_6, pady=SP_2)
        lbl_lokasi.pack(side="left")

        # Notice Card
        notice_box = tk.Frame(card, bg=BG_SUCCESS, padx=SP_12, pady=SP_6, relief="solid", bd=1)
        notice_box.pack(fill="x", pady=(SP_0, SP_6))

        lbl_notice = tk.Label(
            notice_box,
            text="Seluruh item berasal dari PO resmi supplier. Klik ganda baris atau tombol ' Ubah Qty Diterima' jika barang yang datang sebagian / parsial.",
            font=(FONT_NAME, 9), fg=COLOR_SUCCESS, bg=BG_SUCCESS
        )
        lbl_notice.pack(anchor="w")
        auto_wrap_label(lbl_notice)

        # Table of BPB items with Scrollbar
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True, pady=(SP_0, SP_4))

        cols = ("no", "barcode", "name", "ordered_qty", "received_qty", "buy_price", "subtotal")
        tree_gr_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_gr_items.heading("no", text="No.")
        tree_gr_items.heading("barcode", text="Barcode")
        tree_gr_items.heading("name", text="Nama Produk")
        tree_gr_items.heading("ordered_qty", text="Qty PO")
        tree_gr_items.heading("received_qty", text="Qty Diterima")
        tree_gr_items.heading("buy_price", text="Harga Satuan (Rp)")
        tree_gr_items.heading("subtotal", text="Total Nilai (Rp)")

        tree_gr_items.column("no", width=35, minwidth=35, anchor="center")
        tree_gr_items.column("barcode", width=120, minwidth=100, anchor="center")
        tree_gr_items.column("name", width=260, minwidth=180, anchor="w")
        tree_gr_items.column("ordered_qty", width=95, minwidth=80, anchor="center")
        tree_gr_items.column("received_qty", width=105, minwidth=85, anchor="center")
        tree_gr_items.column("buy_price", width=120, minwidth=95, anchor="e")
        tree_gr_items.column("subtotal", width=135, minwidth=105, anchor="e")

        sb_gr_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_gr_items.yview)
        sb_gr_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_gr_items.xview)
        tree_gr_items.configure(yscrollcommand=sb_gr_y.set, xscrollcommand=sb_gr_x.set)
        setup_treeview_zebra_striping(tree_gr_items)
        sb_gr_x.pack(side="bottom", fill="x")
        tree_gr_items.pack(side="left", fill="both", expand=True)
        sb_gr_y.pack(side="right", fill="y")

        gr_items_data = []

        def _refresh_gr_table():
            for r in tree_gr_items.get_children():
                tree_gr_items.delete(r)

            subtotal = sum(it["subtotal"] for it in gr_items_data)

            po_id = None
            sel_po_text = cb_po_ref.get() if hasattr(cb_po_ref, "get") else ""
            if sel_po_text and not sel_po_text.startswith("--"):
                try:
                    po_id = int(sel_po_text.split()[0])
                except Exception:
                    po_id = None
            po = next((p for p in self.po_list if p["id"] == po_id), None) if po_id else None
            s = next((x for x in self.suppliers if x["id"] == po.get("supplier_id")), None) if po else None
            is_pkp = bool(s.get("is_pkp", False)) if s else (float(po.get("tax_percent", 0) or 0) > 0 if po else False)

            try:
                tax_rate = float((ent_ppn.get().strip() or "0").replace(",", ".")) if is_pkp else 0.0
            except Exception:
                tax_rate = 12.0 if is_pkp else 0.0

            dpp = 0.0
            tax_amount = 0.0
            for idx, it in enumerate(gr_items_data):
                it_sub = it["subtotal"]
                is_taxable = bool(it.get("is_taxable", True))
                if is_pkp and is_taxable:
                    dpp += it_sub
                    tax_amount += it_sub * (tax_rate / 100.0)

                tax_badge = ""
                if is_pkp:
                    tax_badge = " (PPN)" if is_taxable else " (Bebas PPN)"
                ord_str = f"{it['ordered_qty']} {it['unit']}"
                rec_str = f"{it['received_qty']} {it['unit']}"
                tree_gr_items.insert("", "end", iid=str(idx), values=(
                    idx + 1,
                    it.get("barcode", "-"),
                    f"{it['name']}{tax_badge}",
                    ord_str,
                    rec_str,
                    format_rupiah(it["buy_price"]),
                    format_rupiah(it["subtotal"])
                ), tags=(get_zebra_tag(idx),))

            grand_total = subtotal + tax_amount
            if is_pkp:
                lbl_total.configure(text=f"Subtotal: {format_rupiah(subtotal)} | DPP: {format_rupiah(dpp)} | PPN ({tax_rate:g}%): {format_rupiah(tax_amount)} | Total Tagihan: {format_rupiah(grand_total)}")
            else:
                lbl_total.configure(text=f"Total Nilai BPB (Non-PKP): {format_rupiah(subtotal)}")

        ent_ppn.bind("<KeyRelease>", lambda e: _refresh_gr_table())

        def _on_po_selected(e=None):
            sel_val = cb_po_ref.get() if hasattr(cb_po_ref, "get") else ""
            if not sel_val or sel_val.startswith("--"):
                ent_supp.configure(state="normal")
                ent_supp.delete(0, "end")
                ent_supp.configure(state="readonly")
                ent_pr.configure(state="normal")
                ent_pr.delete(0, "end")
                ent_pr.configure(state="readonly")
                gr_items_data.clear()
                _refresh_gr_table()
                return

            try:
                po_id = int(sel_val.split()[0])
            except Exception:
                return
            po = next((p for p in self.po_list if p["id"] == po_id), None)
            if not po:
                return

            # Lock supplier name in readonly entry
            ent_supp.configure(state="normal")
            ent_supp.delete(0, "end")
            ent_supp.insert(0, po.get("supplier_name", "-"))
            ent_supp.configure(state="readonly")

            # Lock Ref PR in readonly entry
            ent_pr.configure(state="normal")
            ent_pr.delete(0, "end")
            ent_pr.insert(0, po.get("pr_no") or po.get("request_no") or "-")
            ent_pr.configure(state="readonly")

            # Check supplier and tax from PO
            supp_id = po.get("supplier_id")
            s = next((x for x in self.suppliers if x["id"] == supp_id), None) if supp_id else None
            is_pkp = bool(s.get("is_pkp", False)) if s else (float(po.get("tax_percent", 0) or 0) > 0)
            po_tax_pct = float(po.get("tax_percent", 0) or 0)

            ent_ppn.configure(state="normal")
            if is_pkp:
                lbl_gr_tax_badge.configure(text="[PKP - Faktur Pajak]", fg=COLOR_GREEN)
                ent_ppn.delete(0, "end")
                ent_ppn.insert(0, f"{po_tax_pct:g}" if po_tax_pct > 0 else "12.0")
            else:
                lbl_gr_tax_badge.configure(text="[Non-PKP - Bebas PPN (0%)]", fg=TEXT_MUTED)
                ent_ppn.delete(0, "end")
                ent_ppn.insert(0, "0.0")
                ent_ppn.configure(state="disabled")

            # Populate items from PO
            gr_items_data.clear()
            for it in po.get("items", []):
                ord_q = int(it.get("ordered_qty", 0) or 0)
                rec_q = int(it.get("received_qty", 0) or 0)
                rem_q = max(0, ord_q - rec_q)
                default_q = rem_q if rem_q > 0 else ord_q
                b_price = float(it.get("buy_price", 0.0) or 0.0)
                is_taxable = bool(it.get("is_taxable", True))
                gr_items_data.append({
                    "product_id": it["product_id"],
                    "barcode": it.get("barcode", "-"),
                    "name": it.get("product_name", "-"),
                    "unit": it.get("unit", "PCS"),
                    "ordered_qty": ord_q,
                    "received_qty": default_q,
                    "buy_price": b_price,
                    "subtotal": default_q * b_price,
                    "is_taxable": is_taxable
                })
            _refresh_gr_table()

        cb_po_ref.bind("<<ComboboxSelected>>", _on_po_selected)

        active_filtered_pos = []

        def _update_po_options(preferred_po_id=None):
            nonlocal active_filtered_pos
            open_pos = [p for p in getattr(self, "po_list", []) if p.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
            supp_flt = self.cb_gr_supp_filter.get() if hasattr(self, "cb_gr_supp_filter") else "Semua Supplier"
            supp_id = self._resolve_supplier_id(supp_flt)

            if supp_id:
                active_filtered_pos = [p for p in open_pos if p.get("supplier_id") == supp_id]
                if not active_filtered_pos:
                    active_filtered_pos = open_pos
            else:
                active_filtered_pos = open_pos

            if not active_filtered_pos:
                cb_po_ref.configure(values=["-- Tidak Ada PO Aktif --"])
                cb_po_ref.current(0)
                _on_po_selected()
                return

            po_vals = []
            target_idx = 0
            for idx, p in enumerate(active_filtered_pos):
                pr_ref = p.get('pr_no') or p.get('request_no') or '-'
                po_vals.append(f"{p['id']} - {p['po_no']} | {p.get('supplier_name', '-')} (PR: {pr_ref})")
                if preferred_po_id and p.get("id") == preferred_po_id:
                    target_idx = idx

            cb_po_ref.configure(values=po_vals)
            cb_po_ref.current(target_idx)
            _on_po_selected()

        def _do_reload_pos():
            try:
                r = api_client.get_purchase_orders(store_id=store_id, limit=500) or []
                items = r.get("items", []) if isinstance(r, dict) else (r if isinstance(r, list) else [])
                fresh = [it for it in items if it.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
                if fresh:
                    self.po_list = fresh
            except Exception:
                pass
            _update_po_options()

        btn_refresh_pos.configure(command=_do_reload_pos)

        # Edit Qty Diterima Dialog
        def _edit_selected_qty():
            sel = tree_gr_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Item", "Pilih baris produk yang ingin diubah kuantitas diterimanya!", parent=dlg)
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(gr_items_data):
                return
            it = gr_items_data[idx]

            eq_dlg = tk.Toplevel(dlg)
            eq_dlg.title("Ubah Qty Diterima")
            eq_dlg.geometry("380x280")
            eq_dlg.resizable(False, False)
            eq_dlg.configure(bg=BG_SURFACE_CARD)
            try:
                eq_dlg.grab_set()
            except Exception:
                pass
            center_window(eq_dlg, 380, 280, dlg)

            tk.Label(
                eq_dlg, text="Ubah Kuantitas Diterima",
                font=(FONT_NAME, 11, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
            ).pack(pady=(SP_16, SP_4))

            tk.Label(
                eq_dlg, text=it['name'],
                font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD, wraplength=340
            ).pack(pady=(SP_0, SP_10))

            f_inf = tk.Frame(eq_dlg, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="solid", bd=1)
            f_inf.pack(fill="x", padx=SP_20, pady=(SP_0, SP_12))

            tk.Label(f_inf, text=f"Barcode: {it.get('barcode', '-')}", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            tk.Label(f_inf, text=f"Qty Dipesan di PO: {it['ordered_qty']} {it['unit']}", font=(FONT_NAME, 9, "bold"), fg=COLOR_SUCCESS, bg=BG_INPUT_MUTED).pack(anchor="w")
            tk.Label(f_inf, text=f"Harga Beli: {format_rupiah(it['buy_price'])}", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")

            f_in = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD)
            f_in.pack(pady=(SP_0, SP_16))

            tk.Label(f_in, text=f"Qty Datang ({it['unit']}) *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_8))
            ent_new_q = tk.Entry(f_in, font=(FONT_NAME, 11, "bold"), width=10, relief="solid", bd=1, justify="center")
            ent_new_q.insert(0, str(it['received_qty']))
            ent_new_q.pack(side="left")
            ent_new_q.focus_set()
            ent_new_q.select_range(0, "end")

            def _save_qty():
                val = ent_new_q.get().strip()
                if not val.isdigit():
                    messagebox.showerror("Error", "Kuantitas diterima harus berupa angka bulat positif!", parent=eq_dlg)
                    return
                nq = int(val)
                if nq < 0:
                    messagebox.showerror("Error", "Kuantitas tidak boleh negatif!", parent=eq_dlg)
                    return
                if nq > it['ordered_qty']:
                    if not messagebox.askyesno(
                        "Kuantitas Melebihi PO",
                        f"Qty diterima ({nq} {it['unit']}) melebihi Qty yang dipesan di PO ({it['ordered_qty']} {it['unit']})!\n\n"
                        "Apakah Anda yakin ingin menerima kelebihan kuantitas ini?",
                        parent=eq_dlg
                    ):
                        return

                it['received_qty'] = nq
                it['subtotal'] = nq * it['buy_price']
                _refresh_gr_table()
                eq_dlg.destroy()

            f_btn = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD)
            f_btn.pack()

            create_btn_save(
                f_btn, text="Simpan Qty", size="sm", command=_save_qty
            ).pack(side="left", padx=SP_4)

            create_btn_cancel(
                f_btn, text="Batal", size="sm", command=eq_dlg.destroy
            ).pack(side="left", padx=SP_4)

            eq_dlg.bind("<Return>", lambda e: _save_qty())
            eq_dlg.bind("<Escape>", lambda e: eq_dlg.destroy())

        tree_gr_items.bind("<Double-1>", lambda e: _edit_selected_qty())

        def _remove_gr_item():
            sel = tree_gr_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Baris", "Pilih baris produk yang tidak dikirim / tidak datang!", parent=dlg)
                return
            idx = int(sel[0])
            if 0 <= idx < len(gr_items_data):
                item_name = gr_items_data[idx]['name']
                if messagebox.askyesno(
                    "Konfirmasi Hapus",
                    f"Hapus '{item_name}' dari bukti penerimaan barang ini?\n"
                    "(Gunakan ini jika barang dari PO tersebut memang belum/tidak dikirim pada pengiriman ini).",
                    parent=dlg
                ):
                    del gr_items_data[idx]
                    _refresh_gr_table()

        tbl_ctrl = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_ctrl.pack(fill="x", pady=(SP_2, SP_2))

        btn_edit_item = create_btn_primary(
            tbl_ctrl, text="Ubah Qty Diterima", size="sm", command=_edit_selected_qty
        )
        btn_edit_item.pack(side="left", padx=(SP_0, SP_6))

        btn_del_item = create_btn_danger(
            tbl_ctrl, text="Hapus Baris (Tidak Dikirim)", size="sm", command=_remove_gr_item
        )
        btn_del_item.pack(side="left", padx=(SP_0, SP_6))

        btn_reset_item = create_btn_secondary(
            tbl_ctrl, text="Muat Ulang Sesuai PO", size="sm", command=_on_po_selected
        )
        btn_reset_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        lbl_loading.pack(side="left", padx=SP_10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Nilai BPB: Rp 0", font=(FONT_NAME, 11, "bold"), fg=COLOR_SUCCESS, bg=BG_SURFACE_CARD)
        lbl_total.pack(side="right")

        # Inisialisasi daftar PO
        _update_po_options()

        def _submit_gr():
            sel_po_text = cb_po_ref.get()
            if not sel_po_text or sel_po_text.startswith("--"):
                messagebox.showerror("Error", "Pilih rujukan Purchase Order (PO) yang valid!", parent=dlg)
                return

            try:
                po_id = int(sel_po_text.split()[0])
            except Exception:
                po_id = None
            po = next((p for p in self.po_list if p["id"] == po_id), None) if po_id else None
            if not po:
                messagebox.showerror("Error", "Data PO tidak ditemukan!", parent=dlg)
                return

            if not ent_sj.get().strip():
                messagebox.showwarning("Peringatan", "Nomor Surat Jalan dari supplier wajib diisi!", parent=dlg)
                ent_sj.focus_set()
                return

            if not gr_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diterima tidak boleh kosong!\nKlik 'Muat Ulang Sesuai PO' jika daftar kosong.", parent=dlg)
                return

            active_items = [it for it in gr_items_data if it["received_qty"] > 0]
            if not active_items:
                messagebox.showwarning("Peringatan", "Minimal ada 1 barang yang memiliki Kuantitas Diterima > 0!", parent=dlg)
                return

            supp_id = po.get("supplier_id")
            rec_date_str = ent_rec_date.get().strip() or get_today_wib().strftime("%Y-%m-%d")

            # ⚡ PPN-001 (FASE 5): tarif PPN masukan dari faktur pajak supplier
            try:
                ppn_pct = float((ent_ppn.get().strip() or "0").replace(",", "."))
            except ValueError:
                ppn_pct = 0.0
            if ppn_pct < 0:
                ppn_pct = 0.0

            payload = {
                "po_id": po_id,
                "store_id": client_config.get("store_id", 1),
                "supplier_id": supp_id,
                "delivery_note_no": ent_sj.get().strip(),
                "receipt_date": rec_date_str,
                "tax_percent": ppn_pct,
                "notes": f"Penerimaan BPB dari PO #{po.get('po_no', '-')}",
                "items": [
                    {
                        "product_id": it["product_id"],
                        "rack_shelf_id": None,  # Default Wajib Stok Umum Gudang!
                        "received_qty": it["received_qty"],
                        "buy_price": it["buy_price"]
                    } for it in active_items
                ]
            }

            btn_save_gr.configure(state="disabled", text="Memproses BPB...")
            lbl_loading.configure(text="Sedang mengupdate ProductStock & mencatat Stock Movement...")

            def _task(): return api_client.create_goods_receipt(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return

                # Kirim Notifikasi Telegram Penerimaan Barang (BPB)
                try:
                    from desktop.telegram_notifier import send_goods_receipt_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    rcv_by = "-"
                    if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        rcv_by = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Staff Gudang")
                    
                    gr_info = res.get("goods_receipt", {}) if isinstance(res, dict) else {}
                    rcpt_no = gr_info.get("receipt_no") or res.get("receipt_no", "BPB-Baru")
                    tot_val = sum(float(it.get("received_qty", 0)) * float(it.get("buy_price", 0)) for it in active_items)

                    send_goods_receipt_notification(
                        store_name=store_name,
                        receipt_no=str(rcpt_no),
                        po_no=str(po.get("po_no", "-")),
                        delivery_note=str(ent_sj.get().strip()),
                        supplier_name=str(po.get("supplier_name", "-")),
                        received_by=rcv_by,
                        items_summary=[{
                            "name": it.get("product_name") or f"Produk #{it['product_id']}",
                            "qty": it.get("received_qty", 0),
                            "unit": it.get("unit", "PCS"),
                            "subtotal": float(it.get("received_qty", 0)) * float(it.get("buy_price", 0))
                        } for it in active_items],
                        total_amount=tot_val
                    )
                except Exception as tg_err:
                    print(f"[Telegram BPB Error]: {tg_err}")

                messagebox.showinfo("Sukses", res.get("message", "Penerimaan BPB berhasil disimpan!"), parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_gr.configure(state="normal", text="Simpan Penerimaan (BPB)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_gr.configure(command=_submit_gr)
        center_window(dlg, 980, 680, getattr(self, "main_app", None) or self.winfo_toplevel())

    def print_selected_gr(self, target_gr=None):
        if target_gr:
            gr = target_gr
        else:
            sel = self.tree_gr.selection()
            if not sel:
                messagebox.showinfo("Pilih BPB", "Pilih baris Bukti Penerimaan Barang yang ingin dicetak!", parent=self)
                return
            gr = next((g for g in self.gr_list if g["id"] == int(sel[0])), None)
            if not gr: return

        subtotal = float(gr.get("total_amount", 0) or sum(float(it.get("subtotal", 0) or 0) for it in gr.get("items", [])))
        dpp = float(gr.get("dpp", 0) or 0)
        tax_amt = float(gr.get("tax_amount", 0) or 0)
        tax_pct = float(gr.get("tax_percent", 0) or 0)
        g_total = subtotal + tax_amt

        txt = f"==================================================\n"
        txt += f"        BUKTI PENERIMAAN BARANG (BPB / LPB)       \n"
        txt += f"==================================================\n"
        txt += f"Nomor BPB     : {gr.get('receipt_no', '-')}\n"
        txt += f"Nomor PO      : {gr.get('po_no', '-')}\n"
        txt += f"Tgl Terima    : {gr.get('receipt_date', '-')}\n"
        txt += f"Supplier      : {gr.get('supplier_name', '-')}\n"
        txt += f"Surat Jalan   : {gr.get('delivery_note_no', '-')}\n"
        txt += f"Penerima      : {gr.get('received_by', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<20} {'LOKASI':<10} {'QTY':>6} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in gr.get("items", []):
            qty_str = f"{it.get('received_qty', 0)} {it.get('unit', '')}".strip()
            txt += f"{it.get('product_name', '-')[:18]:<20} {it.get('rack_name', '-')[:9]:<10} {qty_str:>6} {it.get('subtotal', 0):>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"Subtotal      : {format_rupiah(subtotal):>34}\n"
        if tax_amt > 0 or dpp > 0:
            txt += f"DPP (BKP)     : {format_rupiah(dpp):>34}\n"
            txt += f"PPN ({tax_pct:g}%)     : {format_rupiah(tax_amt):>34}\n"
            txt += f"TOTAL TAGIHAN : {format_rupiah(g_total):>34}\n"
        else:
            txt += f"TOTAL DITERIMA: {format_rupiah(subtotal):>34}\n"
        txt += "==================================================\n"
        txt += "Stok telah berhasil diverifikasi dan masuk gudang.\n"
        ReceiptDialog(self, f"Lembar BPB {gr.get('receipt_no', '-')}", txt)

    def view_selected_gr_details(self):
        sel = self.tree_gr.selection()
        if not sel:
            messagebox.showinfo("Pilih BPB", "Pilih baris Bukti Penerimaan Barang yang ingin dilihat detailnya!", parent=self)
            return
        gr = next((g for g in self.gr_list if g["id"] == int(sel[0])), None)
        if not gr: return
        self.open_view_gr_detail_dialog(gr)

    def open_view_gr_detail_dialog(self, gr):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Penerimaan Barang - {gr.get('receipt_no', '-')}")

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
            header, text="Daftar", font=(FONT_NAME, 16),
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Detail Bukti Penerimaan Barang: {gr.get('receipt_no', '-')}",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian Dokumen Penerimaan Barang (BPB / LPB) Masuk Gudang",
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
            bottom_bar, text="Cetak Lembar BPB", size="sm",
            command=lambda: self.print_selected_gr(gr)
        )
        btn_print_inside.pack(side="right", padx=(SP_0, SP_10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_16, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Info Frame (3 columns grid)
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_10))

        info_frame.columnconfigure(0, weight=1)
        info_frame.columnconfigure(1, weight=1)
        info_frame.columnconfigure(2, weight=1)

        # Column 1: BPB, PO, Tgl Terima
        col1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col1.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))

        c1_r1 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r1.pack(fill="x", pady=SP_2)
        tk.Label(c1_r1, text="Nomor BPB:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1, text=gr.get("receipt_no", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r2 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r2.pack(fill="x", pady=SP_2)
        tk.Label(c1_r2, text="Nomor PO:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r2, text=gr.get("po_no", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r3 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r3.pack(fill="x", pady=SP_2)
        tk.Label(c1_r3, text="Tgl Terima:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r3, text=gr.get("receipt_date", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Column 2: Supplier, Surat Jalan, Catatan
        col2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col2.grid(row=0, column=1, sticky="nsew", padx=(SP_0, SP_16))

        c2_r1 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r1.pack(fill="x", pady=SP_2)
        tk.Label(c2_r1, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r1, text=gr.get("supplier_name", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c2_r2 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r2.pack(fill="x", pady=SP_2)
        tk.Label(c2_r2, text="Surat Jalan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r2, text=gr.get("delivery_note_no", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c2_r3 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r3.pack(fill="x", pady=SP_2)
        tk.Label(c2_r3, text="Catatan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r3, text=gr.get("notes", "-"), font=(FONT_NAME, 9, "italic"), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Column 3: Penerima
        col3 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col3.grid(row=0, column=2, sticky="nsew")

        c3_r1 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        c3_r1.pack(fill="x", pady=SP_2)
        tk.Label(c3_r1, text="Penerima:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c3_r1, text=gr.get("received_by", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Rekapan Summary Box
        items = gr.get("items", [])
        total_items_count = len(items)
        total_qty = sum(int(it.get("received_qty", 0) or 0) for it in items)
        unit_counts = {}
        for it in items:
            u = it.get("unit", "PCS")
            unit_counts[u] = unit_counts.get(u, 0) + int(it.get("received_qty", 0) or 0)
        unit_summary_str = ", ".join([f"{qty} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty} Unit"

        subtotal_val = float(gr.get('total_amount', 0) or sum(float(it.get('subtotal', 0) or 0) for it in items))
        dpp_val = float(gr.get('dpp', 0) or 0)
        tax_amt_val = float(gr.get('tax_amount', 0) or 0)
        tax_pct_val = float(gr.get('tax_percent', 0) or 0)
        grand_total_val = subtotal_val + tax_amt_val

        recap_box = tk.Frame(card, bg=BG_SUCCESS, padx=SP_16, pady=SP_8, relief="solid", bd=1)
        recap_box.pack(fill="x", pady=(SP_0, SP_10))

        tk.Label(
            recap_box,
            text=f"REKAPAN PENERIMAAN: {total_items_count} Macam Produk | Total Diterima: {unit_summary_str}",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_SUCCESS, bg=BG_SUCCESS
        ).pack(side="left")

        if tax_amt_val > 0 or dpp_val > 0:
            summary_tot_str = f"Subtotal: {format_rupiah(subtotal_val)}  |  DPP: {format_rupiah(dpp_val)}  |  PPN ({tax_pct_val:g}%): {format_rupiah(tax_amt_val)}  |  Total Tagihan: {format_rupiah(grand_total_val)}"
        else:
            summary_tot_str = f"Total Nilai BPB (Non-PKP): {format_rupiah(subtotal_val)}"

        tk.Label(
            recap_box,
            text=summary_tot_str,
            font=(FONT_NAME, 10, "bold"), fg=COLOR_SUCCESS, bg=BG_SUCCESS
        ).pack(side="right")

        # Table of Items
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "rack", "qty", "price", "subtotal")
        tree_dtl = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_dtl.heading("no", text="No.")
        tree_dtl.heading("barcode", text="Barcode")
        tree_dtl.heading("name", text="Nama Produk")
        tree_dtl.heading("rack", text="Lokasi Rak")
        tree_dtl.heading("qty", text="Qty Diterima")
        tree_dtl.heading("price", text="Harga Beli")
        tree_dtl.heading("subtotal", text="Subtotal")

        tree_dtl.column("no", width=40, minwidth=40, anchor="center")
        tree_dtl.column("barcode", width=120, minwidth=100, anchor="center")
        tree_dtl.column("name", width=250, minwidth=180, anchor="w")
        tree_dtl.column("rack", width=110, minwidth=90, anchor="center")
        tree_dtl.column("qty", width=100, minwidth=80, anchor="center")
        tree_dtl.column("price", width=120, minwidth=90, anchor="e")
        tree_dtl.column("subtotal", width=140, minwidth=100, anchor="e")

        sb_dtl_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_dtl.yview)
        sb_dtl_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_dtl.xview)
        tree_dtl.configure(yscrollcommand=sb_dtl_y.set, xscrollcommand=sb_dtl_x.set)
        setup_treeview_zebra_striping(tree_dtl)
        sb_dtl_x.pack(side="bottom", fill="x")
        tree_dtl.pack(side="left", fill="both", expand=True)
        sb_dtl_y.pack(side="right", fill="y")

        for idx, it in enumerate(items):
            qty_str = f"{it.get('received_qty', 0)} {it.get('unit', 'PCS')}"
            tree_dtl.insert("", "end", values=(
                idx + 1,
                it.get("barcode", "-"),
                it.get("product_name", "-"),
                it.get("rack_name", "-"),
                qty_str,
                format_rupiah(it.get("buy_price", 0)),
                format_rupiah(it.get("subtotal", 0))
            ), tags=(get_zebra_tag(idx),))


# Aliases
GoodsReceiptView = ProcurementGRView
