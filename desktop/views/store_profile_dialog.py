import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import base64
import io
from PIL import Image, ImageTk

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_STATUS_BAR,
    BORDER_FOCUS,
    COLOR_GREEN,
    COLOR_RED,
    TEXT_MUTED,
    TEXT_PRIMARY,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL
from desktop.spacing import (
    SP_0,
    SP_12,
    SP_2,
    SP_20,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.config import client_config, save_client_config
from desktop.api_client import api_client, run_in_background
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_save, create_btn_add, create_btn_outline


class MultilineEntry(tk.Text):
    """
    Text Area multi-baris yang kompatibel 100% dengan antarmuka tk.Entry (get, delete, insert)
    dan mendukung navigasi keyboard Tab / Shift-Tab secara alami.
    """
    def __init__(self, master=None, **kwargs):
        super().__init__(master, **kwargs)
        self.bind("<Tab>", self._focus_next)
        self.bind("<Shift-Tab>", self._focus_prev)

    def _focus_next(self, event):
        event.widget.tk_focusNext().focus()
        return "break"

    def _focus_prev(self, event):
        event.widget.tk_focusPrev().focus()
        return "break"

    def delete(self, first, last=None):
        if first == 0 or first == "0":
            first = "1.0"
        if last is None or last == "end" or last == tk.END:
            last = "end"
        super().delete(first, last)

    def insert(self, index, chars, *args):
        if index == 0 or index == "0":
            index = "1.0"
        elif index == "end" or index == tk.END:
            index = "end"
        super().insert(index, chars, *args)

    def get(self, first=None, last=None):
        if first is None:
            return super().get("1.0", "end-1c")
        if first == 0 or first == "0":
            first = "1.0"
        if last is None or last == "end" or last == tk.END:
            last = "end-1c"
        return super().get(first, last)


class StoreProfileDialog(StandardModal):
    """
    ⚡ Modern StandardModal: Dialog Profil Toko & Cabang (Khusus Role Admin)
    Desain Lega 1-Kolom Penuh, Text Area Alamat Multi-Baris, Jarak Tombol Proporsional.
    """
    def __init__(self, parent, current_user=None, on_saved=None):
        # 1. SECURITY & ACCESS CONTROL CHECK (utamakan RBAC permissions bila tersedia)
        user_role = (current_user.get("role") if current_user else "").strip().lower()
        user_perms = current_user.get("permissions") if isinstance(current_user, dict) else None
        if isinstance(user_perms, list):
            has_access = (user_role == "admin") or ("*" in user_perms) or ("settings_profile" in user_perms)
        else:
            has_access = (user_role == "admin")
        if not has_access:
            messagebox.showwarning(
                "Akses Ditolak",
                "Fitur Pengaturan Profil Toko hanya dapat diakses dan diubah oleh akun dengan hak akses Profil Toko (Role Admin / settings_profile).\n\n"
                f"Akun Anda saat ini memiliki hak akses: [{current_user.get('role', 'Tamu') if current_user else 'Belum Login'}].",
                parent=parent
            )
            return

        super().__init__(
            parent,
            title="Pengaturan Profil Toko & Cabang",
            subtitle="Kelola identitas toko/cabang, alamat, kontak WhatsApp, QRIS statis, auto-draft PO, dan logo struk.",
            width=700,
            height=645,
            icon_symbol="",
            resizable=True
        )
        self.current_user = current_user
        self.on_saved = on_saved

        self.stores_list = []
        self.selected_store = None
        self.current_logo_data = ""
        self._preview_img_ref = None

        self._build_ui()
        self._load_stores_data()

    def _build_ui(self):
        # MAIN CARD CONTAINER (Lega 1-Kolom Penuh & Jarak Bawah Proporsional)
        card_container = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_20, pady=SP_12)
        card_container.pack(fill="both", expand=True)

        # Grid configuration for fluid responsive width
        card_container.columnconfigure(0, weight=0, minsize=170)
        card_container.columnconfigure(1, weight=1)

        # 0. Selector Toko / Cabang
        tk.Label(
            card_container, text="Pilih Cabang / Toko", font=FONT_EMPHASIS,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=0, column=0, sticky="w", pady=(SP_2, SP_6))

        sel_box = tk.Frame(card_container, bg=BG_MODAL_CARD)
        sel_box.grid(row=0, column=1, sticky="ew", pady=(SP_2, SP_6))
        sel_box.columnconfigure(0, weight=1)

        self.cb_store_select = ttk.Combobox(sel_box, state="readonly", font=FONT_CAPTION)
        self.cb_store_select.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8), ipady=2)
        self.cb_store_select.bind("<<ComboboxSelected>>", self._on_store_selected)

        btn_new_branch = create_btn_add(
            sel_box, text="+ Cabang Baru", size="sm", command=self._reset_to_new_store
        )
        btn_new_branch.grid(row=0, column=1, sticky="e")

        # Divider
        div = tk.Frame(card_container, bg=BG_STATUS_BAR, height=1)
        div.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(SP_4, SP_8))

        # 1. Kode Toko
        tk.Label(
            card_container, text="Kode Cabang / Toko", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=2, column=0, sticky="w", pady=SP_4)
        self.ent_code = tk.Entry(
            card_container, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_code.grid(row=2, column=1, sticky="ew", pady=SP_4, ipady=3)

        # 2. Nama Toko
        tk.Label(
            card_container, text="Nama Toko / Usaha", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=3, column=0, sticky="w", pady=SP_4)
        self.ent_name = tk.Entry(
            card_container, font=FONT_EMPHASIS, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_name.grid(row=3, column=1, sticky="ew", pady=SP_4, ipady=3)

        # 3. Tipe Entitas
        tk.Label(
            card_container, text="Tipe Entitas", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=4, column=0, sticky="w", pady=SP_4)
        self.cb_type = ttk.Combobox(
            card_container, state="readonly", font=FONT_CAPTION,
            values=["STORE (Toko Retail)", "WAREHOUSE (Gudang Pusat / DC)"]
        )
        self.cb_type.grid(row=4, column=1, sticky="ew", pady=SP_4, ipady=3)
        self.cb_type.current(0)

        # 4. Alamat Lengkap Toko (Text Area 2 baris kebawah agar muat panjang)
        tk.Label(
            card_container, text="Alamat Lengkap Toko", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=5, column=0, sticky="nw", pady=(SP_6, SP_4))
        self.ent_address = MultilineEntry(
            card_container, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS,
            height=2, wrap="word"
        )
        self.ent_address.grid(row=5, column=1, sticky="ew", pady=SP_4)

        # 5. Nomor Telepon / WA
        tk.Label(
            card_container, text="No. Telepon / WhatsApp", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=6, column=0, sticky="w", pady=SP_4)
        self.ent_phone = tk.Entry(
            card_container, font=FONT_BODY, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS
        )
        self.ent_phone.grid(row=6, column=1, sticky="ew", pady=SP_4, ipady=3)

        # 6. Status Cabang
        tk.Label(
            card_container, text="Status Operasional", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=7, column=0, sticky="w", pady=SP_4)
        self.cb_status = ttk.Combobox(
            card_container, state="readonly", font=FONT_CAPTION,
            values=["Aktif (Beroperasi)", "Nonaktif (Tutup)"]
        )
        self.cb_status.grid(row=7, column=1, sticky="ew", pady=SP_4, ipady=3)
        self.cb_status.current(0)
        if hasattr(self, "var_auto_draft_po"):
            self.var_auto_draft_po.set(False)
        if hasattr(self, "cb_rop_window"):
            self.cb_rop_window.current(0)

        # 7. QRIS Statis Toko (EMVCo String Opsional)
        tk.Label(
            card_container, text="QRIS Statis Toko (EMVCo)", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=8, column=0, sticky="nw", pady=(SP_6, SP_4))

        qris_box = tk.Frame(card_container, bg=BG_MODAL_CARD)
        qris_box.grid(row=8, column=1, sticky="ew", pady=SP_4)
        qris_box.columnconfigure(0, weight=1)

        self.ent_qris_static = MultilineEntry(
            qris_box, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS,
            height=2, wrap="char"
        )
        self.ent_qris_static.grid(row=0, column=0, sticky="ew")
        self.ent_qris_static.bind("<KeyRelease>", lambda e: self._validate_qris_preview())

        self.lbl_qris_status = tk.Label(
            qris_box,
            text="Opsional: tempel string QRIS statis resmi toko (diawali 000201...) agar QR kasir bisa di-scan.",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        )
        self.lbl_qris_status.grid(row=1, column=0, sticky="w", pady=(SP_2, SP_0))

        # 8. Smart ROP & Auto Draft PO pasca-EOD
        tk.Label(
            card_container, text="Auto Draft PO (EOD)", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=9, column=0, sticky="w", pady=SP_4)

        rop_box = tk.Frame(card_container, bg=BG_MODAL_CARD)
        rop_box.grid(row=9, column=1, sticky="ew", pady=SP_4)
        self.var_auto_draft_po = tk.BooleanVar(value=False)
        self.chk_auto_draft_po = ttk.Checkbutton(
            rop_box,
            text="Buat Draft PO otomatis tiap Tutup Hari (EOD)",
            variable=self.var_auto_draft_po,
        )
        self.chk_auto_draft_po.pack(side="left", padx=(SP_0, SP_12))

        tk.Label(
            rop_box, text="Moving Avg:", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MODAL_CARD
        ).pack(side="left", padx=(SP_0, SP_4))
        self.cb_rop_window = ttk.Combobox(
            rop_box, state="readonly", font=FONT_CAPTION, width=10,
            values=["30 Hari", "14 Hari"]
        )
        self.cb_rop_window.current(0)
        self.cb_rop_window.pack(side="left")

        # 9. Logo Toko (Header)
        tk.Label(
            card_container, text="Logo Toko (Header)", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=10, column=0, sticky="w", pady=SP_4)

        logo_box = tk.Frame(card_container, bg=BG_MODAL_CARD)
        logo_box.grid(row=10, column=1, sticky="w", pady=SP_4)

        self.lbl_logo_preview = tk.Label(
            logo_box, text="Belum Ada Logo", font=FONT_CAPTION, fg=TEXT_MUTED,
            bg=BG_INPUT_MUTED, width=16, height=2, relief="solid", bd=1
        )
        self.lbl_logo_preview.pack(side="left", padx=(SP_0, SP_8))

        btn_choose = create_btn_outline(
            logo_box, text="Pilih Gambar Logo...", size="sm", command=self._choose_logo
        )
        btn_choose.pack(side="left", padx=(SP_0, SP_6))

        btn_remove = create_btn_outline(
            logo_box, text="Hapus Logo", size="sm", command=self._remove_logo
        )
        btn_remove.pack(side="left")

        # ACTION BUTTON IN BOTTOM BAR
        self.btn_save = create_btn_save(
            self.bottom_bar, text="Simpan Profil Toko", size="sm", command=self._do_save
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))

    def _choose_logo(self):
        file_path = filedialog.askopenfilename(
            parent=self,
            title="Pilih Gambar Logo Toko",
            filetypes=[
                ("File Gambar", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("Semua File", "*.*")
            ]
        )
        if not file_path:
            return
        try:
            with Image.open(file_path) as img:
                img = img.convert("RGBA")
                # Thumbnail proporsional maks 240x120 agar ukuran string base64 tetap hemat
                img.thumbnail((240, 120), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                img.save(buf, format="PNG", optimize=True)
                b64_str = base64.b64encode(buf.getvalue()).decode("ascii")
                self.current_logo_data = f"data:image/png;base64,{b64_str}"
                self._update_logo_preview()
        except Exception as e:
            messagebox.showerror("Format Tidak Didukung", f"Gagal membaca file gambar:\n{e}", parent=self)

    def _remove_logo(self):
        self.current_logo_data = ""
        self._update_logo_preview()

    def _update_logo_preview(self):
        if not hasattr(self, "lbl_logo_preview"):
            return
        if self.current_logo_data:
            try:
                raw_b64 = self.current_logo_data
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]
                img_data = base64.b64decode(raw_b64)
                img = Image.open(io.BytesIO(img_data))
                img.thumbnail((110, 36), Image.Resampling.LANCZOS)
                # master=self: pakai interpreter dialog, bukan default root global
                # (bisa menunjuk root milik modul lain saat suite berjalan).
                self._preview_img_ref = ImageTk.PhotoImage(img, master=self)
                self.lbl_logo_preview.configure(image=self._preview_img_ref, text="")
                return
            except Exception:
                pass
        self._preview_img_ref = None
        self.lbl_logo_preview.configure(image="", text="Belum Ada Logo")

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
                station_store_id = int(client_config.get("store_id", 1) or 1)
                default_idx = 0
                for i, s in enumerate(self.stores_list):
                    if s.get("id") == station_store_id:
                        default_idx = i
                        break
                self.cb_store_select.current(default_idx)
                self._fill_store_form(self.stores_list[default_idx])
            else:
                self._reset_to_new_store()

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Memuat Profil", f"Gagal memuat profil toko/cabang:\n{err}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_error, root=self)

    def _validate_qris_preview(self):
        if not hasattr(self, "lbl_qris_status") or not hasattr(self, "ent_qris_static"):
            return
        raw = self.ent_qris_static.get().strip()
        if not raw:
            self.lbl_qris_status.configure(
                text="Opsional: tempel string QRIS statis resmi toko (diawali 000201...) agar QR kasir bisa di-scan.",
                fg=TEXT_MUTED
            )
            return
        try:
            from app.services.payment_gateway_adapter import validate_emvco_qris_payload
            info = validate_emvco_qris_payload(raw)
            m_name = info.get("merchant_name") or "Merchant Valid"
            self.lbl_qris_status.configure(
                text=f"QRIS EMVCo Valid ({m_name}) - nominal transaksi akan terisi otomatis.",
                fg=COLOR_GREEN
            )
        except ValueError as ve:
            self.lbl_qris_status.configure(
                text=f"Format QRIS tidak valid: {ve}",
                fg=COLOR_RED
            )

    def _fill_store_form(self, store):
        self.selected_store = store
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, store.get("code", ""))

        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, store.get("name", ""))

        st_type = store.get("type", "STORE")
        if "WAREHOUSE" in st_type.upper():
            self.cb_type.current(1)
        else:
            self.cb_type.current(0)

        self.ent_address.delete(0, "end")
        self.ent_address.insert(0, store.get("address", "") or "")

        self.ent_phone.delete(0, "end")
        self.ent_phone.insert(0, store.get("phone", "") or "")

        if hasattr(self, "ent_qris_static"):
            self.ent_qris_static.delete(0, "end")
            self.ent_qris_static.insert(0, store.get("qris_static_payload", "") or "")
            self._validate_qris_preview()

        is_act = store.get("is_active", True)
        self.cb_status.current(0 if is_act else 1)

        if hasattr(self, "var_auto_draft_po"):
            self.var_auto_draft_po.set(bool(store.get("auto_draft_po_on_eod", False)))
        if hasattr(self, "cb_rop_window"):
            win_days = int(store.get("rop_window_days", 30) or 30)
            self.cb_rop_window.current(1 if win_days == 14 else 0)

        self.current_logo_data = store.get("logo") or ""
        self._update_logo_preview()

    def _reset_to_new_store(self):
        self.selected_store = None
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, f"TK-{(len(self.stores_list)+1):02d}")
        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, "")
        self.cb_type.current(0)
        self.ent_address.delete(0, "end")
        self.ent_phone.delete(0, "end")
        if hasattr(self, "ent_qris_static"):
            self.ent_qris_static.delete(0, "end")
            self._validate_qris_preview()
        self.cb_status.current(0)
        if hasattr(self, "var_auto_draft_po"):
            self.var_auto_draft_po.set(False)
        if hasattr(self, "cb_rop_window"):
            self.cb_rop_window.current(0)
        self.current_logo_data = ""
        self._update_logo_preview()
        self.cb_store_select.set("— Daftarkan Cabang / Toko Baru —")
        self.ent_name.focus_set()

    def _on_store_selected(self, event=None):
        idx = self.cb_store_select.current()
        if 0 <= idx < len(self.stores_list):
            self._fill_store_form(self.stores_list[idx])

    def _do_save(self):
        if getattr(self, "_is_saving", False):
            return

        code = self.ent_code.get().strip().upper()
        name = self.ent_name.get().strip()
        st_type = "WAREHOUSE" if "WAREHOUSE" in self.cb_type.get() else "STORE"
        addr = self.ent_address.get().strip()
        phone = self.ent_phone.get().strip()
        qris_static = self.ent_qris_static.get().strip() if hasattr(self, "ent_qris_static") else ""
        is_active = (self.cb_status.current() == 0)

        if not code or not name:
            messagebox.showwarning(
                "Validasi Gagal",
                "Kode Cabang dan Nama Toko wajib diisi!",
                parent=self
            )
            return

        if qris_static:
            from app.services.payment_gateway_adapter import validate_emvco_qris_payload
            try:
                validate_emvco_qris_payload(qris_static)
            except ValueError as ve:
                messagebox.showwarning(
                    "QRIS Statis Tidak Valid",
                    f"String QRIS statis toko tidak lolos validasi EMVCo/CRC-16:\n{ve}",
                    parent=self
                )
                return

        payload = {
            "code": code,
            "name": name,
            "type": st_type,
            "address": addr,
            "phone": phone,
            "logo": self.current_logo_data if self.current_logo_data else None,
            "qris_static_payload": qris_static if qris_static else None,
            "auto_draft_po_on_eod": bool(self.var_auto_draft_po.get()) if hasattr(self, "var_auto_draft_po") else False,
            "rop_window_days": (14 if hasattr(self, "cb_rop_window") and "14" in self.cb_rop_window.get() else 30),
            "is_active": is_active
        }

        station_store_id = int(client_config.get("store_id", 1) or 1)
        is_station_store = bool(self.selected_store and self.selected_store.get("id") == station_store_id)

        # 🛡️ Temuan 1: Jika mengedit cabang lain, konfirmasi eksplisit agar pengguna sadar
        if self.selected_store and not is_station_store:
            if not messagebox.askyesno(
                "Konfirmasi Edit Cabang Lain",
                f"Perhatian: Anda sedang mengubah profil cabang '{self.selected_store.get('name')}' (ID: {self.selected_store.get('id')}), "
                f"bukan cabang stasiun POS ini (ID: {station_store_id}).\n\n"
                f"Perubahan akan disimpan ke server, namun identitas stasiun lokal ini tidak akan diubah.\n\n"
                f"Lanjutkan simpan ke database server?",
                parent=self
            ):
                return

        self._is_saving = True
        if hasattr(self, "btn_save"):
            self.btn_save.configure(state="disabled")

        if self.selected_store:
            # Update existing store
            def _task():
                try:
                    return api_client.update_store(self.selected_store["id"], payload)
                finally:
                    self._is_saving = False

            def _on_done(res):
                self._is_saving = False
                # 🛡️ Temuan 1 & 3: Tulis client_config HANYA jika server sukses dan cabang sama dengan stasiun
                if is_station_store:
                    client_config["store_name"] = name
                    client_config["store_address"] = addr
                    client_config["store_phone"] = phone
                    client_config["store_logo"] = self.current_logo_data if self.current_logo_data else None
                    client_config["qris_static_payload"] = qris_static if qris_static else None
                    save_client_config(client_config)

                messagebox.showinfo("Sukses", f"Profil Toko '{name}' berhasil diperbarui!", parent=self.master)
                if self.on_saved:
                    cb_payload = dict(payload)
                    cb_payload["is_station_store"] = is_station_store
                    self.on_saved(cb_payload)
                self.close_modal()

            def _on_err(e):
                self._is_saving = False
                if hasattr(self, "btn_save"):
                    self.btn_save.configure(state="normal")
                messagebox.showerror("Error", f"Gagal memperbarui profil toko: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            # Create new store
            def _task():
                try:
                    return api_client.create_store(payload)
                finally:
                    self._is_saving = False

            def _on_done(res):
                self._is_saving = False
                messagebox.showinfo("Sukses", f"Cabang Toko baru '{name}' ({code}) berhasil ditambahkan!", parent=self.master)
                if self.on_saved:
                    cb_payload = dict(payload)
                    cb_payload["is_station_store"] = False
                    self.on_saved(cb_payload)
                self.close_modal()

            def _on_err(e):
                self._is_saving = False
                if hasattr(self, "btn_save"):
                    self.btn_save.configure(state="normal")
                messagebox.showerror("Error", f"Gagal menambahkan cabang toko: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
