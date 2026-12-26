import inspect
import logging
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

import desktop.styles as _styles
from desktop.api_client import api_client, run_in_background
from desktop.design_system import (
    auto_wrap_label,
    bind_readonly_combobox,
    clear_combobox_selection,
    create_text_input,
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    INPUT_HEIGHT_MD,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.views.button_helper import (
    create_bordered_button,
    create_btn_danger,
    create_btn_primary,
)
from desktop.views.employee_id_card_view import (
    _decode_data_uri_image,
    _prepare_photo_6x8_data_uri,
)
from desktop.views.modal_helper import ScrollableCardFrame, StandardModal
from desktop.views.pagination_helper import TablePaginator

logger = logging.getLogger(__name__)

# Master permissions dictionary fallback (aman saat berjalan di client murni tanpa backend app)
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


def _resolve_screen_bounds(widget):
    """Mengembalikan ukuran area monitor aktif dengan batas winfo_screenwidth/height."""
    try:
        _mx, _my, sw, sh = _get_monitor_for_window(widget)
    except Exception:
        sw, sh = 1366, 768
    try:
        tk_sw = int(widget.winfo_screenwidth())
        tk_sh = int(widget.winfo_screenheight())
        if tk_sw > 0:
            sw = min(sw, tk_sw)
        if tk_sh > 0:
            sh = min(sh, tk_sh)
    except Exception:
        pass
    return sw, sh


def _configure_rbac_styles(widget):
    """Konfigurasi ttk styles terpadu untuk seluruh dialog RBAC berbasis token tema."""
    body_font = font_px(FONT_SIZE_BODY)
    bold_font = font_px(FONT_SIZE_BODY, "bold")
    widget.option_add("*TCombobox*Listbox.font", body_font)

    st = ttk.Style(widget)
    st.configure(
        "RBAC.TCombobox",
        padding=[scale_dpi(SP_12), scale_dpi(SP_4)],
        font=body_font,
        fieldbackground=BG_INPUT_FIELD,
        background=BG_INPUT_FIELD,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER_CONTROL,
        lightcolor=BORDER_CONTROL,
        darkcolor=BORDER_CONTROL,
        arrowcolor=TEXT_PRIMARY,
        relief="flat",
        borderwidth=1,
    )
    st.map(
        "RBAC.TCombobox",
        bordercolor=[("disabled", BORDER_DEFAULT), ("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        lightcolor=[("disabled", BORDER_DEFAULT), ("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        fieldbackground=[("disabled", BG_INPUT_MUTED), ("readonly", BG_INPUT_FIELD)],
        foreground=[("disabled", TEXT_MUTED)],
        selectbackground=[("readonly", BG_INPUT_FIELD), ("disabled", BG_INPUT_MUTED)],
        selectforeground=[("readonly", TEXT_PRIMARY), ("disabled", TEXT_MUTED)],
        borderwidth=[("focus", 2), ("!focus", 1)],
    )
    st.configure(
        "RBAC.TCheckbutton",
        background=BG_MODAL_CANVAS,
        foreground=TEXT_PRIMARY,
        font=body_font,
    )
    st.map(
        "RBAC.TCheckbutton",
        background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )
    st.configure(
        "RBAC.TNotebook",
        background=BG_MODAL_CANVAS,
        borderwidth=0,
        tabmargins=[SP_0, SP_0, SP_0, SP_0],
    )
    st.configure(
        "RBAC.TNotebook.Tab",
        font=bold_font,
        padding=[scale_dpi(SP_16), scale_dpi(SP_8)],
        background=BG_INPUT_MUTED,
        foreground=TEXT_SECONDARY,
        borderwidth=1,
    )
    st.map(
        "RBAC.TNotebook.Tab",
        background=[("selected", BG_MODAL_CANVAS), ("active", COLOR_PRIMARY_SOFT)],
        foreground=[("selected", COLOR_PRIMARY), ("active", COLOR_PRIMARY)],
    )
    st.configure(
        "RBAC.Treeview",
        font=body_font,
        rowheight=scale_dpi(32),
        background=BG_SURFACE_CARD,
        fieldbackground=BG_SURFACE_CARD,
        foreground=TEXT_PRIMARY,
        borderwidth=0,
    )
    st.configure(
        "RBAC.Treeview.Heading",
        font=bold_font,
        background=BG_INPUT_MUTED,
        foreground=TEXT_PRIMARY,
        relief="flat",
        borderwidth=0,
        padding=[scale_dpi(SP_8), scale_dpi(SP_4)],
    )
    st.map(
        "RBAC.Treeview.Heading",
        background=[("active", COLOR_PRIMARY_SOFT)],
    )


def _set_text_input_disabled(ent, disabled=True):
    """Sinkronkan status disabled pada Entry beserta wrapper bingkainya."""
    wrap = getattr(ent, "_border_wrap", None)
    if disabled:
        ent.configure(
            state="disabled",
            disabledbackground=BG_INPUT_MUTED,
            disabledforeground=TEXT_MUTED,
        )
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
    else:
        ent.configure(state="normal", bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_FIELD, highlightbackground=BORDER_CONTROL, highlightthickness=1)


def _attach_auto_scrollbars(container, tree):
    """Pasang Treeview dan scrollbar horizontal/vertikal auto-hide dalam grid penuh."""
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)

    scroll_y = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    scroll_x = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)

    def _sync_y(first, last):
        scroll_y.set(first, last)
        try:
            if float(first) <= 0.0 and float(last) >= 1.0:
                scroll_y.grid_remove()
            else:
                scroll_y.grid()
        except Exception:
            pass

    def _sync_x(first, last):
        scroll_x.set(first, last)
        try:
            if float(first) <= 0.0 and float(last) >= 1.0:
                scroll_x.grid_remove()
            else:
                scroll_x.grid()
        except Exception:
            pass

    tree.configure(yscrollcommand=_sync_y, xscrollcommand=_sync_x)
    tree.grid(row=0, column=0, sticky="nsew")
    scroll_y.grid(row=0, column=1, sticky="ns")
    scroll_x.grid(row=1, column=0, sticky="ew")
    scroll_y.grid_remove()
    scroll_x.grid_remove()


def _field_label(parent, text):
    lbl = tk.Label(
        parent,
        text=text,
        font=font_px(FONT_SIZE_BODY, "bold"),
        fg=TEXT_SECONDARY,
        bg=BG_MODAL_CANVAS,
        anchor="w",
    )
    lbl.pack(fill="x", pady=(SP_0, SP_4))
    return lbl


# =============================================================================
# 1. DIALOG ATUR HAK AKSES ROLE (CUSTOMIZABLE PERMISSION MATRIX)
# =============================================================================
class RolePermissionDialog(StandardModal):
    """StandardModal: Dialog Atur Hak Akses Role & Otoritas Form."""

    def __init__(self, parent, role=None, all_perms=None, on_saved=None):
        self.role = role
        self.all_perms = all_perms or DEFAULT_ALL_PERMS
        self.on_saved = on_saved
        self.check_vars = {}
        self._group_vars = {}
        self._group_keys = {}

        eff_sw, eff_sh = _resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        max_w_logical = min(680, max(540, int((eff_sw - scale_dpi(40)) / dpi)))
        max_h_logical = min(620, max(440, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))

        is_edit = bool(role)
        role_name = (role.get("name", "") if role else "").strip()
        title_txt = f"Atur Hak Akses Role: {role_name}" if is_edit and role_name else (
            "Atur Hak Akses Role" if is_edit else "Tambah Role Baru"
        )
        super().__init__(
            parent,
            title=title_txt,
            width=max_w_logical,
            height=max_h_logical,
            resizable=True,
            scrollable=False,
        )

        self._build_ui()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = _resolve_screen_bounds(self)
            max_w = min(scale_dpi(680), max(scale_dpi(520), eff_sw - scale_dpi(40)))
            max_h = min(scale_dpi(620), max(scale_dpi(420), int(eff_sh * MODAL_MAX_HEIGHT_RATIO)))
            target_w = min(self.modal_width, max_w)
            target_h = min(self.modal_height, max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
            if hasattr(self, "_perm_scroll"):
                self._perm_scroll._sync_scroll()
        except Exception:
            pass

    def _build_ui(self):
        _configure_rbac_styles(self)
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        h3_font = font_px(FONT_SIZE_H3, "bold")

        # 1. FOOTER: Batal (kiri) -> Simpan Hak Akses (satu primary kanan)
        self.btn_save = create_btn_primary(
            self.bottom_bar,
            text="Simpan Hak Akses",
            size="md",
            command=self._do_save,
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))
        self._sync_footer_order()

        # 2. INFORMASI ROLE (langsung di atas kanvas modal, tanpa bingkai kartu)
        info_wrap = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        info_wrap.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            info_wrap,
            text="Informasi Role",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        grid_info = tk.Frame(info_wrap, bg=BG_MODAL_CANVAS)
        grid_info.pack(fill="x")
        grid_info.columnconfigure(0, weight=1, uniform="role_col")
        grid_info.columnconfigure(1, weight=2, uniform="role_col")

        col_name = tk.Frame(grid_info, bg=BG_MODAL_CANVAS)
        col_name.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))
        _field_label(col_name, "Nama Role *")
        w_name, self.ent_role_name = create_text_input(col_name, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        w_name.pack(fill="x")

        col_desc = tk.Frame(grid_info, bg=BG_MODAL_CANVAS)
        col_desc.grid(row=0, column=1, sticky="ew", padx=(SP_8, SP_0))
        _field_label(col_desc, "Deskripsi")
        w_desc, self.ent_role_desc = create_text_input(col_desc, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        w_desc.pack(fill="x")

        if self.role:
            self.ent_role_name.insert(0, self.role.get("name", ""))
            self.ent_role_desc.insert(0, self.role.get("description", ""))
            if self.role.get("name", "").lower() == "admin":
                _set_text_input_disabled(self.ent_role_name, True)

        self.var_is_manager = tk.BooleanVar(value=bool(self.role.get("is_manager")) if self.role else False)
        self.chk_is_manager = ttk.Checkbutton(
            info_wrap,
            text="Level Manajerial: Akses Dashboard Laba/HPP & Laporan Eksekutif",
            variable=self.var_is_manager,
            style="RBAC.TCheckbutton",
        )
        self.chk_is_manager.pack(anchor="w", pady=(SP_12, SP_0))
        if self.role and self.role.get("name", "").lower() == "admin":
            self.chk_is_manager.configure(state="disabled")

        tk.Frame(self.card_container, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # 3. QUICK SELECTION BAR
        quick_bar = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        quick_bar.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            quick_bar,
            text="Hak Akses Modul & Form",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        uncheck_wrap, _btn_uncheck = create_bordered_button(
            quick_bar,
            text="Kosongkan",
            variant="secondary",
            size="sm",
            command=self._uncheck_all,
        )
        uncheck_wrap.pack(side="right", padx=(SP_8, SP_0))

        check_wrap, _btn_check_all = create_bordered_button(
            quick_bar,
            text="Pilih Semua",
            variant="secondary",
            size="sm",
            command=self._check_all,
        )
        check_wrap.pack(side="right")

        # 4. SINGLE AUTO-HIDE SCROLLABLE PERMISSIONS MATRIX (tanpa bingkai grup berlapis)
        self._perm_scroll = ScrollableCardFrame(self.card_container, bg=BG_MODAL_CANVAS, border_width=0)
        self._perm_scroll.outer_frame.pack(fill="both", expand=True)
        self._perm_scroll.configure(padx=SP_4, pady=SP_0)

        groups = {}
        for p in self.all_perms:
            g = p.get("group", "Lain-lain")
            groups.setdefault(g, []).append(p)

        active_perms = set(self.role.get("permissions", [])) if self.role else set()

        for g_idx, (g_name, items) in enumerate(groups.items()):
            if g_idx > 0:
                tk.Frame(self._perm_scroll, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_8, SP_8))

            g_head = tk.Frame(self._perm_scroll, bg=BG_MODAL_CANVAS)
            g_head.pack(fill="x", pady=(SP_0, SP_4))

            tk.Label(
                g_head,
                text=g_name,
                font=bold_font,
                fg=TEXT_PRIMARY,
                bg=BG_MODAL_CANVAS,
                anchor="w",
            ).pack(side="left")

            g_keys = [item["key"] for item in items]
            grp_var = tk.BooleanVar(value=(bool(g_keys) and all(k in active_perms for k in g_keys)))
            self._group_vars[g_name] = grp_var
            self._group_keys[g_name] = g_keys

            def _toggle_group(group_name=g_name):
                val = self._group_vars[group_name].get()
                for key in self._group_keys[group_name]:
                    self.check_vars[key].set(val)

            ttk.Checkbutton(
                g_head,
                text="Pilih Semua",
                variable=grp_var,
                style="RBAC.TCheckbutton",
                command=_toggle_group,
            ).pack(side="right")

            g_grid = tk.Frame(self._perm_scroll, bg=BG_MODAL_CANVAS)
            g_grid.pack(fill="x", pady=(SP_0, SP_4))
            g_grid.columnconfigure(0, weight=1, uniform="perm_col")
            g_grid.columnconfigure(1, weight=1, uniform="perm_col")

            def _sync_group_var(group_name=g_name):
                keys = self._group_keys[group_name]
                self._group_vars[group_name].set(bool(keys) and all(self.check_vars[k].get() for k in keys))

            for idx, item in enumerate(items):
                k = item["key"]
                var = tk.BooleanVar(value=(k in active_perms))
                self.check_vars[k] = var
                cb = ttk.Checkbutton(
                    g_grid,
                    text=item["label"],
                    variable=var,
                    style="RBAC.TCheckbutton",
                    command=_sync_group_var,
                )
                cb.grid(
                    row=idx // 2,
                    column=idx % 2,
                    sticky="w",
                    padx=(SP_0, SP_12) if idx % 2 == 0 else (SP_12, SP_0),
                    pady=SP_2,
                )

        self.after_idle(lambda: self._perm_scroll.canvas.yview_moveto(0.0) if self.winfo_exists() else None)

    def _sync_all_group_vars(self):
        for g_name, keys in self._group_keys.items():
            self._group_vars[g_name].set(bool(keys) and all(self.check_vars[k].get() for k in keys))

    def _check_all(self):
        for v in self.check_vars.values():
            v.set(True)
        self._sync_all_group_vars()

    def _uncheck_all(self):
        for v in self.check_vars.values():
            v.set(False)
        self._sync_all_group_vars()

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
            "permissions": selected_perms,
        }

        self._is_saving = True
        orig_btn_text = "Simpan Hak Akses"
        if hasattr(self, "btn_save"):
            self.btn_save.configure(state="disabled", text="Menyimpan...")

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
                    self.btn_save.configure(state="normal", text=orig_btn_text)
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
                    self.btn_save.configure(state="normal", text=orig_btn_text)
                messagebox.showerror("Error", f"Gagal membuat role baru: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# 2. MODAL DIALOG: FORM TAMBAH / EDIT PENGGUNA
# =============================================================================
class UserFormDialog(StandardModal):
    """StandardModal: Dialog Form Tambah / Edit Pengguna (non-scrollable, 2 kolom berkelompok)."""

    def __init__(self, parent, user=None, roles=None, stores=None, on_saved=None):
        self.user = user
        self.roles = roles or []
        self.stores = stores or []
        self.on_saved = on_saved
        self.photo_data_uri = user.get("photo") if user else None
        self._photo_dirty = False
        self._photo_img_tk = None

        is_edit = bool(user)
        title_txt = f"Edit Pengguna: {user.get('username', '')}" if is_edit else "Tambah Pengguna Baru"

        eff_sw, eff_sh = _resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        modal_w = min(680, max(580, int((eff_sw - scale_dpi(40)) / dpi)))
        modal_h = min(560 if is_edit else 540, max(440, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))

        super().__init__(
            parent,
            title=title_txt,
            width=modal_w,
            height=modal_h,
            resizable=False,
            scrollable=False,
        )

        self._build_ui()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = _resolve_screen_bounds(self)
            max_w = max(scale_dpi(540), eff_sw - scale_dpi(40))
            max_h = max(scale_dpi(380), int(eff_sh * MODAL_MAX_HEIGHT_RATIO))
            req_h = (
                self.card_container.winfo_reqheight()
                + self.bottom_bar.winfo_reqheight()
                + scale_dpi(SP_24 + SP_16)
            )
            target_w = min(self.modal_width, max_w)
            target_h = min(max(scale_dpi(420), req_h), max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
        except Exception:
            pass

    def _build_ui(self):
        _configure_rbac_styles(self)
        is_edit = bool(self.user)
        body_font = font_px(FONT_SIZE_BODY)
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")

        # 1. FOOTER: Batal (kiri) -> Simpan / Perbarui (satu primary kanan)
        self._save_btn_txt = "Perbarui Pengguna" if is_edit else "Simpan Pengguna"
        self.btn_save = create_btn_primary(
            self.bottom_bar,
            text=self._save_btn_txt,
            size="md",
            command=self._do_save,
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))
        self._sync_footer_order()

        # 2. FORM CONTAINER (langsung di BG_MODAL_CANVAS, tanpa bingkai kartu berlapis)
        form = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        form.pack(fill="both", expand=True)

        # --- SEKSI 1: INFORMASI AKUN (2 kolom, label di atas input) ---
        tk.Label(
            form,
            text="Informasi Akun",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        g_acc = tk.Frame(form, bg=BG_MODAL_CANVAS)
        g_acc.pack(fill="x")
        g_acc.columnconfigure(0, weight=1, uniform="u_col2")
        g_acc.columnconfigure(1, weight=1, uniform="u_col2")

        # Baris 1: Username | Password
        c_user = tk.Frame(g_acc, bg=BG_MODAL_CANVAS)
        c_user.grid(row=0, column=0, sticky="new", padx=(SP_0, SP_8), pady=(SP_0, SP_12))
        _field_label(c_user, "Username" if is_edit else "Username *")
        w_user, self.ent_username = create_text_input(c_user, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        w_user.pack(fill="x")
        if is_edit:
            self.ent_username.insert(0, self.user.get("username", ""))
            _set_text_input_disabled(self.ent_username, True)

        c_pwd = tk.Frame(g_acc, bg=BG_MODAL_CANVAS)
        c_pwd.grid(row=0, column=1, sticky="new", padx=(SP_8, SP_0), pady=(SP_0, SP_12))
        _field_label(c_pwd, "Password Baru" if is_edit else "Password *")
        w_pwd, self.ent_password = create_text_input(c_pwd, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        self.ent_password.configure(show="*")
        w_pwd.pack(fill="x")
        pwd_hint = (
            "Kosongkan jika tidak diubah (min. 8 huruf & angka)."
            if is_edit
            else "Minimal 8 karakter kombinasi huruf & angka."
        )
        lbl_pwd_hint = tk.Label(
            c_pwd,
            text=pwd_hint,
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
            justify="left",
        )
        lbl_pwd_hint.pack(fill="x", pady=(SP_4, SP_0))
        auto_wrap_label(lbl_pwd_hint, margin=SP_4, min_width=140)

        # Baris 2: Nama Lengkap | Email
        c_name = tk.Frame(g_acc, bg=BG_MODAL_CANVAS)
        c_name.grid(row=1, column=0, sticky="new", padx=(SP_0, SP_8), pady=(SP_0, SP_12))
        _field_label(c_name, "Nama Lengkap *")
        w_name, self.ent_fullname = create_text_input(c_name, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        w_name.pack(fill="x")
        if is_edit:
            self.ent_fullname.insert(0, self.user.get("full_name", ""))

        c_mail = tk.Frame(g_acc, bg=BG_MODAL_CANVAS)
        c_mail.grid(row=1, column=1, sticky="new", padx=(SP_8, SP_0), pady=(SP_0, SP_12))
        _field_label(c_mail, "Email")
        w_mail, self.ent_email = create_text_input(c_mail, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12)
        w_mail.pack(fill="x")
        if is_edit and self.user.get("email"):
            self.ent_email.insert(0, self.user.get("email", ""))

        tk.Frame(form, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # --- SEKSI 2: HAK AKSES & PENUGASAN ---
        tk.Label(
            form,
            text="Hak Akses & Penugasan",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        g_role = tk.Frame(form, bg=BG_MODAL_CANVAS)
        g_role.pack(fill="x", pady=(SP_0, SP_12))
        if is_edit:
            g_role.columnconfigure(0, weight=3)
            g_role.columnconfigure(1, weight=4)
            g_role.columnconfigure(2, weight=2)
        else:
            g_role.columnconfigure(0, weight=1, uniform="r_col2")
            g_role.columnconfigure(1, weight=1, uniform="r_col2")

        c_role = tk.Frame(g_role, bg=BG_MODAL_CANVAS)
        c_role.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))
        _field_label(c_role, "Hak Akses (Role) *")
        self.cb_role = ttk.Combobox(c_role, state="readonly", style="RBAC.TCombobox", font=body_font)
        self.cb_role.pack(fill="x")

        # Pencegahan eskalasi di UI: saring role 'Admin' jika user aktif bukan Administrator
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

        target_is_admin = False
        self.cb_role["values"] = role_names
        if is_edit:
            curr_role = self.user.get("role_name", "")
            if curr_role in role_names:
                self.cb_role.set(curr_role)
            else:
                self.cb_role.set(curr_role or (role_names[0] if role_names else ""))

            # Proteksi Super Admin Utama & Role Admin bagi non-admin
            target_is_admin = bool(
                self.user.get("username", "").lower() == "admin"
                or self.user.get("role_name", "").lower() == "admin"
            )
            if target_is_admin:
                if not actor_is_admin:
                    self.cb_role.configure(state="disabled")
                    _set_text_input_disabled(self.ent_password, True)
                    self.btn_save.configure(state="disabled")
                elif self.user.get("username", "").lower() == "admin":
                    self.cb_role.set("Admin")
                    self.cb_role.configure(state="disabled")
        else:
            self.cb_role.current(2 if len(role_names) > 2 else 0)
        bind_readonly_combobox(self.cb_role)

        c_store = tk.Frame(g_role, bg=BG_MODAL_CANVAS)
        c_store.grid(
            row=0,
            column=1,
            sticky="ew",
            padx=(SP_8, SP_8) if is_edit else (SP_8, SP_0),
        )
        _field_label(c_store, "Cabang Toko")
        self.cb_store = ttk.Combobox(c_store, state="readonly", style="RBAC.TCombobox", font=body_font)
        self.cb_store.pack(fill="x")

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
        bind_readonly_combobox(self.cb_store)

        if is_edit:
            c_status = tk.Frame(g_role, bg=BG_MODAL_CANVAS)
            c_status.grid(row=0, column=2, sticky="ew", padx=(SP_8, SP_0))
            _field_label(c_status, "Status Akun *")
            self.cb_status = ttk.Combobox(
                c_status,
                state="readonly",
                style="RBAC.TCombobox",
                font=body_font,
                values=["Aktif", "Nonaktif"],
            )
            self.cb_status.pack(fill="x")
            self.cb_status.set("Aktif" if self.user.get("is_active", True) else "Nonaktif")

            # Proteksi Super Admin Utama: tidak dapat dinonaktifkan
            if self.user.get("username", "").lower() == "admin":
                self.cb_status.set("Aktif")
                self.cb_status.configure(state="disabled")
            bind_readonly_combobox(self.cb_status)

        tk.Frame(form, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # --- SEKSI 3: FOTO KARYAWAN (6x8 UNTUK ID CARD) ---
        tk.Label(
            form,
            text="Foto Karyawan (6x8)",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        photo_wrap = tk.Frame(form, bg=BG_MODAL_CANVAS)
        photo_wrap.pack(fill="x")

        photo_box = tk.Frame(
            photo_wrap,
            width=scale_dpi(60),
            height=scale_dpi(80),
            bg=BG_INPUT_MUTED,
            relief="flat",
            bd=0,
            highlightbackground=BORDER_DEFAULT,
            highlightthickness=1,
        )
        photo_box.pack(side="left", padx=(SP_0, SP_16))
        photo_box.pack_propagate(False)

        self.lbl_photo_preview = tk.Label(
            photo_box,
            text="6x8",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_INPUT_MUTED,
        )
        self.lbl_photo_preview.pack(fill="both", expand=True)

        photo_ctrl = tk.Frame(photo_wrap, bg=BG_MODAL_CANVAS)
        photo_ctrl.pack(side="left", fill="x", expand=True)

        p_btn_row = tk.Frame(photo_ctrl, bg=BG_MODAL_CANVAS)
        p_btn_row.pack(anchor="w", pady=(SP_0, SP_8))

        choose_wrap, self.btn_choose_photo = create_bordered_button(
            p_btn_row,
            text="Pilih Foto",
            variant="secondary",
            size="sm",
            command=self._choose_photo,
        )
        choose_wrap.pack(side="left", padx=(SP_0, SP_8))

        remove_wrap, self.btn_remove_photo = create_bordered_button(
            p_btn_row,
            text="Hapus Foto",
            variant="secondary",
            size="sm",
            command=self._remove_photo,
        )
        remove_wrap.pack(side="left")

        lbl_photo_hint = tk.Label(
            photo_ctrl,
            text="Format PNG, JPG, WEBP, atau BMP. Otomatis dipotong rasio 6:8 & disinkronkan ke Cetak ID Card.",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
            justify="left",
        )
        lbl_photo_hint.pack(fill="x")
        auto_wrap_label(lbl_photo_hint, margin=SP_4, min_width=180)

        self._update_photo_preview()
        if is_edit and target_is_admin and not actor_is_admin:
            self.btn_choose_photo.configure(state="disabled")
            self.btn_remove_photo.configure(state="disabled")

        # Keyboard Navigation: Enter untuk menyimpan, fokus ke input awal
        self.bind("<Return>", lambda e: self._do_save())
        if is_edit:
            self.ent_fullname.focus_set()
        else:
            self.ent_username.focus_set()

    def _update_photo_preview(self):
        img = _decode_data_uri_image(self.photo_data_uri)
        if img is not None:
            thumb = ImageOps.fit(
                img.convert("RGB"),
                (scale_dpi(60), scale_dpi(80)),
                Image.Resampling.LANCZOS,
            )
            self._photo_img_tk = ImageTk.PhotoImage(thumb, master=self)
            self.lbl_photo_preview.configure(image=self._photo_img_tk, text="")
            self.btn_remove_photo.configure(state="normal")
        elif self.user and self.user.get("has_photo") and not self._photo_dirty:
            self._photo_img_tk = None
            self.lbl_photo_preview.configure(image="", text="Tersimpan")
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
                    parent=self,
                )
                return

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
                parent=self,
            )
            return

        sel_store = self.cb_store.get()
        store_id = None
        if sel_store and not sel_store.startswith("Semua Cabang"):
            try:
                store_id = int(sel_store.split(" - ")[0])
            except Exception:
                pass

        self._is_saving = True
        orig_btn_text = getattr(self, "_save_btn_txt", "Simpan Pengguna")
        if hasattr(self, "btn_save"):
            self.btn_save.configure(state="disabled", text="Menyimpan...")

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
            raise ValueError(
                f"Role '{sel_role_name}' tidak ditemukan di sistem. Silakan pilih role yang valid dari daftar!"
            )

        if self.user:
            is_act = self.cb_status.get() == "Aktif" if hasattr(self, "cb_status") else True
            payload = {
                "full_name": fullname,
                "email": email,
                "role_id": role_id,
                "warehouse_store_id": store_id,
                "is_active": is_act,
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
                    self.btn_save.configure(state="normal", text=orig_btn_text)
                messagebox.showerror("Error", f"Gagal memperbarui pengguna: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
        else:
            payload = {
                "username": u_name,
                "password": pwd,
                "full_name": fullname,
                "email": email,
                "role_id": role_id,
                "warehouse_store_id": store_id,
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
                    self.btn_save.configure(state="normal", text=orig_btn_text)
                messagebox.showerror("Error", f"Gagal membuat pengguna: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


# =============================================================================
# 3. MAIN RBAC DIALOG WITH DYNAMIC USER & ROLE PERMISSION MANAGEMENT
# =============================================================================
class RBACDialog(StandardModal):
    """StandardModal: Dialog Manajemen Hak Akses & Pengguna (RBAC)."""

    def __init__(self, parent):
        eff_sw, eff_sh = _resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        dlg_w = min(1120, max(960, int((eff_sw - scale_dpi(40)) / dpi)))
        dlg_h = min(720, max(500, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))

        super().__init__(
            parent,
            title="Manajemen Hak Akses & Pengguna (RBAC)",
            width=dlg_w,
            height=dlg_h,
            resizable=True,
            scrollable=False,
        )

        self.users = []
        self.roles = []
        self.stores = []
        self.all_permissions = DEFAULT_ALL_PERMS
        self.user_sort_col = "id"
        self.user_sort_desc = False

        self._build_ui()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)
        self._load_initial_data()

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = _resolve_screen_bounds(self)
            max_w = max(scale_dpi(720), eff_sw - scale_dpi(40))
            max_h = max(scale_dpi(440), int(eff_sh * MODAL_MAX_HEIGHT_RATIO))
            target_w = min(self.modal_width, max_w)
            target_h = min(self.modal_height, max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
        except Exception:
            pass

    def _build_ui(self):
        _configure_rbac_styles(self)
        body_font = font_px(FONT_SIZE_BODY)
        caption_font = font_px(FONT_SIZE_CAPTION)

        if hasattr(self, "btn_cancel"):
            self.btn_cancel.configure(text="Tutup [Esc]")

        # NOTEBOOK (TAB 1: DAFTAR PENGGUNA, TAB 2: HAK AKSES ROLE)
        self.notebook = ttk.Notebook(self.card_container, style="RBAC.TNotebook")
        self.notebook.pack(fill="both", expand=True)

        # --- TAB 1: DAFTAR PENGGUNA ---
        tab_users = tk.Frame(self.notebook, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)
        self.notebook.add(tab_users, text="Daftar Pengguna")

        u_toolbar = tk.Frame(tab_users, bg=BG_MODAL_CANVAS, pady=SP_4)
        u_toolbar.pack(fill="x", side="top")

        btn_add_u = create_btn_primary(
            u_toolbar,
            text="Tambah Pengguna",
            size="sm",
            command=self._open_add_user_dialog,
        )
        btn_add_u.pack(side="left", padx=(SP_0, SP_8))

        edit_u_wrap, _btn_edit_u = create_bordered_button(
            u_toolbar,
            text="Edit Pengguna",
            variant="secondary",
            size="sm",
            command=self._open_edit_user_dialog,
        )
        edit_u_wrap.pack(side="left", padx=(SP_0, SP_8))

        unlock_u_wrap, _btn_unlock_u = create_bordered_button(
            u_toolbar,
            text="Buka Kunci",
            variant="secondary",
            size="sm",
            command=self._do_unlock_user,
        )
        unlock_u_wrap.pack(side="left", padx=(SP_0, SP_8))

        refresh_u_wrap, _btn_refresh_u = create_bordered_button(
            u_toolbar,
            text="Segarkan",
            variant="secondary",
            size="sm",
            command=self._load_users,
        )
        refresh_u_wrap.pack(side="left", padx=(SP_0, SP_8))

        btn_del_u = create_btn_danger(
            u_toolbar,
            text="Hapus Pengguna",
            size="sm",
            command=self._do_delete_user,
        )
        btn_del_u.pack(side="left", padx=(SP_0, SP_8))

        # Search Bar di sisi kanan toolbar
        search_box = tk.Frame(u_toolbar, bg=BG_MODAL_CANVAS)
        search_box.pack(side="right", padx=(SP_8, SP_0))

        clear_u_wrap, _btn_clear_u = create_bordered_button(
            search_box,
            text="Reset",
            variant="secondary",
            size="sm",
            command=self._clear_user_search,
        )
        clear_u_wrap.pack(side="right", padx=(SP_8, SP_0))

        search_wrap, self.ent_search_u = create_text_input(
            search_box,
            font=body_font,
            height=32,
            pad_x=SP_8,
        )
        search_wrap.configure(width=scale_dpi(190))
        search_wrap.pack(side="right")
        self.ent_search_u.bind("<KeyRelease>", lambda _e: self._on_user_search_changed())
        self.ent_search_u.bind("<Return>", lambda _e: self._on_user_search_changed())

        tk.Label(
            search_box,
            text="Cari:",
            font=body_font,
            fg=TEXT_SECONDARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="right", padx=(SP_0, SP_8))

        # Users Footer (dipasang side="bottom" lebih dulu agar selalu terlihat)
        u_footer = tk.Frame(tab_users, bg=BG_MODAL_CANVAS, pady=SP_4)
        u_footer.pack(fill="x", side="bottom", pady=(SP_4, SP_0))
        self.lbl_user_count = tk.Label(
            u_footer,
            text="Total: 0 Pengguna",
            font=font_px(FONT_SIZE_CAPTION, "bold"),
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
        )
        self.lbl_user_count.pack(side="left")
        tk.Label(
            u_footer,
            text="Klik ganda baris untuk mengedit pengguna",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
        ).pack(side="right")

        self.paginator_users = TablePaginator(
            tab_users,
            self._render_users_table,
            page_size=50,
            bg=BG_MODAL_CANVAS,
        )
        self.paginator_users.pack(fill="x", side="bottom", pady=(SP_8, SP_0))

        # Users Table
        u_tree_frame = tk.Frame(
            tab_users,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        u_tree_frame.pack(fill="both", expand=True, pady=(SP_8, SP_0))

        cols = ("no", "username", "fullname", "role", "store", "email", "photo", "status")
        self.tree_users = ttk.Treeview(
            u_tree_frame,
            columns=cols,
            show="headings",
            style="RBAC.Treeview",
        )

        self.tree_users.heading("no", text="No.", anchor="center", command=lambda: self._sort_users_by("id"))
        self.tree_users.heading("username", text="Username", anchor="w", command=lambda: self._sort_users_by("username"))
        self.tree_users.heading("fullname", text="Nama Lengkap", anchor="w", command=lambda: self._sort_users_by("full_name"))
        self.tree_users.heading("role", text="Hak Akses (Role)", anchor="w", command=lambda: self._sort_users_by("role_name"))
        self.tree_users.heading("store", text="Cabang Toko", anchor="w", command=lambda: self._sort_users_by("store_name"))
        self.tree_users.heading("email", text="Email", anchor="w", command=lambda: self._sort_users_by("email"))
        self.tree_users.heading("photo", text="Foto", anchor="center", command=lambda: self._sort_users_by("photo"))
        self.tree_users.heading("status", text="Status", anchor="center", command=lambda: self._sort_users_by("is_active"))

        self.tree_users.column("no", width=scale_dpi(46), minwidth=scale_dpi(40), anchor="center", stretch=False)
        self.tree_users.column("username", width=scale_dpi(120), anchor="w")
        self.tree_users.column("fullname", width=scale_dpi(175), anchor="w")
        self.tree_users.column("role", width=scale_dpi(135), anchor="w")
        self.tree_users.column("store", width=scale_dpi(165), anchor="w")
        self.tree_users.column("email", width=scale_dpi(155), anchor="w")
        self.tree_users.column("photo", width=scale_dpi(60), minwidth=scale_dpi(52), anchor="center", stretch=False)
        self.tree_users.column("status", width=scale_dpi(95), minwidth=scale_dpi(80), anchor="center", stretch=False)

        setup_treeview_zebra_striping(self.tree_users)
        _attach_auto_scrollbars(u_tree_frame, self.tree_users)
        self.tree_users.bind(
            "<Double-1>",
            lambda e: self._open_edit_user_dialog() if self.tree_users.identify_region(e.x, e.y) == "cell" else None,
        )

        # --- TAB 2: HAK AKSES ROLE ---
        tab_roles = tk.Frame(self.notebook, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)
        self.notebook.add(tab_roles, text="Hak Akses Role")

        r_toolbar = tk.Frame(tab_roles, bg=BG_MODAL_CANVAS, pady=SP_4)
        r_toolbar.pack(fill="x", side="top")

        btn_add_r = create_btn_primary(
            r_toolbar,
            text="Tambah Role",
            size="sm",
            command=self._open_add_role_dialog,
        )
        btn_add_r.pack(side="left", padx=(SP_0, SP_8))

        edit_r_wrap, _btn_edit_r = create_bordered_button(
            r_toolbar,
            text="Atur Hak Akses",
            variant="secondary",
            size="sm",
            command=self._open_edit_role_dialog,
        )
        edit_r_wrap.pack(side="left", padx=(SP_0, SP_8))

        refresh_r_wrap, _btn_refresh_r = create_bordered_button(
            r_toolbar,
            text="Segarkan",
            variant="secondary",
            size="sm",
            command=self._load_roles,
        )
        refresh_r_wrap.pack(side="left", padx=(SP_0, SP_8))

        btn_del_r = create_btn_danger(
            r_toolbar,
            text="Hapus Role",
            size="sm",
            command=self._do_delete_role,
        )
        btn_del_r.pack(side="left", padx=(SP_0, SP_8))

        self.paginator_roles = TablePaginator(
            tab_roles,
            self._render_roles_table,
            page_size=15,
            bg=BG_MODAL_CANVAS,
        )
        self.paginator_roles.pack(fill="x", side="bottom", pady=(SP_8, SP_0))

        r_tree_frame = tk.Frame(
            tab_roles,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        r_tree_frame.pack(fill="both", expand=True, pady=(SP_8, SP_0))

        r_cols = ("no", "name", "desc", "perms_count", "summary")
        self.tree_roles = ttk.Treeview(
            r_tree_frame,
            columns=r_cols,
            show="headings",
            style="RBAC.Treeview",
        )

        self.tree_roles.heading("no", text="No.", anchor="center")
        self.tree_roles.heading("name", text="Nama Role", anchor="w")
        self.tree_roles.heading("desc", text="Deskripsi Role", anchor="w")
        self.tree_roles.heading("perms_count", text="Jml Hak Akses", anchor="center")
        self.tree_roles.heading("summary", text="Ringkasan Otoritas Modul", anchor="w")

        self.tree_roles.column("no", width=scale_dpi(46), minwidth=scale_dpi(40), anchor="center", stretch=False)
        self.tree_roles.column("name", width=scale_dpi(150), anchor="w")
        self.tree_roles.column("desc", width=scale_dpi(240), anchor="w")
        self.tree_roles.column("perms_count", width=scale_dpi(120), minwidth=scale_dpi(100), anchor="center", stretch=False)
        self.tree_roles.column("summary", width=scale_dpi(420), anchor="w")

        setup_treeview_zebra_striping(self.tree_roles)
        _attach_auto_scrollbars(r_tree_frame, self.tree_roles)
        self.tree_roles.bind(
            "<Double-1>",
            lambda e: self._open_edit_role_dialog() if self.tree_roles.identify_region(e.x, e.y) == "cell" else None,
        )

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
                return "1" if (u.get("has_photo") or u.get("photo")) else "0"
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

            self.tree_users.insert(
                "",
                "end",
                iid=str(u["id"]),
                values=(
                    start_idx + idx + 1,
                    u.get("username"),
                    u.get("full_name"),
                    role_txt,
                    u.get("store_name", "Semua Cabang"),
                    u.get("email") or "-",
                    "Ada" if (u.get("has_photo") or u.get("photo")) else "-",
                    status_txt,
                ),
                tags=(get_zebra_tag(idx),),
            )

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

            labels = []
            for k in perms[:4]:
                for p in self.all_permissions:
                    if p.get("key") == k:
                        clean_label = p.get("label", "").split("[")[0].strip()
                        labels.append(clean_label)
                        break
            summary_txt = ", ".join(labels)
            if len(perms) > 4:
                summary_txt += f" (+{len(perms) - 4} modul lainnya...)"
            elif not perms:
                summary_txt = "Belum ada hak akses form yang diizinkan"

            self.tree_roles.insert(
                "",
                "end",
                iid=str(r["id"]),
                values=(
                    start_idx + idx + 1,
                    r.get("name"),
                    r.get("description", "-") or "-",
                    count_str,
                    summary_txt,
                ),
                tags=(get_zebra_tag(idx),),
            )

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
            parent=self,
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
            parent=self,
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
            parent=self,
        ):
            def _task():
                return api_client.delete_role(role["id"])

            def _on_done(res):
                messagebox.showinfo("Sukses", f"Role '{role['name']}' berhasil dihapus!", parent=self)
                self._load_roles()

            def _on_err(e):
                messagebox.showerror("Error", f"Gagal menghapus role: {e}", parent=self)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
