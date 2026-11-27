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
   - Antar tombol berdekatan dalam 1 baris: padx=2 (dense) / padx=6 (normal)

B. HIERARKI FONT (Typography Scale)
   - Judul halaman  : (FONT_NAME, 16, bold)  -> FONT_PAGE_TITLE
   - Judul seksi    : (FONT_NAME, 12, bold)  -> FONT_SECTION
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
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    BG_MAIN, BG_SURFACE_CARD, BG_MODAL_CARD, BG_INPUT_FIELD, BG_INPUT_DISABLED, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT, BORDER_FOCUS,
    attach_focus_lifecycle,
)

from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10,
    PAGE_PADDING, CARD_PADDING, SECTION_GAP_Y, TREE_VIEW_PADDING,
    FORM_ROW_PADY, FORM_LABEL_WIDTH, pad,
)


# -----------------------------------------------------------------------------
# B. TYPOGRAPHY SCALE
# -----------------------------------------------------------------------------
FONT_PAGE_TITLE = FONT_TITLE
FONT_SECTION = (FONT_NAME, 12, "bold")
FONT_SUB_SECTION = FONT_SUBTITLE
FONT_LABEL = (FONT_NAME, 10, "bold")
FONT_BODY = FONT_REGULAR
FONT_CAPTION = FONT_SMALL
FONT_MICRO = (FONT_NAME, 9)
FONT_EMPHASIS = FONT_BOLD

TYPOGRAPHIC_STYLES = {
    "page_title":  {"font": FONT_PAGE_TITLE,  "fg": TEXT_PRIMARY},
    "section":     {"font": FONT_SECTION,     "fg": TEXT_PRIMARY},
    "sub_section": {"font": FONT_SUB_SECTION, "fg": TEXT_PRIMARY},
    "label":       {"font": FONT_LABEL,       "fg": TEXT_SECONDARY},
    "body":        {"font": FONT_BODY,        "fg": TEXT_SECONDARY},
    "emphasis":    {"font": FONT_EMPHASIS,    "fg": TEXT_PRIMARY},
    "caption":     {"font": FONT_CAPTION,     "fg": TEXT_MUTED},
    "micro":       {"font": FONT_MICRO,       "fg": TEXT_MUTED},
}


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


def ds_label(parent, text="", kind="body", fg=None, bg=None, anchor="w",
             justify="left", wraplength=None, auto_wrap=False, **kwargs):
    """
    Factory label standar mengikuti Typography Scale.
    - kind: page_title/section/sub_section/label/body/emphasis/caption/micro
    - auto_wrap=True -> teks otomatis wrap (tidak terpotong).
    """
    spec = TYPOGRAPHIC_STYLES.get(kind, TYPOGRAPHIC_STYLES["body"])
    try:
        lbl = tk.Label(
            parent, text=text, font=spec["font"],
            fg=fg if fg is not None else spec.get("fg"), bg=bg,
            anchor=anchor, justify=justify, **kwargs
        )
    except Exception:
        lbl = tk.Label(parent, text=text, font=spec["font"], bg=bg,
                       anchor=anchor, justify=justify, **kwargs)
    if wraplength:
        lbl.configure(wraplength=wraplength, justify=justify)
    elif auto_wrap:
        auto_wrap_label(lbl)
    return lbl


def section_heading(parent, text, kind="sub_section", bg=None, pady=(0, SP_6)):
    """Judul seksi standar di dalam kartu / form."""
    lbl = ds_label(parent, text, kind=kind, bg=bg)
    lbl.pack(anchor="w", pady=pady)
    return lbl


def divider(parent, color=BORDER_DEFAULT, pady=SP_8):
    """Garis pemisah horizontal seragam."""
    f = tk.Frame(parent, bg=color, height=1)
    f.pack(fill="x", pady=pady)
    return f


# -----------------------------------------------------------------------------
# C. LAYOUT BUILDERS
# -----------------------------------------------------------------------------
def build_page_container(root_frame, padding=PAGE_PADDING, bg=BG_MAIN):
    # shortcut: tidak dipakai di view lama (semua pakai tk.Frame manual); pakai di view baru atau saat refactor view lama
    """Wrapper luar view dengan padding halaman standar."""
    container = tk.Frame(root_frame, bg=bg, padx=padding[0], pady=padding[1])
    container.pack(fill="both", expand=True)
    return container


def build_card(parent, *, expand=False, pady=SECTION_GAP_Y, fg_color=BG_SURFACE_CARD,
               corner_radius=8, border_width=1, border_color=BORDER_DEFAULT):
    """
    Kartu putih standar (ctk) untuk toolbar / tabel / info.
    Mengembalikan card; gunakan card_inner() untuk konten ber-padding seragam.
    """
    card = ctk.CTkFrame(parent, fg_color=fg_color, corner_radius=corner_radius,
                        border_width=border_width, border_color=border_color)
    if expand:
        card.pack(fill="both", expand=True, pady=pady)
    else:
        card.pack(fill="x", pady=pady)
    return card


def card_inner(card, padding=CARD_PADDING, bg=BG_SURFACE_CARD):
    """Frame konten di dalam kartu dengan padding standar."""
    inner = tk.Frame(card, bg=bg, padx=padding[0], pady=padding[1])
    inner.pack(fill="both", expand=True)
    return inner


def build_toolbar(parent, padding=CARD_PADDING, pady=SECTION_GAP_Y):
    # shortcut: tidak dipakai di view lama; pakai di view baru untuk konsistensi card toolbar
    """
    Kartu toolbar seragam untuk view ber-tabel.
    Mengembalikan (card, inner) — pakai inner untuk baris judul / aksi / filter.
    """
    card = build_card(parent, pady=pady)
    return card, card_inner(card, padding=padding)


def toolbar_row(toolbar_inner, bg=BG_SURFACE_CARD, pady=(0, SP_6)):
    """Baris baru di dalam toolbar (row judul+aksi, row filter, dst)."""
    row = tk.Frame(toolbar_inner, bg=bg)
    row.pack(fill="x", pady=pady)
    return row


def toolbar_title(parent, text, icon_symbol=None, fg=None, bg=None, kind="section"):
    """Judul di kiri kartu toolbar + icon opsi."""
    actual_bg = bg if bg is not None else resolve_widget_bg(parent)
    holder = tk.Frame(parent, bg=actual_bg)
    holder.pack(side="left")
    if icon_symbol:
        tk.Label(holder, text=icon_symbol, font=(FONT_NAME, 12), bg=actual_bg).pack(side="left", padx=pad(SP_0, SP_6))
    ds_label(holder, text, kind=kind, fg=fg, bg=actual_bg).pack(side="left", padx=pad(SP_2, SP_10))
    return holder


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
# C1. HELPERS FORM MODAL (grid label -> input seragam)
# -----------------------------------------------------------------------------
def build_modal_form_canvas(modal, padding=CARD_PADDING):
    """
    Area form putih standar di dalam StandardModal.
    Gunakan bersama add_form_row() / form_row_label() untuk jarak seragam.
    """
    inner = tk.Frame(modal.card_container, bg=BG_MODAL_CARD, padx=padding[0], pady=padding[1])
    inner.pack(fill="both", expand=True)
    return inner


def build_form_grid(parent, label_width=FORM_LABEL_WIDTH, label_col=0, field_col=1):
    """Mengkonfigurasi kolom grid form dengan lebar label seragam."""
    parent.columnconfigure(label_col, weight=0, minsize=label_width)
    parent.columnconfigure(field_col, weight=1)
    return parent


def form_row_label(parent, text, required=False, bg=None, **kwargs):
    """Label field form dengan penanda wajib (*) dan gaya seragam."""
    txt = f"{text} *" if required else text
    return ds_label(parent, txt, kind="label", anchor="w", bg=bg, **kwargs)


def add_form_row(parent, row, label_text, widget, required=False,
                 label_col=0, field_col=1, pady=FORM_ROW_PADY, bg=None):
    """
    Menempatkan label + widget pada satu baris form dengan jarak seragam.
    Memanggil build_form_grid() terlebih dahulu bila belum dikonfigurasi.
    """
    form_row_label(parent, label_text, required=required, bg=bg).grid(
        row=row, column=label_col, sticky="w", pady=pady)
    widget.grid(row=row, column=field_col, sticky="ew", pady=pady, ipady=SP_4)
    return widget


def ds_entry(parent, bold=False, placeholder=None, bg=None, fg=None,
             border_color=BORDER_DEFAULT, width=None, **kwargs):
    """
    Entry standar TOKOKU (tk.Entry) dengan font, border, dan fokus seragam.
    - bold=True   -> nilai penting (kode, nominal).
    - placeholder -> teks awal "hint".
    """
    font = FONT_EMPHASIS if bold else FONT_BODY
    act_bg = bg if bg is not None else BG_INPUT_FIELD
    act_fg = fg if fg is not None else TEXT_PRIMARY
    ent = tk.Entry(
        parent, font=font, bg=act_bg, fg=act_fg, relief="flat", bd=0,
        highlightthickness=1, highlightbackground=border_color,
        highlightcolor=BORDER_FOCUS, **kwargs
    )
    if width:
        ent.configure(width=width)
    if placeholder:
        ent.insert(0, placeholder)
    attach_focus_lifecycle(ent)
    return ent


def add_action_button(modal_or_bar, button, padx=(SP_6, SP_0)):
    """Menempatkan tombol aksi di kanan action bar modal secara seragam."""
    button.pack(side="right", padx=padx)
    return button


# -----------------------------------------------------------------------------
# STANDAR FORM FILTER & PENCARIAN (Search & Filter Row Standards)
# -----------------------------------------------------------------------------
HEIGHT_FILTER_CONTROL = 28
CORNER_RADIUS_FILTER = 6
FONT_FILTER_LABEL = (FONT_NAME, 9, "bold")
FONT_FILTER_INPUT = (FONT_NAME, 9)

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
            return BORDER_DEFAULT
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

def ds_datepicker_button(
    parent,
    command=None,
    text="Pilih Tgl",
    size="filter",
    **kwargs
):
    """Tombol pemilih tanggal terstandarisasi TOKOKU."""
    from desktop.views.button_helper import create_btn_datepicker
    return create_btn_datepicker(parent, text=text, command=command, size=size, **kwargs)


def ds_setup_data_table(tree, columns_spec=None, **kwargs):
    """Mengaktifkan helper tabel global (Zebra Striping + Auto-Fit lebar kolom fleksibel)."""
    from desktop.views.table_helper import setup_data_table
    return setup_data_table(tree, columns_spec=columns_spec, **kwargs)


def ds_scrolled_treeview(parent, columns_spec, **kwargs):
    """Membuat ttk.Treeview berscrollbar (urutan pack aman), zebra striping, & auto-fit fleksibel."""
    from desktop.views.table_helper import create_scrolled_treeview
    return create_scrolled_treeview(parent, columns_spec, **kwargs)


# -----------------------------------------------------------------------------
# D. ALIAS KEBELAKANG (Backward Compatibility)
# -----------------------------------------------------------------------------
PAGE_TITLE_FONT = FONT_PAGE_TITLE
SECTION_FONT = FONT_SECTION
SUB_SECTION_FONT = FONT_SUB_SECTION
LABEL_FONT = FONT_LABEL
BODY_FONT = FONT_BODY
CAPTION_FONT = FONT_CAPTION
MICRO_FONT = FONT_MICRO