import base64
import io
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from desktop.api_client import api_client, run_in_background
from desktop.config import client_config, save_client_config
from desktop.design_system import (
    FONT_CAPTION,
    FONT_LABEL,
    auto_wrap_label,
)
from desktop.spacing import (
    SP_0,
    SP_4,
    SP_8,
    SP_12,
    SP_16,
)
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_GREEN,
    COLOR_RED,
    FONT_NAME,
    FONT_SUBTITLE,
    TEXT_MUTED,
    TEXT_PRIMARY,
    _get_monitor_for_window,
    attach_focus_lifecycle,
    center_window,
    scale_dpi,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import StandardModal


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


def _coerce_bool(val, default=True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    return str(val).strip().lower() not in ("0", "false", "no", "off", "")


class StoreProfileDialog(StandardModal):
    """
    StandardModal: Dialog Profil Toko & Cabang (Khusus Role Admin / settings_profile).
    Form dua kolom berkelompok tanpa pita header, subjudul, maupun bingkai card.
    """
    def __init__(self, parent, current_user=None, on_saved=None):
        # 1. SECURITY & ACCESS CONTROL CHECK (utamakan RBAC has_permission bila tersedia)
        if parent is not None and hasattr(parent, "has_permission"):
            has_access = bool(parent.has_permission(["settings_profile"]))
        else:
            user_role = (current_user.get("role") if current_user else "").strip().lower()
            user_perms = current_user.get("permissions") if isinstance(current_user, dict) else None
            if isinstance(user_perms, list):
                has_access = (user_role == "admin") or ("*" in user_perms) or ("settings_profile" in user_perms)
            else:
                from app.permissions_registry import get_default_role_permissions
                default_perms = get_default_role_permissions(current_user.get("role") if current_user else "")
                has_access = ("*" in default_perms) or ("settings_profile" in default_perms)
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
            title="Profil Toko & Cabang",
            width=780,
            height=580,
            min_width=620,
            min_height=440,
            resizable=True,
            scrollable=True,
        )
        self.current_user = current_user
        self.on_saved = on_saved

        self.stores_list = []
        self.selected_store = None
        self.current_logo_data = ""
        self._preview_img_ref = None

        self._build_ui()
        self._load_stores_data()

    def _clear_combobox_selection(self, cb):
        try:
            if cb.winfo_exists():
                cb.selection_clear()
        except Exception:
            pass

    def _bind_combobox_no_highlight(self, cb):
        cb.bind("<<ComboboxSelected>>", lambda _e, w=cb: self.after_idle(self._clear_combobox_selection, w), add="+")
        cb.bind("<FocusIn>", lambda _e, w=cb: self.after_idle(self._clear_combobox_selection, w), add="+")
        self._clear_combobox_selection(cb)

    def _make_entry(self, parent, font=None, height=40):
        wrap = tk.Frame(
            parent, height=scale_dpi(height), bg=BG_INPUT_FIELD,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS,
        )
        wrap.pack_propagate(False)
        ent = tk.Entry(
            wrap, font=font or self._input_font, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightthickness=0,
        )
        ent.pack(fill="both", expand=True, padx=scale_dpi(12))
        ent._border_wrap = wrap
        ent.bind(
            "<FocusIn>",
            lambda _e, w=wrap: w.configure(
                highlightthickness=2, highlightbackground=BORDER_FOCUS, highlightcolor=BORDER_FOCUS
            ),
            add="+",
        )
        ent.bind(
            "<FocusOut>",
            lambda _e, w=wrap: w.configure(
                highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS
            ),
            add="+",
        )
        return wrap, ent

    def _make_multiline(self, parent, font=None, height=2, wrap="word"):
        txt = MultilineEntry(
            parent, font=font or self._input_font, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY,
            relief="flat", bd=0, highlightthickness=1,
            highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS,
            height=height, wrap=wrap, padx=scale_dpi(12), pady=scale_dpi(8),
        )
        attach_focus_lifecycle(txt)
        return txt

    def _fit_height_to_content(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            req_h = self._body.winfo_reqheight() + self.bottom_bar.winfo_reqheight() + scale_dpi(32)
            _mx, _my, _sw, sh = _get_monitor_for_window(self)
            try:
                tk_sh = int(self.winfo_screenheight())
                eff_sh = min(sh, tk_sh) if tk_sh > 0 else sh
            except Exception:
                eff_sh = sh
            max_h = int(eff_sh * 0.90)
            target_h = max(scale_dpi(360), min(req_h, max_h))
            target_w = self.modal_width
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
            if hasattr(self.card_container, "_sync_scroll"):
                self.card_container._sync_scroll()
        except Exception:
            pass

    def _build_ui(self):
        self._input_font = (FONT_NAME, -scale_dpi(14))
        self.option_add("*TCombobox*Listbox.font", self._input_font)

        st = ttk.Style(self)
        st.configure(
            "StoreProfile.TCombobox",
            padding=[scale_dpi(12), scale_dpi(6)],
            font=self._input_font,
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
            "StoreProfile.TCombobox",
            bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            fieldbackground=[("readonly", BG_INPUT_FIELD)],
            selectbackground=[("readonly", BG_INPUT_FIELD)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
            borderwidth=[("focus", 2), ("!focus", 1)],
        )
        st.configure(
            "StoreProfile.TCheckbutton",
            background=BG_MODAL_CANVAS,
            foreground=TEXT_PRIMARY,
            font=self._input_font,
        )
        st.map(
            "StoreProfile.TCheckbutton",
            background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
            foreground=[("disabled", TEXT_MUTED)],
        )

        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_8)
        body.pack(fill="both", expand=True)
        self._body = body

        # 0. Pemilih Toko / Cabang (full width)
        tk.Label(
            body, text="Pilih Cabang / Toko", font=FONT_LABEL,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))

        sel_box = tk.Frame(body, bg=BG_MODAL_CANVAS)
        sel_box.pack(fill="x", pady=(SP_0, SP_12))
        sel_box.columnconfigure(0, weight=1)

        self.cb_store_select = ttk.Combobox(
            sel_box, state="readonly", font=self._input_font, style="StoreProfile.TCombobox"
        )
        self.cb_store_select.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))
        self.cb_store_select.bind("<<ComboboxSelected>>", self._on_store_selected)
        self._bind_combobox_no_highlight(self.cb_store_select)

        self._new_branch_wrap, self.btn_new_branch = create_bordered_button(
            sel_box, text="Tambah Cabang", variant="secondary", size="md",
            command=self._reset_to_new_store,
        )
        self._new_branch_wrap.grid(row=0, column=1, sticky="e")

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_4, SP_12))

        # Kelompok 1: Identitas & Kontak (2 kolom)
        tk.Label(
            body, text="Identitas & Kontak", font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_8))

        g1 = tk.Frame(body, bg=BG_MODAL_CANVAS)
        g1.pack(fill="x", pady=(SP_0, SP_12))
        g1.columnconfigure(0, weight=1, uniform="col2")
        g1.columnconfigure(1, weight=1, uniform="col2")

        def _col_cell(parent, row, col, label_text, sticky="ew", pady=(SP_0, SP_12), columnspan=1):
            px = (SP_0, SP_0) if columnspan == 2 else ((SP_0, SP_8) if col == 0 else (SP_8, SP_0))
            cell = tk.Frame(parent, bg=BG_MODAL_CANVAS)
            cell.grid(row=row, column=col, columnspan=columnspan, sticky=sticky, padx=px, pady=pady)
            tk.Label(
                cell, text=label_text, font=FONT_LABEL,
                fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
            ).pack(fill="x", pady=(SP_0, SP_4))
            return cell

        c_code = _col_cell(g1, 0, 0, "Kode Cabang / Toko")
        w_code, self.ent_code = self._make_entry(c_code)
        w_code.pack(fill="x")

        c_name = _col_cell(g1, 0, 1, "Nama Toko / Usaha")
        w_name, self.ent_name = self._make_entry(c_name)
        w_name.pack(fill="x")

        c_type = _col_cell(g1, 1, 0, "Tipe Entitas")
        self.cb_type = ttk.Combobox(
            c_type, state="readonly", font=self._input_font, style="StoreProfile.TCombobox",
            values=["STORE (Toko Retail)", "WAREHOUSE (Gudang Pusat / DC)"]
        )
        self.cb_type.pack(fill="x")
        self.cb_type.current(0)
        self._bind_combobox_no_highlight(self.cb_type)

        c_status = _col_cell(g1, 1, 1, "Status Operasional")
        self.cb_status = ttk.Combobox(
            c_status, state="readonly", font=self._input_font, style="StoreProfile.TCombobox",
            values=["Aktif (Beroperasi)", "Nonaktif (Tutup)"]
        )
        self.cb_status.pack(fill="x")
        self.cb_status.current(0)
        self._bind_combobox_no_highlight(self.cb_status)

        c_phone = _col_cell(g1, 2, 0, "No. Telepon / WhatsApp", sticky="ew")
        w_phone, self.ent_phone = self._make_entry(c_phone)
        w_phone.pack(fill="x")

        c_addr = _col_cell(g1, 3, 0, "Alamat Lengkap Toko", sticky="ew", pady=(SP_0, SP_0), columnspan=2)
        self.ent_address = self._make_multiline(c_addr, height=2, wrap="word")
        self.ent_address.pack(fill="x")

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_4, SP_12))

        # Kelompok 2: Pembayaran & Pengadaan (2 kolom)
        tk.Label(
            body, text="Pembayaran & Pengadaan", font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_8))

        g2 = tk.Frame(body, bg=BG_MODAL_CANVAS)
        g2.pack(fill="x", pady=(SP_0, SP_12))
        g2.columnconfigure(0, weight=1, uniform="col2")
        g2.columnconfigure(1, weight=1, uniform="col2")

        self._qris_col = _col_cell(g2, 0, 0, "QRIS Statis Toko (EMVCo)", sticky="new", pady=(SP_0, SP_0))
        self.ent_qris_static = self._make_multiline(
            self._qris_col, font=self._input_font, height=3, wrap="char"
        )
        self.ent_qris_static.pack(fill="x")
        self.ent_qris_static.bind("<KeyRelease>", lambda _e: self._validate_qris_preview())

        self.lbl_qris_status = tk.Label(
            self._qris_col,
            text="Opsional: tempel string QRIS statis resmi toko (diawali 000201...) agar QR kasir bisa di-scan.",
            font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_MODAL_CANVAS, anchor="w", justify="left"
        )
        self.lbl_qris_status.pack(fill="x", anchor="w", pady=(SP_4, SP_0))
        auto_wrap_label(self.lbl_qris_status, margin=SP_8, min_width=140)

        def _sync_qris_wrap(_e=None):
            try:
                if not self.lbl_qris_status.winfo_exists():
                    return
                cw = self._qris_col.winfo_width()
                if cw > 140:
                    self.lbl_qris_status.configure(wraplength=max(140, cw - SP_8))
            except Exception:
                pass

        self._qris_col.bind("<Configure>", _sync_qris_wrap, add="+")
        self.card_container.bind("<Configure>", _sync_qris_wrap, add="+")
        self.lbl_qris_status.bind("<Map>", _sync_qris_wrap, add="+")

        rop_col = _col_cell(g2, 0, 1, "Auto Draft PO (EOD)", sticky="new", pady=(SP_0, SP_0))
        self.var_auto_draft_po = tk.BooleanVar(value=False)
        self.chk_auto_draft_po = ttk.Checkbutton(
            rop_col,
            text="Buat Draft PO otomatis tiap Tutup Hari (EOD)",
            variable=self.var_auto_draft_po,
            style="StoreProfile.TCheckbutton",
        )
        self.chk_auto_draft_po.pack(anchor="w", pady=(SP_0, SP_12))

        tk.Label(
            rop_col, text="Periode Moving Avg", font=FONT_LABEL,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        # Tetap readonly (bukan disabled): rop_window_days dipakai juga oleh Smart ROP (product_router.py)
        self.cb_rop_window = ttk.Combobox(
            rop_col, state="readonly", font=self._input_font, style="StoreProfile.TCombobox",
            width=14, values=["30 Hari", "14 Hari"]
        )
        self.cb_rop_window.current(0)
        self.cb_rop_window.pack(fill="x")
        self._bind_combobox_no_highlight(self.cb_rop_window)

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_4, SP_12))

        # Kelompok 3: Logo Toko
        tk.Label(
            body, text="Logo Toko (Header)", font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_8))

        logo_box = tk.Frame(body, bg=BG_MODAL_CANVAS)
        logo_box.pack(fill="x", anchor="w", pady=(SP_0, SP_8))

        self.lbl_logo_preview = tk.Label(
            logo_box, text="Belum Ada Logo", font=FONT_CAPTION, fg=TEXT_MUTED,
            bg=BG_INPUT_MUTED, width=16, height=2, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        self.lbl_logo_preview.pack(side="left", padx=(SP_0, SP_8))

        self._choose_logo_wrap, self.btn_choose_logo = create_bordered_button(
            logo_box, text="Pilih Gambar Logo...", variant="secondary", size="md",
            command=self._choose_logo,
        )
        self._choose_logo_wrap.pack(side="left", padx=(SP_0, SP_8))

        self._remove_logo_wrap, self.btn_remove_logo = create_bordered_button(
            logo_box, text="Hapus Logo", variant="secondary", size="md",
            command=self._remove_logo,
        )
        self._remove_logo_wrap.pack(side="left")

        # Footer sticky: Batal (secondary #6B7280) di kiri, Simpan (primary) di kanan
        self.btn_cancel.destroy()
        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar, text="Batal [Esc]", command=self.close_modal,
            variant="secondary", size="md",
        )
        self.btn_save = create_btn_primary(
            self.bottom_bar, text="Simpan", size="md", command=self._do_save
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))
        self._cancel_wrap.pack(side="right", padx=(SP_0, SP_0))
        self._sync_footer_order()

        self._update_logo_preview()
        self._fit_height_to_content()
        self.after_idle(self._fit_height_to_content)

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
                if hasattr(self, "btn_remove_logo"):
                    self.btn_remove_logo.configure(state="normal")
                return
            except Exception:
                pass
        self._preview_img_ref = None
        self.lbl_logo_preview.configure(image="", text="Belum Ada Logo")
        if hasattr(self, "btn_remove_logo"):
            self.btn_remove_logo.configure(state="disabled")

    def _load_stores_data(self):
        def _fetch():
            if hasattr(api_client, "invalidate_cache"):
                api_client.invalidate_cache("stores")
                api_client.invalidate_cache("stores_all")
            return api_client.get_stores(include_inactive=True)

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
                self._clear_combobox_selection(self.cb_store_select)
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
            info = validate_emvco_qris_payload(raw, require_static_merchant=True)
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

        is_act = _coerce_bool(store.get("is_active"), default=True)
        self.cb_status.current(0 if is_act else 1)

        if hasattr(self, "var_auto_draft_po"):
            self.var_auto_draft_po.set(_coerce_bool(store.get("auto_draft_po_on_eod"), default=False))
        if hasattr(self, "cb_rop_window"):
            raw_win = store.get("rop_window_days")
            win_days = int(raw_win) if raw_win not in (None, "") else 30
            self.cb_rop_window.current(1 if win_days == 14 else 0)

        for cb in (self.cb_store_select, self.cb_type, self.cb_status, getattr(self, "cb_rop_window", None)):
            if cb is not None:
                self._clear_combobox_selection(cb)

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
        for cb in (self.cb_store_select, self.cb_type, self.cb_status, getattr(self, "cb_rop_window", None)):
            if cb is not None:
                self._clear_combobox_selection(cb)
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
                validate_emvco_qris_payload(qris_static, require_static_merchant=True)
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
