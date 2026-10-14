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
