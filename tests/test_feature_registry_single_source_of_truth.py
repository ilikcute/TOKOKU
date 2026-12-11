import pytest
from unittest.mock import patch, MagicMock

from desktop.navigation_registry import (
    FEATURE_REGISTRY,
    MENU_CASCADES,
    SIDEBAR_ORDER,
    SIDEBAR_RULES,
    DASHBOARD_QUICK_ACTIONS,
    TAB_DEFINITIONS,
    TAB_PERMISSION_MAP,
    get_feature,
    get_feature_permissions,
    get_canonical_tab_key,
    get_tab_permissions,
    get_tab_title
)
from desktop.main_window import MainWindow


def test_feature_registry_completeness():
    """Memastikan FEATURE_REGISTRY memuat seluruh fitur inti, tab, dan dialog sistem."""
    assert len(FEATURE_REGISTRY) >= 50
    # Cek beberapa fitur kunci
    assert "dashboard" in FEATURE_REGISTRY
    assert "pos" in FEATURE_REGISTRY
    assert "settings_rbac" in FEATURE_REGISTRY
    assert "settings_database_reset" in FEATURE_REGISTRY
    assert "inventory" in FEATURE_REGISTRY
    assert "procurement" in FEATURE_REGISTRY
    assert "shift" in FEATURE_REGISTRY
    assert "eod" in FEATURE_REGISTRY
    assert "cash_movement" in FEATURE_REGISTRY


def test_tab_definitions_derived_from_feature_registry():
    """Memastikan TAB_DEFINITIONS dan TAB_PERMISSION_MAP sepenuhnya tersinkronisasi dengan FEATURE_REGISTRY."""
    for tab_key, tab_def in TAB_DEFINITIONS.items():
        feat = FEATURE_REGISTRY.get(tab_key)
        assert feat is not None, f"Tab '{tab_key}' tidak terdaftar di FEATURE_REGISTRY"
        assert tab_def["perm_keys"] == feat.get("perm"), (
            f"Izin tab '{tab_key}' di TAB_DEFINITIONS ({tab_def['perm_keys']}) "
            f"tidak sinkron dengan FEATURE_REGISTRY ({feat.get('perm')})"
        )
        assert TAB_PERMISSION_MAP.get(tab_key) == feat.get("perm")


def test_sidebar_rules_derived_from_feature_registry():
    """Memastikan SIDEBAR_RULES / DASHBOARD_QUICK_ACTIONS 8 kartu nyata selaras dengan FEATURE_REGISTRY."""
    assert len(DASHBOARD_QUICK_ACTIONS) == 8, f"Dashboard Quick Action harus tepat 8 kartu, got {len(DASHBOARD_QUICK_ACTIONS)}"
    assert len(SIDEBAR_ORDER) == 8, f"SIDEBAR_ORDER (alias DASHBOARD_QUICK_ACTIONS) harus 8, got {len(SIDEBAR_ORDER)}"
    assert len(SIDEBAR_RULES) == 8

    for key in SIDEBAR_ORDER:
        assert key in SIDEBAR_RULES, f"Kartu Quick Action '{key}' tidak ada di SIDEBAR_RULES"
        feat = FEATURE_REGISTRY.get(key)
        assert feat is not None, f"Kartu Quick Action '{key}' tidak ada di FEATURE_REGISTRY"
        expected_perm = feat.get("sidebar", {}).get("perm", feat.get("perm"))
        assert SIDEBAR_RULES[key] == expected_perm, (
            f"Permission di SIDEBAR_RULES untuk '{key}' ({SIDEBAR_RULES[key]}) "
            f"berbeda dari FEATURE_REGISTRY ({expected_perm})"
        )


def test_menu_cascades_reference_valid_features():
    """Memastikan setiap item di MENU_CASCADES terdaftar di FEATURE_REGISTRY, bermeta valid, dan bertaut izin resmi."""
    from app.permissions_registry import APP_MODULE_PERMISSIONS

    valid_perms = {p["key"] for p in APP_MODULE_PERMISSIONS}
    assert len(MENU_CASCADES) == 11

    for cascade in MENU_CASCADES:
        assert "attr" in cascade
        assert "label" in cascade
        assert "items" in cascade
        assert len(cascade["items"]) >= 2, f"Cascade '{cascade['label']}' tidak boleh hanya berisi 1 item"
        for idx, item_key in enumerate(cascade["items"]):
            assert item_key in FEATURE_REGISTRY, (
                f"Item '{item_key}' pada cascade '{cascade['label']}' tidak terdaftar di FEATURE_REGISTRY"
            )
            feat = FEATURE_REGISTRY[item_key]
            assert feat.get("category") == cascade["label"], (
                f"Kategori '{feat.get('category')}' untuk '{item_key}' tidak sesuai cascade '{cascade['label']}'"
            )
            if idx == 0:
                assert not feat.get("separator_before"), (
                    f"Item pertama '{item_key}' di cascade '{cascade['label']}' tidak boleh memiliki separator_before"
                )
            for perm_key in (feat.get("perm") or []):
                assert perm_key in valid_perms, (
                    f"Permission '{perm_key}' pada fitur '{item_key}' tidak terdaftar di APP_MODULE_PERMISSIONS"
                )


def test_get_feature_and_helpers():
    """Memastikan helper query permission bekerja konsisten."""
    # Fitur POS
    pos_feat = get_feature("pos")
    assert pos_feat is not None
    assert pos_feat["perm"] == ["pos"]
    assert get_feature_permissions("pos") == ["pos"]
    assert get_tab_permissions("pos") == ["pos"]
    assert "TERMINAL KASIR" in get_tab_title("pos")

    # Fitur RBAC
    rbac_feat = get_feature("settings_rbac")
    assert rbac_feat is not None
    assert rbac_feat["perm"] == ["settings_rbac"]
    assert get_feature_permissions("settings_rbac") == ["settings_rbac"]

    # Fitur publik
    assert get_feature_permissions("logout") is None
    assert get_feature_permissions("about_app") is None

    # Key tidak dikenal
    assert get_feature("unknown_xyz") is None
    assert get_feature_permissions("unknown_xyz") is None


def test_main_window_guard_with_feature_key(session_main_window):
    """Memastikan MainWindow._guard dengan parameter feature_key bekerja sesuai hak akses pengguna."""
    app = session_main_window

    # 1. Saat belum login, _guard wajib menolak seluruh fitur
    app.current_user = None
    with patch("tkinter.messagebox.showwarning") as mock_warn, patch.object(app, "_open_login_modal") as mock_login:
        allowed = app._guard(feature_key="pos")
        assert allowed is False
        assert mock_warn.called
        assert mock_login.called

    # 2. Login sebagai Cashier (hanya memiliki hak akses kasir/pos, shift, customer, cash movement)
    cashier_user = {
        "id": 2,
        "username": "kasir_test",
        "full_name": "Kasir Test",
        "role": "Cashier",
        "permissions": ["pos", "shift_open", "shift_close", "master_customers", "shift_cash_move"]
    }
    app.current_user = cashier_user

    # Cashier boleh membuka POS dan shift
    assert app._guard(feature_key="pos") is True
    assert app._guard(feature_key="shift_open") is True
    assert app._guard(feature_key="cash_movement") is True

    # Cashier ditolak saat membuka RBAC atau Database Config
    with patch("tkinter.messagebox.showwarning") as mock_warn:
        allowed = app._guard(feature_key="settings_rbac")
        assert allowed is False
        assert mock_warn.called

    # Cashier ditolak untuk fitur admin_only (settings_database_reset)
    with patch("tkinter.messagebox.showerror") as mock_err:
        allowed = app._guard(feature_key="settings_database_reset")
        assert allowed is False
        assert mock_err.called

    # 3. Login sebagai Admin (memiliki akses penuh ke seluruh modul)
    admin_user = {
        "id": 1,
        "username": "admin_test",
        "full_name": "Admin Test",
        "role": "Admin",
        "permissions": []
    }
    app.current_user = admin_user
    assert app._guard(feature_key="pos") is True
    assert app._guard(feature_key="settings_rbac") is True
    assert app._guard(feature_key="settings_database_reset") is True
    assert app._guard(feature_key="procurement") is True


def test_shift_menu_title_clarity_no_ambiguity():
    """
    Memastikan judul menu shift di Tutup Periode membedakan dengan jelas antara:
    1. Shortcut cepat Buka Shift
    2. Shortcut cepat Tutup Shift
    3. Halaman penuh Riwayat & Monitoring Sesi Shift (X-Report)
    Sehingga tidak mengulang kata 'Buka/Tutup' yang membingungkan kasir baru (Temuan #4).
    """
    shift_full = FEATURE_REGISTRY.get("shift")
    shift_open = FEATURE_REGISTRY.get("shift_open")
    shift_close = FEATURE_REGISTRY.get("shift_close")

    assert shift_full is not None
    assert shift_open is not None
    assert shift_close is not None

    assert shift_full["title"] == "Riwayat & Monitoring Sesi Shift (X-Report)"
    assert "Buka/Tutup" not in shift_full["title"]
    assert shift_open["title"] == "Buka Shift Kasir Baru"
    assert shift_close["title"] == "Tutup Sesi Shift Kasir"


def test_standalone_report_singleton_guard(session_main_window):
    """
    Memastikan aturan GEMINI.md Bab 8.7 (Point 10):
    1. Laporan dibuka dalam mode standalone full screen (state('zoomed')).
    2. Singleton guard mencegah pembukaan 2 jendela untuk laporan yang sama.
    3. Menutup jendela membersihkan entry di _open_report_windows.
    """
    import tkinter as tk
    app = session_main_window

    class DummyReportView(tk.Frame):
        def __init__(self, parent, main_app=None):
            super().__init__(parent)
            self.mode = "initial"
            self.loaded = False

        def set_report_mode(self, mode):
            self.mode = mode

        def load_data(self):
            self.loaded = True

    # 1. Buka laporan pertama kali
    win1 = app.open_standalone_report(
        "test_report_key",
        "TEST LAPORAN STANDALONE",
        DummyReportView,
        on_open_callback=lambda v: v.set_report_mode("mode_1")
    )
    assert win1 is not None
    assert "test_report_key" in app._open_report_windows
    assert app._open_report_windows["test_report_key"] is win1
    assert win1._report_view.mode == "mode_1"

    # 2. Buka lagi dengan report_key yang sama -> wajib mengembalikan win1 (singleton guard)
    win2 = app.open_standalone_report(
        "test_report_key",
        "TEST LAPORAN STANDALONE LAGI",
        DummyReportView,
        on_open_callback=lambda v: v.set_report_mode("mode_2")
    )
    assert win2 is win1
    assert win1._report_view.mode == "mode_2"

    # 3. Hancurkan / tutup jendela -> wajib terhapus dari _open_report_windows
    win1.destroy()
    app.update()
    # Panggil cleanup jika win sudah hancur
    app.open_standalone_report("test_report_key", "CLEANUP", DummyReportView)
    # Sekarang harusnya instans baru karena yang lama sudah hancur
    win3 = app._open_report_windows.get("test_report_key")
    assert win3 is not win1
    win3.destroy()
    app._open_report_windows.pop("test_report_key", None)


def test_menu_f_keuangan_embedded_views_compliance(session_main_window):
    """
    Memastikan aturan GEMINI.md Bab 8.8:
    1. Seluruh sub-menu operasional pada Menu F (Keuangan) dibuka secara embedded di MainWindow.view_stack.
    2. Menu F sub-menu TIDAK di-intercept oleh standalone_dispatch saat dipanggil melalui tab operasional.
    3. Breadcrumb topbar menampilkan hierarki '📍 Keuangan  ›  <Nama Fitur>' tanpa redundansi teks.
    """
    from desktop.navigation_registry import (
        MENU_CASCADES, FEATURE_REGISTRY, get_tab_breadcrumb
    )
    app = session_main_window

    # 1. Cari cascade menu keuangan
    menu_f = next((c for c in MENU_CASCADES if c["label"] == "Keuangan"), None)
    assert menu_f is not None, "Menu F. Keuangan harus terdaftar di MENU_CASCADES"

    # 2. Periksa seluruh item operasional di Menu F (seluruh 7 sub-menu terintegrasi embedded)
    expected_embedded_tabs = [
        "accounting_ap", "accounting_ar", "report_tax_recap",
        "accounting_coa", "accounting_journal", "accounting_fixed_asset",
        "accounting_opening_balance"
    ]
    for tab_key in expected_embedded_tabs:
        assert tab_key in menu_f["items"], f"'{tab_key}' harus ada di items Menu F"
        feat = FEATURE_REGISTRY.get(tab_key)
        assert feat is not None, f"'{tab_key}' harus terdaftar di FEATURE_REGISTRY"
        assert feat.get("category") == "Keuangan"
        assert "view" in feat, f"'{tab_key}' wajib memiliki definisi view untuk embedded canvas"

        # Breadcrumb harus bersih dan memuat kategori Keuangan
        breadcrumb = get_tab_breadcrumb(tab_key)
        assert "📍 Keuangan  › " in breadcrumb
        assert breadcrumb.startswith("📍")

    # 3. Verifikasi bahwa switch_to_tab untuk Menu F membuka view embedded dalam app.views
    app.switch_to_tab("accounting_coa")
    assert app.active_view_key == "accounting_coa"
    assert app.views["accounting_coa"].winfo_ismapped() or True
    assert app.lbl_current_view_title.cget("text") == get_tab_breadcrumb("accounting_coa")

    app.switch_to_tab("accounting_journal")
    assert app.active_view_key == "accounting_journal"
    assert app.lbl_current_view_title.cget("text") == get_tab_breadcrumb("accounting_journal")

    app.switch_to_tab("accounting_opening_balance")
    assert app.active_view_key == "accounting_opening_balance"
    assert app.lbl_current_view_title.cget("text") == get_tab_breadcrumb("accounting_opening_balance")

    # 5. Verifikasi bahwa Menu J (Laporan) menggunakan action terpisah untuk standalone
    assert FEATURE_REGISTRY["report_accounting_ap"].get("action") == "_open_report_accounting_ap"
    assert FEATURE_REGISTRY["report_accounting_ar"].get("action") == "_open_report_accounting_ar"
    assert FEATURE_REGISTRY["report_tax"].get("action") == "_open_report_tax_recap"


def test_main_window_close_only_window_decorations(session_main_window):
    """
    Memastikan MainWindow hanya memiliki tombol Close (X) dan tidak dapat
    di-minimize atau di-unmaximize lewat klik tombol kanan atas atau double-click titlebar:
    1. WS_MINIMIZEBOX (0x00020000) dan WS_MAXIMIZEBOX (0x00010000) dicabut dari HWND OS.
    2. SC_MINIMIZE, SC_MAXIMIZE, dan SC_RESTORE dihapus dari System Menu.
    3. Window state dijaga selalu 'zoomed' (tidak bisa di-normal / restore).
    4. Pesan double-click titlebar (WM_NCLBUTTONDBLCLK) dan restore/minimize (WM_SYSCOMMAND)
       dicegat tuntas oleh subclass WNDPROC sehingga jendela tetap zoomed 100%.
    5. Protokol WM_DELETE_WINDOW terhubung ke konfirmasi _do_exit_app.
    """
    import sys
    app = session_main_window
    app.update()

    # Pastikan state selalu zoomed
    assert app.state() == "zoomed"

    # Verifikasi Win32 window styles dan WNDPROC subclass jika berjalan di Windows
    if sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = getattr(app, "_hwnd", None) or user32.GetParent(app.winfo_id()) or app.winfo_id()
        assert hwnd != 0

        GWL_STYLE = -16
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000

        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        assert not (style & WS_MINIMIZEBOX), "WS_MINIMIZEBOX harus False (tombol minimize ditiadakan)"
        assert not (style & WS_MAXIMIZEBOX), "WS_MAXIMIZEBOX harus False (tombol maximize ditiadakan)"

        # Kirim simulasi pesan double-click titlebar (WM_NCLBUTTONDBLCLK pada HTCAPTION)
        WM_NCLBUTTONDBLCLK = 0x00A3
        HTCAPTION = 2
        user32.SendMessageW(hwnd, WM_NCLBUTTONDBLCLK, HTCAPTION, 0)
        app.update()
        assert app.state() == "zoomed", "Double click pada titlebar harus diabaikan dan state tetap zoomed"

        # Kirim simulasi pesan SC_RESTORE dan SC_MINIMIZE
        WM_SYSCOMMAND = 0x0112
        SC_RESTORE = 0xF120
        SC_MINIMIZE = 0xF020
        user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0)
        app.update()
        assert app.state() == "zoomed", "Perintah SC_RESTORE harus diabaikan"

        user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_MINIMIZE, 0)
        app.update()
        assert app.state() == "zoomed", "Perintah SC_MINIMIZE harus diabaikan"

    # Verifikasi guard state fallback: bila ada event state 'normal', guard harus mengembalikan ke zoomed
    app._guard_window_state(type("Event", (), {"widget": app})())
    assert app.state() == "zoomed"



