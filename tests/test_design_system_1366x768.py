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


def test_close_shift_modal_ui_ux_rules_and_scrollable_overflow(tk_root_states):
    from unittest.mock import MagicMock
    from desktop.views.shift_view import ShiftView

    styles.apply_ttk_theme(tk_root_states)

    # 1. ScrollableCardFrame wajib memunculkan scrollbar saat konten meluap
    dlg_ov = StandardModal(tk_root_states, title="Overflow Test", width=640, height=400, scrollable=True)
    try:
        for i in range(18):
            tk.Label(dlg_ov.card_container, text=f"Row {i}", pady=8).pack(fill="x")
        dlg_ov.update()
        dlg_ov.update_idletasks()
        assert dlg_ov.card_container.winfo_reqheight() > dlg_ov.card_container.canvas.winfo_height()
        assert dlg_ov.card_container._scrollbar_visible is True
    finally:
        dlg_ov.destroy()

    # 2. Modal Tutup Shift lintas hari di 1920x1080
    main_app = MagicMock()
    main_app.current_user = {"id": 99, "username": "admin", "role": "admin"}
    shift_data = {
        "id": 1,
        "shift_number": "Shift 1",
        "register_no": "POS-01",
        "cashier_name": "Kasir Uji",
        "user_id": 10,
        "is_cross_day": True,
        "days_open": 2,
        "start_date": "2026-12-24",
        "initial_cash_float": 100000,
        "total_cash_sales": 0,
        "other_incomes": 0,
        "expenses": 0,
        "cash_drops": 0,
        "expected_cash_drawer": 100000,
    }

    def _collect_widgets(w, cls_type):
        out = [w] if isinstance(w, cls_type) else []
        for c in w.winfo_children():
            out.extend(_collect_widgets(c, cls_type))
        return out

    host = tk.Frame(tk_root_states)
    view = ShiftView.__new__(ShiftView)
    tk.Frame.__init__(view, host)
    view.main_app = main_app
    with patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, 1920, 1080)), \
         patch.object(tk.Misc, "winfo_screenwidth", return_value=1920), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=1080), \
         patch("desktop.views.shift_view.api_client.close_shift") as mock_close_api:
        view.open_close_shift_dialog(target_shift=shift_data)
        modals = [w for w in view.winfo_children() if isinstance(w, StandardModal)]
        assert len(modals) == 1
        dlg = modals[0]
        try:
            dlg.update()
            dlg.update_idletasks()

            # Format tanggal Indonesia (bukan ISO mentah)
            all_texts = [lbl.cget("text") for lbl in _collect_widgets(dlg, tk.Label)]
            all_texts += [rb.cget("text") for rb in _collect_widgets(dlg, tk.Radiobutton)]
            assert any("24 Des 2026" in t for t in all_texts)
            assert not any("2026-12-24" in t for t in all_texts)

            # Urutan tombol footer: Batal di kiri, Primary di kanan
            btns = _collect_widgets(dlg.bottom_bar, UIButton)
            btn_cancel = next(b for b in btns if "Batal" in b.cget("text"))
            btn_close = next(b for b in btns if "Tutup Shift" in b.cget("text"))
            assert btn_close.variant_name == "primary"
            assert btn_cancel.winfo_rootx() < btn_close.winfo_rootx()

            # Input uang rata kanan + Sama Target memformat ribuan Indonesia
            entries = _collect_widgets(dlg.card_container, tk.Entry)
            assert len(entries) == 4  # actual, note, sup_user, sup_pwd
            ent_actual, ent_note, ent_sup_user, ent_sup_pwd = entries
            assert str(ent_actual.cget("justify")) == "right"

            btn_same = next(b for b in _collect_widgets(dlg.card_container, UIButton) if b.cget("text") == "Sama Target")
            btn_same.invoke()
            assert ent_actual.get() == "100.000"

            # Alasan wajib saat ada selisih kas
            ent_actual.delete(0, "end")
            ent_actual.insert(0, "90.000")
            ent_note.delete(0, "end")
            btn_close.invoke()
            dlg.update_idletasks()
            mock_close_api.assert_not_called()
            err_texts = [lbl.cget("text") for lbl in _collect_widgets(dlg.card_container, tk.Label)]
            assert any("Alasan selisih wajib diisi" in t for t in err_texts)

            # Seluruh 4 input terlihat utuh di dalam kanvas modal 1920x1080
            dlg.update()
            dlg.update_idletasks()
            cv = dlg.card_container.canvas
            cv_bottom = cv.winfo_rooty() + cv.winfo_height()
            for ent in (ent_actual, ent_note, ent_sup_user, ent_sup_pwd):
                assert ent.winfo_ismapped()
                assert ent.winfo_rooty() + ent.winfo_height() <= cv_bottom + 2
        finally:
            dlg.destroy()
            host.destroy()

    # 3. Mock 1366x768: modal ter-clamp aman & scrollbar muncul bila konten meluap
    host2 = tk.Frame(tk_root_states)
    view2 = ShiftView.__new__(ShiftView)
    tk.Frame.__init__(view2, host2)
    view2.main_app = main_app
    with patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, 1366, 768)), \
         patch.object(tk.Misc, "winfo_screenwidth", return_value=1366), \
         patch.object(tk.Misc, "winfo_screenheight", return_value=768):
        view2.open_close_shift_dialog(target_shift=shift_data)
        dlg2 = next(w for w in view2.winfo_children() if isinstance(w, StandardModal))
        try:
            dlg2.update()
            dlg2.update_idletasks()
            w_str, rest = dlg2.geometry().split("x", 1)
            h_str = rest.split("+", 1)[0]
            assert int(w_str) <= 1366 - styles.scale_dpi(40)
            assert int(h_str) <= 768 - styles.scale_dpi(85)
            if dlg2.card_container.winfo_reqheight() > dlg2.card_container.canvas.winfo_height() + 1:
                assert dlg2.card_container._scrollbar_visible is True
        finally:
            dlg2.destroy()
            host2.destroy()


def test_batch2_ui_ux_matrix(tk_root_states):
    import re
    from pathlib import Path
    from unittest.mock import MagicMock
    from desktop.views.payment_dialog import PaymentDialog
    from desktop.views.pos_view import POSView

    batch2_files = [
        "payment_dialog.py",
        "pos_sales_return_modal.py",
        "pos_sales_return_view.py",
        "customer_display_view.py",
        "closing_archive_view.py",
        "eom_view.py",
        "eod_view.py",
        "shift_view.py",
        "pos_view.py",
    ]
    base = Path(r"D:\KANTOR\Python\TOKOKU\desktop\views")
    for fn in batch2_files:
        text = (base / fn).read_text(encoding="utf-8")
        for idx, line in enumerate(text.splitlines(), 1):
            assert "LabelFrame" not in line, f"{fn}:{idx} masih memakai LabelFrame"
            assert not ("relief=" in line and "solid" in line), f"{fn}:{idx} masih memakai relief='solid'"
            assert "show_header=True" not in line and "BG_MODAL_HEADER" not in line, f"{fn}:{idx} masih memakai header band"
            assert not any(
                k in line for k in (
                    "create_btn_success", "create_btn_dark", "create_btn_warning",
                    'variant="success"', 'variant="warning"', 'variant="dark"',
                )
            ), f"{fn}:{idx} masih memakai varian tombol terlarang"
            assert not re.search(r"font\s*=\s*\([^\)]*,\s*[1-9][0-9]*", line), f"{fn}:{idx} memakai font positif"
            assert not any(ord(c) > 0x2600 for c in line), f"{fn}:{idx} mengandung emoji"
            assert not re.search(r"#[0-9a-fA-F]{6}\b", line), f"{fn}:{idx} mengandung hex hardcode"

    def _collect(w, cls_type):
        out = [w] if isinstance(w, cls_type) else []
        for c in w.winfo_children():
            out.extend(_collect(c, cls_type))
        return out

    styles.apply_ttk_theme(tk_root_states)
    orig_scale = styles.DPI_SCALE
    try:
        for scale in (1.0, 1.25):
            styles.DPI_SCALE = scale
            for vw, vh in ((1366, 768), (1920, 1080)):
                with patch.object(styles, "_get_monitor_for_window", return_value=(0, 0, vw, vh)), \
                     patch.object(tk.Misc, "winfo_screenwidth", return_value=vw), \
                     patch.object(tk.Misc, "winfo_screenheight", return_value=vh):
                    dlg = PaymentDialog(tk_root_states, grand_total=125000, on_checkout_callback=lambda *a: None)
                    try:
                        dlg.update()
                        dlg.update_idletasks()
                        assert dlg.header_frame is None
                        btns = _collect(dlg.bottom_bar, UIButton)
                        prim = [b for b in btns if b.variant_name == "primary"]
                        assert len(prim) == 1
                        btn_cancel = next(b for b in btns if "Batal" in b.cget("text"))
                        assert btn_cancel.winfo_rootx() < prim[0].winfo_rootx()
                        assert dlg.ent_pay_amount.winfo_ismapped()
                    finally:
                        dlg.destroy()

        styles.DPI_SCALE = 1.0
        top = tk.Toplevel(tk_root_states)
        top.geometry("1366x768+0+0")
        ctrl = MagicMock()
        ctrl.api = MagicMock()
        ctrl.user = {"id": 1, "username": "kasir1", "full_name": "Kasir Uji", "role": "kasir", "permissions": ["*"]}
        ctrl.store_id = 1
        ctrl.active_shift = {"id": 1, "status": "OPEN", "opening_cash": 500000}
        try:
            pos = POSView(top, ctrl)
            pos.pack(fill="both", expand=True)
            top.update()
            top.update_idletasks()
            assert pos.ent_scan.winfo_height() >= 48
        finally:
            top.destroy()
    finally:
        styles.DPI_SCALE = orig_scale
