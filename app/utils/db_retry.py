import time
import random
import logging
from functools import wraps
from typing import Callable, Any
from sqlalchemy.exc import DBAPIError, OperationalError

logger = logging.getLogger(__name__)

# MySQL Error Codes for transient concurrency lock contention:
# 1213: ER_LOCK_DEADLOCK ("Deadlock found when trying to get lock; try restarting transaction")
# 1205: ER_LOCK_WAIT_TIMEOUT ("Lock wait timeout exceeded; try restarting transaction")
DEADLOCK_ERROR_CODES = {1213, 1205}

def is_deadlock_error(exc: Exception) -> bool:
    """Mendeteksi apakah sebuah exception disebabkan oleh InnoDB Deadlock atau Lock Wait Timeout."""
    if isinstance(exc, (OperationalError, DBAPIError)):
        orig = getattr(exc, "orig", None)
        if orig and hasattr(orig, "args") and orig.args:
            code = orig.args[0]
            if code in DEADLOCK_ERROR_CODES:
                return True
    err_msg = str(exc).lower()
    return "deadlock found" in err_msg or "lock wait timeout exceeded" in err_msg

def retry_on_db_deadlock(max_retries: int = 3, base_delay: float = 0.05):
    """
    ⚡ LOAD-003: Dekorator untuk mengulang transaksi database secara otomatis
    jika terdeteksi transient MySQL InnoDB Deadlock (Error 1213) atau Lock Timeout (Error 1205).
    Menerapkan exponential backoff dengan randomized jitter.
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            # Ekstrak objek db session jika ada di kwargs atau args
            db = kwargs.get("db")
            if not db:
                for a in args:
                    if hasattr(a, "rollback") and hasattr(a, "commit"):
                        db = a
                        break

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as exc:
                    if is_deadlock_error(exc) and attempt < max_retries:
                        if db:
                            try:
                                db.rollback()
                            except Exception as rb_exc:
                                logger.warning(f"[DB-RETRY] Rollback sebelum retry gagal pada '{func.__name__}': {rb_exc}")
                        sleep_time = (base_delay * (2 ** attempt)) * random.uniform(0.8, 1.2) + random.uniform(0.01, 0.05)
                        logger.warning(
                            f"[DB-RETRY] Terdeteksi InnoDB Deadlock pada '{func.__name__}'. "
                            f"Mencoba ulang ({attempt + 1}/{max_retries}) dalam {sleep_time * 1000:.1f}ms..."
                        )
                        time.sleep(sleep_time)
                    else:
                        raise
        return wrapper
    return decorator
