import os
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import Optional

from app.database import get_db, engine
from app.config import settings
from app.models import (
    User, Role, WarehouseStore, RackShelf, Category, Unit, Product,
    Promotion, Customer, ProductStock, StockMovement,
    DailyStockBalance, MonthlyStockBalance, PriceTagQueue,
    StockOpnameSession, StockOpnameItem, StockOpnameRevision,
    ShiftLog, ShiftStatusEnum, CashMovement, Transaction, TransactionDetail, TransactionPayment,
    DailyClosing, MonthlyClosing, POSTerminal, Supplier,
    PurchaseRequest, PurchaseRequestDetail, PurchaseOrder,
    PurchaseOrderDetail, GoodsReceipt, GoodsReceiptDetail,
    PurchaseReturn, PurchaseReturnDetail,
    SalesReturn, SalesReturnDetail,
    AccountsPayable, PayableInstallment, AccountsReceivable, ReceivableInstallment,
    JournalEntry, JournalLine, ProductAvgCost,
    CustomerPointMutation, ProductPriceHistory, Account
)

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

        # 6. Hapus seluruh record dari semua tabel operasional, jurnal akuntansi, transaksi, dan master data
        if is_mysql:
            table_names = [
                "journal_lines", "journal_entries", "accounts",
                "product_avg_costs",
                "payable_installments", "accounts_payable",
                "receivable_installments", "accounts_receivable",
                "sales_return_details", "sales_returns",
                "purchase_return_details", "purchase_returns",
                "goods_receipt_details", "goods_receipts",
                "purchase_order_details", "purchase_orders",
                "purchase_request_details", "purchase_requests",
                "transaction_payments", "transaction_details", "transactions",
                "cash_movements", "shift_logs",
                "daily_closings", "monthly_closings",
                "stock_opname_revisions", "stock_opname_items", "stock_opname_sessions",
                "price_tag_queues", "daily_stock_balances", "monthly_stock_balances",
                "stock_movements", "product_stocks",
                "product_price_histories", "customer_point_mutations",
                "promotions", "customers", "products", "suppliers",
                "pos_terminals", "racks_shelves", "units", "categories",
                "users", "roles"
            ]
            if payload.reset_store_profile:
                table_names.append("warehouses_stores")

            # ⚡ ATOMIK DML: Gunakan DELETE FROM (bukan TRUNCATE) agar seluruh operasi terikat dalam 1 transaksi
            # yang bisa di-rollback 100% jika terjadi kegagalan di tengah proses.
            for tbl in table_names:
                db.execute(text(f"DELETE FROM `{tbl}`;"))
        else:
            db.query(JournalLine).delete(synchronize_session=False)
            db.query(JournalEntry).delete(synchronize_session=False)
            db.query(Account).delete(synchronize_session=False)
            db.query(ProductAvgCost).delete(synchronize_session=False)
            db.query(PayableInstallment).delete(synchronize_session=False)
            db.query(AccountsPayable).delete(synchronize_session=False)
            db.query(ReceivableInstallment).delete(synchronize_session=False)
            db.query(AccountsReceivable).delete(synchronize_session=False)
            db.query(SalesReturnDetail).delete(synchronize_session=False)
            db.query(SalesReturn).delete(synchronize_session=False)
            db.query(PurchaseReturnDetail).delete(synchronize_session=False)
            db.query(PurchaseReturn).delete(synchronize_session=False)
            db.query(GoodsReceiptDetail).delete(synchronize_session=False)
            db.query(GoodsReceipt).delete(synchronize_session=False)
            db.query(PurchaseOrderDetail).delete(synchronize_session=False)
            db.query(PurchaseOrder).delete(synchronize_session=False)
            db.query(PurchaseRequestDetail).delete(synchronize_session=False)
            db.query(PurchaseRequest).delete(synchronize_session=False)
            db.query(TransactionPayment).delete(synchronize_session=False)
            db.query(TransactionDetail).delete(synchronize_session=False)
            db.query(Transaction).delete(synchronize_session=False)
            db.query(CashMovement).delete(synchronize_session=False)
            db.query(ShiftLog).delete(synchronize_session=False)
            db.query(DailyClosing).delete(synchronize_session=False)
            db.query(MonthlyClosing).delete(synchronize_session=False)
            db.query(StockOpnameRevision).delete(synchronize_session=False)
            db.query(StockOpnameItem).delete(synchronize_session=False)
            db.query(StockOpnameSession).delete(synchronize_session=False)
            db.query(PriceTagQueue).delete(synchronize_session=False)
            db.query(DailyStockBalance).delete(synchronize_session=False)
            db.query(MonthlyStockBalance).delete(synchronize_session=False)
            db.query(StockMovement).delete(synchronize_session=False)
            db.query(ProductStock).delete(synchronize_session=False)
            db.query(ProductPriceHistory).delete(synchronize_session=False)
            db.query(CustomerPointMutation).delete(synchronize_session=False)
            db.query(Promotion).delete(synchronize_session=False)
            db.query(Customer).delete(synchronize_session=False)
            db.query(Product).delete(synchronize_session=False)
            db.query(Supplier).delete(synchronize_session=False)
            db.query(POSTerminal).delete(synchronize_session=False)
            db.query(RackShelf).delete(synchronize_session=False)
            db.query(Unit).delete(synchronize_session=False)
            db.query(Category).delete(synchronize_session=False)
            db.query(User).delete(synchronize_session=False)
            if payload.reset_store_profile:
                db.query(WarehouseStore).delete(synchronize_session=False)
            db.query(Role).delete(synchronize_session=False)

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
