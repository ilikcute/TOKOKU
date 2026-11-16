"""
tests/test_m1_m6_m7_accessibility_and_layout.py

M1 — Warna tombol BUTTON_VARIANTS mencapai WCAG AA (≥ 4.5:1) untuk semua ukuran font.
M6 — _get_monitor_for_window tersedia dan centre_window tidak menggunakan raw
     winfo_screenwidth/winfo_screenheight secara langsung (sudah di-wrap).
M7 — Tabel-tabel lebar mempunyai xscrollcommand (scroll horizontal) di seluruh view yang disyaratkan.
"""
import pathlib
import pytest

# ---------------------------------------------------------------------------
# Shared helper: contrast ratio (sama dgn styles.py calculate_contrast_ratio)
# ---------------------------------------------------------------------------
def _lum(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    def adj(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * adj(r) + 0.7152 * adj(g) + 0.0722 * adj(b)

def contrast_ratio(fg: str, bg: str) -> float:
    lf, lb = _lum(fg), _lum(bg)
    lighter, darker = max(lf, lb), min(lf, lb)
    return (lighter + 0.05) / (darker + 0.05)


# ============================================================================
# M1 — WCAG AA Kontras Tombol
# ============================================================================
class TestM1ButtonContrast:
    """Semua variant tombol dengan teks berwarna harus >= 4.5:1 (WCAG AA)."""

    def _get_variants(self):
        from desktop.views.button_helper import BUTTON_VARIANTS
        return BUTTON_VARIANTS

    def test_primary_contrast(self):
        v = self._get_variants()["primary"]
        r = contrast_ratio(v["fg"], v["bg"])
        assert r >= 4.5, f"primary kontras {r:.2f}:1 < 4.5 (WCAG AA). bg={v['bg']}"

    def test_primary_hover_contrast(self):
        v = self._get_variants()["primary"]
        r = contrast_ratio(v["fg"], v["hover"])
        assert r >= 4.5, f"primary hover kontras {r:.2f}:1 < 4.5. hover={v['hover']}"

    def test_success_contrast(self):
        v = self._get_variants()["success"]
        r = contrast_ratio(v["fg"], v["bg"])
        assert r >= 4.5, f"success kontras {r:.2f}:1 < 4.5. bg={v['bg']}"

    def test_success_hover_contrast(self):
        v = self._get_variants()["success"]
        r = contrast_ratio(v["fg"], v["hover"])
        assert r >= 4.5, f"success hover kontras {r:.2f}:1 < 4.5. hover={v['hover']}"

    def test_warning_contrast(self):
        v = self._get_variants()["warning"]
        r = contrast_ratio(v["fg"], v["bg"])
        assert r >= 4.5, f"warning kontras {r:.2f}:1 < 4.5. bg={v['bg']}"

    def test_warning_hover_contrast(self):
        v = self._get_variants()["warning"]
        r = contrast_ratio(v["fg"], v["hover"])
        assert r >= 4.5, f"warning hover kontras {r:.2f}:1 < 4.5. hover={v['hover']}"

    def test_danger_contrast_unchanged(self):
        """danger (#dc2626) sudah AA — pastikan tidak rusak."""
        v = self._get_variants()["danger"]
        r = contrast_ratio(v["fg"], v["bg"])
        assert r >= 4.5, f"danger kontras {r:.2f}:1 < 4.5. bg={v['bg']}"

    def test_secondary_contrast_unchanged(self):
        v = self._get_variants()["secondary"]
        r = contrast_ratio(v["fg"], v["bg"])
        assert r >= 4.5, f"secondary kontras {r:.2f}:1 < 4.5. bg={v['bg']}"

    def test_outline_primary_contrast(self):
        """outline_primary: teks biru di atas putih — harus AA."""
        v = self._get_variants()["outline_primary"]
        r = contrast_ratio(v["fg"], v["bg"])
        assert r >= 4.5, f"outline_primary kontras {r:.2f}:1 < 4.5. fg={v['fg']}"

    def test_all_variants_have_wcag_aa(self):
        """Scan semua solid variant (non-outline) pastikan >= 4.5:1."""
        OUTLINE_VARIANTS = {"outline", "outline_primary", "outline_danger"}
        for name, v in self._get_variants().items():
            if name in OUTLINE_VARIANTS:
                continue
            r = contrast_ratio(v["fg"], v["bg"])
            assert r >= 4.5, (
                f"Variant '{name}': kontras fg={v['fg']} / bg={v['bg']} = {r:.2f}:1 < 4.5 (WCAG AA)"
            )

    def test_styles_color_blue_updated(self):
        """COLOR_BLUE di styles.py harus Sky-700 #0369a1 (AA), bukan #0284c7 (non-AA)."""
        from desktop.styles import COLOR_BLUE
        assert COLOR_BLUE == "#0369a1", (
            f"COLOR_BLUE seharusnya #0369a1 (Sky-700, 5.93:1), dapat {COLOR_BLUE}"
        )

    def test_styles_color_success_updated(self):
        """COLOR_SUCCESS harus Green-700 #15803d (AA 6.00:1)."""
        from desktop.styles import COLOR_SUCCESS
        assert COLOR_SUCCESS == "#15803d", (
            f"COLOR_SUCCESS seharusnya #15803d (Green-700), dapat {COLOR_SUCCESS}"
        )
        r = contrast_ratio("#ffffff", COLOR_SUCCESS)
        assert r >= 4.5, f"COLOR_SUCCESS kontras {r:.2f}:1 < 4.5"

    def test_styles_color_warning_updated(self):
        """COLOR_WARNING harus Amber-700 #b45309 (AA 5.02:1)."""
        from desktop.styles import COLOR_WARNING
        assert COLOR_WARNING == "#b45309", (
            f"COLOR_WARNING seharusnya #b45309 (Amber-700), dapat {COLOR_WARNING}"
        )
        r = contrast_ratio("#ffffff", COLOR_WARNING)
        assert r >= 4.5, f"COLOR_WARNING kontras {r:.2f}:1 < 4.5"


# ============================================================================
# M6 — center_window Multi-Monitor Aware
# ============================================================================
class TestM6MultiMonitorCenterWindow:

    def _get_src(self) -> str:
        return pathlib.Path("desktop/styles.py").read_text(encoding="utf-8")

    def test_get_monitor_for_window_exists(self):
        """_get_monitor_for_window harus tersedia di desktop.styles."""
        from desktop.styles import _get_monitor_for_window
        assert callable(_get_monitor_for_window)

    def test_center_window_does_not_call_screenwidth_directly(self):
        """
        Setelah refactor, center_window tidak boleh memanggil
        winfo_screenwidth()/winfo_screenheight() di badan utamanya secara langsung
        (hanya boleh ada di fallback _get_monitor_for_window).
        """
        src = self._get_src()
        lines = src.splitlines()
        in_center_window = False
        in_get_monitor = False
        violations = []
        for i, line in enumerate(lines, 1):
            if "def center_window(" in line:
                in_center_window = True
            if "def _get_monitor_for_window(" in line:
                in_get_monitor = True
            # Jika menemukan def lain (selain kedua fungsi di atas), keluar dari center_window
            if in_center_window and line.startswith("def ") and "center_window" not in line:
                in_center_window = False
            if in_center_window and not in_get_monitor:
                if "winfo_screenwidth()" in line or "winfo_screenheight()" in line:
                    violations.append(f"L{i}: {line.strip()}")
        assert not violations, (
            "center_window masih memanggil winfo_screenwidth/height secara langsung:\n"
            + "\n".join(violations)
        )

    def test_center_window_uses_get_monitor_helper(self):
        """center_window harus memanggil _get_monitor_for_window."""
        src = self._get_src()
        lines = src.splitlines()
        in_fn = False
        found = False
        for line in lines:
            if "def center_window(" in line:
                in_fn = True
            if in_fn and "_get_monitor_for_window" in line:
                found = True
                break
            if in_fn and line.startswith("def ") and "center_window" not in line:
                break
        assert found, "center_window harus memanggil _get_monitor_for_window(window)"

    def test_get_monitor_fallback_returns_4_tuple(self):
        """_get_monitor_for_window harus return tuple 4 elemen bahkan tanpa Tkinter window."""
        from desktop.styles import _get_monitor_for_window

        class MockWindow:
            def winfo_rootx(self): return 0
            def winfo_rooty(self): return 0
            def winfo_width(self): return 800
            def winfo_height(self): return 600
            def winfo_screenwidth(self): return 1920
            def winfo_screenheight(self): return 1080

        result = _get_monitor_for_window(MockWindow())
        assert isinstance(result, tuple) and len(result) == 4, (
            f"_get_monitor_for_window harus return (x, y, w, h), dapat: {result}"
        )
        _x, _y, w, h = result
        assert w > 0 and h > 0, f"Dimensi monitor harus positif, dapat: w={w} h={h}"

    def test_get_monitor_mon_x_mon_y_in_center_window(self):
        """center_window harus menggunakan _mon_x / _mon_y dalam kalkulasi posisi."""
        src = self._get_src()
        lines = src.splitlines()
        in_fn = False
        found_mon_x = False
        found_mon_y = False
        for line in lines:
            if "def center_window(" in line:
                in_fn = True
            if in_fn:
                if "_mon_x" in line:
                    found_mon_x = True
                if "_mon_y" in line:
                    found_mon_y = True
            if in_fn and line.startswith("def ") and "center_window" not in line:
                break
        assert found_mon_x and found_mon_y, (
            "center_window harus menggunakan _mon_x dan _mon_y (dari _get_monitor_for_window) "
            "dalam kalkulasi posisi final."
        )


# ============================================================================
# M7 — Scroll Horizontal Tabel Lebar
# ============================================================================
class TestM7HorizontalScrollTables:

    def _src(self, path: str) -> str:
        return pathlib.Path(path).read_text(encoding="utf-8")

    def _assert_horiz_scroll(self, filepath: str):
        src = self._src(filepath)
        assert "xscrollcommand" in src, (
            f"{filepath}: Tidak ada xscrollcommand — scroll horizontal belum diimplementasikan."
        )
        assert 'orient="horizontal"' in src or "orient='horizontal'" in src, (
            f"{filepath}: Tidak ada ttk.Scrollbar orient horizontal."
        )
        # Verifikasi pack-order di area sekitar xscrollcommand (±25 baris)
        lines = src.splitlines()
        xcmd_idx = next(
            (i for i, l in enumerate(lines) if "xscrollcommand" in l), None
        )
        assert xcmd_idx is not None, f"{filepath}: baris xscrollcommand tidak ditemukan"
        lo = max(0, xcmd_idx - 15)
        hi = min(len(lines), xcmd_idx + 20)
        snippet = "\n".join(lines[lo:hi])
        assert 'side="bottom"' in snippet or "side='bottom'" in snippet, (
            f"{filepath}: scroll_x.pack(side='bottom') tidak ditemukan dalam 35 baris "
            f"sekitar xscrollcommand (baris {xcmd_idx+1}).\nSnippet:\n{snippet}"
        )

    def test_pos_sales_return_horizontal_scroll(self):
        self._assert_horiz_scroll("desktop/views/pos_sales_return_view.py")

    def test_master_product_horizontal_scroll(self):
        self._assert_horiz_scroll("desktop/views/master_product_view.py")

    def test_report_stock_card_horizontal_scroll(self):
        self._assert_horiz_scroll("desktop/views/report_stock_card_view.py")

    def test_report_movement_summary_horizontal_scroll(self):
        self._assert_horiz_scroll("desktop/views/report_movement_summary_view.py")

    def test_pos_sales_return_columns_total_width_feasible(self):
        """Total lebar kolom pos_sales_return_view > 600px — perlu horizontal scroll."""
        src = self._src("desktop/views/pos_sales_return_view.py")
        import re
        widths = [int(m) for m in re.findall(r'\.column\([^)]+width=(\d+)', src)]
        total = sum(widths)
        assert total > 600, (
            f"Total lebar kolom {total}px — kalau < 600px scroll horizontal tidak diperlukan."
        )


# ============================================================================
# Regression: existing tests still compile
# ============================================================================
def test_button_helper_compiles():
    with open("desktop/views/button_helper.py", "r", encoding="utf-8") as f:
        compile(f.read(), "desktop/views/button_helper.py", "exec")

def test_styles_compiles():
    with open("desktop/styles.py", "r", encoding="utf-8") as f:
        compile(f.read(), "desktop/styles.py", "exec")

def test_pos_sales_return_compiles():
    with open("desktop/views/pos_sales_return_view.py", "r", encoding="utf-8") as f:
        compile(f.read(), "desktop/views/pos_sales_return_view.py", "exec")
