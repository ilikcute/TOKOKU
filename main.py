import uuid
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError, OperationalError

from app.config import settings, _INSECURE_SECRET_KEYS
from app.database import engine, Base, SessionLocal, ensure_schema_migrations
from app.routers import (
    auth_router,
    store_router,
    terminal_router,
    product_router,
    customer_router,
    inventory_router,
    procurement_router,
    shift_router,
    pos_router,
    eod_router,
    dashboard_router,
    sync_router,
    settings_router,
    accounting_router,
    financial_router,
    license_router
)
from app.logger import setup_logging, get_logger, install_global_excepthook
import time

logger = setup_logging("tokoku.server")
install_global_excepthook(logger)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ⚡ SEC-003: JWT Production Secret Hardening
    # Fail-fast utama dilakukan saat import app.config (Settings.SECRET_KEY).
    # Ini pertahanan berlapis tambahan yang AKTIF SELALU (tidak bergantung pada
    # DEBUG) — kelalaian development (DEBUG=True tertinggal di produksi) tidak
    # boleh melumpuhkan proteksi keamanan dasar.
    if settings.SECRET_KEY in _INSECURE_SECRET_KEYS:
        raise RuntimeError("FATAL SECURITY CONFIGURATION: Insecure default SECRET_KEY in production environment!")

    # Startup: Pastikan Skema Tabel Terbentuk
    logger.info("Memeriksa skema tabel database...")
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()

    # Auto-seed akun default (admin/kasir/spv) jika database masih kosong
    try:
        from app.database import SessionLocal
        from app.models import User
        from app.seed_data import seed_initial_data
        _chk_db = SessionLocal()
        if _chk_db.query(User).first() is None:
            logger.info("Database baru terdeteksi (tabel user kosong). Melakukan seeding data awal toko & admin...")
            seed_initial_data(_chk_db, include_sample_products=False)
        _chk_db.close()
    except Exception as _seed_err:
        logger.warning(f"Auto-seed awal database: {_seed_err}")

    # Auto-Sync Master Data ke SQLite Lokal jika MySQL Aktif (dijalankan di background thread agar server langsung siap)
    if "mysql" in str(engine.url):
        try:
            import threading
            from app.sync_service import sync_mysql_to_sqlite_mirror
            logger.info("Menjalankan mirror sync otomatis Master Data ke SQLite lokal 'tokoku.db' di background thread...")
            threading.Thread(target=sync_mysql_to_sqlite_mirror, daemon=True, name="AutoSyncSQLiteMirror").start()
        except Exception as e:
            logger.warning(f"Auto-sync SQLite lokal: {e}")
    
    logger.info(f"=== {settings.APP_NAME} Siap Digunakan ===")
    yield

    logger.info("Mematikan server TOKOKU...")

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Backend Server POS Kasir & Inventori Retail Standar Enterprise dengan Multi-Station & Multi-Store.",
    lifespan=lifespan
)

# ⚡ SEC-004: CORS Configuration (Safe explicitly configured origins, allow_credentials=False for Bearer Auth)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# ⚡ SEC-004: Security Headers Middleware
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self' 'unsafe-inline' 'unsafe-eval' https: data: blob:; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://unpkg.com https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "img-src 'self' data: blob: https:; "
        "media-src 'self' blob:; "
        "connect-src 'self' *; "
        "frame-ancestors 'none';"
    )
    return response

# Request Logging Middleware: mencatat method, endpoint, status HTTP, durasi eksekusi
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start_time = time.time()
    req_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:10]}")
    method = request.method
    path = request.url.path

    response = await call_next(request)

    process_time = (time.time() - start_time) * 1000
    status_code = response.status_code

    log_msg = f"[{req_id}] {method} {path} -> HTTP {status_code} ({process_time:.1f}ms)"
    if status_code >= 500:
        logger.error(log_msg)
    elif status_code >= 400:
        logger.warning(log_msg)
    else:
        if path == "/api/health":
            logger.debug(log_msg)
        else:
            logger.info(log_msg)

    response.headers["X-Process-Time-Ms"] = f"{process_time:.1f}"
    return response



# ⚡ CODE-001: STANDARDIZED GLOBAL EXCEPTION HANDLERS
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    req_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:12]}")
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHENTICATED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "UNPROCESSABLE_ENTITY"
    }
    code = code_map.get(exc.status_code, f"HTTP_{exc.status_code}")
    
    return JSONResponse(
        status_code=exc.status_code,
        headers=exc.headers,
        content={
            "error": {
                "code": code,
                "message": str(exc.detail),
                "details": None,
                "request_id": req_id
            }
        }
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    req_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:12]}")
    err_messages = []
    for err in exc.errors():
        loc = " -> ".join([str(l) for l in err.get("loc", []) if l != "body"])
        msg = err.get("msg", "Invalid value")
        err_messages.append(f"{loc}: {msg}" if loc else msg)
    
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Data input tidak valid. Silakan periksa formulir.",
                "details": err_messages,
                "request_id": req_id
            }
        }
    )

@app.exception_handler(IntegrityError)
async def integrity_exception_handler(request: Request, exc: IntegrityError):
    req_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:12]}")
    logger.error(f"[{req_id}] Database IntegrityError: {exc}")
    
    return JSONResponse(
        status_code=409,
        content={
            "error": {
                "code": "DATABASE_INTEGRITY_CONFLICT",
                "message": "Konflik integritas database (duplikasi data atau pelanggaran referensi).",
                "details": None,
                "request_id": req_id
            }
        }
    )

@app.exception_handler(OperationalError)
async def operational_exception_handler(request: Request, exc: OperationalError):
    req_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:12]}")
    err_str = str(exc)
    if "1205" in err_str or "Lock wait timeout" in err_str:
        logger.warning(f"[{req_id}] Database Lock Conflict: {exc}")
        return JSONResponse(
            status_code=409,
            content={
                "error": {
                    "code": "DATABASE_LOCK_TIMEOUT",
                    "message": "Database sedang sibuk atau terkunci oleh transaksi/proses lain (Tutup Hari atau Pembukaan Shift lain sedang berlangsung). Silakan coba beberapa saat lagi.",
                    "details": None,
                    "request_id": req_id
                }
            }
        )
    logger.error(f"[{req_id}] Database OperationalError: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "DATABASE_OPERATIONAL_ERROR",
                "message": "Terjadi gangguan operasional pada database. Silakan periksa koneksi server database MySQL.",
                "details": None,
                "request_id": req_id
            }
        }
    )

@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    req_id = request.headers.get("X-Request-ID", f"req-{uuid.uuid4().hex[:12]}")
    logger.exception(f"[{req_id}] Unhandled Server Exception: {exc}")
    
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "Terjadi kesalahan internal pada server. Silakan hubungi administrator.",
                "details": None,
                "request_id": req_id
            }
        }
    )

# Registrasi Router API
app.include_router(auth_router.router)
app.include_router(store_router.router)
app.include_router(terminal_router.router)
app.include_router(product_router.router)
app.include_router(customer_router.router)
app.include_router(inventory_router.router)
app.include_router(procurement_router.router)
app.include_router(shift_router.router)
app.include_router(pos_router.router)
app.include_router(eod_router.router)
app.include_router(dashboard_router.router)
app.include_router(sync_router.router)
app.include_router(settings_router.router)
app.include_router(accounting_router.router)
app.include_router(financial_router.router)
app.include_router(license_router.router)


@app.get("/mobile/opname")
def mobile_opname_direct():
    import os
    from fastapi.responses import HTMLResponse
    template_path = os.path.join(os.path.dirname(__file__), "app", "templates", "mobile_opname.html")
    if os.path.exists(template_path):
        with open(template_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Template Mobile KKSO tidak ditemukan</h1>", status_code=404)

@app.get("/")
def root():
    return JSONResponse({
        "status": "Online",
        "app": settings.APP_NAME,
        "version": "1.0.0",
        "message": "TOKOKU POS & Inventory Backend Server is running.",
        "docs_url": "/docs"
    })

@app.get("/api/health")
def health_check():
    return {
        "status": "Healthy",
        "app": settings.APP_NAME,
        "database": str(engine.url).split("@")[-1] if "@" in str(engine.url) else "connected"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG
    )
