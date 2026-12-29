"""Guard tests untuk tools/build_all_distributions.py sesuai retail-db-performance (aplikasi.md)."""

import subprocess
from unittest.mock import patch

import pytest

from tools import build_all_distributions as bad


def test_run_prebuild_tests_aborts_on_failure():
    with patch.object(bad.subprocess, "run", return_value=subprocess.CompletedProcess(["pytest"], 1)):
        with pytest.raises(RuntimeError, match="Pre-build test gagal"):
            bad.run_prebuild_tests()


def test_build_pos_app_cleans_stale_dir_and_aborts_on_copy_error(tmp_path):
    fake_dist = tmp_path / "dist"
    stale_dir = fake_dist / "TOKOKU_POS"
    stale_dir.mkdir(parents=True)
    stale_file = stale_dir / "old_leftover.dll"
    stale_file.write_text("stale", encoding="utf-8")

    build_src = fake_dist / "TOKOKU_POS_Build"
    build_src.mkdir(parents=True)
    (build_src / "TOKOKU_POS.exe").write_text("bin", encoding="utf-8")

    with (
        patch.object(bad, "DIST_DIR", str(fake_dist)),
        patch.object(bad.subprocess, "run", return_value=subprocess.CompletedProcess(["pyi"], 0)),
        patch.object(bad.shutil, "copy2", side_effect=PermissionError("locked")),
    ):
        with pytest.raises(RuntimeError, match="Gagal menyalin file build"):
            bad.build_pos_app()

    # Folder lama harus sudah dibersihkan sebelum PyInstaller/copy berjalan
    assert not stale_file.exists()
