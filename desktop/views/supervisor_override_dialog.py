import tkinter as tk
from tkinter import ttk

from desktop.api_client import api_client, non_blocking_busy, run_in_background
from desktop.design_system import auto_wrap_label, create_combobox_input, create_text_input
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16, SP_24
from desktop.styles import (
    safe_after,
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


VOID_REASON_PRESETS = (
    "Salah scan",
    "Konsumen batal beli",
    "Uang tidak cukup",
    "Barang rusak / harga tidak cocok",
    "Lainnya",
)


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
        require_reason=False,
        on_cancel=None,
    ):
        self.action_name = action_name
        self.required_permission = required_permission
        self.on_authorized = on_authorized
        self.include_credentials = include_credentials
        self.require_reason = bool(require_reason)
        self.on_cancel = on_cancel
        self._approved = False
        self.is_verifying = False

        super().__init__(
            parent,
            title="Otorisasi Supervisor",
            width=460,
            height=420 if self.require_reason else 360,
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
            cb_cancel = self.on_cancel if not self._approved else None
            super().close_modal()
            if callable(cb_cancel):
                try:
                    cb_cancel()
                except Exception:
                    pass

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
        w_pwd.pack(fill="x", pady=(SP_0, SP_12 if self.require_reason else SP_8))

        self.cb_reason = None
        self.ent_reason_note = None
        self._note_container = None
        if self.require_reason:
            tk.Label(
                body, text="Alasan Pembatalan", font=bold_font,
                fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
            ).pack(fill="x", pady=(SP_0, SP_4))
            w_reason, self.cb_reason = create_combobox_input(
                body, values=list(VOID_REASON_PRESETS), height=INPUT_HEIGHT_MD, bg=BG_MODAL_CANVAS
            )
            self.cb_reason.current(0)
            w_reason.pack(fill="x", pady=(SP_0, SP_8))

            self._note_container = tk.Frame(body, bg=BG_MODAL_CANVAS)
            tk.Label(
                self._note_container, text="Catatan Alasan", font=bold_font,
                fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
            ).pack(fill="x", pady=(SP_0, SP_4))
            w_note, self.ent_reason_note = create_text_input(
                self._note_container, font=body_font, height=INPUT_HEIGHT_MD, pad_x=SP_12
            )
            w_note.pack(fill="x", pady=(SP_0, SP_8))
            self.ent_reason_note.bind("<Return>", lambda e: self._do_verify())

            def _on_reason_changed(_e=None):
                if self.cb_reason.get().strip() == "Lainnya":
                    self._note_container.pack(fill="x", before=self.lbl_status)
                    self.after_idle(lambda: self.ent_reason_note.focus_set() if self.winfo_exists() else None)
                else:
                    self._note_container.pack_forget()
                self._fit_dialog_geometry()

            self.cb_reason.bind("<<ComboboxSelected>>", _on_reason_changed)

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
        safe_after(self, 60, lambda: self.ent_username.focus_set() if self.winfo_exists() else None)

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

        selected_reason = ""
        if self.require_reason and self.cb_reason is not None:
            r_choice = self.cb_reason.get().strip()
            if r_choice == "Lainnya":
                note = self.ent_reason_note.get().strip() if self.ent_reason_note is not None else ""
                if not note:
                    self.lbl_status.configure(text="Catatan alasan wajib diisi jika memilih 'Lainnya'!", fg=COLOR_RED)
                    if self.ent_reason_note is not None:
                        self.ent_reason_note.focus_set()
                    return
                selected_reason = f"Lainnya: {note}"
            else:
                selected_reason = r_choice or VOID_REASON_PRESETS[0]

        self.is_verifying = True
        self.lbl_status.configure(text="Memverifikasi hak akses supervisor...", fg=COLOR_PRIMARY)
        self.btn_submit.configure(state="disabled", text="Memverifikasi...")
        self.btn_cancel.configure(state="disabled")
        _set_input_disabled(self.ent_username, True)
        _set_input_disabled(self.ent_password, True)
        if self.cb_reason is not None:
            try:
                self.cb_reason.configure(state="disabled")
            except Exception:
                pass
        if self.ent_reason_note is not None:
            _set_input_disabled(self.ent_reason_note, True)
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
            self._approved = True
            self.close_modal()
            if callable(self.on_authorized):
                payload = dict(res) if isinstance(res, dict) else {"ok": True}
                if self.include_credentials:
                    payload["_supervisor_username"] = username
                    payload["_supervisor_password"] = password
                if self.require_reason:
                    payload["reason"] = selected_reason
                self.on_authorized(payload)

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
            if self.cb_reason is not None:
                try:
                    self.cb_reason.configure(state="readonly")
                except Exception:
                    pass
            if self.ent_reason_note is not None:
                _set_input_disabled(self.ent_reason_note, False)
            self.lbl_status.configure(text=f"Gagal: {err}", fg=COLOR_RED)
            self.ent_password.delete(0, "end")
            self.ent_password.focus_set()

        with non_blocking_busy():
            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
