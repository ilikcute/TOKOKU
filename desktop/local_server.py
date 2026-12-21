import atexit
import os
import re
import sys
import json
import time
import socket
import tempfile
import subprocess
import threading
import urllib.error
import urllib.request
import logging
from urllib.parse import urlparse

logger = logging.getLogger("tokoku.desktop.local_server")

_BG_SERVER = None
_BG_THREAD = None
_ONLINE_PROC = None
_OFFLINE_PROC = None
_OFFLINE_SERVER_URL = None
_BG_SERVER_ATTEMPTED = False
_LAST_SERVER_ERROR = None
_LAST_PORT_CONFLICT = None
_WIN_JOB_HANDLE = None


def _attach_to_kill_on_close_job(proc) -> None:
    """Ikat subprocess ke Windows Job Object agar otomatis mati bila proses GUI crash/ditutup paksa."""
    global _WIN_JOB_HANDLE
    if sys.platform != "win32" or proc is None:
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        if _WIN_JOB_HANDLE is None:
            kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            kernel32.CreateJobObjectW.restype = wintypes.HANDLE
            job = kernel32.CreateJobObjectW(None, None)
            if not job:
                return

            class _IO_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("ReadOperationCount", ctypes.c_uint64),
                    ("WriteOperationCount", ctypes.c_uint64),
                    ("OtherOperationCount", ctypes.c_uint64),
                    ("ReadTransferCount", ctypes.c_uint64),
                    ("WriteTransferCount", ctypes.c_uint64),
                    ("OtherTransferCount", ctypes.c_uint64),
                ]

            class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", _IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            kernel32.SetInformationJobObject.argtypes = [
                wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD
            ]
            kernel32.SetInformationJobObject.restype = wintypes.BOOL
            if not kernel32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                kernel32.CloseHandle(job)
                return
            _WIN_JOB_HANDLE = job

        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.AssignProcessToJobObject(_WIN_JOB_HANDLE, int(proc._handle))
    except Exception as exc:
        logger.debug("Lewati pengikatan Windows Job Object: %s", exc)


def _terminate_proc(proc) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=3.0)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _build_server_only_cmd() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--server-only"]
    entry = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "desktop_app.py"))
    return [sys.executable, entry, "--server-only"]


def get_offline_server_url() -> str:
    """URL server lokal SQLite offline yang aktif."""
    return _OFFLINE_SERVER_URL or "http://127.0.0.1:8000"


def get_last_server_error():
    """Mengembalikan pesan error terakhir saat startup background server (jika ada)."""
    return _LAST_SERVER_ERROR


def get_last_port_conflict():
    """Mengembalikan detail konflik port terakhir (dict) jika port sedang dipakai aplikasi lain."""
    return _LAST_PORT_CONFLICT


def clear_last_port_conflict():
    """Membersihkan status konflik port tersimpan."""
    global _LAST_PORT_CONFLICT
    _LAST_PORT_CONFLICT = None


_SENSITIVE_CLI_RE = re.compile(
    r"(?i)(--?(?:pass(?:word|wd)?|pwd|token|secret|api[-_]?key)\s*[=:]\s*|\b(?:pass(?:word|wd)?|pwd|token|secret|api[-_]?key)\s*=\s*)([^\s\"']+|\"[^\"]*\"|'[^']*')"
)


def _sanitize_cmdline(cmdline: str, max_len: int = 160) -> str:
    """Bersihkan whitespace dan sensor argumen kredensial sebelum ditampilkan ke pengguna."""
    clean = " ".join((cmdline or "").split()).strip()
    if not clean:
        return ""
    clean = _SENSITIVE_CLI_RE.sub(r"\1***", clean)
    if len(clean) > max_len:
        return clean[: max_len - 3].rstrip() + "..."
    return clean


def _parse_netstat_listening_pid(netstat_output: str, port: int):
    """Ambil PID proses yang sedang LISTENING pada TCP `port` dari keluaran `netstat -ano -p tcp`."""
    target = str(int(port))
    fallback_pid = None
    for line in (netstat_output or "").splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        state = parts[3].upper()
        if state != "LISTENING":
            continue
        local_addr = parts[1]
        if ":" not in local_addr or local_addr.rsplit(":", 1)[-1] != target:
            continue
        try:
            pid = int(parts[4])
        except ValueError:
            continue
        if pid <= 0:
            continue
        if local_addr.startswith(("127.0.0.1:", "0.0.0.0:")):
            return pid
        if fallback_pid is None:
            fallback_pid = pid
    return fallback_pid


def _win_get_process_path(pid: int) -> str:
    """Ambil path executable proses Windows via Win32 API (<1ms, tanpa spawn shell)."""
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_uint32(1024)
            if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return buf.value
        finally:
            k32.CloseHandle(handle)
    except Exception:
        pass
    return ""


def get_port_owner_info(port: int) -> dict:
    """Mendeteksi aplikasi (nama proses, PID, lokasi, dan perintah) yang sedang memakai TCP `port`."""
    info = {"port": int(port), "pid": None, "name": "", "path": "", "cmdline": ""}
    no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    if sys.platform == "win32":
        try:
            net_out = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"],
                text=True,
                errors="ignore",
                timeout=2.0,
                creationflags=no_win,
            )
            pid = _parse_netstat_listening_pid(net_out, port)
        except Exception:
            pid = None
        if not pid:
            return info

        info["pid"] = pid
        exe_path = _win_get_process_path(pid)
        if exe_path:
            info["path"] = exe_path
            info["name"] = os.path.basename(exe_path)

        if not info["name"]:
            try:
                tl_out = subprocess.check_output(
                    ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                    text=True,
                    errors="ignore",
                    timeout=2.0,
                    creationflags=no_win,
                ).strip()
                if tl_out.startswith('"'):
                    info["name"] = tl_out.split('","', 1)[0].strip('"')
            except Exception:
                pass

        # Best-effort ambil argumen perintah agar nama proyek (mis. Monjarku / server.php) terlihat jelas
        try:
            ps_out = subprocess.check_output(
                [
                    "powershell", "-NoProfile", "-Command",
                    f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine",
                ],
                text=True,
                errors="ignore",
                timeout=2.0,
                creationflags=no_win,
            )
            info["cmdline"] = _sanitize_cmdline(ps_out)
        except Exception:
            pass
        return info

    # Fallback POSIX (Linux/macOS)
    try:
        out = subprocess.check_output(
            ["lsof", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-Pn", "-F", "pc"],
            text=True,
            errors="ignore",
            timeout=2.0,
        )
        for ln in out.splitlines():
            if ln.startswith("p") and info["pid"] is None and ln[1:].isdigit():
                info["pid"] = int(ln[1:])
            elif ln.startswith("c") and not info["name"]:
                info["name"] = ln[1:].strip()
    except Exception:
        pass
    return info


def format_port_conflict_message(port: int, server_url: str = "", owner: dict | None = None) -> str:
    """Susun pesan ramah pengguna yang menjelaskan port dipakai aplikasi apa beserta solusinya."""
    owner = owner or {}
    pid = owner.get("pid")
    name = (owner.get("name") or "").strip()
    path = (owner.get("path") or "").strip()
    cmdline = (owner.get("cmdline") or "").strip()

    if name and pid:
        app_label = f"{name} (PID {pid})"
    elif name:
        app_label = name
    elif pid:
        app_label = f"Proses PID {pid}"
    else:
        app_label = "Aplikasi lain yang sedang berjalan di komputer ini"

    lines = [
        f"Port {int(port)} dipakai aplikasi lain!",
        "",
        f"• Aplikasi : {app_label}",
    ]
    if path:
        lines.append(f"• Lokasi   : {path}")
    if cmdline and cmdline != path:
        lines.append(f"• Detail   : {cmdline}")

    target_hint = f" di {server_url}" if server_url else ""
    stop_hint = f"aplikasi '{name}'" if name else f"aplikasi yang memakai port {int(port)}"
    lines.extend([
        "",
        f"Server backend TOKOKU tidak dapat dijalankan{target_hint}, sehingga proses login akan gagal (HTTP 404).",
        "",
        "Solusi:",
        f"1. Tutup {stop_hint} atau jalankan aplikasi itu di port lain, lalu buka ulang TOKOKU.",
        "2. Atau ubah port server TOKOKU pada file .env dan Pengaturan Stasiun.",
    ])
    return "\n".join(lines)


def record_port_conflict(port: int, server_url: str = "") -> dict:
    """Deteksi pemilik port bentrok, simpan ke state modul, dan kembalikan ringkasan lengkap."""
    global _LAST_PORT_CONFLICT
    owner = get_port_owner_info(port)
    msg = format_port_conflict_message(port, server_url=server_url, owner=owner)
    conflict = {
        "port": int(port),
        "server_url": server_url,
        "owner": owner,
        "message": msg,
    }
    _LAST_PORT_CONFLICT = conflict
    return conflict


def has_background_server_attempted() -> bool:
    """Menunjukkan apakah start_background_server pernah dijalankan di sesi ini."""
    return _BG_SERVER_ATTEMPTED


def _sync_runtime_db_settings(database_url=None, allow_fallback=None):
    """Sinkronkan env & app.config.settings in-memory sebelum app.database sempat terimpor."""
    if database_url is not None:
        os.environ["DATABASE_URL"] = database_url
    if allow_fallback is not None:
        os.environ["ALLOW_SQLITE_FALLBACK"] = "true" if allow_fallback else "false"
    if "app.config" in sys.modules and "app.database" not in sys.modules:
        cfg_mod = sys.modules["app.config"]
        if hasattr(cfg_mod, "settings") and os.getenv("DATABASE_URL"):
            cfg_mod.settings.DATABASE_URL = os.environ["DATABASE_URL"]


def is_port_in_use(port, host="127.0.0.1"):
    """Memeriksa apakah port TCP tertentu sudah digunakan/listening oleh proses lain di sistem."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((host, int(port))) == 0
    except Exception:
        return False


def get_server_health(url):
    """Mengambil payload JSON /api/health server backend (atau None jika tidak merespons)."""
    try:
        req = urllib.request.Request(f"{url.rstrip('/')}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
    except Exception:
        return None


def probe_local_port_status(url, timeout: float = 1.2) -> str:
    """
    Membedakan kondisi endpoint /api/health pada port lokal:
    - 'tokoku_ok'    : server backend TOKOKU aktif (HTTP 200 JSON valid)
    - 'foreign_http' : ada server HTTP aplikasi lain (mis. HTTP 404/403/HTML bukan TOKOKU)
    - 'unreachable'  : belum ada respons HTTP (socket tertutup / sedang boot / timeout)
    """
    try:
        req = urllib.request.Request(f"{url.rstrip('/')}/api/health", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return "foreign_http"
            raw = resp.read().decode("utf-8", errors="ignore") or ""
            try:
                data = json.loads(raw)
            except Exception:
                return "foreign_http"
            if isinstance(data, dict) and any(k in data for k in ("status", "database_engine", "service", "app")):
                return "tokoku_ok"
            return "foreign_http"
    except urllib.error.HTTPError:
        return "foreign_http"
    except Exception:
        return "unreachable"


def is_server_online(url):
    """Memeriksa apakah server backend merespons endpoint /api/health."""
    return get_server_health(url) is not None


def _is_sqlite_health(health: dict | None) -> bool:
    return bool(health and "sqlite" in str(health.get("database_engine", "")).lower())


def start_background_server(port=None):
    """Menjalankan server FastAPI backend otomatis di background jika belum aktif."""
    global _BG_SERVER, _BG_SERVER_ATTEMPTED, _LAST_SERVER_ERROR
    _BG_SERVER_ATTEMPTED = True
    _LAST_SERVER_ERROR = None
    try:
        from app.config import settings
        bind_port = int(port) if port is not None else int(settings.PORT)
        # Guard ganda sebelum mengikat socket
        if is_port_in_use(bind_port):
            logger.info(f"Port {bind_port} sudah aktif di sistem. Melewati eksekusi background server.")
            return

        logger.info(f"Memulai Background Server FastAPI (Uvicorn) pada port {bind_port}...")
        import uvicorn
        try:
            from main import app as fastapi_app
            config = uvicorn.Config(
                fastapi_app,
                host=settings.HOST,
                port=bind_port,
                log_level="warning",
                log_config=None
            )
        except ImportError:
            config = uvicorn.Config(
                "main:app",
                host=settings.HOST,
                port=bind_port,
                log_level="warning",
                log_config=None
            )
        _BG_SERVER = uvicorn.Server(config)
        _BG_SERVER.run()
    except (SystemExit, KeyboardInterrupt):
        logger.info("Background server thread selesai/dimatikan.")
    except OSError as e:
        _LAST_SERVER_ERROR = str(e)
        if getattr(e, "errno", None) == 10048 or "10048" in str(e):
            logger.warning(f"Port server sudah digunakan oleh proses lain di komputer ini ({e}).")
        else:
            logger.error(f"Background server socket error: {e}", exc_info=True)
    except Exception as e:
        _LAST_SERVER_ERROR = str(e)
        if "FATAL DATABASE CONNECTION" in _LAST_SERVER_ERROR:
            # Hindari duplikasi stacktrace ratusan baris di error.log untuk kegagalan koneksi MySQL fail-fast
            logger.error(f"Background server error: {e}")
        else:
            logger.error(f"Background server error: {e}", exc_info=True)


def stop_background_server():
    """Menghentikan background server Uvicorn & subprocess online/offline secara bersih saat aplikasi ditutup."""
    global _BG_SERVER, _BG_THREAD, _ONLINE_PROC, _OFFLINE_PROC
    if _BG_SERVER is not None:
        try:
            _BG_SERVER.should_exit = True
            logger.info("Sinyal penghentian uvicorn server berhasil dikirim.")
        except Exception as e:
            logger.warning(f"Gagal menghentikan background server: {e}")
    if _BG_THREAD is not None and _BG_THREAD.is_alive():
        try:
            _BG_THREAD.join(timeout=3.0)
        except Exception:
            pass
    if _ONLINE_PROC is not None:
        _terminate_proc(_ONLINE_PROC)
        _ONLINE_PROC = None
    if _OFFLINE_PROC is not None:
        _terminate_proc(_OFFLINE_PROC)
        _OFFLINE_PROC = None


atexit.register(stop_background_server)


def _start_and_wait_server(target_url: str, port: int, thread_name: str, wait_seconds: float = 8.0) -> bool:
    """Menjalankan background server bila belum hidup dan menunggu hingga siap atau thread berhenti."""
    global _BG_THREAD
    if is_server_online(target_url):
        return True

    steps = max(1, int(wait_seconds / 0.2))
    if not is_port_in_use(port) and (_BG_THREAD is None or not _BG_THREAD.is_alive()):
        _BG_THREAD = threading.Thread(
            target=start_background_server,
            kwargs={"port": int(port)},
            daemon=True,
            name=thread_name,
        )
        _BG_THREAD.start()

    for _ in range(steps):
        time.sleep(0.2)
        if is_server_online(target_url):
            return True
        if _BG_THREAD is not None and not _BG_THREAD.is_alive() and not is_port_in_use(port):
            break

    return is_server_online(target_url)


def _read_env_db_overrides() -> dict:
    """Membaca override DATABASE_URL & ALLOW_SQLITE_FALLBACK terbaru dari .env."""
    from desktop.config import PROJECT_ROOT
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if not os.path.exists(env_path):
        return {}
    try:
        from dotenv import dotenv_values
        vals = dotenv_values(env_path)
        out = {}
        if vals.get("DATABASE_URL"):
            out["DATABASE_URL"] = str(vals["DATABASE_URL"])
        if vals.get("ALLOW_SQLITE_FALLBACK") is not None:
            fb = str(vals["ALLOW_SQLITE_FALLBACK"]).strip().lower() in ("true", "1", "yes")
            out["ALLOW_SQLITE_FALLBACK"] = "true" if fb else "false"
        return out
    except Exception:
        return {}


def _refresh_env_db_settings():
    """Sinkronkan ulang DATABASE_URL & ALLOW_SQLITE_FALLBACK dari .env jika DB belum terinisialisasi."""
    if "app.database" in sys.modules:
        return
    vals = _read_env_db_overrides()
    if vals:
        _sync_runtime_db_settings(
            database_url=vals.get("DATABASE_URL"),
            allow_fallback=(vals["ALLOW_SQLITE_FALLBACK"] == "true") if "ALLOW_SQLITE_FALLBACK" in vals else None,
        )


def ensure_local_online_server(server_url: str = "http://127.0.0.1:8000", wait_seconds: float = 10.0) -> bool:
    """
    Menjalankan server FastAPI lokal mode online di SUBPROCESS terisolasi (`--server-only`)
    agar GUI Tkinter bebas dari perebutan Python GIL (SQLAlchemy / mirror sync / Uvicorn).
    """
    global _ONLINE_PROC, _BG_SERVER_ATTEMPTED, _LAST_SERVER_ERROR
    target_url = server_url.rstrip("/")
    if is_server_online(target_url):
        return True

    _BG_SERVER_ATTEMPTED = True
    _LAST_SERVER_ERROR = None
    try:
        port = urlparse(target_url).port or 8000
    except Exception:
        port = 8000

    _refresh_env_db_settings()
    steps = max(1, int(wait_seconds / 0.2))
    err_file = None

    if not is_port_in_use(port) and (_ONLINE_PROC is None or _ONLINE_PROC.poll() is not None):
        env = os.environ.copy()
        env.update(_read_env_db_overrides())
        env["PORT"] = str(int(port))
        try:
            fd, err_file = tempfile.mkstemp(prefix="tokoku_srv_err_", suffix=".txt")
            os.close(fd)
            env["TOKOKU_STARTUP_ERR_FILE"] = err_file
        except Exception:
            err_file = None

        cmd = _build_server_only_cmd()
        logger.info(f"Memulai Backend Server FastAPI terisolasi (subprocess) pada port {port}...")
        try:
            _ONLINE_PROC = subprocess.Popen(
                cmd,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            _attach_to_kill_on_close_job(_ONLINE_PROC)
        except Exception as exc:
            _LAST_SERVER_ERROR = str(exc)
            logger.warning(f"Gagal meluncurkan subprocess server, fallback ke thread internal: {exc}")
            if err_file and os.path.exists(err_file):
                try:
                    os.remove(err_file)
                except Exception:
                    pass
            ok = _start_and_wait_server(target_url, port, "OnlineLocalUvicornServer", wait_seconds=wait_seconds)
            if ok:
                logger.info(f"Local online server siap di {server_url}")
            return ok

    try:
        for _ in range(steps):
            time.sleep(0.2)
            if is_server_online(target_url):
                logger.info(f"Local online server (terisolasi) siap di {server_url}")
                return True
            if _ONLINE_PROC is not None and _ONLINE_PROC.poll() is not None and not is_port_in_use(port):
                if err_file and os.path.exists(err_file):
                    try:
                        with open(err_file, "r", encoding="utf-8", errors="ignore") as ef:
                            txt = ef.read().strip()
                            if txt:
                                _LAST_SERVER_ERROR = txt
                    except Exception:
                        pass
                break
        ok = is_server_online(target_url)
        if ok:
            logger.info(f"Local online server (terisolasi) siap di {server_url}")
        return ok
    finally:
        if err_file and os.path.exists(err_file):
            try:
                os.remove(err_file)
            except Exception:
                pass


def ensure_local_offline_server(port=8000) -> bool:
    """
    Memastikan server lokal FastAPI benar-benar berjalan dalam mode SQLite offline (tokoku.db).
    Jika port utama masih menjalankan engine MySQL (atau app.database sudah terimpor di proses ini),
    luncurkan subprocess SQLite terisolasi di port cadangan (port+1).
    """
    global _OFFLINE_PROC, _OFFLINE_SERVER_URL
    local_url = f"http://127.0.0.1:{port}"
    health = get_server_health(local_url)
    if _is_sqlite_health(health):
        _OFFLINE_SERVER_URL = local_url
        return True

    from desktop.config import SQLITE_DB_PATH
    sqlite_url = f"sqlite:///{SQLITE_DB_PATH}"

    # Jika port utama kosong dan app.database belum terimpor di proses ini, pakai thread internal
    if health is None and not is_port_in_use(port) and "app.database" not in sys.modules:
        _sync_runtime_db_settings(database_url=sqlite_url, allow_fallback=True)
        ok = _start_and_wait_server(local_url, int(port), "OfflineLocalUvicornServer", wait_seconds=5.0)
        if ok and _is_sqlite_health(get_server_health(local_url)):
            _OFFLINE_SERVER_URL = local_url
            logger.info(f"Local offline server siap di {local_url}")
            return True

    # Port utama sedang dipakai server MySQL atau app.database sudah terikat -> pakai subprocess terisolasi
    offline_port = int(port) + 1
    offline_url = f"http://127.0.0.1:{offline_port}"
    if _is_sqlite_health(get_server_health(offline_url)):
        _OFFLINE_SERVER_URL = offline_url
        return True

    env = os.environ.copy()
    env["DATABASE_URL"] = sqlite_url
    env["ALLOW_SQLITE_FALLBACK"] = "true"
    env["HOST"] = "127.0.0.1"
    env["PORT"] = str(offline_port)

    cmd = _build_server_only_cmd()

    try:
        _OFFLINE_PROC = subprocess.Popen(
            cmd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _attach_to_kill_on_close_job(_OFFLINE_PROC)
    except Exception as exc:
        logger.error(f"Gagal memulai subprocess offline SQLite: {exc}")
        return False

    for _ in range(40):
        time.sleep(0.2)
        if _is_sqlite_health(get_server_health(offline_url)):
            _OFFLINE_SERVER_URL = offline_url
            logger.info(f"Local offline SQLite server (terisolasi) siap di {offline_url}")
            return True
        if _OFFLINE_PROC.poll() is not None:
            break
    return False

