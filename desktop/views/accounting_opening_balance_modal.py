"""
⚡ FORMULIR SALDO AWAL BUKU BESAR & MODAL PEMILIK (OPENING BALANCE MODAL)
=============================================================================
Memungkinkan penetapan saldo awal per toko per tahun buku (source_type='OPENING_BALANCE').
Memvalidasi persamaan akuntansi: Total Debit == Total Kredit sebelum posting.
Desain visual konsisten dengan tema desain TOKOKU POS.
=============================================================================
"""

import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date
from decimal import Decimal

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_MODAL_CANVAS,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK, TEXT_WHITE,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_PRIMARY, COLOR_CYAN,
    BG_SUCCESS, BG_ERROR,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    format_rupiah, center_window, set_window_icon, scale_dpi,
    attach_focus_lifecycle
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.locale_id import today_wib
from desktop.views.button_helper import (
    create_btn_primary, create_btn_secondary, create_btn_success, create_btn_cancel
)

logger = get_logger("tokoku.gui.accounting_opening_balance")


class AccountingOpeningBalanceModal(tk.Toplevel):
    """Dialog modal untuk input dan verifikasi Saldo Awal Tahun Buku."""

    def __init__(self, parent, on_saved_callback=None):
        super().__init__(parent)
        self.parent = parent
        self.on_saved_callback = on_saved_callback

        self.title("Inisialisasi Saldo Awal & Modal Usaha")
        w = scale_dpi(940)
        h = scale_dpi(680)
        center_window(self, w, h, parent)
        self.minsize(scale_dpi(840), scale_dpi(580))
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        set_window_icon(self)

        self.accounts_list = []
        self.existing_entry = None
        self.entries_map = {}  # code -> {"debit_var": StringVar, "credit_var": StringVar}

        self._build_ui()
        self._load_stores_and_init()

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
            text="SALDO AWAL BUKU BESAR & MODAL PEMILIK (OPENING BALANCE)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            title_box,
            text="Tetapkan posisi saldo awal akun (Kas, Bank, Persediaan, Piutang vs Utang & Modal). Total Debit WAJIB seimbang dengan Total Kredit.",
            font=(FONT_NAME, 9),
            fg=TEXT_MUTED,
            bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        # 2. Control Bar Card (Toko & Tahun)
        ctrl_frame = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        ctrl_frame.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        tb = tk.Frame(ctrl_frame, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        tk.Label(tb, text="Toko / Cabang:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cb_store = ttk.Combobox(tb, values=["Memuat toko..."], width=28, state="readonly", font=(FONT_NAME, 9))
        self.cb_store.pack(side="left", padx=(0, SP_12), ipady=2)

        tk.Label(tb, text="Tahun Buku:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        current_year = today_wib().year
        self.sp_year = ttk.Combobox(tb, values=[str(y) for y in range(current_year - 5, current_year + 5)], width=10, state="readonly", font=(FONT_NAME, 9))
        self.sp_year.set(str(current_year))
        self.sp_year.pack(side="left", padx=(0, SP_12), ipady=2)

        self.btn_load = create_btn_primary(tb, text="Muat Saldo Awal", command=self._fetch_opening_data, size="sm")
        self.btn_load.pack(side="left")

        # 3. Scrollable Table Container
        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        self.scroll_frame.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_8))

        # Table Header
        self._build_table_headers()

        # 4. Summary & Action Bar
        bottom_card = tk.Frame(self, bg=BG_MAIN)
        bottom_card.pack(fill="x", side="bottom", padx=SP_16, pady=(0, SP_12))

        summary_box = ctk.CTkFrame(bottom_card, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        summary_box.pack(fill="x", pady=(0, SP_8))

        self.lbl_tot_debit = tk.Label(
            summary_box, text="Total Debit: Rp 0",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD
        )
        self.lbl_tot_debit.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_tot_credit = tk.Label(
            summary_box, text="Total Kredit: Rp 0",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD
        )
        self.lbl_tot_credit.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_diff = tk.Label(
            summary_box, text="Selisih: Rp 0",
            font=(FONT_NAME, 10, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD
        )
        self.lbl_diff.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_status = tk.Label(
            summary_box, text="Menunggu Data",
            font=(FONT_NAME, 10, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_status.pack(side="right", padx=SP_12, pady=SP_8)

        # Buttons
        btn_box = tk.Frame(bottom_card, bg=BG_MAIN)
        btn_box.pack(fill="x")

        self.btn_save = create_btn_primary(
            btn_box,
            text="Simpan & Posting Saldo Awal",
            command=self._on_save,
            size="sm"
        )
        self.btn_save.pack(side="right", padx=(SP_8, 0))

        create_btn_secondary(
            btn_box,
            text="Tutup",
            command=self.destroy,
            size="sm"
        ).pack(side="right")

    def _build_table_headers(self):
        hdr = ctk.CTkFrame(self.scroll_frame, fg_color=BG_SURFACE, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        hdr.pack(fill="x", padx=SP_4, pady=(0, SP_4))

        ctk.CTkLabel(hdr, text="Kode", width=scale_dpi(80), anchor="center", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_6)
        ctk.CTkLabel(hdr, text="Nama Akun", width=scale_dpi(240), anchor="w", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_6)
        ctk.CTkLabel(hdr, text="Golongan Laporan", width=scale_dpi(140), anchor="w", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_6)
        ctk.CTkLabel(hdr, text="Saldo Normal", width=scale_dpi(95), anchor="center", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_6)
        ctk.CTkLabel(hdr, text="Debit (Rp)", width=scale_dpi(140), anchor="e", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_6)
        ctk.CTkLabel(hdr, text="Kredit (Rp)", width=scale_dpi(140), anchor="e", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN).pack(side="left", padx=SP_8, pady=SP_6)

    def _load_stores_and_init(self):
        def _fetch():
            stores = api_client.get_stores() or []
            coa = api_client.get_coa(is_active=True) or []
            return stores, coa

        def _on_done(result):
            if not self.winfo_exists():
                return
            stores, coa = result
            self.stores_data = stores
            self.accounts_list = coa

            store_names = [f"{s.get('id')} - {s.get('name')}" for s in stores]
            if store_names:
                self.cb_store.configure(values=store_names)
                cur_id = client_config.get("store_id", 1)
                for idx, s in enumerate(stores):
                    if s.get("id") == cur_id:
                        self.cb_store.set(store_names[idx])
                        break
                else:
                    self.cb_store.set(store_names[0])

            self._fetch_opening_data()

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal memuat master toko & akun:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _get_selected_store_id(self):
        val = self.cb_store.get()
        if not val or " - " not in val:
            return 1
        return int(val.split(" - ")[0])

    def _fetch_opening_data(self):
        store_id = self._get_selected_store_id()
        year = int(self.sp_year.get() or today_wib().year)

        def _fetch():
            existing = api_client.get_opening_balance(store_id=store_id, year=year)
            coa = api_client.get_coa(is_active=True) or []
            return existing, coa

        def _on_done(result):
            if not self.winfo_exists():
                return
            existing, coa = result
            self.existing_entry = existing
            self.accounts_list = coa
            self._render_accounts_grid()

        def _on_error(err):
            if not self.winfo_exists():
                return
            logger.warning(f"Info saldo awal: {err}")
            self.existing_entry = None
            self._render_accounts_grid()

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _render_accounts_grid(self):
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()

        self._build_table_headers()
        self.entries_map.clear()

        # Pemetaan nilai dari existing_entry jika ada
        existing_lines = {}
        if self.existing_entry and isinstance(self.existing_entry, dict):
            for line in self.existing_entry.get("lines", []):
                acc_code = line.get("account_code")
                if acc_code:
                    existing_lines[acc_code] = {
                        "debit": float(line.get("debit", 0.0)),
                        "credit": float(line.get("credit", 0.0))
                    }

        # Filter akun neraca (ASET, KEWAJIBAN, EKUITAS) yang relevan untuk Saldo Awal
        filtered_accounts = [
            a for a in self.accounts_list
            if a.get("account_type") in ("ASET", "KEWAJIBAN", "EKUITAS")
        ]

        is_already_posted = bool(self.existing_entry and self.existing_entry.get("entry_no"))

        for idx, acc in enumerate(filtered_accounts):
            code = acc.get("code")
            name = acc.get("name")
            group = acc.get("report_group", "-")
            normal_bal = acc.get("normal_balance", "DEBIT")

            row_bg = BG_SURFACE if idx % 2 == 0 else BG_SURFACE_CARD
            row_frame = ctk.CTkFrame(self.scroll_frame, fg_color=row_bg, corner_radius=4)
            row_frame.pack(fill="x", padx=SP_4, pady=1)

            ctk.CTkLabel(row_frame, text=code, width=scale_dpi(80), anchor="center", font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_BLUE).pack(side="left", padx=SP_8, pady=SP_4)
            ctk.CTkLabel(row_frame, text=name, width=scale_dpi(240), anchor="w", font=ctk.CTkFont(family=FONT_NAME, size=11), text_color=TEXT_PRIMARY).pack(side="left", padx=SP_8, pady=SP_4)
            ctk.CTkLabel(row_frame, text=group, width=scale_dpi(140), anchor="w", font=ctk.CTkFont(family=FONT_NAME, size=10), text_color=TEXT_MUTED).pack(side="left", padx=SP_8, pady=SP_4)
            ctk.CTkLabel(row_frame, text=normal_bal, width=scale_dpi(95), anchor="center", font=ctk.CTkFont(family=FONT_NAME, size=10, weight="bold"), text_color=COLOR_GREEN if normal_bal == "DEBIT" else COLOR_PRIMARY).pack(side="left", padx=SP_8, pady=SP_4)

            init_deb = existing_lines.get(code, {}).get("debit", 0.0)
            init_cred = existing_lines.get(code, {}).get("credit", 0.0)

            deb_var = tk.StringVar(value=f"{init_deb:,.2f}" if init_deb else "0.00")
            cred_var = tk.StringVar(value=f"{init_cred:,.2f}" if init_cred else "0.00")

            ent_deb = ctk.CTkEntry(
                row_frame, textvariable=deb_var, width=scale_dpi(140),
                justify="right", font=ctk.CTkFont(family=FONT_NAME, size=11),
                fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28,
                state="disabled" if is_already_posted else "normal"
            )
            ent_deb.pack(side="left", padx=SP_8, pady=SP_4)
            attach_focus_lifecycle(ent_deb)

            ent_cred = ctk.CTkEntry(
                row_frame, textvariable=cred_var, width=scale_dpi(140),
                justify="right", font=ctk.CTkFont(family=FONT_NAME, size=11),
                fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28,
                state="disabled" if is_already_posted else "normal"
            )
            ent_cred.pack(side="left", padx=SP_8, pady=SP_4)
            attach_focus_lifecycle(ent_cred)

            deb_var.trace_add("write", lambda *args: self._recalculate_totals())
            cred_var.trace_add("write", lambda *args: self._recalculate_totals())

            self.entries_map[code] = {
                "debit_var": deb_var,
                "credit_var": cred_var,
                "normal_balance": normal_bal
            }

        if is_already_posted:
            entry_no = self.existing_entry.get("entry_no")
            self.lbl_status.configure(
                text=f"SUDAH DIPOSTING ({entry_no}) — DIKUNCI",
                fg=COLOR_BLUE
            )
            self.btn_save.configure(state="disabled", text="Saldo Awal Sudah Diposting")
        else:
            self.btn_save.configure(state="normal", text="Simpan & Posting Saldo Awal")

        self._recalculate_totals()

    def _parse_input_amount(self, text: str) -> Decimal:
        if not text:
            return Decimal("0.00")
        clean = text.replace(",", "").replace(" ", "").strip()
        try:
            val = Decimal(clean)
            return val if val >= 0 else Decimal("0.00")
        except Exception:
            return Decimal("0.00")

    def _recalculate_totals(self):
        tot_deb = Decimal("0.00")
        tot_cred = Decimal("0.00")

        for d in self.entries_map.values():
            tot_deb += self._parse_input_amount(d["debit_var"].get())
            tot_cred += self._parse_input_amount(d["credit_var"].get())

        diff = abs(tot_deb - tot_cred)

        self.lbl_tot_debit.configure(text=f"Total Debit: {format_rupiah(float(tot_deb))}")
        self.lbl_tot_credit.configure(text=f"Total Kredit: {format_rupiah(float(tot_cred))}")
        self.lbl_diff.configure(text=f"Selisih: {format_rupiah(float(diff))}")

        if not (self.existing_entry and self.existing_entry.get("entry_no")):
            if tot_deb > 0 and tot_cred > 0 and diff == Decimal("0.00"):
                self.lbl_status.configure(text="SEIMBANG (DEBIT == KREDIT)", fg=COLOR_GREEN)
                self.lbl_diff.configure(fg=COLOR_GREEN)
            elif tot_deb == 0 and tot_cred == 0:
                self.lbl_status.configure(text="Belum Diisi", fg=TEXT_MUTED)
                self.lbl_diff.configure(fg=TEXT_MUTED)
            else:
                self.lbl_status.configure(text="TIDAK SEIMBANG", fg=COLOR_RED)
                self.lbl_diff.configure(fg=COLOR_RED)

    def _on_save(self):
        tot_deb = Decimal("0.00")
        tot_cred = Decimal("0.00")
        lines = []

        for code, d in self.entries_map.items():
            deb = self._parse_input_amount(d["debit_var"].get())
            cred = self._parse_input_amount(d["credit_var"].get())

            if deb > 0 or cred > 0:
                tot_deb += deb
                tot_cred += cred
                lines.append({
                    "account_code": code,
                    "debit": float(deb),
                    "credit": float(cred)
                })

        if not lines:
            messagebox.showwarning("Perhatian", "Harap isi minimal satu akun debit dan kredit!", parent=self)
            return

        if abs(tot_deb - tot_cred) > Decimal("0.01"):
            messagebox.showerror(
                "Tidak Seimbang",
                f"Total Debit ({format_rupiah(float(tot_deb))}) tidak sama dengan Total Kredit ({format_rupiah(float(tot_cred))})!\n\n"
                f"Selisih: {format_rupiah(float(abs(tot_deb - tot_cred)))}.\n"
                "Saldo awal WAJIB seimbang sesuai prinsip akuntansi double-entry.",
                parent=self
            )
            return

        store_id = self._get_selected_store_id()
        year = int(self.sp_year.get() or today_wib().year)

        confirm_msg = (
            f"Posting Saldo Awal Tahun {year}?\n\n"
            f"Toko ID: {store_id}\n"
            f"Total Saldo: {format_rupiah(float(tot_deb))}\n"
            f"Jumlah Akun: {len(lines)}\n\n"
            "Catatan: Setelah disimpan, saldo awal tidak dapat dihapus dan hanya dapat disesuaikan via Jurnal Koreksi."
        )

        if not messagebox.askyesno("Konfirmasi Posting Saldo Awal", confirm_msg, parent=self):
            return

        payload = {
            "store_id": store_id,
            "year": year,
            "lines": lines
        }

        self.btn_save.configure(state="disabled", text="Memposting...")

        def _do_post():
            return api_client.post_opening_balance(payload)

        def _on_done(res):
            messagebox.showinfo("Berhasil", f"Saldo Awal Tahun {year} berhasil diposting!\nNo. Jurnal: {res.get('entry_no', '-')}", parent=self)
            if self.on_saved_callback:
                self.on_saved_callback()
            self._fetch_opening_data()

        def _on_error(err):
            self.btn_save.configure(state="normal", text="Simpan & Posting Saldo Awal")
            messagebox.showerror("Gagal Simpan", f"Gagal memposting saldo awal:\n{err}", parent=self)

        run_in_background(_do_post, on_done=_on_done, on_error=_on_error, root=self)


__all__ = ["AccountingOpeningBalanceModal"]
