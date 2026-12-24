import logging
import os
import re
import threading
import time
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

db_url = settings.DATABASE_URL
engine = None

def _create_sqlite_engine(url: str):
    """Gunakan StaticPool khusus SQLite :memory:; file SQLite WAL memakai NullPool agar aman diakses multi-thread."""
    if ":memory:" in url or url.rstrip("/") == "sqlite://":
        from sqlalchemy.pool import StaticPool
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    from sqlalchemy.pool import NullPool
    return create_engine(
        url,
        connect_args={"check_same_thread": False, "timeout": 30},
        poolclass=NullPool,
    )


# File penanda sementara ketika proses Restore Database sedang berlangsung
RESTORE_LOCK_FILE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".restore_in_progress.lock"))
_SCHEMA_HEAL_LOCK = threading.Lock()
_LAST_SCHEMA_HEAL_TS = 0.0

# Configure MySQL engine (with optional auto-create database if enabled via settings)
if db_url.startswith("mysql"):
    try:
        from sqlalchemy.engine import make_url
        url_obj = make_url(db_url)
        db_name = url_obj.database

        # Coba auto-create database jika diaktifkan dan user memiliki privilege DDL (CREATE DATABASE)
        if getattr(settings, "AUTO_CREATE_DB", True) and db_name and re.match(r"^[a-zA-Z0-9_]+$", db_name):
            temp_engine = None
            try:
                server_url = url_obj.set(database="")
                temp_engine = create_engine(
                    server_url,
                    pool_pre_ping=True,
                    connect_args={"connect_timeout": 4},
                )
                with temp_engine.connect() as conn:
                    conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
                    conn.commit()
                logger.info(f"Database MySQL `{db_name}` siap digunakan.")
            except Exception as ddl_exc:
                err_lower = str(ddl_exc).lower()
                if any(tok in err_lower for tok in ("2003", "2002", "10061", "can't connect to mysql", "timed out", "name or service not known", "getaddrinfo")):
                    # Server MySQL tidak dapat dijangkau sama sekali; gagal-cepat tanpa tunggu koneksi kedua
                    raise
                # S2: Jangan gagalkan koneksi jika user tidak punya privilege DDL tapi DB sudah ada (sanitasi log dari leak kredensial)
                logger.warning(
                    f"Pemeriksaan auto-create database `{db_name}` dilewati (user runtime tanpa hak akses DDL server). "
                    "Melanjutkan koneksi langsung ke target database..."
                )
            finally:
                if temp_engine is not None:
                    try:
                        temp_engine.dispose()
                    except Exception:
                        pass

        # S1: Engine target selalu diinisialisasi terlepas dari hasil regex/DDL
        engine = create_engine(
            db_url,
            pool_pre_ping=True,
            pool_size=settings.DB_POOL_SIZE,
            max_overflow=settings.DB_MAX_OVERFLOW,
            pool_recycle=settings.DB_POOL_RECYCLE,
            pool_timeout=settings.DB_POOL_TIMEOUT,
            connect_args={
                "init_command": "SET SESSION innodb_lock_wait_timeout = 15;",
                "connect_timeout": 5
            }
        )
        # Test connection langsung ke database target
        with engine.connect() as conn:
            pass
        logger.info("Berhasil terhubung ke MySQL database.")
    except Exception as e:
        allow_fallback = os.getenv("ALLOW_SQLITE_FALLBACK", "").strip().lower() in ("true", "1", "yes")
        if not allow_fallback:
            db_name_hint = settings.DATABASE_URL.split("?")[0].split("@")[-1]
            raise RuntimeError(
                "FATAL DATABASE CONNECTION: Tidak dapat terhubung ke server MySQL "
                f"({db_name_hint}): {e}\n\n"
                "Aplikasi BERHENTI untuk mencegah penulisan data ke database SQLite "
                "lokal yang tidak tersinkron ke pusat (data multi-station bisa hilang/terpecah).\n"
                "PERBAIKI koneksi MySQL (cek server, kredensial, jaringan) lalu jalankan ulang.\n"
                "Jika Anda MEMANG berniat menjalankan mode offline SQLite lokal secara disengaja, "
                "set env ALLOW_SQLITE_FALLBACK=true (transparan, bukan senyap)."
            )
        logger.error(
            f"Koneksi MySQL GAGAL ({e}). MODE OFFLINE SQLITE LOKAL DIAKTIFKAN "
            f"karena ALLOW_SQLITE_FALLBACK=true. PERHATIAN: data yang ditulis di "
            f"tokoku.db tidak ter-sinkron ke database pusat secara otomatis."
        )
        import sys
        _root_dir = (
            os.path.dirname(os.path.abspath(sys.executable))
            if getattr(sys, "frozen", False)
            else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        )
        db_url = f"sqlite:///{os.path.join(_root_dir, 'tokoku.db')}"
        engine = _create_sqlite_engine(db_url)
else:
    if db_url.startswith("sqlite"):
        engine = _create_sqlite_engine(db_url)
    else:
        engine = create_engine(db_url, connect_args={})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Enforce Foreign Key (FK) constraints on SQLite connections (both fallback and testing)
from sqlalchemy import event
from sqlalchemy.engine import Engine
import sqlite3

@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Menegakkan integritas Foreign Key (FK), WAL concurrency mode, dan busy timeout di SQLite."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()


def is_restore_in_progress() -> bool:
    """Memeriksa apakah proses Restore Database sedang berjalan aktif."""
    try:
        if os.path.exists(RESTORE_LOCK_FILE):
            age = time.time() - os.path.getmtime(RESTORE_LOCK_FILE)
            if age < 2100:
                return True
            try:
                os.remove(RESTORE_LOCK_FILE)
            except Exception:
                pass
    except Exception:
        pass
    return False


def ensure_schema_migrations(raise_on_error: bool = True, force_recheck: bool = False):
    """
    Menjalankan migrasi skema database dengan runner terstruktur.
    Mendelegasikan eksekusi ke app.migrations.run_all_migrations.
    """
    from app.migrations import run_all_migrations
    return run_all_migrations(engine, raise_on_error=raise_on_error, force_recheck=force_recheck)


def heal_database_schema_if_needed(exc: Exception = None) -> bool:
    """
    Self-healing otomatis ketika server mendeteksi error skema (1054 Unknown column /
    1146 Table doesn't exist), misalnya sesaat setelah pengguna melakukan Restore
    file backup SQL versi lama saat server sedang berjalan.
    """
    global _LAST_SCHEMA_HEAL_TS
    if is_restore_in_progress():
        return False

    now = time.time()
    if now - _LAST_SCHEMA_HEAL_TS < 3.0:
        # Jika thread lain baru saja menjalankan auto-heal dalam 3 detik terakhir,
        # tunggu lock selesai lalu kembalikan True.
        with _SCHEMA_HEAL_LOCK:
            return (time.time() - _LAST_SCHEMA_HEAL_TS) < 15.0

    with _SCHEMA_HEAL_LOCK:
        now = time.time()
        if now - _LAST_SCHEMA_HEAL_TS < 3.0:
            return True

        if is_restore_in_progress():
            return False

        try:
            logger.warning(
                f"Terdeteksi ketidakcocokan skema database ({exc}). "
                "Menjalankan auto-heal migrasi skema otomatis..."
            )
            try:
                engine.dispose()
            except Exception:
                pass

            from app.migrations import run_all_migrations, ensure_orm_columns_exist
            run_all_migrations(engine, raise_on_error=False, force_recheck=True)
            ensure_orm_columns_exist(engine)

            # Pastikan akun default tersedia jika tabel users baru dibuat dan kosong
            try:
                from app.models import User
                from app.seed_data import seed_initial_data
                chk_db = SessionLocal()
                try:
                    if chk_db.query(User).first() is None:
                        logger.info("Tabel users kosong pasca-pemulihan skema. Melakukan seeding akun default...")
                        seed_initial_data(chk_db, include_sample_products=False)
                finally:
                    chk_db.close()
            except Exception as seed_err:
                logger.debug(f"Auto-seed pasca schema heal dilewati: {seed_err}")

            # Invalidate in-memory caches jika ada
            try:
                from app.routers.pos_router import invalidate_promo_cache
                invalidate_promo_cache()
            except Exception:
                pass

            _LAST_SCHEMA_HEAL_TS = time.time()
            logger.info("Auto-heal migrasi skema database berhasil diselesaikan.")
            return True
        except Exception as heal_err:
            logger.error(f"Gagal menjalankan auto-heal skema database: {heal_err}")
            return False


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
