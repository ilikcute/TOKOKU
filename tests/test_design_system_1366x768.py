"""Verifikasi token Design System Desktop TOKOKU (grid 8px/4px, Golden Ratio 1.618,
off-white WCAG AA, nested radius, button tiers, & proteksi overflow 1366x768)."""
import tkinter as tk
from unittest.mock import patch
import pytest

from desktop import spacing, styles, design_system
from desktop.views.button_helper import BUTTON_SIZES, UIButton
from desktop.views.modal_helper import StandardModal, ScrollableCardFrame


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = _rel_luminance(fg), _rel_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def test_spacing_scale_and_radius_helpers():
    for val in (
        spacing.SP_4, spacing.SP_8, spacing.SP_12, spacing.SP_16,
        spacing.SP_20, spacing.SP_24, spacing.SP_32, spacing.SP_40, spacing.SP_48,
        spacing.SP_6, spacing.SP_10, spacing.SP_14,
        spacing.BUTTON_GAP, spacing.BUTTON_GAP_DENSE, spacing.FIELD_GAP_X,
        spacing.PARAGRAPH_GAP,
    ):
        assert val % 4 == 0, f"Nilai spacing {val} harus kelipatan 4px"

    assert spacing.HEADING_PADY[0] >= 2 * spacing.HEADING_PADY[1]
    assert spacing.nested_radius(16, 8) == 8
    assert spacing.nested_radius(12, 16) == 0  # ui-ux-rules: minimal 0
    assert spacing.nested_radius(12, 16, default_radius=8) == 8  # padding >= outer -> default
    assert spacing.pill_radius(24) == 12


def test_typography_and_icon_tokens():
    assert styles.FONT_HERO[1] > styles.FONT_TITLE[1] > styles.FONT_SECTION[1]
    assert styles.FONT_SECTION[1] > styles.FONT_SUBTITLE[1] >= styles.FONT_LABEL[1]
    assert styles.FONT_BODY[1] == 12  # 12pt = 16px pada 96 DPI
    assert styles.FONT_MICRO[1] >= 9
    assert styles.ICON_BOX_SIZE == 24
    assert styles.ICON_GLYPH_SM == 16 and styles.ICON_GLYPH_MD == 20
    assert design_system.FONT_PAGE_TITLE == styles.FONT_TITLE


def test_soft_off_white_surfaces_and_wcag_aa():
    # ui-ux-rules: latar halaman bukan #ffffff (card boleh --surface #ffffff) & teks bukan #000000
    for surf in (styles.BG_APP_CANVAS, styles.BG_MODAL_CANVAS):
        assert surf.lower() != "#ffffff", f"Latar halaman {surf} masih pure white"
    assert styles.COLOR_PRIMARY.lower() == "#0369a1"
    assert _contrast_ratio(styles.BORDER_CONTROL, styles.BG_SURFACE_CARD) >= 3.0
    assert styles.TEXT_PRIMARY.lower() != "#000000"

    # Kontras teks vs surface kartu & input wajib >= 4.5:1 (WCAG AA)
    for txt in (styles.TEXT_PRIMARY, styles.TEXT_SECONDARY, styles.TEXT_MUTED, styles.TEXT_PLACEHOLDER):
        assert _contrast_ratio(txt, styles.BG_SURFACE_CARD) >= 4.5
        assert _contrast_ratio(txt, styles.BG_INPUT_FIELD) >= 4.5

    # Kontras warna semantik vs kartu & teks terang di atas solid fill wajib >= 4.5:1
    for sem in (styles.COLOR_PRIMARY, styles.COLOR_SUCCESS, styles.COLOR_WARNING, styles.COLOR_DANGER, styles.COLOR_BLUE):
        assert _contrast_ratio(sem, styles.BG_SURFACE_CARD) >= 4.5
        assert _contrast_ratio(styles.TEXT_ON_DARK, sem) >= 4.5


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_button_height_tiers(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")
    b_sm = UIButton(root_tk, text="Batal", variant="outline", size="sm")
    b_md = UIButton(root_tk, text="Simpan", variant="primary", size="md")
    b_lg = UIButton(root_tk, text="Bayar [F12]", variant="success", size="lg")
    for b in (b_sm, b_md, b_lg):
        b.update_idletasks()
    h_sm, h_md, h_lg = b_sm.winfo_reqheight(), b_md.winfo_reqheight(), b_lg.winfo_reqheight()
    assert h_sm < h_md < h_lg
    assert h_sm >= 27
    assert h_md >= 36
    assert h_lg >= 44


@pytest.mark.parametrize("dpi_scale", [1.0, 1.25])
def test_1366x768_modal_default_scrollable_and_clamped(root_tk, dpi_scale):
    if not root_tk:
        pytest.skip("No graphical display available")
    with patch.object(styles, "DPI_SCALE", dpi_scale), \
         patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, 1366, 768)), \
         patch.object(tk.Misc, "winfo_screenwidth", return_value=1366), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=768):
        # Modal ber-field banyak (mis. tambah produk 890x740) wajib otomatis scrollable & ter-clamp <= 768 - 85*dpi
        dlg = StandardModal(root_tk, title="Form Panjang 1366x768", width=890, height=740)
        assert isinstance(dlg.card_container, ScrollableCardFrame)
        for i in range(24):
            tk.Label(dlg.card_container, text=f"Field Baris #{i + 1}", font=styles.FONT_BODY).pack(anchor="w", pady=4)
        dlg.update_idletasks()

        geom = dlg.geometry()
        w_str, rest = geom.split("x", 1)
        h_str = rest.split("+", 1)[0]
        assert int(w_str) <= 1366 - styles.scale_dpi(40)
        assert int(h_str) <= 768 - styles.scale_dpi(85)
        assert dlg.bottom_bar.winfo_reqheight() > 0
        dlg.destroy()


def test_1366x768_raw_dialogs_clamped(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")
    from desktop.views.login_dialog import LoginDialog
    from desktop.views.datepicker_modal import DatePickerModal

    with patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, 1366, 768)), \
         patch.object(tk.Misc, "winfo_screenwidth", return_value=1366), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=768):
        for dlg in (LoginDialog(root_tk, on_success_callback=lambda *a: None), DatePickerModal(root_tk)):
            dlg.update_idletasks()
            w_str, rest = dlg.geometry().split("x", 1)
            h_str = rest.split("+", 1)[0]
            assert int(w_str) <= 1366 - styles.scale_dpi(40)
            assert int(h_str) <= 768 - styles.scale_dpi(85)
            dlg.destroy()

@pytest.fixture(scope='module')
def tk_root_states():
    import tkinter as tk
    try:
        r = tk.Tk()
        r.withdraw()
    except tk.TclError:
        pytest.skip('Tk display tidak tersedia')
    yield r
    try:
        r.destroy()
    except Exception:
        pass


def test_uibutton_states_and_loading(tk_root_states):
    import tkinter as tk
    from desktop.views.button_helper import UIButton
    holder = tk.Frame(tk_root_states)
    try:
        btn = UIButton(holder, text='Simpan', variant='primary')
        btn._on_focus_in()
        assert int(btn.cget('highlightthickness')) == 2
        btn._on_focus_out()
        assert int(btn.cget('highlightthickness')) == btn._base_highlightthickness
        btn.set_loading(True, 'Menyimpan...')
        assert btn.is_loading is True
        assert str(btn.cget('state')) == 'disabled'
        assert btn.cget('text') == 'Menyimpan...'
        btn.set_loading(False)
        assert btn.is_loading is False
        assert str(btn.cget('state')) == 'normal'
        assert btn.cget('text') == 'Simpan'
    finally:
        holder.destroy()


def test_page_state_overlay_and_tree_helper(tk_root_states):
    import tkinter as tk
    from tkinter import ttk
    from desktop.widgets.loading_overlay import PageStateOverlay
    from desktop.views.table_helper import get_tree_state_overlay, sync_tree_empty_state
    frame = tk.Frame(tk_root_states)
    try:
        tree = ttk.Treeview(frame, columns=('a',), show='headings')
        ov = get_tree_state_overlay(tree)
        assert isinstance(ov, PageStateOverlay)
        ov.show_loading()
        assert ov._visible is True
        ov.show_error('Gagal', 'Timeout', on_retry=lambda: None)
        assert ov._visible is True
        ov.show_offline(on_retry=lambda: None)
        assert ov._visible is True
        sync_tree_empty_state(tree)
        assert ov._visible is True
        tree.insert('', 'end', values=('row1',))
        sync_tree_empty_state(tree)
        assert ov._visible is False
    finally:
        frame.destroy()

def test_all_button_variants_and_semantic_contrast_aa():
    import desktop.styles as st
    from desktop.views.button_helper import BUTTON_VARIANTS
    for name, spec in BUTTON_VARIANTS.items():
        for state, bg_k, fg_k in [('normal', 'bg', 'fg'), ('hover', 'hover', 'fg'), ('active', 'active_bg', 'active_fg')]:
            bg, fg = spec.get(bg_k), spec.get(fg_k)
            if bg and fg and str(bg).startswith('#') and str(fg).startswith('#'):
                assert _contrast_ratio(fg, bg) >= 4.5, f'{name}.{state} failed AA'
    for fg, bg in [
        (st.TEXT_MUTED, st.BG_INPUT_MUTED),
        (st.TEXT_PLACEHOLDER, st.BG_INPUT_MUTED),
        (st.COLOR_RED, st.BG_INPUT_MUTED),
        (st.TEXT_SUCCESS, st.BG_SUCCESS),
        (st.TEXT_WARNING, st.BG_WARNING),
        (st.TEXT_ERROR, st.BG_ERROR),
        (st.TEXT_INFO, st.BG_INFO),
        (st.COLOR_TEAL, st.BG_TEAL_TINT),
        (st.COLOR_PURPLE_VIBRANT, st.BG_INPUT_MUTED),
    ]:
        assert _contrast_ratio(fg, bg) >= 4.5, f'{fg} on {bg} failed AA'

def test_input_and_treeview_heights(tk_root_states):
    import tkinter as tk
    from tkinter import ttk
    import desktop.styles as st
    from desktop.design_system import FlatCardFrame
    fn = getattr(st, 'setup_ttk_styles', None) or getattr(st, 'apply_ttk_theme', None) or getattr(st, 'configure_ttk_styles', None)
    if fn:
        style = fn(tk_root_states)
    else:
        style = ttk.Style(tk_root_states)
    holder = tk.Frame(tk_root_states)
    try:
        e = ttk.Entry(holder)
        cb = ttk.Combobox(holder, values=['A', 'B'])
        e.pack()
        cb.pack()
        card = FlatCardFrame(holder)
        tk.Label(card, text='Baris 1').pack()
        tk.Label(card, text='Baris 2').pack()
        card.pack()
        holder.update_idletasks()
        assert abs(e.winfo_reqheight() - cb.winfo_reqheight()) <= 2
        assert e.winfo_reqheight() >= 26
        assert card.winfo_reqheight() >= 40
    finally:
        holder.destroy()

def test_global_keyboard_focus_ring_and_pos_shortcuts(tk_root_states):
    import tkinter as tk
    from pathlib import Path
    import desktop.styles as st
    st.apply_ttk_theme(tk_root_states)
    assert getattr(tk_root_states, '_tokoku_focus_ring_installed', False) is True
    holder = tk.Frame(tk_root_states)
    try:
        holder.pack()
        ent = tk.Entry(holder)
        ent.pack()
        from types import SimpleNamespace
        assert tk_root_states.bind_class('Entry', '<FocusIn>')
        on_in, on_out = tk_root_states._tokoku_focus_ring_handlers
        on_in(SimpleNamespace(widget=ent))
        assert int(ent.cget('highlightthickness')) == 2
        assert str(ent.cget('highlightcolor')).lower() == st.BORDER_FOCUS.lower()
        on_out(SimpleNamespace(widget=ent))
        assert int(ent.cget('highlightthickness')) == int(ent._orig_ht)
    finally:
        holder.destroy()
    pos_src = Path(r'D:\KANTOR\Python\TOKOKU\desktop\views\pos_view.py').read_text(encoding='utf-8')
    for key in ('<F1>', '<F2>', '<F4>', '<F5>', '<F12>', '<Escape>', '<Return>'):
        assert key in pos_src, f'POS shortcut {key} hilang'

def test_pos_view_layout_1366x768_no_clipping(tk_root_states):
    import tkinter as tk
    from unittest.mock import MagicMock
    import desktop.styles as st
    from desktop.views.pos_view import POSView
    st.apply_ttk_theme(tk_root_states)
    top = tk.Toplevel(tk_root_states)
    top.geometry('1366x768+0+0')
    top.minsize(1024, 600)
    api = MagicMock()
    api.get.return_value = []
    api.post.return_value = {}
    controller = MagicMock()
    controller.api = api
    controller.user = {'id': 1, 'username': 'kasir1', 'full_name': 'Kasir Uji', 'role': 'kasir', 'permissions': ['*']}
    controller.store_id = 1
    controller.active_shift = {'id': 1, 'status': 'OPEN', 'opening_cash': 500000}
    try:
        pos = POSView(top, controller)
        pos.pack(fill='both', expand=True)
        top.update()
        top.update_idletasks()
        vw, vh = top.winfo_width(), top.winfo_height()
        assert vw == 1366 and vh == 768
        clipped = []
        def _walk(w):
            if w.winfo_ismapped():
                rx = w.winfo_rootx() - top.winfo_rootx()
                ry = w.winfo_rooty() - top.winfo_rooty()
                if rx + w.winfo_width() > vw + 2 or ry + w.winfo_height() > vh + 2:
                    clipped.append((w.winfo_class(), rx, ry, w.winfo_width(), w.winfo_height()))
            for c in w.winfo_children():
                _walk(c)
        _walk(pos)
        assert clipped == [], f'Widget POS terpotong di 1366x768: {clipped[:5]}'
        for attr in ('ent_scan', 'cart_tree', 'ent_cash_paid', 'ent_customer'):
            w = getattr(pos, attr, None)
            assert w is not None and w.winfo_ismapped()
    finally:
        top.destroy()
