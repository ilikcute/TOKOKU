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
