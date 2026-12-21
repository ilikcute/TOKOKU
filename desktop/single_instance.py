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
import time
import tempfile
import logging
logger = logging.getLogger(__name__)

_MUTEX_HANDLE = None
_LOCK_SOCKET = None

SW_RESTORE = 9
SW_SHOW = 5


_FALLBACK_RUN_DIR = None


def _get_pid_file_path(app_name: str = "TOKOKU_POS") -> str:
    global _FALLBACK_RUN_DIR
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    pid_dir = os.path.join(base, ".tokoku", "run")
    try:
        os.makedirs(pid_dir, exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
        # Hindari tempfile.TemporaryFile pada Windows NTFS: bila W_OK=True tetapi ACL menolak CREATE_FILE,
        # Python _mkstemp_inner mengulang TMP_MAX (2 miliar kali) sehingga startup menggantung.
        probe = os.path.join(pid_dir, f".probe_{os.getpid()}")
        with open(probe, "w", encoding="utf-8"):
            pass
        os.remove(probe)
        return os.path.join(pid_dir, f"{app_name}.pid")
    except Exception:
        if not _FALLBACK_RUN_DIR:
            _FALLBACK_RUN_DIR = tempfile.mkdtemp(prefix="tokoku_run_")
        return os.path.join(_FALLBACK_RUN_DIR, f"{app_name}.pid")


def _write_pid(app_name: str = "TOKOKU_POS"):
    try:
        with open(_get_pid_file_path(app_name), "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


def _read_pid(app_name: str = "TOKOKU_POS"):
    try:
        p = _get_pid_file_path(app_name)
        if os.path.exists(p):
            with open(p, "r") as f:
                content = f.read().strip()
                if content.isdigit():
                    return int(content)
    except Exception:
        pass
    return None


def _pid_file_age_seconds(app_name: str = "TOKOKU_POS") -> float:
    try:
        p = _get_pid_file_path(app_name)
        if os.path.exists(p):
            return max(0.0, time.time() - os.path.getmtime(p))
    except Exception:
        pass
    return 9999.0


def _remove_pid(app_name: str = "TOKOKU_POS"):
    try:
        p = _get_pid_file_path(app_name)
        if os.path.exists(p):
            os.remove(p)
    except Exception:
        pass


def _terminate_pid(pid: int) -> bool:
    """Menghentikan proses tertentu dengan ID proses (PID)."""
    if not pid or pid == os.getpid():
        return False
    try:
        if sys.platform == "win32":
            import ctypes
            PROCESS_TERMINATE = 0x0001
            SYNCHRONIZE = 0x00100000
            kernel32 = ctypes.windll.kernel32
            h_proc = kernel32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, pid)
            if h_proc:
                kernel32.TerminateProcess(h_proc, 1)
                kernel32.WaitForSingleObject(h_proc, 2000)
                kernel32.CloseHandle(h_proc)
                return True
        else:
            import signal
            os.kill(pid, signal.SIGTERM)
            return True
    except Exception:
        pass
    return False


def _bring_existing_window_to_front(window_title_keyword="TOKOKU", target_pid=None) -> bool:
    """Mencari jendela aplikasi yang sudah terbuka (visible/hidden/minimized) dan membawanya ke depan."""
    if sys.platform != "win32":
        return False
    if target_pid is None:
        target_pid = _read_pid()
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found_hwnds = []

        GWL_STYLE = -16
        WS_CHILD = 0x40000000
        WS_OVERLAPPEDWINDOW = 0x00CF0000

        def enum_windows_callback(hwnd, extra):
            # 1. Filter PID proses pemilik jika target_pid tersedia
            if target_pid:
                win_pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
                if win_pid.value != target_pid:
                    return True

            # 2. Abaikan child windows & elemen internal tanpa top-level style
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            if style & WS_CHILD:
                return True

            # 3. Periksa judul jendela
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buff = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buff, length + 1)
                title = buff.value
                if window_title_keyword.lower() in title.lower():
                    is_visible = bool(user32.IsWindowVisible(hwnd))
                    is_overlapped = bool((style & WS_OVERLAPPEDWINDOW) == WS_OVERLAPPEDWINDOW)
                    # Prioritaskan jendela utama yang visible dan memiliki gaya overlapped window
                    if is_visible and is_overlapped:
                        found_hwnds.insert(0, hwnd)
                        return False  # Langsung berhenti dan gunakan jendela utama
                    elif is_visible:
                        found_hwnds.insert(0, hwnd)
                    else:
                        found_hwnds.append(hwnd)
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(WNDENUMPROC(enum_windows_callback), 0)

        if found_hwnds:
            target_hwnd = found_hwnds[0]
            # Jika jendela sedang withdraw/hidden, tampilkan dulu dengan SW_SHOW
            if not user32.IsWindowVisible(target_hwnd):
                user32.ShowWindow(target_hwnd, SW_SHOW)
            # Jika ter-minimize (iconic), pulihkan ukurannya dengan SW_RESTORE
            if user32.IsIconic(target_hwnd):
                user32.ShowWindow(target_hwnd, SW_RESTORE)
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
    2. Jika proses lama menggantung tanpa jendela (zombie process), memberikan dialog pemulihan.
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

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32 = ctypes.windll.user32

        # Buat named mutex lokal sesi pengguna
        _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, mutex_name)
        last_error = ctypes.get_last_error()

        if last_error == ERROR_ALREADY_EXISTS:
            old_pid = _read_pid(app_name)
            # 1. Coba bawa jendela lama ke depan (cocokkan langsung dengan PID proses yang sah)
            found = _bring_existing_window_to_front(window_title_keyword, target_pid=old_pid)

            # Jika belum ketemu, beri jeda singkat (0.3s) barangkali jendela lama sedang dalam proses render
            if not found:
                time.sleep(0.3)
                found = _bring_existing_window_to_front(window_title_keyword, target_pid=old_pid)

            if found:
                # Tampilkan dialog info bahwa program sudah aktif dan dialihkan ke depan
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
                sys.exit(0)
            elif _pid_file_age_seconds(app_name) < 15.0:
                # Instansi 1 baru saja mulai (< 15 detik, kemungkinan sedang migrasi DB): jangan tawarkan kill paksa
                MB_ICONINFORMATION = 0x00000040
                MB_TOPMOST = 0x00040000
                MB_SETFOREGROUND = 0x00010000
                user32.MessageBoxW(
                    0,
                    "Program TOKOKU POS sedang memulai sistem & inisialisasi database.\nMohon tunggu beberapa detik hingga jendela utama tampil.",
                    "TOKOKU POS - Sedang Memulai",
                    MB_ICONINFORMATION | MB_TOPMOST | MB_SETFOREGROUND,
                )
                sys.exit(0)
            else:
                # 2. Proses memegang mutex tapi TIDAK MEMILIKI JENDELA SAMA SEKALI (Zombie Process)
                old_pid = _read_pid(app_name)
                MB_YESNO = 0x00000004
                MB_ICONQUESTION = 0x00000020
                MB_TOPMOST = 0x00040000
                MB_SETFOREGROUND = 0x00010000
                flags = MB_YESNO | MB_ICONQUESTION | MB_TOPMOST | MB_SETFOREGROUND

                pid_str = f" (PID: {old_pid})" if old_pid else ""
                msg = (
                    f"Program TOKOKU POS terdeteksi masih berjalan di latar belakang{pid_str} "
                    "tanpa jendela aktif (proses lama menggantung / zombie).\n\n"
                    "Apakah Anda ingin menutup paksa proses lama tersebut dan membuka aplikasi baru sekarang?"
                )
                title = "TOKOKU POS - Pemulihan Proses Tergantung"
                resp = user32.MessageBoxW(0, msg, title, flags)
                IDYES = 6

                if resp == IDYES:
                    if old_pid:
                        _terminate_pid(old_pid)
                    if _MUTEX_HANDLE:
                        kernel32.CloseHandle(_MUTEX_HANDLE)
                    time.sleep(0.4)
                    _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, mutex_name)
                    _write_pid(app_name)
                    return True
                else:
                    sys.exit(0)

        # Mutex berhasil didapatkan pertama kali
        _write_pid(app_name)
        return True
    else:
        # Fallback non-Windows (Linux / macOS) menggunakan socket port lock
        import socket
        try:
            _LOCK_SOCKET = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            _LOCK_SOCKET.bind(("127.0.0.1", 49876))
            _LOCK_SOCKET.listen(1)
            _write_pid(app_name)
            return True
        except socket.error:
            logger.warning("[!] Program TOKOKU POS sudah berjalan di sistem.")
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


def release_single_instance(app_name="TOKOKU_POS"):
    """Membersihkan handle mutex dan file PID saat aplikasi ditutup normal."""
    global _MUTEX_HANDLE, _LOCK_SOCKET
    _remove_pid(app_name)
    if sys.platform == "win32" and _MUTEX_HANDLE:
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(_MUTEX_HANDLE)
            _MUTEX_HANDLE = None
        except Exception:
            pass
    elif _LOCK_SOCKET:
        try:
            _LOCK_SOCKET.close()
            _LOCK_SOCKET = None
        except Exception:
            pass
