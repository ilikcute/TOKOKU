import tkinter as tk
from tkinter import ttk, messagebox

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window
)
from desktop.config import client_config, save_client_config
from desktop.api_client import api_client, run_in_background

class StoreProfileDialog(tk.Toplevel):
    """
    Dialog CRUD Profil Toko & Cabang (Khusus Role Admin)
    Desain Modern, Menarik, dan Bebas Text Clipping
    """
    def __init__(self, parent, current_user=None, on_saved=None):
        # 1. SECURITY & ACCESS CONTROL CHECK
        user_role = (current_user.get("role") if current_user else "").lower()
        if user_role != "admin":
            messagebox.showwarning(
                "Akses Ditolak",
                "Fitur Pengaturan Profil Toko hanya dapat diakses dan diubah oleh Administrator Sistem (Role Admin).\n\n"
                f"Akun Anda saat ini memiliki hak akses: [{current_user.get('role', 'Tamu') if current_user else 'Belum Login'}].",
                parent=parent
            )
            return

        super().__init__(parent)
        self.current_user = current_user
        self.on_saved = on_saved

        self.title("Pengaturan Profil Toko & Cabang")
        self.geometry("680x600")
        self.minsize(620, 560)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.stores_list = []
        self.selected_store = None

        self._build_ui()
        self._load_stores_data()

        center_window(self, 680, 600, parent)

    def _build_ui(self):
        # 1. HEADER (DEEP TEAL WITH STORE BADGE)
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🏪", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pengaturan Profil Toko & Cabang",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Identitas Resmi Usaha pada Nota Kasir & Sistem POS (Khusus Role Admin)",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card_container = tk.Frame(self, bg="#ffffff", padx=20, pady=16, relief="solid", bd=1)
        card_container.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Grid configuration for fluid responsive width
        card_container.columnconfigure(0, weight=0, minsize=170)
        card_container.columnconfigure(1, weight=1)

        # 0. Selector Toko / Cabang
        tk.Label(
            card_container, text="Pilih Cabang / Toko", font=(FONT_NAME, 10, "bold"),
            fg="#0f172a", bg="#ffffff", anchor="w"
        ).grid(row=0, column=0, sticky="w", pady=(2, 6))

        sel_box = tk.Frame(card_container, bg="#ffffff")
        sel_box.grid(row=0, column=1, sticky="ew", pady=(2, 6))
        sel_box.columnconfigure(0, weight=1)

        self.cb_store_select = ttk.Combobox(sel_box, state="readonly", font=(FONT_NAME, 9))
        self.cb_store_select.grid(row=0, column=0, sticky="ew", padx=(0, 8), ipady=2)
        self.cb_store_select.bind("<<ComboboxSelected>>", self._on_store_selected)

        btn_new_branch = tk.Button(
            sel_box, text="+ Cabang Baru", font=(FONT_NAME, 8, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=2, command=self._reset_to_new_store
        )
        btn_new_branch.grid(row=0, column=1, sticky="e")

        # Divider
        div = tk.Frame(card_container, bg="#e2e8f0", height=1)
        div.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 10))

        # 1. Kode Toko
        tk.Label(
            card_container, text="Kode Cabang / Toko", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=2, column=0, sticky="w", pady=4)
        self.ent_code = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_code.grid(row=2, column=1, sticky="ew", pady=4, ipady=4)

        # 2. Nama Toko
        tk.Label(
            card_container, text="Nama Toko / Usaha", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=3, column=0, sticky="w", pady=4)
        self.ent_name = tk.Entry(
            card_container, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_name.grid(row=3, column=1, sticky="ew", pady=4, ipady=4)

        # 3. Tipe Entitas
        tk.Label(
            card_container, text="Tipe Entitas", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=4, column=0, sticky="w", pady=4)
        self.cb_type = ttk.Combobox(
            card_container, state="readonly", font=(FONT_NAME, 9),
            values=["STORE (Toko Retail)", "WAREHOUSE (Gudang Pusat / DC)"]
        )
        self.cb_type.grid(row=4, column=1, sticky="ew", pady=4, ipady=3)
        self.cb_type.current(0)

        # 4. Alamat Lengkap Toko
        tk.Label(
            card_container, text="Alamat Lengkap Toko", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=5, column=0, sticky="w", pady=4)
        self.ent_address = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_address.grid(row=5, column=1, sticky="ew", pady=4, ipady=4)

        # 5. Nomor Telepon / WA
        tk.Label(
            card_container, text="No. Telepon / WhatsApp", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=6, column=0, sticky="w", pady=4)
        self.ent_phone = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_phone.grid(row=6, column=1, sticky="ew", pady=4, ipady=4)

        # 6. Tagline / Footer Struk Kasir
        tk.Label(
            card_container, text="Footer / Tagline Struk", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=7, column=0, sticky="w", pady=4)
        self.ent_footer = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_footer.grid(row=7, column=1, sticky="ew", pady=4, ipady=4)

        # 7. Status Cabang
        tk.Label(
            card_container, text="Status Operasional", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=8, column=0, sticky="w", pady=4)
        self.cb_status = ttk.Combobox(
            card_container, state="readonly", font=(FONT_NAME, 9),
            values=["Aktif (Beroperasi)", "Nonaktif (Tutup)"]
        )
        self.cb_status.grid(row=8, column=1, sticky="ew", pady=4, ipady=3)
        self.cb_status.current(0)

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Profil Toko", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self._do_save
        )
        btn_save.pack(side="right", padx=(8, 0))

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_cancel.pack(side="right")

    def _load_stores_data(self):
        def _fetch():
            return api_client.get_stores()

        def _on_done(stores):
            if not self.winfo_exists():
                return
            self.stores_list = stores or []
            if self.stores_list:
                vals = [f"{s['id']} - {s['name']} ({s['code']})" for s in self.stores_list]
                self.cb_store_select["values"] = vals
                self.cb_store_select.current(0)
                self._fill_store_form(self.stores_list[0])
            else:
                self._reset_to_new_store()

        run_in_background(_fetch, on_done=_on_done, root=self)

    def _fill_store_form(self, store):
        self.selected_store = store
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, store.get("code", ""))

        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, store.get("name", ""))

        st_type = store.get("type", "STORE")
        self.cb_type.set("WAREHOUSE (Gudang Pusat / DC)" if "WAREHOUSE" in st_type.upper() else "STORE (Toko Retail)")

        self.ent_address.delete(0, "end")
        self.ent_address.insert(0, store.get("address") or "")

        self.ent_phone.delete(0, "end")
        self.ent_phone.insert(0, store.get("phone") or "")

        self.ent_footer.delete(0, "end")
        footer_val = client_config.get("store_footer") or "Terima Kasih Atas Kunjungan Anda"
        self.ent_footer.insert(0, footer_val)

        is_act = store.get("is_active", True)
        self.cb_status.set("Aktif (Beroperasi)" if is_act else "Nonaktif (Tutup)")

    def _reset_to_new_store(self):
        self.selected_store = None
        self.cb_store_select.set("-- Daftarkan Cabang Toko Baru --")
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, f"TKO-{len(self.stores_list)+1:02d}")
        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, "")
        self.cb_type.current(0)
        self.ent_address.delete(0, "end")
        self.ent_phone.delete(0, "end")
        self.ent_footer.delete(0, "end")
        self.ent_footer.insert(0, "Terima Kasih Atas Kunjungan Anda")
        self.cb_status.current(0)
        self.ent_name.focus_set()

    def _on_store_selected(self, event):
        sel_idx = self.cb_store_select.current()
        if 0 <= sel_idx < len(self.stores_list):
            self._fill_store_form(self.stores_list[sel_idx])

    def _do_save(self):
        code = self.ent_code.get().strip().upper()
        name = self.ent_name.get().strip()
        st_type = "WAREHOUSE" if "WAREHOUSE" in self.cb_type.get() else "STORE"
        addr = self.ent_address.get().strip()
        phone = self.ent_phone.get().strip()
        footer = self.ent_footer.get().strip()
        is_active = "Aktif" in self.cb_status.get()

        if not code or not name:
            messagebox.showwarning("Peringatan", "Kode Toko dan Nama Toko wajib diisi!", parent=self)
            return

        payload = {
            "code": code,
            "name": name,
            "type": st_type,
            "address": addr,
            "phone": phone,
            "is_active": is_active
        }

        # Update local config
        client_config["store_name"] = name
        client_config["store_address"] = addr
        client_config["store_phone"] = phone
        client_config["store_footer"] = footer
        save_client_config(client_config)

        if self.selected_store:
            # Update existing store
            def _task():
                return api_client.update_store(self.selected_store["id"], payload)

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Profil Toko '{name}' berhasil diperbarui!", parent=self.master)
                if self.on_saved:
                    self.on_saved(payload)
                self.destroy()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal memperbarui profil toko: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            # Create new store
            def _task():
                return api_client.create_store(payload)

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Cabang Toko baru '{name}' ({code}) berhasil ditambahkan!", parent=self.master)
                if self.on_saved:
                    self.on_saved(payload)
                self.destroy()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal menambahkan cabang toko: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
