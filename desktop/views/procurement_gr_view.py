import uuid
import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import datetime, timedelta
from desktop.locale_id import get_today_wib, parse_rupiah_input
from concurrent.futures import ThreadPoolExecutor

from desktop.styles import (
    BG_DARK_TEAL,
    BG_INFO_CONTAINER,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_MODAL_HEADER,
    BG_SUCCESS,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_SKY,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_NAME,
    TEXT_EMERALD_LIGHT,
    TEXT_INFO,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SKY_ACCENT,
    attach_focus_lifecycle,
    center_window,
    format_rupiah,
    get_zebra_tag,
    is_widget_alive,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20,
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
    auto_wrap_label,
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.receipt_dialog import ReceiptDialog
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.pagination_helper import TablePaginator
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline, create_btn_datepicker,
    create_btn_save, create_btn_cancel, create_tab_button, set_tab_button_state,
    UIButton
)
from desktop.views.view_mixins import SupplierResolverMixin, SearchDebounceMixin
from desktop.views.searchable_select import SearchableSelect


class ProcurementGRView(SupplierResolverMixin, SearchDebounceMixin, tk.Frame):
    """
    Halaman Penerimaan Barang Supplier (BPB / LPB)
    Fitur:
    - Tab 1 (Utama): Status Penerimaan PO & Rekap BPB
      * Daftar Nomor PO dengan status penerimaan (Belum Diterima, Sebagian, Selesai)
      * Rekapan nilai lengkap: Item, Total Qty, Qty Diterima, Gross (DPP), PPN, Total Tagihan, dan No. BPB Terkait
      * Centangan / Pemilihan baris PO
      * Aksi langsung Terima Barang (BPB) untuk PO terpilih
      * Aksi Cetak / Reprint Dokumen BPB atau Dokumen PO
      * Detail Rekapitulasi PO vs Realisasi Barang Masuk
    - Tab 2: Riwayat Dokumen BPB Terbit (Arsip Surat Jalan & Lembar BPB Fisik)
    - Form Input & Verifikasi Barang Masuk Gudang (Pencatatan Stok & Kartu Stok Otomatis)
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app

        self.suppliers = []
        self.products = []
        self.racks = []
        self.po_list = []
        self.po_status_list = []
        self.po_selected_ids = set()
        self.po_total_count = 0
        self.gr_list = []
        self.gr_total_count = 0
        self.is_loading = False
        self.active_subtab = "po"

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        # 1. Sub-tab / Segmented Bar & Actions
        subtab_bar = tk.Frame(container, bg=BG_MAIN)
        subtab_bar.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            subtab_bar,
            text="PENERIMAAN BARANG SUPPLIER (BPB / LPB)",
            font=FONT_SUB_SECTION,
            fg=COLOR_CYAN,
            bg=BG_MAIN
        ).pack(side="left", padx=(SP_2, SP_12))

        self.btn_tab_po = create_tab_button(
            subtab_bar,
            text="Status PO & Penerimaan Barang (BPB)",
            command=lambda: self._switch_subtab("po"),
            is_active=True
        )
        self.btn_tab_po.pack(side="left", padx=(SP_0, SP_6))

        self.btn_tab_gr = create_tab_button(
            subtab_bar,
            text="Riwayat Dokumen BPB Terbit",
            command=lambda: self._switch_subtab("gr"),
            is_active=False
        )
        self.btn_tab_gr.pack(side="left")

        btn_refresh = create_btn_secondary(
            subtab_bar, text="Segarkan", command=self.load_data, size="sm"
        )
        btn_refresh.pack(side="right")

        # 3. Main Content Container
        # -------------------------------------------------------------------------
        # TAB 1: STATUS PO & PENERIMAAN BARANG (DEFAULT / UTAMA)
        # -------------------------------------------------------------------------
        self.card_po = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        self.card_po.pack(fill="both", expand=True)

        # Info Banner Tab PO
        info_po = tk.Frame(self.card_po, bg=BG_DARK_TEAL, padx=SP_12, pady=SP_6)
        info_po.pack(fill="x", padx=SP_12, pady=(SP_10, SP_0))
        lbl_info_po = tk.Label(
            info_po,
            text=" Status Penerimaan PO: Centang nomor PO yang akan diterima atau dicetak, lalu klik 'Terima Barang (BPB)' atau 'Cetak / Reprint'.",
            font=FONT_LABEL,
            fg=TEXT_EMERALD_LIGHT,
            bg=BG_DARK_TEAL
        )
        lbl_info_po.pack(anchor="w")
        auto_wrap_label(lbl_info_po)

        # Toolbar Tab PO
        tb_po = tk.Frame(self.card_po, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        tb_po.pack(fill="x")

        # Baris 1: Tombol Aksi Utama Tab PO
        tb_po_actions = tk.Frame(tb_po, bg=BG_SURFACE_CARD)
        tb_po_actions.pack(fill="x", pady=(0, SP_4))

        self.btn_po_bpb = create_btn_success(
            tb_po_actions, text=" Terima Barang (BPB)", command=self._on_action_po_bpb, size="sm"
        )
        self.btn_po_bpb.pack(side="left", padx=(0, SP_6))

        self.btn_po_detail = create_btn_primary(
            tb_po_actions, text="Detail Rekap PO / BPB", command=self.view_selected_po_status_details, size="sm"
        )
        self.btn_po_detail.pack(side="left", padx=SP_4)
        self.btn_po_detail.configure(state="disabled")

        self.btn_po_reprint = create_btn_secondary(
            tb_po_actions, text="Cetak / Reprint", command=self.reprint_selected_po_or_bpb, size="sm"
        )
        self.btn_po_reprint.pack(side="left", padx=SP_4)
        self.btn_po_reprint.configure(state="disabled")

        # Tombol utilitas centang
        create_btn_outline(
            tb_po_actions, text="Centang [Spasi]", command=self._toggle_selected_po_check, size="sm"
        ).pack(side="left", padx=(SP_10, SP_4))

        create_btn_outline(
            tb_po_actions, text="Centang Semua", command=self._check_all_pos, size="sm"
        ).pack(side="left", padx=SP_2)

        create_btn_outline(
            tb_po_actions, text="Hapus Centang", command=self._uncheck_all_pos, size="sm"
        ).pack(side="left", padx=SP_2)

        # Baris 2: Filter Data Tab PO
        tb_po_filters = tk.Frame(tb_po, bg=BG_SURFACE_CARD)
        tb_po_filters.pack(fill="x")

        ds_filter_label(tb_po_filters, text="Status BPB:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_po_status_filter = ds_filter_combobox(
            tb_po_filters,
            values=["Semua Status Penerimaan", "Menunggu BPB (Belum Diterima)", "Diterima Sebagian", "Sudah di-BPB (Selesai)"],
            width=24,
            command=lambda e: self.load_po_status_data(reset_page=True)
        )
        self.cb_po_status_filter.current(0)
        self.cb_po_status_filter.pack(side="left", padx=(SP_0, SP_8))

        ds_filter_label(tb_po_filters, text="Supplier:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_po_supp_filter = ds_filter_combobox(
            tb_po_filters, values=["Semua Supplier"], width=18,
            command=lambda e: self.load_po_status_data(reset_page=True)
        )
        self.cb_po_supp_filter.current(0)
        self.cb_po_supp_filter.pack(side="left", padx=(SP_0, SP_8))

        ds_filter_label(tb_po_filters, text="Cari:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search_po = ds_search_entry(
            tb_po_filters, placeholder_text="No. PO / No. BPB / Supplier / Ref PR...", width=200,
            command=lambda: self._debounce_search(lambda: self.load_po_status_data(reset_page=True))
        )
        self.ent_search_po.pack(side="left", padx=(SP_0, SP_8))

        btn_reset_po = ds_filter_button(tb_po_filters, text="↺ Reset", style="secondary", command=self._reset_po_filters)
        btn_reset_po.pack(side="left", padx=(SP_0, SP_10))

        # Pagination Tab PO
        self.paginator_po = TablePaginator(self.card_po, lambda: self.load_po_status_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_po.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_8))

        # Table Tab PO
        tbl_po_box = tk.Frame(self.card_po, bg=BG_SURFACE_CARD)
        tbl_po_box.pack(fill="both", expand=True, padx=SP_12, pady=SP_4)

        po_cols = (
            "no", "check", "po_no", "order_date", "supplier", "pr_ref",
            "items_count", "total_qty", "total_received_qty",
            "subtotal", "tax_amount", "grand_total", "status_bpb", "bpb_no"
        )
        self.tree_po_status = ttk.Treeview(tbl_po_box, columns=po_cols, show="headings", height=12)
        self.tree_po_status.heading("no", text="#")
        self.tree_po_status.heading("check", text="Pilih")
        self.tree_po_status.heading("po_no", text="Nomor PO")
        self.tree_po_status.heading("order_date", text="Tgl Order")
        self.tree_po_status.heading("supplier", text="Supplier")
        self.tree_po_status.heading("pr_ref", text="Ref. PR")
        self.tree_po_status.heading("items_count", text="Item")
        self.tree_po_status.heading("total_qty", text="Qty Pesan")
        self.tree_po_status.heading("total_received_qty", text="Qty Masuk")
        self.tree_po_status.heading("subtotal", text="Gross (DPP)")
        self.tree_po_status.heading("tax_amount", text="PPN")
        self.tree_po_status.heading("grand_total", text="Total Tagihan")
        self.tree_po_status.heading("status_bpb", text="Status BPB")
        self.tree_po_status.heading("bpb_no", text="No. BPB Terkait")

        self.tree_po_status.column("no", width=35, anchor="center")
        self.tree_po_status.column("check", width=45, anchor="center")
        self.tree_po_status.column("po_no", width=130, anchor="center")
        self.tree_po_status.column("order_date", width=90, anchor="center")
        self.tree_po_status.column("supplier", width=165, anchor="w")
        self.tree_po_status.column("pr_ref", width=105, anchor="center")
        self.tree_po_status.column("items_count", width=45, anchor="center")
        self.tree_po_status.column("total_qty", width=75, anchor="center")
        self.tree_po_status.column("total_received_qty", width=80, anchor="center")
        self.tree_po_status.column("subtotal", width=115, anchor="e")
        self.tree_po_status.column("tax_amount", width=95, anchor="e")
        self.tree_po_status.column("grand_total", width=125, anchor="e")
        self.tree_po_status.column("status_bpb", width=115, anchor="center")
        self.tree_po_status.column("bpb_no", width=140, anchor="center")

        sb_po_y = ttk.Scrollbar(tbl_po_box, orient="vertical", command=self.tree_po_status.yview)
        sb_po_x = ttk.Scrollbar(tbl_po_box, orient="horizontal", command=self.tree_po_status.xview)
        self.tree_po_status.configure(yscrollcommand=sb_po_y.set, xscrollcommand=sb_po_x.set)
        setup_treeview_zebra_striping(self.tree_po_status)

        sb_po_x.pack(side="bottom", fill="x")
        self.tree_po_status.pack(fill="both", expand=True, side="left")
        sb_po_y.pack(side="right", fill="y")

        self.tree_po_status.bind("<Double-1>", lambda e: self.view_selected_po_status_details())
        self.tree_po_status.bind("<space>", lambda e: self._toggle_selected_po_check())
        self.tree_po_status.bind("<<TreeviewSelect>>", lambda e: self._update_po_action_buttons())

        # -------------------------------------------------------------------------
        # TAB 2: RIWAYAT DOKUMEN BPB TERBIT (ARSIP LEMBAR BPB / SURAT JALAN)
        # -------------------------------------------------------------------------
        self.card_gr = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        # Sembunyikan default (karena Tab 1 adalah utama)
        self.card_gr.pack_forget()

        f = self.card_gr

        # Info Banner Tab GR
        info_gr = tk.Frame(f, bg=BG_DARK_TEAL, padx=SP_12, pady=SP_6)
        info_gr.pack(fill="x", padx=SP_12, pady=(SP_10, SP_0))
        lbl_info_gr = tk.Label(
            info_gr,
            text=" Bukti Penerimaan Barang (BPB): Saat barang supplier tiba & diverifikasi, saldo stok gudang otomatis bertambah di database.",
            font=FONT_LABEL,
            fg=TEXT_EMERALD_LIGHT,
            bg=BG_DARK_TEAL
        )
        lbl_info_gr.pack(anchor="w")
        auto_wrap_label(lbl_info_gr)

        # Toolbar Tab GR
        tb_gr = tk.Frame(f, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        tb_gr.pack(fill="x")

        # Baris 1: Tombol Aksi Tab GR
        tb_gr_actions = tk.Frame(tb_gr, bg=BG_SURFACE_CARD)
        tb_gr_actions.pack(fill="x", pady=(0, SP_4))

        btn_add = create_btn_success(
            tb_gr_actions, text=" Terima Barang (BPB)", command=self.open_add_gr_dialog, size="sm"
        )
        btn_add.pack(side="left", padx=(0, SP_6))

        self.btn_view = create_btn_primary(
            tb_gr_actions, text="Detail BPB", command=self.view_selected_gr_details, size="sm"
        )
        self.btn_view.pack(side="left", padx=SP_4)
        self.btn_view.configure(state="disabled")

        self.btn_print = create_btn_secondary(
            tb_gr_actions, text="Cetak BPB", command=self.print_selected_gr, size="sm"
        )
        self.btn_print.pack(side="left", padx=SP_4)
        self.btn_print.configure(state="disabled")

        # Baris 2: Filter Data Tab GR
        tb_gr_filters = tk.Frame(tb_gr, bg=BG_SURFACE_CARD)
        tb_gr_filters.pack(fill="x")

        ds_filter_label(tb_gr_filters, text="Supplier:").pack(side="left", padx=(SP_0, SP_4))
        self.cb_gr_supp_filter = ds_filter_combobox(
            tb_gr_filters, values=["Semua Supplier"], width=18,
            command=lambda e: self.load_gr_data(reset_page=True)
        )
        self.cb_gr_supp_filter.current(0)
        self.cb_gr_supp_filter.pack(side="left", padx=(SP_0, SP_8))

        ds_filter_label(tb_gr_filters, text="Cari:").pack(side="left", padx=(SP_0, SP_4))
        self.ent_search_gr = ds_search_entry(
            tb_gr_filters, placeholder_text="No. BPB / No. PO / Surat Jalan...", width=180,
            command=lambda: self._debounce_search(lambda: self.load_gr_data(reset_page=True))
        )
        self.ent_search_gr.pack(side="left", padx=(SP_0, SP_8))

        btn_reset_gr = ds_filter_button(tb_gr_filters, text="↺ Reset", style="secondary", command=self._reset_gr_filters)
        btn_reset_gr.pack(side="left", padx=(SP_0, SP_10))

        # Pagination Tab GR
        self.paginator_gr = TablePaginator(f, lambda: self.load_gr_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator_gr.pack(fill="x", side="bottom", padx=SP_12, pady=(SP_0, SP_8))

        # Table Tab GR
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

    def _switch_subtab(self, tab_key):
        self.active_subtab = tab_key
        set_tab_button_state(self.btn_tab_po, is_active=(tab_key == "po"))
        set_tab_button_state(self.btn_tab_gr, is_active=(tab_key == "gr"))
        if tab_key == "po":
            self.card_gr.pack_forget()
            self.card_po.pack(fill="both", expand=True)
            if not self.po_status_list:
                self.load_po_status_data()
        else:
            self.card_po.pack_forget()
            self.card_gr.pack(fill="both", expand=True)
            if not self.gr_list:
                self.load_gr_data()

    # -------------------------------------------------------------------------
    # TAB 1 LOGIC & ACTIONS: STATUS PO & REKAP BPB
    # -------------------------------------------------------------------------
    def _update_po_action_buttons(self):
        sel = self.tree_po_status.selection()
        has_sel = bool(sel or self.po_selected_ids)
        st = "normal" if has_sel else "disabled"
        if hasattr(self, "btn_po_detail") and self.btn_po_detail.winfo_exists():
            self.btn_po_detail.configure(state=st)
        if hasattr(self, "btn_po_reprint") and self.btn_po_reprint.winfo_exists():
            self.btn_po_reprint.configure(state=st)

    def _get_selected_or_checked_po(self):
        sel = self.tree_po_status.selection()
        if sel:
            target_id = int(sel[0])
            return next((p for p in self.po_status_list if p["id"] == target_id), None)
        if self.po_selected_ids:
            target_id = next(iter(self.po_selected_ids))
            return next((p for p in self.po_status_list if p["id"] == target_id), None)
        return None

    def _toggle_selected_po_check(self):
        sel = self.tree_po_status.selection()
        if not sel:
            return
        p_id = int(sel[0])
        if p_id in self.po_selected_ids:
            self.po_selected_ids.remove(p_id)
        else:
            self.po_selected_ids.add(p_id)
        self._render_po_status()
        try:
            self.tree_po_status.selection_set(str(p_id))
        except Exception:
            pass

    def _check_all_pos(self):
        for p in self.po_status_list:
            self.po_selected_ids.add(p["id"])
        self._render_po_status()

    def _uncheck_all_pos(self):
        self.po_selected_ids.clear()
        self._render_po_status()

    def _reset_po_filters(self):
        self.cb_po_status_filter.set("Semua Status Penerimaan")
        self.cb_po_supp_filter.set("Semua Supplier")
        self.ent_search_po.delete(0, "end")
        self.load_po_status_data()

    def _render_po_status(self):
        for row in self.tree_po_status.get_children():
            self.tree_po_status.delete(row)

        if self.paginator_po.current_page_size_str == "Semua":
            start_num = 0
        else:
            start_num = (self.paginator_po.current_page - 1) * self.paginator_po.page_size

        for idx, p in enumerate(self.po_status_list):
            p_id = p["id"]
            is_chk = p_id in self.po_selected_ids
            chk_icon = "[V]" if is_chk else "[ ]"

            st = p.get("status")
            tot_qty = float(p.get("total_qty", 0.0) or 0.0)
            rec_qty = float(p.get("total_received_qty", 0.0) or 0.0)
            bpb_str = p.get("bpb_no") or "-"

            tot_qty_disp = int(tot_qty) if tot_qty == int(tot_qty) else f"{tot_qty:g}"
            rec_qty_disp = int(rec_qty) if rec_qty == int(rec_qty) else f"{rec_qty:g}"

            if st == "RECEIVED" or (tot_qty > 0 and rec_qty >= tot_qty):
                status_bpb_label = "Sudah Diterima"
            elif st == "PARTIAL_RECEIVED" or rec_qty > 0:
                status_bpb_label = f"Sebagian ({rec_qty_disp}/{tot_qty_disp})"
            elif st == "CANCELLED":
                status_bpb_label = "Dibatalkan"
            else:
                status_bpb_label = "Belum Diterima"

            subtotal_val = float(p.get("subtotal", 0.0) or p.get("dpp", 0.0) or 0.0)
            tax_val = float(p.get("tax_amount", 0.0) or 0.0)
            grand_val = float(p.get("grand_total", 0.0) or (subtotal_val + tax_val))

            self.tree_po_status.insert("", "end", iid=str(p_id), values=(
                start_num + idx + 1,
                chk_icon,
                p.get("po_no", "-"),
                p.get("order_date", "-"),
                p.get("supplier_name", "-"),
                p.get("pr_no") or p.get("request_no") or "-",
                p.get("items_count", len(p.get("items", []))),
                tot_qty_disp,
                rec_qty_disp,
                format_rupiah(subtotal_val),
                format_rupiah(tax_val),
                format_rupiah(grand_val),
                status_bpb_label,
                bpb_str
            ), tags=(get_zebra_tag(idx),))

        self.paginator_po.update_pagination(getattr(self, "po_total_count", len(self.po_status_list)))
        self._update_po_action_buttons()

    def load_po_status_data(self, reset_page=True):
        """Memuat daftar Purchase Order dan status rekap BPB dari server"""
        if getattr(self, "is_loading", False):
            return
        self.is_loading = True

        if reset_page:
            self.paginator_po.current_page = 1
        self.paginator_po.set_loading(True)

        store_id = client_config.get("store_id", 1)
        supp_flt = self.cb_po_supp_filter.get() if hasattr(self, "cb_po_supp_filter") else "Semua Supplier"
        supp_id = self._resolve_supplier_id(supp_flt)

        st_flt_raw = self.cb_po_status_filter.get() if hasattr(self, "cb_po_status_filter") else "Semua Status Penerimaan"
        if "Belum Diterima" in st_flt_raw or "Menunggu" in st_flt_raw:
            status_filter = "WAITING_GR"
        elif "Sebagian" in st_flt_raw:
            status_filter = "PARTIAL_RECEIVED"
        elif "Sudah" in st_flt_raw or "Selesai" in st_flt_raw:
            status_filter = "RECEIVED"
        else:
            status_filter = None

        q = self.ent_search_po.get().strip() if hasattr(self, "ent_search_po") else ""
        page = self.paginator_po.current_page
        eff_limit = None if self.paginator_po.current_page_size_str == "Semua" else self.paginator_po.page_size

        def _task():
            if not getattr(self, "suppliers", None):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    f_po = pool.submit(
                        api_client.get_purchase_orders,
                        store_id=store_id, supplier_id=supp_id, status_filter=status_filter,
                        q=q or None, page=page, limit=eff_limit
                    )
                    f_supp = pool.submit(api_client.get_suppliers)
                    return f_po.result() or {}, f_supp.result() or []
            return (api_client.get_purchase_orders(
                store_id=store_id, supplier_id=supp_id, status_filter=status_filter,
                q=q or None, page=page, limit=eff_limit
            ) or {}), None

        def _on_done(result):
            self.is_loading = False
            if not self.winfo_exists():
                return
            po_resp, supp_data = result
            if isinstance(po_resp, dict):
                self.po_status_list = po_resp.get("items") or []
                self.po_total_count = po_resp.get("total_count") or len(self.po_status_list)
            elif isinstance(po_resp, list):
                self.po_status_list = po_resp
                self.po_total_count = len(self.po_status_list)
            else:
                self.po_status_list = []
                self.po_total_count = 0

            if supp_data is not None:
                self.suppliers = supp_data
                supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
                if hasattr(self, "cb_po_supp_filter"):
                    self.cb_po_supp_filter.configure(values=supp_names)
                    if self.cb_po_supp_filter.get() not in supp_names:
                        self.cb_po_supp_filter.set("Semua Supplier")
                if hasattr(self, "cb_gr_supp_filter"):
                    self.cb_gr_supp_filter.configure(values=supp_names)
                    if self.cb_gr_supp_filter.get() not in supp_names:
                        self.cb_gr_supp_filter.set("Semua Supplier")

            self.paginator_po.set_loading(False)
            self._render_po_status()

        def _on_err(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator_po.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat status PO: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _on_action_po_bpb(self):
        if hasattr(self.main_app, "has_permission") and not self.main_app.has_permission(["purchase_receipt"]):
            messagebox.showwarning("Akses Ditolak", "Anda tidak memiliki izin untuk membuat Penerimaan Barang (BPB)!", parent=self)
            return

        target_po = self._get_selected_or_checked_po()
        if not target_po:
            self.open_add_gr_dialog()
            return

        st = target_po.get("status")
        if st == "RECEIVED":
            bpb_str = target_po.get("bpb_no", "-")
            if messagebox.askyesno(
                "PO Sudah Selesai Diterima",
                f"Purchase Order '{target_po.get('po_no')}' sudah selesai diterima (Status: RECEIVED) dengan BPB: {bpb_str}.\n\n"
                "Apakah Anda ingin melihat Detail Penerimaan & mencetak dokumennya?",
                parent=self
            ):
                self.open_view_po_recap_dialog(target_po)
            return

        if st == "CANCELLED":
            messagebox.showwarning("PO Dibatalkan", f"Purchase Order '{target_po.get('po_no')}' telah dibatalkan dan tidak dapat diterima!", parent=self)
            return

        self.open_add_gr_dialog(preferred_po_id=target_po["id"])

    def view_selected_po_status_details(self):
        target_po = self._get_selected_or_checked_po()
        if not target_po:
            messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dilihat detailnya!", parent=self)
            return
        self.open_view_po_recap_dialog(target_po)

    def open_view_po_recap_dialog(self, po):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Rekap PO & Status BPB - {po.get('po_no', '-')}")

        w = scale_dpi(980)
        h = scale_dpi(620)
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            w = min(w, max(scale_dpi(500), sw - scale_dpi(40)))
            h = min(h, max(scale_dpi(380), sh - scale_dpi(85)))
        except Exception:
            pass

        dlg.geometry(f"{w}x{h}")
        dlg.minsize(min(w, scale_dpi(820)), min(h, scale_dpi(500)))
        dlg.resizable(True, True)
        dlg.configure(bg=BG_MODAL_HEADER)
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, w, h, getattr(self, "main_app", None) or self.winfo_toplevel())

        # 1. Header
        header = tk.Frame(dlg, bg=BG_MODAL_HEADER, height=60, padx=SP_20, pady=SP_10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="", font=FONT_PAGE_TITLE,
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Detail Rekap PO & Status Penerimaan BPB: {po.get('po_no', '-')}",
            font=FONT_SECTION, fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian realisasi kedatangan pasokan fisik barang ke gudang berdasarkan Purchase Order",
            font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. Bottom Action Bar
        bottom_bar = tk.Frame(dlg, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup", size="sm", command=dlg.destroy
        )
        btn_close.pack(side="right")

        bpb_list = po.get("bpb_list") or []
        if bpb_list:
            btn_print_bpb = create_btn_primary(
                bottom_bar, text=f"Cetak BPB ({bpb_list[0]})", size="sm",
                command=lambda: self.print_bpb_for_po(po, bpb_list[0])
            )
            btn_print_bpb.pack(side="right", padx=(SP_0, SP_10))

        btn_print_po = create_btn_outline(
            bottom_bar, text="Cetak Lembar PO", size="sm",
            command=lambda: self.print_selected_po(po)
        )
        btn_print_po.pack(side="right", padx=(SP_0, SP_10))

        if po.get("status") in ("ORDERED", "PARTIAL_RECEIVED"):
            btn_act_bpb = create_btn_success(
                bottom_bar, text=" Terima Barang Ini (BPB)", size="sm",
                command=lambda: [dlg.destroy(), self.open_add_gr_dialog(preferred_po_id=po.get("id"))]
            )
            btn_act_bpb.pack(side="left")

        # 3. Card Container
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Info Frame (3 columns)
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_10))
        info_frame.columnconfigure(0, weight=1)
        info_frame.columnconfigure(1, weight=1)
        info_frame.columnconfigure(2, weight=1)

        # Col 1
        col1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col1.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))

        r_p1 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        r_p1.pack(fill="x", pady=SP_2)
        tk.Label(r_p1, text="Nomor PO:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(r_p1, text=po.get("po_no", "-"), font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        r_p2 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        r_p2.pack(fill="x", pady=SP_2)
        tk.Label(r_p2, text="Ref. PR:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(r_p2, text=po.get("pr_no") or po.get("request_no") or "-", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")

        r_p3 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        r_p3.pack(fill="x", pady=SP_2)
        tk.Label(r_p3, text="Tgl Order:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(r_p3, text=po.get("order_date", "-"), font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")

        # Col 2
        col2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col2.grid(row=0, column=1, sticky="nsew", padx=(SP_0, SP_16))

        r_s1 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        r_s1.pack(fill="x", pady=SP_2)
        tk.Label(r_s1, text="Supplier:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(r_s1, text=po.get("supplier_name", "-"), font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        r_s2 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        r_s2.pack(fill="x", pady=SP_2)
        tk.Label(r_s2, text="Termin Bayar:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(r_s2, text=f"{po.get('payment_term', 'TEMPO')} (Jatuh Tempo: {po.get('payment_due_date', '-')})", font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")

        r_s3 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        r_s3.pack(fill="x", pady=SP_2)
        tk.Label(r_s3, text="Pembuat PO:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(r_s3, text=po.get("created_by", "Admin"), font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")

        # Col 3
        col3 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col3.grid(row=0, column=2, sticky="nsew")

        r_t1 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        r_t1.pack(fill="x", pady=SP_2)
        tk.Label(r_t1, text="Status PO:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=13, anchor="w").pack(side="left")
        st_val = po.get("status", "-")
        st_fg = COLOR_GREEN if st_val == "RECEIVED" else (COLOR_YELLOW if st_val == "PARTIAL_RECEIVED" else COLOR_BLUE)
        tk.Label(r_t1, text=st_val, font=FONT_LABEL, fg=st_fg, bg=BG_INPUT_MUTED).pack(side="left")

        r_t2 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        r_t2.pack(fill="x", pady=SP_2)
        tk.Label(r_t2, text="No. BPB Terkait:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=13, anchor="w").pack(side="left")
        tk.Label(r_t2, text=po.get("bpb_no", "-"), font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_INPUT_MUTED).pack(side="left")

        # Rekapitulasi Banner Box
        items = po.get("items", [])
        total_items_count = len(items)
        tot_ordered_qty = sum(float(it.get("ordered_qty", 0.0) or 0.0) for it in items)
        tot_rec_qty = sum(float(it.get("received_qty", 0.0) or 0.0) for it in items)
        tot_rem_qty = max(0.0, tot_ordered_qty - tot_rec_qty)

        tot_ord_str = f"{int(tot_ordered_qty) if tot_ordered_qty == int(tot_ordered_qty) else tot_ordered_qty:g}"
        tot_rec_str = f"{int(tot_rec_qty) if tot_rec_qty == int(tot_rec_qty) else tot_rec_qty:g}"
        tot_rem_str = f"{int(tot_rem_qty) if tot_rem_qty == int(tot_rem_qty) else tot_rem_qty:g}"

        subtotal_val = float(po.get("subtotal") or sum(float(it.get("subtotal", 0) or 0) for it in items))
        dpp_val = float(po.get("dpp", 0) or 0)
        tax_amt_val = float(po.get("tax_amount", 0) or 0)
        tax_pct_val = float(po.get("tax_percent", 0) or 0)
        grand_total_val = float(po.get("grand_total") or (subtotal_val + tax_amt_val))

        recap_box = tk.Frame(card, bg=BG_SUCCESS, padx=SP_16, pady=SP_8, relief="solid", bd=1)
        recap_box.pack(fill="x", pady=(SP_0, SP_10))

        tk.Label(
            recap_box,
            text=f"REKAPAN REALISASI: {total_items_count} Produk | Pesan: {tot_ord_str} Unit | Diterima: {tot_rec_str} Unit | Sisa: {tot_rem_str} Unit",
            font=FONT_LABEL, fg=COLOR_SUCCESS, bg=BG_SUCCESS
        ).pack(side="left")

        if tax_amt_val > 0 or dpp_val > 0:
            summary_tot_str = f"Gross/DPP: {format_rupiah(dpp_val or subtotal_val)}  |  PPN ({tax_pct_val:g}%): {format_rupiah(tax_amt_val)}  |  Total: {format_rupiah(grand_total_val)}"
        else:
            summary_tot_str = f"Total Nilai PO (Non-PKP): {format_rupiah(grand_total_val)}"

        tk.Label(
            recap_box,
            text=summary_tot_str,
            font=FONT_EMPHASIS, fg=COLOR_SUCCESS, bg=BG_SUCCESS
        ).pack(side="right")

        # Tabel Items
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "barcode", "name", "ordered_qty", "received_qty", "rem_qty", "buy_price", "subtotal")
        tree_dtl = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=8)
        tree_dtl.heading("no", text="No.")
        tree_dtl.heading("barcode", text="Barcode")
        tree_dtl.heading("name", text="Nama Produk")
        tree_dtl.heading("ordered_qty", text="Qty Pesan")
        tree_dtl.heading("received_qty", text="Qty Masuk")
        tree_dtl.heading("rem_qty", text="Sisa Belum Datang")
        tree_dtl.heading("buy_price", text="Harga Satuan")
        tree_dtl.heading("subtotal", text="Subtotal")

        tree_dtl.column("no", width=40, anchor="center")
        tree_dtl.column("barcode", width=120, anchor="center")
        tree_dtl.column("name", width=240, anchor="w")
        tree_dtl.column("ordered_qty", width=90, anchor="center")
        tree_dtl.column("received_qty", width=95, anchor="center")
        tree_dtl.column("rem_qty", width=115, anchor="center")
        tree_dtl.column("buy_price", width=115, anchor="e")
        tree_dtl.column("subtotal", width=135, anchor="e")

        sb_dtl_y = ttk.Scrollbar(tbl_frame, orient="vertical", command=tree_dtl.yview)
        sb_dtl_x = ttk.Scrollbar(tbl_frame, orient="horizontal", command=tree_dtl.xview)
        tree_dtl.configure(yscrollcommand=sb_dtl_y.set, xscrollcommand=sb_dtl_x.set)
        setup_treeview_zebra_striping(tree_dtl)

        sb_dtl_x.pack(side="bottom", fill="x")
        tree_dtl.pack(side="left", fill="both", expand=True)
        sb_dtl_y.pack(side="right", fill="y")

        for idx, it in enumerate(items):
            ord_q = float(it.get("ordered_qty", 0.0) or 0.0)
            rec_q = float(it.get("received_qty", 0.0) or 0.0)
            rem_q = max(0.0, ord_q - rec_q)
            u = it.get("unit", "PCS")
            ord_str = f"{int(ord_q) if ord_q == int(ord_q) else ord_q:g} {u}"
            rec_str = f"{int(rec_q) if rec_q == int(rec_q) else rec_q:g} {u}"
            rem_str = f"{int(rem_q) if rem_q == int(rem_q) else rem_q:g} {u}"
            tree_dtl.insert("", "end", values=(
                idx + 1,
                it.get("barcode", "-"),
                it.get("product_name", "-"),
                ord_str,
                rec_str,
                rem_str,
                format_rupiah(it.get("buy_price", 0)),
                format_rupiah(it.get("subtotal", 0))
            ), tags=(get_zebra_tag(idx),))

    def reprint_selected_po_or_bpb(self):
        target_po = self._get_selected_or_checked_po()
        if not target_po:
            messagebox.showinfo("Pilih PO", "Pilih atau centang baris Purchase Order yang ingin dicetak!", parent=self)
            return

        bpb_list = target_po.get("bpb_list") or []
        if bpb_list:
            self._show_print_choice_dialog(target_po)
        else:
            self.print_selected_po(target_po)

    def _show_print_choice_dialog(self, target_po):
        bpb_list = target_po.get("bpb_list") or []
        first_bpb = bpb_list[0] if bpb_list else None

        dlg = tk.Toplevel(self)
        dlg.title("Pilih Dokumen untuk Dicetak")
        dlg.geometry("450x240")
        dlg.resizable(False, False)
        dlg.configure(bg=BG_SURFACE_CARD)
        try:
            dlg.grab_set()
        except Exception:
            pass
        center_window(dlg, 450, 240, self.winfo_toplevel())

        tk.Label(
            dlg, text="PILIH DOKUMEN CETAK",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(pady=(SP_16, SP_4))

        tk.Label(
            dlg,
            text=f"PO: {target_po.get('po_no')} | Supplier: {target_po.get('supplier_name')}\nStatus BPB Terkait: {', '.join(bpb_list) if bpb_list else '-'}",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD, justify="center"
        ).pack(pady=(SP_0, SP_16))

        btn_box = tk.Frame(dlg, bg=BG_SURFACE_CARD)
        btn_box.pack(fill="x", padx=SP_20, pady=(SP_0, SP_12))

        create_btn_success(
            btn_box, text=f" Cetak Lembar BPB ({first_bpb})",
            command=lambda: [dlg.destroy(), self.print_bpb_for_po(target_po, first_bpb)]
        ).pack(fill="x", pady=SP_4)

        create_btn_primary(
            btn_box, text=f"Cetak Lembar PO ({target_po.get('po_no')})",
            command=lambda: [dlg.destroy(), self.print_selected_po(target_po)]
        ).pack(fill="x", pady=SP_4)

        create_btn_secondary(
            btn_box, text="Batal", command=dlg.destroy
        ).pack(fill="x", pady=SP_4)

    def print_selected_po(self, target_po=None):
        if not target_po:
            target_po = self._get_selected_or_checked_po()
        if not target_po:
            messagebox.showinfo("Pilih PO", "Pilih baris Purchase Order yang ingin dicetak!", parent=self)
            return

        subtotal = float(target_po.get("subtotal") or sum(float(it.get("subtotal", 0) or 0) for it in target_po.get("items", [])))
        dpp = float(target_po.get("dpp", 0) or 0)
        tax_amt = float(target_po.get("tax_amount", 0) or 0)
        tax_pct = float(target_po.get("tax_percent", 0) or 0)
        g_total = float(target_po.get("grand_total") or (subtotal + tax_amt))

        txt = f"==================================================\n"
        txt += f"         SURAT PESANAN / PURCHASE ORDER (PO)     \n"
        txt += f"==================================================\n"
        txt += f"Nomor PO      : {target_po.get('po_no', '-')}\n"
        txt += f"Ref. PR       : {target_po.get('pr_no') or target_po.get('request_no') or '-'}\n"
        txt += f"Tanggal Order : {target_po.get('order_date', '-')}\n"
        txt += f"Est. Kirim    : {target_po.get('expected_delivery_date', '-')}\n"
        txt += f"Supplier      : {target_po.get('supplier_name', '-')}\n"
        txt += f"Termin Bayar  : {target_po.get('payment_term', 'TEMPO')} (Jatuh Tempo: {target_po.get('payment_due_date', '-')})\n"
        txt += f"Dibuat Oleh   : {target_po.get('created_by_name', target_po.get('created_by', 'Admin'))}\n"
        txt += f"Status        : {target_po.get('status', '-')}\n"
        txt += "-" * 50 + "\n"
        txt += f"{'PRODUK':<22} {'QTY':>6} {'HARGA':>10} {'SUBTOTAL':>10}\n"
        txt += "-" * 50 + "\n"
        for it in target_po.get("items", []):
            oq = float(it.get('ordered_qty', 0.0) or 0.0)
            oq_disp = f"{int(oq) if oq == int(oq) else oq:g}"
            q_str = f"{oq_disp} {it.get('unit', '')}".strip()
            txt += f"{it.get('product_name', '-')[:20]:<22} {q_str:>6} {it.get('buy_price', 0):>10,.0f} {it.get('subtotal', 0):>10,.0f}\n"
        txt += "-" * 50 + "\n"
        txt += f"Subtotal      : {format_rupiah(subtotal):>34}\n"
        if tax_amt > 0 or dpp > 0:
            txt += f"DPP (BKP)     : {format_rupiah(dpp):>34}\n"
            txt += f"PPN ({tax_pct:g}%)     : {format_rupiah(tax_amt):>34}\n"
            txt += f"GRAND TOTAL   : {format_rupiah(g_total):>34}\n"
        else:
            txt += f"GRAND TOTAL   : {format_rupiah(g_total):>34}\n"
        txt += "==================================================\n"
        txt += "Harap kirim barang sesuai spesifikasi di atas.\n"
        ReceiptDialog(self, f"Surat Pesanan PO {target_po.get('po_no', '-')}", txt, open_drawer=False)

    def print_bpb_for_po(self, po, bpb_no=None):
        if not bpb_no:
            bpb_list = po.get("bpb_list") or []
            bpb_no = bpb_list[0] if bpb_list else None
        if not bpb_no:
            messagebox.showinfo("Tidak Ada BPB", "PO ini belum memiliki Bukti Penerimaan Barang (BPB)!", parent=self)
            return

        gr_match = next((g for g in self.gr_list if g.get("receipt_no") == bpb_no), None)
        if gr_match:
            self.print_selected_gr(gr_match)
            return

        def _task():
            res = api_client.get_goods_receipts(q=bpb_no, limit=1)
            items = res.get("items", []) if isinstance(res, dict) else (res if isinstance(res, list) else [])
            return items[0] if items else None

        def _on_done(gr_data):
            if gr_data:
                self.print_selected_gr(gr_data)
            else:
                messagebox.showerror("Error", f"Dokumen BPB '{bpb_no}' tidak ditemukan!", parent=self)

        def _on_err(err):
            messagebox.showerror("Error", f"Gagal memuat dokumen BPB: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # -------------------------------------------------------------------------
    # TAB 2 LOGIC: RIWAYAT DOKUMEN BPB FISIK
    # -------------------------------------------------------------------------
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
        self.load_gr_data()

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

    def load_gr_data(self, reset_page=True):
        """Memuat riwayat lembar BPB dari server"""
        if getattr(self, "is_loading", False):
            return
        self.is_loading = True

        if reset_page:
            self.paginator_gr.current_page = 1
        self.paginator_gr.set_loading(True)

        store_id = client_config.get("store_id", 1)
        supp_flt = self.cb_gr_supp_filter.get() if hasattr(self, "cb_gr_supp_filter") else "Semua Supplier"
        supp_id = self._resolve_supplier_id(supp_flt)
        q = self.ent_search_gr.get().strip() if hasattr(self, "ent_search_gr") else ""
        page = self.paginator_gr.current_page
        eff_limit = None if self.paginator_gr.current_page_size_str == "Semua" else self.paginator_gr.page_size

        def _task():
            if not getattr(self, "suppliers", None):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    f_gr = pool.submit(
                        api_client.get_goods_receipts,
                        store_id=store_id, supplier_id=supp_id, q=q or None,
                        page=page, limit=eff_limit,
                    )
                    f_supp = pool.submit(api_client.get_suppliers)
                    return f_gr.result() or {}, f_supp.result() or []
            return (api_client.get_goods_receipts(
                store_id=store_id, supplier_id=supp_id, q=q or None,
                page=page, limit=eff_limit,
            ) or {}), None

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

            if supp_data is not None:
                self.suppliers = supp_data
                supp_names = ["Semua Supplier"] + [s["name"] for s in supp_data if s.get("name")]
                if hasattr(self, "cb_gr_supp_filter"):
                    self.cb_gr_supp_filter.configure(values=supp_names)
                    if self.cb_gr_supp_filter.get() not in supp_names:
                        self.cb_gr_supp_filter.set("Semua Supplier")
                if hasattr(self, "cb_po_supp_filter"):
                    self.cb_po_supp_filter.configure(values=supp_names)
                    if self.cb_po_supp_filter.get() not in supp_names:
                        self.cb_po_supp_filter.set("Semua Supplier")

            self.paginator_gr.set_loading(False)
            self._render_gr()

        def _on_err(err):
            self.is_loading = False
            if self.winfo_exists():
                self.paginator_gr.set_loading(False)
                messagebox.showerror("Error", f"Gagal memuat data BPB: {err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # -------------------------------------------------------------------------
    # COMMON LOAD & RESOLVERS
    # -------------------------------------------------------------------------


    def load_data(self, reset_page=True):
        """Entry point umum: memuat tab yang sedang aktif"""
        if getattr(self, "active_subtab", "po") == "po":
            self.load_po_status_data(reset_page=reset_page)
        else:
            self.load_gr_data(reset_page=reset_page)

    # -------------------------------------------------------------------------
    # DIALOG PENERIMAAN BARANG SUPPLIER (BPB / LPB)
    # -------------------------------------------------------------------------
    def open_add_gr_dialog(self, preferred_po_id=None):
        if hasattr(self.main_app, "has_permission") and not self.main_app.has_permission(["purchase_receipt"]):
            messagebox.showwarning("Akses Ditolak", "Anda tidak memiliki izin untuk membuat Penerimaan Barang (BPB)!", parent=self)
            return

        store_id = client_config.get("store_id", 1)
        if getattr(self, "po_list", None) is None and getattr(self, "po_status_list", None) is not None:
            self.po_list = [p for p in self.po_status_list if p.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]

        open_pos = [p for p in getattr(self, "po_list", []) if p.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
        needs_po = (getattr(self, "po_list", None) is None) or (preferred_po_id and not any(p.get("id") == preferred_po_id for p in getattr(self, "po_list", [])) and not any(p.get("id") == preferred_po_id for p in getattr(self, "po_status_list", [])))
        needs_supp = getattr(self, "suppliers", None) is None
        needs_prod = getattr(self, "products", None) is None

        if needs_po or needs_supp or needs_prod:
            def _load_gr_data():
                res = {}
                if needs_po:
                    try:
                        r = api_client.get_purchase_orders(store_id=store_id, status_filter="NOT_FINISHED", limit=100) or []
                        res["po"] = r.get("items", []) if isinstance(r, dict) else (r if isinstance(r, list) else [])
                    except Exception:
                        res["po"] = []
                if needs_supp:
                    try:
                        res["suppliers"] = api_client.get_suppliers() or []
                    except Exception:
                        res["suppliers"] = []
                if needs_prod:
                    try:
                        p_res = api_client.get_products(store_id=store_id, limit=300, include_forecasting=False) or {}
                        res["products"] = p_res.get("items", []) if isinstance(p_res, dict) else (p_res if isinstance(p_res, list) else [])
                    except Exception:
                        res["products"] = []
                return res

            def _on_gr_data_loaded(res):
                if not is_widget_alive(self):
                    return
                if "po" in res:
                    fetched = [it for it in res["po"] if it.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
                    if fetched:
                        self.po_list = fetched
                if "suppliers" in res:
                    self.suppliers = res["suppliers"]
                if "products" in res:
                    self.products = res["products"]
                self._open_add_gr_dialog_ui(preferred_po_id)

            run_in_background(_load_gr_data, on_done=_on_gr_data_loaded, root=self)
            return

        self._open_add_gr_dialog_ui(preferred_po_id)

    def _open_add_gr_dialog_ui(self, preferred_po_id=None):
        store_id = client_config.get("store_id", 1)
        open_pos = [p for p in getattr(self, "po_list", []) if p.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]

        # Bila preferred_po_id ada di self.po_status_list, sisipkan langsung
        if preferred_po_id and not any(p.get("id") == preferred_po_id for p in open_pos):
            target_pref = next((p for p in getattr(self, "po_status_list", []) if p.get("id") == preferred_po_id), None)
            if target_pref:
                open_pos.insert(0, target_pref)
                if not any(p.get("id") == preferred_po_id for p in getattr(self, "po_list", [])):
                    self.po_list.insert(0, target_pref)

        preferred_mode = "PO" if (open_pos or preferred_po_id) else "DIRECT"
        mode_var = tk.StringVar(value=preferred_mode)

        supp_flt = self.cb_po_supp_filter.get() if hasattr(self, "cb_po_supp_filter") else "Semua Supplier"
        supp_id = self._resolve_supplier_id(supp_flt)
        display_pos = [p for p in open_pos if (not supp_id or p.get("supplier_id") == supp_id)]
        if not display_pos and open_pos:
            display_pos = open_pos

        dlg = tk.Toplevel(self)
        dlg.title("Penerimaan Barang Supplier (BPB)")

        w = scale_dpi(1000)
        h = scale_dpi(680)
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
        center_window(dlg, w, h, getattr(self, "main_app", None) or self.winfo_toplevel())
        try:
            dlg.grab_set()
        except Exception:
            pass

        # Defer maximize to after initial layout is rendered
        def _defer_maximize():
            if not dlg.winfo_exists():
                return
            try:
                dlg.wm_state("zoomed")
            except Exception:
                pass
        dlg.after(120, _defer_maximize)

        # 1. HEADER
        header = tk.Frame(dlg, bg=BG_MODAL_HEADER, height=60, padx=SP_20, pady=SP_10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="", font=FONT_PAGE_TITLE,
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Bukti Penerimaan Barang (BPB)",
            font=FONT_SECTION, fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        lbl_header_sub = tk.Label(
            title_box, text="Catat Masuknya Pasokan Barang Supplier (PO Resmi atau Penerimaan Langsung/DSD) ke Gudang",
            font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
        )
        lbl_header_sub.pack(anchor="w")

        # 2. BOTTOM ACTION BUTTONS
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
        card = tk.Frame(dlg, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_8, SP_8))

        # Mode Selector Bar
        mode_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        mode_frame.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(
            mode_frame, text="Alur Penerimaan:",
            font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(SP_0, SP_8))

        rb_po = tk.Radiobutton(
            mode_frame, text="Berdasarkan PO Resmi (PR -> PO -> BPB)",
            variable=mode_var, value="PO",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_INPUT_FIELD
        )
        rb_po.pack(side="left", padx=(SP_0, SP_12))

        rb_direct = tk.Radiobutton(
            mode_frame, text="Penerimaan Langsung (Tanpa PO / Kanvaser / DSD / COD)",
            variable=mode_var, value="DIRECT",
            font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_SURFACE_CARD,
            activebackground=BG_SURFACE_CARD, selectcolor=BG_INPUT_FIELD
        )
        rb_direct.pack(side="left")

        # Info Frame
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_8, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_8))

        # Row 1 PO: Rujukan PO, Tombol Refresh, Supplier PO, Ref PR
        r1_po = tk.Frame(info_frame, bg=BG_INPUT_MUTED)

        tk.Label(r1_po, text="Rujukan PO *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        cb_po_ref = ttk.Combobox(r1_po, state="readonly", width=38)
        cb_po_ref.pack(side="left", padx=(SP_0, SP_4), ipady=SP_2)

        btn_refresh_pos = create_btn_outline(r1_po, text="Segarkan", size="sm")
        btn_refresh_pos.pack(side="left", padx=(SP_0, SP_12))

        tk.Label(r1_po, text="Supplier:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=8, anchor="w").pack(side="left")
        ent_supp = tk.Entry(r1_po, font=FONT_LABEL, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, relief="solid", bd=1, state="readonly", width=20)
        ent_supp.pack(side="left", padx=(SP_0, SP_12), ipady=3)

        tk.Label(r1_po, text="Ref. PR:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=8, anchor="w").pack(side="left")
        ent_pr = tk.Entry(r1_po, font=FONT_LABEL, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY, relief="solid", bd=1, state="readonly", width=16)
        ent_pr.pack(side="left", ipady=3)

        # Row 1 DIRECT: Supplier Dropdown, Termin Pembayaran, Jatuh Tempo
        r1_dir = tk.Frame(info_frame, bg=BG_INPUT_MUTED)

        tk.Label(r1_dir, text="Supplier *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        active_supps = [s for s in self.suppliers if s.get("is_active", True)]
        cb_supp_dir = SearchableSelect(
            r1_dir,
            items=active_supps,
            search_keys=["code", "name"],
            display_fn=lambda s: f"{s['id']} - {s.get('code', '')} {s.get('name', '-')}".strip() if isinstance(s, dict) and s.get("code") else (f"{s['id']} - {s.get('name', '-')}" if isinstance(s, dict) else str(s)),
            value_fn=lambda s: s.get("id") if isinstance(s, dict) else s,
            placeholder="Pilih / Cari Supplier",
            debounce_ms=200,
            on_select=lambda s: _on_supp_dir_selected(s),
            width=28
        )
        cb_supp_dir.pack(side="left", padx=(SP_0, SP_12))

        tk.Label(r1_dir, text="Termin *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=8, anchor="w").pack(side="left")
        cb_term_dir = ttk.Combobox(r1_dir, values=["TEMPO", "CASH / TUNAI"], state="readonly", width=12)
        cb_term_dir.set("TEMPO")
        cb_term_dir.pack(side="left", padx=(SP_0, SP_12), ipady=SP_2)

        tk.Label(r1_dir, text="Jatuh Tempo:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        ent_due_date = tk.Entry(r1_dir, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=12)
        def_due_init = (get_today_wib() + timedelta(days=30)).strftime("%Y-%m-%d")
        ent_due_date.insert(0, def_due_init)
        ent_due_date.pack(side="left", ipady=3)

        btn_due_cal = create_btn_datepicker(
            r1_dir, size="sm",
            command=lambda: DatePickerModal(dlg, ent_due_date, ent_due_date.get(), title="Pilih Tanggal Jatuh Tempo")
        )
        btn_due_cal.pack(side="left", padx=(SP_2, SP_0))

        # Row 2: No Surat Jalan, Tgl Terima, PPN Masukan, & Penempatan Stok
        r2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        r2.pack(fill="x", pady=(SP_4, SP_2))

        tk.Label(r2, text="No. Surat Jalan *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left")
        ent_sj = tk.Entry(r2, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=20)
        ent_sj.insert(0, f"SJ-{get_today_wib().strftime('%Y%m%d')}-01")
        ent_sj.pack(side="left", padx=(SP_0, SP_16), ipady=3)

        tk.Label(r2, text="Tgl Terima *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        ent_rec_date = tk.Entry(r2, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=12)
        ent_rec_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))
        ent_rec_date.pack(side="left", ipady=3)

        btn_cal = create_btn_datepicker(
            r2, size="sm",
            command=lambda: DatePickerModal(dlg, ent_rec_date, ent_rec_date.get(), title="Pilih Tanggal Terima")
        )
        btn_cal.pack(side="left", padx=(SP_2, SP_16))

        tk.Label(r2, text="PPN Masukan (%):", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=15, anchor="w").pack(side="left")
        ent_ppn = tk.Entry(r2, font=FONT_EMPHASIS, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, width=6, justify="center")
        ent_ppn.insert(0, "0")
        ent_ppn.pack(side="left", padx=(SP_0, SP_4), ipady=3)

        lbl_gr_tax_badge = tk.Label(r2, text="", font=FONT_LABEL, bg=BG_INPUT_MUTED)
        lbl_gr_tax_badge.pack(side="left", padx=(SP_0, SP_16))

        tk.Label(r2, text="Penempatan:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        lbl_lokasi = tk.Label(r2, text="Stok Umum Gudang (Wajib)", font=FONT_LABEL, bg=BG_INFO_CONTAINER, fg=TEXT_INFO, relief="solid", bd=1, padx=SP_6, pady=SP_2)
        lbl_lokasi.pack(side="left")

        # Notice Card
        notice_box = tk.Frame(card, bg=BG_SUCCESS, padx=SP_12, pady=SP_6, relief="solid", bd=1)
        notice_box.pack(fill="x", pady=(SP_0, SP_6))

        lbl_notice = tk.Label(
            notice_box,
            text="Seluruh item berasal dari PO resmi supplier. Klik ganda baris atau tombol 'Ubah Qty Diterima' jika barang yang datang sebagian / parsial.",
            font=FONT_CAPTION, fg=COLOR_SUCCESS, bg=BG_SUCCESS
        )
        lbl_notice.pack(anchor="w")
        auto_wrap_label(lbl_notice)

        # Table of BPB items
        tbl_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True, pady=(SP_0, SP_4))

        cols = ("no", "barcode", "name", "ordered_qty", "received_qty", "buy_price", "subtotal")
        tree_gr_items = ttk.Treeview(tbl_frame, columns=cols, show="headings", height=6)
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

        # Product Picker Frame for Direct Mode
        prod_add_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_6, relief="solid", bd=1)

        tk.Label(prod_add_frame, text="Tambah Produk *:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        def _remote_search_product(q):
            try:
                res = api_client.get_products(store_id=store_id, query=q, limit=50, include_forecasting=False)
                if isinstance(res, dict):
                    return res.get("items", [])
                elif isinstance(res, list):
                    return res
            except Exception:
                pass
            return []

        cb_add_prod = SearchableSelect(
            prod_add_frame,
            items=self.products or [],
            search_keys=["barcode", "name", "sku", "code"],
            display_fn=lambda p: f"{p['id']} - {p.get('barcode', '-')} | {p.get('name', '-')}" if isinstance(p, dict) else str(p),
            value_fn=lambda p: p.get("id") if isinstance(p, dict) else p,
            placeholder="Pilih / Cari Barcode atau Nama Produk...",
            allow_empty=False,
            debounce_ms=200,
            remote_search_fn=_remote_search_product,
            on_select=lambda prod: _on_add_prod_select(prod),
            width=36
        )
        cb_add_prod.pack(side="left", padx=(SP_0, SP_8))

        tk.Label(prod_add_frame, text="Qty *:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        ent_add_qty = tk.Entry(prod_add_frame, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=6, justify="center")
        ent_add_qty.insert(0, "1")
        ent_add_qty.pack(side="left", padx=(SP_0, SP_4), ipady=3)

        lbl_add_unit = tk.Label(prod_add_frame, text="PCS", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        lbl_add_unit.pack(side="left", padx=(SP_0, SP_8))

        tk.Label(prod_add_frame, text="Harga Beli (Rp) *:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left", padx=(SP_0, SP_4))
        ent_add_price = tk.Entry(prod_add_frame, font=FONT_BODY, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, relief="solid", bd=1, width=12, justify="right")
        ent_add_price.insert(0, "0")
        ent_add_price.pack(side="left", padx=(SP_0, SP_8), ipady=3)

        def _on_add_prod_select(selected_prod=None):
            p_id = None
            prod = None
            if isinstance(selected_prod, dict):
                p_id = selected_prod.get("id")
                prod = selected_prod
            elif hasattr(cb_add_prod, "get_selected_value") and cb_add_prod.get_selected_value() is not None:
                p_id = cb_add_prod.get_selected_value()
            else:
                val = cb_add_prod.get()
                if not val or val.startswith("--"): return
                try:
                    p_id = int(val.split()[0])
                except Exception:
                    return

            if not prod and p_id:
                prod = next((p for p in getattr(cb_add_prod, "_raw_items", []) if isinstance(p, dict) and p.get("id") == p_id), None)
            if not prod and p_id:
                prod = next((p for p in (self.products or []) if isinstance(p, dict) and p.get("id") == p_id), None)

            if prod:
                ent_add_price.delete(0, "end")
                ent_add_price.insert(0, str(int(prod.get("buy_price", 0) or 0)))
                lbl_add_unit.configure(text=prod.get("unit", "PCS"))
                try:
                    ent_add_qty.focus_set()
                    ent_add_qty.select_range(0, "end")
                except Exception:
                    pass

        cb_add_prod.bind("<<ComboboxSelected>>", lambda e: _on_add_prod_select())

        def _add_direct_item():
            p_id = None
            if hasattr(cb_add_prod, "get_selected_value") and cb_add_prod.get_selected_value() is not None:
                p_id = cb_add_prod.get_selected_value()
            if not p_id:
                val = cb_add_prod.get()
                if val and not val.startswith("--"):
                    try:
                        p_id = int(val.split()[0])
                    except Exception:
                        pass
            if not p_id:
                messagebox.showwarning("Pilih Produk", "Pilih produk dari katalog terlebih dahulu!", parent=dlg)
                return
            prod = next((p for p in getattr(cb_add_prod, "_raw_items", []) if isinstance(p, dict) and p.get("id") == p_id), None)
            if not prod:
                prod = next((p for p in (self.products or []) if isinstance(p, dict) and p.get("id") == p_id), None)
            if not prod:
                return
            try:
                q = float(ent_add_qty.get().strip().replace(",", "."))
                prc = float(ent_add_price.get().strip().replace(",", "."))
                if q <= 0 or prc < 0: raise Exception()
            except Exception:
                messagebox.showerror("Error", "Kuantitas harus > 0 dan Harga Beli valid!", parent=dlg)
                return

            existing = next((it for it in gr_items_data if it["product_id"] == p_id), None)
            if existing:
                existing["received_qty"] += q
                existing["buy_price"] = prc
                existing["subtotal"] = round(existing["received_qty"] * prc, 2)
            else:
                gr_items_data.append({
                    "product_id": p_id,
                    "barcode": prod.get("barcode", "-"),
                    "name": prod.get("name", "-"),
                    "unit": prod.get("unit", "PCS"),
                    "ordered_qty": 0.0,
                    "already_received_qty": 0.0,
                    "remaining_qty": 9999999.0,
                    "received_qty": q,
                    "po_buy_price": float(prod.get("buy_price") or prc),
                    "buy_price": prc,
                    "subtotal": round(q * prc, 2),
                    "is_taxable": bool(prod.get("is_taxable", True)),
                    "rack_shelf_id": prod.get("rack_id") or prod.get("display_rack_id") or None
                })

            _refresh_gr_table()
            ent_add_qty.delete(0, "end")
            ent_add_qty.insert(0, "1")
            cb_add_prod.clear_selection(trigger_callback=False)
            cb_add_prod.entry.focus_set()

        ent_add_qty.bind("<Return>", lambda e: _add_direct_item())
        ent_add_price.bind("<Return>", lambda e: _add_direct_item())

        btn_add_prod = create_btn_primary(prod_add_frame, text="+ Tambah ke Daftar", size="sm", command=_add_direct_item)
        btn_add_prod.pack(side="left")

        def _refresh_gr_table():
            for r in tree_gr_items.get_children():
                tree_gr_items.delete(r)

            subtotal = sum(it["subtotal"] for it in gr_items_data)

            is_pkp = False
            if mode_var.get() == "PO":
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
            else:
                sel_supp = cb_supp_dir.get() if hasattr(cb_supp_dir, "get") else ""
                supp_id_d = None
                if sel_supp and not sel_supp.startswith("--"):
                    try:
                        supp_id_d = int(sel_supp.split()[0])
                    except Exception:
                        supp_id_d = None
                s = next((x for x in self.suppliers if x["id"] == supp_id_d), None) if supp_id_d else None
                is_pkp = bool(s.get("is_pkp", False)) if s else False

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
                    tax_amount += round(it_sub * (tax_rate / 100.0), 2)

                tax_badge = ""
                if is_pkp:
                    tax_badge = " (PPN)" if is_taxable else " (Bebas PPN)"
                oq = it.get('ordered_qty', 0.0)
                rq = it.get('received_qty', 0.0)
                ord_str = f"{int(oq) if oq == int(oq) else oq:g} {it['unit']}" if mode_var.get() == "PO" else "-"
                rec_str = f"{int(rq) if rq == int(rq) else rq:g} {it['unit']}"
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

            # Lock supplier name
            ent_supp.configure(state="normal")
            ent_supp.delete(0, "end")
            ent_supp.insert(0, po.get("supplier_name", "-"))
            ent_supp.configure(state="readonly")

            # Lock Ref PR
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
                ord_q = float(it.get("ordered_qty", 0.0) or 0.0)
                rec_q = float(it.get("received_qty", 0.0) or 0.0)
                rem_q = max(0.0, ord_q - rec_q)
                default_q = rem_q
                b_price = float(it.get("buy_price", 0.0) or 0.0)
                is_taxable = bool(it.get("is_taxable", True))
                gr_items_data.append({
                    "product_id": it["product_id"],
                    "barcode": it.get("barcode", "-"),
                    "name": it.get("product_name", "-"),
                    "unit": it.get("unit", "PCS"),
                    "ordered_qty": ord_q,
                    "already_received_qty": rec_q,
                    "remaining_qty": rem_q,
                    "received_qty": default_q,
                    "po_buy_price": b_price,
                    "buy_price": b_price,
                    "subtotal": round(default_q * b_price, 2),
                    "is_taxable": is_taxable,
                    "rack_shelf_id": it.get("rack_shelf_id")
                })
            _refresh_gr_table()

        cb_po_ref.bind("<<ComboboxSelected>>", _on_po_selected)

        def _on_supp_dir_selected(e=None):
            s_id = None
            if isinstance(e, dict):
                s_id = e.get("id")
            elif hasattr(cb_supp_dir, "get_selected_value") and cb_supp_dir.get_selected_value() is not None:
                s_id = cb_supp_dir.get_selected_value()
            else:
                sel_val = cb_supp_dir.get() if hasattr(cb_supp_dir, "get") else ""
                if sel_val and not sel_val.startswith("--"):
                    try:
                        s_id = int(sel_val.split()[0])
                    except Exception:
                        s_id = None

            if not s_id:
                ent_ppn.configure(state="normal")
                ent_ppn.delete(0, "end")
                ent_ppn.insert(0, "0")
                ent_ppn.configure(state="disabled")
                lbl_gr_tax_badge.configure(text="")
                if self.products:
                    cb_add_prod.set_items(self.products)
                _refresh_gr_table()
                return

            s = next((x for x in self.suppliers if x["id"] == s_id), None)
            if not s:
                return

            is_pkp = bool(s.get("is_pkp", False))
            ent_ppn.configure(state="normal")
            if is_pkp:
                lbl_gr_tax_badge.configure(text="[PKP - Faktur Pajak]", fg=COLOR_GREEN)
                ent_ppn.delete(0, "end")
                ent_ppn.insert(0, "12.0")
            else:
                lbl_gr_tax_badge.configure(text="[Non-PKP - Bebas PPN (0%)]", fg=TEXT_MUTED)
                ent_ppn.delete(0, "end")
                ent_ppn.insert(0, "0.0")
                ent_ppn.configure(state="disabled")

            term_days = int(s.get("payment_terms_days", 30) or 30)
            def_due = (get_today_wib() + timedelta(days=term_days)).strftime("%Y-%m-%d")
            ent_due_date.delete(0, "end")
            ent_due_date.insert(0, def_due)

            # Lazy load produk spesifik supplier ke dropdown secara non-blocking di background
            def _fetch_supp_prods():
                supp_prods = api_client.get_products(store_id=store_id, supplier_id=s_id, limit=300, include_forecasting=False) or []
                return supp_prods.get("items", []) if isinstance(supp_prods, dict) else (supp_prods if isinstance(supp_prods, list) else [])

            def _on_supp_prods_loaded(s_items):
                if is_widget_alive(dlg) and s_items:
                    cb_add_prod.set_items(s_items)

            run_in_background(_fetch_supp_prods, on_done=_on_supp_prods_loaded, root=dlg)

            _refresh_gr_table()

        cb_supp_dir.bind("<<ComboboxSelected>>", _on_supp_dir_selected)

        def _on_mode_change():
            m = mode_var.get()
            if m == "PO":
                r1_dir.pack_forget()
                prod_add_frame.pack_forget()
                r1_po.pack(fill="x", pady=(SP_0, SP_6), before=r2)
                btn_reset_item.pack(side="left")
                lbl_notice.configure(text="Seluruh item berasal dari PO resmi supplier. Klik ganda baris atau tombol 'Ubah Qty Diterima' jika barang yang datang sebagian / parsial.")
                _on_po_selected()
            else:
                r1_po.pack_forget()
                btn_reset_item.pack_forget()
                r1_dir.pack(fill="x", pady=(SP_0, SP_6), before=r2)
                prod_add_frame.pack(fill="x", pady=(SP_0, SP_6), before=tbl_frame)
                lbl_notice.configure(text="Mode Penerimaan Langsung (Tanpa PO): Masukkan No Surat Jalan, pilih supplier & termin, lalu tambahkan produk melalui form 'Tambah Produk' di bawah.")
                gr_items_data.clear()
                _on_supp_dir_selected()

        rb_po.configure(command=_on_mode_change)
        rb_direct.configure(command=_on_mode_change)

        active_filtered_pos = []

        def _update_po_options(preferred_id=None):
            nonlocal active_filtered_pos
            open_pos_all = [p for p in getattr(self, "po_list", []) if p.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
            supp_flt_val = self.cb_po_supp_filter.get() if hasattr(self, "cb_po_supp_filter") else "Semua Supplier"
            supp_id_val = self._resolve_supplier_id(supp_flt_val)

            if supp_id_val:
                active_filtered_pos = [p for p in open_pos_all if p.get("supplier_id") == supp_id_val]
                if not active_filtered_pos:
                    active_filtered_pos = open_pos_all
            else:
                active_filtered_pos = open_pos_all

            if not active_filtered_pos:
                cb_po_ref.configure(values=["-- Tidak Ada PO Aktif --"])
                cb_po_ref.current(0)
                _on_po_selected()
                return

            po_vals = []
            target_idx = 0
            for idx_p, p in enumerate(active_filtered_pos):
                pr_ref = p.get('pr_no') or p.get('request_no') or '-'
                po_vals.append(f"{p['id']} - {p['po_no']} | {p.get('supplier_name', '-')} (PR: {pr_ref})")
                if preferred_id and p.get("id") == preferred_id:
                    target_idx = idx_p

            cb_po_ref.configure(values=po_vals)
            cb_po_ref.current(target_idx)
            _on_po_selected()

        def _do_reload_pos():
            btn_refresh_pos.configure(state="disabled", text="Memuat...")
            def _task():
                r = api_client.get_purchase_orders(store_id=store_id, limit=500) or []
                items_fresh = r.get("items", []) if isinstance(r, dict) else (r if isinstance(r, list) else [])
                return [it for it in items_fresh if it.get("status") in ("ORDERED", "PARTIAL_RECEIVED", "APPROVED")]
            def _done(fresh):
                if not dlg.winfo_exists(): return
                btn_refresh_pos.configure(state="normal", text="Segarkan")
                if fresh:
                    self.po_list = fresh
                _update_po_options()
            def _err(e):
                if not dlg.winfo_exists(): return
                btn_refresh_pos.configure(state="normal", text="Segarkan")
                messagebox.showerror("Error", f"Gagal memuat PO: {e}", parent=dlg)
            run_in_background(_task, on_done=_done, on_error=_err, root=dlg)

        btn_refresh_pos.configure(command=_do_reload_pos)

        # Edit Qty Diterima Dialog
        def _edit_selected_qty():
            sel = tree_gr_items.selection()
            if not sel:
                messagebox.showinfo("Pilih Item", "Pilih baris produk yang ingin diubah kuantitas dan harga fakturnya!", parent=dlg)
                return
            idx = int(sel[0])
            if idx < 0 or idx >= len(gr_items_data):
                return
            it = gr_items_data[idx]

            eq_dlg = tk.Toplevel(dlg)
            eq_dlg.title("Ubah Qty & Harga Beli Faktur")
            eq_dlg.geometry("450x420")
            eq_dlg.resizable(False, False)
            eq_dlg.configure(bg=BG_SURFACE_CARD)
            try:
                eq_dlg.grab_set()
            except Exception:
                pass
            center_window(eq_dlg, 450, 420, dlg)

            tk.Label(
                eq_dlg, text="Ubah Kuantitas & Harga Satuan Faktur",
                font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
            ).pack(pady=(SP_16, SP_4))

            tk.Label(
                eq_dlg, text=it['name'],
                font=FONT_EMPHASIS, fg=COLOR_BLUE, bg=BG_SURFACE_CARD, wraplength=410
            ).pack(pady=(SP_0, SP_8))

            f_inf = tk.Frame(eq_dlg, bg=BG_INPUT_MUTED, padx=SP_12, pady=SP_8, relief="solid", bd=1)
            f_inf.pack(fill="x", padx=SP_20, pady=(SP_0, SP_10))

            ord_disp = f"{int(it['ordered_qty']) if it['ordered_qty'] == int(it['ordered_qty']) else it['ordered_qty']:g}"
            rem_qty_val = it.get('remaining_qty', it['ordered_qty'])
            rem_disp = f"{int(rem_qty_val) if rem_qty_val == int(rem_qty_val) else rem_qty_val:g}"
            base_po_price = float(it.get('po_buy_price', it['buy_price']) or 0.0)

            tk.Label(f_inf, text=f"Barcode: {it.get('barcode', '-')}", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            if mode_var.get() == "PO":
                tk.Label(f_inf, text=f"Qty PO: {ord_disp} {it['unit']}  (Sisa Belum Datang: {rem_disp} {it['unit']})", font=FONT_LABEL, fg=COLOR_SUCCESS, bg=BG_INPUT_MUTED).pack(anchor="w")
                tk.Label(f_inf, text=f"Harga PO: {format_rupiah(base_po_price)}", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")
            else:
                tk.Label(f_inf, text=f"Mode: Penerimaan Langsung (Tanpa PO)", font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_INPUT_MUTED).pack(anchor="w")
                tk.Label(f_inf, text=f"Harga Master: {format_rupiah(base_po_price)}", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).pack(anchor="w")

            f_in = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD, padx=SP_20)
            f_in.pack(fill="x", pady=(SP_0, SP_6))
            f_in.columnconfigure(1, weight=1)

            # Row 0: Qty Datang
            tk.Label(f_in, text=f"Qty Datang ({it['unit']}) *:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
            ent_new_q = tk.Entry(f_in, font=FONT_SUB_SECTION, width=12, relief="solid", bd=1, justify="right")
            curr_q = it['received_qty']
            ent_new_q.insert(0, f"{int(curr_q) if curr_q == int(curr_q) else curr_q:g}")
            ent_new_q.grid(row=0, column=1, sticky="w", padx=(SP_10, 0), pady=SP_4)

            # Row 1: Harga Satuan Faktur
            tk.Label(f_in, text="Harga Satuan Faktur (Rp) *:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
            ent_new_p = tk.Entry(f_in, font=FONT_SUB_SECTION, width=18, relief="solid", bd=1, justify="right")
            curr_p = it['buy_price']
            ent_new_p.insert(0, f"{int(curr_p) if curr_p == int(curr_p) else curr_p:g}")
            ent_new_p.grid(row=1, column=1, sticky="w", padx=(SP_10, 0), pady=SP_4)

            # Feedback label (selisih harga dan preview subtotal)
            f_prev = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD, padx=SP_20)
            f_prev.pack(fill="x", pady=(SP_0, SP_10))

            lbl_diff = tk.Label(f_prev, text="", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD, anchor="w", justify="left")
            lbl_diff.pack(fill="x", pady=(SP_0, SP_2))

            lbl_subtot = tk.Label(f_prev, text="", font=FONT_EMPHASIS, fg=COLOR_SUCCESS, bg=BG_SURFACE_CARD, anchor="w", justify="left")
            lbl_subtot.pack(fill="x")

            def _update_preview(event=None):
                q_text = ent_new_q.get().strip().replace(",", ".")
                p_text = ent_new_p.get().strip()
                try:
                    q_val = float(q_text) if q_text else 0.0
                except ValueError:
                    q_val = 0.0

                try:
                    p_val = float(parse_rupiah_input(p_text)) if p_text else 0.0
                except Exception:
                    p_val = 0.0

                est_subtot = round(q_val * p_val, 2)
                lbl_subtot.configure(text=f"Estimasi Subtotal: {format_rupiah(est_subtot)}")

                if p_val > 0 and base_po_price > 0:
                    diff = p_val - base_po_price
                    if abs(diff) < 0.01:
                        lbl_diff.configure(text="Harga faktur sesuai dengan rujukan PO / Master.", fg=TEXT_MUTED)
                    elif diff > 0:
                        pct = (diff / base_po_price) * 100
                        lbl_diff.configure(text=f"Perhatian: Kenaikan harga faktur +{format_rupiah(diff)} (+{pct:.1f}% dari PO/Master)", fg=COLOR_YELLOW)
                    else:
                        pct = (abs(diff) / base_po_price) * 100
                        lbl_diff.configure(text=f"Penurunan harga faktur -{format_rupiah(abs(diff))} (-{pct:.1f}% dari PO/Master)", fg=COLOR_SUCCESS)
                else:
                    lbl_diff.configure(text="", fg=TEXT_MUTED)

            ent_new_q.bind("<KeyRelease>", _update_preview)
            ent_new_p.bind("<KeyRelease>", _update_preview)
            _update_preview()

            ent_new_q.focus_set()
            ent_new_q.select_range(0, "end")

            def _save_qty():
                val = ent_new_q.get().strip().replace(",", ".")
                try:
                    nq = float(val)
                except ValueError:
                    messagebox.showerror("Error", "Kuantitas diterima harus berupa angka positif valid!", parent=eq_dlg)
                    return
                if nq <= 0:
                    messagebox.showerror("Error", "Kuantitas harus lebih besar dari 0!", parent=eq_dlg)
                    return
                if mode_var.get() == "PO":
                    max_allowed = it.get("remaining_qty", it["ordered_qty"])
                    if nq > max_allowed:
                        disp_nq = f"{int(nq) if nq == int(nq) else nq:g}"
                        disp_max = f"{int(max_allowed) if max_allowed == int(max_allowed) else max_allowed:g}"
                        messagebox.showerror(
                            "Kuantitas Melebihi Sisa PO",
                            f"Qty diterima ({disp_nq} {it['unit']}) melebihi sisa PO yang belum dikirim ({disp_max} {it['unit']})!\n"
                            "Penerimaan barang tidak boleh melebihi sisa pesanan PO.",
                            parent=eq_dlg
                        )
                        return

                p_raw = ent_new_p.get().strip()
                try:
                    np = float(parse_rupiah_input(p_raw))
                except Exception:
                    messagebox.showerror("Error", "Harga satuan faktur harus berupa angka valid!", parent=eq_dlg)
                    return
                if np < 0:
                    messagebox.showerror("Error", "Harga satuan faktur tidak boleh bernilai negatif!", parent=eq_dlg)
                    return

                it['received_qty'] = nq
                it['buy_price'] = np
                it['subtotal'] = round(nq * np, 2)
                _refresh_gr_table()
                eq_dlg.destroy()

            f_btn = tk.Frame(eq_dlg, bg=BG_SURFACE_CARD)
            f_btn.pack(pady=(SP_4, SP_12))

            create_btn_save(
                f_btn, text="Simpan Perubahan", size="sm", command=_save_qty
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
                messagebox.showinfo("Pilih Baris", "Pilih baris produk yang ingin dihapus dari daftar penerimaan!", parent=dlg)
                return
            idx = int(sel[0])
            if 0 <= idx < len(gr_items_data):
                item_name = gr_items_data[idx]['name']
                if messagebox.askyesno(
                    "Konfirmasi Hapus",
                    f"Hapus '{item_name}' dari bukti penerimaan barang ini?",
                    parent=dlg
                ):
                    del gr_items_data[idx]
                    _refresh_gr_table()

        tbl_ctrl = tk.Frame(card, bg=BG_SURFACE_CARD)
        tbl_ctrl.pack(side="bottom", fill="x", pady=(SP_2, SP_2))

        btn_edit_item = create_btn_primary(
            tbl_ctrl, text="Ubah Qty & Harga Faktur", size="sm", command=_edit_selected_qty
        )
        btn_edit_item.pack(side="left", padx=(SP_0, SP_6))

        btn_del_item = create_btn_danger(
            tbl_ctrl, text="Hapus Baris", size="sm", command=_remove_gr_item
        )
        btn_del_item.pack(side="left", padx=(SP_0, SP_6))

        btn_reset_item = create_btn_secondary(
            tbl_ctrl, text="Muat Ulang Sesuai PO", size="sm", command=_on_po_selected
        )
        btn_reset_item.pack(side="left")

        lbl_loading = tk.Label(tbl_ctrl, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        lbl_loading.pack(side="left", padx=SP_10)

        lbl_total = tk.Label(tbl_ctrl, text="Total Nilai BPB: Rp 0", font=FONT_SUB_SECTION, fg=COLOR_SUCCESS, bg=BG_SURFACE_CARD)
        lbl_total.pack(side="right")

        # Initialize Mode
        _on_mode_change()
        if mode_var.get() == "PO":
            _update_po_options(preferred_id=preferred_po_id)

        def _submit_gr():
            rec_date_str = ent_rec_date.get().strip() or get_today_wib().strftime("%Y-%m-%d")
            try:
                tax_rate_val = float((ent_ppn.get().strip() or "0").replace(",", "."))
            except Exception:
                tax_rate_val = 0.0

            if not ent_sj.get().strip():
                messagebox.showwarning("Peringatan", "Nomor Surat Jalan dari supplier wajib diisi!", parent=dlg)
                ent_sj.focus_set()
                return

            if not gr_items_data:
                messagebox.showwarning("Peringatan", "Daftar barang yang diterima tidak boleh kosong!", parent=dlg)
                return

            active_items = [it for it in gr_items_data if it["received_qty"] > 0]
            if not active_items:
                messagebox.showwarning("Peringatan", "Minimal ada 1 barang yang memiliki Kuantitas Diterima > 0!", parent=dlg)
                return

            po = None
            if mode_var.get() == "PO":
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

                supp_id_sub = po.get("supplier_id")
                payload = {
                    "idempotency_key": uuid.uuid4().hex,
                    "po_id": po["id"],
                    "supplier_id": supp_id_sub,
                    "store_id": store_id,
                    "delivery_note_no": ent_sj.get().strip(),
                    "receipt_date": rec_date_str,
                    "tax_percent": tax_rate_val,
                    "notes": f"Penerimaan BPB dari PO #{po.get('po_no')}",
                    "items": [
                        {
                            "product_id": it["product_id"],
                            "received_qty": it["received_qty"],
                            "buy_price": it["buy_price"],
                            "rack_shelf_id": it.get("rack_shelf_id"),
                            "notes": ""
                        }
                        for it in active_items
                    ]
                }
            else:
                sel_supp = cb_supp_dir.get().strip()
                if not sel_supp or sel_supp.startswith("--"):
                    messagebox.showwarning("Peringatan", "Pilih supplier penerimaan barang langsung terlebih dahulu!", parent=dlg)
                    return
                try:
                    direct_supp_id = int(sel_supp.split()[0])
                except Exception:
                    messagebox.showerror("Error", "Pilihan supplier tidak valid!", parent=dlg)
                    return

                term_raw = cb_term_dir.get().strip().upper()
                direct_term = "CASH" if ("CASH" in term_raw or "TUNAI" in term_raw) else "TEMPO"
                due_val = ent_due_date.get().strip() if direct_term == "TEMPO" else None

                payload = {
                    "idempotency_key": uuid.uuid4().hex,
                    "po_id": None,
                    "supplier_id": direct_supp_id,
                    "store_id": store_id,
                    "delivery_note_no": ent_sj.get().strip(),
                    "receipt_date": rec_date_str,
                    "payment_term": direct_term,
                    "payment_due_date": due_val,
                    "tax_percent": tax_rate_val,
                    "notes": f"Penerimaan Langsung (Tanpa PO) - Termin: {direct_term}",
                    "items": [
                        {
                            "product_id": it["product_id"],
                            "received_qty": it["received_qty"],
                            "buy_price": it["buy_price"],
                            "rack_shelf_id": it.get("rack_shelf_id"),
                            "notes": ""
                        }
                        for it in active_items
                    ]
                }

            lbl_loading.configure(text="Sedang menyimpan BPB & memperbarui stok gudang...")
            btn_save_gr.configure(state="disabled", text="Menyimpan...")

            def _task():
                return api_client.create_goods_receipt(payload)

            def _on_done(res):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_gr.configure(state="normal", text="Simpan Penerimaan (BPB)")

                # Notifikasi Telegram
                try:
                    tot_val = sum(float(it.get("received_qty", 0)) * float(it.get("buy_price", 0)) for it in active_items)
                    rcv_by = getattr(self.main_app, "current_user", {}).get("full_name", "Staff") if self.main_app else "Staff"
                    po_no_disp = str(po.get("po_no", "-")) if po else "Direct (Tanpa PO)"
                    supp_name_disp = str(po.get("supplier_name", "-")) if po else (cb_supp_dir.get().strip() if hasattr(cb_supp_dir, "get") else "-")
                    from desktop.views.telegram_notifier import notify_bpb_received
                    notify_bpb_received(
                        receipt_no=str(res.get("receipt_no") or res.get("data", {}).get("receipt_no", "BPB-NEW")),
                        po_no=po_no_disp,
                        delivery_note=str(ent_sj.get().strip()),
                        supplier_name=supp_name_disp,
                        received_by=rcv_by,
                        items_summary=[{
                            "name": it.get("name") or it.get("product_name") or f"Produk #{it['product_id']}",
                            "qty": it.get("received_qty", 0),
                            "unit": it.get("unit", "PCS"),
                            "subtotal": float(it.get("received_qty", 0)) * float(it.get("buy_price", 0))
                        } for it in active_items],
                        total_amount=tot_val
                    )
                except Exception as tg_err:
                    print(f"[Telegram BPB Error]: {tg_err}")

                price_changed_items = [
                    it for it in active_items
                    if it.get("po_buy_price") is not None and round(it["buy_price"], 2) != round(it.get("po_buy_price", 0), 2)
                ]
                success_msg = res.get("message", "Penerimaan BPB berhasil disimpan!")
                if price_changed_items:
                    success_msg += f"\n\nCatatan: Terdapat {len(price_changed_items)} produk dengan penyesuaian harga faktur baru. Harga beli master & HPP telah diperbarui otomatis."
                messagebox.showinfo("Sukses", success_msg, parent=dlg)
                dlg.destroy()
                self.load_data()

                # Segarkan tampilan posisi stok dan rekap mutasi jika sedang aktif
                try:
                    if self.main_app and hasattr(self.main_app, "views"):
                        inv_v = self.main_app.views.get("inventory")
                        if inv_v and hasattr(inv_v, "load_data"):
                            inv_v.load_data()
                    open_wins = getattr(self.main_app, "_open_report_windows", {})
                    rep_w = open_wins.get("report_movement_summary")
                    if rep_w and hasattr(rep_w, "_report_view") and hasattr(rep_w._report_view, "load_summary_data"):
                        rep_w._report_view.load_summary_data()
                except Exception:
                    pass

            def _on_err(err):
                if not dlg.winfo_exists(): return
                lbl_loading.configure(text="")
                btn_save_gr.configure(state="normal", text="Simpan Penerimaan (BPB)")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save_gr.configure(command=_submit_gr)

    # -------------------------------------------------------------------------
    # CETAK & DETAIL BPB (TAB 2)
    # -------------------------------------------------------------------------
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

        if not gr.get("items"):
            def _task():
                return api_client.get_goods_receipt(gr["id"])
            def _done(fresh_gr):
                if not self.winfo_exists(): return
                self._do_print_gr_dialog(fresh_gr or gr)
            def _err(err):
                if not self.winfo_exists(): return
                self._do_print_gr_dialog(gr)
            run_in_background(_task, on_done=_done, on_error=_err, root=self)
            return

        self._do_print_gr_dialog(gr)

    def _do_print_gr_dialog(self, gr):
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
            rq = float(it.get('received_qty', 0.0) or 0.0)
            rq_disp = f"{int(rq) if rq == int(rq) else rq:g}"
            qty_str = f"{rq_disp} {it.get('unit', '')}".strip()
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
        ReceiptDialog(self, f"Lembar BPB {gr.get('receipt_no', '-')}", txt, open_drawer=False)

    def view_selected_gr_details(self):
        sel = self.tree_gr.selection()
        if not sel:
            messagebox.showinfo("Pilih BPB", "Pilih baris Bukti Penerimaan Barang yang ingin dilihat detailnya!", parent=self)
            return
        gr = next((g for g in self.gr_list if g["id"] == int(sel[0])), None)
        if not gr: return

        if not gr.get("items"):
            def _task():
                return api_client.get_goods_receipt(gr["id"])
            def _done(detail_gr):
                if not self.winfo_exists(): return
                self.open_view_gr_detail_dialog(detail_gr or gr)
            def _err(err):
                if not self.winfo_exists(): return
                self.open_view_gr_detail_dialog(gr)
            run_in_background(_task, on_done=_done, on_error=_err, root=self)
        else:
            self.open_view_gr_detail_dialog(gr)

    def open_view_gr_detail_dialog(self, gr):
        dlg = tk.Toplevel(self)
        dlg.title(f"Detail Penerimaan Barang - {gr.get('receipt_no', '-')}")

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
            header, text="Daftar", font=FONT_PAGE_TITLE,
            bg=COLOR_SKY, fg=BG_MODAL_HEADER, width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Detail Bukti Penerimaan Barang: {gr.get('receipt_no', '-')}",
            font=FONT_SECTION, fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Rincian Dokumen Penerimaan Barang (BPB / LPB) Masuk Gudang",
            font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_HEADER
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

        # Info Frame
        info_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        info_frame.pack(fill="x", pady=(SP_0, SP_10))

        info_frame.columnconfigure(0, weight=1)
        info_frame.columnconfigure(1, weight=1)
        info_frame.columnconfigure(2, weight=1)

        # Col 1
        col1 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col1.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))

        c1_r1 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r1.pack(fill="x", pady=SP_2)
        tk.Label(c1_r1, text="Nomor BPB:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r1, text=gr.get("receipt_no", "-"), font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        c1_r2 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r2.pack(fill="x", pady=SP_2)
        tk.Label(c1_r2, text="Nomor PO:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r2, text=gr.get("po_no", "-"), font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        c1_r3 = tk.Frame(col1, bg=BG_INPUT_MUTED)
        c1_r3.pack(fill="x", pady=SP_2)
        tk.Label(c1_r3, text="Tgl Terima:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c1_r3, text=gr.get("receipt_date", "-"), font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")

        # Col 2
        col2 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col2.grid(row=0, column=1, sticky="nsew", padx=(SP_0, SP_16))

        c2_r1 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r1.pack(fill="x", pady=SP_2)
        tk.Label(c2_r1, text="Supplier:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r1, text=gr.get("supplier_name", "-"), font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        c2_r2 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r2.pack(fill="x", pady=SP_2)
        tk.Label(c2_r2, text="Surat Jalan:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r2, text=gr.get("delivery_note_no", "-"), font=FONT_CAPTION, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED).pack(side="left")

        c2_r3 = tk.Frame(col2, bg=BG_INPUT_MUTED)
        c2_r3.pack(fill="x", pady=SP_2)
        tk.Label(c2_r3, text="Catatan:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c2_r3, text=gr.get("notes", "-"), font=FONT_MICRO, fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED).pack(side="left")

        # Col 3
        col3 = tk.Frame(info_frame, bg=BG_INPUT_MUTED)
        col3.grid(row=0, column=2, sticky="nsew")

        c3_r1 = tk.Frame(col3, bg=BG_INPUT_MUTED)
        c3_r1.pack(fill="x", pady=SP_2)
        tk.Label(c3_r1, text="Penerima:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED, width=11, anchor="w").pack(side="left")
        tk.Label(c3_r1, text=gr.get("received_by", "-"), font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED).pack(side="left")

        # Rekapan Summary Box
        items = gr.get("items", [])
        total_items_count = len(items)
        total_qty = sum(float(it.get("received_qty", 0.0) or 0.0) for it in items)
        unit_counts = {}
        for it in items:
            u = it.get("unit", "PCS")
            unit_counts[u] = unit_counts.get(u, 0.0) + float(it.get("received_qty", 0.0) or 0.0)
        unit_summary_str = ", ".join([f"{int(qty) if qty == int(qty) else qty:g} {u}" for u, qty in unit_counts.items()]) if unit_counts else f"{int(total_qty) if total_qty == int(total_qty) else total_qty:g} Unit"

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
            font=FONT_LABEL, fg=COLOR_SUCCESS, bg=BG_SUCCESS
        ).pack(side="left")

        if tax_amt_val > 0 or dpp_val > 0:
            summary_tot_str = f"Subtotal: {format_rupiah(subtotal_val)}  |  DPP: {format_rupiah(dpp_val)}  |  PPN ({tax_pct_val:g}%): {format_rupiah(tax_amt_val)}  |  Total Tagihan: {format_rupiah(grand_total_val)}"
        else:
            summary_tot_str = f"Total Nilai BPB (Non-PKP): {format_rupiah(subtotal_val)}"

        tk.Label(
            recap_box,
            text=summary_tot_str,
            font=FONT_EMPHASIS, fg=COLOR_SUCCESS, bg=BG_SUCCESS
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
            rq = float(it.get('received_qty', 0.0) or 0.0)
            rq_disp = f"{int(rq) if rq == int(rq) else rq:g}"
            qty_str = f"{rq_disp} {it.get('unit', 'PCS')}"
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
