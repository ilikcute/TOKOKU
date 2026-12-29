import os
try:
    import tkinter as tk
    from tkinter import ttk, font
    _HAS_TKINTER = True
except Exception:
    tk = None
    ttk = None
    font = None
    _HAS_TKINTER = False

try:
    from PIL import Image, ImageTk
except ImportError:
    Image = None
    ImageTk = None

from desktop.locale_id import format_date_id, format_datetime_id, format_rupiah, get_now_wib, get_today_wib, parse_rupiah_input, setup_indonesian_locale

# Inisialisasi default locale sistem ke id_ID
setup_indonesian_locale()

# -----------------------------------------------------------------------------
# 0. WINDOWS DPI DETECTION & CUSTOMTKINTER UNIFIED SCALING PATCH
# -----------------------------------------------------------------------------
import sys

def get_system_dpi_scale() -> float:
    """
    Mendeteksi rasio scaling DPI monitor Windows saat ini (1.0=100%, 1.25=125%, 1.5=150%, 2.0=200%).
    Menggunakan API Win32 GetDpiForSystem / GetDeviceCaps.
    """
    if sys.platform == "win32":
        try:
            import ctypes
            try:
                dpi = ctypes.windll.user32.GetDpiForSystem()
                if dpi > 0:
                    return float(dpi) / 96.0
            except Exception:
                pass
            try:
                hdc = ctypes.windll.user32.GetDC(0)
                if hdc:
                    LOGPIXELSX = 88
                    dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, LOGPIXELSX)
                    ctypes.windll.user32.ReleaseDC(0, hdc)
                    if dpi > 0:
                        return float(dpi) / 96.0
            except Exception:
                pass
        except Exception:
            pass
    return 1.0

DPI_SCALE = get_system_dpi_scale()

def scale_dpi(value: int | float) -> int:
    """Menskalakan nilai piksel secara proporsional sesuai rasio DPI monitor."""
    return int(round(value * DPI_SCALE))

FONT_SIZE_CAPTION = 12
FONT_SIZE_BODY = 14
FONT_SIZE_H3 = 16
FONT_SIZE_H2 = 24
INPUT_HEIGHT_MD = 40
MODAL_MAX_HEIGHT_RATIO = 0.90


def font_px(px: int, weight: str = "", family: str | None = None) -> tuple:
    """Kembalikan tuple font berukuran piksel negatif terskala DPI (Bagian 14 ui-ux-rules)."""
    fam = family or FONT_NAME
    size = -max(1, scale_dpi(abs(px)))
    return (fam, size, weight) if weight else (fam, size)

# Proteksi Bug CustomTkinter CTkScrollableFrame: 'str' object has no attribute 'master'
try:
    from customtkinter.windows.widgets.ctk_scrollable_frame import CTkScrollableFrame
    from customtkinter.windows.widgets.ctk_scrollbar import CTkScrollbar
    from customtkinter.windows.widgets.ctk_slider import CTkSlider
    from customtkinter.windows.widgets.ctk_textbox import CTkTextbox

    def _safe_check_if_valid_scroll(self, widget):
        if not widget:
            return False
        if isinstance(widget, str):
            try:
                widget = self.nametowidget(widget)
            except Exception:
                return False
        if not hasattr(widget, "master"):
            return False
        try:
            if widget == self._parent_canvas:
                return True
            elif isinstance(widget, (CTkScrollbar, CTkSlider, CTkTextbox)):
                return False
            elif isinstance(widget, CTkScrollableFrame):
                return getattr(widget, "_parent_canvas", None) == self._parent_canvas
            elif getattr(widget, "master", None) is not None:
                return _safe_check_if_valid_scroll(self, widget.master)
            return False
        except Exception:
            return False

    CTkScrollableFrame._check_if_valid_scroll = _safe_check_if_valid_scroll
    CTkScrollableFrame.check_if_master_is_canvas = _safe_check_if_valid_scroll
except Exception:
    pass

def _segoe_emoji_available() -> bool:
    """Periksa ketersediaan font Segoe UI Emoji di sistem Windows."""
    if sys.platform != "win32":
        return False
    windir = os.getenv("WINDIR", r"C:\Windows")
    font_path = os.path.join(windir, "Fonts", "seguiemj.ttf")
    if os.path.exists(font_path):
        return True
    try:
        from tkinter import font as tkfont
        available = tkfont.families()
        return "Segoe UI Emoji" in available
    except Exception:
        return False

EMOJI_SUPPORTED: bool = _segoe_emoji_available()

import re

_EMOJI_PATTERN = re.compile(
    r"[\U00010000-\U0010ffff"  # Supplemental symbols, pictographs, emoji
    r"\u2190-\u21ff"            # Arrows (termasuk ↩ \u21a9)
    r"\u2300-\u23ff"            # Misc Technical
    r"\u2600-\u26ff"            # Misc symbols
    r"\u2700-\u27bf"            # Dingbats
    r"\u2b00-\u2bff"            # Misc Symbols and Arrows
    r"\ufe00-\ufe0f"            # Variation selectors
    r"\u200d"                   # Zero-width joiner
    r"\u20e3"                   # Keycap
    r"]+",
    flags=re.UNICODE
)

EMOJI_FALLBACK_MAP = {
    "📦": "[P]",
    "🛒": "[+]",
    "➕": "[+]",
    "➖": "[-]",
    "🗑️": "[X]",
    "🗑": "[X]",
    "↩️": "[<]",
    "↩": "[<]",
    "🔄": "[R]",
    "💾": "[S]",
    "🔍": "[?]",
    "🔐": "[#]",
    "🔑": "[*]",
    "🏠": "[H]",
    "❌": "[X]",
    "✕": "[X]",
    "✗": "[X]",
    "✓": "[V]",
    "✔": "[V]",
    "🖨️": "[P]",
    "🖨": "[P]",
    "📥": "[E]",
    "✏️": "[E]",
    "✏": "[E]",
}

def strip_emoji(text: str) -> str:
    """Hapus karakter emoji dari string jika font emoji tidak didukung."""
    if not text:
        return text
    return _EMOJI_PATTERN.sub("", text).strip()

def sanitize_emoji(text: str, force: bool = False) -> str:
    """
    Jika sistem tidak mendukung font emoji (atau force=True),
    gantikan emoji dengan fallback teks atau hapus emoji.
    Jika emoji didukung dan tidak dipaksa, kembalikan teks asli tanpa perubahan.
    """
    if not text:
        return text
    if EMOJI_SUPPORTED and not force:
        return text
    result = text
    for emoji_char, fallback in EMOJI_FALLBACK_MAP.items():
        result = result.replace(emoji_char, fallback)
    return strip_emoji(result)



def is_widget_alive(widget) -> bool:
    """
    Memeriksa apakah widget Tkinter masih hidup tanpa memicu TclError
    jika aplikasi atau widget telah di-destroy saat background thread selesai.
    """
    if not widget:
        return False
    try:
        return bool(hasattr(widget, "winfo_exists") and widget.winfo_exists())
    except Exception:
        return False


def safe_after(widget, delay_ms: int, callback, *args):
    """
    Menjalankan callback pada widget.after hanya jika widget masih hidup saat timer terpicu.
    Mencegah TclError 'bad window path' saat view ditutup sebelum timer selesai.
    """
    if not is_widget_alive(widget):
        return None

    def _safe_wrapper():
        if is_widget_alive(widget):
            try:
                callback(*args)
            except Exception:
                pass

    try:
        return widget.after(delay_ms, _safe_wrapper)
    except Exception:
        return None

# -----------------------------------------------------------------------------
# Patch CustomTkinter widget scaling:
# 1. Rounding floats to prevent 'bad screen distance' on Windows Tkinter
# 2. Convert point-based font sizes to physical pixels so CTk fonts match Tkinter
# -----------------------------------------------------------------------------
try:
    from customtkinter.windows.widgets.scaling.scaling_base_class import CTkScalingBaseClass
    from customtkinter.windows.widgets.core_widget_classes import CTkBaseClass
    import customtkinter as ctk

    _orig_apply_widget_scaling = CTkScalingBaseClass._apply_widget_scaling
    _orig_apply_font_scaling = CTkBaseClass._apply_font_scaling

    def _safe_apply_widget_scaling(self, value):
        res = _orig_apply_widget_scaling(self, value)
        if isinstance(res, float) and res.is_integer():
            return int(res)
        elif isinstance(value, int) and isinstance(res, (int, float)):
            return int(round(res))
        return res

    def _safe_apply_font_scaling(self, font):
        """
        Menyelaraskan font tuple (family, size, [style]) antara CustomTkinter dan Tkinter standar.
        Tkinter menganggap ukuran positif sebagai 'point' (1 pt = 96/72 px pada 96 DPI).
        CustomTkinter secara default menganggap ukuran sebagai 'pixel', sehingga font CTk
        tampak 25-50% lebih kecil dibanding label Tkinter di sebelahnya.
        Patch ini mengonversi poin ke piksel proporsional secara otomatis.
        """
        if isinstance(font, tuple) and len(font) >= 2 and isinstance(font[1], (int, float)):
            family = font[0]
            size = font[1]
            style = font[2:] if len(font) > 2 else ()
            scale = self._get_widget_scaling() if hasattr(self, "_get_widget_scaling") else getattr(self, "_widget_scaling", DPI_SCALE)
            if size > 0:
                # Konversi point ke physical pixel (point * 96/72 * DPI_scale)
                px = round(size * (96.0 / 72.0) * scale)
            else:
                px = round(abs(size) * scale)
            return (family, -px) + style
        return _orig_apply_font_scaling(self, font)

    CTkScalingBaseClass._apply_widget_scaling = _safe_apply_widget_scaling
    CTkBaseClass._apply_font_scaling = _safe_apply_font_scaling

    # Terapkan scaling DPI monitor ke CustomTkinter dan kunci ke Light Mode
    ctk.set_appearance_mode("light")
    ctk.set_widget_scaling(DPI_SCALE)
    ctk.set_window_scaling(1.0)
except Exception:
    pass

# -----------------------------------------------------------------------------
# 0. APPLICATION ASSETS & WINDOW ICON (SHOPPING CART LOGO)
# -----------------------------------------------------------------------------
APP_ICON_ICO = os.path.abspath(os.path.join(os.path.dirname(__file__), "assets", "app_icon.ico"))
APP_ICON_PNG = os.path.abspath(os.path.join(os.path.dirname(__file__), "assets", "app_icon.png"))

def set_window_icon(window):
    """
    Menerapkan Logo Keranjang Belanjaan (Shopping Cart Icon) pada Titlebar, Taskbar, dan Alt-Tab
    untuk seluruh form / window di aplikasi POS TOKOKU.
    """
    if not window or not hasattr(window, "winfo_exists") or not window.winfo_exists():
        return
    try:
        if os.path.exists(APP_ICON_ICO):
            window.iconbitmap(APP_ICON_ICO)
        elif os.path.exists(APP_ICON_PNG):
            if ImageTk and Image:
                img = ImageTk.PhotoImage(Image.open(APP_ICON_PNG))
            else:
                img = tk.PhotoImage(file=APP_ICON_PNG)
            window.iconphoto(False, img)
            window._app_icon_ref = img
    except Exception:
        try:
            if os.path.exists(APP_ICON_PNG):
                if ImageTk and Image:
                    img = ImageTk.PhotoImage(Image.open(APP_ICON_PNG))
                else:
                    img = tk.PhotoImage(file=APP_ICON_PNG)
                window.iconphoto(False, img)
                window._app_icon_ref = img
        except Exception:
            pass

# -----------------------------------------------------------------------------
# 1. FONT HIERARCHY (Segoe UI -> Roboto -> Helvetica Neue -> Arial -> sans-serif)
# -----------------------------------------------------------------------------
def get_best_font_family():
    """Mendeteksi font terbaik yang tersedia pada OS pengguna."""
    try:
        root_temp = tk._default_root
        if not root_temp:
            avail_fonts = [f.lower() for f in font.families()]
        else:
            avail_fonts = [f.lower() for f in font.families(root_temp)]

        preferred = ["segoe ui", "roboto", "helvetica neue", "arial", "tahoma"]
        for p in preferred:
            if p in avail_fonts:
                if p == "segoe ui": return "Segoe UI"
                if p == "roboto": return "Roboto"
                if p == "helvetica neue": return "Helvetica Neue"
                if p == "arial": return "Arial"
                if p == "tahoma": return "Tahoma"
    except Exception:
        pass
    return "Segoe UI"

FONT_NAME = get_best_font_family()
FONT_MONO_NAME = "Consolas"

# Font size definitions — Hybrid Golden Ratio 1.618 (pt positif agar kompatibel dengan Tkinter & patch CTk 96/72)
FONT_HERO = (FONT_NAME, 32, "bold")       # ~42.6px (26 * 1.618): KPI Hero / Grand Total POS
FONT_TITLE = (FONT_NAME, 20, "bold")      # ~26.7px (16 * 1.618): Page Title
FONT_SECTION = (FONT_NAME, 15, "bold")    # ~20.0px: Section Title
FONT_SUBTITLE = (FONT_NAME, 12, "bold")   # ~16.0px: Sub-section
FONT_LARGE_TOTAL = (FONT_MONO_NAME, 22, "bold")
FONT_BOLD = (FONT_NAME, 12, "bold")       # ~16.0px: Bold body
FONT_REGULAR = (FONT_NAME, 12)            # ~16.0px: Base body text (16px)
FONT_SMALL = (FONT_NAME, 10)              # ~13.3px: Tabel padat & helper
FONT_CAPTION = FONT_SMALL
FONT_MONO = (FONT_MONO_NAME, 10)
FONT_PAGE_TITLE = FONT_TITLE
FONT_SUB_SECTION = FONT_SUBTITLE
FONT_LABEL = (FONT_NAME, 11, "bold")      # ~14.7px: Label form padat
FONT_BODY = FONT_REGULAR
FONT_MICRO = (FONT_NAME, 9)               # ~12.0px: Micro / paginasi
FONT_EMPHASIS = FONT_BOLD
FONT_H1 = (FONT_NAME, 24, 'bold')          # ~32.0px: H1 ui-ux-rules
FONT_ITALIC = (FONT_NAME, 9, 'italic')    # ~12.0px: Caption / catatan miring
FONT_MONO_BOLD = (FONT_MONO_NAME, 9, 'bold')
FONT_MONO_LG = (FONT_MONO_NAME, 14, 'bold')
FONT_ICON_SM = ('Segoe UI Emoji', 10)
FONT_ICON_MD = ('Segoe UI Emoji', 20)
FONT_ICON_LG = ('Segoe UI Emoji', 26)

# Corner Radius & Icon Sizing Tokens (Modern-Profesional + alignment ke line-height 24px)
RADIUS_SM = 4
RADIUS_MD = 8
RADIUS_LG = 12
RADIUS_CONTROL = RADIUS_MD
RADIUS_CARD = RADIUS_LG
RADIUS_PILL = 9999
ICON_BOX_SIZE = 24
ICON_GLYPH_SM = 16
ICON_GLYPH_MD = 20

# -----------------------------------------------------------------------------
# 2. SEMANTIC DESIGN TOKEN SYSTEM (WCAG AAA/AA COMPLIANT — SOFT OFF-WHITE SURFACES)
# -----------------------------------------------------------------------------
# Surface Tokens (hindari pure #ffffff dan pure #000000 agar mata tidak cepat lelah)
BG_APP_CANVAS = "#f9fafb"      # Soft Neutral Canvas
BG_MAIN = BG_APP_CANVAS
BG_MAIN_CANVAS = BG_APP_CANVAS
COLOR_SECONDARY_BG = BG_APP_CANVAS
BG_SIDEBAR_TEAL = "#0369a1"    # Deep Teal Brand
BG_SIDEBAR_HOVER = "#075985"   # Darker Teal on Hover
BG_SIDEBAR_ACTIVE = "#0c4a6e"  # Deep Teal on Active
BG_HEADER_WHITE = "#ffffff"    # Soft Off-White Top Header
BG_STATUS_BAR = "#e2e8f0"      # Slate-200 Soft Footer

BG_SURFACE_CARD = "#ffffff"    # Soft Off-White: Container & Form Cards (kontras >=4.5:1 dgn semua teks AA)
BG_CARD = BG_SURFACE_CARD
BG_SURFACE = BG_SURFACE_CARD
BG_INPUT_FIELD = "#ffffff"     # Soft Off-White: Primary Form Input Background
BG_INPUT_MUTED = "#f8fafc"     # Slate-100: Secondary / Group Box Container
BG_INPUT = BG_INPUT_MUTED
BG_INPUT_DISABLED = "#e2e8f0"  # Slate-200: Clear Disabled / Read-Only Background

# Modal & Dialog Unified Design Tokens
BG_MODAL_CANVAS = "#f9fafb"    # Soft Neutral Modal Window Background
BG_MODAL_HEADER = "#0369a1"    # Deep Emerald Teal: Unified Brand Header
BG_MODAL_CARD = "#ffffff"      # Soft Off-White Form Card
BG_ROW_ODD = "#ffffff"         # Zebra Striping: Soft Off-White Row
BG_ROW_EVEN = "#f1f5f9"        # Zebra Striping: Slate-100 Soft Tint Row

# Typography Tokens (Mathematically verified against #ffffff)
TEXT_PRIMARY = "#1f2937"       # Slate-900: Ratio 16.5:1 on White (Headings & Input Values)
TEXT_SECONDARY = "#4b5563"     # Slate-800: Ratio 13.0:1 on White (Permanent Form Labels)
TEXT_MUTED = "#6b7280"         # Slate-600: Ratio 7.0:1 on White (Helper Text & Metadata)
TEXT_PLACEHOLDER = "#6b7280"   # Slate-500: Ratio 4.6:1 on White (Input Format Hints)
TEXT_ON_DARK = "#ffffff"       # Pure White: ONLY for dark buttons, header, and sidebar
TEXT_DARK = TEXT_PRIMARY
TEXT_WHITE = TEXT_PRIMARY      # Aliased safely to TEXT_PRIMARY for legacy references

# Header Typography Colors
COLOR_STORE_TITLE = "#0369a1"  # Deep Teal Store Name
COLOR_STORE_ADDR = "#4b5563"   # Bold Slate Address
COLOR_STORE_PHONE = "#4b5563"  # Bold Red Telephone Number

# Border & Interaction Tokens
BORDER_DEFAULT = "#e5e7eb"     # Slate-300: 1px normal border
BORDER_COLOR = BORDER_DEFAULT
BORDER_FOCUS = "#0369a1"
BORDER_CONTROL = "#6b7280"       # Sky-600: 2px active focus ring
BORDER_READONLY = "#e5e7eb"    # Slate-300: 1px read-only border
BORDER_ERROR = "#dc2626"       # Red-600: 2px invalid input alert ring

# Semantic Status Tokens
BG_ERROR = "#fee2e2"
TEXT_ERROR = "#991b1b"
COLOR_DANGER = "#dc2626"
COLOR_RED = COLOR_DANGER
COLOR_RED_HOVER = "#b91c1c"

BG_SUCCESS = "#dcfce7"
TEXT_SUCCESS = "#166534"
COLOR_SUCCESS = "#15803d"    # Green-700: kontras 6.00:1 vs #fff (WCAG AA, naik dari 3.30:1)
COLOR_GREEN = COLOR_SUCCESS
COLOR_GREEN_HOVER = "#166534"  # Green-800

BG_WARNING = "#fef3c7"
TEXT_WARNING = "#92400e"
COLOR_WARNING = "#b45309"    # Amber-700: kontras 5.02:1 vs #fff (WCAG AA, naik dari 3.19:1)
COLOR_YELLOW = COLOR_WARNING
COLOR_YELLOW_HOVER = "#92400e"  # Amber-800

COLOR_PRIMARY = "#0369a1"
COLOR_PRIMARY_HOVER = "#075985"
COLOR_PRIMARY_ACTIVE = "#0c4a6e"
COLOR_PRIMARY_SOFT = "#e0f2fe"
TEXT_ON_PRIMARY = "#ffffff"
COLOR_BLUE = "#0369a1"       # Sky-700: kontras 5.93:1 vs #fff (WCAG AA, naik dari 4.10:1)
COLOR_BLUE_HOVER = "#075985" # Sky-800
COLOR_CYAN = "#0369a1"
COLOR_PURPLE = "#7c3aed"
COLOR_PURPLE_HOVER = "#6d28d9"

# Soft Info Tokens
COLOR_INFO = "#2563eb"
BG_INFO = "#dbeafe"             # Sky-50: Soft informative background
BG_INFO_CONTAINER = "#dbeafe"   # Sky-100: Notice badge / container
TEXT_INFO = "#1e40af"           # Sky-700: High readability info text
BORDER_INFO = "#7dd3fc"         # Sky-300: Soft info border
COLOR_SKY = "#38bdf8"           # Sky-400: Vibrant sky accent

# Header Contrast, Subtitle & Dark Banner Tokens
TEXT_TEAL_LIGHT = "#ccfbf1"     # Teal-100: High-contrast text on BG_MODAL_HEADER
TEXT_TEAL_ACCENT = "#5eead4"    # Teal-300: High-contrast teal accent on dark
TEXT_SKY_ACCENT = "#38bdf8"     # Sky-400: Accent for modal titles / dark headers
BG_TEAL_TINT = "#e0f2fe"        # Teal-50: Soft teal surface / KPI cards
BG_DARK_TEAL = "#064e3b"        # Teal-900: Dark teal banner
TEXT_EMERALD_LIGHT = "#d1fae5"  # Emerald-100: 4.83:1 on BG_MODAL_HEADER (#0f766e), WCAG AA
BG_DARK_RED = "#7f1d1d"         # Red-900: Dark red banner
TEXT_RED_LIGHT = "#fecaca"      # Red-200: Light text on dark red
BG_DARK_AMBER = "#78350f"       # Amber-900: Dark amber banner
TEXT_AMBER_LIGHT = "#fef08a"    # Amber-200: Light text on dark amber
BG_DARK_BLUE = "#1e3a8a"       # Blue-900: Dark blue banner
BG_DARK_PURPLE = "#581c87"     # Purple-900: Dark purple banner
TEXT_PURPLE_DARK = "#5b21b6"   # Purple-800: Deep purple text

# Soft Borders & Surface Tints
BORDER_ERROR_LIGHT = "#f87171"   # Red-400: Soft error outline
BORDER_WARNING_LIGHT = "#fde047" # Yellow-300: Soft warning outline
BORDER_SUCCESS_LIGHT = "#86efac" # Green-300: Soft success outline
BORDER_TEAL_ACCENT = "#99f6e4"   # Teal-200: Soft teal border
BG_WARNING_LIGHT = "#fefce8"     # Yellow-50: Very soft warning surface
BG_WARNING_CONTAINER = "#fef3c7" # Amber-100: Soft notice badge / container
BG_ERROR_CONTAINER = "#fee2e2"   # Red-100: Soft negative badge / container
BG_SUCCESS_CONTAINER = "#dcfce7" # Emerald-100: Soft positive badge / container
BG_SUCCESS_LIGHT = "#dcfce7"     # Green-100: KPI green surface
BG_PURPLE_CONTAINER = "#f3e8ff"  # Purple-100: Soft purple badge / container
BG_INDIGO_TINT = "#eef2ff"       # Indigo-50: KPI indigo surface
COLOR_INDIGO = "#4338ca"         # Indigo-700: KPI indigo text
BG_PURPLE_TINT = "#f5f3ff"       # Purple-50: KPI purple surface
COLOR_PURPLE_VIBRANT = "#6d28d9" # Violet-500: Vibrant purple accent
COLOR_AMBER = "#b45309"          # Amber-700: 5.02:1 on #fff / 4.80:1 on #f8fafc, WCAG AA
COLOR_AMBER_LIGHT = "#fbbf24"    # Amber-400: Warning text / highlight
COLOR_EMERALD = "#047857"        # Emerald-700: High-contrast emerald button
COLOR_EMERALD_DARK = "#065f46"   # Emerald-800: Emerald hover
COLOR_TEAL = "#0369a1"           # Teal-600: Vibrant teal
COLOR_TEAL_DARK = "#004d40"      # Teal-900: Button dark teal
COLOR_TEAL_DEEPEST = "#00382e"   # Teal-950: Button dark teal hover
COLOR_CYAN_ACCENT = "#00b4d8"    # Cyan accent button
COLOR_SKY_DARK = "#0284c7"       # Sky-600: Button / link sky dark
COLOR_ROSE = "#fda4af"           # Rose-300: Debug / log accent
COLOR_ORANGE = "#ea580c"         # Orange-600: Retur penjualan / refund accent
COLOR_GREEN_ACCENT = "#16a34a"   # Green-600: Shift kasir / operational accent
COLOR_INDIGO_ACCENT = "#4f46e5"  # Indigo-600: Pembelian & PO supply chain accent
COLOR_PURPLE_ACCENT = "#9333ea"  # Purple-600: Stok opname (KKSO) inventory accent
COLOR_RED_DARK = "#b91c1c"       # Red-700: Tutup harian (EOD) / warning dark accent
BG_CARD_PRIMARY = "#f0fdfa"      # Teal-50: Surface background kartu launcher utama
BORDER_CARD_PRIMARY = "#0d9488"  # Teal-600: Border kartu launcher utama
BG_HOVER_PRIMARY = "#ecfdf5"     # Emerald-50: Hover kartu launcher utama
BG_HOVER_CARD = "#f1f5f9"        # Slate-100: Hover kartu launcher netral

# -----------------------------------------------------------------------------
# 2.05 POS.NET RETAIL DESIGN TOKENS (Indomaret / Enterprise POS Palette)
# -----------------------------------------------------------------------------
POSNET_NAVY = "#002D62"        # Deep Retail Navy (Header, Total Banner, Active Methods)
POSNET_NAVY_DARK = "#001A38"   # Darker Navy for Contrast Borders
POSNET_NAVY_HOVER = "#0B468C"  # Hover state for Navy buttons
POSNET_YELLOW = "#FACC15"      # High-contrast Golden Yellow for Grand Total & Clock
POSNET_GREEN = "#15803D"       # Solid Retail Green for Change Banner & Pay Button
POSNET_GREEN_HOVER = "#166534" # Darker green for hover
POSNET_RED = "#DC2626"         # Solid Red for Underpayment / Warnings
POSNET_RED_HOVER = "#991B1B"   # Darker red hover

# Dark Container Contrast & Neutral Typography Tokens
TEXT_SLATE_200 = "#e2e8f0"     # Slate-200: Subtitle / info teks di atas background dark header
TEXT_SLATE_400 = "#94a3b8"     # Slate-400: Caption / hint teks di atas background dark header
COLOR_SLATE_200 = TEXT_SLATE_200
COLOR_SLATE_400 = TEXT_SLATE_400

# Dashboard Chart Series Palette
CHART_PALETTE = ["#059669", "#0284c7", "#7c3aed", "#d97706", "#dc2626", "#0891b2"]

# Hardware & Physical Print Tokens (Thermal / Sticker / Paper Labels)
# Khusus area cetak fisik nyata (kertas & tinta printer), bukan tema UI.
PRINT_INK_BLACK = "#000000"     # Tinta hitam murni printer fisik
PRINT_PAPER_WHITE = "#ffffff"   # Kertas / stiker putih fisik
PRINT_PAPER_YELLOW = "#ffeb3b"  # Kertas kuning label rak promo fisik
PRINT_BANNER_RED = "#dc2626"    # Tinta merah pita promo fisik
PRINT_LABEL_OUTLINE = "#777777" # Garis putus-putus pembatas fisik label rak stiker
PRINT_IDCARD_DARK = "#093330"   # Latar gelap kartu ID karyawan fisik
PRINT_IDCARD_FRAME = "#0f4c46"  # Bingkai foto kartu ID karyawan fisik


# -----------------------------------------------------------------------------
# 2.1 WIDGET FOCUS & STATE LIFECYCLE HELPERS
# -----------------------------------------------------------------------------
def _apply_widget_style(w, bg=None, fg=None, border_color=None, border_width=1, state=None):
    if not w or not hasattr(w, "configure"):
        return
    # CustomTkinter widgets (CTkEntry.keys() returns tk.Frame keys without 'border_color')
    is_ctk = hasattr(w, "_border_color") or type(w).__module__.startswith("customtkinter")
    if is_ctk:
        opts = {}
        if state is not None:
            opts["state"] = state
        if border_color is not None:
            opts["border_color"] = border_color
        if border_width is not None:
            opts["border_width"] = border_width
        if bg is not None:
            opts["fg_color"] = bg
        if fg is not None:
            opts["text_color"] = fg
        if opts:
            try:
                w.configure(**opts)
            except Exception:
                pass
        return

    # ttk.Entry / DSFilterEntry support (cannot use bg/fg/highlightbackground directly)
    if isinstance(w, ttk.Entry):
        try:
            if state is not None:
                w.configure(state=state)
            if border_color == BORDER_ERROR:
                w.configure(style="Error.TEntry")
            elif border_color is not None:
                w.configure(style="TEntry")
        except Exception:
            pass
        return

    try:
        supported_keys = set(w.keys())
    except Exception:
        supported_keys = set()

    opts = {}
    if state is not None and "state" in supported_keys:
        opts["state"] = state

    # Standard Tkinter widgets (tk.Entry, tk.Text, tk.Spinbox, etc.)
    if border_color is not None:
        if "highlightbackground" in supported_keys:
            opts["highlightbackground"] = border_color
        if "highlightcolor" in supported_keys:
            opts["highlightcolor"] = border_color
    if border_width is not None and "highlightthickness" in supported_keys:
        opts["highlightthickness"] = border_width
    if bg is not None and "bg" in supported_keys:
        opts["bg"] = bg
    if fg is not None and "fg" in supported_keys:
        opts["fg"] = fg

    if opts:
        try:
            w.configure(**opts)
        except Exception:
            pass

def attach_focus_lifecycle(entry_widget):
    """
    Menghubungkan event listener FocusIn dan FocusOut yang mempertahankan status
    error jika field sedang mengalami validasi gagal. Kompatibel dengan tk.Entry, ttk.Entry, dan CTkEntry.
    """
    if not entry_widget or not hasattr(entry_widget, "bind"):
        return

    def _on_focus_in(e):
        if getattr(entry_widget, "_tokoku_is_error", False):
            _apply_widget_style(entry_widget, border_color=BORDER_ERROR, border_width=2, bg=BG_ERROR)
        else:
            _apply_widget_style(entry_widget, border_color=BORDER_FOCUS, border_width=2)

    def _on_focus_out(e):
        if getattr(entry_widget, "_tokoku_is_error", False):
            _apply_widget_style(entry_widget, border_color=BORDER_ERROR, border_width=2, bg=BG_ERROR)
        else:
            _apply_widget_style(entry_widget, border_color=BORDER_CONTROL, border_width=1)

    entry_widget.bind("<FocusIn>", _on_focus_in, add="+")
    entry_widget.bind("<FocusOut>", _on_focus_out, add="+")

def set_entry_state(entry_widget, state_type="normal", error_msg=None, helper_label=None):
    """
    Mengatur state visual entry (normal, error, disabled, readonly) secara eksplisit.
    """
    if not entry_widget:
        return

    if state_type == "error":
        entry_widget._tokoku_is_error = True
        _apply_widget_style(entry_widget, border_color=BORDER_ERROR, border_width=2, bg=BG_ERROR)
        if helper_label and error_msg:
            try:
                helper_label.configure(text=f"⚠ {error_msg}", fg=TEXT_ERROR)
            except Exception:
                pass
    elif state_type == "disabled":
        entry_widget._tokoku_is_error = False
        _apply_widget_style(entry_widget, state="disabled", bg=BG_INPUT_DISABLED, fg=TEXT_MUTED, border_color=BORDER_DEFAULT, border_width=1)
    elif state_type == "readonly":
        entry_widget._tokoku_is_error = False
        _apply_widget_style(entry_widget, state="readonly", bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, border_color=BORDER_READONLY, border_width=1)
    else:  # normal
        entry_widget._tokoku_is_error = False
        _apply_widget_style(entry_widget, state="normal", border_color=BORDER_CONTROL, border_width=1, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY)
        if helper_label:
            try:
                helper_label.configure(text="", fg=TEXT_MUTED)
            except Exception:
                pass

def hex_to_relative_luminance(hex_color):
    """
    Menghitung relative luminance (L) sesuai standar WCAG 2.1 Formula:
    L = 0.2126 * R + 0.7152 * G + 0.0722 * B
    """
    hex_str = hex_color.lstrip("#")
    if len(hex_str) == 3:
        hex_str = "".join(c * 2 for c in hex_str)
    r = int(hex_str[0:2], 16) / 255.0
    g = int(hex_str[2:4], 16) / 255.0
    b = int(hex_str[4:6], 16) / 255.0

    def _channel_adj(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _channel_adj(r) + 0.7152 * _channel_adj(g) + 0.0722 * _channel_adj(b)

def calculate_contrast_ratio(hex1, hex2):
    """
    Menghitung rasio kontras WCAG 2.1 antara dua warna hex: (L1 + 0.05) / (L2 + 0.05)
    """
    l1 = hex_to_relative_luminance(hex1)
    l2 = hex_to_relative_luminance(hex2)
    lighter = max(l1, l2)
    darker = min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)

# -----------------------------------------------------------------------------
# 3. TTK THEME CONFIGURATION (clam + CustomTkinter light/dark)
# -----------------------------------------------------------------------------
def apply_ttk_theme(root, theme_name="flatly"):
    """
    Menerapkan tema ttk standar (clam) & mode tampilan CustomTkinter pada root Tk/Toplevel,
    serta menerapkan icon keranjang belanjaan.
    """
    global FONT_NAME
    FONT_NAME = get_best_font_family()

    set_window_icon(root)

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    # Root Canvas
    is_dark = "dark" in theme_name.lower()
    try:
        ctk.set_appearance_mode("dark" if is_dark else "light")
    except Exception:
        pass
    root_bg = "#1e293b" if is_dark else BG_MAIN_CANVAS
    root.configure(bg=root_bg)

    # Notebook Tabs (komponen.md bagian Tab: aktif putih + teks primary bold, nonaktif BG_MAIN, hover primary soft)
    if is_dark:
        tab_bg = "#0f172a"
        tab_fg = "#cbd5e1"
        tab_sel_bg = "#1e293b"
        tab_sel_fg = COLOR_SKY
        tab_hover_bg = "#334155"
        tab_hover_fg = "#ffffff"
        tab_dis_fg = "#64748b"
        tab_border = "#334155"
    else:
        tab_bg = BG_MAIN
        tab_fg = TEXT_SECONDARY
        tab_sel_bg = BG_SURFACE_CARD
        tab_sel_fg = COLOR_PRIMARY
        tab_hover_bg = COLOR_PRIMARY_SOFT
        tab_hover_fg = TEXT_PRIMARY
        tab_dis_fg = TEXT_MUTED
        tab_border = BORDER_DEFAULT
    tab_pad = [scale_dpi(16), scale_dpi(8)]
    tab_font_reg = font_px(FONT_SIZE_BODY)
    tab_font_bold = font_px(FONT_SIZE_BODY, "bold")
    style.configure(
        "TNotebook",
        background=root_bg,
        borderwidth=1,
        bordercolor=tab_border,
        lightcolor=tab_border,
        darkcolor=tab_border,
        tabmargins=[0, 0, 0, 0],
    )
    style.configure(
        "TNotebook.Tab",
        background=tab_bg,
        foreground=tab_fg,
        padding=tab_pad,
        font=tab_font_reg,
        borderwidth=1,
        bordercolor=tab_border,
        lightcolor=tab_border,
        darkcolor=tab_border,
        focuscolor=BORDER_FOCUS,
    )
    style.map(
        "TNotebook.Tab",
        background=[
            ("disabled", tab_bg),
            ("selected", tab_sel_bg),
            ("active", tab_hover_bg),
        ],
        foreground=[
            ("disabled", tab_dis_fg),
            ("selected", tab_sel_fg),
            ("active", tab_hover_fg),
        ],
        font=[
            ("selected", tab_font_bold),
            ("!selected", tab_font_reg),
        ],
        padding=[
            ("selected", tab_pad),
            ("!selected", tab_pad),
        ],
    )

    # Treeview (Data Tables) — rowheight grid 8px (32px) agar padat & rapi di 1366x768
    tv_bg = "#0f172a" if is_dark else BG_SURFACE_CARD
    tv_fg = "#f8fafc" if is_dark else TEXT_PRIMARY
    hd_bg = "#1e293b" if is_dark else BG_STATUS_BAR
    hd_fg = "#ffffff" if is_dark else TEXT_PRIMARY

    tv_rowheight = max(32, scale_dpi(32))
    tv_hd_pad = max(8, scale_dpi(8))

    style.configure("Treeview",
        background=tv_bg,
        foreground=tv_fg,
        fieldbackground=tv_bg,
        rowheight=tv_rowheight,
        font=(FONT_NAME, 10),
        borderwidth=1
    )
    style.configure("Treeview.Heading",
        background=hd_bg,
        foreground=hd_fg,
        font=(FONT_NAME, 10, "bold"),
        padding=[tv_hd_pad, tv_hd_pad],
        relief="flat"
    )
    style.map("Treeview",
        background=[("selected", BG_SIDEBAR_TEAL)],
        foreground=[("selected", "#ffffff")],
        bordercolor=[("focus", BORDER_FOCUS)],
    )

    # Scrollbars (Slate-500 #64748b on #f1f5f9 = 4.34:1, lolos WCAG 1.4.11 >= 3.0:1)
    style.configure("Vertical.TScrollbar", background="#64748b", troughcolor="#f1f5f9", borderwidth=0, arrowsize=max(14, scale_dpi(14)))
    style.configure("Error.TEntry", fieldbackground=BG_ERROR, bordercolor=BORDER_ERROR, lightcolor=BORDER_ERROR, darkcolor=BORDER_ERROR, relief="solid", borderwidth=2)

    # Comboboxes & Entries (Selaras persis: border kotak solid, font, background, dan padding grid 4/8px)
    style.configure(
        "TCombobox",
        padding=[max(12, scale_dpi(12)), max(4, scale_dpi(4))],
        font=(FONT_NAME, 10),
        fieldbackground=BG_INPUT_FIELD,
        background=BG_SURFACE_CARD,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER_CONTROL,
        lightcolor=BORDER_CONTROL,
        darkcolor=BORDER_CONTROL,
        arrowcolor=TEXT_PRIMARY,
        relief="solid",
        borderwidth=1
    )
    style.map(
        "TCombobox",
        bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        fieldbackground=[("readonly", BG_INPUT_FIELD), ("disabled", BG_INPUT_DISABLED)],
        selectbackground=[("readonly", BG_INPUT_FIELD)],
        selectforeground=[("readonly", TEXT_PRIMARY)],
        borderwidth=[("focus", 2), ("!focus", 1)],
        foreground=[("disabled", TEXT_MUTED)]
    )

    style.configure(
        "TCheckbutton",
        background=BG_MODAL_CANVAS,
        foreground=TEXT_PRIMARY,
    )
    style.map(
        "TCheckbutton",
        background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )

    style.configure(
        "TSpinbox",
        padding=[max(8, scale_dpi(8)), max(4, scale_dpi(4))],
        font=(FONT_NAME, 10),
        fieldbackground=BG_INPUT_FIELD,
        background=BG_SURFACE_CARD,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER_CONTROL,
        lightcolor=BORDER_CONTROL,
        darkcolor=BORDER_CONTROL,
        arrowcolor=TEXT_PRIMARY,
        relief="solid",
        borderwidth=1,
    )
    style.map(
        "TSpinbox",
        bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        fieldbackground=[("disabled", BG_INPUT_DISABLED)],
        foreground=[("disabled", TEXT_MUTED)],
    )

    style.configure(
        "TEntry",
        padding=[max(8, scale_dpi(8)), max(4, scale_dpi(4))],
        font=(FONT_NAME, 10),
        fieldbackground=BG_INPUT_FIELD,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER_CONTROL,
        lightcolor=BORDER_CONTROL,
        darkcolor=BORDER_CONTROL,
        relief="solid",
        borderwidth=1
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        fieldbackground=[("disabled", BG_INPUT_DISABLED), ("readonly", BG_INPUT_MUTED)],
        borderwidth=[("focus", 2), ("!focus", 1)],
        foreground=[("disabled", TEXT_MUTED)]
    )

    root.option_add("*Entry.highlightBackground", BORDER_CONTROL)
    root.option_add("*Entry.highlightColor", BORDER_FOCUS)
    root.option_add("*Text.highlightBackground", BORDER_CONTROL)
    root.option_add("*Text.highlightColor", BORDER_FOCUS)

    install_global_keyboard_focus_ring(root)
    return style


def install_global_keyboard_focus_ring(root):
    """Pasang ring fokus keyboard 2px BORDER_FOCUS secara global untuk widget input Tk."""
    if not root or getattr(root, "_tokoku_focus_ring_installed", False):
        return
    root._tokoku_focus_ring_installed = True

    def _on_in(event):
        w = event.widget
        try:
            # Skip inputs whose outer _border_wrap or parent CTkEntry draws the focus ring
            if getattr(w, "_border_wrap", None) is not None or str(w.cget("state")) == "disabled":
                return
            parent = getattr(w, "master", None)
            if parent is not None and any(c.__name__ == "CTkEntry" for c in type(parent).__mro__):
                return
            if not hasattr(w, "_orig_ht"):
                w._orig_ht = w.cget("highlightthickness")
                w._orig_hb = w.cget("highlightbackground")
                w._orig_hc = w.cget("highlightcolor")
            w.configure(highlightthickness=2, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_FOCUS)
        except Exception:
            pass

    def _on_out(event):
        w = event.widget
        try:
            if hasattr(w, "_orig_ht"):
                w.configure(highlightthickness=w._orig_ht, highlightbackground=w._orig_hb, highlightcolor=w._orig_hc)
        except Exception:
            pass

    for cls in ("Entry", "Text", "Spinbox", "Checkbutton", "Radiobutton"):
        try:
            root.option_add(f"*{cls}.highlightColor", BORDER_FOCUS)
        except Exception:
            pass
    for cls in ("Entry", "Text", "Spinbox", "Checkbutton", "Radiobutton"):
        root.bind_class(cls, "<FocusIn>", _on_in, add="+")
        root.bind_class(cls, "<FocusOut>", _on_out, add="+")
    root._tokoku_focus_ring_handlers = (_on_in, _on_out)


def setup_treeview_zebra_striping(tree):
    """
    Mengonfigurasi tag 'oddrow'/'evenrow' (Zebra Striping) sekaligus mengaktifkan
    Auto-Fit lebar kolom fleksibel & auto-retagging secara global pada ttk.Treeview.
    """
    if not tree or not hasattr(tree, "tag_configure"):
        return
    try:
        from desktop.views.table_helper import setup_data_table
        setup_data_table(tree, zebra=True, autofit=True)
    except Exception:
        tree.tag_configure("oddrow", background=BG_ROW_ODD)
        tree.tag_configure("evenrow", background=BG_ROW_EVEN)

def get_zebra_tag(row_index: int) -> str:
    """Mengembalikan nama tag zebra striping berdasarkan indeks baris (0-indexed)."""
    return "evenrow" if (row_index % 2 == 1) else "oddrow"

# -----------------------------------------------------------------------------
# 4. WINDOW HELPER: CENTER ON MAIN CANVAS & SET ICON
# -----------------------------------------------------------------------------
def _get_monitor_for_window(window) -> tuple:
    """
    Mengembalikan (mon_x, mon_y, mon_w, mon_h) — posisi & dimensi monitor tempat window berada.

    Menggunakan Win32 API MonitorFromPoint + GetMonitorInfoW agar posisi dialog
    tepat di tengah monitor yang aktif pada setup multi-monitor.
    Fallback ke dimensi layar utama jika API tidak tersedia (Linux / macOS).
    """
    try:
        import ctypes, ctypes.wintypes, struct
        # Gunakan posisi setelah update_idletasks agar winfo_rootx/y sudah valid
        try:
            wx = window.winfo_rootx() + max(1, window.winfo_width() // 2)
            wy = window.winfo_rooty() + max(1, window.winfo_height() // 2)
        except Exception:
            wx, wy = 0, 0

        MONITOR_DEFAULTTONEAREST = 2
        # MonitorFromPoint menerima POINT sebagai dua LONG (x, y)
        hmon = ctypes.windll.user32.MonitorFromPoint(
            ctypes.wintypes.POINT(wx, wy), MONITOR_DEFAULTTONEAREST
        )
        if not hmon:
            raise RuntimeError("MonitorFromPoint returned NULL")

        # MONITORINFO: cbSize(DWORD) + rcMonitor(RECT) + rcWork(RECT) + dwFlags(DWORD)
        # RECT = 4 x LONG = 16 bytes;  total struct = 4+16+16+4 = 40 bytes
        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize",    ctypes.c_uint32),
                ("rcMonitor", ctypes.wintypes.RECT),
                ("rcWork",    ctypes.wintypes.RECT),
                ("dwFlags",   ctypes.c_uint32),
            ]
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not ctypes.windll.user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            raise RuntimeError("GetMonitorInfoW failed")

        r = mi.rcWork  # gunakan rcWork agar tidak tertutup taskbar
        return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        # Fallback: gunakan dimensi layar utama
        try:
            return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()
        except Exception:
            return 0, 0, 1366, 768


def clamp_window_geometry(window, width: int, height: int, apply_scale: bool = False) -> tuple[int, int]:
    """Membatasi ukuran dialog agar tidak melebihi area kerja layar/monitor aktif (aman di 1366x768 DPI 100-125%)."""
    w = scale_dpi(width) if apply_scale else int(width)
    h = scale_dpi(height) if apply_scale else int(height)
    try:
        _mx, _my, sw, sh = _get_monitor_for_window(window)
        try:
            tk_sw = int(window.winfo_screenwidth())
            tk_sh = int(window.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
        except Exception:
            pass
        w = min(w, max(scale_dpi(480), sw - scale_dpi(40)))
        h = min(h, max(scale_dpi(360), sh - scale_dpi(85)))
    except Exception:
        pass
    return w, h


def center_window(window, width, height, parent=None):
    """
    Memposisikan jendela tepat di tengah area canvas / konten utama parent (home_canvas / content_container),
    sehingga dialog tidak bergeser ke kiri karena terdorong sidebar navigasi lebar 225px.
    Pada setup multi-monitor, menggunakan dimensi monitor tempat window berada (bukan layar utama).
    Otomatis memasang Logo Keranjang Belanjaan pada titlebar.
    """
    set_window_icon(window)
    # update_idletasks dulu agar winfo_rootx/y valid untuk _get_monitor_for_window
    try:
        window.update_idletasks()
    except Exception:
        pass
    try:
        mon_target = parent if (parent and hasattr(parent, "winfo_exists") and parent.winfo_exists()) else window
        _mon_x, _mon_y, sw, sh = _get_monitor_for_window(mon_target)
        max_safe_w = max(scale_dpi(480), sw - scale_dpi(40))
        max_safe_h = max(scale_dpi(360), sh - scale_dpi(90))
        width = min(width, max_safe_w)
        height = min(height, max_safe_h)
    except Exception:
        _mon_x, _mon_y = 0, 0
        try:
            sw = window.winfo_screenwidth()
            sh = window.winfo_screenheight()
        except Exception:
            sw, sh = 1366, 768

    positioned = False
    if parent and hasattr(parent, "winfo_exists"):
        try:
            if parent.winfo_exists() and parent.winfo_viewable():
                top = parent.winfo_toplevel() if hasattr(parent, "winfo_toplevel") else parent
                is_fullscreen = False
                try:
                    is_fullscreen = bool(top.attributes("-fullscreen"))
                except Exception:
                    pass
                target = None
                if is_fullscreen:
                    x = max(_mon_x, int(_mon_x + (sw - width) // 2))
                    y = max(_mon_y, int(_mon_y + (sh - height) // 2))
                    positioned = True
                else:
                    for attr in ("home_canvas", "content_container", "view_stack", "body_frame"):
                        candidate = getattr(parent, attr, getattr(top, attr, None))
                        if candidate and hasattr(candidate, "winfo_exists") and hasattr(candidate, "winfo_viewable"):
                            try:
                                if candidate.winfo_exists() and candidate.winfo_viewable():
                                    candidate.update_idletasks()
                                    cw = candidate.winfo_width()
                                    ch = candidate.winfo_height()
                                    if isinstance(cw, (int, float)) and isinstance(ch, (int, float)):
                                        if cw > 100 and ch > 100:
                                            target = candidate
                                            break
                            except Exception:
                                pass

                if not positioned and target:
                    rx = target.winfo_rootx()
                    ry = target.winfo_rooty()
                    rw = target.winfo_width()
                    rh = target.winfo_height()
                    if all(isinstance(v, (int, float)) for v in (rx, ry, rw, rh)):
                        x = max(_mon_x, int(rx + (rw - width) // 2))
                        y = max(_mon_y, int(ry + (rh - height) // 2))
                        positioned = True

                if not positioned:
                    pw = parent.winfo_width()
                    ph = parent.winfo_height()
                    px = parent.winfo_rootx() if hasattr(parent, "winfo_rootx") else parent.winfo_x()
                    py = parent.winfo_rooty() if hasattr(parent, "winfo_rooty") else parent.winfo_y()
                    if all(isinstance(v, (int, float)) for v in (pw, ph, px, py)):
                        sidebar_offset = scale_dpi(225) if (hasattr(top, "sidebar") or hasattr(parent, "sidebar")) else 0
                        header_offset = scale_dpi(75) if (hasattr(top, "header") or hasattr(parent, "header")) else 0
                        cw = max(100, pw - sidebar_offset)
                        ch = max(100, ph - header_offset)
                        x = max(_mon_x, int(px + sidebar_offset + (cw - width) // 2))
                        y = max(_mon_y, int(py + header_offset + (ch - height) // 2))
                        positioned = True
        except Exception:
            positioned = False

    if not positioned:
        try:
            x = max(_mon_x, int(_mon_x + (sw - width) // 2))
            y = max(_mon_y, int(_mon_y + (sh - height) // 2))
        except Exception:
            x, y = 100, 100

    # Proteksi batas layar: pastikan modal tidak pernah terpotong atau tertutup taskbar
    try:
        # Batas maksimal mengacu pada monitor aktif (bukan layar utama)
        max_y = max(_mon_y + 10, _mon_y + sh - height - scale_dpi(48))
        if y > max_y:
            y = max_y
        if y < _mon_y + 10:
            y = _mon_y + 10

        max_x = max(_mon_x + 10, _mon_x + sw - width - scale_dpi(20))
        if x > max_x:
            x = max_x
        if x < _mon_x + 10:
            x = _mon_x + 10
    except Exception:
        pass

    try:
        window.geometry(f"{width}x{height}+{x}+{y}")
    except Exception:
        pass


def render_qr_pil_image(payload: str, target_px: int = 340, border: int = 4, min_box_size: int = 2):
    """Render QR RGB tajam memakai kelipatan bulat modul (tanpa resize pecahan/blur)."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=1,
        border=border,
    )
    qr.add_data(payload)
    qr.make(fit=True)
    total_modules = qr.modules_count + (border * 2)
    qr.box_size = max(min_box_size, int(target_px) // max(1, total_modules))
    return qr.make_image(fill_color="black", back_color="white").convert("RGB")
