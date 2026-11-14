import sys
import json
import os

from dotenv import load_dotenv

from desktop.secrets_store import load_encrypted_token

load_dotenv()

if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG_FILE = os.path.join(PROJECT_ROOT, "station_config.json")
SQLITE_DB_PATH = os.path.join(PROJECT_ROOT, "tokoku.db")

DEFAULT_CONFIG = {
    "server_url": "http://localhost:8000",
    "station_id": "POS-01",
    "register_no": "POS-01",
    "store_id": 1,
    "store_name": "TOKOKU - Cabang Utama Merdeka",
    "auto_print_receipt": True
}

def load_client_config():
    cfg = {**DEFAULT_CONFIG}
    has_legacy_token = False
    disk_cfg = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                disk_cfg = json.load(f)
                if "telegram_bot_token" in disk_cfg:
                    has_legacy_token = True
                for key in list(disk_cfg.keys()):
                    if key == "telegram_bot_token":
                        continue
                    cfg[key] = disk_cfg[key]
        except Exception:
            pass

        # 🛡️ Temuan 3: Bersihkan token Telegram plaintext warisan dari station_config.json jika masih ada di disk
        if has_legacy_token and disk_cfg:
            try:
                cleaned_disk = {k: v for k, v in disk_cfg.items() if k != "telegram_bot_token"}
                with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                    json.dump(cleaned_disk, f, indent=2)
                print("[SECURITY NOTICE] Token Telegram plaintext warisan berhasil dihapus dari station_config.json.")
            except Exception as scrub_err:
                print(f"[SECURITY NOTICE] Gagal membersihkan token warisan: {scrub_err}")
    if not cfg.get("telegram_bot_token"):
        token = load_encrypted_token()
        if token:
            cfg["telegram_bot_token"] = token

    # Penyelarasan identitas kasir station_id dan register_no (gemini.md Bab 5.3)
    station = cfg.get("station_id") or cfg.get("register_no") or "POS-01"
    cfg["station_id"] = station
    cfg["register_no"] = station
    return cfg

def save_client_config(config_dict) -> bool:
    try:
        # Sinkronkan kedua key station_id dan register_no saat konfigurasi station disimpan (gemini.md Bab 5.3)
        station = config_dict.get("station_id") or config_dict.get("register_no") or "POS-01"
        config_dict["station_id"] = station
        config_dict["register_no"] = station

        data = {k: v for k, v in config_dict.items() if k != "telegram_bot_token"}
        data["station_id"] = station
        data["register_no"] = station
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving station config: {e}")
        return False

def get_station_id(cfg=None) -> str:
    """Mengambil identifier station/register POS secara konsisten (gemini.md Bab 5.3)."""
    c = cfg if cfg is not None else client_config
    return str(c.get("station_id") or c.get("register_no") or "POS-01")

client_config = load_client_config()

# Diskon default tier member resmi sistem TOKOKU (sesuai CustomerTierEnum di app/models.py)
CUSTOMER_TIER_DISCOUNTS = {
    "REGULAR": 0.0,
    "SILVER": 0.0,     # Diskon eceran ditiadakan; keuntungan tier berlaku pada harga grosir bertingkat di Master Produk
    "GOLD": 0.0,
    "PLATINUM": 0.0,
}

# Standar perolehan poin belanja per tier member (Smart Hybrid: belanja per Rp X = 1 Poin)
DEFAULT_TIER_SPEND_PER_POINT = {
    "REGULAR": 10000.0,
    "SILVER": 5000.0,
    "GOLD": 2000.0,
    "PLATINUM": 1000.0,
}

def get_pricetag_member_discount_pct(customers=None) -> float:
    """
    Mengambil persentase diskon member untuk label harga rak (shelf price tag).
    MEMBER-001: diskon eceran member (Silver/Gold/Platinum) DITIADAKAN - manfaat tier
    hanya berlaku pada harga grosir bertingkat di Master Produk. Fungsi ini tetap
    menjadi satu-satunya sumber angka diskon label rak: 0.0 kecuali toko mengatur
    persentase khusus lewat konfigurasi aktif.
    Jika tidak ada data pelanggan sama sekali (customers kosong []), diskon adalah 0.0.
    """
    if customers is not None and len(customers) == 0:
        return 0.0

    # 1. Cek konfigurasi eksplisit jika toko mengatur persentase khusus label rak
    cfg_disc = client_config.get("pricetag_member_discount_percent")
    if cfg_disc is None:
        cfg_disc = client_config.get("member_discount_percent")
    if cfg_disc is not None:
        try:
            return float(cfg_disc)
        except (ValueError, TypeError):
            pass

    # 2. Cek tier standar yang dipilih untuk label rak (MEMBER-001: default 0.0%)
    target_tier = str(client_config.get("pricetag_member_tier", "SILVER")).strip().upper()
    return CUSTOMER_TIER_DISCOUNTS.get(target_tier, 0.0)


# =============================================================================
# ⚡ PPN-001: ATURAN HARGA BAYAR KONSUMEN (SUMBER TUNGGAL)
# =============================================================================
# products.sell_price di database adalah harga EKSLUSIF PPN. Setiap tempat yang
# menampilkan atau mencetak harga untuk konsumen — layar kasir, struk, preview
# label rak, cetak thermal ESC/POS, TSPL, dan lembar A4 — WAJIB memakai helper di
# bawah ini supaya tidak ada dua perhitungan yang bisa saling menyimpang
# (label rak menampilkan harga berbeda dari yang ditagih kasir).
def produk_kena_ppn(product) -> bool:
    """
    True bila produk ini kena PPN.

    Bila produk tidak dapat diresolusi (None) atau penanda is_taxable tidak
    tersedia, produk dianggap KENA PPN (konservatif) supaya harga yang ditampilkan
    tidak pernah lebih rendah daripada yang ditagih kasir.
    """
    if not isinstance(product, dict):
        return True
    val = product.get("is_taxable")
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip().lower() not in ("0", "false", "no", "tidak", "")
    return bool(val)


def hitung_harga_bayar(price, product=None, ppn_rate=0.0) -> float:
    """
    Konversi harga jual EKSKLUSIF PPN menjadi harga yang dibayar konsumen.

    - ppn_rate <= 0 (PPN nonaktif / tarif belum diketahui) -> harga apa adanya,
      sehingga perilaku tampilan IDENTIK dengan sebelum PPN diaktifkan.
    - Produk diketahui & is_taxable False (bebas PPN) -> harga apa adanya.
    - Selain itu -> round(price * (1 + rate/100), 2).

    Catatan urutan: diskon promo/member tetap dihitung dari harga eksklusif, lalu
    PPN ditambahkan SETELAH diskon (bukan sebelumnya). Helper ini tidak pernah
    mengubah data tersimpan.
    """
    try:
        nilai = float(price or 0.0)
    except (TypeError, ValueError):
        return 0.0
    try:
        rate = float(ppn_rate or 0.0)
    except (TypeError, ValueError):
        rate = 0.0
    if rate <= 0.0:
        return nilai
    if product is not None and not produk_kena_ppn(product):
        return nilai
    return round(nilai * (1.0 + rate / 100.0), 2)

