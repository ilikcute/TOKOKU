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

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, BG_INPUT_FIELD,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    BORDER_DEFAULT,
    COLOR_BLUE, COLOR_GREEN, COLOR_PRIMARY, COLOR_CYAN,
    FONT_NAME,
    format_rupiah, center_window, set_window_icon, scale_dpi,
    attach_focus_lifecycle
)
from desktop.spacing import SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.locale_id import today_wib
from desktop.views.button_helper import create_btn_primary, create_btn_secondary

logger = get_logger("tokoku.gui.accounting_opening_balance")


class AccountingOpeningBalanceModal(tk.Toplevel):
    """Dialog modal untuk input dan verifikasi Saldo Awal Tahun Buku."""

    def __init__(self, parent, on_saved_callback=None):
        super().__init__(parent)
        self.parent = parent
        self.on_saved_callback = on_saved_callback

        self.title("Inisialisasi Saldo Awal & Modal Usaha")
        w, h = scale_dpi(940), scale_dpi(680)
        center_window(self, w, h, parent)
        self.minsize(scale_dpi(840), scale_dpi(580))
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        set_window_icon(self)

        self.accounts_list = []
        self.existing_entry = None
        self.entries_map = {}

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

        tk.Label(title_box, text="SALDO AWAL BUKU BESAR & MODAL PEMILIK (OPENING BALANCE)", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")
        tk.Label(
            title_box,
            text="Tetapkan posisi saldo awal akun (Kas, Bank, Persediaan, Piutang vs Utang & Modal). Total Debit WAJIB seimbang dengan Total Kredit.",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE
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
        self._build_table_headers()

        # 4. Summary & Action Bar
        bottom_card = tk.Frame(self, bg=BG_MAIN)
        bottom_card.pack(fill="x", side="bottom", padx=SP_16, pady=(0, SP_12))

        summary_box = ctk.CTkFrame(bottom_card, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        summary_box.pack(fill="x", pady=(0, SP_8))

        self.lbl_tot_debit = tk.Label(summary_box, text="Total Debit: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_tot_debit.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_tot_credit = tk.Label(summary_box, text="Total Kredit: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_BLUE, bg=BG_SURFACE_CARD)
        self.lbl_tot_credit.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_diff = tk.Label(summary_box, text="Selisih: Rp 0", font=(FONT_NAME, 10, "bold"), fg=COLOR_GREEN, bg=BG_SURFACE_CARD)
        self.lbl_diff.pack(side="left", padx=SP_12, pady=SP_8)

        self.lbl_status = tk.Label(summary_box, text="Menunggu Data", font=(FONT_NAME, 10, "bold"), fg=TEXT_MUTED, bg=BG_SURFACE_CARD)
        self.lbl_status.pack(side="right", padx=SP_12, pady=SP_8)

        btn_box = tk.Frame(bottom_card, bg=BG_MAIN)
        btn_box.pack(fill="x")

        self.btn_save = create_btn_primary(btn_box, text="Simpan & Posting Saldo Awal", command=self._on_save, size="sm")
        self.btn_save.pack(side="right", padx=(SP_8, 0))
        create_btn_secondary(btn_box, text="Tutup", command=self.destroy, size="sm").pack(side="right")

    def _build_table_headers(self):
        hdr = ctk.CTkFrame(self.scroll_frame, fg_color=BG_SURFACE, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        hdr.pack(fill="x", padx=SP_4, pady=(0, SP_4))

        col_defs = (
            ("Kode", 80, "center"),
            ("Nama Akun", 240, "w"),
            ("Golongan Laporan", 140, "w"),
            ("Saldo Normal", 95, "center"),
            ("Debit (Rp)", 140, "e"),
            ("Kredit (Rp)", 140, "e"),
        )
        for text, width, anchor in col_defs:
            ctk.CTkLabel(
                hdr, text=text, width=scale_dpi(width), anchor=anchor,
                font=ctk.CTkFont(family=FONT_NAME, size=11, weight="bold"), text_color=COLOR_CYAN
            ).pack(side="left", padx=SP_8, pady=SP_6)

    def _load_stores_and_init(self):
        def _fetch():
            return api_client.get_stores() or [], api_client.get_coa(is_active=True) or []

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
                idx = next((i for i, s in enumerate(stores) if s.get("id") == cur_id), 0)
                self.cb_store.set(store_names[idx])

            self._fetch_opening_data()

        def _on_error(err):
            if self.winfo_exists():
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
            return api_client.get_opening_balance(store_id=store_id, year=year), api_client.get_coa(is_active=True) or []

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

        existing_lines = {}
        if self.existing_entry and isinstance(self.existing_entry, dict):
            for line in self.existing_entry.get("lines", []):
                acc_code = line.get("account_code")
                if acc_code:
                    existing_lines[acc_code] = {
                        "debit": float(line.get("debit", 0.0)),
                        "credit": float(line.get("credit", 0.0))
                    }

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

            deb_var.trace_add("write", lambda *args: self._recalculate())
            cred_var.trace_add("write", lambda *args: self._recalculate())

            self.entries_map[code] = {
                "account": acc,
                "debit_var": deb_var,
                "credit_var": cred_var
            }

        if is_already_posted:
            entry_no = self.existing_entry.get("entry_no")
            self.lbl_status.configure(text=f"TERPOSTING ({entry_no}) - KUNCI BUKU", fg=COLOR_BLUE)
            self.btn_save.configure(state="disabled", text="Sudah Terposting")
        else:
            self.lbl_status.configure(text="DRAFT (Dapat Diedit)", fg=COLOR_GREEN)
            self.btn_save.configure(state="normal", text="Simpan & Posting Saldo Awal")

        self._recalculate()

    def _parse_val(self, text: str) -> float:
        if not text:
            return 0.0
        clean = text.replace(",", "").replace(" ", "").strip()
        try:
            val = float(clean)
            return val if val >= 0 else 0.0
        except ValueError:
            return 0.0

    def _recalculate(self):
        tot_deb = 0.0
        tot_cred = 0.0

        for item in self.entries_map.values():
            tot_deb += self._parse_val(item["debit_var"].get())
            tot_cred += self._parse_val(item["credit_var"].get())

        diff = abs(tot_deb - tot_cred)
        self.lbl_tot_debit.configure(text=f"Total Debit: {format_rupiah(tot_deb)}")
        self.lbl_tot_credit.configure(text=f"Total Kredit: {format_rupiah(tot_cred)}")

        if diff <= 0.01 and tot_deb > 0:
            self.lbl_diff.configure(text="Selisih: Rp 0", fg=COLOR_GREEN)
            if not (self.existing_entry and self.existing_entry.get("entry_no")):
                self.lbl_status.configure(text="SEIMBANG (SIAP POSTING)", fg=COLOR_GREEN)
        else:
            self.lbl_diff.configure(text=f"Selisih: {format_rupiah(diff)}", fg=COLOR_PRIMARY)
            if not (self.existing_entry and self.existing_entry.get("entry_no")):
                self.lbl_status.configure(text="TIDAK SEIMBANG", fg=COLOR_PRIMARY)

    def _on_save(self):
        tot_deb = 0.0
        tot_cred = 0.0
        lines = []

        for code, item in self.entries_map.items():
            deb = self._parse_val(item["debit_var"].get())
            cred = self._parse_val(item["credit_var"].get())

            if deb > 0 and cred > 0:
                messagebox.showerror("Validasi", f"Akun {code} tidak boleh memiliki nilai Debit dan Kredit sekaligus!", parent=self)
                return

            if deb > 0 or cred > 0:
                tot_deb += deb
                tot_cred += cred
                lines.append({
                    "account_code": code,
                    "debit": deb,
                    "credit": cred,
                    "notes": "Saldo Awal Pembukuan Toko"
                })

        if not lines:
            messagebox.showwarning("Perhatian", "Belum ada nominal saldo awal yang dimasukkan!", parent=self)
            return

        diff = abs(tot_deb - tot_cred)
        if diff > 0.01:
            messagebox.showerror(
                "Tidak Seimbang",
                f"Total Debit ({format_rupiah(tot_deb)}) tidak sama dengan Total Kredit ({format_rupiah(tot_cred)})!\nSelisih: {format_rupiah(diff)}",
                parent=self
            )
            return

        store_id = self._get_selected_store_id()
        year = int(self.sp_year.get() or today_wib().year)

        payload = {
            "store_id": store_id,
            "year": year,
            "lines": lines
        }

        self.btn_save.configure(state="disabled", text="Memposting...")

        def _do_post():
            return api_client.post_opening_balance(payload)

        def _on_done(res):
            messagebox.showinfo("Berhasil", "Saldo awal berhasil diposting ke Buku Besar secara permanen!", parent=self)
            if self.on_saved_callback:
                self.on_saved_callback()
            self._fetch_opening_data()

        def _on_error(err):
            self.btn_save.configure(state="normal", text="Simpan & Posting Saldo Awal")
            messagebox.showerror("Gagal", f"Gagal memposting saldo awal:\n{err}", parent=self)

        run_in_background(_do_post, on_done=_on_done, on_error=_on_error, root=self)
