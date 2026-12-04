import re
from datetime import datetime, date
import bcrypt

# =============================================================================
# HELPER PARSERS & DATA CLEANERS
# =============================================================================

def clean_str(val, max_len: int = None) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    if max_len and len(s) > max_len:
        return s[:max_len]
    return s


def clean_decimal(val, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


def clean_int(val, default: int = 0) -> int:
    if val is None:
        return default
    try:
        return int(float(val))
    except (ValueError, TypeError):
        return default


def parse_legacy_datetime(date_val, time_val=None) -> datetime:
    """
    Mengurai tanggal & waktu legacy dengan aman, menangani nilai '0000-00-00', None, atau format tidak valid.
    """
    if not date_val:
        return datetime.now()

    date_str = str(date_val).strip()
    if date_str.startswith("0000-00-00") or date_str == "0000-00-00 00:00:00":
        return datetime.now()

    time_str = str(time_val).strip() if time_val else "00:00:00"
    if not time_str or time_str == "None":
        time_str = "00:00:00"

    # Jika date_val sudah berisi time (misal "2023-01-01 14:30:00")
    if " " in date_str:
        try:
            return datetime.strptime(date_str[:19], "%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

    # Gabungkan tanggal dan jam
    combined = f"{date_str[:10]} {time_str[:8]}"
    try:
        return datetime.strptime(combined, "%Y-%m-%d %H:%M:%S")
    except Exception:
        try:
            return datetime.strptime(date_str[:10], "%Y-%m-%d")
        except Exception:
            return datetime.now()


def hash_legacy_password(plain_pass: str) -> str:
    """
    Menghash password legacy menggunakan bcrypt standar (kompatibel dengan app/auth.py).
    """
    pwd = str(plain_pass).strip() if plain_pass else "123456"
    pw_bytes = pwd.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


UNIT_CANONICAL_MAP = {
    # Typos & variasi penulisan untuk PCS
    "PC": "PCS",
    "PS": "PCS",
    "PCD": "PCS",
    "PCA": "PCS",
    "CS": "PCS",
    "PCAS": "PCS",
    "OCS": "PCS",
    "PVS": "PCS",
    "PSC": "PCS",
    "PCSD": "PCS",
    "PCVS": "PCS",
    "PCSA": "PCS",
    "PCSP": "PCS",
    "PCS.": "PCS",
    "PCS / PACK": "PCS",
    "PCS/PACK": "PCS",
    "PCSSSSS": "PCS",
    "8888826016557": "PCS",
    "SATUAN": "PCS",
    
    # Standarisasi ejaan umum
    "PAK": "PACK",
    "RENCENG": "RENTENG",
    "RTG": "RENTENG",
}


def normalize_unit_code(unit_str: str) -> str:
    """
    Menstandarkan kode satuan: di-trim, uppercase, memetakan typo variasi (PCD, PS, PCA, CS, PCAS, dll)
    ke satuan baku standar (PCS, PACK, RENTENG, BOX, KARTON, DUS, SACHET, LEMBAR, PAKET).
    """
    if not unit_str:
        return "PCS"
    s = str(unit_str).strip().upper()
    s = re.sub(r"\s+", " ", s)
    if s in UNIT_CANONICAL_MAP:
        return UNIT_CANONICAL_MAP[s]
    if s.isdigit():
        return "PCS"
    cleaned = re.sub(r"[^A-Z]", "", s)
    if cleaned in UNIT_CANONICAL_MAP:
        return UNIT_CANONICAL_MAP[cleaned]
    if cleaned in ("PC", "PS", "PSC", "PCC", "PCS"):
        return "PCS"
    return s[:30] if s else "PCS"


def generate_unique_phone(phone_val: str, legacy_kd_plgn: str) -> str:
    """
    Memastikan nomor telepon customer tidak kosong atau melanggar UNIQUE constraint di customers.phone.
    """
    p = clean_str(phone_val, 30)
    # Hapus karakter non-digit kecuali tanda plus di awal
    p_clean = re.sub(r"[^\d+]", "", p)
    if len(p_clean) >= 6:
        return p_clean[:30]
    return f"0800-MIG-{clean_str(legacy_kd_plgn, 10)}"


# =============================================================================
# DEFINISI TABEL NON-FINAL / TEMPORARY (Untuk Tabel Arsip)
# =============================================================================
NON_FINAL_TABLES = [
    "t_beli_tmp",
    "t_kasir_tmp",
    "t_pending_1",
    "t_pending_2",
    "t_pending_3",
    "t_pending_tmp",
    "t_plgn_tmp"
]


# =============================================================================
# MASTER DATA MAPPINGS DEFINITION
# =============================================================================
MASTER_MAPPINGS = {
    "t_toko": {
        "target_table": "warehouses_stores",
        "description": "Toko Utama (Store/Warehouse)"
    },
    "t_kat": {
        "target_table": "categories",
        "pk_legacy": "kd_kat",
        "id_map_key": "categories",
        "description": "Kategori Produk"
    },
    "t_rak": {
        "target_table": "racks_shelves",
        "pk_legacy": "kd_rak",
        "id_map_key": "racks",
        "description": "Rak Display / Lokasi Barang"
    },
    "t_sup": {
        "target_table": "suppliers",
        "pk_legacy": "kd_sup",
        "id_map_key": "suppliers",
        "description": "Master Supplier"
    },
    "t_plgn": {
        "target_table": "customers",
        "pk_legacy": "kd_plgn",
        "id_map_key": "customers",
        "description": "Master Customer / Member"
    },
    "t_user": {
        "target_table": "users",
        "pk_legacy": "kd_user",
        "id_map_key": "users",
        "description": "Master User & Kasir"
    },
    "t_brg": {
        "target_table": "products",
        "pk_legacy": "kd_brg",
        "id_map_key": "products",
        "description": "Master Produk & Saldo Stok"
    }
}


# =============================================================================
# OPERATIONAL & TRANSACTION MAPPINGS DEFINITION
# =============================================================================
TRANSACTION_MAPPINGS = {
    "t_shift": {
        "target_table": "shift_logs",
        "pk_legacy": "kd_shift",
        "id_map_key": "shifts",
        "description": "Log Sesi Shift Kasir"
    },
    "t_jual": {
        "target_table": "transactions",
        "pk_legacy": "kd_jual",
        "id_map_key": "sales",
        "description": "Header Transaksi Penjualan Kasir"
    },
    "t_jual_detail": {
        "target_table": "transaction_details",
        "parent_key": "kd_jual",
        "description": "Item Detail Penjualan Kasir"
    },
    "t_beli": {
        "target_table": "purchase_orders & goods_receipts",
        "pk_legacy": "kd_beli",
        "id_map_key": "purchases",
        "description": "Pembelian Supplier (Auto PO + BPB/Goods Receipt)"
    },
    "t_beli_detail": {
        "target_table": "purchase_order_details & goods_receipt_details",
        "parent_key": "kd_beli",
        "description": "Item Detail Pembelian Supplier"
    },
    "t_rtr_beli": {
        "target_table": "purchase_returns",
        "pk_legacy": "kd_rtr_beli",
        "id_map_key": "purchase_returns",
        "description": "Header Retur Pembelian ke Supplier"
    },
    "t_rtr_beli_detail": {
        "target_table": "purchase_return_details",
        "parent_key": "kd_rtr_beli",
        "description": "Item Detail Retur Pembelian ke Supplier"
    },
    "t_rtr_jual": {
        "target_table": "transactions (Refunded) / Sales Return Log",
        "pk_legacy": "kd_rtr_jual",
        "description": "Header Retur Penjualan dari Konsumen"
    },
    "t_rtr_jual_detail": {
        "target_table": "transaction_details (Refunded Items)",
        "parent_key": "kd_rtr_jual",
        "description": "Item Detail Retur Penjualan"
    },
    "t_so": {
        "target_table": "stock_opname_sessions & stock_opname_items",
        "description": "Sesi dan Hasil Hitung Fisik Stock Opname"
    }
}
