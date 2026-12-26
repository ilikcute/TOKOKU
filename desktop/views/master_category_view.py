import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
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

class MasterCategoryView(SearchDebounceMixin, tk.Frame):
    """
    Modul Master Data Kategori Barang Toko:
    - Navigasi & Toolbar CRUD Lengkap (Tambah, Edit, Hapus)
    - Integrasi penuh dengan StandardModal
    - Zebra Striping pada tabel kategori
    - Asynchronous I/O via run_in_background
    """
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.categories = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # 1. Single Unified Control Toolbar Card
        unified_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        unified_card.pack(fill="x", pady=(0, 8))

        u_inner = tk.Frame(unified_card, bg=BG_SURFACE_CARD, padx=12, pady=SP_8)
        u_inner.pack(fill="x")

        # Row 1: Title & Action CRUD Buttons
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 4))

        tk.Label(
            r1, text="Master Data Kategori Produk",
            font=FONT_SUB_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(0, 8))

        self.btn_del = create_btn_danger(r1, text="Hapus", command=self._delete_selected_category)
        self.btn_del.pack(side="right", padx=0)
        self.btn_del.configure(state="disabled")

        # UI-002: Tombol Edit Kategori Resmi
        self.btn_edit = create_btn_secondary(r1, text="Edit Kategori", command=self.open_edit_category_dialog)
        self.btn_edit.pack(side="right", padx=0)
        self.btn_edit.configure(state="disabled")

        self.btn_add = create_btn_add(r1, text="Tambah Kategori", command=self.open_add_category_dialog)
        self.btn_add.pack(side="right", padx=0)
        if not self._can_manage_categories():
            self.btn_add.configure(state="disabled")

        # Row 2: Search, Status Filter, Reset, and Live Count Info
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, 4))
        self.ent_search = ds_search_entry(
            r2, placeholder="Filter nama / deskripsi...", width=220,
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
            r2, text="Total: 0 kategori", font=FONT_LABEL,
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_count_info.pack(side="right", padx=(0, 4))

        # 2. Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        self.paginator = TablePaginator(tree_card, lambda: self.load_data(reset_page=False), page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 4))

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        cols = ("no", "name", "desc", "ppn", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=10)
        self.tree.heading("no", text="No.")
        self.tree.heading("name", text="Nama Kategori")
        self.tree.heading("desc", text="Deskripsi")
        self.tree.heading("ppn", text="Default PPN")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("name", width=250, anchor="w")
        self.tree.column("desc", width=400, anchor="w")
        self.tree.column("ppn", width=100, anchor="center")
        self.tree.column("status", width=110, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        # Double-click untuk langsung mengedit kategori terpilih
        self.tree.bind("<Double-1>", lambda e: (
            self.open_edit_category_dialog()
            if self.tree.identify_region(e.x, e.y) in ("cell", "tree") and self._can_manage_categories()
            else None
        ))
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selection_changed)

    def _can_manage_categories(self):
        return not hasattr(self.main_app, "has_permission") or bool(self.main_app.has_permission(["master_categories"]))

    def _on_tree_selection_changed(self, event=None):
        has_sel = bool(self.tree.selection())
        st = "normal" if (has_sel and self._can_manage_categories()) else "disabled"
        if hasattr(self, "btn_edit"):
            self.btn_edit.configure(state=st)
        if hasattr(self, "btn_del"):
            self.btn_del.configure(state=st)

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_status.set("Semua Status")
        self.load_data(reset_page=True)

    def _on_search_key(self, event=None):
        if getattr(event, "keysym", "") in ("Return", "Up", "Down"):
            return
        self._debounce_search(lambda: self.load_data(reset_page=True), delay_ms=320, job_attr="_cat_search_job")

    def load_data(self, reset_page=True):
        if getattr(self, "_cat_loading", False):
            self._needs_reload = True
            return
        self._cat_loading = True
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
            return api_client.get_categories(q=q, is_active=is_active, page=page, limit=eff_limit) or {}

        def _update_ui(res):
            self._cat_loading = False
            if not self.winfo_exists():
                return
            if isinstance(res, dict):
                self.categories = res.get("items") or []
                self.total_count = res.get("total_count") or len(self.categories)
            elif isinstance(res, list):
                self.categories = res
                self.total_count = len(res)
            else:
                self.categories = []
                self.total_count = 0
            self.paginator.set_loading(False)
            self._render_table()
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.load_data(reset_page=False)

        def _on_err(err):
            self._cat_loading = False
            if not self.winfo_exists():
                return
            try:
                self.paginator.set_loading(False)
            except Exception:
                pass
            messagebox.showerror("Error", f"Gagal memuat data kategori: {err}", parent=self)
            if getattr(self, "_needs_reload", False):
                self._needs_reload = False
                self.load_data(reset_page=False)

        run_in_background(_fetch, on_done=_update_ui, on_error=_on_err, root=self)

    def _render_table(self):
        for row in self.tree.get_children():
            self.tree.delete(row)

        if self.paginator.current_page_size_str == "Semua":
            base_num = 0
        else:
            base_num = (self.paginator.current_page - 1) * self.paginator.page_size

        for idx, c in enumerate(self.categories):
            self.tree.insert("", "end", iid=str(c["id"]), values=(
                base_num + idx + 1,
                c.get("name", "-"),
                c.get("description", "-") or "-",
                "Ya" if c.get("default_is_taxable", True) else "— Tidak",
                "Aktif" if c.get("is_active", True) else "Nonaktif"
            ), tags=(get_zebra_tag(idx),))

        total = getattr(self, "total_count", len(self.categories))
        if hasattr(self, "lbl_count_info"):
            self.lbl_count_info.configure(text=f"Total: {total} kategori")
        self.paginator.update_pagination(total)
        self._on_tree_selection_changed()
        sync_tree_empty_state(self.tree, title='Belum ada kategori', subtitle='Tambahkan kategori baru untuk mengelompokkan produk.', action_text='Tambah Kategori', on_action=self.open_add_category_dialog)

    def open_add_category_dialog(self):
        """Modern StandardModal: Dialog Tambah Kategori Baru."""
        dlg = StandardModal(
            self,
            title="Tambah Kategori Produk Baru",
            width=540,
            height=360,
            icon_symbol=""
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=16, pady=12)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=140)
        inner.columnconfigure(1, weight=1)

        # Row 0: Nama Kategori
        tk.Label(inner, text="Nama Kategori *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_name.grid(row=0, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_name)

        # Row 1: Deskripsi
        tk.Label(inner, text="Deskripsi", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_desc.grid(row=1, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        attach_focus_lifecycle(ent_desc)

        # Row 2: Default PPN (FASE 1) — produk BARU di kategori ini mewarisi nilai ini.
        var_taxable = tk.BooleanVar(value=True)
        tk.Label(inner, text="Default PPN", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        chk_taxable = tk.Checkbutton(
            inner, text="Produk baru di kategori ini kena PPN", variable=var_taxable,
            font=FONT_BODY, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CANVAS, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD, anchor="w", justify="left"
        )
        chk_taxable.grid(row=2, column=1, sticky="w", pady=8)

        lbl_loading = tk.Label(inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Bottom Action Bar Button
        btn_save = create_btn_save(dlg.bottom_bar, text="Simpan Kategori", size="md")
        btn_save.pack(side="right", padx=(0, 8))

        def _submit():
            name = ent_name.get().strip()
            desc = ent_desc.get().strip()
            if not name:
                messagebox.showerror("Validasi Gagal", "Nama Kategori wajib diisi!", parent=dlg)
                ent_name.focus_set()
                return

            is_taxable = bool(var_taxable.get())

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            chk_taxable.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan kategori ke database...")

            def _task():
                return api_client.create_category(name, desc, default_is_taxable=is_taxable)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Kategori '{name}' berhasil ditambahkan!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Kategori")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                chk_taxable.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        dlg.after(50, lambda: ent_name.focus_set())

    def open_edit_category_dialog(self):
        """UI-002: Modern StandardModal Dialog Edit Kategori."""
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Kategori", "Pilih salah satu kategori dalam tabel yang ingin diedit!", parent=self)
            return

        cat_id = int(selected[0])
        cat = next((c for c in self.categories if c["id"] == cat_id), None)
        if not cat:
            messagebox.showerror("Gagal", "Data kategori tidak ditemukan di memori!", parent=self)
            return

        dlg = StandardModal(
            self,
            title=f"Edit Kategori: {cat.get('name', '')}",
            width=560,
            height=400,
            icon_symbol=""
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CANVAS, padx=16, pady=12)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=140)
        inner.columnconfigure(1, weight=1)

        # Row 0: Nama Kategori
        tk.Label(inner, text="Nama Kategori *", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_name.grid(row=0, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        ent_name.insert(0, cat.get("name", ""))
        attach_focus_lifecycle(ent_name)

        # Row 1: Deskripsi
        tk.Label(inner, text="Deskripsi", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        ent_desc.grid(row=1, column=1, sticky="ew", pady=8, ipady=scale_dpi(6))
        ent_desc.insert(0, cat.get("description", "") or "")
        attach_focus_lifecycle(ent_desc)

        # Row 2: Status Aktif Checkbutton
        var_active = tk.BooleanVar(value=cat.get("is_active", True))
        tk.Label(inner, text="Status Kategori", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        chk_active = tk.Checkbutton(
            inner, text="Aktif Digunakan pada Produk Retail", variable=var_active,
            font=FONT_BODY, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CANVAS, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD
        )
        chk_active.grid(row=2, column=1, sticky="w", pady=8)

        # Row 3: Default PPN untuk produk BARU di kategori ini (FASE 1)
        var_default_taxable = tk.BooleanVar(value=bool(cat.get("default_is_taxable", True)))
        tk.Label(inner, text="Default PPN", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w").grid(row=3, column=0, sticky="w", pady=8)
        chk_default_taxable = tk.Checkbutton(
            inner, text="Produk baru di kategori ini kena PPN", variable=var_default_taxable,
            font=FONT_BODY, bg=BG_MODAL_CANVAS, fg=TEXT_PRIMARY,
            activebackground=BG_MODAL_CANVAS, activeforeground=TEXT_PRIMARY,
            selectcolor=BG_INPUT_FIELD, anchor="w", justify="left"
        )
        chk_default_taxable.grid(row=3, column=1, sticky="w", pady=8)

        # Row 4: Aksi massal — terapkan status di atas ke SELURUH produk kategori ini
        can_bulk = not hasattr(self.main_app, "has_permission") or self.main_app.has_permission(["master_products", "master_categories"])
        var_apply_all = tk.BooleanVar(value=False)
        chk_apply_all = tk.Checkbutton(
            inner, text="Terapkan sekarang ke semua produk di kategori ini", variable=var_apply_all,
            font=FONT_LABEL, bg=BG_MODAL_CANVAS, fg=COLOR_BLUE,
            activebackground=BG_MODAL_CANVAS, activeforeground=COLOR_BLUE,
            selectcolor=BG_INPUT_FIELD, anchor="w", justify="left"
        )
        chk_apply_all.grid(row=4, column=1, sticky="w", pady=(0, 8))
        if not can_bulk:
            chk_apply_all.configure(state="disabled")

        lbl_loading = tk.Label(inner, text="", font=FONT_LABEL, fg=COLOR_YELLOW, bg=BG_MODAL_CANVAS)
        lbl_loading.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Bottom Action Bar Button
        btn_update = create_btn_save(dlg.bottom_bar, text="Simpan Perubahan", size="md", variant="primary")
        btn_update.pack(side="right", padx=(0, 8))

        def _update():
            name = ent_name.get().strip()
            desc = ent_desc.get().strip()
            is_active = var_active.get()
            default_is_taxable = bool(var_default_taxable.get())
            apply_all = bool(var_apply_all.get())

            if not name:
                messagebox.showerror("Validasi Gagal", "Nama Kategori wajib diisi!", parent=dlg)
                ent_name.focus_set()
                return

            if apply_all:
                label_ppn = "KENA PPN" if default_is_taxable else "TIDAK KENA PPN"
                if not messagebox.askyesno(
                    "Konfirmasi Perubahan Massal PPN",
                    f"Perhatian!\n\nAnda memilih untuk mengubah status PPN SELURUH produk pada kategori '{cat.get('name')}' menjadi {label_ppn}.\n\nApakah Anda yakin ingin melanjutkan?",
                    parent=dlg
                ):
                    return

            def _execute_update(force=False):
                btn_update.configure(state="disabled", text="Menyimpan...")
                ent_name.configure(state="disabled")
                ent_desc.configure(state="disabled")
                chk_active.configure(state="disabled")
                chk_default_taxable.configure(state="disabled")
                chk_apply_all.configure(state="disabled")
                lbl_loading.configure(text="Sedang memperbarui kategori...")

                def _task():
                    return api_client.update_category(
                        cat_id, name=name, description=desc, is_active=is_active,
                        default_is_taxable=default_is_taxable,
                        apply_to_products=apply_all,
                        force=force
                    )

                def _on_done(res):
                    if not dlg.winfo_exists():
                        return
                    msg = f"Kategori '{name}' berhasil diperbarui!"
                    if apply_all:
                        label = "KENA" if default_is_taxable else "TIDAK KENA"
                        msg += f"\n\nStatus PPN seluruh produk pada kategori ini telah diselaraskan ({label} PPN)."
                    messagebox.showinfo("Sukses", msg, parent=dlg)
                    dlg.close_modal()
                    self.load_data()

                def _on_err(err):
                    if not dlg.winfo_exists():
                        return
                    lbl_loading.configure(text="")
                    btn_update.configure(state="normal", text="Simpan Perubahan")
                    ent_name.configure(state="normal")
                    ent_desc.configure(state="normal")
                    chk_active.configure(state="normal")
                    chk_default_taxable.configure(state="normal")
                    chk_apply_all.configure(state="normal" if can_bulk else "disabled")
                    err_str = str(err)
                    if "force=true" in err_str.lower():
                        if messagebox.askyesno("Konfirmasi Perubahan", f"{err_str}\n\nApakah Anda yakin ingin memaksakan perubahan ini?", parent=dlg):
                            _execute_update(force=True)
                            return
                    messagebox.showerror("Gagal", err_str, parent=dlg)

                run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

            _execute_update(force=False)

        btn_update.configure(command=_update)
        dlg.after(50, lambda: ent_name.focus_set())

    def _delete_selected_category(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Kategori", "Pilih kategori yang ingin dihapus!", parent=self)
            return

        cat_id = int(selected[0])
        cat = next((c for c in self.categories if c["id"] == cat_id), None)
        cat_name = cat["name"] if cat else f"ID {cat_id}"

        def _do_delete(force=False):
            def _task():
                return api_client.delete_category(cat_id, force=force)

            def _on_done(res):
                if not self.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Kategori '{cat_name}' berhasil dihapus / dinonaktifkan.", parent=self)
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

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus / menonaktifkan kategori '{cat_name}'?", parent=self):
            _do_delete(force=False)
