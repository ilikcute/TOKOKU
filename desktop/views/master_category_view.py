import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    BG_MODAL_CANVAS, BG_MODAL_HEADER, BG_MODAL_CARD,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window, attach_focus_lifecycle, set_entry_state,
    setup_treeview_zebra_striping, get_zebra_tag
)
from desktop.spacing import SP_8
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal

class MasterCategoryView(tk.Frame):
    """
    ⚡ Modul Master Data Kategori Barang Toko:
    - Navigasi & Toolbar CRUD Lengkap (+ Tambah, ✏️ Edit, 🗑️ Hapus)
    - Integrasi penuh dengan StandardModal (Design System Slate-100 & Deep Teal)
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
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="🗂️ MASTER DATA KATEGORI PRODUK",
            font=(FONT_NAME, 11, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_secondary(r1, text="🔄 Segarkan", command=self.load_data)
        btn_refresh.pack(side="right", padx=(2, 0))

        btn_del = create_btn_danger(r1, text="🗑️ Hapus", command=self._delete_selected_category)
        btn_del.pack(side="right", padx=2)

        # ⚡ UI-002: Tombol Edit Kategori Resmi
        btn_edit = create_btn_primary(r1, text="✏️ Edit Kategori", command=self.open_edit_category_dialog)
        btn_edit.pack(side="right", padx=2)

        btn_add = create_btn_success(r1, text="+ Tambah Kategori", command=self.open_add_category_dialog)
        btn_add.pack(side="right", padx=2)

        # Row 2: Search, Status Filter, Reset, and Live Count Info
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        tk.Label(r2, text="Cari:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(2, 4))
        self.ent_search = ctk.CTkEntry(
            r2, placeholder_text="Filter nama / deskripsi...", font=(FONT_NAME, 9),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=28, width=220
        )
        self.ent_search.pack(side="left", padx=(0, 10))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        tk.Label(r2, text="Status:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(0, 4))
        self.cb_filter_status = ttk.Combobox(r2, state="readonly", width=14, values=["Semua Status", "Aktif", "Nonaktif"])
        self.cb_filter_status.pack(side="left", padx=(0, 10))
        self.cb_filter_status.set("Semua Status")
        self.cb_filter_status.bind("<<ComboboxSelected>>", lambda e: self._render_table())

        btn_reset_filter = create_btn_outline(r2, text="↺ Reset", command=self._reset_filters)
        btn_reset_filter.pack(side="left", padx=(0, 10))

        self.lbl_count_info = tk.Label(
            r2, text="Total: 0 kategori", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_count_info.pack(side="right", padx=(0, 4))

        # 2. Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "name", "desc", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("name", text="Nama Kategori")
        self.tree.heading("desc", text="Deskripsi")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("name", width=250, anchor="w")
        self.tree.column("desc", width=450, anchor="w")
        self.tree.column("status", width=120, anchor="center")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)
        setup_treeview_zebra_striping(self.tree)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        # ⚡ Double-click untuk langsung mengedit kategori terpilih
        self.tree.bind("<Double-1>", lambda e: self.open_edit_category_dialog())

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)

        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def _reset_filters(self):
        self.ent_search.delete(0, "end")
        self.cb_filter_status.set("Semua Status")
        self._render_table()

    def load_data(self):
        def _fetch():
            return api_client.get_categories()

        def _update_ui(cats):
            if not cats and cats != []:
                return
            if not self.winfo_exists():
                return
            self.categories = cats
            self._render_table()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        st = self.cb_filter_status.get() if hasattr(self, "cb_filter_status") else "Semua Status"
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for c in self.categories:
            if q and q not in c.get("name", "").lower() and q not in (c.get("description") or "").lower():
                continue
            is_act = c.get("is_active", True)
            if st == "Aktif" and not is_act:
                continue
            if st == "Nonaktif" and is_act:
                continue
            filtered.append(c)

        if hasattr(self, "lbl_count_info"):
            self.lbl_count_info.configure(text=f"Total: {len(filtered)} kategori")

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, c in enumerate(page_items):
            self.tree.insert("", "end", iid=str(c["id"]), values=(
                start_idx + idx + 1,
                c.get("name", "-"),
                c.get("description", "-") or "-",
                "Aktif" if c.get("is_active", True) else "Nonaktif"
            ), tags=(get_zebra_tag(idx),))

    def open_add_category_dialog(self):
        """⚡ Modern StandardModal: Dialog Tambah Kategori Baru."""
        dlg = StandardModal(
            self,
            title="Tambah Kategori Produk Baru",
            width=540,
            height=360,
            icon_symbol="🗂️",
            subtitle="Daftarkan Pengelompokan Kategori Barang Retail"
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CARD, padx=16, pady=12)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=140)
        inner.columnconfigure(1, weight=1)

        # Row 0: Nama Kategori
        tk.Label(inner, text="Nama Kategori *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=(FONT_NAME, 10), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_name.grid(row=0, column=1, sticky="ew", pady=8, ipady=4)

        # Row 1: Deskripsi
        tk.Label(inner, text="Deskripsi", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=(FONT_NAME, 10), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_desc.grid(row=1, column=1, sticky="ew", pady=8, ipady=4)

        lbl_loading = tk.Label(inner, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Bottom Action Bar Button
        btn_save = create_btn_success(dlg.bottom_bar, text="✓ Simpan Kategori", size="sm")
        btn_save.pack(side="right", padx=(0, 8))

        def _submit():
            name = ent_name.get().strip()
            desc = ent_desc.get().strip()
            if not name:
                messagebox.showerror("Validasi Gagal", "Nama Kategori wajib diisi!", parent=dlg)
                ent_name.focus_set()
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan kategori ke database...")

            def _task():
                return api_client.create_category(name, desc)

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
                btn_save.configure(state="normal", text="✓ Simpan Kategori")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit)
        dlg.after(50, lambda: ent_name.focus_set())

    def open_edit_category_dialog(self):
        """⚡ UI-002: Modern StandardModal Dialog Edit Kategori."""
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
            icon_symbol="✏️",
            subtitle="Perbarui Nama, Deskripsi, atau Status Kategori Produk"
        )

        card = dlg.card_container
        inner = tk.Frame(card, bg=BG_MODAL_CARD, padx=16, pady=12)
        inner.pack(fill="both", expand=True)

        inner.columnconfigure(0, weight=0, minsize=140)
        inner.columnconfigure(1, weight=1)

        # Row 0: Nama Kategori
        tk.Label(inner, text="Nama Kategori *", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=8)
        ent_name = tk.Entry(inner, font=(FONT_NAME, 10), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_name.grid(row=0, column=1, sticky="ew", pady=8, ipady=4)
        ent_name.insert(0, cat.get("name", ""))

        # Row 1: Deskripsi
        tk.Label(inner, text="Deskripsi", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=8)
        ent_desc = tk.Entry(inner, font=(FONT_NAME, 10), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS)
        ent_desc.grid(row=1, column=1, sticky="ew", pady=8, ipady=4)
        ent_desc.insert(0, cat.get("description", "") or "")

        # Row 2: Status Aktif Checkbutton
        var_active = tk.BooleanVar(value=cat.get("is_active", True))
        tk.Label(inner, text="Status Kategori", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=8)
        chk_active = tk.Checkbutton(
            inner, text="Aktif Digunakan pada Produk Retail", variable=var_active,
            font=(FONT_NAME, 9), bg=BG_MODAL_CARD, fg=TEXT_PRIMARY
        )
        chk_active.grid(row=2, column=1, sticky="w", pady=8)

        lbl_loading = tk.Label(inner, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg=BG_MODAL_CARD)
        lbl_loading.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # Bottom Action Bar Button
        btn_update = create_btn_primary(dlg.bottom_bar, text="💾 Simpan Perubahan", size="sm")
        btn_update.pack(side="right", padx=(0, 8))

        def _update():
            name = ent_name.get().strip()
            desc = ent_desc.get().strip()
            is_active = var_active.get()

            if not name:
                messagebox.showerror("Validasi Gagal", "Nama Kategori wajib diisi!", parent=dlg)
                ent_name.focus_set()
                return

            btn_update.configure(state="disabled", text="Menyimpan...")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            chk_active.configure(state="disabled")
            lbl_loading.configure(text="Sedang memperbarui kategori...")

            def _task():
                return api_client.update_category(cat_id, name=name, description=desc, is_active=is_active)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Kategori '{name}' berhasil diperbarui!", parent=dlg)
                dlg.close_modal()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_update.configure(state="normal", text="💾 Simpan Perubahan")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                chk_active.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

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

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus / menonaktifkan kategori '{cat_name}'?", parent=self):
            def _task():
                return api_client.delete_category(cat_id)

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Kategori '{cat_name}' berhasil dihapus / dinonaktifkan.", parent=self)
                self.load_data()

            def _on_err(err):
                messagebox.showerror("Gagal", str(err), parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
