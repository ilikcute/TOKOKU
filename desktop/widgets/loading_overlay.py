"""
Komponen Loading Overlay & Progress Strip ringan untuk transisi menu/halaman TOKOKU.
Mematuhi 100% token warna, font, dan spasi Design System (desktop/styles.py & spacing.py).
"""

import tkinter as tk
from tkinter import ttk

from desktop.styles import (
    BG_MAIN_CANVAS,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    FONT_NAME,
    TEXT_MUTED,
    is_widget_alive,
    scale_dpi,
)
from desktop.spacing import SP_4, SP_8, SP_12, SP_16, SP_24


class LoadingOverlay(tk.Frame):
    """
    Overlay pemuatan instan berbasis tk.Frame murni (<2ms) dengan animasi indeterminate Progressbar.
    Dipakai ulang (reusable) pada view_stack MainWindow maupun jendela standalone report
    agar pengguna langsung melihat respons sistem saat menu dibuka.
    """

    def __init__(self, parent, bg=BG_MAIN_CANVAS):
        super().__init__(parent, bg=bg)
        self._visible = False
        self._anim_timer = None
        self._anim_step = 0
        self._base_title = "Memuat halaman"

        card = tk.Frame(
            self,
            bg=BG_SURFACE_CARD,
            highlightbackground=BORDER_DEFAULT,
            highlightcolor=BORDER_DEFAULT,
            highlightthickness=1,
            padx=SP_24,
            pady=SP_16,
        )
        card.place(relx=0.5, rely=0.45, anchor="center")

        self.lbl_title = tk.Label(
            card,
            text="Memuat halaman...",
            font=(FONT_NAME, 11, "bold"),
            fg=COLOR_PRIMARY,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_title.pack(pady=(0, SP_4))

        self.lbl_subtitle = tk.Label(
            card,
            text="Menyiapkan tampilan & data, mohon tunggu sebentar...",
            font=(FONT_NAME, 9),
            fg=TEXT_MUTED,
            bg=BG_SURFACE_CARD,
        )
        self.lbl_subtitle.pack(pady=(0, SP_12))

        self.progress = ttk.Progressbar(
            card,
            mode="indeterminate",
            length=scale_dpi(260),
        )
        self.progress.pack(fill="x", pady=(0, SP_4))

    def show(self, title: str = "Memuat halaman", subtitle: str = "Menyiapkan tampilan & data, mohon tunggu sebentar..."):
        if not is_widget_alive(self):
            return
        self._base_title = title.rstrip(".")
        self._anim_step = 0
        self.lbl_title.configure(text=f"{self._base_title}...")
        self.lbl_subtitle.configure(text=subtitle)
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.tkraise()
        if not self._visible:
            self._visible = True
            try:
                self.progress.start(12)
            except Exception:
                pass
        self._schedule_dots()

    def _schedule_dots(self):
        if self._anim_timer:
            try:
                self.after_cancel(self._anim_timer)
            except Exception:
                pass
            self._anim_timer = None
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
        self._visible = False
        if self._anim_timer:
            try:
                self.after_cancel(self._anim_timer)
            except Exception:
                pass
            self._anim_timer = None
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
