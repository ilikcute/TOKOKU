from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.auth import get_current_user, require_permission
from app.sync_service import (
    get_sync_status,
    sync_mysql_to_sqlite_mirror,
    sync_offline_trxs_to_mysql
)

router = APIRouter(prefix="/api/sync", tags=["Database Offline Synchronization"])

@router.get("/status")
def api_get_sync_status(current_user: User = Depends(get_current_user)):
    """
    Mengambil status koneksi database MySQL, replika SQLite lokal,
    dan jumlah antrian transaksi offline yang belum tersinkron.
    """
    return get_sync_status()

@router.post("/mirror-to-sqlite")
def api_trigger_mirror_sync(
    background_tasks: BackgroundTasks,
    current_user: User = Depends(require_permission("settings_db"))
):
    """
    Trigger manual / otomatis untuk menyinkronkan seluruh Master Data
    dari MySQL Server ke Database SQLite Lokal (tokoku.db).
    """
    result = sync_mysql_to_sqlite_mirror(mode="full")
    if not result.get("success"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.get("message", "Gagal melakukan sinkronisasi ke SQLite lokal.")
        )
    return result

@router.post("/delta-to-sqlite")
def api_trigger_delta_sync(
    current_user: User = Depends(require_permission("settings_db"))
):
    """
    Trigger sinkronisasi delta ringkas: Hanya menarik data master yang
    mengalami perubahan sejak last_sync_time menggunakan INSERT OR REPLACE INTO di SQLite.
    """
    result = sync_mysql_to_sqlite_mirror(mode="delta")
    if not result.get("success"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.get("message", "Gagal melakukan delta sync ke SQLite lokal.")
        )
    return result

@router.post("/upload-offline-trxs")
def api_trigger_upload_offline_trxs(
    current_user: User = Depends(require_permission(["settings_db", "pos"]))
):
    """
    Mengunggah transaksi & pelanggan yang dibuat saat mode offline di SQLite
    ke Database MySQL Server.
    """
    result = sync_offline_trxs_to_mysql()
    if not result.get("success"):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.get("message", "Gagal mengunggah transaksi offline ke MySQL.")
        )
    return result
