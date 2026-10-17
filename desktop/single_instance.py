"""
Single-Instance Application Enforcer for TOKOKU POS
Memastikan hanya ada satu proses TOKOKU POS yang berjalan di sistem komputer.
Jika aplikasi kedua dijalankan:
1. Membawa jendela aplikasi yang sudah ada ke layar depan (foreground/restore).
2. Menampilkan dialog notifikasi bahwa program sudah aktif.
3. Menghentikan proses kedua secara bersih tanpa membebani memori atau CPU.
"""

import sys
import os

_MUTEX_HANDLE = None
_LOCK_SOCKET = None


def _bring_existing_window_to_front(window_title_keyword="TOKOKU"):
    """Mencari jendela aplikasi yang sudah terbuka dan membawanya ke depan."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found_hwnds = []

        def enum_windows_callback(hwnd, extra):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    title = buff.value
                    if window_title_keyword.lower() in title.lower():
                        found_hwnds.append(hwnd)
                        return False  # Stop enumeration
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(WNDENUMPROC(enum_windows_callback), 0)

        if found_hwnds:
            target_hwnd = found_hwnds[0]
            # SW_RESTORE = 9 (memulihkan window jika di-minimize)
            user32.ShowWindow(target_hwnd, 9)
            user32.SetForegroundWindow(target_hwnd)
            return True
    except Exception:
        pass
    return False


def ensure_single_instance(app_name="TOKOKU_POS", window_title_keyword="TOKOKU"):
    """
    Memeriksa apakah aplikasi sudah berjalan di sistem komputer.
    Jika program sudah aktif:
    1. Mencari jendela aplikasi yang sudah ada dan membawanya ke depan (foreground).
    2. Menampilkan notifikasi bahwa aplikasi sudah berjalan.
    3. Menghentikan proses instansi baru dengan exit(0).

    Jika belum berjalan, mutex dikunci untuk seluruh masa hidup proses.
    """
    # Bypass saat automated test / pytest berjalan
    if "pytest" in sys.modules or os.environ.get("TOKOKU_ALLOW_MULTIPLE_INSTANCES"):
        return True

    global _MUTEX_HANDLE, _LOCK_SOCKET

    if sys.platform == "win32":
        import ctypes
        ERROR_ALREADY_EXISTS = 183
        mutex_name = f"Local\\{app_name}_SINGLE_INSTANCE_MUTEX"

        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32

        # Buat named mutex lokal sesi pengguna
        _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, mutex_name)
        last_error = kernel32.GetLastError()

        if last_error == ERROR_ALREADY_EXISTS:
            # 1. Bawa jendela lama ke depan
            _bring_existing_window_to_front(window_title_keyword)

            # 2. Tampilkan dialog peringatan native Windows yang muncul di paling depan (TopMost)
            MB_ICONINFORMATION = 0x00000040
            MB_TOPMOST = 0x00040000
            MB_SETFOREGROUND = 0x00010000
            flags = MB_ICONINFORMATION | MB_TOPMOST | MB_SETFOREGROUND

            msg = (
                "Program TOKOKU POS sudah berjalan di sistem komputer ini!\n\n"
                "Aplikasi tidak dapat dibuka lebih dari satu kali secara bersamaan.\n"
                "Jendela program yang sedang aktif telah dialihkan ke layar depan."
            )
            title = "TOKOKU POS - Program Sudah Berjalan"
            user32.MessageBoxW(0, msg, title, flags)

            # 3. Hentikan instansi kedua secara bersih
            sys.exit(0)
        return True
    else:
        # Fallback non-Windows (Linux / macOS) menggunakan socket port lock
        import socket
        try:
            _LOCK_SOCKET = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            _LOCK_SOCKET.bind(("127.0.0.1", 49876))
            _LOCK_SOCKET.listen(1)
            return True
        except socket.error:
            print("[!] Program TOKOKU POS sudah berjalan di sistem.")
            try:
                import tkinter as tk
                from tkinter import messagebox
                root = tk.Tk()
                root.withdraw()
                messagebox.showinfo(
                    "Program Sudah Berjalan",
                    "Aplikasi TOKOKU POS sudah berjalan di sistem komputer ini.\n"
                    "Tidak dapat menjalankan aplikasi lebih dari satu kali."
                )
                root.destroy()
            except Exception:
                pass
            sys.exit(0)
