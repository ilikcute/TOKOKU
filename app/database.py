import logging
import os
import sys
import re
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker
from app.config import settings

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

db_url = settings.DATABASE_URL
engine = None

# Auto-create MySQL database if it doesn't exist
if db_url.startswith("mysql"):
    try:
        # Ekstrak base URL tanpa database name untuk koneksi awal
        match = re.match(r"(mysql\+pymysql://[^/]+)/([^?]+)", db_url)
        if match:
            server_url = match.group(1)
            db_name = match.group(2)
            temp_engine = create_engine(server_url, pool_pre_ping=True)
            with temp_engine.connect() as conn:
                conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"))
                conn.commit()
            temp_engine.dispose()
            logger.info(f"Database MySQL `{db_name}` siap digunakan.")

            engine = create_engine(
                db_url,
                pool_pre_ping=True,
                pool_size=settings.DB_POOL_SIZE,
                max_overflow=settings.DB_MAX_OVERFLOW,
                pool_recycle=settings.DB_POOL_RECYCLE,
                pool_timeout=settings.DB_POOL_TIMEOUT,
                connect_args={"init_command": "SET SESSION innodb_lock_wait_timeout = 15;"}
            )
        # Test connection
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
        db_url = "sqlite:///./tokoku.db"
        from sqlalchemy.pool import StaticPool
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
else:
    if db_url.startswith("sqlite"):
        from sqlalchemy.pool import StaticPool
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool
        )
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
    """Menegakkan integritas Foreign Key (FK) di SQLite seperti halnya InnoDB MySQL."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()

def ensure_schema_migrations(raise_on_error: bool = True):
    """
    Menjalankan migrasi skema database dengan runner terstruktur.
    Mendelegasikan eksekusi ke app.migrations.run_all_migrations.
    """
    from app.migrations import run_all_migrations
    return run_all_migrations(engine, raise_on_error=raise_on_error)


def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
