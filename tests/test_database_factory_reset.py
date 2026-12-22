import os
import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

from main import app
from app.database import get_db, Base
from app.models import (
    User, Role, WarehouseStore, Unit, Category, Product,
    Transaction, TransactionPayment, JournalEntry, JournalLine, ProductAvgCost
)
from sqlalchemy.pool import StaticPool
from app.auth import get_password_hash, create_access_token
from app.seed_data import seed_initial_data

TEST_DATABASE_URL = "sqlite:///:memory:"

test_engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_teardown_test_db():
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.create_all(bind=test_engine)
    db = TestingSessionLocal()
    seed_initial_data(db, include_sample_products=True)
    db.close()
    yield
    Base.metadata.drop_all(bind=test_engine)
    app.dependency_overrides.pop(get_db, None)
    test_engine.dispose()

@pytest.fixture
def db_session():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_factory_reset_non_admin_forbidden(db_session: Session):
    """
    ⚡ Verifikasi Keamanan: Endpoint /api/settings/factory-reset
    wajib menolak (403 Forbidden) jika dipanggil oleh user non-admin (kasir / spv / staff).
    """
    # Pastikan user kasir ada
    cashier_user = db_session.query(User).join(Role).filter(Role.name == "Cashier").first()
    assert cashier_user is not None

    token = create_access_token(data={"sub": cashier_user.username})
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post(
        "/api/settings/factory-reset",
        json={"admin_password": "anypassword", "include_sample_products": True, "reset_store_profile": True},
        headers=headers
    )
    assert res.status_code == 403
    assert "Akses ditolak" in res.text or "Admin" in res.text


def test_factory_reset_wrong_admin_password_rejected(db_session: Session):
    """
    ⚡ Verifikasi Keamanan: Endpoint /api/settings/factory-reset
    wajib menolak jika password konfirmasi administrator salah.
    """
    admin_user = db_session.query(User).join(Role).filter(Role.name == "Admin").first()
    assert admin_user is not None

    token = create_access_token(data={"sub": admin_user.username})
    headers = {"Authorization": f"Bearer {token}"}

    res = client.post(
        "/api/settings/factory-reset",
        json={"admin_password": "wrong_invalid_password_123", "include_sample_products": True, "reset_store_profile": True},
        headers=headers
    )
    assert res.status_code == 400
    assert "Password konfirmasi Administrator salah" in res.text


def test_factory_reset_success_and_default_restore(db_session: Session):
    """
    ⚡ Verifikasi Sukses Factory Reset:
    1. Melakukan reset database dengan akun admin aktif
    2. Memverifikasi seluruh User default (admin, kasir1, spv1, gudang1) direstore
    3. Memverifikasi login berhasil dengan password default
    4. Memverifikasi Profil Toko, Satuan, Kategori terestore
    """
    admin_user = db_session.query(User).join(Role).filter(Role.name == "Admin").first()
    assert admin_user is not None

    # Update password admin sementara ke admin123 agar konsisten
    admin_user.password_hash = get_password_hash("admin123")
    db_session.commit()

    token = create_access_token(data={"sub": admin_user.username})
    headers = {"Authorization": f"Bearer {token}"}
    db_session.close()

    with patch("tools.backup_db.run_sqlite_backup", return_value={"backup_file": "safety_net.db"}), \
         patch("tools.backup_db.run_mysql_backup", return_value={"backup_file": "safety_net.sql"}):
        res = client.post(
            "/api/settings/factory-reset",
            json={"admin_password": "admin123", "include_sample_products": True, "reset_store_profile": True},
            headers=headers
        )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "success"

    # Verifikasi User Default direstore
    db_new = TestingSessionLocal()
    restored_admin = db_new.query(User).filter(User.username == "admin").first()
    restored_kasir = db_new.query(User).filter(User.username == "kasir1").first()
    restored_spv = db_new.query(User).filter(User.username == "spv1").first()
    restored_gudang = db_new.query(User).filter(User.username == "gudang1").first()


    assert restored_admin is not None
    assert restored_kasir is not None
    assert restored_spv is not None
    assert restored_gudang is not None

    # Verifikasi Login dengan kredensial default admin123 & kasir123
    res_login_admin = client.post("/api/auth/token", data={"username": "admin", "password": "admin123"})
    assert res_login_admin.status_code == 200
    assert "access_token" in res_login_admin.json()

    res_login_kasir = client.post("/api/auth/token", data={"username": "kasir1", "password": "kasir123"})
    assert res_login_kasir.status_code == 200

    # Verifikasi Master Data terestore
    stores = db_new.query(WarehouseStore).all()
    assert len(stores) >= 1
    assert any("EMS SOFT" in s.name for s in stores)

    units = db_new.query(Unit).all()
    assert len(units) >= 10

    categories = db_new.query(Category).all()
    assert len(categories) >= 4

    products = db_new.query(Product).all()
    assert len(products) >= 9

    assert db_new.query(Transaction).count() == 0
    assert db_new.query(TransactionPayment).count() == 0
    assert db_new.query(JournalEntry).count() == 0
    assert db_new.query(JournalLine).count() == 0
    assert db_new.query(ProductAvgCost).count() == 0
    db_new.close()

    # Verifikasi Celah 3 diperbaiki: Respons tidak membocorkan default_password dalam bentuk plaintext
    for acc in data.get("default_accounts", []):
        assert "default_password" not in acc, f"Akun {acc['username']} masih memuat plaintext default_password!"


def test_factory_reset_aborts_if_safety_net_backup_fails(db_session: Session):
    """
    ⚡ Verifikasi Celah 2 diperbaiki: Jika safety net backup otomatis melempar error,
    proses Factory Reset WAJIB fail-fast (500) dan TIDAK BOLEH melanjutkan penghapusan data!
    """
    from unittest.mock import patch
    admin_user = db_session.query(User).join(Role).filter(Role.name == "Admin").first()
    assert admin_user is not None
    admin_user.password_hash = get_password_hash("admin123")
    db_session.commit()

    token = create_access_token(data={"sub": admin_user.username})
    headers = {"Authorization": f"Bearer {token}"}
    db_session.close()

    with patch("tools.backup_db.run_sqlite_backup", side_effect=IOError("Simulasi disk penuh saat backup darurat")):
        res = client.post(
            "/api/settings/factory-reset",
            json={"admin_password": "admin123", "include_sample_products": True, "reset_store_profile": True},
            headers=headers
        )
        assert res.status_code == 500
        assert "Safety Net Backup" in res.text or "dibatalkan" in res.text

    # Pastikan data tetap utuh dan TIDAK terhapus
    db_check = TestingSessionLocal()
    assert db_check.query(Product).count() > 0, "Data terhapus padahal backup pengaman gagal!"
    db_check.close()



def test_database_reset_dialog_gui():
    """
    ⚡ Verifikasi GUI: Pastikan DatabaseResetDialog terinstansiasi
    dengan elemen peringatan, info seeder role/user, dan tombol konfirmasi.
    """
    import tkinter as tk
    from unittest.mock import MagicMock
    from desktop.views.database_reset_dialog import DatabaseResetDialog

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter graphical display not available in current test environment")

    try:
        mock_app = MagicMock()
        mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin"}

        dlg = DatabaseResetDialog(root, main_app=mock_app)
        assert dlg is not None
        assert dlg.ent_confirm_word is not None
        assert dlg.ent_admin_pwd is not None
        assert not hasattr(dlg, "var_sample_products")
        assert dlg.btn_submit is not None
        dlg.destroy()
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_factory_reset_client_timeout_extended():
    import inspect
    from desktop.api_client import APIClient

    sig = inspect.signature(APIClient.factory_reset_database)
    assert sig.parameters["timeout"].default >= 900


def test_error_log_created_eagerly_and_timeout_logs_error(tmp_path):
    import importlib
    import logging
    import requests
    from unittest.mock import MagicMock
    import app.logger as app_logger
    from desktop.api_client import APIClient, APIError

    # Verify error_handler uses delay=False in app/logger.py
    import inspect
    src = inspect.getsource(app_logger.setup_logging)
    assert "delay=False" in src

    # Verify API timeout logs at ERROR level so it reaches error.log
    cli = APIClient("http://localhost:8000")
    fake_sess = MagicMock()
    fake_sess.post.side_effect = requests.exceptions.Timeout("boom")
    with patch.object(cli, "_get_session", return_value=fake_sess), \
         patch("desktop.api_client.logger.error") as mock_err:
        with pytest.raises(APIError):
            cli.request("POST", "/api/settings/factory-reset", data={}, timeout=1)
        assert mock_err.called
        assert "[API Timeout]" in str(mock_err.call_args[0][0])


def test_sync_worker_skips_when_maintenance_busy():
    import desktop.sync_worker as sw

    with patch.object(sw.api_client, "is_offline_mode", False), \
         patch.object(sw.api_client, "token", "dummy-tok"), \
         patch.object(sw.api_client, "is_maintenance_busy", True), \
         patch.object(sw.api_client, "request") as mock_req:
        res = sw.run_sync_cycle()
        assert res["busy"] is True
        assert res["ok"] is False
        assert not mock_req.called


def test_pull_delta_defers_during_restore_or_reset():
    from app.routers.sync_router import api_pull_catalog_delta

    with patch("app.database.is_restore_in_progress", return_value=True):
        res = api_pull_catalog_delta(since_time=None, cursor=None, current_user=None)
        assert res["success"] is False
        assert "pemeliharaan" in res["message"].lower()
