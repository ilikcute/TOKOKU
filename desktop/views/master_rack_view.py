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
from desktop.config import client_config
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline
)
from desktop.views.pagination_helper import TablePaginator

class MasterRackView(tk.Frame):
    def __init__(self, parent, main_app):
        super().__init__(parent, bg=BG_MAIN)
        self.main_app = main_app
        self.racks = []

        self._build_ui()

    def _build_ui(self):
        container = tk.Frame(self, bg=BG_MAIN, padx=16, pady=12)
        container.pack(fill="both", expand=True)

        # Header Title Card
        header = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=10, border_width=1, border_color=BORDER_DEFAULT)
        header.pack(fill="x", pady=(0, 12))

        tk.Label(header, text="🗄️ MASTER DATA RAK DISPLAY & GUDANG", font=(FONT_NAME, 12, "bold"), fg=COLOR_CYAN, bg=BG_SURFACE_CARD).pack(side="left", padx=15, pady=12)
        
        btn_refresh = create_btn_secondary(
            header, text="🔄 Segarkan Data", command=self.load_data
        )
        btn_refresh.pack(side="right", padx=15, pady=8)

        # Action Toolbar Card
        bar = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        bar.pack(fill="x", pady=(0, 10))

        tk.Label(bar, text="Cari Rak:", font=(FONT_NAME, 10, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).pack(side="left", padx=(12, 4), pady=8)
        self.ent_search = ctk.CTkEntry(
            bar, placeholder_text="Filter kode/nama/lokasi...", font=(FONT_NAME, 10),
            fg_color=BG_INPUT_FIELD, text_color=TEXT_PRIMARY, placeholder_text_color=TEXT_PLACEHOLDER,
            border_color=BORDER_DEFAULT, corner_radius=6, height=30, width=200
        )
        self.ent_search.pack(side="left", padx=(0, 15))
        self.ent_search.bind("<KeyRelease>", lambda e: self._render_table())
        attach_focus_lifecycle(self.ent_search)

        btn_add = create_btn_success(
            bar, text="+ Tambah Rak Baru", command=self.open_add_rack_dialog
        )
        btn_add.pack(side="left", padx=4)

        btn_del = create_btn_danger(
            bar, text="🗑️ Hapus Rak", command=self._delete_selected_rack
        )
        btn_del.pack(side="left", padx=4)

        # Treeview Card
        tree_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        tree_card.pack(fill="both", expand=True)

        tree_box = tk.Frame(tree_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=12, pady=(12, 4))

        cols = ("no", "code", "name", "type", "desc")
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=13)
        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode Rak")
        self.tree.heading("name", text="Nama Rak")
        self.tree.heading("type", text="Tipe Rak")
        self.tree.heading("desc", text="Keterangan / Lokasi Lorong")

        self.tree.column("no", width=40, anchor="center")
        self.tree.column("code", width=120, anchor="w")
        self.tree.column("name", width=220, anchor="w")
        self.tree.column("type", width=160, anchor="center")
        self.tree.column("desc", width=340, anchor="w")

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll_y.set)

        self.tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.paginator = TablePaginator(tree_card, self._render_table, page_size=15, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY)
        self.paginator.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

    def load_data(self):
        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_racks(store_id=store_id)

        def _update_ui(racks):
            if not racks and racks != []:
                return
            if not self.winfo_exists():
                return
            self.racks = racks
            self._render_table()

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _render_table(self):
        q = self.ent_search.get().strip().lower()
        for row in self.tree.get_children():
            self.tree.delete(row)

        filtered = []
        for r in self.racks:
            if q and q not in r.get("name", "").lower() and q not in r.get("code", "").lower() and q not in (r.get("description") or "").lower():
                continue
            filtered.append(r)

        page_items, start_idx = self.paginator.get_slice(filtered)

        for idx, r in enumerate(page_items):
            type_str = "🛒 Rak Display Toko" if r.get("is_display_rack") else "🏢 Rak Gudang Cadangan"
            self.tree.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r.get("code", "-"),
                r.get("name", "-"),
                type_str,
                r.get("description", "-") or "-"
            ))

    def open_add_rack_dialog(self):
        dlg = tk.Toplevel(self)
        dlg.title("Tambah Rak Display / Gudang")
        dlg.geometry("560x440")
        dlg.resizable(False, False)
        dlg.configure(bg="#009688")
        dlg.transient(self)
        dlg.grab_set()

        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(dlg, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🗄️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Tambah Rak Display / Gudang Baru",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Daftarkan Kode, Lokasi, dan Tipe Rak Penyimpanan Barang",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(dlg, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)

        # Row 0: Kode Rak
        tk.Label(card, text="Kode Rak *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=6)
        ent_code = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_code.grid(row=0, column=1, sticky="ew", pady=6, ipady=4)

        # Row 1: Nama Rak
        tk.Label(card, text="Nama Rak *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=6)
        ent_name = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        ent_name.grid(row=1, column=1, sticky="ew", pady=6, ipady=4)

        # Row 2: Tipe Rak
        tk.Label(card, text="Tipe Rak *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=6)
        cb_type = ttk.Combobox(card, values=["Rak Display Toko", "Rak Gudang Cadangan"], state="readonly")
        cb_type.current(0)
        cb_type.grid(row=2, column=1, sticky="ew", pady=6, ipady=3)

        # Row 3: Keterangan
        tk.Label(card, text="Lokasi / Lorong", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=6)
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
            bottom_bar, text="Simpan Rak", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5
        )
        btn_save.pack(side="right", padx=(0, 8))

        def _submit_rack():
            try:
                code = ent_code.get().strip()
                name = ent_name.get().strip()
                desc = ent_desc.get().strip()
                if not code or not name:
                    raise Exception("Kode dan Nama Rak wajib diisi!")
                is_disp = (cb_type.get() == "Rak Display Toko")
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")
            ent_code.configure(state="disabled")
            ent_name.configure(state="disabled")
            ent_desc.configure(state="disabled")
            cb_type.configure(state="disabled")
            lbl_loading.configure(text="Sedang mendaftarkan rak ke database...")

            def _task():
                return api_client.create_rack(client_config.get("store_id", 1), code, name, is_disp, desc)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                messagebox.showinfo("Sukses", f"Rak '{name}' berhasil didaftarkan!", parent=dlg)
                dlg.destroy()
                self.load_data()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                lbl_loading.configure(text="")
                btn_save.configure(state="normal", text="Simpan Rak")
                ent_code.configure(state="normal")
                ent_name.configure(state="normal")
                ent_desc.configure(state="normal")
                cb_type.configure(state="readonly")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        btn_save.configure(command=_submit_rack)
        center_window(dlg, 560, 440, self.winfo_toplevel())

    def _delete_selected_rack(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo("Pilih Rak", "Pilih rak yang ingin dihapus!", parent=self)
            return

        rack_id = int(selected[0])
        rack = next((r for r in self.racks if r["id"] == rack_id), None)
        rack_name = rack["name"] if rack else f"ID {rack_id}"

        if messagebox.askyesno("Konfirmasi Hapus", f"Anda yakin ingin menghapus rak '{rack_name}'?", parent=self):
            try:
                api_client.delete_rack(rack_id)
                messagebox.showinfo("Sukses", f"Rak '{rack_name}' berhasil dihapus.", parent=self)
                self.load_data()
            except Exception as e:
                messagebox.showerror("Gagal", str(e), parent=self)
