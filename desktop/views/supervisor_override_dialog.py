import tkinter as tk
from tkinter import ttk

from desktop.api_client import api_client, run_in_background
from desktop.design_system import auto_wrap_label, create_text_input
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    COLOR_RED,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    INPUT_HEIGHT_MD,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import StandardModal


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


class SupervisorOverrideDialog(StandardModal):
    """
    Dialog Otorisasi Cepat Supervisor / Asisten Toko.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu tombol primary.
    """

    def __init__(
        self,
        parent,
        action_name="Void / Batal Transaksi",
        required_permission="pos_void",
        on_authorized=None,
        include_credentials=False,
    ):
        self.action_name = action_name
        self.required_permission = required_permission
        self.on_authorized = on_authorized
        self.include_credentials = include_credentials
        self.is_verifying = False

        super().__init__(
            parent,
            title="Otorisasi Supervisor",
            width=460,
            height=360,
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
            _mx, _my, _sw, sh = _get_monitor_for_window(self)
            tk_sh = int(self.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_h = max(scale_dpi(300), int(sh * MODAL_MAX_HEIGHT_RATIO))
            req_h = self.card_container.winfo_reqheight() + self.bottom_bar.winfo_reqheight() + scale_dpi(SP_24 + SP_16)
            target_h = min(max(scale_dpi(320), req_h), max_h)
            self.modal_height = target_h
            self.geometry(f"{self.modal_width}x{target_h}")
            center_window(self, self.modal_width, target_h, self.parent)
        except Exception:
            pass

    def close_modal(self):
        if not self.is_verifying:
            super().close_modal()

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)

        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)

        notice_box = tk.Frame(
            body,
            bg=BG_WARNING,
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        notice_box.pack(fill="x", pady=(SP_0, SP_16))

        lbl_notice = tk.Label(
            notice_box,
            text=f"Aksi memerlukan izin supervisor:\n{self.action_name}",
            font=bold_font,
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            justify="left",
            anchor="w",
        )
        lbl_notice.pack(fill="x")
        auto_wrap_label(lbl_notice, margin=SP_12, min_width=180)

        tk.Label(
            body, text="Username / NIK Supervisor", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        w_user, self.ent_username = create_text_input(
            body, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        w_user.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            body, text="Password / PIN Otorisasi", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))
        w_pwd, self.ent_password = create_text_input(
            body, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
        )
        self.ent_password.configure(show="*")
        w_pwd.pack(fill="x", pady=(SP_0, SP_8))

        self.lbl_status = tk.Label(
            body, text="", font=caption_font, fg=COLOR_RED,
            bg=BG_MODAL_CANVAS, anchor="w", justify="left"
        )
        self.lbl_status.pack(fill="x", pady=(SP_0, SP_4))
        auto_wrap_label(self.lbl_status, margin=SP_4, min_width=180)

        self.prog_bar = ttk.Progressbar(body, mode="indeterminate")

        # Footer: Batal [Esc] kiri -> Setujui Aksi [Enter] kanan (size md)
        self.btn_cancel.destroy()
        self.btn_submit = create_btn_primary(
            self.bottom_bar, text="Setujui Aksi [Enter]", size="md", command=self._do_verify
        )
        self.btn_submit.pack(side="right", padx=(SP_8, SP_0))
        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar, text="Batal [Esc]", variant="secondary", size="md", command=self._do_cancel
        )
        self._cancel_wrap.pack(side="right")

        self.ent_username.bind("<Return>", lambda e: self._do_verify())
        self.ent_password.bind("<Return>", lambda e: self._do_verify())
        self.bind("<Escape>", lambda e: self._do_cancel())
        self.after(60, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

    def _do_cancel(self):
        self.close_modal()

    def _do_verify(self):
        if self.is_verifying:
            return

        username = self.ent_username.get().strip()
        password = self.ent_password.get()

        if not username or not password:
            self.lbl_status.configure(text="Username dan kata sandi supervisor wajib diisi!", fg=COLOR_RED)
            return

        self.is_verifying = True
        self.lbl_status.configure(text="Memverifikasi hak akses supervisor...", fg=COLOR_PRIMARY)
        self.btn_submit.configure(state="disabled", text="Memverifikasi...")
        self.btn_cancel.configure(state="disabled")
        _set_input_disabled(self.ent_username, True)
        _set_input_disabled(self.ent_password, True)
        self.prog_bar.pack(fill="x", pady=(SP_0, SP_4))
        self.prog_bar.start(10)

        def _task():
            return api_client.verify_supervisor(
                username=username,
                password=password,
                required_permission=self.required_permission,
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.prog_bar.stop()
            self.is_verifying = False
            self.close_modal()
            if callable(self.on_authorized):
                if self.include_credentials and isinstance(res, dict):
                    res = {**res, "_supervisor_username": username, "_supervisor_password": password}
                self.on_authorized(res)

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.is_verifying = False
            self.prog_bar.stop()
            self.prog_bar.pack_forget()
            self.btn_submit.configure(state="normal", text="Setujui Aksi [Enter]")
            self.btn_cancel.configure(state="normal")
            _set_input_disabled(self.ent_username, False)
            _set_input_disabled(self.ent_password, False)
            self.lbl_status.configure(text=f"Gagal: {err}", fg=COLOR_RED)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
