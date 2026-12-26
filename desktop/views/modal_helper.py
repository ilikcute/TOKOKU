import tkinter as tk
from tkinter import ttk, messagebox
from typing import Union, Optional
from desktop.styles import FONT_MICRO

from desktop.styles import (
    BG_APP_CANVAS, BG_SURFACE_CARD, BG_MODAL_CANVAS, BG_MODAL_HEADER, BG_MODAL_CARD,
    BG_SIDEBAR_HOVER, TEXT_TEAL_LIGHT,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_ON_DARK,
    BORDER_DEFAULT, BORDER_CONTROL, BORDER_FOCUS,
    COLOR_PRIMARY, COLOR_GREEN, COLOR_RED, COLOR_BLUE, COLOR_YELLOW,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    set_window_icon, center_window, clamp_window_geometry, setup_treeview_zebra_striping, get_zebra_tag,
    scale_dpi
)
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline,
    create_btn_save, create_btn_cancel, create_bordered_button
)

class ModalCardFrame(tk.Frame):
    """Kartu kontainer modal polos (tanpa bingkai card secara default)."""

    def __init__(self, master, bg=BG_MODAL_CANVAS, border_color=BORDER_DEFAULT, border_width=0, **kwargs):
        super().__init__(
            master,
            bg=bg,
            relief="flat",
            bd=0,
            highlightthickness=border_width,
            highlightbackground=border_color,
            highlightcolor=border_color,
            **kwargs,
        )

    def cget(self, key):
        if key == "fg_color":
            return super().cget("bg")
        return super().cget(key)


class ScrollableCardFrame(tk.Frame):
    """
    Kontainer scroll modal terpadu (tk.Canvas + ttk.Scrollbar) dengan bingkai kotak tegas 1px.
    Instance ini adalah inner frame untuk widget anak, sedangkan `outer_frame` adalah bingkai luarnya.
    """

    def __init__(self, master, bg=BG_MODAL_CANVAS, border_color=BORDER_DEFAULT, border_width=0, **kwargs):
        self.outer_frame = tk.Frame(
            master,
            bg=bg,
            relief="flat",
            bd=0,
            highlightthickness=border_width,
            highlightbackground=border_color,
            highlightcolor=border_color,
        )
        self.canvas = tk.Canvas(self.outer_frame, bg=bg, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self.outer_frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        super().__init__(self.canvas, bg=bg, **kwargs)

        self._win_id = self.canvas.create_window((0, 0), window=self, anchor="nw")
        self._scrollbar_visible = False
        self._bound_wheel_ids = set()

        self.canvas.pack(side="left", fill="both", expand=True)
        self.bind("<Configure>", self._sync_scroll, add="+")
        self.canvas.bind("<Configure>", self._on_canvas_configure, add="+")
        self.canvas.bind("<MouseWheel>", self._on_mousewheel, add="+")
        self.bind("<MouseWheel>", self._on_mousewheel, add="+")
        self.bind("<Map>", lambda _e: self._sync_scroll(), add="+")

    def cget(self, key):
        if key == "fg_color":
            return super().cget("bg")
        return super().cget(key)

    def _sync_scroll(self, _event=None):
        try:
            ch = self.canvas.winfo_height()
            cw = self.canvas.winfo_width()
            req_h = self.winfo_reqheight()
            if ch > 1:
                need = req_h > (ch + 1)
                if need and not self._scrollbar_visible:
                    self.scrollbar.pack(side="right", fill="y")
                    self._scrollbar_visible = True
                elif not need and self._scrollbar_visible:
                    self.scrollbar.pack_forget()
                    self.canvas.yview_moveto(0.0)
                    self._scrollbar_visible = False
                self.canvas.configure(scrollregion=(0, 0, max(1, cw), max(ch, req_h)))
            else:
                bbox = self.canvas.bbox("all")
                if bbox:
                    self.canvas.configure(scrollregion=bbox)
            self.bind_mousewheel(self)
        except Exception:
            pass

    def _on_canvas_configure(self, event):
        try:
            self.canvas.itemconfig(self._win_id, width=event.width)
            self._sync_scroll()
        except Exception:
            pass

    def _on_mousewheel(self, event):
        try:
            if self._scrollbar_visible and getattr(event, "delta", 0):
                units = int(-1 * (event.delta / 120)) or (-1 if event.delta > 0 else 1)
                self.canvas.yview_scroll(units, "units")
        except Exception:
            pass

    def bind_mousewheel(self, widget):
        """Pasang binding MouseWheel lokal (tanpa bind_all global yang rawan bocor saat modal ditutup)."""
        try:
            wid = str(widget)
            if wid not in self._bound_wheel_ids:
                widget.bind("<MouseWheel>", self._on_mousewheel, add="+")
                self._bound_wheel_ids.add(wid)
            for child in widget.winfo_children():
                if not isinstance(child, (ttk.Treeview, tk.Text, tk.Listbox)):
                    self.bind_mousewheel(child)
        except Exception:
            pass


_SELF_SCROLL_WIDGETS = (ttk.Treeview, tk.Text, tk.Listbox, ttk.Combobox)


def bind_local_mousewheel(container, canvas, *, shift_x: bool = False):
    """
    Pasang binding <MouseWheel> lokal hanya pada `canvas`, `container`, dan child non-scrollable-nya.
    Tidak pernah memanggil bind_all/unbind_all global sehingga tidak saling menimpa antar-view/dialog
    dan aman saat widget di-destroy. Otomatis merambat ke child dinamis via <Configure>/<Map>.
    """
    if canvas is None or container is None:
        return

    bound_ids = getattr(canvas, "_local_wheel_ids", None)
    if bound_ids is None:
        bound_ids = set()
        canvas._local_wheel_ids = bound_ids

    handler = getattr(canvas, "_local_wheel_handler", None)
    if handler is None:
        def _on_wheel(event):
            try:
                if not canvas.winfo_exists():
                    return
                if getattr(event, "delta", 0):
                    units = int(-1 * (event.delta / 120)) or (-1 if event.delta > 0 else 1)
                elif getattr(event, "num", None) in (4, 5):
                    units = -1 if event.num == 4 else 1
                else:
                    return
                if shift_x and (getattr(event, "state", 0) & 0x1):
                    canvas.xview_scroll(units, "units")
                else:
                    canvas.yview_scroll(units, "units")
            except Exception:
                pass

        handler = _on_wheel
        canvas._local_wheel_handler = handler

    def _attach(widget):
        try:
            wid = str(widget)
            if wid not in bound_ids:
                widget.bind("<MouseWheel>", handler, add="+")
                widget.bind("<Destroy>", lambda _e, w=wid: bound_ids.discard(w), add="+")
                bound_ids.add(wid)
            for child in widget.winfo_children():
                if not isinstance(child, _SELF_SCROLL_WIDGETS):
                    _attach(child)
        except Exception:
            pass

    _attach(canvas)
    _attach(container)

    if not getattr(container, "_local_wheel_hooked", False):
        container._local_wheel_hooked = True
        container.bind("<Configure>", lambda _e: _attach(container), add="+")
        container.bind("<Map>", lambda _e: _attach(container), add="+")


class StandardModal(tk.Toplevel):
    """
    PHASE UI-1: Komponen Modal Standar Terpadu TOKOKU POS & Inventory.
    Menyelaraskan seluruh dialog pop-up ke standar Design System:
    - Latar belakang seragam Slate-100 (#f1f5f9)
    - Kartu form putih murni (#ffffff) dengan border halus Slate-300 (#cbd5e1)
    - Header brand Deep Emerald Teal (#0f766e) dengan kontras teks tinggi
    - Bottom action bar dengan tombol berseragam dan shortcut [Esc]
    - Otomatis terpusat di layar via center_window() dan berikon keranjang belanja
    """
    def __init__(
        self,
        parent,
        title="Dialog Sistem",
        width=600,
        height=500,
        icon_symbol="",
        subtitle=None,
        resizable=True,
        scrollable=True,
        min_width=None,
        min_height=None,
        on_close=None,
        show_header: bool = False,
        **kwargs
    ):
        super().__init__(parent, **kwargs)
        # Terapkan High-DPI scaling + proteksi dimensi layar (aman di 1024x768 / 1366x768)
        width, height = clamp_window_geometry(self, width, height, apply_scale=True)

        self.parent = parent
        self.modal_width = width
        self.modal_height = height
        self.on_close_callback = on_close

        # Konfigurasi Window
        self.title(title)
        self.geometry(f"{width}x{height}")
        calc_min_w = scale_dpi(min_width) if min_width is not None else min(width, scale_dpi(460))
        calc_min_h = scale_dpi(min_height) if min_height is not None else min(height, scale_dpi(340))
        self.minsize(min(width, calc_min_w), min(height, calc_min_h))
        self.resizable(resizable, resizable)
        self.configure(bg=BG_MODAL_CANVAS)

        self._prev_grab = None
        self._prev_focus = None
        try:
            self._prev_grab = self.grab_current()
            self._prev_focus = self.focus_get()
        except Exception:
            pass
        self.transient(parent)
        try:
            self.grab_set()
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.close_modal)

        set_window_icon(self)

        # 1. HEADER BRAND (DEEP TEAL) — dapat disembunyikan via show_header=False tanpa mengubah modal lain
        if show_header:
            header_pady = (scale_dpi(8), scale_dpi(8)) if subtitle else (scale_dpi(10), scale_dpi(10))
            self.header_frame = tk.Frame(self, bg=BG_MODAL_HEADER, padx=scale_dpi(16), pady=header_pady[0])
            self.header_frame.pack(fill="x", side="top")

            if icon_symbol:
                self.lbl_badge = tk.Label(
                    self.header_frame, text=icon_symbol, font=("Segoe UI Emoji", 14),
                    bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, padx=scale_dpi(8), pady=scale_dpi(4), relief="flat"
                )
                self.lbl_badge.pack(side="left", padx=(0, scale_dpi(12)))

            title_box = tk.Frame(self.header_frame, bg=BG_MODAL_HEADER)
            title_box.pack(side="left", fill="both", expand=True)

            self.lbl_modal_title = tk.Label(
                title_box, text=title, font=FONT_BOLD,
                fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER, anchor="w"
            )
            self.lbl_modal_title.pack(anchor="w")

            if subtitle:
                self.lbl_modal_subtitle = tk.Label(
                    title_box, text=subtitle, font=FONT_MICRO,
                    fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER, anchor="w",
                    wraplength=max(scale_dpi(400), width - scale_dpi(130)), justify="left"
                )
                self.lbl_modal_subtitle.pack(anchor="w", pady=(0, 0))
        else:
            self.header_frame = None

        # 2. BOTTOM ACTION BAR (PINNED TO BOTTOM FIRST — tombol footer standar sm ~32px agar hemat ruang 1366x768)
        self.bottom_bar = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=scale_dpi(16), pady=scale_dpi(8))
        self.bottom_bar.pack(fill="x", side="bottom")

        # Tombol Batal / Tutup Standar bertepi #6B7280 (diurutkan ke kiri tombol utama oleh _sync_footer_order)
        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar, text="Batal [Esc]", command=self.close_modal,
            variant="secondary", size="sm"
        )
        self._cancel_wrap.pack(side="right", padx=(scale_dpi(0), scale_dpi(0)))
        self.bottom_bar.bind("<Configure>", lambda _e: self._sync_footer_order(), add="+")
        self.bottom_bar.bind("<Map>", lambda _e: self._sync_footer_order(), add="+")

        # 3. MAIN CARD CONTAINER (tanpa bingkai card, menyatu dengan kanvas modal #F9FAFB)
        card_top_pad = scale_dpi(8) if show_header else scale_dpi(16)
        if scrollable:
            self.card_container = ScrollableCardFrame(
                self, bg=BG_MODAL_CANVAS, border_color=BORDER_DEFAULT, border_width=0
            )
            self.card_container.outer_frame.pack(
                fill="both", expand=True, padx=scale_dpi(16), pady=(card_top_pad, scale_dpi(8))
            )
        else:
            self.card_container = ModalCardFrame(
                self, bg=BG_MODAL_CANVAS, border_color=BORDER_DEFAULT, border_width=0
            )
            self.card_container.pack(
                fill="both", expand=True, padx=scale_dpi(16), pady=(card_top_pad, scale_dpi(8))
            )
        self.card = self.card_container

        # Keyboard Shortcut: Escape untuk menutup modal
        self.bind("<Escape>", lambda e: self.close_modal())

        # Posisikan di tengah parent, lalu perbaiki Tab order (form sebelum tombol bawah) & fokus keyboard
        center_window(self, width, height, parent)
        self.after_idle(self._finalize_modal_a11y)

    def _sync_footer_order(self):
        """Pastikan tombol Batal/Tutup selalu berada di kiri tombol aksi utama (urutan: Batal lalu Aksi Utama)."""
        try:
            if not self.winfo_exists() or not self.bottom_bar.winfo_exists():
                return
            cancel_w = getattr(self, "_cancel_wrap", None)
            if cancel_w is None or not cancel_w.winfo_exists() or cancel_w.master is not self.bottom_bar:
                cancel_w = self.btn_cancel if (
                    getattr(self, "btn_cancel", None) is not None
                    and self.btn_cancel.winfo_exists()
                    and self.btn_cancel.master is self.bottom_bar
                ) else None
            if cancel_w is None or cancel_w.winfo_manager() != "pack":
                return
            if cancel_w.pack_info().get("side") != "right":
                return
            right_slaves = [
                w for w in self.bottom_bar.pack_slaves()
                if w.winfo_manager() == "pack" and w.pack_info().get("side") == "right"
            ]
            if len(right_slaves) > 1 and right_slaves[-1] is not cancel_w:
                cancel_w.pack_configure(side="right", after=right_slaves[-1], padx=(0, scale_dpi(8)))
        except Exception:
            pass

    def _finalize_modal_a11y(self):
        try:
            if not self.winfo_exists():
                return
            if isinstance(self.card_container, ScrollableCardFrame):
                self.card_container._sync_scroll()
            self._sync_footer_order()
            self.bottom_bar.lift()
            cur = self.focus_get()
            if cur is None or cur.winfo_toplevel() is not self:
                self.focus_set()
        except Exception:
            pass

    def close_modal(self):
        """Menutup modal dialog, memulihkan grab/fokus parent bila nested, dan memanggil callback penutupan."""
        prev_grab = getattr(self, "_prev_grab", None)
        prev_focus = getattr(self, "_prev_focus", None)
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            if self.winfo_exists():
                self.destroy()
        except Exception:
            pass
        if prev_grab is not None and prev_grab is not self:
            try:
                if prev_grab.winfo_exists():
                    prev_grab.grab_set()
            except Exception:
                pass
        if prev_focus is not None and prev_focus is not self:
            try:
                if prev_focus.winfo_exists():
                    prev_focus.focus_set()
            except Exception:
                pass
        if self.on_close_callback:
            try:
                self.on_close_callback()
            except Exception:
                pass

    def apply_zebra_striping(self, tree: ttk.Treeview):
        """Memasang tag pewarnaan baris selang-seling (zebra striping) pada treeview di dalam modal."""
        setup_treeview_zebra_striping(tree)

    @property
    def window(self):
        """Alias untuk mengembalikan instance toplevel window modal (kompatibilitas backward)."""
        return self


def attach_toplevel_close_restore(
    window: tk.Toplevel,
    parent=None,
    *,
    grab: bool = True,
    can_close=None,
    on_close=None,
):
    """Pasang WM_DELETE_WINDOW, <Escape>, transient/grab aman, dan pemulihan grab/fokus sebelumnya."""
    prev_grab = None
    prev_focus = None
    try:
        prev_grab = window.grab_current()
        prev_focus = window.focus_get()
    except Exception:
        pass
    window._prev_grab = prev_grab
    window._prev_focus = prev_focus

    # `wm transient` hanya menerima toplevel: parent berupa frame/objek/destroyed
    # harus dinaikkan ke root window-nya, jika tidak Tk melempar TclError.
    if parent is not None:
        try:
            top = parent.winfo_toplevel()
            if isinstance(top, (tk.Tk, tk.Toplevel)) and top is not window:
                window.transient(top)
        except Exception:
            pass
    if grab:
        try:
            window.grab_set()
        except Exception:
            pass

    def _close(_event=None):
        if can_close is not None and not can_close():
            return
        try:
            window.grab_release()
        except Exception:
            pass
        try:
            if window.winfo_exists():
                window.destroy()
        except Exception:
            pass
        if prev_grab is not None and prev_grab is not window:
            try:
                if prev_grab.winfo_exists():
                    prev_grab.grab_set()
            except Exception:
                pass
        if prev_focus is not None and prev_focus is not window:
            try:
                if prev_focus.winfo_exists():
                    prev_focus.focus_set()
            except Exception:
                pass
        if on_close is not None:
            try:
                on_close()
            except Exception:
                pass

    window.protocol("WM_DELETE_WINDOW", _close)
    window.bind("<Escape>", _close)
    return _close


def setup_modal_window(
    window: tk.Toplevel,
    parent=None,
    width: int = 600,
    height: int = 500,
    title: Optional[str] = None,
    on_close=None,
    resizable: bool = True
) -> None:
    """
    Standardize any Toplevel modal dialog with TOKOKU window icons, DPI scaling,
    centering, transient grab, and Escape shortcut.
    """
    width = scale_dpi(width)
    height = scale_dpi(height)
    try:
        sw = window.winfo_screenwidth()
        sh = window.winfo_screenheight()
        max_safe_w = max(scale_dpi(480), sw - scale_dpi(40))
        max_safe_h = max(scale_dpi(360), sh - scale_dpi(85))
        width = min(width, max_safe_w)
        height = min(height, max_safe_h)
    except Exception:
        pass

    if title:
        window.title(title)
    window.geometry(f"{width}x{height}")
    window.resizable(resizable, resizable)
    window.configure(bg=BG_MODAL_CANVAS)
    if parent is not None:
        try:
            parent = parent.winfo_toplevel()
        except Exception:
            parent = None
        if not isinstance(parent, (tk.Tk, tk.Toplevel)):
            parent = None
    attach_toplevel_close_restore(window, parent, grab=True, on_close=on_close)
    set_window_icon(window)
    center_window(window, width, height, parent)
    try:
        window.after_idle(lambda: window.focus_set() if window.winfo_exists() and (window.focus_get() is None or window.focus_get().winfo_toplevel() is not window) else None)
    except Exception:
        pass



# =============================================================================
# STANDAR PESAN & ERROR USER-FRIENDLY (RAMAH KASIR & PENGGUNA)
# =============================================================================
def map_user_friendly_error(exc: Union[Exception, str]) -> str:
    """
    Memetakan exception teknis backend, jaringan, atau database
    menjadi kalimat yang mudah dipahami oleh kasir dan operator toko.
    """
    raw = str(exc or "").strip()
    raw_lower = raw.lower()

    if (
        "connection refused" in raw_lower
        or "target machine actively refused" in raw_lower
        or "failed to establish a new connection" in raw_lower
        or "winerror 10061" in raw_lower
    ):
        return "Gagal terhubung ke Server Toko. Pastikan server lokal TOKOKU sedang aktif dan berjalan."
    if "timed out" in raw_lower or "timeout" in raw_lower:
        return "Koneksi ke server terputus karena batas waktu (timeout). Silakan periksa jaringan dan coba lagi."
    if "401" in raw_lower or "unauthorized" in raw_lower:
        return "Sesi login Anda telah berakhir atau tidak sah. Silakan login ulang."
    if "403" in raw_lower or "forbidden" in raw_lower or "akses ditolak" in raw_lower:
        return "Akses ditolak: Akun Anda tidak memiliki hak izin untuk melakukan aksi ini."
    if "1062" in raw_lower or "duplicate" in raw_lower or "already exists" in raw_lower or "unique constraint" in raw_lower:
        return "Data sudah terdaftar sebelumnya (duplikasi kode, barcode, atau nomor dokumen). Harap periksa kembali."
    if "foreign key" in raw_lower or ("integrityerror" in raw_lower and "foreign" in raw_lower):
        return "Gagal memproses data: Data ini masih terkait dengan catatan transaksi lain di sistem."
    if "cannot be null" in raw_lower or "not null" in raw_lower:
        return "Ada kolom isian wajib yang masih kosong. Harap lengkapi semua data sebelum menyimpan."

    # Bersihkan prefix traceback Python agar tidak membingungkan kasir
    for pfx in ("exception:", "runtimeerror:", "valueerror:", "httpexception:", "error:"):
        if raw_lower.startswith(pfx):
            raw = raw[len(pfx):].strip()
            break

    return raw or "Terjadi kendala pada sistem. Silakan coba kembali atau hubungi supervisor."


def show_error(title: str, exc: Union[Exception, str], parent=None):
    """Tampilkan dialog error seragam dengan pesan ramah kasir."""
    msg = map_user_friendly_error(exc)
    messagebox.showerror(title, msg, parent=parent)


