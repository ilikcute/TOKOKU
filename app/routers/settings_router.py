import os
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func, or_, text
from typing import Optional

from app.database import get_db, engine, Base
from app.config import settings
from app.models import (
    Role,
    ShiftLog,
    ShiftStatusEnum,
    TelegramBinding,
    TelegramBotConfig,
    User,
    WarehouseStore,
)

from app.auth import _is_global_store_actor, enforce_store_access, get_current_user, has_permission, require_permission, verify_password
from app.routers.auth_router import verify_user_password_with_lockout
from app.utils.audit import append_security_audit_file, record_audit_log
from app.seed_data import seed_initial_data
from app.services.account_seed import seed_default_chart_of_accounts
from app.utils.timezone import get_now_wib_naive


async def reload_telegram_bot():
    from app.services.telegram.manager import reload_telegram_bot as _reload_telegram_bot
    return await _reload_telegram_bot()

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/settings", tags=["Settings & Maintenance"])


class FactoryResetRequest(BaseModel):
    admin_password: str = Field(..., description="Password akun admin aktif untuk otorisasi tindakan kritis")
    include_sample_products: bool = Field(True, description="Jika True, mengembalikan 25 katalog produk sampel retail")
    reset_store_profile: bool = Field(True, description="Jika True, mengembalikan profil toko ke default EMS SOFT")


class PPNConfigOut(BaseModel):
    """⚡ PPN-001 (FASE 3): konfigurasi PPN efektif yang dibaca klien desktop."""
    ppn_rate: float = Field(..., description="Tarif PPN aktif dalam persen (0 = PPN nonaktif)")
    ppn_active: bool = Field(..., description="True bila tarif > 0 dan pajak dihitung")
    price_includes_tax: bool = Field(
        False, description="True bila harga jual produk sudah INKLUSIF PPN (ritel modern), False bila EKSKLUSIF PPN"
    )


@router.get("/ppn", response_model=PPNConfigOut)
def get_ppn_config(current_user: User = Depends(get_current_user)):
    """
    ⚡ PPN-001 (FASE 3): Sumber TUNGGAL tarif PPN bagi klien desktop.

    Dipakai oleh layar kasir (menghitung total tagihan) dan modul cetak label rak
    (menampilkan harga yang benar-benar dibayar konsumen). Tarif tidak pernah
    diambil dari konfigurasi station agar seluruh station memakai tarif server
    yang sama.
    """
    rate = float(getattr(settings, "PPN_RATE", 0.0) or 0.0)
    includes_tax = bool(getattr(settings, "PRICE_INCLUDES_TAX", False))
    return {
        "ppn_rate": rate,
        "ppn_active": rate > 0.0,
        "price_includes_tax": includes_tax and (rate > 0.0),
    }


@router.post("/factory-reset")
def execute_database_factory_reset(
    payload: FactoryResetRequest,
    current_user: User = Depends(require_permission("settings_database_reset")),
    db: Session = Depends(get_db)
):
    """
    ⚡ ADMIN-ONLY: Reset Database & Restore Default Store Data (Factory Reset).
    Membersihkan seluruh data transaksi, penjualan kasir, riwayat shift, log mutasi kas & stok,
    retur, pembelian PO/BPB, dan rekonsiliasi opname.
    Kemudian mengembalikan role dan user default (admin, kasir1, spv1, gudang1),
    profil toko standar, satuan, kategori, rak, dan (opsional) data produk demo.
    """
    # 1. Verifikasi Eksplisit Role Administrator
    if not current_user.role or current_user.role.name != "Admin":
        logger.warning(f"Percobaan Factory Reset ditolak: User '{current_user.username}' bukan Role Admin.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses Ditolak: Hanya pengguna dengan Role Administrator yang memiliki wewenang untuk melakukan Factory Reset Database!"
        )

    # 2. Verifikasi Password Administrator dengan lockout (konsisten dengan /verify-admin)
    verify_user_password_with_lockout(
        db, current_user, payload.admin_password,
        context_label="factory-reset",
        invalid_prefix="Password konfirmasi Administrator salah! Tindakan reset database dibatalkan demi keamanan.",
    )

    # 3. Blokir jika masih ada sesi shift kasir aktif
    open_shifts = db.query(ShiftLog).filter(ShiftLog.status == ShiftStatusEnum.OPEN).all()
    if open_shifts:
        shift_details = ", ".join([f"Shift #{s.shift_number} (Toko #{s.store_id})" for s in open_shifts])
        logger.warning(f"Percobaan Factory Reset ditolak: Ditemukan shift aktif ({shift_details}).")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Factory Reset tidak dapat dijalankan saat masih ada sesi shift kasir aktif ({shift_details}). Tutup seluruh shift kasir terlebih dahulu!"
        )

    actor_username = current_user.username
    logger.warning(f"Memulai Database Factory Reset oleh Admin '{actor_username}'...")
    append_security_audit_file(
        "FACTORY_RESET_START",
        actor_username,
        f"reset_store_profile={payload.reset_store_profile} include_sample_products={payload.include_sample_products}",
    )

    bind_engine = db.get_bind()
    is_mysql = bind_engine.dialect.name == "mysql" if bind_engine else ("mysql" in str(engine.url))

    # 3.5 Guard MySQL: cegah menumpuk reset saat transaksi lain masih aktif/ROLLING BACK
    if is_mysql:
        db.commit()  # Release current session's read trx so INNODB_TRX check ignores self
        try:
            rb_row = db.execute(text(
                "SELECT trx_mysql_thread_id, trx_state, trx_rows_modified FROM information_schema.INNODB_TRX "
                "WHERE trx_mysql_thread_id != CONNECTION_ID() "
                "AND trx_state IN ('ROLLING BACK', 'RUNNING') LIMIT 1;"
            )).fetchone()
        except Exception:
            rb_row = None
        if rb_row:
            msg = (
                f"Database MySQL sedang menjalankan transaksi lain "
                f"(thread {rb_row[0]}, status {rb_row[1]}, ~{rb_row[2]} baris). "
                f"Harap tunggu hingga selesai lalu coba Reset Database kembali."
            )
            logger.error(f"Factory Reset ditunda: {msg}")
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)

    # 4. Automatic Safety Net Backup sebelum penghapusan data (WAJIB berhasil sebelum wipe)
    try:
        from tools.backup_db import run_mysql_backup, run_sqlite_backup, ensure_writable_output_dir
        project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        safety_dir = ensure_writable_output_dir(os.path.join(project_root, "backups", "safety_net"))
        if is_mysql:
            safety_res = run_mysql_backup(output_dir=safety_dir, verify_restore=False)
        else:
            safety_res = run_sqlite_backup(output_dir=safety_dir)
        logger.info(f"Safety net backup berhasil dibuat otomatis sebelum reset: {safety_res.get('backup_file')}")
    except Exception as bkp_err:
        logger.error(f"Gagal membuat safety net backup otomatis sebelum factory reset: {bkp_err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gagal membuat cadangan darurat (Safety Net Backup). Demi melindungi data dari kehilangan permanen, proses Factory Reset dibatalkan otomatis."
        )

    from app.database import RESTORE_LOCK_FILE
    reset_lock_created = False
    fk_disabled = False
    lock_timeout_set = False
    try:
        try:
            with open(RESTORE_LOCK_FILE, "w", encoding="utf-8") as lf:
                lf.write(f"factory-reset:{actor_username}")
            reset_lock_created = True
        except Exception as lf_err:
            logger.warning(f"Gagal membuat lock file pemeliharaan reset: {lf_err}")

        # 5. Nonaktifkan Foreign Key Checks sementara untuk memastikan penghapusan bersih
        if is_mysql:
            db.commit()  # Release read snapshot before DDL TRUNCATE
            try:
                db.execute(text("SET SESSION lock_wait_timeout = 30;"))
                lock_timeout_set = True
            except Exception:
                pass
            db.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
        else:
            db.execute(text("PRAGMA foreign_keys = OFF;"))
        fk_disabled = True

        # 6. Hapus seluruh record dari semua tabel operasional, akuntansi, HR, audit, transaksi, dan master data
        # Menggunakan Base.metadata.sorted_tables secara terbalik agar tabel baru ikut ter-reset otomatis.
        for tbl in reversed(Base.metadata.sorted_tables):
            if tbl.name in ("warehouses_stores", "racks_shelves") and not payload.reset_store_profile:
                continue
            if is_mysql:
                try:
                    db.execute(text(f"TRUNCATE TABLE `{tbl.name}`;"))
                except Exception as trunc_err:
                    err_s = str(trunc_err).lower()
                    if "1142" in err_s or "denied" in err_s:
                        logger.warning(f"TRUNCATE `{tbl.name}` ditolak hak akses ({trunc_err}); fallback ke DELETE.")
                        db.execute(tbl.delete())
                    else:
                        raise
            else:
                db.execute(tbl.delete())

        # 7. Aktifkan kembali Foreign Key Checks
        if is_mysql:
            db.execute(text("SET FOREIGN_KEY_CHECKS = 1;"))
        else:
            db.execute(text("PRAGMA foreign_keys = ON;"))
        fk_disabled = False

        db.expunge_all()
        db.commit()
        logger.info("Pembersihan tabel database selesai. Memulai restore data default...")

        # 8. Restore User, Role, Store, Racks, Units, Categories, Sample Products, & Chart of Accounts
        seed_initial_data(
            db,
            include_sample_products=payload.include_sample_products,
            admin_password=payload.admin_password,
        )
        seeded_accounts = db.info.pop("_seeded_accounts", None) or [{"username": "admin", "role": "Admin"}]
        seed_default_chart_of_accounts(db)
        record_audit_log(
            db,
            type("_Actor", (), {"id": None, "username": actor_username, "warehouse_store_id": None})(),
            "FACTORY_RESET_COMPLETE",
            "database",
            None,
            f"Factory reset oleh '{actor_username}' (sample={payload.include_sample_products}, reset_profile={payload.reset_store_profile})",
        )
        db.commit()
        db.expunge_all()

        # 9. Auto-Sync Master Data ke SQLite Lokal jika MySQL Aktif
        if is_mysql:
            try:
                from app.sync_service import sync_mysql_to_sqlite_mirror
                sync_mysql_to_sqlite_mirror(mysql_session=db)
            except Exception as sync_err:
                logger.warning(f"Mirror sync post-reset warning: {sync_err}")

        logger.info("Factory reset & database restore sukses 100%!")
        return {
            "status": "success",
            "message": "Database berhasil direset ke kondisi toko baru dan seluruh Role & User default telah direstore.",
            "sample_products_included": payload.include_sample_products,
            "default_accounts": seeded_accounts,
        }

    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Gagal melakukan Factory Reset: {e}", exc_info=True)
        err_l = str(e).lower()
        if any(k in err_l for k in ("1205", "lock wait timeout", "metadata lock")):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Reset Database dibatalkan karena tabel masih terkunci oleh transaksi MySQL lain. Tunggu beberapa saat hingga rollback/transaksi selesai lalu coba lagi."
            )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Gagal mereset database karena kesalahan internal server."
        )
    finally:
        # SET FOREIGN_KEY_CHECKS bersifat session-level dan TIDAK ikut rollback.
        # Tanpa ini, koneksi pooled tetap tanpa FK check setelah reset gagal.
        if fk_disabled or lock_timeout_set:
            try:
                if fk_disabled:
                    db.execute(text(
                        "SET FOREIGN_KEY_CHECKS = 1;" if is_mysql else "PRAGMA foreign_keys = ON;"
                    ))
                if lock_timeout_set and is_mysql:
                    db.execute(text("SET SESSION lock_wait_timeout = DEFAULT;"))
                db.commit()
            except Exception as fk_err:
                logger.warning(f"Gagal memulihkan session variable DB: {fk_err}")
        if reset_lock_created:
            try:
                if os.path.exists(RESTORE_LOCK_FILE):
                    os.remove(RESTORE_LOCK_FILE)
            except Exception as lf_err:
                logger.warning(f"Gagal menghapus lock file pemeliharaan reset: {lf_err}")


# =============================================================================
# INTERACTIVE TELEGRAM BOT CONFIG & OTP PAIRING
# =============================================================================

class TelegramBotConfigUpdate(BaseModel):
    bot_token: Optional[str] = Field(None, description="Token bot Telegram (kosongkan jika tidak mengubah token)")
    is_enabled: bool = Field(True, description="Aktifkan worker long-polling Telegram Bot")
    clear_token: bool = Field(False, description="Hapus token tersimpan di server")


class TelegramPairCodeRequest(BaseModel):
    user_id: int = Field(..., gt=0, description="ID user TOKOKU yang akan diberi kode pairing")
    can_view_hpp: bool = Field(False, description="Izinkan akses HPP, Margin, & Laba (Auditor/Owner)")


def _is_admin_user(user: User) -> bool:
    role_name = str(getattr(getattr(user, "role", None), "name", "") or "").strip().lower()
    return role_name == "admin" or has_permission(user, "*")


def _check_store_admin_scope(current_user: User, target_user: User) -> None:
    if _is_admin_user(target_user) and not _is_admin_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya Administrator yang dapat menautkan atau mengubah binding Telegram akun Administrator.",
        )
    if target_user.warehouse_store_id is None:
        # Non-admin cabang tidak boleh memodifikasi akun pusat/lintas cabang
        if not _is_global_store_actor(current_user):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses ditolak: Hanya admin pusat yang dapat mengelola akun lintas cabang.",
            )
        return
    enforce_store_access(
        current_user,
        target_user.warehouse_store_id,
        "Akses ditolak: Pengguna target berasal dari cabang lain.",
    )


def _build_telegram_config_payload(db: Session) -> dict:
    from app.services.telegram.adapter import decrypt_bot_token, mask_bot_token
    from app.services.telegram.manager import get_bot_runtime_status

    cfg = db.query(TelegramBotConfig).order_by(TelegramBotConfig.id.asc()).first()
    env_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    stored_token = decrypt_bot_token(cfg.bot_token_enc) if cfg else ""
    effective_token = stored_token or env_token
    runtime = get_bot_runtime_status()
    return {
        "has_token": bool(effective_token),
        "token_masked": mask_bot_token(effective_token) if effective_token else "",
        "is_enabled": bool(cfg.is_enabled) if cfg else bool(env_token),
        "last_update_id": cfg.last_update_id if cfg else None,
        "poller_running": runtime["running"],
        "poller_error": runtime["last_error"],
    }


@router.get("/telegram/config")
def get_telegram_bot_config(
    current_user: User = Depends(require_permission("settings_telegram")),
    db: Session = Depends(get_db),
):
    q_u = db.query(User, Role, WarehouseStore)\
        .outerjoin(Role, Role.id == User.role_id)\
        .outerjoin(WarehouseStore, WarehouseStore.id == User.warehouse_store_id)\
        .filter(
            User.is_active == True,
            or_(Role.is_manager == True, func.lower(Role.name) == "admin"),
        )
    if not _is_global_store_actor(current_user) and current_user.warehouse_store_id is not None:
        q_u = q_u.filter(User.warehouse_store_id == current_user.warehouse_store_id)
    if not _is_admin_user(current_user):
        q_u = q_u.filter(func.lower(func.coalesce(Role.name, "")) != "admin")

    eligible_users = [
        {
            "id": u.id,
            "full_name": u.full_name,
            "username": u.username,
            "role_name": r.name if r else "-",
            "store_id": u.warehouse_store_id,
            "store_name": st.name if st else "Semua Cabang",
        }
        for u, r, st in q_u.order_by(User.id.asc()).all()
    ]
    payload = _build_telegram_config_payload(db)
    payload["eligible_users"] = eligible_users
    return payload


@router.put("/telegram/config")
async def save_telegram_bot_config(
    payload: TelegramBotConfigUpdate,
    current_user: User = Depends(require_permission("settings_telegram")),
    db: Session = Depends(get_db),
):
    if not _is_global_store_actor(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak: Hanya Admin pusat yang dapat mengubah konfigurasi Bot Telegram global.",
        )
    cfg = db.query(TelegramBotConfig).order_by(TelegramBotConfig.id.asc()).first()
    if cfg is None:
        cfg = TelegramBotConfig(id=1, bot_token_enc="", is_enabled=bool(payload.is_enabled))
        db.add(cfg)

    if payload.clear_token:
        cfg.bot_token_enc = ""
    elif payload.bot_token is not None and payload.bot_token.strip():
        from app.services.telegram.adapter import encrypt_bot_token

        cfg.bot_token_enc = encrypt_bot_token(payload.bot_token.strip())

    cfg.is_enabled = bool(payload.is_enabled)
    cfg.updated_at = get_now_wib_naive()
    token_changed = bool(payload.clear_token or (payload.bot_token is not None and payload.bot_token.strip()))
    record_audit_log(
        db,
        current_user,
        "TELEGRAM_CONFIG_UPDATE",
        "telegram_bot",
        1,
        f"is_enabled={cfg.is_enabled}, clear_token={bool(payload.clear_token)}, token_changed={token_changed}",
    )
    db.commit()

    await reload_telegram_bot()
    return _build_telegram_config_payload(db)


@router.get("/telegram/bindings")
def list_telegram_bindings(
    current_user: User = Depends(require_permission("settings_telegram")),
    db: Session = Depends(get_db),
):
    q = db.query(TelegramBinding, User, Role, WarehouseStore)\
        .join(User, User.id == TelegramBinding.user_id)\
        .outerjoin(Role, Role.id == User.role_id)\
        .outerjoin(WarehouseStore, WarehouseStore.id == User.warehouse_store_id)
    if not _is_global_store_actor(current_user) and current_user.warehouse_store_id is not None:
        q = q.filter(User.warehouse_store_id == current_user.warehouse_store_id)

    rows = q.order_by(TelegramBinding.id.desc()).all()
    if rows:
        from app.services.telegram.adapter import _resolve_role_and_stores
    results = []
    for binding, usr, role_obj, store_obj in rows:
        tg_role, _ = _resolve_role_and_stores(db, usr, bool(binding.can_view_hpp))
        results.append({
            "id": binding.id,
            "user_id": usr.id,
            "user_full_name": usr.full_name,
            "user_username": usr.username,
            "role_name": role_obj.name if role_obj else "-",
            "store_id": usr.warehouse_store_id,
            "store_name": store_obj.name if store_obj else "Semua Cabang",
            "chat_id": str(binding.chat_id),
            "telegram_username": binding.username or "-",
            "effective_bot_role": tg_role,
            "can_view_hpp": bool(binding.can_view_hpp),
            "is_active": bool(binding.is_active),
            "created_at": binding.created_at.strftime("%Y-%m-%d %H:%M") if binding.created_at else "-",
            "last_active_at": binding.last_active_at.strftime("%Y-%m-%d %H:%M") if binding.last_active_at else "-",
        })
    return results


@router.post("/telegram/pair-code")
def create_telegram_pair_code(
    payload: TelegramPairCodeRequest,
    current_user: User = Depends(require_permission("settings_telegram")),
    db: Session = Depends(get_db),
):
    target_user = db.query(User).filter(User.id == payload.user_id, User.is_active == True).first()
    if not target_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengguna tidak ditemukan atau tidak aktif.",
        )
    _check_store_admin_scope(current_user, target_user)
    if payload.can_view_hpp:
        from app.auth import can_view_cost, has_permission
        if not (has_permission(current_user, "*") or can_view_cost(current_user)):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses Ditolak: Anda tidak memiliki izin melihat HPP/margin untuk menerbitkan pairing HPP.",
            )

    try:
        from app.services.telegram.adapter import TelegramPairingService

        code, expires_at = TelegramPairingService.generate_pairing_code(
            db,
            user_id=target_user.id,
            can_view_hpp=payload.can_view_hpp,
            created_by=current_user.id,
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    record_audit_log(
        db,
        current_user,
        "TELEGRAM_PAIR_CODE",
        "telegram_binding",
        target_user.id,
        f"Kode pairing Telegram dibuat untuk '{target_user.username}' (can_view_hpp={bool(payload.can_view_hpp)})",
        store_id=target_user.warehouse_store_id,
    )
    db.commit()
    return {
        "code": code,
        "expires_at": expires_at.strftime("%Y-%m-%d %H:%M:%S"),
        "ttl_seconds": 300,
        "user_id": target_user.id,
        "user_full_name": target_user.full_name,
    }


@router.post("/telegram/bindings/{binding_id}/toggle")
def toggle_telegram_binding(
    binding_id: int,
    current_user: User = Depends(require_permission("settings_telegram")),
    db: Session = Depends(get_db),
):
    binding = db.query(TelegramBinding).filter(TelegramBinding.id == binding_id).first()
    if not binding:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Binding Telegram tidak ditemukan.")
    target_user = db.query(User).filter(User.id == binding.user_id).first()
    if target_user:
        _check_store_admin_scope(current_user, target_user)

    binding.is_active = not bool(binding.is_active)
    record_audit_log(
        db,
        current_user,
        "TELEGRAM_BINDING_TOGGLE",
        "telegram_binding",
        binding.id,
        f"Binding Telegram #{binding.id} (user_id={binding.user_id}) diubah is_active={binding.is_active}",
        store_id=(target_user.warehouse_store_id if target_user else None),
    )
    db.commit()
    return {"id": binding.id, "is_active": bool(binding.is_active)}
