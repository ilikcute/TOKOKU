import os
import sys
import unittest
import tkinter as tk
from tkinter import ttk, font as tkfont
import customtkinter as ctk

from desktop.styles import (
    get_system_dpi_scale,
    scale_dpi,
    DPI_SCALE,
    _safe_apply_widget_scaling,
    _safe_apply_font_scaling,
)
from desktop.views.modal_helper import StandardModal

class TestDPIScalingConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
            cls.root.withdraw()
        except Exception:
            cls.root = None

    @classmethod
    def tearDownClass(cls):
        if cls.root:
            try:
                cls.root.destroy()
            except Exception:
                pass

    def test_dpi_scale_detection(self):
        """DPI scale harus berupa float valid >= 1.0."""
        scale = get_system_dpi_scale()
        self.assertIsInstance(scale, float)
        self.assertGreaterEqual(scale, 1.0)
        self.assertEqual(scale, DPI_SCALE)

    def test_scale_dpi_function(self):
        """scale_dpi harus selalu menghasilkan integer hasil pembulatan."""
        res_int = scale_dpi(100)
        self.assertIsInstance(res_int, int)
        self.assertEqual(res_int, int(round(100 * DPI_SCALE)))

        res_float = scale_dpi(45.5)
        self.assertIsInstance(res_float, int)
        self.assertEqual(res_float, int(round(45.5 * DPI_SCALE)))

    def test_safe_apply_widget_scaling_returns_integer(self):
        """
        _safe_apply_widget_scaling harus membulatkan float ke integer
        untuk mencegah 'bad screen distance' pada Tkinter Windows.
        """
        dummy = ctk.CTkButton(self.root) if self.root else None
        if dummy:
            # Uji input pecahan yang sering memicu bug '18.75' pada 125% DPI
            res = dummy._apply_widget_scaling(15)
            self.assertIsInstance(res, int)

    def test_ctk_font_scaling_converts_points_to_pixels(self):
        """
        CustomTkinter memperlakukan ukuran tuple sebagai piksel negatif (-size).
        Patch _safe_apply_font_scaling harus mengonversi ukuran point positif (pt * 96/72 * scale)
        ke piksel agar seragam 1:1 dengan font Tkinter native.
        """
        class DummyCTk:
            _widget_scaling = DPI_SCALE

        obj = DummyCTk()
        scaled_font = _safe_apply_font_scaling(obj, ("Segoe UI", 11, "bold"))
        self.assertEqual(scaled_font[0], "Segoe UI")
        # Ukuran harus berupa bilangan bulat negatif (piksel)
        self.assertIsInstance(scaled_font[1], int)
        self.assertLess(scaled_font[1], 0)
        expected_px = -abs(int(round(11 * (96.0 / 72.0) * DPI_SCALE)))
        self.assertEqual(scaled_font[1], expected_px)

    def test_standard_modal_dimensions_scaled(self):
        """StandardModal harus menskalakan width & height menggunakan scale_dpi."""
        if not self.root:
            self.skipTest("Tkinter root display tidak tersedia")

        modal = StandardModal(self.root, title="Test Modal", width=600, height=500)
        try:
            expected_w = scale_dpi(600)
            expected_h = scale_dpi(500)
            # Karena ada screen bounds protection, width/height minimal mendekati atau sama
            self.assertGreaterEqual(modal.modal_width, min(expected_w, scale_dpi(480)))
            self.assertGreaterEqual(modal.modal_height, min(expected_h, scale_dpi(360)))
        finally:
            modal.destroy()

if __name__ == "__main__":
    unittest.main()
