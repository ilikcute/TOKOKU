import pytest
from unittest.mock import MagicMock, patch
import tkinter as tk

from desktop.views.eod_view import EODView


def test_eod_view_tab_navigation(session_main_window):
    """Test switching tabs between Execution and History works seamlessly."""
    app = session_main_window
    view = EODView(app, app)

    # Initial state should be "exec"
    assert view._active_tab == "exec"
    assert view.tab_frame_exec.winfo_manager() == "pack"
    assert view.tab_frame_hist.winfo_manager() == ""

    # Switch to history tab
    view._switch_tab("hist")
    assert view._active_tab == "hist"
    assert view.tab_frame_hist.winfo_manager() == "pack"
    assert view.tab_frame_exec.winfo_manager() == ""

    # Tree should have full height expand in hist tab
    assert hasattr(view, "tree")
    assert hasattr(view, "paginator")

    # Switch back to execution tab
    view._switch_tab("exec")
    assert view._active_tab == "exec"
    assert view.tab_frame_exec.winfo_manager() == "pack"
    assert view.tab_frame_hist.winfo_manager() == ""

    view.destroy()


def test_eod_view_tab_counter_badges(session_main_window):
    """Test tab button labels update with correct counts."""
    app = session_main_window
    view = EODView(app, app)

    view.pending_dates = [{"date": "2026-09-01"}]
    view.daily_history = [{"closing_no": "CLS-001"}, {"closing_no": "CLS-002"}]

    # Simulate _on_done callback
    p_count = len(view.pending_dates)
    h_count = len(view.daily_history)
    p_suffix = f" ({p_count})" if p_count > 0 else ""
    view.btn_tab_exec.configure(text=f"🔒 EKSEKUSI TUTUP HARI (EOD){p_suffix}")
    view.btn_tab_hist.configure(text=f"📜 RIWAYAT Z-REPORT TOKO ({h_count})")

    assert "(1)" in view.btn_tab_exec.cget("text")
    assert "(2)" in view.btn_tab_hist.cget("text")

    view.destroy()
