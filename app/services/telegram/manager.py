from __future__ import annotations

import asyncio
import logging
import os
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

from app.database import SessionLocal, engine
from app.models import TelegramBotConfig
from app.utils.timezone import get_now_wib_naive

if TYPE_CHECKING:
    from app.services.telegram.adapter import SessionFactory
    from app.services.telegram.poller import TelegramPollerWorker
    from app.services.telegram.router import TelegramRouter

logger = logging.getLogger("tokoku.telegram.manager")

_WORKER: TelegramPollerWorker | None = None
_LAST_ERROR: str | None = None
_LOCK_CONN: Any = None
_LOOP_LOCKS: dict[int, asyncio.Lock] = {}


def _acquire_poller_lock_sync() -> bool:
    """Ambil MySQL advisory lock agar hanya 1 worker Uvicorn yang menjalankan long-polling."""
    # shortcut: single-worker Uvicorn untuk reload bot langsung; ganti ke polling versi DB bila multi-worker
    global _LOCK_CONN
    if engine is None or engine.dialect.name != "mysql":
        return True
    if _LOCK_CONN is not None:
        return True
    conn = None
    try:
        conn = engine.connect()
        got = conn.execute(text("SELECT GET_LOCK('tokoku_tg_poller', 0)")).scalar()
        if got == 1:
            _LOCK_CONN = conn
            return True
        conn.close()
        return False
    except Exception as exc:
        logger.warning("Gagal memperoleh advisory lock Telegram poller (fail-closed): %s", exc)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        return False


def _release_poller_lock_sync() -> None:
    global _LOCK_CONN
    conn = _LOCK_CONN
    _LOCK_CONN = None
    if conn is not None:
        try:
            conn.execute(text("SELECT RELEASE_LOCK('tokoku_tg_poller')"))
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass


def _get_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    return _LOOP_LOCKS.setdefault(id(loop), asyncio.Lock())


def should_start_telegram_poller(db_dialect: str | None = None) -> bool:
    """Guard agar poller hanya aktif pada backend MySQL produksi (bukan pytest/SQLite offline)."""
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("TOKOKU_TESTING"):
        return False
    force_flag = os.environ.get("FORCE_TELEGRAM_POLLER", "").strip().lower() in {"1", "true", "yes"}
    dialect = db_dialect or (engine.dialect.name if engine is not None else "")
    return dialect == "mysql" or force_flag


def build_telegram_router(session_factory: SessionFactory = SessionLocal) -> TelegramRouter:
    from app.services.telegram.adapter import (
        TelegramAuditRepository,
        TelegramBindingRepository,
        TelegramPairingService,
        TelegramReportAdapter,
    )
    from app.services.telegram.auth import TelegramAuthService
    from app.services.telegram.handlers.pairing import TelegramPairingHandlers
    from app.services.telegram.handlers.reports import TelegramReportHandlers
    from app.services.telegram.router import TelegramRouter

    bindings_repo = TelegramBindingRepository(session_factory=session_factory)
    audit_repo = TelegramAuditRepository(session_factory=session_factory)
    pairing_svc = TelegramPairingService(session_factory=session_factory)
    report_adapter = TelegramReportAdapter(session_factory=session_factory)

    auth_svc = TelegramAuthService(
        binding_repository=bindings_repo,
        audit_repository=audit_repo,
        max_requests_per_minute=10,
        export_cooldown_seconds=30.0,
    )
    pairing_h = TelegramPairingHandlers(pairing_svc)
    reports_h = TelegramReportHandlers(report_adapter, auth_service=auth_svc)

    router = TelegramRouter(auth_service=auth_svc, pair_handler=pairing_h.handle_pair)
    router.register_command("menu", reports_h.handle_menu)
    router.register_command("omzet", reports_h.handle_omzet)
    router.register_command("kas", reports_h.handle_kas)
    router.register_command("stok_kritis", reports_h.handle_stok_kritis)
    router.register_command("cek", reports_h.handle_cek)
    router.register_command("laba", reports_h.handle_laba)
    router.register_command("export", reports_h.handle_export)

    router.register_callback("rpt", reports_h.handle_report_callback)
    router.register_callback("exp", reports_h.handle_export_callback)

    async def _dispatch_nav(user, data: str, meta: dict[str, Any], bot) -> None:
        if data.startswith("nav:export"):
            await reports_h.handle_export_menu_callback(user, data, meta, bot)
        else:
            await pairing_h.handle_nav_menu_callback(user, data, meta, bot)

    router.register_callback("nav", _dispatch_nav)
    return router


def _load_bot_config_sync(session_factory: SessionFactory) -> tuple[str, bool, int | None]:
    db = session_factory()
    try:
        cfg = db.query(TelegramBotConfig).order_by(TelegramBotConfig.id.asc()).first()
        env_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        if cfg is None:
            if env_token:
                enable_env = os.environ.get("ENABLE_TELEGRAM_BOT", "true").strip().lower() not in {"0", "false", "no"}
                return env_token, enable_env, None
            return "", False, None

        from app.services.telegram.adapter import decrypt_bot_token

        token = decrypt_bot_token(cfg.bot_token_enc) or env_token
        return token, bool(cfg.is_enabled), cfg.last_update_id
    finally:
        db.close()


def _save_offset_sync(session_factory: SessionFactory, offset: int) -> None:
    db = session_factory()
    try:
        cfg = db.query(TelegramBotConfig).order_by(TelegramBotConfig.id.asc()).first()
        if cfg is None:
            cfg = TelegramBotConfig(id=1, bot_token_enc="", is_enabled=False, last_update_id=offset)
            db.add(cfg)
        else:
            cfg.last_update_id = offset
            cfg.updated_at = get_now_wib_naive()
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("Gagal menyimpan last_update_id Telegram: %s", exc)
    finally:
        db.close()


async def start_telegram_bot_if_configured(session_factory: SessionFactory = SessionLocal) -> bool:
    global _WORKER, _LAST_ERROR
    async with _get_lock():
        if _WORKER is not None and _WORKER.is_running:
            return True
        if not should_start_telegram_poller():
            return False

        token, is_enabled, initial_offset = await asyncio.to_thread(_load_bot_config_sync, session_factory)
        if not is_enabled or not token:
            _LAST_ERROR = None
            return False

        has_lock = await asyncio.to_thread(_acquire_poller_lock_sync)
        if not has_lock:
            logger.info("Worker lain sudah memegang lock Telegram Long-Poller; dilewati di proses ini.")
            return False

        async def _save_offset(new_offset: int) -> None:
            await asyncio.to_thread(_save_offset_sync, session_factory, new_offset)

        def _on_status(err: str | None) -> None:
            global _LAST_ERROR
            _LAST_ERROR = err

        try:
            from app.services.telegram.poller import TelegramPollerWorker

            tg_router = build_telegram_router(session_factory=session_factory)
            worker = TelegramPollerWorker(
                bot_token=token,
                router=tg_router,
                initial_offset=initial_offset,
                offset_saver=_save_offset,
                on_status_change=_on_status,
            )
            worker.start()
            _WORKER = worker
            _LAST_ERROR = None
            logger.info("Telegram Bot Long-Poller diaktifkan.")
            return True
        except Exception:
            await asyncio.to_thread(_release_poller_lock_sync)
            raise


async def stop_telegram_bot() -> None:
    global _WORKER
    async with _get_lock():
        if _WORKER is not None:
            await _WORKER.stop()
            _WORKER = None
        await asyncio.to_thread(_release_poller_lock_sync)


async def reload_telegram_bot(session_factory: SessionFactory = SessionLocal) -> bool:
    await stop_telegram_bot()
    return await start_telegram_bot_if_configured(session_factory=session_factory)


def get_bot_runtime_status() -> dict[str, Any]:
    return {
        "running": bool(_WORKER is not None and _WORKER.is_running),
        "last_error": _WORKER.last_error if _WORKER is not None else _LAST_ERROR,
    }
