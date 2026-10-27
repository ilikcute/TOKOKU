import pytest
from datetime import datetime
from fastapi.testclient import TestClient

from main import app
from app.database import get_db
from app.models import ShiftLog, ShiftStatusEnum, WarehouseStore, User, Role
from app.auth import get_password_hash

client = TestClient(app)

@pytest.fixture
def auth_headers():
    db = next(get_db())
    role = db.query(Role).filter(Role.name == "Admin").first()
    if not role:
        role = Role(name="Admin", description="Administrator")
        db.add(role)
        db.commit()
        db.refresh(role)

    user = db.query(User).filter(User.username == "test_resilience_cashier").first()
    if not user:
        user = User(
            username="test_resilience_cashier",
            password_hash=get_password_hash("password123"),
            full_name="Cashier Resilience Test",
            role_id=role.id,
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    store = db.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-RESIL", name="Toko Resilience Test", type="STORE", address="-", phone="-")
        db.add(store)
        db.commit()
        db.refresh(store)

    token_res = client.post("/api/auth/login", json={"username": "test_resilience_cashier", "password": "password123"})
    assert token_res.status_code == 200
    token = token_res.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    return {
        "headers": headers,
        "user_id": user.id,
        "store_id": store.id
    }

def test_active_shift_register_isolation_multi_workstation(auth_headers):
    """
    Test bahwa GET /api/shifts/active memisahkan shift secara ketat per register_no
    pada lingkungan multi-workstation (POS-01 vs POS-02), mencegah mesin kasir 2
    membaca atau membajak shift aktif mesin kasir 1.
    """
    headers = auth_headers["headers"]
    user_id = auth_headers["user_id"]
    store_id = auth_headers["store_id"]
    db = next(get_db())

    # Pastikan shift OPEN sebelumnya ditutup dulu
    db.query(ShiftLog).filter(
        ShiftLog.user_id == user_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).update({"status": ShiftStatusEnum.CLOSED})
    db.commit()

    # Buka shift di mesin 1 dengan register_no POS-01
    shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="POS-01",
        shift_number=1,
        initial_cash_float=100000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # 1. Query dari Mesin 1 (register_no=POS-01) -> Mendapatkan shift aktif POS-01
    res_exact = client.get("/api/shifts/active?register_no=POS-01", headers=headers)
    assert res_exact.status_code == 200
    data_exact = res_exact.json()
    assert data_exact["has_active_shift"] is True
    assert data_exact["shift"]["id"] == shift.id
    assert data_exact["shift"]["register_no"] == "POS-01"

    # 2. Query dari Mesin 2 (register_no=POS-02) -> Isolasi ketat: Mesin 2 TIDAK membaca shift Mesin 1
    res_diff = client.get("/api/shifts/active?register_no=POS-02", headers=headers)
    assert res_diff.status_code == 200
    data_diff = res_diff.json()
    assert data_diff["has_active_shift"] is False
    assert data_diff["shift"] is None

    res_diff_store = client.get(
        f"/api/shifts/active?register_no=POS-02&store_id={store_id}",
        headers=headers
    )
    assert res_diff_store.status_code == 200
    assert res_diff_store.json() == {"has_active_shift": False, "shift": None}

    # 3. Query tanpa parameter register_no (misal dashboard atau profil) -> Fallback user-level shift
    res_none = client.get("/api/shifts/active", headers=headers)
    assert res_none.status_code == 200
    data_none = res_none.json()
    assert data_none["has_active_shift"] is True
    assert data_none["shift"]["id"] == shift.id

    # Cleanup
    shift.status = ShiftStatusEnum.CLOSED
    db.commit()


def test_active_shift_store_id_user_fallback(auth_headers):
    """
    Test bahwa GET /api/shifts/active dengan parameter store_id tanpa register_no
    mengembalikan shift OPEN kasir pada toko target.
    """
    headers = auth_headers["headers"]
    user_id = auth_headers["user_id"]
    store_id = auth_headers["store_id"]
    db = next(get_db())

    # Tutup shift lama
    db.query(ShiftLog).filter(
        ShiftLog.user_id == user_id,
        ShiftLog.status == ShiftStatusEnum.OPEN
    ).update({"status": ShiftStatusEnum.CLOSED})
    db.commit()

    # Buka shift baru di store_id target dengan register_no POS-03
    shift = ShiftLog(
        user_id=user_id,
        store_id=store_id,
        register_no="POS-03",
        shift_number=2,
        initial_cash_float=150000.0,
        start_time=datetime.now(),
        status=ShiftStatusEnum.OPEN
    )
    db.add(shift)
    db.commit()
    db.refresh(shift)

    # Query tanpa register_no tapi menyertakan store_id yang benar
    res = client.get(f"/api/shifts/active?store_id={store_id}", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["has_active_shift"] is True
    assert data["shift"]["id"] == shift.id
    assert data["shift"]["register_no"] == "POS-03"

    # Cleanup
    shift.status = ShiftStatusEnum.CLOSED
    db.commit()


def test_client_config_station_id_register_no_synchronization(tmp_path, monkeypatch):
    """
    Test bahwa desktop.config menyinkronkan station_id dan register_no
    baik saat membaca disk maupun saat menyimpan konfigurasi (gemini.md Bab 5.3).
    """
    import json
    from desktop import config

    test_cfg_file = str(tmp_path / "test_station_config.json")
    monkeypatch.setattr(config, "CONFIG_FILE", test_cfg_file)

    # 1. Kasus disk hanya memiliki station_id
    with open(test_cfg_file, "w", encoding="utf-8") as f:
        json.dump({"station_id": "POS-KASIR-09"}, f)

    cfg = config.load_client_config()
    assert cfg["station_id"] == "POS-KASIR-09"
    assert cfg["register_no"] == "POS-KASIR-09"
    assert config.get_station_id(cfg) == "POS-KASIR-09"

    # 2. Kasus simpan perubahan via save_client_config
    cfg["station_id"] = "POS-KASIR-10"
    del cfg["register_no"]
    config.save_client_config(cfg)

    # Baca file mentah dari disk
    with open(test_cfg_file, "r", encoding="utf-8") as f:
        disk_data = json.load(f)
    assert disk_data["station_id"] == "POS-KASIR-10"
    assert disk_data["register_no"] == "POS-KASIR-10"


def test_main_window_refresh_active_shift_network_glitch_protection():
    """
    Test proteksi state active_shift saat gangguan jaringan atau error dictionary (gemini.md Bab 5.3):
    - Jika server timeout/glitch (res is None), active_shift dipertahankan.
    - Jika server mengembalikan dictionary error (res = {'detail': ...}), active_shift dipertahankan.
    - Hanya jika server eksplisit mengembalikan {'has_active_shift': False}, active_shift dikosongkan.
    """
    from unittest.mock import MagicMock
    from desktop.main_window import MainWindow

    app = MainWindow.__new__(MainWindow)
    app.views = {}
    app.active_view_key = "pos"
    app.lbl_shift_badge = MagicMock()
    app._update_statusbar_user = MagicMock()
    app.winfo_exists = MagicMock(return_value=True)

    mock_pos_view = MagicMock()
    app.views["pos"] = mock_pos_view

    # Inisialisasi awal: Kasir punya active shift
    initial_shift = {"id": 88, "shift_number": "1", "register_no": "POS-01", "is_cross_day": False}
    app.active_shift = dict(initial_shift)

    # Simulasikan closure internal _update_ui di refresh_active_shift
    # 1. Gangguan jaringan sementara (res = None) -> Jangan timpa active_shift
    from unittest.mock import patch
    with patch("desktop.main_window.run_in_background") as mock_bg:
        app.refresh_active_shift()
        assert mock_bg.called
        # Panggil callback on_done langsung dengan None (glitch)
        on_done = mock_bg.call_args[1]["on_done"]
        on_done(None)
        assert app.active_shift == initial_shift
        assert mock_pos_view.update_shift_header.called

    # 2. Respons error tak terduga (misal HTTP 500 dict {"detail": "Database connection lost"}) -> Jangan timpa!
    mock_pos_view.update_shift_header.reset_mock()
    with patch("desktop.main_window.run_in_background") as mock_bg:
        app.refresh_active_shift()
        on_done = mock_bg.call_args[1]["on_done"]
        on_done({"detail": "Database connection lost", "status": 500})
        assert app.active_shift == initial_shift
        assert mock_pos_view.update_shift_header.called

    # 3. Server eksplisit mengembalikan {"has_active_shift": False} -> Barulah active_shift menjadi None
    with patch("desktop.main_window.run_in_background") as mock_bg:
        app.refresh_active_shift()
        on_done = mock_bg.call_args[1]["on_done"]
        on_done({"has_active_shift": False, "shift": None})
        assert app.active_shift is None
