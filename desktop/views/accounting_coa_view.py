"""
⚡ MANAJEMEN BAGAN AKUN STANDAR (CHART OF ACCOUNTS / COA VIEW)
=============================================================================
Menyediakan pengelolaan master akun akuntansi toko:
- Filter tipe akun & status
- Pencarian cepat terintegrasi
- Tambah & Edit akun non-sistem
- Guard akun sistem bawaan (tidak dapat dihapus sembarangan)
- Desain visual konsisten dengan tema desain TOKOKU POS
=============================================================================
"""

import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_HEADER, BG_MODAL_CANVAS,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK, TEXT_WHITE,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_RED, COLOR_YELLOW, COLOR_PRIMARY, COLOR_CYAN,
    BG_SUCCESS, BG_ERROR,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window, set_window_icon, setup_treeview_zebra_striping, get_zebra_tag, scale_dpi,
    attach_focus_lifecycle
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20
from desktop.api_client import api_client, run_in_background
from desktop.logger import get_logger
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_cancel
)
from desktop.views.pagination_helper import TablePaginator

logger = get_logger("tokoku.gui.accounting_coa")


class AccountFormModal(tk.Toplevel):
    """Modal Formulir Tambah / Ubah Akun CoA."""

    def __init__(self, parent, account_data=None, on_saved=None):
        super().__init__(parent)
        self.parent = parent
        self.account_data = account_data
        self.on_saved = on_saved
        self.is_edit = account_data is not None

        title = "Ubah Akun CoA" if self.is_edit else "Tambah Akun Baru"
        self.title(title)
        w = scale_dpi(540)
        h = scale_dpi(600)
        center_window(self, w, h, parent)
        self.resizable(False, False)
        self.configure(bg=BG_MAIN)
        self.transient(parent)
        self.grab_set()
        set_window_icon(self)

        self._build_ui()
        if self.is_edit:
            self._fill_form()

    def _build_ui(self):
        # 1. Header Card
        header_card = ctk.CTkFrame(self, fg_color=BG_SURFACE, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        header_card.pack(fill="x", padx=SP_16, pady=(SP_12, SP_8))

        head_row = tk.Frame(header_card, bg=BG_SURFACE, padx=SP_16, pady=SP_10)
        head_row.pack(fill="x")

        title_text = f"EDIT AKUN: {self.account_data.get('code', '')}" if self.is_edit else "TAMBAH AKUN COA BARU"
        tk.Label(
            head_row,
            text=title_text,
            font=(FONT_NAME, 11, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            head_row,
            text="Pastikan kode akun dan saldo normal sesuai kaidah klasifikasi akuntansi.",
            font=(FONT_NAME, 9),
            fg=TEXT_MUTED,
            bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        # 2. Body Form Card
        body = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        body.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_10))

        f_inner = tk.Frame(body, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        f_inner.pack(fill="both", expand=True)

        # 1. Kode Akun
        tk.Label(f_inner, text="Kode Akun:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_code = ctk.CTkEntry(
            f_inner, placeholder_text="Misal: 1104, 6106", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_code.pack(fill="x", pady=(0, SP_8))
        attach_focus_lifecycle(self.ent_code)

        # 2. Nama Akun
        tk.Label(f_inner, text="Nama Akun:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_name = ctk.CTkEntry(
            f_inner, placeholder_text="Misal: Kas Kecil Cabang 2", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_name.pack(fill="x", pady=(0, SP_8))
        attach_focus_lifecycle(self.ent_name)

        # 3. Tipe Akun
        tk.Label(f_inner, text="Tipe Akun:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.cb_type = ttk.Combobox(
            f_inner, values=["ASET", "KEWAJIBAN", "EKUITAS", "PENDAPATAN", "BEBAN"],
            state="readonly", font=(FONT_NAME, 9)
        )
        self.cb_type.set("ASET")
        self.cb_type.pack(fill="x", pady=(0, SP_8), ipady=2)
        self.cb_type.bind("<<ComboboxSelected>>", self._on_type_changed)

        # 4. Saldo Normal
        tk.Label(f_inner, text="Saldo Normal:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.cb_normal = ttk.Combobox(
            f_inner, values=["DEBIT", "KREDIT"],
            state="readonly", font=(FONT_NAME, 9)
        )
        self.cb_normal.set("DEBIT")
        self.cb_normal.pack(fill="x", pady=(0, SP_8), ipady=2)

        # 5. Golongan Laporan (Sub-kategori)
        tk.Label(f_inner, text="Golongan Laporan (Kelompok):", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(anchor="w", pady=(0, 2))
        self.ent_group = ctk.CTkEntry(
            f_inner, placeholder_text="Misal: Aset Lancar, Beban Operasional", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, border_color=BORDER_DEFAULT, corner_radius=6, height=28
        )
        self.ent_group.pack(fill="x", pady=(0, SP_10))
        attach_focus_lifecycle(self.ent_group)

        # 6. Checkboxes: is_cash & is_active
        chk_frame = tk.Frame(f_inner, bg=BG_SURFACE_CARD)
        chk_frame.pack(fill="x", pady=(0, SP_8))

        self.chk_cash_var = tk.BooleanVar(value=False)
        self.chk_cash = ctk.CTkCheckBox(
            chk_frame, text="Akun Kas & Setara Kas (Masuk Arus Kas)",
            variable=self.chk_cash_var, font=ctk.CTkFont(family=FONT_NAME, size=11),
            text_color=TEXT_PRIMARY
        )
        self.chk_cash.pack(anchor="w", pady=(0, SP_4))

        self.chk_active_var = tk.BooleanVar(value=True)
        self.chk_active = ctk.CTkCheckBox(
            chk_frame, text="Status Aktif (Dapat Dijurnal)",
            variable=self.chk_active_var, font=ctk.CTkFont(family=FONT_NAME, size=11),
            text_color=TEXT_PRIMARY
        )
        self.chk_active.pack(anchor="w")

        # 3. Action Buttons
        btn_box = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_8)
        btn_box.pack(fill="x", side="bottom")

        self.btn_save = create_btn_save(btn_box, text="Simpan Akun", command=self._on_save, size="sm")
        self.btn_save.pack(side="right", padx=(SP_8, 0))

        create_btn_cancel(btn_box, text="Batal", command=self.destroy, size="sm").pack(side="right")

    def _on_type_changed(self, event=None):
        choice = self.cb_type.get()
        if choice in ("ASET", "BEBAN"):
            self.cb_normal.set("DEBIT")
        else:
            self.cb_normal.set("KREDIT")

    def _fill_form(self):
        acc = self.account_data
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, acc.get("code", ""))
        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, acc.get("name", ""))
        self.cb_type.set(acc.get("account_type", "ASET"))
        self.cb_normal.set(acc.get("normal_balance", "DEBIT"))
        self.ent_group.delete(0, "end")
        self.ent_group.insert(0, acc.get("report_group", "") or "")
        self.chk_cash_var.set(bool(acc.get("is_cash", False)))
        self.chk_active_var.set(bool(acc.get("is_active", True)))

        if acc.get("is_system", False):
            self.ent_code.configure(state="disabled")
            self.cb_type.configure(state="disabled")
            self.cb_normal.configure(state="disabled")

    def _on_save(self):
        code = self.ent_code.get().strip()
        name = self.ent_name.get().strip()
        acc_type = self.cb_type.get().strip()
        normal_bal = self.cb_normal.get().strip()
        group = self.ent_group.get().strip()

        if not code or not name:
            messagebox.showwarning("Perhatian", "Kode akun dan nama akun tidak boleh kosong!", parent=self)
            return

        payload = {
            "code": code,
            "name": name,
            "account_type": acc_type,
            "normal_balance": normal_bal,
            "report_group": group or None,
            "is_cash": self.chk_cash_var.get(),
            "is_active": self.chk_active_var.get()
        }

        self.btn_save.configure(state="disabled", text="Menyimpan...")

        def _do_save():
            if self.is_edit:
                acc_id = self.account_data["id"]
                return api_client.update_account(acc_id, payload)
            else:
                return api_client.create_account(payload)

        def _on_done(res):
            messagebox.showinfo("Berhasil", f"Akun {code} - {name} berhasil disimpan!", parent=self)
            if self.on_saved:
                self.on_saved()
            self.destroy()

        def _on_error(err):
            self.btn_save.configure(state="normal", text="Simpan Akun")
            messagebox.showerror("Gagal Simpan", f"Gagal menyimpan akun:\n{err}", parent=self)

        run_in_background(_do_save, on_done=_on_done, on_error=_on_error, root=self)


class AccountingCoAView(tk.Frame):
    """Tampilan Layar Utama Bagan Akun (Chart of Accounts)."""

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.raw_accounts = []
        self.filtered_accounts = []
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
            text="BAGAN AKUN STANDAR (CHART OF ACCOUNTS / COA)",
            font=(FONT_NAME, 12, "bold"),
            fg=COLOR_CYAN,
            bg=BG_SURFACE
        ).pack(anchor="w")

        tk.Label(
            title_box,
            text="Daftar akun buku besar untuk pembukuan double-entry, jurnal transaksi otomatis, dan penyusunan laporan keuangan.",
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

        # 2. KPI Summary Cards
        kpi_container = tk.Frame(self, bg=BG_MAIN)
        kpi_container.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        self.kpi_total = self._create_kpi_card(kpi_container, "Total Akun", "0 Akun", COLOR_BLUE)
        self.kpi_cash = self._create_kpi_card(kpi_container, "Akun Kas & Bank", "0 Akun", COLOR_GREEN)
        self.kpi_bs = self._create_kpi_card(kpi_container, "Akun Neraca (A/L/E)", "0 Akun", COLOR_CYAN)
        self.kpi_pnl = self._create_kpi_card(kpi_container, "Akun Nominal (P/B)", "0 Akun", COLOR_PRIMARY)

        # 3. Filter & Toolbar Card
        filter_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        filter_card.pack(fill="x", padx=SP_16, pady=(0, SP_8))

        tb = tk.Frame(filter_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        tb.pack(fill="x")

        # Row: Filter & Action
        tk.Label(tb, text="Tipe:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cb_filter_type = ttk.Combobox(
            tb, values=["Semua Tipe", "ASET", "KEWAJIBAN", "EKUITAS", "PENDAPATAN", "BEBAN"],
            state="readonly", width=14
        )
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_type.pack(side="left", padx=(0, SP_10), ipady=2)
        self.cb_filter_type.bind("<<ComboboxSelected>>", lambda _: self._apply_filters(reset_page=True))

        tk.Label(tb, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cb_filter_status = ttk.Combobox(
            tb, values=["Semua Status", "Aktif", "Nonaktif"],
            state="readonly", width=13
        )
        self.cb_filter_status.set("Semua Status")
        self.cb_filter_status.pack(side="left", padx=(0, SP_10), ipady=2)
        self.cb_filter_status.bind("<<ComboboxSelected>>", lambda _: self._apply_filters(reset_page=True))

        tk.Label(tb, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.ent_search = ctk.CTkEntry(
            tb, placeholder_text="Kode / Nama Akun...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, border_width=1, corner_radius=4, height=28, width=170
        )
        self.ent_search.pack(side="left", padx=(0, SP_8))
        self.ent_search.bind("<KeyRelease>", lambda _: self._apply_filters(reset_page=True))
        attach_focus_lifecycle(self.ent_search)

        create_btn_secondary(tb, text="↺ Reset", command=self._reset_filters, size="sm").pack(side="left", padx=(0, SP_10))

        # Action Buttons (Kanan)
        create_btn_secondary(tb, text="✏️ Edit Akun", command=self._on_edit, size="sm").pack(side="right", padx=(SP_4, 0))
        create_btn_success(tb, text="+ Tambah Akun", command=self._on_add, size="sm").pack(side="right")

        # 4. Table Card (Treeview)
        table_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_12))

        # Paginator dipack pertama di bawah table card
        self.paginator = TablePaginator(
            table_card,
            on_page_changed_callback=self._render_page,
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_10, pady=(SP_0, SP_6))

        tree_box = tk.Frame(table_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_10, pady=(SP_8, SP_2))

        columns = (
            "code", "name", "account_type", "normal_balance",
            "report_group", "is_cash", "is_system", "status"
        )
        self.tree = ttk.Treeview(tree_box, columns=columns, show="headings", selectmode="browse", height=12)

        self.tree.heading("code", text="Kode")
        self.tree.heading("name", text="Nama Akun")
        self.tree.heading("account_type", text="Tipe Akun")
        self.tree.heading("normal_balance", text="Saldo Normal")
        self.tree.heading("report_group", text="Golongan Laporan")
        self.tree.heading("is_cash", text="Akun Kas?")
        self.tree.heading("is_system", text="Akun Sistem?")
        self.tree.heading("status", text="Status")

        self.tree.column("code", width=scale_dpi(80), anchor="center")
        self.tree.column("name", width=scale_dpi(260), anchor="w")
        self.tree.column("account_type", width=scale_dpi(110), anchor="center")
        self.tree.column("normal_balance", width=scale_dpi(90), anchor="center")
        self.tree.column("report_group", width=scale_dpi(160), anchor="w")
        self.tree.column("is_cash", width=scale_dpi(90), anchor="center")
        self.tree.column("is_system", width=scale_dpi(90), anchor="center")
        self.tree.column("status", width=scale_dpi(90), anchor="center")

        setup_treeview_zebra_striping(self.tree)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda _: self._on_edit())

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
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_status.set("Semua Status")
        self.ent_search.delete(0, "end")
        self._apply_filters(reset_page=True)

    def load_data(self):
        """Memuat ulang data CoA dari backend API."""
        def _fetch():
            return api_client.get_coa() or []

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.raw_accounts = res or []
            self._update_kpi(self.raw_accounts)
            self._apply_filters(reset_page=True)

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal memuat Bagan Akun:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _update_kpi(self, accounts):
        tot = len(accounts)
        tot_cash = sum(1 for a in accounts if a.get("is_cash"))
        tot_bs = sum(1 for a in accounts if a.get("account_type") in ("ASET", "KEWAJIBAN", "EKUITAS"))
        tot_pnl = sum(1 for a in accounts if a.get("account_type") in ("PENDAPATAN", "BEBAN"))

        self.kpi_total.configure(text=f"{tot} Akun")
        self.kpi_cash.configure(text=f"{tot_cash} Akun")
        self.kpi_bs.configure(text=f"{tot_bs} Akun")
        self.kpi_pnl.configure(text=f"{tot_pnl} Akun")

    def _apply_filters(self, reset_page=False):
        sel_type = self.cb_filter_type.get()
        sel_status = self.cb_filter_status.get()
        search_q = self.ent_search.get().strip().lower()

        filtered = []
        for a in self.raw_accounts:
            if sel_type != "Semua Tipe" and a.get("account_type") != sel_type:
                continue
            if sel_status == "Aktif" and not a.get("is_active"):
                continue
            if sel_status == "Nonaktif" and a.get("is_active"):
                continue
            if search_q:
                code_match = search_q in str(a.get("code", "")).lower()
                name_match = search_q in str(a.get("name", "")).lower()
                if not (code_match or name_match):
                    continue
            filtered.append(a)

        # Urutkan berdasarkan kode akun
        filtered.sort(key=lambda x: str(x.get("code", "")))
        self.filtered_accounts = filtered

        if reset_page:
            self.paginator.current_page = 1
        self._render_page()

    def _render_page(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        slice_items, start_idx = self.paginator.get_slice(self.filtered_accounts)

        for idx, a in enumerate(slice_items):
            if not isinstance(a, dict):
                continue
            tag = get_zebra_tag(idx)
            is_cash_str = "Ya" if a.get("is_cash") else "-"
            is_sys_str = "Sistem" if a.get("is_system") else "Kustom"
            status_str = "Aktif" if a.get("is_active") else "Nonaktif"

            self.tree.insert(
                "", "end", iid=str(a.get("id")),
                values=(
                    a.get("code"),
                    a.get("name"),
                    a.get("account_type"),
                    a.get("normal_balance"),
                    a.get("report_group") or "-",
                    is_cash_str,
                    is_sys_str,
                    status_str
                ),
                tags=(tag,)
            )

    def _get_selected_account(self):
        sel = self.tree.selection()
        if not sel:
            return None
        acc_id = int(sel[0])
        for a in self.raw_accounts:
            if a.get("id") == acc_id:
                return a
        return None

    def _on_add(self):
        dlg = AccountFormModal(self, account_data=None, on_saved=self.load_data)
        dlg.grab_set()

    def _on_edit(self):
        acc = self._get_selected_account()
        if not acc:
            messagebox.showwarning("Pilih Akun", "Pilih akun yang ingin diubah terlebih dahulu!", parent=self)
            return
        dlg = AccountFormModal(self, account_data=acc, on_saved=self.load_data)
        dlg.grab_set()


__all__ = ["AccountingCoAView", "AccountFormModal"]
