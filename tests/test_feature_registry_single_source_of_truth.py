import pytest
from unittest.mock import patch, MagicMock

from desktop.navigation_registry import (
    FEATURE_REGISTRY,
    MENU_CASCADES,
    SIDEBAR_ORDER,
    SIDEBAR_RULES,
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
    """Memastikan SIDEBAR_RULES dihasilkan langsung dari FEATURE_REGISTRY."""
    assert len(SIDEBAR_ORDER) == 12
    assert len(SIDEBAR_RULES) == 12

    for key in SIDEBAR_ORDER:
        assert key in SIDEBAR_RULES, f"Tombol sidebar '{key}' tidak ada di SIDEBAR_RULES"
        feat = FEATURE_REGISTRY.get(key)
        assert feat is not None, f"Tombol sidebar '{key}' tidak ada di FEATURE_REGISTRY"
        expected_perm = feat.get("sidebar", {}).get("perm", feat.get("perm"))
        assert SIDEBAR_RULES[key] == expected_perm, (
            f"Permission di SIDEBAR_RULES untuk '{key}' ({SIDEBAR_RULES[key]}) "
            f"berbeda dari FEATURE_REGISTRY ({expected_perm})"
        )


def test_menu_cascades_reference_valid_features():
    """Memastikan setiap item di MENU_CASCADES terdaftar di FEATURE_REGISTRY."""
    assert len(MENU_CASCADES) == 11

    for cascade in MENU_CASCADES:
        assert "attr" in cascade
        assert "label" in cascade
        assert "items" in cascade
        for item_key in cascade["items"]:
            assert item_key in FEATURE_REGISTRY, (
                f"Item '{item_key}' pada cascade '{cascade['label']}' tidak terdaftar di FEATURE_REGISTRY"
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
