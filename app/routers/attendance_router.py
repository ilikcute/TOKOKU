"""
⚡ ROUTER HRIS: ABSENSI KARYAWAN, JADWAL SHIFT, CUTI/IZIN, & LEMBUR (SPKL)
=============================================================================
Menyediakan API terpadu SDM ritel:
- Lookup ringkas staf/toko/role tanpa kebocoran data sensitif (staff-options)
- Auto Check-In & Check-Out via Scan QR ID Card (termasuk Shift 3 lintas tengah malam)
- Pencatatan / Koreksi Manual Kehadiran oleh Supervisor & Admin
- Riwayat Kehadiran terpaginasi + agregat KPI periode penuh + Ringkasan Hari Ini
- Manajemen Jadwal Shift & Deteksi Konflik Roster vs Cuti Disetujui
- Pengajuan, Approval, Pembatalan, & Saldo Kuota Cuti/Izin/Sakit (auto-sync Roster & Absensi)
- Pengajuan & Approval Surat Perintah Kerja Lembur (SPKL)
=============================================================================
"""

import io
from datetime import datetime, date, time, timedelta
from typing import List, Optional, Tuple
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, desc, or_, case
import qrcode

from app.database import get_db
from app.models import (
    EmployeeAttendance, AttendanceStatusEnum,
    EmployeeSchedule, EmployeeLeave, EmployeeOvertime,
    LeaveTypeEnum, RequestStatusEnum,
    User, WarehouseStore, Role,
)
from app.schemas import (
    AttendanceScanRequest, AttendanceOut, AttendanceScanResponse,
    AttendanceSummaryOut, PaginatedAttendanceOut, ManualAttendanceSchema,
    ScheduleCreateSchema, ScheduleUpdateSchema, ScheduleOut, PaginatedScheduleOut, ScheduleCopyWeekSchema,
    LeaveCreateSchema, LeaveRejectSchema, LeaveQuotaUpdateSchema, LeaveOut, PaginatedLeaveOut,
    OvertimeCreateSchema, OvertimeOut, PaginatedOvertimeOut,
)
from app.auth import (
    get_current_user, require_permission, get_user_permissions, has_permission,
    enforce_store_access, resolve_scoped_store_id, validate_raster_image_data_uri,
    _is_global_store_actor,
)
from app.utils.timezone import now_wib, today_wib
from app.utils.audit import record_audit_log
from app.logger import get_logger

logger = get_logger("tokoku.server.attendance")
router = APIRouter(prefix="/api/attendance", tags=["Employee Attendance & HRIS"])

MAX_ATTACHMENT_CHARS = 600_000

DEFAULT_SHIFT_PRESETS = [
    {"shift_name": "Shift 1 (Pagi)", "start_time": "07:00:00", "end_time": "15:00:00", "grace_period_minutes": 5, "notes": "Shift operasional pagi"},
    {"shift_name": "Shift 2 (Siang)", "start_time": "14:00:00", "end_time": "22:00:00", "grace_period_minutes": 5, "notes": "Shift operasional sore/malam"},
    {"shift_name": "Shift 3 (Malam)", "start_time": "22:00:00", "end_time": "06:00:00", "grace_period_minutes": 5, "notes": "Shift operasional malam"},
    {"shift_name": "General / Office", "start_time": "08:00:00", "end_time": "17:00:00", "grace_period_minutes": 10, "notes": "Jam kerja staf kantor/administrasi"},
    {"shift_name": "Libur (OFF)", "start_time": "00:00:00", "end_time": "00:00:00", "grace_period_minutes": 0, "notes": "Hari libur terjadwal"},
]

LEAVE_TYPE_LABELS = {
    "ANNUAL_LEAVE": "Cuti Tahunan",
    "PERMIT": "Izin Pribadi",
    "SICK": "Sakit",
    "SPECIAL_LEAVE": "Cuti Khusus",
}

LEAVE_TO_ATT_STATUS = {
    "ANNUAL_LEAVE": AttendanceStatusEnum.LEAVE,
    "SPECIAL_LEAVE": AttendanceStatusEnum.LEAVE,
    "PERMIT": AttendanceStatusEnum.PERMIT,
    "SICK": AttendanceStatusEnum.SICK,
}

_HR_VIEW_PERMS = {"attendance_manage", "hr_leave_approve", "settings_rbac"}
_HR_APPROVE_PERMS = {"hr_leave_approve", "settings_rbac"}


def _user_perm_set(user: User) -> set:
    if user and getattr(user, "role", None) and (getattr(user.role, "name", "") or "").strip().lower() == "admin":
        return {"*"}
    return set(get_user_permissions(user)) if user else set()


def _enforce_target_user_store_access(
    current_user: User,
    target_user: User,
    detail: str = "Akses ditolak: Anda tidak berhak mengakses data karyawan cabang lain!",
) -> None:
    if current_user.id == target_user.id:
        return
    if target_user.warehouse_store_id is None and not _is_global_store_actor(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)
    enforce_store_access(current_user, target_user.warehouse_store_id, detail)


def _is_hr_viewer(user: User) -> bool:
    perms = _user_perm_set(user)
    return "*" in perms or bool(_HR_VIEW_PERMS.intersection(perms))


def _is_hr_approver(user: User) -> bool:
    perms = _user_perm_set(user)
    return "*" in perms or bool(_HR_APPROVE_PERMS.intersection(perms))


def _parse_hhmmss(raw: str) -> time:
    s = str(raw or "").strip()
    if len(s) == 5:
        s = f"{s}:00"
    return datetime.strptime(s, "%H:%M:%S").time()


def _calc_minutes_between(t_start: time, t_end: time) -> int:
    ref = date(2000, 1, 1)
    dt1 = datetime.combine(ref, t_start)
    dt2 = datetime.combine(ref, t_end)
    if dt2 <= dt1:
        dt2 += timedelta(days=1)
    return max(1, int((dt2 - dt1).total_seconds() // 60))


def _validate_attachment_uri(raw: Optional[str]) -> Optional[str]:
    return validate_raster_image_data_uri(raw, max_chars=MAX_ATTACHMENT_CHARS, label="lampiran surat dokter/izin")


def _format_duration(minutes: int) -> str:
    """Format menit menjadi string jam & menit yang mudah dibaca."""
    if not minutes or minutes <= 0:
        return "-"
    hrs = minutes // 60
    mins = minutes % 60
    if hrs > 0 and mins > 0:
        return f"{hrs} Jam {mins} Menit"
    if hrs > 0:
        return f"{hrs} Jam"
    return f"{mins} Menit"


def _format_attendance_out(att: EmployeeAttendance) -> AttendanceOut:
    """Format ORM model EmployeeAttendance menjadi schema AttendanceOut."""
    user = att.user
    store = att.store
    role_name = user.role.name if (user and user.role) else "-"
    store_name = store.name if store else "-"

    return AttendanceOut(
        id=att.id,
        store_id=att.store_id,
        store_name=store_name,
        user_id=att.user_id,
        user_name=user.full_name if user else "-",
        username=user.username if user else "-",
        nik=user.nik if user else None,
        display_nik=user.display_nik if user else "-",
        user_role=role_name,
        attendance_date=att.attendance_date,
        check_in_time=att.check_in_time,
        check_out_time=att.check_out_time,
        work_duration_minutes=att.work_duration_minutes,
        work_duration_display=_format_duration(att.work_duration_minutes),
        status=att.status.value if hasattr(att.status, "value") else str(att.status),
        late_minutes=att.late_minutes if getattr(att, "late_minutes", None) else 0,
        shift_name=getattr(att, "shift_name", None),
        notes=att.notes,
        created_at=att.created_at,
    )


def _format_schedule_out(sch: EmployeeSchedule) -> ScheduleOut:
    """Format ORM model EmployeeSchedule menjadi schema ScheduleOut."""
    user = sch.user
    store = sch.store
    role_name = user.role.name if (user and user.role) else "-"
    store_name = store.name if store else "-"

    return ScheduleOut(
        id=sch.id,
        store_id=sch.store_id,
        store_name=store_name,
        user_id=sch.user_id,
        nik=user.nik if user else None,
        display_nik=user.display_nik if user else "-",
        user_name=user.full_name if user else "-",
        username=user.username if user else "-",
        user_role=role_name,
        schedule_date=sch.schedule_date,
        schedule_date_display=sch.schedule_date.strftime("%d-%m-%Y") if sch.schedule_date else "-",
        shift_name=sch.shift_name,
        start_time=sch.start_time,
        end_time=sch.end_time,
        grace_period_minutes=sch.grace_period_minutes,
        notes=sch.notes,
        leave_id=getattr(sch, "leave_id", None),
        created_at=sch.created_at,
    )


def _format_leave_out(lv: EmployeeLeave) -> LeaveOut:
    user = lv.user
    store = lv.store
    approver = lv.approver
    lt_val = lv.leave_type.value if hasattr(lv.leave_type, "value") else str(lv.leave_type)
    st_val = lv.status.value if hasattr(lv.status, "value") else str(lv.status)
    return LeaveOut(
        id=lv.id,
        store_id=lv.store_id,
        store_name=store.name if store else "-",
        user_id=lv.user_id,
        nik=user.nik if user else None,
        display_nik=user.display_nik if user else "-",
        user_name=user.full_name if user else "-",
        user_role=user.role.name if (user and user.role) else "-",
        leave_type=lt_val,
        leave_type_label=LEAVE_TYPE_LABELS.get(lt_val, lt_val),
        start_date=lv.start_date,
        end_date=lv.end_date,
        total_days=lv.total_days,
        reason=lv.reason,
        has_attachment=bool(lv.attachment),
        attachment=lv.attachment,
        status=st_val,
        approved_by=lv.approved_by,
        approved_by_name=approver.full_name if approver else None,
        approved_at=lv.approved_at,
        rejection_reason=lv.rejection_reason,
        created_at=lv.created_at,
    )


def _format_overtime_out(ot: EmployeeOvertime) -> OvertimeOut:
    user = ot.user
    store = ot.store
    approver = ot.approver
    st_val = ot.status.value if hasattr(ot.status, "value") else str(ot.status)
    return OvertimeOut(
        id=ot.id,
        store_id=ot.store_id,
        store_name=store.name if store else "-",
        user_id=ot.user_id,
        nik=user.nik if user else None,
        display_nik=user.display_nik if user else "-",
        user_name=user.full_name if user else "-",
        user_role=user.role.name if (user and user.role) else "-",
        overtime_date=ot.overtime_date,
        start_time=ot.start_time,
        end_time=ot.end_time,
        planned_minutes=ot.planned_minutes,
        planned_duration_display=_format_duration(ot.planned_minutes),
        reason=ot.reason,
        status=st_val,
        approved_by=ot.approved_by,
        approved_by_name=approver.full_name if approver else None,
        approved_at=ot.approved_at,
        rejection_reason=ot.rejection_reason,
        created_at=ot.created_at,
    )


@router.get("/staff-options")
def get_hr_staff_options(
    include_photo: bool = False,
    current_user: User = Depends(require_permission([
        "attendance_manage", "hr_leave_request", "hr_leave_approve",
        "settings_rbac"
    ])),
    db: Session = Depends(get_db),
):
    """Lookup aman toko, bagian/role, & daftar staf aktif untuk modul HRIS tanpa data password/lockout."""
    scoped_store_id = resolve_scoped_store_id(current_user, None)
    stores_q = db.query(WarehouseStore).order_by(WarehouseStore.id.asc())
    users_q = (
        db.query(User)
        .options(joinedload(User.role), joinedload(User.store))
        .order_by(User.id.asc())
    )
    if scoped_store_id is not None:
        stores_q = stores_q.filter(WarehouseStore.id == scoped_store_id)
        users_q = users_q.filter(User.warehouse_store_id == scoped_store_id)
    if not _is_hr_viewer(current_user):
        users_q = users_q.filter(User.id == current_user.id)
    stores = stores_q.all()
    roles = db.query(Role).order_by(Role.id.asc()).all()
    users = users_q.all()
    return {
        "stores": [{"id": s.id, "code": s.code, "name": s.name, "logo": s.logo} for s in stores],
        "roles": [{"id": r.id, "name": r.name} for r in roles],
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "nik": u.nik,
                "display_nik": u.display_nik,
                "full_name": u.full_name,
                "photo": u.photo if include_photo else None,
                "has_photo": bool(u.photo),
                "role_id": u.role_id,
                "role_name": u.role.name if u.role else "-",
                "store_id": u.warehouse_store_id,
                "store_name": u.store.name if u.store else "Semua Cabang",
                "annual_leave_quota": getattr(u, "annual_leave_quota", 12) or 12,
                "is_active": bool(u.is_active),
            }
            for u in users
        ],
    }


def _resolve_user_from_scan(db: Session, raw_scan: str, check_active: bool = True) -> User:
    clean_text = raw_scan.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Data scan ID card kosong.")

    user = None
    upper = clean_text.upper()
    if upper.startswith("TOKOKU:EMP:") or upper.startswith("TOKOKU:USER:"):
        parts = clean_text.split(":")
        if len(parts) >= 3 and parts[-1].isdigit():
            user = db.query(User).filter(User.id == int(parts[-1])).first()
    elif upper.startswith("TOKOKU:NIK:"):
        parts = clean_text.split(":")
        if len(parts) >= 3 and parts[-1].isdigit():
            user = db.query(User).filter(User.nik == int(parts[-1])).first()

    if not user and clean_text.isdigit():
        val = int(clean_text)
        if val >= 10000000:
            user = db.query(User).filter(User.nik == val).first()
        if not user:
            user = db.query(User).filter(User.id == val).first()

    if not user:
        user = db.query(User).filter(
            or_(
                func.lower(User.username) == clean_text.lower(),
                User.nik == int(clean_text) if clean_text.isdigit() else False,
            )
        ).first()

    if not user:
        user = db.query(User).filter(func.lower(User.full_name) == clean_text.lower()).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail=f"Karyawan dengan identitas ID Card '{clean_text}' tidak ditemukan dalam database."
        )

    if check_active and not user.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Akun karyawan '{user.full_name}' berstatus NONAKTIF. Hubungi Administrator."
        )

    return user


def _find_open_overnight_attendance(db: Session, user_id: int, today: date, now_naive: datetime) -> Optional[EmployeeAttendance]:
    """Deteksi absen masuk Shift Malam kemarin yang belum check-out agar scan pagi mencatat pulang kemarin."""
    yesterday = today - timedelta(days=1)
    yest_att = db.query(EmployeeAttendance).filter(
        EmployeeAttendance.user_id == user_id,
        EmployeeAttendance.attendance_date == yesterday,
        EmployeeAttendance.check_in_time.isnot(None),
        EmployeeAttendance.check_out_time.is_(None),
    ).first()
    if not yest_att:
        return None
    cin = yest_att.check_in_time.replace(tzinfo=None) if yest_att.check_in_time.tzinfo else yest_att.check_in_time
    elapsed = now_naive - cin
    if elapsed < timedelta(0) or elapsed > timedelta(hours=16):
        return None
    yest_sch = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.user_id == user_id,
        EmployeeSchedule.schedule_date == yesterday,
    ).first()
    is_overnight_sch = bool(yest_sch and yest_sch.end_time < yest_sch.start_time and yest_sch.start_time != "00:00:00")
    if is_overnight_sch or (cin.hour >= 18 and now_naive.hour < 12):
        return yest_att
    return None


@router.post("/scan", response_model=AttendanceScanResponse)
def scan_employee_attendance(
    payload: AttendanceScanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Scan QR Code ID Card Karyawan untuk absensi otomatis (Check-In / Check-Out),
    termasuk Shift Malam lintas tengah malam & proteksi duplikasi/status Cuti-Izin.
    """
    user = _resolve_user_from_scan(db, payload.qr_code_or_id, check_active=False)
    if user.id != current_user.id:
        role_l = (current_user.role.name if current_user.role else "").strip().lower()
        is_kiosk_or_hr = _is_hr_viewer(current_user) or _is_hr_approver(current_user) or role_l in ("admin", "supervisor")
        if not is_kiosk_or_hr:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses ditolak: Anda hanya dapat mencatat absensi untuk akun Anda sendiri!"
            )
        _enforce_target_user_store_access(
            current_user, user,
            "Akses ditolak: Anda tidak dapat mencatat absensi staf cabang lain!"
        )

    if not user.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Akun karyawan '{user.full_name}' berstatus NONAKTIF. Hubungi Administrator."
        )

    scoped_req_store = resolve_scoped_store_id(current_user, payload.store_id)
    store_id = scoped_req_store or user.warehouse_store_id or current_user.warehouse_store_id or 1
    enforce_store_access(current_user, store_id, "Akses ditolak: Anda tidak dapat mencatat absensi di cabang lain!")
    today = today_wib()
    now = now_wib()
    now_naive = now.replace(tzinfo=None) if now.tzinfo else now

    att = db.query(EmployeeAttendance).filter(
        EmployeeAttendance.user_id == user.id,
        EmployeeAttendance.attendance_date == today
    ).first()

    # Cek Shift 3 (Malam) yang check-in kemarin malam dan baru pulang pagi hari ini
    if att is None:
        att = _find_open_overnight_attendance(db, user.id, today, now_naive)

    # Jika hari ini sudah tercatat CUTI / IZIN / SAKIT resmi tanpa jam masuk, tolak scan kiosk
    if att is not None and att.check_in_time is None:
        st_val = att.status.value if hasattr(att.status, "value") else str(att.status)
        if st_val in ("LEAVE", "PERMIT", "SICK"):
            raise HTTPException(
                status_code=400,
                detail=f"Karyawan '{user.full_name}' tercatat sedang {st_val} resmi hari ini. Hubungi Supervisor jika masuk bertugas."
            )

    if not att:
        schedule = db.query(EmployeeSchedule).filter(
            EmployeeSchedule.user_id == user.id,
            EmployeeSchedule.schedule_date == today
        ).first()

        shift_name = None
        late_minutes = 0
        is_late = False

        if schedule:
            shift_name = schedule.shift_name
            try:
                sched_time = _parse_hhmmss(schedule.start_time)
            except Exception:
                sched_time = time(7, 0, 0)

            sched_start_dt = datetime.combine(today, sched_time)
            grace_dt = sched_start_dt + timedelta(minutes=schedule.grace_period_minutes)

            if schedule.shift_name.upper().startswith("LIBUR") or schedule.start_time == "00:00:00":
                status_enum = AttendanceStatusEnum.OVERTIME
                status_note = f"Masuk di Hari Libur ({schedule.shift_name})"
            elif now_naive > grace_dt:
                is_late = True
                late_minutes = max(1, int((now_naive - sched_start_dt).total_seconds() / 60))
                status_enum = AttendanceStatusEnum.LATE
                status_note = f"Terlambat {late_minutes} Menit (Jadwal {schedule.shift_name} jam {schedule.start_time[:5]})"
            else:
                status_enum = AttendanceStatusEnum.PRESENT
                status_note = f"Tepat Waktu (Jadwal {schedule.shift_name})"
        else:
            shift_name = "Shift Default"
            default_start_dt = datetime.combine(today, time(8, 0, 0))
            is_late = (now.hour > 8 or (now.hour == 8 and now.minute > 30))
            if is_late:
                late_minutes = max(1, int((now_naive - default_start_dt).total_seconds() / 60))
                status_enum = AttendanceStatusEnum.LATE
                status_note = f"Terlambat {late_minutes} Menit (Batas 08:30)"
            else:
                status_enum = AttendanceStatusEnum.PRESENT
                status_note = "Tepat Waktu (Shift Default)"

        att = EmployeeAttendance(
            store_id=store_id,
            user_id=user.id,
            attendance_date=today,
            check_in_time=now_naive,
            check_out_time=None,
            work_duration_minutes=0,
            status=status_enum,
            late_minutes=late_minutes,
            shift_name=shift_name,
            notes=payload.notes or status_note,
        )
        try:
            db.add(att)
            db.commit()
            db.refresh(att)
        except IntegrityError:
            db.rollback()
            existing = db.query(EmployeeAttendance).filter(
                EmployeeAttendance.user_id == user.id,
                EmployeeAttendance.attendance_date == today
            ).first()
            if not existing:
                raise
            return AttendanceScanResponse(
                action="ALREADY_COMPLETED",
                message=f"Scan ganda terdeteksi untuk {user.full_name}. Data kehadiran hari ini sudah tercatat.",
                attendance=_format_attendance_out(existing),
            )

        time_str = now.strftime("%H:%M:%S")
        late_badge = f" (Terlambat {late_minutes} Mnt)" if is_late else " (Tepat Waktu)"
        shift_badge = f" [{shift_name}]" if shift_name else ""
        return AttendanceScanResponse(
            action="CHECK_IN",
            message=f"Selamat Datang, {user.full_name}! Absen MASUK berhasil dicatat pukul {time_str} WIB{shift_badge}{late_badge}.",
            attendance=_format_attendance_out(att),
        )

    if att.check_out_time is None:
        duration_minutes = 0
        if att.check_in_time:
            check_in_naive = att.check_in_time.replace(tzinfo=None) if att.check_in_time.tzinfo else att.check_in_time
            duration_minutes = max(0, int((now_naive - check_in_naive).total_seconds() / 60))

        att.check_out_time = now_naive
        att.work_duration_minutes = duration_minutes
        if payload.notes:
            att.notes = f"{att.notes}; {payload.notes}" if att.notes else payload.notes

        db.commit()
        db.refresh(att)

        time_str = now.strftime("%H:%M:%S")
        duration_str = _format_duration(duration_minutes)
        return AttendanceScanResponse(
            action="CHECK_OUT",
            message=f"Sampai Jumpa, {user.full_name}! Absen PULANG berhasil dicatat pukul {time_str} WIB. Total Jam Kerja: {duration_str}.",
            attendance=_format_attendance_out(att),
        )

    in_str = att.check_in_time.strftime("%H:%M") if att.check_in_time else "-"
    out_str = att.check_out_time.strftime("%H:%M") if att.check_out_time else "-"
    duration_str = _format_duration(att.work_duration_minutes)
    return AttendanceScanResponse(
        action="ALREADY_COMPLETED",
        message=f"Karyawan {user.full_name} sudah menyelesaikan absensi hari ini (Masuk: {in_str}, Pulang: {out_str}, Total: {duration_str}).",
        attendance=_format_attendance_out(att),
    )


@router.post("/manual", response_model=AttendanceOut)
def upsert_manual_attendance(
    payload: ManualAttendanceSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    """Pencatatan atau koreksi absensi manual karyawan oleh Supervisor / Admin."""
    user = db.query(User).filter(User.id == payload.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan.")
    _enforce_target_user_store_access(current_user, user, "Akses ditolak: Anda hanya dapat mengoreksi absensi staf cabang Anda sendiri!")

    try:
        status_enum = AttendanceStatusEnum(payload.status.strip().upper())
    except ValueError as exc:
        valid = ", ".join(s.value for s in AttendanceStatusEnum)
        raise HTTPException(status_code=400, detail=f"Status absensi tidak valid. Pilihan: {valid}") from exc

    scoped_req_store = resolve_scoped_store_id(current_user, payload.store_id)
    store_id = scoped_req_store or user.warehouse_store_id or current_user.warehouse_store_id or 1
    enforce_store_access(current_user, store_id)
    att = db.query(EmployeeAttendance).filter(
        EmployeeAttendance.user_id == user.id,
        EmployeeAttendance.attendance_date == payload.attendance_date,
    ).first()

    cin_dt = None
    cout_dt = None
    duration_minutes = 0
    if payload.check_in_time and payload.check_in_time.strip():
        try:
            t_in = _parse_hhmmss(payload.check_in_time)
            cin_dt = datetime.combine(payload.attendance_date, t_in)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Format Jam Masuk harus HH:MM atau HH:MM:SS.") from exc

    ref_in = cin_dt or (att.check_in_time.replace(tzinfo=None) if (att and att.check_in_time) else None)
    if payload.check_out_time and payload.check_out_time.strip():
        try:
            t_out = _parse_hhmmss(payload.check_out_time)
            cout_dt = datetime.combine(payload.attendance_date, t_out)
            if ref_in and cout_dt <= ref_in:
                cout_dt += timedelta(days=1)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Format Jam Pulang harus HH:MM atau HH:MM:SS.") from exc

    if cin_dt and cout_dt:
        duration_minutes = max(0, int((cout_dt - cin_dt).total_seconds() // 60))

    note_prefix = f"[Koreksi Manual oleh {current_user.full_name}]"
    final_note = f"{note_prefix} {payload.notes.strip()}" if payload.notes and payload.notes.strip() else note_prefix

    if att:
        att.store_id = store_id
        att.status = status_enum
        non_present = status_enum in (
            AttendanceStatusEnum.ABSENT,
            AttendanceStatusEnum.SICK,
            AttendanceStatusEnum.LEAVE,
            AttendanceStatusEnum.PERMIT,
        )
        att.check_in_time = cin_dt if cin_dt is not None else (None if non_present else att.check_in_time)
        att.check_out_time = cout_dt if cout_dt is not None else (None if non_present else att.check_out_time)
        if att.check_in_time and att.check_out_time:
            c_in = att.check_in_time.replace(tzinfo=None) if att.check_in_time.tzinfo else att.check_in_time
            c_out = att.check_out_time.replace(tzinfo=None) if att.check_out_time.tzinfo else att.check_out_time
            att.work_duration_minutes = max(0, int((c_out - c_in).total_seconds() // 60))
        elif non_present:
            att.work_duration_minutes = 0
        att.late_minutes = max(0, int(payload.late_minutes or 0))
        if payload.shift_name is not None:
            att.shift_name = payload.shift_name
        att.notes = final_note
    else:
        att = EmployeeAttendance(
            store_id=store_id,
            user_id=user.id,
            attendance_date=payload.attendance_date,
            check_in_time=cin_dt,
            check_out_time=cout_dt,
            work_duration_minutes=duration_minutes,
            status=status_enum,
            late_minutes=max(0, int(payload.late_minutes or 0)),
            shift_name=payload.shift_name or "Manual",
            notes=final_note,
        )
        db.add(att)
        db.flush()

    record_audit_log(
        db, current_user, "ATTENDANCE_MANUAL_UPSERT", "employee_attendance", att.id,
        f"Koreksi absensi '{user.username}' tgl {payload.attendance_date} -> {status_enum.value}",
        store_id=store_id,
    )
    db.commit()
    db.refresh(att)
    return _format_attendance_out(att)


@router.get("/history", response_model=PaginatedAttendanceOut)
def get_attendance_history(
    store_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    user_id: Optional[int] = None,
    role_id: Optional[int] = None,
    status: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=5000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Riwayat absensi terpaginasi lengkap dengan agregat KPI seluruh periode filter."""
    if store_id is not None:
        store_id = resolve_scoped_store_id(current_user, store_id)
    else:
        store_id = resolve_scoped_store_id(current_user, None)
    query = db.query(EmployeeAttendance).join(User, EmployeeAttendance.user_id == User.id)

    if not _is_hr_viewer(current_user):
        query = query.filter(EmployeeAttendance.user_id == current_user.id)
    elif user_id:
        query = query.filter(EmployeeAttendance.user_id == user_id)

    if store_id:
        query = query.filter(EmployeeAttendance.store_id == store_id)
    if start_date:
        query = query.filter(EmployeeAttendance.attendance_date >= start_date)
    if end_date:
        query = query.filter(EmployeeAttendance.attendance_date <= end_date)
    if role_id:
        query = query.filter(User.role_id == role_id)
    if status and status.upper() != "SEMUA":
        st_code = status.strip().split()[0].upper()
        query = query.filter(EmployeeAttendance.status == st_code)
    if search:
        search_kw = f"%{search.strip()}%"
        or_conds = [
            User.full_name.ilike(search_kw),
            User.username.ilike(search_kw),
            EmployeeAttendance.notes.ilike(search_kw)
        ]
        if search.strip().isdigit():
            or_conds.append(User.nik == int(search.strip()))
        query = query.filter(or_(*or_conds))

    agg = query.with_entities(
        func.count(EmployeeAttendance.id),
        func.count(func.distinct(EmployeeAttendance.user_id)),
        func.coalesce(func.sum(EmployeeAttendance.work_duration_minutes), 0),
        func.coalesce(func.sum(case((EmployeeAttendance.status == AttendanceStatusEnum.LATE, 1), else_=0)), 0),
        func.coalesce(func.sum(case((EmployeeAttendance.status.in_([
            AttendanceStatusEnum.LEAVE, AttendanceStatusEnum.PERMIT, AttendanceStatusEnum.SICK
        ]), 1), else_=0)), 0),
    ).first()

    total_count = int(agg[0] or 0) if agg else 0
    unique_users = int(agg[1] or 0) if agg else 0
    total_work_minutes = int(agg[2] or 0) if agg else 0
    late_count = int(agg[3] or 0) if agg else 0
    leave_count = int(agg[4] or 0) if agg else 0

    total_pages = max(1, (total_count + limit - 1) // limit)
    offset = (page - 1) * limit

    records = (
        query.options(
            joinedload(EmployeeAttendance.user).joinedload(User.role),
            joinedload(EmployeeAttendance.store),
        )
        .order_by(desc(EmployeeAttendance.attendance_date), desc(EmployeeAttendance.check_in_time))
        .offset(offset)
        .limit(limit)
        .all()
    )

    return PaginatedAttendanceOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        items=[_format_attendance_out(r) for r in records],
        summary={
            "unique_users": unique_users,
            "total_work_minutes": total_work_minutes,
            "avg_work_minutes": (total_work_minutes // total_count) if total_count > 0 else 0,
            "late_count": late_count,
            "leave_count": leave_count,
        },
    )


@router.get("/today-summary", response_model=AttendanceSummaryOut)
def get_today_attendance_summary(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Menghitung ringkasan KPI kehadiran staf hari ini secara akurat (hadir vs cuti/izin vs belum hadir)."""
    if not _is_hr_viewer(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Anda tidak memiliki izin melihat ringkasan kehadiran seluruh staf."
        )
    store_id = resolve_scoped_store_id(current_user, store_id)
    today = today_wib()

    staff_query = db.query(User).filter(User.is_active == True)
    if store_id:
        staff_query = staff_query.filter(User.warehouse_store_id == store_id)
    total_staff = staff_query.count()

    att_query = db.query(EmployeeAttendance).filter(EmployeeAttendance.attendance_date == today)
    if store_id:
        att_query = att_query.filter(EmployeeAttendance.store_id == store_id)
    attendances = att_query.all()

    present_statuses = {
        AttendanceStatusEnum.PRESENT, AttendanceStatusEnum.LATE,
        AttendanceStatusEnum.HALF_DAY, AttendanceStatusEnum.OVERTIME,
    }
    leave_statuses = {
        AttendanceStatusEnum.LEAVE, AttendanceStatusEnum.PERMIT, AttendanceStatusEnum.SICK,
    }

    total_present = sum(1 for a in attendances if a.status in present_statuses or a.check_in_time is not None)
    total_checked_out = sum(1 for a in attendances if a.check_out_time is not None)
    total_late = sum(1 for a in attendances if a.status == AttendanceStatusEnum.LATE)
    total_on_leave = sum(1 for a in attendances if a.status in leave_statuses and a.check_in_time is None)
    total_absent = max(0, total_staff - total_present - total_on_leave)

    return AttendanceSummaryOut(
        attendance_date=today,
        total_staff=total_staff,
        total_present=total_present,
        total_checked_out=total_checked_out,
        total_late=total_late,
        total_absent=total_absent,
        total_on_leave=total_on_leave,
    )


@router.get("/qr-code/{user_id}")
def generate_user_qr_code(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Menghasilkan file gambar QR Code PNG yang memuat identitas ID Card Karyawan."""
    if not _is_hr_viewer(current_user) and current_user.id != user_id:
        raise HTTPException(status_code=403, detail="Akses ditolak untuk melihat QR karyawan lain.")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan.")
    if current_user.id != user.id:
        _enforce_target_user_store_access(current_user, user)

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(f"TOKOKU:EMP:{user.id}")
    qr.make(fit=True)

    img = qr.make_image(fill_color="#0f766e", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return Response(content=buf.getvalue(), media_type="image/png")


# =============================================================================
# JADWAL KERJA & SHIFT ROSTER ENDPOINTS
# =============================================================================

@router.get("/shifts/presets")
def get_shift_presets(current_user: User = Depends(get_current_user)):
    """Mengembalikan daftar preset template shift operasional ritel."""
    return DEFAULT_SHIFT_PRESETS


@router.get("/schedules/conflicts")
def get_schedule_conflicts(
    start_date: date,
    end_date: date,
    store_id: Optional[int] = None,
    days_of_week: Optional[str] = None,
    current_user: User = Depends(require_permission(["attendance_manage", "hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    """Mengembalikan daftar ID karyawan yang sudah memiliki jadwal atau cuti disetujui pada rentang tanggal."""
    if end_date < start_date:
        return {"scheduled_user_ids": [], "leave_user_ids": []}
    store_id = resolve_scoped_store_id(current_user, store_id)

    allowed_days = None
    if days_of_week:
        allowed_days = {int(x) for x in days_of_week.split(",") if x.strip().isdigit()}

    sch_q = db.query(EmployeeSchedule.user_id, EmployeeSchedule.schedule_date).filter(
        EmployeeSchedule.schedule_date >= start_date,
        EmployeeSchedule.schedule_date <= end_date,
    )
    if store_id:
        sch_q = sch_q.filter(EmployeeSchedule.store_id == store_id)
    scheduled_ids = {
        uid for uid, dt_val in sch_q.all()
        if allowed_days is None or dt_val.weekday() in allowed_days
    }

    leave_q = db.query(EmployeeLeave.user_id, EmployeeLeave.start_date, EmployeeLeave.end_date).filter(
        EmployeeLeave.status == RequestStatusEnum.APPROVED,
        EmployeeLeave.start_date <= end_date,
        EmployeeLeave.end_date >= start_date,
    )
    if store_id:
        leave_q = leave_q.filter(EmployeeLeave.store_id == store_id)
    leave_ids = set()
    for uid, l_start, l_end in leave_q.all():
        curr = max(start_date, l_start)
        lim = min(end_date, l_end)
        while curr <= lim:
            if allowed_days is None or curr.weekday() in allowed_days:
                leave_ids.add(uid)
                break
            curr += timedelta(days=1)

    return {"scheduled_user_ids": sorted(scheduled_ids), "leave_user_ids": sorted(leave_ids)}


@router.get("/schedules", response_model=PaginatedScheduleOut)
def get_schedules(
    store_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    user_id: Optional[int] = None,
    shift_name: Optional[str] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=5000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Mengambil daftar jadwal kerja karyawan terpaginasi dengan filter."""
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(EmployeeSchedule).join(User, EmployeeSchedule.user_id == User.id)

    if not _is_hr_viewer(current_user):
        query = query.filter(EmployeeSchedule.user_id == current_user.id)
    elif user_id:
        query = query.filter(EmployeeSchedule.user_id == user_id)

    if store_id:
        query = query.filter(EmployeeSchedule.store_id == store_id)
    if start_date:
        query = query.filter(EmployeeSchedule.schedule_date >= start_date)
    if end_date:
        query = query.filter(EmployeeSchedule.schedule_date <= end_date)
    if shift_name and shift_name.upper() != "SEMUA":
        query = query.filter(EmployeeSchedule.shift_name == shift_name)
    if search:
        search_kw = f"%{search.strip()}%"
        or_conds = [
            User.full_name.ilike(search_kw),
            User.username.ilike(search_kw),
            EmployeeSchedule.notes.ilike(search_kw),
            EmployeeSchedule.shift_name.ilike(search_kw)
        ]
        if search.strip().isdigit():
            or_conds.append(User.nik == int(search.strip()))
        query = query.filter(or_(*or_conds))

    total_count = query.count()
    total_pages = max(1, (total_count + limit - 1) // limit)
    offset = (page - 1) * limit

    records = (
        query.options(
            joinedload(EmployeeSchedule.user).joinedload(User.role),
            joinedload(EmployeeSchedule.store),
        )
        .order_by(desc(EmployeeSchedule.schedule_date), EmployeeSchedule.shift_name, User.full_name)
        .offset(offset)
        .limit(limit)
        .all()
    )

    return PaginatedScheduleOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        items=[_format_schedule_out(r) for r in records],
    )


def _raise_schedule_conflict(conflicts, date_fn, action_label: str, suffix: str = "Hanya dapat dilakukan Edit pada tabel jadwal."):
    if not conflicts:
        return
    samples = []
    for c in conflicts[:5]:
        u_name = c.user.full_name if getattr(c, "user", None) else f"User #{c.user_id}"
        samples.append(f"{u_name} ({date_fn(c).strftime('%d/%m/%Y')})")
    extra = f" dan {len(conflicts) - 5} jadwal lainnya" if len(conflicts) > 5 else ""
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            f"Tidak dapat {action_label} karena terdapat {len(conflicts)} jadwal karyawan "
            f"yang sudah tersetting pada tanggal tersebut: {', '.join(samples)}{extra}. "
            f"{suffix}"
        ),
    )


def _check_approved_leave_conflicts(db: Session, user_ids: List[int], target_dates: List[date], action_label: str):
    if not user_ids or not target_dates:
        return
    min_d, max_d = min(target_dates), max(target_dates)
    target_set = set(target_dates)
    leaves = (
        db.query(EmployeeLeave)
        .options(joinedload(EmployeeLeave.user))
        .filter(
            EmployeeLeave.user_id.in_(user_ids),
            EmployeeLeave.status == RequestStatusEnum.APPROVED,
            EmployeeLeave.start_date <= max_d,
            EmployeeLeave.end_date >= min_d,
        )
        .all()
    )
    hits = []
    for lv in leaves:
        curr = max(min_d, lv.start_date)
        lim = min(max_d, lv.end_date)
        while curr <= lim:
            if curr in target_set:
                u_name = lv.user.full_name if lv.user else f"User #{lv.user_id}"
                hits.append(f"{u_name} ({curr.strftime('%d/%m/%Y')})")
            curr += timedelta(days=1)
    if hits:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Tidak dapat {action_label} karena karyawan sedang Cuti/Izin resmi disetujui pada tanggal: {', '.join(hits[:5])}.",
        )


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
def create_batch_schedules(
    payload: ScheduleCreateSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    """
    Membuat jadwal kerja batch untuk banyak staf dan rentang tanggal.
    Menolak setting ulang jika kombinasi karyawan + tanggal sudah pernah terjadwal atau sedang cuti resmi.
    """
    enforce_store_access(current_user, payload.store_id)
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Tanggal akhir tidak boleh lebih awal dari tanggal mulai.")
    if (payload.end_date - payload.start_date).days > 366:
        raise HTTPException(status_code=400, detail="Rentang penjadwalan batch maksimal 366 hari.")
    unique_user_ids = list(dict.fromkeys(payload.user_ids or []))
    if not unique_user_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal 1 karyawan untuk dibuatkan jadwal.")

    target_users = db.query(User).filter(User.id.in_(unique_user_ids)).all()
    if len(target_users) != len(unique_user_ids):
        raise HTTPException(status_code=404, detail="Satu atau lebih karyawan yang dipilih tidak ditemukan.")
    for tu in target_users:
        if not tu.is_active:
            raise HTTPException(status_code=400, detail=f"Karyawan '{tu.full_name}' berstatus nonaktif.")
        if tu.warehouse_store_id is None:
            _enforce_target_user_store_access(
                current_user, tu,
                "Akses ditolak: Anda tidak berhak menjadwalkan akun pusat/lintas cabang."
            )
        elif int(tu.warehouse_store_id) != int(payload.store_id):
            raise HTTPException(
                status_code=403,
                detail=f"Akses ditolak: Karyawan '{tu.full_name}' terdaftar di cabang lain.",
            )

    curr_date = payload.start_date
    target_dates = []
    while curr_date <= payload.end_date:
        if payload.days_of_week is None or curr_date.weekday() in payload.days_of_week:
            target_dates.append(curr_date)
        curr_date += timedelta(days=1)

    if not target_dates:
        raise HTTPException(status_code=400, detail="Tidak ada tanggal yang cocok dengan hari kerja yang dipilih.")

    existing = (
        db.query(EmployeeSchedule)
        .options(joinedload(EmployeeSchedule.user))
        .filter(
            EmployeeSchedule.user_id.in_(unique_user_ids),
            EmployeeSchedule.schedule_date.in_(target_dates),
        )
        .order_by(EmployeeSchedule.schedule_date.asc())
        .all()
    )
    _raise_schedule_conflict(existing, lambda ex: ex.schedule_date, "menyetting ulang jadwal")
    _check_approved_leave_conflicts(db, unique_user_ids, target_dates, "membuat jadwal kerja")

    created_count = 0
    now_dt = now_wib().replace(tzinfo=None)

    for uid in unique_user_ids:
        for sdate in target_dates:
            db.add(EmployeeSchedule(
                store_id=payload.store_id,
                user_id=uid,
                schedule_date=sdate,
                shift_name=payload.shift_name,
                start_time=payload.start_time,
                end_time=payload.end_time,
                grace_period_minutes=payload.grace_period_minutes,
                notes=payload.notes,
                created_at=now_dt,
                updated_at=now_dt
            ))
            created_count += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Jadwal kerja bentrok dengan entri paralel lain. Muat ulang jadwal.") from exc
    return {
        "success": True,
        "message": f"Berhasil menjadwalkan {created_count} shift kerja karyawan.",
        "count": created_count
    }


@router.post("/schedules/copy-week")
def copy_week_schedules(
    payload: ScheduleCopyWeekSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    """Menyalin jadwal kerja 7 hari dari minggu sumber ke minggu tujuan."""
    eff_store_id = resolve_scoped_store_id(current_user, payload.store_id)
    source_end = payload.source_start_date + timedelta(days=6)
    query = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.schedule_date >= payload.source_start_date,
        EmployeeSchedule.schedule_date <= source_end,
        EmployeeSchedule.leave_id.is_(None),
    )
    if eff_store_id:
        query = query.filter(EmployeeSchedule.store_id == eff_store_id)

    source_records = query.all()
    if not source_records:
        raise HTTPException(status_code=404, detail="Tidak ada data jadwal kerja pada minggu sumber untuk disalin.")

    day_diff = (payload.target_start_date - payload.source_start_date).days
    target_user_ids = list({src.user_id for src in source_records})
    target_dates = list({src.schedule_date + timedelta(days=day_diff) for src in source_records})

    existing_targets = (
        db.query(EmployeeSchedule)
        .options(joinedload(EmployeeSchedule.user))
        .filter(
            EmployeeSchedule.user_id.in_(target_user_ids),
            EmployeeSchedule.schedule_date.in_(target_dates),
        )
        .all()
    )
    existing_keys = {(e.user_id, e.schedule_date) for e in existing_targets}
    conflicts = [s for s in source_records if (s.user_id, s.schedule_date + timedelta(days=day_diff)) in existing_keys]
    _raise_schedule_conflict(conflicts, lambda s: s.schedule_date + timedelta(days=day_diff), "menyalin roster")
    _check_approved_leave_conflicts(db, target_user_ids, target_dates, "menyalin roster")

    copied_count = 0
    now_dt = now_wib().replace(tzinfo=None)

    for src in source_records:
        new_date = src.schedule_date + timedelta(days=day_diff)
        db.add(EmployeeSchedule(
            store_id=src.store_id,
            user_id=src.user_id,
            schedule_date=new_date,
            shift_name=src.shift_name,
            start_time=src.start_time,
            end_time=src.end_time,
            grace_period_minutes=src.grace_period_minutes,
            notes=src.notes,
            created_at=now_dt,
            updated_at=now_dt
        ))
        copied_count += 1

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Salin jadwal bentrok dengan entri paralel lain. Muat ulang jadwal.") from exc
    return {
        "success": True,
        "message": f"Berhasil menyalin {copied_count} jadwal kerja ke minggu baru.",
        "count": copied_count
    }


@router.put("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdateSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    """Mengedit detail jadwal kerja karyawan yang sudah ada (karyawan & tanggal tetap)."""
    sch = db.query(EmployeeSchedule).filter(EmployeeSchedule.id == schedule_id).first()
    if not sch:
        raise HTTPException(status_code=404, detail="Jadwal kerja tidak ditemukan.")
    enforce_store_access(current_user, sch.store_id)
    if payload.store_id is not None:
        enforce_store_access(current_user, payload.store_id)
    if getattr(sch, "leave_id", None) is not None:
        raise HTTPException(
            status_code=409,
            detail="Jadwal tanggal ini terkunci oleh Cuti/Izin disetujui. Batalkan pengajuan cuti terkait terlebih dahulu.",
        )

    fields_set = getattr(payload, "model_fields_set", getattr(payload, "__fields_set__", set()))
    if payload.store_id is not None:
        sch.store_id = payload.store_id
    if payload.shift_name is not None:
        sch.shift_name = payload.shift_name
    if payload.start_time is not None:
        sch.start_time = payload.start_time
    if payload.end_time is not None:
        sch.end_time = payload.end_time
    if payload.grace_period_minutes is not None:
        sch.grace_period_minutes = payload.grace_period_minutes
    if "notes" in fields_set:
        sch.notes = payload.notes

    sch.updated_at = now_wib().replace(tzinfo=None)
    db.commit()
    db.refresh(sch)
    return {
        "success": True,
        "message": "Jadwal kerja karyawan berhasil diperbarui.",
        "schedule": _format_schedule_out(sch)
    }


@router.delete("/schedules/{schedule_id}")
def delete_schedule(
    schedule_id: int,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    sch = db.query(EmployeeSchedule).filter(EmployeeSchedule.id == schedule_id).first()
    if not sch:
        raise HTTPException(status_code=404, detail="Jadwal kerja tidak ditemukan.")
    enforce_store_access(current_user, sch.store_id)
    if getattr(sch, "leave_id", None) is not None:
        raise HTTPException(status_code=409, detail="Jadwal terkunci Cuti/Izin tidak dapat dihapus langsung; batalkan pengajuan cuti.")
    db.delete(sch)
    db.commit()
    return {"success": True, "message": "Jadwal kerja berhasil dihapus."}


@router.post("/schedules/batch-delete")
def batch_delete_schedules(
    ids: List[int],
    current_user: User = Depends(require_permission(["attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db)
):
    if not ids:
        raise HTTPException(status_code=400, detail="Daftar ID jadwal kosong.")
    scoped_store = resolve_scoped_store_id(current_user, None)
    del_q = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.id.in_(ids),
        EmployeeSchedule.leave_id.is_(None),
    )
    if scoped_store is not None:
        del_q = del_q.filter(EmployeeSchedule.store_id == scoped_store)
    deleted = del_q.delete(synchronize_session=False)
    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "SCHEDULE_BATCH_DELETE", "employee_schedule", None,
        f"Menghapus {deleted} jadwal kerja (diminta {len(ids)} ID)",
        store_id=scoped_store,
    )
    db.commit()
    return {"success": True, "message": f"Berhasil menghapus {deleted} jadwal kerja.", "count": deleted}


# =============================================================================
# MODUL CUTI, IZIN, SAKIT & KUOTA CUTI TAHUNAN
# =============================================================================

def _compute_annual_leave_usage(db: Session, user_id: int, year: int, exclude_leave_id: Optional[int] = None) -> Tuple[int, int]:
    """Hitung jumlah hari Cuti Tahunan (ANNUAL_LEAVE) terpakai & pending di tahun tertentu."""
    y_start = date(year, 1, 1)
    y_end = date(year, 12, 31)
    q = db.query(EmployeeLeave).filter(
        EmployeeLeave.user_id == user_id,
        EmployeeLeave.leave_type == LeaveTypeEnum.ANNUAL_LEAVE,
        EmployeeLeave.status.in_([RequestStatusEnum.APPROVED, RequestStatusEnum.PENDING]),
        EmployeeLeave.start_date <= y_end,
        EmployeeLeave.end_date >= y_start,
    )
    if exclude_leave_id is not None:
        q = q.filter(EmployeeLeave.id != exclude_leave_id)
    approved_days = 0
    pending_days = 0
    for lv in q.all():
        s = max(lv.start_date, y_start)
        e = min(lv.end_date, y_end)
        days = max(0, (e - s).days + 1)
        if lv.status == RequestStatusEnum.APPROVED:
            approved_days += days
        else:
            pending_days += days
    return approved_days, pending_days


def _sync_approved_leave(db: Session, leave: EmployeeLeave) -> None:
    """Kunci jadwal roster & sinkronkan catatan absensi harian menjadi CUTI/IZIN/SAKIT."""
    lt_val = leave.leave_type.value if hasattr(leave.leave_type, "value") else str(leave.leave_type)
    label = LEAVE_TYPE_LABELS.get(lt_val, lt_val)
    att_status = LEAVE_TO_ATT_STATUS.get(lt_val, AttendanceStatusEnum.LEAVE)
    now_dt = now_wib().replace(tzinfo=None)
    note_txt = f"[{label}] {leave.reason}"[:255]

    sch_map = {
        s.schedule_date: s
        for s in db.query(EmployeeSchedule).filter(
            EmployeeSchedule.user_id == leave.user_id,
            EmployeeSchedule.schedule_date >= leave.start_date,
            EmployeeSchedule.schedule_date <= leave.end_date,
        ).all()
    }
    att_map = {
        a.attendance_date: a
        for a in db.query(EmployeeAttendance).filter(
            EmployeeAttendance.user_id == leave.user_id,
            EmployeeAttendance.attendance_date >= leave.start_date,
            EmployeeAttendance.attendance_date <= leave.end_date,
        ).all()
    }

    curr = leave.start_date
    while curr <= leave.end_date:
        sch = sch_map.get(curr)
        if sch:
            # Preserve pre-existing shift schedules; only overwrite schedules originally created for leave
            if sch.start_time == "00:00:00" and sch.end_time == "00:00:00":
                sch.shift_name = label[:50]
                sch.notes = note_txt
            sch.leave_id = leave.id
            sch.updated_at = now_dt
        else:
            db.add(EmployeeSchedule(
                store_id=leave.store_id,
                user_id=leave.user_id,
                schedule_date=curr,
                shift_name=label[:50],
                start_time="00:00:00",
                end_time="00:00:00",
                grace_period_minutes=0,
                notes=note_txt,
                leave_id=leave.id,
                created_at=now_dt,
                updated_at=now_dt,
            ))

        att = att_map.get(curr)
        if not att:
            db.add(EmployeeAttendance(
                store_id=leave.store_id,
                user_id=leave.user_id,
                attendance_date=curr,
                check_in_time=None,
                check_out_time=None,
                work_duration_minutes=0,
                status=att_status,
                late_minutes=0,
                shift_name=label[:50],
                notes=note_txt,
            ))
        elif att.check_in_time is None:
            att.status = att_status
            att.shift_name = label[:50]
            att.notes = note_txt

        curr += timedelta(days=1)


def _revert_approved_leave_sync(db: Session, leave: EmployeeLeave) -> None:
    """Bersihkan jadwal khusus cuti & lepaskan kunci leave_id pada jadwal kerja asli."""
    db.query(EmployeeSchedule).filter(
        EmployeeSchedule.leave_id == leave.id,
        EmployeeSchedule.start_time == "00:00:00",
        EmployeeSchedule.end_time == "00:00:00",
    ).delete(synchronize_session=False)
    db.query(EmployeeSchedule).filter(EmployeeSchedule.leave_id == leave.id).update(
        {EmployeeSchedule.leave_id: None, EmployeeSchedule.updated_at: now_wib().replace(tzinfo=None)},
        synchronize_session=False,
    )
    db.query(EmployeeAttendance).filter(
        EmployeeAttendance.user_id == leave.user_id,
        EmployeeAttendance.attendance_date >= leave.start_date,
        EmployeeAttendance.attendance_date <= leave.end_date,
        EmployeeAttendance.check_in_time.is_(None),
        EmployeeAttendance.status.in_([
            AttendanceStatusEnum.LEAVE, AttendanceStatusEnum.PERMIT, AttendanceStatusEnum.SICK
        ]),
    ).delete(synchronize_session=False)


@router.get("/leaves", response_model=PaginatedLeaveOut)
def get_leaves(
    store_id: Optional[int] = None,
    user_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    leave_type: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=1000),
    current_user: User = Depends(require_permission(["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(EmployeeLeave).join(User, EmployeeLeave.user_id == User.id)
    if not _is_hr_viewer(current_user):
        query = query.filter(EmployeeLeave.user_id == current_user.id)
    elif user_id:
        query = query.filter(EmployeeLeave.user_id == user_id)

    if store_id:
        query = query.filter(EmployeeLeave.store_id == store_id)
    if status_filter and status_filter.upper() != "SEMUA":
        query = query.filter(EmployeeLeave.status == status_filter.strip().upper())
    if leave_type and leave_type.upper() != "SEMUA":
        query = query.filter(EmployeeLeave.leave_type == leave_type.strip().upper())
    if start_date:
        query = query.filter(EmployeeLeave.end_date >= start_date)
    if end_date:
        query = query.filter(EmployeeLeave.start_date <= end_date)
    if search:
        kw = f"%{search.strip()}%"
        conds = [User.full_name.ilike(kw), User.username.ilike(kw), EmployeeLeave.reason.ilike(kw)]
        if search.strip().isdigit():
            conds.append(User.nik == int(search.strip()))
        query = query.filter(or_(*conds))

    total_count = query.count()
    total_pages = max(1, (total_count + limit - 1) // limit)
    rows = (
        query.options(
            joinedload(EmployeeLeave.user).joinedload(User.role),
            joinedload(EmployeeLeave.store),
            joinedload(EmployeeLeave.approver),
        )
        .order_by(desc(EmployeeLeave.created_at), desc(EmployeeLeave.id))
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return PaginatedLeaveOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        items=[_format_leave_out(r) for r in rows],
    )


@router.get("/leaves/quota/{user_id}")
def get_user_leave_quota(
    user_id: int,
    year: Optional[int] = None,
    current_user: User = Depends(require_permission(["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    if not _is_hr_viewer(current_user) and current_user.id != user_id:
        raise HTTPException(status_code=403, detail="Akses ditolak untuk melihat kuota cuti karyawan lain.")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan.")
    if current_user.id != user.id:
        _enforce_target_user_store_access(current_user, user)

    target_year = year or today_wib().year
    annual_quota = int(getattr(user, "annual_leave_quota", 12) or 12)
    used_days, pending_days = _compute_annual_leave_usage(db, user_id, target_year)
    return {
        "user_id": user.id,
        "full_name": user.full_name,
        "year": target_year,
        "annual_quota": annual_quota,
        "used_days": used_days,
        "pending_days": pending_days,
        "remaining_days": max(0, annual_quota - used_days),
    }


@router.put("/leaves/quota/{user_id}")
def update_user_leave_quota(
    user_id: int,
    payload: LeaveQuotaUpdateSchema,
    current_user: User = Depends(require_permission(["hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan.")
    if current_user.id == user.id:
        role_l = (getattr(getattr(current_user, "role", None), "name", None) or "").strip().lower()
        if role_l != "admin" and not has_permission(current_user, "*"):
            raise HTTPException(status_code=403, detail="Tidak diizinkan mengubah kuota cuti milik sendiri.")
    else:
        _enforce_target_user_store_access(current_user, user)
    user.annual_leave_quota = payload.annual_leave_quota
    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "LEAVE_QUOTA_UPDATE", "user", user.id,
        f"Kuota cuti tahunan '{user.username}' diubah menjadi {payload.annual_leave_quota} hari",
        store_id=user.warehouse_store_id,
    )
    db.commit()
    return {"message": f"Kuota cuti tahunan {user.full_name} diperbarui menjadi {payload.annual_leave_quota} hari.", "annual_leave_quota": user.annual_leave_quota}


@router.post("/leaves", status_code=status.HTTP_201_CREATED, response_model=LeaveOut)
def create_leave_request(
    payload: LeaveCreateSchema,
    current_user: User = Depends(require_permission(["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    target_user_id = payload.user_id or current_user.id
    if target_user_id != current_user.id and not _is_hr_viewer(current_user):
        raise HTTPException(status_code=403, detail="Hanya Supervisor/Admin yang dapat mengajukan cuti untuk karyawan lain.")

    target_user = db.query(User).options(joinedload(User.role), joinedload(User.store)).filter(User.id == target_user_id).with_for_update().first()
    if not target_user or not target_user.is_active:
        raise HTTPException(status_code=404, detail="Karyawan aktif tidak ditemukan.")

    _enforce_target_user_store_access(
        current_user, target_user,
        "Akses ditolak: Anda tidak berhak mengajukan cuti untuk karyawan cabang lain."
    )
    enforce_store_access(current_user, payload.store_id)
    if payload.store_id and target_user.warehouse_store_id and int(payload.store_id) != int(target_user.warehouse_store_id):
        raise HTTPException(
            status_code=403,
            detail="Akses ditolak: Cabang pengajuan cuti tidak sesuai dengan cabang penugasan karyawan."
        )
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Tanggal selesai tidak boleh lebih awal dari tanggal mulai.")
    clean_reason = (payload.reason or "").strip()
    if not clean_reason:
        raise HTTPException(status_code=400, detail="Alasan pengajuan cuti/izin wajib diisi.")

    try:
        lt_enum = LeaveTypeEnum(payload.leave_type.strip().upper())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Jenis pengajuan tidak valid (ANNUAL_LEAVE / PERMIT / SICK / SPECIAL_LEAVE).") from exc

    total_days = (payload.end_date - payload.start_date).days + 1
    if total_days > 60:
        raise HTTPException(status_code=400, detail="Rentang pengajuan maksimal 60 hari dalam 1 dokumen.")

    overlap = db.query(EmployeeLeave).filter(
        EmployeeLeave.user_id == target_user.id,
        EmployeeLeave.status.in_([RequestStatusEnum.PENDING, RequestStatusEnum.APPROVED]),
        EmployeeLeave.start_date <= payload.end_date,
        EmployeeLeave.end_date >= payload.start_date,
    ).first()
    if overlap:
        raise HTTPException(
            status_code=409,
            detail=f"Sudah terdapat pengajuan Cuti/Izin yang bertumpuk pada tanggal {overlap.start_date.strftime('%d/%m/%Y')} s.d {overlap.end_date.strftime('%d/%m/%Y')}.",
        )

    if lt_enum == LeaveTypeEnum.ANNUAL_LEAVE:
        quota = int(getattr(target_user, "annual_leave_quota", 12) or 12)
        for yr in range(payload.start_date.year, payload.end_date.year + 1):
            y_days = (min(payload.end_date, date(yr, 12, 31)) - max(payload.start_date, date(yr, 1, 1))).days + 1
            used_days, pending_days = _compute_annual_leave_usage(db, target_user.id, yr)
            if used_days + pending_days + y_days > quota:
                sisa = max(0, quota - used_days - pending_days)
                raise HTTPException(
                    status_code=400,
                    detail=f"Sisa kuota Cuti Tahunan {target_user.full_name} tahun {yr} tidak mencukupi (Sisa efektif: {sisa} hari, Pengajuan: {y_days} hari).",
                )

    attachment = _validate_attachment_uri(payload.attachment)
    store_id = payload.store_id or target_user.warehouse_store_id or current_user.warehouse_store_id or 1

    leave = EmployeeLeave(
        store_id=store_id,
        user_id=target_user.id,
        leave_type=lt_enum,
        start_date=payload.start_date,
        end_date=payload.end_date,
        total_days=total_days,
        reason=clean_reason[:255],
        attachment=attachment,
        status=RequestStatusEnum.PENDING,
        created_by=current_user.id,
    )
    db.add(leave)
    db.commit()
    db.refresh(leave)
    return _format_leave_out(leave)


@router.post("/leaves/{leave_id}/approve", response_model=LeaveOut)
def approve_leave_request(
    leave_id: int,
    current_user: User = Depends(require_permission(["hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    leave = db.query(EmployeeLeave).filter(EmployeeLeave.id == leave_id).with_for_update().first()
    if not leave:
        raise HTTPException(status_code=404, detail="Pengajuan cuti/izin tidak ditemukan.")
    enforce_store_access(current_user, leave.store_id)
    if leave.user_id == current_user.id:
        role_l = (getattr(getattr(current_user, "role", None), "name", None) or "").strip().lower()
        if role_l != "admin" and not has_permission(current_user, "*"):
            db.rollback()
            raise HTTPException(status_code=403, detail="Tidak diizinkan menyetujui pengajuan cuti milik sendiri.")
    if leave.status != RequestStatusEnum.PENDING:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"Hanya pengajuan berstatus PENDING yang dapat disetujui (saat ini: {leave.status.value}).")

    # Lock parent User row to serialize concurrent quota checks across leaves for the same employee.
    leave_user = db.query(User).filter(User.id == leave.user_id).with_for_update().first()
    if leave.leave_type == LeaveTypeEnum.ANNUAL_LEAVE:
        quota = int(getattr(leave_user, "annual_leave_quota", 12) or 12)
        for yr in range(leave.start_date.year, leave.end_date.year + 1):
            y_days = (min(leave.end_date, date(yr, 12, 31)) - max(leave.start_date, date(yr, 1, 1))).days + 1
            used_days, _ = _compute_annual_leave_usage(db, leave.user_id, yr, exclude_leave_id=leave.id)
            if used_days + y_days > quota:
                db.rollback()
                raise HTTPException(status_code=400, detail="Kuota cuti tahunan karyawan tidak lagi mencukupi.")

    leave.status = RequestStatusEnum.APPROVED
    leave.approved_by = current_user.id
    leave.approved_at = now_wib().replace(tzinfo=None)
    _sync_approved_leave(db, leave)
    record_audit_log(
        db, current_user, "LEAVE_APPROVE", "employee_leave", leave.id,
        f"Pengajuan cuti/izin #{leave.id} (user_id={leave.user_id}) disetujui",
        store_id=leave.store_id,
    )
    db.commit()
    db.refresh(leave)
    return _format_leave_out(leave)


@router.post("/leaves/{leave_id}/reject", response_model=LeaveOut)
def reject_leave_request(
    leave_id: int,
    payload: Optional[LeaveRejectSchema] = None,
    current_user: User = Depends(require_permission(["hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    leave = db.query(EmployeeLeave).filter(EmployeeLeave.id == leave_id).with_for_update().first()
    if not leave:
        raise HTTPException(status_code=404, detail="Pengajuan cuti/izin tidak ditemukan.")
    enforce_store_access(current_user, leave.store_id)
    if leave.status != RequestStatusEnum.PENDING:
        db.rollback()
        raise HTTPException(status_code=400, detail="Hanya pengajuan PENDING yang dapat ditolak.")

    leave.status = RequestStatusEnum.REJECTED
    leave.approved_by = current_user.id
    leave.approved_at = now_wib().replace(tzinfo=None)
    leave.rejection_reason = (payload.rejection_reason.strip()[:255] if (payload and payload.rejection_reason) else "Ditolak oleh Supervisor")
    record_audit_log(
        db, current_user, "LEAVE_REJECT", "employee_leave", leave.id,
        f"Pengajuan cuti/izin #{leave.id} (user_id={leave.user_id}) ditolak",
        store_id=leave.store_id,
    )
    db.commit()
    db.refresh(leave)
    return _format_leave_out(leave)


@router.post("/leaves/{leave_id}/cancel", response_model=LeaveOut)
def cancel_leave_request(
    leave_id: int,
    current_user: User = Depends(require_permission(["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    leave = db.query(EmployeeLeave).filter(EmployeeLeave.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="Pengajuan cuti/izin tidak ditemukan.")
    if leave.user_id != current_user.id:
        enforce_store_access(current_user, leave.store_id)

    can_approve = _is_hr_approver(current_user)
    if leave.status == RequestStatusEnum.APPROVED:
        if not can_approve:
            raise HTTPException(status_code=403, detail="Hanya Supervisor/Admin yang dapat membatalkan cuti/izin yang sudah disetujui.")
        _revert_approved_leave_sync(db, leave)
    elif leave.status == RequestStatusEnum.PENDING:
        if not can_approve and leave.user_id != current_user.id and leave.created_by != current_user.id:
            raise HTTPException(status_code=403, detail="Anda tidak berhak membatalkan pengajuan karyawan lain.")
    else:
        raise HTTPException(status_code=400, detail="Pengajuan dengan status ini tidak dapat dibatalkan.")

    leave.status = RequestStatusEnum.CANCELLED
    from app.utils.audit import record_audit_log
    record_audit_log(
        db, current_user, "LEAVE_CANCEL", "employee_leave", leave.id,
        f"Pengajuan cuti/izin #{leave.id} (user_id={leave.user_id}) dibatalkan",
        store_id=leave.store_id,
    )
    db.commit()
    db.refresh(leave)
    return _format_leave_out(leave)


# =============================================================================
# MODUL SURAT PERINTAH KERJA LEMBUR (SPKL / OVERTIME)
# =============================================================================

@router.get("/overtimes", response_model=PaginatedOvertimeOut)
def get_overtimes(
    store_id: Optional[int] = None,
    user_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=1000),
    current_user: User = Depends(require_permission(["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    store_id = resolve_scoped_store_id(current_user, store_id)
    query = db.query(EmployeeOvertime).join(User, EmployeeOvertime.user_id == User.id)
    if not _is_hr_viewer(current_user):
        query = query.filter(EmployeeOvertime.user_id == current_user.id)
    elif user_id:
        query = query.filter(EmployeeOvertime.user_id == user_id)

    if store_id:
        query = query.filter(EmployeeOvertime.store_id == store_id)
    if status_filter and status_filter.upper() != "SEMUA":
        query = query.filter(EmployeeOvertime.status == status_filter.strip().upper())
    if start_date:
        query = query.filter(EmployeeOvertime.overtime_date >= start_date)
    if end_date:
        query = query.filter(EmployeeOvertime.overtime_date <= end_date)
    if search:
        kw = f"%{search.strip()}%"
        conds = [User.full_name.ilike(kw), User.username.ilike(kw), EmployeeOvertime.reason.ilike(kw)]
        if search.strip().isdigit():
            conds.append(User.nik == int(search.strip()))
        query = query.filter(or_(*conds))

    total_count = query.count()
    total_pages = max(1, (total_count + limit - 1) // limit)
    rows = (
        query.options(
            joinedload(EmployeeOvertime.user).joinedload(User.role),
            joinedload(EmployeeOvertime.store),
            joinedload(EmployeeOvertime.approver),
        )
        .order_by(desc(EmployeeOvertime.overtime_date), desc(EmployeeOvertime.id))
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return PaginatedOvertimeOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        items=[_format_overtime_out(r) for r in rows],
    )


@router.post("/overtimes", status_code=status.HTTP_201_CREATED, response_model=OvertimeOut)
def create_overtime_request(
    payload: OvertimeCreateSchema,
    current_user: User = Depends(require_permission(["hr_leave_request", "hr_leave_approve", "attendance_manage", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    target_user_id = payload.user_id or current_user.id
    if target_user_id != current_user.id and not _is_hr_viewer(current_user):
        raise HTTPException(status_code=403, detail="Hanya Supervisor/Admin yang dapat mengajukan lembur untuk karyawan lain.")

    target_user = db.query(User).filter(User.id == target_user_id, User.is_active == True).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Karyawan aktif tidak ditemukan.")
    if target_user.id != current_user.id:
        _enforce_target_user_store_access(current_user, target_user, "Akses ditolak: Anda tidak dapat mengajukan lembur untuk staf cabang lain!")

    scoped_req_store = resolve_scoped_store_id(current_user, payload.store_id, "Akses ditolak: Anda tidak dapat mengajukan lembur di cabang lain!")
    target_store_id = scoped_req_store or target_user.warehouse_store_id or current_user.warehouse_store_id or 1
    enforce_store_access(current_user, target_store_id, "Akses ditolak: Anda tidak dapat mengajukan lembur di cabang lain!")

    clean_reason = (payload.reason or "").strip()
    if not clean_reason:
        raise HTTPException(status_code=400, detail="Uraian tugas lembur wajib diisi.")

    dup = db.query(EmployeeOvertime).filter(
        EmployeeOvertime.user_id == target_user.id,
        EmployeeOvertime.overtime_date == payload.overtime_date,
        EmployeeOvertime.status.in_([RequestStatusEnum.PENDING, RequestStatusEnum.APPROVED]),
    ).first()
    if dup:
        raise HTTPException(status_code=409, detail="Sudah ada pengajuan lembur aktif untuk karyawan ini pada tanggal tersebut.")

    t_in = _parse_hhmmss(payload.start_time)
    t_out = _parse_hhmmss(payload.end_time)
    planned_minutes = _calc_minutes_between(t_in, t_out)

    ot = EmployeeOvertime(
        store_id=target_store_id,
        user_id=target_user.id,
        overtime_date=payload.overtime_date,
        start_time=payload.start_time,
        end_time=payload.end_time,
        planned_minutes=planned_minutes,
        reason=clean_reason[:255],
        status=RequestStatusEnum.PENDING,
        created_by=current_user.id,
    )
    db.add(ot)
    db.commit()
    db.refresh(ot)
    return _format_overtime_out(ot)


@router.post("/overtimes/{ot_id}/approve", response_model=OvertimeOut)
def approve_overtime_request(
    ot_id: int,
    current_user: User = Depends(require_permission(["hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    ot = db.query(EmployeeOvertime).filter(EmployeeOvertime.id == ot_id).with_for_update().first()
    if not ot:
        raise HTTPException(status_code=404, detail="Pengajuan lembur tidak ditemukan.")
    enforce_store_access(current_user, ot.store_id)
    if ot.user_id == current_user.id:
        role_l = (getattr(getattr(current_user, "role", None), "name", None) or "").strip().lower()
        if role_l != "admin" and not has_permission(current_user, "*"):
            db.rollback()
            raise HTTPException(status_code=403, detail="Tidak diizinkan menyetujui pengajuan lembur milik sendiri.")
    if ot.status != RequestStatusEnum.PENDING:
        db.rollback()
        raise HTTPException(status_code=400, detail="Hanya pengajuan lembur PENDING yang dapat disetujui.")
    ot.status = RequestStatusEnum.APPROVED
    ot.approved_by = current_user.id
    ot.approved_at = now_wib().replace(tzinfo=None)
    record_audit_log(
        db, current_user, "OVERTIME_APPROVE", "employee_overtime", ot.id,
        f"SPKL lembur #{ot.id} (user_id={ot.user_id}) disetujui",
        store_id=ot.store_id,
    )
    db.commit()
    db.refresh(ot)
    return _format_overtime_out(ot)


@router.post("/overtimes/{ot_id}/reject", response_model=OvertimeOut)
def reject_overtime_request(
    ot_id: int,
    payload: Optional[LeaveRejectSchema] = None,
    current_user: User = Depends(require_permission(["hr_leave_approve", "settings_rbac"])),
    db: Session = Depends(get_db),
):
    ot = db.query(EmployeeOvertime).filter(EmployeeOvertime.id == ot_id).with_for_update().first()
    if not ot:
        raise HTTPException(status_code=404, detail="Pengajuan lembur tidak ditemukan.")
    enforce_store_access(current_user, ot.store_id)
    if ot.status != RequestStatusEnum.PENDING:
        db.rollback()
        raise HTTPException(status_code=400, detail="Hanya pengajuan lembur PENDING yang dapat ditolak.")
    ot.status = RequestStatusEnum.REJECTED
    ot.approved_by = current_user.id
    ot.approved_at = now_wib().replace(tzinfo=None)
    ot.rejection_reason = (payload.rejection_reason.strip()[:255] if (payload and payload.rejection_reason) else "Ditolak oleh Supervisor")
    record_audit_log(
        db, current_user, "OVERTIME_REJECT", "employee_overtime", ot.id,
        f"SPKL lembur #{ot.id} (user_id={ot.user_id}) ditolak",
        store_id=ot.store_id,
    )
    db.commit()
    db.refresh(ot)
    return _format_overtime_out(ot)
