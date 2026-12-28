import tkinter as tk
from tkinter import ttk, messagebox, font as tkfont
import time
from datetime import datetime
import os
import sys
import threading
import base64
import io
from PIL import Image, ImageTk
from desktop.styles import FONT_MICRO, FONT_SECTION, FONT_SMALL, FONT_SUBTITLE
from desktop.styles import FONT_HERO, FONT_ICON_LG, FONT_ICON_SM, FONT_ITALIC
from desktop.spacing import SP_0, SP_4, SP_8, SP_16

def _setup_windows_dpi():
    if sys.platform == "win32":
        try:
            import ctypes
            try:
                ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
                return
            except Exception:
                pass
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
                return
            except Exception:
                pass
            try:
                ctypes.windll.user32.SetProcessDPIAware()
                return
            except Exception:
                pass
        except Exception:
            pass

_setup_windows_dpi()

from desktop.export_helper import install_safe_file_export_guards
install_safe_file_export_guards()

try:
    import customtkinter as ctk
    from desktop.styles import DPI_SCALE
    ctk.set_widget_scaling(DPI_SCALE)
    ctk.set_window_scaling(1.0)
except Exception:
    pass

from desktop.styles import (
    apply_ttk_theme, set_window_icon, FONT_NAME,
    BG_MAIN, BG_MAIN_CANVAS, BG_SIDEBAR_TEAL,
    BG_HEADER_WHITE, BG_SURFACE_CARD, BORDER_CONTROL, BORDER_DEFAULT, COLOR_PRIMARY,
    COLOR_STORE_TITLE, COLOR_STORE_ADDR, COLOR_STORE_PHONE,
    TEXT_DARK, TEXT_PRIMARY, TEXT_MUTED, TEXT_PLACEHOLDER, TEXT_ON_DARK,
    BG_TEAL_TINT,
    is_widget_alive, scale_dpi,
    TEXT_ERROR, BG_ERROR, COLOR_SUCCESS, BG_SUCCESS, COLOR_WARNING, BG_WARNING, TEXT_WARNING, BG_WARNING_LIGHT,
    TEXT_EMERALD_LIGHT, BG_WARNING_CONTAINER, BG_ERROR_CONTAINER, BG_SUCCESS_LIGHT,
    BG_INPUT_FIELD,
    BG_MODAL_CARD,
    BORDER_FOCUS,
    FONT_BODY,
    FONT_LABEL,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    TEXT_SECONDARY,
    font_px,
)
from desktop.views.button_helper import (
    create_btn_dark, create_btn_primary, create_btn_success, create_btn_secondary, UIButton
)
from desktop.locale_id import get_now_wib, format_date_id
from desktop.config import client_config, save_client_config, update_client_config, SQLITE_DB_PATH
from desktop.logger import get_logger
from desktop.api_client import (
    api_client,
    run_in_background,
    non_blocking_busy,
    get_active_ui_busy_title,
    get_active_ui_busy_root,
    start_ui_pump,
    post_to_ui,
    set_ui_busy_handler,
    get_bg_submit_seq,
)
from desktop.views.login_dialog import LoginDialog
from desktop.views.activation_dialog import ActivationDialog, check_license_status, DEVELOPER_PHONE

# RBAC Menu & Centralized Navigation Registry (Single Source of Truth)
from desktop.widgets.rbac_menu import AutoNumberedMenu, AutoNumberedMenuBar
from desktop.widgets.loading_overlay import LoadingOverlay
from desktop.navigation_registry import (
    FEATURE_REGISTRY,
    TAB_DEFINITIONS,
    MENU_CASCADES,
    LazyViewRegistry,
    get_feature,
    get_tab_permissions,
    get_tab_title,
    get_tab_breadcrumb
)

logger = get_logger("tokoku.gui.main_window")



class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()  # Sembunyikan window utama sesaat saat splash aktif

        # Tampilkan Splash Screen instan agar kasir langsung melihat respons sistem saat aplikasi dibuka
        splash = None
        try:
            splash = tk.Toplevel(self)
            splash.overrideredirect(True)
            splash.attributes("-topmost", True)
            splash.configure(bg=COLOR_PRIMARY)

            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            sx = max(0, (sw - 420) // 2)
            sy = max(0, (sh - 220) // 2)
            splash.geometry(f"420x220+{sx}+{sy}")

            sf = tk.Frame(splash, bg=COLOR_PRIMARY, padx=24, pady=16)
            sf.pack(fill="both", expand=True)

            tk.Label(sf, text="", font=FONT_ICON_LG, bg=COLOR_PRIMARY, fg=TEXT_ON_DARK).pack()
            tk.Label(sf, text="TOKOKU POS & INVENTORY", font=FONT_SUBTITLE, bg=COLOR_PRIMARY, fg=TEXT_ON_DARK).pack(pady=4)
            lbl_splash_status = tk.Label(sf, text="Memuat antarmuka kasir & konfigurasi sistem...", font=FONT_MICRO, bg=COLOR_PRIMARY, fg=TEXT_ON_DARK)
            lbl_splash_status.pack(pady=4)

            pb_splash = ttk.Progressbar(sf, mode="indeterminate", length=280)
            pb_splash.pack(pady=8)
            pb_splash.start(15)

            self.update()
        except Exception:
            splash = None

        self.title("TOKOKU POS KASIR & Inventory")

        # Resolusi Window Adaptif (Full-width pada semua ukuran monitor & DPI)
        self.minsize(1024, 600)
        self.configure(bg=BG_MAIN_CANVAS)
        self.is_kiosk_mode = False

        # Terapkan Tema ttkbootstrap (flatly / darkly / litera) & Shopping Cart Icon
        current_theme = client_config.get("theme", "flatly")
        apply_ttk_theme(self, theme_name=current_theme)
        set_window_icon(self)
        start_ui_pump(self)

        self.current_user = None
        self.active_shift = None
        self.stores = []
        self.active_view_key = None
        self.last_activity_time = time.time()
        self.is_standby_active = False
        self._open_report_windows = {}
        self._open_modals = {}
        self._opening_modals = set()
        self._nav_seq = 0
        self._topbar_busy_timer = None
        self._is_logging_out = False
        # Harus dikirim lewat post_to_ui agar tidak menyentuh Tk dari worker HTTP thread
        api_client.set_session_expired_handler(lambda: post_to_ui(self._handle_session_expired))
        set_ui_busy_handler(self._on_global_ui_busy)

        self._build_menu_bar()
        self._build_header()
        self._build_footer_status()
        self._build_app_body()
        self._bind_global_shortcuts()
        self._setup_idle_activity_listeners()

        # Tutup jendela utama via tombol Close OS (X) dengan konfirmasi keluar
        self.protocol("WM_DELETE_WINDOW", self._do_exit_app)
        self.bind("<Configure>", self._guard_window_state)

        # Update initial auth UI state (menus disabled when logged out)
        self._update_auth_ui_state()

        # Start live digital clock (Asia/Jakarta / WIB)
        self._update_clock()

        # Load dynamic store profile from database
        self._load_stores()

        # Tutup splash dan tampilkan jendela utama secara maksimal
        if splash:
            try:
                splash.destroy()
            except Exception:
                pass

        self.deiconify()

        # Maximized on Launch (Standar aplikasi desktop profesional)
        try:
            self.state("zoomed")
        except Exception:
            pass
        self.after(50, self._ensure_maximized)
        self.after(100, self._apply_close_only_window_decorations)
        self.after(250, self._apply_close_only_window_decorations)
        self.after(500, self._apply_close_only_window_decorations)

        # Cek Lisensi & Modal Login on Launch
        self.after(200, self._check_auth)
        # Pre-warm tabel glyph Segoe UI Emoji di Windows GDI saat pengguna berada di layar login
        # agar buka DashboardView pertama kali turun dari ~580ms -> ~30ms tanpa memperlambat splash
        if sys.platform == "win32" and not os.environ.get("PYTEST_CURRENT_TEST"):
            self.after(450, self._prewarm_emoji_font)

    def _prewarm_emoji_font(self):
        """Memanaskan font Windows Segoe UI Emoji sekali saja di waktu idle layar login."""
        if not is_widget_alive(self) or getattr(self, "_emoji_prewarmed", False):
            return
        self._emoji_prewarmed = True
        try:
            probe = tk.Label(self, text="📊", font=FONT_ICON_SM)
            probe.winfo_reqwidth()
            probe.destroy()
        except Exception:
            pass

    def get_current_monitor_geometry(self):
        """Mendapatkan resolusi fisik monitor tempat window berada (mendukung multi-monitor & High-DPI)."""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                hwnd = self.winfo_id()
                hmonitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST = 2

                class MONITORINFO(ctypes.Structure):
                    _fields_ = [
                        ('cbSize', wintypes.DWORD),
                        ('rcMonitor', wintypes.RECT),
                        ('rcWork', wintypes.RECT),
                        ('dwFlags', wintypes.DWORD)
                    ]
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                if user32.GetMonitorInfoW(hmonitor, ctypes.byref(mi)):
                    return {
                        'mon_w': mi.rcMonitor.right - mi.rcMonitor.left,
                        'mon_h': mi.rcMonitor.bottom - mi.rcMonitor.top,
                        'mon_x': mi.rcMonitor.left,
                        'mon_y': mi.rcMonitor.top,
                        'work_w': mi.rcWork.right - mi.rcWork.left,
                        'work_h': mi.rcWork.bottom - mi.rcWork.top,
                        'work_x': mi.rcWork.left,
                        'work_y': mi.rcWork.top,
                    }
            except Exception:
                pass
        return {
            'mon_w': self.winfo_screenwidth(),
            'mon_h': self.winfo_screenheight(),
            'mon_x': 0,
            'mon_y': 0,
            'work_w': self.winfo_screenwidth(),
            'work_h': self.winfo_screenheight(),
            'work_x': 0,
            'work_y': 0,
        }

    def _ensure_maximized(self):
        """Memastikan jendela mengisi seluruh layar secara proporsional sesuai resolusi monitor."""
        try:
            self.state("zoomed")
        except Exception:
            try:
                self.attributes("-zoomed", True)
            except Exception:
                pass
        self._apply_close_only_window_decorations()

    def _apply_close_only_window_decorations(self):
        """
        Menghilangkan tombol Minimize & Maximize pada titlebar OS sehingga hanya tombol Close (X)
        yang tersedia di pojok kanan atas, serta memblokir aksi double-click dan restore/minimize pada titlebar.
        """
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
                user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
                user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
                user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
                user32.CallWindowProcW.argtypes = [ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user32.CallWindowProcW.restype = ctypes.c_ssize_t

                hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
                if hwnd:
                    self._hwnd = hwnd
                    GWL_STYLE = -16
                    GWLP_WNDPROC = -4
                    WS_MINIMIZEBOX = 0x00020000
                    WS_MAXIMIZEBOX = 0x00010000
                    SWP_FRAMECHANGED = 0x0020
                    SWP_NOMOVE = 0x0002
                    SWP_NOSIZE = 0x0001
                    SWP_NOZORDER = 0x0004
                    SC_RESTORE = 0xF120
                    SC_MINIMIZE = 0xF020
                    SC_MAXIMIZE = 0xF030
                    MF_BYCOMMAND = 0x0000

                    # 1. Cabut bit WS_MINIMIZEBOX dan WS_MAXIMIZEBOX dari Window Style OS
                    style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
                    if style:
                        new_style = (style & ~WS_MINIMIZEBOX & ~WS_MAXIMIZEBOX) & 0xFFFFFFFF
                        user32.SetWindowLongPtrW(hwnd, GWL_STYLE, new_style)
                        user32.SetWindowPos(
                            hwnd, 0, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED
                        )

                    # 2. Hapus perintah Minimize, Maximize, dan Restore dari System Menu
                    hmenu = user32.GetSystemMenu(hwnd, False)
                    if hmenu:
                        user32.DeleteMenu(hmenu, SC_MINIMIZE, MF_BYCOMMAND)
                        user32.DeleteMenu(hmenu, SC_MAXIMIZE, MF_BYCOMMAND)
                        user32.DeleteMenu(hmenu, SC_RESTORE, MF_BYCOMMAND)

                    # 3. Pasang Subclass WNDPROC untuk menghentikan pesan OS secara tuntas
                    if not hasattr(self, "_old_wndproc_ptr"):
                        self._old_wndproc_ptr = user32.GetWindowLongPtrW(hwnd, GWLP_WNDPROC)
                        WM_NCLBUTTONDBLCLK = 0x00A3
                        WM_SYSCOMMAND = 0x0112
                        WM_NCHITTEST = 0x0084
                        WM_NCLBUTTONDOWN = 0x00A1
                        HTCAPTION = 2
                        HTMINBUTTON = 8
                        HTMAXBUTTON = 9

                        WNDPROC_TYPE = ctypes.WINFUNCTYPE(
                            ctypes.c_ssize_t,
                            wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
                        )

                        old_wndproc = self._old_wndproc_ptr
                        call_wndproc = user32.CallWindowProcW

                        def _custom_wndproc(h, msg, wp, lp):
                            try:
                                # Blokir double click pada titlebar/toolbar agar tidak bisa mengecil/un-maximize
                                if msg == WM_NCLBUTTONDBLCLK and wp == HTCAPTION:
                                    return 0
                                # Blokir perintah restore, minimize, maximize
                                if msg == WM_SYSCOMMAND and (wp & 0xFFF0) in (SC_RESTORE, SC_MINIMIZE, SC_MAXIMIZE):
                                    return 0
                                # Blokir klik pada tombol min/max
                                if msg == WM_NCLBUTTONDOWN and wp in (HTMINBUTTON, HTMAXBUTTON):
                                    return 0
                                # Netralkan hit test pada area tombol min/max agar dianggap titlebar biasa
                                if msg == WM_NCHITTEST:
                                    hit = call_wndproc(old_wndproc, h, msg, wp, lp)
                                    if hit in (HTMINBUTTON, HTMAXBUTTON):
                                        return HTCAPTION
                                    return hit
                            except Exception:
                                pass
                            return call_wndproc(old_wndproc, h, msg, wp, lp)

                        # Simpan referensi callback agar tidak di-garbage-collect oleh Python
                        self._wndproc_cb = WNDPROC_TYPE(_custom_wndproc)
                        user32.SetWindowLongPtrW(
                            hwnd, GWLP_WNDPROC,
                            ctypes.cast(self._wndproc_cb, ctypes.c_void_p).value
                        )
            except Exception as e:
                logger.debug(f"Gagal mengatur close-only window decorations: {e}")

    def _guard_window_state(self, event=None):
        """Mencegah jendela utama di-unmaximize atau di-minimize secara tidak sengaja oleh kasir."""
        if event is not None and getattr(event, "widget", None) == self:
            if not getattr(self, "is_kiosk_mode", False):
                try:
                    if self.state() == "normal":
                        self.after_idle(self._ensure_maximized)
                except Exception:
                    pass

    def enter_kiosk_mode(self):
        """Aktifkan mode Kiosk Fullscreen (layar penuh tanpa titlebar/taskbar OS khusus kasir)."""
        try:
            self.geometry("")
            self.attributes("-fullscreen", True)
        except Exception:
            try:
                self.state("zoomed")
            except Exception:
                pass
        self.is_kiosk_mode = True
        if hasattr(self, "header") and self.header.winfo_exists():
            self.header.pack_forget()
        if hasattr(self, "btn_kiosk_toggle"):
            self.btn_kiosk_toggle.configure(text="Keluar Kiosk [F11]")
        if getattr(self, "active_view_key", None) == "pos" and hasattr(self, "content_topbar") and self.content_topbar.winfo_exists():
            self.content_topbar.pack_forget()

    def exit_kiosk_mode(self):
        """Keluar dari mode Kiosk Fullscreen kembali ke jendela maximized biasa."""
        try:
            self.attributes("-fullscreen", False)
            self.geometry("")
            self.state("zoomed")
        except Exception:
            pass
        self.is_kiosk_mode = False
        if hasattr(self, "header") and self.header.winfo_exists():
            if hasattr(self, "body_frame") and self.body_frame.winfo_exists() and self.body_frame.winfo_manager() == "pack":
                self.header.pack(fill="x", side="top", before=self.body_frame)
            else:
                self.header.pack(fill="x", side="top")
        if hasattr(self, "btn_kiosk_toggle"):
            self.btn_kiosk_toggle.configure(text="Kiosk [F11]")
        if hasattr(self, "content_topbar") and self.content_topbar.winfo_exists() and self.active_view_key:
            if hasattr(self, "view_stack") and self.view_stack.winfo_exists() and self.view_stack.winfo_manager() == "pack":
                self.content_topbar.pack(fill="x", side="top", before=self.view_stack)
            else:
                self.content_topbar.pack(fill="x", side="top")
        decor_fn = getattr(self, "_apply_close_only_window_decorations", None)
        if decor_fn:
            self.after(50, decor_fn)

    def toggle_kiosk_fullscreen(self, event=None):
        """Beralih (toggle) antara mode Kiosk Fullscreen dan mode Jendela Biasa."""
        if getattr(self, "is_kiosk_mode", False):
            self.exit_kiosk_mode()
        else:
            self.enter_kiosk_mode()

    # =========================================================================
    # 1. TOP MENU BAR / TOOLBAR (Aplikasi | Pengaturan | Master Data | Pembelian | Penjualan | Transaksi Lain-lain | Operasional | Keuangan | Tutup Periode | Laporan-laporan | About)
    # =========================================================================
    def _build_menu_bar(self):
        self.menubar = AutoNumberedMenuBar(self, bg=BG_HEADER_WHITE, fg=TEXT_PRIMARY, activebackground=BG_SIDEBAR_TEAL, activeforeground=TEXT_ON_DARK)

        for cascade_def in MENU_CASCADES:
            attr_name = cascade_def["attr"]
            cascade_label = cascade_def["label"]
            item_keys = cascade_def["items"]

            menu = AutoNumberedMenu(self.menubar)
            setattr(self, attr_name, menu)

            for feat_key in item_keys:
                feat = FEATURE_REGISTRY[feat_key]

                # Sisipkan separator sebelum item jika diminta konfigurasi
                if feat.get("separator_before"):
                    menu.add_separator()

                # Resolusi aksi perintah (metode MainWindow atau switch_to_tab)
                if "action" in feat:
                    cmd = getattr(self, feat["action"])
                elif "tab" in feat:
                    target_tab = feat["tab"]
                    cmd = lambda t=target_tab: self.switch_to_tab(t)
                else:
                    cmd = None

                menu.add_action(
                    feat.get("icon", ""),
                    feat["title"],
                    command=cmd,
                    perm_keys=feat.get("perm")
                )

            self.menubar.add_cascade_menu(cascade_label, menu=menu)

        self.config(menu=self.menubar)

    # =========================================================================
    # 2. TOP HEADER (Tiga Zona: Identitas Toko, Jam, Cabang & Status)
    # =========================================================================
    def _attach_header_tooltip(self, widget, text_getter):
        """Tooltip ringkas untuk header (muncul hanya bila text_getter() tidak kosong)."""
        state = {"win": None}

        def _hide(event=None):
            tw = state.get("win")
            if tw is not None:
                try:
                    tw.destroy()
                except Exception:
                    pass
                state["win"] = None

        def _show(event=None):
            _hide()
            try:
                tip_text = text_getter()
            except Exception:
                tip_text = ""
            if not tip_text or not is_widget_alive(widget):
                return
            try:
                tw = tk.Toplevel(widget)
                tw.overrideredirect(True)
                tw.attributes("-topmost", True)
                x = widget.winfo_rootx() + scale_dpi(8)
                y = widget.winfo_rooty() + widget.winfo_height() + scale_dpi(4)
                lbl = tk.Label(
                    tw, text=tip_text, font=font_px(FONT_SIZE_CAPTION),
                    bg=TEXT_PRIMARY, fg=TEXT_ON_DARK,
                    padx=scale_dpi(8), pady=scale_dpi(4),
                    relief="flat", justify="left"
                )
                lbl.pack()
                tw.update_idletasks()
                sw = widget.winfo_screenwidth()
                tw_w = tw.winfo_reqwidth()
                if x + tw_w > sw - scale_dpi(8):
                    x = max(scale_dpi(8), sw - tw_w - scale_dpi(8))
                tw.geometry(f"+{x}+{y}")
                state["win"] = tw
            except Exception:
                _hide()

        widget.bind("<Enter>", _show, add="+")
        widget.bind("<Leave>", _hide, add="+")
        widget.bind("<Button-1>", _hide, add="+")
        widget.bind("<Destroy>", _hide, add="+")

    def _clean_store_field(self, value, prefixes):
        text = str(value or "").strip()
        for prefix in prefixes:
            if text.lower().startswith(prefix.lower()):
                text = text[len(prefix):].strip()
        return text

    def _set_store_identity(self, name=None, address=None, phone=None):
        """Perbarui identitas toko satu baris (nama, alamat + telepon) dengan elipsis & tooltip."""
        if name is not None:
            self._store_title_full = str(name).strip()
        if address is not None:
            self._store_addr_full = self._clean_store_field(address, ("Alamat:",))
        if phone is not None:
            self._store_phone_full = self._clean_store_field(phone, ("Telp:", "Telp."))

        if hasattr(self, "lbl_store_phone") and is_widget_alive(self.lbl_store_phone):
            self.lbl_store_phone.configure(text=self._store_phone_full)
        self._refresh_store_identity_elision()

    def _elide_text(self, text, font_spec, max_width_px):
        if not text:
            return "", False
        if max_width_px <= scale_dpi(16):
            return "…", True
        try:
            f = tkfont.Font(font=font_spec)
            if f.measure(text) <= max_width_px:
                return text, False
            ellipsis = "…"
            lo, hi = 0, len(text)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if f.measure(text[:mid].rstrip() + ellipsis) <= max_width_px:
                    lo = mid
                else:
                    hi = mid - 1
            return (text[:lo].rstrip() + ellipsis) if lo > 0 else ellipsis, True
        except Exception:
            return text, False

    def _refresh_store_identity_elision(self, event=None):
        if not hasattr(self, "lbl_store_title") or not is_widget_alive(self.lbl_store_title):
            return
        if not hasattr(self, "lbl_store_addr") or not is_widget_alive(self.lbl_store_addr):
            return

        title_full = getattr(self, "_store_title_full", "")
        addr_part = getattr(self, "_store_addr_full", "")
        phone_part = getattr(self, "_store_phone_full", "")
        parts = [p for p in (addr_part, phone_part) if p and p != "-"]
        contact_full = " • ".join(parts) if parts else "-"
        self._store_contact_full = contact_full

        avail_w = 0
        if hasattr(self, "info_frame") and is_widget_alive(self.info_frame):
            avail_w = self.info_frame.winfo_width()
        if avail_w <= 1 and hasattr(self, "store_header_box") and is_widget_alive(self.store_header_box):
            box_w = self.store_header_box.winfo_width()
            logo_w = 0
            if hasattr(self, "lbl_store_logo") and is_widget_alive(self.lbl_store_logo) and self.lbl_store_logo.winfo_manager():
                logo_w = self.lbl_store_logo.winfo_width() + scale_dpi(8)
            avail_w = max(0, box_w - logo_w)

        if avail_w <= 1:
            self._store_title_truncated = False
            self._store_addr_truncated = False
            self.lbl_store_title.configure(text=title_full)
            self.lbl_store_addr.configure(text=contact_full)
            return

        safe_w = max(scale_dpi(24), avail_w - scale_dpi(4))
        t_disp, t_trunc = self._elide_text(title_full, font_px(16, "bold"), safe_w)
        c_disp, c_trunc = self._elide_text(contact_full, font_px(12), safe_w)
        self._store_title_truncated = t_trunc
        self._store_addr_truncated = c_trunc
        self.lbl_store_title.configure(text=t_disp)
        self.lbl_store_addr.configure(text=c_disp)

    def _build_header(self):
        pad_x = scale_dpi(16)
        pad_y = scale_dpi(8)
        gap = scale_dpi(8)

        self.header = tk.Frame(self, bg=BG_HEADER_WHITE, height=scale_dpi(72), relief="flat")
        self.header.pack(fill="x", side="top")
        self.header.grid_propagate(False)
        self.header.grid_rowconfigure(0, weight=1)
        self.header.grid_columnconfigure(0, weight=1, minsize=scale_dpi(180))
        self.header.grid_columnconfigure(1, weight=0)
        self.header.grid_columnconfigure(2, weight=0)

        # Zona 1 — Kiri (melebar): logo opsional + nama toko (16 bold) + alamat & telepon satu baris (12)
        self.store_header_box = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        self.store_header_box.grid(row=0, column=0, sticky="ew", padx=(pad_x, gap), pady=pad_y)

        self.lbl_store_logo = tk.Label(self.store_header_box, bg=BG_HEADER_WHITE)

        self.info_frame = tk.Frame(self.store_header_box, bg=BG_HEADER_WHITE)
        self.info_frame.pack(side="left", fill="x", expand=True)

        self._store_title_full = "EMS SOFT"
        self._store_addr_full = "GRIYA BERINGIN ASRI BLOCK E, NO 29 RT 02 RW 13 SEMARANG"
        self._store_phone_full = "082243311441"
        self._store_contact_full = f"{self._store_addr_full} • {self._store_phone_full}"
        self._store_title_truncated = False
        self._store_addr_truncated = False

        self.lbl_store_title = tk.Label(
            self.info_frame, text=self._store_title_full,
            font=font_px(16, "bold"), fg=TEXT_PRIMARY, bg=BG_HEADER_WHITE, anchor="w"
        )
        self.lbl_store_title.pack(fill="x", anchor="w")

        self.lbl_store_addr = tk.Label(
            self.info_frame, text=self._store_contact_full,
            font=font_px(12), fg=TEXT_SECONDARY, bg=BG_HEADER_WHITE, anchor="w"
        )
        self.lbl_store_addr.pack(fill="x", anchor="w")

        # Kompatibilitas atribut lama (tidak di-pack karena digabung satu baris dengan alamat)
        self.lbl_store_phone = tk.Label(
            self.info_frame, text=self._store_phone_full,
            font=font_px(12), fg=TEXT_SECONDARY, bg=BG_HEADER_WHITE
        )

        self.info_frame.bind("<Configure>", self._refresh_store_identity_elision, add="+")
        self._attach_header_tooltip(
            self.lbl_store_title,
            lambda: self._store_title_full if getattr(self, "_store_title_truncated", False) else ""
        )
        self._attach_header_tooltip(
            self.lbl_store_addr,
            lambda: self._store_contact_full if getattr(self, "_store_addr_truncated", False) else ""
        )

        # Zona 2 — Tengah: jam (20 bold) & tanggal (12), di kolom grid agar tidak pernah bertumpuk
        now_wib = get_now_wib()
        center_clock_box = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        center_clock_box.grid(row=0, column=1, padx=pad_x, pady=pad_y)

        self.lbl_clock_time = tk.Label(
            center_clock_box, text=f"{now_wib.strftime('%H.%M.%S')} WIB",
            font=font_px(20, "bold"), fg=TEXT_PRIMARY, bg=BG_HEADER_WHITE
        )
        self.lbl_clock_time.pack(anchor="center")

        self.lbl_clock_date = tk.Label(
            center_clock_box, text=format_date_id(now_wib),
            font=font_px(12), fg=TEXT_SECONDARY, bg=BG_HEADER_WHITE
        )
        self.lbl_clock_date.pack(anchor="center")

        # Zona 3 — Kanan: Baris 1 (Cabang + Siaga 32px), Baris 2 (4 badge sejajar 24px, jarak 8px)
        right_frame = tk.Frame(self.header, bg=BG_HEADER_WHITE)
        right_frame.grid(row=0, column=2, sticky="e", padx=(gap, pad_x), pady=scale_dpi(4))

        store_box = tk.Frame(right_frame, bg=BG_HEADER_WHITE)
        store_box.pack(anchor="e")
        store_box.grid_rowconfigure(0, minsize=scale_dpi(32))

        tk.Label(
            store_box, text="Cabang:", font=font_px(12), fg=TEXT_SECONDARY, bg=BG_HEADER_WHITE
        ).grid(row=0, column=0, padx=(0, gap), sticky="w")

        self.cb_store = ttk.Combobox(store_box, state="readonly", width=22, font=font_px(12))
        self.cb_store.grid(row=0, column=1, padx=(0, gap), sticky="ew")
        self.cb_store.bind("<<ComboboxSelected>>", self._on_store_change)
        self._attach_header_tooltip(self.cb_store, lambda: self.cb_store.get() if is_widget_alive(self.cb_store) else "")

        # Tombol Siaga [Ctrl+L]: secondary 32px (bukan badge kuning)
        self.btn_ticker_standby = create_btn_secondary(
            store_box, text="Siaga [Ctrl+L]", size="sm",
            font=font_px(12, "bold"), padx=scale_dpi(10), pady=0,
            command=self.enter_standby_mode
        )
        self.btn_ticker_standby.grid(row=0, column=2, sticky="ns")

        # Baris 2: pengguna, station dan mode, shift, lisensi (tinggi 24px sejajar, jarak 8px)
        badge_row = tk.Frame(right_frame, bg=BG_HEADER_WHITE)
        badge_row.pack(anchor="e", pady=(scale_dpi(4), 0))
        badge_row.grid_rowconfigure(0, minsize=scale_dpi(24))

        badge_font = font_px(12, "bold")
        badge_padx = scale_dpi(8)

        self.lbl_status_user = tk.Label(
            badge_row, text="USER : <NONE>", font=badge_font,
            fg=TEXT_SECONDARY, bg=BG_MAIN, padx=badge_padx, pady=0, relief="flat", bd=0
        )
        self.lbl_status_user.grid(row=0, column=0, padx=(0, gap), sticky="ns")

        station_name = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        self.lbl_status_station = tk.Label(
            badge_row, text=f"{station_name} (Online)", font=badge_font,
            fg=TEXT_PRIMARY, bg=BG_MAIN, padx=badge_padx, pady=0, relief="flat", bd=0
        )
        self.lbl_status_station.grid(row=0, column=1, padx=(0, gap), sticky="ns")
        self._attach_header_tooltip(
            self.lbl_status_station,
            self._get_station_status_tooltip,
        )

        self.lbl_shift_badge = tk.Label(
            badge_row, text="Shift Ditutup", font=badge_font,
            fg=TEXT_WARNING, bg=BG_WARNING, padx=badge_padx, pady=0, relief="flat", bd=0
        )
        self.lbl_shift_badge.grid(row=0, column=2, padx=(0, gap), sticky="ns")
        self._attach_header_tooltip(
            self.lbl_shift_badge,
            lambda: "Shift lintas hari — segera tutup shift" if (self.active_shift and self.active_shift.get("is_cross_day")) else ""
        )

        self.lbl_license_badge = tk.Label(
            badge_row, text="Cek Lisensi...", font=badge_font,
            fg=TEXT_SECONDARY, bg=BG_MAIN, padx=badge_padx, pady=0, relief="flat", bd=0
        )
        self.lbl_license_badge.grid(row=0, column=3, padx=0, sticky="ns")

        self._update_store_logo()

    def _update_store_logo(self, logo_data=None):
        if not hasattr(self, "lbl_store_logo") or not self.lbl_store_logo.winfo_exists():
            return
        if logo_data is None and client_config.get("store_logo"):
            logo_data = client_config.get("store_logo")

        if not logo_data:
            self.lbl_store_logo.pack_forget()
            self._header_logo_img = None
            self._refresh_store_identity_elision()
            return

        try:
            raw_b64 = str(logo_data)
            if "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1]
            img_bytes = base64.b64decode(raw_b64)
            img = Image.open(io.BytesIO(img_bytes))
            # Proporsional tinggi maks 48px dan lebar maks 80px (terskala DPI)
            img.thumbnail((scale_dpi(80), scale_dpi(48)), Image.Resampling.LANCZOS)
            self._header_logo_img = ImageTk.PhotoImage(img)
            self.lbl_store_logo.configure(image=self._header_logo_img)
            if hasattr(self, "info_frame") and self.info_frame.winfo_exists():
                self.lbl_store_logo.pack(side="left", padx=(0, scale_dpi(8)), before=self.info_frame, anchor="center")
            else:
                self.lbl_store_logo.pack(side="left", padx=(0, scale_dpi(8)), anchor="center")
        except Exception as e:
            logger.warning(f"Gagal memuat logo toko di header: {e}")
            self.lbl_store_logo.pack_forget()
            self._header_logo_img = None
        self._refresh_store_identity_elision()

    # =========================================================================
    # 2.5 FOOTER STATUS BAR (Ditiadakan: redundan dengan status header)
    # =========================================================================
    def _build_footer_status(self):
        self.footer_ticker_bar = None
        self.lbl_server_status = None

    # =========================================================================
    # 3. BODY LAYOUT: FULL-WIDTH MAIN CANVAS & QUICK LAUNCHER (ZERO-SIDEBAR REFLOW)
    # =========================================================================
    def _build_app_body(self):
        self.body_frame = tk.Frame(self, bg=BG_MAIN_CANVAS)
        self.body_frame.pack(fill="both", expand=True)

        # Full-Width Layout: Sidebar fisik ditiadakan dan digantikan oleh Quick Action Launcher di Dashboard.
        # Seluruh tampilan sub-view kini memiliki 100% lebar layar tanpa jeda freeze/stutter saat transisi.
        self.content_container = tk.Frame(self.body_frame, bg=BG_MAIN_CANVAS)
        self.content_container.pack(fill="both", expand=True)

        self.nav_buttons = {}  # Legacy stub dict untuk kompatibilitas test suite

        # Content Topbar (48px: breadcrumb kiri; Segarkan [F5] & Kiosk [F11] secondary kanan)
        self.content_topbar = tk.Frame(
            self.content_container, bg=BG_SURFACE_CARD, height=scale_dpi(48),
            highlightthickness=1, highlightbackground=BORDER_DEFAULT
        )
        self.content_topbar.pack(fill="x", side="top")
        self.content_topbar.pack_propagate(False)

        self.btn_back_home = create_btn_secondary(
            self.content_topbar, text="⬅ Menu Utama (Dashboard)", size="sm", command=self.close_active_view
        )
        # Disembunyikan secara default; ditampilkan hanya saat membuka sub-view non-dashboard

        self.lbl_current_view_title = tk.Label(
            self.content_topbar, text="Dashboard Utama", font=font_px(FONT_SIZE_BODY, "bold"),
            fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_current_view_title.pack(side="left", padx=(scale_dpi(16), scale_dpi(8)))

        # Tombol Toggle Kiosk Fullscreen di Kanan Topbar (secondary)
        self.btn_kiosk_toggle = create_btn_secondary(
            self.content_topbar, text="Kiosk [F11]", size="sm", command=self.toggle_kiosk_fullscreen
        )
        self.btn_kiosk_toggle.pack(side="right", padx=(0, scale_dpi(16)))

        self.btn_topbar_refresh = create_btn_secondary(
            self.content_topbar, text="Segarkan [F5]", size="sm", command=self._shortcut_f5_refresh
        )
        self.btn_topbar_refresh.pack(side="right", padx=(0, scale_dpi(8)))

        self.lbl_topbar_sync = tk.Label(
            self.content_topbar, text="", font=font_px(FONT_SIZE_CAPTION), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_topbar_sync.pack(side="right", padx=(0, scale_dpi(12)))

        self._topbar_busy_box = None
        self._active_busy_overlay = None

        # View Stack Container (Full Width 100%)
        self.view_stack = tk.Frame(self.content_container, bg=BG_MAIN_CANVAS)
        self.view_stack.pack(fill="both", expand=True)
        self.view_stack.grid_rowconfigure(0, weight=1)
        self.view_stack.grid_columnconfigure(0, weight=1)
        self.view_stack.grid_propagate(False)

        # Reusable instant LoadingOverlay (<2ms) untuk transisi antar tab
        self._loading_overlay = LoadingOverlay(self.view_stack, bg=BG_MAIN_CANVAS)

        # Default Empty Mint Canvas Frame with Centered Lock Screen Card
        self.home_canvas = tk.Frame(self.view_stack, bg=BG_MAIN_CANVAS)
        self.home_canvas.grid(row=0, column=0, sticky="nsew")
        self._build_lock_screen()

        # Initialize Sub-Views lazily on-demand (Memory & Startup Optimization)
        self.views = LazyViewRegistry(self.view_stack, self)

        # Start with clean home canvas
        self.close_active_view()

    # =========================================================================
    # 4. LIVE CLOCK & HOVER HANDLERS (INDONESIA ASIA/JAKARTA WIB)
    # =========================================================================
    def _update_clock(self):
        now_wib = get_now_wib()
        date_str = format_date_id(now_wib)
        time_str = now_wib.strftime("%H.%M.%S")
        self.lbl_clock_date.configure(text=date_str)
        self.lbl_clock_time.configure(text=f"{time_str} WIB")
        self.after(1000, self._update_clock)


    def _build_lock_screen(self):
        # Container for Lock Screen inside home_canvas
        self.lock_screen_frame = tk.Frame(self.home_canvas, bg=BG_MAIN_CANVAS)
        self.lock_screen_frame.place(relx=0.5, rely=0.48, anchor="center")

        lock_card = tk.Frame(
            self.lock_screen_frame, bg=BG_SURFACE_CARD,
            highlightbackground=BORDER_DEFAULT, highlightcolor=BORDER_DEFAULT, highlightthickness=1,
            padx=32, pady=24
        )
        lock_card.pack(padx=16, pady=16)

        lbl_icon = tk.Label(lock_card, text="Kunci", font=FONT_HERO, bg=BG_SURFACE_CARD, fg=COLOR_PRIMARY)
        lbl_icon.pack(pady=(0, 4))

        tk.Label(
            lock_card, text="Sistem POS Tokoku Terkunci",
            font=FONT_SECTION, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(pady=(0, 4))

        tk.Label(
            lock_card,
            text="Seluruh menu dan transaksi kasir dinonaktifkan sementara.\nSilakan login menggunakan akun kasir / supervisor / admin yang terdaftar.",
            font=FONT_SMALL, fg=TEXT_PLACEHOLDER, bg=BG_SURFACE_CARD, justify="center",
            wraplength=480
        ).pack(pady=(0, 16))

        btn_login_center = create_btn_primary(
            lock_card, text="Masuk ke Aplikasi", size="md", command=self._open_login_modal
        )
        btn_login_center.pack(pady=(0, 12))

        tk.Label(
            lock_card, text="Hubungi Administrator Toko jika Anda belum memiliki akun akses.",
            font=FONT_ITALIC, fg=TEXT_MUTED, bg=BG_SURFACE_CARD,
            wraplength=480
        ).pack(pady=(0, 0))

    def _guard(self, perm_keys=None, deny_msg=None, admin_only=False, feature_key=None) -> bool:
        """
        Helper terpadu untuk memeriksa autentikasi dan otorisasi sebelum membuka dialog/fitur.
        Dapat menerima `feature_key` untuk mengambil konfigurasi izin dan judul secara otomatis dari FEATURE_REGISTRY.
        Mengembalikan True jika aksi diizinkan, False jika diblokir.
        """
        if feature_key:
            feat = get_feature(feature_key)
            if feat:
                if perm_keys is None:
                    perm_keys = feat.get("perm")
                if not admin_only and feat.get("admin_only"):
                    admin_only = True
                if deny_msg is None:
                    title = feat.get("title", feature_key)
                    deny_msg = f"Role akun Anda tidak memiliki hak akses ke fitur '{title}'!"

        if not self.current_user:
            messagebox.showwarning("Akses Ditolak", "Silakan login terlebih dahulu!", parent=self)
            self._open_login_modal()
            return False

        if admin_only:
            role_str = str(self.current_user.get("role") or self.current_user.get("role_name") or "").strip().lower()
            user_perms = self.current_user.get("permissions") or []
            if role_str != "admin" and not (isinstance(user_perms, list) and "*" in user_perms):
                messagebox.showerror(
                    "Akses Ditolak (Khusus Admin)",
                    deny_msg or "Menu ini hanya dapat diakses dan dijalankan oleh pengguna dengan Role Administrator!",
                    parent=self
                )
                return False
            return True

        if perm_keys and not self.has_permission(perm_keys):
            messagebox.showwarning(
                "Akses Ditolak",
                deny_msg or "Role akun Anda tidak memiliki hak akses ke menu ini!",
                parent=self
            )
            return False

        return True

    def has_permission(self, perm_keys):
        """
        Memeriksa apakah akun pengguna saat ini memiliki izin untuk modul yang diminta.
        Role 'Admin' selalu memiliki hak akses penuh (100%).
        """
        if not self.current_user:
            return False

        role_str = str(self.current_user.get("role") or self.current_user.get("role_name") or "").strip().lower()
        if role_str == "admin":
            return True

        user_perms = self.current_user.get("permissions")
        if isinstance(user_perms, list) and "*" in user_perms:
            return True
        if user_perms is None:
            logger.warning(
                f"Field 'permissions' tidak ditemukan pada objek current_user '{self.current_user.get('username')}'. "
                f"Menggunakan fallback default role permissions. Pastikan API backend mengembalikan data permission eksplisit."
            )
            try:
                from app.permissions_registry import get_default_role_permissions
                user_perms = get_default_role_permissions(self.current_user.get("role") or "Cashier")
            except ImportError:
                # Desktop standalone fallback without backend package
                role_clean = str(self.current_user.get("role") or "").strip().lower()
                if role_clean in ("supervisor", "supervisor toko"):
                    user_perms = [
                        "pos", "pos_return", "pos_history", "pos_void", "shift_open",
                        "shift_cash_move", "shift_close", "master_products", "master_categories",
                        "master_customers", "master_promos", "report_stock_card", "inventory_opname",
                        "inventory_opname_start", "inventory_opname_count", "inventory_opname_finalize",
                        "purchase_request", "purchase_request_approval", "purchase_order",
                        "purchase_receipt", "purchase_return", "report_sales", "dashboard_analytics"
                    ]
                else:
                    user_perms = [
                        "pos", "pos_history", "shift_open", "shift_cash_move", "shift_close",
                        "master_customers", "dashboard_analytics"
                    ]

        if isinstance(perm_keys, str):
            perm_keys = [perm_keys]

        return any(k in user_perms for k in perm_keys)

    def _update_auth_ui_state(self):
        is_logged_in = self.current_user is not None

        # 1. Update Menubar Cascades & Menu Commands based on Granular Permissions
        if hasattr(self, "menubar") and hasattr(self.menubar, "update_permissions"):
            try:
                self.menubar.update_permissions(self.has_permission, is_logged_in)
            except Exception as e:
                logger.error(f"Error updating menubar permissions: {e}")

        # Update login/logout button on menu_app secara dinamis tanpa indeks tetap
        if hasattr(self, "menu_app") and hasattr(self.menu_app, "update_action_by_keyword"):
            try:
                if is_logged_in:
                    if not self.menu_app.update_action_by_keyword("login", "2. Ganti Kasir / Logout Sesi", command=self._do_logout, state="normal"):
                        self.menu_app.update_action_by_keyword("ganti kasir", "2. Ganti Kasir / Logout Sesi", command=self._do_logout, state="normal")
                else:
                    if not self.menu_app.update_action_by_keyword("ganti kasir", "2. Login ke Sistem", command=self._open_login_modal, state="normal"):
                        self.menu_app.update_action_by_keyword("login", "2. Login ke Sistem", command=self._open_login_modal, state="normal")
            except Exception as e:
                logger.debug(f"Gagal update auth label menu_app: {e}")


        # 3. Update Statusbar User Display
        self._update_statusbar_user()

        # Update status tombol Siaga di header
        if hasattr(self, "btn_ticker_standby") and self.btn_ticker_standby:
            try:
                self.btn_ticker_standby.configure(state="normal" if is_logged_in else "disabled")
            except Exception:
                pass

        # 4. Lock Screen Frame on Home Canvas
        if hasattr(self, "lock_screen_frame"):
            if not is_logged_in:
                self.lock_screen_frame.place(relx=0.5, rely=0.48, anchor="center")
            else:
                self.lock_screen_frame.place_forget()

    # =========================================================================
    # 6. VIEW NAVIGATION, LOADING FEEDBACK & SINGLETON MODALS
    # =========================================================================
    def _resolve_active_busy_window(self):
        """Tentukan jendela aktif (laporan standalone, modal, atau jendela utama) untuk kartu LoadingOverlay."""
        busy_root = get_active_ui_busy_root()
        if is_widget_alive(busy_root):
            try:
                top = busy_root.winfo_toplevel()
                if is_widget_alive(top) and top.winfo_viewable():
                    return top
            except Exception:
                pass
        try:
            focused = self.focus_get()
            if is_widget_alive(focused):
                top = focused.winfo_toplevel()
                if is_widget_alive(top):
                    return top
        except Exception:
            pass
        return self

    def _on_global_ui_busy(self, is_busy: bool):
        """Tampilkan kartu LoadingOverlay di tengah jendela aktif (delay 400ms, tampil minimal 500ms)."""
        if not is_widget_alive(self):
            return
        if is_busy:
            target_win = self._resolve_active_busy_window()
            if not is_widget_alive(target_win):
                return
            prev_ov = getattr(self, "_active_busy_overlay", None)
            ov = getattr(target_win, "_global_loading_overlay", None)
            if not is_widget_alive(ov):
                ov = LoadingOverlay(target_win, bg=BG_MAIN_CANVAS)
                target_win._global_loading_overlay = ov
            if prev_ov is not None and prev_ov is not ov and is_widget_alive(prev_ov):
                prev_ov.hide()
            self._active_busy_overlay = ov
            title = get_active_ui_busy_title() or "Memuat data..."
            ov.show_delayed(title=title, subtitle="Mohon tunggu sebentar...", delay_ms=400)
        else:
            ov = getattr(self, "_active_busy_overlay", None)
            if ov is None:
                return
            if is_widget_alive(ov):
                ov.hide_delayed(min_visible_ms=500)
            else:
                self._active_busy_overlay = None

    def _set_busy_cursor(self, busy: bool):
        try:
            if is_widget_alive(self):
                self.configure(cursor="watch" if busy else "")
        except Exception:
            pass

    def _open_singleton_modal(self, modal_key: str, factory):
        """
        Membuka modal dialog dengan singleton & re-entrancy guard (anti double-click / grab_set deadlock).
        Jika modal dengan key sama sudah terbuka, jendela lama diangkat ke depan dan difokuskan.
        """
        if not hasattr(self, "_open_modals") or not isinstance(self._open_modals, dict):
            self._open_modals = {}
        if not hasattr(self, "_opening_modals") or not isinstance(self._opening_modals, set):
            self._opening_modals = set()

        if modal_key in self._opening_modals:
            return None

        existing = self._open_modals.get(modal_key)
        if existing is not None and is_widget_alive(existing):
            try:
                existing.deiconify()
                existing.lift()
                existing.focus_force()
            except Exception as exc:
                logger.debug(f"Gagal memfokuskan modal '{modal_key}': {exc}")
            return existing

        self._opening_modals.add(modal_key)
        self._set_busy_cursor(True)
        try:
            dlg = factory()
            if dlg is not None and is_widget_alive(dlg):
                self._open_modals[modal_key] = dlg

                def _on_destroy(event, k=modal_key, w=dlg):
                    if event.widget is w and self._open_modals.get(k) is w:
                        self._open_modals.pop(k, None)

                try:
                    dlg.bind("<Destroy>", _on_destroy, add="+")
                except Exception:
                    pass
            return dlg
        finally:
            self._opening_modals.discard(modal_key)
            self._set_busy_cursor(False)

    def _open_procurement_tab(self, sub_tab_idx=0):
        if not self._guard(
            feature_key="procurement",
            deny_msg="Role akun Anda tidak memiliki izin untuk mengakses modul Pengadaan & Pembelian!"
        ):
            return

        def _select_subtab(proc_view):
            if not proc_view:
                return
            if hasattr(proc_view, "select_tab"):
                try:
                    proc_view.select_tab(sub_tab_idx)
                except Exception as e:
                    logger.debug(f"Gagal memilih sub-tab procurement {sub_tab_idx}: {e}")
            elif hasattr(proc_view, "notebook") and hasattr(proc_view.notebook, "tabs"):
                if isinstance(sub_tab_idx, int) and 0 <= sub_tab_idx < len(proc_view.notebook.tabs()):
                    try:
                        proc_view.notebook.select(sub_tab_idx)
                    except Exception as e:
                        logger.debug(f"Gagal memilih sub-tab procurement idx {sub_tab_idx}: {e}")

        self.switch_to_tab("procurement", on_ready=_select_subtab)

    def _open_procurement_po(self):
        """⚡ Navigasi ke Purchase Order (PO Supplier Resmi)."""
        self.switch_to_tab("procurement_po")

    def _open_procurement_return(self):
        """⚡ Navigasi ke Retur Pembelian ke Supplier."""
        self.switch_to_tab("procurement_return")

    def _configure_topbar_for_tab(self, tab_name):
        self.lbl_current_view_title.configure(text=get_tab_breadcrumb(tab_name))
        if not hasattr(self, "btn_back_home"):
            return
        if tab_name in ("dashboard",):
            # Selalu pack_forget tanpa syarat winfo_ismapped() agar tersembunyi juga sebelum window ter-map
            self.btn_back_home.pack_forget()
            try:
                self.lbl_current_view_title.pack_configure(padx=(scale_dpi(16), scale_dpi(8)))
            except Exception:
                pass
            return
        cmd = self.close_pos_view if tab_name == "pos" else self.close_active_view
        self.btn_back_home.configure(text="⬅ Menu Utama (Dashboard)", command=cmd)
        target = self.btn_back_home._geom_target() if hasattr(self.btn_back_home, "_geom_target") else None
        geom_widget = target or self.btn_back_home
        is_packed = bool(geom_widget.winfo_manager()) if isinstance(geom_widget, tk.Widget) else bool(geom_widget.winfo_ismapped())
        if not is_packed:
            self.btn_back_home.pack(side="left", padx=(scale_dpi(16), scale_dpi(8)), before=self.lbl_current_view_title)
        try:
            self.lbl_current_view_title.pack_configure(padx=(0, scale_dpi(8)))
        except Exception:
            pass

    def _activate_tab_view(self, tab_name, view, prev_view, t_nav_start, t_build_end, on_ready=None):
        # Keluarkan view latar dari manajer grid agar Tk hanya menghitung geometri halaman aktif
        if prev_view is not None and prev_view is not view and hasattr(prev_view, "grid_remove"):
            try:
                prev_view.grid_remove()
            except Exception:
                pass
        if hasattr(self, "home_canvas") and self.home_canvas and self.home_canvas.winfo_exists():
            try:
                if self.home_canvas is not view:
                    self.home_canvas.grid_remove()
            except Exception:
                pass
        if hasattr(view, "grid"):
            try:
                view.grid(row=0, column=0, sticky="nsew")
            except Exception:
                pass
        view.tkraise()
        t_layout_end = time.perf_counter()

        # Setup tombol kembali dan judul breadcrumb
        MainWindow._configure_topbar_for_tab(self, tab_name)

        # Trigger async data loader on-demand
        if tab_name == "pos":
            # Mode Penjualan: Otomatis aktifkan Kiosk Fullscreen & sembunyikan topbar agar layar lega
            self.enter_kiosk_mode()
            if hasattr(self, "content_topbar") and self.content_topbar.winfo_exists() and self.content_topbar.winfo_ismapped():
                self.content_topbar.pack_forget()
            if hasattr(view, "update_shift_header"):
                view.update_shift_header()
            already_init_loaded = bool(getattr(view, "_init_pos_loaded", False))
            if already_init_loaded:
                view._init_pos_loaded = False
            if not already_init_loaded:
                if hasattr(view, "load_catalog"):
                    view.load_catalog()
                if hasattr(view, "load_active_promotions"):
                    view.load_active_promotions()
                if hasattr(view, "_load_ppn_config"):
                    view._load_ppn_config()
            if hasattr(view, "focus_scanner"):
                view.focus_scanner()
            if hasattr(view, "ensure_promo_polling"):
                view.ensure_promo_polling()
        else:
            if hasattr(self, "content_topbar") and self.content_topbar.winfo_exists():
                if not self.content_topbar.winfo_ismapped():
                    if hasattr(self, "view_stack") and self.view_stack.winfo_exists() and self.view_stack.winfo_manager() == "pack":
                        self.content_topbar.pack(fill="x", side="top", before=self.view_stack)
                    else:
                        self.content_topbar.pack(fill="x", side="top")
            loader_name = (TAB_DEFINITIONS.get(tab_name) or {}).get("loader", "load_data")
            loader_fn = getattr(view, loader_name, None) or getattr(view, "load_data", None)
            if tab_name == "shift":
                if loader_fn:
                    loader_fn()
            elif loader_fn:
                # Freshness guard 20 detik: cegah pengosongan & render ulang tabel jika baru dibuka
                now_ts = time.time()
                last_load = getattr(view, "_last_nav_load_ts", 0)
                if now_ts - last_load > 20:
                    view._last_nav_load_ts = now_ts
                    loader_fn()
            self.set_topbar_sync_time(f"{get_now_wib().strftime('%H.%M.%S')} WIB")

        if callable(on_ready):
            try:
                on_ready(view)
            except Exception as exc:
                logger.debug(f"Error pada callback on_ready tab '{tab_name}': {exc}")

        t_end = time.perf_counter()
        total_ms = (t_end - t_nav_start) * 1000.0
        log_fn = logger.warning if total_ms >= 50.0 else logger.debug
        log_fn(
            f"[PERF] switch_to_tab('{tab_name}'): total={total_ms:.1f}ms "
            f"(build={(t_build_end - t_nav_start) * 1000.0:.1f}ms, "
            f"layout={(t_layout_end - t_build_end) * 1000.0:.1f}ms, "
            f"loader={(t_end - t_layout_end) * 1000.0:.1f}ms)"
        )

    def switch_to_tab(self, tab_name, on_ready=None):
        if tab_name != "home":
            req_perms = get_tab_permissions(tab_name)
            role_name = (self.current_user.get("role") or self.current_user.get("role_name") or "Pengguna") if self.current_user else "Pengguna"
            if not self._guard(
                perm_keys=req_perms,
                deny_msg=(
                    f"Role akun Anda [{role_name}] tidak memiliki izin untuk mengakses menu '{get_tab_title(tab_name)}'.\n\n"
                    f"Silakan hubungi Administrator Toko jika Anda membutuhkan akses ke fitur ini."
                ),
                feature_key=tab_name
            ):
                return

        # Standalone Report Interception (GEMINI.md Bab 8.7 & 8.8)
        # Khusus laporan analitis formal & audit dari Menu J. Laporan-laporan
        standalone_dispatch = {
            "report_sales": self._open_report_sales_summary,
            "report_sales_detail": self._open_report_sales_detail,
            "report_sales_items": self._open_report_sales_items,
            "report_sales_return": self._open_report_sales_return,
            "report_promo_usage": self._open_report_promo_usage,
            "report_purchase_bpb": self._open_report_purchase_bpb,
            "report_purchase_return": self._open_report_purchase_return,
            "report_financial": self._open_report_financial,
            "report_tax": self._open_report_tax_recap,
            "report_stock_overview": self._open_stock_overview_dialog,
            "report_stock_card": self._open_stock_card_dialog,
            "report_movement_summary": self._open_movement_summary_dialog,
            "report_kkso": self._open_kkso_report_dialog,
            "report_accounting_ap": self._open_report_accounting_ap,
            "report_accounting_ar": self._open_report_accounting_ar,
            "report_product_abc": self._open_report_product_abc,
            "report_dead_stock": self._open_report_dead_stock,
            "report_cashier_audit": self._open_report_cashier_audit,
            "report_cart_void": self._open_report_cart_void,
            "report_attendance": self._open_report_attendance,
            "report_owner_insights": self._open_report_owner_insights,
        }

        if tab_name not in self.views and tab_name not in standalone_dispatch:
            logger.warning(f"Tab '{tab_name}' tidak ditemukan di registry tampilan.")
            return

        if tab_name in standalone_dispatch:
            standalone_dispatch[tab_name]()
            return

        # Guard: Jika kasir mencoba masuk ke POS namun memiliki shift lintas hari, TOLAK sebelum render view!
        if tab_name == "pos":
            if self.active_shift and self.active_shift.get("is_cross_day"):
                start_d = self.active_shift.get("start_date") or self.active_shift.get("start_time") or "hari sebelumnya"
                days = self.active_shift.get("days_open", 1)
                messagebox.showerror(
                    "Akses POS Dikunci (Shift Lintas Hari)",
                    f"AKSES KE LAYAR KASIR POS DITOLAK!\n\n"
                    f"Sesi shift Anda #{self.active_shift.get('shift_number')} dibuka pada {start_d} ({days} hari yang lalu) dan telah melewati pergantian hari operasional.\n\n"
                    f"Untuk menjaga keakuratan rekonsiliasi kas laci, laporan Z-Report, dan Tutup Hari (EOD), "
                    f"Anda WAJIB menutup shift ini terlebih dahulu sebelum dapat membuka transaksi baru.\n\n"
                    f"Sistem akan otomatis mengarahkan Anda ke menu Shift Kasir untuk proses penutupan.",
                    parent=self
                )
                self.switch_to_tab("shift")
                return

        t_nav_start = time.perf_counter()
        prev_seq = getattr(self, "_nav_seq", 0)
        nav_seq = (prev_seq + 1) if isinstance(prev_seq, int) else 1
        self._nav_seq = nav_seq

        prev_key = getattr(self, "active_view_key", None)
        self.active_view_key = tab_name
        logger.info(f"Navigasi ke tampilan tab: '{tab_name}'")
        prev_view = self.views.get(prev_key) if prev_key else None
        overlay = getattr(self, "_loading_overlay", None)
        has_overlay = isinstance(overlay, LoadingOverlay)

        # Jalur Instan Non-Blocking untuk view yang baru pertama kali dibuka (cold import + widget build):
        # langsung tampilkan animasi LoadingOverlay (<5ms) sebelum import/instansiasi dijalankan di tick berikutnya,
        # sehingga klik berulang aman (dibatalkan oleh _nav_seq) dan aplikasi tidak pernah tampak freeze.
        should_defer_build = (
            not os.environ.get("PYTEST_CURRENT_TEST")
            and isinstance(self.views, LazyViewRegistry)
            and not self.views.is_instantiated(tab_name)
            and has_overlay
        )
        if should_defer_build:
            if prev_view is not None and hasattr(prev_view, "grid_remove"):
                try:
                    prev_view.grid_remove()
                except Exception:
                    pass
            if hasattr(self, "home_canvas") and self.home_canvas and self.home_canvas.winfo_exists():
                try:
                    self.home_canvas.grid_remove()
                except Exception:
                    pass
            if tab_name != "pos" and hasattr(self, "content_topbar") and self.content_topbar.winfo_exists():
                if not self.content_topbar.winfo_ismapped():
                    if hasattr(self, "view_stack") and self.view_stack.winfo_exists() and self.view_stack.winfo_manager() == "pack":
                        self.content_topbar.pack(fill="x", side="top", before=self.view_stack)
                    else:
                        self.content_topbar.pack(fill="x", side="top")
            MainWindow._configure_topbar_for_tab(self, tab_name)
            overlay.show(f"Membuka {get_tab_title(tab_name)}")
            self._set_busy_cursor(True)

            def _complete_lazy_switch():
                if not is_widget_alive(self) or getattr(self, "_nav_seq", 0) != nav_seq:
                    return
                try:
                    view = self.views[tab_name]
                    t_build_end = time.perf_counter()
                    if not is_widget_alive(self) or getattr(self, "_nav_seq", 0) != nav_seq:
                        try:
                            view.grid_remove()
                        except Exception:
                            pass
                        return
                    overlay.hide()
                    self._set_busy_cursor(False)
                    MainWindow._activate_tab_view(self, tab_name, view, prev_view, t_nav_start, t_build_end, on_ready=on_ready)
                except Exception as exc:
                    overlay.hide()
                    self._set_busy_cursor(False)
                    logger.error(f"Gagal membuka tampilan tab '{tab_name}': {exc}", exc_info=True)
                    messagebox.showerror("Gagal Membuka Halaman", f"Terjadi kesalahan saat memuat halaman:\n{exc}", parent=self)

            self.after(10, _complete_lazy_switch)
            return

        if has_overlay:
            overlay.hide()
            self._set_busy_cursor(False)

        view = self.views[tab_name]
        t_build_end = time.perf_counter()
        MainWindow._activate_tab_view(self, tab_name, view, prev_view, t_nav_start, t_build_end, on_ready=on_ready)

    def set_topbar_sync_time(self, time_str: str = ""):
        """Mengatur teks waktu sinkronisasi/pembaruan data pada content topbar."""
        if hasattr(self, "lbl_topbar_sync") and self.lbl_topbar_sync.winfo_exists():
            normalized = str(time_str).replace(":", ".") if time_str else ""
            text = f"Diperbarui: {normalized}" if normalized else ""
            self.lbl_topbar_sync.configure(text=text)





    def open_pos_sales_return(self):
        """⚡ UI-001: Membuka halaman resmi Retur Penjualan Kasir."""
        self.switch_to_tab("sales_return")

    def _open_cash_movement_modal(self):
        """Membuka modal pencatatan Kas Masuk / Kas Keluar Non-POS."""
        if not self._guard(feature_key="cash_movement", deny_msg="Role akun Anda tidak memiliki hak akses ke Transaksi Arus Kas Kasir (Cash Drop / Paid Out)!"):
            return
        if not self.active_shift:
            messagebox.showwarning("Perhatian", "Tidak ada sesi shift kasir yang aktif!\nSilakan buka shift kasir terlebih dahulu.", parent=self)
            self.switch_to_tab("shift")
            return
        shift_view = self.views["shift"]
        if shift_view and hasattr(shift_view, "open_cash_movement_dialog"):
            shift_view.open_cash_movement_dialog()

    def _open_default_home_view(self):
        """Membuka halaman awal sesuai izin user tanpa memicu popup Akses Ditolak."""
        for tab_key, req_perms in (
            ("dashboard", ["dashboard_analytics", "pos"]),
            ("shift", ["shift_open", "shift_cash_move", "shift_close"]),
            ("inventory", ["inventory_opname", "report_stock_card"]),
            ("procurement", ["purchase_request", "purchase_order", "purchase_receipt", "purchase_return"]),
            ("master_products", ["master_products"]),
            ("master_promos", ["master_promos"]),
        ):
            if tab_key in TAB_DEFINITIONS and self.has_permission(req_perms):
                self.switch_to_tab(tab_key)
                return
        for tab_key in TAB_DEFINITIONS:
            req_perms = get_tab_permissions(tab_key)
            if not req_perms or self.has_permission(req_perms):
                self.switch_to_tab(tab_key)
                return
        prev_key = self.active_view_key
        self.active_view_key = None
        if prev_key:
            prev_view = self.views.get(prev_key)
            if prev_view is not None and hasattr(prev_view, "grid_remove"):
                prev_view.grid_remove()
        if hasattr(self, "home_canvas") and self.home_canvas.winfo_exists():
            self.home_canvas.grid(row=0, column=0, sticky="nsew")
            self.home_canvas.tkraise()
        if hasattr(self, "content_topbar") and self.content_topbar.winfo_exists():
            self.content_topbar.pack_forget()

    def close_pos_view(self):
        """Menutup layar kasir POS dan kembali ke Dashboard / Menu Utama tanpa perlu logout."""
        logger.info("Menutup POSView dan kembali ke Menu Utama / Dashboard.")
        if getattr(self, "is_kiosk_mode", False):
            self.exit_kiosk_mode()
        self._open_default_home_view()

    def close_active_view(self):
        if self.active_view_key == "pos" and self.current_user:
            self.close_pos_view()
            return
        if self.current_user:
            self._open_default_home_view()
        else:
            prev_seq = getattr(self, "_nav_seq", 0)
            self._nav_seq = (prev_seq + 1) if isinstance(prev_seq, int) else 1
            overlay = getattr(self, "_loading_overlay", None)
            if isinstance(overlay, LoadingOverlay):
                overlay.hide()
            self._set_busy_cursor(False)
            prev_key = self.active_view_key
            self.active_view_key = None
            if prev_key:
                prev_view = self.views.get(prev_key)
                if prev_view is not None and hasattr(prev_view, "grid_remove"):
                    prev_view.grid_remove()
            self.home_canvas.grid(row=0, column=0, sticky="nsew")
            self.home_canvas.tkraise()
            self.content_topbar.pack_forget()
            if hasattr(self, "lock_screen_frame"):
                self.lock_screen_frame.place(relx=0.5, rely=0.48, anchor="center")

    def _toggle_login_action(self):
        if self.current_user:
            u_disp = self.current_user.get("full_name") or self.current_user.get("username", "Pengguna")
            pos_view = self.views.get("pos")
            if pos_view and hasattr(pos_view, "has_active_cart") and pos_view.has_active_cart():
                cart_len = len(pos_view.cart)
                if not messagebox.askyesno(
                    "Peringatan Keranjang Kasir Aktif",
                    f"Masih terdapat {cart_len} barang di keranjang belanja kasir!\n\n"
                    "Keluar sesi sekarang akan mengosongkan keranjang belanja agar tidak terbawa ke kasir berikutnya.\n\n"
                    "Apakah Anda yakin ingin mengosongkan keranjang dan melanjutkan logout?",
                    icon="warning",
                    parent=self
                ):
                    return
            elif not messagebox.askyesno("Logout", f"Keluar dari sesi {u_disp}?", parent=self):
                return
            self._do_logout(force=True)
        else:
            self._open_login_modal()

    def _open_login_modal(self, on_success=None):
        self._open_singleton_modal(
            "login",
            lambda: LoginDialog(self, on_success_callback=on_success or self._on_login_success)
        )

    def _do_exit_app(self):
        # 1. Cegah keluar jika proses checkout pembayaran kasir sedang dikirim ke server (Temuan 5)
        pos_view = self.views.get("pos")
        if pos_view and getattr(pos_view, "is_checking_out", False):
            messagebox.showwarning(
                "Transaksi Sedang Diproses",
                "Transaksi pembayaran kasir sedang diproses oleh server!\n"
                "Mohon tunggu hingga proses selesai sebelum menutup aplikasi demi mencegah transaksi ganda.",
                parent=self
            )
            return

        # 2. Periksa kondisi kontekstual: keranjang aktif dan shift terbuka (Temuan 2, 3, 8)
        warning_lines = []
        if pos_view and hasattr(pos_view, "has_active_cart") and pos_view.has_active_cart():
            cart_len = len(pos_view.cart)
            warning_lines.append(f"• Keranjang Belanja: Masih ada {cart_len} barang aktif (transaksi akan dibatalkan).")

        has_open_shift = bool(self.active_shift and self.active_shift.get("status") == "OPEN")
        if has_open_shift:
            sh_num = self.active_shift.get("shift_number", "-")
            warning_lines.append(f"• Sesi Kasir: Shift #{sh_num} masih BUKA (kas laci belum dihitung / tutup shift).")

        # 3. Tampilkan dialog konfirmasi dengan detail kondisi aktual
        if warning_lines:
            msg = (
                "PERHATIAN SEBELUM MENUTUP APLIKASI:\n\n"
                + "\n".join(warning_lines) + "\n\n"
                "Apakah Anda yakin ingin tetap menutup aplikasi TOKOKU POS?"
            )
            if not messagebox.askyesno("Konfirmasi Keluar Aplikasi", msg, icon="warning", parent=self):
                return
        else:
            if not messagebox.askyesno("Konfirmasi Keluar", "Anda yakin ingin menutup aplikasi TOKOKU POS?", parent=self):
                return

        # 4. Jika kasir biasa mencoba keluar saat shift masih terbuka, minta otorisasi supervisor (Temuan 4)
        if has_open_shift and self.current_user:
            if not self.has_permission(["shift_close"]):
                from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog
                SupervisorOverrideDialog(
                    self,
                    action_name="Keluar Aplikasi Saat Shift Masih Aktif",
                    required_permission="shift_close",
                    on_authorized=lambda spv: self._execute_exit()
                )
                return

        self._execute_exit()

    def _execute_exit(self):
        """Mengeksekusi penutupan aplikasi: mencabut token sesi di server secara non-blocking dan menghancurkan jendela."""
        if getattr(self, "current_user", None) and getattr(api_client, "token", None):
            def _bg_logout():
                try:
                    api_client.logout()
                except Exception as exc:
                    logger.debug(f"Gagal logout saat keluar: {exc}")

            t = threading.Thread(target=_bg_logout, daemon=True)
            t.start()
            t.join(timeout=0.3)
        self.destroy()

    def destroy(self):
        set_ui_busy_handler(None)
        if sys.platform == "win32" and hasattr(self, "_old_wndproc_ptr") and hasattr(self, "_hwnd"):
            try:
                import ctypes
                user32 = ctypes.windll.user32
                user32.SetWindowLongPtrW(self._hwnd, -4, self._old_wndproc_ptr)
            except Exception:
                pass
        super().destroy()

    def _show_about_dialog(self):
        def _factory():
            from desktop.views.about_dialog import AboutDialog
            return AboutDialog(self)
        self._open_singleton_modal("about", _factory)

    def _show_log_viewer_modal(self):
        def _factory():
            from desktop.views.log_viewer_dialog import LogViewerDialog
            logger.info("Membuka jendela LogViewerDialog dari menu bar.")
            return LogViewerDialog(self)
        self._open_singleton_modal("log_viewer", _factory)

    def _open_log_folder(self):
        from desktop.logger import open_log_folder
        logger.info("Membuka direktori logs di file explorer.")
        open_log_folder()


    # =========================================================================
    # 8. SHORTCUTS & AUTHENTICATION
    # =========================================================================
    def _bind_global_shortcuts(self):
        self.bind("<F1>", lambda e: self._shortcut_f1())
        self.bind("<F2>", lambda e: self._shortcut_scanner())
        # Pintasan navigasi cepat ke Dashboard [Ctrl+B]
        self.bind("<Control-b>", lambda e: self.switch_to_tab("dashboard") if self.current_user and self.has_permission(["dashboard_analytics"]) else None)
        self.bind("<Control-B>", lambda e: self.switch_to_tab("dashboard") if self.current_user and self.has_permission(["dashboard_analytics"]) else None)
        # Pintasan refresh data aktif [F5]
        self.bind("<F5>", lambda e: self._shortcut_f5_refresh())
        self.bind("<F4>", lambda e: self._shortcut_pay())
        self.bind("<Alt-c>", lambda e: self._shortcut_pay())
        self.bind("<Alt-C>", lambda e: self._shortcut_pay())
        self.bind("<F8>", lambda e: self._shortcut_pay_qris())
        self.bind("<F11>", lambda e: self.toggle_kiosk_fullscreen())
        # Mode Siaga / Standby Screen [Ctrl+L] (Terinspirasi FrmSiaga POSMain)
        self.bind("<Control-l>", lambda e: self.enter_standby_mode())
        self.bind("<Control-L>", lambda e: self.enter_standby_mode())
        self.bind("<Escape>", self._shortcut_escape)

    def _shortcut_escape(self, event=None):
        if not self.active_view_key:
            return
        w = event.widget if event is not None else self.focus_get()
        try:
            w_cls = w.winfo_class() if w is not None else ""
        except Exception:
            w_cls = ""
        if w_cls in ("Entry", "TEntry", "Text", "Spinbox", "TCombobox") or isinstance(
            w, (tk.Entry, tk.Text, tk.Spinbox)
        ):
            try:
                self.focus_set()
            except Exception:
                pass
            return "break"
        self.close_active_view()

    def _shortcut_f5_refresh(self):
        """Pintasan F5 untuk menyegarkan tampilan atau data modul aktif."""
        if not self.active_view_key or self.active_view_key == "pos":
            return
        active_view = self.views.get(self.active_view_key)
        if active_view:
            if hasattr(active_view, "load_data"):
                try:
                    active_view.load_data(force=True)
                except TypeError:
                    active_view.load_data()
            elif hasattr(active_view, "refresh_shift_ui"):
                active_view.refresh_shift_ui()
            elif hasattr(active_view, "refresh"):
                active_view.refresh()
            self.set_topbar_sync_time(f"{get_now_wib().strftime('%H.%M.%S')} WIB")

    def _setup_idle_activity_listeners(self):
        """Mendaftarkan listener pergerakan/tombol untuk reset idle timer Mode Siaga."""
        self.bind_all("<Key>", self._on_user_activity, add="+")
        self.bind_all("<Button>", self._on_user_activity, add="+")
        self.after(5000, self._check_idle_timeout)

    def _on_user_activity(self, event=None):
        self.last_activity_time = time.time()

    def _check_idle_timeout(self):
        """Pengecekan berkala inaktivitas pengguna untuk mengaktifkan Mode Siaga otomatis."""
        try:
            if self.current_user and not getattr(self, "is_standby_active", False):
                timeout_sec = client_config.get("idle_timeout_seconds", 300) # 5 menit default
                if timeout_sec > 0 and (time.time() - getattr(self, "last_activity_time", time.time())) >= timeout_sec:
                    logger.info(f"Inaktivitas terminal terdeteksi ({timeout_sec}s). Mengaktifkan Mode Siaga...")
                    self.enter_standby_mode()
        except Exception as e:
            logger.debug(f"Error checking idle timeout: {e}")
        finally:
            self.after(5000, self._check_idle_timeout)

    def enter_standby_mode(self):
        """Mengaktifkan Mode Siaga (Terminal Kasir Terkunci) saat idle atau ditekan manual."""
        if not self.current_user:
            return
        if getattr(self, "is_standby_active", False):
            return

        logger.info(f"Mengaktifkan Mode Siaga untuk user '{self.current_user.get('username')}'.")
        self.is_standby_active = True
        from desktop.views.standby_dialog import StandbyDialog
        StandbyDialog(
            self,
            current_user=self.current_user,
            active_shift=self.active_shift,
            on_unlock=self._on_standby_unlock,
            on_logout=self._do_logout
        )

    def _on_standby_unlock(self):
        """Callback saat Mode Siaga berhasil dibuka kuncinya."""
        logger.info("Mode Siaga berhasil dibuka kuncinya.")
        self.is_standby_active = False
        self.last_activity_time = time.time()
        if self.active_view_key == "pos":
            pos_v = self.views.get("pos")
            if pos_v and hasattr(pos_v, "focus_scanner"):
                pos_v.focus_scanner()

    def _shortcut_f1(self):
        # Guard: Saat tab POS aktif, biarkan pos_view yang menangani [F1] (Pencarian Produk)
        if self.active_view_key == "pos":
            return
        if not self.current_user:
            self._open_login_modal()
            return
        self.switch_to_tab("pos")

    def _shortcut_scanner(self):
        # Guard: Saat tab POS aktif, biarkan pos_view yang menangani [F2] (Fokus Scanner Barcode)
        if self.active_view_key == "pos":
            return
        if not self.current_user:
            self._open_login_modal()
            return
        self.switch_to_tab("pos", on_ready=lambda v: v.focus_scanner() if hasattr(v, "focus_scanner") else None)

    def _delegate_pos_method(self, method: str):
        pos_v = self.views.get("pos") if self.active_view_key == "pos" else None
        if not pos_v or not hasattr(pos_v, "set_payment_method"):
            return
        try:
            w = self.focus_get()
            while w is not None:
                if w is pos_v:
                    return
                w = getattr(w, "master", None)
        except Exception:
            pass
        pos_v.set_payment_method(method)

    def _shortcut_pay(self):
        # Delegasi bila fokus lepas ke MainWindow saat tab POS aktif
        if self.active_view_key == "pos":
            self._delegate_pos_method("CASH")
            return
        if not self.current_user:
            self._open_login_modal()
            return

    def _shortcut_pay_qris(self):
        # Delegasi bila fokus lepas ke MainWindow saat tab POS aktif
        if self.active_view_key == "pos":
            self._delegate_pos_method("QRIS")
            return
        if not self.current_user:
            self._open_login_modal()
            return

    def _check_auth(self):
        lic = check_license_status()
        self._update_license_badge(lic)

        if lic["status"] == "EXPIRED":
            messagebox.showerror(
                "Masa Percobaan Habis",
                f"Masa Percobaan (Trial 30 Hari) Aplikasi Telah Habis!\n\n"
                f"Aplikasi terkunci dan tidak dapat digunakan sebelum diaktivasi.\n\n"
                f"Silakan hubungi Developer di nomor {DEVELOPER_PHONE} untuk dibuatkan Key Lisensi Resmi.",
                parent=self
            )
            if not self.current_user:
                # Aktivasi butuh sesi Administrator yang sah (endpoint /activate terproteksi).
                def _login_then_activate(user):
                    self.current_user = user
                    activated = [False]

                    def _on_activated(_serial):
                        activated[0] = True
                        self._update_license_badge()
                        self._on_login_success(user)

                    dlg = ActivationDialog(self, is_mandatory=True, on_success_callback=_on_activated)
                    self.wait_window(dlg)
                    if not activated[0] and check_license_status().get("status") != "ACTIVATED":
                        self.current_user = None
                        api_client.set_token(None, None)

                self._open_login_modal(on_success=_login_then_activate)
                return
            self._open_activation_dialog(is_mandatory=True)
            return

        if not self.current_user:
            self._open_login_modal()

    def _update_license_badge(self, lic=None):
        if not lic:
            lic = check_license_status()
        if hasattr(self, "lbl_license_badge"):
            if lic["status"] == "ACTIVATED":
                self.lbl_license_badge.configure(
                    text="Full Version",
                    fg=TEXT_SECONDARY, bg=BG_MAIN
                )
            elif lic["status"] == "TRIAL":
                self.lbl_license_badge.configure(
                    text=f"Trial: Sisa {lic['days_remaining']} Hari",
                    fg=TEXT_WARNING, bg=BG_WARNING
                )
            else:
                self.lbl_license_badge.configure(
                    text=f"Trial Habis (Hub: {DEVELOPER_PHONE})",
                    fg=TEXT_ERROR, bg=BG_ERROR
                )

    def _on_login_success(self, user):
        self.current_user = user
        u_name = user.get("username", "unknown")
        u_role = user.get("role", "Cashier")
        logger.info(f"User berhasil login: username='{u_name}', role='{u_role}'")
        if "permissions" not in user or user.get("permissions") is None:
            logger.warning(
                f"Login payload untuk user '{u_name}' tidak menyertakan field 'permissions' eksplisit. "
                f"Sistem akan menggunakan fallback default permissions untuk role '{u_role}'."
            )
        self._update_auth_ui_state()
        self._load_stores()
        self.refresh_active_shift()
        self.check_pending_eod_notification()

        # Pastikan jendela dalam kondisi maximized penuh adaptif
        self._ensure_maximized()

        # Buka Halaman Utama / tab pertama yang diizinkan sebagai landing page default
        self._open_default_home_view()

        # Otomatis jalankan sinkronisasi background saat user berhasil login
        self._trigger_background_sync()
        old_sync_timer = getattr(self, "_sync_timer_id", None)
        if old_sync_timer:
            try:
                self.after_cancel(old_sync_timer)
            except Exception:
                pass
            self._sync_timer_id = None
        if not getattr(self, "_sync_loop_started", False):
            self._sync_loop_started = True
            self._sync_timer_id = self.after(60000, self._schedule_periodic_sync)

        # Pre-warm view utama ritel secara bertahap di idle time agar saat diklik tidak freeze
        self.after(1000, self._warmup_priority_views)

        if user.get("must_change_password") and not os.environ.get("PYTEST_CURRENT_TEST"):
            self.after(150, self._prompt_force_password_change)

    def _prompt_force_password_change(self):
        """Meminta pengguna mengganti kata sandi bawaan yang lemah pada login pertama."""
        if not self.winfo_exists() or not getattr(self, "current_user", None):
            return
        from desktop.styles import BG_MODAL_CARD, BG_INPUT_FIELD, BORDER_FOCUS, TEXT_SECONDARY, attach_focus_lifecycle
        from desktop.spacing import SP_4, SP_8, SP_12, SP_16, FORM_LABEL_WIDTH
        from desktop.design_system import FONT_LABEL, FONT_BODY
        from desktop.views.modal_helper import StandardModal
        from desktop.views.button_helper import create_btn_primary

        dlg = StandardModal(
            self,
            title="Wajib Ganti Kata Sandi Default",
            subtitle="Akun ini masih memakai kata sandi bawaan. Buat kata sandi baru minimal 8 karakter (huruf & angka).",
            width=500,
            height=340,
            resizable=False,
        )

        from desktop.design_system import create_text_input
        form = tk.Frame(dlg.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_8)
        form.pack(fill="both", expand=True)

        ents = {}
        fields = (
            ("cur", "Kata Sandi Lama"),
            ("new", "Kata Sandi Baru"),
            ("cfm", "Ulangi Sandi Baru"),
        )
        for key, lbl in fields:
            tk.Label(
                form, text=lbl, font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_MODAL_CARD, anchor="w"
            ).pack(fill="x", pady=(SP_0, SP_4))
            wrap_e, e = create_text_input(form, show="•", font=FONT_BODY)
            wrap_e.pack(fill="x", pady=(SP_0, SP_12))
            ents[key] = e

        def _logout_now():
            dlg.close_modal()
            self._do_logout(force=True)

        def _submit(event=None):
            cur_pw = ents["cur"].get()
            new_pw = ents["new"].get()
            cfm_pw = ents["cfm"].get()
            if new_pw != cfm_pw:
                messagebox.showwarning("Peringatan", "Konfirmasi kata sandi tidak cocok!", parent=dlg)
                return

            btn_save.configure(state="disabled", text="Menyimpan...")

            def _task():
                return api_client.change_password(cur_pw, new_pw)

            def _on_done(res):
                if not dlg.winfo_exists():
                    return
                if isinstance(res, dict) and res.get("user"):
                    self.current_user = res["user"]
                messagebox.showinfo("Berhasil", "Kata sandi berhasil diperbarui.", parent=dlg)
                dlg.close_modal()

            def _on_err(err):
                if not dlg.winfo_exists():
                    return
                btn_save.configure(state="normal", text="Simpan Kata Sandi Baru")
                messagebox.showerror("Gagal", str(err), parent=dlg)

            run_in_background(_task, on_done=_on_done, on_error=_on_err, root=dlg)

        for e in ents.values():
            e.bind("<Return>", _submit)

        dlg.btn_cancel.configure(text="Nanti (Logout)", command=_logout_now)
        btn_save = create_btn_primary(dlg.bottom_bar, text="Simpan Kata Sandi Baru", command=_submit, size="md")
        btn_save.pack(side="right", padx=(SP_8, 0))
        dlg.protocol("WM_DELETE_WINDOW", lambda: None)
        dlg.bind("<Escape>", lambda e: "break")
        ents["cur"].focus_set()

    def _warmup_priority_views(self):
        """Pre-warm view utama ritel secara bertahap di idle time agar saat diklik tidak ada freeze."""
        if not getattr(self, "current_user", None):
            return
        # Prioritas: Shift, Master Produk, dan Inventori (POS tetap on-demand untuk kasir)
        priority_views = ["shift", "master_products", "inventory"]
        idx = 0

        def _warm_step():
            nonlocal idx
            if not getattr(self, "current_user", None) or not is_widget_alive(self) or idx >= len(priority_views):
                return
            # Jangan ganggu user jika sedang membuka modal atau transisi loading aktif
            overlay = getattr(self, "_loading_overlay", None)
            has_open_modal = any(is_widget_alive(m) for m in getattr(self, "_open_modals", {}).values())
            if has_open_modal or (isinstance(overlay, LoadingOverlay) and getattr(overlay, "_visible", False)):
                self.after(600, _warm_step)
                return
            key = priority_views[idx]
            idx += 1
            req_perms = get_tab_permissions(key)
            can_open = (not req_perms) or self.has_permission(req_perms)
            if hasattr(self, "views") and not self.views.is_instantiated(key) and can_open:
                try:
                    # Instansiasi di bawah tumpukan view_stack tanpa mengubah active_view_key
                    _ = self.views[key]
                except Exception as e:
                    logger.debug(f"[Warmup] Lewati warmup '{key}': {e}")
            self.after(300, _warm_step)

        self.after_idle(_warm_step)

    def _trigger_background_sync(self):
        """Memicu siklus sinkronisasi dua arah otomatis di pool maintenance terpisah agar tidak menghalangi UI."""
        try:
            from desktop.sync_worker import run_sync_cycle
            from desktop.api_client import run_in_background
            run_in_background(
                run_sync_cycle,
                on_done=lambda _res: self._refresh_offline_sync_summary() if is_widget_alive(self) else None,
                root=self,
                channel="bg:sync_cycle",
                pool="maintenance",
            )
        except Exception as e:
            logger.debug(f"[MAIN] Trigger background sync failed: {e}")

    def _schedule_periodic_sync(self):
        """Loop otomatis setiap 60 detik untuk memeriksa & menyinkronkan data offline."""
        self._sync_timer_id = None
        if getattr(self, "current_user", None) and self.winfo_exists():
            self._trigger_background_sync()
            self._sync_timer_id = self.after(60000, self._schedule_periodic_sync)

    def _handle_session_expired(self):
        """Dipanggil saat API Client menerima status 401 Unauthorized (token kedaluwarsa)."""
        if getattr(self, "_is_logging_out", False) or getattr(self, "_session_expired_dialog_open", False) or not self.current_user:
            return
        self._session_expired_dialog_open = True
        try:
            logger.warning("[AUTH] Sesi login telah kedaluwarsa (401 Unauthorized). Mengalihkan ke login modal.")
            messagebox.showwarning(
                "Sesi Berakhir",
                "Sesi login Anda telah kedaluwarsa atau tidak valid.\nSilakan login kembali untuk melanjutkan transaksi.",
                parent=self
            )
            self._do_logout(force=True)
        finally:
            self._session_expired_dialog_open = False

    def _do_logout(self, force=False):
        if getattr(self, "_is_logging_out", False):
            return
        self._is_logging_out = True
        try:
            pos_view = self.views.get("pos")
            if not force and pos_view and hasattr(pos_view, "has_active_cart") and pos_view.has_active_cart():
                cart_len = len(pos_view.cart)
                if not messagebox.askyesno(
                    "Peringatan Keranjang Kasir Aktif",
                    f"Masih terdapat {cart_len} barang di keranjang belanja kasir!\n\n"
                    "Keluar sesi sekarang akan mengosongkan keranjang belanja agar tidak terbawa ke kasir berikutnya.\n\n"
                    "Apakah Anda yakin ingin mengosongkan keranjang dan melanjutkan logout?",
                    icon="warning",
                    parent=self
                ):
                    return

            prev_user = self.current_user.get("username", "unknown") if self.current_user else "none"
            logger.info(f"User logout: username='{prev_user}'")

            # 1. Matikan Mode Kiosk TERLEBIH DAHULU sebelum menutup view agar header & statusbar dipulihkan
            if getattr(self, "is_kiosk_mode", False):
                try:
                    self.exit_kiosk_mode()
                except Exception:
                    pass

            # 2. Reset keranjang belanja POS agar tidak terbawa ke kasir berikutnya
            if pos_view and hasattr(pos_view, "reset_for_logout"):
                try:
                    pos_view.reset_for_logout()
                except Exception:
                    pass

            # 3. Cabut token sesi di server dengan token yang sudah di-capture agar tidak balapan dengan set_token(None)
            logout_tok = getattr(api_client, "token", None)
            if logout_tok:
                t_logout = threading.Thread(target=lambda tok=logout_tok: api_client.logout(token=tok), daemon=True)
                t_logout.start()
                t_logout.join(timeout=0.25)

            # 4. Kosongkan sesi klien & batalkan timer sync agar tidak mengganda saat login ulang
            old_sync_timer = getattr(self, "_sync_timer_id", None)
            if old_sync_timer:
                try:
                    self.after_cancel(old_sync_timer)
                except Exception:
                    pass
                self._sync_timer_id = None
            self.current_user = None
            self.active_shift = None
            self.is_standby_active = False
            self._sync_loop_started = False
            api_client.set_token(None, None)

            # 5. Tutup view aktif (karena current_user sudah None, UI langsung kembali ke lock screen tanpa fetch data)
            self.close_active_view()

            # 6. Tutup seluruh jendela laporan standalone & modal terbuka demi keamanan data
            if hasattr(self, "_loading_overlay") and isinstance(self._loading_overlay, LoadingOverlay):
                self._loading_overlay.hide()
            self._set_busy_cursor(False)
            if hasattr(self, "_open_report_windows"):
                for win in list(self._open_report_windows.values()):
                    if is_widget_alive(win):
                        try:
                            win.destroy()
                        except Exception:
                            pass
                self._open_report_windows.clear()
            if hasattr(self, "_open_modals") and isinstance(self._open_modals, dict):
                for m_key, dlg in list(self._open_modals.items()):
                    if m_key != "login" and is_widget_alive(dlg):
                        try:
                            dlg.destroy()
                        except Exception:
                            pass
                self._open_modals.clear()

            self._update_auth_ui_state()
            self.after(200, self._open_login_modal)
        finally:
            self._is_logging_out = False


    def _update_statusbar_user(self):
        if hasattr(self, "lbl_status_user"):
            if self.current_user:
                u_name = self.current_user.get("username", "USER").upper()
                u_role = self.current_user.get("role", "STAFF").upper()
                self.lbl_status_user.configure(
                    text=f"{u_name} [{u_role}]",
                    fg=TEXT_PRIMARY, bg=BG_MAIN
                )
            else:
                self.lbl_status_user.configure(
                    text="USER : <NONE>",
                    fg=TEXT_SECONDARY, bg=BG_MAIN
                )

        self._update_offline_badge()

    def _get_station_status_tooltip(self) -> str:
        from desktop.locale_id import format_timestamp_short_id
        summary = getattr(self, "_offline_sync_summary", None) or {}
        pending = int(summary.get("pending_total") or 0)
        last_sync = summary.get("last_sync_time")
        last_txt = format_timestamp_short_id(last_sync) if last_sync else "Belum pernah"
        if getattr(api_client, "is_offline_mode", False):
            return (
                f"Mode Offline Lokal — klik untuk rekoneksi ke server\n"
                f"Belum tersinkron: {pending} data | Sinkron terakhir: {last_txt}"
            )
        if pending > 0:
            return f"Online — {pending} data offline belum tersinkron | Sinkron terakhir: {last_txt}"
        return f"Online | Sinkron terakhir: {last_txt}"

    def _refresh_offline_sync_summary(self):
        """Ambil ringkasan antrean offline di thread latar tanpa menghalangi UI."""
        try:
            from desktop.sync_worker import get_offline_sync_summary
            with non_blocking_busy():
                run_in_background(
                    get_offline_sync_summary,
                    on_done=self._apply_offline_sync_summary,
                    on_error=lambda _e: None,
                    root=self,
                    channel="main:offline_summary",
                )
        except Exception:
            pass

    def _apply_offline_sync_summary(self, summary):
        if not is_widget_alive(self) or not isinstance(summary, dict):
            return
        self._offline_sync_summary = summary
        self._render_station_badge()

    def _render_station_badge(self):
        if not hasattr(self, "lbl_status_station") or not is_widget_alive(self.lbl_status_station):
            return
        station = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        summary = getattr(self, "_offline_sync_summary", None) or {}
        pending = int(summary.get("pending_total") or 0)
        if getattr(api_client, "is_offline_mode", False):
            badge_txt = f"{station} • Offline ({pending} belum sinkron)" if pending > 0 else f"{station} • Offline"
            self.lbl_status_station.configure(
                text=badge_txt,
                fg=TEXT_WARNING,
                bg=BG_WARNING,
                cursor="hand2",
                takefocus=1,
                highlightthickness=1,
                highlightcolor=TEXT_WARNING,
            )
            self.lbl_status_station.bind("<Return>", lambda e: self._reconnect_to_server())
            self.lbl_status_station.bind("<space>", lambda e: self._reconnect_to_server())
            self.lbl_status_station.bind("<Button-1>", lambda e: self._reconnect_to_server())
        else:
            badge_txt = f"{station} (Online • {pending} tertunda)" if pending > 0 else f"{station} (Online)"
            self.lbl_status_station.configure(
                text=badge_txt,
                fg=TEXT_WARNING if pending > 0 else TEXT_PRIMARY,
                bg=BG_WARNING if pending > 0 else BG_MAIN,
                cursor="",
                takefocus=0,
                highlightthickness=0,
            )
            self.lbl_status_station.unbind("<Return>")
            self.lbl_status_station.unbind("<space>")
            self.lbl_status_station.unbind("<Button-1>")

    def _update_offline_badge(self):
        self._render_station_badge()
        self._refresh_offline_sync_summary()

    def _reconnect_to_server(self):
        """Mencoba menghubungkan kembali ke Server Pusat dari Mode Offline tanpa memblokir UI."""
        from desktop.local_server import is_server_online
        target_url = getattr(api_client, "configured_server_url", None) or client_config.get("server_url", "http://localhost:8000")

        def _on_checked(online):
            if not is_widget_alive(self):
                return
            if not online:
                messagebox.showwarning(
                    "Server Masih Belum Terhubung",
                    f"Server Backend Pusat di {target_url} belum aktif atau tidak merespons.\n\n"
                    "• Pastikan komputer server sudah dinyalakan dan terkoneksi ke jaringan LAN.\n"
                    "• Anda masih dapat melanjutkan transaksi kasir dalam Mode Offline Lokal.",
                    parent=self
                )
                return

            if messagebox.askyesno(
                "Server Pusat Terdeteksi Aktif",
                f"Server Backend Pusat di {target_url} terdeteksi AKTIF!\n\n"
                "Apakah Anda ingin mengunggah seluruh transaksi offline dan kembali ke Mode Online sekarang?",
                parent=self
            ):
                def _upload():
                    api_client.switch_to_online_mode()
                    from desktop.sync_worker import run_sync_cycle
                    sync_res = run_sync_cycle()
                    if isinstance(sync_res, dict) and not sync_res.get("ok"):
                        detail_parts = []
                        if sync_res.get("push_error"):
                            detail_parts.append(f"Unggah transaksi: {sync_res['push_error']}")
                        if not sync_res.get("pull_ok") and sync_res.get("pull_message"):
                            detail_parts.append(f"Unduh katalog: {sync_res['pull_message']}")
                        return {
                            "ok": False,
                            "message": "\n".join(detail_parts) or "Sebagian sinkronisasi belum berhasil.",
                        }
                    return {
                        "ok": True,
                        "message": f"Sinkronisasi selesai ({(sync_res or {}).get('pushed_trxs', 0)} transaksi offline diunggah).",
                    }

                def _done(res):
                    self._update_offline_badge()
                    msg = res.get("message", "Transaksi offline berhasil disinkronkan ke server pusat.") if isinstance(res, dict) else "Transaksi berhasil disinkronkan."
                    if isinstance(res, dict) and res.get("ok") is False:
                        messagebox.showwarning("Sinkronisasi Belum Lengkap", f"Kembali ke Mode Online, namun terdapat kendala sinkronisasi:\n\n{msg}", parent=self)
                    else:
                        messagebox.showinfo("Sinkronisasi Berhasil", f"Berhasil kembali ke Mode Online!\n\n{msg}", parent=self)

                def _err(err):
                    messagebox.showerror("Gagal Sinkronisasi", f"Gagal mengunggah transaksi offline:\n{err}", parent=self)

                run_in_background(_upload, on_done=_done, on_error=_err, root=self)

        run_in_background(
            lambda: is_server_online(target_url),
            on_done=_on_checked,
            on_error=lambda err: _on_checked(False),
            root=self,
        )

    def _open_activation_dialog(self, is_mandatory=False):
        def _on_activated(serial):
            lic = check_license_status()
            self._update_license_badge(lic)
            if not self.current_user:
                self._open_login_modal()

        self._open_singleton_modal(
            "activation",
            lambda: ActivationDialog(self, is_mandatory=is_mandatory, on_success_callback=_on_activated)
        )

    def _open_database_config_dialog(self):
        # Jalur pemulihan darurat: Jika belum ada pengguna login (misalnya database mati atau URL salah),
        # izinkan membuka dialog konfigurasi agar pengguna dapat memperbaiki koneksi tanpa terjebak.
        if self.current_user and not self._guard(feature_key="settings_db", deny_msg="Role akun Anda tidak memiliki hak akses ke Pengaturan Database MySQL!"):
            return
        def _factory():
            from desktop.views.database_config_dialog import DatabaseConfigDialog
            return DatabaseConfigDialog(self)
        self._open_singleton_modal("settings_db", _factory)

    def _open_database_reset_dialog(self):
        if not self._guard(
            feature_key="settings_database_reset",
            admin_only=True,
            deny_msg="Menu Reset Database hanya dapat diakses dan dijalankan oleh pengguna dengan Role Administrator / Pemilik Toko!"
        ):
            return

        def _factory():
            from desktop.views.database_reset_dialog import DatabaseResetDialog
            return DatabaseResetDialog(self, main_app=self)
        self._open_singleton_modal("settings_database_reset", _factory)

    def _open_rbac_dialog(self):
        if not self._guard(feature_key="settings_rbac", deny_msg="Role akun Anda tidak memiliki hak akses ke Manajemen Pengguna & Hak Akses (RBAC)!"):
            return
        def _factory():
            from desktop.views.rbac_dialog import RBACDialog
            return RBACDialog(self)
        self._open_singleton_modal("settings_rbac", _factory)

    def _open_store_profile_dialog(self):
        if not self._guard(feature_key="settings_profile", deny_msg="Role akun Anda tidak memiliki hak akses ke Pengaturan Profil Toko!"):
            return

        def _on_profile_saved(updated_data):
            if updated_data.get("is_station_store", True):
                self._set_store_identity(
                    name=updated_data["name"] if "name" in updated_data else None,
                    address=updated_data.get("address") if "address" in updated_data else None,
                    phone=updated_data.get("phone") if "phone" in updated_data else None,
                )
                if "logo" in updated_data:
                    self._update_store_logo(updated_data.get("logo"))
            self._load_stores()

        def _factory():
            from desktop.views.store_profile_dialog import StoreProfileDialog
            return StoreProfileDialog(self, current_user=self.current_user, on_saved=_on_profile_saved)
        self._open_singleton_modal("settings_profile", _factory)

    def _open_receipt_template_dialog(self):
        if not self._guard(feature_key="settings_receipt", deny_msg="Role akun Anda tidak memiliki hak akses ke Pengaturan Nota Struk!"):
            return
        def _on_receipt_template_saved(saved_data):
            self._set_store_identity(
                name=saved_data["store_name"] if saved_data.get("store_name") else None,
                address=saved_data["header_address"] if saved_data.get("header_address") else None,
                phone=saved_data["header_phone"] if saved_data.get("header_phone") else None,
            )

        def _factory():
            from desktop.views.receipt_template_dialog import ReceiptTemplateDialog
            return ReceiptTemplateDialog(self, on_saved=_on_receipt_template_saved)
        self._open_singleton_modal("settings_receipt", _factory)

    def _open_station_config_dialog(self):
        if not self._guard(feature_key="settings_station", deny_msg="Role akun Anda tidak memiliki hak akses ke Konfigurasi Station POS!"):
            return

        def _on_station_saved(saved_data):
            self._update_offline_badge()

        def _factory():
            from desktop.views.station_config_dialog import StationConfigDialog
            return StationConfigDialog(self, on_saved=_on_station_saved)
        self._open_singleton_modal("settings_station", _factory)

    def _open_telegram_config_dialog(self):
        if not self._guard(feature_key="settings_telegram", deny_msg="Role akun Anda tidak memiliki hak akses ke Konfigurasi Bot Telegram!"):
            return
        def _factory():
            from desktop.views.telegram_config_dialog import TelegramConfigDialog
            return TelegramConfigDialog(self)
        self._open_singleton_modal("settings_telegram", _factory)

    def _open_shift_modal(self):
        if not self._guard(feature_key="shift_open", deny_msg="Role akun Anda tidak memiliki hak akses ke Manajemen Shift Kasir!"):
            return
        if self.active_shift and not self.active_shift.get("is_cross_day"):
            messagebox.showinfo(
                "Shift Kasir Masih Aktif",
                f"Sesi shift kasir saat ini sudah aktif:\n"
                f"• No. Shift: {self.active_shift.get('shift_number')}\n"
                f"• Register: {self.active_shift.get('register_no')}\n\n"
                f"Anda tidak perlu membuka shift baru. Silakan lanjutkan transaksi di POS [F1], "
                f"atau gunakan menu Tutup Shift Kasir jika ingin mengakhiri sesi.",
                parent=self
            )
            return
        self.switch_to_tab(
            "shift",
            on_ready=lambda sv: self.after(120, sv.open_shift_dialog) if hasattr(sv, "open_shift_dialog") else None
        )

    def _open_close_shift_modal(self):
        if not self._guard(feature_key="shift_close", deny_msg="Role akun Anda tidak memiliki hak akses ke Tutup Sesi Shift Kasir!"):
            return
        if not self.active_shift:
            messagebox.showinfo(
                "Tidak Ada Sesi Shift Aktif",
                "Tidak ada sesi shift kasir yang sedang aktif saat ini.\n"
                "Silakan buka shift baru terlebih dahulu melalui menu Buka Shift Kasir.",
                parent=self
            )
            return
        pos_v = self.views.get("pos")
        if pos_v and getattr(pos_v, "cart", None) and len(pos_v.cart) > 0:
            messagebox.showwarning(
                "Transaksi Belum Selesai",
                "Masih ada transaksi di keranjang belanja POS [F1].\n"
                "Selesaikan atau batalkan dengan otorisasi supervisor sebelum menutup shift kasir!",
                parent=self
            )
            return
        from desktop.views.pos_view import has_pending_sales_on_disk
        has_pending = bool(pos_v and getattr(pos_v, "pending_sales", None)) or (pos_v is None and has_pending_sales_on_disk())
        if has_pending:
            messagebox.showwarning(
                "Transaksi Pending Belum Selesai",
                "Masih ada transaksi menggantung di antrean Pending [F3] POS.\n"
                "Selesaikan (Recall & Bayar) atau hapus dengan otorisasi supervisor sebelum menutup shift kasir!",
                parent=self
            )
            return
        self.switch_to_tab(
            "shift",
            on_ready=lambda sv: self.after(120, sv.open_close_shift_dialog) if hasattr(sv, "open_close_shift_dialog") else None
        )


    def _show_shortcuts_dialog(self):
        def _factory():
            from desktop.views.shortcuts_dialog import ShortcutsDialog
            return ShortcutsDialog(self)
        self._open_singleton_modal("shortcuts", _factory)

    def _load_stores(self):
        def _fetch():
            if not api_client.token:
                # Jika belum login, ambil profil toko dari SQLite mirror lokal lewat sync_worker
                from desktop.sync_worker import get_local_stores_offline
                return get_local_stores_offline()
            return api_client.get_stores()

        def _update_ui(stores):
            if not stores or not self.winfo_exists():
                return
            self.stores = stores
            vals = [f"{s['id']} - {s['name']}" for s in self.stores]
            cb_w = max(22, min(max((len(v) for v in vals), default=22) + 2, 44))
            self.cb_store.configure(values=vals, width=cb_w)

            cur_store_id = client_config.get("store_id", 1)
            selected_idx = next((i for i, s in enumerate(self.stores) if s["id"] == cur_store_id), 0)
            if self.stores:
                self.cb_store.current(selected_idx)
                selected_store = self.stores[selected_idx]
                update_client_config({
                    "store_id": selected_store["id"],
                    "store_name": selected_store["name"],
                    "store_logo": selected_store.get("logo"),
                    "qris_static_payload": selected_store.get("qris_static_payload"),
                })

                # SET HEADER SECARA DINAMIS DARI DATABASE!
                self._set_store_identity(
                    name=f"{selected_store['name'].upper()}",
                    address=selected_store["address"].upper() if selected_store.get("address") else "",
                    phone=selected_store["phone"] if selected_store.get("phone") else "",
                )
                self._update_store_logo(selected_store.get("logo"))

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_update_ui, on_error=lambda e: None, root=self, channel="main:load_stores")

    def _on_store_change(self, event):
        selected_txt = self.cb_store.get()
        if selected_txt:
            new_store_id = int(selected_txt.split()[0])
            old_store_id = client_config.get("store_id")
            if old_store_id and int(old_store_id) == new_store_id:
                return
            pos_view = self.views.get("pos")
            if pos_view and hasattr(pos_view, "has_active_cart") and pos_view.has_active_cart():
                messagebox.showwarning(
                    "Keranjang Belanja Aktif",
                    f"Masih ada {len(pos_view.cart)} item di keranjang kasir POS.\n"
                    "Selesaikan pembayaran atau kosongkan keranjang sebelum mengganti cabang toko!",
                    parent=self,
                )
                for idx, s in enumerate(self.stores):
                    if int(s["id"]) == int(old_store_id):
                        self.cb_store.current(idx)
                        break
                return
            selected_store = next((s for s in self.stores if s["id"] == new_store_id), None)
            updates = {"store_id": new_store_id}
            if selected_store:
                updates.update({
                    "store_name": selected_store["name"],
                    "store_logo": selected_store.get("logo"),
                    "qris_static_payload": selected_store.get("qris_static_payload"),
                })
                self._set_store_identity(
                    name=f"{selected_store['name'].upper()}",
                    address=selected_store["address"].upper() if selected_store.get("address") else "",
                    phone=selected_store["phone"] if selected_store.get("phone") else "",
                )
                self._update_store_logo(selected_store.get("logo"))
            update_client_config(updates)

            self.refresh_active_shift()
            if self.active_view_key:
                active_view = self.views.get(self.active_view_key)
                if active_view:
                    if self.active_view_key == "pos" and hasattr(active_view, "load_catalog"):
                        active_view.load_catalog()
                    elif hasattr(active_view, "load_data"):
                        try:
                            active_view.load_data(force=True)
                        except TypeError:
                            active_view.load_data()
                    elif hasattr(active_view, "refresh"):
                        active_view.refresh()

    def refresh_active_shift(self, on_done_callback=None):
        station_id = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        store_id = client_config.get("store_id", 1)

        def _fetch():
            return api_client.get_active_shift(register_no=station_id, store_id=store_id)

        def _update_ui(res):
            if not self.winfo_exists():
                return
            is_pos_ready = self.views.is_instantiated("pos") if hasattr(self.views, "is_instantiated") else ("pos" in self.views)
            is_shift_ready = self.views.is_instantiated("shift") if hasattr(self.views, "is_instantiated") else ("shift" in self.views)

            if res is None:
                # Jika terjadi gangguan jaringan/server sementara (res=None),
                # pertahankan state active_shift yang sudah ada agar kasir tidak terkunci keluar (gemini.md Bab 5.3)
                self._update_statusbar_user()
                if is_pos_ready and hasattr(self.views["pos"], "update_shift_header"):
                    self.views["pos"].update_shift_header()
                if callable(on_done_callback):
                    try:
                        on_done_callback(res)
                    except Exception:
                        pass
                return

            if isinstance(res, dict) and res.get("has_active_shift") is True:
                self.active_shift = res["shift"]
                if self.active_shift.get("is_cross_day"):
                    days = self.active_shift.get("days_open", 1)
                    self.lbl_shift_badge.configure(
                        text=f"Shift Lintas Hari (+{days}h)",
                        fg=TEXT_ERROR, bg=BG_ERROR
                    )
                else:
                    self.lbl_shift_badge.configure(
                        text=f"{self.active_shift['shift_number']} ({self.active_shift['register_no']})",
                        fg=TEXT_PRIMARY, bg=BG_MAIN
                    )
            elif isinstance(res, dict) and res.get("has_active_shift") is False:
                # HANYA kosongkan active_shift jika server secara eksplisit mengonfirmasi has_active_shift == False
                self.active_shift = None
                self.lbl_shift_badge.configure(text="Shift Ditutup", fg=TEXT_WARNING, bg=BG_WARNING)
            else:
                # Respons error/tidak terduga (misal HTTP 500 error json): pertahankan active_shift yang sudah ada
                self._update_statusbar_user()
                if is_pos_ready and hasattr(self.views["pos"], "update_shift_header"):
                    self.views["pos"].update_shift_header()
                if callable(on_done_callback):
                    try:
                        on_done_callback(res)
                    except Exception:
                        pass
                return

            self._update_statusbar_user()

            if is_shift_ready and self.active_view_key == "shift":
                self.views["shift"].refresh_shift_ui()
            if is_pos_ready and hasattr(self.views["pos"], "update_shift_header"):
                self.views["pos"].update_shift_header()

            if callable(on_done_callback):
                try:
                    on_done_callback(res)
                except Exception:
                    pass

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_update_ui, on_error=lambda e: _update_ui(None), root=self, channel="main:active_shift")

    def check_pending_eod_notification(self):
        """Memeriksa apakah ada hari operasional lampau yang belum Tutup Hari (EOD) dan menampilkan notifikasi."""
        if not self.current_user or not getattr(api_client, "token", None):
            return
        store_id = client_config.get("store_id", 1)
        today_str = get_now_wib().strftime("%Y-%m-%d")
        if getattr(self, "_eod_warned_today", None) == today_str:
            return

        def _fetch():
            return api_client.get_pending_eod_status(store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists() or not res:
                return

            unclosed_dates = res.get("unclosed_dates", [])
            stale_shifts_count = res.get("stale_shifts_count", 0)

            # Hanya muncul jika ada yang statusnya belum ditutup pada tanggal selain hari ini (tanggal lampau)
            unclosed_past_dates = [
                d for d in unclosed_dates if str(d).strip() != today_str
            ]
            if not unclosed_past_dates and "pending_dates" in res:
                unclosed_past_dates = [
                    p["date"] for p in res["pending_dates"]
                    if p.get("is_past") and str(p.get("date", "")).strip() != today_str
                ]

            # Jika tidak ada tanggal lampau yang belum ditutup dan tidak ada shift menggantung dari hari sebelumnya, jangan tampilkan popup
            if not unclosed_past_dates and stale_shifts_count == 0:
                return

            self._eod_warned_today = today_str

            msg_lines = ["PERINGATAN PENUTUPAN HARIAN (END OF DAY):"]
            if unclosed_past_dates:
                msg_lines.append(f"\n• Ditemukan {len(unclosed_past_dates)} tanggal transaksi lampau yang belum dilakukan Tutup Hari (Z-Report):")
                for d in unclosed_past_dates[:3]:
                    msg_lines.append(f"   - Tanggal: {d}")
                if len(unclosed_past_dates) > 3:
                    msg_lines.append(f"   - dan {len(unclosed_past_dates) - 3} tanggal lainnya...")
            if stale_shifts_count > 0:
                msg_lines.append(f"\n• Ditemukan {stale_shifts_count} sesi shift kasir dari hari sebelumnya yang masih berstatus OPEN.")

            msg_lines.append("\nHarap segera lakukan Tutup Hari di menu Tutup Buku (EOD) untuk menyelesaikan rekonsiliasi kas laci dan mengunci pembukuan harian.")

            if self.has_permission(["eod_z_report"]):
                msg_lines.append("\nApakah Anda ingin membuka menu Tutup Hari (EOD) sekarang?")
                if messagebox.askyesno("Pemberitahuan Tutup Harian", "\n".join(msg_lines), parent=self):
                    self.switch_to_tab("eod")
            else:
                messagebox.showwarning("Pemberitahuan Tutup Harian", "\n".join(msg_lines), parent=self)

        with non_blocking_busy():
            run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self, channel="main:pending_eod")

    def _open_period_closing_tab(self, sub_tab="eod"):
        if not self._guard():
            return
        tab_key = sub_tab if sub_tab in self.views else "eod"
        self.switch_to_tab(tab_key)

    def _open_opening_balance(self):
        if not self._guard(feature_key="accounting_opening_balance", deny_msg="Role akun Anda tidak memiliki hak akses ke Saldo Awal & Modal Usaha!"):
            return
        self.switch_to_tab("accounting_opening_balance")

    def open_standalone_report(
        self,
        report_key: str,
        title: str,
        view_class: type,
        init_kwargs=None,
        on_open_callback=None,
    ):
        """
        Membuka jendela laporan standalone full screen dengan singleton guard.
        Mematuhi GEMINI.md Bab 8.7:
        - Mode Full Screen / Maximized (state("zoomed") / -zoomed True)
        - minsize(scale_dpi(1024), scale_dpi(680))
        - set_window_icon(win)
        - Latar BG_MAIN
        - Topbar konsisten: judul laporan + tombol 'Tutup Laporan [Esc]'
        - Singleton guard via self._open_report_windows (anti-duplikasi, fokus ke depan bila sudah ada)
        """
        if not hasattr(self, "_open_report_windows"):
            self._open_report_windows = {}

        existing_win = self._open_report_windows.get(report_key)
        if existing_win and is_widget_alive(existing_win):
            try:
                existing_win.deiconify()
                try:
                    existing_win.state("zoomed")
                except Exception:
                    existing_win.attributes("-zoomed", True)
                existing_win.lift()
                existing_win.focus_force()
            except Exception as e:
                logger.debug(f"Gagal mengangkat jendela laporan {report_key}: {e}")

            if on_open_callback and hasattr(existing_win, "_report_view"):
                try:
                    on_open_callback(existing_win._report_view)
                except Exception as e:
                    logger.error(f"Error on_open_callback pada {report_key}: {e}")
            return existing_win

        # Buat jendela standalone Toplevel baru & daftarkan ke singleton SEBELUM instansiasi view (tutup celah double-open race)
        win = tk.Toplevel(self)
        self._open_report_windows[report_key] = win
        win.title(title)
        try:
            win.state("zoomed")
        except Exception:
            try:
                win.attributes("-zoomed", True)
            except Exception:
                pass

        win.minsize(scale_dpi(1024), scale_dpi(680))
        set_window_icon(win)
        win.configure(bg=BG_MAIN)

        # Topbar konsisten (GEMINI.md Bab 8.7 & 8.8)
        topbar = tk.Frame(win, bg=BG_HEADER_WHITE, padx=scale_dpi(16), pady=scale_dpi(8), relief="flat")
        topbar.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            topbar,
            text=f"📊 {title.upper()}",
            font=FONT_LABEL,
            fg=COLOR_PRIMARY,
            bg=BG_HEADER_WHITE
        )
        lbl_badge.pack(side="left")

        def _close_window(event=None):
            if self._open_report_windows.get(report_key) is win:
                self._open_report_windows.pop(report_key, None)
            try:
                win.destroy()
            except Exception:
                pass

        btn_close = create_btn_secondary(
            topbar,
            text="Tutup Laporan [Esc]",
            size="sm",
            command=_close_window
        )
        btn_close.pack(side="right")

        def _refresh_report(event=None):
            rv = getattr(win, "_report_view", None)
            if rv:
                if hasattr(rv, "load_data"):
                    try:
                        rv.load_data(force=True)
                    except TypeError:
                        rv.load_data()
                elif hasattr(rv, "load_summary_data"):
                    rv.load_summary_data()
            if is_widget_alive(lbl_sync):
                lbl_sync.configure(text=f"Diperbarui: {get_now_wib().strftime('%H.%M.%S')} WIB")

        btn_refresh = create_btn_secondary(
            topbar,
            text="Segarkan [F5]",
            size="sm",
            command=_refresh_report
        )
        btn_refresh.pack(side="right", padx=(scale_dpi(4), scale_dpi(4)))

        lbl_sync = tk.Label(
            topbar,
            text=f"Diperbarui: {get_now_wib().strftime('%H.%M.%S')} WIB",
            font=FONT_MICRO,
            fg=TEXT_PLACEHOLDER,
            bg=BG_HEADER_WHITE
        )
        lbl_sync.pack(side="right", padx=(scale_dpi(4), scale_dpi(8)))

        win.protocol("WM_DELETE_WINDOW", _close_window)
        win.bind("<Escape>", _close_window)
        win.bind("<F5>", _refresh_report)

        # Container view laporan + loading overlay instan selama konstruksi
        content_frame = tk.Frame(win, bg=BG_MAIN)
        content_frame.pack(fill="both", expand=True)

        rep_overlay = None
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            rep_overlay = LoadingOverlay(content_frame, bg=BG_MAIN)
            rep_overlay.show(f"Membuka {title.title()}")
            try:
                win.update_idletasks()
            except Exception:
                pass

        kwargs = dict(init_kwargs or {})
        self._set_busy_cursor(True)
        try:
            import inspect
            sig = inspect.signature(view_class.__init__)
            params = sig.parameters
            if "main_app" in params:
                kwargs["main_app"] = self
            elif "controller" in params:
                kwargs["controller"] = self
            elif "main_window" in params:
                kwargs["main_window"] = self

            if "current_user" in params and "current_user" not in kwargs:
                kwargs["current_user"] = self.current_user

            seq_before_report = get_bg_submit_seq()
            view = view_class(content_frame, **kwargs)
            report_fetched_in_init = (get_bg_submit_seq() != seq_before_report)
        except Exception as e:
            self._set_busy_cursor(False)
            logger.error(f"Gagal menginstansiasi view {view_class} untuk {report_key}: {e}", exc_info=True)
            _close_window()
            messagebox.showerror("Gagal Membuka Laporan", f"Terjadi kesalahan saat memuat tampilan laporan:\n{e}", parent=self)
            return None
        finally:
            self._set_busy_cursor(False)
            if rep_overlay is not None:
                try:
                    rep_overlay.hide()
                    rep_overlay.destroy()
                except Exception:
                    pass

        view.pack(fill="both", expand=True)
        win._report_view = view

        # Panggil loader data HANYA jika __init__ view belum memicu fetch awal (hindari double-fetch 2x HTTP)
        if hasattr(view, "load_data") and not report_fetched_in_init:
            self.after(50, lambda v=view: v.load_data() if is_widget_alive(v) else None)

        if on_open_callback:
            try:
                on_open_callback(view)
            except Exception as e:
                logger.error(f"Error executing on_open_callback: {e}")

        return win

    def _run_inventory_recalculation(self):
        if not self._guard(feature_key="inventory_recalculation", deny_msg="Role akun Anda tidak memiliki hak akses ke Rekalkulasi & Sinkronisasi Saldo Persediaan!"):
            return
        def _factory():
            from desktop.views.recalculation_dialog import InventoryRecalculationDialog
            store_id = client_config.get("store_id", 1)
            return InventoryRecalculationDialog(self, store_id=store_id)
        self._open_singleton_modal("inventory_recalculation", _factory)

    def _open_backup_restore_dialog(self):
        if not self._guard(feature_key="settings_backup_restore", deny_msg="Role akun Anda tidak memiliki hak akses ke Backup & Restore Database!"):
            return
        def _factory():
            from desktop.views.backup_restore_dialog import BackupRestoreDialog
            return BackupRestoreDialog(self, main_app=self)
        self._open_singleton_modal("settings_backup_restore", _factory)

    def _open_kkso_report_dialog(self):
        if not self._guard(feature_key="report_kkso", deny_msg="Role akun Anda tidak memiliki hak akses ke Laporan Hasil Stock Opname (KKSO)!"):
            return
        from desktop.views.report_kkso_view import ReportKKSOView
        self.open_standalone_report("report_kkso", "LAPORAN HASIL STOCK OPNAME (KKSO)", ReportKKSOView)

    def _open_stock_overview_dialog(self, product_id=None, active_tab_index=0):
        if not self._guard(feature_key="report_stock_overview", deny_msg="Role akun Anda tidak memiliki hak akses ke Laporan Persediaan & Mutasi Stok!"):
            return
        from desktop.views.report_stock_overview_view import ReportStockOverviewView
        kwargs = {}
        if product_id is not None:
            kwargs["product_id"] = product_id
        if active_tab_index != 0:
            kwargs["active_tab_index"] = active_tab_index

        win = self.open_standalone_report(
            "report_stock_overview",
            "LAPORAN PERSEDIAAN & MUTASI STOK BARANG",
            ReportStockOverviewView,
            init_kwargs=kwargs
        )
        if win and hasattr(win, "_report_view"):
            if active_tab_index != 0 and hasattr(win._report_view, "notebook"):
                try:
                    win._report_view.notebook.select(active_tab_index)
                except Exception:
                    pass
            if product_id is not None and hasattr(win._report_view, "switch_to_stock_card"):
                win._report_view.switch_to_stock_card(product_id)
        return win

    def _open_stock_card_dialog(self, product_id=None):
        return self._open_stock_overview_dialog(product_id=product_id, active_tab_index=1)

    def _open_movement_summary_dialog(self):
        return self._open_stock_overview_dialog(active_tab_index=2)

    def _open_report_sales_return(self):
        if not self._guard(feature_key="report_sales_return"):
            return
        from desktop.views.report_sales_return_view import ReportSalesReturnView
        self.open_standalone_report("report_sales_return", "LAPORAN RETUR PENJUALAN KONSUMEN", ReportSalesReturnView)

    def _open_report_promo_usage(self):
        if not self._guard(feature_key="report_promo_usage"):
            return
        from desktop.views.report_promo_usage_view import ReportPromoUsageView
        return self.open_standalone_report("report_promo_usage", "LAPORAN PENGGUNAAN PROMOSI", ReportPromoUsageView)

    def _open_report_purchase_bpb(self):
        if not self._guard(feature_key="report_purchase_bpb"):
            return
        from desktop.views.report_purchase_bpb_view import ReportPurchaseBPBView
        self.open_standalone_report("report_purchase_bpb", "LAPORAN PEMBELIAN & PENERIMAAN BARANG (BPB / LPB)", ReportPurchaseBPBView)

    def _open_report_purchase_return(self):
        if not self._guard(feature_key="report_purchase_return"):
            return
        from desktop.views.report_purchase_return_view import ReportPurchaseReturnView
        self.open_standalone_report("report_purchase_return", "LAPORAN RETUR PEMBELIAN KE SUPPLIER", ReportPurchaseReturnView)

    def _open_report_financial(self):
        if not self._guard(feature_key="report_financial"):
            return
        from desktop.views.report_financial_view import ReportFinancialView
        self.open_standalone_report("report_financial", "LAPORAN KEUANGAN BACKOFFICE (NERACA, LABA RUGI, ARUS KAS)", ReportFinancialView)

    def _open_report_tax_recap(self):
        if not self._guard(feature_key="report_tax_recap"):
            return
        from desktop.views.report_tax_recap_view import ReportTaxRecapView
        self.open_standalone_report("report_tax_recap", "REKAPITULASI PPN & e-FAKTUR PAJAK (SPT MASA PPN)", ReportTaxRecapView)

    def _open_report_accounting_ap(self):
        if not self._guard(feature_key="accounting_ap"):
            return
        from desktop.views.accounting_ap_view import AccountingAPView
        self.open_standalone_report("report_accounting_ap", "BUKU UTANG USAHA (ACCOUNTS PAYABLE)", AccountingAPView)

    def _open_report_accounting_ar(self):
        if not self._guard(feature_key="accounting_ar"):
            return
        from desktop.views.accounting_ar_view import AccountingARView
        self.open_standalone_report("report_accounting_ar", "BUKU PIUTANG DAGANG (ACCOUNTS RECEIVABLE)", AccountingARView)

    def _open_report_sales_summary(self):
        """Membuka laporan penjualan kasir standalone: Ringkasan per Nota."""
        if not self._guard(feature_key="report_sales"):
            return
        from desktop.views.report_sales_view import ReportSalesView
        return self.open_standalone_report(
            "report_sales",
            "LAPORAN PENJUALAN (RINGKASAN PER NOTA)",
            ReportSalesView,
            init_kwargs={"initial_mode": "summary"},
        )

    def _open_report_sales_detail(self):
        """Membuka laporan penjualan kasir standalone: Detail per Nota (Rincian Produk)."""
        if not self._guard(feature_key="report_sales_detail"):
            return
        from desktop.views.report_sales_view import ReportSalesView
        return self.open_standalone_report(
            "report_sales_detail",
            "LAPORAN PENJUALAN (DETAIL PER NOTA)",
            ReportSalesView,
            init_kwargs={"initial_mode": "details"},
        )

    def _open_report_sales_items(self):
        """Membuka laporan penjualan kasir standalone: Rekap per Items / Produk."""
        if not self._guard(feature_key="report_sales_items"):
            return
        from desktop.views.report_sales_view import ReportSalesView
        return self.open_standalone_report(
            "report_sales_items",
            "LAPORAN PENJUALAN PER ITEMS / PRODUK",
            ReportSalesView,
            init_kwargs={"initial_mode": "items"},
        )

    def _open_report_product_abc(self):
        """Membuka laporan analisis Pareto ABC & kontribusi margin produk."""
        if not self._guard(feature_key="report_product_abc"):
            return
        from desktop.views.report_product_abc_view import ReportProductABCView
        self.open_standalone_report(
            "report_product_abc",
            "ANALISIS PARETO ABC & KONTRIBUSI MARGIN PRODUK",
            ReportProductABCView
        )

    def _open_report_dead_stock(self):
        """Membuka laporan barang mati & slow-moving inventory (modal tertahan)."""
        if not self._guard(feature_key="report_dead_stock"):
            return
        from desktop.views.report_dead_stock_view import ReportDeadStockView
        self.open_standalone_report(
            "report_dead_stock",
            "ANALISIS BARANG MATI & SLOW-MOVING INVENTORY",
            ReportDeadStockView
        )

    def _open_report_cashier_audit(self):
        """Membuka laporan audit kinerja kasir & anomali transaksi (loss prevention)."""
        if not self._guard(feature_key="report_cashier_audit"):
            return
        from desktop.views.report_cashier_audit_view import ReportCashierAuditView
        self.open_standalone_report(
            "report_cashier_audit",
            "AUDIT KINERJA KASIR & ANOMALI TRANSAKSI",
            ReportCashierAuditView
        )

    def _open_report_cart_void(self, initial_cashier=None, initial_start=None, initial_end=None):
        """Membuka laporan read-only pembatalan item/Qty/keranjang/pending POS."""
        if not self._guard(feature_key="report_cart_void"):
            return
        from desktop.views.report_cart_void_view import ReportCartVoidView
        init_kwargs = {}
        if initial_cashier:
            init_kwargs["initial_cashier"] = initial_cashier
        if initial_start:
            init_kwargs["initial_start"] = initial_start
        if initial_end:
            init_kwargs["initial_end"] = initial_end
        return self.open_standalone_report(
            "report_cart_void",
            "LAPORAN PEMBATALAN ITEM & KERANJANG POS",
            ReportCartVoidView,
            init_kwargs=init_kwargs or None,
        )

    def _open_report_attendance(self):
        """Membuka Laporan Rekapitulasi Absensi & Kehadiran Karyawan secara standalone."""
        if not self._guard(feature_key="report_attendance"):
            return
        from desktop.views.report_attendance_view import ReportAttendanceView
        self.open_standalone_report(
            "report_attendance",
            "LAPORAN REKAPITULASI ABSENSI & KEHADIRAN KARYAWAN",
            ReportAttendanceView
        )

    def _open_report_owner_insights(self):
        """Membuka Pusat Keputusan Owner (Target & Event, Promo, Jam Sibuk Staf, Efisiensi Biaya)."""
        if not self._guard(feature_key="report_owner_insights"):
            return
        from desktop.views.report_owner_insights_view import ReportOwnerInsightsView
        self.open_standalone_report(
            "report_owner_insights",
            "PUSAT KEPUTUSAN OWNER — TARGET, PROMO, JADWAL STAF & EFISIENSI BIAYA",
            ReportOwnerInsightsView
        )

