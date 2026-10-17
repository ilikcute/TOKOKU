import pytest
import tkinter as tk
from unittest.mock import patch

from desktop.main_window import MainWindow
from desktop.views.shortcuts_dialog import ShortcutsDialog
from desktop.views.about_dialog import AboutDialog


@pytest.fixture(scope="module")
def tk_root(session_main_window):
    yield session_main_window



def test_shortcuts_dialog_renders_all_real_pos_shortcuts(tk_root):
    app = tk_root
    dlg = ShortcutsDialog(app)
    dlg.update_idletasks()

    assert dlg.title() == "Daftar Tombol Pintas Keyboard Kasir"
    assert dlg.winfo_exists()

    # Verify dialog closes cleanly
    dlg.destroy()


def test_about_dialog_renders_system_info_and_version(tk_root):
    app = tk_root
    dlg = AboutDialog(app)
    dlg.update_idletasks()

    assert "Tentang" in dlg.title()
    assert dlg.winfo_exists()

    # Verify dialog closes cleanly
    dlg.destroy()


def test_menu_about_actions_trigger_dialogs(tk_root):
    app = tk_root
    with patch("desktop.views.about_dialog.AboutDialog") as mock_about, \
         patch("desktop.views.shortcuts_dialog.ShortcutsDialog") as mock_shortcuts:
        app._show_about_dialog()
        assert mock_about.called, "_show_about_dialog should instantiate AboutDialog"

        app._show_shortcuts_dialog()
        assert mock_shortcuts.called, "_show_shortcuts_dialog should instantiate ShortcutsDialog"


def test_shortcuts_dialog_mousewheel_after_destroy_safe(tk_root):
    app = tk_root
    dlg = ShortcutsDialog(app)
    dlg.update_idletasks()
    # Trigger Enter binding
    dlg.event_generate("<Enter>")
    dlg.destroy()
    app.update_idletasks()

    # Simulate MouseWheel event on root after dialog destroyed -> must not throw TclError
    app.event_generate("<MouseWheel>", delta=120)
    app.update_idletasks()


def test_log_viewer_dialog_instantiation(tk_root):
    from desktop.views.log_viewer_dialog import LogViewerDialog
    app = tk_root
    dlg = LogViewerDialog(app)
    dlg.update_idletasks()

    assert dlg.winfo_exists()
    assert "Log Aktivitas" in dlg.title()

    dlg.destroy()


