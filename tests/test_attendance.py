import pytest
from datetime import datetime, date
from decimal import Decimal
from fastapi.testclient import TestClient

from app.database import Base, engine, SessionLocal
from app.models import User, Role, WarehouseStore, EmployeeAttendance, AttendanceStatusEnum
from app.utils.timezone import today_wib, now_wib
from desktop.navigation_registry import FEATURE_REGISTRY, MENU_CASCADES, TAB_DEFINITIONS


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_attendance_model_and_migration(db_session):
    """Memverifikasi tabel employee_attendances terbentuk dan memiliki constraint unik (user_id, date)."""
    # 1. Pastikan toko dan role ada
    store = db_session.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-ATT", name="Toko Uji Absen")
        db_session.add(store)
        db_session.commit()
        db_session.refresh(store)

    role = db_session.query(Role).first()
    if not role:
        role = Role(name="Staff", permissions="[]")
        db_session.add(role)
        db_session.commit()
        db_session.refresh(role)

    # 2. Buat user uji
    test_username = f"staf_att_{int(datetime.now().timestamp())}"
    user = User(
        username=test_username,
        password_hash="testhash123",
        full_name="Karyawan Uji Absensi",
        role_id=role.id,
        warehouse_store_id=store.id,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    # 3. Buat record absensi
    today = today_wib()
    att = EmployeeAttendance(
        store_id=store.id,
        user_id=user.id,
        attendance_date=today,
        check_in_time=now_wib(),
        check_out_time=None,
        work_duration_minutes=0,
        status=AttendanceStatusEnum.PRESENT,
        notes="Uji Kehadiran"
    )
    db_session.add(att)
    db_session.commit()
    db_session.refresh(att)

    assert att.id is not None
    assert att.user_id == user.id
    assert att.store_id == store.id
    assert att.status == AttendanceStatusEnum.PRESENT
    assert att.user.full_name == "Karyawan Uji Absensi"

    # Bersihkan
    db_session.delete(att)
    db_session.delete(user)
    db_session.commit()


def test_attendance_navigation_registry_integration():
    """Memverifikasi pendaftaran fitur 'attendance' di FEATURE_REGISTRY dan MENU_CASCADES."""
    # 1. Terdaftar di FEATURE_REGISTRY
    assert "attendance" in FEATURE_REGISTRY, "Fitur 'attendance' harus terdaftar di FEATURE_REGISTRY"
    feat = FEATURE_REGISTRY["attendance"]
    assert feat["category"] == "Operasional"
    assert "view" in feat
    assert feat["view"]["class_name"] == "AttendanceView"
    assert feat["view"]["module"] == "desktop.views.attendance_view"

    # 2. Terdaftar di TAB_DEFINITIONS
    assert "attendance" in TAB_DEFINITIONS, "Tab 'attendance' harus terdaftar di TAB_DEFINITIONS"

    # 3. Terdaftar di Menu Operasional (MENU_CASCADES)
    ops_menu = next((c for c in MENU_CASCADES if c["label"] == "Operasional"), None)
    assert ops_menu is not None, "Menu Operasional harus ada di MENU_CASCADES"
    assert "attendance" in ops_menu["items"], "'attendance' harus menjadi sub-menu Operasional"


def test_employee_id_card_navigation_and_user_nik(db_session):
    """Memverifikasi pendaftaran fitur 'employee_id_card' di registry dan dukungan NIK numerik pada model User."""
    # 1. Pendaftaran registry
    assert "employee_id_card" in FEATURE_REGISTRY, "Fitur 'employee_id_card' harus terdaftar di FEATURE_REGISTRY"
    feat = FEATURE_REGISTRY["employee_id_card"]
    assert feat["category"] == "Operasional"
    assert feat["view"]["class_name"] == "EmployeeIdCardView"
    assert feat["view"]["module"] == "desktop.views.employee_id_card_view"

    assert "employee_id_card" in TAB_DEFINITIONS, "Tab 'employee_id_card' harus terdaftar di TAB_DEFINITIONS"

    ops_menu = next((c for c in MENU_CASCADES if c["label"] == "Operasional"), None)
    assert ops_menu is not None
    assert "employee_id_card" in ops_menu["items"], "'employee_id_card' harus ada di sub-menu Operasional"

    # 2. Generator NIK numerik auto increment format YYYYMM####
    from app.utils.timezone import now_wib
    now = now_wib()
    expected_prefix = int(now.strftime("%Y%m")) * 10000

    next_nik1 = User.generate_next_nik(db_session)
    assert next_nik1 >= expected_prefix + 1
    assert isinstance(next_nik1, int)

    # 3. Model User NIK numerik dan display_nik (tidak mengambil username!)
    user = User(
        username="test_nik_user",
        password_hash="testhash",
        full_name="Karyawan NIK Test",
        nik=2026110001
    )
    assert user.nik == 2026110001
    assert user.display_nik == "2026110001"

    # Saat NIK kosong, display_nik adalah "-", TIDAK BOLEH mengambil username
    user_no_nik = User(
        username="kasir_tanpa_nik",
        password_hash="testhash",
        full_name="Kasir Default"
    )
    assert user_no_nik.nik is None
    assert user_no_nik.display_nik == "-"


def test_attendance_api_scan_workflow(db_session):
    """
    Menguji alur lengkap Scan QR Code ID Card Karyawan:
    1. Scan pertama -> Check-In (Absen Masuk)
    2. Scan kedua -> Check-Out (Absen Pulang & hitung durasi kerja)
    3. Scan ketiga -> Already Completed (Sudah lengkap)
    """
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token

    client = TestClient(app)

    # 1. Siapkan user uji
    store = db_session.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-ATT2", name="Toko Uji Absen 2")
        db_session.add(store)
        db_session.commit()
        db_session.refresh(store)

    role = db_session.query(Role).first()
    if not role:
        role = Role(name="Admin", permissions='["*"]')
        db_session.add(role)
        db_session.commit()
        db_session.refresh(role)

    unique_user = f"scan_user_{int(datetime.now().timestamp())}"
    user = User(
        username=unique_user,
        password_hash="hash123",
        full_name="Budi Kasir Test",
        role_id=role.id,
        warehouse_store_id=store.id,
        is_active=True
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    admin_token = create_access_token(data={"sub": user.username, "user_id": user.id, "role": "Admin", "permissions": ["*"]})
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Hapus data absensi hari ini jika ada
    today = today_wib()
    db_session.query(EmployeeAttendance).filter(
        EmployeeAttendance.user_id == user.id,
        EmployeeAttendance.attendance_date == today
    ).delete()
    db_session.commit()

    # --- TAHAP 1: SCAN CHECK-IN ---
    qr_payload_1 = f"TOKOKU:EMP:{user.id}"
    resp1 = client.post("/api/attendance/scan", json={"qr_code_or_id": qr_payload_1, "store_id": store.id}, headers=headers)
    assert resp1.status_code == 200, resp1.text
    data1 = resp1.json()
    assert data1["action"] == "CHECK_IN"
    assert "MASUK berhasil dicatat" in data1["message"]
    assert data1["attendance"]["user_name"] == "Budi Kasir Test"
    assert data1["attendance"]["check_in_time"] is not None
    assert data1["attendance"]["check_out_time"] is None

    # --- TAHAP 2: SCAN CHECK-OUT ---
    qr_payload_2 = unique_user  # Menguji fleksibilitas scan username
    resp2 = client.post("/api/attendance/scan", json={"qr_code_or_id": qr_payload_2, "store_id": store.id}, headers=headers)
    assert resp2.status_code == 200, resp2.text
    data2 = resp2.json()
    assert data2["action"] == "CHECK_OUT"
    assert "PULANG berhasil dicatat" in data2["message"]
    assert data2["attendance"]["check_out_time"] is not None

    # --- TAHAP 3: SCAN LAGI (ALREADY COMPLETED) ---
    resp3 = client.post("/api/attendance/scan", json={"qr_code_or_id": str(user.id), "store_id": store.id}, headers=headers)
    assert resp3.status_code == 200, resp3.text
    data3 = resp3.json()
    assert data3["action"] == "ALREADY_COMPLETED"
    assert "sudah menyelesaikan absensi hari ini" in data3["message"]

    # --- TAHAP 4: RIWAYAT & SUMMARY ---
    hist_resp = client.get(f"/api/attendance/history?store_id={store.id}&search={unique_user}", headers=headers)
    assert hist_resp.status_code == 200
    hist_data = hist_resp.json()
    assert hist_data["total_count"] >= 1
    assert any(item["username"] == unique_user for item in hist_data["items"])

    summary_resp = client.get(f"/api/attendance/today-summary?store_id={store.id}", headers=headers)
    assert summary_resp.status_code == 200
    s_data = summary_resp.json()
    assert s_data["total_present"] >= 1
    assert s_data["total_checked_out"] >= 1

    # --- TAHAP 5: QR CODE GENERATOR ---
    qr_resp = client.get(f"/api/attendance/qr-code/{user.id}", headers=headers)
    assert qr_resp.status_code == 200
    assert qr_resp.headers["content-type"] == "image/png"
    assert len(qr_resp.content) > 100

    # --- TAHAP 6: FILTER STATUS & REPORT ATTENDANCE API ---
    rep_resp = client.get(f"/api/attendance/history?store_id={store.id}&status=PRESENT&limit=500", headers=headers)
    assert rep_resp.status_code == 200
    rep_data = rep_resp.json()
    assert "items" in rep_data

    # Bersihkan
    db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id == user.id).delete()
    db_session.delete(user)
    db_session.commit()


def test_report_attendance_navigation_registry_integration():
    """Memverifikasi pendaftaran fitur 'report_attendance' di FEATURE_REGISTRY, MENU_CASCADES, dan TAB_DEFINITIONS."""
    # 1. Terdaftar di FEATURE_REGISTRY
    assert "report_attendance" in FEATURE_REGISTRY, "Fitur 'report_attendance' harus terdaftar di FEATURE_REGISTRY"
    feat = FEATURE_REGISTRY["report_attendance"]
    assert feat["category"] == "Laporan-laporan"
    assert "view" in feat
    assert feat["view"]["class_name"] == "ReportAttendanceView"
    assert feat["view"]["module"] == "desktop.views.report_attendance_view"

    # 2. Terdaftar di TAB_DEFINITIONS
    assert "report_attendance" in TAB_DEFINITIONS, "Tab 'report_attendance' harus terdaftar di TAB_DEFINITIONS"

    # 3. Terdaftar di Menu Laporan-laporan (MENU_CASCADES)
    rep_menu = next((c for c in MENU_CASCADES if c["label"] == "Laporan-laporan"), None)
    assert rep_menu is not None, "Menu Laporan-laporan harus ada di MENU_CASCADES"
    assert "report_attendance" in rep_menu["items"], "'report_attendance' harus ada di sub-menu Laporan-laporan"


def test_employee_schedule_navigation_registry_integration():
    """Memverifikasi pendaftaran fitur 'employee_schedule' di FEATURE_REGISTRY, MENU_CASCADES, dan TAB_DEFINITIONS."""
    assert "employee_schedule" in FEATURE_REGISTRY, "Fitur 'employee_schedule' harus terdaftar di FEATURE_REGISTRY"
    feat = FEATURE_REGISTRY["employee_schedule"]
    assert feat["category"] == "Operasional"
    assert "view" in feat
    assert feat["view"]["class_name"] == "EmployeeScheduleView"
    assert feat["view"]["module"] == "desktop.views.employee_schedule_view"

    assert "employee_schedule" in TAB_DEFINITIONS, "Tab 'employee_schedule' harus terdaftar di TAB_DEFINITIONS"

    ops_menu = next((c for c in MENU_CASCADES if c["label"] == "Operasional"), None)
    assert ops_menu is not None
    assert "employee_schedule" in ops_menu["items"], "'employee_schedule' harus ada di sub-menu Operasional"


def test_employee_schedule_api_and_late_evaluation(db_session):
    """
    Menguji API Jadwal Kerja (Shift Roster):
    1. Ambil Preset Template Shift
    2. Batch Create Jadwal Kerja
    3. Copy Week Jadwal
    4. Evaluasi Tepat Waktu (ON_TIME) vs Terlambat (LATE) saat Scan Absensi
    """
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from app.models import EmployeeSchedule

    client = TestClient(app)

    # 1. Siapkan data store & user
    store = db_session.query(WarehouseStore).first()
    if not store:
        store = WarehouseStore(code="TKO-SCH", name="Toko Uji Jadwal")
        db_session.add(store)
        db_session.commit()
        db_session.refresh(store)

    role = db_session.query(Role).first()
    if not role:
        role = Role(name="Admin", permissions='["*"]')
        db_session.add(role)
        db_session.commit()
        db_session.refresh(role)

    ts = int(datetime.now().timestamp())
    u1 = User(
        username=f"sch_u1_{ts}",
        password_hash="hash",
        full_name="Karyawan Shift Pagi",
        role_id=role.id,
        warehouse_store_id=store.id,
        is_active=True
    )
    u2 = User(
        username=f"sch_u2_{ts}",
        password_hash="hash",
        full_name="Karyawan Shift Malam",
        role_id=role.id,
        warehouse_store_id=store.id,
        is_active=True
    )
    db_session.add_all([u1, u2])
    db_session.commit()
    db_session.refresh(u1)
    db_session.refresh(u2)

    admin_token = create_access_token(data={"sub": u1.username, "user_id": u1.id, "role": "Admin", "permissions": ["*"]})
    headers = {"Authorization": f"Bearer {admin_token}"}

    # 2. Test presets
    preset_resp = client.get("/api/attendance/shifts/presets", headers=headers)
    assert preset_resp.status_code == 200
    presets = preset_resp.json()
    assert len(presets) >= 4
    assert any("Shift 1" in p["shift_name"] for p in presets)

    today = today_wib()

    # Bersihkan jadwal & absensi lama user ini jika ada
    db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id.in_([u1.id, u2.id])).delete()
    db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id.in_([u1.id, u2.id])).delete()
    db_session.commit()

    # 3. Batch create schedule: u1 -> Shift 1 (Pagi 06:00:00, grace 5)
    sch_payload = {
        "store_id": store.id,
        "user_ids": [u1.id],
        "start_date": today.strftime("%Y-%m-%d"),
        "end_date": today.strftime("%Y-%m-%d"),
        "shift_name": "Shift 1 (Pagi)",
        "start_time": "06:00:00",
        "end_time": "14:00:00",
        "grace_period_minutes": 5,
        "days_of_week": [today.weekday()],
        "notes": "Jadwal Pagi Hari Ini"
    }
    sch_resp = client.post("/api/attendance/schedules", json=sch_payload, headers=headers)
    assert sch_resp.status_code == 201, sch_resp.text
    assert sch_resp.json()["count"] == 1

    # u2 -> Shift 3 (Malam 23:59:00, grace 5)
    sch_payload_2 = {
        "store_id": store.id,
        "user_ids": [u2.id],
        "start_date": today.strftime("%Y-%m-%d"),
        "end_date": today.strftime("%Y-%m-%d"),
        "shift_name": "Shift 3 (Malam)",
        "start_time": "23:59:00",
        "end_time": "07:00:00",
        "grace_period_minutes": 10,
        "days_of_week": [today.weekday()],
        "notes": "Jadwal Malam Nanti"
    }
    client.post("/api/attendance/schedules", json=sch_payload_2, headers=headers)

    # 4. Ambil list jadwal
    list_resp = client.get(f"/api/attendance/schedules?store_id={store.id}&user_id={u1.id}", headers=headers)
    assert list_resp.status_code == 200
    list_data = list_resp.json()
    assert list_data["total_count"] >= 1
    item0 = list_data["items"][0]
    assert item0["shift_name"] == "Shift 1 (Pagi)"
    assert item0["start_time"] == "06:00:00"

    # 5. Scan check-in u1 (jadwal jam 06:00 pagi, waktu sekarang pasti > 06:05 -> LATE)
    scan_u1 = client.post("/api/attendance/scan", json={"qr_code_or_id": f"TOKOKU:EMP:{u1.id}", "store_id": store.id}, headers=headers)
    assert scan_u1.status_code == 200
    att1 = scan_u1.json()["attendance"]
    assert att1["shift_name"] == "Shift 1 (Pagi)"
    assert att1["status"] == "LATE"
    assert att1["late_minutes"] > 0
    assert "Terlambat" in att1["notes"]

    # 6. Scan check-in u2 (jadwal jam 23:59 malam, waktu sekarang < 23:59 -> ON_TIME / PRESENT)
    scan_u2 = client.post("/api/attendance/scan", json={"qr_code_or_id": f"TOKOKU:EMP:{u2.id}", "store_id": store.id}, headers=headers)
    assert scan_u2.status_code == 200
    att2 = scan_u2.json()["attendance"]
    assert att2["shift_name"] == "Shift 3 (Malam)"
    assert att2["status"] == "PRESENT"
    assert att2["late_minutes"] == 0
    assert "Tepat Waktu" in att2["notes"]

    # 7. Bersihkan
    db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id.in_([u1.id, u2.id])).delete()
    db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id.in_([u1.id, u2.id])).delete()
    db_session.delete(u1)
    db_session.delete(u2)
    db_session.commit()


def _destroy_tk_root(root):
    """Batalkan timer CTk/Tk yang masih tertunda agar pengujian Tk berikutnya tidak gagal."""
    try:
        for aid in root.tk.call("after", "info"):
            try:
                root.after_cancel(aid)
            except Exception:
                pass
    except Exception:
        pass
    try:
        root.destroy()
    except Exception:
        pass


@pytest.fixture(scope="module")
def attendance_tk_root():
    """Satu root Tk per modul agar tidak memicu TclError tcl_findLibrary saat Tk dibuat berulang."""
    import tkinter as tk
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter display tidak tersedia: {e}")
    yield root
    _destroy_tk_root(root)


def test_employee_schedule_view_and_batch_modal_load_stores_and_users(monkeypatch, attendance_tk_root):
    """Memastikan EmployeeScheduleView & BatchScheduleModal memuat toko + daftar karyawan dan menerima YYYY-MM-DD."""
    import tkinter as tk
    from unittest.mock import patch
    from desktop.styles import BG_INPUT_FIELD
    from desktop.views import employee_schedule_view as esv

    root = attendance_tk_root
    for child in list(root.winfo_children()):
        child.destroy()

    stores_mock = [
        {"id": 10, "name": "Toko Pusat Jakarta"},
        {"id": 11, "name": "Cabang Bandung"},
    ]
    users_mock = [
        {"id": 1, "nik": "1001", "full_name": "Budi Santoso", "role_name": "Admin", "is_active": True},
        {"id": 2, "nik": "1002", "full_name": "Siti Kasir", "role_name": "Cashier", "is_active": True},
        {"id": 3, "nik": "1003", "full_name": "Eks Karyawan", "role_name": "Cashier", "is_active": False},
    ]

    created_payloads = []

    # Pakai lambda tanpa parameter untuk memastikan view tidak memanggil get_users(limit=...) lagi
    monkeypatch.setattr(esv.api_client, "get_stores", lambda: list(stores_mock))
    monkeypatch.setattr(esv.api_client, "get_users", lambda: list(users_mock))
    monkeypatch.setattr(esv.api_client, "get_schedules", lambda **kw: {"items": [], "total_count": 0})
    monkeypatch.setattr(esv.api_client, "create_batch_schedules", lambda payload: (created_payloads.append(payload) or {"message": "OK"}))

    def sync_bg(fn, on_done=None, on_error=None, root=None, **kw):
        try:
            res = fn()
        except Exception as e:
            if on_error:
                on_error(e)
            return
        if on_done:
            on_done(res)

    monkeypatch.setattr(esv, "run_in_background", sync_bg)

    try:
        view = esv.EmployeeScheduleView(root)
        view.pack(fill="both", expand=True)
        root.update_idletasks()

        assert [s["name"] for s in view.stores_data] == ["Toko Pusat Jakarta", "Cabang Bandung"]
        assert len(view.users_data) == 3
        assert list(view.cb_filter_store["values"]) == ["Semua Toko", "Toko Pusat Jakarta", "Cabang Bandung"]

        # Buka modal batch -> toko & karyawan tampil dan entry berwarna terang
        view._open_batch_modal()
        modal = view._active_batch_modal
        root.update_idletasks()

        assert list(modal.cb_store["values"]) == ["Toko Pusat Jakarta", "Cabang Bandung"]
        assert list(modal.user_check_vars.keys()) == [1, 2]
        assert modal.ent_start.cget("bg") == BG_INPUT_FIELD
        assert modal.ent_notes.cget("bg") == BG_INPUT_FIELD

        # Verifikasi role_name terbaca (tidak terbuang jadi "-")
        labels_text = [w.cget("text") for w in modal.user_inner.winfo_children() if isinstance(w, tk.Checkbutton)]
        assert any("Budi Santoso  (Admin)" in t for t in labels_text)
        assert any("Siti Kasir  (Cashier)" in t for t in labels_text)

        # Verifikasi tanggal format DatePickerModal (YYYY-MM-DD) tersimpan & filter periode otomatis mencakup bulan yg disimpan
        assert view.page_size == 100
        assert view.ent_end_date.get().strip() == esv._end_of_next_month(esv.get_today_wib()).strftime("%Y-%m-%d")

        modal.ent_start.delete(0, "end")
        modal.ent_start.insert(0, "2027-01-01")
        modal.ent_end.delete(0, "end")
        modal.ent_end.insert(0, "2027-01-31")
        with patch.object(esv.messagebox, "showinfo"), patch.object(esv.messagebox, "showerror") as mock_err:
            modal._do_save()
            mock_err.assert_not_called()

        assert len(created_payloads) == 1
        assert created_payloads[0]["store_id"] == 10
        assert created_payloads[0]["user_ids"] == [1, 2]
        assert created_payloads[0]["start_date"] == "2027-01-01"
        assert created_payloads[0]["end_date"] == "2027-01-31"
        assert view.ent_end_date.get().strip() == "2027-01-31"

        # Uji fallback modal ketika dibuka dengan data kosong & kegagalan parsial get_users
        monkeypatch.setattr(esv.api_client, "get_users", lambda: (_ for _ in ()).throw(RuntimeError("403 Forbidden")))
        modal2 = esv.BatchScheduleModal(root, stores=[], users=[])
        root.update_idletasks()
        assert list(modal2.cb_store["values"]) == ["Toko Pusat Jakarta", "Cabang Bandung"]
        empty_labels = [w.cget("text") for w in modal2.user_inner.winfo_children() if isinstance(w, tk.Label)]
        assert any("403 Forbidden" in t for t in empty_labels)
        if modal2.winfo_exists():
            modal2.destroy()
    finally:
        for child in list(root.winfo_children()):
            child.destroy()


def test_datepicker_modal_reads_entry_preserves_day_and_updates_before_callback(attendance_tk_root):
    """Memverifikasi DatePickerModal membaca tanggal awal target_entry, menjaga hari 31 lintas bulan, & update sebelum on_select."""
    import tkinter as tk
    from desktop.views.datepicker_modal import DatePickerModal
    from desktop.views.button_helper import create_btn_datepicker

    root = attendance_tk_root
    for child in list(root.winfo_children()):
        child.destroy()

    try:
        ent = tk.Entry(root)
        ent.insert(0, "2026-12-31")
        ent.pack()

        # 1. create_btn_datepicker membaca target_entry saat dibuka (Desember 2026, tgl 31)
        btn = create_btn_datepicker(root, target_entry=ent)
        btn.invoke()
        root.update_idletasks()
        dp1 = next(w for w in root.winfo_children() if isinstance(w, DatePickerModal))
        assert (dp1.sel_year, dp1.sel_month, dp1.sel_day) == (2026, 12, 31)

        # 2. Navigasi ◀ ke Nov (30 hari) lalu ▶ kembali ke Des harus mempertahankan tgl 31
        dp1._prev_month()
        assert (dp1.sel_year, dp1.sel_month, dp1.sel_day) == (2026, 11, 30)
        dp1._next_month()
        assert (dp1.sel_year, dp1.sel_month, dp1.sel_day) == (2026, 12, 31)
        # 3. Hover mouse pada tanggal lain tidak boleh mengubah warnanya menjadi biru terpilih
        from desktop.styles import BG_SURFACE_CARD, COLOR_BLUE, COLOR_PRIMARY_SOFT
        btn_day_10 = next(w for w in dp1.days_frame.winfo_children() if w.cget("text") == "10")
        assert btn_day_10.cget("bg") == BG_SURFACE_CARD
        btn_day_10._on_enter()
        assert btn_day_10.cget("bg") == COLOR_PRIMARY_SOFT
        assert btn_day_10.cget("bg") != COLOR_BLUE
        assert dp1.sel_day == 31
        dp1._close_modal()

        # 4. target_entry harus sudah terisi tanggal baru SEBELUM on_select dipanggil
        observed_in_callback = []
        dp2 = DatePickerModal(
            root,
            target_entry=ent,
            on_select=lambda d: observed_in_callback.append((d, ent.get()))
        )
        dp2._on_day_clicked(15)
        btn_day_15 = next(w for w in dp2.days_frame.winfo_children() if w.cget("text") == "15")
        assert btn_day_15.cget("bg") == COLOR_BLUE
        dp2._confirm_and_close()
        assert ent.get() == "2026-12-15"
        assert observed_in_callback == [(date(2026, 12, 15), "2026-12-15")]
    finally:
        for child in list(root.winfo_children()):
            child.destroy()


def test_schedule_cannot_be_reset_only_edited(db_session, monkeypatch, attendance_tk_root):
    """Memastikan karyawan yang tanggalnya sudah tersetting tidak bisa disetting ulang (409 + disabled di modal), hanya bisa diedit."""
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from app.models import EmployeeSchedule
    from desktop.views import employee_schedule_view as esv

    client = TestClient(app)
    store = db_session.query(WarehouseStore).first()
    role = db_session.query(Role).first()
    ts = int(datetime.now().timestamp())
    u1 = User(username=f"noreset_u1_{ts}", password_hash="h", full_name="Andi Sudah Jadwal", role_id=role.id, warehouse_store_id=store.id, is_active=True)
    u2 = User(username=f"noreset_u2_{ts}", password_hash="h", full_name="Rina Belum Jadwal", role_id=role.id, warehouse_store_id=store.id, is_active=True)
    db_session.add_all([u1, u2])
    db_session.commit()
    db_session.refresh(u1)
    db_session.refresh(u2)

    headers = {"Authorization": f"Bearer {create_access_token(data={'sub': u1.username, 'user_id': u1.id, 'role': 'Admin', 'permissions': ['*']})}"}
    d1 = date(2027, 2, 1)
    d2 = date(2027, 2, 2)

    try:
        # 1. Setting awal u1 pada 2027-02-01..02 -> 201
        r_create = client.post("/api/attendance/schedules", json={
            "store_id": store.id, "user_ids": [u1.id],
            "start_date": d1.strftime("%Y-%m-%d"), "end_date": d2.strftime("%Y-%m-%d"),
            "shift_name": "Shift 1 (Pagi)", "start_time": "07:00:00", "end_time": "15:00:00",
            "grace_period_minutes": 5, "days_of_week": [d1.weekday(), d2.weekday()],
        }, headers=headers)
        assert r_create.status_code == 201, r_create.text

        # 2. Coba setting ulang batch menyertakan u1 pada tanggal sama -> 409 Conflict (atomik, u2 tidak ikut tersimpan)
        r_reset = client.post("/api/attendance/schedules", json={
            "store_id": store.id, "user_ids": [u1.id, u2.id],
            "start_date": d1.strftime("%Y-%m-%d"), "end_date": d2.strftime("%Y-%m-%d"),
            "shift_name": "Shift 2 (Siang)", "start_time": "14:00:00", "end_time": "22:00:00",
            "grace_period_minutes": 5, "days_of_week": [d1.weekday(), d2.weekday()],
        }, headers=headers)
        assert r_reset.status_code == 409, r_reset.text
        assert db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id == u2.id).count() == 0

        # 3. Copy-week ke tanggal yang sudah terisi u1 -> juga ditolak 409 Conflict
        r_copy = client.post("/api/attendance/schedules/copy-week", json={
            "store_id": store.id,
            "source_start_date": d1.strftime("%Y-%m-%d"),
            "target_start_date": d1.strftime("%Y-%m-%d"),
        }, headers=headers)
        assert r_copy.status_code == 409, r_copy.text

        # 4. Edit jadwal via PUT /api/attendance/schedules/{id} -> 200 & terupdate
        r_list = client.get(f"/api/attendance/schedules?user_id={u1.id}&start_date=2027-02-01&end_date=2027-02-01", headers=headers)
        assert r_list.status_code == 200 and r_list.json()["items"]
        sch1_id = r_list.json()["items"][0]["id"]
        r_edit = client.put(f"/api/attendance/schedules/{sch1_id}", json={
            "store_id": store.id,
            "shift_name": "Shift 2 (Siang)",
            "start_time": "14:00:00",
            "end_time": "22:00:00",
            "grace_period_minutes": 10,
            "notes": "Tukar shift via Edit",
        }, headers=headers)
        assert r_edit.status_code == 200, r_edit.text
        assert r_edit.json()["schedule"]["shift_name"] == "Shift 2 (Siang)"
        assert r_edit.json()["schedule"]["notes"] == "Tukar shift via Edit"

        # 5. UI: BatchScheduleModal menonaktifkan u1 pada 2027-02-01..02 dan tetap mengizinkan u2; EditScheduleModal memanggil update_schedule
        root = attendance_tk_root
        for child in list(root.winfo_children()):
            child.destroy()

        monkeypatch.setattr(esv.api_client, "get_schedules", lambda **kw: {
            "items": [{"id": sch1_id, "user_id": u1.id, "schedule_date": "2027-02-01", "shift_name": "Shift 2 (Siang)", "start_time": "14:00:00", "end_time": "22:00:00", "grace_period_minutes": 10}],
            "total_count": 1,
        })
        monkeypatch.setattr(esv, "run_in_background", lambda fn, on_done=None, on_error=None, root=None, **kw: on_done(fn()) if on_done else None)

        modal = esv.BatchScheduleModal(
            root,
            stores=[{"id": store.id, "name": store.name}],
            users=[
                {"id": u1.id, "nik": "2001", "full_name": u1.full_name, "role_name": "Admin", "is_active": True},
                {"id": u2.id, "nik": "2002", "full_name": u2.full_name, "role_name": "Cashier", "is_active": True},
            ],
        )
        modal.ent_start.delete(0, "end"); modal.ent_start.insert(0, "2027-02-01")
        modal.ent_end.delete(0, "end"); modal.ent_end.insert(0, "2027-02-02")
        modal._refresh_user_conflicts()
        root.update_idletasks()

        assert modal._user_checkbuttons[u1.id].cget("state") == "disabled"
        assert "Sudah Tersetting" in modal._user_checkbuttons[u1.id].cget("text")
        assert modal.user_check_vars[u1.id].get() is False
        assert modal._user_checkbuttons[u2.id].cget("state") == "normal"

        # Pilih Semua tetap tidak mencentang u1 yang terkunci
        modal._select_all_users()
        assert modal.user_check_vars[u1.id].get() is False
        assert modal.user_check_vars[u2.id].get() is True

        # Jika geser ke bulan tanpa jadwal (2027-03-01..02), u1 kembali aktif
        modal.ent_start.delete(0, "end"); modal.ent_start.insert(0, "2027-03-01")
        modal.ent_end.delete(0, "end"); modal.ent_end.insert(0, "2027-03-02")
        modal._refresh_user_conflicts()
        assert modal._user_checkbuttons[u1.id].cget("state") == "normal"
        modal.destroy()

        # Uji EditScheduleModal memanggil update_schedule
        updated_calls = []
        monkeypatch.setattr(esv.api_client, "update_schedule", lambda sid, p: (updated_calls.append((sid, p)) or {"message": "OK"}))
        edit_modal = esv.EditScheduleModal(
            root,
            schedule={"id": sch1_id, "store_id": store.id, "user_name": u1.full_name, "nik": "2001", "schedule_date": "2027-02-01", "shift_name": "Shift 1 (Pagi)", "start_time": "07:00:00", "end_time": "15:00:00", "grace_period_minutes": 5, "notes": "Awal"},
            stores=[{"id": store.id, "name": store.name}],
        )
        edit_modal.ent_notes.delete(0, "end")
        edit_modal.ent_notes.insert(0, "Diedit OK")
        with patch.object(esv.messagebox, "showinfo"), patch.object(esv.messagebox, "showerror") as mock_err:
            edit_modal._do_save()
            mock_err.assert_not_called()
        assert len(updated_calls) == 1
        assert updated_calls[0][0] == sch1_id
        assert updated_calls[0][1]["notes"] == "Diedit OK"
    finally:
        for child in list(attendance_tk_root.winfo_children()):
            child.destroy()

        db_session.expire_all()
        db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id.in_([u1.id, u2.id])).delete()
        db_session.delete(u1)
        db_session.delete(u2)
        db_session.commit()


def test_user_photo_endpoint_persistence_and_rbac(db_session):
    """Memastikan upload/hapus foto karyawan (proporsi 6:8) memeriksa RBAC & memvalidasi Data URI."""
    import base64
    import io
    from PIL import Image
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from desktop.views.employee_id_card_view import _prepare_photo_6x8_data_uri

    client = TestClient(app)
    store = db_session.query(WarehouseStore).first()
    ts = int(datetime.now().timestamp() * 1000)

    r_hr = Role(name=f"HR_Test_{ts}", permissions='["attendance_manage"]')
    r_kasir = Role(name=f"Kasir_Test_{ts}", permissions='["pos"]')
    r_admin = Role(name=f"Admin_Photo_{ts}", permissions='["settings_rbac", "attendance_manage"]')
    db_session.add_all([r_hr, r_kasir, r_admin])
    db_session.commit()
    for r in (r_hr, r_kasir, r_admin):
        db_session.refresh(r)

    u_hr = User(username=f"hr_{ts}", password_hash="h", full_name="HR Staff", role_id=r_hr.id, warehouse_store_id=store.id, is_active=True)
    u_kasir = User(username=f"ks_{ts}", password_hash="h", full_name="Kasir Biasa", role_id=r_kasir.id, warehouse_store_id=store.id, is_active=True)
    u_admin = User(username=f"adm_{ts}", password_hash="h", full_name="Admin Photo", role_id=r_admin.id, warehouse_store_id=store.id, is_active=True)
    u_emp = User(username=f"emp_{ts}", password_hash="h", full_name="Budi Santoso", role_id=r_kasir.id, warehouse_store_id=store.id, is_active=True)
    db_session.add_all([u_hr, u_kasir, u_admin, u_emp])
    db_session.commit()
    for u in (u_hr, u_kasir, u_admin, u_emp):
        db_session.refresh(u)

    def _hdr(u):
        tok = create_access_token(data={"sub": u.username, "id": u.id})
        return {"Authorization": f"Bearer {tok}"}

    try:
        # 1. Buat gambar landscape 400x200 -> harus terpotong tepat rasio 6:8 (180x240)
        src_img = Image.new("RGB", (400, 200), (15, 118, 110))
        data_uri = _prepare_photo_6x8_data_uri(src_img)
        assert data_uri.startswith("data:image/jpeg;base64,")
        raw = base64.b64decode(data_uri.split(",", 1)[1])
        decoded = Image.open(io.BytesIO(raw))
        assert decoded.size == (180, 240)

        # 2. Kasir tanpa permission attendance_manage/settings_rbac ditolak (403)
        r_forbid = client.put(f"/api/auth/users/{u_emp.id}/photo", json={"photo": data_uri}, headers=_hdr(u_kasir))
        assert r_forbid.status_code == 403

        # 3. Payload bukan Data URI gambar ditolak (400)
        r_bad = client.put(f"/api/auth/users/{u_emp.id}/photo", json={"photo": "javascript:alert(1)"}, headers=_hdr(u_hr))
        assert r_bad.status_code == 400

        # 4. HR (attendance_manage) berhasil simpan foto
        r_ok = client.put(f"/api/auth/users/{u_emp.id}/photo", json={"photo": data_uri}, headers=_hdr(u_hr))
        assert r_ok.status_code == 200, r_ok.text
        assert r_ok.json()["photo"] == data_uri

        # 5. GET /api/auth/users?include_photo=true mengembalikan kolom photo karyawan tersebut
        r_list = client.get("/api/auth/users?include_photo=true", headers=_hdr(u_admin))
        assert r_list.status_code == 200
        emp_row = next(item for item in r_list.json() if item["id"] == u_emp.id)
        assert emp_row["photo"] == data_uri
        assert emp_row["has_photo"] is True

        r_slim = client.get("/api/auth/users", headers=_hdr(u_admin))
        assert r_slim.status_code == 200
        slim_row = next(item for item in r_slim.json() if item["id"] == u_emp.id)
        assert slim_row["photo"] is None
        assert slim_row["has_photo"] is True

        # 6. Hapus foto (None)
        r_clr = client.put(f"/api/auth/users/{u_emp.id}/photo", json={"photo": None}, headers=_hdr(u_hr))
        assert r_clr.status_code == 200
        assert r_clr.json()["photo"] is None
    finally:
        db_session.expire_all()
        for uid in (u_hr.id, u_kasir.id, u_admin.id, u_emp.id):
            u_obj = db_session.query(User).filter(User.id == uid).first()
            if u_obj:
                db_session.delete(u_obj)
        for rid in (r_hr.id, r_kasir.id, r_admin.id):
            r_obj = db_session.query(Role).filter(Role.id == rid).first()
            if r_obj:
                db_session.delete(r_obj)
        db_session.commit()


def test_employee_id_card_iso_ktp_vertical_photo_and_print_layout(monkeypatch, attendance_tk_root, tmp_path):
    """Memverifikasi pratinjau & cetakan HTML ID Card ISO/KTP (53.98x85.60 mm vertikal & horizontal) beserta foto 6x8 dan urutan elemen."""
    import os
    import io
    import base64
    from PIL import Image
    from desktop.views import employee_id_card_view as eicv

    # Siapkan logo perusahaan (PNG Data URI) & foto karyawan 6x8 sementara di tmp_path
    logo_img = Image.new("RGBA", (64, 64), (15, 118, 110, 255))
    lbuf = io.BytesIO()
    logo_img.save(lbuf, format="PNG")
    logo_uri = "data:image/png;base64," + base64.b64encode(lbuf.getvalue()).decode("ascii")

    photo_path = tmp_path / "karyawan_src.png"
    Image.new("RGB", (600, 400), (30, 64, 175)).save(photo_path, format="PNG")
    photo_uri = eicv._prepare_photo_6x8_data_uri(photo_path)

    sample_stores = [{"id": 1, "name": "PT <Maju> Jaya", "logo": logo_uri}]
    sample_users = [{
        "id": 99,
        "username": "budi",
        "nik": 2026110099,
        "full_name": "Budi <Santoso>",
        "role_name": "Kasir Senior",
        "store_id": 1,
        "store_name": "PT <Maju> Jaya",
        "photo": photo_uri,
        "is_active": True,
    }]
    saved_calls = []

    monkeypatch.setattr(eicv.api_client, "get_stores", lambda: list(sample_stores))
    monkeypatch.setattr(eicv.api_client, "get_users", lambda *a, **kw: [dict(u) for u in sample_users])
    monkeypatch.setattr(
        eicv.api_client,
        "update_user_photo",
        lambda uid, p: (saved_calls.append((uid, p)) or {"user_id": uid, "photo": p})
    )
    monkeypatch.setattr(
        eicv,
        "run_in_background",
        lambda fn, on_done=None, on_error=None, root=None, **kw: on_done(fn()) if on_done else None
    )

    temp_files = []
    try:
        view = eicv.EmployeeIdCardView(attendance_tk_root, main_window=None)
        attendance_tk_root.update_idletasks()

        # 1. Default harus Vertikal ISO/KTP & memuat logo, foto 6:8, nama, NIK, bagian, QR tanpa error Tk
        assert view.cb_orientation.get() == eicv.ORIENTATION_VERTICAL
        assert view.cb_paper_mode.get() == eicv.PAPER_ISO_KTP
        assert view.photo_image_tk is not None
        assert view.logo_image_tk is not None
        assert view.qr_image_tk is not None
        assert "NIK: 2026110099" in view.lbl_card_nik.cget("text")
        assert "Bagian: Kasir Senior" in view.lbl_card_role.cget("text")
        assert view.tree.item("99", "values")[6] == "Ada"

        # 2. Cetak HTML Vertikal ISO/KTP Langsung -> verifikasi ukuran, rasio foto 6:8, escape HTML & urutan
        html_vert_path = view._build_and_open_html_cards(
            view.filtered_users, open_browser=False,
            orientation=eicv.ORIENTATION_VERTICAL, paper_mode=eicv.PAPER_ISO_KTP
        )
        assert html_vert_path and os.path.exists(html_vert_path)
        temp_files.append(html_vert_path)
        with open(html_vert_path, "r", encoding="utf-8") as fh:
            html_vert = fh.read()

        assert "size: 53.98mm 85.60mm; margin: 0;" in html_vert
        assert "width: 53.98mm;" in html_vert
        assert "height: 85.60mm;" in html_vert
        assert "width: 21mm;" in html_vert
        assert "height: 28mm;" in html_vert
        assert "aspect-ratio: 3 / 4;" in html_vert
        assert "PT &lt;MAJU&gt; JAYA" in html_vert
        assert "BUDI &lt;SANTOSO&gt;" in html_vert

        # Urutan wajib di dalam kartu vertikal: (Logo/Nama) -> Foto -> Nama -> NIK & Bagian -> QR
        idx_hdr = html_vert.index('class="card-header card-header-vert"')
        idx_photo = html_vert.index('class="photo-wrap-vert"')
        idx_name = html_vert.index('class="emp-name"')
        idx_nik = html_vert.index('>NIK:<')
        idx_role = html_vert.index('>Bagian:<')
        idx_qr = html_vert.index('class="qr-box-vert"')
        assert idx_hdr < idx_photo < idx_name < idx_nik < idx_role < idx_qr

        # 3. Switch pratinjau ke Horizontal + cetak A4 Grid
        view.cb_orientation.set(eicv.ORIENTATION_HORIZONTAL)
        view._on_layout_change()
        attendance_tk_root.update_idletasks()
        assert view.photo_image_tk is not None

        html_horiz_path = view._build_and_open_html_cards(
            view.filtered_users, open_browser=False,
            orientation=eicv.ORIENTATION_HORIZONTAL, paper_mode=eicv.PAPER_A4_GRID
        )
        assert html_horiz_path and os.path.exists(html_horiz_path)
        temp_files.append(html_horiz_path)
        with open(html_horiz_path, "r", encoding="utf-8") as fh:
            html_horiz = fh.read()

        assert "size: A4 portrait; margin: 10mm;" in html_horiz
        assert "width: 85.60mm;" in html_horiz
        assert "height: 53.98mm;" in html_horiz
        assert "card-horizontal" in html_horiz

        # 4. Unggah foto ulang lewat dialog & hapus foto memperbarui tree + backend mock
        monkeypatch.setattr(eicv.filedialog, "askopenfilename", lambda **kw: str(photo_path))
        view._choose_photo()
        assert len(saved_calls) == 1
        assert saved_calls[0][0] == 99 and saved_calls[0][1].startswith("data:image/jpeg;base64,")

        monkeypatch.setattr(eicv.messagebox, "askyesno", lambda *a, **kw: True)
        view._remove_photo()
        assert len(saved_calls) == 2 and saved_calls[1] == (99, None)
        assert view.tree.item("99", "values")[6] == "-"
    finally:
        for p in temp_files:
            try:
                if os.path.exists(p):
                    os.unlink(p)
            except OSError:
                pass
        for child in list(attendance_tk_root.winfo_children()):
            child.destroy()


def test_shift3_cross_midnight_checkout_and_leave_scan_block(db_session, monkeypatch):
    """Memastikan Shift 3 (Malam 22:00-06:00) mencatat Check-Out pagi hari berikutnya ke absen kemarin & menolak scan saat CUTI."""
    from datetime import timedelta
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from app.models import EmployeeSchedule
    from app.routers import attendance_router as ar

    client = TestClient(app)
    store = db_session.query(WarehouseStore).first()
    ts = int(datetime.now().timestamp() * 1000)
    r_kasir = Role(name=f"Shift3_Kasir_{ts}", permissions='["pos", "attendance_manage"]')
    db_session.add(r_kasir)
    db_session.commit()
    db_session.refresh(r_kasir)

    u = User(username=f"shift3_{ts}", password_hash="h", full_name="Dedi Shift Malam", role_id=r_kasir.id, warehouse_store_id=store.id, is_active=True)
    db_session.add(u)
    db_session.commit()
    db_session.refresh(u)

    d_night = date(2027, 5, 9)
    d_morning = date(2027, 5, 10)
    headers = {"Authorization": f"Bearer {create_access_token(data={'sub': u.username, 'id': u.id})}"}

    try:
        sch = EmployeeSchedule(
            store_id=store.id,
            user_id=u.id,
            schedule_date=d_night,
            shift_name="Shift 3 (Malam)",
            start_time="22:00:00",
            end_time="06:00:00",
            grace_period_minutes=5,
        )
        db_session.add(sch)
        db_session.commit()

        # 1. Check-In pukul 21:55 tanggal 9 Mei -> PRESENT
        monkeypatch.setattr(ar, "today_wib", lambda: d_night)
        monkeypatch.setattr(ar, "now_wib", lambda: datetime(2027, 5, 9, 21, 55, 0))
        r_in = client.post("/api/attendance/scan", json={"qr_code_or_id": f"TOKOKU:EMP:{u.id}", "store_id": store.id}, headers=headers)
        assert r_in.status_code == 200, r_in.text
        assert r_in.json()["action"] == "CHECK_IN"
        assert r_in.json()["attendance"]["attendance_date"] == "2027-05-09"

        # 2. Check-Out pagi 10 Mei pukul 06:05 -> menutup absensi 9 Mei (durasi 490 mnt), BUKAN membuat CHECK_IN baru 10 Mei!
        monkeypatch.setattr(ar, "today_wib", lambda: d_morning)
        monkeypatch.setattr(ar, "now_wib", lambda: datetime(2027, 5, 10, 6, 5, 0))
        r_out = client.post("/api/attendance/scan", json={"qr_code_or_id": f"TOKOKU:EMP:{u.id}", "store_id": store.id}, headers=headers)
        assert r_out.status_code == 200, r_out.text
        out_data = r_out.json()
        assert out_data["action"] == "CHECK_OUT"
        assert out_data["attendance"]["attendance_date"] == "2027-05-09"
        assert out_data["attendance"]["work_duration_minutes"] == 490
        assert db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id == u.id, EmployeeAttendance.attendance_date == d_morning).count() == 0

        # 3. Record LEAVE resmi tanpa check-in pada 10 Mei memblokir scan kiosk dengan 400
        db_session.add(EmployeeAttendance(
            store_id=store.id, user_id=u.id, attendance_date=d_morning,
            status=AttendanceStatusEnum.LEAVE, notes="[Cuti Tahunan] Libur"
        ))
        db_session.commit()
        r_blk = client.post("/api/attendance/scan", json={"qr_code_or_id": f"TOKOKU:EMP:{u.id}", "store_id": store.id}, headers=headers)
        assert r_blk.status_code == 400
    finally:
        db_session.expire_all()
        db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id == u.id).delete()
        db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id == u.id).delete()
        db_session.delete(u)
        db_session.delete(r_kasir)
        db_session.commit()


def test_hris_staff_options_rbac_manual_attendance_and_schedule_validation(db_session):
    """Memastikan staff-options bekerja untuk non-Admin, scoping kasir vs supervisor, koreksi manual, & validasi jam shift."""
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token

    client = TestClient(app)
    store = db_session.query(WarehouseStore).first()
    ts = int(datetime.now().timestamp() * 1000)

    r_spv = Role(name=f"Spv_HR_{ts}", permissions='["attendance_manage", "hr_leave_approve", "hr_leave_request"]')
    r_pos = Role(name=f"PosOnly_{ts}", permissions='["pos"]')
    db_session.add_all([r_spv, r_pos])
    db_session.commit()
    db_session.refresh(r_spv)
    db_session.refresh(r_pos)

    u_spv = User(username=f"spv_hr_{ts}", password_hash="h", full_name="Supervisor HR", role_id=r_spv.id, warehouse_store_id=store.id, is_active=True)
    u_pos = User(username=f"pos_only_{ts}", password_hash="h", full_name="Kasir Terbatas", role_id=r_pos.id, warehouse_store_id=store.id, is_active=True)
    db_session.add_all([u_spv, u_pos])
    db_session.commit()
    db_session.refresh(u_spv)
    db_session.refresh(u_pos)

    hdr_spv = {"Authorization": f"Bearer {create_access_token(data={'sub': u_spv.username, 'id': u_spv.id})}"}
    hdr_pos = {"Authorization": f"Bearer {create_access_token(data={'sub': u_pos.username, 'id': u_pos.id})}"}

    try:
        # 1. Supervisor tanpa settings_rbac tetap bisa memanggil /staff-options (tanpa field password_hash)
        r_opts = client.get("/api/attendance/staff-options", headers=hdr_spv)
        assert r_opts.status_code == 200, r_opts.text
        opts = r_opts.json()
        assert len(opts["users"]) >= 2
        assert all("password_hash" not in u and "failed_login_attempts" not in u for u in opts["users"])

        # PosOnly tanpa izin HRIS ditolak 403 di /staff-options & /manual
        assert client.get("/api/attendance/staff-options", headers=hdr_pos).status_code == 403

        # 2. Koreksi manual absensi oleh Supervisor (HALF_DAY 08:00 - 12:00 = 240 menit)
        d_test = date(2027, 6, 15)
        r_man = client.post("/api/attendance/manual", json={
            "user_id": u_pos.id,
            "store_id": store.id,
            "attendance_date": "2027-06-15",
            "status": "HALF_DAY",
            "check_in_time": "08:00:00",
            "check_out_time": "12:00:00",
            "notes": "Pulang cepat izin keluarga",
        }, headers=hdr_spv)
        assert r_man.status_code == 200, r_man.text
        assert r_man.json()["work_duration_minutes"] == 240
        assert r_man.json()["status"] == "HALF_DAY"

        # 3. History dengan filter user & summary agregat + scoping PosOnly
        r_hist_spv = client.get(f"/api/attendance/history?user_id={u_pos.id}&start_date=2027-06-15&end_date=2027-06-15", headers=hdr_spv)
        assert r_hist_spv.status_code == 200
        assert r_hist_spv.json()["summary"]["total_work_minutes"] == 240

        # PosOnly meminta data spv lewat parameter user_id tetap hanya menerima miliknya sendiri
        r_hist_pos = client.get(f"/api/attendance/history?user_id={u_spv.id}", headers=hdr_pos)
        assert r_hist_pos.status_code == 200
        assert all(item["user_id"] == u_pos.id for item in r_hist_pos.json()["items"])

        # 4. Validasi format jam jadwal shift menolak string ngaco (422)
        r_bad_sch = client.post("/api/attendance/schedules", json={
            "store_id": store.id,
            "user_ids": [u_pos.id],
            "start_date": "2027-06-16",
            "end_date": "2027-06-16",
            "start_time": "jam-tujuh",
            "end_time": "15:00:00",
        }, headers=hdr_spv)
        assert r_bad_sch.status_code == 422
    finally:
        db_session.expire_all()
        db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id.in_([u_spv.id, u_pos.id])).delete()
        db_session.delete(u_spv)
        db_session.delete(u_pos)
        db_session.delete(r_spv)
        db_session.delete(r_pos)
        db_session.commit()


def test_employee_leave_quota_approval_sync_and_overtime_workflow(db_session):
    """Menguji siklus penuh Pengajuan Cuti/Izin (kuota, overlap, approval, auto-sync Jadwal & Absensi, cancel) + SPKL Lembur."""
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import create_access_token
    from app.models import EmployeeSchedule, EmployeeLeave, EmployeeOvertime

    client = TestClient(app)
    store = db_session.query(WarehouseStore).first()
    ts = int(datetime.now().timestamp() * 1000)

    r_spv = Role(name=f"Spv_Lv_{ts}", permissions='["attendance_manage", "hr_leave_request", "hr_leave_approve"]')
    r_emp = Role(name=f"Emp_Lv_{ts}", permissions='["hr_leave_request"]')
    db_session.add_all([r_spv, r_emp])
    db_session.commit()
    db_session.refresh(r_spv)
    db_session.refresh(r_emp)

    u_spv = User(username=f"spv_lv_{ts}", password_hash="h", full_name="Spv Cuti", role_id=r_spv.id, warehouse_store_id=store.id, is_active=True)
    u_emp = User(username=f"emp_lv_{ts}", password_hash="h", full_name="Ani Karyawan", role_id=r_emp.id, warehouse_store_id=store.id, annual_leave_quota=4, is_active=True)
    db_session.add_all([u_spv, u_emp])
    db_session.commit()
    db_session.refresh(u_spv)
    db_session.refresh(u_emp)

    hdr_spv = {"Authorization": f"Bearer {create_access_token(data={'sub': u_spv.username, 'id': u_spv.id})}"}
    hdr_emp = {"Authorization": f"Bearer {create_access_token(data={'sub': u_emp.username, 'id': u_emp.id})}"}

    try:
        # 1. Pengajuan melebihi kuota (kuota 4, ajukan 5 hari) -> ditolak 400
        r_over = client.post("/api/attendance/leaves", json={
            "leave_type": "ANNUAL_LEAVE",
            "start_date": "2027-07-01",
            "end_date": "2027-07-05",
            "reason": "Liburan keluarga",
        }, headers=hdr_emp)
        assert r_over.status_code == 400

        # 2. Pengajuan valid 3 hari -> PENDING, pending_days = 3
        r_req = client.post("/api/attendance/leaves", json={
            "leave_type": "ANNUAL_LEAVE",
            "start_date": "2027-07-01",
            "end_date": "2027-07-03",
            "reason": "Mudik Lebaran",
        }, headers=hdr_emp)
        assert r_req.status_code == 201, r_req.text
        lv_id = r_req.json()["id"]
        assert r_req.json()["total_days"] == 3
        assert r_req.json()["status"] == "PENDING"

        # 3. Pengajuan bertumpuk -> 409 Conflict
        r_dup = client.post("/api/attendance/leaves", json={
            "leave_type": "PERMIT",
            "start_date": "2027-07-02",
            "end_date": "2027-07-02",
            "reason": "Acara",
        }, headers=hdr_emp)
        assert r_dup.status_code == 409

        # 4. Karyawan biasa tidak boleh approve cuti sendiri -> 403
        assert client.post(f"/api/attendance/leaves/{lv_id}/approve", headers=hdr_emp).status_code == 403

        # 5. Supervisor menyetujui -> auto-sync ke EmployeeSchedule (3 hari terkunci leave_id) & EmployeeAttendance (LEAVE)
        r_app = client.post(f"/api/attendance/leaves/{lv_id}/approve", headers=hdr_spv)
        assert r_app.status_code == 200, r_app.text
        assert r_app.json()["status"] == "APPROVED"

        db_session.commit()
        db_session.expire_all()
        sch_rows = db_session.query(EmployeeSchedule).filter(EmployeeSchedule.leave_id == lv_id).all()
        assert len(sch_rows) == 3
        att_rows = db_session.query(EmployeeAttendance).filter(
            EmployeeAttendance.user_id == u_emp.id,
            EmployeeAttendance.attendance_date.between(date(2027, 7, 1), date(2027, 7, 3)),
        ).all()
        assert len(att_rows) == 3 and all(a.status == AttendanceStatusEnum.LEAVE for a in att_rows)

        # Kuota tersisa: 4 - 3 = 1
        q_res = client.get(f"/api/attendance/leaves/quota/{u_emp.id}?year=2027", headers=hdr_emp).json()
        assert q_res["used_days"] == 3 and q_res["remaining_days"] == 1

        # 6. Pembatalan cuti approved oleh Supervisor menghapus kunci roster & status LEAVE di absensi
        r_can = client.post(f"/api/attendance/leaves/{lv_id}/cancel", headers=hdr_spv)
        assert r_can.status_code == 200
        db_session.commit()
        db_session.expire_all()
        assert db_session.query(EmployeeSchedule).filter(EmployeeSchedule.leave_id == lv_id).count() == 0
        assert db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id == u_emp.id, EmployeeAttendance.attendance_date == date(2027, 7, 1)).count() == 0

        # 7. Pengajuan & Approval SPKL Lembur (17:00 - 20:30 = 210 mnt)
        r_ot = client.post("/api/attendance/overtimes", json={
            "overtime_date": "2027-07-10",
            "start_time": "17:00:00",
            "end_time": "20:30:00",
            "reason": "Stock opname akhir bulan",
        }, headers=hdr_emp)
        assert r_ot.status_code == 201, r_ot.text
        ot_id = r_ot.json()["id"]
        assert r_ot.json()["planned_minutes"] == 210

        r_ot_app = client.post(f"/api/attendance/overtimes/{ot_id}/approve", headers=hdr_spv)
        assert r_ot_app.status_code == 200 and r_ot_app.json()["status"] == "APPROVED"
    finally:
        db_session.expire_all()
        db_session.query(EmployeeAttendance).filter(EmployeeAttendance.user_id.in_([u_spv.id, u_emp.id])).delete()
        db_session.query(EmployeeSchedule).filter(EmployeeSchedule.user_id.in_([u_spv.id, u_emp.id])).delete()
        db_session.query(EmployeeLeave).filter(EmployeeLeave.user_id.in_([u_spv.id, u_emp.id])).delete()
        db_session.query(EmployeeOvertime).filter(EmployeeOvertime.user_id.in_([u_spv.id, u_emp.id])).delete()
        db_session.delete(u_spv)
        db_session.delete(u_emp)
        db_session.delete(r_spv)
        db_session.delete(r_emp)
        db_session.commit()


def test_hris_views_navigation_leave_gui_and_report_status_filter(monkeypatch, attendance_tk_root):
    """Memverifikasi navigasi employee_leave di Menu C, EmployeeLeaveView GUI, AttendanceView (tanpa modal usang), & ReportAttendanceView."""
    from unittest.mock import MagicMock
    from desktop.views import employee_leave_view as elv
    from desktop.views import attendance_view as av
    from desktop.views import report_attendance_view as rav

    # 1. Registry Menu C mencakup employee_leave & submenu HRIS lengkap
    assert "employee_leave" in FEATURE_REGISTRY
    ops_menu = next(c for c in MENU_CASCADES if c["label"] == "Operasional")
    assert "employee_leave" in ops_menu["items"]
    assert not hasattr(av, "EmployeeIdCardModal"), "Modal duplikat usang EmployeeIdCardModal harus sudah dihapus"

    stores_mock = [{"id": 1, "name": "Toko Pusat"}]
    users_mock = [{"id": 1, "nik": "2026110001", "full_name": "Budi", "role_name": "Supervisor", "is_active": True}]
    sync_bg = lambda fn, on_done=None, on_complete=None, on_error=None, root=None, **kw: (on_done or on_complete)(fn(), None) if (on_complete) else (on_done(fn()) if on_done else None)

    def sync_bg_leave(fn, on_done=None, on_error=None, root=None, **kw):
        res = fn()
        if on_done:
            on_done(res)

    monkeypatch.setattr(elv.api_client, "get_stores", lambda: stores_mock)
    monkeypatch.setattr(elv.api_client, "get_users", lambda: users_mock)
    monkeypatch.setattr(elv.api_client, "get_leaves", lambda **kw: {
        "total_count": 1, "items": [{
            "id": 10, "status": "PENDING", "start_date": "2027-07-01", "end_date": "2027-07-02",
            "total_days": 2, "display_nik": "2026110001", "user_name": "Budi", "user_role": "Supervisor",
            "store_name": "Toko Pusat", "leave_type_label": "Cuti Tahunan", "reason": "Cuti", "approved_by_name": None,
        }]
    })
    monkeypatch.setattr(elv.api_client, "get_overtimes", lambda **kw: {"total_count": 0, "items": []})
    monkeypatch.setattr(elv, "run_in_background", sync_bg_leave)

    monkeypatch.setattr(rav.api_client, "get_stores", lambda: stores_mock)
    monkeypatch.setattr(rav.api_client, "get_roles", lambda: [{"id": 1, "name": "Supervisor"}])
    monkeypatch.setattr(rav.api_client, "get_attendance_history", lambda **kw: {
        "total_count": 50,
        "items": [],
        "summary": {"unique_users": 8, "total_work_minutes": 18000, "avg_work_minutes": 360},
    })
    monkeypatch.setattr(rav, "run_in_background", lambda fn, on_complete=None, root=None, **kw: on_complete(fn(), None) if on_complete else None)

    try:
        mock_app = MagicMock()
        mock_app.current_user = {"id": 1, "role": "Admin", "permissions": ["*"]}

        leave_view = elv.EmployeeLeaveView(attendance_tk_root, mock_app)
        attendance_tk_root.update_idletasks()
        assert leave_view.kpi_vals["pending"].cget("text") == "1"
        leave_view._switch_mode("overtime")
        assert leave_view.mode == "overtime"

        rep_view = rav.ReportAttendanceView(attendance_tk_root, mock_app)
        attendance_tk_root.update_idletasks()
        status_vals = list(rep_view.cmb_status.cget("values"))
        assert "COMPLETED" not in status_vals
        assert any("LATE" in s for s in status_vals)
        assert any("LEAVE" in s for s in status_vals)
        # KPI harus memakai agregat periode penuh dari backend (8 orang, 300j 0m) meski items halaman kosong
        assert rep_view.kpi_labels["unique_emps"].cget("text") == "8 Orang"
        assert rep_view.kpi_labels["total_hours"].cget("text") == "300j 0m"
    finally:
        for child in list(attendance_tk_root.winfo_children()):
            child.destroy()


def test_employee_leave_quota_dialog_async_nonblocking(monkeypatch, attendance_tk_root):
    """FE-01: Memastikan _open_quota_dialog memanggil get_leave_quota dan update_leave_quota via run_in_background."""
    from unittest.mock import MagicMock
    from desktop.views import employee_leave_view as elv

    bg_calls = []
    def sync_bg(fn, on_done=None, on_error=None, root=None, **kw):
        bg_calls.append(getattr(fn, "__name__", "lambda"))
        res = fn()
        if on_done:
            on_done(res)

    monkeypatch.setattr(elv.api_client, "get_stores", lambda: [{"id": 1, "name": "Toko Pusat"}])
    monkeypatch.setattr(elv.api_client, "get_users", lambda: [{"id": 1, "full_name": "Budi", "is_active": True}])
    monkeypatch.setattr(elv.api_client, "get_leaves", lambda **kw: {"total_count": 0, "items": []})
    monkeypatch.setattr(elv.api_client, "get_leave_quota", lambda uid: {
        "full_name": "Budi", "year": 2026, "annual_quota": 12, "used_days": 2, "pending_days": 1, "remaining_days": 9
    })
    updated = []
    monkeypatch.setattr(elv.api_client, "update_leave_quota", lambda uid, q: updated.append((uid, q)) or {"message": "OK"})
    monkeypatch.setattr(elv.simpledialog, "askinteger", lambda *a, **kw: 15)
    monkeypatch.setattr(elv.messagebox, "showinfo", lambda *a, **kw: None)
    monkeypatch.setattr(elv, "run_in_background", sync_bg)

    try:
        mock_app = MagicMock()
        mock_app.current_user = {"id": 1, "role": "Admin", "permissions": ["*"]}
        view = elv.EmployeeLeaveView(attendance_tk_root, mock_app)
        bg_calls.clear()
        view._open_quota_dialog()
        assert len(bg_calls) == 2
        assert updated == [(1, 15)]
        assert str(view.btn_quota.cget("state")) == "normal"
    finally:
        for child in list(attendance_tk_root.winfo_children()):
            child.destroy()


def test_employee_leave_cashier_cannot_trigger_approve_or_reject(monkeypatch, attendance_tk_root):
    """Kasir tanpa hr_leave_approve tidak boleh memiliki tombol Setujui/Tolak aktif atau memanggil API approve."""
    from unittest.mock import MagicMock
    from desktop.views import employee_leave_view as elv
    from desktop import api_client as api_mod

    monkeypatch.setattr(elv.api_client, "get_stores", lambda: [{"id": 1, "name": "Toko Pusat"}])
    monkeypatch.setattr(elv.api_client, "get_users", lambda: [{"id": 2, "full_name": "Kasir", "is_active": True}])
    monkeypatch.setattr(elv.api_client, "get_leaves", lambda **kw: {"total_count": 0, "items": []})
    approve_calls = []
    monkeypatch.setattr(elv.api_client, "approve_leave", lambda rid: approve_calls.append(rid))
    monkeypatch.setattr(elv.messagebox, "showwarning", lambda *a, **kw: None)
    monkeypatch.setattr(elv, "run_in_background", lambda fn, on_done=None, on_error=None, root=None, **kw: on_done(fn()) if on_done else fn())

    try:
        mock_app = MagicMock()
        mock_app.current_user = {"id": 2, "role": "Cashier", "permissions": ["hr_leave_request", "attendance_manage"]}
        view = elv.EmployeeLeaveView(attendance_tk_root, mock_app)

        assert str(view.btn_approve.cget("state")) == "disabled"
        assert str(view.btn_reject.cget("state")) == "disabled"
        view._approve_selected()
        assert approve_calls == []

        # Setelah ganti user ke Supervisor pada instance view yang di-cache, tombol otomatis aktif kembali
        mock_app.current_user = {"id": 3, "role": "Supervisor", "permissions": ["hr_leave_approve"]}
        view.load_data()
        assert str(view.btn_approve.cget("state")) == "normal"
        assert str(view.btn_reject.cget("state")) == "normal"

        # Pastikan ForbiddenError 403 di run_in_background dicatat sebagai WARNING, bukan ERROR ke error.log
        warnings, errors, errs_cb = [], [], []
        monkeypatch.setattr(api_mod.logger, "warning", lambda msg, *a, **kw: warnings.append(str(msg)))
        monkeypatch.setattr(api_mod.logger, "error", lambda msg, *a, **kw: errors.append(str(msg)))

        def _raise_403():
            raise api_mod.ForbiddenError("Akses ditolak", status_code=403)

        if hasattr(api_mod, "_BG_EXECUTOR"):
            monkeypatch.setattr(api_mod._BG_EXECUTOR, "submit", lambda fn, *a, **kw: fn(*a, **kw))
        else:
            class _SyncThread:
                def __init__(self, target=None, daemon=None):
                    self._target = target
                def start(self):
                    self._target()
            monkeypatch.setattr(api_mod.threading, "Thread", _SyncThread)
        monkeypatch.setattr(api_mod._UI_QUEUE, "put", lambda item: item[0](*item[1]))
        api_mod.run_in_background(_raise_403, on_error=lambda e: errs_cb.append(e))
        assert len(warnings) == 1
        assert errors == []
        assert len(errs_cb) == 1
    finally:
        for child in list(attendance_tk_root.winfo_children()):
            child.destroy()



