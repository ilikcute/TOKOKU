import tkinter as tk
from tkinter import ttk, messagebox
import json

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window
)
from desktop.api_client import api_client, run_in_background

# Master permissions dictionary fallback
DEFAULT_ALL_PERMS = [
    {"key": "pos_access", "label": "Layar Kasir Penjualan POS [F1]", "group": "Penjualan (POS)"},
    {"key": "pos_return", "label": "Retur Penjualan Kasir", "group": "Penjualan (POS)"},
    {"key": "pos_history", "label": "Riwayat Penjualan & Cetak Ulang Struk", "group": "Penjualan (POS)"},
    
    {"key": "shift_open", "label": "Buka Sesi Shift Kasir (Open Shift)", "group": "Sesi Shift Kasir"},
    {"key": "shift_cash_move", "label": "Arus Kas Kasir (Cash Drop / Paid Out)", "group": "Sesi Shift Kasir"},
    {"key": "shift_close", "label": "Tutup Sesi Shift & X-Report", "group": "Sesi Shift Kasir"},
    
    {"key": "master_products", "label": "Master Data Produk & Satuan", "group": "Master Data"},
    {"key": "master_categories", "label": "Master Data Kategori", "group": "Master Data"},
    {"key": "master_racks", "label": "Master Data Rak Display & Gudang", "group": "Master Data"},
    {"key": "master_promos", "label": "Master Promosi & Diskon", "group": "Master Data"},
    
    {"key": "purchase_receipt", "label": "Penerimaan Barang Supplier (Purchase)", "group": "Pembelian"},
    {"key": "purchase_return", "label": "Retur Pembelian ke Supplier", "group": "Pembelian"},
    
    {"key": "inventory_opname", "label": "Koreksi Stok (Stock Opname Fisik)", "group": "Inventori & Stok"},
    {"key": "pricetag_manage", "label": "Antrean Cetak Label Harga (Price Tag)", "group": "Inventori & Stok"},
    
    {"key": "report_sales", "label": "Laporan Omset & Penjualan", "group": "Laporan & EOD"},
    {"key": "report_inventory", "label": "Laporan Saldo & Mutasi Stok Barang", "group": "Laporan & EOD"},
    {"key": "eod_z_report", "label": "Tutup Hari / End of Day (Z-Report)", "group": "Laporan & EOD"},
    
    {"key": "settings_db", "label": "Pengaturan Koneksi Database MySQL", "group": "Pengaturan Sistem"},
    {"key": "settings_rbac", "label": "Manajemen Pengguna & Hak Akses (RBAC)", "group": "Pengaturan Sistem"},
    {"key": "settings_profile", "label": "Pengaturan Profil Toko & Station POS", "group": "Pengaturan Sistem"},
]

# =============================================================================
# 1. DIALOG ATUR HAK AKSES ROLE (CUSTOMIZABLE PERMISSION MATRIX)
# =============================================================================
class RolePermissionDialog(tk.Toplevel):
    def __init__(self, parent, role=None, all_perms=None, on_saved=None):
        super().__init__(parent)
        self.role = role
        self.all_perms = all_perms or DEFAULT_ALL_PERMS
        self.on_saved = on_saved
        self.check_vars = {}

        is_edit = bool(role)
        self.title("Atur Hak Akses Role & Otoritas Form" if is_edit else "Tambah Role Baru")
        self.geometry("640x650")
        self.minsize(600, 580)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        center_window(self, 640, 650, parent)

    def _build_ui(self):
        # Header
        header = tk.Frame(self, bg="#004d40", height=60, padx=16, pady=8)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🛡️", font=(FONT_NAME, 16),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 10))

        title_txt = f"Atur Hak Akses Role: {self.role.get('name', '')}" if self.role else "Tambah Role & Otoritas Baru"
        tk.Label(
            header, text=title_txt, font=(FONT_NAME, 14, "bold"),
            fg="#38bdf8", bg="#004d40"
        ).pack(side="left")

        # Top Info Box (Role Name & Description)
        info_card = tk.Frame(self, bg="#ffffff", padx=16, pady=10, relief="solid", bd=1)
        info_card.pack(fill="x", padx=16, pady=(12, 6))

        tk.Label(info_card, text="Nama Role:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_role_name = tk.Entry(info_card, font=(FONT_NAME, 9, "bold"), bg="#ffffff", fg="#000000", width=24, relief="solid", bd=1)
        self.ent_role_name.grid(row=0, column=1, sticky="w", padx=8, pady=3, ipady=2)
        if self.role:
            self.ent_role_name.insert(0, self.role.get("name", ""))
            if self.role.get("name", "").lower() == "admin":
                self.ent_role_name.configure(state="disabled")

        tk.Label(info_card, text="Deskripsi:", font=(FONT_NAME, 9, "bold"), fg="#0f172a", bg="#ffffff").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_role_desc = tk.Entry(info_card, font=(FONT_NAME, 9), bg="#ffffff", fg="#000000", width=42, relief="solid", bd=1)
        self.ent_role_desc.grid(row=1, column=1, sticky="w", padx=8, pady=3, ipady=2)
        if self.role:
            self.ent_role_desc.insert(0, self.role.get("description", ""))

        # Quick Selection Bar
        quick_bar = tk.Frame(self, bg="#009688", padx=16)
        quick_bar.pack(fill="x", pady=(4, 4))

        tk.Label(quick_bar, text="Daftar Hak Akses Form & Modul:", font=(FONT_NAME, 9, "bold"), fg="#ffffff", bg="#009688").pack(side="left")

        btn_uncheck = tk.Button(
            quick_bar, text="✗ Kosongkan", font=(FONT_NAME, 8),
            bg="#f1f5f9", fg="#0f172a", relief="raised", cursor="hand2", command=self._uncheck_all
        )
        btn_uncheck.pack(side="right", padx=(4, 0), ipady=1)

        btn_check_all = tk.Button(
            quick_bar, text="✓ Pilih Semua", font=(FONT_NAME, 8),
            bg="#f1f5f9", fg="#0f172a", relief="raised", cursor="hand2", command=self._check_all
        )
        btn_check_all.pack(side="right", ipady=1)

        # Scrollable Permissions Checklist
        canvas_card = tk.Frame(self, bg="#ffffff", relief="solid", bd=1)
        canvas_card.pack(fill="both", expand=True, padx=16, pady=(4, 10))

        canvas = tk.Canvas(canvas_card, bg="#ffffff", highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_card, orient="vertical", command=canvas.yview)
        scroll_content = tk.Frame(canvas, bg="#ffffff", padx=14, pady=10)

        scroll_content.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas_window = canvas.create_window((0, 0), window=scroll_content, anchor="nw")

        def _on_c_config(event):
            canvas.itemconfig(canvas_window, width=event.width)

        canvas.bind("<Configure>", _on_c_config)
        canvas.configure(yscrollcommand=scrollbar.set)

        # Mousewheel
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Group permissions
        groups = {}
        for p in self.all_perms:
            g = p.get("group", "Lain-lain")
            if g not in groups:
                groups[g] = []
            groups[g].append(p)

        active_perms = set(self.role.get("permissions", [])) if self.role else set()

        for g_name, items in groups.items():
            g_frame = tk.LabelFrame(
                scroll_content, text=f" {g_name} ", font=(FONT_NAME, 9, "bold"),
                fg="#004d40", bg="#ffffff", padx=10, pady=6
            )
            g_frame.pack(fill="x", pady=5)

            for item in items:
                k = item["key"]
                lbl_txt = item["label"]
                var = tk.BooleanVar(value=(k in active_perms))
                self.check_vars[k] = var

                cb = tk.Checkbutton(
                    g_frame, text=lbl_txt, variable=var, font=(FONT_NAME, 9),
                    bg="#ffffff", fg="#0f172a", activebackground="#ffffff", activeforeground="#0f172a",
                    anchor="w"
                )
                cb.pack(fill="x", pady=2)

        # Bottom Buttons
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Hak Akses", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="raised", cursor="hand2", padx=14, pady=4, command=self._do_save
        )
        btn_save.pack(side="right", padx=(8, 0))

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#e0e0e0", fg="#000000", activebackground="#d6d3d1",
            relief="raised", cursor="hand2", padx=14, pady=4, command=self.destroy
        )
        btn_cancel.pack(side="right")

    def _check_all(self):
        for v in self.check_vars.values():
            v.set(True)

    def _uncheck_all(self):
        for v in self.check_vars.values():
            v.set(False)

    def _do_save(self):
        r_name = self.ent_role_name.get().strip()
        r_desc = self.ent_role_desc.get().strip()

        if not r_name:
            messagebox.showwarning("Peringatan", "Nama Role wajib diisi!", parent=self)
            return

        selected_perms = [k for k, v in self.check_vars.items() if v.get()]

        payload = {
            "name": r_name,
            "description": r_desc,
            "permissions": selected_perms
        }

        if self.role:
            def _task():
                return api_client.update_role(self.role["id"], payload)

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Hak akses role '{r_name}' berhasil disimpan!", parent=self.master)
                if self.on_saved:
                    self.on_saved()
                self.destroy()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal menyimpan hak akses role: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            def _task():
                return api_client.create_role(payload)

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Role '{r_name}' dengan hak akses terpilih berhasil dibuat!", parent=self.master)
                if self.on_saved:
                    self.on_saved()
                self.destroy()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal membuat role baru: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# 2. MODAL DIALOG: FORM TAMBAH / EDIT PENGGUNA
# =============================================================================
class UserFormDialog(tk.Toplevel):
    def __init__(self, parent, user=None, roles=None, stores=None, on_saved=None):
        super().__init__(parent)
        self.user = user
        self.roles = roles or []
        self.stores = stores or []
        self.on_saved = on_saved

        is_edit = bool(user)
        self.title("Edit Pengguna" if is_edit else "Tambah Pengguna Baru")
        self.geometry("520x540")
        self.minsize(500, 520)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        center_window(self, 520, 540, parent)

    def _build_ui(self):
        # 1. HEADER (DEEP TEAL WITH BADGE)
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="👤", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        title_txt = "Edit Data Pengguna" if self.user else "Tambah Pengguna Baru"
        tk.Label(
            title_box, text=title_txt, font=(FONT_NAME, 14, "bold"),
            fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Atur Kredensial Login, Role Hak Akses, & Lokasi Toko",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card = tk.Frame(self, bg="#ffffff", padx=22, pady=16, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # 1. Username
        tk.Label(card, text="Username *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=0, column=0, sticky="w", pady=4)
        self.ent_username = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", width=28, relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_username.grid(row=0, column=1, sticky="w", padx=6, pady=4, ipady=3)
        if self.user:
            self.ent_username.insert(0, self.user.get("username", ""))
            self.ent_username.configure(state="disabled")

        # 2. Password
        pwd_lbl = "Password Baru" if self.user else "Password *"
        tk.Label(card, text=pwd_lbl, font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=1, column=0, sticky="w", pady=4)
        self.ent_password = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", width=28, relief="solid", bd=1, show="*", highlightthickness=1, highlightcolor="#0284c7")
        self.ent_password.grid(row=1, column=1, sticky="w", padx=6, pady=4, ipady=3)
        if self.user:
            tk.Label(card, text="*Kosongkan jika tidak ingin mengubah password", font=(FONT_NAME, 8, "italic"), fg="#64748b", bg="#ffffff").grid(row=2, column=1, sticky="w", padx=6)

        # 3. Nama Lengkap
        row_offset = 3 if self.user else 2
        tk.Label(card, text="Nama Lengkap *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=row_offset, column=0, sticky="w", pady=4)
        self.ent_fullname = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", width=28, relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_fullname.grid(row=row_offset, column=1, sticky="w", padx=6, pady=4, ipady=3)
        if self.user:
            self.ent_fullname.insert(0, self.user.get("full_name", ""))

        # 4. Email
        tk.Label(card, text="Email", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=row_offset+1, column=0, sticky="w", pady=4)
        self.ent_email = tk.Entry(card, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a", width=28, relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_email.grid(row=row_offset+1, column=1, sticky="w", padx=6, pady=4, ipady=3)
        if self.user and self.user.get("email"):
            self.ent_email.insert(0, self.user.get("email", ""))

        # 5. Role / Hak Akses
        tk.Label(card, text="Hak Akses (Role) *", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=row_offset+2, column=0, sticky="w", pady=4)
        self.cb_role = ttk.Combobox(card, state="readonly", width=26)
        self.cb_role.grid(row=row_offset+2, column=1, sticky="w", padx=6, pady=4, ipady=3)

        role_names = [r["name"] for r in self.roles] if self.roles else ["Admin", "Supervisor", "Cashier", "Warehouse"]
        self.cb_role["values"] = role_names
        if self.user:
            curr_role = self.user.get("role_name", "")
            if curr_role in role_names:
                self.cb_role.set(curr_role)
            else:
                self.cb_role.current(0)
        else:
            self.cb_role.current(2 if len(role_names) > 2 else 0)

        # 6. Cabang Toko
        tk.Label(card, text="Cabang Toko", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=row_offset+3, column=0, sticky="w", pady=4)
        self.cb_store = ttk.Combobox(card, state="readonly", width=26)
        self.cb_store.grid(row=row_offset+3, column=1, sticky="w", padx=6, pady=4, ipady=3)

        store_vals = ["Semua Cabang (Pusat)"] + [f"{s['id']} - {s['name']}" for s in self.stores]
        self.cb_store["values"] = store_vals
        if self.user and self.user.get("store_id"):
            matched = False
            for val in store_vals:
                if val.startswith(f"{self.user['store_id']} -"):
                    self.cb_store.set(val)
                    matched = True
                    break
            if not matched:
                self.cb_store.current(0)
        else:
            self.cb_store.current(0)

        # 7. Status Akun
        if self.user:
            tk.Label(card, text="Status Akun", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff", anchor="w", width=16).grid(row=row_offset+4, column=0, sticky="w", pady=4)
            self.cb_status = ttk.Combobox(card, state="readonly", width=26, values=["Aktif", "Nonaktif"])
            self.cb_status.grid(row=row_offset+4, column=1, sticky="w", padx=6, pady=4, ipady=3)
            self.cb_status.set("Aktif" if self.user.get("is_active", True) else "Nonaktif")

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Pengguna", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self._do_save
        )
        btn_save.pack(side="right", padx=(0, 8))

    def _do_save(self):
        u_name = self.ent_username.get().strip()
        pwd = self.ent_password.get().strip()
        fullname = self.ent_fullname.get().strip()
        email = self.ent_email.get().strip() or None
        sel_role_name = self.cb_role.get().strip()

        if not u_name or not fullname:
            messagebox.showwarning("Peringatan", "Username dan Nama Lengkap wajib diisi!", parent=self)
            return

        if not self.user and not pwd:
            messagebox.showwarning("Peringatan", "Password wajib diisi untuk pengguna baru!", parent=self)
            return

        # Find role_id
        role_id = 1
        for r in self.roles:
            if r["name"] == sel_role_name:
                role_id = r["id"]
                break

        # Find store_id
        sel_store = self.cb_store.get()
        store_id = None
        if sel_store and not sel_store.startswith("Semua Cabang"):
            try:
                store_id = int(sel_store.split(" - ")[0])
            except Exception:
                pass

        if self.user:
            # Edit mode
            is_act = self.cb_status.get() == "Aktif" if hasattr(self, "cb_status") else True
            payload = {
                "full_name": fullname,
                "email": email,
                "role_id": role_id,
                "warehouse_store_id": store_id,
                "is_active": is_act
            }
            if pwd:
                payload["password"] = pwd

            def _task():
                return api_client.update_user(self.user["id"], payload)

            def _on_done(res):
                messagebox.showinfo("Sukses", "Data pengguna berhasil diperbarui!", parent=self.master)
                if self.on_saved:
                    self.on_saved()
                self.destroy()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal memperbarui pengguna: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            # Create mode
            payload = {
                "username": u_name,
                "password": pwd,
                "full_name": fullname,
                "email": email,
                "role_id": role_id,
                "warehouse_store_id": store_id
            }

            def _task():
                return api_client.create_user(payload)

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Pengguna '{u_name}' berhasil didaftarkan!", parent=self.master)
                if self.on_saved:
                    self.on_saved()
                self.destroy()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal membuat pengguna: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# 3. MAIN RBAC DIALOG WITH DYNAMIC USER & ROLE PERMISSION MANAGEMENT
# =============================================================================
class RBACDialog(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Manajemen Pengguna & Hak Akses (RBAC)")
        self.geometry("1040x660")
        self.minsize(980, 600)
        self.configure(bg=BG_MAIN_CANVAS)
        self.transient(parent)
        self.grab_set()

        self.users = []
        self.roles = []
        self.stores = []
        self.all_permissions = DEFAULT_ALL_PERMS

        self._build_ui()
        self._load_initial_data()

        center_window(self, 1040, 660, parent)

    def _build_ui(self):
        # 1. HEADER
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🛡️", font=(FONT_NAME, 20),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 12))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Manajemen Hak Akses & Pengguna (RBAC)",
            font=(FONT_NAME, 17, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Role-Based Access Control • Pengaturan Otoritas, Pembuatan Role Baru & Kustomisasi Akses Form",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. NOTEBOOK (TAB 1: DAFTAR PENGGUNA, TAB 2: PENGATURAN ROLE & HAK AKSES)
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=10)

        # --- TAB 1: DAFTAR PENGGUNA ---
        tab_users = tk.Frame(self.notebook, bg="#ffffff", padx=12, pady=10)
        self.notebook.add(tab_users, text="Daftar Pengguna Sistem")

        # Users Toolbar
        u_toolbar = tk.Frame(tab_users, bg="#ffffff", pady=6)
        u_toolbar.pack(fill="x", side="top")

        btn_add_u = tk.Button(
            u_toolbar, text="+ Tambah Pengguna Baru", font=(FONT_NAME, 9, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._open_add_user_dialog
        )
        btn_add_u.pack(side="left", padx=(0, 8))

        btn_edit_u = tk.Button(
            u_toolbar, text="Edit Pengguna", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._open_edit_user_dialog
        )
        btn_edit_u.pack(side="left", padx=(0, 8))

        btn_del_u = tk.Button(
            u_toolbar, text="Hapus Pengguna", font=(FONT_NAME, 9, "bold"),
            bg="#dc2626", fg="#ffffff", activebackground="#b91c1c", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._do_delete_user
        )
        btn_del_u.pack(side="left", padx=(0, 8))

        btn_refresh_u = tk.Button(
            u_toolbar, text="Segarkan Data", font=(FONT_NAME, 9, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._load_users
        )
        btn_refresh_u.pack(side="left", padx=(0, 8))

        # Users Table
        u_tree_frame = tk.Frame(tab_users, bg="#ffffff")
        u_tree_frame.pack(fill="both", expand=True, pady=(6, 0))

        cols = ("no", "username", "fullname", "role", "store", "email", "status")
        self.tree_users = ttk.Treeview(u_tree_frame, columns=cols, show="headings", height=13)

        self.tree_users.heading("no", text="No.", anchor="center")
        self.tree_users.heading("username", text="Username", anchor="w")
        self.tree_users.heading("fullname", text="Nama Lengkap", anchor="w")
        self.tree_users.heading("role", text="Hak Akses (Role)", anchor="w")
        self.tree_users.heading("store", text="Cabang Toko", anchor="w")
        self.tree_users.heading("email", text="Email", anchor="w")
        self.tree_users.heading("status", text="Status", anchor="center")

        self.tree_users.column("no", width=38, anchor="center")
        self.tree_users.column("username", width=120, anchor="w")
        self.tree_users.column("fullname", width=180, anchor="w")
        self.tree_users.column("role", width=140, anchor="w")
        self.tree_users.column("store", width=180, anchor="w")
        self.tree_users.column("email", width=160, anchor="w")
        self.tree_users.column("status", width=90, anchor="center")

        scroll_u_y = ttk.Scrollbar(u_tree_frame, orient="vertical", command=self.tree_users.yview)
        self.tree_users.configure(yscrollcommand=scroll_u_y.set)

        self.tree_users.pack(side="left", fill="both", expand=True)
        scroll_u_y.pack(side="right", fill="y")
        self.tree_users.bind("<Double-1>", lambda e: self._open_edit_user_dialog())

        from desktop.views.pagination_helper import TablePaginator
        self.paginator_users = TablePaginator(tab_users, self._render_users_table, page_size=15, bg="#ffffff")
        self.paginator_users.pack(fill="x", side="bottom", pady=(6, 0))

        # --- TAB 2: PENGATURAN ROLE & HAK AKSES ---
        tab_roles = tk.Frame(self.notebook, bg="#ffffff", padx=12, pady=10)
        self.notebook.add(tab_roles, text="Pengaturan Hak Akses Role (RBAC)")

        # Role Actions Toolbar
        r_toolbar = tk.Frame(tab_roles, bg="#ffffff", pady=6)
        r_toolbar.pack(fill="x", side="top")

        btn_add_r = tk.Button(
            r_toolbar, text="+ Tambah Role Baru", font=(FONT_NAME, 9, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._open_add_role_dialog
        )
        btn_add_r.pack(side="left", padx=(0, 8))

        btn_edit_r = tk.Button(
            r_toolbar, text="✏️ Atur Hak Akses Role", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._open_edit_role_dialog
        )
        btn_edit_r.pack(side="left", padx=(0, 8))

        btn_del_r = tk.Button(
            r_toolbar, text="Hapus Role", font=(FONT_NAME, 9, "bold"),
            bg="#dc2626", fg="#ffffff", activebackground="#b91c1c", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._do_delete_role
        )
        btn_del_r.pack(side="left", padx=(0, 8))

        btn_refresh_r = tk.Button(
            r_toolbar, text="Segarkan Role", font=(FONT_NAME, 9, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._load_roles
        )
        btn_refresh_r.pack(side="left", padx=(0, 8))

        # Role Table Frame
        r_tree_frame = tk.Frame(tab_roles, bg="#ffffff")
        r_tree_frame.pack(fill="both", expand=True, pady=(6, 0))

        r_cols = ("no", "name", "desc", "perms_count", "summary")
        self.tree_roles = ttk.Treeview(r_tree_frame, columns=r_cols, show="headings", height=13)

        self.tree_roles.heading("no", text="No.", anchor="center")
        self.tree_roles.heading("name", text="Nama Role", anchor="w")
        self.tree_roles.heading("desc", text="Deskripsi Role", anchor="w")
        self.tree_roles.heading("perms_count", text="Jml Hak Akses", anchor="center")
        self.tree_roles.heading("summary", text="Ringkasan Otoritas Modul", anchor="w")

        self.tree_roles.column("no", width=38, anchor="center")
        self.tree_roles.column("name", width=140, anchor="w")
        self.tree_roles.column("desc", width=250, anchor="w")
        self.tree_roles.column("perms_count", width=110, anchor="center")
        self.tree_roles.column("summary", width=420, anchor="w")

        scroll_r_y = ttk.Scrollbar(r_tree_frame, orient="vertical", command=self.tree_roles.yview)
        self.tree_roles.configure(yscrollcommand=scroll_r_y.set)

        self.tree_roles.pack(side="left", fill="both", expand=True)
        scroll_r_y.pack(side="right", fill="y")
        self.tree_roles.bind("<Double-1>", lambda e: self._open_edit_role_dialog())

        self.paginator_roles = TablePaginator(tab_roles, self._render_roles_table, page_size=15, bg="#ffffff")
        self.paginator_roles.pack(fill="x", side="bottom", pady=(6, 0))

    # =========================================================================
    # DATA LOADER & USER ACTIONS
    # =========================================================================
    def _load_initial_data(self):
        def _fetch():
            perms = api_client.get_available_permissions()
            roles = api_client.get_roles()
            stores = api_client.get_stores()
            users = api_client.get_users()
            return {"perms": perms, "roles": roles, "stores": stores, "users": users}

        def _on_done(data):
            if not self.winfo_exists():
                return
            if data.get("perms"):
                self.all_permissions = data["perms"]
            self.roles = data.get("roles", [])
            self.stores = data.get("stores", [])
            self.users = data.get("users", [])
            self._render_users_table()
            self._render_roles_table()

        def _on_err(e):
            print(f"Error load RBAC data: {e}")

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _load_users(self):
        def _fetch():
            return api_client.get_users()

        def _on_done(users):
            if not self.winfo_exists():
                return
            self.users = users or []
            self._render_users_table()

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _load_roles(self):
        def _fetch():
            return api_client.get_roles()

        def _on_done(roles):
            if not self.winfo_exists():
                return
            self.roles = roles or []
            self._render_roles_table()

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _render_users_table(self):
        for item in self.tree_users.get_children():
            self.tree_users.delete(item)

        page_items, start_idx = self.paginator_users.get_slice(self.users)

        for idx, u in enumerate(page_items):
            status_txt = "Aktif" if u.get("is_active", True) else "Nonaktif"
            role_txt = u.get("role_name", "-")

            self.tree_users.insert("", "end", iid=str(u["id"]), values=(
                start_idx + idx + 1,
                u.get("username"),
                u.get("full_name"),
                role_txt,
                u.get("store_name", "Semua Cabang"),
                u.get("email") or "-",
                status_txt
            ))

    def _render_roles_table(self):
        for item in self.tree_roles.get_children():
            self.tree_roles.delete(item)

        page_items, start_idx = self.paginator_roles.get_slice(self.roles)

        for idx, r in enumerate(page_items):
            perms = r.get("permissions") or []
            total_avail = len(self.all_permissions)
            count_str = f"{len(perms)} / {total_avail} Akses"

            # Create quick summary string
            labels = []
            for k in perms[:4]:
                for p in self.all_permissions:
                    if p.get("key") == k:
                        clean_label = p.get("label", "").split("[")[0].strip()
                        labels.append(clean_label)
                        break
            summary_txt = ", ".join(labels)
            if len(perms) > 4:
                summary_txt += f" (+{len(perms)-4} modul lainnya...)"
            elif not perms:
                summary_txt = "Belum ada hak akses form yang diizinkan"

            self.tree_roles.insert("", "end", iid=str(r["id"]), values=(
                start_idx + idx + 1,
                r.get("name"),
                r.get("description", "-") or "-",
                count_str,
                summary_txt
            ))

    def _get_selected_user(self):
        sel = self.tree_users.selection()
        if not sel:
            messagebox.showwarning("Pilih Pengguna", "Silakan pilih salah satu pengguna dari tabel terlebih dahulu!", parent=self)
            return None
        user_id = int(sel[0])
        for u in self.users:
            if u["id"] == user_id:
                return u
        return None

    def _get_selected_role(self):
        sel = self.tree_roles.selection()
        if not sel:
            messagebox.showwarning("Pilih Role", "Silakan pilih salah satu role dari tabel terlebih dahulu!", parent=self)
            return None
        role_id = int(sel[0])
        for r in self.roles:
            if r["id"] == role_id:
                return r
        return None

    def _open_add_user_dialog(self):
        UserFormDialog(self, user=None, roles=self.roles, stores=self.stores, on_saved=self._load_users)

    def _open_edit_user_dialog(self):
        user = self._get_selected_user()
        if user:
            UserFormDialog(self, user=user, roles=self.roles, stores=self.stores, on_saved=self._load_users)

    def _do_delete_user(self):
        user = self._get_selected_user()
        if not user:
            return

        if user["username"].lower() == "admin":
            messagebox.showerror("Dilarang", "Akun Super Admin utama 'admin' tidak dapat dihapus!", parent=self)
            return

        if messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Anda yakin ingin menghapus pengguna '{user['username']}' ({user['full_name']})?",
            parent=self
        ):
            def _task():
                return api_client.delete_user(user["id"])

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Pengguna '{user['username']}' berhasil dihapus!", parent=self)
                self._load_users()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal menghapus pengguna: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    # =========================================================================
    # ROLE MANAGEMENT & CUSTOM PERMISSION CRUD ACTIONS
    # =========================================================================
    def _open_add_role_dialog(self):
        RolePermissionDialog(self, role=None, all_perms=self.all_permissions, on_saved=self._load_roles)

    def _open_edit_role_dialog(self):
        role = self._get_selected_role()
        if role:
            RolePermissionDialog(self, role=role, all_perms=self.all_permissions, on_saved=self._load_roles)

    def _do_delete_role(self):
        role = self._get_selected_role()
        if not role:
            return

        if role["name"].lower() == "admin":
            messagebox.showerror("Dilarang", "Role Super Admin utama 'Admin' tidak dapat dihapus!", parent=self)
            return

        if messagebox.askyesno(
            "Konfirmasi Hapus Role",
            f"Anda yakin ingin menghapus role '{role['name']}'?",
            parent=self
        ):
            def _task():
                return api_client.delete_role(role["id"])

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Role '{role['name']}' berhasil dihapus!", parent=self)
                self._load_roles()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal menghapus role: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
