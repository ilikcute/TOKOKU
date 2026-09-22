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

import tkinter as tk
from tkinter import ttk
import customtkinter as ctk

# -----------------------------------------------------------------------------
# RE-EXPORT: SELURUH DESIGN TOKEN dari styles.py & button_helper.py
# -----------------------------------------------------------------------------
from desktop.styles import (
    APP_ICON_ICO, APP_ICON_PNG,
    FONT_NAME, FONT_MONO_NAME,
    FONT_TITLE, FONT_SUBTITLE, FONT_LARGE_TOTAL, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    BG_APP_CANVAS, BG_MAIN, BG_MAIN_CANVAS, COLOR_SECONDARY_BG,
    BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, BG_STATUS_BAR,
    BG_SURFACE_CARD, BG_CARD, BG_SURFACE, BG_INPUT_FIELD, BG_INPUT_MUTED, BG_INPUT, BG_INPUT_DISABLED,
    BG_MODAL_CANVAS, BG_MODAL_HEADER, BG_MODAL_CARD, BG_ROW_ODD, BG_ROW_EVEN,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK, TEXT_DARK, TEXT_WHITE,
    COLOR_STORE_TITLE, COLOR_STORE_ADDR, COLOR_STORE_PHONE,
    BORDER_DEFAULT, BORDER_COLOR, BORDER_FOCUS, BORDER_READONLY, BORDER_ERROR,
    BG_ERROR, TEXT_ERROR, COLOR_DANGER, COLOR_RED, COLOR_RED_HOVER,
    BG_SUCCESS, TEXT_SUCCESS, COLOR_SUCCESS, COLOR_GREEN, COLOR_GREEN_HOVER,
    BG_WARNING, TEXT_WARNING, COLOR_WARNING, COLOR_YELLOW, COLOR_YELLOW_HOVER,
    COLOR_PRIMARY, COLOR_BLUE, COLOR_BLUE_HOVER, COLOR_CYAN, COLOR_PURPLE, COLOR_PURPLE_HOVER,
    BG_INFO, BG_INFO_CONTAINER, TEXT_INFO, BORDER_INFO, COLOR_SKY,
    TEXT_TEAL_LIGHT, TEXT_TEAL_ACCENT, TEXT_SKY_ACCENT, BG_TEAL_TINT,
    BG_DARK_TEAL, TEXT_EMERALD_LIGHT, BG_DARK_RED, TEXT_RED_LIGHT, BG_DARK_AMBER, TEXT_AMBER_LIGHT,
    BORDER_ERROR_LIGHT, BORDER_WARNING_LIGHT, BORDER_SUCCESS_LIGHT, BG_WARNING_LIGHT,
    BG_INDIGO_TINT, COLOR_INDIGO, BG_PURPLE_TINT, COLOR_PURPLE_VIBRANT,
    CHART_PALETTE,
    PRINT_INK_BLACK, PRINT_PAPER_WHITE, PRINT_PAPER_YELLOW, PRINT_BANNER_RED,
    set_window_icon, attach_focus_lifecycle, set_entry_state,
    hex_to_relative_luminance, calculate_contrast_ratio,
    apply_ttk_theme, switch_theme,
    setup_treeview_zebra_striping, get_zebra_tag,
    center_window,
    format_date_id, format_datetime_id, format_rupiah, get_now_wib,
    DPI_SCALE, scale_dpi, get_system_dpi_scale, is_widget_alive,
)

from desktop.views.button_helper import (
    BUTTON_VARIANTS, BUTTON_SIZES,
    UIButton,
    create_button, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_warning, create_btn_outline, create_btn_dark,
)

from desktop.views.modal_helper import StandardModal

# -----------------------------------------------------------------------------
# A. SPACING SCALE (dari desktop/spacing.py — satu sumber kebenaran)
# -----------------------------------------------------------------------------
from desktop.spacing import (
    SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16, SP_20, SP_24, SP_32,
    PAGE_PADDING, CARD_PADDING, SECTION_GAP_Y, TREE_VIEW_PADDING,
    BUTTON_GAP_DENSE, BUTTON_GAP, ROW_GAP_Y, FORM_ROW_PADY,
    FORM_LABEL_WIDTH, FIELD_GAP_X,
    pad, hpad, vpad,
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
    holder = tk.Frame(parent, bg=bg if bg is not None else parent.cget("bg"))
    holder.pack(side="left")
    if icon_symbol:
        tk.Label(holder, text=icon_symbol, font=(FONT_NAME, 12), bg=holder.cget("bg")).pack(side="left", padx=pad(SP_0, SP_6))
    ds_label(holder, text, kind=kind, fg=fg, bg=holder.cget("bg")).pack(side="left", padx=pad(SP_2, SP_10))
    return holder


def build_tree_card(parent, *, expand=True, pady=(0, SP_8)):
    """Kartu tabel + box pohon ber-padding standar. Kembalikan (card, tree_box)."""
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
        parent, font=font, bg=act_bg, fg=act_fg, relief="solid", bd=1,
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
# D. ALIAS KEBELAKANG (Backward Compatibility)
# -----------------------------------------------------------------------------
PAGE_TITLE_FONT = FONT_PAGE_TITLE
SECTION_FONT = FONT_SECTION
SUB_SECTION_FONT = FONT_SUB_SECTION
LABEL_FONT = FONT_LABEL
BODY_FONT = FONT_BODY
CAPTION_FONT = FONT_CAPTION
MICRO_FONT = FONT_MICRO