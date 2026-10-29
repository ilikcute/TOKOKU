"""
Document Number Generator Service (Sistem Penomoran Dokumen Aman-Konkurensi)
Menyediakan standardisasi generator nomor unik berurutan di seluruh aplikasi TOKOKU:
- KKSO (Kertas Kerja Stock Opname): KKSO-YYYYMMDD-XXX
- Voucher Kas / Cash Movements: KK/KM/CD/FA-YYYYMMDD-STORE-XXXX-MS-SALT
- Pengadaan / Procurement: PR, PO, BPB, RET-YYYYMMDD-XXXX
- Angsuran / Installments: AP/AR-PAY-YYYYMMDD-XXXX
"""

import re
import uuid
import time
import logging
from datetime import datetime, date
from typing import Optional, Any, Callable
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.utils.timezone import get_today_wib

logger = logging.getLogger("tokoku.document_number")


def parse_max_sequence(existing_numbers: list[str], prefix_pattern: str) -> int:
    """
    Mengekstrak nilai urutan (sequence) maksimum dari daftar nomor dokumen yang cocok.
    Contoh: dari ['KKSO-20261013-001', 'KKSO-20261013-002'], mengembalikan 2.
    """
    max_seq = 0
    regex = re.compile(rf"^{re.escape(prefix_pattern)}(\d+)")
    for num_str in existing_numbers:
        if not num_str:
            continue
        match = regex.search(str(num_str).strip())
        if match:
            try:
                seq_val = int(match.group(1))
                if seq_val > max_seq:
                    max_seq = seq_val
            except ValueError:
                pass
    return max_seq


def generate_document_number(
    db: Session,
    model: Any,
    column: Any,
    prefix: str,
    date_obj: Optional[date] = None,
    pad_digits: int = 4,
    store_id: Optional[int] = None,
    with_salt: bool = False,
    max_retries: int = 10
) -> str:
    """
    Menghasilkan nomor dokumen berikutnya yang aman dari benturan konkurensi.
    - Mencari urutan tertinggi hari ini (MAX sequence, bukan sekadar COUNT) agar celah
      akibat pembatalan / penghapusan tidak memicu duplikasi.
    - Melakukan loop verifikasi anti-tabrakan sebelum nomor dikembalikan.
    """
    d_obj = date_obj or get_today_wib()
    today_str = d_obj.strftime("%Y%m%d")

    # Format dasar prefix tanggal
    base_prefix = f"{prefix}-{today_str}-"
    if store_id is not None and with_salt:
        base_prefix = f"{prefix}-{today_str}-{store_id}-"

    # Query seluruh nomor dokumen yang ada untuk hari ini
    rows = db.query(column).filter(column.like(f"{base_prefix}%")).all()
    existing_list = [r[0] for r in rows if r and r[0]]

    max_seq = parse_max_sequence(existing_list, base_prefix)
    candidate_seq = max_seq + 1

    for attempt in range(max_retries):
        if with_salt:
            time_ms = int(time.time() * 1000) % 1000
            salt = uuid.uuid4().hex[:4].upper()
            if store_id is not None:
                candidate = f"{prefix}-{today_str}-{store_id}-{candidate_seq:0{pad_digits}d}-{time_ms:03d}-{salt}"
            else:
                candidate = f"{prefix}-{today_str}-{candidate_seq:0{pad_digits}d}-{time_ms:03d}-{salt}"
        else:
            candidate = f"{base_prefix}{candidate_seq:0{pad_digits}d}"

        # Periksa apakah nomor kandidat sudah eksis di DB (double check)
        exists = db.query(model).filter(column == candidate).first()
        if not exists:
            try:
                from app.models import JournalEntry
                if db.query(JournalEntry.id).filter(JournalEntry.source_ref == candidate).first():
                    exists = True
            except Exception:
                pass
        if not exists:
            return candidate

        # Jika sudah ada (race condition), geser nomor urut ke atas
        candidate_seq += 1

    # Fallback darurat jika seluruh retry bentrok: tambahkan suffix acak
    emergency_salt = uuid.uuid4().hex[:4].upper()
    return f"{base_prefix}{candidate_seq:0{pad_digits}d}-{emergency_salt}"


# =============================================================================
# DOMAIN-SPECIFIC NUMBER GENERATORS
# =============================================================================

def generate_kkso_number(
    db: Session,
    date_obj: Optional[date] = None,
    store_id: Optional[int] = None
) -> str:
    """
    Menghasilkan Nomor Kertas Kerja Stock Opname (Format: KKSO-YYYYMMDD-XXX).
    """
    from app.models import StockOpnameSession
    return generate_document_number(
        db=db,
        model=StockOpnameSession,
        column=StockOpnameSession.opname_no,
        prefix="KKSO",
        date_obj=date_obj,
        pad_digits=3,
        store_id=None,
        with_salt=False
    )


def generate_voucher_number(
    db: Session,
    movement_type: Any,
    store_id: int = 1,
    date_obj: Optional[date] = None
) -> str:
    """
    Menghasilkan Nomor Bukti Kasir (Voucher Kas):
    KK-YYYYMMDD-STORE-XXXX-MS-SALT (Beban / Pengeluaran)
    KM-YYYYMMDD-STORE-XXXX-MS-SALT (Pemasukan / Lain-lain)
    CD-YYYYMMDD-STORE-XXXX-MS-SALT (Setoran Brankas)
    FA-YYYYMMDD-STORE-XXXX-MS-SALT (Tambah Modal Kasir)
    """
    from app.models import CashMovement, CashMovementEnum
    prefix_map = {
        CashMovementEnum.EXPENSE: "KK",
        CashMovementEnum.PAID_OUT: "KK",
        CashMovementEnum.OTHER_INCOME: "KM",
        CashMovementEnum.CASH_DROP: "CD",
        CashMovementEnum.FLOAT_ADD: "FA"
    }
    prefix = prefix_map.get(movement_type, "KM")
    return generate_document_number(
        db=db,
        model=CashMovement,
        column=CashMovement.voucher_no,
        prefix=prefix,
        date_obj=date_obj,
        pad_digits=4,
        store_id=store_id,
        with_salt=True
    )


def generate_procurement_number(
    db: Session,
    doc_type: str,
    date_obj: Optional[date] = None,
    store_id: Optional[int] = None,
    with_salt: bool = False
) -> str:
    """
    Menghasilkan Nomor Dokumen Pengadaan (Procurement Modul 7):
    - PR: Purchase Request (PR-YYYYMMDD-XXXX)
    - PO: Purchase Order (PO-YYYYMMDD-XXXX)
    - BPB: Bukti Penerimaan Barang / Goods Receipt (BPB-YYYYMMDD-XXXX)
    - RET: Purchase Return (RET-YYYYMMDD-XXXX)
    """
    from app.models import PurchaseRequest, PurchaseOrder, GoodsReceipt, PurchaseReturn

    mapping = {
        "PR": (PurchaseRequest, PurchaseRequest.request_no, "PR"),
        "PO": (PurchaseOrder, PurchaseOrder.po_no, "PO"),
        "BPB": (GoodsReceipt, GoodsReceipt.receipt_no, "BPB"),
        "GR": (GoodsReceipt, GoodsReceipt.receipt_no, "BPB"),
        "RET": (PurchaseReturn, PurchaseReturn.return_no, "RET")
    }

    doc_key = doc_type.upper()
    if doc_key not in mapping:
        raise ValueError(f"Tipe dokumen pengadaan tidak dikenal: {doc_type}")

    model_cls, col_attr, prefix_str = mapping[doc_key]
    return generate_document_number(
        db=db,
        model=model_cls,
        column=col_attr,
        prefix=prefix_str,
        date_obj=date_obj,
        pad_digits=4,
        store_id=store_id,
        with_salt=with_salt
    )


def generate_installment_number(
    db: Session,
    model: Any,
    prefix: str,
    date_obj: Optional[date] = None,
    store_id: Optional[int] = None,
    with_salt: bool = False
) -> str:
    """
    Menghasilkan nomor bukti pembayaran angsuran utang/piutang (Modul 5):
    Contoh: AP-PAY-YYYYMMDD-XXXX atau AR-PAY-YYYYMMDD-XXXX.
    Mendukung store_id dan with_salt untuk ketahanan konkurensi multi-kasir.
    """
    return generate_document_number(
        db=db,
        model=model,
        column=model.installment_no,
        prefix=prefix,
        date_obj=date_obj,
        pad_digits=4,
        store_id=store_id,
        with_salt=with_salt
    )


def generate_promotion_code(
    db: Session,
    max_retries: int = 20
) -> str:
    """
    Menghasilkan kode promosi otomatis (Format: PRM-XXXX) yang aman dari benturan konkurensi.
    - Mencari nomor urut PRM tertinggi (MAX sequence) dari data yang ada di database.
    - Memverifikasi ketersediaan nomor kandidat sebelum dikembalikan.
    """
    from app.models import Promotion

    rows = db.query(Promotion.code).filter(Promotion.code.like("PRM-%")).all()
    existing_codes = [r[0] for r in rows if r and r[0]]

    max_seq = 0
    for c in existing_codes:
        m = re.search(r"^PRM-(\d+)", str(c).strip())
        if m:
            try:
                seq_val = int(m.group(1))
                if seq_val > max_seq:
                    max_seq = seq_val
            except ValueError:
                pass

    if max_seq == 0:
        last_pr = db.query(Promotion).order_by(Promotion.id.desc()).first()
        max_seq = last_pr.id if last_pr else 0

    candidate_seq = max_seq + 1
    for _ in range(max_retries):
        candidate = f"PRM-{candidate_seq:04d}"
        exists = db.query(Promotion).filter(Promotion.code == candidate).first()
        if not exists:
            return candidate
        candidate_seq += 1

    # Fallback darurat dengan salt unik jika seluruh retry bentrok
    salt = uuid.uuid4().hex[:4].upper()
    return f"PRM-{candidate_seq:04d}-{salt}"


def generate_customer_code(
    db: Session,
    max_retries: int = 20
) -> str:
    """
    Menghasilkan kode unik pelanggan/member berikutnya (Format: CUST-XXXX).
    - Mengekstrak urutan tertinggi (MAX sequence) dari data yang ada di database.
    - Loop verifikasi ketersediaan nomor kandidat sebelum dikembalikan.
    """
    from app.models import Customer

    rows = db.query(Customer.code).filter(Customer.code.like("CUST-%")).all()
    existing_codes = [r[0] for r in rows if r and r[0]]

    max_seq = parse_max_sequence(existing_codes, "CUST-")
    if max_seq == 0:
        last_cust = db.query(Customer).order_by(Customer.id.desc()).first()
        max_seq = last_cust.id if last_cust else 0

    candidate_seq = max_seq + 1
    for _ in range(max_retries):
        candidate = f"CUST-{candidate_seq:04d}"
        exists = db.query(Customer.id).filter(Customer.code == candidate).first()
        if not exists:
            return candidate
        candidate_seq += 1

    # Fallback darurat dengan salt unik jika seluruh retry bentrok
    salt = uuid.uuid4().hex[:4].upper()
    return f"CUST-{candidate_seq:04d}-{salt}"


