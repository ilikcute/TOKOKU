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
    assert spacing.nested_radius(12, 16) == 4  # clamp agar tidak pernah minus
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
    # Tidak ada pure white #ffffff pada surface utama & tidak ada pure black #000000 pada teks
    for surf in (
        styles.BG_APP_CANVAS, styles.BG_HEADER_WHITE, styles.BG_SURFACE_CARD,
        styles.BG_MODAL_CARD, styles.BG_INPUT_FIELD, styles.BG_ROW_ODD,
    ):
        assert surf.lower() != "#ffffff", f"Surface {surf} masih pure white"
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
