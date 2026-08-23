import os
import tkinter as tk
from tkinter import ttk, font
from PIL import Image, ImageTk
import ttkbootstrap as tb

from desktop.locale_id import format_date_id, format_datetime_id, format_rupiah, get_now_wib, setup_indonesian_locale

# Inisialisasi default locale sistem ke id_ID
setup_indonesian_locale()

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
            img = ImageTk.PhotoImage(Image.open(APP_ICON_PNG))
            window.iconphoto(False, img)
            window._app_icon_ref = img
    except Exception:
        try:
            if os.path.exists(APP_ICON_PNG):
                img = ImageTk.PhotoImage(Image.open(APP_ICON_PNG))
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

# Font size definitions
FONT_TITLE = (FONT_NAME, 16, "bold")
FONT_SUBTITLE = (FONT_NAME, 11, "bold")
FONT_LARGE_TOTAL = (FONT_MONO_NAME, 22, "bold")
FONT_BOLD = (FONT_NAME, 10, "bold")
FONT_REGULAR = (FONT_NAME, 10)
FONT_SMALL = (FONT_NAME, 9)
FONT_MONO = (FONT_MONO_NAME, 10)

# -----------------------------------------------------------------------------
# 2. COLOR PALETTE & TOKENS (LIGHT & DARK THEMES)
# -----------------------------------------------------------------------------
# Light Palette (flatly / litera)
BG_MAIN_CANVAS = "#c2f0eb"    # Light Mint Soft Canvas
BG_MAIN = BG_MAIN_CANVAS
BG_SIDEBAR_TEAL = "#008080"   # Classic Brand Teal
BG_SIDEBAR_HOVER = "#006666"  # Darker Teal on Hover
BG_SIDEBAR_ACTIVE = "#004d4d" # Deep Teal on Active
BG_HEADER_WHITE = "#ffffff"   # Pure White Top Header
BG_STATUS_BAR = "#aee6e0"     # Soft Mint Footer

# Header Typography Colors
COLOR_STORE_TITLE = "#0000cc" # Deep Blue Store Name
COLOR_STORE_ADDR = "#000000"  # Bold Black Address
COLOR_STORE_PHONE = "#cc0000" # Bold Red Telephone Number

# General Tokens
TEXT_DARK = "#0f172a"
TEXT_WHITE = "#ffffff"
TEXT_MUTED = "#64748b"

BG_SURFACE = "#ffffff"
BG_CARD = "#ffffff"
BG_INPUT = "#f8fafc"
BORDER_COLOR = "#cbd5e1"

COLOR_BLUE = "#0284c7"
COLOR_BLUE_HOVER = "#0369a1"
COLOR_CYAN = "#008080"
COLOR_GREEN = "#10b981"
COLOR_GREEN_HOVER = "#059669"
COLOR_YELLOW = "#d97706"
COLOR_YELLOW_HOVER = "#b45309"
COLOR_RED = "#dc2626"
COLOR_RED_HOVER = "#b91c1c"
COLOR_PURPLE = "#7c3aed"
COLOR_PURPLE_HOVER = "#6d28d9"

# -----------------------------------------------------------------------------
# 3. TTKBOOTSTRAP THEME CONFIGURATION (flatly / darkly / litera)
# -----------------------------------------------------------------------------
_CURRENT_TB_STYLE = None

def apply_ttk_theme(root, theme_name="flatly"):
    """
    Menerapkan tema ttkbootstrap (flatly / darkly / litera) pada root Tk/Toplevel,
    serta menerapkan icon keranjang belanjaan.
    """
    global _CURRENT_TB_STYLE, FONT_NAME
    FONT_NAME = get_best_font_family()

    set_window_icon(root)

    try:
        if _CURRENT_TB_STYLE is None:
            _CURRENT_TB_STYLE = tb.Style(theme=theme_name)
        else:
            _CURRENT_TB_STYLE.theme_use(theme_name)
        style = _CURRENT_TB_STYLE
    except Exception:
        style = ttk.Style(root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

    # Root Canvas
    is_dark = "dark" in theme_name.lower()
    root_bg = "#1e293b" if is_dark else BG_MAIN_CANVAS
    root.configure(bg=root_bg)

    # Notebook Tabs
    tab_bg = "#0f172a" if is_dark else "#e2e8f0"
    tab_fg = "#ffffff" if is_dark else TEXT_DARK
    style.configure("TNotebook", background=root_bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=tab_bg, foreground=tab_fg, padding=[16, 8], font=(FONT_NAME, 10, "bold"))
    style.map("TNotebook.Tab",
        background=[("selected", BG_SIDEBAR_TEAL), ("active", "#cbd5e1")],
        foreground=[("selected", "#ffffff"), ("active", TEXT_DARK)]
    )

    # Treeview (Data Tables)
    tv_bg = "#0f172a" if is_dark else "#ffffff"
    tv_fg = "#f8fafc" if is_dark else "#0f172a"
    hd_bg = "#1e293b" if is_dark else "#e2e8f0"
    hd_fg = "#ffffff" if is_dark else "#0f172a"

    style.configure("Treeview",
        background=tv_bg,
        foreground=tv_fg,
        fieldbackground=tv_bg,
        rowheight=30,
        font=(FONT_NAME, 10),
        borderwidth=1
    )
    style.configure("Treeview.Heading",
        background=hd_bg,
        foreground=hd_fg,
        font=(FONT_NAME, 10, "bold"),
        padding=[6, 6],
        relief="flat"
    )
    style.map("Treeview",
        background=[("selected", BG_SIDEBAR_TEAL)],
        foreground=[("selected", "#ffffff")]
    )

    # Scrollbars
    style.configure("Vertical.TScrollbar", background="#cbd5e1", troughcolor="#f1f5f9", borderwidth=0, arrowsize=14)

    # Comboboxes
    style.configure("TCombobox", padding=4, font=(FONT_NAME, 9))

    return style

def switch_theme(root, theme_name="flatly"):
    """Mengganti tema antarmuka secara realtime (flatly, darkly, atau litera)."""
    return apply_ttk_theme(root, theme_name=theme_name)

# -----------------------------------------------------------------------------
# 4. WINDOW HELPER: CENTER ON SCREEN & SET ICON
# -----------------------------------------------------------------------------
def center_window(window, width, height, parent=None):
    """
    Memposisikan jendela tepat di tengah layar / parent,
    dan otomatis memasang Logo Keranjang Belanjaan pada titlebar.
    """
    set_window_icon(window)
    window.update_idletasks()
    if parent and parent.winfo_exists() and parent.winfo_viewable():
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_x()
        py = parent.winfo_y()
        x = max(0, px + (pw - width) // 2)
        y = max(0, py + (ph - height) // 2)
    else:
        sw = window.winfo_screenwidth()
        sh = window.winfo_screenheight()
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2)

    window.geometry(f"{width}x{height}+{x}+{y}")
