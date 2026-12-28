"""
Komponen Loading Overlay & PageStateOverlay terpusat untuk transisi dan state halaman TOKOKU.
Mematuhi 100% token warna, font, dan spasi Design System (desktop/styles.py & spacing.py)
serta aturan ui-ux-rules Bagian 7 (memuat, kosong, gagal, offline).
"""

import time
import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_ERROR,
    BG_MAIN,
    BG_MAIN_CANVAS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_ERROR,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_WARNING,
    FONT_ICON_MD,
    FONT_SIZE_BODY,
    FONT_SIZE_H3,
    FONT_SMALL,
    FONT_SUBTITLE,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WARNING,
    font_px,
    is_widget_alive,
    sanitize_emoji,
    scale_dpi,
)
from desktop.spacing import SP_4, SP_8, SP_12, SP_16, SP_24


_LOADING_PB_STYLE = "TokokuLoading.Horizontal.TProgressbar"


def _ensure_loading_progressbar_style(widget):
    try:
        style = ttk.Style(widget)
        style.configure(
            _LOADING_PB_STYLE,
            troughcolor=BG_MAIN,
            background=COLOR_PRIMARY,
            bordercolor=BG_MAIN,
            lightcolor=COLOR_PRIMARY,
            darkcolor=COLOR_PRIMARY,
            troughrelief="flat",
            borderwidth=0,
            thickness=scale_dpi(8),
        )
    except Exception:
        pass


class LoadingOverlay(tk.Frame):
    """
    Overlay pemuatan instan berbasis tk.Frame murni (<2ms) dengan kartu 360px di tengah jendela aktif
    dan progressbar 312x8px COLOR_PRIMARY. Mendukung show()/hide() instan maupun show_delayed(400ms)/
    hide_delayed(500ms) agar proses singkat tidak berkedip. Tidak pernah mengambil fokus keyboard.
    """

    def __init__(self, parent, bg=BG_MAIN_CANVAS):
        # Ring luar 2px agar kartu mengambang jelas terpisah dari tabel tanpa tirai blank penuh
        super().__init__(parent, bg=BORDER_DEFAULT, padx=2, pady=2, takefocus=0)
        self._visible = False
        self._applied_wait_cursor = False
        self._anim_timer = None
        self._delay_timer = None
        self._min_hide_timer = None
        self._shown_at = 0.0
        self._pending_title = None
        self._pending_subtitle = None
        self._anim_step = 0
        self._base_title = "Memuat data"
        # 312px konten + 48px padding + 2px border card + 4px ring elevasi luar
        self._card_outer_width = scale_dpi(360) + 6

        _ensure_loading_progressbar_style(self)

        pad = scale_dpi(24)
        self.card = tk.Frame(
            self,
            bg=BG_SURFACE_CARD,
            highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_CONTROL,
            highlightthickness=1,
            padx=pad,
            pady=pad,
            takefocus=0,
        )
        self.card.pack(fill="both", expand=True)

        inner_w = scale_dpi(312)
        self.lbl_title = tk.Label(
            self.card,
            text="Memuat data...",
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
            wraplength=inner_w,
            justify="center",
        )
        self.lbl_title.pack(fill="x", pady=(0, scale_dpi(8)))

        self.lbl_subtitle = tk.Label(
            self.card,
            text="Mohon tunggu sebentar...",
            font=font_px(FONT_SIZE_BODY),
            fg=TEXT_SECONDARY,
            bg=BG_SURFACE_CARD,
            wraplength=inner_w,
            justify="center",
        )
        self.lbl_subtitle.pack(fill="x", pady=(0, scale_dpi(16)))

        # Frame pembungkus tinggi 8px agar tema clam tidak memaksa tinggi minimum 18px
        pb_box = tk.Frame(self.card, bg=BG_MAIN, height=scale_dpi(8))
        pb_box.pack(fill="x")
        pb_box.pack_propagate(False)
        self.progress = ttk.Progressbar(
            pb_box,
            mode="indeterminate",
            length=inner_w,
            style=_LOADING_PB_STYLE,
        )
        self.progress.pack(fill="both", expand=True)

    def _cancel_timer(self, attr: str):
        timer_id = getattr(self, attr, None)
        if timer_id:
            try:
                self.after_cancel(timer_id)
            except Exception:
                pass
            setattr(self, attr, None)

    def _apply_copy(self, title: str, subtitle: str):
        self._base_title = (title or "Memuat data").rstrip(".")
        if is_widget_alive(self.lbl_title):
            self.lbl_title.configure(text=f"{self._base_title}...")
        if is_widget_alive(self.lbl_subtitle):
            self.lbl_subtitle.configure(text=subtitle or "Mohon tunggu sebentar...")

    def show(self, title: str = "Memuat halaman", subtitle: str = "Mohon tunggu sebentar..."):
        if not is_widget_alive(self):
            return
        self._cancel_timer("_delay_timer")
        self._cancel_timer("_min_hide_timer")
        self._anim_step = 0
        self._apply_copy(title, subtitle)
        self.place(relx=0.5, rely=0.5, anchor="center", width=self._card_outer_width)
        self.tkraise()
        if not self._visible:
            self._visible = True
            self._shown_at = time.monotonic()
            try:
                self.winfo_toplevel().configure(cursor="watch")
                self._applied_wait_cursor = True
            except Exception:
                pass
            try:
                self.progress.start(12)
            except Exception:
                pass
        self._schedule_dots()

    def show_delayed(self, title: str = "Memuat data...", subtitle: str = "Mohon tunggu sebentar...", delay_ms: int = 400):
        if not is_widget_alive(self):
            return
        self._cancel_timer("_min_hide_timer")
        if self._visible:
            self._apply_copy(title, subtitle)
            return
        self._pending_title = title
        self._pending_subtitle = subtitle
        if self._delay_timer:
            return

        def _commit():
            self._delay_timer = None
            if not is_widget_alive(self):
                return
            self.show(
                title=self._pending_title or "Memuat data...",
                subtitle=self._pending_subtitle or "Mohon tunggu sebentar...",
            )

        try:
            self._delay_timer = self.after(max(0, int(delay_ms)), _commit)
        except Exception:
            self._delay_timer = None

    def hide_delayed(self, min_visible_ms: int = 500):
        self._cancel_timer("_delay_timer")
        if not self._visible:
            return
        elapsed_ms = (time.monotonic() - self._shown_at) * 1000.0
        remaining_ms = int(round(min_visible_ms - elapsed_ms))
        if remaining_ms > 0 and is_widget_alive(self):
            self._cancel_timer("_min_hide_timer")
            try:
                self._min_hide_timer = self.after(remaining_ms, self.hide)
            except Exception:
                self.hide()
            return
        self.hide()

    def _schedule_dots(self):
        self._cancel_timer("_anim_timer")
        if not self._visible or not is_widget_alive(self):
            return
        dots = "." * ((self._anim_step % 3) + 1)
        self._anim_step += 1
        try:
            self.lbl_title.configure(text=f"{self._base_title}{dots}")
            self._anim_timer = self.after(280, self._schedule_dots)
        except Exception:
            self._anim_timer = None

    def hide(self):
        self._cancel_timer("_delay_timer")
        self._cancel_timer("_min_hide_timer")
        self._cancel_timer("_anim_timer")
        self._visible = False
        if not is_widget_alive(self):
            self._applied_wait_cursor = False
            return
        if self._applied_wait_cursor:
            self._applied_wait_cursor = False
            try:
                self.winfo_toplevel().configure(cursor="")
            except Exception:
                pass
        try:
            self.progress.stop()
        except Exception:
            pass
        try:
            self.place_forget()
        except Exception:
            pass

    def destroy(self):
        self.hide()
        super().destroy()


class PageStateOverlay(tk.Frame):
    """
    Overlay state halaman terpusat sesuai ui-ux-rules Bagian 7:
    - show_loading(): state memuat dengan progress bar.
    - show_empty(): state kosong dengan ikon, pesan, dan tombol aksi lanjutan opsional.
    - show_error(): state gagal dengan warna semantik error dan tombol 'Coba lagi'.
    - show_offline(): state offline dengan warna semantik warning dan tombol 'Coba lagi'.
    - hide(): menyembunyikan overlay saat data tersedia.
    """

    def __init__(self, parent, bg=BG_SURFACE_CARD):
        super().__init__(parent, bg=bg)
        self._action_cb = None
        self._visible = False

        self.card = tk.Frame(
            self,
            bg=BG_SURFACE_CARD,
            highlightbackground=BORDER_DEFAULT,
            highlightcolor=BORDER_DEFAULT,
            highlightthickness=1,
            padx=SP_24,
            pady=SP_24,
        )
        self.card.place(relx=0.5, rely=0.45, anchor="center")

        self.lbl_icon = tk.Label(
            self.card,
            text="",
            font=FONT_ICON_MD,
            fg=COLOR_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_icon.pack(pady=(0, SP_8))

        self.lbl_title = tk.Label(
            self.card,
            text="",
            font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_title.pack(pady=(0, SP_4))

        self.lbl_subtitle = tk.Label(
            self.card,
            text="",
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_SURFACE_CARD,
            wraplength=scale_dpi(380),
            justify="center",
        )
        self.lbl_subtitle.pack(pady=(0, SP_16))

        self.progress = ttk.Progressbar(
            self.card,
            mode="indeterminate",
            length=scale_dpi(240),
        )

        from desktop.views.button_helper import UIButton
        self.btn_action = UIButton(
            self.card,
            text="Coba lagi",
            variant="primary",
            size="md",
            command=self._handle_action,
        )

    def _handle_action(self):
        if callable(self._action_cb):
            self._action_cb()

    def _render(self, *, icon: str, title: str, subtitle: str, fg_title: str,
                card_bg: str = BG_SURFACE_CARD, border_color: str = BORDER_DEFAULT,
                bordered: bool = True,
                show_progress: bool = False, action_text: str | None = None,
                on_action=None, action_variant: str = "primary"):
        if not is_widget_alive(self):
            return
        self._action_cb = on_action
        self.card.configure(
            bg=card_bg,
            highlightthickness=1 if bordered else 0,
            highlightbackground=border_color,
            highlightcolor=border_color,
            padx=SP_24 if bordered else SP_16,
            pady=SP_24 if bordered else SP_12,
        )
        icon_txt = sanitize_emoji(icon)
        self.lbl_icon.configure(text=icon_txt, fg=fg_title, bg=card_bg)
        if icon_txt:
            if not self.lbl_icon.winfo_manager():
                self.lbl_icon.pack(pady=(0, SP_8), before=self.lbl_title)
        else:
            self.lbl_icon.pack_forget()

        self.lbl_title.configure(text=title, fg=fg_title, bg=card_bg)
        self.lbl_title.pack_configure(pady=(0, SP_4 if subtitle else SP_12))

        self.lbl_subtitle.configure(text=subtitle, fg=TEXT_MUTED, bg=card_bg)
        if subtitle:
            if not self.lbl_subtitle.winfo_manager():
                self.lbl_subtitle.pack(pady=(0, SP_16))
        else:
            self.lbl_subtitle.pack_forget()

        try:
            self.progress.stop()
            self.progress.pack_forget()
        except Exception:
            pass
        try:
            self.btn_action.pack_forget()
        except Exception:
            pass

        if show_progress:
            self.progress.pack(fill="x", pady=(0, SP_8))
            try:
                self.progress.start(12)
            except Exception:
                pass

        if action_text and callable(on_action):
            if hasattr(self.btn_action, 'set_variant'):
                self.btn_action.set_variant(action_variant)
            self.btn_action.configure(text=action_text)
            self.btn_action.pack(pady=(0, SP_4))

        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.tkraise()
        self._visible = True

    def show_loading(self, title: str = "Memuat data...", subtitle: str = "Mohon tunggu sebentar."):
        self._render(
            icon="⏳",
            title=title,
            subtitle=subtitle,
            fg_title=COLOR_PRIMARY,
            show_progress=True,
        )

    def show_empty(
        self,
        title: str = "Belum ada data",
        subtitle: str = "Data yang Anda cari belum tersedia atau tidak cocok dengan filter.",
        action_text: str | None = None,
        on_action=None,
        bordered: bool = False,
    ):
        self._render(
            icon="📭",
            title=title,
            subtitle=subtitle,
            fg_title=TEXT_PRIMARY,
            bordered=bordered,
            action_text=action_text,
            on_action=on_action,
            action_variant="primary",
        )

    def show_error(
        self,
        title: str = "Gagal memuat data",
        subtitle: str = "Terjadi kendala saat mengambil data dari server.",
        on_retry=None,
        retry_text: str = "Coba lagi",
    ):
        self._render(
            icon="⚠",
            title=title,
            subtitle=subtitle,
            fg_title=TEXT_ERROR,
            card_bg=BG_ERROR,
            border_color=BORDER_ERROR,
            action_text=retry_text,
            on_action=on_retry,
            action_variant="danger",
        )

    def show_offline(
        self,
        title: str = "Koneksi terputus (Offline)",
        subtitle: str = "Server tidak dapat dijangkau. Periksa koneksi jaringan lalu coba lagi.",
        on_retry=None,
        retry_text: str = "Coba lagi",
    ):
        self._render(
            icon="📡",
            title=title,
            subtitle=subtitle,
            fg_title=TEXT_WARNING,
            card_bg=BG_WARNING,
            border_color=COLOR_WARNING,
            action_text=retry_text,
            on_action=on_retry,
            action_variant="warning",
        )

    def hide(self):
        self._visible = False
        if not is_widget_alive(self):
            return
        try:
            self.progress.stop()
        except Exception:
            pass
        try:
            self.place_forget()
        except Exception:
            pass

    def destroy(self):
        self.hide()
        super().destroy()
