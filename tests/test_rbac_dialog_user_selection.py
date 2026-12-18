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


def test_user_form_dialog_photo_sync_and_rbac_photo_column(root_tk, tmp_path):
    """Memastikan UserFormDialog mendukung pilih/hapus foto (6x8), mengirim ke backend, & RBACDialog menampilkan kolom Foto."""
    if not root_tk:
        pytest.skip("No graphical display available")

    from PIL import Image
    from desktop.views.employee_id_card_view import _prepare_photo_6x8_data_uri

    roles = [{"id": 1, "name": "Admin"}, {"id": 2, "name": "Cashier"}]
    src_img_path = tmp_path / "rbac_avatar.png"
    Image.new("RGB", (320, 240), (15, 118, 110)).save(src_img_path, format="PNG")
    existing_uri = _prepare_photo_6x8_data_uri(src_img_path)

    # 1. Create mode + pilih foto -> payload create_user memuat key 'photo' Data URI 6:8
    dlg_create = UserFormDialog(root_tk, user=None, roles=roles, stores=[])
    dlg_create.ent_username.insert(0, "foto_user")
    dlg_create.ent_password.insert(0, "Password123")
    dlg_create.ent_fullname.insert(0, "Karyawan Foto")

    with patch("tkinter.filedialog.askopenfilename", return_value=str(src_img_path)):
        dlg_create._choose_photo()

    assert dlg_create.photo_data_uri is not None
    assert dlg_create.photo_data_uri.startswith("data:image/jpeg;base64,")
    assert dlg_create._photo_img_tk is not None

    with patch("desktop.views.rbac_dialog.api_client.create_user") as mock_create, \
         patch("desktop.views.rbac_dialog.run_in_background") as mock_run, \
         patch("tkinter.messagebox.showinfo"):
        mock_create.return_value = {"message": "OK", "user_id": 105}
        dlg_create._do_save()
        mock_run.call_args[0][0]()
        sent_payload = mock_create.call_args[0][0]
        assert sent_payload["photo"] == dlg_create.photo_data_uri
    dlg_create.destroy()

    # 2. Edit mode memuat foto eksisting, lalu hapus foto -> mengirim photo=None pada update_user
    existing_user = {
        "id": 105, "username": "foto_user", "full_name": "Karyawan Foto",
        "role_name": "Cashier", "store_name": "Semua Cabang",
        "email": None, "photo": existing_uri, "is_active": True,
    }
    dlg_edit = UserFormDialog(root_tk, user=existing_user, roles=roles, stores=[])
    assert dlg_edit.photo_data_uri == existing_uri
    assert dlg_edit._photo_img_tk is not None

    dlg_edit._remove_photo()
    assert dlg_edit.photo_data_uri is None

    with patch("desktop.views.rbac_dialog.api_client.update_user") as mock_upd, \
         patch("desktop.views.rbac_dialog.run_in_background") as mock_run, \
         patch("tkinter.messagebox.showinfo"):
        mock_upd.return_value = {"message": "OK", "user_id": 105}
        dlg_edit._do_save()
        mock_run.call_args[0][0]()
        uid, upd_payload = mock_upd.call_args[0]
        assert uid == 105
        assert "photo" in upd_payload and upd_payload["photo"] is None
    dlg_edit.destroy()

    # 3. Tabel RBACDialog menampilkan indikator Foto ('Ada' vs '-')
    with patch("desktop.views.rbac_dialog.api_client") as mock_api:
        mock_api.get_available_permissions.return_value = []
        mock_api.get_roles.return_value = roles
        mock_api.get_stores.return_value = []
        mock_api.get_users.return_value = []
        rbac = RBACDialog(root_tk)
        rbac.users = [
            existing_user,
            {"id": 106, "username": "tanpa_foto", "full_name": "No Photo", "role_name": "Cashier", "store_name": "Pusat", "photo": None, "is_active": True},
        ]
        rbac._render_users_table()
        assert rbac.tree_users.set("105", "photo") == "Ada"
        assert rbac.tree_users.set("106", "photo") == "-"
        rbac.destroy()


def test_rbac_api_create_and_update_user_photo_syncs_to_hr_lookup():
    """Memastikan POST/PUT /api/auth/users menyimpan & menghapus photo serta sinkron ke /api/auth/users dan /api/attendance/staff-options."""
    from datetime import datetime
    from PIL import Image
    from fastapi.testclient import TestClient
    from main import app
    from app.database import SessionLocal
    from app.models import User, Role, WarehouseStore
    from app.auth import create_access_token
    from desktop.views.employee_id_card_view import _prepare_photo_6x8_data_uri

    client = TestClient(app)
    db = SessionLocal()
    ts = int(datetime.now().timestamp() * 1000)
    created_uid = None
    admin_u = None
    r_adm = None
    try:
        store = db.query(WarehouseStore).first()
        r_adm = Role(name=f"Adm_RBAC_Photo_{ts}", permissions='["settings_rbac", "attendance_manage"]')
        db.add(r_adm)
        db.commit()
        db.refresh(r_adm)

        admin_u = User(username=f"adm_rbac_{ts}", password_hash="h", full_name="Admin RBAC Photo", role_id=r_adm.id, warehouse_store_id=store.id, is_active=True)
        db.add(admin_u)
        db.commit()
        db.refresh(admin_u)

        hdr = {"Authorization": f"Bearer {create_access_token(data={'sub': admin_u.username, 'id': admin_u.id})}"}
        photo_uri = _prepare_photo_6x8_data_uri(Image.new("RGB", (240, 240), (15, 118, 110)))

        # 1. Buat user lewat endpoint RBAC dengan foto 6x8
        r_post = client.post("/api/auth/users", json={
            "username": f"new_rbac_p_{ts}",
            "password": "Password123",
            "full_name": "Pengguna Baru Foto",
            "role_id": r_adm.id,
            "warehouse_store_id": store.id,
            "photo": photo_uri,
        }, headers=hdr)
        assert r_post.status_code == 200, r_post.text
        created_uid = r_post.json()["user_id"]

        # 2. Muncul di /api/auth/users & /api/attendance/staff-options (ID Card)
        users_res = client.get("/api/auth/users?include_photo=true", headers=hdr).json()
        assert next(u for u in users_res if u["id"] == created_uid)["photo"] == photo_uri

        hr_users = client.get("/api/attendance/staff-options?include_photo=true", headers=hdr).json()["users"]
        assert next(u for u in hr_users if u["id"] == created_uid)["photo"] == photo_uri

        # 3. Edit user RBAC menghapus foto (photo=None)
        r_put = client.put(f"/api/auth/users/{created_uid}", json={"photo": None}, headers=hdr)
        assert r_put.status_code == 200, r_put.text
        hr_users2 = client.get("/api/attendance/staff-options?include_photo=true", headers=hdr).json()["users"]
        assert next(u for u in hr_users2 if u["id"] == created_uid)["photo"] is None
    finally:
        db.commit()
        db.expire_all()
        del_uids = [uid for uid in (created_uid, admin_u.id if admin_u else None) if uid]
        if del_uids:
            db.query(User).filter(User.id.in_(del_uids)).delete(synchronize_session=False)
            db.commit()
        if r_adm:
            db.query(Role).filter(Role.id == r_adm.id).delete(synchronize_session=False)
            db.commit()
        db.close()



    try:
        dlg.destroy()
    except Exception:
        pass
