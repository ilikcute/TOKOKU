import os
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import Optional

from app.database import get_db, engine, Base
from app.config import settings
from app.models import User, ShiftLog, ShiftStatusEnum

from app.auth import get_current_user, require_permission, verify_password
from app.seed_data import seed_initial_data
from app.services.account_seed import seed_default_chart_of_accounts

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

    # 2. Verifikasi Password Administrator yang Sedang Login
    if not verify_password(payload.admin_password, current_user.password_hash):
        logger.warning(f"Percobaan Factory Reset ditolak: Password admin salah untuk user '{current_user.username}'.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password konfirmasi Administrator salah! Tindakan reset database dibatalkan demi keamanan."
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

    logger.warning(f"Memulai Database Factory Reset oleh Admin '{current_user.username}'...")

    bind_engine = db.get_bind()
    is_mysql = bind_engine.dialect.name == "mysql" if bind_engine else ("mysql" in str(engine.url))

    # 4. Automatic Safety Net Backup sebelum penghapusan data (WAJIB berhasil sebelum wipe)
    try:
        from tools.backup_db import run_mysql_backup, run_sqlite_backup
        safety_dir = os.path.join("backups", "safety_net")
        os.makedirs(safety_dir, exist_ok=True)
        if is_mysql:
            safety_res = run_mysql_backup(output_dir=safety_dir, verify_restore=False)
        else:
            safety_res = run_sqlite_backup(output_dir=safety_dir)
        logger.info(f"Safety net backup berhasil dibuat otomatis sebelum reset: {safety_res.get('backup_file')}")
    except Exception as bkp_err:
        logger.error(f"Gagal membuat safety net backup otomatis sebelum factory reset: {bkp_err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal membuat cadangan darurat (Safety Net Backup): {str(bkp_err)}. Demi melindungi data dari kehilangan permanen, proses Factory Reset dibatalkan otomatis."
        )

    fk_disabled = False
    try:
        # 5. Nonaktifkan Foreign Key Checks sementara untuk memastikan penghapusan bersih
        if is_mysql:
            db.execute(text("SET FOREIGN_KEY_CHECKS = 0;"))
        else:
            db.execute(text("PRAGMA foreign_keys = OFF;"))
        fk_disabled = True

        # 6. Hapus seluruh record dari semua tabel operasional, akuntansi, HR, audit, transaksi, dan master data
        # Menggunakan Base.metadata.sorted_tables secara terbalik agar tabel baru ikut ter-reset otomatis.
        for tbl in reversed(Base.metadata.sorted_tables):
            if tbl.name == "warehouses_stores" and not payload.reset_store_profile:
                continue
            if is_mysql:
                db.execute(text(f"DELETE FROM `{tbl.name}`;"))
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
        seed_initial_data(db, include_sample_products=payload.include_sample_products)
        seed_default_chart_of_accounts(db)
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
            "default_accounts": [
                {"username": "admin", "role": "Admin"},
                {"username": "kasir1", "role": "Cashier"},
                {"username": "spv1", "role": "Supervisor"},
                {"username": "gudang1", "role": "Warehouse"}
            ]
        }

    except Exception as e:
        db.rollback()
        logger.error(f"Gagal melakukan Factory Reset: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Gagal mereset database: {str(e)}"
        )
    finally:
        # SET FOREIGN_KEY_CHECKS bersifat session-level dan TIDAK ikut rollback.
        # Tanpa ini, koneksi pooled tetap tanpa FK check setelah reset gagal.
        if fk_disabled:
            try:
                db.execute(text(
                    "SET FOREIGN_KEY_CHECKS = 1;" if is_mysql else "PRAGMA foreign_keys = ON;"
                ))
                db.commit()
            except Exception as fk_err:
                logger.warning(f"Gagal memulihkan FOREIGN_KEY_CHECKS: {fk_err}")
