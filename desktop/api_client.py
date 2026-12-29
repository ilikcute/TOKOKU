import json
import sys
import threading
import time
import uuid
import urllib.request
import urllib.error
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor

_BG_EXECUTOR = ThreadPoolExecutor(max_workers=8, thread_name_prefix="tokoku-bg")
_MAINT_EXECUTOR = ThreadPoolExecutor(max_workers=3, thread_name_prefix="tokoku-maint")
_CHANNEL_LOCK = threading.Lock()
_CHANNEL_SEQ = {}
_BUSY_LOCK = threading.Lock()
_ACTIVE_UI_TASKS = 0
_ACTIVE_UI_ENTRIES = []
_BG_SUBMIT_SEQ = 0
_UI_BUSY_HANDLER = None
_NON_BLOCKING_LOCAL = threading.local()


@contextmanager
def non_blocking_busy():
    """Tandai pemanggilan run_in_background di dalam blok ini agar tidak memicu overlay pemblokir layar."""
    depth = getattr(_NON_BLOCKING_LOCAL, "depth", 0)
    _NON_BLOCKING_LOCAL.depth = depth + 1
    try:
        yield
    finally:
        _NON_BLOCKING_LOCAL.depth = max(0, getattr(_NON_BLOCKING_LOCAL, "depth", 1) - 1)


def get_bg_submit_seq() -> int:
    """Counter monotonik jumlah submit task UI — dipakai mendeteksi fetch di __init__ untuk mencegah double-fetch."""
    with _BUSY_LOCK:
        return _BG_SUBMIT_SEQ


def set_ui_busy_handler(handler):
    """Daftarkan callback(is_busy: bool) di UI thread untuk indikator loading global saat task UI berjalan."""
    global _UI_BUSY_HANDLER
    with _BUSY_LOCK:
        _UI_BUSY_HANDLER = handler


def get_active_ui_task_count() -> int:
    """Mengembalikan jumlah task background interaktif ('ui') yang sedang berjalan."""
    with _BUSY_LOCK:
        return _ACTIVE_UI_TASKS


def get_active_ui_busy_title() -> str:
    """Judul proses terbaru yang sedang memicu overlay loading global."""
    with _BUSY_LOCK:
        return _ACTIVE_UI_ENTRIES[-1][1] if _ACTIVE_UI_ENTRIES else "Memuat data..."


def get_active_ui_busy_root():
    """Widget root/jendela terbaru yang sedang memicu overlay loading global."""
    with _BUSY_LOCK:
        return _ACTIVE_UI_ENTRIES[-1][2] if _ACTIVE_UI_ENTRIES else None


def _infer_busy_title(task_fn, caller_frame) -> str:
    parts = [getattr(task_fn, "__name__", "") or ""]
    if caller_frame is not None:
        parts.append(getattr(caller_frame.f_code, "co_name", "") or "")
        parts.append(getattr(caller_frame.f_code, "co_filename", "") or "")
    hay = " ".join(parts).lower()
    if any(k in hay for k in ("export", "efaktur", "save_as_text")):
        return "Mengekspor data..."
    if any(k in hay for k in ("reprint", "print", "pdf_preview")):
        return "Menyiapkan cetakan..."
    if any(k in hay for k in ("sync", "mirror", "delta", "reconnect", "upload_offline")):
        return "Menyinkronkan data..."
    if "import" in hay:
        return "Mengimpor data..."
    if "recalc" in hay:
        return "Menghitung ulang data..."
    if "reset" in hay:
        return "Mereset database..."
    if any(k in hay for k in ("delete", "remove", "clear")):
        return "Menghapus data..."
    if any(k in hay for k in (
        "save", "submit", "post", "update", "create", "approve", "reject", "cancel",
        "close_the", "close_shift", "reopen", "reconcile", "dispose", "activate",
        "unlock", "verify", "login", "copy", "generate", "toggle", "finalize",
        "adjust", "preview_month",
    )):
        return "Menyimpan data..."
    if "report_" in hay or "report" in parts[1].lower():
        return "Memuat laporan..."
    return "Memuat data..."


def _adjust_ui_busy(delta: int, task_id=None, title: str = "", root_widget=None):
    global _ACTIVE_UI_TASKS
    notify_state = None
    handler = None
    with _BUSY_LOCK:
        prev = _ACTIVE_UI_TASKS
        _ACTIVE_UI_TASKS = max(0, prev + delta)
        if delta > 0 and task_id is not None:
            _ACTIVE_UI_ENTRIES.append((task_id, title or "Memuat data...", root_widget))
        elif delta < 0 and task_id is not None:
            for idx in range(len(_ACTIVE_UI_ENTRIES) - 1, -1, -1):
                if _ACTIVE_UI_ENTRIES[idx][0] == task_id:
                    _ACTIVE_UI_ENTRIES.pop(idx)
                    break
        if _ACTIVE_UI_TASKS == 0:
            _ACTIVE_UI_ENTRIES.clear()
        handler = _UI_BUSY_HANDLER
        if prev == 0 and _ACTIVE_UI_TASKS > 0:
            notify_state = True
        elif prev > 0 and _ACTIVE_UI_TASKS == 0:
            notify_state = False
    if notify_state is not None and handler is not None:
        _UI_QUEUE.put((handler, (notify_state,)))
from desktop.cache import TTLCache, MISS
from desktop.config import client_config
from desktop.logger import get_logger

logger = get_logger("tokoku.api")

try:
    import requests
    from requests.adapters import HTTPAdapter
    try:
        from urllib3.util.retry import Retry
    except ImportError:
        Retry = None
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

class APIError(Exception):
    def __init__(self, message, status_code=500, error_code=None, raw_response=None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.raw_response = raw_response

class UnauthenticatedError(APIError):
    pass

class ForbiddenError(APIError):
    pass

class ConflictError(APIError):
    pass

def extract_error_message(resp, res_json):
    """Ekstraktor pesan kesalahan dengan resolusi 4-tingkat backward-compatible"""
    if isinstance(res_json, dict):
        # Tier 1: Standardized Phase 3 Error Envelope {"error": {"code": "...", "message": "...", "details": ...}}
        err_obj = res_json.get("error")
        if isinstance(err_obj, dict):
            msg = err_obj.get("message")
            details = err_obj.get("details")
            if msg and details:
                if isinstance(details, list):
                    clean_details = [str(d) for d in details if d]
                    if clean_details:
                        return f"{msg}\n• " + "\n• ".join(clean_details)
                elif isinstance(details, dict):
                    clean_details = [f"{k}: {v}" for k, v in details.items() if v]
                    if clean_details:
                        return f"{msg}\n• " + "\n• ".join(clean_details)
            if msg:
                return str(msg)

        # Tier 2: Legacy FastAPI {"detail": ...}
        detail = res_json.get("detail")
        if detail is not None:
            if isinstance(detail, list):
                return "\n• ".join([f"{d.get('loc', [''])[0]}: {d.get('msg', '')}" if isinstance(d, dict) else str(d) for d in detail])
            return str(detail)

    # Tier 3: Non-JSON / Plaintext fallback
    if hasattr(resp, "text") and resp.text and len(resp.text) < 250 and not resp.text.startswith("<!DOCTYPE") and not resp.text.startswith("<html"):
        return resp.text.strip()

    # Tier 4: HTTP Status Fallback
    status_code = getattr(resp, "status_code", getattr(resp, "code", 500))
    reason = getattr(resp, "reason", "Permintaan Gagal")
    return f"HTTP Error {status_code}: {reason}"

import queue

_UI_QUEUE = queue.Queue()
_ACTIVE_PUMP_ROOTS = set()

def start_ui_pump(root, interval_ms=30):
    """Memulai polling queue UI di main thread Tkinter (1 pump tunggal per interpreter Tk)."""
    if not root:
        return
    # Normalisasi ke root Tk utama agar modal dialog tidak menggandakan timer polling 30ms
    try:
        if hasattr(root, "_root"):
            root = root._root()
    except Exception:
        pass
    root_id = id(root)
    if root_id in _ACTIVE_PUMP_ROOTS:
        return
    _ACTIVE_PUMP_ROOTS.add(root_id)

    def _pump():
        # Cek apakah root window masih eksis sebelum memproses queue
        try:
            if not (root and hasattr(root, "winfo_exists") and root.winfo_exists()):
                _ACTIVE_PUMP_ROOTS.discard(root_id)
                return
        except Exception:
            _ACTIVE_PUMP_ROOTS.discard(root_id)
            return

        # Batasi eksekusi per tick (~14ms / 8 task) agar beberapa response bersamaan tidak membuat UI freeze
        t_tick = time.perf_counter()
        processed = 0
        has_more = False
        while processed < 8 and (time.perf_counter() - t_tick) < 0.014:
            try:
                task = _UI_QUEUE.get_nowait()
            except queue.Empty:
                break
            processed += 1
            release_busy = False
            busy_task_id = None
            try:
                if len(task) == 6:
                    cb, args, ch, seq, release_busy, busy_task_id = task
                    if ch:
                        with _CHANNEL_LOCK:
                            if _CHANNEL_SEQ.get(ch) != seq:
                                continue
                elif len(task) == 5:
                    cb, args, ch, seq, release_busy = task
                    if ch:
                        with _CHANNEL_LOCK:
                            if _CHANNEL_SEQ.get(ch) != seq:
                                continue
                elif len(task) == 4:
                    cb, args, ch, seq = task
                    if ch:
                        with _CHANNEL_LOCK:
                            if _CHANNEL_SEQ.get(ch) != seq:
                                continue
                else:
                    cb, args = task
                if cb:
                    try:
                        cb(*args)
                    except TypeError as te:
                        te_str = str(te)
                        # Kompatibilitas arity hanya jika TypeError berasal dari call-site cb(*args)
                        is_arity_err = te.__traceback__ is not None and te.__traceback__.tb_next is None
                        if is_arity_err and "positional argument" in te_str:
                            if len(args) == 1:
                                cb(args[0], None)
                            elif len(args) == 2:
                                cb(args[0])
                            else:
                                raise
                        else:
                            raise
            except Exception as err:
                err_msg = str(err).lower()
                # Jika window/aplikasi sudah ditutup sebelum background callback tiba, abaikan secara tenang
                if (
                    "application has been destroyed" in err_msg
                    or "can't invoke \"winfo\" command" in err_msg
                    or "invalid command name" in err_msg
                ):
                    logger.debug(f"[UI Callback Discarded - Window Destroyed]: {err}")
                else:
                    logger.error(f"[UI Callback Error]: {err}", exc_info=True)
            finally:
                if release_busy:
                    _adjust_ui_busy(-1, task_id=busy_task_id)
        else:
            has_more = not _UI_QUEUE.empty()

        # Check if root is still alive before re-scheduling
        next_delay = 1 if has_more else interval_ms
        try:
            if root.winfo_exists():
                root.after(next_delay, _pump)
            else:
                _ACTIVE_PUMP_ROOTS.discard(root_id)
        except Exception:
            _ACTIVE_PUMP_ROOTS.discard(root_id)

    # Inisialisasi siklus pump pertama di thread utama Tkinter
    try:
        if root.winfo_exists():
            root.after(interval_ms, _pump)
        else:
            _ACTIVE_PUMP_ROOTS.discard(root_id)
    except Exception:
        _ACTIVE_PUMP_ROOTS.discard(root_id)

def post_to_ui(callback, *args):
    """
    Kirimkan callback fungsi untuk dieksekusi secara aman di thread utama UI (Tkinter).
    Dapat dipanggil dari worker thread manapun tanpa resiko crash / hang di Windows.
    """
    if callback:
        _UI_QUEUE.put((callback, args))

def run_in_background(
    task_fn,
    on_done=None,
    on_error=None,
    root=None,
    on_complete=None,
    channel=None,
    pool="ui",
    blocking=None,
    busy_title="",
):
    """
    Menjalankan proses I/O network di background thread.
    Callback dikirimkan ke UI thread melalui thread-safe Queue tanpa memanggil Tkinter dari worker thread.
    Mendukung signature callback on_done(res) maupun on_done(res, exc).

    Parameter opsional:
    - channel: nama kanal request (mis. "nav:eod"); jika request baru masuk di kanal sama,
      request lama otomatis dianggap usang sehingga tidak menimpa UI (anti race-condition).
    - pool: "ui" (default, _BG_EXECUTOR) atau "maintenance" (_MAINT_EXECUTOR terpisah untuk sync/ekspor berat).
    - blocking: None (ikuti non_blocking_busy()), True (paksa overlay), False (tanpa overlay).
    - busy_title: judul khusus untuk kartu LoadingOverlay (otomatis disimpulkan bila kosong).
    """
    if on_done is None and on_complete is not None:
        on_done = on_complete

    if root:
        try:
            start_ui_pump(root)
        except Exception:
            pass

    req_seq = None
    if channel:
        with _CHANNEL_LOCK:
            req_seq = _CHANNEL_SEQ.get(channel, 0) + 1
            _CHANNEL_SEQ[channel] = req_seq

    if pool != "maintenance":
        global _BG_SUBMIT_SEQ
        with _BUSY_LOCK:
            _BG_SUBMIT_SEQ += 1

    is_non_blocking = getattr(_NON_BLOCKING_LOCAL, "depth", 0) > 0
    track_busy = (pool != "maintenance") and (blocking is not False) and (blocking is True or not is_non_blocking)
    busy_task_id = None
    if track_busy:
        busy_task_id = uuid.uuid4().hex
        try:
            caller_frame = sys._getframe(1)
        except Exception:
            caller_frame = None
        resolved_title = busy_title or _infer_busy_title(task_fn, caller_frame)
        _adjust_ui_busy(1, task_id=busy_task_id, title=resolved_title, root_widget=root)

    def _is_stale():
        if not channel:
            return False
        with _CHANNEL_LOCK:
            return _CHANNEL_SEQ.get(channel) != req_seq

    def _worker():
        handed_off = False

        def _enqueue(cb, args):
            nonlocal handed_off
            release_flag = track_busy and not handed_off
            if release_flag:
                handed_off = True
            if channel or release_flag:
                _UI_QUEUE.put((cb, args, channel, req_seq, release_flag, busy_task_id))
            else:
                _UI_QUEUE.put((cb, args))

        try:
            if _is_stale():
                return
            task_name = getattr(task_fn, "__name__", str(task_fn))

            def _dispatch_error(err):
                if _is_stale():
                    return
                if on_error:
                    _enqueue(on_error, (err,))
                elif on_done:
                    try:
                        import inspect
                        sig = inspect.signature(on_done)
                        has_var = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values())
                        pos_params = [p for p in sig.parameters.values() if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
                        if has_var or len(pos_params) >= 2:
                            _enqueue(on_done, (None, err))
                        else:
                            _enqueue(on_done, (None,))
                    except Exception:
                        _enqueue(on_done, (None,))
                else:
                    logger.warning(f"[Background Task Error]: {err}")

            try:
                res = task_fn()
                if _is_stale():
                    return
                if on_done:
                    _enqueue(on_done, (res,))
            except UnauthenticatedError as e:
                logger.warning(f"[Background Task Auth Warning] task={task_name}: {e}")
                _dispatch_error(e)
            except APIError as e:
                # Expected API response (404 Not Found, 400, timeout, connection issue)
                # Ditangani resmi oleh on_error callback di UI, tidak perlu dump traceback internal
                status_code = getattr(e, "status_code", None)
                err_lower = str(e).lower()
                if status_code == 404 or "not found" in err_lower or "tidak ditemukan" in err_lower:
                    logger.info(f"[Background Task Info] task={task_name}: {e}")
                elif status_code in (400, 403, 409, 422):
                    logger.warning(f"[Background Task Warning] task={task_name}: {e}")
                elif status_code in (502, 503, 504) or "timeout" in err_lower or "koneksi" in err_lower:
                    logger.warning(f"[Background Task Network Notice] task={task_name}: {e}")
                else:
                    logger.error(f"[Background Task Error] task={task_name}: {e}")
                _dispatch_error(e)
            except Exception as e:
                logger.error(f"[Background Task Error] task={task_name}: {e}", exc_info=True)
                _dispatch_error(e)
        finally:
            if track_busy and not handed_off:
                _adjust_ui_busy(-1, task_id=busy_task_id)

    executor = _MAINT_EXECUTOR if pool == "maintenance" else _BG_EXECUTOR
    try:
        executor.submit(_worker)
    except Exception:
        if track_busy:
            _adjust_ui_busy(-1, task_id=busy_task_id)
        raise

class APIClient:
    # Timeout per metode HTTP (detik). Pemanggil bisa menimpa lewat argumen ``timeout``.
    DEFAULT_TIMEOUTS = {"GET": 25, "POST": 25, "PUT": 25, "DELETE": 25}

    def __init__(self, base_url=None):
        self.base_url = (base_url or client_config.get("server_url", "http://localhost:8000")).rstrip("/")
        self.configured_server_url = self.base_url
        self.is_offline_mode = False
        self.token = None
        self.user = None
        self.is_maintenance_busy = False
        self.session = requests.Session() if HAS_REQUESTS else None
        self._on_session_expired = None
        self._cache = TTLCache(ttl_seconds=60)
        self._state_lock = threading.Lock()
        self._thread_local = threading.local()
        self._owner_tid = threading.get_ident()
        if self.session is not None:
            self._configure_session(self.session)
            self._thread_local.session = self.session

    def switch_to_offline_mode(self, local_url="http://127.0.0.1:8000"):
        """Beralih ke mode offline lokal menggunakan SQLite mirror."""
        with self._state_lock:
            self.is_offline_mode = True
            self.base_url = local_url.rstrip("/")
        if hasattr(self, "_cache"):
            self._cache.clear()
        logger.info(f"[API] Beralih ke Mode Offline Lokal: {self.base_url}")

    def switch_to_online_mode(self):
        """Beralih kembali ke mode online server pusat."""
        with self._state_lock:
            self.is_offline_mode = False
            self.base_url = (self.configured_server_url or client_config.get("server_url", "http://localhost:8000")).rstrip("/")
        if hasattr(self, "_cache"):
            self._cache.clear()
        logger.info(f"[API] Beralih kembali ke Mode Online Server: {self.base_url}")

    def _configure_session(self, target_session=None):
        """Terapkan connection pooling + retry agar reuse koneksi & tahan gangguan singkat.

        Retry hanya untuk metode idempoten (GET/PUT/DELETE) sesuai default urllib3,
        sehingga POST (mis. checkout) tidak pernah diulang otomatis.
        """
        sess = target_session if target_session is not None else self.session
        if sess is None:
            return
        try:
            retry = None
            if Retry is not None:
                # read=False: cegah retry otomatis saat read timeout; hanya retry GET/HEAD/OPTIONS pada 502/503/504
                retry = Retry(
                    total=2,
                    connect=2,
                    read=False,
                    status=2,
                    backoff_factor=0.3,
                    status_forcelist=(502, 503, 504),
                    allowed_methods=frozenset(["GET", "HEAD", "OPTIONS"]),
                    raise_on_status=False,
                )
            adapter = HTTPAdapter(pool_connections=15, pool_maxsize=30, max_retries=retry)
            sess.mount("http://", adapter)
            sess.mount("https://", adapter)
        except Exception:
            logger.warning("[APIClient] Gagal memasang HTTPAdapter (connection pooling).", exc_info=True)

    def _get_session(self):
        """Mengembalikan session HTTP thread-local yang aman untuk thread UI & background."""
        if not HAS_REQUESTS:
            return None
        if self.session is not None and not isinstance(self.session, requests.Session):
            # Test mock (_FakeSession) di-inject langsung ke client.session
            return self.session
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            if threading.get_ident() == getattr(self, "_owner_tid", None) and self.session is not None:
                sess = self.session
            else:
                sess = requests.Session()
                self._configure_session(sess)
            self._thread_local.session = sess
        return sess

    def _cached_get(self, cache_key, fetch_fn):
        """Ambil dari cache TTL; bila miss, panggil ``fetch_fn()`` lalu simpan hasilnya."""
        cached = self._cache.get(cache_key, MISS)
        if cached is not MISS:
            logger.debug(f"[API Cache Hit] {cache_key}")
            return cached
        value = fetch_fn()
        if value is not None:
            self._cache.set(cache_key, value)
        return value

    def invalidate_cache(self, key=None):
        """Hapus satu entri cache (atau seluruh cache bila ``key`` None)."""
        self._cache.invalidate(key)

    def invalidate_cache_prefix(self, prefix):
        """Hapus seluruh entri cache yang kuncinya diawali ``prefix``."""
        self._cache.invalidate_prefix(prefix)

    def set_session_expired_handler(self, handler):
        """Registrasi callback event saat 401 Unauthorized terjadi (Decoupled dari Tkinter)"""
        self._on_session_expired = handler

    def set_token(self, token, user=None):
        with self._state_lock:
            token_changed = (token != self.token)
            self.token = token
            self.user = user
            if self.session is not None and hasattr(self.session, "headers"):
                if token:
                    self.session.headers.update({"Authorization": f"Bearer {token}"})
                else:
                    self.session.headers.pop("Authorization", None)
        if token_changed and hasattr(self, "_cache"):
            self._cache.clear()

    def logout(self, token=None):
        """Memberitahu server untuk mencabut token JWT sesi aktif."""
        with self._state_lock:
            eff_token = token or self.token
        if not eff_token:
            return None
        try:
            if not HAS_REQUESTS:
                return None
            url = f"{self.base_url}/api/auth/logout"
            headers = {"Content-Type": "application/json", "Authorization": f"Bearer {eff_token}"}
            self._get_session().post(url, headers=headers, timeout=1.5)
            return {"status": "ok"}
        except Exception as exc:
            logger.debug(f"[API] Server logout notice failed (offline/network): {exc}")
            return None

    def _headers(self):
        headers = {"Content-Type": "application/json"}
        with self._state_lock:
            tok = self.token
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        return headers

    def request(self, method, path, data=None, params=None, timeout=None, use_cache=False, cache_key=None):
        with self._state_lock:
            base_url_snap = self.base_url
            tok_snap = self.token
        url = f"{base_url_snap}{path}"
        method_upper = method.upper()

        if timeout is None:
            timeout = self.DEFAULT_TIMEOUTS.get(method_upper, 15)

        if use_cache and method_upper == "GET" and cache_key:
            cached = self._cache.get(cache_key, MISS)
            if cached is not MISS:
                logger.debug(f"[API Cache Hit] {cache_key}")
                return cached

        if HAS_REQUESTS:
            sess = self._get_session()
            try:
                req_kw = {"params": params, "timeout": timeout}
                if isinstance(sess, requests.Session):
                    req_kw["headers"] = self._headers()
                if method_upper == "GET":
                    resp = sess.get(url, **req_kw)
                elif method_upper == "POST":
                    resp = sess.post(url, json=data, **req_kw)
                elif method_upper == "PUT":
                    resp = sess.put(url, json=data, **req_kw)
                elif method_upper == "DELETE":
                    resp = sess.delete(url, **req_kw)
                else:
                    resp = sess.request(method, url, json=data, **req_kw)

                try:
                    res_json = resp.json() if resp.content else {}
                except Exception:
                    res_json = {}

                if not resp.ok:
                    err_msg = extract_error_message(resp, res_json)
                    err_code = res_json.get("error", {}).get("code") if isinstance(res_json, dict) else None
                    err_log = logger.error if resp.status_code >= 500 else logger.warning
                    err_log(
                        f"[HTTP {resp.status_code}] {method.upper()} {path} -> {err_msg} "
                        f"(code={err_code})"
                    )

                    if resp.status_code == 401:
                        if self._on_session_expired and path not in ("/api/auth/login", "/api/auth/logout", "/api/auth/verify-supervisor") and tok_snap:
                            try:
                                self._on_session_expired()
                            except Exception as cb_err:
                                logger.error(f"[Session Expired Handler Error]: {cb_err}", exc_info=True)
                        raise UnauthenticatedError(err_msg, status_code=401, error_code=err_code, raw_response=res_json)
                    elif resp.status_code == 403:
                        raise ForbiddenError(err_msg, status_code=403, error_code=err_code, raw_response=res_json)
                    elif resp.status_code == 409:
                        raise ConflictError(err_msg, status_code=409, error_code=err_code, raw_response=res_json)
                    else:
                        raise APIError(err_msg, status_code=resp.status_code, error_code=err_code, raw_response=res_json)

                logger.debug(f"[HTTP {resp.status_code}] {method_upper} {path}")
                if use_cache and method_upper == "GET" and cache_key and res_json is not None:
                    self._cache.set(cache_key, res_json)
                return res_json
            except (APIError, UnauthenticatedError, ForbiddenError, ConflictError):
                raise
            except requests.exceptions.Timeout as e:
                logger.error(f"[API Timeout] {method.upper()} {path} -> Timeout setelah {timeout}s")
                raise APIError(f"Koneksi ke Server Backend ({self.base_url}) melebihi batas waktu (Timeout). Pastikan server backend sedang berjalan dan responsif.", status_code=504)
            except requests.exceptions.RetryError as e:
                logger.warning(f"[API Retry Exhausted] {method.upper()} {path} -> Server sibuk / tidak merespons normal: {e}")
                raise APIError("Server sedang sibuk atau sedang melakukan pemeliharaan database. Silakan coba beberapa saat lagi.", status_code=503)
            except requests.exceptions.ConnectionError as e:
                logger.warning(f"[API Connection Notice] {method.upper()} {path} -> Gagal tersambung ke {self.base_url}: {e}")
                raise APIError(f"Tidak dapat terhubung ke Server di {self.base_url}. Pastikan server backend sedang berjalan!", status_code=503)
            except Exception as e:
                logger.error(f"[API Unexpected Error] {method.upper()} {path}: {e}", exc_info=True)
                raise APIError(str(e))


        else:
            # Fallback to urllib standard library
            if params:
                query_str = "&".join(f"{k}={urllib.request.quote(str(v))}" for k, v in params.items() if v is not None)
                if query_str:
                    url = f"{url}?{query_str}"

            body_bytes = json.dumps(data).encode("utf-8") if data is not None else None
            req = urllib.request.Request(url, data=body_bytes, headers=self._headers(), method=method.upper())
            try:
                actual_timeout = timeout
                with urllib.request.urlopen(req, timeout=actual_timeout) as response:
                    content = response.read().decode("utf-8")
                    parsed = json.loads(content) if content else {}
                    if use_cache and method_upper == "GET" and cache_key and parsed is not None:
                        self._cache.set(cache_key, parsed)
                    return parsed
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8")
                try:
                    err_json = json.loads(err_body)
                except json.JSONDecodeError:
                    err_json = {}
                err_msg = extract_error_message(e, err_json)
                if e.code == 401:
                    if self._on_session_expired and path != "/api/auth/login":
                        self._on_session_expired()
                    raise UnauthenticatedError(err_msg, status_code=401, raw_response=err_json)
                elif e.code == 403:
                    raise ForbiddenError(err_msg, status_code=403, raw_response=err_json)
                elif e.code == 409:
                    raise ConflictError(err_msg, status_code=409, raw_response=err_json)
                else:
                    raise APIError(err_msg, status_code=e.code, raw_response=err_json)
            except urllib.error.URLError:
                raise APIError(f"Tidak dapat terhubung ke Server di {self.base_url}. Pastikan server backend sedang berjalan!", status_code=503)

    # --- AUTH ---
    def login(self, username, password):
        res = self.request("POST", "/api/auth/login", data={"username": username, "password": password})
        self.set_token(res.get("access_token"), res.get("user"))
        return res

    def change_password(self, current_password, new_password):
        res = self.request("POST", "/api/auth/change-password", data={
            "current_password": current_password,
            "new_password": new_password
        })
        if isinstance(res, dict) and res.get("access_token"):
            self.set_token(res.get("access_token"), res.get("user"))
        return res

    def verify_admin(self, password):
        """Re-autentikasi Admin untuk operasi sensitif (mis. restore database).

        Endpoint backend memvalidasi bahwa akun JWT yang aktif ber-role 'Admin'
        DAN password yang dimasukkan cocok dengan akun tersebut.
        """
        return self.request("POST", "/api/auth/verify-admin", data={"password": password})

    def verify_supervisor(self, username, password, required_permission=None):
        """Verifikasi otorisasi Supervisor / Administrator untuk aksi cepat di kasir (mis. Void / Diskon).
        
        Memvalidasi kredensial supervisor/admin tanpa mengubah sesi token kasir yang sedang aktif.
        """
        data = {
            "username": username,
            "password": password
        }
        if required_permission:
            data["required_permission"] = required_permission
        return self.request("POST", "/api/auth/verify-supervisor", data=data)

    def verify_self(self, password):
        """Verifikasi ulang kata sandi akun yang sedang login (mis. buka Mode Siaga)."""
        return self.request("POST", "/api/auth/verify-self", data={"password": password})

    # --- STORES & RACKS ---
    def get_stores(self, include_inactive: bool = False):
        params = {"include_inactive": "true"} if include_inactive else None
        cache_key = "stores_all" if include_inactive else "stores"
        return self._cached_get(cache_key, lambda: self.request("GET", "/api/stores", params=params))

    def get_store(self, store_id: int):
        return self.request("GET", f"/api/stores/{store_id}")

    def get_store_profile(self, store_id: int):
        return self.get_store(store_id)

    def create_store(self, store_data):
        res = self.request("POST", "/api/stores", data=store_data)
        self.invalidate_cache("stores")
        self.invalidate_cache("stores_all")
        return res

    def update_store(self, store_id, store_data):
        res = self.request("PUT", f"/api/stores/{store_id}", data=store_data)
        self.invalidate_cache("stores")
        self.invalidate_cache("stores_all")
        return res

    def delete_store(self, store_id):
        res = self.request("DELETE", f"/api/stores/{store_id}")
        self.invalidate_cache("stores")
        self.invalidate_cache("stores_all")
        return res

    def get_racks(self, store_id=None, is_display_rack=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if is_display_rack is not None: params["is_display_rack"] = is_display_rack
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        use_cache = not (q or page or limit)
        cache_key = f"racks:{store_id}:{is_display_rack}" if use_cache else None
        return self.request("GET", "/api/stores/racks", params=params or None,
                            use_cache=use_cache, cache_key=cache_key)

    def create_rack(self, store_id, code, name, is_display_rack=True, description=""):
        res = self.request("POST", "/api/stores/racks", data={
            "warehouse_store_id": store_id,
            "code": code,
            "name": name,
            "is_display_rack": is_display_rack,
            "description": description
        })
        self.invalidate_cache_prefix("racks:")
        return res

    def update_rack(self, rack_id, payload):
        res = self.request("PUT", f"/api/stores/racks/{rack_id}", data=payload)
        self.invalidate_cache_prefix("racks:")
        return res

    def delete_rack(self, rack_id):
        res = self.request("DELETE", f"/api/stores/racks/{rack_id}")
        self.invalidate_cache_prefix("racks:")
        return res

    def get_rack_planogram(self, rack_id):
        return self.request("GET", f"/api/stores/racks/{rack_id}/planogram")

    # --- TERMINALS / POS STATIONS ---
    def get_terminals(self, store_id=None):
        params = {}
        if store_id is not None:
            params["store_id"] = store_id
        return self.request("GET", "/api/terminals", params=params)

    def get_terminal(self, terminal_id):
        return self.request("GET", f"/api/terminals/{terminal_id}")

    def create_terminal(self, payload):
        return self.request("POST", "/api/terminals", data=payload)

    def update_terminal(self, terminal_id, payload):
        return self.request("PUT", f"/api/terminals/{terminal_id}", data=payload)

    def delete_terminal(self, terminal_id):
        return self.request("DELETE", f"/api/terminals/{terminal_id}")

    # --- PRODUCTS & CATEGORIES ---
    def get_categories(self, q=None, is_active=None, page=None, limit=None, **kwargs):
        params = {}
        if q: params["q"] = q
        if is_active is not None: params["is_active"] = is_active
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        use_cache = not (q or page or limit)
        return self.request("GET", "/api/products/categories", params=params or None,
                            use_cache=use_cache, cache_key=f"categories:{is_active}" if use_cache else None)

    def create_category(self, name, description="", default_is_taxable=True):
        res = self.request("POST", "/api/products/categories", data={
            "name": name,
            "description": description,
            "default_is_taxable": bool(default_is_taxable),
        })
        self.invalidate_cache_prefix("categories")
        return res

    def update_category(self, cat_id, name=None, description=None, is_active=None, default_is_taxable=None, apply_to_products=None, force=False):
        data = {}
        if name is not None: data["name"] = name
        if description is not None: data["description"] = description
        if is_active is not None: data["is_active"] = is_active
        if default_is_taxable is not None: data["default_is_taxable"] = bool(default_is_taxable)
        if apply_to_products is not None: data["apply_to_products"] = bool(apply_to_products)
        params = {"force": True} if force else None
        res = self.request("PUT", f"/api/products/categories/{cat_id}", data=data, params=params)
        self.invalidate_cache_prefix("categories")
        if apply_to_products:
            self.invalidate_cache("products")
        return res

    def bulk_set_product_taxable(self, is_taxable, category_id=None, product_ids=None, apply_to_category_default=False):
        """⚡ PPN-001: Penandaan massal status kena PPN per kategori atau per daftar produk."""
        data = {
            "is_taxable": bool(is_taxable),
            "apply_to_category_default": bool(apply_to_category_default),
        }
        if category_id is not None:
            data["category_id"] = int(category_id)
        if product_ids:
            data["product_ids"] = list(product_ids)
        res = self.request("POST", "/api/products/bulk-set-taxable", data=data)
        self.invalidate_cache("products")
        if apply_to_category_default:
            self.invalidate_cache_prefix("categories")
        return res

    def delete_category(self, cat_id, force=False):
        params = {"force": True} if force else None
        res = self.request("DELETE", f"/api/products/categories/{cat_id}", params=params)
        self.invalidate_cache_prefix("categories")
        return res

    # --- UNITS (SATUAN PRODUK) ---
    def get_units(self, q=None, is_active=None, page=None, limit=None):
        params = {}
        if q: params["q"] = q
        if is_active is not None: params["is_active"] = is_active
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        use_cache = not (q or page or limit)
        cache_key = f"units:active={is_active}" if use_cache else None
        return self.request("GET", "/api/products/units", params=params or None,
                            use_cache=use_cache, cache_key=cache_key)

    def create_unit(self, code, name, symbol="", description="", is_active=True):
        res = self.request("POST", "/api/products/units", data={
            "code": code,
            "name": name,
            "symbol": symbol,
            "description": description,
            "is_active": is_active
        })
        self.invalidate_cache_prefix("units:")
        return res

    def update_unit(self, unit_id, data, force=False):
        params = {"force": force} if force else None
        res = self.request("PUT", f"/api/products/units/{unit_id}", data=data, params=params)
        self.invalidate_cache_prefix("units:")
        return res

    def delete_unit(self, unit_id, force=False):
        params = {"force": force} if force else None
        res = self.request("DELETE", f"/api/products/units/{unit_id}", params=params)
        self.invalidate_cache_prefix("units:")
        return res

    def get_products(
        self, store_id=None, query=None, category_id=None, rack_id=None,
        supplier_id=None, unit_id=None, limit=None, offset=None, page=None,
        include_forecasting=None, stock_status=None, include_stock_summary=None
    ):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if query: params["q"] = query
        if category_id is not None: params["category_id"] = category_id
        if rack_id is not None: params["rack_id"] = rack_id
        if supplier_id is not None: params["supplier_id"] = supplier_id
        if unit_id is not None: params["unit_id"] = unit_id
        if limit is not None: params["limit"] = limit
        if offset is not None: params["offset"] = offset
        if page is not None: params["page"] = page
        if include_forecasting is not None: params["include_forecasting"] = include_forecasting
        if stock_status is not None: params["stock_status"] = stock_status
        if include_stock_summary is not None: params["include_stock_summary"] = include_stock_summary
        return self.request("GET", "/api/products", params=params)

    def search_products_light(self, query=None, limit=50):
        params = {"limit": limit}
        if query:
            params["q"] = query
        return self.request("GET", "/api/products/search", params=params)

    def get_all_products(self, store_id=1, query=None, category_id=None, rack_id=None, supplier_id=None, chunk_size=500, include_forecasting=False, max_pages=None):
        """Ambil seluruh katalog secara chunked (server-side bounded) tanpa forecasting.
        Dipakai dialog yang butuh katalog lengkap (kartu stok, ringkasan mutasi, export)."""
        items = []
        page = 1
        while max_pages is None or page <= max_pages:
            chunk = self.get_products(
                store_id=store_id, query=query, category_id=category_id, rack_id=rack_id,
                supplier_id=supplier_id, page=page, limit=chunk_size, include_forecasting=include_forecasting
            )
            if not chunk:
                break
            if isinstance(chunk, dict):
                batch = chunk.get("items") or []
                items.extend(batch)
                total_count = chunk.get("total_count") or len(batch)
                if not batch or len(batch) < chunk_size or total_count <= len(items):
                    break
            elif isinstance(chunk, list):
                items.extend(chunk)
                if len(chunk) < chunk_size:
                    break
            else:
                break
            page += 1
        return items

    def get_next_product_code(self):
        res = self.request("GET", "/api/products/next-code")
        if isinstance(res, dict):
            return res.get("next_code", "")
        return ""

    def create_product(self, data):
        return self.request("POST", "/api/products", data=data)

    def update_product(self, product_id, data):
        return self.request("PUT", f"/api/products/{product_id}", data=data)

    def delete_product(self, product_id, force=False, reason=None):
        params = {}
        if force:
            params["force"] = True
        if reason:
            params["reason"] = reason
        return self.request("DELETE", f"/api/products/{product_id}", params=params if params else None)

    def bulk_import_products(self, items, store_id=1, allow_negative_margin=False):
        return self.request("POST", "/api/products/bulk-import", data={
            "items": items,
            "store_id": store_id,
            "allow_negative_margin": allow_negative_margin
        })

    def scan_product(self, code, store_id, timeout=3.5):
        return self.request("GET", "/api/pos/scan", params={"code": code, "store_id": store_id}, timeout=timeout)

    # --- PRICE TAGS (LABEL HARGA RAK) ---
    def get_price_tag_queue(self, status=None, q=None, page=None, limit=None, store_id=None):
        params = {}
        if status: params["status"] = status
        if q: params["q"] = q
        if page is not None: params["page"] = page
        if limit is not None: params["limit"] = limit
        if store_id is not None: params["store_id"] = store_id
        return self.request("GET", "/api/products/price-tags/queue", params=params)

    def add_to_price_tag_queue(self, product_id, old_price, new_price, store_id=None):
        data = {
            "product_id": product_id,
            "old_price": old_price,
            "new_price": new_price
        }
        if store_id is not None:
            data["store_id"] = store_id
        return self.request("POST", "/api/products/price-tags/queue", data=data)

    def add_batch_to_price_tag_queue(self, product_ids=None, items=None, store_id=None):
        data = {}
        if store_id is not None:
            data["store_id"] = store_id
        if product_ids is not None:
            data["product_ids"] = list(product_ids)
        if items is not None:
            data["items"] = items
        return self.request("POST", "/api/products/price-tags/queue-batch", data=data)

    def mark_price_tags_printed(self, ids):
        if isinstance(ids, dict):
            payload = ids
        else:
            payload = {"ids": list(ids)}
        return self.request("POST", "/api/products/price-tags/mark-printed", data=payload)

    def delete_price_tag_queue(self, queue_id):
        return self.request("DELETE", f"/api/products/price-tags/queue/{queue_id}")

    def clear_completed_price_tags(self, store_id=None):
        params = {}
        if store_id is not None:
            params["store_id"] = store_id
        return self.request("DELETE", "/api/products/price-tags/clear-completed", params=params or None)

    # --- PROMOTIONS ---
    def get_promotions(self, q=None, promo_type=None, is_active=None, page=None, limit=None):
        params = {}
        if q: params["q"] = q
        if promo_type and promo_type != "Semua Jenis" and promo_type != "ALL": params["promo_type"] = promo_type
        if is_active is not None: params["is_active"] = is_active
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/products/promotions/list", params=params or None)

    def simulate_promotion(self, data):
        return self.request("POST", "/api/products/promotions/simulate", data=data)

    def create_promotion(self, data):
        return self.request("POST", "/api/products/promotions", data=data)

    def update_promotion(self, promo_id, data):
        return self.request("PUT", f"/api/products/promotions/{promo_id}", data=data)

    def delete_promotion(self, promo_id):
        return self.request("DELETE", f"/api/products/promotions/{promo_id}")

    # --- SHIFTS ---
    def get_active_shift(self, register_no=None, store_id=None):
        params = {}
        if register_no: params["register_no"] = register_no
        if store_id is not None: params["store_id"] = store_id
        return self.request("GET", "/api/shifts/active", params=params)

    def open_shift(self, store_id, shift_number, register_no, initial_float):
        return self.request("POST", "/api/shifts/open", data={
            "store_id": store_id,
            "shift_number": shift_number,
            "register_no": register_no,
            "initial_cash_float": float(initial_float)
        })

    def record_cash_movement(self, shift_id, movement_type, amount, category=None, person_in_charge=None, notes=""):
        data = {
            "shift_id": shift_id,
            "movement_type": movement_type,
            "amount": float(amount),
            "notes": notes
        }
        if category:
            data["category"] = category
        if person_in_charge:
            data["person_in_charge"] = person_in_charge
        return self.request("POST", "/api/shifts/cash-movement", data=data)

    def get_shift_cash_movements(self, shift_id):
        return self.request("GET", f"/api/shifts/{shift_id}/cash-movements")

    def get_cash_movement_categories(self):
        return self.request("GET", "/api/shifts/cash-movements/categories")

    def get_cash_movements_history(self, store_id=None, movement_type=None, start_date=None, end_date=None, limit=200):
        params = {"limit": limit}
        if store_id is not None: params["store_id"] = store_id
        if movement_type: params["movement_type"] = movement_type
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        return self.request("GET", "/api/shifts/cash-movements/history", params=params)

    def close_shift(self, shift_id, actual_cash, discrepancy_note="", closing_date=None, supervisor_username=None, supervisor_password=None):
        payload = {
            "shift_id": shift_id,
            "actual_cash_counted": float(actual_cash),
            "discrepancy_note": discrepancy_note
        }
        if closing_date:
            payload["closing_date"] = str(closing_date)
        if supervisor_username:
            payload["supervisor_username"] = supervisor_username
        if supervisor_password:
            payload["supervisor_password"] = supervisor_password
        return self.request("POST", "/api/shifts/close", data=payload)

    def get_shift_detail(self, shift_id):
        return self.request("GET", f"/api/shifts/{shift_id}")

    def get_x_report(self, shift_id):
        return self.request("GET", f"/api/shifts/{shift_id}/x-report")

    def reconcile_shift(self, shift_id, actual_cash_counted, notes="", supervisor_password=None, supervisor_username=None):
        payload = {
            "actual_cash_counted": float(actual_cash_counted),
            "notes": str(notes or "")
        }
        if supervisor_password:
            payload["supervisor_password"] = supervisor_password
        if supervisor_username:
            payload["supervisor_username"] = supervisor_username
        return self.request("POST", f"/api/shifts/{shift_id}/reconcile", data=payload)

    def reopen_shift(self, shift_id, reason=""):
        return self.request("POST", f"/api/shifts/{shift_id}/reopen", data={"reason": reason})

    def adjust_shift_cash_count(self, shift_id, actual_cash_counted, reason=""):
        return self.request("POST", f"/api/shifts/{shift_id}/adjust-cash-count", data={
            "actual_cash_counted": float(actual_cash_counted),
            "reason": reason
        })

    def get_shift_history(self, store_id=None, status=None, start_date=None, end_date=None, limit=500):
        params = {"limit": limit}
        if store_id is not None:
            params["store_id"] = store_id
        if status:
            params["status"] = status
        if start_date:
            params["start_date"] = str(start_date)
        if end_date:
            params["end_date"] = str(end_date)
        return self.request("GET", "/api/shifts", params=params)

    # --- POS CHECKOUT & PREVIEW ---
    def preview_checkout(self, store_id, items, customer_name="Umum", customer_id=None):
        payload = {
            "store_id": store_id,
            "customer_name": customer_name,
            "items": items
        }
        if customer_id is not None:
            payload["customer_id"] = customer_id
        return self.request("POST", "/api/pos/checkout/preview", data=payload)

    def checkout(self, shift_id, store_id, customer_name, payment_method, pay_amount, items, idempotency_key=None, customer_id=None, reference_no=None, split_payments=None, confirm_high_qty=False):
        if not idempotency_key:
            idempotency_key = str(uuid.uuid4())
        payload = {
            "shift_id": shift_id,
            "store_id": store_id,
            "customer_name": customer_name,
            "payment_method": payment_method,
            "pay_amount": float(pay_amount),
            "items": items,
            "idempotency_key": idempotency_key
        }
        if customer_id is not None:
            payload["customer_id"] = customer_id
        if reference_no:
            payload["reference_no"] = reference_no
        if split_payments:
            payload["split_payments"] = split_payments
        if confirm_high_qty:
            payload["confirm_high_qty"] = True
        return self.request("POST", "/api/pos/checkout", data=payload)

    def generate_pos_qris(self, amount, order_id=None, customer_name="Umum", description="", store_id=None):
        payload = {
            "amount": float(amount),
            "order_id": order_id,
            "customer_name": customer_name,
            "description": description,
        }
        if store_id is not None:
            payload["store_id"] = int(store_id)
        return self.request("POST", "/api/pos/qris/generate", data=payload)

    def check_pos_qris_status(self, order_id):
        return self.request("GET", f"/api/pos/qris/status/{order_id}")

    def simulate_pos_qris_pay(self, order_id):
        return self.request("POST", f"/api/pos/qris/simulate/{order_id}")


    def get_pos_transactions(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, status=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if customer_id is not None: params["customer_id"] = customer_id
        if customer_name: params["customer_name"] = customer_name
        if shift_id is not None: params["shift_id"] = shift_id
        if shift_number: params["shift_number"] = shift_number
        if payment_method: params["payment_method"] = payment_method
        if category_id is not None: params["category_id"] = category_id
        if category_name: params["category_name"] = category_name
        if status: params["status"] = status
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/pos/transactions", params=params or None)

    def get_all_pos_transactions(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, status=None, q=None, chunk_size=500):
        """Ambil seluruh transaksi satu filter dalam chunk ber-paginasi (maks 500 baris/request).
        Server selalu membatasi hasil; loop ini memastikan ekspor utuh tanpa payload raksasa/OOM (Temuan #5)."""
        items = []
        page = 1
        while True:
            resp = self.get_pos_transactions(
                store_id=store_id, start_date=start_date, end_date=end_date,
                customer_id=customer_id, customer_name=customer_name,
                shift_id=shift_id, shift_number=shift_number,
                payment_method=payment_method, category_id=category_id,
                category_name=category_name, status=status, q=q,
                page=page, limit=chunk_size
            )
            chunk = resp.get("items") if isinstance(resp, dict) else None
            if not chunk:
                break
            items.extend(chunk)
            total = resp.get("total_count") or 0
            if total <= 0 or len(items) >= total:
                break
            page += 1
        return items

    def get_pos_transactions_summary(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, q=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if customer_id is not None: params["customer_id"] = customer_id
        if customer_name: params["customer_name"] = customer_name
        if shift_id is not None: params["shift_id"] = shift_id
        if shift_number: params["shift_number"] = shift_number
        if payment_method: params["payment_method"] = payment_method
        if category_id is not None: params["category_id"] = category_id
        if category_name: params["category_name"] = category_name
        if q: params["q"] = q
        return self.request("GET", "/api/pos/transactions/summary", params=params or None)

    def get_pos_transaction(self, transaction_no):
        return self.request("GET", f"/api/pos/transactions/{transaction_no}")

    def get_pos_transactions_details(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if customer_id is not None: params["customer_id"] = customer_id
        if customer_name: params["customer_name"] = customer_name
        if shift_id is not None: params["shift_id"] = shift_id
        if shift_number: params["shift_number"] = shift_number
        if payment_method: params["payment_method"] = payment_method
        if category_id is not None: params["category_id"] = category_id
        if category_name: params["category_name"] = category_name
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/pos/transactions/details", params=params or None)

    def log_pos_cart_void(self, payload: dict):
        """Catat kejadian hapus item, turun Qty, batal keranjang, atau hapus pending ke AuditLog."""
        return self.request("POST", "/api/pos/cart-void-log", data=payload)

    def get_cart_void_report(
        self,
        store_id=None,
        start_date=None,
        end_date=None,
        reason=None,
        cashier_id=None,
        cashier_username=None,
        action=None,
        q=None,
        page=1,
        limit=25,
    ):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if reason and reason not in ("ALL", "Semua Alasan"): params["reason"] = reason
        if cashier_id is not None: params["cashier_id"] = int(cashier_id)
        if cashier_username and cashier_username not in ("ALL", "Semua Kasir"): params["cashier_username"] = cashier_username
        if action and action not in ("ALL", "Semua Aksi"): params["action"] = action
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/pos/reports/cart-voids", params=params or None)

    def get_all_cart_void_report(self, **kwargs):
        kwargs["page"] = 1
        kwargs["limit"] = 5000
        return self.get_cart_void_report(**kwargs)

    def get_promo_usage_report(self, store_id=None, start_date=None, end_date=None, promo_type=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if promo_type and promo_type not in ("ALL", "Semua Jenis"): params["promo_type"] = promo_type
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/pos/reports/promo-usage", params=params or None)

    def get_all_promo_usage_report(self, store_id=None, start_date=None, end_date=None, promo_type=None, q=None, chunk_size=500):
        all_items = []
        first_summary = {}
        total_count = 0
        page = 1
        while True:
            resp = self.get_promo_usage_report(
                store_id=store_id,
                start_date=start_date,
                end_date=end_date,
                promo_type=promo_type,
                q=q,
                page=page,
                limit=chunk_size,
            )
            if not isinstance(resp, dict):
                break
            if page == 1:
                first_summary = resp.get("summary") or {}
                total_count = int(resp.get("total_count") or 0)
            batch = resp.get("items") or []
            all_items.extend(batch)
            if len(batch) < chunk_size or (total_count > 0 and len(all_items) >= total_count):
                break
            page += 1
        return {"items": all_items, "summary": first_summary, "total_count": total_count or len(all_items)}

    def get_all_pos_transactions_details(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, q=None, chunk_size=500):
        items = []
        page = 1
        while True:
            resp = self.get_pos_transactions_details(
                store_id=store_id, start_date=start_date, end_date=end_date,
                customer_id=customer_id, customer_name=customer_name,
                shift_id=shift_id, shift_number=shift_number,
                payment_method=payment_method, category_id=category_id, category_name=category_name,
                q=q, page=page, limit=chunk_size
            )
            chunk = resp.get("items") if isinstance(resp, dict) else None
            if not chunk:
                break
            items.extend(chunk)
            total = resp.get("total_count") or 0
            if total <= 0 or len(items) >= total:
                break
            page += 1
        return items

    def get_pos_sales_by_items(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, sort_by=None, sort_dir=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if customer_id is not None: params["customer_id"] = customer_id
        if customer_name: params["customer_name"] = customer_name
        if shift_id is not None: params["shift_id"] = shift_id
        if shift_number: params["shift_number"] = shift_number
        if payment_method: params["payment_method"] = payment_method
        if category_id is not None: params["category_id"] = category_id
        if category_name: params["category_name"] = category_name
        if sort_by: params["sort_by"] = sort_by
        if sort_dir: params["sort_dir"] = sort_dir
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/pos/transactions/items-summary", params=params or None)

    def get_all_pos_sales_by_items(self, store_id=None, start_date=None, end_date=None, customer_id=None, customer_name=None, shift_id=None, shift_number=None, payment_method=None, category_id=None, category_name=None, sort_by=None, sort_dir=None, q=None, chunk_size=500):
        items = []
        page = 1
        while True:
            resp = self.get_pos_sales_by_items(
                store_id=store_id, start_date=start_date, end_date=end_date,
                customer_id=customer_id, customer_name=customer_name,
                shift_id=shift_id, shift_number=shift_number,
                payment_method=payment_method, category_id=category_id,
                category_name=category_name, sort_by=sort_by, sort_dir=sort_dir,
                q=q, page=page, limit=chunk_size
            )
            chunk = resp.get("items") if isinstance(resp, dict) else None
            if not chunk:
                break
            items.extend(chunk)
            total = resp.get("total_count") or 0
            if total <= 0 or len(items) >= total:
                break
            page += 1
        return items



    def pos_sales_return(self, shift_id, store_id, transaction_no, items, refund_method="CASH", notes="", idempotency_key=None):
        if not idempotency_key:
            idempotency_key = str(uuid.uuid4())
        payload = {
            "shift_id": shift_id,
            "store_id": store_id,
            "transaction_no": transaction_no,
            "items": items,
            "refund_method": refund_method,
            "notes": notes,
            "idempotency_key": idempotency_key
        }
        return self.request("POST", "/api/pos/return", data=payload)

    # --- INVENTORY & KERTAS KERJA STOCK OPNAME (KKSO) ---
    def start_stock_opname(self, store_id, opname_type="FULL_STORE", target_rack_id=None, target_category_id=None, notes=""):
        payload = {
            "store_id": store_id,
            "opname_type": opname_type,
            "target_rack_id": target_rack_id,
            "notes": notes
        }
        if target_category_id is not None:
            payload["target_category_id"] = int(target_category_id)
        return self.request("POST", "/api/inventory/opname/start", data=payload)

    def get_active_stock_opname(self, store_id):
        return self.request("GET", "/api/inventory/opname/active", params={"store_id": store_id})

    def get_stock_opname_sessions(self, store_id=None, status_filter=None, limit=50):
        params = {"limit": limit}
        if store_id is not None: params["store_id"] = store_id
        if status_filter: params["status_filter"] = status_filter
        return self.request("GET", "/api/inventory/opname/sessions", params=params)

    def get_stock_opname_detail(self, session_id, updated_after=None):
        params = {}
        if updated_after:
            params["updated_after"] = updated_after
        return self.request("GET", f"/api/inventory/opname/{session_id}", params=params)

    def submit_stock_opname_counts(self, session_id, items, counted_device="Komputer"):
        return self.request("POST", f"/api/inventory/opname/{session_id}/count", data={"items": items, "counted_device": counted_device})

    def complete_stock_opname_warehouse(self, session_id, uncounted_mode="reject", counted_device="Komputer"):
        return self.request("POST", f"/api/inventory/opname/{session_id}/complete-warehouse", data={"uncounted_mode": uncounted_mode, "counted_device": counted_device})

    def complete_stock_opname_display(self, session_id, uncounted_mode="reject", counted_device="Komputer"):
        return self.request("POST", f"/api/inventory/opname/{session_id}/complete-display", data={"uncounted_mode": uncounted_mode, "counted_device": counted_device})

    def add_stock_opname_item(self, session_id, barcode_or_sku):
        return self.request("POST", f"/api/inventory/opname/{session_id}/add-item", params={"barcode_or_sku": barcode_or_sku})

    def lock_stock_opname_draft(self, session_id):
        return self.request("POST", f"/api/inventory/opname/{session_id}/lock-draft")

    def submit_stock_opname_revision(self, session_id, item_id, revised_display_qty, revised_warehouse_qty, revision_reason):
        return self.request("POST", f"/api/inventory/opname/{session_id}/revisions", data={
            "item_id": item_id,
            "revised_display_qty": float(revised_display_qty),
            "revised_warehouse_qty": float(revised_warehouse_qty),
            "revision_reason": revision_reason
        })

    def get_stock_opname_revisions(self, session_id):
        return self.request("GET", f"/api/inventory/opname/{session_id}/revisions")

    def get_stock_opname_reconciliation(self, session_id):
        return self.request("GET", f"/api/inventory/opname/{session_id}/reconciliation")

    def finalize_stock_opname(
        self,
        session_id,
        notes="",
        force_finalize_high_variance=False,
        partial_counted_only=False,
        supervisor_username=None,
        supervisor_password=None,
    ):
        payload = {
            "notes": notes,
            "force_finalize_high_variance": force_finalize_high_variance,
            "partial_counted_only": partial_counted_only,
        }
        if supervisor_username and supervisor_password:
            payload["supervisor_username"] = supervisor_username
            payload["supervisor_password"] = supervisor_password
        return self.request("POST", f"/api/inventory/opname/{session_id}/finalize", data=payload)

    def cancel_stock_opname(self, session_id):
        return self.request("POST", f"/api/inventory/opname/{session_id}/cancel")

    def get_server_network_info(self):
        return self.request("GET", "/api/inventory/server-info")

    def stock_opname(self, product_id, store_id, actual_qty, notes=""):
        return self.request("POST", "/api/inventory/stock-opname", data={
            "product_id": product_id,
            "store_id": store_id,
            "actual_qty": float(actual_qty),
            "notes": notes
        })

    def get_low_stock_alerts(self, store_id=None, count_only=False):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if count_only: params["count_only"] = True
        return self.request("GET", "/api/inventory/low-stock-alerts", params=params)

    # --- UNIFIED INVENTORY LEDGER & STOCK CARD ---
    def get_stock_card(self, product_id, store_id=1, start_date=None, end_date=None):
        params = {"product_id": product_id, "store_id": store_id}
        if start_date:
            params["start_date"] = str(start_date)
        if end_date:
            params["end_date"] = str(end_date)
        return self.request("GET", "/api/inventory/stock-card", params=params)

    def get_daily_stock_balances(self, store_id=1, date_from=None, date_to=None, product_id=None, limit=None):
        params = {"store_id": store_id}
        if date_from:
            params["date_from"] = str(date_from)
        if date_to:
            params["date_to"] = str(date_to)
        if product_id:
            params["product_id"] = product_id
        if limit is not None:
            params["limit"] = limit
        return self.request("GET", "/api/inventory/daily-balances", params=params)

    def get_monthly_stock_balances(self, store_id=1, year=None, month=None):
        params = {"store_id": store_id}
        if year:
            params["year"] = int(year)
        if month:
            params["month"] = int(month)
        return self.request("GET", "/api/inventory/monthly-balances", params=params)

    def recalculate_inventory(self, store_id=1, start_date=None, timeout=300):
        params = {"store_id": store_id}
        if start_date:
            params["start_date"] = str(start_date)
        eff_timeout = 300 if timeout is None else timeout
        return self.request("POST", "/api/inventory/recalculate", params=params, timeout=eff_timeout)

    # --- DASHBOARD SUMMARY ---
    def get_dashboard_summary(self, store_id=None, period="today"):
        params = {}
        if store_id is not None:
            params["store_id"] = store_id
        if period:
            params["period"] = period
        return self.request("GET", "/api/dashboard/summary", params=params or None)

    def get_expiring_batches(self, store_id=None, days_threshold=30):
        params = {"days_threshold": days_threshold}
        if store_id:
            params["store_id"] = store_id
        return self.request("GET", "/api/dashboard/analytics/expiring-batches", params=params)

    def get_abc_analysis(self, store_id=None, start_date=None, end_date=None, category_id=None):
        params = {}
        if store_id: params["store_id"] = store_id
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        if category_id: params["category_id"] = category_id
        return self.request("GET", "/api/dashboard/analytics/abc-analysis", params=params)

    def get_dead_stock(self, store_id=None, days_threshold=60, category_id=None):
        params = {"days_threshold": days_threshold}
        if store_id: params["store_id"] = store_id
        if category_id: params["category_id"] = category_id
        return self.request("GET", "/api/dashboard/analytics/dead-stock", params=params)

    def get_cashier_audit(self, store_id=None, start_date=None, end_date=None):
        params = {}
        if store_id: params["store_id"] = store_id
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        return self.request("GET", "/api/dashboard/analytics/cashier-audit", params=params)

    def get_owner_target_planner(self, store_id=None, year=None, month=None):
        params = {}
        if store_id: params["store_id"] = store_id
        if year: params["year"] = int(year)
        if month: params["month"] = int(month)
        return self.request("GET", "/api/dashboard/analytics/target-planner", params=params)

    def save_sales_target(self, payload):
        return self.request("PUT", "/api/dashboard/analytics/sales-targets", data=payload)

    def get_owner_promo_advisor(self, store_id=None, start_date=None, end_date=None, limit=100):
        params = {"limit": limit}
        if store_id: params["store_id"] = store_id
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        return self.request("GET", "/api/dashboard/analytics/promo-advisor", params=params)

    def get_owner_staffing_heatmap(self, store_id=None, start_date=None, end_date=None):
        params = {}
        if store_id: params["store_id"] = store_id
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        return self.request("GET", "/api/dashboard/analytics/staffing-heatmap", params=params)

    def get_owner_cost_efficiency(self, store_id=None, start_date=None, end_date=None):
        params = {}
        if store_id: params["store_id"] = store_id
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        return self.request("GET", "/api/dashboard/analytics/cost-efficiency", params=params)

    # --- RBAC & USER MANAGEMENT ---
    def get_available_permissions(self):
        return self.request("GET", "/api/auth/permissions/list")

    def get_roles(self):
        return self.request("GET", "/api/auth/roles")

    def create_role(self, role_data):
        return self.request("POST", "/api/auth/roles", data=role_data)

    def update_role(self, role_id, role_data):
        return self.request("PUT", f"/api/auth/roles/{role_id}", data=role_data)

    def delete_role(self, role_id):
        return self.request("DELETE", f"/api/auth/roles/{role_id}")

    def get_users(self, include_photo: bool = False):
        return self.request(
            "GET",
            "/api/auth/users",
            params={"include_photo": "true" if include_photo else "false"},
        )

    def create_user(self, user_data):
        return self.request("POST", "/api/auth/users", data=user_data)

    def update_user(self, user_id, user_data):
        return self.request("PUT", f"/api/auth/users/{user_id}", data=user_data)

    def update_user_photo(self, user_id, photo):
        return self.request("PUT", f"/api/auth/users/{user_id}/photo", data={"photo": photo})

    def delete_user(self, user_id):
        return self.request("DELETE", f"/api/auth/users/{user_id}")

    def unlock_user(self, user_id):
        return self.request("POST", f"/api/auth/users/{user_id}/unlock")

    # --- CUSTOMER & LOYALTY MEMBER ---
    def get_customer_tiers_summary(self):
        return self.request("GET", "/api/customers/tiers/summary")

    def get_customers(self, q=None, tier=None, is_active=None, sort_by="name", sort_dir="asc", page=None, limit=None):
        params = {}
        if q: params["q"] = q
        if tier and tier != "Semua Tier" and tier != "ALL": params["tier"] = tier
        if is_active is not None: params["is_active"] = is_active
        if sort_by: params["sort_by"] = sort_by
        if sort_dir: params["sort_dir"] = sort_dir
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/customers", params=params or None)

    def get_customer(self, customer_id):
        return self.request("GET", f"/api/customers/{customer_id}")

    def lookup_customer(self, query_str):
        return self.request("GET", "/api/customers/lookup/search", params={"q": query_str})

    def get_next_customer_code(self):
        res = self.request("GET", "/api/customers/next-code")
        if isinstance(res, dict):
            return res.get("next_code", "")
        return ""

    def create_customer(self, data):
        return self.request("POST", "/api/customers", data=data)

    def update_customer(self, customer_id, data):
        return self.request("PUT", f"/api/customers/{customer_id}", data=data)

    def delete_customer(self, customer_id, force=False):
        params = {"force": True} if force else None
        return self.request("DELETE", f"/api/customers/{customer_id}", params=params)

    def adjust_customer_points(self, customer_id, points_delta, reason):
        return self.request("POST", f"/api/customers/{customer_id}/adjust-points", data={
            "points_delta": int(points_delta),
            "reason": str(reason)
        })

    def get_customer_point_mutations(self, customer_id, page=1, limit=50):
        return self.request(
            "GET",
            f"/api/customers/{customer_id}/point-mutations",
            params={"page": int(page), "limit": int(limit)}
        )

    def recalculate_customer_stats(self, customer_id):
        return self.request("POST", f"/api/customers/{customer_id}/recalculate-stats")

    def recalculate_all_customers(self):
        return self.request("POST", "/api/customers/recalculate-all")

    # --- PROCUREMENT & SUPPLY CHAIN ---
    def get_suppliers(self, q=None, is_pkp=None, terms_mode=None, is_active=None, sort_by="name", sort_dir="asc", page=None, limit=None):
        params = {}
        if q: params["q"] = q
        if is_pkp is not None: params["is_pkp"] = is_pkp
        if terms_mode: params["terms_mode"] = terms_mode
        if is_active is not None: params["is_active"] = is_active
        if sort_by: params["sort_by"] = sort_by
        if sort_dir: params["sort_dir"] = sort_dir
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        use_cache = not (q or is_pkp is not None or terms_mode or page or limit or sort_by != "name" or sort_dir != "asc")
        cache_key = f"suppliers:active={is_active}" if use_cache else None
        return self.request("GET", "/api/procurement/suppliers", params=params or None,
                            use_cache=use_cache, cache_key=cache_key)

    def create_supplier(self, data):
        res = self.request("POST", "/api/procurement/suppliers", data=data)
        self.invalidate_cache_prefix("suppliers:")
        return res

    def update_supplier(self, supplier_id, data):
        res = self.request("PUT", f"/api/procurement/suppliers/{supplier_id}", data=data)
        self.invalidate_cache_prefix("suppliers:")
        return res

    def delete_supplier(self, supplier_id, force=False):
        params = {"force": True} if force else None
        res = self.request("DELETE", f"/api/procurement/suppliers/{supplier_id}", params=params)
        self.invalidate_cache_prefix("suppliers:")
        return res

    def get_supplier_audit_logs(self, supplier_id):
        return self.request("GET", f"/api/procurement/suppliers/{supplier_id}/audit-logs")


    # Purchase Requests (PR)
    def get_purchase_requests(self, store_id=None, status_filter=None, supplier_id=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if status_filter and status_filter != "ALL": params["status_filter"] = status_filter
        if supplier_id is not None: params["supplier_id"] = supplier_id
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/procurement/requests", params=params or None)

    def create_purchase_request(self, data):
        return self.request("POST", "/api/procurement/requests", data=data)

    def approve_purchase_request(self, request_id, status="APPROVED", approved_items=None, notes=""):
        return self.request("PUT", f"/api/procurement/requests/{request_id}/approve", data={
            "status": status,
            "approved_items": approved_items,
            "notes": notes
        })

    # Purchase Orders (PO)
    def get_purchase_orders(self, store_id=None, supplier_id=None, status_filter=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if supplier_id is not None: params["supplier_id"] = supplier_id
        if status_filter: params["status_filter"] = status_filter
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/procurement/orders", params=params or None)

    def get_purchase_order(self, order_id):
        return self.request("GET", f"/api/procurement/orders/{order_id}")

    def create_purchase_order(self, data):
        return self.request("POST", "/api/procurement/orders", data=data)

    def cancel_purchase_order(self, order_id, reason=""):
        return self.request("PUT", f"/api/procurement/orders/{order_id}/cancel", data={"reason": reason})

    def generate_draft_pos(self, store_id=None, window_days=None, export_xlsx=True):
        payload = {"export_xlsx": bool(export_xlsx)}
        if store_id is not None:
            payload["store_id"] = int(store_id)
        if window_days is not None:
            payload["window_days"] = int(window_days)
        return self.request("POST", "/api/procurement/orders/generate-draft", data=payload)

    def submit_draft_purchase_order(self, order_id):
        return self.request("PUT", f"/api/procurement/orders/{order_id}/submit")

    # Goods Receipts (BPB / LPB)
    def get_goods_receipts(self, store_id=None, supplier_id=None, start_date=None, end_date=None, q=None, page=None, limit=None):
        params = {}
        if store_id: params["store_id"] = store_id
        if supplier_id: params["supplier_id"] = supplier_id
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        return self.request("GET", "/api/procurement/receipts", params=params or None)

    def get_goods_receipt(self, receipt_id):
        return self.request("GET", f"/api/procurement/receipts/{receipt_id}")

    def create_goods_receipt(self, data):
        return self.request("POST", "/api/procurement/receipts", data=data)

    # Purchase Returns
    def get_purchase_returns(self, store_id=None, supplier_id=None, start_date=None, end_date=None, q=None, page=None, limit=None, summary=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if supplier_id is not None: params["supplier_id"] = supplier_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        if summary: params["summary"] = "true"
        return self.request("GET", "/api/procurement/returns", params=params or None)

    def get_all_purchase_returns(self, store_id=None, supplier_id=None, start_date=None, end_date=None, q=None, chunk_size=500):
        items = []
        page = 1
        while True:
            chunk = self.get_purchase_returns(
                store_id=store_id, supplier_id=supplier_id, start_date=start_date, end_date=end_date,
                q=q, page=page, limit=chunk_size
            )
            if isinstance(chunk, dict):
                batch = chunk.get("items") or []
                items.extend(batch)
                total_pages = chunk.get("total_pages") or 1
                if not batch or page >= total_pages:
                    break
            elif isinstance(chunk, list):
                items.extend(chunk)
                if len(chunk) < chunk_size:
                    break
            else:
                break
            page += 1
        return items

    def get_purchase_return(self, return_id):
        return self.request("GET", f"/api/procurement/returns/{return_id}")

    def create_purchase_return(self, data):
        return self.request("POST", "/api/procurement/returns", data=data)

    # Sales Returns (Retur Penjualan Konsumen)
    def get_sales_returns(self, store_id=None, shift_id=None, start_date=None, end_date=None, refund_method=None, q=None, page=None, limit=None, summary=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if shift_id is not None: params["shift_id"] = shift_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if refund_method and refund_method != "SEMUA": params["refund_method"] = refund_method
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit is not None: params["limit"] = int(limit)
        if summary: params["summary"] = "true"
        return self.request("GET", "/api/pos/returns", params=params or None)

    def get_all_sales_returns(self, store_id=None, shift_id=None, start_date=None, end_date=None, refund_method=None, q=None, chunk_size=500):
        items = []
        page = 1
        while True:
            chunk = self.get_sales_returns(
                store_id=store_id, shift_id=shift_id, start_date=start_date, end_date=end_date,
                refund_method=refund_method, q=q, page=page, limit=chunk_size
            )
            if isinstance(chunk, dict):
                batch = chunk.get("items") or []
                items.extend(batch)
                total_pages = chunk.get("total_pages") or 1
                if not batch or page >= total_pages:
                    break
            elif isinstance(chunk, list):
                items.extend(chunk)
                if len(chunk) < chunk_size:
                    break
            else:
                break
            page += 1
        return items


    # --- END OF DAY (EOD / Z-REPORT) & END OF MONTH (EOM) CLOSING ---
    def close_the_day(self, store_id, closing_date, notes=""):
        return self.request("POST", "/api/eod/close-day", data={
            "store_id": int(store_id),
            "closing_date": str(closing_date),
            "notes": notes
        }, timeout=300)

    def get_eod_history(self, store_id=None, limit=30):
        params = {"limit": limit}
        if store_id is not None:
            params["store_id"] = store_id
        return self.request("GET", "/api/eod/history", params=params)

    def reopen_day(self, store_id, closing_date, reason=""):
        return self.request("POST", "/api/eod/reopen-day", data={
            "store_id": int(store_id),
            "closing_date": str(closing_date),
            "reason": reason
        })

    def get_pending_eod_status(self, store_id=None):
        params = {}
        if store_id is not None:
            params["store_id"] = store_id
        return self.request("GET", "/api/eod/pending-status", params=params)

    def get_pending_eod_dates(self, store_id=None):
        params = {}
        if store_id is not None:
            params["store_id"] = store_id
        return self.request("GET", "/api/eod/pending-dates", params=params)

    def get_z_report(self, closing_no):
        return self.request("GET", f"/api/eod/{closing_no}")

    def preview_monthly_closing(self, store_id, year, month):
        return self.request("GET", "/api/eod/monthly/preview", params={
            "store_id": int(store_id),
            "period_year": int(year),
            "period_month": int(month)
        })

    def close_month(self, store_id, year, month, notes="", force_unclosed_days=False):
        return self.request("POST", "/api/eod/close-month", data={
            "store_id": int(store_id),
            "period_year": int(year),
            "period_month": int(month),
            "notes": notes,
            "force_unclosed_days": force_unclosed_days
        }, timeout=180)

    def get_monthly_closings(self, store_id=None, year=None, limit=60):
        params = {"limit": limit}
        if store_id is not None:
            params["store_id"] = store_id
        if year is not None:
            params["year"] = int(year)
        return self.request("GET", "/api/eod/monthly/history", params=params)

    def get_monthly_report(self, closing_no):
        return self.request("GET", f"/api/eod/monthly-report/{closing_no}")

    def reopen_month(self, store_id, year, month, reason=""):
        return self.request("POST", "/api/eod/reopen-month", data={
            "store_id": int(store_id),
            "period_year": int(year),
            "period_month": int(month),
            "reason": reason
        })

    # --- DATABASE OFFLINE SYNCHRONIZATION ---
    def get_sync_status(self):
        return self.request("GET", "/api/sync/status")

    def trigger_offline_mirror(self):
        return self.request("POST", "/api/sync/mirror-to-sqlite")

    def trigger_delta_sync(self):
        return self.request("POST", "/api/sync/delta-to-sqlite")

    def upload_offline_transactions(self):
        return self.request("POST", "/api/sync/upload-offline-trxs")

    # --- SETTINGS & DATABASE MAINTENANCE ---
    def get_ppn_config(self):
        """
        ⚡ PPN-001 (FASE 3): tarif PPN efektif dari server.

        Sumber tunggal tarif bagi klien — dipakai layar kasir untuk menghitung
        total tagihan dan modul label rak untuk menampilkan harga yang benar-benar
        dibayar konsumen. Tarif tidak disimpan di station_config agar seluruh
        station selalu memakai tarif server yang sama.
        """
        return self.request("GET", "/api/settings/ppn", use_cache=True, cache_key="settings:ppn")

    def factory_reset_database(self, admin_password: str, include_sample_products: bool = True, reset_store_profile: bool = True, timeout: int = 900):
        res = self.request("POST", "/api/settings/factory-reset", data={
            "admin_password": admin_password,
            "include_sample_products": include_sample_products,
            "reset_store_profile": reset_store_profile
        }, timeout=timeout)
        if hasattr(self, "_cache"):
            self._cache.clear()
        return res

    # --- INTERACTIVE TELEGRAM BOT & OTP PAIRING ---
    def get_telegram_bot_config(self):
        return self.request("GET", "/api/settings/telegram/config")

    def save_telegram_bot_config(self, bot_token: str | None = None, is_enabled: bool = True, clear_token: bool = False):
        return self.request("PUT", "/api/settings/telegram/config", data={
            "bot_token": bot_token,
            "is_enabled": bool(is_enabled),
            "clear_token": bool(clear_token),
        })

    def get_telegram_bindings(self):
        return self.request("GET", "/api/settings/telegram/bindings")

    def generate_telegram_pair_code(self, user_id: int, can_view_hpp: bool = False):
        return self.request("POST", "/api/settings/telegram/pair-code", data={
            "user_id": int(user_id),
            "can_view_hpp": bool(can_view_hpp),
        })

    def toggle_telegram_binding(self, binding_id: int):
        return self.request("POST", f"/api/settings/telegram/bindings/{int(binding_id)}/toggle")

    # --- ACCOUNTS PAYABLE & ACCOUNTS RECEIVABLE (HUTANG & PIUTANG) ---
    def get_accounts_payable(self, store_id=None, supplier_id=None, status=None, is_overdue=None, start_date=None, end_date=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if supplier_id is not None: params["supplier_id"] = supplier_id
        if status: params["status"] = status
        if is_overdue is not None: params["is_overdue"] = is_overdue
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit: params["limit"] = limit
        return self.request("GET", "/api/accounting/payables", params=params)

    def get_accounts_payable_detail(self, payable_id: int):
        return self.request("GET", f"/api/accounting/payables/{payable_id}")

    def pay_accounts_payable_installment(self, payable_id: int, payload: dict):
        return self.request("POST", f"/api/accounting/payables/{payable_id}/installments", data=payload)

    def get_accounts_receivable(self, store_id=None, customer_id=None, status=None, is_overdue=None, start_date=None, end_date=None, q=None, page=None, limit=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if customer_id is not None: params["customer_id"] = customer_id
        if status: params["status"] = status
        if is_overdue is not None: params["is_overdue"] = is_overdue
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if q: params["q"] = q
        if page is not None: params["page"] = int(page)
        if limit: params["limit"] = limit
        return self.request("GET", "/api/accounting/receivables", params=params)

    def get_accounts_receivable_detail(self, receivable_id: int):
        return self.request("GET", f"/api/accounting/receivables/{receivable_id}")

    def pay_accounts_receivable_installment(self, receivable_id: int, payload: dict):
        return self.request("POST", f"/api/accounting/receivables/{receivable_id}/installments", data=payload)

    def get_accounting_summary(self, store_id=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        return self.request("GET", "/api/accounting/summary", params=params)

    # -------------------------------------------------------------------------
    # FIXED ASSETS (AKTIVA TETAP)
    # -------------------------------------------------------------------------
    def get_fixed_assets(self, page=1, limit=25, category=None, status=None, search=None, store_id=None):
        params = {"page": page, "limit": limit}
        if category: params["category"] = category
        if status: params["status"] = status
        if search: params["search"] = search
        if store_id is not None: params["store_id"] = store_id
        return self.request("GET", "/api/accounting/fixed-assets", params=params)

    def get_fixed_assets_summary(self, store_id=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        return self.request("GET", "/api/accounting/fixed-assets/summary", params=params)

    def create_fixed_asset(self, payload: dict):
        return self.request("POST", "/api/accounting/fixed-assets", data=payload)

    def update_fixed_asset(self, asset_id: int, payload: dict):
        return self.request("PUT", f"/api/accounting/fixed-assets/{asset_id}", data=payload)

    def delete_fixed_asset(self, asset_id: int):
        return self.request("DELETE", f"/api/accounting/fixed-assets/{asset_id}")

    def dispose_fixed_asset(self, asset_id: int, payload: dict):
        return self.request("POST", f"/api/accounting/fixed-assets/{asset_id}/dispose", data=payload)

    def post_fixed_assets_depreciation(self, year: int, month: int, store_id=None, create_journal=True):
        payload = {
            "year": year,
            "month": month,
            "store_id": store_id,
            "create_journal": create_journal
        }
        return self.request("POST", "/api/accounting/fixed-assets/depreciation/post", data=payload)

    def get_asset_opname_sessions(self, store_id=None, status_filter=None, limit=50):
        params = {"limit": limit}
        if store_id is not None: params["store_id"] = store_id
        if status_filter: params["status_filter"] = status_filter
        return self.request("GET", "/api/accounting/fixed-assets/opname/sessions", params=params)

    def get_active_asset_opname(self, store_id=None, session_id=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if session_id is not None: params["session_id"] = session_id
        return self.request("GET", "/api/accounting/fixed-assets/opname/active", params=params)

    def start_asset_opname(self, store_id=None, location_filter=None, category_filter=None, notes=""):
        return self.request("POST", "/api/accounting/fixed-assets/opname/start", data={
            "store_id": store_id,
            "location_filter": location_filter,
            "category_filter": category_filter,
            "notes": notes or None,
        })

    def get_asset_opname_detail(self, session_id: int, updated_after=None):
        params = {}
        if updated_after:
            params["updated_after"] = updated_after
        return self.request("GET", f"/api/accounting/fixed-assets/opname/{session_id}", params=params)

    def scan_asset_opname_item(self, session_id: int, payload: dict):
        return self.request("POST", f"/api/accounting/fixed-assets/opname/{session_id}/scan", data=payload)

    def finalize_asset_opname(self, session_id: int, auto_dispose_missing_damaged: bool = True, disposal_date=None, notes=None):
        return self.request("POST", f"/api/accounting/fixed-assets/opname/{session_id}/finalize", data={
            "auto_dispose_missing_damaged": auto_dispose_missing_damaged,
            "disposal_date": disposal_date,
            "notes": notes,
        })

    def cancel_asset_opname(self, session_id: int):
        return self.request("POST", f"/api/accounting/fixed-assets/opname/{session_id}/cancel")

    def get_tax_summary(self, store_id=None, start_date=None, end_date=None):
        """⚡ PPN-001 (FASE 4 & 5): Rekapitulasi PPN Keluaran & PPN Masukan (Netto Retur)"""
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        return self.request("GET", "/api/accounting/tax-summary", params=params)

    def get_tax_details(self, store_id=None, start_date=None, end_date=None, taxable_only=False):
        """⚡ PPN-002: Rincian transaksi faktur pajak keluaran, masukan, dan pembalikan retur"""
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if taxable_only: params["taxable_only"] = True
        return self.request("GET", "/api/accounting/tax-details", params=params)

    def export_efaktur_csv(self, store_id=None, start_date=None, end_date=None, doc_type="keluaran", format="json"):
        """⚡ PPN-003: Generator / ekspor data transaksi ke format impor standar e-Faktur DJP"""
        params = {"doc_type": doc_type, "format": format}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        return self.request("GET", "/api/accounting/efaktur/export-csv", params=params)

    # --- GENERAL LEDGER & FINANCIAL REPORTING (MILESTONE 3 & 4) ---
    def get_coa(self, is_active=None, account_type=None):
        params = {}
        if is_active is not None: params["is_active"] = is_active
        if account_type: params["account_type"] = account_type
        use_cache = not account_type
        cache_key = f"coa:active={is_active}" if use_cache else None
        return self.request("GET", "/api/financial/coa", params=params, use_cache=use_cache, cache_key=cache_key)

    def create_account(self, data: dict):
        res = self.request("POST", "/api/financial/coa", data=data)
        self.invalidate_cache_prefix("coa:")
        return res

    def update_account(self, account_id: int, data: dict):
        res = self.request("PUT", f"/api/financial/coa/{account_id}", data=data)
        self.invalidate_cache_prefix("coa:")
        return res

    def delete_account(self, account_id: int):
        res = self.request("DELETE", f"/api/financial/coa/{account_id}")
        self.invalidate_cache_prefix("coa:")
        return res

    def get_journal(self, store_id=None, start_date=None, end_date=None, source_type=None, search=None, page=1, limit=50):
        params = {"page": page, "limit": limit}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        if source_type: params["source_type"] = source_type
        if search: params["q"] = search
        return self.request("GET", "/api/financial/journal", params=params)

    def get_all_journal(self, store_id=None, start_date=None, end_date=None, source_type=None, search=None, chunk_size=500):
        all_items = []
        page = 1
        while True:
            res = self.get_journal(
                store_id=store_id,
                start_date=start_date,
                end_date=end_date,
                source_type=source_type,
                search=search,
                page=page,
                limit=chunk_size
            )
            if not res or not isinstance(res, dict):
                break
            items = res.get("items", [])
            all_items.extend(items)
            total_pages = res.get("total_pages", 1)
            if page >= total_pages or not items:
                break
            page += 1
        return all_items

    def get_journal_entry(self, identifier: str):
        return self.request("GET", f"/api/financial/journal/{identifier}")

    def create_manual_journal(self, data: dict):
        return self.request("POST", "/api/financial/journal", data=data)

    def get_trial_balance(self, store_id=None, as_of=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if as_of: params["as_of"] = str(as_of)
        return self.request("GET", "/api/financial/trial-balance", params=params)

    def get_opening_balance(self, store_id=None, year=None):
        params = {}
        if store_id is not None: params["store_id"] = store_id
        if year is not None: params["year"] = int(year)
        return self.request("GET", "/api/financial/opening-balance", params=params)

    def post_opening_balance(self, data: dict):
        return self.request("POST", "/api/financial/opening-balance", data=data)

    def get_balance_sheet(self, store_id=None, as_of=None, consolidated=False):
        params = {"consolidated": consolidated}
        if store_id is not None: params["store_id"] = store_id
        if as_of: params["as_of"] = str(as_of)
        return self.request("GET", "/api/financial/reports/balance-sheet", params=params)

    def get_income_statement(self, store_id=None, start_date=None, end_date=None, consolidated=False):
        params = {"consolidated": consolidated}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        return self.request("GET", "/api/financial/reports/income-statement", params=params)

    def get_equity_statement(self, store_id=None, year=None, consolidated=False):
        params = {"consolidated": consolidated}
        if store_id is not None: params["store_id"] = store_id
        if year is not None: params["year"] = int(year)
        return self.request("GET", "/api/financial/reports/equity", params=params)

    def get_cash_flow_statement(self, store_id=None, start_date=None, end_date=None, consolidated=False):
        params = {"consolidated": consolidated}
        if store_id is not None: params["store_id"] = store_id
        if start_date: params["start_date"] = str(start_date)
        if end_date: params["end_date"] = str(end_date)
        return self.request("GET", "/api/financial/reports/cash-flow", params=params)

    def get_financial_notes(self, store_id=None, year=None, consolidated=False):
        params = {"consolidated": consolidated}
        if store_id is not None: params["store_id"] = store_id
        if year is not None: params["year"] = int(year)
        return self.request("GET", "/api/financial/reports/notes", params=params)

    def recalculate_financial_journals(self, store_id=None, start_date=None, timeout=300):
        params = {}
        if store_id is not None:
            params["store_id"] = store_id
        if start_date:
            params["start_date"] = str(start_date)
        eff_timeout = 300 if timeout is None else timeout
        return self.request("POST", "/api/financial/recalculate", params=params, timeout=eff_timeout)

    # --- LICENSE & SERVER ACTIVATION ---
    def activate_license(self, app_code, install_date, user_name, phone, hwid, serial):
        """Kirim permintaan aktivasi resmi ke server lisensi backend."""
        payload = {
            "app_code": app_code,
            "install_date": install_date,
            "user_name": user_name,
            "phone": phone,
            "hwid": hwid,
            "serial": serial
        }
        return self.request("POST", "/api/license/activate", data=payload)

    def verify_license(self, app_code, hwid, serial, signature, user_name=None, phone=None, install_date=None):
        """Verifikasi validitas signature lisensi ke server backend."""
        payload = {
            "app_code": app_code,
            "hwid": hwid,
            "serial": serial,
            "signature": signature
        }
        if user_name: payload["user_name"] = user_name
        if phone: payload["phone"] = phone
        if install_date: payload["install_date"] = install_date
        return self.request("POST", "/api/license/verify", data=payload)

    # -------------------------------------------------------------------------
    # ABSENSI KARYAWAN & SCAN ID CARD QR CODE
    # -------------------------------------------------------------------------
    def scan_attendance(self, qr_code_or_id: str, store_id=None, notes=None):
        """Memproses scan ID Card QR Code Karyawan untuk Auto Clock-In / Clock-Out."""
        payload = {"qr_code_or_id": str(qr_code_or_id)}
        if store_id:
            payload["store_id"] = int(store_id)
        if notes:
            payload["notes"] = str(notes)
        return self.request("POST", "/api/attendance/scan", data=payload)

    def get_attendance_history(self, store_id=None, start_date=None, end_date=None, user_id=None, role_id=None, status=None, search=None, page=1, limit=25):
        """Mengambil riwayat absensi terpaginasi dengan filter lengkap."""
        params = {"page": page, "limit": limit}
        if store_id:
            params["store_id"] = store_id
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        if user_id:
            params["user_id"] = user_id
        if role_id:
            params["role_id"] = role_id
        if status:
            params["status"] = status
        if search:
            params["search"] = search
        return self.request("GET", "/api/attendance/history", params=params)

    def get_attendance_today_summary(self, store_id=None):
        """Mengambil ringkasan metrik kehadiran hari ini."""
        params = {}
        if store_id:
            params["store_id"] = store_id
        return self.request("GET", "/api/attendance/today-summary", params=params)

    # -------------------------------------------------------------------------
    # JADWAL KERJA & SHIFT ROSTER KARYAWAN
    # -------------------------------------------------------------------------
    def get_shift_presets(self):
        """Mengambil daftar template preset shift operasional."""
        return self.request("GET", "/api/attendance/shifts/presets")

    def get_schedules(self, store_id=None, start_date=None, end_date=None, user_id=None, shift_name=None, search=None, page=1, limit=50):
        """Mengambil daftar jadwal shift kerja karyawan terpaginasi."""
        params = {"page": page, "limit": limit}
        if store_id:
            params["store_id"] = store_id
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        if user_id:
            params["user_id"] = user_id
        if shift_name:
            params["shift_name"] = shift_name
        if search:
            params["search"] = search
        return self.request("GET", "/api/attendance/schedules", params=params)

    def create_batch_schedules(self, payload: dict):
        """Membuat jadwal kerja batch untuk banyak karyawan (menolak tanggal yang sudah tersetting)."""
        return self.request("POST", "/api/attendance/schedules", data=payload)

    def update_schedule(self, schedule_id: int, payload: dict):
        """Mengedit jadwal kerja karyawan yang sudah tersetting berdasarkan ID."""
        return self.request("PUT", f"/api/attendance/schedules/{schedule_id}", data=payload)

    def copy_schedules_week(self, source_start_date: str, target_start_date: str, store_id=None):
        """Menyalin jadwal 7 hari dari minggu sumber ke minggu tujuan."""
        payload = {
            "source_start_date": source_start_date,
            "target_start_date": target_start_date
        }
        if store_id:
            payload["store_id"] = int(store_id)
        return self.request("POST", "/api/attendance/schedules/copy-week", data=payload)

    def delete_schedule(self, schedule_id: int):
        """Menghapus jadwal kerja karyawan berdasarkan ID."""
        return self.request("DELETE", f"/api/attendance/schedules/{schedule_id}")

    def batch_delete_schedules(self, ids: list):
        """Menghapus banyak jadwal kerja terpilih sekaligus."""
        return self.request("POST", "/api/attendance/schedules/batch-delete", data=ids)

    def get_attendance_staff_options(self, include_photo: bool = False):
        """Lookup aman toko, bagian/role, & daftar staf untuk modul HRIS tanpa memerlukan settings_rbac."""
        return self.request(
            "GET",
            "/api/attendance/staff-options",
            params={"include_photo": "true" if include_photo else "false"},
        )

    def record_manual_attendance(self, payload: dict):
        """Pencatatan atau koreksi manual kehadiran karyawan oleh Supervisor / Admin."""
        return self.request("POST", "/api/attendance/manual", data=payload)

    def get_schedule_conflicts(self, start_date: str, end_date: str, store_id=None, days_of_week=None):
        params = {"start_date": start_date, "end_date": end_date}
        if store_id:
            params["store_id"] = store_id
        if days_of_week is not None:
            params["days_of_week"] = ",".join(str(d) for d in days_of_week)
        return self.request("GET", "/api/attendance/schedules/conflicts", params=params)

    # -------------------------------------------------------------------------
    # CUTI, IZIN, SAKIT & LEMBUR KARYAWAN (HRIS)
    # -------------------------------------------------------------------------
    def get_leaves(self, store_id=None, user_id=None, status=None, leave_type=None, start_date=None, end_date=None, search=None, page=1, limit=50):
        params = {"page": page, "limit": limit}
        if store_id: params["store_id"] = store_id
        if user_id: params["user_id"] = user_id
        if status and status != "Semua": params["status"] = status
        if leave_type and leave_type != "Semua": params["leave_type"] = leave_type
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        if search: params["search"] = search
        return self.request("GET", "/api/attendance/leaves", params=params)

    def get_leave_quota(self, user_id: int, year=None):
        params = {"year": year} if year else None
        return self.request("GET", f"/api/attendance/leaves/quota/{user_id}", params=params)

    def update_leave_quota(self, user_id: int, annual_leave_quota: int):
        return self.request("PUT", f"/api/attendance/leaves/quota/{user_id}", data={"annual_leave_quota": int(annual_leave_quota)})

    def create_leave(self, payload: dict):
        return self.request("POST", "/api/attendance/leaves", data=payload)

    def approve_leave(self, leave_id: int):
        return self.request("POST", f"/api/attendance/leaves/{leave_id}/approve")

    def reject_leave(self, leave_id: int, reason=None):
        return self.request("POST", f"/api/attendance/leaves/{leave_id}/reject", data={"rejection_reason": reason})

    def cancel_leave(self, leave_id: int):
        return self.request("POST", f"/api/attendance/leaves/{leave_id}/cancel")

    def get_overtimes(self, store_id=None, user_id=None, status=None, start_date=None, end_date=None, search=None, page=1, limit=50):
        params = {"page": page, "limit": limit}
        if store_id: params["store_id"] = store_id
        if user_id: params["user_id"] = user_id
        if status and status != "Semua": params["status"] = status
        if start_date: params["start_date"] = start_date
        if end_date: params["end_date"] = end_date
        if search: params["search"] = search
        return self.request("GET", "/api/attendance/overtimes", params=params)

    def create_overtime(self, payload: dict):
        return self.request("POST", "/api/attendance/overtimes", data=payload)

    def approve_overtime(self, ot_id: int):
        return self.request("POST", f"/api/attendance/overtimes/{ot_id}/approve")

    def reject_overtime(self, ot_id: int, reason=None):
        return self.request("POST", f"/api/attendance/overtimes/{ot_id}/reject", data={"rejection_reason": reason})


api_client = APIClient()

