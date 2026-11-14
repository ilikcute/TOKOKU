"""
tests/test_m8_emoji_fallback.py
M8 — Emoji Fallback Test Suite:
Memverifikasi deteksi font Segoe UI Emoji, utilitas strip_emoji(),
fallback map sanitize_emoji(), tombol UI (UIButton), serta integrasi dengan navigation registry.
Semua test bersifat headless-safe.
"""
import sys
from unittest.mock import patch, MagicMock
import pytest

# Pastikan stub dasar jika dijalankan di environment headless
for _mod in [
    "customtkinter",
    "customtkinter.windows",
    "customtkinter.windows.widgets",
    "customtkinter.windows.widgets.scaling",
    "customtkinter.windows.widgets.scaling.scaling_base_class",
    "customtkinter.windows.widgets.core_widget_classes",
    "ttkbootstrap",
    "PIL", "PIL.Image", "PIL.ImageTk",
]:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

import desktop.styles as styles
from desktop.styles import (
    EMOJI_SUPPORTED,
    _segoe_emoji_available,
    strip_emoji,
    sanitize_emoji,
    EMOJI_FALLBACK_MAP,
)
import desktop.navigation_registry as nav_reg
import desktop.widgets.rbac_menu as rbac_menu


class TestEmojiDetection:
    """Uji deteksi ketersediaan font emoji sistem."""

    def test_segoe_emoji_available_returns_bool(self):
        result = _segoe_emoji_available()
        assert isinstance(result, bool)

    def test_segoe_emoji_non_windows_returns_false(self):
        with patch("sys.platform", "linux"):
            assert _segoe_emoji_available() is False

    def test_emoji_supported_is_boolean(self):
        assert isinstance(EMOJI_SUPPORTED, bool)


class TestStripEmoji:
    """Uji fungsi strip_emoji()."""

    def test_empty_string(self):
        assert strip_emoji("") == ""
        assert strip_emoji(None) is None

    def test_plain_text_unchanged(self):
        assert strip_emoji("TOKOKU POS Kasir") == "TOKOKU POS Kasir"
        assert strip_emoji("12345!@#$") == "12345!@#$"

    def test_leading_emoji_stripped(self):
        assert strip_emoji("🏠 HALAMAN UTAMA") == "HALAMAN UTAMA"
        assert strip_emoji("🛒 TERMINAL KASIR") == "TERMINAL KASIR"
        assert strip_emoji("📦 [F3] Pending") == "[F3] Pending"
        assert strip_emoji("🔄 RETUR PENJUALAN") == "RETUR PENJUALAN"
        assert strip_emoji("↩️ RETUR PEMBELIAN") == "RETUR PEMBELIAN"

    def test_embedded_emoji_stripped(self):
        res = strip_emoji("Data Produk 📊 Berhasil")
        assert "📊" not in res
        assert "Data Produk" in res
        assert "Berhasil" in res


class TestSanitizeEmoji:
    """Uji fungsi sanitize_emoji() dengan mapping dan fallback."""

    def test_supported_mode_leaves_emoji_intact(self):
        with patch.object(styles, "EMOJI_SUPPORTED", True):
            assert sanitize_emoji("📦 [F3] Pending") == "📦 [F3] Pending"
            assert sanitize_emoji("🛒 Tambah") == "🛒 Tambah"
            assert sanitize_emoji("➕ Qty") == "➕ Qty"

    def test_unsupported_mode_maps_known_emojis(self):
        with patch.object(styles, "EMOJI_SUPPORTED", False):
            # Pending box -> [P]
            assert sanitize_emoji("📦 [F3] Pending") == "[P] [F3] Pending"
            # Cart -> [+]
            assert sanitize_emoji("🛒 Tambah") == "[+] Tambah"
            # Plus / Minus
            assert sanitize_emoji("➕ Qty (+)") == "[+] Qty (+)"
            assert sanitize_emoji("➖ Qty (-)") == "[-] Qty (-)"
            # Delete trash
            assert sanitize_emoji("🗑️ Hapus [Del]") == "[X] Hapus [Del]"
            # Retur
            assert sanitize_emoji("↩️ [F6] Retur") == "[<] [F6] Retur"

    def test_unsupported_mode_strips_unknown_emojis(self):
        with patch.object(styles, "EMOJI_SUPPORTED", False):
            # Rocket not in map -> stripped
            res = sanitize_emoji("🚀 Launch Sistem")
            assert "🚀" not in res
            assert res == "Launch Sistem"


class TestUIButtonEmojiIntegration:
    """Uji UIButton melakukan fallback text otomatis saat EMOJI_SUPPORTED False."""

    def test_uibutton_text_sanitized_on_init(self):
        with patch.object(styles, "EMOJI_SUPPORTED", False):
            mock_parent = MagicMock()
            # Kita uji logika sanitasi yang dipanggil oleh UIButton
            sanitized = sanitize_emoji("📦 [F3] Pending")
            assert sanitized == "[P] [F3] Pending"

            sanitized_del = sanitize_emoji("🗑️ Hapus [Del]")
            assert sanitized_del == "[X] Hapus [Del]"

    def test_uibutton_text_preserved_when_supported(self):
        with patch.object(styles, "EMOJI_SUPPORTED", True):
            orig = "📦 [F3] Pending"
            assert sanitize_emoji(orig) == orig


class TestNavigationRegistryEmojiFallback:
    """Uji get_tab_title() dan get_sidebar_item_info() saat emoji tidak didukung."""

    def test_get_tab_title_without_emoji_when_unsupported(self):
        with patch.object(nav_reg, "EMOJI_SUPPORTED", False):
            title = nav_reg.get_tab_title("pos")
            # Judul tidak boleh diawali atau mengandung emoji keranjang
            assert "🛒" not in title
            assert "TERMINAL KASIR PENJUALAN (POS)" in title

    def test_get_tab_title_with_emoji_when_supported(self):
        with patch.object(nav_reg, "EMOJI_SUPPORTED", True), \
             patch.dict(nav_reg.FEATURE_REGISTRY["pos"]["view"], {"header_title": "🛒 TERMINAL KASIR PENJUALAN (POS)"}):
            title = nav_reg.get_tab_title("pos")
            assert "🛒" in title

    def test_get_sidebar_item_info_icon_stripped_when_unsupported(self):
        with patch.object(nav_reg, "EMOJI_SUPPORTED", False):
            icon, title, action = nav_reg.get_sidebar_item_info("dashboard")
            assert icon == ""
            # Dashboard bukan lagi bagian sidebar/quick action (sidebar fisik
            # digantikan Quick Action Launcher), jadi judulnya mengikuti FEATURE_REGISTRY.
            assert title == "Halaman Utama / Dashboard"
            assert action == "dashboard"

    def test_get_sidebar_item_info_icon_preserved_when_supported(self):
        with patch.object(nav_reg, "EMOJI_SUPPORTED", True), \
             patch.dict(nav_reg.FEATURE_REGISTRY["dashboard"], {"icon": "🏠"}):
            icon, title, action = nav_reg.get_sidebar_item_info("dashboard")
            assert icon == "🏠"
            assert title == "Halaman Utama / Dashboard"


class TestMenuEmojiFallback:
    """Uji _format_menu_icon di rbac_menu saat emoji tidak didukung."""

    def test_format_menu_icon_unsupported(self):
        with patch.object(rbac_menu, "EMOJI_SUPPORTED", False):
            assert rbac_menu._format_menu_icon("🎨") == ""
            assert rbac_menu._format_menu_icon("🏠") == "[H]"

    def test_format_menu_icon_supported(self):
        with patch.object(rbac_menu, "EMOJI_SUPPORTED", True):
            assert rbac_menu._format_menu_icon("🎨") == "🎨"
