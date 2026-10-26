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
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, BG_INPUT_FIELD,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT,
    COLOR_BLUE, COLOR_GREEN, COLOR_PRIMARY, COLOR_CYAN,
    FONT_NAME,
    center_window, set_window_icon, setup_treeview_zebra_striping, get_zebra_tag, scale_dpi,
    attach_focus_lifecycle
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    create_btn_success, create_btn_secondary, create_btn_save, create_btn_cancel
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.view_mixins import KPICardMixin
from desktop.views.modal_helper import setup_modal_window


class AccountFormModal(tk.Toplevel):
    """Modal Formulir Tambah / Ubah Akun CoA."""

    def __init__(self, parent, account_data=None, on_saved=None):
        super().__init__(parent)
        self.parent = parent
        self.account_data = account_data
        self.on_saved = on_saved
        self.is_edit = account_data is not None

        setup_modal_window(
            self, parent, width=540, height=600,
            title="Ubah Akun CoA" if self.is_edit else "Tambah Akun Baru",
            resizable=False
        )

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
        tk.Label(head_row, text=title_text, font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")
        tk.Label(
            head_row, text="Pastikan kode akun dan saldo normal sesuai kaidah klasifikasi akuntansi.",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE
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
        self.cb_normal = ttk.Combobox(f_inner, values=["DEBIT", "KREDIT"], state="readonly", font=(FONT_NAME, 9))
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
            variable=self.chk_cash_var, font=ctk.CTkFont(family=FONT_NAME, size=11), text_color=TEXT_PRIMARY
        )
        self.chk_cash.pack(anchor="w", pady=(0, SP_4))

        self.chk_active_var = tk.BooleanVar(value=True)
        self.chk_active = ctk.CTkCheckBox(
            chk_frame, text="Status Aktif (Dapat Dijurnal)",
            variable=self.chk_active_var, font=ctk.CTkFont(family=FONT_NAME, size=11), text_color=TEXT_PRIMARY
        )
        self.chk_active.pack(anchor="w")

        # 3. Action Buttons
        btn_box = tk.Frame(self, bg=BG_MAIN, padx=SP_16, pady=SP_8)
        btn_box.pack(fill="x", side="bottom")

        self.btn_save = create_btn_save(btn_box, text="Simpan Akun", command=self._on_save, size="sm")
        self.btn_save.pack(side="right", padx=(SP_8, 0))
        create_btn_cancel(btn_box, text="Batal", command=self.destroy, size="sm").pack(side="right")

    def _on_type_changed(self, event=None):
        self.cb_normal.set("DEBIT" if self.cb_type.get() in ("ASET", "BEBAN") else "KREDIT")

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

        if self.is_edit:
            self.ent_code.configure(state="disabled")
            self.cb_type.configure(state="disabled")
            self.cb_normal.configure(state="disabled")
            if acc.get("is_system", False):
                self.chk_active.configure(state="disabled")
                self.chk_cash.configure(state="disabled")

    def _on_save(self):
        code = self.ent_code.get().strip()
        name = self.ent_name.get().strip()
        acc_type = self.cb_type.get().strip()
        normal_bal = self.cb_normal.get().strip()
        group = self.ent_group.get().strip()

        if not code or not name or not group:
            messagebox.showwarning("Perhatian", "Kode akun, nama akun, dan golongan laporan tidak boleh kosong!", parent=self)
            return

        payload = {
            "code": code,
            "name": name,
            "account_type": acc_type,
            "normal_balance": normal_bal,
            "report_group": group,
            "is_cash": self.chk_cash_var.get(),
            "is_active": self.chk_active_var.get()
        }

        self.btn_save.configure(state="disabled", text="Menyimpan...")

        def _do_save():
            if self.is_edit:
                return api_client.update_account(self.account_data["id"], payload)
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


class AccountingCoAView(KPICardMixin, tk.Frame):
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

        tk.Label(title_box, text="BAGAN AKUN STANDAR (CHART OF ACCOUNTS / COA)", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE).pack(anchor="w")
        tk.Label(
            title_box,
            text="Daftar akun buku besar untuk pembukuan double-entry, jurnal transaksi otomatis, dan penyusunan laporan keuangan.",
            font=(FONT_NAME, 9), fg=TEXT_MUTED, bg=BG_SURFACE
        ).pack(anchor="w", pady=(2, 0))

        create_btn_secondary(head_row, text="Segarkan Data", command=self.load_data, size="sm").pack(side="right", padx=(SP_6, SP_0))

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

        tk.Label(tb, text="Tipe:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cb_filter_type = ttk.Combobox(tb, values=["Semua Tipe", "ASET", "KEWAJIBAN", "EKUITAS", "PENDAPATAN", "BEBAN"], state="readonly", width=14)
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_type.pack(side="left", padx=(0, SP_10), ipady=2)
        self.cb_filter_type.bind("<<ComboboxSelected>>", lambda _: self._apply_filters(reset_page=True))

        tk.Label(tb, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, SP_4))
        self.cb_filter_status = ttk.Combobox(tb, values=["Semua Status", "Aktif", "Nonaktif"], state="readonly", width=13)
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

        create_btn_secondary(tb, text="🗑️ Hapus Akun", command=self._on_delete, size="sm").pack(side="right", padx=(SP_4, 0))
        create_btn_secondary(tb, text="✏️ Edit Akun", command=self._on_edit, size="sm").pack(side="right", padx=(SP_4, 0))
        create_btn_success(tb, text="+ Tambah Akun", command=self._on_add, size="sm").pack(side="right")

        # 4. Table Card (Treeview)
        table_card = ctk.CTkFrame(self, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        table_card.pack(fill="both", expand=True, padx=SP_16, pady=(0, SP_12))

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

        columns_spec = (
            ("code", "Kode", 80, "center"),
            ("name", "Nama Akun", 260, "w"),
            ("account_type", "Tipe Akun", 110, "center"),
            ("normal_balance", "Saldo Normal", 90, "center"),
            ("report_group", "Golongan Laporan", 160, "w"),
            ("is_cash", "Akun Kas?", 90, "center"),
            ("is_system", "Akun Sistem?", 90, "center"),
            ("status", "Status", 90, "center"),
        )
        cols = tuple(c[0] for c in columns_spec)
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)

        for key, text, width, anchor in columns_spec:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _: self._on_edit() if self.tree.selection() else None)



    def _reset_filters(self):
        self.cb_filter_type.set("Semua Tipe")
        self.cb_filter_status.set("Semua Status")
        self.ent_search.delete(0, "end")
        self._apply_filters(reset_page=True)

    def load_data(self):
        def _fetch():
            return api_client.get_coa() or []

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.raw_accounts = res or []
            self._update_kpi(self.raw_accounts)
            self._apply_filters(reset_page=True)

        def _on_error(err):
            if self.winfo_exists():
                messagebox.showerror("Error", f"Gagal memuat Bagan Akun:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _update_kpi(self, accounts):
        self.kpi_total.configure(text=f"{len(accounts)} Akun")
        self.kpi_cash.configure(text=f"{sum(1 for a in accounts if a.get('is_cash'))} Akun")
        self.kpi_bs.configure(text=f"{sum(1 for a in accounts if a.get('account_type') in ('ASET', 'KEWAJIBAN', 'EKUITAS'))} Akun")
        self.kpi_pnl.configure(text=f"{sum(1 for a in accounts if a.get('account_type') in ('PENDAPATAN', 'BEBAN'))} Akun")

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
                if (
                    search_q not in str(a.get("code", "")).lower()
                    and search_q not in str(a.get("name", "")).lower()
                    and search_q not in str(a.get("report_group", "")).lower()
                ):
                    continue
            filtered.append(a)

        filtered.sort(key=lambda x: str(x.get("code", "")))
        self.filtered_accounts = filtered

        if reset_page:
            self.paginator.current_page = 1
        self._render_page()

    def _render_page(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        slice_items, _ = self.paginator.get_slice(self.filtered_accounts)
        for idx, a in enumerate(slice_items):
            if not isinstance(a, dict):
                continue
            self.tree.insert(
                "", "end", iid=str(a.get("id")),
                values=(
                    a.get("code"),
                    a.get("name"),
                    a.get("account_type"),
                    a.get("normal_balance"),
                    a.get("report_group") or "-",
                    "Ya" if a.get("is_cash") else "-",
                    "Sistem" if a.get("is_system") else "Kustom",
                    "Aktif" if a.get("is_active") else "Nonaktif"
                ),
                tags=(get_zebra_tag(idx),)
            )

    def _get_selected_account(self):
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            acc_id = int(sel[0])
        except (ValueError, TypeError):
            return None
        return next((a for a in self.raw_accounts if a.get("id") == acc_id), None)

    def _on_add(self):
        AccountFormModal(self, account_data=None, on_saved=self.load_data)

    def _on_edit(self):
        acc = self._get_selected_account()
        if not acc:
            messagebox.showwarning("Pilih Akun", "Pilih akun yang ingin diubah terlebih dahulu!", parent=self)
            return
        AccountFormModal(self, account_data=acc, on_saved=self.load_data)

    def _on_delete(self):
        acc = self._get_selected_account()
        if not acc:
            messagebox.showwarning("Pilih Akun", "Pilih akun yang ingin dihapus terlebih dahulu!", parent=self)
            return
        if acc.get("is_system"):
            messagebox.showwarning("Perhatian", "Akun bawaan sistem dilindungi dan tidak boleh dihapus!", parent=self)
            return
        if not messagebox.askyesno("Konfirmasi Hapus", f"Apakah Anda yakin ingin menghapus akun '{acc.get('code')} - {acc.get('name')}'?", parent=self):
            return

        def _do_del():
            return api_client.delete_account(acc["id"])

        def _on_done(res):
            messagebox.showinfo("Berhasil", f"Akun '{acc.get('code')} - {acc.get('name')}' berhasil dihapus.", parent=self)
            self.load_data()

        def _on_error(err):
            messagebox.showerror("Gagal Hapus", f"Gagal menghapus akun:\n{err}", parent=self)

        run_in_background(_do_del, on_done=_on_done, on_error=_on_error, root=self)


__all__ = ["AccountingCoAView", "AccountFormModal"]
