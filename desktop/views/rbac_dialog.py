import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import inspect
from PIL import Image, ImageOps, ImageTk

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    FONT_NAME,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    attach_focus_lifecycle,
    get_zebra_tag,
    setup_treeview_zebra_striping,
)
from desktop.design_system import (
    FONT_BODY, FONT_CAPTION, FONT_LABEL,
    ds_search_entry, ds_filter_label, ds_filter_button
)
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_24, SP_4, SP_6, SP_8
from desktop.api_client import api_client, run_in_background
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import (
    create_btn_secondary, create_btn_outline, create_btn_warning,
    create_btn_save, create_btn_add, create_btn_delete, create_btn_edit, create_btn_refresh
)
from desktop.views.pagination_helper import TablePaginator
from desktop.views.employee_id_card_view import _prepare_photo_6x8_data_uri, _decode_data_uri_image
import logging
logger = logging.getLogger(__name__)

# Master permissions dictionary fallback (terputus aman saat berjalan di client murni tanpa app backend)
try:
    from app.permissions_registry import APP_MODULE_PERMISSIONS
    DEFAULT_ALL_PERMS = APP_MODULE_PERMISSIONS
except ImportError:
    DEFAULT_ALL_PERMS = {}


def _safe_invoke_callback(callback, **kwargs):
    """
    Memanggil callback dengan aman tanpa menelan TypeError internal di dalam callback.
    Mendukung callback yang menerima **kwargs, parameter spesifik, atau tanpa parameter.
    """
    if not callback or not callable(callback):
        return
    params_to_pass = {}
    try:
        sig = inspect.signature(callback)
        has_varkw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if has_varkw:
            params_to_pass = kwargs
        else:
            params_to_pass = {k: v for k, v in kwargs.items() if k in sig.parameters}
    except (ValueError, TypeError):
        params_to_pass = kwargs

    callback(**params_to_pass)

# =============================================================================
# 1. DIALOG ATUR HAK AKSES ROLE (CUSTOMIZABLE PERMISSION MATRIX)
# =============================================================================
class RolePermissionDialog(StandardModal):
    """⚡ Modern StandardModal: Dialog Atur Hak Akses Role & Otoritas Form."""
    def __init__(self, parent, role=None, all_perms=None, on_saved=None):
        self.role = role
        self.all_perms = all_perms or DEFAULT_ALL_PERMS
        self.on_saved = on_saved
        self.check_vars = {}

        is_edit = bool(role)
        title_txt = f"Atur Hak Akses Role: {role.get('name', '')}" if role else "Tambah Role & Otoritas Baru"
        super().__init__(
            parent,
            title="Atur Hak Akses Role & Otoritas Form" if is_edit else "Tambah Role Baru",
            width=680,
            height=620,
            icon_symbol="",
            subtitle=title_txt,
            resizable=True
        )

        self._build_ui()

    def _build_ui(self):
        # 1. ACTION BUTTON IN BOTTOM BAR
        self.btn_save = create_btn_save(
            self.bottom_bar, text="Simpan Hak Akses", size="sm", command=self._do_save
        )
        self.btn_save.pack(side="right", padx=(SP_0, SP_8))

        # 2. TOP INFO BOX (Role Name & Description)
        info_card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        info_card.pack(fill="x", padx=SP_12, pady=(SP_10, SP_4))

        tk.Label(info_card, text="Nama Role:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).grid(row=0, column=0, sticky="w", pady=SP_4)
        self.ent_role_name = tk.Entry(info_card, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, width=24, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_role_name.grid(row=0, column=1, sticky="w", padx=SP_8, pady=SP_4, ipady=2)
        attach_focus_lifecycle(self.ent_role_name)
        if self.role:
            self.ent_role_name.insert(0, self.role.get("name", ""))
            if self.role.get("name", "").lower() == "admin":
                self.ent_role_name.configure(state="disabled")

        tk.Label(info_card, text="Deskripsi:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).grid(row=1, column=0, sticky="w", pady=SP_4)
        self.ent_role_desc = tk.Entry(info_card, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, width=42, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_role_desc.grid(row=1, column=1, sticky="w", padx=SP_8, pady=SP_4, ipady=2)
        attach_focus_lifecycle(self.ent_role_desc)
        if self.role:
            self.ent_role_desc.insert(0, self.role.get("description", ""))

        tk.Label(info_card, text="Level Manajerial:", font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD).grid(row=2, column=0, sticky="w", pady=SP_4)
        self.var_is_manager = tk.BooleanVar(value=bool(self.role.get("is_manager")) if self.role else False)
        self.chk_is_manager = tk.Checkbutton(
            info_card, text="Akses Dashboard Laba/HPP & Laporan Eksekutif", variable=self.var_is_manager,
            font=FONT_CAPTION, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD, activebackground=BG_MODAL_CARD,
            selectcolor=BG_INPUT_FIELD, anchor="w"
        )
        self.chk_is_manager.grid(row=2, column=1, sticky="w", padx=SP_8, pady=SP_4)
        if self.role and self.role.get("name", "").lower() == "admin":
            self.chk_is_manager.configure(state="disabled")

        # Quick Selection Bar
        quick_bar = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_12)
        quick_bar.pack(fill="x", pady=(SP_4, SP_4))

        tk.Label(quick_bar, text="Daftar Hak Akses Form & Modul:", font=FONT_LABEL, fg=TEXT_DARK, bg=BG_MODAL_CANVAS).pack(side="left")

        btn_uncheck = create_btn_outline(
            quick_bar, text="Kosongkan", size="sm", command=self._uncheck_all
        )
        btn_uncheck.pack(side="right", padx=(SP_4, SP_0))

        btn_check_all = create_btn_outline(
            quick_bar, text="Pilih Semua", size="sm", command=self._check_all
        )
        btn_check_all.pack(side="right")

        # Scrollable Permissions Checklist
        canvas_card = tk.Frame(self.card_container, bg=BG_SURFACE_CARD, relief="solid", bd=1)
        canvas_card.pack(fill="both", expand=True, padx=SP_12, pady=(SP_4, SP_10))

        canvas = tk.Canvas(canvas_card, bg=BG_SURFACE_CARD, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_card, orient="vertical", command=canvas.yview)
        scroll_content = tk.Frame(canvas, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)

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
        def _on_mousewheel(event):
            try:
                if canvas.winfo_exists():
                    canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        scroll_content.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", _on_mousewheel))
        scroll_content.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))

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
                scroll_content, text=f" {g_name} ", font=FONT_LABEL,
                fg=BG_MODAL_HEADER, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_6
            )
            g_frame.pack(fill="x", pady=SP_6)

            for item in items:
                k = item["key"]
                lbl_txt = item["label"]
                var = tk.BooleanVar(value=(k in active_perms))
                self.check_vars[k] = var

                cb = tk.Checkbutton(
                    g_frame, text=lbl_txt, variable=var, font=FONT_CAPTION,
                    bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, activebackground=BG_SURFACE_CARD, activeforeground=TEXT_PRIMARY,
                    anchor="w"
                )
                cb.pack(fill="x", pady=SP_2)

    def _check_all(self):
        for v in self.check_vars.values():
            v.set(True)

    def _uncheck_all(self):
        for v in self.check_vars.values():
            v.set(False)

    def _do_save(self):
        if getattr(self, "_is_saving", False):
            return

        r_name = self.ent_role_name.get().strip()
        r_desc = self.ent_role_desc.get().strip()

        if not r_name:
            messagebox.showwarning("Peringatan", "Nama Role wajib diisi!", parent=self)
            return

        selected_perms = [k for k, v in self.check_vars.items() if v.get()]

        payload = {
            "name": r_name,
            "description": r_desc,
            "is_manager": bool(self.var_is_manager.get()),
            "permissions": selected_perms
        }

        self._is_saving = True
        if hasattr(self, "btn_save"):
            self.btn_save.configure(state="disabled")

        if self.role:
            def _task():
                try:
                    return api_client.update_role(self.role["id"], payload)
                finally:
                    self._is_saving = False

            def _on_done(res):
                self._is_saving = False
                messagebox.showinfo("Sukses", f"Hak akses role '{r_name}' berhasil disimpan!", parent=self.master)
                if self.on_saved:
                    _safe_invoke_callback(self.on_saved, target_role_id=self.role["id"])
                self.close_modal()

            def _on_err(e):
                self._is_saving = False
                if hasattr(self, "btn_save"):
                    self.btn_save.configure(state="normal")
                messagebox.showerror("Error", f"Gagal menyimpan hak akses role: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            def _task():
                try:
                    return api_client.create_role(payload)
                finally:
                    self._is_saving = False

            def _on_done(res):
                self._is_saving = False
                new_rid = res.get("role_id") if isinstance(res, dict) else None
                messagebox.showinfo("Sukses", f"Role '{r_name}' dengan hak akses terpilih berhasil dibuat!", parent=self.master)
                if self.on_saved:
                    _safe_invoke_callback(self.on_saved, target_role_id=new_rid)
                self.close_modal()

            def _on_err(e):
                self._is_saving = False
                if hasattr(self, "btn_save"):
                    self.btn_save.configure(state="normal")
                messagebox.showerror("Error", f"Gagal membuat role baru: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def destroy(self):
        try:
            self.unbind_all("<MouseWheel>")
        except Exception:
            pass
        super().destroy()


# =============================================================================
# 2. MODAL DIALOG: FORM TAMBAH / EDIT PENGGUNA
# =============================================================================
class UserFormDialog(StandardModal):
    """⚡ Modern StandardModal: Dialog Form Tambah / Edit Pengguna."""
    def __init__(self, parent, user=None, roles=None, stores=None, on_saved=None):
        self.user = user
        self.roles = roles or []
        self.stores = stores or []
        self.on_saved = on_saved
        self.photo_data_uri = (user.get("photo") if user else None)
        self._photo_dirty = False
        self._photo_img_tk = None

        is_edit = bool(user)
        title_txt = f"Edit Pengguna: {user.get('username', '')}" if is_edit else "Tambah Pengguna Baru"
        subtitle_txt = (
            f"Perbarui Kredensial, Role, Foto, & Status Akun: {user.get('full_name') or user.get('username', '')}"
            if is_edit else
            "Atur Kredensial Login, Role Hak Akses, Foto Karyawan (6x8), & Penugasan Toko"
        )
        # Sizing presisi tanpa scroll: ditambah ruang baris pratinjau Foto 6x8 (60x80 px).
        modal_w = 560
        modal_h = 595 if is_edit else 550

        super().__init__(
            parent,
            title=title_txt,
            width=modal_w,
            height=modal_h,
            icon_symbol="" if is_edit else "",
            subtitle=subtitle_txt,
            resizable=False,
            scrollable=False
        )

        self._build_ui()

    def _build_ui(self):
        is_edit = bool(self.user)

        # 1. ACTION BUTTON IN BOTTOM BAR
        save_btn_txt = "Perbarui Pengguna" if is_edit else "Simpan Pengguna"
        self.btn_save = create_btn_save(
            self.bottom_bar, text=save_btn_txt, size="sm", command=self._do_save
        )
        self.btn_save.pack(side="right", padx=(SP_0, SP_8))

        # 2. MAIN FORM CONTAINER (1 Kartu Utuh Presisi Tanpa Border Ganda)
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_24, pady=SP_16)
        card.pack(fill="both", expand=True)

        card.columnconfigure(0, weight=0, minsize=140)
        card.columnconfigure(1, weight=1)

        curr_row = 0

        # --- 1. USERNAME ---
        u_label = "Username *" if not is_edit else "Username"
        tk.Label(
            card, text=u_label, font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=0, sticky="w", pady=(SP_4, SP_2))

        self.ent_username = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1,
            highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_username.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=(SP_4, SP_2), ipady=3)
        attach_focus_lifecycle(self.ent_username)

        if is_edit:
            self.ent_username.insert(0, self.user.get("username", ""))
            self.ent_username.configure(state="disabled", disabledbackground=BG_INPUT_MUTED, disabledforeground=TEXT_MUTED)
        curr_row += 1

        # --- 2. PASSWORD ---
        pwd_lbl = "Password Baru" if is_edit else "Password *"
        tk.Label(
            card, text=pwd_lbl, font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=0, sticky="w", pady=(SP_4, 0))

        self.ent_password = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, show="*", highlightthickness=1,
            highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_password.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=(SP_4, 0), ipady=3)
        attach_focus_lifecycle(self.ent_password)
        curr_row += 1

        # Hint Password
        pwd_hint = (
            "* Kosongkan jika tidak ingin mengubah password (min. 8 huruf & angka)"
            if is_edit else
            "* Minimal 8 karakter (kombinasi huruf & angka)"
        )
        tk.Label(
            card, text=pwd_hint, font=(FONT_NAME, 8, "italic"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=1, sticky="w", padx=(SP_8, 0), pady=(1, SP_4))
        curr_row += 1

        # --- 3. NAMA LENGKAP ---
        tk.Label(
            card, text="Nama Lengkap *", font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=0, sticky="w", pady=SP_4)

        self.ent_fullname = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1,
            highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_fullname.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=SP_4, ipady=3)
        attach_focus_lifecycle(self.ent_fullname)
        if is_edit:
            self.ent_fullname.insert(0, self.user.get("full_name", ""))
        curr_row += 1

        # --- 4. EMAIL ---
        tk.Label(
            card, text="Email", font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=0, sticky="w", pady=SP_4)

        self.ent_email = tk.Entry(
            card, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1,
            highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_email.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=SP_4, ipady=3)
        attach_focus_lifecycle(self.ent_email)
        if is_edit and self.user.get("email"):
            self.ent_email.insert(0, self.user.get("email", ""))
        curr_row += 1

        # --- 5. HAK AKSES (ROLE) ---
        tk.Label(
            card, text="Hak Akses (Role) *", font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=0, sticky="w", pady=SP_4)

        self.cb_role = ttk.Combobox(card, state="readonly", font=FONT_BODY)
        self.cb_role.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=SP_4, ipady=2)

        # 🛡️ PENCEGAHAN ESKALASI DI UI: Saring role 'Admin' jika user aktif bukan Administrator
        cur_u = (
            getattr(api_client, "user", None)
            or getattr(self.master, "current_user", None)
            or getattr(getattr(self.master, "master", None), "current_user", None)
            or {}
        )
        actor_role = str(cur_u.get("role") or cur_u.get("role_name") or "").strip().lower()
        actor_is_admin = actor_role in ("admin", "administrator", "superadmin", "owner")

        if not actor_is_admin:
            filtered = [r for r in self.roles if r.get("name", "").lower() != "admin"]
            role_names = [r["name"] for r in filtered] if filtered else ["Supervisor", "Cashier", "Warehouse"]
        else:
            role_names = [r["name"] for r in self.roles] if self.roles else ["Admin", "Supervisor", "Cashier", "Warehouse"]

        self.cb_role["values"] = role_names
        if is_edit:
            curr_role = self.user.get("role_name", "")
            if curr_role in role_names:
                self.cb_role.set(curr_role)
            else:
                self.cb_role.set(curr_role or (role_names[0] if role_names else ""))

            # Proteksi Super Admin Utama & Role Admin bagi non-admin
            target_is_admin = bool(self.user.get("username", "").lower() == "admin" or self.user.get("role_name", "").lower() == "admin")
            if target_is_admin:
                if not actor_is_admin:
                    self.cb_role.configure(state="disabled")
                    self.ent_password.configure(state="disabled")
                    self.btn_save.configure(state="disabled")
                elif self.user.get("username", "").lower() == "admin":
                    self.cb_role.set("Admin")
                    self.cb_role.configure(state="disabled")
        else:
            self.cb_role.current(2 if len(role_names) > 2 else 0)
        curr_row += 1

        # --- 6. CABANG TOKO ---
        tk.Label(
            card, text="Cabang Toko", font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=curr_row, column=0, sticky="w", pady=SP_4)

        self.cb_store = ttk.Combobox(card, state="readonly", font=FONT_BODY)
        self.cb_store.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=SP_4, ipady=2)

        store_vals = ["Semua Cabang (Pusat)"] + [f"{s['id']} - {s['name']}" for s in self.stores]
        self.cb_store["values"] = store_vals
        if is_edit and self.user.get("store_id"):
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
        curr_row += 1

        # --- 7. STATUS AKUN (KHUSUS MODE EDIT) ---
        if is_edit:
            tk.Label(
                card, text="Status Akun *", font=FONT_LABEL, fg=TEXT_SECONDARY,
                bg=BG_MODAL_CARD, anchor="w"
            ).grid(row=curr_row, column=0, sticky="w", pady=SP_4)

            self.cb_status = ttk.Combobox(card, state="readonly", font=FONT_BODY, values=["Aktif", "Nonaktif"])
            self.cb_status.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=SP_4, ipady=2)
            self.cb_status.set("Aktif" if self.user.get("is_active", True) else "Nonaktif")

            # Proteksi Super Admin Utama: Tidak dapat dinonaktifkan
            if self.user.get("username", "").lower() == "admin":
                self.cb_status.set("Aktif")
                self.cb_status.configure(state="disabled")
            curr_row += 1

        # --- 8. FOTO KARYAWAN (6x8 UNTUK ID CARD) ---
        tk.Label(
            card, text="Foto Profil (6x8)", font=FONT_LABEL, fg=TEXT_SECONDARY,
            bg=BG_MODAL_CARD, anchor="nw"
        ).grid(row=curr_row, column=0, sticky="nw", pady=SP_4)

        photo_wrap = tk.Frame(card, bg=BG_MODAL_CARD)
        photo_wrap.grid(row=curr_row, column=1, sticky="ew", padx=(SP_8, 0), pady=SP_4)

        photo_box = tk.Frame(
            photo_wrap, width=60, height=80, bg=BG_INPUT_MUTED,
            highlightbackground=BORDER_DEFAULT, highlightthickness=1
        )
        photo_box.pack(side="left", padx=(0, SP_10))
        photo_box.pack_propagate(False)

        self.lbl_photo_preview = tk.Label(
            photo_box, text="6x8", font=(FONT_NAME, 9, "bold"),
            fg=TEXT_MUTED, bg=BG_INPUT_MUTED
        )
        self.lbl_photo_preview.pack(fill="both", expand=True)

        photo_ctrl = tk.Frame(photo_wrap, bg=BG_MODAL_CARD)
        photo_ctrl.pack(side="left", fill="y", expand=True)

        p_btn_row = tk.Frame(photo_ctrl, bg=BG_MODAL_CARD)
        p_btn_row.pack(anchor="w", pady=(SP_2, SP_4))

        self.btn_choose_photo = create_btn_secondary(
            p_btn_row, text="📷 Pilih Foto", size="sm", command=self._choose_photo
        )
        self.btn_choose_photo.pack(side="left", padx=(0, SP_6))

        self.btn_remove_photo = create_btn_secondary(
            p_btn_row, text="🗑️ Hapus", size="sm", command=self._remove_photo
        )
        self.btn_remove_photo.pack(side="left")

        tk.Label(
            photo_ctrl, text="Otomatis dipotong rasio 6:8 & disinkronkan ke Cetak ID Card",
            font=(FONT_NAME, 8, "italic"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).pack(anchor="w")

        self._update_photo_preview()
        if is_edit and target_is_admin and not actor_is_admin:
            self.btn_choose_photo.configure(state="disabled")
            self.btn_remove_photo.configure(state="disabled")

        curr_row += 1

        # Keyboard Navigation: Enter untuk menyimpan, fokus ke input awal
        self.bind("<Return>", lambda e: self._do_save())
        if is_edit:
            self.ent_fullname.focus_set()
        else:
            self.ent_username.focus_set()

    def _update_photo_preview(self):
        img = _decode_data_uri_image(self.photo_data_uri)
        if img is not None:
            thumb = ImageOps.fit(img.convert("RGB"), (60, 80), Image.Resampling.LANCZOS)
            self._photo_img_tk = ImageTk.PhotoImage(thumb, master=self)
            self.lbl_photo_preview.configure(image=self._photo_img_tk, text="")
            self.btn_remove_photo.configure(state="normal")
        else:
            self._photo_img_tk = None
            self.lbl_photo_preview.configure(image="", text="6x8")
            self.btn_remove_photo.configure(state="disabled")

    def _choose_photo(self):
        path = filedialog.askopenfilename(
            parent=self,
            title="Pilih Foto Karyawan / Pengguna (rasio 6x8)",
            filetypes=[("Gambar", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Semua File", "*.*")],
        )
        if not path:
            return
        try:
            self.photo_data_uri = _prepare_photo_6x8_data_uri(path)
            self._photo_dirty = True
            self._update_photo_preview()
        except Exception as exc:
            messagebox.showerror("Gagal Memproses Foto", f"File gambar tidak valid:\n{exc}", parent=self)

    def _remove_photo(self):
        self.photo_data_uri = None
        self._photo_dirty = True
        self._update_photo_preview()

    def _do_save(self):
        if getattr(self, "_is_saving", False):
            return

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

        if pwd:
            if len(pwd) < 8 or not (any(c.isalpha() for c in pwd) and any(c.isdigit() for c in pwd)):
                messagebox.showwarning(
                    "Kebijakan Kata Sandi",
                    "Kata sandi harus minimal 8 karakter dan mengandung kombinasi huruf serta angka!",
                    parent=self
                )
                return

        # Find role_id
        if not sel_role_name:
            messagebox.showwarning("Peringatan", "Hak Akses (Role) wajib dipilih!", parent=self)
            return

        role_id = None
        for r in (self.roles or []):
            if str(r.get("name", "")).strip().lower() == sel_role_name.lower():
                role_id = r.get("id")
                break

        need_bg_roles = role_id is None and not self.roles
        if role_id is None and not need_bg_roles:
            messagebox.showwarning(
                "Peringatan",
                f"Role '{sel_role_name}' tidak ditemukan di sistem. Silakan pilih role yang valid dari daftar!",
                parent=self
            )
            return

        # Find store_id
        sel_store = self.cb_store.get()
        store_id = None
        if sel_store and not sel_store.startswith("Semua Cabang"):
            try:
                store_id = int(sel_store.split(" - ")[0])
            except Exception:
                pass

        self._is_saving = True
        if hasattr(self, "btn_save"):
            self.btn_save.configure(state="disabled")

        resolved_roles = []

        def _resolve_role_id_bg():
            if role_id is not None:
                return role_id
            fetched = api_client.get_roles()
            if isinstance(fetched, list):
                resolved_roles[:] = fetched
                for r in fetched:
                    if str(r.get("name", "")).strip().lower() == sel_role_name.lower():
                        return r.get("id")
            raise ValueError(f"Role '{sel_role_name}' tidak ditemukan di sistem. Silakan pilih role yang valid dari daftar!")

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
            if getattr(self, "_photo_dirty", False):
                payload["photo"] = self.photo_data_uri
            if pwd:
                payload["password"] = pwd

            def _task():
                try:
                    payload["role_id"] = _resolve_role_id_bg()
                    return api_client.update_user(self.user["id"], payload)
                finally:
                    self._is_saving = False

            def _on_done(res):
                if resolved_roles:
                    self.roles = list(resolved_roles)
                self._is_saving = False
                uid = self.user.get("id") if self.user else None
                if isinstance(res, dict) and res.get("access_token"):
                    api_client.set_token(res["access_token"], api_client.user)
                messagebox.showinfo("Sukses", f"Data pengguna '{u_name}' berhasil diperbarui!", parent=self.master)
                if self.on_saved:
                    _safe_invoke_callback(self.on_saved, target_user_id=uid)
                self.close_modal()

            def _on_err(e):
                self._is_saving = False
                if hasattr(self, "btn_save"):
                    self.btn_save.configure(state="normal")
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
            if self.photo_data_uri:
                payload["photo"] = self.photo_data_uri

            def _task():
                try:
                    payload["role_id"] = _resolve_role_id_bg()
                    return api_client.create_user(payload)
                finally:
                    self._is_saving = False

            def _on_done(res):
                if resolved_roles:
                    self.roles = list(resolved_roles)
                self._is_saving = False
                new_uid = res.get("user_id") if isinstance(res, dict) else None
                messagebox.showinfo("Sukses", f"Pengguna '{u_name}' berhasil didaftarkan!", parent=self.master)
                if self.on_saved:
                    _safe_invoke_callback(self.on_saved, target_user_id=new_uid)
                self.close_modal()

            def _on_err(e):
                self._is_saving = False
                if hasattr(self, "btn_save"):
                    self.btn_save.configure(state="normal")
                messagebox.showerror("Error", f"Gagal membuat pengguna: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# 3. MAIN RBAC DIALOG WITH DYNAMIC USER & ROLE PERMISSION MANAGEMENT
# =============================================================================
class RBACDialog(StandardModal):
    """⚡ Modern StandardModal: Dialog Manajemen Hak Akses & Pengguna (RBAC)."""
    def __init__(self, parent):
        super().__init__(
            parent,
            title="Manajemen Hak Akses & Pengguna (RBAC)",
            subtitle="Kelola akun pengguna, penugasan role, cabang akses, dan matriks izin granular sistem.",
            width=1080,
            height=620,
            icon_symbol="",
            resizable=True
        )

        self.users = []
        self.roles = []
        self.stores = []
        self.all_permissions = DEFAULT_ALL_PERMS
        self.user_sort_col = "id"
        self.user_sort_desc = False

        self._build_ui()
        self._load_initial_data()

    def _build_ui(self):
        # NOTEBOOK (TAB 1: DAFTAR PENGGUNA, TAB 2: PENGATURAN ROLE & HAK AKSES)
        self.notebook = ttk.Notebook(self.card_container)
        self.notebook.pack(fill="both", expand=True, padx=SP_4, pady=SP_4)

        # --- TAB 1: DAFTAR PENGGUNA ---
        tab_users = tk.Frame(self.notebook, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        self.notebook.add(tab_users, text="Daftar Pengguna Sistem")

        # Users Toolbar
        u_toolbar = tk.Frame(tab_users, bg=BG_SURFACE_CARD, pady=SP_6)
        u_toolbar.pack(fill="x", side="top")

        btn_add_u = create_btn_add(
            u_toolbar, text="Tambah Pengguna Baru", size="sm", command=self._open_add_user_dialog
        )
        btn_add_u.pack(side="left", padx=(SP_0, SP_8))

        btn_edit_u = create_btn_edit(
            u_toolbar, text="Edit Pengguna", size="sm", command=self._open_edit_user_dialog
        )
        btn_edit_u.pack(side="left", padx=(SP_0, SP_8))

        btn_del_u = create_btn_delete(
            u_toolbar, text="Hapus Pengguna", size="sm", command=self._do_delete_user
        )
        btn_del_u.pack(side="left", padx=(SP_0, SP_8))

        btn_unlock_u = create_btn_warning(
            u_toolbar, text="Buka Kunci", size="sm", command=self._do_unlock_user
        )
        btn_unlock_u.pack(side="left", padx=(SP_0, SP_8))

        btn_refresh_u = create_btn_secondary(
            u_toolbar, text="Segarkan Data", size="sm", command=self._load_users
        )
        btn_refresh_u.pack(side="left", padx=(SP_0, SP_8))

        # Search Bar on right side of toolbar (terstandarisasi height 28px)
        search_box = tk.Frame(u_toolbar, bg=BG_SURFACE_CARD)
        search_box.pack(side="right", padx=(SP_8, SP_0))

        btn_clear_u = ds_filter_button(
            search_box, text="Batal", variant="outline", command=self._clear_user_search
        )
        btn_clear_u.pack(side="right", padx=(SP_2, SP_0))

        self.ent_search_u = ds_search_entry(
            search_box, placeholder="Filter user / nama...", width=160,
            on_change=self._on_user_search_changed
        )
        self.ent_search_u.pack(side="right", padx=(SP_4, SP_2))

        ds_filter_label(search_box, text="Cari:").pack(side="right", padx=(SP_0, SP_4))

        # Users Footer (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        u_footer = tk.Frame(tab_users, bg=BG_SURFACE_CARD, pady=SP_4)
        u_footer.pack(fill="x", side="bottom", pady=(SP_6, SP_0))
        self.lbl_user_count = tk.Label(
            u_footer, text="Total: 0 Pengguna Terdaftar", font=FONT_LABEL,
            fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        )
        self.lbl_user_count.pack(side="left", padx=SP_4)
        tk.Label(
            u_footer, text="Klik ganda baris untuk mengedit data pengguna", font=FONT_CAPTION,
            fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD
        ).pack(side="right", padx=SP_4)

        self.paginator_users = TablePaginator(tab_users, self._render_users_table, page_size=50, bg=BG_SURFACE_CARD)
        self.paginator_users.pack(fill="x", side="bottom", pady=(SP_6, SP_0))

        # Users Table
        u_tree_frame = tk.Frame(tab_users, bg=BG_SURFACE_CARD)
        u_tree_frame.pack(fill="both", expand=True, pady=(SP_6, SP_0))

        cols = ("no", "username", "fullname", "role", "store", "email", "photo", "status")
        self.tree_users = ttk.Treeview(u_tree_frame, columns=cols, show="headings", height=13)

        self.tree_users.heading("no", text="No.", anchor="center", command=lambda: self._sort_users_by("id"))
        self.tree_users.heading("username", text="Username", anchor="w", command=lambda: self._sort_users_by("username"))
        self.tree_users.heading("fullname", text="Nama Lengkap", anchor="w", command=lambda: self._sort_users_by("full_name"))
        self.tree_users.heading("role", text="Hak Akses (Role)", anchor="w", command=lambda: self._sort_users_by("role_name"))
        self.tree_users.heading("store", text="Cabang Toko", anchor="w", command=lambda: self._sort_users_by("store_name"))
        self.tree_users.heading("email", text="Email", anchor="w", command=lambda: self._sort_users_by("email"))
        self.tree_users.heading("photo", text="Foto", anchor="center", command=lambda: self._sort_users_by("photo"))
        self.tree_users.heading("status", text="Status", anchor="center", command=lambda: self._sort_users_by("is_active"))

        self.tree_users.column("no", width=42, anchor="center")
        self.tree_users.column("username", width=115, anchor="w")
        self.tree_users.column("fullname", width=170, anchor="w")
        self.tree_users.column("role", width=130, anchor="w")
        self.tree_users.column("store", width=165, anchor="w")
        self.tree_users.column("email", width=150, anchor="w")
        self.tree_users.column("photo", width=55, anchor="center")
        self.tree_users.column("status", width=85, anchor="center")

        scroll_u_y = ttk.Scrollbar(u_tree_frame, orient="vertical", command=self.tree_users.yview)
        scroll_u_x = ttk.Scrollbar(u_tree_frame, orient="horizontal", command=self.tree_users.xview)
        self.tree_users.configure(yscrollcommand=scroll_u_y.set, xscrollcommand=scroll_u_x.set)
        setup_treeview_zebra_striping(self.tree_users)

        scroll_u_x.pack(side="bottom", fill="x")
        self.tree_users.pack(side="left", fill="both", expand=True)
        scroll_u_y.pack(side="right", fill="y")
        self.tree_users.bind("<Double-1>", lambda e: self._open_edit_user_dialog())

        # --- TAB 2: PENGATURAN ROLE & HAK AKSES ---
        tab_roles = tk.Frame(self.notebook, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        self.notebook.add(tab_roles, text="Pengaturan Hak Akses Role (RBAC)")

        # Role Actions Toolbar
        r_toolbar = tk.Frame(tab_roles, bg=BG_SURFACE_CARD, pady=SP_6)
        r_toolbar.pack(fill="x", side="top")

        btn_add_r = create_btn_add(
            r_toolbar, text="Tambah Role Baru", size="sm", command=self._open_add_role_dialog
        )
        btn_add_r.pack(side="left", padx=(SP_0, SP_8))

        btn_edit_r = create_btn_edit(
            r_toolbar, text="Atur Hak Akses Role", size="sm", command=self._open_edit_role_dialog
        )
        btn_edit_r.pack(side="left", padx=(SP_0, SP_8))

        btn_del_r = create_btn_delete(
            r_toolbar, text="Hapus Role", size="sm", command=self._do_delete_role
        )
        btn_del_r.pack(side="left", padx=(SP_0, SP_8))

        btn_refresh_r = create_btn_refresh(
            r_toolbar, text="Segarkan Role", size="sm", command=self._load_roles
        )
        btn_refresh_r.pack(side="left", padx=(SP_0, SP_8))

        # Pagination Roles (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        self.paginator_roles = TablePaginator(tab_roles, self._render_roles_table, page_size=15, bg=BG_SURFACE_CARD)
        self.paginator_roles.pack(fill="x", side="bottom", pady=(SP_6, SP_0))

        # Role Table Frame
        r_tree_frame = tk.Frame(tab_roles, bg=BG_SURFACE_CARD)
        r_tree_frame.pack(fill="both", expand=True, pady=(SP_6, SP_0))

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
        scroll_r_x = ttk.Scrollbar(r_tree_frame, orient="horizontal", command=self.tree_roles.xview)
        self.tree_roles.configure(yscrollcommand=scroll_r_y.set, xscrollcommand=scroll_r_x.set)
        setup_treeview_zebra_striping(self.tree_roles)

        scroll_r_x.pack(side="bottom", fill="x")
        self.tree_roles.pack(side="left", fill="both", expand=True)
        scroll_r_y.pack(side="right", fill="y")
        self.tree_roles.bind("<Double-1>", lambda e: self._open_edit_role_dialog())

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
            logger.warning(f"Error load RBAC data: {e}")

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _on_user_search_changed(self):
        if hasattr(self, "paginator_users"):
            self.paginator_users.current_page = 1
        self._render_users_table()

    def _clear_user_search(self):
        if hasattr(self, "ent_search_u"):
            self.ent_search_u.delete(0, "end")
        if hasattr(self, "paginator_users"):
            self.paginator_users.current_page = 1
        self._render_users_table()

    def _sort_users_by(self, col):
        if self.user_sort_col == col:
            self.user_sort_desc = not self.user_sort_desc
        else:
            self.user_sort_col = col
            self.user_sort_desc = False
        self._render_users_table()

    def _get_filtered_users(self):
        q = self.ent_search_u.get().strip().lower() if hasattr(self, "ent_search_u") else ""
        if q:
            filtered = [
                u for u in self.users
                if q in (u.get("username") or "").lower()
                or q in (u.get("full_name") or "").lower()
                or q in (u.get("email") or "").lower()
                or q in (u.get("role_name") or "").lower()
                or q in (u.get("store_name") or "").lower()
            ]
        else:
            filtered = list(self.users)

        col = getattr(self, "user_sort_col", "id")
        descending = getattr(self, "user_sort_desc", False)

        def _sort_key(u):
            if col in ("no", "id"):
                return u.get("id") or 0
            if col == "photo":
                return "1" if u.get("photo") else "0"
            val = u.get(col, "")
            return "" if val is None else str(val).lower()

        filtered.sort(key=_sort_key, reverse=descending)
        return filtered

    def _load_users(self, target_user_id=None, **kwargs):
        def _fetch():
            return api_client.get_users()

        def _on_done(users):
            if not self.winfo_exists():
                return
            self.users = users or []
            if target_user_id:
                # Reset search if target user is hidden by query
                if hasattr(self, "ent_search_u") and self.ent_search_u.get().strip():
                    self.ent_search_u.delete(0, "end")
                if hasattr(self, "paginator_users"):
                    display_users = self._get_filtered_users()
                    idx_u = next((i for i, u in enumerate(display_users) if u.get("id") == target_user_id), -1)
                    if idx_u >= 0:
                        page_size = max(1, self.paginator_users.page_size)
                        self.paginator_users.current_page = (idx_u // page_size) + 1
            self._render_users_table()
            if target_user_id and self.tree_users.exists(str(target_user_id)):
                self.tree_users.selection_set(str(target_user_id))
                self.tree_users.focus(str(target_user_id))
                self.tree_users.see(str(target_user_id))

        def _on_err(e):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal memuat daftar pengguna: {e}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _load_roles(self, target_role_id=None, **kwargs):
        def _fetch():
            return api_client.get_roles()

        def _on_done(roles):
            if not self.winfo_exists():
                return
            self.roles = roles or []
            if target_role_id:
                idx = next((i for i, r in enumerate(self.roles) if r.get("id") == target_role_id), -1)
                if idx >= 0:
                    page_size = max(1, self.paginator_roles.page_size)
                    self.paginator_roles.current_page = (idx // page_size) + 1
            self._render_roles_table()
            if target_role_id and self.tree_roles.exists(str(target_role_id)):
                self.tree_roles.selection_set(str(target_role_id))
                self.tree_roles.focus(str(target_role_id))
                self.tree_roles.see(str(target_role_id))

        def _on_err(e):
            if not self.winfo_exists():
                return
            messagebox.showerror("Error", f"Gagal memuat daftar role: {e}", parent=self)

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _render_users_table(self):
        for item in self.tree_users.get_children():
            self.tree_users.delete(item)

        display_users = self._get_filtered_users()
        total_all = len(self.users)
        total_disp = len(display_users)

        if hasattr(self, "paginator_users"):
            page_users, start_idx = self.paginator_users.get_slice(display_users)
        else:
            page_users, start_idx = display_users, 0

        for idx, u in enumerate(page_users):
            if u.get("is_locked"):
                rem = u.get("remaining_lock_minutes", 15)
                status_txt = f"Terkunci ({rem}m)"
            elif u.get("is_active", True):
                status_txt = "Aktif"
            else:
                status_txt = "Nonaktif"
            role_txt = u.get("role_name", "-")

            self.tree_users.insert("", "end", iid=str(u["id"]), values=(
                start_idx + idx + 1,
                u.get("username"),
                u.get("full_name"),
                role_txt,
                u.get("store_name", "Semua Cabang"),
                u.get("email") or "-",
                "Ada" if u.get("photo") else "-",
                status_txt
            ), tags=(get_zebra_tag(idx),))

        if hasattr(self, "lbl_user_count"):
            if total_disp == total_all:
                self.lbl_user_count.configure(text=f"Total: {total_all} Pengguna")
            else:
                self.lbl_user_count.configure(text=f"Menampilkan {total_disp} dari {total_all} Pengguna")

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
            ), tags=(get_zebra_tag(idx),))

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

    def _do_unlock_user(self):
        user = self._get_selected_user()
        if not user:
            return

        if not user.get("is_locked"):
            messagebox.showinfo("Informasi", f"Akun pengguna '{user['username']}' sedang tidak terkunci.", parent=self)
            return

        if messagebox.askyesno(
            "Konfirmasi Buka Kunci",
            f"Buka kunci akun untuk pengguna '{user['username']}'?\n\n"
            "Percobaan login gagal akan di-reset ke 0 dan pengguna bisa langsung login kembali.",
            parent=self
        ):
            def _task():
                return api_client.unlock_user(user["id"])

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Kunci akun '{user['username']}' berhasil dibuka!", parent=self)
                self._load_users(target_user_id=user["id"])

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal membuka kunci pengguna: {e}", parent=self)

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
