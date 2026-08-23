import logging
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
            pool_size=10,
            max_overflow=20,
            pool_recycle=3600,
            pool_timeout=30
        )
        # Test connection
        with engine.connect() as conn:
            pass
        logger.info("Berhasil terhubung ke MySQL database.")
    except Exception as e:
        logger.warning(f"Koneksi MySQL gagal ({e}). Beralih otomatis ke SQLite lokal 'tokoku.db'...")
        db_url = "sqlite:///./tokoku.db"
        engine = create_engine(db_url, connect_args={"check_same_thread": False})
else:
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    engine = create_engine(db_url, connect_args=connect_args)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def ensure_schema_migrations():
    """Ensure newly added columns exist in existing tables without breaking data."""
    try:
        with engine.connect() as conn:
            # 1. products.unit_id
            try:
                conn.execute(text("ALTER TABLE products ADD COLUMN unit_id INT NULL;"))
                conn.commit()
            except Exception:
                pass
    except Exception as e:
        logger.warning(f"Schema migration info: {e}")

def get_db():
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
