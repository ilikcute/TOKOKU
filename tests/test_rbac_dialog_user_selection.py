import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.rbac_dialog import RBACDialog, UserFormDialog

@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_rbac_dialog_renders_all_users_without_pagination(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    # Generate 26 mock users
    mock_users = [
        {"id": i, "username": f"user_{i:03d}", "full_name": f"User {i}", "role_name": "Cashier", "store_name": "Semua Cabang", "email": None, "is_active": True}
        for i in range(1, 27)
    ]

    with patch("desktop.views.rbac_dialog.api_client") as mock_api:
        mock_api.get_available_permissions.return_value = []
        mock_api.get_roles.return_value = [{"id": 1, "name": "Admin"}]
        mock_api.get_stores.return_value = []
        mock_api.get_users.return_value = mock_users

        dlg = RBACDialog(root_tk)
        dlg.users = mock_users
        dlg._render_users_table()

        # All 26 users are rendered directly in tree_users
        children = dlg.tree_users.get_children()
        assert len(children) == 26
        assert "1" in children
        assert "26" in children
        assert "Total: 26 Pengguna" in dlg.lbl_user_count.cget("text")

        # When target user is selected (e.g. user 26)
        dlg.tree_users.selection_set("26")
        assert dlg.tree_users.selection() == ("26",)

        dlg.destroy()


def test_rbac_dialog_search_and_clear(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_users = [
        {"id": 1, "username": "admin", "full_name": "Super Admin", "role_name": "Admin", "store_name": "Semua Cabang", "email": "admin@tokoku.com", "is_active": True},
        {"id": 2, "username": "kasir1", "full_name": "Budi Santoso", "role_name": "Cashier", "store_name": "Cabang 1", "email": "budi@tokoku.com", "is_active": True},
        {"id": 3, "username": "kasir2", "full_name": "Siti Rahma", "role_name": "Cashier", "store_name": "Cabang 2", "email": "siti@tokoku.com", "is_active": True},
    ]

    with patch("desktop.views.rbac_dialog.api_client") as mock_api:
        mock_api.get_available_permissions.return_value = []
        mock_api.get_roles.return_value = []
        mock_api.get_stores.return_value = []
        mock_api.get_users.return_value = mock_users

        dlg = RBACDialog(root_tk)
        dlg.users = mock_users
        dlg._render_users_table()
        assert len(dlg.tree_users.get_children()) == 3

        # Test search by name
        dlg.ent_search_u.insert(0, "budi")
        dlg._on_user_search_changed()
        children = dlg.tree_users.get_children()
        assert len(children) == 1
        assert children[0] == "2"

        # Test clear search
        dlg._clear_user_search()
        assert dlg.ent_search_u.get() == ""
        assert len(dlg.tree_users.get_children()) == 3

        dlg.destroy()


def test_rbac_dialog_column_sorting(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    mock_users = [
        {"id": 1, "username": "charlie", "full_name": "Charlie", "role_name": "Cashier", "store_name": "Semua Cabang", "email": None, "is_active": True},
        {"id": 2, "username": "alice", "full_name": "Alice", "role_name": "Admin", "store_name": "Semua Cabang", "email": None, "is_active": True},
        {"id": 3, "username": "bob", "full_name": "Bob", "role_name": "Supervisor", "store_name": "Semua Cabang", "email": None, "is_active": True},
    ]

    with patch("desktop.views.rbac_dialog.api_client") as mock_api:
        mock_api.get_available_permissions.return_value = []
        mock_api.get_roles.return_value = []
        mock_api.get_stores.return_value = []
        mock_api.get_users.return_value = mock_users

        dlg = RBACDialog(root_tk)
        dlg.users = mock_users

        # Sort by username ascending
        dlg._sort_users_by("username")
        dlg._render_users_table()
        children = list(dlg.tree_users.get_children())
        assert children == ["2", "3", "1"]  # alice, bob, charlie

        # Sort by username descending
        dlg._sort_users_by("username")
        dlg._render_users_table()
        children_desc = list(dlg.tree_users.get_children())
        assert children_desc == ["1", "3", "2"]  # charlie, bob, alice

        dlg.destroy()


def test_user_form_dialog_passes_target_user_id_on_create(root_tk):
    if not root_tk:
        pytest.skip("No graphical display available")

    roles = [{"id": 1, "name": "Admin"}, {"id": 2, "name": "Cashier"}]
    saved_calls = []

    def mock_on_saved(target_user_id=None):
        saved_calls.append(target_user_id)

    dlg = UserFormDialog(root_tk, user=None, roles=roles, stores=[], on_saved=mock_on_saved)

    dlg.ent_username.insert(0, "newuser123")
    dlg.ent_password.insert(0, "Password123")
    dlg.ent_fullname.insert(0, "New User")

    with patch("desktop.views.rbac_dialog.api_client.create_user") as mock_create, \
         patch("desktop.views.rbac_dialog.run_in_background") as mock_run, \
         patch("tkinter.messagebox.showinfo"):

        mock_create.return_value = {"message": "User berhasil didaftarkan", "user_id": 99}

        # Simulate _do_save
        dlg._do_save()

        # Ensure run_in_background was invoked with the create task
        assert mock_run.called
        task_fn = mock_run.call_args[0][0]
        on_done = mock_run.call_args[1]["on_done"]

        res = task_fn()
        assert res["user_id"] == 99

        # Simulate on_done execution
        on_done(res)

        assert len(saved_calls) == 1
        assert saved_calls[0] == 99

    try:
        dlg.destroy()
    except Exception:
        pass
