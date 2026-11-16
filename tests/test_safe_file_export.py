import os
import sys
import pytest
from desktop.export_helper import (
    get_safe_export_dir,
    is_safe_export_dir,
    format_export_error,
    ask_save_as_filename,
    safe_save_workbook,
    export_records_to_csv,
    install_safe_file_export_guards
)

def test_get_safe_export_dir():
    d = get_safe_export_dir()
    assert os.path.exists(d)
    assert os.access(d, os.W_OK)
    # Shouldn't be in Program Files
    pf = os.environ.get("ProgramFiles", "C:\\Program Files")
    assert not os.path.abspath(d).lower().startswith(os.path.abspath(pf).lower())

def test_is_safe_export_dir():
    safe_dir = get_safe_export_dir()
    assert is_safe_export_dir(safe_dir) is True

    # Program files should be flagged unsafe
    pf = os.environ.get("ProgramFiles", "C:\\Program Files")
    assert is_safe_export_dir(pf) is False

    pf86 = os.environ.get("ProgramFiles(x86)", "C:\\Program Files (x86)")
    if pf86:
        assert is_safe_export_dir(pf86) is False

    # Empty or non-existent path
    assert is_safe_export_dir("") is False
    assert is_safe_export_dir(None) is False

def test_format_export_error():
    pe = PermissionError(13, "Permission denied")
    msg = format_export_error(pe, "Rekap.xlsx")
    assert "Akses ditolak" in msg
    assert "Rekap.xlsx" in msg
    assert "Microsoft Excel" in msg

    # Normal error should pass through
    ve = ValueError("Invalid data")
    assert format_export_error(ve) == "Invalid data"

import tempfile
from pathlib import Path

def test_safe_save_workbook_and_guard():
    import openpyxl

    install_safe_file_export_guards()
    test_dir = os.path.join(tempfile.gettempdir(), "tokoku_test_export")
    os.makedirs(test_dir, exist_ok=True)
    tmp_path = Path(test_dir)
    wb = openpyxl.Workbook()
    target_file = str(tmp_path / "subfolder" / "test_out.xlsx")
    
    # Safe save creates parent directory automatically
    res = safe_save_workbook(wb, target_file)
    assert os.path.exists(res)

    # Calling wb.save directly should also auto-create parent dir due to guard
    target_file2 = str(tmp_path / "another_subfolder" / "test_out2.xlsx")
    wb.save(target_file2)
    assert os.path.exists(target_file2)

def test_export_records_to_csv():
    test_dir = os.path.join(tempfile.gettempdir(), "tokoku_test_export")
    os.makedirs(test_dir, exist_ok=True)
    tmp_path = Path(test_dir)
    target_csv = str(tmp_path / "sub" / "test.csv")
    headers = ["Col1", "Col2"]
    rows = [["Val1", "Val2"]]
    res = export_records_to_csv(target_csv, headers, rows)
    assert os.path.exists(res)
    with open(res, "r", encoding="utf-8-sig") as f:
        content = f.read()
    assert "Col1;Col2" in content
    assert "Val1;Val2" in content

def test_filedialog_asksaveasfilename_guard(monkeypatch):
    import tkinter.filedialog as fd
    
    called_opts = {}
    def mock_show(self):
        return "mock_path.xlsx"

    monkeypatch.setattr(fd.SaveAs, "show", mock_show)

    install_safe_file_export_guards()
    # Call without initialdir
    fd.asksaveasfilename(title="Test")

