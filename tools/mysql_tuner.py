"""
Alat bantu hitung & rekomendasi tuning MySQL (my.ini) untuk server TOKOKU.
Read-only secara default; hanya menulis my.ini bila --apply-my-ini diberikan
(dengan backup otomatis). Tidak pernah mencetak password atau kredensial.
"""

from __future__ import annotations

import argparse
import ctypes
from datetime import datetime
import math
import os
import re
import shutil
import sys
import tempfile

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _ceil_128(mb: float) -> int:
    return max(128, int(math.ceil(mb / 128.0) * 128))


def _floor_128(mb: float) -> int:
    return max(128, int(math.floor(mb / 128.0) * 128))


def detect_total_ram_mb() -> int:
    """Deteksi RAM fisik total sistem dalam MB (Windows API / /proc/meminfo)."""
    if os.name == "nt":
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        ms = _MEMORYSTATUSEX()
        ms.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
            return int(ms.ullTotalPhys // (1024 * 1024))
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) // 1024
    except OSError:
        pass
    raise RuntimeError("Tidak dapat mendeteksi RAM sistem. Gunakan flag --ram-gb.")


def calculate_tuning(
    ram_mb: float,
    app_innodb_mb: float,
    total_innodb_mb: float,
    *,
    role: str = "shared",
    workers: int = 1,
    pool_size: int = 10,
    max_overflow: int = 20,
) -> dict:
    """Hitung rekomendasi parameter [mysqld] sesuai retail-db-performance (ketangguhan.md)."""
    if ram_mb <= 0:
        raise ValueError("ram_mb harus > 0")
    if role not in ("shared", "dedicated"):
        raise ValueError("role harus 'shared' atau 'dedicated'")

    eff_total = max(app_innodb_mb, total_innodb_mb)
    if role == "dedicated":
        # Server khusus DB: 50-70% RAM (ketangguhan.md)
        target = _floor_128(ram_mb * 0.60)
        cap = _floor_128(ram_mb * 0.70)
        bp_mb = max(512 if ram_mb >= 2048 else 256, min(cap, target))
    else:
        # Mesin gabungan (API + MySQL + POS): batasi 25-30% RAM agar GUI/OS tidak swapping
        pct_cap = 0.25 if ram_mb < 4096 else 0.30
        cap = _floor_128(ram_mb * pct_cap)
        min_floor = 256 if ram_mb < 4096 else 512
        working_target = max(min_floor, _ceil_128(app_innodb_mb * 2.0))
        total_need = _ceil_128(eff_total * 1.25)
        bp_mb = max(128, min(cap, max(working_target, total_need)))

    bp_instances = 1 if bp_mb < 1024 else min(8, bp_mb // 1024)
    tmp_mb = 64 if ram_mb >= 8192 else 32
    max_conn = max(151, int(((pool_size + max_overflow) * max(1, workers)) * 1.25) + 20)

    return {
        "innodb_buffer_pool_size": f"{bp_mb}M",
        "innodb_buffer_pool_size_mb": bp_mb,
        "innodb_buffer_pool_instances": bp_instances,
        "innodb_flush_log_at_trx_commit": 1,  # Wajib 1 agar transaksi tidak hilang saat listrik mati
        "slow_query_log": "ON",
        "long_query_time": 0.5,
        "max_connections": max_conn,
        "tmp_table_size": f"{tmp_mb}M",
        "max_heap_table_size": f"{tmp_mb}M",
    }


def collect_mysql_metrics(db_url: str | None = None) -> dict:
    """Baca variabel, status buffer pool, dan ukuran InnoDB secara read-only (tanpa password)."""
    from sqlalchemy import create_engine, text
    from app.config import settings

    eng = create_engine(db_url or settings.DATABASE_URL, pool_pre_ping=True)
    try:
        with eng.connect() as conn:
            row = conn.execute(text("""
                SELECT DATABASE(), @@version, @@basedir, @@innodb_buffer_pool_size,
                       @@innodb_buffer_pool_instances, @@innodb_flush_log_at_trx_commit,
                       @@slow_query_log, @@long_query_time, @@max_connections,
                       @@tmp_table_size, @@max_heap_table_size
            """)).fetchone()
            st = dict(conn.execute(text("""
                SHOW GLOBAL STATUS WHERE Variable_name IN (
                    'Innodb_buffer_pool_read_requests',
                    'Innodb_buffer_pool_reads',
                    'Innodb_buffer_pool_pages_total',
                    'Innodb_buffer_pool_pages_free',
                    'Max_used_connections',
                    'Slow_queries',
                    'Uptime'
                )
            """)).fetchall())
            schemas = conn.execute(text("""
                SELECT table_schema,
                       ROUND(SUM(data_length + index_length) / 1024 / 1024, 2) AS total_mb
                FROM information_schema.tables
                WHERE engine = 'InnoDB'
                GROUP BY table_schema
                ORDER BY total_mb DESC
            """)).fetchall()
    finally:
        eng.dispose()

    current_db = row[0] or ""
    schema_sizes = {r[0]: float(r[1] or 0.0) for r in schemas}
    app_mb = schema_sizes.get(current_db, 0.0)
    total_mb = sum(schema_sizes.values())
    orphan_verify = {k: v for k, v in schema_sizes.items() if k.startswith("tokoku_restore_verify_")}
    read_req = int(st.get("Innodb_buffer_pool_read_requests", 0) or 0)
    disk_reads = int(st.get("Innodb_buffer_pool_reads", 0) or 0)
    hit_ratio = (1.0 - (disk_reads / read_req)) * 100.0 if read_req > 0 else 100.0
    pages_tot = int(st.get("Innodb_buffer_pool_pages_total", 0) or 0)
    pages_free = int(st.get("Innodb_buffer_pool_pages_free", 0) or 0)
    used_pct = ((pages_tot - pages_free) / pages_tot) * 100.0 if pages_tot > 0 else 0.0

    return {
        "database": current_db,
        "version": row[1],
        "basedir": row[2] or "",
        "innodb_buffer_pool_size_mb": int((row[3] or 0) // (1024 * 1024)),
        "innodb_buffer_pool_instances": int(row[4] or 1),
        "innodb_flush_log_at_trx_commit": int(row[5] or 1),
        "slow_query_log": "ON" if str(row[6]) in ("1", "ON", "on") else "OFF",
        "long_query_time": float(row[7] or 0.0),
        "max_connections": int(row[8] or 151),
        "tmp_table_size_mb": int((row[9] or 0) // (1024 * 1024)),
        "max_heap_table_size_mb": int((row[10] or 0) // (1024 * 1024)),
        "buffer_pool_hit_ratio_pct": hit_ratio,
        "buffer_pool_used_pct": used_pct,
        "max_used_connections": int(st.get("Max_used_connections", 0) or 0),
        "slow_queries": int(st.get("Slow_queries", 0) or 0),
        "uptime_sec": int(st.get("Uptime", 0) or 0),
        "app_innodb_mb": app_mb,
        "total_innodb_mb": total_mb,
        "orphan_verify_schemas": orphan_verify,
    }


def format_mysqld_snippet(rec: dict) -> str:
    keys = (
        "innodb_buffer_pool_size",
        "innodb_buffer_pool_instances",
        "innodb_flush_log_at_trx_commit",
        "slow_query_log",
        "long_query_time",
        "max_connections",
        "tmp_table_size",
        "max_heap_table_size",
    )
    lines = ["[mysqld]"]
    for k in keys:
        lines.append(f"{k}={rec[k]}")
    return "\n".join(lines)


def patch_my_ini(my_ini_path: str, rec: dict) -> str:
    """Perbarui key di bagian [mysqld] dengan backup otomatis; kembalikan path backup."""
    if not os.path.isfile(my_ini_path):
        raise FileNotFoundError(f"File my.ini tidak ditemukan: {my_ini_path}")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{my_ini_path}.bak.{ts}"
    shutil.copy2(my_ini_path, backup_path)

    with open(my_ini_path, "rb") as f:
        raw_bytes = f.read()
    eol = "\r\n" if b"\r\n" in raw_bytes else "\n"
    # latin-1 adalah pemetaan 1-ke-1 (0x00-0xFF) agar byte non-ASCII (CP1252/UTF-8/BOM) tidak rusak
    raw_lines = raw_bytes.decode("latin-1").splitlines()

    target_keys = {
        k: str(rec[k])
        for k in (
            "innodb_buffer_pool_size",
            "innodb_buffer_pool_instances",
            "innodb_flush_log_at_trx_commit",
            "slow_query_log",
            "long_query_time",
            "max_connections",
            "tmp_table_size",
            "max_heap_table_size",
        )
    }

    in_mysqld = False
    found_section = False
    updated = set()
    insert_idx = None
    out_lines = []
    kv_re = re.compile(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$")

    for line in raw_lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_mysqld and insert_idx is None:
                insert_idx = len(out_lines)
            in_mysqld = stripped.lower() == "[mysqld]"
            if in_mysqld:
                found_section = True
            out_lines.append(line)
            continue

        if in_mysqld and not stripped.startswith(("#", ";")):
            m = kv_re.match(line)
            if m:
                norm_k = m.group(2).lower().replace("-", "_")
                if norm_k in target_keys:
                    out_lines.append(f"{m.group(1)}{norm_k}={target_keys[norm_k]}")
                    updated.add(norm_k)
                    continue
        out_lines.append(line)

    if not found_section:
        out_lines.extend(["", "[mysqld]"])
        insert_idx = len(out_lines)
    elif insert_idx is None:
        insert_idx = len(out_lines)

    missing_lines = [f"{k}={v}" for k, v in target_keys.items() if k not in updated]
    if missing_lines:
        out_lines[insert_idx:insert_idx] = missing_lines

    with open(my_ini_path, "wb") as f:
        f.write((eol.join(out_lines) + eol).encode("latin-1"))
    return backup_path


def _run_self_check() -> None:
    r4 = calculate_tuning(4096, 457.5, 500.0, role="shared")
    assert r4["innodb_buffer_pool_size_mb"] == 1024, r4
    assert r4["innodb_buffer_pool_instances"] == 1, r4
    assert r4["innodb_flush_log_at_trx_commit"] == 1
    assert r4["long_query_time"] == 0.5
    assert r4["tmp_table_size"] == "32M"

    r8 = calculate_tuning(8192, 457.5, 500.0, role="shared")
    assert r8["innodb_buffer_pool_size_mb"] == 1024, r8
    assert r8["tmp_table_size"] == "64M"

    r16d = calculate_tuning(16384, 457.5, 500.0, role="dedicated")
    assert r16d["innodb_buffer_pool_size_mb"] == 9728, r16d
    assert r16d["innodb_buffer_pool_instances"] == 8, r16d

    r32 = calculate_tuning(32768, 457.5, 5000.0, role="shared", workers=4, pool_size=10, max_overflow=20)
    assert r32["innodb_buffer_pool_size_mb"] == 6272, r32
    assert r32["max_connections"] == 170, r32

    with tempfile.TemporaryDirectory() as td:
        ini = os.path.join(td, "my.ini")
        with open(ini, "wb") as f:
            f.write(
                b"[client]\r\nport=3306\r\n\r\n[mysqld]\r\n"
                b"# komentar caf\xe9 \x93toko\x94\r\n"
                b'datadir="D:/data/\xc3\xa9"\r\n'
                b"long_query_time=2\r\ninnodb-buffer-pool-size=128M\r\n"
            )
        bak = patch_my_ini(ini, r8)
        assert os.path.isfile(bak)
        raw = open(ini, "rb").read()
        assert b"# komentar caf\xe9 \x93toko\x94\r\n" in raw
        assert b'datadir="D:/data/\xc3\xa9"\r\n' in raw
        assert b"long_query_time=0.5\r\n" in raw
        assert b"innodb_buffer_pool_size=1024M\r\n" in raw
        assert b"innodb_flush_log_at_trx_commit=1\r\n" in raw
        assert b"port=3306\r\n" in raw
    print("SELF-CHECK OK: 6/6 assertions passed.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Kalkulator & auditor tuning MySQL TOKOKU")
    parser.add_argument("--role", choices=("shared", "dedicated"), default="shared")
    parser.add_argument("--ram-gb", type=float, default=None, help="Override RAM GB untuk simulasi PC toko lain")
    parser.add_argument("--workers", type=int, default=1, help="Jumlah proses server API")
    parser.add_argument("--apply-my-ini", default=None, help="Path my.ini yang ingin diperbarui (backup otomatis)")
    parser.add_argument("--self-check", action="store_true", help="Jalankan verifikasi internal")
    args = parser.parse_args(argv)

    if args.self_check:
        _run_self_check()
        return 0

    from app.config import settings

    ram_mb = int(args.ram_gb * 1024) if args.ram_gb is not None else detect_total_ram_mb()
    m = collect_mysql_metrics()
    rec = calculate_tuning(
        ram_mb=ram_mb,
        app_innodb_mb=m["app_innodb_mb"],
        total_innodb_mb=m["total_innodb_mb"],
        role=args.role,
        workers=args.workers,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
    )

    print(f"=== TOKOKU MySQL Tuner ({args.role}) ===")
    print(f"RAM dipakai hitung : {ram_mb / 1024:.2f} GB ({ram_mb} MB)")
    print(f"MySQL              : {m['version']} | basedir: {m['basedir']}")
    print(f"DB aplikasi        : {m['database']} = {m['app_innodb_mb']:.2f} MB InnoDB")
    print(f"Total semua InnoDB : {m['total_innodb_mb']:.2f} MB")
    print(
        f"Buffer pool aktif  : {m['innodb_buffer_pool_size_mb']} MB "
        f"(used {m['buffer_pool_used_pct']:.1f}%, hit ratio {m['buffer_pool_hit_ratio_pct']:.2f}%)"
    )
    print(
        f"Koneksi aktif/maks : max_used={m['max_used_connections']} / max_connections={m['max_connections']} "
        f"(pool {settings.DB_POOL_SIZE}+{settings.DB_MAX_OVERFLOW} x {args.workers} worker)"
    )
    print(f"Slow query log     : {m['slow_query_log']} | long_query_time={m['long_query_time']}s | slow_queries={m['slow_queries']}")
    print(f"Flush log trx      : {m['innodb_flush_log_at_trx_commit']}")

    if m["orphan_verify_schemas"]:
        orphan_mb = sum(m["orphan_verify_schemas"].values())
        clean_rec = calculate_tuning(
            ram_mb=ram_mb,
            app_innodb_mb=m["app_innodb_mb"],
            total_innodb_mb=max(0.0, m["total_innodb_mb"] - orphan_mb),
            role=args.role,
            workers=args.workers,
            pool_size=settings.DB_POOL_SIZE,
            max_overflow=settings.DB_MAX_OVERFLOW,
        )
        print(f"\n[!] Terdeteksi skema uji yatim ({orphan_mb:.2f} MB): {m['orphan_verify_schemas']}")
        print(f"    Jika skema yatim itu dihapus, rekomendasi buffer pool turun ke: {clean_rec['innodb_buffer_pool_size']}")

    print("\n--- Rekomendasi blok [mysqld] ---")
    print(format_mysqld_snippet(rec))

    ini_hint = os.path.join(m["basedir"], "my.ini") if m["basedir"] else "<path>/my.ini"
    if args.apply_my_ini:
        backup_path = patch_my_ini(args.apply_my_ini, rec)
        print(f"\n[OK] my.ini diperbarui. Backup: {backup_path}")
        print(f"     Restart layanan MySQL agar perubahan aktif.")
        print(f"     Rollback: copy /Y \"{backup_path}\" \"{args.apply_my_ini}\" lalu restart MySQL.")
    else:
        print(f"\nMode read-only (tidak mengubah file). Untuk menerapkan dengan backup otomatis:")
        print(f'  python tools/mysql_tuner.py --role {args.role} --apply-my-ini "{ini_hint}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
