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
   - Antar tombol dalam satu kelompok : 8px (SP_8); antar kelompok : 24px (SP_24)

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
    BG_MAIN, BG_SURFACE_CARD, BG_MODAL_CANVAS, BG_MODAL_CARD, BG_INPUT_FIELD, BG_INPUT_DISABLED, BG_INPUT_MUTED,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED, TEXT_PLACEHOLDER,
    BORDER_DEFAULT, BORDER_CONTROL, BORDER_FOCUS,
    INPUT_HEIGHT_MD, FONT_SIZE_BODY, FONT_SIZE_CAPTION, FONT_SIZE_H2, font_px, scale_dpi,
    _get_monitor_for_window, center_window,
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
    """
    Kartu toolbar seragam untuk view ber-tabel.
    Mengembalikan (card, inner) — pakai inner untuk baris judul / aksi / filter.
    """
    card = build_card(parent, pady=pady)
    inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=padding[0], pady=padding[1])
    inner.pack(fill="both", expand=True)
    return card, inner


def make_toolbar_button(
    parent,
    factory,
    *,
    bg=BG_SURFACE_CARD,
    height=INPUT_HEIGHT_MD,
    padx=SP_16,
    gap=0,
    side="left",
    **kwargs,
):
    """Buat tombol toolbar tinggi tetap (40px) di dalam holder; mencegah bug z-order in_=."""
    btn_h = scale_dpi(height)
    holder = tk.Frame(parent, height=btn_h, bg=bg)
    btn = factory(holder, **kwargs)
    btn.configure(padx=scale_dpi(padx))
    target = btn._geom_target() or btn
    is_wrapped = target is not btn
    w = btn.winfo_reqwidth() + (2 if is_wrapped else 0)
    holder.configure(width=w, height=btn_h)
    holder.pack_propagate(False)
    if is_wrapped:
        target.pack(fill="both", expand=True)
    else:
        btn.pack(fill="both", expand=True)
    holder.pack(side=side, padx=(0, scale_dpi(gap)))
    return btn


def build_action_toolbar(
    parent,
    *,
    bg=BG_SURFACE_CARD,
    btn_gap=SP_8,
    group_gap=SP_24,
    pady=(0, SP_8),
):
    """Kembalikan (action_bar, grp_primary, grp_selection, grp_data) dengan jarak kelompok 24px dan wrap otomatis."""
    g_gap = scale_dpi(group_gap)
    b_gap = scale_dpi(btn_gap)
    action_bar = tk.Frame(parent, bg=bg)
    action_bar.pack(fill="x", pady=(scale_dpi(pady[0]), scale_dpi(pady[1])))
    action_bar.columnconfigure(0, weight=0)
    action_bar.columnconfigure(1, weight=1)

    left_flow = tk.Frame(action_bar, bg=bg)
    left_flow.grid(row=0, column=0, sticky="w")

    grp_primary = tk.Frame(left_flow, bg=bg)
    grp_primary.pack(side="left")

    grp_selection = tk.Frame(left_flow, bg=bg)
    grp_selection.pack(side="left", padx=(g_gap, 0))

    grp_data = tk.Frame(action_bar, bg=bg)
    grp_data.grid(row=0, column=1, sticky="e", padx=(g_gap, 0))

    def _layout(_e=None):
        if not action_bar.winfo_exists():
            return
        avail = action_bar.winfo_width()
        if avail <= 1:
            return
        if not grp_primary.winfo_children() and grp_primary.winfo_manager():
            grp_primary.pack_forget()
        if not grp_selection.winfo_children() and grp_selection.winfo_manager():
            grp_selection.pack_forget()
        if not grp_data.winfo_children():
            grp_data.grid_remove()
            return
        # Reset left gap on selection group when primary is empty
        if not grp_primary.winfo_children() and grp_selection.winfo_manager():
            grp_selection.pack_configure(padx=(0, 0))
        need_single = left_flow.winfo_reqwidth() + g_gap + grp_data.winfo_reqwidth()
        wrap = avail < need_single
        if getattr(action_bar, "_wrapped", None) is wrap:
            return
        action_bar._wrapped = wrap
        if wrap:
            grp_data.grid_configure(row=1, column=0, columnspan=2, sticky="w", padx=(0, 0), pady=(b_gap, 0))
        else:
            grp_data.grid_configure(row=0, column=1, columnspan=1, sticky="e", padx=(g_gap, 0), pady=(0, 0))

    action_bar.bind("<Configure>", _layout, add="+")
    action_bar.after_idle(_layout)
    action_bar._toolbar_groups = (grp_primary, grp_selection, grp_data)
    return action_bar, grp_primary, grp_selection, grp_data


def set_list_count_text(label, shown: int, total: int, noun: str):
    """Format penghitung daftar standar: 'Menampilkan N dari M <objek>'."""
    if label is not None and hasattr(label, "winfo_exists") and label.winfo_exists():
        label.configure(text=f"Menampilkan {shown} dari {total} {noun}", fg=TEXT_SECONDARY)
        if hasattr(label.master, "_reflow_filters"):
            label.master.after_idle(label.master._reflow_filters)


def pack_filter_control(
    parent,
    factory,
    *,
    bg=BG_SURFACE_CARD,
    height=INPUT_HEIGHT_MD,
    gap=SP_8,
    width_px=None,
    **kwargs,
):
    """Tempatkan kontrol filter (entry/combobox/Reset) dengan tinggi seragam 40px."""
    h = scale_dpi(height)
    holder = tk.Frame(parent, height=h, bg=bg)
    w = factory(holder, **kwargs)
    target = w._geom_target() if hasattr(w, "_geom_target") else None
    eff = target or w
    if width_px is not None:
        w_px = scale_dpi(width_px)
    elif hasattr(w, "winfo_reqwidth"):
        border_extra = 2 if (target is not None and target is not w) else 0
        eff_req = eff.winfo_reqwidth() if hasattr(eff, "winfo_reqwidth") else 0
        w_px = max(scale_dpi(60), w.winfo_reqwidth() + border_extra, eff_req)
    elif hasattr(eff, "winfo_reqwidth"):
        w_px = max(scale_dpi(60), eff.winfo_reqwidth())
    else:
        w_px = scale_dpi(120)
    holder.configure(width=w_px, height=h)
    holder.pack_propagate(False)
    eff.pack(fill="both", expand=True)
    holder.pack(side="left", padx=(0, scale_dpi(gap)))
    return w


def build_list_header(parent, *, noun: str = "data", padding=SP_16):
    """Bingkai header layar daftar 2 baris (tanpa judul di atas toolbar, padding 16px, tinggi kontrol 40px).

    Mengembalikan (card, action_bar, grp_primary, grp_selection, grp_data, filter_row, lbl_count).
    """
    p = scale_dpi(padding)
    card = build_card(parent, pady=SECTION_GAP_Y, border_color=BORDER_DEFAULT)
    inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=p, pady=p)
    inner.pack(fill="x")

    action_bar, grp_primary, grp_selection, grp_data = build_action_toolbar(
        inner, pady=(0, SP_8)
    )

    filter_row = tk.Frame(inner, bg=BG_SURFACE_CARD)
    filter_row.pack(fill="x")

    lbl_count = tk.Label(
        filter_row,
        text=f"Menampilkan 0 dari 0 {noun}",
        font=font_px(FONT_SIZE_BODY),
        fg=TEXT_SECONDARY,
        bg=BG_SURFACE_CARD,
        anchor="e",
    )
    lbl_count.pack(side="right", padx=(scale_dpi(SP_8), 0))

    # Flow-wrap filter controls across rows so no dropdown/Reset/count ever clips on 1366x768 @ 125%
    row_h = scale_dpi(INPUT_HEIGHT_MD)
    v_gap = scale_dpi(SP_8)
    h_gap = scale_dpi(SP_8)
    lbl_gap = scale_dpi(SP_4)

    def _reflow_filters(_e=None):
        if not filter_row.winfo_exists():
            return
        avail = filter_row.winfo_width()
        if avail <= 1:
            return
        if not hasattr(filter_row, "_flow_items"):
            items = [c for c in filter_row.winfo_children() if c is not lbl_count]
            filter_row._flow_items = items
            for c in items:
                c.pack_forget()
            lbl_count.pack_forget()
        items = filter_row._flow_items
        # Group (Label, Frame) pairs so a label never separates from its input/combobox
        groups = []
        i = 0
        while i < len(items):
            cur = items[i]
            nxt = items[i + 1] if i + 1 < len(items) else None
            if isinstance(cur, tk.Label) and isinstance(nxt, tk.Frame):
                groups.append([cur, nxt])
                i += 2
            else:
                groups.append([cur])
                i += 1
        cnt_w = max(scale_dpi(220), lbl_count.winfo_reqwidth())
        cnt_h = lbl_count.winfo_reqheight()
        row0_limit = max(scale_dpi(200), avail - cnt_w - h_gap)
        x = 0
        y = 0
        row_idx = 0
        for grp in groups:
            gw = sum(w.winfo_reqwidth() for w in grp) + (lbl_gap if len(grp) == 2 else 0)
            limit = row0_limit if row_idx == 0 else avail
            if x > 0 and x + gw > limit:
                x = 0
                y += row_h + v_gap
                row_idx += 1
            for gi, w in enumerate(grp):
                ww = w.winfo_reqwidth()
                wh = row_h if isinstance(w, tk.Frame) else w.winfo_reqheight()
                wy = y if isinstance(w, tk.Frame) else y + max(0, (row_h - wh) // 2)
                w.place(x=x, y=wy, width=ww, height=wh)
                x += ww + (lbl_gap if (len(grp) == 2 and gi == 0) else 0)
            x += h_gap
        lbl_count.place(x=max(0, avail - cnt_w), y=max(0, (row_h - cnt_h) // 2), width=cnt_w, height=cnt_h)
        total_h = y + row_h
        if filter_row.winfo_height() != total_h:
            filter_row.pack_propagate(False)
            filter_row.configure(height=total_h)

    filter_row.bind("<Configure>", _reflow_filters, add="+")
    filter_row.after_idle(_reflow_filters)
    filter_row._reflow_filters = _reflow_filters
    return card, action_bar, grp_primary, grp_selection, grp_data, filter_row, lbl_count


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
    size="md",
    **kwargs
):
    """Tombol filter terstandarisasi (default size='md', tinggi 40px lewat pack_filter_control, padx 16px)."""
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


def create_combobox_input(
    parent,
    values=None,
    *,
    state="readonly",
    font=None,
    height=INPUT_HEIGHT_MD,
    bg=BG_MODAL_CANVAS,
    **kwargs,
):
    """Combobox datar setinggi input standar (40px) di dalam wrapper frame."""
    wrap = tk.Frame(parent, height=scale_dpi(height), bg=bg)
    wrap.pack_propagate(False)
    cb = ttk.Combobox(
        wrap,
        values=values or [],
        state=state,
        font=font or font_px(FONT_SIZE_BODY),
        **kwargs,
    )
    cb.pack(fill="both", expand=True)
    if state == "readonly":
        bind_readonly_combobox(cb)
    return wrap, cb


def create_date_input(
    parent,
    *,
    initial_value="",
    width_px=120,
    height=INPUT_HEIGHT_MD,
    button_text="Pilih",
    title="Pilih Tanggal",
    companion_entry=None,
    max_range_days=None,
    on_select=None,
    parent_modal=None,
    bg=None,
    font=None,
):
    """Input tanggal + tombol 'Pilih' satu kesatuan (tinggi 40px, jarak 8px) yang membuka DatePickerModal.
    Format nilai di entry tetap apa adanya (mis. YYYY-MM-DD). Mengembalikan (container, entry, button).
    """
    from desktop.views.button_helper import create_btn_datepicker

    eff_bg = bg if bg is not None else resolve_widget_bg(parent, BG_SURFACE_CARD)
    h_px = scale_dpi(height)
    container = tk.Frame(parent, bg=eff_bg)
    container._companion_entry = companion_entry

    ent_wrap, ent = create_text_input(
        container,
        font=font or font_px(FONT_SIZE_BODY),
        height=height,
        pad_x=SP_8,
    )
    ent_wrap.configure(width=scale_dpi(width_px))
    ent_wrap.pack(side="left", padx=(0, scale_dpi(SP_8)))
    if initial_value:
        ent.insert(0, str(initial_value))

    def _open_picker():
        from desktop.views.datepicker_modal import DatePickerModal
        curr = ent.get().strip() if hasattr(ent, "get") else ""
        comp = getattr(container, "_companion_entry", companion_entry)
        DatePickerModal(
            parent_modal or container.winfo_toplevel(),
            target_entry=ent,
            initial_date_str=curr,
            title=title,
            companion_entry=comp,
            max_range_days=max_range_days,
            on_select=on_select,
        )

    btn_holder = tk.Frame(container, height=h_px, bg=eff_bg)
    btn = create_btn_datepicker(
        btn_holder,
        text=button_text,
        command=_open_picker,
        size="md",
        variant="secondary",
    )
    btn.configure(padx=scale_dpi(SP_12))
    target = btn._geom_target() or btn
    is_wrapped = target is not btn
    btn_w = btn.winfo_reqwidth() + (2 if is_wrapped else 0)
    btn_holder.configure(width=btn_w, height=h_px)
    btn_holder.pack_propagate(False)
    if is_wrapped:
        target.pack(fill="both", expand=True)
    else:
        btn.pack(fill="both", expand=True)
    btn_holder.pack(side="left")

    container.entry_wrap = ent_wrap
    container.entry = ent
    container.button_wrap = btn_holder
    container.button = btn
    return container, ent, btn


def create_date_range_input(
    parent,
    *,
    start_value="",
    end_value="",
    presets=None,
    width_px=120,
    height=INPUT_HEIGHT_MD,
    button_text="Pilih",
    start_title="Pilih Tanggal Mulai",
    end_title="Pilih Tanggal Sampai",
    max_range_days=None,
    on_select=None,
    on_start_select=None,
    on_end_select=None,
    parent_modal=None,
    bg=None,
    font=None,
):
    """Rentang tanggal: [dari][Pilih] s/d [sampai][Pilih], diikuti preset (jarak kelompok 24px).
    Mengembalikan (container, ent_start, ent_end).
    """
    from desktop.views.button_helper import create_btn_secondary

    eff_bg = bg if bg is not None else resolve_widget_bg(parent, BG_SURFACE_CARD)
    container = tk.Frame(parent, bg=eff_bg)

    start_box, ent_start, btn_start = create_date_input(
        container,
        initial_value=start_value,
        width_px=width_px,
        height=height,
        button_text=button_text,
        title=start_title,
        max_range_days=max_range_days,
        on_select=(on_start_select if on_start_select is not None else on_select),
        parent_modal=parent_modal,
        bg=eff_bg,
        font=font,
    )
    start_box.pack(side="left")

    lbl_sd = tk.Label(
        container,
        text="s/d",
        font=font or font_px(FONT_SIZE_BODY),
        fg=TEXT_MUTED,
        bg=eff_bg,
    )
    lbl_sd.pack(side="left", padx=scale_dpi(SP_8))

    end_box, ent_end, btn_end = create_date_input(
        container,
        initial_value=end_value,
        width_px=width_px,
        height=height,
        button_text=button_text,
        title=end_title,
        companion_entry=ent_start,
        max_range_days=max_range_days,
        on_select=(on_end_select if on_end_select is not None else on_select),
        parent_modal=parent_modal,
        bg=eff_bg,
        font=font,
    )
    end_box.pack(side="left")
    start_box._companion_entry = ent_end

    preset_buttons = []
    preset_group = None
    if presets:
        preset_group = tk.Frame(container, bg=eff_bg)
        preset_group.pack(side="left", padx=(scale_dpi(SP_24), 0))
        for idx, (label, cmd) in enumerate(presets):
            gap = SP_8 if idx < len(presets) - 1 else 0
            p_btn = make_toolbar_button(
                preset_group,
                create_btn_secondary,
                text=label,
                command=cmd,
                bg=eff_bg,
                height=height,
                padx=SP_12,
                gap=gap,
                size="md",
            )
            preset_buttons.append(p_btn)

    container.start_box = start_box
    container.end_box = end_box
    container.btn_start = btn_start
    container.btn_end = btn_end
    container.preset_group = preset_group
    container.preset_buttons = preset_buttons
    return container, ent_start, ent_end


def build_report_scaffold(
    parent,
    *,
    kpi_specs=None,
    export_actions=None,
    mutating_actions=None,
    with_tab_slot=False,
    with_table_card=True,
    padding=(SP_16, SP_12),
):
    """Kerangka baku jendela laporan (laporan.md: Tata letak baku jendela laporan).

    Urutan tetap di bawah topbar:
      1. tab_slot (opsional)
      2. filter_card: Baris 1 (filter_row1_left + aksi ekspor/cetak rata kanan, auto-wrap bila sempit),
         Baris 2 (filter_row2) — tanpa judul ulang & tanpa tombol Segarkan ganda.
      3. kpi_frame (opsional): kartu sama lebar, label 12px TEXT_MUTED, angka 24px bold TEXT_PRIMARY.
      4. table_card + table_frame + mount_paginator(paginator).
    """
    from types import SimpleNamespace
    from desktop.views.button_helper import create_btn_secondary

    pad_x = scale_dpi(padding[0])
    pad_y = scale_dpi(padding[1])
    container = tk.Frame(parent, bg=BG_MAIN, padx=pad_x, pady=pad_y)
    container.pack(fill="both", expand=True)

    # 1. Tab slot (opsional)
    tab_slot = None
    if with_tab_slot:
        tab_slot = tk.Frame(container, bg=BG_MAIN)
        tab_slot.pack(fill="x", pady=(0, scale_dpi(SP_8)))

    # 2. Panel filter (tanpa judul ulang di panel)
    filter_card = build_card(container, pady=(0, scale_dpi(SP_8)), border_color=BORDER_DEFAULT)
    filter_inner = tk.Frame(filter_card, bg=BG_SURFACE_CARD, padx=scale_dpi(SP_16), pady=scale_dpi(SP_12))
    filter_inner.pack(fill="x")

    # Baris 1: Periode & preset di kiri; aksi mutasi (opsional, jarak 24px) + ekspor/cetak rata kanan
    filter_row1 = tk.Frame(filter_inner, bg=BG_SURFACE_CARD)
    filter_row1.pack(fill="x")
    filter_row1.columnconfigure(0, weight=0)
    filter_row1.columnconfigure(1, weight=1)

    filter_row1_left = tk.Frame(filter_row1, bg=BG_SURFACE_CARD)
    filter_row1_left.grid(row=0, column=0, sticky="w")

    filter_row1_right = tk.Frame(filter_row1, bg=BG_SURFACE_CARD)
    filter_row1_right.grid(row=0, column=1, sticky="e", padx=(scale_dpi(SP_16), 0))

    mutating_buttons = {}
    export_buttons = {}

    if mutating_actions:
        mut_box = tk.Frame(filter_row1_right, bg=BG_SURFACE_CARD)
        mut_box.pack(side="left", padx=(0, scale_dpi(SP_24) if export_actions else 0))
        for idx, item in enumerate(mutating_actions):
            label, cmd = item[0], item[1]
            factory = item[2] if len(item) > 2 else create_btn_secondary
            gap = SP_8 if idx < len(mutating_actions) - 1 else 0
            btn = make_toolbar_button(
                mut_box, factory, text=label, command=cmd,
                bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_12, gap=gap, size="md",
            )
            mutating_buttons[label] = btn

    if export_actions:
        exp_box = tk.Frame(filter_row1_right, bg=BG_SURFACE_CARD)
        exp_box.pack(side="left")
        for idx, item in enumerate(export_actions):
            label, cmd = item[0], item[1]
            factory = item[2] if len(item) > 2 else create_btn_secondary
            gap = SP_8 if idx < len(export_actions) - 1 else 0
            btn = make_toolbar_button(
                exp_box, factory, text=label, command=cmd,
                bg=BG_SURFACE_CARD, height=INPUT_HEIGHT_MD, padx=SP_12, gap=gap, size="md",
            )
            export_buttons[label] = btn

    def _reflow_row1(_e=None):
        if not filter_row1.winfo_exists():
            return
        avail = filter_row1.winfo_width()
        if avail <= 1:
            return
        if not filter_row1_right.winfo_children():
            filter_row1_right.grid_remove()
            return
        gap_px = scale_dpi(SP_16)
        need = filter_row1_left.winfo_reqwidth() + gap_px + filter_row1_right.winfo_reqwidth()
        wrap = avail < need
        if getattr(filter_row1, "_wrapped", None) is wrap:
            return
        filter_row1._wrapped = wrap
        if wrap:
            filter_row1_right.grid_configure(row=1, column=0, columnspan=2, sticky="w", padx=(0, 0), pady=(scale_dpi(SP_8), 0))
        else:
            filter_row1_right.grid_configure(row=0, column=1, columnspan=1, sticky="e", padx=(gap_px, 0), pady=(0, 0))

    filter_row1.bind("<Configure>", _reflow_row1, add="+")
    filter_row1.after_idle(_reflow_row1)

    # Baris 2: Cabang, filter khusus, Cari, Tampilkan, Reset
    filter_row2 = tk.Frame(filter_inner, bg=BG_SURFACE_CARD)
    filter_row2.pack(fill="x", pady=(scale_dpi(SP_8), 0))

    # 3. Ringkasan KPI (kartu sama lebar, label 12px, angka 24px bold TEXT_PRIMARY)
    kpi_frame = None
    kpi_labels = {}
    if kpi_specs:
        kpi_frame = tk.Frame(container, bg=BG_MAIN)
        kpi_frame.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        n_cards = len(kpi_specs)
        gap_px = scale_dpi(SP_8)
        for col_idx, (key, title, default_val) in enumerate(kpi_specs):
            grid_col = col_idx * 2
            kpi_frame.columnconfigure(grid_col, weight=1, uniform="report_kpi")
            if col_idx < n_cards - 1:
                kpi_frame.columnconfigure(grid_col + 1, weight=0, minsize=gap_px)
            card = FlatCardFrame(
                kpi_frame,
                fg_color=BG_SURFACE_CARD,
                corner_radius=RADIUS_LG,
                border_width=1,
                border_color=BORDER_DEFAULT,
            )
            card.grid(row=0, column=grid_col, sticky="nsew")
            inner = tk.Frame(card, bg=BG_SURFACE_CARD, padx=scale_dpi(SP_16), pady=scale_dpi(SP_12))
            inner.pack(fill="both", expand=True)
            tk.Label(
                inner,
                text=title,
                font=font_px(FONT_SIZE_CAPTION),
                fg=TEXT_MUTED,
                bg=BG_SURFACE_CARD,
                anchor="w",
            ).pack(fill="x")
            lbl_val = tk.Label(
                inner,
                text=default_val,
                font=font_px(FONT_SIZE_H2, "bold"),
                fg=TEXT_PRIMARY,
                bg=BG_SURFACE_CARD,
                anchor="w",
            )
            lbl_val.pack(fill="x", pady=(scale_dpi(SP_4), 0))
            kpi_labels[key] = lbl_val

    # 4 & 5. Kartu tabel + helper mount_paginator
    table_card = None
    table_frame = None
    if with_table_card:
        table_card = build_card(container, expand=True, pady=(0, 0), border_color=BORDER_DEFAULT)
        table_frame = tk.Frame(
            table_card,
            bg=BG_SURFACE_CARD,
            padx=scale_dpi(SP_12),
            pady=0,
        )
        table_frame.pack(fill="both", expand=True, pady=(scale_dpi(SP_8), scale_dpi(SP_4)))

    def _mount_paginator(paginator):
        if table_card is not None and table_frame is not None:
            paginator.pack(
                fill="x",
                side="bottom",
                padx=scale_dpi(SP_12),
                pady=(0, scale_dpi(SP_8)),
                before=table_frame,
            )
        return paginator

    def _set_exports_enabled(enabled: bool):
        st = "normal" if enabled else "disabled"
        for btn in export_buttons.values():
            try:
                if btn.winfo_exists():
                    btn.configure(state=st)
            except Exception:
                pass

    return SimpleNamespace(
        container=container,
        tab_slot=tab_slot,
        filter_card=filter_card,
        filter_inner=filter_inner,
        filter_row1=filter_row1,
        filter_row1_left=filter_row1_left,
        filter_row1_right=filter_row1_right,
        filter_row2=filter_row2,
        kpi_frame=kpi_frame,
        kpi_labels=kpi_labels,
        table_card=table_card,
        table_frame=table_frame,
        export_buttons=export_buttons,
        mutating_buttons=mutating_buttons,
        mount_paginator=_mount_paginator,
        set_exports_enabled=_set_exports_enabled,
    )


def fit_modal_height(dlg, content_widget, parent=None, *, extra_pady=24):
    """Sesuaikan tinggi StandardModal dengan isi (maks 90% layar) lalu pusatkan."""
    try:
        if not dlg.winfo_exists():
            return
        dlg.update_idletasks()
        req_h = content_widget.winfo_reqheight() + dlg.bottom_bar.winfo_reqheight() + scale_dpi(extra_pady)
        _mx, _my, _sw, sh = _get_monitor_for_window(dlg)
        try:
            tk_sh = int(dlg.winfo_screenheight())
            eff_sh = min(sh, tk_sh) if tk_sh > 0 else sh
        except Exception:
            eff_sh = sh
        max_h = int(eff_sh * 0.90)
        target_h = min(req_h, max_h)
        dlg.minsize(dlg.modal_width, target_h)
        dlg.modal_height = target_h
        dlg.geometry(f"{dlg.modal_width}x{target_h}")
        center_window(dlg, dlg.modal_width, target_h, parent or dlg.parent)
    except Exception:
        pass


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