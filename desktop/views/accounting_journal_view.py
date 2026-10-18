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
from datetime import date, datetime, timedelta
from decimal import Decimal

try:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    openpyxl = None
    HAS_OPENPYXL = False

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_MODAL_CANVAS,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK, TEXT_WHITE,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_RED_HOVER, COLOR_YELLOW, COLOR_PRIMARY, COLOR_CYAN,
    COLOR_DANGER,
    BG_SUCCESS, BG_ERROR,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, set_window_icon, setup_treeview_zebra_striping, get_zebra_tag, scale_dpi,
    attach_focus_lifecycle
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.locale_id import today_wib
from desktop.views.datepicker_modal import DatePickerModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_success, create_btn_outline,
    create_btn_save, create_btn_cancel
)
from desktop.views.pagination_helper import TablePaginator

logger = get_logger("tokoku.gui.accounting_journal")


class ManualJournalModal(tk.Toplevel):
    """Modal formulir pembuatan Jurnal Manual / Penyesuaian (MANUAL_ADJUSTMENT)."""

    def __init__(self, parent, accounts_list=None, on_saved=None):
        super().__init__(parent)
        self.parent = parent
        self.accounts_list = accounts_list or []
        self.on_saved = on_saved

        self.title("Input Jurnal Manual / Koreksi Pembukuan")
        w = scale_dpi(880)
        h = scale_dpi(660)
        center_window(self, w, h, parent)
        self.minsize(scale_dpi(800), scale_dpi(560))
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        self.grab_set()
        set_window_icon(self)

        self.line_rows = []  # list of dicts for each row widget
        self._build_ui()
        self._init_default_lines()

    def _build_ui(self):
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        tk.Label(
            head_row,
            text="INPUT JURNAL MANUAL / PENYESUAIAN (MANUAL ADJUSTMENT)",
            font=(FONT_NAME, 11, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            head_row,
            text="Buat entri penyesuaian buku besar. Total Debit WAJIB sama persis dengan Total Kredit (Balance).",
            font=(FONT_NAME, 9),
            fg=TEXT_MUTED,
            bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        # 2. Top Form Card (Tanggal, Toko, Ref, Deskripsi)
        top_form = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        top_form.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        f_top = tk.Frame(top_form, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        f_top.pack(fill="x")

        # Baris 1: Tanggal & Toko & Ref
        r1 = tk.Frame(f_top, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, SP_6))

        tk.Label(r1, text="Tanggal:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_date = ctk.CTkEntry(
            r1, width=scale_dpi(105), font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_date.insert(0, str(today_wib()))
        self.ent_date.pack(side="left", padx=(0, SP_4))
        attach_focus_lifecycle(self.ent_date)
        create_btn_secondary(r1, text="Pilih Tgl", command=self._pick_date, size="sm").pack(side="left", padx=(0, SP_16))

        tk.Label(r1, text="Toko ID:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_store = ctk.CTkEntry(
            r1, width=scale_dpi(50), font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_store.insert(0, str(client_config.get("store_id", 1)))
        self.ent_store.pack(side="left", padx=(0, SP_16))
        attach_focus_lifecycle(self.ent_store)

        tk.Label(r1, text="No. Ref:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_ref = ctk.CTkEntry(
            r1, width=scale_dpi(150), placeholder_text="Misal: KOR-2026-01", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_ref.pack(side="left", padx=(0, SP_16))
        attach_focus_lifecycle(self.ent_ref)

        # Baris 2: Deskripsi
        r2 = tk.Frame(f_top, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Keterangan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_desc = ctk.CTkEntry(
            r2, placeholder_text="Deskripsi transaksi penyesuaian / jurnal koreksi...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_desc.pack(side="left", fill="x", expand=True)
        attach_focus_lifecycle(self.ent_desc)

        # 3. Table Header Baris Jurnal
        lines_header = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        lines_header.pack(fill="x", padx=SP_16, pady=(0, 2))

        ctk.CTkLabel(lines_header, text="Akun Buku Besar", width=scale_dpi(320), anchor="w", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_4)
        ctk.CTkLabel(lines_header, text="Debit (Rp)", width=scale_dpi(140), anchor="e", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_4)
        ctk.CTkLabel(lines_header, text="Kredit (Rp)", width=scale_dpi(140), anchor="e", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_4)
        ctk.CTkLabel(lines_header, text="Catatan Baris", width=scale_dpi(180), anchor="w", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_4)

        self.lines_scroll = ctk.CTkScrollableFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        self.lines_scroll.pack(fill="both", expand=True, padx=SP_16, pady=0)

        # Line Controls
        line_ctrl = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_4)
        line_ctrl.pack(fill="x")

        create_btn_secondary(line_ctrl, text="+ Tambah Baris", command=self._add_line_row, size="sm").pack(side="left")

        # 4. Bottom Summary & Action
        bottom_card = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=(SP_4, SP_12))
        bottom_card.pack(fill="x", side="bottom")

        summary_box = ctk.CTkFrame(bottom_card, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        summary_box.pack(fill="x", pady=(0, SP_8))

        self.lbl_tot_deb = tk.Label(summary_box, text="Total Debit: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_tot_deb.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_tot_cred = tk.Label(summary_box, text="Total Kredit: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_tot_cred.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_diff = tk.Label(summary_box, text="Selisih: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        self.lbl_diff.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_status = tk.Label(summary_box, text="Belum Diisi", font=(FONT_NAME, 10, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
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

        # Account Combo
        acc_options = [f"{a['code']} - {a['name']}" for a in self.accounts_list] if self.accounts_list else ["Pilih Akun"]
        cb_acc = ttk.Combobox(row_f, values=acc_options, width=38, state="readonly", font=(FONT_NAME, 9))
        if acc_options:
            cb_acc.set(acc_options[0])
        cb_acc.pack(side="left", padx=SP_4, pady=SP_4, ipady=2)

        # Debit Entry
        deb_var = tk.StringVar(value="0.00")
        ent_deb = ctk.CTkEntry(
            row_f, textvariable=deb_var, width=scale_dpi(130), font=(FONT_NAME, 9),
            justify="right", fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        ent_deb.pack(side="left", padx=SP_4, pady=SP_4)
        attach_focus_lifecycle(ent_deb)

        # Credit Entry
        cred_var = tk.StringVar(value="0.00")
        ent_cred = ctk.CTkEntry(
            row_f, textvariable=cred_var, width=scale_dpi(130), font=(FONT_NAME, 9),
            justify="right", fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        ent_cred.pack(side="left", padx=SP_4, pady=SP_4)
        attach_focus_lifecycle(ent_cred)

        # Note Entry
        ent_note = ctk.CTkEntry(
            row_f, width=scale_dpi(170), placeholder_text="Catatan baris...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        ent_note.pack(side="left", padx=SP_4, pady=SP_4)
        attach_focus_lifecycle(ent_note)

        # Delete Button
        row_data = {
            "frame": row_f,
            "cb_acc": cb_acc,
            "deb_var": deb_var,
            "cred_var": cred_var,
            "ent_note": ent_note
        }

        btn_del = ctk.CTkButton(
            row_f, text="✕", width=scale_dpi(28), height=scale_dpi(28),
            fg_color=COLOR_DANGER, hover_color=COLOR_RED_HOVER, text_color=TEXT_WHITE,
            command=lambda r=row_data: self._remove_line_row(r)
        )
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
        clean = text.replace(",", "").replace(" ", "").strip()
        try:
            val = Decimal(clean)
            return val if val >= 0 else Decimal("0.00")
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
        tot_deb = sum(self._parse_val(r["deb_var"].get()) for r in self.line_rows)
        tot_cred = sum(self._parse_val(r["cred_var"].get()) for r in self.line_rows)
        diff = abs(tot_deb - tot_cred)

        if tot_deb <= 0 or tot_cred <= 0:
            messagebox.showwarning("Perhatian", "Nilai jurnal tidak boleh 0 rupiah!", parent=self)
            return

        if diff > Decimal("0.01"):
            messagebox.showerror(
                "Tidak Seimbang",
                f"Jurnal TIDAK SEIMBANG!\nTotal Debit: {format_rupiah(float(tot_deb))}\nTotal Kredit: {format_rupiah(float(tot_cred))}\nSelisih: {format_rupiah(float(diff))}",
                parent=self
            )
            return

        lines_payload = []
        for r in self.line_rows:
            acc_val = r["cb_acc"].get()
            acc_code = acc_val.split(" - ")[0].strip() if " - " in acc_val else acc_val.strip()
            deb = float(self._parse_val(r["deb_var"].get()))
            cred = float(self._parse_val(r["cred_var"].get()))
            note = r["ent_note"].get().strip()

            if deb == 0 and cred == 0:
                continue

            lines_payload.append({
                "account_code": acc_code,
                "debit": deb,
                "credit": cred,
                "notes": note or None
            })

        store_str = self.ent_store.get().strip()
        store_id = int(store_str) if store_str.isdigit() else 1

        payload = {
            "store_id": store_id,
            "entry_date": self.ent_date.get().strip(),
            "source_ref": self.ent_ref.get().strip() or None,
            "description": self.ent_desc.get().strip() or "Jurnal Penyesuaian Manual",
            "lines": lines_payload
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


class AccountingJournalView(tk.Frame):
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
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        title_box = tk.Frame(head_row, bg=BG_SURFACE)
        title_box.pack(side="left")

        tk.Label(
            title_box,
            text="BUKU BESAR & JURNAL UMUM (GENERAL LEDGER)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            title_box,
            text="Pusat pencatatan seluruh mutasi debit dan kredit otomatis (Penjualan EOD, Pembelian PB, Utang/Piutang, Kasir) & jurnal penyesuaian manual.",
            font=(FONT_NAME, 9),
            fg=TEXT_MUTED,
            bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        btn_refresh = create_btn_secondary(
            head_row,
            text="🔄 Refresh Data",
            command=self.load_data,
            size="sm"
        )
        btn_refresh.pack(side="right", padx=(SP_6, SP_0))

        # 2. KPI Summary Bar
        kpi_bar = tk.Frame(self, bg=BG_MAIN)
        kpi_bar.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        self.kpi_count = self._create_kpi_card(kpi_bar, "Total Jurnal", "0 Entri", COLOR_BLUE)
        self.kpi_debit = self._create_kpi_card(kpi_bar, "Total Mutasi Debit", "Rp 0", COLOR_GREEN)
        self.kpi_credit = self._create_kpi_card(kpi_bar, "Total Mutasi Kredit", "Rp 0", COLOR_GREEN)
        self.kpi_status = self._create_kpi_card(kpi_bar, "Status Integritas GL", "Seimbang", COLOR_CYAN)

        # 3. Filter Bar Card
        filter_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        filter_card.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        tb = tk.Frame(filter_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        today = today_wib()
        first_day = date(today.year, today.month, 1)

        tk.Label(tb, text="Periode:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_start = ctk.CTkEntry(
            tb, width=scale_dpi(95), font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_start.insert(0, str(first_day))
        self.ent_start.pack(side="left", padx=2)
        attach_focus_lifecycle(self.ent_start)

        create_btn_secondary(tb, text="Pilih", command=lambda: DatePickerModal(self, target_entry=self.ent_start, title="Pilih Tanggal Awal"), size="sm").pack(side="left", padx=(0, SP_4))

        tk.Label(tb, text="s/d", font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE_CARD).pack(side="left", padx=SP_2)
        self.ent_end = ctk.CTkEntry(
            tb, width=scale_dpi(95), font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_end.insert(0, str(today))
        self.ent_end.pack(side="left", padx=2)
        attach_focus_lifecycle(self.ent_end)

        create_btn_secondary(tb, text="Pilih", command=lambda: DatePickerModal(self, target_entry=self.ent_end, title="Pilih Tanggal Akhir"), size="sm").pack(side="left", padx=(0, SP_10))

        # Sumber Transaksi
        tk.Label(tb, text="Sumber:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cb_source = ttk.Combobox(
            tb,
            values=["Semua Sumber", "EOD_SALES", "PURCHASE_RECEIPT", "AP_PAYMENT", "AR_PAYMENT", "MANUAL_ADJUSTMENT", "OPENING_BALANCE", "EOM_CLOSING", "SALES_RETURN", "STOCK_OPNAME"],
            state="readonly", width=16
        )
        self.cb_source.set("Semua Sumber")
        self.cb_source.pack(side="left", padx=(0, SP_10), ipady=2)
        self.cb_source.bind("<<ComboboxSelected>>", lambda _: self.load_data())

        # Cari
        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_search = ctk.CTkEntry(
            tb, placeholder_text="No. Jurnal / Ref / Ket...", width=scale_dpi(150), font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_search.pack(side="left", padx=(0, SP_6))
        self.ent_search.bind("<Return>", lambda _: self.load_data())
        attach_focus_lifecycle(self.ent_search)

        create_btn_outline(tb, text="Terapkan", command=self.load_data, size="sm").pack(side="left", padx=(0, SP_4))
        create_btn_outline(tb, text="↺ Reset", command=self._reset_filters, size="sm").pack(side="left")

        # Buttons (Kanan)
        create_btn_success(tb, text="📥 Ekspor XLSX", command=self._export_xlsx, size="sm").pack(side="right", padx=(SP_4, 0))
        create_btn_primary(tb, text="+ Jurnal Manual", command=self._on_add_manual, size="sm").pack(side="right")

        # 4. Master-Detail Paned Window
        main_split = tk.PanedWindow(self, orient="vertical", bg=BG_MAIN, sashwidth=6, sashrelief="flat")
        main_split.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_12))

        # Top Pane: Master Journal Entries Card
        master_frame = ctk.CTkFrame(main_split, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        main_split.add(master_frame, minsize=scale_dpi(210))

        master_hdr = tk.Frame(master_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6)
        master_hdr.pack(fill="x")
        tk.Label(
            master_hdr, text="DAFTAR ENTRI JURNAL UMUM",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left")

        # Treeview Master Container
        tree_container = tk.Frame(master_frame, bg=BG_SURFACE_CARD)
        tree_container.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_2))

        m_cols = ("entry_no", "date", "source_type", "ref", "desc", "debit", "credit", "status")
        self.tree_master = ttk.Treeview(tree_container, columns=m_cols, show="headings", selectmode="browse", height=9)
        self.tree_master.heading("entry_no", text="No. Jurnal")
        self.tree_master.heading("date", text="Tanggal")
        self.tree_master.heading("source_type", text="Tipe Sumber")
        self.tree_master.heading("ref", text="No. Referensi")
        self.tree_master.heading("desc", text="Keterangan")
        self.tree_master.heading("debit", text="Total Debit")
        self.tree_master.heading("credit", text="Total Kredit")
        self.tree_master.heading("status", text="Status")

        self.tree_master.column("entry_no", width=scale_dpi(170), anchor="center")
        self.tree_master.column("date", width=scale_dpi(90), anchor="center")
        self.tree_master.column("source_type", width=scale_dpi(140), anchor="center")
        self.tree_master.column("ref", width=scale_dpi(130), anchor="w")
        self.tree_master.column("desc", width=scale_dpi(250), anchor="w")
        self.tree_master.column("debit", width=scale_dpi(120), anchor="e")
        self.tree_master.column("credit", width=scale_dpi(120), anchor="e")
        self.tree_master.column("status", width=scale_dpi(80), anchor="center")

        setup_treeview_zebra_striping(self.tree_master)

        m_scroll = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree_master.yview)
        self.tree_master.configure(yscrollcommand=m_scroll.set)
        self.tree_master.pack(side="left", fill="both", expand=True)
        m_scroll.pack(side="right", fill="y")

        self.tree_master.bind("<<TreeviewSelect>>", self._on_master_selected)

        # Indikator Peringatan Data Terpotong (Cutoff Notice)
        self.lbl_cutoff_notice = tk.Label(
            master_frame, text="", font=(FONT_NAME, 9, "italic"),
            fg=COLOR_DANGER, bg=BG_SURFACE_CARD
        )
        self.lbl_cutoff_notice.pack(fill="x", padx=SP_8, pady=(0, 2))

        # Komponen Paginasi Terpusat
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
            font=(FONT_NAME, 10, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        self.lbl_detail_title.pack(side="left")

        d_cols = ("no", "acc_code", "acc_name", "debit", "credit", "notes")
        detail_tree_box = tk.Frame(detail_frame, bg=BG_SURFACE_CARD)
        detail_tree_box.pack(fill="both", expand=True, padx=SP_8, pady=(0, SP_6))

        self.tree_detail = ttk.Treeview(detail_tree_box, columns=d_cols, show="headings", selectmode="browse", height=5)
        self.tree_detail.heading("no", text="No.")
        self.tree_detail.heading("acc_code", text="Kode Akun")
        self.tree_detail.heading("acc_name", text="Nama Akun Buku Besar")
        self.tree_detail.heading("debit", text="Debit (Rp)")
        self.tree_detail.heading("credit", text="Kredit (Rp)")
        self.tree_detail.heading("notes", text="Catatan Baris")

        self.tree_detail.column("no", width=scale_dpi(40), anchor="center")
        self.tree_detail.column("acc_code", width=scale_dpi(90), anchor="center")
        self.tree_detail.column("acc_name", width=scale_dpi(280), anchor="w")
        self.tree_detail.column("debit", width=scale_dpi(130), anchor="e")
        self.tree_detail.column("credit", width=scale_dpi(130), anchor="e")
        self.tree_detail.column("notes", width=scale_dpi(250), anchor="w")

        setup_treeview_zebra_striping(self.tree_detail)

        d_scroll = ttk.Scrollbar(detail_tree_box, orient="vertical", command=self.tree_detail.yview)
        self.tree_detail.configure(yscrollcommand=d_scroll.set)
        self.tree_detail.pack(side="left", fill="both", expand=True)
        d_scroll.pack(side="right", fill="y")

    def _create_kpi_card(self, parent, title, value, color):
        card = ctk.CTkFrame(
            parent, fg_color=BG_SURFACE_CARD, corner_radius=8,
            border_width=1, border_color=BORDER_DEFAULT,
            width=scale_dpi(200), height=scale_dpi(58)
        )
        card.pack(side="left", fill="both", expand=True, padx=SP_4)
        card.pack_propagate(False)

        tk.Label(
            card, text=title, font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w", padx=SP_12, pady=(SP_6, 0))

        val_lbl = tk.Label(
            card, text=value, font=(FONT_NAME, 13, "bold"),
            fg=color, bg=BG_SURFACE_CARD
        )
        val_lbl.pack(anchor="w", padx=SP_12, pady=(0, SP_6))
        return val_lbl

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
        """Memuat daftar jurnal dari backend API dengan server-side pagination terpusat."""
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
            tag = get_zebra_tag(idx)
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
                tags=(tag,)
            )

        self.kpi_count.configure(text=f"{self.total_count:,} Entri" if self.total_count > 0 else "0 Entri")
        self.kpi_debit.configure(text=format_rupiah(tot_deb))
        self.kpi_credit.configure(text=format_rupiah(tot_cred))
        diff = abs(tot_deb - tot_cred)
        if diff <= 0.01:
            self.kpi_status.configure(text="Seimbang (D == K)", fg=COLOR_GREEN)
        else:
            self.kpi_status.configure(text=f"Selisih: {format_rupiah(diff)}", fg=COLOR_RED)

        # Pilih baris pertama secara otomatis jika ada
        children = self.tree_master.get_children()
        if children:
            self.tree_master.selection_set(children[0])
            self._on_master_selected(None)

    def _on_master_selected(self, _event):
        sel = self.tree_master.selection()
        if not sel:
            return
        entry_id = int(sel[0])

        entry = None
        for j in self.journal_entries:
            if j.get("id") == entry_id:
                entry = j
                break
        if not entry:
            return

        self.selected_entry = entry
        entry_no = entry.get("entry_no", "")
        self.lbl_detail_title.configure(text=f"RINCIAN BARIS DEBIT / KREDIT: {entry_no}")

        for item in self.tree_detail.get_children():
            self.tree_detail.delete(item)

        lines = entry.get("lines", [])
        for idx, line in enumerate(lines):
            tag = get_zebra_tag(idx)
            deb = float(line.get("debit", 0.0))
            cred = float(line.get("credit", 0.0))
            acc_code = line.get("account_code")
            acc_name = line.get("account_name")

            # Fallback nama akun dari accounts_list jika belum ada
            if not acc_name and acc_code:
                for a in self.accounts_list:
                    if a.get("code") == acc_code:
                        acc_name = a.get("name")
                        break

            self.tree_detail.insert(
                "", "end",
                values=(
                    idx + 1,
                    acc_code,
                    acc_name or "-",
                    format_rupiah(deb) if deb > 0 else "-",
                    format_rupiah(cred) if cred > 0 else "-",
                    line.get("notes") or "-"
                ),
                tags=(tag,)
            )

    def _on_add_manual(self):
        dlg = ManualJournalModal(self, accounts_list=self.accounts_list, on_saved=self.load_data)
        dlg.grab_set()

    def _export_xlsx(self):
        if not HAS_OPENPYXL:
            messagebox.showerror("Error", "Modul 'openpyxl' tidak terpasang di sistem python lokal!", parent=self)
            return

        entries_to_export = self.journal_entries
        if self.total_count > len(self.journal_entries):
            export_all = messagebox.askyesno(
                "Opsi Ekspor Buku Besar",
                f"Terdapat total {self.total_count:,} data jurnal di filter ini (saat ini menampilkan {len(self.journal_entries)} data).\n\n"
                f"Apakah Anda ingin mengekspor SELURUH {self.total_count:,} data?\n\n"
                f"• Pilih [Yes] untuk ekspor seluruh data\n"
                f"• Pilih [No] untuk ekspor halaman aktif saja",
                parent=self
            )
            if export_all:
                try:
                    s_date = self.ent_start.get().strip() or None
                    e_date = self.ent_end.get().strip() or None
                    src_val = self.cb_source.get()
                    src_type = None if src_val == "Semua Sumber" else src_val
                    search_q = self.ent_search.get().strip() or None
                    store_id = client_config.get("store_id", 1)
                    entries_to_export = api_client.get_all_journal(
                        store_id=store_id,
                        start_date=s_date,
                        end_date=e_date,
                        source_type=src_type,
                        search=search_q
                    )
                except Exception as ex:
                    messagebox.showwarning("Peringatan", f"Gagal mengambil seluruh data ({ex}), mengekspor halaman aktif saja.", parent=self)
                    entries_to_export = self.journal_entries

        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan Buku Besar ke Excel",
            defaultextension=".xlsx",
            filetypes=[("Excel Files", "*.xlsx")],
            initialfile=f"Buku_Besar_GL_{today_wib().strftime('%Y%m%d')}.xlsx"
        )
        if not filepath:
            return

        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Buku Besar GL"

            # Headers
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

            for j in entries_to_export:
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
                    acc_name = line.get("account_name", "")
                    if not acc_name and acc_code:
                        for a in self.accounts_list:
                            if a.get("code") == acc_code:
                                acc_name = a.get("name")
                                break

                    ws.append([
                        entry_no, entry_dt, src, ref, desc,
                        acc_code, acc_name, deb, cred, line.get("notes") or ""
                    ])
                    current_row += 1

            # Total Row
            ws.append(["", "", "", "", "TOTAL BUKU BESAR", "", "", tot_debit, tot_credit, ""])
            tot_row_idx = current_row
            for c in range(1, len(headers) + 1):
                cell = ws.cell(row=tot_row_idx, column=c)
                cell.font = Font(bold=True)
                cell.fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")

            # Auto-fit column widths
            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

            wb.save(filepath)
            messagebox.showinfo("Berhasil", f"Buku besar berhasil diekspor ke:\n{filepath}", parent=self)
        except Exception as e:
            logger.error(f"Gagal ekspor XLSX: {e}", exc_info=True)
            messagebox.showerror("Gagal Ekspor", f"Terjadi kesalahan saat mengekspor: {e}", parent=self)


__all__ = ["AccountingJournalView", "ManualJournalModal"]
