import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from concurrent.futures import ThreadPoolExecutor

from desktop.styles import (
    BG_DARK_RED,
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_HEADER,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_RED,
    COLOR_SKY,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_RED_LIGHT,
    TEXT_SECONDARY,
    TEXT_SKY_ACCENT,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20,
)
from desktop.design_system import auto_wrap_label
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_cancel
)
from desktop.views.view_mixins import SupplierResolverMixin, SearchDebounceMixin


class ProcurementReturnView(SupplierResolverMixin, SearchDebounceMixin, tk.Frame):
    """
    Halaman Terpisah: Retur Pembelian ke Supplier (Purchase Return)
    Fitur:
    - Input & Verifikasi Retur Barang Cacat/Expired (Memotong Saldo Stok Toko)
    - Filter Supplier & Pencarian Cepat
    - Rujukan BPB / Retur Langsung
    - Cetak Nota Retur Pembelian
    - Detail Dokumen Retur
    - Tabel Interaktif dengan Pagination
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.gr_list = None
        self.ret_list = []
        self.ret_total_count = 0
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
            text="RETUR PEMBELIAN KE SUPPLIER (PURCHASE RETURN)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(side="left")

        btn_refresh = create_btn_secondary(
            head_row, text="Segarkan Data", command=self.load_data
        )
        btn_refresh.pack(side="right")

        # 2. Main Content Card
        main_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True)

        f = main_card

        # Info Box
        info = tk.Frame(f, bg=BG_DARK_RED, padx=SP_12, pady=SP_6)
        info.pack(fill="x", padx=SP_12, pady=(SP_10, SP_0))
        lbl_info = tk.Label(
            info,
            text="Retur Pembelian: Jika ada barang cacat/rusak/expired saat penerimaan, proses retur ini OTOMATIS MENGURANGI STOK & mencatat riwayat retur.",
            font=(FONT_NAME, 9, "bold"),
            fg=TEXT_RED_LIGHT,
            bg=BG_DARK_RED
        )
        lbl_info.pack(anchor="w")
        auto_wrap_label(lbl_info)

        # Toolbar (2 Baris agar responsif pada resolusi 1366x768)
        tb = tk.Frame(f, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        tb.pack(fill="x")

        # Baris 1: Tombol Aksi Utama
        tb_actions = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_actions.pack(fill="x", pady=(0, SP_4))

        btn_add = create_btn_danger(
            tb_actions, text="Proses Retur", command=self.open_add_ret_dialog
        )
        btn_add.pack(side="left", padx=(0, SP_6))

        self.btn_view = create_btn_primary(
            tb_actions, text="Detail Retur", command=self.view_selected_ret_details
        )
        self.btn_view.pack(side="left", padx=SP_4)
        self.btn_view.configure(state="disabled")

        self.btn_print = create_btn_secondary(
            tb_actions, text="Cetak Retur", command=self.print_selected_ret
        )
        self.btn_print.pack(side="left", padx=SP_4)
        self.btn_print.configure(state="disabled")

        # Baris 2: Filter Data
        tb_filters = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_filters.pack(fill="x")

        tk.Label(tb_filters, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_ret_supp_filter = ttk.Combobox(tb_filters, values=["Semua Supplier"], state="readonly", width=18)
        self.cb_ret_supp_filter.current(0)
        self.cb_ret_supp_filter.pack(side="left", padx=(SP_0, SP_8), ipady=SP_2)
        self.cb_ret_supp_filter.bind("<<ComboboxSelected>>", lambda e: self.load_data(reset_page=True))

        tk.Label(tb_filters, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.ent_search_ret = ctk.CTkEntry(
            tb_filters, placeholder_text="No. Retur / Alasan / Supplier...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=170
        )
        self.ent_search_ret.pack(side="left", padx=(SP_0, SP_8))
        self.ent_search_ret.bind("<KeyRelease>", lambda e: self._debounce_search(lambda: self.load_data(reset_page=True)))
        attach_focus_lifecycle(self.ent_search_ret)

        btn_reset_ret = create_btn_secondary(tb_filters, text="↺ Reset", size="sm", command=self._reset_ret_filters)
        btn_reset_ret.pack(side="left", padx=(SP_0, SP_10))

        # Pagination (Dipasang lebih dulu ke sisi bawah agar tidak terpotong di layar 1366x768)
        self.paginator_ret = TablePaginator(f, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_ret.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_8))

        # Table
        tbl_box = tk.Frame(f, bg=BG_SURFACE_CARD)
        tbl_box.pack(fill="both", expand=True, padx=SP_12, pady=SP_4)

        cols = ("no", "return_no", "supplier", "return_date", "total", "tax", "grand_total", "reason", "processed_by", "notes")
        self.tree_ret = ttk.Treeview(tbl_box, columns=cols, show="headings", height=12)
        self.tree_ret.heading("no", text="No.")
        self.tree_ret.heading("return_no", text="Nomor Retur")
        self.tree_ret.heading("supplier", text="Supplier")
        self.tree_ret.heading("return_date", text="Tgl Retur")
        self.tree_ret.heading("total", text="DPP (Nilai Barang)")
        self.tree_ret.heading("tax", text="PPN Masukan Retur")
        self.tree_ret.heading("grand_total", text="Grand Total")
        self.tree_ret.heading("reason", text="Alasan Retur")
        self.tree_ret.heading("processed_by", text="Petugas Retur")
        self.tree_ret.heading("notes", text="Catatan")

        self.tree_ret.column("no", width=35, anchor="center")
        self.tree_ret.column("return_no", width=130, anchor="center")
        self.tree_ret.column("supplier", width=160, anchor="w")
        self.tree_ret.column("return_date", width=90, anchor="center")
        self.tree_ret.column("total", width=115, anchor="e")
        self.tree_ret.column("tax", width=115, anchor="e")
        self.tree_ret.column("grand_total", width=115, anchor="e")
        self.tree_ret.column("reason", width=150, anchor="w")
        self.tree_ret.column("processed_by", width=110, anchor="w")
        self.tree_ret.column("notes", width=150, anchor="w")

        sb = ttk.Scrollbar(tbl_box, orient="vertical", command=self.tree_ret.yview)
        sb_x = ttk.Scrollbar(tbl_box, orient="horizontal", command=self.tree_ret.xview)
        self.tree_ret.configure(yscrollcommand=sb.set, xscrollcommand=sb_x.set)
        setup_treeview_zebra_striping(self.tree_ret)
        self.tree_ret.pack(fill="both", expand=True, side="left")
        sb.pack(fill="y", side="right")

        self.tree_ret.bind("<Double-1>", lambda e: self.view_selected_ret_details())
        self.tree_ret.bind("<<TreeviewSelect>>", lambda e: self._update_ret_action_buttons())

    def _update_ret_action_buttons(self):
        has_sel = bool(self.tree_ret.selection())
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_view") and self.btn_view.winfo_exists():
            self.btn_view.configure(state=st)
        if hasattr(self, "btn_print") and self.btn_print.winfo_exists():
            self.btn_print.configure(state=st)

    def _reset_ret_filters(self):
        self.cb_ret_supp_filter.set("Semua Supplier")
        self.ent_search_ret.delete(0, "end")
        self.load_data()

    def _render_ret(self):
        for row in self.tree_ret.get_children():
            self.tree_ret.delete(row)

        if self.paginator_ret.current_page_size_str == "Semua":
            start_num = 0
        else:
            start_num = (self.paginator_ret.current_page - 1) * self.paginator_ret.page_size

        for idx, r in enumerate(self.ret_list):
            tot_amt = float(r.get("total_amount", 0.0) or 0.0)
            tax_amt = float(r.get("tax_amount", 0.0) or 0.0)
            g_tot = float(r.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
            self.tree_ret.insert("", "end", iid=str(r["id"]), values=(
                start_num + idx + 1,
                r["return_no"],
                r.get("supplier_name", "-"),
                r["return_date"],
                format_rupiah(tot_amt),
                format_rupiah(tax_amt) if tax_amt > 0 else "-",
                format_rupiah(g_tot),
                r.get("reason", "-"),
                r.get("processed_by", "-"),
                r.get("notes", "-")
            ), tags=(get_zebra_tag(idx),))
        self.paginator_ret.update_pagination(getattr(self, "ret_total_count", len(self.ret_list)))
        self._update_ret_action_buttons()



    def load_data(self, reset_page=True):
        """Memuat halaman retur dari backend (server-side pagination) + data pendukung dialog"""
        if getattr(self, "is_loading", False):
            return
        self.is_loading = True

        if reset_page:
            self.paginator_ret.current_page = 1
        self.paginator_ret.set_loading(True)

        store_id = client_config.get("store_id", 1)
        supp_flt = self.cb_ret_supp_filter.get()
        supp_id = self._resolve_supplier_id(supp_flt)
        q = self.ent_search_ret.get().strip()
        page = self.paginator_ret.current_page
        eff_limit = None if self.paginator_ret.current_page_size_str == "Semua" else self.paginator_ret.page_size

        def _task():
            # Data utama + master supplier diambil paralel; get_suppliers() di-cache (TTL 60s).
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_ret = pool.submit(
                    api_client.get_purchase_returns,
                    store_id=store_id, supplier_id=supp_id, q=q or None,
                    page=page, limit=eff_limit,
                )
                f_supp = pool.submit(api_client.get_suppliers)
                return f_ret.result() or {}, f_supp.result() or []

        def _on_done(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            ret_resp, supp_data = result
            if isinstance(ret_resp, dict):
                self.ret_list = ret_resp.get("items") or []
                self.ret_total_count = ret_resp.get("total_count") or len(self.ret_list)
            elif isinstance(ret_resp, list):
                self.ret_list = ret_resp
                self.ret_total_count = len(self.ret_list)
            else:
                self.ret_list = []
                self.ret_total_count = 0
            self.suppliers = supp_data
            self.products = []

            supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
            self.cb_ret_supp_filter.configure(values=supp_names)
            if self.cb_ret_supp_filter.get() not in supp_names:
                self.cb_ret_supp_filter.set("Semua Supplier")

            self.paginator_ret.set_loading(False)
            self._render_ret()

        def _on_err(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator_ret.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat data Retur Pembelian: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def open_add_ret_dialog(self):
        store_id = client_config.get("store_id", 1)
        if getattr(self, "gr_list", None) is None:
            def _fetch():
                res = api_client.get_goods_receipts(store_id=store_id, limit=200) or []
                if isinstance(res, dict):
                    return res.get("items") or []
                return res if isinstance(res, list) else []

            def _on_done(items):
                if not self.winfo_exists():
                    return
                self.gr_list = items
                if not self.gr_list:
                    messagebox.showwarning(
                        "Tidak Ada BPB",
                        "Tidak ada data Bukti Penerimaan Barang (BPB) yang tersedia untuk diretur!\n\n"
                        "Retur pembelian wajib merujuk ke dokumen BPB resmi dari supplier.\n"
                        "Silakan catat penerimaan barang (BPB) terlebih dahulu di menu Penerimaan Barang.",
                        parent=self
                    )
                    return
                self.open_add_ret_dialog()

            def _on_err(err):
                if self.winfo_exists():
                    messagebox.showerror("Error", f"Gagal memuat data BPB: {err}", parent=self)

            run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)
            return

        if not self.gr_list:
            messagebox.showwarning(
                "Tidak Ada BPB",
                "Tidak ada data Bukti Penerimaan Barang (BPB) yang tersedia untuk diretur!\n\n"
                "Retur pembelian wajib merujuk ke dokumen BPB resmi dari supplier.\n"
                "Silakan catat penerimaan barang (BPB) terlebih dahulu di menu Penerimaan Barang.",
                parent=self
            )
            return

        dlg = tk.Toplevel(self)
        dlg.title("Retur Pembelian Barang ke Supplier")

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
            title_box, text="Retur Pembelian Barang ke Supplier",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Pengembalian Barang Rusak / Expired ke Supplier Berdasarkan Dokumen BPB Resmi",
            font=(FONT_NAME, 9), fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. BOTTOM ACTION BUTTONS (PINNED TO BOTTOM FIRST)
        bottom_bar = tk.Frame(dlg, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = create_btn_cancel(
            bottom_bar, text="Batal", size="sm", command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_ret = create_btn_danger(
            bottom_bar, text="Proses Retur Pembelian", size="sm"
        )
        btn_save_ret.pack(side="right", padx=(SP_0, SP_10))

        # 3. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Info Frame: Rujukan BPB & Supplier
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_10))

        # Row 1: Rujukan BPB & Supplier (Terkunci)
        r1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        r1.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(r1, text="Rujukan BPB *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        gr_vals = [f"{g['id']} - {g['receipt_no']} ({g.get('supplier_name', '-')})" for g in self.gr_list]
        cb_gr_ref = ttk.Combobox(r1, values=gr_vals, state="readonly", width=36)
        cb_gr_ref.current(0)
        cb_gr_ref.pack(side="left", padx=(SP_0, SP_16), ipady=SP_2)

        tk.Label(r1, text="Supplier (Terkunci):", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=16, anchor="w").pack(side="left")
        ent_supp = tk.Entry(r1, font=(FONT_NAME, 10, "bold"), bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, relief="solid", bd=1, state="readonly", width=36)
        ent_supp.pack(side="left", ipady=3)

        # Row 2: No Surat Jalan, Tgl BPB, & Alasan Utama Retur
        r2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        r2.pack(fill="x", pady=(SP_0, SP_2))

        tk.Label(r2, text="No. Surat Jalan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        ent_sj = tk.Entry(r2, font=(FONT_NAME, 9), bg=BG_MODAL_CANVAS, fg=TEXT_MUTED, relief="solid", bd=1, state="readonly", width=18)
        ent_sj.pack(side="left", padx=(SP_0, SP_16), ipady=3)

        tk.Label(r2, text="Tgl BPB:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=8, anchor="w").pack(side="left")
        ent_gr_date = tk.Entry(r2, font=(FONT_NAME, 9), bg=BG_MODAL_CANVAS, fg=TEXT_MUTED, relief="solid", bd=1, state="readonly", width=12)
        ent_gr_date.pack(side="left", padx=(SP_0, SP_16), ipady=3)

        tk.Label(r2, text="Alasan Utama Retur *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=18, anchor="w").pack(side="left")
        reasons = [
            "Barang Rusak / Cacat Pabrik",
            "Kemasan Pecah / Bocor / Rusak",
            "Mendekati / Lewat Kadaluarsa (Expired)",
            "Barang Tidak Sesuai Pesanan",
            "Kelebihan Kirim dari Supplier",
            "Lain-lain"
        ]
        cb_reason = ttk.Combobox(r2, values=reasons, state="readonly", width=30)
        cb_reason.current(0)
        cb_reason.pack(side="left", ipady=SP_2)

        # Row 3: Info Pajak (PPN Masukan) dari BPB
        r3 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        r3.pack(fill="x", pady=(SP_4, SP_0))

        tk.Label(r3, text="PPN Masukan BPB:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        lbl_gr_tax_info = tk.Label(r3, text="-", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_INPUT_MUTED)
        lbl_gr_tax_info.pack(side="left", padx=(SP_0, SP_16))

        # Notice Card
        notice_box = tk.Frame(card, bg=BG_ERROR, padx=SP_12, pady=SP_6, relief="solid", bd=1)
        notice_box.pack(fill="x", pady=(SP_0, SP_6))

        lbl_notice = tk.Label(
            notice_box,
            text="DAFTAR BARANG DARI BPB: Klik ganda baris atau tombol ' Ubah Qty Retur' untuk menyesuaikan barang yang dikembalikan. Hapus baris barang yang TIDAK diretur.",
            font=(FONT_NAME, 9), fg=COLOR_RED, bg=BG_ERROR
        )
        lbl_notice.pack(anchor="w")
        auto_wrap_label(lbl_notice)

        # Table of Retur items with Scrollbar
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True, pady=(SP_0, SP_4))

        cols = ("no", "barcode", "name", "received_qty", "return_qty", "buy_price", "subtotal", "reason")
        tree_ret_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_ret_items.heading("no", text="No.")
        tree_ret_items.heading("barcode", text="Barcode")
        tree_ret_items.heading("name", text="Nama Produk")
        tree_ret_items.heading("received_qty", text="Qty BPB")
        tree_ret_items.heading("return_qty", text="Qty Retur")
        tree_ret_items.heading("buy_price", text="Harga Satuan (Rp)")
        tree_ret_items.heading("subtotal", text="Total Nilai (Rp)")
        tree_ret_items.heading("reason", text="Alasan Item")

        tree_ret_items.column("no", width=35, minwidth=35, anchor="center")
        tree_ret_items.column("barcode", width=120, minwidth=100, anchor="center")
        tree_ret_items.column("name", width=220, minwidth=160, anchor="w")
        tree_ret_items.column("received_qty", width=90, minwidth=75, anchor="center")
        tree_ret_items.column("return_qty", width=95, minwidth=80, anchor="center")
        tree_ret_items.column("buy_price", width=115, minwidth=90, anchor="e")
        tree_ret_items.column("subtotal", width=130, minwidth=100, anchor="e")
        tree_ret_items.column("reason", width=170, minwidth=120, anchor="w")

        sb_ret_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_ret_items.yview)
        sb_ret_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_ret_items.xview)
        tree_ret_items.configure(yscrollcommand=sb_ret_y.set, xscrollcommand=sb_ret_x.set)
        setup_treeview_zebra_striping(tree_ret_items)
        sb_ret_x.pack(side="bottom", fill="x")
        tree_ret_items.pack(side="left", fill="both", expand=True)
        sb_ret_y.pack(side="right", fill="y")

        ret_items_data = []

        def _get_current_gr():
            if not cb_gr_ref.get(): return None
            try:
                g_id = int(cb_gr_ref.get().split()[0])
                return next((g for g in self.gr_list if g["id"] == g_id), None)
            except Exception:
                return None

        def _refresh_ret_table():
            for r in tree_ret_items.get_children():
                tree_ret_items.delete(r)
            tot = 0.0
            for idx, it in enumerate(ret_items_data):
                tot += it["subtotal"]
                rec_q_disp = int(it['received_qty']) if (isinstance(it['received_qty'], (int, float)) and float(it['received_qty']).is_integer()) else it['received_qty']
                ret_q_disp = int(it['return_qty']) if (isinstance(it['return_qty'], (int, float)) and float(it['return_qty']).is_integer()) else it['return_qty']
                rec_str = f"{rec_q_disp} {it['unit']}"
                ret_str = f"{ret_q_disp} {it['unit']}"
                tree_ret_items.insert("", "end", iid=str(idx), values=(
                    idx + 1,
                    it.get("barcode", "-"),
                    it["name"],
                    rec_str,
                    ret_str,
                    format_rupiah(it["buy_price"]),
                    format_rupiah(it["subtotal"]),
                    it["reason"]
                ), tags=(get_zebra_tag(idx),))

            curr_gr = _get_current_gr()
            tax_pct = float(curr_gr.get("tax_percent", 0.0) or 0.0) if curr_gr else 0.0
            tax_amt = round(tot * tax_pct / 100.0, 2)
            g_tot = round(tot + tax_amt, 2)
            if tax_pct > 0:
                lbl_total.configure(
                    text=f"DPP: {format_rupiah(tot)}  |  PPN Masukan ({tax_pct:g}%): {format_rupiah(tax_amt)}  |  Grand Total: {format_rupiah(g_tot)}"
                )
            else:
                lbl_total.configure(text=f"Total Nilai Retur: {format_rupiah(tot)}")

        def _on_gr_selected(e=None):
            if not cb_gr_ref.get(): return
            gr_id = int(cb_gr_ref.get().split()[0])
            gr = next((g for g in self.gr_list if g["id"] == gr_id), None)
            if not gr: return

            # Lock supplier name
            ent_supp.configure(state="normal")
            ent_supp.delete(0, "end")
            ent_supp.insert(0, gr.get("supplier_name", "-"))
            ent_supp.configure(state="readonly")

            # Update SJ and GR date
            ent_sj.configure(state="normal")
            ent_sj.delete(0, "end")
            ent_sj.insert(0, gr.get("delivery_note_no", "-"))
            ent_sj.configure(state="readonly")

            ent_gr_date.configure(state="normal")
            ent_gr_date.delete(0, "end")
            ent_gr_date.insert(0, gr.get("receipt_date", "-"))
            ent_gr_date.configure(state="readonly")

            # Update Tax Info Badge
            tax_pct = float(gr.get("tax_percent", 0.0) or 0.0)
            if tax_pct > 0:
                lbl_gr_tax_info.configure(
                    text=f"Kena Pajak: PPN {tax_pct:g}% (Faktur Pajak Supplier). Otomatis membalikkan PPN Masukan.",
                    fg=COLOR_GREEN
                )
            else:
                lbl_gr_tax_info.configure(
                    text="ℹ Non-PPN (Supplier Non-PKP / Bebas PPN)",
                    fg=TEXT_MUTED
                )

            # Populate items from selected BPB
            ret_items_data.clear()
            default_reason = cb_reason.get()
            for it in gr.get("items", []):
                recv_q = float(it.get("received_qty", 0) or 0)
                b_price = float(it.get("buy_price", 0.0) or 0.0)
                ret_items_data.append({
                    "product_id": it["product_id"],
                    "barcode": it.get("barcode", "-"),
                    "name": it.get("product_name", "-"),
                    "unit": it.get("unit", "PCS"),
                    "received_qty": recv_q,
                    "return_qty": recv_q,
                    "buy_price": b_price,
                    "subtotal": recv_q * b_price,
                    "reason": default_reason
                })
            _refresh_ret_table()

        cb_gr_ref.bind("<<ComboboxSelected>>", _on_gr_selected)

        # Dialog Ubah Qty & Alasan Retur Item
        def _edit_selected_qty():
            sel = tree_ret_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Item", "Pilih baris produk yang ingin diubah kuantitas atau alasan returnya!", parent=dlg)
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(ret_items_data):
                return
            it = ret_items_data[idx]

            eq_dlg = tk.Toplevel(dlg)
            eq_dlg.title("Ubah Qty & Alasan Retur")
            eq_dlg.geometry("400x320")
            eq_dlg.resizable(False, False)
            eq_dlg.configure(bg=BG_SURFACE_CARD)
            try:
                eq_dlg.grab_set()
            except Exception:
                pass
            center_window(eq_dlg, 400, 320, dlg)

            tk.Label(
                eq_dlg, text="Ubah Kuantitas & Alasan Retur",
                font=(FONT_NAME, 11, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
            ).pack(pady=(SP_16, SP_4))

            tk.Label(
                eq_dlg, text=it['name'],
                font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD, wraplength=360
            ).pack(pady=(SP_0, SP_10))

            f_inf = tk.Frame(eq_dlg, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="solid", bd=1)
            f_inf.pack(fill="x", padx=SP_20, pady=(SP_0, SP_12))

            tk.Label(f_inf, text=f"Barcode: {it.get('barcode', '-')}", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            tk.Label(f_inf, text=f"Qty Diterima di BPB: {it['received_qty']} {it['unit']}", font=(FONT_NAME, 9, "bold"), fg=COLOR_SUCCESS, bg=BG_INPUT_MUTED).pack(anchor="w")
            tk.Label(f_inf, text=f"Harga Beli Satuan: {format_rupiah(it['buy_price'])}", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")

            f_in = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD)
            f_in.pack(padx=SP_20, pady=(SP_0, SP_10), fill="x")

            tk.Label(f_in, text=f"Qty Diretur ({it['unit']}) *:", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=16, anchor="w").grid(row=0, column=0, pady=SP_4, sticky="w")
            ent_new_q = tk.Entry(f_in, font=(FONT_NAME, 10, "bold"), width=12, relief="solid", bd=1, justify="center")
            disp_ret_q = str(int(it['return_qty'])) if (isinstance(it['return_qty'], (int, float)) and float(it['return_qty']).is_integer()) else str(it['return_qty'])
            ent_new_q.insert(0, disp_ret_q)
            ent_new_q.grid(row=0, column=1, pady=SP_4, sticky="w")
            ent_new_q.focus_set()
            ent_new_q.select_range(0, "end")

            tk.Label(f_in, text="Keterangan / Alasan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, width=16, anchor="w").grid(row=1, column=0, pady=SP_4, sticky="w")
            ent_item_reason = tk.Entry(f_in, font=(FONT_NAME, 9), width=22, relief="solid", bd=1)
            ent_item_reason.insert(0, it.get("reason") or cb_reason.get())
            ent_item_reason.grid(row=1, column=1, pady=SP_4, sticky="w")

            def _save_qty():
                val = ent_new_q.get().strip().replace(",", ".")
                try:
                    nq = float(val)
                except ValueError:
                    messagebox.showerror("Error", "Kuantitas retur harus berupa angka positif valid!", parent=eq_dlg)
                    return
                if nq <= 0:
                    messagebox.showerror("Error", "Kuantitas retur harus lebih besar dari 0!", parent=eq_dlg)
                    return
                if nq > it['received_qty']:
                    messagebox.showerror(
                        "Error",
                        f"Kuantitas retur ({nq} {it['unit']}) tidak boleh melebihi kuantitas yang diterima di BPB ({it['received_qty']} {it['unit']})!",
                        parent=eq_dlg
                    )
                    return

                it['return_qty'] = nq
                it['subtotal'] = nq * it['buy_price']
                it['reason'] = ent_item_reason.get().strip() or cb_reason.get()
                _refresh_ret_table()
                eq_dlg.destroy()

            f_btn = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD)
            f_btn.pack(pady=(SP_4, SP_0))

            create_btn_save(
                f_btn, text="Simpan Qty", size="sm", command=_save_qty
            ).pack(side="left", padx=SP_4)

            create_btn_cancel(
                f_btn, text="Batal", size="sm", command=eq_dlg.destroy
            ).pack(side="left", padx=SP_4)

            eq_dlg.bind("<Return>", lambda e: _save_qty())
            eq_dlg.bind("<Escape>", lambda e: eq_dlg.destroy())

        tree_ret_items.bind("<Double-1>", lambda e: _edit_selected_qty())

        def _remove_ret_item():
            sel = tree_ret_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Baris", "Pilih baris produk yang TIDAK ingin diretur!", parent=dlg)
                return
            idx = int(sel[0])
            if 0 <= idx < len(ret_items_data):
                item_name = ret_items_data[idx]['name']
                if messagebox.askyesno(
                    "Konfirmasi Hapus",
                    f"Keluarkan '{item_name}' dari daftar retur?\n"
                    "(Barang ini tidak akan diproses retur dan tetap berada di stok toko).",
                    parent=dlg
                ):
                    del ret_items_data[idx]
                    _refresh_ret_table()

        tbl_ctrl = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_ctrl.pack(fill="x", pady=(SP_2, SP_2))

        btn_edit_item = create_btn_primary(
            tbl_ctrl, text="Ubah Qty Retur", size="sm", command=_edit_selected_qty
        )
        btn_edit_item.pack(side="left", padx=(SP_0, SP_6))

        btn_del_item = create_btn_danger(
            tbl_ctrl, text="Hapus Baris (Tidak Diretur)", size="sm", command=_remove_ret_item
        )
        btn_del_item.pack(side="left", padx=(SP_0, SP_6))

        btn_reset_item = create_btn_secondary(
            tbl_ctrl, text="Muat Ulang Sesuai BPB", size="sm", command=_on_gr_selected
        )
        btn_reset_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        lbl_loading.pack(side="left", padx=SP_10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Nilai Retur: Rp 0", font=(FONT_NAME, 11, "bold"), fg=COLOR_RED, bg=BG_SURFACE_CARD)
        lbl_total.pack(side="right")

        # Initial loading from first BPB
        _on_gr_selected()

        def _submit_ret():
            if not cb_gr_ref.get():
                messagebox.showerror("Error", "Pilih rujukan dokumen Bukti Penerimaan Barang (BPB)!", parent=dlg)
                return

            gr_id = int(cb_gr_ref.get().split()[0])
            gr = next((g for g in self.gr_list if g["id"] == gr_id), None)
            if not gr:
                messagebox.showerror("Error", "Data BPB tidak ditemukan!", parent=dlg)
                return

            if not ret_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diretur tidak boleh kosong!\nKlik 'Muat Ulang Sesuai BPB' jika daftar kosong.", parent=dlg)
                return

            active_items = [it for it in ret_items_data if it["return_qty"] > 0]
            if not active_items:
                messagebox.showwarning("Peringatan", "Minimal ada 1 barang yang memiliki Kuantitas Diretur > 0!", parent=dlg)
                return

            import uuid
            main_reason = cb_reason.get()
            gr_tax_pct = float(gr.get("tax_percent", 0.0) or 0.0)
            payload = {
                "idempotency_key": uuid.uuid4().hex,
                "store_id": client_config.get("store_id", 1),
                "supplier_id": gr.get("supplier_id"),
                "receipt_id": gr["id"],
                "po_id": gr.get("po_id"),
                "tax_percent": gr_tax_pct,
                "reason": main_reason,
                "notes": f"Retur dari BPB #{gr.get('receipt_no', '-')} ({main_reason})",
                "items": [
                    {
                        "product_id": it["product_id"],
                        "rack_shelf_id": None,  # Stok Umum Gudang
                        "return_qty": it["return_qty"],
                        "buy_price": it["buy_price"],
                        "reason": it.get("reason") or main_reason
                    } for it in active_items
                ]
            }

            btn_save_ret.configure(state="disabled", text="Memproses Retur...")
            lbl_loading.configure(text="Sedang memotong saldo ProductStock & mencatat Retur...")

            def _task(): return api_client.create_purchase_return(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return

                # Kirim Notifikasi Telegram Retur Pembelian ke Supplier
                try:
                    from desktop.telegram_notifier import send_purchase_return_notification
                    store_name = client_config.get("store_name", "TOKOKU POS")
                    proc_by = "-"
                    if hasattr(self, "main_app") and getattr(self.main_app, "active_user", None):
                        proc_by = self.main_app.active_user.get("full_name") or self.main_app.active_user.get("username", "Staff Gudang / Admin")
                    
                    ret_info = res.get("purchase_return", {}) if isinstance(res, dict) else {}
                    ret_no = ret_info.get("return_no") or res.get("return_no", "RET-Baru")
                    tot_val = sum(float(it.get("return_qty", 0)) * float(it.get("buy_price", 0)) for it in active_items)

                    send_purchase_return_notification(
                        store_name=store_name,
                        return_no=str(ret_no),
                        receipt_ref=str(gr.get("receipt_no", "-")),
                        supplier_name=str(gr.get("supplier_name", "-")),
                        processed_by=proc_by,
                        reason=str(main_reason),
                        items_summary=[{
                            "name": it.get("product_name") or f"Produk #{it['product_id']}",
                            "qty": it.get("return_qty", 0),
                            "unit": it.get("unit", "PCS"),
                            "subtotal": float(it.get("return_qty", 0)) * float(it.get("buy_price", 0))
                        } for it in active_items],
                        total_amount=tot_val
                    )
                except Exception as tg_err:
                    print(f"[Telegram Purchase Return Error]: {tg_err}")

                messagebox.showinfo("Sukses", res.get("message", "Retur pembelian berhasil diproses!"), parent=dlg)
                dlg.destroy()
                self.gr_list = None
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_ret.configure(state="normal", text="Proses Retur Pembelian")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_ret.configure(command=_submit_ret)
        center_window(dlg, 980, 680, getattr(self, "main_app", None) or self.winfo_toplevel())

    def print_selected_ret(self, target_ret=None):
        if target_ret:
            ret = target_ret
        else:
            sel = self.tree_ret.selection()
            if not sel:
                messagebox.showinfo("Pilih Retur", "Pilih baris Retur Pembelian yang ingin dicetak!", parent=self)
                return
            ret = next((r for r in self.ret_list if r["id"] == int(sel[0])), None)
            if not ret: return

        txt = f"==================================================\n"
        txt += f"        NOTA RETUR PEMBELIAN KE SUPPLIER          \n"
        txt += f"==================================================\n"
        txt += f"Nomor Retur   : {ret.get('return_no', '-')}\n"
        txt += f"Tanggal Retur : {ret.get('return_date', '-')}\n"
        txt += f"Supplier      : {ret.get('supplier_name', '-')}\n"
        txt += f"Alasan        : {ret.get('reason', '-')}\n"
        txt += f"Petugas       : {ret.get('processed_by', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in ret.get("items", []):
            rq = float(it.get("return_qty", 0) or 0)
            qty_str = f"{rq:g} {it.get('unit', '')}".strip()
            txt += f"{it.get('product_name', '-')[:20]:<22} {qty_str:>6} {it.get('buy_price', 0):>10,.0f} {it.get('subtotal', 0):>10,.0f}\n"
        tot_amt = float(ret.get("total_amount", 0.0) or 0.0)
        tax_amt = float(ret.get("tax_amount", 0.0) or 0.0)
        tax_pct = float(ret.get("tax_percent", 0.0) or 0.0)
        g_tot = float(ret.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
        txt += "-" * 50 + "\n"
        if tax_amt > 0:
            txt += f"Dasar Pengenaan Pajak (DPP) : {format_rupiah(tot_amt):>18}\n"
            txt += f"PPN Masukan Retur ({tax_pct:g}%)     : {format_rupiah(tax_amt):>18}\n"
            txt += f"TOTAL NILAI RETUR (Inc. PPN): {format_rupiah(g_tot):>18}\n"
            txt += "-" * 50 + "\n"
            txt += "Catatan: Dokumen ini berfungsi sebagai Nota Retur Pajak\n"
            txt += "         pengurang PPN Masukan masa pajak berjalan.\n"
        else:
            txt += f"TOTAL RETUR                 : {format_rupiah(tot_amt):>18}\n"
        txt += "==================================================\n"
        txt += "Barang telah dipotong dari stok toko.\n"
        ReceiptDialog(self, f"Nota Retur {ret.get('return_no', '-')}", txt, open_drawer=False)

    def view_selected_ret_details(self):
        sel = self.tree_ret.selection()
        if not sel:
            messagebox.showinfo("Pilih Retur", "Pilih baris Retur Pembelian yang ingin dilihat detailnya!", parent=self)
            return
        ret = next((r for r in self.ret_list if r["id"] == int(sel[0])), None)
        if not ret: return
        if not ret.get("items"):
            try:
                full_ret = api_client.get_purchase_return(ret["id"])
                if full_ret:
                    ret = full_ret
            except Exception:
                pass
        self.open_view_ret_detail_dialog(ret)

    def open_view_ret_detail_dialog(self, ret):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Retur Pembelian - {ret.get('return_no', '-')}")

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
            title_box, text=f"Detail Retur Pembelian: {ret.get('return_no', '-')}",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian Dokumen Pengembalian Barang Rusak/Expired ke Supplier Mitra",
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
            bottom_bar, text="Cetak Nota Retur", size="sm",
            command=lambda: self.print_selected_ret(ret)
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

        # Column 1: Nomor Retur, Tgl Retur, Alasan
        col1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col1.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))

        c1_r1 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r1.pack(fill="x", pady=SP_2)
        tk.Label(c1_r1, text="Nomor Retur:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1, text=ret.get("return_no", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r2 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r2.pack(fill="x", pady=SP_2)
        tk.Label(c1_r2, text="Tgl Retur:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r2, text=ret.get("return_date", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c1_r3 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r3.pack(fill="x", pady=SP_2)
        tk.Label(c1_r3, text="Alasan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r3, text=ret.get("reason", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Column 2: Supplier, Petugas, Catatan
        col2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col2.grid(row=0, column=1, sticky="nsew", padx=(SP_0, SP_16))

        c2_r1 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r1.pack(fill="x", pady=SP_2)
        tk.Label(c2_r1, text="Supplier:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r1, text=ret.get("supplier_name", "-"), font=(FONT_NAME, 10, "bold"), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c2_r2 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r2.pack(fill="x", pady=SP_2)
        tk.Label(c2_r2, text="Petugas:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r2, text=ret.get("processed_by", "-"), font=(FONT_NAME, 9), fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        c2_r3 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r3.pack(fill="x", pady=SP_2)
        tk.Label(c2_r3, text="Catatan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r3, text=ret.get("notes", "-"), font=(FONT_NAME, 9, "italic"), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, anchor="w").pack(side="left")

        # Column 3: Status / Info Badge
        col3 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col3.grid(row=0, column=2, sticky="nsew")

        c3_r1 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        c3_r1.pack(fill="x", pady=SP_2)
        tk.Label(c3_r1, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(
            c3_r1, text="  SELESAI (DIPOTONG STOK)  ",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_RED, bg=BG_ERROR, relief="solid", bd=1, padx=SP_6, pady=SP_2
        ).pack(side="left")

        # Rekapan Summary Box
        items = ret.get("items", [])
        total_items_count = len(items)
        total_qty = sum(float(it.get("return_qty", 0) or 0) for it in items)
        unit_counts = {}
        for it in items:
            u = it.get("unit", "PCS")
            unit_counts[u] = unit_counts.get(u, 0.0) + float(it.get("return_qty", 0) or 0)
        unit_summary_str = ", ".join([f"{qty:g} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{total_qty:g} Unit"

        recap_box = tk.Frame(card, bg=BG_ERROR, padx=SP_16, pady=SP_8, relief="solid", bd=1)
        recap_box.pack(fill="x", pady=(SP_0, SP_10))

        tk.Label(
            recap_box,
            text=f"REKAPAN RETUR: {total_items_count} Macam Produk | Total Diretur: {unit_summary_str}",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_RED, bg=BG_ERROR
        ).pack(side="left")

        tot_amt = float(ret.get("total_amount", 0.0) or 0.0)
        tax_amt = float(ret.get("tax_amount", 0.0) or 0.0)
        tax_pct = float(ret.get("tax_percent", 0.0) or 0.0)
        g_tot = float(ret.get("grand_total", tot_amt + tax_amt) or (tot_amt + tax_amt))
        if tax_amt > 0:
            recap_str = f"DPP: {format_rupiah(tot_amt)} | PPN ({tax_pct:g}%): {format_rupiah(tax_amt)} | Grand Total: {format_rupiah(g_tot)}"
        else:
            recap_str = f"Total Nilai Retur: {format_rupiah(tot_amt)}"

        tk.Label(
            recap_box,
            text=recap_str,
            font=(FONT_NAME, 10, "bold"), fg=COLOR_RED, bg=BG_ERROR
        ).pack(side="right")

        # Table of Items
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "qty", "price", "subtotal")
        tree_dtl = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_dtl.heading("no", text="No.")
        tree_dtl.heading("barcode", text="Barcode")
        tree_dtl.heading("name", text="Nama Produk")
        tree_dtl.heading("qty", text="Qty Diretur")
        tree_dtl.heading("price", text="Harga Beli")
        tree_dtl.heading("subtotal", text="Subtotal")

        tree_dtl.column("no", width=40, minwidth=40, anchor="center")
        tree_dtl.column("barcode", width=130, minwidth=110, anchor="center")
        tree_dtl.column("name", width=300, minwidth=200, anchor="w")
        tree_dtl.column("qty", width=110, minwidth=80, anchor="center")
        tree_dtl.column("price", width=130, minwidth=100, anchor="e")
        tree_dtl.column("subtotal", width=150, minwidth=120, anchor="e")

        sb_dtl_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_dtl.yview)
        sb_dtl_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_dtl.xview)
        tree_dtl.configure(yscrollcommand=sb_dtl_y.set, xscrollcommand=sb_dtl_x.set)
        setup_treeview_zebra_striping(tree_dtl)
        sb_dtl_x.pack(side="bottom", fill="x")
        tree_dtl.pack(side="left", fill="both", expand=True)
        sb_dtl_y.pack(side="right", fill="y")

        for idx, it in enumerate(items):
            rq = float(it.get("return_qty", 0) or 0)
            qty_str = f"{rq:g} {it.get('unit', 'PCS')}"
            tree_dtl.insert("", "end", values=(
                idx + 1,
                it.get("barcode", "-"),
                it.get("product_name", "-"),
                qty_str,
                format_rupiah(it.get("buy_price", 0)),
                format_rupiah(it.get("subtotal", 0))
            ), tags=(get_zebra_tag(idx),))


# Aliases
PurchaseReturnView = ProcurementReturnView
