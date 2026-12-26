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


def test_batch0_and_batch1_static_ui_audit():
    """Audit statis untuk file Batch 1 + datepicker_modal.py + pagination_helper.py."""
    import ast
    import re
    from pathlib import Path

    targets = [
        "desktop/views/datepicker_modal.py",
        "desktop/views/pagination_helper.py",
        "desktop/views/about_dialog.py",
        "desktop/views/shortcuts_dialog.py",
        "desktop/views/supervisor_override_dialog.py",
        "desktop/views/database_reset_dialog.py",
        "desktop/views/standby_dialog.py",
        "desktop/views/log_viewer_dialog.py",
        "desktop/views/recalculation_dialog.py",
        "desktop/views/backup_restore_dialog.py",
    ]
    for path_str in targets:
        src = Path(path_str).read_text(encoding="utf-8")
        assert re.search(r"#[0-9a-fA-F]{3,8}\b", src) is None, f"Hex literal di {path_str}"
        assert "LabelFrame" not in src, f"LabelFrame di {path_str}"
        assert re.search(r'relief\s*=\s*["\']solid["\']', src) is None, f"relief='solid' di {path_str}"
        assert "BG_MODAL_HEADER" not in src, f"BG_MODAL_HEADER di {path_str}"
        assert not any(ord(ch) > 0x2600 for ch in src), f"Emoji di {path_str}"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "font":
                assert not isinstance(node.value, ast.Tuple), f"Literal font tuple di {path_str}:{node.lineno}"


def test_backup_schedule_open_and_save_without_changes_preserves_config(tk_root):
    """Membuka tab jadwal BackupRestoreDialog lalu simpan tanpa perubahan menjaga config."""
    import copy

    initial_cfg = {
        "enabled": True,
        "frequency": "DAILY",
        "time": "23:30",
        "destination_dir": "backups",
        "retention_enabled": True,
        "retention_max_files": 14,
        "retention_days": 30,
        "telegram_notification": True,
    }
    saved = []

    def _sync_bg(fn, on_done=None, on_error=None, **_kw):
        res = fn()
        if on_done:
            on_done(res)

    with patch("desktop.views.backup_restore_dialog.load_schedule_config", side_effect=lambda: copy.deepcopy(initial_cfg)), \
         patch("desktop.views.backup_restore_dialog.save_schedule_config", side_effect=lambda c: saved.append(copy.deepcopy(c)) or True), \
         patch("desktop.views.backup_restore_dialog.register_scheduled_task", return_value={"status": "SUCCESS"}), \
         patch("desktop.views.backup_restore_dialog.get_scheduler_status", return_value={"exists": False}), \
         patch("desktop.views.backup_restore_dialog.run_in_background", side_effect=_sync_bg), \
         patch("tkinter.messagebox.showinfo"):
        dlg = BackupRestoreDialog(tk_root, main_app=MagicMock())
        dlg._save_schedule_and_register_os()
        dlg.close_modal()

    assert saved == [initial_cfg]


def test_batch1_dialogs_ui_ux_matrix(tk_root):
    """Verifikasi runtime Batch 0 + Batch 1 di 1366x768 & 1920x1080 skala 100% & 125%."""
    import desktop.styles as _styles
    from desktop.styles import BORDER_CONTROL, MODAL_MAX_HEIGHT_RATIO
    from desktop.views.about_dialog import AboutDialog
    from desktop.views.button_helper import UIButton
    from desktop.views.database_reset_dialog import DatabaseResetDialog
    from desktop.views.datepicker_modal import DatePickerModal
    from desktop.views.log_viewer_dialog import LogViewerDialog
    from desktop.views.modal_helper import ScrollableCardFrame
    from desktop.views.recalculation_dialog import InventoryRecalculationDialog
    from desktop.views.shortcuts_dialog import ShortcutsDialog
    from desktop.views.standby_dialog import StandbyDialog
    from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog

    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    scenarios = [(1366, 768, 1.0), (1366, 768, 1.25), (1920, 1080, 1.0), (1920, 1080, 1.25)]
    user_info = {"username": "kasir_test", "full_name": "Kasir Satu", "role": "Cashier"}
    shift_info = {"shift_number": 1}

    for sw, sh, dpi in scenarios:
        orig_dpi = _styles.DPI_SCALE
        _styles.DPI_SCALE = dpi
        try:
            with patch.object(_styles, "_get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch.object(tk.Misc, "winfo_screenwidth", return_value=sw), \
                 patch.object(tk.Misc, "winfo_screenheight", return_value=sh), \
                 patch("desktop.views.about_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.shortcuts_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.supervisor_override_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.database_reset_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.standby_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.log_viewer_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.recalculation_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.backup_restore_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.datepicker_modal._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch("desktop.views.recalculation_dialog.run_in_background"), \
                 patch("desktop.views.backup_restore_dialog.run_in_background"):
                factories = [
                    ("DatePickerModal", lambda: DatePickerModal(tk_root)),
                    ("AboutDialog", lambda: AboutDialog(tk_root)),
                    ("ShortcutsDialog", lambda: ShortcutsDialog(tk_root)),
                    ("SupervisorOverrideDialog", lambda: SupervisorOverrideDialog(tk_root)),
                    ("DatabaseResetDialog", lambda: DatabaseResetDialog(tk_root)),
                    ("StandbyDialog", lambda: StandbyDialog(tk_root, current_user=user_info, active_shift=shift_info)),
                    ("LogViewerDialog", lambda: LogViewerDialog(tk_root)),
                    ("InventoryRecalculationDialog", lambda: InventoryRecalculationDialog(tk_root)),
                    ("BackupRestoreDialog", lambda: BackupRestoreDialog(tk_root, main_app=MagicMock())),
                ]
                for label, factory in factories:
                    dlg = factory()
                    try:
                        dlg.update_idletasks()
                        dlg.update()

                        assert getattr(dlg, "header_frame", None) is None, f"{label} punya header_frame"
                        all_w = list(_walk(dlg))
                        assert not any(isinstance(w, tk.LabelFrame) for w in all_w), f"{label} punya LabelFrame"
                        assert sum(isinstance(w, ScrollableCardFrame) for w in all_w) <= 1, f"{label} scroll ganda"

                        max_h = int(sh * MODAL_MAX_HEIGHT_RATIO)
                        assert dlg.winfo_height() <= max_h + 2, f"{label} ({sw}x{sh} @{dpi}) h={dlg.winfo_height()} > {max_h}"

                        ui_btns = [w for w in all_w if isinstance(w, UIButton)]
                        assert not any(b.variant_name == "success" for b in ui_btns), f"{label} punya tombol hijau success"
                        if label == "BackupRestoreDialog":
                            for tab_id in dlg.notebook.tabs():
                                tab_w = dlg.nametowidget(tab_id)
                                prims = [w for w in _walk(tab_w) if isinstance(w, UIButton) and w.variant_name == "primary"]
                                assert len(prims) <= 1, f"BackupRestoreDialog tab {tab_id} punya {len(prims)} primary"
                        elif label != "DatePickerModal":
                            prims = [b for b in ui_btns if b.variant_name == "primary"]
                            assert len(prims) <= 1, f"{label} punya {len(prims)} primary"
                        else:
                            prims = [b for b in ui_btns if b.variant_name == "primary"]
                            assert len(prims) == 1, f"DatePickerModal punya {len(prims)} primary"

                        for b in ui_btns:
                            if b.variant_name == "secondary" and b.cget("relief") != "flat":
                                assert getattr(b, "_border_frame", None) is not None, f"{label} '{b.cget('text')}' tanpa _border_frame"
                                assert str(b._border_color).lower() == BORDER_CONTROL.lower()
                    finally:
                        if hasattr(dlg, "close_modal"):
                            dlg.close_modal()
                        else:
                            dlg.destroy()
        finally:
            _styles.DPI_SCALE = orig_dpi
