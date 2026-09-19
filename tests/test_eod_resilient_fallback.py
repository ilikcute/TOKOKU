import pytest
from unittest.mock import MagicMock, patch
from desktop.api_client import APIError
from desktop.views.eod_view import EODView


def test_eod_task_fallback_on_connection_error(session_main_window):
    """
    Test that when close_the_day raises ConnectionError (503 'Tidak dapat terhubung ke Server'),
    _task polls the server history and if found, returns verified success instead of failing.
    """
    app = session_main_window
    view = EODView(app, app)
    view.ent_eod_date.delete(0, "end")
    view.ent_eod_date.insert(0, "2026-09-19")

    mock_history = [
        {
            "closing_no": "Z-EOD-1-20260919",
            "closing_date": "2026-09-19",
            "grand_total_sales": 1500000.0,
            "total_shifts": 2,
            "total_transactions": 25,
            "status": "LOCKED"
        }
    ]

    mock_z_report = {
        "closing_no": "Z-EOD-1-20260919",
        "closing_date": "2026-09-19",
        "store_name": "Toko Utama",
        "closed_by": "Administrator",
        "grand_total_sales": 1500000.0,
        "total_shifts_processed": 2,
        "total_transactions": 25,
        "total_cash": 1000000.0,
        "total_qris": 500000.0,
        "total_debit": 0.0,
        "total_credit": 0.0,
        "status": "LOCKED"
    }

    # Simulate close_the_day raising connection error, but get_eod_history succeeding
    with patch("desktop.views.eod_view.api_client.close_the_day", side_effect=APIError("Tidak dapat terhubung ke Server di http://localhost:8000. Pastikan server backend sedang berjalan!", status_code=503)), \
         patch("desktop.views.eod_view.api_client.get_eod_history", return_value=mock_history), \
         patch("desktop.views.eod_view.api_client.get_z_report", return_value=mock_z_report), \
         patch("desktop.views.eod_view.messagebox.askyesno", return_value=True), \
         patch("desktop.views.eod_view.run_in_background") as mock_run_bg:

        view._do_close_the_day()

        # Check that run_in_background was called with _task
        assert mock_run_bg.called
        task_fn = mock_run_bg.call_args[0][0]

        # Execute the task function directly
        result = task_fn()

        assert result is not None
        assert result.get("verified_via_fallback") is True
        assert "Z-EOD-1-20260919" in result.get("message")
        assert result.get("z_report")["grand_total_sales"] == 1500000.0


def test_eod_task_fallback_on_timeout_error(session_main_window):
    """
    Test that when close_the_day raises Timeout (504),
    _task recovers by verifying backend history.
    """
    app = session_main_window
    view = EODView(app, app)
    view.ent_eod_date.delete(0, "end")
    view.ent_eod_date.insert(0, "2026-09-18")

    mock_history = [
        {
            "closing_no": "Z-EOD-1-20260918",
            "closing_date": "2026-09-18",
            "grand_total_sales": 750000.0,
            "total_shifts": 1,
            "total_transactions": 12,
            "status": "LOCKED"
        }
    ]

    with patch("desktop.views.eod_view.api_client.close_the_day", side_effect=APIError("Koneksi ke Server Backend melebihi batas waktu (Timeout)", status_code=504)), \
         patch("desktop.views.eod_view.api_client.get_eod_history", return_value=mock_history), \
         patch("desktop.views.eod_view.api_client.get_z_report", return_value=None), \
         patch("desktop.views.eod_view.messagebox.askyesno", return_value=True), \
         patch("desktop.views.eod_view.run_in_background") as mock_run_bg:

        view._do_close_the_day()
        task_fn = mock_run_bg.call_args[0][0]
        result = task_fn()

        assert result is not None
        assert result.get("verified_via_fallback") is True
        assert result.get("z_report")["closing_no"] == "Z-EOD-1-20260918"


def test_eod_task_re_raises_error_if_really_failed(session_main_window):
    """
    Test that if close_the_day fails AND closing record is NOT found in history,
    the original exception is correctly re-raised.
    """
    app = session_main_window
    view = EODView(app, app)
    view.ent_eod_date.delete(0, "end")
    view.ent_eod_date.insert(0, "2026-09-17")

    with patch("desktop.views.eod_view.api_client.close_the_day", side_effect=APIError("Tidak ditemukan sesi shift yang telah ditutup", status_code=400)), \
         patch("desktop.views.eod_view.api_client.get_eod_history", return_value=[]), \
         patch("desktop.views.eod_view.messagebox.askyesno", return_value=True), \
         patch("desktop.views.eod_view.run_in_background") as mock_run_bg:

        view._do_close_the_day()
        task_fn = mock_run_bg.call_args[0][0]

        with pytest.raises(APIError) as exc_info:
            task_fn()

        assert "Tidak ditemukan sesi shift yang telah ditutup" in str(exc_info.value)
