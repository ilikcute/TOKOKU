"""
Tests for Database Fail-Fast & Fallback Rules
=============================================
Memverifikasi bahwa fail-fast connection guard di app.database:
1. Menolak silent fallback ke SQLite jika koneksi MySQL gagal dan ALLOW_SQLITE_FALLBACK tidak diset.
2. Kebal terhadap manipulasi nama skrip / sys.argv (skrip dengan nama 'migrat' TIDAK otomatis dapat izin fallback).
3. Mengizinkan fallback HANYA jika ALLOW_SQLITE_FALLBACK diset eksplisit ('true', '1', 'yes').
"""

import os
import sys
import pytest
from unittest.mock import patch, MagicMock
from sqlalchemy.exc import OperationalError


def test_mysql_failure_without_fallback_flag_raises_fatal_error(monkeypatch):
    """
    Koneksi MySQL gagal tanpa ALLOW_SQLITE_FALLBACK harus raise RuntimeError fatal.
    Bahkan jika sys.argv mengandung kata 'migrat' atau nama skrip 'run_production_migrator.py'.
    """
    orig_db = sys.modules.get("app.database")
    monkeypatch.delenv("ALLOW_SQLITE_FALLBACK", raising=False)
    monkeypatch.setattr(sys, "argv", ["run_production_migrator.py", "--migrate-all"])

    from app.config import settings
    monkeypatch.setattr(settings, "DATABASE_URL", "mysql+pymysql://root:wrongpass@127.0.0.1:3306/pos_inventory_db")

    try:
        # Mock create_engine agar melempar error koneksi
        with patch("sqlalchemy.create_engine") as mock_engine:
            mock_engine.side_effect = OperationalError("connection", {}, Exception("Can't connect to MySQL server"))

            # Bersihkan module app.database dari sys.modules agar blok inisialisasi dievaluasi ulang
            sys.modules.pop("app.database", None)

            with pytest.raises(RuntimeError) as exc_info:
                import app.database

            assert "FATAL DATABASE CONNECTION" in str(exc_info.value)
            assert "Aplikasi BERHENTI untuk mencegah penulisan data ke database SQLite" in str(exc_info.value)
    finally:
        if orig_db is not None:
            sys.modules["app.database"] = orig_db


def test_mysql_failure_with_explicit_fallback_flag_activates_sqlite(monkeypatch):
    """
    Jika ALLOW_SQLITE_FALLBACK diset eksplisit 'true', kegagalan MySQL mengaktifkan fallback SQLite.
    """
    orig_db = sys.modules.get("app.database")
    monkeypatch.setenv("ALLOW_SQLITE_FALLBACK", "true")
    monkeypatch.setattr(sys, "argv", ["main.py"])

    from app.config import settings
    monkeypatch.setattr(settings, "DATABASE_URL", "mysql+pymysql://root:wrongpass@127.0.0.1:3306/pos_inventory_db")

    try:
        # Mock koneksi mysql pertama gagal, koneksi sqlite kedua berhasil
        call_count = 0

        def mock_create_engine_impl(url, *args, **kwargs):
            nonlocal call_count
            call_count += 1
            if "mysql" in str(url):
                raise OperationalError("connection", {}, Exception("MySQL down"))
            from sqlalchemy import create_engine as real_create
            return real_create("sqlite:///:memory:")

        with patch("app.database.create_engine", side_effect=mock_create_engine_impl):
            sys.modules.pop("app.database", None)
            import app.database

            assert app.database.engine is not None
            # Engine terbuat dari sqlite fallback
            assert "sqlite" in str(app.database.engine.url)
    finally:
        if orig_db is not None:
            sys.modules["app.database"] = orig_db


def test_local_server_does_not_double_import_on_fatal_db_error(monkeypatch):
    """start_background_server tidak boleh menelan RuntimeError DB lalu mengimpor main:app ulang."""
    import types
    import uvicorn
    from desktop import local_server

    monkeypatch.setattr(local_server, "is_port_in_use", lambda port: False)
    uvicorn_calls = []
    monkeypatch.setattr(uvicorn, "Config", lambda *a, **kw: uvicorn_calls.append(a))

    import_attempts = 0
    orig_main = sys.modules.get("main")
    fake_main = types.ModuleType("main")

    def _boom_getattr(name):
        nonlocal import_attempts
        import_attempts += 1
        raise RuntimeError("FATAL DATABASE CONNECTION: WinError 10061")

    fake_main.__getattr__ = _boom_getattr
    sys.modules["main"] = fake_main
    orig_attempted = local_server._BG_SERVER_ATTEMPTED
    orig_last_err = local_server._LAST_SERVER_ERROR
    try:
        local_server.start_background_server()
        assert import_attempts == 1
        assert uvicorn_calls == []
        assert local_server.has_background_server_attempted() is True
        assert "FATAL DATABASE CONNECTION" in (local_server.get_last_server_error() or "")
    finally:
        local_server._BG_SERVER_ATTEMPTED = orig_attempted
        local_server._LAST_SERVER_ERROR = orig_last_err
        if orig_main is not None:
            sys.modules["main"] = orig_main
        else:
            sys.modules.pop("main", None)


def test_sync_runtime_db_settings_updates_uninitialized_config(monkeypatch):
    """_sync_runtime_db_settings menyinkronkan settings.DATABASE_URL bila app.database belum terimpor."""
    from desktop import local_server
    from app.config import settings

    orig_url = settings.DATABASE_URL
    orig_env_url = os.environ.get("DATABASE_URL")
    orig_env_fb = os.environ.get("ALLOW_SQLITE_FALLBACK")
    orig_db = sys.modules.pop("app.database", None)
    try:
        local_server._sync_runtime_db_settings(database_url="sqlite:///./custom_offline.db", allow_fallback=True)
        assert settings.DATABASE_URL == "sqlite:///./custom_offline.db"
        assert os.environ.get("ALLOW_SQLITE_FALLBACK") == "true"
    finally:
        settings.DATABASE_URL = orig_url
        if orig_env_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = orig_env_url
        if orig_env_fb is None:
            os.environ.pop("ALLOW_SQLITE_FALLBACK", None)
        else:
            os.environ["ALLOW_SQLITE_FALLBACK"] = orig_env_fb
        if orig_db is not None:
            sys.modules["app.database"] = orig_db
