"""
DESKTOP LOGGING HELPER & FACADE
Menyediakan akses ke sistem logging TOKOKU dan exception hook Tkinter GUI.
"""
import logging
from app.logger import (
    setup_logging,
    get_logger,
    install_global_excepthook,
    open_log_folder,
    read_recent_logs,
    get_log_dir,
    get_main_log_file,
    get_error_log_file
)


def install_tkinter_excepthook(root, logger: logging.Logger = None):
    """
    Memasang penangkap exception callback antarmuka Tkinter.
    Menjamin error event button/keypress masuk ke log file dan ditampilkan aman di GUI.
    """
    if logger is None:
        logger = get_logger("tokoku.gui")

    _is_showing_error = False

    def _tk_report_callback_exception(exc_type, exc_value, exc_traceback):
        nonlocal _is_showing_error
        if issubclass(exc_type, KeyboardInterrupt):
            return
        logger.error(
            f"Tkinter UI Callback Exception: {exc_value}",
            exc_info=(exc_type, exc_value, exc_traceback)
        )
        if _is_showing_error:
            return
        _is_showing_error = True
        try:
            from tkinter import messagebox
            messagebox.showerror(
                "Terjadi Kesalahan Aplikasi",
                f"Terjadi kesalahan saat memproses antarmuka:\n\n{exc_value}\n\n"
                f"Detail error telah disimpan ke log sistem di: logs/error.log",
                parent=root
            )
        except Exception:
            pass
        finally:
            _is_showing_error = False

    if hasattr(root, "report_callback_exception"):
        root.report_callback_exception = _tk_report_callback_exception


__all__ = [
    "setup_logging",
    "get_logger",
    "install_global_excepthook",
    "install_tkinter_excepthook",
    "open_log_folder",
    "read_recent_logs",
    "get_log_dir",
    "get_main_log_file",
    "get_error_log_file"
]
