import os
import sys
import gc
import tempfile
from pathlib import Path
import pytest

TEST_DATABASE_URL = os.getenv(
    "TOKOKU_TEST_DATABASE_URL",
    "mysql+pymysql://root@localhost:3306/pos_inventory_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

# ⚡ PPN-001: Seluruh uji lama ditulis untuk perilaku TANPA pajak. Kunci tarif PPN
# ke 0 agar hasilnya tetap deterministik walau .env mesin pengembang sudah
# menyalakan PPN_RATE (mis. 11). Uji khusus PPN menyalakannya sendiri lewat
# monkeypatch(app.config.settings, "PPN_RATE", 11.0).
os.environ["PPN_RATE"] = "0.0"
os.environ["PRICE_INCLUDES_TAX"] = "false"

tcl_cand = Path(sys.prefix) / "tcl"
if (tcl_cand / "tcl8.6").exists() and "TCL_LIBRARY" not in os.environ:
    os.environ["TCL_LIBRARY"] = str(tcl_cand / "tcl8.6")
if (tcl_cand / "tk8.6").exists() and "TK_LIBRARY" not in os.environ:
    os.environ["TK_LIBRARY"] = str(tcl_cand / "tk8.6")

# ---------------------------------------------------------------------------
# ⚡ WIN-TMP-ACL: Kompatibilitas direktori temp pytest di Windows.
#
# pytest membuat seluruh direktori temp-nya dengan `mkdir(mode=0o700)`
# (lihat Lib/site-packages/_pytest/tmpdir.py baris 133, 135, 152, 162, 166, 191).
# Pada Windows, mode itu diterjemahkan menjadi security descriptor yang MENOLAK
# proses pembuatnya sendiri, sehingga `os.scandir()` atas direktori tersebut
# gagal dengan PermissionError [WinError 5]. Akibatnya setiap uji yang memakai
# fixture `tmp_path` gagal pada tahap setup, dan direktori sisanya tidak dapat
# dihapus lagi.
#
# Terbukti lewat percobaan langsung (scratch/probe_dir_mode.py):
#   os.mkdir(p, 0o700) -> os.listdir(p) PermissionError
#   os.mkdir(p)        -> os.listdir(p) normal
#
# Mode direktori tidak bermakna di Windows (hanya bit read-only yang berlaku),
# jadi mode dipaksa ke default. Pada POSIX shim ini tidak aktif sama sekali.
# ---------------------------------------------------------------------------
if sys.platform == "win32":
    _tcl_dir = os.path.join(sys.prefix, "tcl", "tcl8.6")
    _tk_dir = os.path.join(sys.prefix, "tcl", "tk8.6")
    if os.path.exists(_tcl_dir):
        os.environ.setdefault("TCL_LIBRARY", _tcl_dir)
    if os.path.exists(_tk_dir):
        os.environ.setdefault("TK_LIBRARY", _tk_dir)

    _os_mkdir_original = os.mkdir

    def _os_mkdir_windows_safe(path, mode=0o777, *args, **kwargs):
        return _os_mkdir_original(path, 0o777, *args, **kwargs)

    os.mkdir = _os_mkdir_windows_safe

# Arahkan temp pytest ke direktori bersih DI DALAM proyek. Direktori temp sesi
# dapat berisi sisa `pytest-of-*` yang sudah tidak bisa dienumerasi, dan pytest
# akan gagal saat membersihkannya. Direktori ini diabaikan oleh git.
_TMP_ROOT = Path(__file__).resolve().parent.parent / ".pytest_basetemp"
try:
    _TMP_ROOT.mkdir(parents=True, exist_ok=True)
    _probe = _TMP_ROOT / "_write_probe"
    _probe.mkdir(parents=True, exist_ok=True)
    _probe.rmdir()
    tempfile.tempdir = str(_TMP_ROOT)
    _TEST_LOGS = _TMP_ROOT / "logs"
    _TEST_LOGS.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("TOKOKU_LOG_DIR", str(_TEST_LOGS))
except Exception:  # pragma: no cover - jangan gagalkan koleksi uji jika _TMP_ROOT terkunci
    pass

import os
import sys
_base_py = os.path.dirname(sys.executable)
_tcl_dir = os.path.join(_base_py, "tcl", "tcl8.6")
_tk_dir = os.path.join(_base_py, "tcl", "tk8.6")
if os.path.exists(_tcl_dir):
    os.environ.setdefault("TCL_LIBRARY", _tcl_dir)
if os.path.exists(_tk_dir):
    os.environ.setdefault("TK_LIBRARY", _tk_dir)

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
        try:
            from desktop.main_window import MainWindow
            _shared_main_app = MainWindow()
            _shared_main_app.withdraw()
        except Exception as e:
            pytest.skip(f"Tkinter environment not available: {e}")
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


@pytest.fixture(autouse=True)
def _mock_tkinter_messageboxes():
    """Mencegah dialog modal messagebox menggantung proses pengujian."""
    from unittest.mock import patch
    try:
        import tkinter.messagebox as mb
    except ImportError:
        yield
        return

    with patch.object(mb, "showinfo", return_value="ok"), \
         patch.object(mb, "showwarning", return_value="ok"), \
         patch.object(mb, "showerror", return_value="ok"), \
         patch.object(mb, "askyesno", return_value=True), \
         patch.object(mb, "askokcancel", return_value=True), \
         patch.object(mb, "askquestion", return_value="yes"):
        yield


@pytest.fixture(autouse=True)
def _stabilize_ppn_rate_for_gui():
    """
    ⚡ PPN-001 (FASE 3): layar kasir & modul label rak mengambil tarif PPN dari
    server saat dibuat (api_client.get_ppn_config). Di lingkungan uji, panggilan
    itu dibuat deterministik dengan tarif 0 supaya uji UI lama yang ditulis untuk
    perilaku TANPA pajak tidak bergantung pada ada/tidaknya server pengembang di
    localhost:8000. Uji khusus PPN menyetel sendiri nilai `view.ppn_rate`.
    """
    from unittest.mock import patch

    with patch(
        "desktop.api_client.APIClient.get_ppn_config",
        return_value={"ppn_rate": 0.0, "ppn_active": False, "price_includes_tax": False},
    ):
        yield


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    from sqlalchemy import create_engine, text

    server_url, _, db_name = TEST_DATABASE_URL.rpartition("/")
    try:
        admin_engine = create_engine(server_url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
        with admin_engine.connect() as conn:
            conn.execute(text(f"CREATE DATABASE IF NOT EXISTS `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
            try:
                conn.execute(text("SET GLOBAL innodb_lock_wait_timeout = 60"))
            except Exception:
                pass
        admin_engine.dispose()
    except Exception:
        pass

    import app.database as database
    import app.models  # noqa: F401
    import app.migrations as migrations

    database.Base.metadata.create_all(bind=database.engine)
    migrations.ensure_orm_columns_exist(database.engine)
    migrations.run_all_migrations(database.engine, raise_on_error=False)

    # Fast table truncation without dropping the entire database schema
    with database.engine.begin() as conn:
        if database.engine.dialect.name == "mysql":
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
            for table in reversed(database.Base.metadata.sorted_tables):
                conn.execute(text(f"TRUNCATE TABLE `{table.name}`"))
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
        elif database.engine.dialect.name == "sqlite":
            conn.execute(text("PRAGMA foreign_keys = OFF"))
            for table in reversed(database.Base.metadata.sorted_tables):
                conn.execute(text(f"DELETE FROM `{table.name}`"))
            conn.execute(text("PRAGMA foreign_keys = ON"))

    from app.seed_data import seed_initial_data
    from app.auth import get_password_hash
    from app.models import User

    with database.SessionLocal() as db:
        seed_initial_data(db, include_sample_products=True)
        for u in db.query(User).filter(User.username.in_(["admin", "kasir1", "spv1", "gudang1"])).all():
            if u.username == "admin":
                u.password_hash = get_password_hash("admin123")
            u.must_change_password = False
        db.commit()
    yield
    try:
        database.engine.dispose()
    except Exception:
        pass