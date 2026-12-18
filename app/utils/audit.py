"""Minimal centralized audit trail helpers for security & financial admin actions."""

import logging
import os
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models import AuditLog
from app.utils.timezone import get_now_wib_naive

logger = logging.getLogger("tokoku.audit")


def record_audit_log(
    db: Session,
    user: Any,
    action: str,
    entity_type: str,
    entity_id: Optional[Any] = None,
    detail: Optional[str] = None,
    store_id: Optional[int] = None,
) -> None:
    """Attach an AuditLog row to the caller's DB session without committing."""
    uid = getattr(user, "id", None) if user is not None else None
    uname = getattr(user, "username", None) if user is not None else None
    st_id = store_id if store_id is not None else getattr(user, "warehouse_store_id", None)
    db.add(AuditLog(
        user_id=uid,
        username=(str(uname)[:64] if uname else None),
        store_id=st_id,
        action=str(action)[:64],
        entity_type=str(entity_type)[:64],
        entity_id=(str(entity_id)[:64] if entity_id is not None else None),
        detail=(str(detail)[:2000] if detail else None),
        created_at=get_now_wib_naive(),
    ))


def append_security_audit_file(action: str, actor: str, detail: str = "") -> None:
    """Append-only file log outside DB so factory-reset/restore leaves a durable trail."""
    try:
        from app.logger import get_log_dir
        ts = get_now_wib_naive().strftime("%Y-%m-%d %H:%M:%S WIB")
        clean_detail = " ".join((detail or "").splitlines())[:1000]
        log_path = get_log_dir() / "security_audit.log"
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] action={action} actor={actor} detail={clean_detail}\n")
    except Exception as exc:
        logger.warning("Gagal menulis logs/security_audit.log: %s", exc)
