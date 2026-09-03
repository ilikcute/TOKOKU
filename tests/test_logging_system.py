"""
TEST SUITE SISTEM LOGGING TERPADU TOKOKU POS & ERROR RECOVERY
Menguji:
1. Pembuatan file tokoku.log dan error.log dengan level filter yang tepat.
2. Isolasi log error ke logs/error.log dan integrasi ke logs/tokoku.log.
3. Fungsi pembaca log read_recent_logs().
4. Exception hook global dan Tkinter callback exception capture.
5. Ketersediaan menu dan aksi Log Viewer di Menu About MainWindow.
"""

import sys
import os
import logging
import pytest
from pathlib import Path

from app.logger import (
    setup_logging,
    get_logger,
    get_log_dir,
    get_main_log_file,
    get_error_log_file,
    read_recent_logs,
    install_global_excepthook,
    install_tkinter_excepthook
)


def test_logging_directory_and_files_creation():
    """Memastikan direktori logs dan file handler terkonfigurasi dengan benar"""
    log_dir = get_log_dir()
    assert log_dir.exists(), "Folder logs harus ada"
    assert log_dir.is_dir(), "Folder logs harus berupa direktori"

    main_log = get_main_log_file()
    error_log = get_error_log_file()
    assert main_log.name == "tokoku.log"
    assert error_log.name == "error.log"


def test_log_level_routing():
    """
    Memastikan pesan INFO masuk ke tokoku.log tapi tidak ke error.log.
    Memastikan pesan ERROR masuk ke kedua file (tokoku.log dan error.log).
    """
    logger = setup_logging("tokoku.test_routing", level=logging.INFO)

    test_info_marker = f"TEST_INFO_MSG_{os.urandom(4).hex()}"
    test_error_marker = f"TEST_ERROR_MSG_{os.urandom(4).hex()}"

    logger.info(test_info_marker)
    logger.error(test_error_marker)

    # Flush all handlers
    for handler in logging.getLogger().handlers:
        handler.flush()

    main_content = read_recent_logs("main", max_lines=50)
    error_content = read_recent_logs("error", max_lines=50)

    # INFO message must be in main log, but NOT in error log
    assert test_info_marker in main_content, "Pesan INFO harus tercatat di tokoku.log"
    assert test_info_marker not in error_content, "Pesan INFO tidak boleh masuk ke error.log"

    # ERROR message must be in both logs
    assert test_error_marker in main_content, "Pesan ERROR harus tercatat di tokoku.log"
    assert test_error_marker in error_content, "Pesan ERROR harus tercatat di error.log"


def test_read_recent_logs_functionality():
    """Memastikan read_recent_logs dapat membaca file secara andal"""
    logger = get_logger("tokoku.test_reader")
    marker = f"READER_CHECK_{os.urandom(4).hex()}"
    logger.info(marker)

    for h in logging.getLogger().handlers:
        h.flush()

    output = read_recent_logs("main", max_lines=20)
    assert marker in output
    assert isinstance(output, str)


def test_global_excepthook_capture():
    """Memastikan install_global_excepthook mengaitkan sys.excepthook"""
    test_logger = get_logger("tokoku.test_excepthook")
    install_global_excepthook(test_logger)

    assert sys.excepthook is not None
    assert sys.excepthook != sys.__excepthook__


def test_tkinter_excepthook_capture():
    """Memastikan install_tkinter_excepthook mengaitkan report_callback_exception pada root"""
    class MockTkRoot:
        def report_callback_exception(self, exc_type, exc_value, exc_traceback):
            pass

    mock_root = MockTkRoot()
    orig_method = mock_root.report_callback_exception
    install_tkinter_excepthook(mock_root)

    assert mock_root.report_callback_exception != orig_method


def test_about_menu_contains_log_actions():
    """Memastikan Menu About pada MainWindow menyertakan aksi Log Viewer dan Folder Log"""
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display not available")

    try:
        from desktop.main_window import MainWindow
        app = MainWindow()
        app.withdraw()

        # Periksa entri menu pada self.menu_about
        menu_about = app.menu_about
        assert menu_about is not None

        labels = []
        num_items = menu_about.index("end")
        if num_items is not None:
            for idx in range(num_items + 1):
                try:
                    lbl = menu_about.entrycget(idx, "label")
                    if lbl:
                        labels.append(lbl)
                except Exception:
                    pass

        has_log_viewer = any("Log Aktivitas" in lbl for lbl in labels)
        has_log_folder = any("Folder File Log" in lbl for lbl in labels)

        assert has_log_viewer, f"Menu About harus memiliki aksi Log Aktivitas, ditemukan: {labels}"
        assert has_log_folder, f"Menu About harus memiliki aksi Folder File Log, ditemukan: {labels}"

        app.destroy()
    finally:
        try:
            root.destroy()
        except Exception:
            pass
