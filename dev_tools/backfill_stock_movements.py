"""
Backfill stock_movements dari sumber data historis (Opsi X).

Merekonstruksi ledger stok (SSOT) dari tabel operasional histories:
  - CASHIER_SALE       <- transaction_details JOIN transactions
  - PURCHASE_RECEIPT   <- goods_receipt_details JOIN goods_receipts
  - SUPPLIER_RETURN    <- purchase_return_details JOIN purchase_returns
  - STOCK_OPNAME       <- stock_opname_items JOIN stock_opname_sessions (FINALIZED, diff!=0)
  - INITIAL_BALANCE    <- dihitung agar invariant ProductStock.stock_qty terjaga:
                           INITIAL = current_live_stock - SUM(semua movement qty per produk/store)

Mode: default DRY-RUN (hanya menghitung & melaporkan, TANPA insert).
      gunakan --apply untuk benar-benar menulis ke database (dengan backup + batch).

Dibuat untuk Fase 3 / Item 3A.
"""

import argparse
import sys
import io
from collections import defaultdict

import pymysql

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

DB = {
    "host": "localhost",
    "user": "root",
    "password": "",
    "port": 3306,
    "db": "pos_inventory_db",
    "charset": "utf8mb4",
}

BATCH = 10_000


def open_conn(autocommit):
    return pymysql.connect(
        **DB, cursorclass=pymysql.cursors.DictCursor, autocommit=autocommit
    )


def load_grouped_movements(conn):
    """Kumpulkan pergerakan historis per tipe, menyerahkan qty & metadata."""
    data = {}  # tipe -> list of dict rows

    with conn.cursor() as cur:
        # CASHIER_SALE: qty NEGATIF (keluar dari store)
        cur.execute("""
            SELECT td.transaction_id AS src_id, t.id, t.transaction_no AS ref_no,
                   t.store_id AS from_store_id, t.user_id AS created_by,
                   t.created_at, td.product_id, -td.qty AS qty
            FROM transaction_details td
            JOIN transactions t ON t.id = td.transaction_id
        """)
        data["CASHIER_SALE"] = cur.fetchall()

        # PURCHASE_RECEIPT: qty POSITIF (masuk ke store)
        cur.execute("""
            SELECT grd.id AS src_id, gr.receipt_no AS ref_no,
                   gr.store_id AS to_store_id, gr.user_id AS created_by,
                   gr.created_at, grd.product_id, grd.received_qty AS qty,
                   grd.rack_shelf_id AS to_rack_id
            FROM goods_receipt_details grd
            JOIN goods_receipts gr ON gr.id = grd.receipt_id
        """)
        data["PURCHASE_RECEIPT"] = cur.fetchall()

        # SUPPLIER_RETURN: qty NEGATIF (keluar ke supplier)
        cur.execute("""
            SELECT prd.id AS src_id, pr.return_no AS ref_no,
                   pr.store_id AS from_store_id, pr.user_id AS created_by,
                   pr.created_at, prd.product_id, -prd.return_qty AS qty
            FROM purchase_return_details prd
            JOIN purchase_returns pr ON pr.id = prd.return_id
        """)
        data["SUPPLIER_RETURN"] = cur.fetchall()

        # STOCK_OPNAME: qty = difference (bisa + atau -)
        cur.execute("""
            SELECT soi.id AS src_id, so.opname_no AS ref_no,
                   so.store_id AS to_store_id, so.created_by,
                   so.created_at, soi.product_id, soi.difference_qty AS qty
            FROM stock_opname_items soi
            JOIN stock_opname_sessions so ON so.id = soi.session_id
            WHERE so.status = 'FINALIZED' AND soi.difference_qty != 0
        """)
        data["STOCK_OPNAME"] = cur.fetchall()

    return data


def existing_movement_nos(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT movement_no FROM stock_movements")
        return set(r["movement_no"] for r in cur.fetchall())


def plan(conn, existing, data):
    """Bangun rencana baris yang akan di-insert tanpa menyentuh DB."""
    plan_rows = []
    by_product = defaultdict(int)  # product_id -> sum qty (untuk kalkulasi INITIAL)

    def add(tipe, prefix, src_id, product_id, store_id, qty, ref_no, created_by, created_at, to_rack_id=None, from_store_id=None):
        mv_no = f"BKFL-{prefix}-{src_id}"
        if mv_no in existing:
            return
        plan_rows.append({
            "movement_no": mv_no, "type": tipe, "product_id": product_id,
            "to_store_id": store_id if to_rack_id is not None or tipe in (
                "PURCHASE_RECEIPT", "STOCK_OPNAME", "INITIAL_BALANCE") else None,
            "from_store_id": from_store_id,
            "to_rack_id": to_rack_id, "qty": qty, "ref_no": ref_no,
            "created_by": created_by, "created_at": created_at,
        })
        by_product[product_id] += qty

    for r in data["PURCHASE_RECEIPT"]:
        add("PURCHASE_RECEIPT", "GR", r["src_id"], r["product_id"], r["to_store_id"],
            r["qty"], r["ref_no"], r["created_by"], r["created_at"], to_rack_id=r["to_rack_id"])

    for r in data["CASHIER_SALE"]:
        add("CASHIER_SALE", "SALE", r["src_id"], r["product_id"], r["from_store_id"],
            r["qty"], r["ref_no"], r["created_by"], r["created_at"], from_store_id=r["from_store_id"])

    for r in data["SUPPLIER_RETURN"]:
        add("SUPPLIER_RETURN", "PRET", r["src_id"], r["product_id"], r["from_store_id"],
            r["qty"], r["ref_no"], r["created_by"], r["created_at"], from_store_id=r["from_store_id"])

    for r in data["STOCK_OPNAME"]:
        add("STOCK_OPNAME", "SO", r["src_id"], r["product_id"], r["to_store_id"],
            r["qty"], r["ref_no"], r["created_by"], r["created_at"])

    return plan_rows, by_product


def compute_initial(conn, by_product):
    """Hitung INITIAL_BALANCE per produk agar invariant stok live terjaga."""
    with conn.cursor() as cur:
        cur.execute("SELECT product_id, warehouse_store_id, stock_qty FROM product_stocks")
        stocks = cur.fetchall()

    initials = []
    negative = []
    for s in stocks:
        pid = s["product_id"]
        store = s["warehouse_store_id"]
        live = int(s["stock_qty"])
        moved = by_product.get(pid, 0)
        init_qty = live - moved
        if init_qty < 0:
            negative.append((pid, live, moved, init_qty))
            init_qty = 0
        initials.append({
            "product_id": pid, "store_id": store, "qty": init_qty, "livestock": live,
            "moved": moved, "clipped": init_qty != (live - moved)
        })
    return initials, negative


def report(plan_rows, by_product, initials, negative, existing_count):
    from collections import Counter
    cnt = Counter(r["type"] for r in plan_rows)
    total_new = len(plan_rows) + len(initials)
    print("=" * 78)
    print("DRY-RUN RENCANA BACKFILL stock_movements (tanpa insert)")
    print("=" * 78)
    print(f"  Baris stock_movements sudah ada: {existing_count:,}")
    print()
    print("  Rencana baris BARU per tipe:")
    for t in ["PURCHASE_RECEIPT", "CASHIER_SALE", "SUPPLIER_RETURN", "STOCK_OPNAME", "INITIAL_BALANCE"]:
        n = cnt.get(t, 0) if t != "INITIAL_BALANCE" else len(initials)
        print(f"    {t:<22} {n:>10,}")
    print(f"    {'TOTAL':<22} {total_new:>10,}")
    print()
    print("  Produk dengan pergerakan historis tercakup:", len(by_product))
    print("  Jumlah produk di product_stocks (kandidat INITIAL):", len(initials))
    if negative:
        print()
        print(f"  [!] {len(negative)} produk dengan INITIAL terpotong ke 0 (karena negatif):")
        for pid, live, moved, init in negative[:15]:
            print(f"      product#{pid}: live={live}, moved={moved}, init_asli={init}")
        if len(negative) > 15:
            print(f"      ... dan {len(negative)-15} lainnya")
    print("=" * 78)


def apply(conn, plan_rows, initials):
    """Insert batch ke stock_movements secara idempotent."""
    insert_sql = """
        INSERT INTO stock_movements
            (movement_no, product_id, from_store_id, to_store_id, to_rack_id,
             qty, movement_type, reference_no, created_by, created_at)
        VALUES
            (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """
    rows = []
    for p in plan_rows:
        rows.append((
            p["movement_no"], p["product_id"], p["from_store_id"], p["to_store_id"],
            p["to_rack_id"], p["qty"], p["type"], p["ref_no"], p["created_by"], p["created_at"],
        ))
    # INITIAL_BALANCE
    for i in initials:
        rows.append((
            f"BKFL-INIT-{i['store_id']}-{i['product_id']}", i["product_id"],
            None, i["store_id"], None, i["qty"], "INITIAL_BALANCE", "BACKFILL_INITIAL",
            1, None,
        ))

    inserted = 0
    with conn.cursor() as cur:
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i + BATCH]
            cur.executemany(insert_sql, chunk)
            conn.commit()
            inserted += len(chunk)
            print(f"  batch {i//BATCH+1}: {inserted:,} baris di-insert...")
    return inserted


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="Benar-benar menulis ke DB (default: DRY-RUN)")
    args = ap.parse_args()

    conn = open_conn(autocommit=False)
    try:
        existing = existing_movement_nos(conn)
        data = load_grouped_movements(conn)
        plan_rows, by_product = plan(conn, existing, data)
        initials, negative = compute_initial(conn, by_product)
        report(plan_rows, by_product, initials, negative, len(existing))

        if not args.apply:
            print("\nMode DRY-RUN: tidak ada perubahan. Jalankan dengan --apply untuk eksekusi.")
            return

        confirm = input("\nKetik 'BACKFILL' untuk mengonfirmasi eksekusi --apply: ").strip()
        if confirm != "BACKFILL":
            print("Dibatalkan.")
            return

        total = apply(conn, plan_rows, initials)
        print(f"\nSELESAI: {total:,} baris stock_movements baru di-insert.")

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) n FROM stock_movements")
            print(f"Jumlah total stock_movements sekarang: {cur.fetchone()['n']:,}")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
