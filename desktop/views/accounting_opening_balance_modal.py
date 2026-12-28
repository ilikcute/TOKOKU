"""
⚡ FORMULIR & TAMPILAN SALDO AWAL BUKU BESAR & MODAL PEMILIK
=============================================================================
Memungkinkan penetapan saldo awal per toko saat pertama kali toko dibuka.
Hanya dijalankan satu kali seumur hidup toko demi menjaga integritas pembukuan.
Memvalidasi persamaan akuntansi: Total Debit == Total Kredit sebelum posting.
Mendukung dua mode penggunaan:
1. Embedded Canvas View di MainWindow (AccountingOpeningBalanceView)
2. Standalone Modal Dialog Auto-Maximized (AccountingOpeningBalanceModal)
Desain visual selaras penuh dengan Master Products & Design System TOKOKU:
- Unified 2-Row Toolbar Header Card
- Table Card putih ber-corner-radius 8
- Heading Table Slate-200 (#e2e8f0) persis Treeview Header
- Zebra Striping selang-seling (BG_ROW_ODD #ffffff & BG_ROW_EVEN #f8fafc)
=============================================================================
"""

import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN,
    BG_SURFACE,
    BG_SURFACE_CARD,
    BG_STATUS_BAR,
    BG_ROW_ODD,
    BG_ROW_EVEN,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_MUTED,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_CYAN,
    FONT_NAME,
    FONT_SUB_SECTION,
    FONT_LABEL,
    format_rupiah,
    parse_rupiah_input,
    scale_dpi,
)
from desktop.spacing import (
    SP_4,
    SP_8,
    SP_12,
    SP_16,
)
from desktop.design_system import (
    FONT_BODY, build_page_container, build_toolbar, build_card,
    ds_filter_label, ds_filter_combobox, ds_filter_button, ds_search_entry
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.locale_id import today_wib
from desktop.views.button_helper import create_btn_secondary, create_btn_save
from desktop.views.modal_helper import StandardModal, ScrollableCardFrame
from desktop.styles import FONT_MICRO

logger = get_logger("tokoku.gui.accounting_opening_balance")


class OpeningBalanceLogicMixin:
    """Mixin bersama untuk logika pemuatan, kalkulasi real-time, dan penyimpanan saldo awal."""

    def _init_balance_state(self):
        self.accounts_list = []
        self.existing_entry = None
        self.entries_map = {}
        self.stores_data = []
        self._stores_loaded = False
        self._load_seq = 0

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
                cur_id = client_config.get("store_id") or 1
                idx = next((i for i, s in enumerate(stores) if s.get("id") == cur_id), 0)
                self.cb_store.set(store_names[idx])

            self._stores_loaded = True
            self._fetch_opening_data()

        def _on_error(err):
            if self.winfo_exists():
                self._set_save_buttons_state("disabled", "Gagal Memuat Data")
                messagebox.showerror("Error", f"Gagal memuat master toko & akun:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _set_save_buttons_state(self, state: str, text: str = None):
        if hasattr(self, "btn_save") and self.btn_save.winfo_exists():
            kw = {"state": state}
            if text is not None:
                kw["text"] = text
            self.btn_save.configure(**kw)
        if hasattr(self, "btn_save_top") and self.btn_save_top.winfo_exists():
            kw = {"state": state}
            if text is not None:
                kw["text"] = text
            self.btn_save_top.configure(**kw)

    def _get_selected_store_id(self):
        val = self.cb_store.get().strip()
        if val and " - " in val:
            try:
                return int(val.split(" - ", 1)[0].strip())
            except ValueError:
                pass
        return int(client_config.get("store_id") or 1)

    def _fetch_opening_data(self):
        store_id = self._get_selected_store_id()
        year = int(self.sp_year.get() or today_wib().year)
        self._load_seq += 1
        req_seq = self._load_seq

        def _fetch():
            return api_client.get_opening_balance(store_id=store_id, year=year), api_client.get_coa(is_active=True) or []

        def _on_done(result):
            if not self.winfo_exists() or req_seq != self._load_seq:
                return
            existing, coa = result
            self.existing_entry = existing
            self.accounts_list = coa
            self._render_accounts_grid()

        def _on_error(err):
            if not self.winfo_exists() or req_seq != self._load_seq:
                return
            logger.warning(f"Info saldo awal: {err}")
            for widget in self.scroll_frame.winfo_children():
                widget.destroy()
            self.entries_map.clear()
            tk.Label(
                self.scroll_frame,
                text=f"Gagal memuat data saldo awal dari server:\n{err}\n\nKlik 'Periksa Saldo Awal' atau 'Segarkan' untuk mencoba lagi.",
                font=FONT_LABEL,
                fg=COLOR_PRIMARY,
                bg=BG_SURFACE_CARD,
                pady=SP_16,
            ).pack(fill="x", padx=SP_12)
            self.lbl_banner.configure(
                text=f"Gagal Memuat Saldo Awal: {err}",
                fg=COLOR_PRIMARY,
            )
            self._set_save_buttons_state("disabled", "Gagal Memuat")

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _build_common_opening_ui(
        self,
        banner_parent,
        grid_parent,
        banner_padx=0,
        grid_padx=SP_8,
        inner_padx=SP_12,
        scroll_pady=(2, SP_4),
        use_ctk_summary=True,
    ):
        self.banner_frame = tk.Frame(banner_parent, bg=BG_SURFACE, padx=SP_12, pady=SP_4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        self.banner_frame.pack(fill="x", padx=banner_padx, pady=(0, SP_4))

        self.lbl_banner = tk.Label(
            self.banner_frame,
            text="Inisialisasi Pembukaan Toko: Formulir ini hanya dijalankan SATU KALI saat pertama kali toko beroperasi. Nilai akun neraca wajib seimbang.",
            font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_SURFACE, anchor="w", justify="left"
        )
        self.lbl_banner.pack(fill="x")

        if use_ctk_summary:
            self.summary_box = ctk.CTkFrame(grid_parent, fg_color=BG_SURFACE, corner_radius=4, border_width=1, border_color=BORDER_DEFAULT)
            self.summary_box.pack(fill="x", padx=grid_padx, pady=(SP_8, SP_4))
        else:
            self.summary_box = tk.Frame(grid_parent, bg=BG_SURFACE, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
            self.summary_box.pack(fill="x", padx=grid_padx, pady=(0, SP_4))

        sb_inner = tk.Frame(self.summary_box, bg=BG_SURFACE, padx=inner_padx, pady=SP_4)
        sb_inner.pack(fill="x")

        self.lbl_tot_debit = tk.Label(sb_inner, text="Total Debit: Rp 0", font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_SURFACE)
        self.lbl_tot_debit.pack(side="left", padx=(0, SP_12))

        self.lbl_tot_credit = tk.Label(sb_inner, text="Total Kredit: Rp 0", font=FONT_LABEL, fg=COLOR_BLUE, bg=BG_SURFACE)
        self.lbl_tot_credit.pack(side="left", padx=(0, SP_12))

        self.lbl_diff = tk.Label(sb_inner, text="Selisih: Rp 0", font=FONT_LABEL, fg=COLOR_GREEN, bg=BG_SURFACE)
        self.lbl_diff.pack(side="left", padx=(0, SP_12))

        self.lbl_balance_badge = tk.Label(
            sb_inner, text="Belum Ada Data", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_SURFACE, padx=SP_8, pady=0
        )
        self.lbl_balance_badge.pack(side="right")
        self.lbl_status = self.lbl_balance_badge

        self.table_hdr = tk.Frame(grid_parent, bg=BG_STATUS_BAR, relief="flat")
        self.table_hdr.pack(fill="x", padx=grid_padx, pady=(SP_4, 0))

        col_defs = (
            ("No.", 6, "center"),
            ("Kode Akun", 12, "center"),
            ("Nama Akun Rekening", 44, "w"),
            ("Saldo Normal", 15, "center"),
            ("Debit (Rp)", 22, "e"),
            ("Kredit (Rp)", 22, "e"),
        )
        for text, width, anchor in col_defs:
            col_cell = tk.Frame(self.table_hdr, bg=BG_STATUS_BAR, relief="flat")
            col_cell.pack(side="left", padx=0, pady=SP_4)
            tk.Label(
                col_cell, text=text, width=width, anchor=anchor,
                font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_STATUS_BAR
            ).pack(fill="both")

        self.scroll_frame = ScrollableCardFrame(grid_parent, bg=BG_SURFACE_CARD, border_color=BORDER_DEFAULT)
        self.scroll_frame.outer_frame.pack(fill="both", expand=True, padx=grid_padx, pady=scroll_pady)

    def _render_accounts_grid(self):
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()

        self.entries_map.clear()

        existing_lines = {}
        is_already_posted = False
        entry_data = None

        if self.existing_entry and isinstance(self.existing_entry, dict):
            entry_data = self.existing_entry.get("entry") if "entry" in self.existing_entry else self.existing_entry
            is_already_posted = bool(self.existing_entry.get("is_locked") or (entry_data and entry_data.get("entry_no")))
            if entry_data and isinstance(entry_data, dict):
                for line in entry_data.get("lines", []):
                    acc_code = line.get("account_code")
                    if acc_code:
                        existing_lines[acc_code] = {
                            "debit": float(line.get("debit", 0.0)),
                            "credit": float(line.get("credit", 0.0))
                        }

        # Filter akun neraca (Aset, Kewajiban, Ekuitas)
        filtered_accounts = [
            a for a in self.accounts_list
            if a.get("account_type") in ("ASET", "KEWAJIBAN", "EKUITAS")
        ]

        if hasattr(self, "lbl_count"):
            self.lbl_count.configure(text=f"{len(filtered_accounts)} Akun Neraca")

        categories_map = [
            ("Aset Lancar (Kas, Bank, Piutang, Persediaan)", lambda a: a.get("account_type") == "ASET" and not str(a.get("code", "")).startswith("15")),
            ("Aset Tetap (Peralatan, Kendaraan, Gedung, Akumulasi)", lambda a: a.get("account_type") == "ASET" and str(a.get("code", "")).startswith("15")),
            ("Kewajiban & Utang Usaha (Utang Supplier, Gaji, Operasional)", lambda a: a.get("account_type") == "KEWAJIBAN"),
            ("Ekuitas & Modal Usaha (Modal Pemilik, Modal Tambahan, Laba Ditahan)", lambda a: a.get("account_type") == "EKUITAS"),
        ]

        item_seq = 0
        for cat_title, cat_filter in categories_map:
            cat_accs = [a for a in filtered_accounts if cat_filter(a)]
            if not cat_accs:
                continue

            # Header Grouping Visual (Aksen grup akun dengan border pemisah jelas)
            grp_hdr = tk.Frame(self.scroll_frame, bg=BG_MAIN, padx=SP_8, pady=SP_4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
            grp_hdr.pack(fill="x", padx=SP_4, pady=(SP_4, 2))

            tk.Label(
                grp_hdr, text=cat_title, anchor="w",
                font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MAIN
            ).pack(side="left")

            for acc in cat_accs:
                item_seq += 1
                code = str(acc.get("code", ""))
                name = str(acc.get("name", ""))
                normal_bal = str(acc.get("normal_balance", "DEBIT")).upper()
                is_debit_default = (normal_bal == "DEBIT")

                # Zebra Striping antar baris: selang-seling BG_ROW_ODD (#ffffff) dan BG_ROW_EVEN (#f8fafc)
                row_bg = BG_ROW_EVEN if (item_seq % 2 == 0) else BG_ROW_ODD
                row_frame = tk.Frame(self.scroll_frame, bg=row_bg, padx=SP_4, pady=0, relief="flat")
                row_frame.pack(fill="x", padx=SP_4, pady=0)

                # 1. No. Urut
                tk.Label(
                    row_frame, text=str(item_seq), width=6, anchor="center",
                    font=FONT_MICRO, fg=TEXT_MUTED, bg=row_bg
                ).pack(side="left", padx=0)

                # 2. Kode Akun
                tk.Label(
                    row_frame, text=code, width=12, anchor="center",
                    font=FONT_LABEL, fg=COLOR_BLUE, bg=row_bg
                ).pack(side="left", padx=0)

                # 3. Nama Akun
                tk.Label(
                    row_frame, text=name, width=44, anchor="w",
                    font=FONT_MICRO, fg=TEXT_PRIMARY, bg=row_bg
                ).pack(side="left", padx=0)

                # 4. Badge Posisi Default (DEBIT / KREDIT)
                badge_text = "Debit" if is_debit_default else "Kredit"
                badge_fg = COLOR_GREEN if is_debit_default else COLOR_PRIMARY
                tk.Label(
                    row_frame, text=badge_text, width=15, anchor="center",
                    font=FONT_LABEL, fg=badge_fg, bg=row_bg
                ).pack(side="left", padx=0)

                init_deb = existing_lines.get(code, {}).get("debit", 0.0)
                init_cred = existing_lines.get(code, {}).get("credit", 0.0)

                deb_val_str = f"{init_deb:,.2f}" if init_deb > 0 else ("0.00" if is_already_posted else "")
                cred_val_str = f"{init_cred:,.2f}" if init_cred > 0 else ("0.00" if is_already_posted else "")

                deb_var = tk.StringVar(value=deb_val_str)
                cred_var = tk.StringVar(value=cred_val_str)

                # 5. Input Debit (Rp) - Selaras kotak input rapi
                ent_deb = ds_search_entry(
                    row_frame, placeholder="", textvariable=deb_var, width=20,
                    justify="right", font=FONT_BODY,
                    state="disabled" if is_already_posted else "normal"
                )
                ent_deb.pack(side="left", padx=(SP_4, SP_8), pady=0)

                # 6. Input Kredit (Rp) - Selaras kotak input rapi
                ent_cred = ds_search_entry(
                    row_frame, placeholder="", textvariable=cred_var, width=20,
                    justify="right", font=FONT_BODY,
                    state="disabled" if is_already_posted else "normal"
                )
                ent_cred.pack(side="left", padx=(0, SP_4), pady=0)

                def _make_trace(c_code, is_deb_side):
                    def _handler(*args):
                        if not is_already_posted:
                            item = self.entries_map.get(c_code)
                            if item:
                                if is_deb_side:
                                    v = self._parse_val(item["debit_var"].get())
                                    if v > 0 and self._parse_val(item["credit_var"].get()) > 0:
                                        item["credit_var"].set("")
                                else:
                                    v = self._parse_val(item["credit_var"].get())
                                    if v > 0 and self._parse_val(item["debit_var"].get()) > 0:
                                        item["debit_var"].set("")
                        self._recalculate()
                    return _handler

                deb_var.trace_add("write", _make_trace(code, True))
                cred_var.trace_add("write", _make_trace(code, False))

                self.entries_map[code] = {
                    "account": acc,
                    "debit_var": deb_var,
                    "credit_var": cred_var,
                    "ent_deb": ent_deb,
                    "ent_cred": ent_cred,
                    "normal_balance": normal_bal
                }

        # Update Banner & Status Kunci
        if is_already_posted:
            entry_no = (entry_data or {}).get("entry_no") or "TERPOSTING"
            self.lbl_banner.configure(
                text=f"Saldo Awal Terkunci Permanen: Saldo awal toko ini telah ditetapkan (No. Jurnal: {entry_no}) saat pembukaan toko. Data ditampilkan dalam mode baca (read-only) untuk integritas audit.",
                fg=COLOR_GREEN
            )
            self.btn_save.configure(state="disabled", text="Sudah Ditetapkan (Terkunci)")
            if hasattr(self, "btn_save_top"):
                self.btn_save_top.configure(state="disabled", text="Terkunci")
        else:
            self.lbl_banner.configure(
                text="Inisialisasi Pembukaan Toko: Formulir ini hanya dijalankan SATU KALI saat pertama kali toko dibuka. Pastikan total Debit dan Kredit seimbang sebelum menyimpan.",
                fg=COLOR_BLUE
            )
            self.btn_save.configure(state="normal", text="Simpan & Kunci Saldo Awal")
            if hasattr(self, "btn_save_top"):
                self.btn_save_top.configure(state="normal", text="Simpan & Kunci Saldo Awal")

        self._recalculate()

    def _parse_val(self, text: str) -> float:
        if not text:
            return 0.0
        try:
            val = parse_rupiah_input(text)
            return max(0.0, val)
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

        is_locked = bool(self.existing_entry and (self.existing_entry.get("is_locked") or self.existing_entry.get("entry_no")))

        if is_locked:
            self.lbl_diff.configure(text="Selisih: Rp 0", fg=COLOR_GREEN)
            self.lbl_balance_badge.configure(
                text="Terposting (Terkunci Permanen)",
                fg=COLOR_BLUE, bg=BG_SURFACE
            )
        elif tot_deb == 0 and tot_cred == 0:
            self.lbl_diff.configure(text="Selisih: Rp 0", fg=TEXT_MUTED)
            self.lbl_balance_badge.configure(
                text="Belum Ada Nominal Diisi",
                fg=TEXT_MUTED, bg=BG_SURFACE
            )
        elif diff <= 0.01:
            self.lbl_diff.configure(text="Selisih: Rp 0", fg=COLOR_GREEN)
            self.lbl_balance_badge.configure(
                text="Balance / Seimbang (Siap Disimpan)",
                fg=COLOR_GREEN, bg=BG_SURFACE
            )
        else:
            self.lbl_diff.configure(text=f"Selisih: {format_rupiah(diff)}", fg=COLOR_PRIMARY)
            self.lbl_balance_badge.configure(
                text=f"Selisih: {format_rupiah(diff)} (Belum Seimbang)",
                fg=COLOR_PRIMARY, bg=BG_SURFACE
            )

    def _on_save(self):
        from decimal import Decimal
        tot_deb = Decimal("0.00")
        tot_cred = Decimal("0.00")
        lines = []

        for code, item in self.entries_map.items():
            raw_deb = item["debit_var"].get().strip()
            raw_cred = item["credit_var"].get().strip()
            try:
                deb = Decimal(str(parse_rupiah_input(raw_deb))) if raw_deb else Decimal("0.00")
                cred = Decimal(str(parse_rupiah_input(raw_cred))) if raw_cred else Decimal("0.00")
            except ValueError as exc:
                messagebox.showerror("Validasi Nominal", f"Format nominal pada akun {code} tidak valid:\n{exc}", parent=self)
                return

            if deb < 0 or cred < 0:
                messagebox.showerror("Validasi Nominal", f"Nominal saldo awal akun {code} tidak boleh bernilai negatif!", parent=self)
                return

            if deb > 0 and cred > 0:
                messagebox.showerror("Validasi", f"Akun {code} tidak boleh memiliki nilai Debit dan Kredit sekaligus!", parent=self)
                return

            if deb > 0 or cred > 0:
                tot_deb += deb
                tot_cred += cred
                lines.append({
                    "account_code": code,
                    "debit": float(deb),
                    "credit": float(cred),
                    "description": "Saldo Awal Pembukaan Toko"
                })

        if not lines:
            messagebox.showwarning("Perhatian", "Belum ada nominal saldo awal yang dimasukkan!", parent=self)
            return

        diff = abs(tot_deb - tot_cred)
        if diff > Decimal("0.01"):
            messagebox.showerror(
                "Tidak Seimbang",
                f"Total Debit ({format_rupiah(tot_deb)}) tidak sama dengan Total Kredit ({format_rupiah(tot_cred)})!\nSelisih: {format_rupiah(diff)}\n\nSaldo awal wajib seimbang (balance) sebelum disimpan.",
                parent=self
            )
            return

        conf = messagebox.askyesno(
            "Konfirmasi Saldo Awal",
            "PERINGATAN INISIALISASI TOKO:\n"
            "Penetapan Saldo Awal & Modal Usaha hanya dapat dijalankan SATU KALI saat pembukaan toko.\n"
            "Setelah disimpan, data akan dikunci secara permanen dan tidak dapat diubah lagi.\n\n"
            f"• Total Debit  : {format_rupiah(tot_deb)}\n"
            f"• Total Kredit : {format_rupiah(tot_cred)}\n"
            f"• Status       : SEIMBANG (BALANCE)\n\n"
            "Apakah Anda yakin data saldo awal sudah benar dan ingin mempostingnya?",
            parent=self
        )
        if not conf:
            return

        store_id = self._get_selected_store_id()
        year = int(self.sp_year.get() or today_wib().year)

        payload = {
            "store_id": store_id,
            "year": year,
            "lines": lines
        }

        self.btn_save.configure(state="disabled", text="Memposting...")
        if hasattr(self, "btn_save_top"):
            self.btn_save_top.configure(state="disabled", text="Memposting...")

        def _do_post():
            return api_client.post_opening_balance(payload)

        def _on_done(res):
            if not self.winfo_exists():
                return
            messagebox.showinfo(
                "Berhasil",
                "Saldo awal pembukaan toko berhasil diposting dan dikunci secara permanen di Buku Besar!",
                parent=self
            )
            cb = getattr(self, "on_saved_callback", None)
            if hasattr(self, "close_modal"):
                self.close_modal()
                if cb:
                    cb()
            else:
                if cb:
                    cb()
                self._fetch_opening_data()

        def _on_error(err):
            if not self.winfo_exists():
                return
            self._set_save_buttons_state("normal", "Simpan & Kunci Saldo Awal")
            messagebox.showerror("Gagal", f"Gagal memposting saldo awal:\n{err}", parent=self)

        run_in_background(_do_post, on_done=_on_done, on_error=_on_error, root=self)


class AccountingOpeningBalanceView(OpeningBalanceLogicMixin, tk.Frame):
    """
    Tampilan Layar Utama Saldo Awal & Modal Usaha (Embedded Canvas View).
    Terbuka langsung di dalam Kanvas Utama MainWindow (100% full-width tanpa terpotong).
    Desain disinkronkan penuh dengan Master Products:
    - 2-row toolbar header card
    - Table card dengan Table Header Slate-200 (#e2e8f0)
    - Zebra striping baris (BG_ROW_ODD #ffffff & BG_ROW_EVEN #f8fafc)
    """

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window
        self.on_saved_callback = None
        self._init_balance_state()
        self._build_ui()
        self._load_stores_and_init()

    def load_data(self):
        """Loader standar yang dipanggil saat beralih ke tab ini."""
        if not self._stores_loaded:
            return
        self._fetch_opening_data()

    def _build_ui(self):
        # 1. Page Container Luar dengan Padding Standar Halaman
        container = build_page_container(self)

        # 2. Unified Control Toolbar Card (2-Row Compact Toolbar persis Master Products)
        unified_card, u_inner = build_toolbar(container)

        # Row 1: Judul Modul & Tombol Aksi
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        tk.Label(
            r1, text="SALDO AWAL BUKU BESAR & MODAL PEMILIK",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(0, 8))

        self.btn_save_top = create_btn_save(
            r1, text="Simpan & Kunci Saldo Awal",
            command=self._on_save, size="sm"
        )
        self.btn_save_top.pack(side="right")

        btn_refresh = create_btn_secondary(r1, text="Segarkan", command=self.load_data, size="sm")
        btn_refresh.pack(side="right", padx=(0, SP_4))

        # Row 2: Kontrol Filter Toko, Tahun, & Summary Counter di Kanan
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Toko / Cabang:").pack(side="left", padx=(2, SP_4))
        self.cb_store = ds_filter_combobox(
            r2, width=24,
            command=lambda _: self._fetch_opening_data()
        )
        self.cb_store.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Tahun Pembukaan:").pack(side="left", padx=(SP_4, SP_4))
        current_year = today_wib().year
        self.sp_year = ds_filter_combobox(
            r2, values=[str(y) for y in range(current_year - 5, current_year + 5)],
            width=8, command=lambda _: self._fetch_opening_data()
        )
        self.sp_year.set(str(current_year))
        self.sp_year.pack(side="left", padx=(0, SP_8))

        self.btn_load = ds_filter_button(r2, text="↺ Periksa Saldo Awal", style="secondary", command=self._fetch_opening_data)
        self.btn_load.pack(side="left")

        self.lbl_count = tk.Label(
            r2, text="0 Akun Neraca", font=FONT_LABEL, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        )
        self.lbl_count.pack(side="right", padx=0)

        # 3 & 4. Status Banner, Summary Box, Header Bar, Scrollable Table Container
        table_card = build_card(container, expand=True, pady=(0, SP_8))
        self._build_common_opening_ui(
            banner_parent=container,
            grid_parent=table_card,
            banner_padx=0,
            grid_padx=SP_8,
            inner_padx=SP_12,
            scroll_pady=(2, SP_4),
            use_ctk_summary=True,
        )
        # Re-pack banner above table_card properly
        self.banner_frame.pack_forget()
        self.banner_frame.pack(fill="x", pady=(0, SP_4), before=table_card)

        # 4d. Bottom Action Bar di Bawah Tabel
        bottom_bar = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        bottom_bar.pack(fill="x", side="bottom", padx=SP_8, pady=(0, SP_4))

        self.btn_save = create_btn_save(
            bottom_bar, text="Simpan & Kunci Saldo Awal",
            command=self._on_save, size="sm"
        )
        self.btn_save.pack(side="right")


class AccountingOpeningBalanceModal(StandardModal, OpeningBalanceLogicMixin):
    """
    Dialog modal standar untuk input dan verifikasi Saldo Awal Pembukaan Toko.
    Dilengkapi auto-maximize (state zoomed) & resizable agar muat penuh di segala resolusi layar.
    Gaya header, border, dan zebra striping sinkron 100% dengan view utama.
    """

    def __init__(self, parent, on_saved_callback=None):
        self.on_saved_callback = on_saved_callback
        self._init_balance_state()

        super().__init__(
            parent,
            title="Inisialisasi Saldo Awal & Modal Usaha",
            subtitle="Penetapan saldo awal akun buku besar & modal pemilik saat pembukaan toko. Hanya dijalankan sekali.",
            icon_symbol="",
            width=1100,
            height=760,
            min_width=860,
            min_height=560,
            resizable=True,
            scrollable=False
        )

        # Auto-maximize saat dibuka standalone agar tidak terpotong
        self.resizable(True, True)
        try:
            self.state("zoomed")
        except Exception:
            try:
                self.attributes("-zoomed", True)
            except Exception:
                pass

        self._build_content()
        self._load_stores_and_init()

    def _build_content(self):
        f_card = self.card

        # 1. Control Toolbar Card
        ctrl_frame = tk.Frame(f_card, bg=BG_SURFACE, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
        ctrl_frame.pack(fill="x", padx=SP_12, pady=(SP_8, SP_4))

        tb = tk.Frame(ctrl_frame, bg=BG_SURFACE, padx=SP_8, pady=SP_4)
        tb.pack(fill="x")

        tk.Label(tb, text="Toko / Cabang:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE).pack(side="left", padx=(0, SP_4))
        self.cb_store = ttk.Combobox(tb, values=["Memuat toko..."], width=26, state="readonly", font=FONT_MICRO)
        self.cb_store.bind("<<ComboboxSelected>>", lambda _e: self._fetch_opening_data())
        self.cb_store.pack(side="left", padx=(0, SP_8), ipady=2)

        tk.Label(tb, text="Tahun Pembukaan:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE).pack(side="left", padx=(0, SP_4))
        current_year = today_wib().year
        self.sp_year = ttk.Combobox(tb, values=[str(y) for y in range(current_year - 5, current_year + 5)], width=8, state="readonly", font=FONT_MICRO)
        self.sp_year.set(str(current_year))
        self.sp_year.bind("<<ComboboxSelected>>", lambda _e: self._fetch_opening_data())
        self.sp_year.pack(side="left", padx=(0, SP_8), ipady=2)

        self.btn_load = create_btn_secondary(tb, text="↺ Periksa Saldo Awal", command=self._fetch_opening_data, size="sm")
        self.btn_load.pack(side="left")

        # 2-5. Status Banner, Summary Card, Table Header, Scrollable Container
        self._build_common_opening_ui(
            banner_parent=f_card,
            grid_parent=f_card,
            banner_padx=SP_12,
            grid_padx=SP_12,
            inner_padx=SP_8,
            scroll_pady=(0, SP_4),
            use_ctk_summary=False,
        )

        # 6. Tombol Simpan di Bottom Bar Standar (StandardModal)
        self.btn_save = create_btn_save(
            self.bottom_bar, text="Simpan & Kunci Saldo Awal",
            command=self._on_save, size="sm"
        )
        self.btn_save.pack(side="right", padx=(scale_dpi(6), 0))
