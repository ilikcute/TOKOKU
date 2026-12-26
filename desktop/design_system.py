"""
desktop/design_system.py — Design System Terpusat TOKOKU POS & Inventory
========================================================================

Satu sumber kebenaran (single source of truth) untuk konsistensi antarmuka
seluruh form, modal, dan view aplikasi TOKOKU POS.

Modul ini menjawab tiga masalah utama:
  1. Text terpotong  -> helper label dengan auto-wraplength (auto_wrap_label).
  2. Pagination beda -> pagination_helper kini memakai UIButton + spacing scale
                        (lihat desktop/views/pagination_helper.py).
  3. Spasi beda-beda -> Spacing Scale wajib dipakai, bukan nilai padx/pady acak.

----------------------------------------------------------------------------
RUMUSAN BAKU (STANDARD RULES)
----------------------------------------------------------------------------
A. GRID SPASI (Spacing Scale, basis 8px + nilai pragmatis 2/4/6/10)
   SP_2 / SP_4 / SP_6 / SP_8 / SP_12 / SP_16 / SP_24 / SP_32
   - Pad halaman standar : (16, 12)   -> PAGE_PADDING
   - Padding dalam card  : (12, 10)   -> CARD_PADDING
   - Antar toolbar & tree: (0, 8)     -> SECTION_GAP_Y
   - Antar tombol berdekatan dalam 1 baris: padx=0 (dense) / padx=4 (normal)

B. HIERARKI FONT (Typography Scale)
   - Judul halaman  : (FONT_NAME, 16, bold)  -> FONT_PAGE_TITLE
   - Judul seksi    : (FONT_NAME, 13, bold)  -> FONT_SECTION
   - Sub judul      : (FONT_NAME, 11, bold)  -> FONT_SUB_SECTION
   - Label field    : (FONT_NAME,  9, bold)  -> FONT_LABEL
   - Body / nilai   : (FONT_NAME, 10)        -> FONT_BODY
   - Caption / meta : (FONT_NAME,  9)        -> FONT_CAPTION
   - Micro (paginasi/helper): (FONT_NAME, 8) -> FONT_MICRO
   Gunakan ds_label(kind=...) — JANGAN membuat tk.Label dengan font hardcode.

C. JARAK STRUKTUR FORM
   - Header modal (teal) -> subtitle  : pady (6,6) / subtitle pady (1,0)
   - Subtitle -> konten card         : pady (10,6)
   - Judul toolbar -> baris aksi      : pady (0,6)
   - Baris form kolom label->input    : row pady=8, ipady input=4
   - Label field width min            : 160px (FORM_LABEL_WIDTH)

D. WARNA SEMANTIK
   Segala warna HARUS berasal dari design token styles.py yang diekspor ulang
   oleh modul ini (TEXT_PRIMARY, BG_MODAL_CARD, BORDER_DEFAULT, dst).
"""

import inspect
import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

from desktop.styles import (
    FONT_NAME, FONT_HERO, FONT_TITLE, FONT_SECTION as _STYLES_FONT_SECTION, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    FONT_LABEL as _STYLES_FONT_LABEL, FONT_MICRO as _STYLES_FONT_MICRO,
    RADIUS_SM, RADIUS_MD, RADIUS_LG, ICON_BOX_SIZE, ICON_GLYPH_SM, ICON_GLYPH_MD,
    BG_MAIN, BG_SURFACE_CARD, BG_MODAL_CARD, BG_INPUT_FIELD, BG_INPUT_DISABLED, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT, BORDER_CONTROL, BORDER_FOCUS,
    INPUT_HEIGHT_MD, FONT_SIZE_BODY, font_px, scale_dpi,
    attach_focus_lifecycle,
)

from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_24, SP_32, SP_40, SP_48,
    PAGE_PADDING, CARD_PADDING, SECTION_GAP_Y, TREE_VIEW_PADDING,
    FORM_ROW_PADY, FORM_LABEL_WIDTH, PARAGRAPH_GAP, HEADING_PADY,
    pad, nested_radius, pill_radius,
)


# -----------------------------------------------------------------------------
# B. TYPOGRAPHY SCALE (Hybrid Golden Ratio 1.618)
# -----------------------------------------------------------------------------
FONT_PAGE_TITLE = FONT_TITLE
FONT_SECTION = _STYLES_FONT_SECTION
FONT_SUB_SECTION = FONT_SUBTITLE
FONT_LABEL = _STYLES_FONT_LABEL
FONT_BODY = FONT_REGULAR
FONT_CAPTION = FONT_SMALL
FONT_MICRO = _STYLES_FONT_MICRO
FONT_EMPHASIS = FONT_BOLD


def configure_12col_grid(frame, minsize: int = 0):
    """Mengonfigurasi grid desktop standar 12 kolom seragam pada container Tkinter."""
    for col in range(12):
        frame.grid_columnconfigure(col, weight=1, uniform="ds_col12", minsize=minsize)


def auto_wrap_label(label, margin=8, min_width=120):
    """
    Mengikat event <Configure> pada container sehingga label tidak pernah
    terpotong: wraplength mengikuti lebar container secara dinamis.
    Solusi permanen untuk masalah teks terpotong di dalam form / card.
    """
    try:
        container = label.master or label

        def _reflow(event=None):
            try:
                if not label.winfo_exists():
                    return
                cw = container.winfo_width()
                if cw and cw > min_width:
                    try:
                        pad = int(container.cget("padx")) or 0
                    except Exception:
                        pad = 0
                    try:
                        hl = int(container.cget("highlightthickness")) or 0
                    except Exception:
                        hl = 0
                    try:
                        bd = int(container.cget("bd")) or 0
                    except Exception:
                        bd = 0
                    avail = max(min_width, cw - 2 * (pad + hl + bd))
                    label.configure(wraplength=max(min_width, avail - margin))
            except Exception:
                return

        container.bind("<Configure>", _reflow, add="+")
        _reflow()
        try:
            label.after(60, _reflow)
            label.after(200, _reflow)
        except Exception:
            pass
    except Exception:
        pass


def resolve_widget_bg(widget, default=BG_SURFACE_CARD):
    """
    Mendeteksi warna background parent secara aman untuk widget native Tkinter:
    - Mendukung tk.Widget (cget 'bg' / 'background')
    - Mendukung customtkinter (cget 'fg_color' / '_fg_color')
    - Mendukung traversal hierarki parent bila transparan
    - Menjamin tidak melempar Exception (ValueError / TclError)
    """
    curr = widget
    while curr is not None:
        for attr in ("bg", "background"):
            try:
                val = curr.cget(attr)
                if val and val != "transparent":
                    return val
            except Exception:
                pass
        for attr in ("fg_color", "_fg_color"):
            try:
                val = curr.cget(attr) if hasattr(curr, "cget") else getattr(curr, attr, None)
                if val and val != "transparent":
                    return val[0] if isinstance(val, (tuple, list)) else val
            except Exception:
                pass
            try:
                val = getattr(curr, attr, None)
                if val and val != "transparent":
                    return val[0] if isinstance(val, (tuple, list)) else val
            except Exception:
                pass
        curr = getattr(curr, "master", None)
    return default


# -----------------------------------------------------------------------------
# C. LAYOUT BUILDERS
# -----------------------------------------------------------------------------
def build_page_container(root_frame, padding=PAGE_PADDING, bg=BG_MAIN):
    # shortcut: tidak dipakai di view lama (semua pakai tk.Frame manual); pakai di view baru atau saat refactor view lama
    """Wrapper luar view dengan padding halaman standar."""
    container = tk.Frame(root_frame, bg=bg, padx=padding[0], pady=padding[1])
    container.pack(fill="both", expand=True)
    return container


class FlatCardFrame(tk.Frame):
    """
    Kartu permukaan datar berbasis tk.Frame murni (border 1px solid, kompatibel API CTkFrame).
    Menghindari overhead rendering CustomTkinter circle_shapes (~28x lebih cepat saat membangun view).
    """

    def __init__(
        self,
        parent,
        fg_color=BG_SURFACE_CARD,
        corner_radius=RADIUS_LG,
        border_width=1,
        border_color=BORDER_DEFAULT,
        **kwargs,
    ):
        bg = fg_color if fg_color and fg_color != "transparent" else resolve_widget_bg(parent, BG_SURFACE_CARD)
        bw = max(0, int(border_width or 0))
        kwargs.setdefault("bg", bg)
        kwargs.setdefault("relief", "flat")
        kwargs.setdefault("bd", 0)
        kwargs.setdefault("highlightthickness", bw)
        if bw > 0 and border_color:
            kwargs.setdefault("highlightbackground", border_color)
            kwargs.setdefault("highlightcolor", border_color)
        self._corner_radius = int(corner_radius or 0)
        super().__init__(parent, **kwargs)

    def configure(self, cnf=None, **kw):
        if "fg_color" in kw:
            fg = kw.pop("fg_color")
            if fg and fg != "transparent":
                kw["bg"] = fg
        if "border_color" in kw:
            bc = kw.pop("border_color")
            if bc:
                kw["highlightbackground"] = bc
                kw["highlightcolor"] = bc
        if "border_width" in kw:
            kw["highlightthickness"] = max(0, int(kw.pop("border_width") or 0))
        kw.pop("corner_radius", None)
        return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        if key == "fg_color":
            return super().cget("bg")
        if key == "border_color":
            return super().cget("highlightbackground")
        if key == "border_width":
            return super().cget("highlightthickness")
        return super().cget(key)


def build_card(parent, *, expand=False, pady=SECTION_GAP_Y, fg_color=BG_SURFACE_CARD,
               corner_radius=RADIUS_LG, border_width=1, border_color=BORDER_DEFAULT):
    """Kartu putih standar ringan (FlatCardFrame) untuk toolbar / tabel / info."""
    card = FlatCardFrame(parent, fg_color=fg_color, corner_radius=corner_radius,
                         border_width=border_width, border_color=border_color)
    if expand:
        card.pack(fill="both", expand=True, pady=pady)
    else:
        card.pack(fill="x", pady=pady)
    return card


def build_toolbar(parent, padding=CARD_PADDING, pady=SECTION_GAP_Y):
    # shortcut: tidak dipakai di view lama; pakai di view baru untuk konsistensi card toolbar
    """
    Kartu toolbar seragam untuk view ber-tabel.
    Mengembalikan (card, inner) — pakai inner untuk baris judul / aksi / filter.
    """
    card = build_card(parent, pady=pady)
    inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=padding[0], pady=padding[1])
    inner.pack(fill="both", expand=True)
    return card, inner


def build_tree_card(parent, *, expand=True, pady=(0, SP_8)):
    # shortcut: tidak dipakai di view lama; pakai di view baru untuk pola card+treeview seragam
    """Kartu tabel + box pohon ber-padding standar. Kembalikan (card, tree_box).
    Catatan: Jika menambahkan widget bawah (misal paginator) ke card, pack dengan `side='bottom', before=tree_box`.
    """
    card = build_card(parent, expand=expand, pady=pady)
    tree_box = tk.Frame(card, bg=BG_SURFACE_CARD)
    tree_box.pack(fill="both", expand=True, padx=TREE_VIEW_PADDING[0], pady=TREE_VIEW_PADDING[1])
    return card, tree_box


# -----------------------------------------------------------------------------
# STANDAR FORM FILTER & PENCARIAN (Search & Filter Row Standards)
# -----------------------------------------------------------------------------
HEIGHT_FILTER_CONTROL = 32
CORNER_RADIUS_FILTER = RADIUS_MD
FONT_FILTER_LABEL = font_px(FONT_SIZE_BODY, "bold")
FONT_FILTER_INPUT = font_px(FONT_SIZE_BODY)

def ds_filter_label(parent, text="Cari:", fg=TEXT_SECONDARY, bg=None, **kwargs):
    """Label penjelas filter atau pencarian dengan hierarki font seragam."""
    actual_bg = bg if bg is not None else resolve_widget_bg(parent)
    return tk.Label(parent, text=text, font=FONT_FILTER_LABEL, fg=fg, bg=actual_bg, **kwargs)

class DSFilterEntry(ttk.Entry):
    """
    Field Input Pencarian & Filter Standar TOKOKU:
    - Selaras 100% dengan ttk.Combobox (border kotak solid 1px, font, dan tinggi rendered)
    - Mendukung placeholder text otomatis warna abu-abu (TEXT_PLACEHOLDER)
    - Auto-normalisasi lebar (menerima piksel > 40 maupun karakter <= 40)
    """
    def __init__(self, master, placeholder="", width=20, font=None, **kwargs):
        char_width = max(10, int(round(width / 8.5))) if width > 40 else width
        actual_font = font if font is not None else FONT_FILTER_INPUT
        # Filter out CTkEntry/custom kwargs if passed by callers
        for k in ("corner_radius", "border_width", "border_color", "fg_color", "text_color",
                  "placeholder_text_color", "placeholder_text", "height"):
            kwargs.pop(k, None)
        self._mask_char = kwargs.get("show", "")
        has_tvar = bool(kwargs.get("textvariable"))
        super().__init__(master, width=char_width, font=actual_font, **kwargs)
        self.placeholder = "" if has_tvar else placeholder
        self._has_placeholder = False
        if self.placeholder:
            self._show_placeholder()
            self.bind("<FocusIn>", self._on_focus_in, add="+")
            self.bind("<FocusOut>", self._on_focus_out, add="+")

    def _show_placeholder(self):
        if not super().get():
            self._has_placeholder = True
            if self._mask_char:
                super().configure(show="")
            super().insert(0, self.placeholder)
            self.configure(foreground=TEXT_PLACEHOLDER)

    def _on_focus_in(self, event=None):
        if self._has_placeholder:
            super().delete(0, "end")
            if self._mask_char:
                super().configure(show=self._mask_char)
            self.configure(foreground=TEXT_PRIMARY)
            self._has_placeholder = False

    def _on_focus_out(self, event=None):
        if not super().get().strip():
            self._show_placeholder()

    def get(self):
        if self._has_placeholder:
            return ""
        return super().get()

    def delete(self, first, last=None):
        res = super().delete(first, last)
        self._has_placeholder = False
        if self._mask_char:
            super().configure(show=self._mask_char)
        self.configure(foreground=TEXT_PRIMARY)
        if self.placeholder and self.focus_get() != self:
            self._show_placeholder()
        return res

    def insert(self, index, string):
        if self._has_placeholder:
            super().delete(0, "end")
            self._has_placeholder = False
            if self._mask_char:
                super().configure(show=self._mask_char)
            self.configure(foreground=TEXT_PRIMARY)
        return super().insert(index, string)

    def set_placeholder(self, new_placeholder: str):
        """Update teks placeholder secara dinamis."""
        new_val = str(new_placeholder or "")
        was_showing = self._has_placeholder
        if was_showing:
            super().delete(0, "end")
            self._has_placeholder = False
        self.placeholder = new_val
        if was_showing or (not super().get().strip() and self.focus_get() != self):
            if self.placeholder:
                self._show_placeholder()

    def configure(self, cnf=None, **kwargs):
        """Dukung placeholder & opsi kompatibilitas CTkEntry tanpa crash Tcl unknown option."""
        for k in ("corner_radius", "border_width", "border_color", "fg_color", "text_color",
                  "placeholder_text_color", "height"):
            kwargs.pop(k, None)
        ph = kwargs.pop("placeholder_text", None)
        if ph is None:
            ph = kwargs.pop("placeholder", None)
        if ph is not None:
            self.set_placeholder(ph)

        if cnf is not None:
            if isinstance(cnf, dict):
                cnf = dict(cnf)
                for k in ("corner_radius", "border_width", "border_color", "fg_color", "text_color",
                          "placeholder_text_color", "height"):
                    cnf.pop(k, None)
                ph2 = cnf.pop("placeholder_text", None)
                if ph2 is None:
                    ph2 = cnf.pop("placeholder", None)
                if ph2 is not None:
                    self.set_placeholder(ph2)
            if cnf or kwargs:
                return super().configure(cnf, **kwargs)
            return None

        if kwargs:
            return super().configure(**kwargs)
        if ph is not None:
            return None
        return super().configure()

    config = configure

    def cget(self, key):
        if key in ("placeholder", "placeholder_text"):
            return self.placeholder
        if key == "fg_color":
            st = str(super().cget("state"))
            if st == "disabled":
                return BG_INPUT_DISABLED
            if st == "readonly":
                return BG_INPUT_MUTED
            return BG_INPUT_FIELD
        if key == "text_color":
            return TEXT_PLACEHOLDER if self._has_placeholder else TEXT_PRIMARY
        if key == "border_color":
            return BORDER_CONTROL
        val = super().cget(key)
        if key == "state":
            return str(val)
        return val


def ds_search_entry(
    parent,
    placeholder="Filter...",
    placeholder_text=None,
    width=20,
    height=HEIGHT_FILTER_CONTROL,
    corner_radius=CORNER_RADIUS_FILTER,
    on_change=None,
    command=None,
    font=None,
    **kwargs
):
    """
    Entry Pencarian Standar TOKOKU:
    - Bentuk persegi/kotak kaku selaras 100% dengan ttk.Combobox (tanpa lengkungan bubble)
    - Tinggi rendered, padding vertikal, dan border 1px solid identik dengan dropdown & tombol
    - Mendukung teks placeholder otomatis dan auto-bind event search
    """
    actual_placeholder = placeholder_text if placeholder_text is not None else placeholder
    callback = on_change or command
    ent = DSFilterEntry(
        parent,
        placeholder=actual_placeholder,
        width=width,
        font=font,
        **kwargs
    )
    if callback:
        _takes_event = len(inspect.signature(callback).parameters) > 0
        def _handler(e=None):
            callback(e) if _takes_event else callback()
        ent.bind("<KeyRelease>", _handler)
        ent.bind("<Return>", _handler)
    return ent

def ds_filter_combobox(
    parent,
    values=None,
    width=16,
    state="readonly",
    font=None,
    on_select=None,
    command=None,
    **kwargs
):
    """Combobox filter standar dengan font dan padding selaras baris pencarian."""
    callback = on_select or command
    actual_font = font if font is not None else FONT_FILTER_INPUT
    char_width = max(10, int(round(width / 8.5))) if width and width > 40 else width
    cb = ttk.Combobox(
        parent,
        values=values or [],
        state=state,
        width=char_width,
        font=actual_font,
        **kwargs
    )
    if callback:
        _takes_event_cb = len(inspect.signature(callback).parameters) > 0
        def _handler(e=None):
            callback(e) if _takes_event_cb else callback()
        cb.bind("<<ComboboxSelected>>", _handler)
    if state == "readonly":
        bind_readonly_combobox(cb)
    return cb

def ds_filter_button(
    parent,
    text="Batal",
    command=None,
    variant="secondary",
    style=None,
    size="filter",
    **kwargs
):
    """Tombol filter terstandarisasi (size='filter', tinggi rendered 28px)."""
    actual_variant = style or variant
    from desktop.views.button_helper import create_btn_filter
    return create_btn_filter(parent, text=text, command=command, variant=actual_variant, size=size, **kwargs)


def create_text_input(
    parent,
    *,
    font=None,
    height=INPUT_HEIGHT_MD,
    pad_x=SP_12,
    bg=BG_INPUT_FIELD,
    readonly=False,
    justify=None,
    show=None,
):
    """Entry datar berbingkai 1px BORDER_CONTROL (#6B7280) dengan padding dalam dan fokus ring 2px."""
    eff_bg = BG_INPUT_MUTED if readonly else bg
    wrap = tk.Frame(
        parent,
        height=scale_dpi(height),
        bg=eff_bg,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=BORDER_CONTROL,
        highlightcolor=BORDER_FOCUS,
    )
    wrap.pack_propagate(False)
    ent_kwargs = {
        "font": font or font_px(FONT_SIZE_BODY),
        "bg": eff_bg,
        "readonlybackground": BG_INPUT_MUTED,
        "fg": TEXT_PRIMARY,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0,
    }
    if justify is not None:
        ent_kwargs["justify"] = justify
    if show is not None:
        ent_kwargs["show"] = show
    ent = tk.Entry(wrap, **ent_kwargs)
    ent.pack(fill="both", expand=True, padx=scale_dpi(pad_x))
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
    if readonly:
        ent.configure(state="readonly")
    return wrap, ent


def clear_combobox_selection(cb):
    """Bersihkan sorotan seleksi teks pada ttk.Combobox readonly."""
    try:
        if cb.winfo_exists():
            cb.selection_clear()
    except Exception:
        pass


def bind_readonly_combobox(cb):
    """Pasang pembersih sorotan teks otomatis pada ttk.Combobox readonly."""
    cb.bind("<<ComboboxSelected>>", lambda _e, w=cb: w.after_idle(clear_combobox_selection, w), add="+")
    cb.bind("<FocusIn>", lambda _e, w=cb: w.after_idle(clear_combobox_selection, w), add="+")
    clear_combobox_selection(cb)
    return cb