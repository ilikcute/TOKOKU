"""
DESKTOP LOGGING HELPER & FACADE
Menyediakan akses mudah ke sistem logging TOKOKU untuk seluruh modul UI Desktop.
"""

from app.logger import (
    setup_logging,
    get_logger,
    install_global_excepthook,
    install_tkinter_excepthook,
    open_log_folder,
    read_recent_logs,
    get_log_dir,
    get_main_log_file,
    get_error_log_file
)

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
