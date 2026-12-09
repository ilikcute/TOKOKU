import os
import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.backup_restore_dialog import BackupRestoreDialog

@pytest.fixture(scope="module")
def tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        yield root
        try:
            root.destroy()
        except Exception:
            pass
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")

def test_backup_restore_dialog_instantiation(tk_root):
    mock_app = MagicMock()
    mock_app.current_user = {"id": 1, "username": "admin", "role": "ADMIN"}

    dlg = BackupRestoreDialog(tk_root, main_app=mock_app)
    assert dlg.winfo_exists()
    assert dlg.notebook is not None

    # Tab 1: Backup controls
    assert dlg.ent_backup_dest is not None
    assert dlg.var_bk_mysql.get() is True
    assert dlg.var_bk_sqlite.get() is True
    assert dlg.var_bk_verify.get() is False
    assert dlg.tree_history is not None

    # Tab 2: Restore controls
    assert dlg.ent_restore_file is not None
    assert dlg.btn_run_restore is not None

    # Tab 3: Scheduler controls
    assert dlg.cb_frequency.get() in ["DAILY", "WEEKLY"]
    assert ":" in dlg.cb_time.get()
    assert dlg.var_sch_enabled.get() in [True, False]
    assert dlg.var_sch_ret_enabled.get() is True

    dlg.destroy()

def test_restore_rbac_rejects_non_admin(tk_root):
    mock_app = MagicMock()
    mock_app.current_user = {"id": 2, "username": "kasir1", "role": "KASIR"}

    dlg = BackupRestoreDialog(tk_root, main_app=mock_app)
    dlg.ent_restore_file.insert(0, "dummy_backup.sql")

    with patch("desktop.views.backup_restore_dialog.os.path.exists", return_value=True):
        with patch("desktop.views.backup_restore_dialog.messagebox.showerror") as mock_err:
            dlg._do_restore_with_rbac()
            assert mock_err.called
            args, _ = mock_err.call_args
            assert "Akses Ditolak" in args[0]

    dlg.destroy()

def test_restore_file_inspection_logic(tk_root):
    mock_app = MagicMock()
    dlg = BackupRestoreDialog(tk_root, main_app=mock_app)

    with patch("desktop.views.backup_restore_dialog.os.path.exists", return_value=True):
        with patch("desktop.views.backup_restore_dialog.os.path.getsize", return_value=102400):
            with patch("desktop.views.backup_restore_dialog.verify_backup_checksum", return_value=True):
                dlg._inspect_restore_file("tokoku_mysql_20260829_100000.sql")
                assert "MySQL Server" in dlg.lbl_meta_type.cget("text")
                assert "100.0 KB" in dlg.lbl_meta_size.cget("text")
                assert "VALID & COCOK" in dlg.lbl_meta_checksum.cget("text")

    dlg.destroy()

def test_operation_loading_modal_lifecycle(tk_root):
    from desktop.views.backup_restore_dialog import OperationLoadingModal

    cancelled = []
    modal = OperationLoadingModal(
        tk_root,
        title="Testing Loading",
        header_title="TEST PROSES",
        header_subtitle="Subtitle test",
        default_headline="Headline test",
        on_cancel=lambda: cancelled.append(True),
    )
    assert modal.winfo_exists()
    assert modal.prog_bar is not None
    assert modal.lbl_timer is not None
    assert modal.btn_cancel_op is not None

    modal.set_progress("Tahap 1/4: Mengekspor MySQL...")
    assert modal._has_real_progress is True
    assert "Mengekspor MySQL" in modal.lbl_step_detail.cget("text")

    # Check ticker animation execution tidak menimpa progress nyata
    modal._tick_animation()
    assert modal._frame_idx > 0
    assert "Mengekspor MySQL" in modal.lbl_step_detail.cget("text")

    modal._handle_cancel()
    assert cancelled == [True]

    # Stop and close
    modal.stop_and_close()
    assert not modal.winfo_exists()

def test_close_modal_protection_during_processing(tk_root):
    mock_app = MagicMock()
    dlg = BackupRestoreDialog(tk_root, main_app=mock_app)

    dlg.is_processing = True
    with patch("desktop.views.backup_restore_dialog.messagebox.showwarning") as mock_warn:
        res = dlg.close_modal()
        assert res == "break"
        assert dlg.winfo_exists()
        assert mock_warn.called

    dlg.is_processing = False
    dlg.close_modal()
    assert not dlg.winfo_exists()
