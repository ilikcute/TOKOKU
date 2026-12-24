from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
import hmac
import logging
import os
import secrets
from typing import Any, Callable

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import and_, case, func, or_, text
from sqlalchemy.orm import Session, joinedload

from app.auth import _is_global_store_actor, has_permission
from app.config import settings
from app.database import SessionLocal
from app.models import (
    CashMovement,
    CashMovementEnum,
    DailyClosing,
    PaymentMethodEnum,
    Product,
    ProductAvgCost,
    ProductStock,
    Role,
    SalesReturn,
    ShiftLog,
    ShiftStatusEnum,
    TelegramAuditLog,
    TelegramBinding,
    TelegramPairingCode,
    Transaction,
    TransactionDetail,
    TransactionPayment,
    User,
    WarehouseStore,
)
from app.routers.dashboard_router import compute_period_financial_totals
from app.routers.inventory_router import query_low_stock_rows
from app.services.telegram.exporter import build_excel_bytes, parse_export_date_range
from app.services.telegram.handlers.common import (
    CashDrawerData,
    CriticalStockItem,
    ProductLookupItem,
    ProfitSummaryData,
    SalesSummaryData,
)
from app.utils.money import ZERO_MONEY, quantize_money, to_decimal
from app.utils.timezone import get_now_wib_naive

logger = logging.getLogger("tokoku.telegram.adapter")

SessionFactory = Callable[[], Session]


def _get_fernet() -> Fernet:
    env_key = os.getenv("TELEGRAM_ENCRYPTION_KEY", "").strip()
    if env_key:
        try:
            return Fernet(env_key.encode("utf-8"))
        except Exception as exc:
            raise ValueError(
                "TELEGRAM_ENCRYPTION_KEY tidak valid (harus kunci Fernet 32-byte URL-safe base64)."
            ) from exc
    digest = hashlib.sha256(f"tokoku-tg:{settings.SECRET_KEY}".encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_bot_token(raw_token: str) -> str:
    clean = (raw_token or "").strip()
    if not clean:
        return ""
    return _get_fernet().encrypt(clean.encode("utf-8")).decode("ascii")


def decrypt_bot_token(token_enc: str | None) -> str:
    if not token_enc:
        return ""
    try:
        return _get_fernet().decrypt(token_enc.encode("ascii")).decode("utf-8")
    except (InvalidToken, Exception) as exc:
        logger.warning(f"[TELEGRAM] Gagal mendekripsi bot token tersimpan: {type(exc).__name__} (cek SECRET_KEY/TELEGRAM_ENCRYPTION_KEY)")
        return ""


def mask_bot_token(raw_token: str) -> str:
    clean = (raw_token or "").strip()
    if not clean:
        return ""
    if ":" in clean:
        prefix, secret = clean.split(":", 1)
        tail = secret[-4:] if len(secret) > 6 else "***"
        head = secret[:3] if len(secret) > 6 else ""
        return f"{prefix}:{head}***{tail}"
    if len(clean) <= 8:
        return "***"
    return f"{clean[:4]}***{clean[-4:]}"


def _open_ro_session(session_factory: SessionFactory) -> Session:
    db = session_factory()
    try:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "mysql":
            try:
                db.execute(text("SET SESSION max_execution_time = 10000;"))
                db.info["_tg_max_exec_set"] = True
            except Exception:
                pass
        return db
    except Exception:
        db.close()
        raise


def _close_ro_session(db: Session) -> None:
    try:
        if db.info.pop("_tg_max_exec_set", False):
            try:
                db.execute(text("SET SESSION max_execution_time = 0;"))
            except Exception:
                pass
    finally:
        db.close()


def _is_telegram_authorized_user(db: Session, user: User) -> bool:
    if not user or not bool(user.is_active):
        return False
    if user.role is None and getattr(user, "role_id", None):
        user.role = db.query(Role).filter(Role.id == user.role_id).first()
    role = user.role
    if role is None:
        return False
    return bool(role.is_manager) or (role.name or "").strip().lower() == "admin"


def _compute_shift_cash_metrics(
    db: Session,
    shifts: list[ShiftLog],
) -> dict[int, tuple[int, int, int, int]]:
    """Hitung batch (opening, cash_sales, cash_in, cash_out) per shift tanpa query N+1."""
    if not shifts:
        return {}

    shift_ids = [int(sh.id) for sh in shifts]
    mov_map: dict[int, tuple[Decimal, Decimal]] = {}
    mov_rows = db.query(
        CashMovement.shift_id,
        func.coalesce(func.sum(case(
            (CashMovement.movement_type.in_([CashMovementEnum.FLOAT_ADD, CashMovementEnum.OTHER_INCOME]), CashMovement.amount),
            else_=0,
        )), 0).label("cash_in"),
        func.coalesce(func.sum(case(
            (CashMovement.movement_type.in_([CashMovementEnum.CASH_DROP, CashMovementEnum.PAID_OUT, CashMovementEnum.EXPENSE]), CashMovement.amount),
            else_=0,
        )), 0).label("cash_out"),
    ).filter(CashMovement.shift_id.in_(shift_ids)).group_by(CashMovement.shift_id).all()
    for sid, c_in, c_out in mov_rows:
        mov_map[int(sid)] = (to_decimal(c_in or 0), to_decimal(c_out or 0))

    trx_has_rows = {
        int(row[0])
        for row in db.query(Transaction.shift_id).filter(Transaction.shift_id.in_(shift_ids)).distinct().all()
    }
    cash_non_split: dict[int, Decimal] = {}
    for sid, amt in db.query(
        Transaction.shift_id,
        func.coalesce(func.sum(Transaction.grand_total), 0),
    ).filter(
        Transaction.shift_id.in_(shift_ids),
        or_(Transaction.status.is_(None), Transaction.status != "VOID"),
        Transaction.payment_method == PaymentMethodEnum.CASH,
    ).group_by(Transaction.shift_id).all():
        cash_non_split[int(sid)] = to_decimal(amt or 0)

    cash_split: dict[int, Decimal] = {}
    for sid, amt in db.query(
        Transaction.shift_id,
        func.coalesce(func.sum(TransactionPayment.amount), 0),
    ).join(Transaction, Transaction.id == TransactionPayment.transaction_id).filter(
        Transaction.shift_id.in_(shift_ids),
        or_(Transaction.status.is_(None), Transaction.status != "VOID"),
        Transaction.payment_method == PaymentMethodEnum.SPLIT,
        TransactionPayment.payment_method == PaymentMethodEnum.CASH,
    ).group_by(Transaction.shift_id).all():
        cash_split[int(sid)] = to_decimal(amt or 0)

    store_ids_set = {int(sh.store_id) for sh in shifts if sh.store_id is not None}
    user_ids_set = {int(sh.user_id) for sh in shifts if sh.user_id is not None}
    starts = [sh.start_time for sh in shifts if sh.start_time is not None]
    min_start = min(starts) if starts else None

    returns_by_actor: dict[tuple[int, int], list[tuple[int | None, datetime, str, Decimal]]] = {}
    if store_ids_set and user_ids_set:
        q_ret = db.query(
            SalesReturn.shift_id,
            SalesReturn.store_id,
            SalesReturn.user_id,
            SalesReturn.created_at,
            func.coalesce(SalesReturn.refund_method, "CASH"),
            SalesReturn.total_amount,
            func.coalesce(SalesReturn.point_refund_amount, 0),
            func.coalesce(SalesReturn.ar_refund_amount, 0),
        ).filter(
            SalesReturn.store_id.in_(store_ids_set),
            SalesReturn.status != "CANCELLED",
            or_(
                SalesReturn.shift_id.in_(shift_ids),
                and_(SalesReturn.shift_id.is_(None), SalesReturn.user_id.in_(user_ids_set)),
            ),
        )
        if min_start is not None:
            q_ret = q_ret.filter(or_(SalesReturn.shift_id.in_(shift_ids), SalesReturn.created_at >= min_start))
        for r_sid, st_id, u_id, c_at, r_method, tot_amt, pt_amt, ar_amt in q_ret.all():
            m_str = str(r_method or "CASH").upper()
            tot_d = to_decimal(tot_amt or 0)
            pt_d = to_decimal(pt_amt or 0)
            ar_d = to_decimal(ar_amt or 0)
            if m_str == "POINT" and pt_d == ZERO_MONEY:
                pt_d = tot_d
            cash_rem = max(ZERO_MONEY, tot_d - pt_d - ar_d)
            returns_by_actor.setdefault((int(st_id), int(u_id)), []).append((r_sid, c_at, m_str, cash_rem))

    metrics: dict[int, tuple[int, int, int, int]] = {}
    for sh in shifts:
        sid = int(sh.id)
        opening = int(round(float(sh.initial_cash_float or 0)))
        c_in_dec, c_out_dec = mov_map.get(sid, (ZERO_MONEY, ZERO_MONEY))

        actor_returns = [
            item
            for (k_st, k_u), lst in returns_by_actor.items()
            if k_st == int(sh.store_id)
            for item in lst
            if (item[0] is not None and int(item[0]) == sid) or (item[0] is None and k_u == int(sh.user_id))
        ]
        matched_ret_cash = ZERO_MONEY
        has_any_ret = False
        for r_sid, r_dt, r_m, r_cash in actor_returns:
            if r_sid is not None:
                if int(r_sid) != sid:
                    continue
            else:
                if r_dt and sh.start_time and r_dt < sh.start_time:
                    continue
                if r_dt and sh.end_time and r_dt > sh.end_time:
                    continue
            has_any_ret = True
            if r_m == "CASH":
                matched_ret_cash += r_cash

        if sid not in trx_has_rows and not has_any_ret:
            c_sales_dec = to_decimal(sh.total_cash_sales or 0)
        else:
            c_sales_dec = quantize_money(
                cash_non_split.get(sid, ZERO_MONEY) + cash_split.get(sid, ZERO_MONEY) - matched_ret_cash
            )

        metrics[sid] = (
            opening,
            int(round(float(c_sales_dec))),
            int(round(float(c_in_dec))),
            int(round(float(c_out_dec))),
        )
    return metrics


def _resolve_role_and_stores(
    db: Session,
    user: User,
    can_view_hpp: bool,
) -> tuple[str, list[int] | None]:
    if user.role is None and getattr(user, "role_id", None):
        user.role = db.query(Role).filter(Role.id == user.role_id).first()

    role_name = (user.role.name if user.role else "").strip().lower()
    is_admin_or_super = role_name == "admin" or has_permission(user, "*")

    if _is_global_store_actor(user):
        if is_admin_or_super:
            return "OWNER", None
        active_ids = [
            int(row[0])
            for row in db.query(WarehouseStore.id).filter(WarehouseStore.is_active == True).all()
        ]
        return ("AUDITOR" if can_view_hpp else "MANAGER"), active_ids

    role_label = "AUDITOR" if can_view_hpp else "MANAGER"
    return role_label, [int(user.warehouse_store_id)]


class TelegramBindingRepository:
    def __init__(self, session_factory: SessionFactory = SessionLocal) -> None:
        self._session_factory = session_factory

    async def get_active_by_chat_id(self, chat_id: int) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._get_active_sync, chat_id)

    def _get_active_sync(self, chat_id: int) -> dict[str, Any] | None:
        db = self._session_factory()
        try:
            binding = db.query(TelegramBinding).filter(
                TelegramBinding.chat_id == chat_id,
                TelegramBinding.is_active == True,
            ).first()
            if not binding:
                return None

            user = db.query(User).filter(
                User.id == binding.user_id,
                User.is_active == True,
            ).first()
            if not _is_telegram_authorized_user(db, user):
                return None

            tg_role, allowed_stores = _resolve_role_and_stores(db, user, bool(binding.can_view_hpp))
            now = get_now_wib_naive()
            if binding.last_active_at is None or (now - binding.last_active_at).total_seconds() >= 60:
                binding.last_active_at = now
                db.commit()

            return {
                "user_id": int(user.id),
                "chat_id": int(binding.chat_id),
                "role": tg_role,
                "allowed_stores": allowed_stores,
                "username": binding.username or user.username,
                "is_active": True,
            }
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


class TelegramAuditRepository:
    def __init__(self, session_factory: SessionFactory = SessionLocal) -> None:
        self._session_factory = session_factory

    async def log_command(
        self,
        chat_id: int,
        command: str,
        params: str | None = None,
        status: str = "OK",
        duration_ms: int | None = None,
    ) -> None:
        await asyncio.to_thread(self._log_sync, chat_id, command, params, status, duration_ms)

    def _log_sync(
        self,
        chat_id: int,
        command: str,
        params: str | None,
        status: str,
        duration_ms: int | None,
    ) -> None:
        db = self._session_factory()
        try:
            binding = (
                db.query(TelegramBinding.user_id)
                .filter(TelegramBinding.chat_id == int(chat_id), TelegramBinding.is_active == True)
                .first()
            )
            entry = TelegramAuditLog(
                chat_id=int(chat_id),
                user_id=(binding[0] if binding else None),
                command=(command or "")[:64],
                params=(params or None)[:255] if params else None,
                status=(status or "OK")[:20],
                duration_ms=duration_ms,
                created_at=get_now_wib_naive(),
            )
            db.add(entry)
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Gagal mencatat audit Telegram: %s", exc)
        finally:
            db.close()


class TelegramPairingService:
    def __init__(self, session_factory: SessionFactory = SessionLocal) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _hash_code(code: str) -> str:
        secret = (getattr(settings, "SECRET_KEY", "") or "tokoku-otp").encode("utf-8")
        return hmac.new(secret, code.strip().encode("utf-8"), hashlib.sha256).hexdigest()

    @classmethod
    def generate_pairing_code(
        cls,
        db: Session,
        user_id: int,
        can_view_hpp: bool = False,
        created_by: int | None = None,
        ttl_minutes: int = 5,
    ) -> tuple[str, datetime]:
        user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
        if not _is_telegram_authorized_user(db, user):
            raise ValueError("Pengguna tidak ditemukan, nonaktif, atau bukan role Manajer/Supervisor/Admin.")

        now = get_now_wib_naive()
        db.query(TelegramPairingCode).filter(
            TelegramPairingCode.user_id == user_id,
            TelegramPairingCode.used_at.is_(None),
        ).update({"used_at": now}, synchronize_session=False)

        raw_code = ""
        code_hash = ""
        for _ in range(8):
            cand = f"{secrets.randbelow(1_000_000):06d}"
            cand_hash = cls._hash_code(cand)
            clash = db.query(TelegramPairingCode.id).filter(
                TelegramPairingCode.code_hash == cand_hash,
                TelegramPairingCode.used_at.is_(None),
                TelegramPairingCode.expires_at > now,
            ).first()
            if not clash:
                raw_code = cand
                code_hash = cand_hash
                break
        if not raw_code:
            raise ValueError("Gagal membuat kode OTP unik sementara, silakan coba lagi.")

        expires_at = now + timedelta(minutes=ttl_minutes)
        rec = TelegramPairingCode(
            user_id=user.id,
            code_hash=code_hash,
            can_view_hpp=bool(can_view_hpp),
            expires_at=expires_at,
            created_by=created_by,
            created_at=now,
        )
        db.add(rec)
        db.commit()
        return raw_code, expires_at

    async def consume_pairing_code(
        self,
        code: str,
        chat_id: int,
        username: str | None = None,
    ) -> dict[str, Any] | None:
        return await asyncio.to_thread(self._consume_sync, code, chat_id, username)

    def _consume_sync(
        self,
        code: str,
        chat_id: int,
        username: str | None,
    ) -> dict[str, Any] | None:
        db = self._session_factory()
        try:
            now = get_now_wib_naive()
            # Batasi brute-force OTP lintas chat_id dalam jendela 5 menit
            recent_fails = db.query(func.count(TelegramAuditLog.id)).filter(
                TelegramAuditLog.command == "pair",
                TelegramAuditLog.status == "DENIED",
                TelegramAuditLog.created_at >= (now - timedelta(minutes=5)),
            ).scalar() or 0
            if recent_fails >= 8:
                logger.warning("[TELEGRAM] Pairing OTP dikunci sementara karena >=8 kegagalan beruntun (5 menit).")
                return None

            code_hash = self._hash_code(code)
            pair_row = db.query(TelegramPairingCode).filter(
                TelegramPairingCode.code_hash == code_hash,
                TelegramPairingCode.used_at.is_(None),
                TelegramPairingCode.expires_at > now,
            ).first()
            if not pair_row:
                return None

            user = db.query(User).filter(
                User.id == pair_row.user_id,
                User.is_active == True,
            ).first()
            if not _is_telegram_authorized_user(db, user):
                return None

            pair_row.used_at = now
            clean_username = (username or "")[:64] or None

            binding = db.query(TelegramBinding).filter(TelegramBinding.chat_id == int(chat_id)).first()
            if binding:
                binding.user_id = user.id
                binding.username = clean_username
                binding.can_view_hpp = bool(pair_row.can_view_hpp)
                binding.is_active = True
                binding.last_active_at = now
            else:
                binding = TelegramBinding(
                    user_id=user.id,
                    chat_id=int(chat_id),
                    username=clean_username,
                    can_view_hpp=bool(pair_row.can_view_hpp),
                    is_active=True,
                    created_at=now,
                    last_active_at=now,
                )
                db.add(binding)

            tg_role, allowed_stores = _resolve_role_and_stores(db, user, bool(pair_row.can_view_hpp))
            db.commit()
            return {
                "user_id": int(user.id),
                "chat_id": int(chat_id),
                "role": tg_role,
                "allowed_stores": allowed_stores,
                "username": clean_username or user.username,
            }
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()


class TelegramReportAdapter:
    """Adapter read-only yang menjembatani bot Telegram async ke ORM/service TOKOKU."""

    def __init__(self, session_factory: SessionFactory = SessionLocal) -> None:
        self._session_factory = session_factory

    @staticmethod
    def _store_label(db: Session, store_ids: list[int] | None) -> str:
        if store_ids is None:
            return "Semua Cabang"
        if len(store_ids) == 1:
            row = db.query(WarehouseStore.name).filter(WarehouseStore.id == store_ids[0]).first()
            return row[0] if row else f"Cabang #{store_ids[0]}"
        if not store_ids:
            return "Tidak Ada Cabang"
        return f"{len(store_ids)} Cabang Terpilih"

    async def get_sales_summary(self, period: str, store_ids: list[int] | None) -> SalesSummaryData:
        return await asyncio.to_thread(self._sales_sync, period, store_ids)

    def _sales_sync(self, period: str, store_ids: list[int] | None) -> SalesSummaryData:
        db = _open_ro_session(self._session_factory)
        try:
            tot = compute_period_financial_totals(db, period=period, store_ids=store_ids, include_cogs=False)
            payments = {
                "TUNAI": int(round(tot["today_cash"])),
                "QRIS": int(round(tot["today_qris"])),
                "DEBIT": int(round(tot["today_debit"])),
                "KREDIT": int(round(tot["today_credit"])),
            }
            if tot["today_point"] > 0:
                payments["POIN"] = int(round(tot["today_point"]))

            return SalesSummaryData(
                period_label=tot["period_label"],
                store_label=self._store_label(db, store_ids),
                gross_sales=int(round(tot["gross_sales"])),
                discount_total=int(round(tot["discount_total"])),
                return_total=int(round(tot["today_return_amount"])),
                net_sales=int(round(tot["today_sales"])),
                transaction_count=int(tot["normal_trxs_count"]),
                payment_breakdown=payments,
            )
        finally:
            _close_ro_session(db)

    async def get_profit_summary(self, period: str, store_ids: list[int] | None) -> ProfitSummaryData:
        return await asyncio.to_thread(self._profit_sync, period, store_ids)

    def _profit_sync(self, period: str, store_ids: list[int] | None) -> ProfitSummaryData:
        db = _open_ro_session(self._session_factory)
        try:
            tot = compute_period_financial_totals(db, period=period, store_ids=store_ids, include_cogs=True)
            return ProfitSummaryData(
                period_label=tot["period_label"],
                store_label=self._store_label(db, store_ids),
                net_sales=int(round(tot["today_net_revenue"])),
                hpp_total=int(round(tot["total_cogs"] or 0.0)),
                gross_profit=int(round(tot["gross_profit"] or 0.0)),
                margin_pct=float(tot["gross_margin_pct"] or 0.0),
            )
        finally:
            _close_ro_session(db)

    async def get_cash_drawer_status(self, store_ids: list[int] | None) -> list[CashDrawerData]:
        return await asyncio.to_thread(self._cash_sync, store_ids)

    def _cash_sync(self, store_ids: list[int] | None) -> list[CashDrawerData]:
        db = _open_ro_session(self._session_factory)
        try:
            q_stores = db.query(WarehouseStore).filter(WarehouseStore.is_active == True)
            if store_ids is not None:
                if not store_ids:
                    return []
                q_stores = q_stores.filter(WarehouseStore.id.in_(store_ids))
            stores = q_stores.order_by(WarehouseStore.id.asc()).all()
            if not stores:
                return []

            s_ids = [int(st.id) for st in stores]

            # Batch EOD terakhir per cabang memakai MAX(id) agar tidak membaca riwayat tahunan
            eod_map: dict[int, str] = {}
            max_dc_ids = [
                int(r[0])
                for r in db.query(func.max(DailyClosing.id))
                .filter(DailyClosing.store_id.in_(s_ids))
                .group_by(DailyClosing.store_id)
                .all()
                if r[0] is not None
            ]
            if max_dc_ids:
                for dc_store_id, dc_date, dc_no in db.query(
                    DailyClosing.store_id,
                    DailyClosing.closing_date,
                    DailyClosing.closing_no,
                ).filter(DailyClosing.id.in_(max_dc_ids)).all():
                    if dc_date is not None:
                        eod_map[int(dc_store_id)] = f"{dc_date:%Y-%m-%d} ({dc_no})"

            # Batch seluruh shift OPEN & fallback shift terakhir per cabang tanpa open shift
            open_shifts = db.query(ShiftLog).filter(
                ShiftLog.store_id.in_(s_ids),
                ShiftLog.status == ShiftStatusEnum.OPEN,
            ).order_by(ShiftLog.id.desc()).all()
            open_by_store: dict[int, list[ShiftLog]] = {}
            for sh in open_shifts:
                open_by_store.setdefault(int(sh.store_id), []).append(sh)

            missing_sids = [sid for sid in s_ids if sid not in open_by_store]
            latest_by_store: dict[int, ShiftLog] = {}
            if missing_sids:
                max_shift_ids = [
                    int(r[0])
                    for r in db.query(func.max(ShiftLog.id))
                    .filter(ShiftLog.store_id.in_(missing_sids))
                    .group_by(ShiftLog.store_id)
                    .all()
                    if r[0] is not None
                ]
                if max_shift_ids:
                    for sh in db.query(ShiftLog).filter(ShiftLog.id.in_(max_shift_ids)).all():
                        latest_by_store[int(sh.store_id)] = sh

            all_target_shifts = open_shifts + list(latest_by_store.values())
            metrics_map = _compute_shift_cash_metrics(db, all_target_shifts)

            items: list[CashDrawerData] = []
            for st in stores:
                sid = int(st.id)
                last_eod_str = eod_map.get(sid)
                st_open = open_by_store.get(sid)
                if st_open:
                    opening = cash_sales = cash_in = cash_out = 0
                    for sh in st_open:
                        op, cs, ci, co = metrics_map[int(sh.id)]
                        opening += op
                        cash_sales += cs
                        cash_in += ci
                        cash_out += co
                    expected = opening + cash_sales + cash_in - cash_out
                    items.append(CashDrawerData(
                        store_label=st.name,
                        shift_status=f"OPEN ({len(st_open)} kasir)" if len(st_open) > 1 else f"OPEN ({st_open[0].shift_number})",
                        opening_cash=opening,
                        cash_sales=cash_sales,
                        cash_in=cash_in,
                        cash_out=cash_out,
                        expected_cash=expected,
                        actual_cash=None,
                        variance=None,
                        last_eod_at=last_eod_str,
                    ))
                    continue

                latest = latest_by_store.get(sid)
                if latest:
                    opening, cash_sales, cash_in, cash_out = metrics_map[int(latest.id)]
                    expected = opening + cash_sales + cash_in - cash_out
                    actual = int(round(float(latest.actual_cash_counted or 0)))
                    items.append(CashDrawerData(
                        store_label=st.name,
                        shift_status=f"CLOSED ({latest.shift_number})",
                        opening_cash=opening,
                        cash_sales=cash_sales,
                        cash_in=cash_in,
                        cash_out=cash_out,
                        expected_cash=expected,
                        actual_cash=actual,
                        variance=actual - expected,
                        last_eod_at=last_eod_str,
                    ))
                else:
                    items.append(CashDrawerData(
                        store_label=st.name,
                        shift_status="BELUM ADA SHIFT",
                        opening_cash=0,
                        cash_sales=0,
                        cash_in=0,
                        cash_out=0,
                        expected_cash=0,
                        actual_cash=None,
                        variance=None,
                        last_eod_at=last_eod_str,
                    ))
            return items
        finally:
            _close_ro_session(db)

    async def get_critical_stock(
        self,
        store_ids: list[int] | None,
        limit: int = 15,
    ) -> list[CriticalStockItem]:
        return await asyncio.to_thread(self._critical_stock_sync, store_ids, limit)

    def _critical_stock_sync(
        self,
        store_ids: list[int] | None,
        limit: int | None,
    ) -> list[CriticalStockItem]:
        db = _open_ro_session(self._session_factory)
        try:
            store_label = self._store_label(db, store_ids)
            rows = query_low_stock_rows(db, store_ids=store_ids, limit=limit)
            return [
                CriticalStockItem(
                    sku=r["sku"],
                    name=r["name"],
                    store_name=store_label,
                    current_stock=float(r["total_stock"]),
                    min_stock=float(r["min_stock"]),
                    unit=r.get("unit") or "pcs",
                )
                for r in rows
            ]
        finally:
            _close_ro_session(db)

    async def search_products(
        self,
        keyword: str,
        store_ids: list[int] | None,
        include_hpp: bool,
        limit: int = 5,
    ) -> list[ProductLookupItem]:
        return await asyncio.to_thread(self._search_products_sync, keyword, store_ids, include_hpp, limit)

    def _search_products_sync(
        self,
        keyword: str,
        store_ids: list[int] | None,
        include_hpp: bool,
        limit: int,
    ) -> list[ProductLookupItem]:
        kw = (keyword or "").strip()
        if not kw:
            return []
        db = _open_ro_session(self._session_factory)
        try:
            like = f"%{kw}%"
            products = db.query(Product).filter(
                Product.is_active == True,
                or_(
                    Product.name.ilike(like),
                    Product.sku.ilike(like),
                    Product.barcode.ilike(like),
                    Product.code.ilike(like),
                ),
            ).order_by(Product.name.asc()).limit(limit).all()
            if not products:
                return []

            pids = [p.id for p in products]
            q_stock = db.query(
                ProductStock.product_id,
                WarehouseStore.name,
                func.coalesce(func.sum(ProductStock.stock_qty), 0),
            ).join(WarehouseStore, WarehouseStore.id == ProductStock.warehouse_store_id)\
             .filter(ProductStock.product_id.in_(pids), WarehouseStore.is_active == True)
            if store_ids is not None:
                if not store_ids:
                    q_stock = q_stock.filter(text("1=0"))
                else:
                    q_stock = q_stock.filter(ProductStock.warehouse_store_id.in_(store_ids))
            q_stock = q_stock.group_by(ProductStock.product_id, WarehouseStore.id, WarehouseStore.name)

            stock_map: dict[int, dict[str, float]] = {}
            for pid, sname, qty in q_stock.all():
                stock_map.setdefault(int(pid), {})[sname] = float(qty or 0)

            avg_map: dict[int, float] = {}
            if include_hpp:
                q_avg = db.query(
                    ProductAvgCost.product_id,
                    func.avg(ProductAvgCost.avg_cost),
                ).filter(ProductAvgCost.product_id.in_(pids), ProductAvgCost.avg_cost > 0)
                if store_ids:
                    q_avg = q_avg.filter(ProductAvgCost.store_id.in_(store_ids))
                for pid, avg_c in q_avg.group_by(ProductAvgCost.product_id).all():
                    if avg_c is not None:
                        avg_map[int(pid)] = float(avg_c)

            results: list[ProductLookupItem] = []
            for p in products:
                hpp_val: int | None = None
                if include_hpp:
                    raw_hpp = avg_map.get(p.id)
                    if raw_hpp is None:
                        raw_hpp = float(p.buy_price or 0)
                    hpp_val = int(round(raw_hpp))
                results.append(
                    ProductLookupItem(
                        sku=p.sku,
                        barcode=p.barcode,
                        name=p.name,
                        unit=p.unit or "pcs",
                        sell_price=int(round(float(p.sell_price or 0))),
                        hpp=hpp_val,
                        stock_by_store=stock_map.get(p.id, {}),
                    )
                )
            return results
        finally:
            _close_ro_session(db)

    async def list_stores(self) -> list[tuple[int, str]]:
        return await asyncio.to_thread(self._list_stores_sync)

    def _list_stores_sync(self) -> list[tuple[int, str]]:
        db = _open_ro_session(self._session_factory)
        try:
            rows = db.query(WarehouseStore.id, WarehouseStore.name).filter(
                WarehouseStore.is_active == True
            ).order_by(WarehouseStore.id.asc()).all()
            return [(int(r[0]), str(r[1])) for r in rows]
        finally:
            _close_ro_session(db)

    async def export_report(
        self,
        kind: str,
        period_token: str,
        store_ids: list[int] | None,
        include_hpp: bool,
    ) -> tuple[str, bytes, str]:
        return await asyncio.to_thread(self._export_sync, kind, period_token, store_ids, include_hpp)

    def _export_sync(
        self,
        kind: str,
        period_token: str,
        store_ids: list[int] | None,
        include_hpp: bool,
    ) -> tuple[str, bytes, str]:
        db = _open_ro_session(self._session_factory)
        try:
            kind_norm = (kind or "").strip().lower()
            store_label = self._store_label(db, store_ids)

            if kind_norm in ("penjualan", "omzet", "sales"):
                start_d, end_d, range_slug = parse_export_date_range(period_token)
                dt_start = datetime.combine(start_d, datetime.min.time())
                dt_end = datetime.combine(end_d + timedelta(days=1), datetime.min.time())

                headers = [
                    "No. Struk", "Tanggal WIB", "Cabang", "Status",
                    "Metode Bayar", "Subtotal", "Diskon Promo", "Pajak PPN", "Grand Total",
                ]
                if include_hpp:
                    headers.extend(["Total HPP", "Est. Laba Kotor", "Margin (%)"])

                q = db.query(
                    Transaction.transaction_no,
                    Transaction.created_at,
                    WarehouseStore.name.label("store_name"),
                    Transaction.status,
                    Transaction.payment_method,
                    Transaction.subtotal,
                    Transaction.discount_promo,
                    Transaction.tax,
                    Transaction.grand_total,
                )
                if include_hpp:
                    # Batasi agregasi HPP ke rentang tanggal & cabang aktif agar tidak memindai seluruh riwayat DB
                    cogs_q = db.query(
                        TransactionDetail.transaction_id.label("trx_id"),
                        func.coalesce(func.sum(
                            case(
                                (TransactionDetail.line_cost > 0, TransactionDetail.line_cost),
                                else_=TransactionDetail.qty * func.coalesce(Product.buy_price, 0.0),
                            )
                        ), 0).label("trx_cost"),
                    ).join(Transaction, Transaction.id == TransactionDetail.transaction_id)\
                     .join(Product, TransactionDetail.product_id == Product.id)\
                     .filter(
                         Transaction.created_at >= dt_start,
                         Transaction.created_at < dt_end,
                         or_(Transaction.status.is_(None), Transaction.status != "VOID"),
                     )
                    if store_ids is not None:
                        cogs_q = cogs_q.filter(Transaction.store_id.in_(store_ids) if store_ids else text("1=0"))
                    cogs_subq = cogs_q.group_by(TransactionDetail.transaction_id).subquery()
                    q = q.add_columns(func.coalesce(cogs_subq.c.trx_cost, 0).label("trx_cost"))\
                         .outerjoin(cogs_subq, cogs_subq.c.trx_id == Transaction.id)

                q = q.join(WarehouseStore, WarehouseStore.id == Transaction.store_id).filter(
                    Transaction.created_at >= dt_start,
                    Transaction.created_at < dt_end,
                    or_(Transaction.status.is_(None), Transaction.status != "VOID"),
                )
                if store_ids is not None:
                    q = q.filter(Transaction.store_id.in_(store_ids) if store_ids else text("1=0"))
                q = q.order_by(Transaction.created_at.desc(), Transaction.id.desc())

                row_count = 0

                def _iter_sales():
                    nonlocal row_count
                    for r in q.yield_per(500):
                        row_count += 1
                        pm = getattr(r.payment_method, "value", str(r.payment_method or ""))
                        sub_v = float(r.subtotal or 0)
                        disc_v = float(r.discount_promo or 0)
                        tax_v = float(r.tax or 0)
                        gt_v = float(r.grand_total or 0)
                        row = [
                            r.transaction_no,
                            r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else "-",
                            r.store_name,
                            r.status,
                            pm,
                            round(sub_v, 2),
                            round(disc_v, 2),
                            round(tax_v, 2),
                            round(gt_v, 2),
                        ]
                        if include_hpp:
                            net_rev = max(0.0, gt_v - tax_v)
                            cost_v = float(getattr(r, "trx_cost", 0) or 0)
                            profit_v = net_rev - cost_v
                            margin = round((profit_v / net_rev * 100), 1) if net_rev > 0 else 0.0
                            row.extend([round(cost_v, 2), round(profit_v, 2), margin])
                        yield row

                buf = build_excel_bytes(headers, _iter_sales(), sheet_name="Penjualan")
                fname = f"tokoku_penjualan_{range_slug}.xlsx"
                caption = (
                    f"📊 Ekspor Penjualan ({start_d:%d/%m/%Y} - {end_d:%d/%m/%Y})\n"
                    f"Cabang: {store_label} | Baris: {row_count}"
                )
                return fname, buf.getvalue(), caption

            if kind_norm in ("stok_kritis", "stok", "stock"):
                rows = query_low_stock_rows(db, store_ids=store_ids, limit=None)
                headers = ["SKU", "Barcode", "Nama Produk", "Kategori", "Satuan", "Cabang", "Stok Saat Ini", "Stok Min", "Kekurangan"]
                excel_rows = (
                    [
                        r["sku"],
                        r["barcode"],
                        r["name"],
                        r["category"],
                        r.get("unit") or "pcs",
                        store_label,
                        r["total_stock"],
                        r["min_stock"],
                        max(0.0, float(r["min_stock"]) - float(r["total_stock"])),
                    ]
                    for r in rows
                )
                buf = build_excel_bytes(headers, excel_rows, sheet_name="Stok Kritis")
                fname = f"tokoku_stok_kritis_{get_now_wib_naive():%Y%m%d}.xlsx"
                caption = f"⚠️ Ekspor Stok Kritis ({store_label}) | {len(rows)} SKU"
                return fname, buf.getvalue(), caption

            if kind_norm in ("kas", "shift"):
                start_d, end_d, range_slug = parse_export_date_range(period_token)
                dt_start = datetime.combine(start_d, datetime.min.time())
                dt_end = datetime.combine(end_d + timedelta(days=1), datetime.min.time())
                q_sh = db.query(ShiftLog).options(
                    joinedload(ShiftLog.store),
                    joinedload(ShiftLog.user),
                ).filter(
                    ShiftLog.start_time >= dt_start,
                    ShiftLog.start_time < dt_end,
                )
                if store_ids is not None:
                    q_sh = q_sh.filter(ShiftLog.store_id.in_(store_ids) if store_ids else text("1=0"))
                shifts = q_sh.order_by(ShiftLog.start_time.desc(), ShiftLog.id.desc()).limit(500).all()
                metrics_map = _compute_shift_cash_metrics(db, shifts)

                headers = [
                    "Shift", "Register", "Cabang", "Kasir", "Mulai", "Selesai", "Status",
                    "Modal Awal", "Penjualan Tunai", "Kas Masuk", "Kas Keluar",
                    "Ekspektasi Kas", "Aktual Kas", "Selisih",
                ]
                rows_kas = []
                for sh in shifts:
                    opening, c_sales, c_in, c_out = metrics_map[int(sh.id)]
                    expected = opening + c_sales + c_in - c_out
                    actual = float(sh.actual_cash_counted) if sh.status == ShiftStatusEnum.CLOSED and sh.actual_cash_counted is not None else None
                    variance = (actual - float(expected)) if actual is not None else None
                    st_name = sh.store.name if sh.store else f"Store #{sh.store_id}"
                    cashier_name = sh.user.full_name if sh.user else f"User #{sh.user_id}"
                    rows_kas.append([
                        sh.shift_number,
                        sh.register_no or "POS-01",
                        st_name,
                        cashier_name,
                        sh.start_time.strftime("%Y-%m-%d %H:%M") if sh.start_time else "-",
                        sh.end_time.strftime("%Y-%m-%d %H:%M") if sh.end_time else "-",
                        getattr(sh.status, "value", str(sh.status)),
                        round(float(opening), 2),
                        round(float(c_sales), 2),
                        round(float(c_in), 2),
                        round(float(c_out), 2),
                        round(float(expected), 2),
                        round(actual, 2) if actual is not None else None,
                        round(variance, 2) if variance is not None else None,
                    ])

                buf = build_excel_bytes(headers, rows_kas, sheet_name="Posisi Kas")
                fname = f"tokoku_kas_{range_slug}.xlsx"
                caption = f"💰 Ekspor Posisi Kas & Shift ({start_d:%d/%m/%Y} - {end_d:%d/%m/%Y}) | {len(rows_kas)} shift"
                return fname, buf.getvalue(), caption

            raise ValueError("Jenis ekspor harus salah satu dari: penjualan, stok_kritis, kas.")
        finally:
            _close_ro_session(db)
