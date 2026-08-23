import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_CARD, BG_INPUT, BG_SURFACE_CARD, BG_INPUT_FIELD, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_GREEN, COLOR_GREEN_HOVER,
    COLOR_YELLOW, COLOR_YELLOW_HOVER, COLOR_RED, COLOR_RED_HOVER,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window, attach_focus_lifecycle, set_entry_state
)
from desktop.api_client import api_client, run_in_background
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator

class MasterUnitView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.units = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Header Title Card
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(header, text="⚖️ MASTER DATA SATUAN PRODUK", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)
        
        btn_refresh = create_btn_secondary(
            header, text="🔄 Segarkan Data", command=self.load_data
        )
        btn_refresh.pack(side="right", padx=15, pady=8)

        # Action Toolbar Card
        bar = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar, text="Cari Satuan:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(12, 4), pady=8)
        self.ent_search = ctk.CTkEntry(
            bar, placeholder_text="Filter kode/nama/simbol...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=200
        )
        self.ent_search.pack(side="left", padx=(0, 15))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        btn_add = create_btn_success(
            bar, text="+ Tambah Satuan Baru", command=self.open_add_unit_dialog
        )
        btn_add.pack(side="left", padx=4)

        btn_edit = create_btn_primary(
            bar, text="✏️ Edit Satuan", command=self.open_edit_unit_dialog
        )
        btn_edit.pack(side="left", padx=4)

        btn_del = create_btn_danger(
            bar, text="🗑️ Hapus Satuan", command=self._delete_selected_unit
        )
        btn_del.pack(side="left", padx=4)

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "symbol", "desc", "status")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Satuan (Unik)")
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
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def load_data(self):
        def _fetch():
            return api_client.get_units()

        def _update_ui(units):
            if not units and units != []:
                return
            if not self.winfo_exists():
                return
            self.units = units
            self._render_table()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for u in self.units:
            if q and q not in u.get("name", "").lower() and q not in u.get("code", "").lower() and q not in (u.get("symbol") or "").lower() and q not in (u.get("description") or "").lower():
                continue
            filtered.append(u)

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, u in enumerate(page_items):
            self.tree.insert("", "end", iid=str(u["id"]), values=(
                start_idx + idx + 1,
                u.get("code", "-"),
                u.get("name", "-"),
                u.get("symbol", "-") or "-",
                u.get("description", "-") or "-",
                "Aktif" if u.get("is_active", True) else "Nonaktif"
            ))

    def open_add_unit_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Tambah Satuan Produk")
        dlg.geometry("560x440")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="⚖️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Tambah Satuan Produk Baru",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Daftarkan Kode & Nama Satuan Standar Inventori Ritel",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        card.columnconfigure(0, weight=0, minsize=160)
        card.columnconfigure(1, weight=1)

        # Row 0: Kode Satuan
        tk.Label(card, text="Kode Satuan (Unik) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=6)
        ent_code = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_code.grid(row=0, column=1, sticky="ew", pady=6, ipady=4)

        # Row 1: Nama Satuan
        tk.Label(card, text="Nama Lengkap Satuan *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=6)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_name.grid(row=1, column=1, sticky="ew", pady=6, ipady=4)

        # Row 2: Simbol Singkat
        tk.Label(card, text="Simbol Singkat", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=6)
        ent_symbol = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_symbol.grid(row=2, column=1, sticky="ew", pady=6, ipady=4)

        # Row 3: Keterangan
        tk.Label(card, text="Keterangan / Catatan", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=6)
        ent_desc = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_desc.grid(row=3, column=1, sticky="ew", pady=6, ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Satuan", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_unit():
            try:
                code = ent_code.get().strip().upper()
                name = ent_name.get().strip()
                symbol = ent_symbol.get().strip()
                desc = ent_desc.get().strip()
                if not code or not name:
                    raise Exception("Kode Satuan dan Nama Satuan wajib diisi!")
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_symbol.configure(state="disabled")
            ent_desc.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan data satuan ke database...")

            def _task():
                return api_client.create_unit(code, name, symbol, desc)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Satuan '{name}' ({code}) berhasil ditambahkan!", parent=dlg)
                dlg.destroy()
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
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_unit)
        center_window(dlg, 560, 440, self.winfo_toplevel())

    def open_edit_unit_dialog(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Satuan", "Pilih satuan yang ingin diedit terlebih dahulu!", parent=self)
            return

        unit_id = int(selected[0])
        unit = next((u for u in self.units if u["id"] == unit_id), None)
        if not unit:
            messagebox.showerror("Error", "Data satuan tidak ditemukan!", parent=self)
            return

        dlg = tk.Toplevel(self)
        dlg.title("Edit Satuan Produk")
        dlg.geometry("560x440")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="✏️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text=f"Edit Satuan: {unit.get('code')}",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Perbarui Informasi Kode, Nama, dan Simbol Satuan",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        card.columnconfigure(0, weight=0, minsize=160)
        card.columnconfigure(1, weight=1)

        # Row 0: Kode Satuan
        tk.Label(card, text="Kode Satuan (Unik) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=6)
        ent_code = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_code.insert(0, unit.get("code", ""))
        ent_code.grid(row=0, column=1, sticky="ew", pady=6, ipady=4)

        # Row 1: Nama Satuan
        tk.Label(card, text="Nama Lengkap Satuan *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=6)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_name.insert(0, unit.get("name", ""))
        ent_name.grid(row=1, column=1, sticky="ew", pady=6, ipady=4)

        # Row 2: Simbol Singkat
        tk.Label(card, text="Simbol Singkat", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=6)
        ent_symbol = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_symbol.insert(0, unit.get("symbol", "") or "")
        ent_symbol.grid(row=2, column=1, sticky="ew", pady=6, ipady=4)

        # Row 3: Keterangan
        tk.Label(card, text="Keterangan / Catatan", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=6)
        ent_desc = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_desc.insert(0, unit.get("description", "") or "")
        ent_desc.grid(row=3, column=1, sticky="ew", pady=6, ipady=4)

        lbl_loading = tk.Label(card, text="", font=(FONT_NAME, 9, "bold"), fg=COLOR_YELLOW, bg="#ffffff")
        lbl_loading.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(dlg, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=dlg.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Perubahan", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_edit_unit():
            try:
                code = ent_code.get().strip().upper()
                name = ent_name.get().strip()
                symbol = ent_symbol.get().strip()
                desc = ent_desc.get().strip()
                if not code or not name:
                    raise Exception("Kode Satuan dan Nama Satuan wajib diisi!")
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_symbol.configure(state="disabled")
            ent_desc.configure(state="disabled")
            lbl_loading.configure(text="Sedang memperbarui data satuan di database...")

            def _task():
                payload = {
                    "code": code,
                    "name": name,
                    "symbol": symbol,
                    "description": desc
                }
                return api_client.update_unit(unit_id, payload)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Satuan '{name}' ({code}) berhasil diperbarui!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Perubahan")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_symbol.configure(state="normal")
                ent_desc.configure(state="normal")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_edit_unit)
        center_window(dlg, 560, 440, self.winfo_toplevel())

    def _delete_selected_unit(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Satuan", "Pilih satuan yang ingin dihapus!", parent=self)
            return

        unit_id = int(selected[0])
        unit = next((u for u in self.units if u["id"] == unit_id), None)
        unit_name = f"{unit['name']} ({unit['code']})" if unit else f"ID {unit_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menonaktifkan satuan '{unit_name}'?", parent=self):
            try:
                api_client.delete_unit(unit_id)
                messagebox.showinfo("Sukses", f"Satuan '{unit_name}' berhasil dinonaktifkan.", parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)
