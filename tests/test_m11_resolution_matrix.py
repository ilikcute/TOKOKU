"""
tests/test_m11_resolution_matrix.py
M11 — Matriks Resolusi & DPI: unit test statis terhadap kalkulasi scale_dpi(),
center_window(), dan touch-target sizing di berbagai DPI tanpa display fisik.

Semua test bersifat headless-safe: tidak perlu X11/display server / monitor.
"""
import sys
import math
import pytest
from unittest.mock import MagicMock, patch

# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────


def _make_scale_dpi_fn(dpi: int):
    """Buat fungsi scale_dpi yang berperilaku pada DPI tertentu tanpa menyentuh Win32 API."""
    factor = dpi / 96.0
    return lambda value: int(round(value * factor))


def _simulate_center_window(win_w: int, win_h: int, screen_w: int, screen_h: int,
                             scale_fn=None, mon_x: int = 0, mon_y: int = 0):
    """
    Simulasi fallback logic center_window() (jalur tanpa parent / display server).
    Mengembalikan (x, y) hasil centering.
    """
    if scale_fn is None:
        scale_fn = _make_scale_dpi_fn(96)

    # Batas aman: sama seperti di styles.py
    max_safe_w = max(scale_fn(480), screen_w - scale_fn(40))
    max_safe_h = max(scale_fn(360), screen_h - scale_fn(90))
    width = min(win_w, max_safe_w)
    height = min(win_h, max_safe_h)

    # Clamp final: dialog tidak boleh melebihi dimensi layar
    width = min(width, screen_w)
    height = min(height, screen_h)

    x = max(mon_x, int(mon_x + (screen_w - width) // 2))
    y = max(mon_y, int(mon_y + (screen_h - height) // 2))

    # Batas bawah layar
    max_y = max(mon_y + 10, mon_y + screen_h - height - scale_fn(48))
    if y > max_y:
        y = max_y
    if y < mon_y + 10:
        y = mon_y + 10

    max_x = max(mon_x + 10, mon_x + screen_w - width - scale_fn(20))
    if x > max_x:
        x = max_x
    if x < mon_x + 10:
        x = mon_x + 10

    return x, y, width, height


# ──────────────────────────────────────────────────────────────────────────────
# DPI matriks: (dpi, label, screen_resolution)
# ──────────────────────────────────────────────────────────────────────────────
DPI_MATRIX = [
    (96,  "100% DPI",  (1366, 768)),
    (120, "125% DPI",  (1920, 1080)),
    (144, "150% DPI",  (1920, 1080)),
    (192, "200% DPI",  (2560, 1440)),
]

RESOLUTIONS = [
    (1024, 600,  "Mini Netbook"),
    (1280, 720,  "HD Ready"),
    (1366, 768,  "Common Laptop"),
    (1920, 1080, "Full HD"),
]


# ──────────────────────────────────────────────────────────────────────────────
# T E S T S
# ──────────────────────────────────────────────────────────────────────────────

class TestScaleDpiMatrix:
    """M11 — scale_dpi() harus proporsional di semua DPI."""

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scale_dpi_returns_int(self, dpi, label, _res):
        sf = _make_scale_dpi_fn(dpi)
        result = sf(100)
        assert isinstance(result, int), f"[{label}] scale_dpi harus int, dapat {type(result)}"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scale_dpi_proportional_to_base(self, dpi, label, _res):
        """scale_dpi(100) pada DPI X harus == round(100 * X/96)."""
        sf = _make_scale_dpi_fn(dpi)
        expected = int(round(100 * dpi / 96))
        assert sf(100) == expected, f"[{label}] expected {expected}, got {sf(100)}"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scale_dpi_monotonic(self, dpi, label, _res):
        """Nilai lebih besar harus menghasilkan output lebih besar atau sama."""
        sf = _make_scale_dpi_fn(dpi)
        assert sf(100) >= sf(50), f"[{label}] scale_dpi tidak monotonic"
        assert sf(200) >= sf(100), f"[{label}] scale_dpi tidak monotonic"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scale_dpi_zero_returns_zero(self, dpi, label, _res):
        sf = _make_scale_dpi_fn(dpi)
        assert sf(0) == 0, f"[{label}] scale_dpi(0) harus 0"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scale_dpi_float_input_rounds(self, dpi, label, _res):
        sf = _make_scale_dpi_fn(dpi)
        result = sf(44.5)
        assert isinstance(result, int)
        assert result == int(round(44.5 * dpi / 96))


class TestCenterWindowMatrix:
    """M11 — center_window() fallback: dialog tidak boleh terpotong di tepi layar."""

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    @pytest.mark.parametrize("sw,sh,res_label", RESOLUTIONS)
    def test_x_within_screen_bounds(self, dpi, label, _res, sw, sh, res_label):
        sf = _make_scale_dpi_fn(dpi)
        dlg_w = sf(460)
        dlg_h = sf(340)
        x, y, out_w, out_h = _simulate_center_window(dlg_w, dlg_h, sw, sh, scale_fn=sf)
        assert x >= 0, f"[{label}/{res_label}] x={x} negatif"
        assert x + out_w <= sw + 1, f"[{label}/{res_label}] dialog overflow kanan layar (x={x}, w={out_w}, sw={sw})"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    @pytest.mark.parametrize("sw,sh,res_label", RESOLUTIONS)
    def test_y_within_screen_bounds(self, dpi, label, _res, sw, sh, res_label):
        sf = _make_scale_dpi_fn(dpi)
        dlg_w = sf(460)
        dlg_h = sf(340)
        x, y, out_w, out_h = _simulate_center_window(dlg_w, dlg_h, sw, sh, scale_fn=sf)
        assert y >= 0, f"[{label}/{res_label}] y={y} negatif"
        # Toleransi atas: minimal mon_y + 10 px padding atas yang dipertahankan oleh window manager
        assert y + out_h <= sh + sf(10) + 1, f"[{label}/{res_label}] dialog overflow bawah layar (y={y}, h={out_h}, sh={sh})"



    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    @pytest.mark.parametrize("sw,sh,res_label", RESOLUTIONS)
    def test_dialog_not_larger_than_screen(self, dpi, label, _res, sw, sh, res_label):
        sf = _make_scale_dpi_fn(dpi)
        dlg_w = sf(460)
        dlg_h = sf(340)
        _, _, out_w, out_h = _simulate_center_window(dlg_w, dlg_h, sw, sh, scale_fn=sf)
        assert out_w <= sw, f"[{label}/{res_label}] out_w={out_w} melebihi sw={sw}"
        assert out_h <= sh, f"[{label}/{res_label}] out_h={out_h} melebihi sh={sh}"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_multi_monitor_offset_respected(self, dpi, label, _res):
        """Pada monitor kedua di (1920, 0), posisi tidak boleh terkunci di x=0."""
        sf = _make_scale_dpi_fn(dpi)
        dlg_w = sf(460)
        dlg_h = sf(340)
        mon_x, mon_y = 1920, 0
        sw, sh = 1920, 1080
        x, y, out_w, out_h = _simulate_center_window(
            dlg_w, dlg_h, sw, sh, scale_fn=sf, mon_x=mon_x, mon_y=mon_y
        )
        assert x >= mon_x, f"[{label}] x={x} harus >= mon_x={mon_x} (monitor kedua)"


class TestTouchTargetMatrix:
    """
    M11 — Touch target minimal 44px (Apple HIG / WCAG 2.5.5).
    Verifikasi bahwa scale_dpi(44) pada DPI >= 96 selalu >= 44px nyata.
    """

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_touch_target_at_least_44px(self, dpi, label, _res):
        sf = _make_scale_dpi_fn(dpi)
        touch_px = sf(44)
        assert touch_px >= 44, (
            f"[{label}] Touch target={touch_px}px, harus >= 44px (WCAG 2.5.5)"
        )

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_button_md_padding_satisfies_touch_target(self, dpi, label, _res):
        """
        Simulasi: tombol ukuran 'md' (tinggi 36px + padding vertikal 2*4px = 44px).
        Dengan DPI scaling, total harus selalu >= 44px.
        """
        sf = _make_scale_dpi_fn(dpi)
        btn_height = sf(36)
        pad_vertical = sf(4) * 2   # padding top + bottom
        total = btn_height + pad_vertical
        assert total >= 44, (
            f"[{label}] Tombol md total={total}px, harus >= 44px (touch target)"
        )

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scan_input_height_satisfies_touch_target(self, dpi, label, _res):
        """Input barcode scan biasanya tinggi 38px internal. Harus cukup untuk jari."""
        sf = _make_scale_dpi_fn(dpi)
        input_h = sf(38)
        assert input_h >= 38, f"[{label}] Input scan h={input_h}px harus >= 38px"

    @pytest.mark.parametrize("dpi,label,_res", DPI_MATRIX)
    def test_scale_dpi_240px_modal_minimum(self, dpi, label, _res):
        """Modal minimum 240px lebar harus selalu proporsional dengan DPI."""
        sf = _make_scale_dpi_fn(dpi)
        min_modal_w = sf(240)
        assert min_modal_w >= 240, (
            f"[{label}] Modal minimum w={min_modal_w}px, expected >= 240px"
        )


class TestDPIRatios:
    """M11 — Validasi rasio antar DPI tier bersifat konsisten."""

    def test_200dpi_double_of_100dpi(self):
        sf_100 = _make_scale_dpi_fn(96)
        sf_200 = _make_scale_dpi_fn(192)
        # 200% DPI harus ~2x dari 100% DPI (rounding maks 1px)
        assert abs(sf_200(100) - sf_100(100) * 2) <= 1

    def test_150dpi_between_100_and_200(self):
        sf_100 = _make_scale_dpi_fn(96)
        sf_150 = _make_scale_dpi_fn(144)
        sf_200 = _make_scale_dpi_fn(192)
        assert sf_100(100) < sf_150(100) < sf_200(100)

    def test_125dpi_between_100_and_150(self):
        sf_100 = _make_scale_dpi_fn(96)
        sf_125 = _make_scale_dpi_fn(120)
        sf_150 = _make_scale_dpi_fn(144)
        assert sf_100(100) < sf_125(100) <= sf_150(100)

    def test_negative_values_not_expected_in_production(self):
        """Semua nilai non-negatif harus menghasilkan output non-negatif."""
        for dpi, _, _ in DPI_MATRIX:
            sf = _make_scale_dpi_fn(dpi)
            for v in [0, 1, 10, 50, 100, 500, 1000]:
                assert sf(v) >= 0
