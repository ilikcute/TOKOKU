"""
⚡ BUKU BESAR & JURNAL UMUM (GENERAL LEDGER & JOURNAL VIEW)
=============================================================================
Menyediakan penampil histori jurnal umum dan buku besar:
- Filter toko, rentang tanggal (DatePicker), tipe sumber transaksi, dan pencarian.
- Split Master-Detail: Daftar entri jurnal & drill-down baris debit/kredit per akun.
- Formulir input Jurnal Koreksi Manual (MANUAL_ADJUSTMENT) dengan validasi D=K.
- Ekspor Buku Besar ke Excel (XLSX).
- Desain visual konsisten dengan tema desain TOKOKU POS.
=============================================================================
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import customtkinter as ctk
from datetime import date
from decimal import Decimal

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, BG_INPUT_FIELD,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT,
    COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_CYAN, COLOR_DANGER,
    FONT_SUB_SECTION,
    format_rupiah, parse_rupiah_input, center_window, set_window_icon, setup_treeview_zebra_striping, get_zebra_tag, scale_dpi,
    attach_focus_lifecycle, is_widget_alive
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.locale_id import today_wib
from desktop.views.button_helper import create_btn_datepicker
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.modal_helper import setup_modal_window
from desktop.views.view_mixins import KPICardMixin
from desktop.views.searchable_select import SearchableSelect
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_success,
    create_btn_cancel, create_btn_danger
)
from desktop.views.pagination_helper import TablePaginator
from desktop.design_system import (
    FONT_BODY,
    FONT_CAPTION,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_MICRO,
    FONT_PAGE_TITLE,
    FONT_SECTION,
    FONT_SUB_SECTION,
    ds_filter_button,
    ds_filter_combobox,
    ds_filter_label,
    ds_search_entry,
)

logger = get_logger("tokoku.gui.accounting_journal")


class ManualJournalModal(tk.Toplevel):
    """Modal formulir pembuatan Jurnal Manual / Penyesuaian (MANUAL_ADJUSTMENT)."""

    def __init__(self, parent, accounts_list=None, on_saved=None):
        super().__init__(parent)
        self.parent = parent
        if accounts_list is not None:
            self.accounts_list = accounts_list
        else:
            try:
                self.accounts_list = api_client.get_coa(is_active=True) or []
            except Exception:
                self.accounts_list = []
        self.on_saved = on_saved

        setup_modal_window(
            self, parent, width=880, height=660,
            title="Input Jurnal Manual / Koreksi Pembukuan",
            resizable=True
        )
        self.minsize(scale_dpi(800), scale_dpi(560))

        self.line_rows = []
        self._build_ui()
        self._init_default_lines()

    def _build_ui(self):
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        tk.Label(head_row, text="INPUT JURNAL MANUAL / PENYESUAIAN (MANUAL ADJUSTMENT)", font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")
        tk.Label(
            head_row,
            text="Buat entri penyesuaian buku besar. Total Debit WAJIB sama persis dengan Total Kredit (Balance).",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        # 2. Top Form Card
        top_form = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        top_form.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        f_top = tk.Frame(top_form, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        f_top.pack(fill="x")

        # Baris 1: Tanggal, Toko, & Ref
        r1 = tk.Frame(f_top, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_6))

        tk.Label(r1, text="Tanggal:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_date = ctk.CTkEntry(
            r1, width=scale_dpi(105), font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_date.insert(0, str(today_wib()))
        self.ent_date.pack(side="left", padx=(0, SP_4))
        attach_focus_lifecycle(self.ent_date)
        create_btn_datepicker(r1, command=self._pick_date, size="sm").pack(side="left", padx=(0, SP_16))

        tk.Label(r1, text="Toko ID:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_store = ctk.CTkEntry(
            r1, width=scale_dpi(50), font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_store.insert(0, str(client_config.get("store_id", 1)))
        self.ent_store.configure(state="disabled")
        self.ent_store.pack(side="left", padx=(0, SP_16))
        attach_focus_lifecycle(self.ent_store)

        tk.Label(r1, text="No. Ref:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_ref = ctk.CTkEntry(
            r1, width=scale_dpi(150), placeholder_text="Misal: KOR-2026-01", font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_ref.pack(side="left", padx=(0, SP_16))
        attach_focus_lifecycle(self.ent_ref)

        # Baris 2: Deskripsi
        r2 = tk.Frame(f_top, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")
        tk.Label(r2, text="Keterangan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_desc = ctk.CTkEntry(
            r2, placeholder_text="Deskripsi transaksi penyesuaian / jurnal koreksi...", font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_desc.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(self.ent_desc)

        # 3. Table Header Baris Jurnal
        lines_header = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        lines_header.pack(fill="x", padx=SP_16, pady=(0, 2))

        col_defs = (
            ("Akun Buku Besar", 320, "w"),
            ("Debit (Rp)", 140, "e"),
            ("Kredit (Rp)", 140, "e"),
            ("Catatan Baris", 180, "w"),
        )
        for text, width, anchor in col_defs:
            ctk.CTkLabel(
                lines_header, text=text, width=scale_dpi(width), anchor=anchor,
                font=FONT_SUB_SECTION, text_color=COLOR_CYAN
            ).pack(side="left", padx=SP_8, pady=SP_4)

        self.lines_scroll = ctk.CTkScrollableFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        self.lines_scroll.pack(fill="both", expand=True, padx=SP_16, pady=0)

        line_ctrl = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_4)
        line_ctrl.pack(fill="x")
        create_btn_secondary(line_ctrl, text="+ Tambah Baris", command=self._add_line_row, size="sm").pack(side="left")

        # 4. Bottom Summary & Action
        bottom_card = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_8)
        bottom_card.pack(fill="x", side="bottom")

        summary_box = ctk.CTkFrame(bottom_card, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        summary_box.pack(fill="x", pady=(0, SP_8))

        self.lbl_tot_deb = tk.Label(summary_box, text="Total Debit: Rp 0", font=FONT_EMPHASIS, fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_tot_deb.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_tot_cred = tk.Label(summary_box, text="Total Kredit: Rp 0", font=FONT_EMPHASIS, fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_tot_cred.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_diff = tk.Label(summary_box, text="Selisih: Rp 0", font=FONT_EMPHASIS, fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        self.lbl_diff.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_status = tk.Label(summary_box, text="Belum Diisi", font=FONT_EMPHASIS, fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_status.pack(side="right", padx=SP_12, pady=SP_8)

        act_box = tk.Frame(bottom_card, bg=BG_MAIN)
        act_box.pack(fill="x")

        self.btn_save = create_btn_primary(act_box, text="Posting Jurnal", command=self._on_save, size="sm")
        self.btn_save.pack(side="right", padx=(SP_8, 0))
        create_btn_cancel(act_box, text="Batal", command=self.destroy, size="sm").pack(side="right")

    def _pick_date(self):
        DatePickerModal(self, target_entry=self.ent_date, title="Pilih Tanggal Jurnal")

    def _init_default_lines(self):
        self._add_line_row()
        self._add_line_row()

    def _add_line_row(self):
        row_f = tk.Frame(self.lines_scroll, bg=BG_SURFACE_CARD)
        row_f.pack(fill="x", padx=2, pady=2)

        cb_acc = SearchableSelect(
            row_f,
            items=self.accounts_list,
            search_keys=["code", "name"],
            display_fn=lambda a: f"{a['code']} - {a['name']}" if isinstance(a, dict) else str(a),
            value_fn=lambda a: a.get("code") if isinstance(a, dict) else a,
            placeholder="Pilih / Cari Akun CoA...",
            allow_empty=False,
            debounce_ms=200,
            width=36
        )
        if self.accounts_list:
            cb_acc.set_item(self.accounts_list[0], trigger_callback=False)
        cb_acc.pack(side="left", padx=SP_4, pady=SP_4)

        deb_var = tk.StringVar(value="0.00")
        ent_deb = ctk.CTkEntry(
            row_f, textvariable=deb_var, width=scale_dpi(130), font=FONT_CAPTION,
            justify="right", fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        ent_deb.pack(side="left", padx=SP_4, pady=SP_4)
        attach_focus_lifecycle(ent_deb)

        cred_var = tk.StringVar(value="0.00")
        ent_cred = ctk.CTkEntry(
            row_f, textvariable=cred_var, width=scale_dpi(130), font=FONT_CAPTION,
            justify="right", fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        ent_cred.pack(side="left", padx=SP_4, pady=SP_4)
        attach_focus_lifecycle(ent_cred)

        ent_note = ctk.CTkEntry(
            row_f, width=scale_dpi(170), placeholder_text="Catatan baris...", font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        ent_note.pack(side="left", padx=SP_4, pady=SP_4)
        attach_focus_lifecycle(ent_note)

        row_data = {
            "frame": row_f,
            "cb_acc": cb_acc,
            "deb_var": deb_var,
            "cred_var": cred_var,
            "ent_note": ent_note
        }

        btn_del = create_btn_danger(row_f, text="✕", size="sm", command=lambda r=row_data: self._remove_line_row(r))
        btn_del.pack(side="left", padx=SP_4, pady=SP_4)

        deb_var.trace_add("write", lambda *args: self._recalculate())
        cred_var.trace_add("write", lambda *args: self._recalculate())

        self.line_rows.append(row_data)
        self._recalculate()

    def _remove_line_row(self, row_data):
        if len(self.line_rows) <= 2:
            messagebox.showwarning("Perhatian", "Jurnal pembukuan minimal membutuhkan 2 baris (Debit & Kredit)!", parent=self)
            return
        if row_data in self.line_rows:
            self.line_rows.remove(row_data)
            row_data["frame"].destroy()
            self._recalculate()

    def _parse_val(self, text: str) -> Decimal:
        if not text:
            return Decimal("0.00")
        try:
            val = parse_rupiah_input(text)
            return Decimal(str(val)) if val >= 0 else Decimal("0.00")
        except Exception:
            return Decimal("0.00")

    def _recalculate(self):
        tot_deb = Decimal("0.00")
        tot_cred = Decimal("0.00")

        for r in self.line_rows:
            tot_deb += self._parse_val(r["deb_var"].get())
            tot_cred += self._parse_val(r["cred_var"].get())

        diff = abs(tot_deb - tot_cred)
        self.lbl_tot_deb.configure(text=f"Total Debit: {format_rupiah(float(tot_deb))}")
        self.lbl_tot_cred.configure(text=f"Total Kredit: {format_rupiah(float(tot_cred))}")

        if diff <= Decimal("0.01") and tot_deb > Decimal("0.00"):
            self.lbl_diff.configure(text="Selisih: Rp 0", fg=COLOR_GREEN)
            self.lbl_status.configure(text="SEIMBANG (BALANCE)", fg=COLOR_GREEN)
        else:
            self.lbl_diff.configure(text=f"Selisih: {format_rupiah(float(diff))}", fg=COLOR_RED)
            self.lbl_status.configure(text="TIDAK SEIMBANG", fg=COLOR_RED)

    def _on_save(self):
        tot_deb = Decimal("0.00")
        tot_cred = Decimal("0.00")
        lines = []

        for r in self.line_rows:
            acc_str = r["cb_acc"].get()
            if not acc_str or " - " not in acc_str:
                messagebox.showerror("Validasi", "Pilih akun buku besar pada setiap baris jurnal!", parent=self)
                return
            acc_code = acc_str.split(" - ")[0].strip()

            deb = self._parse_val(r["deb_var"].get())
            cred = self._parse_val(r["cred_var"].get())
            note = r["ent_note"].get().strip()

            if deb > Decimal("0.00") and cred > Decimal("0.00"):
                messagebox.showerror("Validasi", f"Baris akun {acc_code} tidak boleh memiliki nilai Debit dan Kredit sekaligus!", parent=self)
                return

            if deb > Decimal("0.00") or cred > Decimal("0.00"):
                tot_deb += deb
                tot_cred += cred
                lines.append({
                    "account_code": acc_code,
                    "debit": float(deb),
                    "credit": float(cred),
                    "description": note or None
                })

        if len(lines) < 2:
            messagebox.showwarning("Perhatian", "Jurnal membutuhkan minimal 2 akun aktif (Debit & Kredit)!", parent=self)
            return

        diff = abs(tot_deb - tot_cred)
        if diff > Decimal("0.01"):
            messagebox.showerror(
                "Tidak Seimbang",
                f"Total Debit ({format_rupiah(float(tot_deb))}) tidak sama dengan Total Kredit ({format_rupiah(float(tot_cred))})!\nSelisih: {format_rupiah(float(diff))}",
                parent=self
            )
            return

        desc = self.ent_desc.get().strip()
        if not desc:
            messagebox.showwarning("Perhatian", "Keterangan jurnal koreksi wajib diisi!", parent=self)
            return

        try:
            store_id = int(self.ent_store.get().strip() or "1")
        except ValueError:
            store_id = 1

        payload = {
            "store_id": store_id,
            "entry_date": self.ent_date.get().strip(),
            "description": desc,
            "source_ref": self.ent_ref.get().strip() or None,
            "lines": lines
        }

        self.btn_save.configure(state="disabled", text="Memposting...")

        def _do_post():
            return api_client.create_manual_journal(payload)

        def _on_done(res):
            messagebox.showinfo("Berhasil", "Jurnal manual penyesuaian berhasil diposting ke Buku Besar!", parent=self)
            if self.on_saved:
                self.on_saved()
            self.destroy()

        def _on_error(err):
            self.btn_save.configure(state="normal", text="Posting Jurnal")
            messagebox.showerror("Gagal", f"Gagal memposting jurnal:\n{err}", parent=self)

        run_in_background(_do_post, on_done=_on_done, on_error=_on_error, root=self)


class AccountingJournalView(KPICardMixin, tk.Frame):
    """Tampilan Layar Buku Besar & Jurnal Umum (General Ledger)."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.accounts_list = []
        self.journal_entries = []
        self.selected_entry = None
        self.total_count = 0

        self._build_ui()

    def _build_ui(self):
        # 1. Unified Header Card (Title + Actions + Filters + Summary) - Compact 2-row layout like AP/AR
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_8, SP_4))

        tb = tk.Frame(header_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        # Row 1: Judul Modul & Tombol Aksi
        tb_r1 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            tb_r1, text="BUKU BESAR & JURNAL UMUM (GENERAL LEDGER)",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(SP_2, SP_10))

        create_btn_secondary(tb_r1, text="Segarkan", command=self.load_data, size="sm").pack(side="right")
        create_btn_success(tb_r1, text="📥 Ekspor XLSX", command=self._export_xlsx, size="sm").pack(side="right", padx=SP_4)
        create_btn_primary(tb_r1, text="+ Jurnal Manual", command=self._on_add_manual, size="sm").pack(side="right", padx=SP_4)

        # Row 2: Filter Period & Search & Summary Status di Kanan (Compact 2-row layout like AP/AR)
        tb_r2 = tk.Frame(tb, bg=BG_SURFACE_CARD)
        tb_r2.pack(fill="x")

        today = today_wib()
        first_day = date(today.year, today.month, 1)

        tk.Label(tb_r2, text="Periode:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_start = ctk.CTkEntry(
            tb_r2, width=scale_dpi(95), font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, border_width=1, corner_radius=4, height=28
        )
        self.ent_start.insert(0, str(first_day))
        self.ent_start.pack(side="left", padx=2)
        attach_focus_lifecycle(self.ent_start)

        create_btn_datepicker(tb_r2, command=lambda: DatePickerModal(self, target_entry=self.ent_start, title="Pilih Tanggal Awal", companion_entry=self.ent_end), size="filter").pack(side="left", padx=(0, SP_4))
        tk.Label(tb_r2, text="s/d", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)

        self.ent_end = ctk.CTkEntry(
            tb_r2, width=scale_dpi(95), font=FONT_CAPTION,
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, border_width=1, corner_radius=4, height=28
        )
        self.ent_end.insert(0, str(today))
        self.ent_end.pack(side="left", padx=2)
        attach_focus_lifecycle(self.ent_end)

        create_btn_datepicker(tb_r2, command=lambda: DatePickerModal(self, target_entry=self.ent_end, title="Pilih Tanggal Akhir", companion_entry=self.ent_start), size="filter").pack(side="left", padx=(0, SP_10))

        ds_filter_label(tb_r2, text="Sumber:").pack(side="left", padx=(0, SP_4))
        self.cb_source = ds_filter_combobox(
            tb_r2,
            values=["Semua Sumber", "EOD_SALES", "PURCHASE_RECEIPT", "AP_PAYMENT", "AR_PAYMENT", "MANUAL_ADJUSTMENT", "OPENING_BALANCE", "EOM_CLOSING", "SALES_RETURN", "STOCK_OPNAME"],
            width=16,
            command=lambda _: self.load_data()
        )
        self.cb_source.set("Semua Sumber")
        self.cb_source.pack(side="left", padx=(0, SP_10))

        ds_filter_label(tb_r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = ds_search_entry(
            tb_r2, placeholder_text="No. Jurnal / Ref / Ket...", width=scale_dpi(150),
            command=self.load_data
        )
        self.ent_search.pack(side="left", padx=(0, SP_6))

        ds_filter_button(tb_r2, text="Terapkan", style="primary", command=self.load_data).pack(side="left", padx=(0, SP_4))
        ds_filter_button(tb_r2, text="↺ Reset", style="secondary", command=self._reset_filters).pack(side="left")

        # Summary Info Label di Kanan Toolbar (selaras dengan AP/AR)
        self.lbl_gl_summary = tk.Label(
            tb_r2, text="Seimbang (D == K)  •  0 Entri", font=FONT_LABEL,
            fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_gl_summary.pack(side="right", padx=(SP_0, SP_4))

        # Compatibility references for tests
        self.kpi_count = tk.Label(self)
        self.kpi_debit = tk.Label(self)
        self.kpi_credit = tk.Label(self)
        self.kpi_status = self.lbl_gl_summary

        # 4. Master-Detail Paned Window
        main_split = tk.PanedWindow(self, orient="vertical", bg=BG_MAIN, sashwidth=6, sashrelief="flat")
        main_split.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_8))

        # Top Pane: Master Journal Entries Card
        master_frame = ctk.CTkFrame(main_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_split.add(master_frame, minsize=scale_dpi(210))

        master_hdr = tk.Frame(master_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_4)
        master_hdr.pack(fill="x")
        tk.Label(master_hdr, text="DAFTAR ENTRI JURNAL UMUM", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left")

        tree_container = tk.Frame(master_frame, bg=BG_SURFACE_CARD)
        tree_container.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_2))

        m_cols_spec = (
            ("entry_no", "No. Jurnal", 170, "center"),
            ("date", "Tanggal", 90, "center"),
            ("source_type", "Tipe Sumber", 140, "center"),
            ("ref", "No. Referensi", 130, "w"),
            ("desc", "Keterangan", 250, "w"),
            ("debit", "Total Debit", 120, "e"),
            ("credit", "Total Kredit", 120, "e"),
            ("status", "Status", 80, "center"),
        )
        self.tree_master = ttk.Treeview(tree_container, columns=tuple(c[0] for c in m_cols_spec), show="headings", selectmode="browse", height=9)
        for key, text, width, anchor in m_cols_spec:
            self.tree_master.heading(key, text=text)
            self.tree_master.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree_master)
        m_scroll = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree_master.yview)
        m_scroll_x = ttk.Scrollbar(tree_container, orient="horizontal", command=self.tree_master.xview)
        self.tree_master.configure(yscrollcommand=m_scroll.set, xscrollcommand=m_scroll_x.set)
        m_scroll.pack(side="right", fill="y")
        m_scroll_x.pack(side="bottom", fill="x")
        self.tree_master.pack(side="left", fill="both", expand=True)
        self.tree_master.bind("<<TreeviewSelect>>", self._on_master_selected)

        self.lbl_cutoff_notice = tk.Label(master_frame, text="", font=FONT_MICRO, fg=COLOR_DANGER, bg=BG_SURFACE_CARD)
        self.lbl_cutoff_notice.pack(fill="x", padx=SP_8, pady=(0, 2))

        self.paginator = TablePaginator(
            master_frame,
            on_page_changed_callback=self._on_page_changed,
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", padx=SP_8, pady=(0, SP_4))

        # Bottom Pane: Journal Lines Detail Card
        detail_frame = ctk.CTkFrame(main_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_split.add(detail_frame, minsize=scale_dpi(180))

        detail_hdr = tk.Frame(detail_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        detail_hdr.pack(fill="x")
        self.lbl_detail_title = tk.Label(
            detail_hdr, text="RINCIAN BARIS DEBIT / KREDIT (Pilih jurnal di atas)",
            font=FONT_EMPHASIS, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        self.lbl_detail_title.pack(side="left")

        detail_tree_box = tk.Frame(detail_frame, bg=BG_SURFACE_CARD)
        detail_tree_box.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_6))

        d_cols_spec = (
            ("no", "No.", 40, "center"),
            ("acc_code", "Kode Akun", 90, "center"),
            ("acc_name", "Nama Akun Buku Besar", 280, "w"),
            ("debit", "Debit (Rp)", 130, "e"),
            ("credit", "Kredit (Rp)", 130, "e"),
            ("notes", "Catatan Baris", 250, "w"),
        )
        self.tree_detail = ttk.Treeview(detail_tree_box, columns=tuple(c[0] for c in d_cols_spec), show="headings", selectmode="browse", height=5)
        for key, text, width, anchor in d_cols_spec:
            self.tree_detail.heading(key, text=text)
            self.tree_detail.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree_detail)
        d_scroll = ttk.Scrollbar(detail_tree_box, orient="vertical", command=self.tree_detail.yview)
        d_scroll_x = ttk.Scrollbar(detail_tree_box, orient="horizontal", command=self.tree_detail.xview)
        self.tree_detail.configure(yscrollcommand=d_scroll.set, xscrollcommand=d_scroll_x.set)
        d_scroll.pack(side="right", fill="y")
        d_scroll_x.pack(side="bottom", fill="x")
        self.tree_detail.pack(side="left", fill="both", expand=True)



    def _reset_filters(self):
        today = today_wib()
        first_day = date(today.year, today.month, 1)
        self.ent_start.delete(0, "end")
        self.ent_start.insert(0, str(first_day))
        self.ent_end.delete(0, "end")
        self.ent_end.insert(0, str(today))
        self.cb_source.set("Semua Sumber")
        self.ent_search.delete(0, "end")
        self.load_data(reset_page=True)

    def _on_page_changed(self):
        self.load_data(reset_page=False)

    def load_data(self, reset_page=True):
        if reset_page and hasattr(self, "paginator"):
            self.paginator.current_page = 1

        s_date = self.ent_start.get().strip() or None
        e_date = self.ent_end.get().strip() or None
        src_val = self.cb_source.get()
        src_type = None if src_val == "Semua Sumber" else src_val
        search_q = self.ent_search.get().strip() or None
        store_id = client_config.get("store_id", 1)

        req_page = self.paginator.current_page if hasattr(self, "paginator") else 1
        is_all = (getattr(self, "paginator", None) and self.paginator.current_page_size_str == "Semua")
        req_limit = 500 if is_all else (self.paginator.page_size if hasattr(self, "paginator") else 25)

        def _fetch():
            res = api_client.get_journal(
                store_id=store_id,
                start_date=s_date,
                end_date=e_date,
                source_type=src_type,
                search=search_q,
                page=req_page,
                limit=req_limit
            )
            coa = api_client.get_coa(is_active=True) or []
            return res, coa

        def _on_done(result):
            if not self.winfo_exists():
                return
            res, coa = result
            self.accounts_list = coa
            items = res.get("items", []) if isinstance(res, dict) else (res or [])
            total_count = res.get("total_count", len(items)) if isinstance(res, dict) else len(items)
            self.total_count = total_count
            self.journal_entries = items

            if hasattr(self, "paginator"):
                self.paginator.update_pagination(total_count)
                if is_all and total_count > 500:
                    self.lbl_cutoff_notice.configure(
                        text=f"Menampilkan 500 entri terbaru dari total {total_count:,} data — persempit rentang tanggal untuk melihat lebih banyak."
                    )
                else:
                    self.lbl_cutoff_notice.configure(text="")

            self._render_master()

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal memuat jurnal umum:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _render_master(self):
        for item in self.tree_master.get_children():
            self.tree_master.delete(item)
        for item in self.tree_detail.get_children():
            self.tree_detail.delete(item)
        self.lbl_detail_title.configure(text="RINCIAN BARIS DEBIT / KREDIT (Pilih jurnal di atas)")

        tot_deb = 0.0
        tot_cred = 0.0

        for idx, j in enumerate(self.journal_entries):
            d_val = float(j.get("total_debit", 0.0))
            c_val = float(j.get("total_credit", 0.0))
            tot_deb += d_val
            tot_cred += c_val

            self.tree_master.insert(
                "", "end", iid=str(j.get("id")),
                values=(
                    j.get("entry_no"),
                    str(j.get("entry_date", ""))[:10],
                    j.get("source_type"),
                    j.get("source_ref") or "-",
                    j.get("description", ""),
                    format_rupiah(d_val),
                    format_rupiah(c_val),
                    j.get("status", "POSTED")
                ),
                tags=(get_zebra_tag(idx),)
            )

        self.kpi_count.configure(text=f"{self.total_count:,} Entri" if self.total_count > 0 else "0 Entri")
        is_paged = self.total_count > len(self.journal_entries)
        page_suffix = f" (Hal. {self.paginator.current_page})" if is_paged and hasattr(self, "paginator") else ""
        self.kpi_debit.configure(text=f"{format_rupiah(tot_deb)}{page_suffix}")
        self.kpi_credit.configure(text=f"{format_rupiah(tot_cred)}{page_suffix}")
        diff = abs(tot_deb - tot_cred)
        bal_str = "Seimbang (D == K)" if diff <= 0.01 else f"Selisih: {format_rupiah(diff)}"
        bal_color = COLOR_GREEN if diff <= 0.01 else COLOR_RED
        entri_str = f"{self.total_count:,} Entri" if self.total_count > 0 else "0 Entri"
        if hasattr(self, "lbl_gl_summary"):
            self.lbl_gl_summary.configure(text=f"{bal_str}  •  {entri_str}", fg=bal_color)
        if self.kpi_status is not getattr(self, "lbl_gl_summary", None):
            self.kpi_status.configure(text=bal_str, fg=bal_color)

        children = self.tree_master.get_children()
        if children:
            self.tree_master.selection_set(children[0])
            self._on_master_selected(None)

    def _on_master_selected(self, _event):
        sel = self.tree_master.selection()
        if not sel:
            return
        try:
            entry_id = int(sel[0])
        except (ValueError, TypeError):
            return

        entry = next((j for j in self.journal_entries if j.get("id") == entry_id), None)
        if not entry:
            return

        self.selected_entry = entry
        entry_no = entry.get("entry_no", "")
        self.lbl_detail_title.configure(text=f"RINCIAN BARIS DEBIT / KREDIT: {entry_no}")

        for item in self.tree_detail.get_children():
            self.tree_detail.delete(item)

        lines = entry.get("lines", [])
        accounts_map = {a.get("code"): a.get("name") for a in self.accounts_list if a.get("code")}

        for idx, line in enumerate(lines):
            deb = float(line.get("debit", 0.0))
            cred = float(line.get("credit", 0.0))
            acc_code = line.get("account_code")
            acc_name = line.get("account_name") or accounts_map.get(acc_code, "-")

            self.tree_detail.insert(
                "", "end",
                values=(
                    idx + 1,
                    acc_code,
                    acc_name,
                    format_rupiah(deb) if deb > 0 else "-",
                    format_rupiah(cred) if cred > 0 else "-",
                    line.get("description") or line.get("notes") or "-"
                ),
                tags=(get_zebra_tag(idx),)
            )

    def _on_add_manual(self):
        if not getattr(self, "accounts_list", None):
            def _load_coa():
                return api_client.get_coa(is_active=True) or []

            def _on_coa_loaded(coa):
                if not is_widget_alive(self):
                    return
                self.accounts_list = coa or []
                if not self.accounts_list:
                    messagebox.showwarning(
                        "Daftar Akun Kosong",
                        "Tidak ditemukan Chart of Accounts (CoA) aktif. Pastikan CoA sudah dikonfigurasi di menu Keuangan!",
                        parent=self
                    )
                    return
                ManualJournalModal(self, accounts_list=self.accounts_list, on_saved=self.load_data)

            def _on_coa_err(err):
                if is_widget_alive(self):
                    messagebox.showerror(
                        "Gagal Mengambil Data Akun",
                        f"Gagal memuat Chart of Accounts (CoA): {err}",
                        parent=self
                    )

            run_in_background(_load_coa, on_done=_on_coa_loaded, on_error=_on_coa_err, root=self)
            return

        ManualJournalModal(self, accounts_list=self.accounts_list, on_saved=self.load_data)

    def _export_xlsx(self):
        if not HAS_OPENPYXL:
            messagebox.showerror("Error", "Modul 'openpyxl' tidak terpasang di sistem python lokal!", parent=self)
            return

        export_all = False
        if self.total_count > len(self.journal_entries):
            export_all = messagebox.askyesno(
                "Opsi Ekspor Buku Besar",
                f"Terdapat total {self.total_count:,} data jurnal di filter ini (saat ini menampilkan {len(self.journal_entries)} data).\n\n"
                f"Apakah Anda ingin mengekspor SELURUH {self.total_count:,} data?\n\n"
                f"• Pilih [Yes] untuk ekspor seluruh data\n"
                f"• Pilih [No] untuk ekspor halaman aktif saja",
                parent=self
            )

        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Buku Besar ke Excel",
            defaultextension=".xlsx",
            filetypes=[("Excel Files", "*.xlsx")],
            initialfile=f"Buku_Besar_GL_{today_wib().strftime('%Y%m%d')}.xlsx"
        )
        if not filepath:
            return

        active_entries = list(self.journal_entries)
        accounts_map = {a.get("code"): a.get("name") for a in getattr(self, "accounts_list", []) if a.get("code")}
        s_date = self.ent_start.get().strip() or None
        e_date = self.ent_end.get().strip() or None
        src_val = self.cb_source.get()
        src_type = None if src_val == "Semua Sumber" else src_val
        search_q = self.ent_search.get().strip() or None
        store_id = client_config.get("store_id", 1)

        def _bg_task():
            entries = active_entries
            if export_all:
                try:
                    entries = api_client.get_all_journal(
                        store_id=store_id,
                        start_date=s_date,
                        end_date=e_date,
                        source_type=src_type,
                        search=search_q
                    )
                except Exception as ex:
                    logger.warning(f"Gagal mengambil seluruh data ({ex}), fallback ke halaman aktif")
                    entries = active_entries

            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Buku Besar GL"

            headers = ["No. Jurnal", "Tanggal", "Tipe Sumber", "No. Referensi", "Keterangan", "Kode Akun", "Nama Akun", "Debit (Rp)", "Kredit (Rp)", "Catatan"]
            ws.append(headers)

            header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
            header_font = Font(color="FFFFFF", bold=True)
            for col_num in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=col_num)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center")

            current_row = 2
            tot_debit = 0.0
            tot_credit = 0.0

            for j in entries:
                entry_no = j.get("entry_no")
                entry_dt = str(j.get("entry_date", ""))[:10]
                src = j.get("source_type")
                ref = j.get("source_ref") or "-"
                desc = j.get("description", "")

                for line in j.get("lines", []):
                    deb = float(line.get("debit", 0.0))
                    cred = float(line.get("credit", 0.0))
                    tot_debit += deb
                    tot_credit += cred
                    acc_code = line.get("account_code")
                    acc_name = line.get("account_name", "") or accounts_map.get(acc_code, "")

                    ws.append([entry_no, entry_dt, src, ref, desc, acc_code, acc_name, deb, cred, line.get("description") or line.get("notes") or ""])
                    current_row += 1

            ws.append(["", "", "", "", "TOTAL BUKU BESAR", "", "", tot_debit, tot_credit, ""])
            tot_row_idx = current_row
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=tot_row_idx, column=c)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

            wb.save(filepath)
            return filepath

        def _on_done(res):
            if res:
                messagebox.showinfo("Berhasil", f"Buku besar berhasil diekspor ke:\n{res}", parent=self)

        def _on_error(err):
            logger.error(f"Gagal ekspor XLSX: {err}", exc_info=True)
            messagebox.showerror("Gagal Ekspor", f"Terjadi kesalahan saat mengekspor: {err}", parent=self)

        run_in_background(_bg_task, on_done=_on_done, on_error=_on_error, root=self)


__all__ = ["AccountingJournalView", "ManualJournalModal"]
