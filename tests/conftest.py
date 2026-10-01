import os
import sys
import gc
import pytest

TEST_DATABASE_URL = os.getenv(
    "TOKOKU_TEST_DATABASE_URL",
    "mysql+pymysql://root@localhost:3306/pos_inventory_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

try:
    import tkinter as tk
except ImportError:
    tk = None

try:
    import customtkinter as ctk
    ctk.deactivate_automatic_dpi_awareness()
except Exception:
    pass

_shared_main_app = None

@pytest.fixture(scope="session")
def session_main_window():
    global _shared_main_app
    if _shared_main_app is None:
        from desktop.main_window import MainWindow
        _shared_main_app = MainWindow()
        _shared_main_app.withdraw()
    yield _shared_main_app


@pytest.fixture(autouse=True)
def clean_memory_and_gc():
    try:
        from app.routers.pos_router import invalidate_promo_cache
        invalidate_promo_cache()
    except Exception:
        pass
    yield
    gc.collect()


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    from sqlalchemy import create_engine, text

    server_url, _, db_name = TEST_DATABASE_URL.rpartition("/")
    admin_engine = create_engine(server_url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    with admin_engine.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS `{db_name}`"))
        conn.execute(text(f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
    admin_engine.dispose()

    import app.database as database
    import app.models  # noqa: F401

    database.Base.metadata.create_all(bind=database.engine)

    from app.seed_data import seed_initial_data
    from app.auth import get_password_hash
    from app.models import User

    with database.SessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        admin_user = db.query(User).filter(User.username == "admin").first()
        if admin_user:
            admin_user.password_hash = get_password_hash("admin123")
    yield
    try:
        database.engine.dispose()
    except Exception:
        pass