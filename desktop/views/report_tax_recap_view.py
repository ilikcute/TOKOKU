import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import timedelta

from desktop.locale_id import get_today_wib, get_now_wib
from desktop.export_helper import sanitize_excel_row

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_MODAL_HEADER,
    BG_SIDEBAR_HOVER,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_CYAN,
    COLOR_GREEN,
    COLOR_RED,
    COLOR_YELLOW,
    FONT_MONO,
    FONT_SUB_SECTION,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    center_window,
    format_rupiah,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.design_system import (
    FONT_BODY,
    FONT_CAPTION,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_SECTION,
    FONT_SUB_SECTION,
    ds_search_entry,
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_cancel, create_btn_datepicker
)
from desktop.views.modal_helper import setup_modal_window
from desktop.views.pagination_helper import TablePaginator


class TaxInvoiceStandardModal(tk.Toplevel):
    """
    Modal Dialog Pratinjau & Cetak Dokumen Faktur Pajak Standar / Komersial.
    Sesuai ketentuan PER-03/PJ/2022 dokumen yang dipersamakan dengan Faktur Pajak
    lengkap dengan Identitas PKP Penjual, Identitas Pembeli (NIK/NPWP), dan Rincian BKP.
    """
    def __init__(self, parent, invoice_data, store_profile=None):
        super().__init__(parent)
        self.invoice_data = invoice_data
        self.store_profile = store_profile or {}
        
        trx_no = invoice_data.get("transaction_no", "-")
        setup_modal_window(self, parent, width=860, height=680, title=f"Dokumen Faktur Pajak Standar: {trx_no}")
        self._build_ui()

    def _build_ui(self):
        # 1. Header Bar
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_12)
        header.pack(fill="x", side="top")

        tk.Label(
            header, text="DOKUMEN FAKTUR PAJAK STANDAR / KOMERSIAL",
            font=FONT_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(side="left")

        lbl_no = tk.Label(
            header, text=f"Ref. {self.invoice_data.get('transaction_no', '-')}",
            font=FONT_SUB_SECTION, fg=TEXT_ON_DARK, bg=BG_SIDEBAR_HOVER,
            padx=SP_12, pady=SP_4, relief="solid", bd=1
        )
        lbl_no.pack(side="right")

        # Bottom Action Bar
        bottom_bar = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        bottom_bar.pack(fill="x", side="bottom")

        btn_close = create_btn_secondary(
            bottom_bar, text="Tutup", command=self.destroy, padx=SP_16, pady=SP_6
        )
        btn_close.pack(side="right")

        btn_save_txt = create_btn_save(
            bottom_bar, text="Simpan Dokumen Teks", command=self._save_as_text, padx=SP_16, pady=SP_6, variant="outline"
        )
        btn_save_txt.pack(side="right", padx=(SP_0, SP_10))

        # Main Scrollable Preview
        main_frame = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        main_frame.pack(fill="both", expand=True)

        txt_card = ctk.CTkFrame(main_frame, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        txt_card.pack(fill="both", expand=True)

        self.txt_preview = tk.Text(
            txt_card, font=FONT_MONO, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            wrap="none", padx=SP_12, pady=SP_12, bd=0
        )
        v_sc = ttk.Scrollbar(txt_card, orient="vertical", command=self.txt_preview.yview)
        h_sc = ttk.Scrollbar(txt_card, orient="horizontal", command=self.txt_preview.xview)
        self.txt_preview.configure(yscrollcommand=v_sc.set, xscrollcommand=h_sc.set)

        v_sc.pack(side="right", fill="y")
        h_sc.pack(side="bottom", fill="x")
        self.txt_preview.pack(side="left", fill="both", expand=True)

        # Generate Dokumen Text
        doc_text = self._generate_invoice_document_text()
        self.txt_preview.insert("1.0", doc_text)
        self.txt_preview.configure(state="disabled")

    def _generate_invoice_document_text(self):
        store_name = self.store_profile.get("name") or client_config.get("store_name", "TOKOKU RETAIL & GROSIR")
        store_npwp = self.store_profile.get("npwp") or client_config.get("store_npwp") or client_config.get("npwp", "00.000.000.0-000.000")
        store_addr = self.store_profile.get("address") or client_config.get("store_address") or client_config.get("address", "-")

        inv = self.invoice_data
        cust_name = inv.get("customer_name", "Konsumen Akhir")
        cust_nik = inv.get("customer_nik_npwp", "000000000000000")
        cust_addr = inv.get("customer_address", "-")
        trx_no = inv.get("transaction_no", "-")
        trx_date = inv.get("date", "-")

        dpp_val = float(inv.get("dpp", 0.0))
        tax_val = float(inv.get("tax_amount", 0.0))
        grand_val = float(inv.get("grand_total", 0.0))

        lines = [
            "=" * 78,
            f"FAKTUR PAJAK STANDAR / DOKUMEN YANG DIPERSAMAKAN DENGAN FAKTUR PAJAK".center(78),
            f"Sesuai UU PPN 1984 & PER-03/PJ/2022".center(78),
            "=" * 78,
            f"Kode & Nomor Seri Faktur / Ref : {trx_no}",
            f"Tanggal Faktur Pajak           : {trx_date}",
            "-" * 78,
            "PENGUSAHA KENA PAJAK (PENJUAL):",
            f"  Nama PKP    : {store_name}",
            f"  NPWP PKP    : {store_npwp}",
            f"  Alamat PKP  : {store_addr}",
            "-" * 78,
            "PEMBELI BARANG KENA PAJAK / PENERIMA JASA KENA PAJAK:",
            f"  Nama Pembeli: {cust_name}",
            f"  NIK / NPWP  : {cust_nik}",
            f"  Alamat      : {cust_addr}",
            "=" * 78,
            f"{'No':<4} {'Nama Barang Kena Pajak':<32} {'Qty':>6} {'Harga Satuan':>14} {'Total (Rp)':>16}",
            "-" * 78,
        ]

        items = inv.get("items", [])
        has_non_taxable = False
        if items:
            for idx, it in enumerate(items, 1):
                is_taxable = it.get("is_taxable", True)
                if not is_taxable:
                    has_non_taxable = True
                p_name_raw = it.get("product_name", "-")[:28]
                p_name = p_name_raw if is_taxable else f"{p_name_raw} *"
                qty = it.get("qty", 1)
                pr = it.get("sell_price", 0)
                sub = it.get("subtotal", 0)
                lines.append(f"{idx:<4} {p_name:<32} {qty:>6.1f} {format_rupiah(pr):>14} {format_rupiah(sub):>16}")
        else:
            lines.append(f"{1:<4} {'Penyerahan Barang Kena Pajak (POS)':<32} {1:>6} {format_rupiah(dpp_val):>14} {format_rupiah(dpp_val):>16}")

        if has_non_taxable:
            lines.append("  *) Barang Tidak Kena PPN / Bebas PPN (Non-BKP)")

        lines.extend([
            "-" * 78,
            f"{'Dasar Pengenaan Pajak (DPP)':<60} : {format_rupiah(dpp_val):>15}",
            f"{'PPN (Pajak Pertambahan Nilai)':<60} : {format_rupiah(tax_val):>15}",
            f"{'PPNBM (Pajak Penjualan Barang Mewah)':<60} : {'Rp 0':>15}",
            "=" * 78,
            f"{'TOTAL YANG DIBAYARKAN':<60} : {format_rupiah(grand_val):>15}",
            "=" * 78,
            "",
            "Pemberitahuan:",
            "• Faktur ini merupakan bukti pungutan PPN yang sah dan dapat dikreditkan oleh",
            "  Pembeli PKP sesuai ketentuan peraturan perpajakan yang berlaku.",
            "• Transaksi telah tervalidasi dan terekam di sistem Tokoku POS & Retail Inventory.",
            "",
            f"Dicetak otomatis pada: {get_now_wib().strftime('%d/%m/%Y %H:%M:%S')} WIB",
            "=" * 78,
        ])

        return "\n".join(lines)

    def _save_as_text(self):
        trx_no = self.invoice_data.get("transaction_no", "faktur").replace("/", "_")
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Dokumen Faktur Pajak Teks",
            defaultextension=".txt",
            initialfile=f"Faktur_Pajak_{trx_no}.txt",
            filetypes=[("Text File", "*.txt"), ("All Files", "*.*")]
        )
        if not filename:
            return

        try:
            content = self._generate_invoice_document_text()
            with open(filename, "w", encoding="utf-8") as f:
                f.write(content)
            messagebox.showinfo("Berhasil", f"Dokumen Faktur Pajak berhasil disimpan ke:\n{filename}", parent=self)
        except Exception as e:
            messagebox.showerror("Gagal Simpan", f"Terjadi kesalahan saat menyimpan file: {str(e)}", parent=self)


class ReportTaxRecapView(tk.Frame):
    """
    ⚡ Layar Khusus Rekapitulasi PPN & Dokumen e-Faktur Pajak (SPT Masa PPN 1111).
    Menyediakan:
    1. Rekonsiliasi Fiskal Lengkap (PPN Keluaran, Masukan, Retur Penjualan, Retur Pembelian).
    2. Status Kurang / Lebih Bayar (SPT Masa).
    3. Tabulasi Drilldown Pajak Keluaran, Pajak Masukan, dan Nota Retur.
    4. Generator & Ekspor File CSV Impor Resmi e-Faktur DJP (FK & OF / FM).
    5. Pratinjau & Cetak Dokumen Faktur Pajak Standar.
    6. Ekspor Excel Lengkap Rekap SPT Masa PPN.
    """
    def __init__(self, parent, main_app=None, current_user=None, **kwargs):
        super().__init__(parent, bg=BG_MAIN)
        self.parent = parent
        self.main_app = main_app
        if current_user:
            self.current_user = current_user
        elif hasattr(main_app, "current_user") and main_app.current_user:
            self.current_user = main_app.current_user
        else:
            self.current_user = {}

        # Data Cache
        self.tax_summary = {}
        self.tax_details = {}
        self.stores_list = []
        self.store_profile = {}

        self._build_ui()

    def _build_ui(self):
        # 1. Filter & Action Toolbar Card (Compact 2-row layout like AP/AR)
        filter_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        filter_card.pack(fill="x", padx=SP_16, pady=(SP_8, SP_4))

        tb = tk.Frame(filter_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        # Row 1: Judul Modul, Status Sync, & Tombol Ekspor
        tb_r1 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            tb_r1, text="REKAPITULASI PPN & e-FAKTUR PAJAK",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(SP_2, SP_10))

        create_btn_secondary(
            tb_r1, text="Segarkan", command=self.load_data, size="sm"
        ).pack(side="right")

        btn_efaktur = create_btn_success(
            tb_r1, text="Export e-Faktur (CSV)", command=self._export_efaktur_modal, size="sm"
        )
        btn_efaktur.pack(side="right", padx=SP_4)

        btn_export_excel = create_btn_outline(
            tb_r1, text="Export Rekap (Excel)", command=self._export_excel, size="sm"
        )
        btn_export_excel.pack(side="right", padx=SP_4)

        self.lbl_status_sync = tk.Label(
            tb_r1, text="● Siap Memuat", font=FONT_LABEL,
            fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_status_sync.pack(side="right", padx=(SP_0, SP_10))

        # Row 2: Filter Controls
        tb_r2 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r2.pack(fill="x")

        # Store Combobox
        tk.Label(tb_r2, text="Cabang:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))
        self.cb_store = ttk.Combobox(tb_r2, values=["Semua Cabang / Toko"], state="readonly", width=18)
        self.cb_store.current(0)
        self.cb_store.pack(side="left", padx=(SP_0, SP_10), ipady=2)
        self.cb_store.bind("<<ComboboxSelected>>", lambda e: self.load_data())

        # Shortcut Buttons
        btn_this_month = create_btn_outline(tb_r2, text="Bulan Ini", size="sm", command=self._set_this_month)
        btn_this_month.pack(side="left", padx=(SP_0, SP_4))

        btn_last_month = create_btn_outline(tb_r2, text="Bulan Lalu", size="sm", command=self._set_last_month)
        btn_last_month.pack(side="left", padx=(SP_0, SP_8))

        # Date Pickers
        tk.Label(tb_r2, text="Periode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))

        first_day_month = get_today_wib().replace(day=1)
        self.ent_start_date = ds_search_entry(
            tb_r2, placeholder="", width=12, font=FONT_CAPTION
        )
        self.ent_start_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_start_date.insert(0, first_day_month.strftime("%Y-%m-%d"))

        btn_start_cal = create_btn_datepicker(
            tb_r2, size="filter", command=lambda: self._open_datepicker(self.ent_start_date, companion_entry=self.ent_end_date)
        )
        btn_start_cal.pack(side="left", padx=(SP_0, SP_4))

        tk.Label(tb_r2, text="s/d", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=(SP_0, SP_4))

        self.ent_end_date = ds_search_entry(
            tb_r2, placeholder="", width=12, font=FONT_CAPTION
        )
        self.ent_end_date.pack(side="left", padx=(SP_0, SP_2))
        self.ent_end_date.insert(0, get_today_wib().strftime("%Y-%m-%d"))

        btn_end_cal = create_btn_datepicker(
            tb_r2, size="filter", command=lambda: self._open_datepicker(self.ent_end_date, companion_entry=self.ent_start_date)
        )
        btn_end_cal.pack(side="left", padx=(SP_0, SP_10))

        # Action Buttons on Right
        btn_filter = create_btn_primary(tb_r2, text="Tampilkan", command=self.load_data, size="sm")
        btn_filter.pack(side="left", padx=SP_2)

        # Summary Info Label di Kanan Toolbar (selaras dengan AP/AR)
        self.lbl_spt_summary = tk.Label(
            tb_r2, text="SPT: NIHIL (Rp 0)", font=FONT_LABEL,
            fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_spt_summary.pack(side="right", padx=(SP_0, SP_4))

        # 3. KPI Cards Banner (Unmapped for compact layout like AP/AR, kept for compatibility)
        self.kpi_banner = tk.Frame(self, bg=BG_MAIN)
        self._build_kpi_cards()

        # 4. Main Notebook Tabs
        main_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_card.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_8))

        self.notebook = ttk.Notebook(main_card)
        self.notebook.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

        # Tab 1: Form Induk SPT Masa
        self.tab_spt = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_spt, text="Form Rekonsiliasi SPT Masa PPN")
        self._build_tab_spt()

        # Tab 2: Pajak Keluaran
        self.tab_keluaran = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_keluaran, text="Pajak Keluaran (Penjualan)")
        self._build_tab_keluaran()

        # Tab 3: Pajak Masukan
        self.tab_masukan = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_masukan, text="Pajak Masukan (BPB Pembelian)")
        self._build_tab_masukan()

        # Tab 4: Pembalikan Retur
        self.tab_retur = tk.Frame(self.notebook, bg=BG_SURFACE_CARD)
        self.notebook.add(self.tab_retur, text="Nota Retur (Pembalik Pajak)")
        self._build_tab_retur()

    def _build_kpi_cards(self):
        for w in self.kpi_banner.winfo_children():
            w.destroy()

        self.kpi_banner.columnconfigure(0, weight=1)
        self.kpi_banner.columnconfigure(1, weight=1)
        self.kpi_banner.columnconfigure(2, weight=1)
        self.kpi_banner.columnconfigure(3, weight=1)
        self.kpi_banner.columnconfigure(4, weight=1)

        # 1. PPN Keluaran Bruto
        c1 = ctk.CTkFrame(self.kpi_banner, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        c1.grid(row=0, column=0, sticky="nsew", padx=(0, SP_4), pady=0)
        p1 = tk.Frame(c1, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        p1.pack(fill="both", expand=True)
        tk.Label(p1, text="PPN KELUARAN BRUTO", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.lbl_kpi_keluaran_bruto = tk.Label(p1, text="Rp 0", font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD)
        self.lbl_kpi_keluaran_bruto.pack(anchor="w", pady=(SP_2, SP_0))
        self.lbl_sub_keluaran = tk.Label(p1, text="DPP: Rp 0 | 0 Trx", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_sub_keluaran.pack(anchor="w")

        # 2. Retur Penjualan
        c2 = ctk.CTkFrame(self.kpi_banner, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        c2.grid(row=0, column=1, sticky="nsew", padx=SP_4, pady=0)
        p2 = tk.Frame(c2, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        p2.pack(fill="both", expand=True)
        tk.Label(p2, text="RETUR PENJUALAN", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.lbl_kpi_retur_jual = tk.Label(p2, text="Rp 0", font=FONT_SUB_SECTION, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.lbl_kpi_retur_jual.pack(anchor="w", pady=(SP_2, SP_0))
        self.lbl_sub_retur_jual = tk.Label(p2, text="Pengurang Keluaran", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_sub_retur_jual.pack(anchor="w")

        # 3. PPN Masukan Bruto
        c3 = ctk.CTkFrame(self.kpi_banner, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        c3.grid(row=0, column=2, sticky="nsew", padx=SP_4, pady=0)
        p3 = tk.Frame(c3, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        p3.pack(fill="both", expand=True)
        tk.Label(p3, text="PPN MASUKAN BRUTO", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.lbl_kpi_masukan_bruto = tk.Label(p3, text="Rp 0", font=FONT_SUB_SECTION, fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_kpi_masukan_bruto.pack(anchor="w", pady=(SP_2, SP_0))
        self.lbl_sub_masukan = tk.Label(p3, text="DPP: Rp 0 | 0 BPB", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_sub_masukan.pack(anchor="w")

        # 4. Retur Pembelian
        c4 = ctk.CTkFrame(self.kpi_banner, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        c4.grid(row=0, column=3, sticky="nsew", padx=SP_4, pady=0)
        p4 = tk.Frame(c4, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        p4.pack(fill="both", expand=True)
        tk.Label(p4, text="RETUR PEMBELIAN", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(anchor="w")
        self.lbl_kpi_retur_beli = tk.Label(p4, text="Rp 0", font=FONT_SUB_SECTION, fg=COLOR_YELLOW, bg=BG_SURFACE_CARD)
        self.lbl_kpi_retur_beli.pack(anchor="w", pady=(SP_2, SP_0))
        self.lbl_sub_retur_beli = tk.Label(p4, text="Pengurang Masukan", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_sub_retur_beli.pack(anchor="w")

        # 5. Status Kurang / Lebih Bayar
        c5 = ctk.CTkFrame(self.kpi_banner, fg_color=BG_SURFACE_CARD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        c5.grid(row=0, column=4, sticky="nsew", padx=(SP_4, 0), pady=0)
        p5 = tk.Frame(c5, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        p5.pack(fill="both", expand=True)
        self.lbl_kpi_badge_title = tk.Label(p5, text="STATUS SPT MASA", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_kpi_badge_title.pack(anchor="w")
        self.lbl_kpi_status_nominal = tk.Label(p5, text="Rp 0", font=FONT_SUB_SECTION, fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        self.lbl_kpi_status_nominal.pack(anchor="w", pady=(SP_2, SP_0))
        self.lbl_sub_status = tk.Label(p5, text="Nihil (Seimbang)", font=FONT_MICRO, fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        self.lbl_sub_status.pack(anchor="w")

    def _build_tab_spt(self):
        container = tk.Frame(self.tab_spt, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        container.pack(fill="both", expand=True)

        info_header = tk.Label(
            container, text="RINGKASAN REKONSILIASI FISKAL SPT MASA PPN (FORMULIR INDUK 1111)",
            font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        info_header.pack(anchor="w", pady=(0, SP_8))

        # Tabel SPT Table Frame
        tbl_frame = ctk.CTkFrame(container, fg_color=BG_INPUT_FIELD, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("bagian", "uraian", "dpp", "ppn", "keterangan")
        self.tree_spt = ttk.Treeview(tbl_frame, columns=cols, show="headings", selectmode="browse", height=12)

        self.tree_spt.heading("bagian", text="Bagian")
        self.tree_spt.heading("uraian", text="Uraian Transaksi Penyerahan & Perolehan")
        self.tree_spt.heading("dpp", text="Dasar Pengenaan Pajak / DPP (Rp)")
        self.tree_spt.heading("ppn", text="PPN (Rp)")
        self.tree_spt.heading("keterangan", text="Keterangan Rekonsiliasi")

        self.tree_spt.column("bagian", width=120, anchor="center")
        self.tree_spt.column("uraian", width=340, anchor="w")
        self.tree_spt.column("dpp", width=180, anchor="e")
        self.tree_spt.column("ppn", width=180, anchor="e")
        self.tree_spt.column("keterangan", width=220, anchor="w")

        setup_treeview_zebra_striping(self.tree_spt)
        self.tree_spt.pack(fill="both", expand=True, padx=SP_6, pady=SP_6)

    def _build_tab_keluaran(self):
        container = tk.Frame(self.tab_keluaran, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        container.pack(fill="both", expand=True)

        # Action Toolbar
        action_bar = tk.Frame(container, bg=BG_SURFACE_CARD, pady=SP_4)
        action_bar.pack(fill="x", side="bottom")

        btn_preview_inv = create_btn_primary(
            action_bar, text="Pratinjau / Cetak Faktur Pajak Standar",
            command=self._on_preview_invoice_click, size="sm"
        )
        btn_preview_inv.pack(side="left")

        tk.Label(
            action_bar, text="* Klik ganda baris untuk melihat rincian item & mencetak Faktur Pajak Standar",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=SP_12)

        # Treeview Keluaran
        tbl_frame = tk.Frame(container, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "trx_no", "date", "customer", "nik_npwp", "dpp", "ppn", "grand_total", "pay_method", "items_count")
        self.tree_keluaran = ttk.Treeview(tbl_frame, columns=cols, show="headings", selectmode="browse")

        self.tree_keluaran.heading("no", text="No")
        self.tree_keluaran.heading("trx_no", text="No. Transaksi / Faktur")
        self.tree_keluaran.heading("date", text="Tanggal")
        self.tree_keluaran.heading("customer", text="Nama Pelanggan")
        self.tree_keluaran.heading("nik_npwp", text="NIK / NPWP")
        self.tree_keluaran.heading("dpp", text="DPP (Rp)")
        self.tree_keluaran.heading("ppn", text="PPN Keluaran (Rp)")
        self.tree_keluaran.heading("grand_total", text="Grand Total (Rp)")
        self.tree_keluaran.heading("pay_method", text="Metode")
        self.tree_keluaran.heading("items_count", text="Jml Item")

        self.tree_keluaran.column("no", width=40, anchor="center")
        self.tree_keluaran.column("trx_no", width=160, anchor="w")
        self.tree_keluaran.column("date", width=130, anchor="center")
        self.tree_keluaran.column("customer", width=160, anchor="w")
        self.tree_keluaran.column("nik_npwp", width=140, anchor="center")
        self.tree_keluaran.column("dpp", width=120, anchor="e")
        self.tree_keluaran.column("ppn", width=120, anchor="e")
        self.tree_keluaran.column("grand_total", width=120, anchor="e")
        self.tree_keluaran.column("pay_method", width=80, anchor="center")
        self.tree_keluaran.column("items_count", width=65, anchor="center")

        setup_treeview_zebra_striping(self.tree_keluaran)

        v_sc = ttk.Scrollbar(tbl_frame, orient="vertical", command=self.tree_keluaran.yview)
        h_sc = ttk.Scrollbar(tbl_frame, orient="horizontal", command=self.tree_keluaran.xview)
        self.tree_keluaran.configure(yscrollcommand=v_sc.set, xscrollcommand=h_sc.set)

        self.tree_keluaran.pack(side="left", fill="both", expand=True)
        v_sc.pack(side="right", fill="y")
        self.tree_keluaran.bind("<Double-1>", lambda e: self._on_preview_invoice_click())

    def _build_tab_masukan(self):
        container = tk.Frame(self.tab_masukan, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        container.pack(fill="both", expand=True)

        self.paginator_masukan = TablePaginator(container, self._render_tab_masukan, page_size=25, bg=BG_SURFACE_CARD)
        self.paginator_masukan.pack(fill="x", side="bottom", pady=(SP_6, SP_0))

        tbl_frame = tk.Frame(container, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "receipt_no", "delivery_note_no", "date", "supplier", "npwp", "is_pkp", "dpp", "ppn_pct", "ppn_val", "grand_total")
        self.tree_masukan = ttk.Treeview(tbl_frame, columns=cols, show="headings", selectmode="browse")

        self.tree_masukan.heading("no", text="No")
        self.tree_masukan.heading("receipt_no", text="No. BPB / LPB")
        self.tree_masukan.heading("delivery_note_no", text="No. Faktur / SJ Supplier")
        self.tree_masukan.heading("date", text="Tanggal BPB")
        self.tree_masukan.heading("supplier", text="Nama Supplier")
        self.tree_masukan.heading("npwp", text="NPWP Supplier")
        self.tree_masukan.heading("is_pkp", text="Status PKP")
        self.tree_masukan.heading("dpp", text="DPP (Rp)")
        self.tree_masukan.heading("ppn_pct", text="Tarif %")
        self.tree_masukan.heading("ppn_val", text="PPN Masukan (Rp)")
        self.tree_masukan.heading("grand_total", text="Grand Total (Rp)")

        self.tree_masukan.column("no", width=40, anchor="center")
        self.tree_masukan.column("receipt_no", width=140, anchor="w")
        self.tree_masukan.column("delivery_note_no", width=140, anchor="w")
        self.tree_masukan.column("date", width=100, anchor="center")
        self.tree_masukan.column("supplier", width=160, anchor="w")
        self.tree_masukan.column("npwp", width=140, anchor="center")
        self.tree_masukan.column("is_pkp", width=80, anchor="center")
        self.tree_masukan.column("dpp", width=120, anchor="e")
        self.tree_masukan.column("ppn_pct", width=60, anchor="center")
        self.tree_masukan.column("ppn_val", width=120, anchor="e")
        self.tree_masukan.column("grand_total", width=120, anchor="e")

        setup_treeview_zebra_striping(self.tree_masukan)

        v_sc = ttk.Scrollbar(tbl_frame, orient="vertical", command=self.tree_masukan.yview)
        h_sc = ttk.Scrollbar(tbl_frame, orient="horizontal", command=self.tree_masukan.xview)
        self.tree_masukan.configure(yscrollcommand=v_sc.set, xscrollcommand=h_sc.set)

        self.tree_masukan.pack(side="left", fill="both", expand=True)
        v_sc.pack(side="right", fill="y")

    def _build_tab_retur(self):
        container = tk.Frame(self.tab_retur, bg=BG_SURFACE_CARD, padx=SP_8, pady=SP_8)
        container.pack(fill="both", expand=True)

        self.paginator_retur = TablePaginator(container, self._render_tab_retur, page_size=25, bg=BG_SURFACE_CARD)
        self.paginator_retur.pack(fill="x", side="bottom", pady=(SP_6, SP_0))

        tbl_frame = tk.Frame(container, bg=BG_SURFACE_CARD)
        tbl_frame.pack(fill="both", expand=True)

        cols = ("no", "tipe", "return_no", "date", "ref_no", "partner", "dpp", "ppn_retur", "grand_total", "alasan")
        self.tree_retur = ttk.Treeview(tbl_frame, columns=cols, show="headings", selectmode="browse")

        self.tree_retur.heading("no", text="No")
        self.tree_retur.heading("tipe", text="Jenis Retur")
        self.tree_retur.heading("return_no", text="No. Dokumen Retur")
        self.tree_retur.heading("date", text="Tanggal")
        self.tree_retur.heading("ref_no", text="Ref. Nota / BPB")
        self.tree_retur.heading("partner", text="Pihak Terkait")
        self.tree_retur.heading("dpp", text="DPP (Rp)")
        self.tree_retur.heading("ppn_retur", text="PPN Dikembalikan (Rp)")
        self.tree_retur.heading("grand_total", text="Grand Total (Rp)")
        self.tree_retur.heading("alasan", text="Alasan Retur")

        self.tree_retur.column("no", width=40, anchor="center")
        self.tree_retur.column("tipe", width=130, anchor="center")
        self.tree_retur.column("return_no", width=150, anchor="w")
        self.tree_retur.column("date", width=100, anchor="center")
        self.tree_retur.column("ref_no", width=140, anchor="w")
        self.tree_retur.column("partner", width=160, anchor="w")
        self.tree_retur.column("dpp", width=120, anchor="e")
        self.tree_retur.column("ppn_retur", width=130, anchor="e")
        self.tree_retur.column("grand_total", width=120, anchor="e")
        self.tree_retur.column("alasan", width=160, anchor="w")

        setup_treeview_zebra_striping(self.tree_retur)

        v_sc = ttk.Scrollbar(tbl_frame, orient="vertical", command=self.tree_retur.yview)
        h_sc = ttk.Scrollbar(tbl_frame, orient="horizontal", command=self.tree_retur.xview)
        self.tree_retur.configure(yscrollcommand=v_sc.set, xscrollcommand=h_sc.set)

        self.tree_retur.pack(side="left", fill="both", expand=True)
        v_sc.pack(side="right", fill="y")

    # -------------------------------------------------------------------------
    # Helper Filter & Tanggal
    # -------------------------------------------------------------------------
    def _set_this_month(self):
        today = get_today_wib()
        first_day = today.replace(day=1)
        self.ent_start_date.delete(0, tk.END)
        self.ent_start_date.insert(0, first_day.strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, tk.END)
        self.ent_end_date.insert(0, today.strftime("%Y-%m-%d"))
        self.load_data()

    def _set_last_month(self):
        today = get_today_wib()
        first_day_this_month = today.replace(day=1)
        last_day_last_month = first_day_this_month - timedelta(days=1)
        first_day_last_month = last_day_last_month.replace(day=1)

        self.ent_start_date.delete(0, tk.END)
        self.ent_start_date.insert(0, first_day_last_month.strftime("%Y-%m-%d"))
        self.ent_end_date.delete(0, tk.END)
        self.ent_end_date.insert(0, last_day_last_month.strftime("%Y-%m-%d"))
        self.load_data()

    def _open_datepicker(self, target_entry, companion_entry=None):
        try:
            curr_str = target_entry.get().strip()
        except Exception:
            curr_str = ""

        DatePickerModal(
            self,
            target_entry=target_entry,
            initial_date=curr_str,
            companion_entry=companion_entry
        )

    # -------------------------------------------------------------------------
    # Pemuatan Data (API Call)
    # -------------------------------------------------------------------------
    def load_data(self):
        self.lbl_status_sync.config(text="Memuat data pajak...", fg=COLOR_YELLOW)
        start_date = self.ent_start_date.get().strip()
        end_date = self.ent_end_date.get().strip()

        # Parse store filter
        store_id = None
        sel_store = self.cb_store.get()
        if sel_store and sel_store != "Semua Cabang / Toko":
            for s in self.stores_list:
                if f"{s.get('name')} ({s.get('code')})" == sel_store or str(s.get("id")) == sel_store:
                    store_id = s.get("id")
                    break

        def _fetch():
            try:
                # 1. Fetch Stores jika belum
                if not self.stores_list:
                    stores = api_client.get_stores()
                    self.stores_list = stores if isinstance(stores, list) else []

                # 2. Update store profile
                if store_id:
                    for s in self.stores_list:
                        if s.get("id") == store_id:
                            self.store_profile = s
                            break
                elif self.stores_list:
                    self.store_profile = self.stores_list[0]

                # 3. Fetch Tax Details (hanya data kena PPN untuk efisiensi beban memori)
                data = api_client.get_tax_details(store_id=store_id, start_date=start_date, end_date=end_date, taxable_only=True)
                return {"success": True, "data": data}
            except Exception as e:
                return {"success": False, "error": str(e)}

        def _callback(res):
            if not self.winfo_exists():
                return
            if not res.get("success"):
                self.lbl_status_sync.config(text="Gagal memuat", fg=COLOR_RED)
                messagebox.showerror("Kesalahan", f"Gagal memuat rincian rekapitulasi PPN:\n{res.get('error')}", parent=self)
                return

            self.tax_details = res.get("data", {})
            self.tax_summary = self.tax_details.get("summary", {})
            self._update_store_combobox()
            self._render_kpis()
            self._render_tab_spt()
            self._render_tab_keluaran()
            self._render_tab_masukan()
            self._render_tab_retur()

            self.lbl_status_sync.config(text=f"● Terekonsiliasi ({get_now_wib().strftime('%H:%M:%S')})", fg=COLOR_GREEN)

        def _on_error(err):
            if not self.winfo_exists():
                return
            self.lbl_status_sync.config(text="Gagal memuat", fg=COLOR_RED)
            messagebox.showerror("Kesalahan", f"Gagal memuat rincian rekapitulasi PPN:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_callback, on_error=_on_error, root=self)

    def _update_store_combobox(self):
        vals = ["Semua Cabang / Toko"]
        for s in self.stores_list:
            vals.append(f"{s.get('name')} ({s.get('code')})")
        self.cb_store["values"] = vals

    def _render_kpis(self):
        s = self.tax_summary
        keluar_bruto = s.get("ppn_keluaran_bruto", 0.0)
        retur_keluar = s.get("ppn_keluaran_dikembalikan_retur", 0.0)
        dpp_keluar = s.get("dpp_keluaran", 0.0)
        jml_trx = s.get("jumlah_transaksi", 0)

        masuk_bruto = s.get("ppn_masukan_bruto", 0.0)
        retur_masuk = s.get("ppn_masukan_dikembalikan_retur", 0.0)
        dpp_masuk = s.get("dpp_masukan", 0.0)
        jml_bpb = s.get("jumlah_penerimaan_barang", 0)
        jml_ret_beli = s.get("jumlah_retur_pembelian", 0)

        kurang_bayar = s.get("kurang_bayar", 0.0)
        lebih_bayar = s.get("lebih_bayar", 0.0)

        self.lbl_kpi_keluaran_bruto.config(text=format_rupiah(keluar_bruto))
        self.lbl_sub_keluaran.config(text=f"DPP: {format_rupiah(dpp_keluar)} | {jml_trx} Trx")

        self.lbl_kpi_retur_jual.config(text=format_rupiah(retur_keluar))
        self.lbl_sub_retur_jual.config(text=f"Netto: {format_rupiah(keluar_bruto - retur_keluar)}")

        self.lbl_kpi_masukan_bruto.config(text=format_rupiah(masuk_bruto))
        self.lbl_sub_masukan.config(text=f"DPP: {format_rupiah(dpp_masuk)} | {jml_bpb} BPB")

        self.lbl_kpi_retur_beli.config(text=format_rupiah(retur_masuk))
        self.lbl_sub_retur_beli.config(text=f"Netto: {format_rupiah(masuk_bruto - retur_masuk)} | {jml_ret_beli} Dok")

        if kurang_bayar > 0:
            if hasattr(self, "lbl_spt_summary"):
                self.lbl_spt_summary.config(text=f"SPT: KURANG BAYAR ({format_rupiah(kurang_bayar)})", fg=COLOR_RED)
            self.lbl_kpi_badge_title.config(text="SPT: KURANG BAYAR (KB)", fg=COLOR_RED)
            self.lbl_kpi_status_nominal.config(text=format_rupiah(kurang_bayar), fg=COLOR_RED)
            self.lbl_sub_status.config(text="Harus Disetor ke Kas Negara", fg=COLOR_RED)
        elif lebih_bayar > 0:
            if hasattr(self, "lbl_spt_summary"):
                self.lbl_spt_summary.config(text=f"SPT: LEBIH BAYAR ({format_rupiah(lebih_bayar)})", fg=COLOR_CYAN)
            self.lbl_kpi_badge_title.config(text="SPT: LEBIH BAYAR (LB)", fg=COLOR_CYAN)
            self.lbl_kpi_status_nominal.config(text=format_rupiah(lebih_bayar), fg=COLOR_CYAN)
            self.lbl_sub_status.config(text="Dapat Dikompensasikan", fg=COLOR_CYAN)
        else:
            if hasattr(self, "lbl_spt_summary"):
                self.lbl_spt_summary.config(text="SPT: NIHIL (Rp 0)", fg=COLOR_GREEN)
            self.lbl_kpi_badge_title.config(text="SPT: NIHIL (SEIMBANG)", fg=COLOR_GREEN)
            self.lbl_kpi_status_nominal.config(text="Rp 0", fg=COLOR_GREEN)
            self.lbl_sub_status.config(text="PPN Keluaran = Masukan", fg=COLOR_GREEN)

    def _render_tab_spt(self):
        for item in self.tree_spt.get_children():
            self.tree_spt.delete(item)

        s = self.tax_summary
        dpp_keluar = s.get("dpp_keluaran", 0.0)
        ppn_keluar_bruto = s.get("ppn_keluaran_bruto", 0.0)
        dpp_retur_keluar = s.get("dpp_keluaran_retur", 0.0)
        retur_jual = s.get("ppn_keluaran_dikembalikan_retur", 0.0)
        ppn_keluar_netto = s.get("ppn_keluaran", 0.0)

        dpp_masuk = s.get("dpp_masukan", 0.0)
        ppn_masuk_bruto = s.get("ppn_masukan_bruto", 0.0)
        dpp_retur_masuk = s.get("dpp_masukan_retur", 0.0)
        retur_beli = s.get("ppn_masukan_dikembalikan_retur", 0.0)
        ppn_masuk_netto = s.get("ppn_masukan", 0.0)

        kurang_bayar = s.get("kurang_bayar", 0.0)
        lebih_bayar = s.get("lebih_bayar", 0.0)

        rows = [
            # I. Pajak Keluaran
            ("I.A", "1. Penyerahan BKP Dalam Negeri (Penjualan Kasir POS)", format_rupiah(dpp_keluar), format_rupiah(ppn_keluar_bruto), "Faktur Pajak Keluaran (1111 A2)"),
            ("I.B", "2. Pengurangan Akibat Retur Penjualan Konsumen", f"- {format_rupiah(dpp_retur_keluar)}", f"- {format_rupiah(retur_jual)}", "Nota Retur Penjualan Konsumen"),
            ("I. TOTAL", "JUMLAH PPN KELUARAN NETTO (I.A − I.B)", format_rupiah(dpp_keluar - dpp_retur_keluar), format_rupiah(ppn_keluar_netto), "Total Pajak Terutang Kasir"),
            
            # II. Pajak Masukan
            ("II.A", "1. Perolehan BKP dari Supplier PKP (Penerimaan BPB)", format_rupiah(dpp_masuk), format_rupiah(ppn_masuk_bruto), "Faktur Pajak Masukan (1111 B2)"),
            ("II.B", "2. Pengurangan Akibat Retur Pembelian ke Supplier", f"- {format_rupiah(dpp_retur_masuk)}", f"- {format_rupiah(retur_beli)}", "Nota Retur Pembelian Supplier"),
            ("II. TOTAL", "JUMLAH PPN MASUKAN DAPAT DIKREDITKAN (II.A − II.B)", format_rupiah(dpp_masuk - dpp_retur_masuk), format_rupiah(ppn_masuk_netto), "Kredit Pajak Bersih"),

            # III. Hasil Penghitungan
            ("III", "PENGHITUNGAN PPN KURANG / (LEBIH) BAYAR (I − II)", "-", format_rupiah(kurang_bayar if kurang_bayar > 0 else -lebih_bayar), "Status SPT Masa PPN 1111 Induk")
        ]

        for idx, r in enumerate(rows):
            tag = get_zebra_tag(idx)
            self.tree_spt.insert("", "end", values=r, tags=(tag,))

    def _render_tab_keluaran(self):
        for item in self.tree_keluaran.get_children():
            self.tree_keluaran.delete(item)

        invoices = self.tax_details.get("output_tax_invoices", [])
        display_limit = 200
        # shortcut: batasi render tabel maksimal 200 faktur di UI agar widget tidak freeze pada toko bervolume ribuan nota, gunakan ekspor e-Faktur/Excel untuk data lengkap
        for idx, inv in enumerate(invoices[:display_limit], 1):
            tag = get_zebra_tag(idx)
            val = (
                idx,
                inv.get("transaction_no", "-"),
                inv.get("date", "-"),
                inv.get("customer_name", "Konsumen Akhir"),
                inv.get("customer_nik_npwp", "-"),
                format_rupiah(inv.get("dpp", 0.0)),
                format_rupiah(inv.get("tax_amount", 0.0)),
                format_rupiah(inv.get("grand_total", 0.0)),
                inv.get("payment_method", "CASH"),
                inv.get("items_count", 0),
            )
            self.tree_keluaran.insert("", "end", values=val, tags=(tag,), iid=str(inv.get("id")))

        if len(invoices) > display_limit:
            self.tree_keluaran.insert("", "end", values=(
                "", f"... Menampilkan {display_limit} dari total {len(invoices)} faktur ...", "", "", "", "", "", "", "Gunakan Ekspor Excel / e-Faktur untuk data lengkap.", ""
            ))

    def _render_tab_masukan(self):
        for item in self.tree_masukan.get_children():
            self.tree_masukan.delete(item)

        invoices = self.tax_details.get("input_tax_invoices", [])
        page_items, start_idx = self.paginator_masukan.get_slice(invoices)
        for offset, gr in enumerate(page_items):
            idx = start_idx + offset + 1
            tag = get_zebra_tag(idx)
            pkp_str = "PKP" if gr.get("is_pkp") else "Non-PKP"
            val = (
                idx,
                gr.get("receipt_no", "-"),
                gr.get("delivery_note_no", "-"),
                gr.get("receipt_date", "-"),
                gr.get("supplier_name", "-"),
                gr.get("supplier_npwp", "-"),
                pkp_str,
                format_rupiah(gr.get("dpp", 0.0)),
                f"{gr.get('tax_percent', 0.0):.1f}%",
                format_rupiah(gr.get("tax_amount", 0.0)),
                format_rupiah(gr.get("grand_total", 0.0)),
            )
            self.tree_masukan.insert("", "end", values=val, tags=(tag,))

    def _render_tab_retur(self):
        for item in self.tree_retur.get_children():
            self.tree_retur.delete(item)

        retur_rows = []
        # 1. Retur Penjualan
        for sr in self.tax_details.get("sales_returns", []):
            retur_rows.append((
                "Retur Jual (POS)",
                sr.get("return_no", "-"),
                sr.get("return_date", "-"),
                sr.get("ref_transaction_no", "-"),
                "Konsumen Kasir",
                format_rupiah(sr.get("total_refund", 0.0) - sr.get("tax_amount", 0.0)),
                format_rupiah(sr.get("tax_amount", 0.0)),
                format_rupiah(sr.get("total_refund", 0.0)),
                sr.get("notes", "-"),
            ))

        # 2. Retur Pembelian
        for pr in self.tax_details.get("purchase_returns", []):
            retur_rows.append((
                "Retur Beli (Supplier)",
                pr.get("return_no", "-"),
                pr.get("return_date", "-"),
                pr.get("ref_receipt_no", "-"),
                pr.get("supplier_name", "-"),
                format_rupiah(pr.get("dpp", 0.0)),
                format_rupiah(pr.get("tax_amount", 0.0)),
                format_rupiah(pr.get("grand_total", 0.0)),
                pr.get("reason", "-"),
            ))

        page_rows, start_idx = self.paginator_retur.get_slice(retur_rows)
        for offset, row in enumerate(page_rows):
            idx = start_idx + offset + 1
            self.tree_retur.insert("", "end", values=(idx, *row), tags=(get_zebra_tag(idx),))

    # -------------------------------------------------------------------------
    # Dialog Pratinjau Faktur Pajak Standar
    # -------------------------------------------------------------------------
    def _on_preview_invoice_click(self):
        sel = self.tree_keluaran.selection()
        if not sel:
            messagebox.showinfo("Pilih Transaksi", "Silakan pilih salah satu baris transaksi penjualan terlebih dahulu.", parent=self)
            return

        trx_id_str = sel[0]
        invoices = self.tax_details.get("output_tax_invoices", [])
        target_inv = None
        for inv in invoices:
            if str(inv.get("id")) == str(trx_id_str):
                target_inv = inv
                break

        if not target_inv:
            messagebox.showwarning("Tidak Ditemukan", "Data detail transaksi tidak ditemukan.", parent=self)
            return

        TaxInvoiceStandardModal(self, invoice_data=target_inv, store_profile=self.store_profile)

    # -------------------------------------------------------------------------
    # Generator & Ekspor e-Faktur CSV (Standar DJP)
    # -------------------------------------------------------------------------
    def _export_efaktur_modal(self):
        # Dialog pilihan jenis e-Faktur
        dialog = tk.Toplevel(self)
        dialog.title("Ekspor Format e-Faktur DJP")
        dialog.geometry("450x250")
        dialog.configure(bg=BG_MAIN)
        dialog.transient(self)
        try:
            dialog.grab_set()
        except Exception:
            pass

        header = tk.Frame(dialog, bg=BG_MODAL_HEADER, padx=SP_16, pady=SP_12)
        header.pack(fill="x")
        tk.Label(header, text="EKSPOR CSV e-FAKTUR DJP", font=FONT_SUB_SECTION, fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER).pack(side="left")

        body = tk.Frame(dialog, bg=BG_MAIN, padx=SP_16, pady=SP_16)
        body.pack(fill="both", expand=True)

        tk.Label(body, text="Pilih jenis data yang akan diekspor ke format impor e-Faktur:", font=FONT_BODY, fg=TEXT_PRIMARY, bg=BG_MAIN).pack(anchor="w", pady=(0, SP_8))

        doc_type_var = tk.StringVar(value="keluaran")
        r1 = tk.Radiobutton(body, text="1. Faktur Pajak Keluaran (FK & OF - Penjualan Kasir)", variable=doc_type_var, value="keluaran", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, selectcolor=BG_SURFACE)
        r1.pack(anchor="w", pady=SP_4)

        r2 = tk.Radiobutton(body, text="2. Faktur Pajak Masukan (FM - Penerimaan BPB Supplier)", variable=doc_type_var, value="masukan", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MAIN, selectcolor=BG_SURFACE)
        r2.pack(anchor="w", pady=SP_4)

        btn_box = tk.Frame(dialog, bg=BG_MAIN, padx=SP_16, pady=SP_12)
        btn_box.pack(fill="x", side="bottom")

        def _do_export():
            chosen_type = doc_type_var.get()
            dialog.destroy()
            self._execute_efaktur_export(chosen_type)

        btn_exp = create_btn_success(btn_box, text="Unduh CSV e-Faktur", command=_do_export, padx=SP_16, pady=SP_6)
        btn_exp.pack(side="right")

        btn_cancel = create_btn_cancel(btn_box, text="Batal", command=dialog.destroy, padx=SP_12, pady=SP_6)
        btn_cancel.pack(side="right", padx=(0, SP_8))

        center_window(dialog, 450, 300, self)

    def _execute_efaktur_export(self, doc_type):
        start_date = self.ent_start_date.get().strip()
        end_date = self.ent_end_date.get().strip()

        store_id = None
        sel_store = self.cb_store.get()
        if sel_store and sel_store != "Semua Cabang / Toko":
            for s in self.stores_list:
                if f"{s.get('name')} ({s.get('code')})" == sel_store or str(s.get("id")) == sel_store:
                    store_id = s.get("id")
                    break

        def _fetch():
            try:
                res = api_client.export_efaktur_csv(
                    store_id=store_id, start_date=start_date, end_date=end_date, doc_type=doc_type, format="json"
                )
                return {"success": True, "res": res}
            except Exception as e:
                return {"success": False, "error": str(e)}

        def _callback(ret):
            if not ret.get("success"):
                messagebox.showerror("Gagal Ekspor", f"Gagal mengekspor data e-Faktur:\n{ret.get('error')}", parent=self)
                return

            data = ret.get("res", {})
            csv_content = data.get("csv_content", "")
            default_fname = data.get("filename", f"efaktur_{doc_type}.csv")
            tot_rec = data.get("total_records", 0)
            tot_dpp = data.get("total_dpp", 0)
            tot_ppn = data.get("total_ppn", 0)

            if tot_rec == 0:
                messagebox.showinfo("Tidak Ada Data", f"Tidak ada data transaksi pajak berstatus kena PPN untuk jenis '{doc_type}' pada periode ini.", parent=self)
                return

            target_file = filedialog.asksaveasfilename(
                parent=self,
                title="Simpan File CSV e-Faktur DJP",
                defaultextension=".csv",
                initialfile=default_fname,
                filetypes=[("CSV File (DJP)", "*.csv"), ("All Files", "*.*")]
            )
            if not target_file:
                return

            try:
                with open(target_file, "w", encoding="utf-8-sig", newline="") as f:
                    f.write(csv_content)

                info_msg = (
                    f"File CSV e-Faktur DJP Berhasil Dibuat!\n\n"
                    f"• Lokasi File   : {target_file}\n"
                    f"• Jenis Dokumen : {doc_type.upper()}\n"
                    f"• Jumlah Faktur : {tot_rec} Dokumen\n"
                    f"• Total DPP     : {format_rupiah(tot_dpp)}\n"
                    f"• Total PPN     : {format_rupiah(tot_ppn)}\n\n"
                    f"File ini siap diimpor ke aplikasi e-Faktur DJP / Coretax melalui menu Import Faktur."
                )
                messagebox.showinfo("Ekspor Sukses", info_msg, parent=self)
            except Exception as e:
                messagebox.showerror("Kesalahan Simpan", f"Gagal menyimpan file CSV:\n{str(e)}", parent=self)

        def _on_export_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Ekspor", f"Gagal mengambil data untuk ekspor e-Faktur:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_callback, on_error=_on_export_error, root=self)

    # -------------------------------------------------------------------------
    # Ekspor Excel Lengkap Rekap SPT Masa PPN
    # -------------------------------------------------------------------------
    def _export_excel(self):
        if not HAS_OPENPYXL:
            messagebox.showwarning("Peringatan", "Modul openpyxl tidak ditemukan. Mengalihkan ke format CSV.", parent=self)
            self._export_efaktur_modal()
            return

        start_date = self.ent_start_date.get().strip()
        end_date = self.ent_end_date.get().strip()

        default_fname = f"Rekap_PPN_SPT_Masa_{start_date}_sd_{end_date}.xlsx"
        filename = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Rekap SPT Masa PPN ke Excel",
            defaultextension=".xlsx",
            initialfile=default_fname,
            filetypes=[("Excel Workbook", "*.xlsx")]
        )
        if not filename:
            return

        print_time_str = get_now_wib().strftime('%d/%m/%Y %H:%M:%S')
        spt_rows = [self.tree_spt.item(child)["values"] for child in self.tree_spt.get_children()]
        keluaran_rows = [self.tree_keluaran.item(child)["values"] for child in self.tree_keluaran.get_children()]
        masukan_rows = [self.tree_masukan.item(child)["values"] for child in self.tree_masukan.get_children()]
        retur_rows = [self.tree_retur.item(child)["values"] for child in self.tree_retur.get_children()]

        def _bg_task():
            wb = openpyxl.Workbook()
            # Sheet 1: SPT Masa Induk
            ws1 = wb.active
            ws1.title = "SPT Masa 1111 Induk"

            ws1.append(["REKAPITULASI PPN & REKONSILIASI FISKAL (SPT MASA 1111)"])
            ws1.append([f"Periode: {start_date} s/d {end_date}"])
            ws1.append([f"Dicetak: {print_time_str} WIB"])
            ws1.append([])

            ws1.append(["Bagian", "Uraian Transaksi", "Dasar Pengenaan Pajak (DPP)", "PPN Terutang", "Keterangan"])
            for vals in spt_rows:
                ws1.append(sanitize_excel_row(list(vals)))

            # Sheet 2: Pajak Keluaran (gunakan nilai numerik agar dapat dihitung di Excel)
            ws2 = wb.create_sheet(title="Pajak Keluaran (Penjualan)")
            ws2.append(["No", "No. Transaksi", "Tanggal", "Pelanggan", "NIK/NPWP", "DPP (Rp)", "PPN Keluaran (Rp)", "Grand Total (Rp)", "Metode", "Jml Item"])
            for idx, inv in enumerate(self.tax_details.get("output_tax_invoices", []), 1):
                ws2.append(sanitize_excel_row([
                    idx,
                    inv.get("transaction_no", "-"),
                    str(inv.get("date", "-")),
                    inv.get("customer_name", "Konsumen Akhir"),
                    inv.get("customer_nik_npwp", "-"),
                    float(inv.get("dpp", 0.0)),
                    float(inv.get("tax_amount", 0.0)),
                    float(inv.get("grand_total", 0.0)),
                    inv.get("payment_method", "CASH"),
                    inv.get("items_count", 0),
                ]))

            # Sheet 3: Pajak Masukan
            ws3 = wb.create_sheet(title="Pajak Masukan (BPB)")
            ws3.append(["No", "No. BPB", "No. Faktur Supplier", "Tanggal", "Supplier", "NPWP", "Status PKP", "DPP (Rp)", "Tarif %", "PPN Masukan (Rp)", "Grand Total (Rp)"])
            for idx, gr in enumerate(self.tax_details.get("input_tax_invoices", []), 1):
                pkp_str = "PKP" if gr.get("is_pkp") else "Non-PKP"
                ws3.append(sanitize_excel_row([
                    idx,
                    gr.get("receipt_no", "-"),
                    gr.get("delivery_note_no", "-"),
                    str(gr.get("receipt_date", "-")),
                    gr.get("supplier_name", "-"),
                    gr.get("supplier_npwp", "-"),
                    pkp_str,
                    float(gr.get("dpp", 0.0)),
                    float(gr.get("tax_percent", 0.0)),
                    float(gr.get("tax_amount", 0.0)),
                    float(gr.get("grand_total", 0.0)),
                ]))

            # Sheet 4: Nota Retur
            ws4 = wb.create_sheet(title="Nota Retur (Pembalik)")
            ws4.append(["No", "Jenis Retur", "No. Retur", "Tanggal", "Ref Nota/BPB", "Pihak Terkait", "DPP Retur (Rp)", "PPN Retur (Rp)", "Grand Total (Rp)", "Alasan"])
            idx_ret = 1
            for sr in self.tax_details.get("sales_returns", []):
                ws4.append(sanitize_excel_row([
                    idx_ret,
                    "Retur Jual (POS)",
                    sr.get("return_no", "-"),
                    str(sr.get("return_date", "-")),
                    sr.get("ref_transaction_no", "-"),
                    "Konsumen Kasir",
                    float(sr.get("dpp", 0.0)),
                    float(sr.get("tax_amount", 0.0)),
                    float(sr.get("total_refund", 0.0)),
                    sr.get("notes", "-")
                ]))
                idx_ret += 1
            for pr in self.tax_details.get("purchase_returns", []):
                ws4.append(sanitize_excel_row([
                    idx_ret,
                    "Retur Beli (Supplier)",
                    pr.get("return_no", "-"),
                    str(pr.get("return_date", "-")),
                    pr.get("ref_receipt_no", "-"),
                    pr.get("supplier_name", "-"),
                    float(pr.get("dpp", 0.0)),
                    float(pr.get("tax_amount", 0.0)),
                    float(pr.get("grand_total", 0.0)),
                    pr.get("reason", "-")
                ]))
                idx_ret += 1

            wb.save(filename)
            return filename

        def _on_done(res):
            if res:
                messagebox.showinfo("Berhasil", f"Laporan Rekapitulasi PPN berhasil diekspor ke:\n{res}", parent=self)

        def _on_error(err):
            messagebox.showerror("Gagal Ekspor", f"Terjadi kesalahan saat mengekspor ke Excel:\n{str(err)}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)
