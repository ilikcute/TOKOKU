"""
⚡ ROUTER ABSENSI KARYAWAN & SCAN ID CARD QR CODE
=============================================================================
Menyediakan API terpadu untuk pencatatan kehadiran karyawan retail:
- Auto Check-In (Absen Masuk) dan Auto Check-Out (Absen Pulang) via Scan QR Code
- Riwayat Kehadiran dengan Filter Toko, Tanggal, & Pencarian
- Ringkasan Kehadiran Hari Ini (KPI Real-Time)
- Pembuatan Gambar QR Code ID Card Karyawan on-the-fly
- Pencatatan / Koreksi Manual oleh Supervisor & Admin
=============================================================================
"""

import io
from datetime import datetime, date, time, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, or_
import qrcode

from app.database import get_db
from app.models import EmployeeAttendance, AttendanceStatusEnum, EmployeeSchedule, User, WarehouseStore, Role
from app.schemas import (
    AttendanceScanRequest, AttendanceOut, AttendanceScanResponse,
    AttendanceSummaryOut, PaginatedAttendanceOut,
    ScheduleCreateSchema, ScheduleUpdateSchema, ScheduleOut, PaginatedScheduleOut, ScheduleCopyWeekSchema
)
from app.auth import get_current_user, require_permission
from app.utils.timezone import now_wib, today_wib
from app.logger import get_logger

logger = get_logger("tokoku.server.attendance")
router = APIRouter(prefix="/api/attendance", tags=["Employee Attendance & QR Scan"])


DEFAULT_SHIFT_PRESETS = [
    {"shift_name": "Shift 1 (Pagi)", "start_time": "07:00:00", "end_time": "15:00:00", "grace_period_minutes": 5, "notes": "Shift operasional pagi"},
    {"shift_name": "Shift 2 (Siang)", "start_time": "14:00:00", "end_time": "22:00:00", "grace_period_minutes": 5, "notes": "Shift operasional sore/malam"},
    {"shift_name": "Shift 3 (Malam)", "start_time": "22:00:00", "end_time": "06:00:00", "grace_period_minutes": 5, "notes": "Shift operasional malam"},
    {"shift_name": "General / Office", "start_time": "08:00:00", "end_time": "17:00:00", "grace_period_minutes": 10, "notes": "Jam kerja staf kantor/administrasi"},
    {"shift_name": "Libur (OFF)", "start_time": "00:00:00", "end_time": "00:00:00", "grace_period_minutes": 0, "notes": "Hari libur terjadwal"},
]


def _format_duration(minutes: int) -> str:
    """Format menit menjadi string jam & menit yang mudah dibaca."""
    if minutes <= 0:
        return "-"
    hrs = minutes // 60
    mins = minutes % 60
    if hrs > 0 and mins > 0:
        return f"{hrs} Jam {mins} Menit"
    elif hrs > 0:
        return f"{hrs} Jam"
    else:
        return f"{mins} Menit"


def _format_attendance_out(att: EmployeeAttendance) -> AttendanceOut:
    """Format ORM model EmployeeAttendance menjadi schema AttendanceOut."""
    user = att.user
    store = att.store
    role_name = user.role.name if (user and user.role) else "-"
    store_name = store.name if store else "-"

    duration_display = _format_duration(att.work_duration_minutes)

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
        work_duration_display=duration_display,
        status=att.status.value if hasattr(att.status, "value") else str(att.status),
        late_minutes=att.late_minutes if hasattr(att, "late_minutes") and att.late_minutes else 0,
        shift_name=att.shift_name if hasattr(att, "shift_name") else None,
        notes=att.notes,
        created_at=att.created_at
    )


def _format_schedule_out(sch: EmployeeSchedule) -> ScheduleOut:
    """Format ORM model EmployeeSchedule menjadi schema ScheduleOut."""
    user = sch.user
    store = sch.store
    role_name = user.role.name if (user and user.role) else "-"
    store_name = store.name if store else "-"

    date_display = sch.schedule_date.strftime("%d-%m-%Y") if sch.schedule_date else "-"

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
        schedule_date_display=date_display,
        shift_name=sch.shift_name,
        start_time=sch.start_time,
        end_time=sch.end_time,
        grace_period_minutes=sch.grace_period_minutes,
        notes=sch.notes,
        created_at=sch.created_at
    )


def _resolve_user_from_scan(db: Session, raw_scan: str) -> User:
    """
    Mendeteksi identitas user dari hasil scan QR Code / Barcode ID Card.
    Mendukung format:
    1. 'TOKOKU:EMP:<id>' (Format resmi TOKOKU)
    2. 'TOKOKU:USER:<id>'
    3. Nomor ID murni (cth: '1', '2')
    4. Username staf (cth: 'kasir1', 'budi')
    """
    clean_text = raw_scan.strip()
    if not clean_text:
        raise HTTPException(status_code=400, detail="Data scan ID card kosong.")

    user = None

    # Format 1, 2, 3: Prefix TOKOKU:EMP:<id>, TOKOKU:USER:<id>, atau TOKOKU:NIK:<nik>
    if clean_text.upper().startswith("TOKOKU:EMP:") or clean_text.upper().startswith("TOKOKU:USER:"):
        parts = clean_text.split(":")
        if len(parts) >= 3 and parts[-1].isdigit():
            user_id = int(parts[-1])
            user = db.query(User).filter(User.id == user_id).first()
    elif clean_text.upper().startswith("TOKOKU:NIK:"):
        parts = clean_text.split(":")
        if len(parts) >= 3 and parts[-1].isdigit():
            scan_nik = int(parts[-1])
            user = db.query(User).filter(User.nik == scan_nik).first()

    # Format 4: Angka Murni (Bisa NIK 10-digit numerik YYYYMM#### atau User ID)
    if not user and clean_text.isdigit():
        val = int(clean_text)
        if val >= 10000000:
            user = db.query(User).filter(User.nik == val).first()
        if not user:
            user = db.query(User).filter(User.id == val).first()

    # Format 5: Username atau NIK
    if not user:
        user = db.query(User).filter(
            or_(
                func.lower(User.username) == clean_text.lower(),
                User.nik == int(clean_text) if clean_text.isdigit() else False
            )
        ).first()

    # Format 6: Full Name Match
    if not user:
        user = db.query(User).filter(func.lower(User.full_name) == clean_text.lower()).first()

    if not user:
        raise HTTPException(
            status_code=404,
            detail=f"Karyawan dengan identitas ID Card '{clean_text}' tidak ditemukan dalam database."
        )

    if not user.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"Akun karyawan '{user.full_name}' berstatus NONAKTIF. Hubungi Administrator."
        )

    return user


@router.post("/scan", response_model=AttendanceScanResponse)
def scan_employee_attendance(
    payload: AttendanceScanRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Menerima hasil scan QR Code ID Card Karyawan untuk absensi otomatis (Kiosk Mode).
    Alur Otomatis:
    - Jika hari ini belum absen masuk -> Catat Check-In (Absen Masuk).
    - Jika sudah absen masuk & belum pulang -> Catat Check-Out (Absen Pulang) & hitung durasi jam kerja.
    - Jika sudah absen masuk & pulang -> Kembalikan informasi bahwa absensi hari ini sudah lengkap.
    """
    user = _resolve_user_from_scan(db, payload.qr_code_or_id)

    # Tentukan store_id
    store_id = payload.store_id or user.warehouse_store_id or current_user.warehouse_store_id or 1
    today = today_wib()
    now = now_wib()
    now_naive = now.replace(tzinfo=None) if now.tzinfo else now

    # Cari record absensi karyawan hari ini
    att = db.query(EmployeeAttendance).filter(
        EmployeeAttendance.user_id == user.id,
        EmployeeAttendance.attendance_date == today
    ).first()

    if not att:
        # 1. BELUM ABSEN HARI INI -> CATAT ABSEN MASUK (CHECK-IN)
        # Cari jadwal kerja karyawan hari ini
        schedule = db.query(EmployeeSchedule).filter(
            EmployeeSchedule.user_id == user.id,
            EmployeeSchedule.schedule_date == today
        ).first()

        shift_name = None
        late_minutes = 0
        is_late = False

        if schedule:
            shift_name = schedule.shift_name
            # Parse start_time (format HH:MM atau HH:MM:SS)
            try:
                time_parts = [int(p) for p in schedule.start_time.split(":")[:3]]
                while len(time_parts) < 3:
                    time_parts.append(0)
                sched_time = time(time_parts[0], time_parts[1], time_parts[2])
            except Exception:
                sched_time = time(7, 0, 0)

            sched_start_dt = datetime.combine(today, sched_time)
            grace_dt = sched_start_dt + timedelta(minutes=schedule.grace_period_minutes)

            if schedule.shift_name.upper().startswith("LIBUR") or schedule.start_time == "00:00:00":
                # Karyawan masuk pada hari libur
                status_enum = AttendanceStatusEnum.OVERTIME
                status_note = f"Masuk di Hari Libur ({schedule.shift_name})"
                late_minutes = 0
                is_late = False
            elif now_naive > grace_dt:
                is_late = True
                late_seconds = (now_naive - sched_start_dt).total_seconds()
                late_minutes = max(1, int(late_seconds / 60))
                status_enum = AttendanceStatusEnum.LATE
                status_note = f"Terlambat {late_minutes} Menit (Jadwal {schedule.shift_name} jam {schedule.start_time[:5]})"
            else:
                is_late = False
                late_minutes = 0
                status_enum = AttendanceStatusEnum.PRESENT
                status_note = f"Tepat Waktu (Jadwal {schedule.shift_name})"
        else:
            # Ambang batas default jika belum ada jadwal khusus: 08:30 WIB
            shift_name = "Shift Default"
            default_start_dt = datetime.combine(today, time(8, 0, 0))
            is_late = (now.hour > 8 or (now.hour == 8 and now.minute > 30))
            if is_late:
                late_seconds = (now_naive - default_start_dt).total_seconds()
                late_minutes = max(1, int(late_seconds / 60))
                status_enum = AttendanceStatusEnum.LATE
                status_note = f"Terlambat {late_minutes} Menit (Batas 08:30)"
            else:
                late_minutes = 0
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
            notes=payload.notes or status_note
        )
        db.add(att)
        db.commit()
        db.refresh(att)

        time_str = now.strftime("%H:%M:%S")
        action = "CHECK_IN"
        late_badge = f" (Terlambat {late_minutes} Mnt)" if is_late else " (Tepat Waktu)"
        shift_badge = f" [{shift_name}]" if shift_name else ""
        message = f"Selamat Datang, {user.full_name}! Absen MASUK berhasil dicatat pukul {time_str} WIB{shift_badge}{late_badge}."
        logger.info(f"Absen Masuk: {user.username} ({user.full_name}) at {time_str} WIB, shift={shift_name}, status={status_enum.value}, late={late_minutes}m")

    elif att.check_out_time is None:
        # 2. SUDAH ABSEN MASUK, BELUM PULANG -> CATAT ABSEN PULANG (CHECK-OUT)
        duration_minutes = 0
        if att.check_in_time:
            # Hitung selisih waktu dalam menit
            check_in_naive = att.check_in_time.replace(tzinfo=None) if att.check_in_time.tzinfo else att.check_in_time
            diff = (now_naive - check_in_naive).total_seconds()
            duration_minutes = max(0, int(diff / 60))

        att.check_out_time = now_naive
        att.work_duration_minutes = duration_minutes
        if payload.notes:
            att.notes = f"{att.notes}; {payload.notes}" if att.notes else payload.notes

        db.commit()
        db.refresh(att)

        time_str = now.strftime("%H:%M:%S")
        duration_str = _format_duration(duration_minutes)
        action = "CHECK_OUT"
        message = f"Sampai Jumpa, {user.full_name}! Absen PULANG berhasil dicatat pukul {time_str} WIB. Total Jam Kerja: {duration_str}."
        logger.info(f"Absen Pulang: {user.username} ({user.full_name}) at {time_str} WIB, duration={duration_str}")

    else:
        # 3. SUDAH LENGKAP HARI INI
        in_str = att.check_in_time.strftime("%H:%M") if att.check_in_time else "-"
        out_str = att.check_out_time.strftime("%H:%M") if att.check_out_time else "-"
        duration_str = _format_duration(att.work_duration_minutes)
        action = "ALREADY_COMPLETED"
        message = f"Karyawan {user.full_name} sudah menyelesaikan absensi hari ini (Masuk: {in_str}, Pulang: {out_str}, Total: {duration_str})."

    return AttendanceScanResponse(
        action=action,
        message=message,
        attendance=_format_attendance_out(att)
    )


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
    """Mengambil riwayat absensi terpaginasi dengan filter toko, tanggal, role, status, dan nama karyawan."""
    query = db.query(EmployeeAttendance).join(User, EmployeeAttendance.user_id == User.id)

    if store_id:
        query = query.filter(EmployeeAttendance.store_id == store_id)

    if start_date:
        query = query.filter(EmployeeAttendance.attendance_date >= start_date)

    if end_date:
        query = query.filter(EmployeeAttendance.attendance_date <= end_date)

    if user_id:
        query = query.filter(EmployeeAttendance.user_id == user_id)

    if role_id:
        query = query.filter(User.role_id == role_id)

    if status and status.upper() != "SEMUA":
        query = query.filter(EmployeeAttendance.status == status.upper())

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

    total_count = query.count()
    total_pages = max(1, (total_count + limit - 1) // limit)
    offset = (page - 1) * limit

    records = query.order_by(
        desc(EmployeeAttendance.attendance_date),
        desc(EmployeeAttendance.check_in_time)
    ).offset(offset).limit(limit).all()

    items = [_format_attendance_out(r) for r in records]

    return PaginatedAttendanceOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        items=items
    )


@router.get("/today-summary", response_model=AttendanceSummaryOut)
def get_today_attendance_summary(
    store_id: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Menghitung ringkasan KPI kehadiran staf hari ini secara real-time."""
    today = today_wib()

    # Total staf aktif
    staff_query = db.query(User).filter(User.is_active == True)
    if store_id:
        staff_query = staff_query.filter(User.warehouse_store_id == store_id)
    total_staff = staff_query.count()

    # Absensi hari ini
    att_query = db.query(EmployeeAttendance).filter(EmployeeAttendance.attendance_date == today)
    if store_id:
        att_query = att_query.filter(EmployeeAttendance.store_id == store_id)
    attendances = att_query.all()

    total_present = len(attendances)
    total_checked_out = sum(1 for a in attendances if a.check_out_time is not None)
    total_late = sum(1 for a in attendances if str(a.status).endswith("LATE"))
    total_absent = max(0, total_staff - total_present)

    return AttendanceSummaryOut(
        attendance_date=today,
        total_staff=total_staff,
        total_present=total_present,
        total_checked_out=total_checked_out,
        total_late=total_late,
        total_absent=total_absent
    )


@router.get("/qr-code/{user_id}")
def generate_user_qr_code(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Menghasilkan file gambar QR Code PNG yang memuat identitas ID Card Karyawan."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan.")

    # Format QR resmi TOKOKU: 'TOKOKU:EMP:<id>'
    qr_payload = f"TOKOKU:EMP:{user.id}"

    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=3,
    )
    qr.add_data(qr_payload)
    qr.make(fit=True)

    img = qr.make_image(fill_color="#0f766e", back_color="white")  # Deep Emerald Teal QR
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
    query = db.query(EmployeeSchedule).join(User, EmployeeSchedule.user_id == User.id)

    if store_id:
        query = query.filter(EmployeeSchedule.store_id == store_id)
    if start_date:
        query = query.filter(EmployeeSchedule.schedule_date >= start_date)
    if end_date:
        query = query.filter(EmployeeSchedule.schedule_date <= end_date)
    if user_id:
        query = query.filter(EmployeeSchedule.user_id == user_id)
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

    records = query.order_by(
        desc(EmployeeSchedule.schedule_date),
        EmployeeSchedule.shift_name,
        User.full_name
    ).offset(offset).limit(limit).all()

    items = [_format_schedule_out(r) for r in records]

    return PaginatedScheduleOut(
        total_count=total_count,
        page=page,
        limit=limit,
        total_pages=total_pages,
        items=items
    )


def _raise_schedule_conflict(conflicts, date_fn, action_label: str):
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
            "Hanya dapat dilakukan Edit pada tabel jadwal."
        ),
    )


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
def create_batch_schedules(
    payload: ScheduleCreateSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_users_roles"])),
    db: Session = Depends(get_db)
):
    """
    Membuat jadwal kerja batch untuk banyak staf dan rentang tanggal.
    Menolak setting ulang jika kombinasi karyawan + tanggal sudah pernah terjadwal (wajib Edit).
    """
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=400, detail="Tanggal akhir tidak boleh lebih awal dari tanggal mulai.")
    unique_user_ids = list(dict.fromkeys(payload.user_ids or []))
    if not unique_user_ids:
        raise HTTPException(status_code=400, detail="Pilih minimal 1 karyawan untuk dibuatkan jadwal.")

    # Loop tanggal dari start_date s/d end_date
    curr_date = payload.start_date
    delta = timedelta(days=1)
    target_dates = []
    while curr_date <= payload.end_date:
        if payload.days_of_week is None or curr_date.weekday() in payload.days_of_week:
            target_dates.append(curr_date)
        curr_date += delta

    if not target_dates:
        raise HTTPException(status_code=400, detail="Tidak ada tanggal yang cocok dengan hari kerja yang dipilih.")

    existing = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.user_id.in_(unique_user_ids),
        EmployeeSchedule.schedule_date.in_(target_dates),
    ).order_by(EmployeeSchedule.schedule_date.asc()).all()
    _raise_schedule_conflict(existing, lambda ex: ex.schedule_date, "menyetting ulang jadwal")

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

    db.commit()
    return {
        "success": True,
        "message": f"Berhasil menjadwalkan {created_count} shift kerja karyawan.",
        "count": created_count
    }


@router.post("/schedules/copy-week")
def copy_week_schedules(
    payload: ScheduleCopyWeekSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_users_roles"])),
    db: Session = Depends(get_db)
):
    """
    Menyalin jadwal kerja 7 hari dari minggu sumber ke minggu tujuan.
    Menolak menyalin jika tanggal tujuan untuk karyawan terkait sudah tersetting (wajib Edit).
    """
    source_end = payload.source_start_date + timedelta(days=6)
    query = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.schedule_date >= payload.source_start_date,
        EmployeeSchedule.schedule_date <= source_end
    )
    if payload.store_id:
        query = query.filter(EmployeeSchedule.store_id == payload.store_id)

    source_records = query.all()
    if not source_records:
        raise HTTPException(status_code=404, detail="Tidak ada data jadwal pada minggu sumber untuk disalin.")

    day_diff = (payload.target_start_date - payload.source_start_date).days
    target_user_ids = list({src.user_id for src in source_records})
    target_dates = list({src.schedule_date + timedelta(days=day_diff) for src in source_records})
    existing_targets = db.query(EmployeeSchedule).filter(
        EmployeeSchedule.user_id.in_(target_user_ids),
        EmployeeSchedule.schedule_date.in_(target_dates),
    ).all()
    existing_keys = {(e.user_id, e.schedule_date) for e in existing_targets}
    conflicts = [s for s in source_records if (s.user_id, s.schedule_date + timedelta(days=day_diff)) in existing_keys]
    _raise_schedule_conflict(conflicts, lambda s: s.schedule_date + timedelta(days=day_diff), "menyalin roster")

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

    db.commit()
    return {
        "success": True,
        "message": f"Berhasil menyalin {copied_count} jadwal kerja ke minggu baru.",
        "count": copied_count
    }


@router.put("/schedules/{schedule_id}")
def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdateSchema,
    current_user: User = Depends(require_permission(["attendance_manage", "settings_users_roles"])),
    db: Session = Depends(get_db)
):
    """Mengedit detail jadwal kerja karyawan yang sudah ada (karyawan & tanggal tetap)."""
    sch = db.query(EmployeeSchedule).filter(EmployeeSchedule.id == schedule_id).first()
    if not sch:
        raise HTTPException(status_code=404, detail="Jadwal kerja tidak ditemukan.")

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
    current_user: User = Depends(require_permission(["attendance_manage", "settings_users_roles"])),
    db: Session = Depends(get_db)
):
    """Menghapus jadwal kerja karyawan tertentu."""
    sch = db.query(EmployeeSchedule).filter(EmployeeSchedule.id == schedule_id).first()
    if not sch:
        raise HTTPException(status_code=404, detail="Jadwal kerja tidak ditemukan.")
    db.delete(sch)
    db.commit()
    return {"success": True, "message": "Jadwal kerja berhasil dihapus."}


@router.post("/schedules/batch-delete")
def batch_delete_schedules(
    ids: List[int],
    current_user: User = Depends(require_permission(["attendance_manage", "settings_users_roles"])),
    db: Session = Depends(get_db)
):
    """Menghapus banyak jadwal kerja sekaligus."""
    if not ids:
        raise HTTPException(status_code=400, detail="Daftar ID jadwal kosong.")
    deleted = db.query(EmployeeSchedule).filter(EmployeeSchedule.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    return {"success": True, "message": f"Berhasil menghapus {deleted} jadwal kerja.", "count": deleted}
