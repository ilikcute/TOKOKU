import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_MAIN,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_YELLOW,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.spacing import SP_8
from desktop.design_system import (
    FONT_BODY,
    FONT_EMPHASIS,
    FONT_LABEL,
    FONT_SUB_SECTION,
    ds_search_entry,
    ds_filter_label,
    ds_filter_combobox,
    ds_filter_button,
)
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    create_btn_secondary,
    create_btn_danger,
    create_btn_save,
    create_btn_add,
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal
from desktop.views.view_mixins import SearchDebounceMixin
from desktop.views.table_helper import sync_tree_empty_state

class MasterUnitView(SearchDebounceMixin, tk.Frame):
    """
    Modul Master Data Satuan Produk:
    - StandardModal untuk dialog Tambah & Edit Satuan
    - Zebra Striping pada tabel data
    - Non-blocking I/O via run_in_background
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.units = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Single Unified Control Toolbar Card
        unified_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        unified_card.pack(fill="x", pady=(0, 8))

        u_inner = tk.Frame(unified_card, bg=BG_SURFACE_CARD, padx=12, pady=SP_8)
        u_inner.pack(fill="x")

        # Row 1: Title & Action CRUD Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        tk.Label(
            r1, text="Master Data Satuan Produk",
            font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(0, 8))

        self.btn_del = create_btn_danger(r1, text="Hapus Satuan", command=self._delete_selected_unit)
        self.btn_del.pack(side="right", padx=0)
        self.btn_del.configure(state="disabled")

        self.btn_edit = create_btn_secondary(r1, text="Edit Satuan", command=self.open_edit_unit_dialog)
        self.btn_edit.pack(side="right", padx=0)
        self.btn_edit.configure(state="disabled")

        self.btn_add = create_btn_add(r1, text="Tambah Satuan", command=self.open_add_unit_dialog)
        self.btn_add.pack(side="right", padx=0)
        if not self._can_manage_units():
            self.btn_add.configure(state="disabled")

        # Row 2: Search, Status Filter, Reset, and Live Count Info
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, 4))
        self.ent_search = ds_search_entry(
            r2, placeholder="Filter kode / nama / simbol...", width=220,
            on_change=self._on_search_key
        )
        self.ent_search.pack(side="left", padx=(0, 8))

        ds_filter_label(r2, text="Status:").pack(side="left", padx=(0, 4))
        self.cb_filter_status = ds_filter_combobox(
            r2, width=14,
            values=["Semua Status", "Aktif", "Nonaktif"],
            on_select=lambda: self.load_data(reset_page=True)
        )
        self.cb_filter_status.pack(side="left", padx=(0, 8))
        self.cb_filter_status.set("Semua Status")

        btn_reset_filter = ds_filter_button(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 8))

        self.lbl_count_info = tk.Label(
            r2, text="Total: 0 satuan", font=FONT_LABEL,
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_count_info.pack(side="right", padx=(0, 4))

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 4))

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        cols = ("no", "code", "name", "symbol", "desc", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=10)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Satuan")
        self.tree.heading("name", text="Nama Satuan Lengkap")
        self.tree.heading("symbol", text="Simbol Singkat")
        self.tree.heading("desc", text="Keterangan")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("code", width=140, anchor="w")
        self.tree.column("name", width=240, anchor="w")
        self.tree.column("symbol", width=120, anchor="center")
        self.tree.column("desc", width=340, anchor="w")
        self.tree.column("status", width=90, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", lambda e: (
            self.open_edit_unit_dialog()
            if self.tree.identify_region(e.x, e.y) in ("cell", "tree") and self._can_manage_units()
            else None
        ))
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _can_manage_units(self):
        return not hasattr(self.main_app, "has_permission") or bool(self.main_app.has_permission(["master_units"]))

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if (has_sel and self._can_manage_units()) else "disabled"
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st)
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st)

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_status.set("Semua Status")
        self.load_data(reset_page=True)

    def _on_search_key(self, event=None):
        if getattr(event, "keysym", "") in ("Return", "Up", "Down"):
            return
        self._debounce_search(lambda: self.load_data(reset_page=True), delay_ms=320, job_attr="_unit_search_job")

    def load_data(self, reset_page=True):
        if getattr(self, "_unit_loading", False):
            self._needs_reload = True
            return
        self._unit_loading = True
        self._needs_reload = False
        self.paginator.set_loading(True)
        if reset_page:
            self.paginator.current_page = 1

        q = self.ent_search.get().strip() or None
        st = self.cb_filter_status.get() if hasattr(self, "cb_filter_status") else "Semua Status"
        if st == "Aktif":
            is_active = True
        elif st == "Nonaktif":
            is_active = False
        else:
            is_active = None
        page = self.paginator.current_page
        eff_limit = None if self.paginator.current_page_size_str == "Semua" else self.paginator.page_size

        def _fetch():
            return api_client.get_units(q=q, is_active=is_active, page=page, limit=eff_limit) or {}

        def _update_ui(res):
            self._unit_loading = False
            if not self.winfo_exists():
                return
            if isinstance(res, dict):
                self.units = res.get("items") or []
                self.total_count = res.get("total_count") or len(self.units)
            elif isinstance(res, list):
                self.units = res
                self.total_count = len(res)
            else:
                self.units = []
                self.total_count = 0
            self.paginator.set_loading(False)
            self._render_table()
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.after(50, lambda: self.load_data(reset_page=True))

        def _on_err(err):
            self._unit_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data satuan: {err}", parent=self)
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.after(50, lambda: self.load_data(reset_page=True))

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, u in enumerate(self.units):
            self.tree.insert("", "end", iid=str(u["id"]), values=(
                base_num + idx + 1,
                u.get("code", "-"),
                u.get("name", "-"),
                u.get("symbol", "-") or "-",
                u.get("description", "-") or "-",
                "Aktif" if u.get("is_active", True) else "Nonaktif"
            ), tags=(get_zebra_tag(idx),))

        total = getattr(self, "total_count", len(self.units))
        if hasattr(self, "lbl_count_info"):
            self.lbl_count_info.configure(text=f"Total: {total} satuan")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()
        sync_tree_empty_state(self.tree, title='Belum ada satuan', subtitle='Tambahkan satuan produk (PCS, DUS, KG, dll.).', action_text='Tambah Satuan', on_action=self.open_add_unit_dialog)

    def open_add_unit_dialog(self):
        """Modern StandardModal: Dialog Tambah Satuan Produk Baru."""
        dlg = StandardModal(
            self,
            title="Tambah Satuan Produk Baru",
            width=580,
            height=480,
            icon_symbol=""
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=16, pady=12)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=160)
        inner.columnconfigure(1, weight=1)

        # Row 0: Kode Satuan
        tk.Label(inner, text="Kode Satuan (Unik) *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_code = tk.Entry(inner, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_BLUE, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_code.grid(row=0, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_code)

        # Row 1: Nama Satuan
        tk.Label(inner, text="Nama Lengkap Satuan *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_name.grid(row=1, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_name)

        # Row 2: Simbol Singkat
        tk.Label(inner, text="Simbol Singkat", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        ent_symbol = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_symbol.grid(row=2, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_symbol)

        # Row 3: Keterangan
        tk.Label(inner, text="Keterangan / Catatan", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=3, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_desc.grid(row=3, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_desc)

        # Row 4: Status Aktif
        var_active = tk.BooleanVar(value=True)
        tk.Label(inner, text="Status Satuan", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=4, column=0, sticky="w", pady=8)
        chk_active = tk.Checkbutton(
            inner, text="Aktif Digunakan pada Produk Retail", variable=var_active,
            font=FONT_BODY, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CANVAS, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD
        )
        chk_active.grid(row=4, column=1, sticky="w", pady=8)

        lbl_loading = tk.Label(inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Bottom Action Bar
        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Satuan", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_unit():
            code = ent_code.get().strip().upper()
            name = ent_name.get().strip()
            symbol = ent_symbol.get().strip()
            desc = ent_desc.get().strip()
            is_active = var_active.get()

            if not code or not name:
                messagebox.showerror("Validasi Gagal", "Kode Satuan dan Nama Satuan wajib diisi!", parent=dlg)
                ent_code.focus_set()
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_symbol.configure(state="disabled")
            ent_desc.configure(state="disabled")
            chk_active.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan data satuan ke database...")

            def _task():
                return api_client.create_unit(code, name, symbol, desc, is_active=is_active)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Satuan '{name}' ({code}) berhasil ditambahkan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Satuan")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_symbol.configure(state="normal")
                ent_desc.configure(state="normal")
                chk_active.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_unit)
        dlg.after(50, lambda: ent_code.focus_set())

    def open_edit_unit_dialog(self):
        """Modern StandardModal: Dialog Edit Satuan Produk."""
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Satuan", "Pilih satuan yang ingin diedit terlebih dahulu!", parent=self)
            return

        unit_id = int(selected[0])
        unit = next((u for u in self.units if u["id"] == unit_id), None)
        if not unit:
            messagebox.showerror("Error", "Data satuan tidak ditemukan di memori!", parent=self)
            return

        dlg = StandardModal(
            self,
            title=f"Edit Satuan: {unit.get('code')}",
            width=580,
            height=500,
            icon_symbol=""
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=16, pady=12)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=160)
        inner.columnconfigure(1, weight=1)

        # Row 0: Kode Satuan
        tk.Label(inner, text="Kode Satuan (Unik) *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_code = tk.Entry(inner, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_BLUE, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_code.insert(0, unit.get("code", ""))
        ent_code.grid(row=0, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_code)

        # Row 1: Nama Satuan
        tk.Label(inner, text="Nama Lengkap Satuan *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_name.insert(0, unit.get("name", ""))
        ent_name.grid(row=1, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_name)

        # Row 2: Simbol Singkat
        tk.Label(inner, text="Simbol Singkat", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        ent_symbol = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_symbol.insert(0, unit.get("symbol", "") or "")
        ent_symbol.grid(row=2, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_symbol)

        # Row 3: Keterangan
        tk.Label(inner, text="Keterangan / Catatan", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=3, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_desc.insert(0, unit.get("description", "") or "")
        ent_desc.grid(row=3, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_desc)

        # Row 4: Status Aktif
        var_active = tk.BooleanVar(value=unit.get("is_active", True))
        tk.Label(inner, text="Status Satuan", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=4, column=0, sticky="w", pady=8)
        chk_active = tk.Checkbutton(
            inner, text="Aktif Digunakan pada Produk Retail", variable=var_active,
            font=FONT_BODY, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CANVAS, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD
        )
        chk_active.grid(row=4, column=1, sticky="w", pady=8)

        lbl_loading = tk.Label(inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Bottom Action Bar
        btn_update = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="md", variant="primary")
        btn_update.pack(side="right", padx=(0, 8))

        def _execute_update(force=False):
            code = ent_code.get().strip().upper()
            name = ent_name.get().strip()
            symbol = ent_symbol.get().strip()
            desc = ent_desc.get().strip()
            is_active = var_active.get()

            if not code or not name:
                messagebox.showerror("Validasi Gagal", "Kode Satuan dan Nama Satuan wajib diisi!", parent=dlg)
                ent_code.focus_set()
                return

            btn_update.configure(state="disabled", text="Menyimpan...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_symbol.configure(state="disabled")
            ent_desc.configure(state="disabled")
            chk_active.configure(state="disabled")
            lbl_loading.configure(text="Sedang memperbarui data satuan di database...")

            def _task():
                payload = {
                    "code": code,
                    "name": name,
                    "symbol": symbol,
                    "description": desc,
                    "is_active": is_active
                }
                return api_client.update_unit(unit_id, payload, force=force)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Satuan '{name}' ({code}) berhasil diperbarui!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_update.configure(state="normal", text="Simpan Perubahan")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_symbol.configure(state="normal")
                ent_desc.configure(state="normal")
                chk_active.configure(state="normal")
                err_str = str(err)
                if "force=true" in err_str.lower():
                    if messagebox.askyesno("Konfirmasi Perubahan", f"{err_str}\n\nApakah Anda yakin ingin memaksakan perubahan ini?", parent=dlg):
                        _execute_update(force=True)
                        return
                messagebox.showerror("Gagal", err_str, parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_update.configure(command=lambda: _execute_update(force=False))
        dlg.after(50, lambda: ent_name.focus_set())

    def _delete_selected_unit(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Satuan", "Pilih satuan yang ingin dihapus!", parent=self)
            return

        unit_id = int(selected[0])
        unit = next((u for u in self.units if u["id"] == unit_id), None)
        unit_name = unit.get("name") if unit else f"ID {unit_id}"

        if not messagebox.askyesno("Konfirmasi Hapus", f"Apakah Anda yakin ingin menghapus / menonaktifkan satuan '{unit_name}'?", parent=self):
            return

        def _do_delete(force=False):
            def _task():
                return api_client.delete_unit(unit_id, force=force)

            def _on_done(res):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Satuan '{unit_name}' berhasil dihapus / dinonaktifkan.", parent=self)
                self.load_data()

            def _on_err(err):
                if not self.winfo_exists():
                    return
                err_str = str(err)
                if "force=true" in err_str.lower():
                    if messagebox.askyesno("Konfirmasi Paksa", f"{err_str}\n\nApakah Anda yakin ingin memaksakan tindakan ini?", parent=self):
                        _do_delete(force=True)
                        return
                messagebox.showerror("Gagal", err_str, parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

        _do_delete(force=False)
