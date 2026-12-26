import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.rbac_dialog import (
    RBACDialog,
    UserFormDialog,
    RolePermissionDialog,
    _safe_invoke_callback,
)


def test_safe_invoke_callback_with_kwargs():
    called = []
    def my_cb(**kwargs):
        called.append(kwargs)

    _safe_invoke_callback(my_cb, target_user_id=42, extra="test")
    assert len(called) == 1
    assert called[0] == {"target_user_id": 42, "extra": "test"}


def test_safe_invoke_callback_with_specific_param():
    called = []
    def my_cb(target_user_id=None):
        called.append(target_user_id)

    _safe_invoke_callback(my_cb, target_user_id=88, extra="ignored")
    assert len(called) == 1
    assert called[0] == 88


def test_safe_invoke_callback_with_zero_params():
    called = []
    def my_cb():
        called.append(True)

    _safe_invoke_callback(my_cb, target_user_id=100)
    assert len(called) == 1
    assert called[0] is True


def test_safe_invoke_callback_does_not_swallow_internal_type_error():
    call_count = 0
    def faulty_cb(**kwargs):
        nonlocal call_count
        call_count += 1
        # Trigger internal TypeError inside callback
        raise TypeError("Internal error inside callback")

    with pytest.raises(TypeError):
        _safe_invoke_callback(faulty_cb, target_user_id=50)

    # Must be called exactly once, never retried or swallowed
    assert call_count == 1


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_user_form_dialog_rejects_unknown_role(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    roles = [{"id": 10, "name": "Manager"}, {"id": 11, "name": "Operator"}]
    dlg = UserFormDialog(root_tk, user=None, roles=roles, stores=[])

    dlg.ent_username.insert(0, "newuser")
    dlg.ent_password.insert(0, "Password123")
    dlg.ent_fullname.insert(0, "New User")
    dlg.cb_role.set("NonExistentRole")

    with patch("tkinter.messagebox.showwarning") as mock_warn, \
         patch("desktop.views.rbac_dialog.api_client.create_user") as mock_create, \
         patch("desktop.views.rbac_dialog.api_client.get_roles", return_value=roles):

        dlg._do_save()

        # Must reject save with warning, never default to 1 (Admin)
        assert mock_warn.called
        assert "tidak ditemukan" in mock_warn.call_args[0][1]
        assert not mock_create.called

    dlg.destroy()


def test_user_form_dialog_resolves_actual_role_id(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    # Custom role with non-standard ID
    roles = [{"id": 77, "name": "Kasir Senior"}]
    dlg = UserFormDialog(root_tk, user=None, roles=roles, stores=[])

    dlg.ent_username.insert(0, "kasir_senior")
    dlg.ent_password.insert(0, "Password123")
    dlg.ent_fullname.insert(0, "Kasir Senior")
    dlg.cb_role.set("Kasir Senior")

    with patch("desktop.views.rbac_dialog.api_client.create_user") as mock_create, \
         patch("desktop.views.rbac_dialog.run_in_background") as mock_run:

        dlg._do_save()

        assert mock_run.called
        task_fn = mock_run.call_args[1]["task"] if "task" in mock_run.call_args[1] else mock_run.call_args[0][0]
        task_fn()

        # Ensured role_id passed to API is 77, not hardcoded 1-4
        assert mock_create.called
        payload = mock_create.call_args[0][0]
        assert payload["role_id"] == 77

    dlg.destroy()


def test_rbac_dialog_callbacks_accept_kwargs():
    # Verify method signatures accept **kwargs
    import inspect
    sig_users = inspect.signature(RBACDialog._load_users)
    assert any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_users.parameters.values())

    sig_roles = inspect.signature(RBACDialog._load_roles)
    assert any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_roles.parameters.values())


def test_admin_user_form_password_field_enabled_for_admin(root_tk):
    """Memastikan form edit pengguna untuk user 'admin' tidak terkunci jika diakses oleh Administrator."""
    if not root_tk:
        pytest.skip("No graphical display available")

    roles = [{"id": 1, "name": "Admin"}]
    user_admin = {"id": 1, "username": "admin", "full_name": "Administrator", "role_name": "Admin", "role_id": 1}

    with patch("desktop.views.rbac_dialog.api_client.user", {"id": 1, "username": "admin", "role": "Admin"}):
        dlg = UserFormDialog(root_tk, user=user_admin, roles=roles, stores=[])

        # Password dan tombol simpan harus aktif
        assert str(dlg.ent_password.cget("state")) != "disabled"
        assert str(dlg.btn_save.cget("state")) != "disabled"
        # Role tetap terkunci di Admin
        assert str(dlg.cb_role.cget("state")) == "disabled"
        assert dlg.cb_role.get() == "Admin"

        dlg.destroy()


def test_rbac_dialog_ui_tokens_static_audit():
    """Audit statis: tidak ada hex literal, tuple font literal, LabelFrame, relief='solid', warna header lama, atau emoji."""
    import ast
    import re
    from pathlib import Path

    src = Path("desktop/views/rbac_dialog.py").read_text(encoding="utf-8")

    # Zero hex literal
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", src) is None, "Ditemukan warna hex literal di rbac_dialog.py"
    # Zero LabelFrame
    assert "LabelFrame" not in src, "Ditemukan LabelFrame di rbac_dialog.py"
    # Zero relief="solid"
    assert re.search(r'relief\s*=\s*["\']solid["\']', src) is None, "Ditemukan relief='solid' di rbac_dialog.py"
    # Zero BG_MODAL_HEADER / BG_MODAL_CARD
    assert "BG_MODAL_HEADER" not in src
    assert "BG_MODAL_CARD" not in src
    # Zero old green/warning/outline button helpers
    for banned in ("create_btn_add", "create_btn_save", "create_btn_warning", "create_btn_outline", "create_btn_edit", "create_btn_refresh", "create_btn_secondary", "ds_filter_button", "ds_search_entry"):
        assert banned not in src, f"Helper lama masih dipakai: {banned}"
    # Zero emojis
    assert not any(ord(ch) > 0x2600 for ch in src), "Ditemukan karakter emoji di rbac_dialog.py"

    # Zero literal font-size tuples like ("Segoe UI", 12) or (FONT_NAME, -14)
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "font":
            assert not isinstance(node.value, ast.Tuple), f"Literal font tuple ditemukan di baris {node.lineno}"


def test_role_permission_dialog_open_and_save_without_changes_preserves_data(root_tk):
    """Membuka RolePermissionDialog lalu Simpan tanpa perubahan tidak mengubah payload."""
    if not root_tk:
        pytest.skip("No graphical display available")

    perms = [
        {"key": "pos", "label": "Kasir POS", "group": "Penjualan"},
        {"key": "pos_void", "label": "Void Transaksi", "group": "Penjualan"},
        {"key": "inventory_stock_view", "label": "Lihat Stok", "group": "Inventori"},
    ]
    role = {
        "id": 22,
        "name": "Supervisor",
        "description": "Pengawas shift toko",
        "is_manager": True,
        "permissions": ["pos", "inventory_stock_view"],
    }
    dlg = RolePermissionDialog(root_tk, role=role, all_perms=perms)

    with patch("desktop.views.rbac_dialog.api_client.update_role") as mock_upd, \
         patch("desktop.views.rbac_dialog.run_in_background") as mock_run:
        dlg._do_save()
        assert mock_run.called
        task_fn = mock_run.call_args[0][0]
        task_fn()

        assert mock_upd.called
        rid, payload = mock_upd.call_args[0]
        assert rid == 22
        assert payload["name"] == role["name"]
        assert payload["description"] == role["description"]
        assert payload["is_manager"] is True
        assert set(payload["permissions"]) == set(role["permissions"])

    dlg.close_modal()


def test_user_form_dialog_open_and_save_without_changes_preserves_data(root_tk):
    """Membuka UserFormDialog lalu Simpan tanpa perubahan tidak mengubah data maupun mengirim password/photo."""
    if not root_tk:
        pytest.skip("No graphical display available")

    roles = [{"id": 1, "name": "Admin"}, {"id": 5, "name": "Cashier"}]
    stores = [{"id": 2, "name": "Cabang Selatan"}]
    user = {
        "id": 15,
        "username": "kasir_siti",
        "full_name": "Siti Rahma",
        "email": "siti@tokoku.test",
        "role_id": 5,
        "role_name": "Cashier",
        "store_id": 2,
        "is_active": True,
        "has_photo": True,
    }
    with patch("desktop.views.rbac_dialog.api_client.user", {"id": 1, "username": "admin", "role": "Admin"}):
        dlg = UserFormDialog(root_tk, user=user, roles=roles, stores=stores)

        with patch("desktop.views.rbac_dialog.api_client.update_user") as mock_upd, \
             patch("desktop.views.rbac_dialog.run_in_background") as mock_run:
            dlg._do_save()
            assert mock_run.called
            task_fn = mock_run.call_args[0][0]
            task_fn()

            assert mock_upd.called
            uid, payload = mock_upd.call_args[0]
            assert uid == 15
            assert payload == {
                "full_name": "Siti Rahma",
                "email": "siti@tokoku.test",
                "role_id": 5,
                "warehouse_store_id": 2,
                "is_active": True,
            }
            assert "password" not in payload
            assert "photo" not in payload

        dlg.close_modal()


def test_rbac_dialogs_ui_ux_matrix_resolutions_and_dpi(root_tk):
    """Verifikasi aplikasi berjalan untuk ketiga modal RBAC pada 1366x768 & 1920x1080 skala 100% & 125%."""
    if not root_tk:
        pytest.skip("No graphical display available")

    from tkinter import ttk
    import desktop.styles as _styles
    from desktop.styles import BG_MODAL_CANVAS, BORDER_CONTROL, FONT_SIZE_BODY, MODAL_MAX_HEIGHT_RATIO
    from desktop.views.button_helper import UIButton

    perms = [
        {"key": f"perm_{g}_{i}", "label": f"Akses Modul {g} {i}", "group": f"Grup {g}"}
        for g in range(1, 5)
        for i in range(1, 5)
    ]
    roles = [
        {"id": 1, "name": "Admin", "description": "Administrator penuh", "is_manager": True, "permissions": [p["key"] for p in perms]},
        {"id": 2, "name": "Cashier", "description": "Kasir toko", "is_manager": False, "permissions": ["perm_1_1"]},
    ]
    stores = [{"id": 1, "name": "Pusat"}, {"id": 2, "name": "Cabang Barat"}]
    edit_user = {
        "id": 9,
        "username": "budi_kasir",
        "full_name": "Budi Santoso",
        "email": "budi@tokoku.test",
        "role_id": 2,
        "role_name": "Cashier",
        "store_id": 1,
        "is_active": True,
        "has_photo": False,
    }
    paginator_nav = {"«", "◀", "▶", "»"}

    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    scenarios = [
        (1366, 768, 1.0),
        (1366, 768, 1.25),
        (1920, 1080, 1.0),
        (1920, 1080, 1.25),
    ]

    for sw, sh, dpi in scenarios:
        orig_dpi = _styles.DPI_SCALE
        _styles.DPI_SCALE = dpi
        try:
            with patch("desktop.views.rbac_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch.object(tk.Misc, "winfo_screenwidth", return_value=sw), \
                 patch.object(tk.Misc, "winfo_screenheight", return_value=sh), \
                 patch("desktop.views.rbac_dialog.api_client") as mock_api, \
                 patch("desktop.views.rbac_dialog.run_in_background"):
                mock_api.user = {"id": 1, "username": "admin", "role": "Admin"}
                mock_api.get_available_permissions.return_value = perms
                mock_api.get_roles.return_value = roles
                mock_api.get_stores.return_value = stores
                mock_api.get_users.return_value = [edit_user]

                for factory, label in (
                    (lambda: RBACDialog(root_tk), "RBACDialog"),
                    (lambda: UserFormDialog(root_tk, user=edit_user, roles=roles, stores=stores), "UserFormDialog"),
                    (lambda: RolePermissionDialog(root_tk, role=roles[1], all_perms=perms), "RolePermissionDialog"),
                ):
                    dlg = factory()
                    try:
                        dlg.update_idletasks()
                        dlg.update()

                        # Tanpa pita header / subtitle / LabelFrame
                        assert getattr(dlg, "header_frame", None) is None, f"{label} masih memiliki header_frame"
                        all_widgets = list(_walk(dlg))
                        assert not any(isinstance(w, tk.LabelFrame) for w in all_widgets), f"{label} memakai LabelFrame"

                        # Tinggi <= 90% layar monitor aktif
                        max_h = int(sh * MODAL_MAX_HEIGHT_RATIO)
                        assert dlg.winfo_height() <= max_h + 2, (
                            f"{label} ({sw}x{sh} @{dpi}) tinggi {dlg.winfo_height()} > 90% ({max_h})"
                        )

                        # Footer & tombol aksi terlihat di dalam dialog
                        dlg_bottom = dlg.winfo_rooty() + dlg.winfo_height()
                        for btn in [w for w in all_widgets if isinstance(w, UIButton) and w.master is dlg.bottom_bar or (isinstance(w, UIButton) and getattr(w, "_border_frame", None) is not None and w._border_frame.master is dlg.bottom_bar)]:
                            btn_bottom = btn.winfo_rooty() + btn.winfo_height()
                            assert btn_bottom <= dlg_bottom + 2, f"{label} tombol footer '{btn.cget('text')}' terpotong"

                        # Input Entry memakai font -14px & wrapper BORDER_CONTROL
                        entries = [w for w in all_widgets if type(w) is tk.Entry]
                        expected_px = f"-{round(FONT_SIZE_BODY * dpi)}"
                        for ent in entries:
                            assert hasattr(ent, "_border_wrap"), f"{label} Entry tanpa _border_wrap"
                            assert str(ent.cget("font")).endswith(expected_px) or str(expected_px) in str(ent.cget("font")), (
                                f"{label} font Entry tidak sesuai {expected_px}: {ent.cget('font')}"
                            )

                        # Combobox readonly tanpa sorotan seleksi
                        for cb in [w for w in all_widgets if isinstance(w, ttk.Combobox)]:
                            assert str(cb.cget("state")) == "readonly"
                            assert not cb.selection_present()

                        # TCheckbutton berlatar BG_MODAL_CANVAS (style RBAC.TCheckbutton)
                        st = ttk.Style(dlg)
                        assert st.lookup("RBAC.TCheckbutton", "background").lower() == BG_MODAL_CANVAS.lower()

                        # Tombol non-paginator: secondary memakai _border_frame BORDER_CONTROL
                        ui_buttons = [w for w in all_widgets if isinstance(w, UIButton) and w.cget("text") not in paginator_nav]
                        for b in ui_buttons:
                            if b.variant_name == "secondary":
                                assert getattr(b, "_border_frame", None) is not None, f"{label} tombol secondary '{b.cget('text')}' tanpa _border_frame"
                                assert str(b._border_color).lower() == BORDER_CONTROL.lower()

                        # Single primary per dialog / tab
                        if label == "RBACDialog":
                            assert dlg.notebook.winfo_height() >= int(dlg.card_container.winfo_height() * 0.85)
                            for tab_id in dlg.notebook.tabs():
                                tab_w = dlg.nametowidget(tab_id)
                                primaries = [w for w in _walk(tab_w) if isinstance(w, UIButton) and w.variant_name == "primary"]
                                assert len(primaries) == 1, f"Tab {tab_id} memiliki {len(primaries)} tombol primary"
                        else:
                            primaries = [b for b in ui_buttons if b.variant_name == "primary"]
                            assert len(primaries) == 1, f"{label} memiliki {len(primaries)} tombol primary"
                            # Urutan footer: Batal (kiri) < Simpan (kanan)
                            if hasattr(dlg, "btn_save") and hasattr(dlg, "btn_cancel"):
                                assert dlg.btn_cancel.winfo_rootx() < dlg.btn_save.winfo_rootx(), f"{label} urutan footer salah"
                    finally:
                        # Pastikan close_modal() bersih tanpa RecursionError
                        dlg.close_modal()
        finally:
            _styles.DPI_SCALE = orig_dpi
