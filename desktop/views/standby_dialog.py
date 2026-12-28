from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

from desktop.api_client import api_client, run_in_background
from desktop.design_system import auto_wrap_label, create_text_input
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    safe_after,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    COLOR_RED,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
    set_window_icon,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary


def _set_input_disabled(ent, disabled=True):
    wrap = getattr(ent, "_border_wrap", None)
    if disabled:
        ent.configure(state="disabled", disabledbackground=BG_INPUT_MUTED)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
    else:
        ent.configure(state="normal", bg=BG_INPUT_FIELD)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_FIELD, highlightbackground=BORDER_CONTROL, highlightthickness=1)


class StandbyDialog(tk.Toplevel):
    """
    Dialog Mode Siaga / Idle Terminal Lock Screen.
    Tanpa pita header berwarna, tanpa ikon emoji, tanpa bingkai berlapis.
    """

    def __init__(self, parent, current_user, active_shift=None, on_unlock=None, on_logout=None):
        super().__init__(parent)
        self.title("Mode Siaga (Standby) - TOKOKU POS")
        self.geometry(f"{scale_dpi(480)}x{scale_dpi(420)}")
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass

        self.current_user = current_user or {}
        self.active_shift = active_shift or {}
        self.on_unlock = on_unlock
        self.on_logout = on_logout
        self.is_verifying = False

        # Inisialisasi atribut widget secara defensif untuk mencegah AttributeError pada callback
        self.lbl_status = None
        self.ent_username = None
        self.ent_password = None
        self.btn_unlock = None
        self.btn_logout = None
        self.prog_bar = None

        set_window_icon(self)
        self._build_ui()

        # Prevent closing via Alt+F4 or window X button without auth
        self.protocol("WM_DELETE_WINDOW", self._on_close_attempt)
        self._fit_dialog_geometry(parent)
        self.after_idle(lambda: self._fit_dialog_geometry(parent))

    def _fit_dialog_geometry(self, parent=None):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            _mx, _my, _sw, sh = _get_monitor_for_window(self)
            tk_sh = int(self.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(scale_dpi(340), int(sh * MODAL_MAX_HEIGHT_RATIO))
            req_h = self.winfo_reqheight()
            w = scale_dpi(460)
            h = min(max(scale_dpi(360), req_h), max_h)
            self.geometry(f"{w}x{h}")
            center_window(self, w, h, parent or self.master)
        except Exception:
            pass

    def _on_close_attempt(self):
        if hasattr(self, "lbl_status") and self.lbl_status and self.lbl_status.winfo_exists():
            self.lbl_status.configure(
                text="Masukkan kata sandi atau klik Logout untuk keluar.",
                fg=COLOR_RED,
            )

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")

        body = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=SP_24, pady=SP_24)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="Terminal Dalam Mode Siaga",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_12))

        info_box = tk.Frame(
            body,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        info_box.pack(fill="x", pady=(SP_0, SP_16))

        c_name = self.current_user.get("full_name") or self.current_user.get("username") or "Kasir"
        c_role = self.current_user.get("role") or "Cashier"
        s_num = self.active_shift.get("shift_number") or "-"

        lbl_cashier = tk.Label(
            info_box,
            text=f"Kasir Aktif: {c_name} ({c_role})",
            font=bold_font,
            fg=TEXT_PRIMARY,
            bg=BG_INPUT_MUTED,
            anchor="w",
        )
        lbl_cashier.pack(fill="x")
        auto_wrap_label(lbl_cashier, margin=SP_12, min_width=180)

        time_now = datetime.now().strftime("%H.%M WIB")
        tk.Label(
            info_box,
            text=f"Waktu Terkunci: {time_now} | Sesi Shift: #{s_num}",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_INPUT_MUTED,
            anchor="w",
        ).pack(fill="x", pady=(SP_4, SP_0))

        tk.Label(
            body,
            text="Username (Kasir Aktif atau Supervisor/Admin)",
            font=bold_font,
            fg=TEXT_SECONDARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))

        w_user, self.ent_username = create_text_input(body, font=body_font, height=48, pad_x=SP_12)
        w_user.pack(fill="x", pady=(SP_0, SP_12))
        self.ent_username.insert(0, self.current_user.get("username", ""))
        self.ent_username.bind("<Return>", lambda e: self.ent_password.focus_set())

        tk.Label(
            body,
            text="Kata Sandi / PIN Otorisasi",
            font=bold_font,
            fg=TEXT_SECONDARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))

        w_pwd, self.ent_password = create_text_input(body, font=body_font, height=48, pad_x=SP_12)
        self.ent_password.configure(show="*")
        w_pwd.pack(fill="x", pady=(SP_0, SP_8))

        self.lbl_status = tk.Label(
            body,
            text="Ketik kata sandi Anda untuk melanjutkan transaksi.",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
            justify="left",
        )
        self.lbl_status.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(self.lbl_status, margin=SP_8, min_width=180)

        self.prog_bar = ttk.Progressbar(body, mode="indeterminate")

        btn_box = tk.Frame(body, bg=BG_MODAL_CANVAS)
        btn_box.pack(fill="x", side="bottom")
        btn_box.columnconfigure(0, weight=1, uniform="sb_btn")
        btn_box.columnconfigure(1, weight=1, uniform="sb_btn")

        logout_wrap, self.btn_logout = create_bordered_button(
            btn_box, text="Ganti Kasir / Logout", variant="secondary", size="md", command=self._do_logout_click
        )
        logout_wrap.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_4))

        self.btn_unlock = create_btn_primary(
            btn_box, text="Buka Kunci [Enter]", size="md", command=self._do_unlock
        )
        self.btn_unlock.grid(row=0, column=1, sticky="ew", padx=(SP_4, SP_0))

        self.ent_password.bind("<Return>", lambda e: self._do_unlock())
        safe_after(self, 60, lambda: self.ent_password.focus_set() if self.winfo_exists() and self.ent_password else None)

    def _do_logout_click(self):
        if messagebox.askyesno(
            "Konfirmasi Logout",
            "Apakah Anda yakin ingin logout dari sesi kasir saat ini?\n"
            "Pastikan tidak ada transaksi tertunda yang belum tersimpan.",
            parent=self,
        ):
            self.destroy()
            if callable(self.on_logout):
                self.on_logout()

    def _do_unlock(self):
        if self.is_verifying:
            return

        password = self.ent_password.get() if self.ent_password else ""
        username = self.ent_username.get().strip() if self.ent_username else ""
        if not username or not password:
            if self.lbl_status and self.lbl_status.winfo_exists():
                self.lbl_status.configure(text="Username dan kata sandi tidak boleh kosong!", fg=COLOR_RED)
            return

        self.is_verifying = True
        if self.lbl_status and self.lbl_status.winfo_exists():
            self.lbl_status.configure(text="Memverifikasi kata sandi...", fg=COLOR_PRIMARY)
        if self.btn_unlock and self.btn_unlock.winfo_exists():
            self.btn_unlock.configure(state="disabled", text="Memverifikasi...")
        if self.btn_logout and self.btn_logout.winfo_exists():
            self.btn_logout.configure(state="disabled")
        if self.ent_username and self.ent_username.winfo_exists():
            _set_input_disabled(self.ent_username, True)
        if self.ent_password and self.ent_password.winfo_exists():
            _set_input_disabled(self.ent_password, True)
        if self.prog_bar and self.btn_unlock and self.btn_unlock.master:
            self.prog_bar.pack(fill="x", pady=(SP_0, SP_8), before=self.btn_unlock.master)
            self.prog_bar.start(10)

        current_username = str(self.current_user.get("username", "")).strip().lower()

        def _task():
            if username.lower() == current_username:
                return api_client.verify_self(password=password)
            return api_client.verify_supervisor(username=username, password=password)

        def _on_done(res):
            if not self.winfo_exists():
                return
            if self.prog_bar:
                self.prog_bar.stop()
            self.destroy()
            if callable(self.on_unlock):
                self.on_unlock()

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_verifying = False
            if self.prog_bar:
                self.prog_bar.stop()
                self.prog_bar.pack_forget()
            if self.btn_unlock and self.btn_unlock.winfo_exists():
                self.btn_unlock.configure(state="normal", text="Buka Kunci [Enter]")
            if self.btn_logout and self.btn_logout.winfo_exists():
                self.btn_logout.configure(state="normal")
            if self.ent_username and self.ent_username.winfo_exists():
                _set_input_disabled(self.ent_username, False)
            if self.ent_password and self.ent_password.winfo_exists():
                _set_input_disabled(self.ent_password, False)
                self.ent_password.delete(0, "end")
                self.ent_password.focus_set()
            if self.lbl_status and self.lbl_status.winfo_exists():
                self.lbl_status.configure(text=str(err) or "Verifikasi gagal. Coba lagi.", fg=COLOR_RED)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
