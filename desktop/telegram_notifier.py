import threading
import requests
import json
import socket
from datetime import datetime
from desktop.config import client_config, save_client_config
from desktop.locale_id import get_now_wib, format_datetime_id, format_rupiah

# =============================================================================
# HARDCODED DEVELOPER TELEGRAM CREDENTIALS
# =============================================================================
DEFAULT_BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN_HERE"
DEV_CHAT_ID = "000000000"
DEV_USERNAME = "@rahmadsolikin"
DEV_ROLE_NAME = "Developer & System Administrator (Hardcoded)"

DEFAULT_RECIPIENTS = [
    {
        "id": 1,
        "chat_id": DEV_CHAT_ID,
        "name": "Developer & System Administrator",
        "username": DEV_USERNAME,
        "is_developer": True,
        "notify_activation": True,
        "notify_sales": True,
        "notify_eod": True,
        "notify_low_stock": True,
        "is_active": True
    }
]

def get_active_bot_token() -> str:
    """Mengembalikan Bot Token aktif dari konfigurasi atau default hardcoded."""
    return client_config.get("telegram_bot_token") or DEFAULT_BOT_TOKEN

def get_telegram_recipients() -> list:
    """Mengembalikan daftar penerima notifikasi Telegram (menjamin developer selalu ada)."""
    recipients = client_config.get("telegram_recipients")
    if not recipients or not isinstance(recipients, list):
        recipients = DEFAULT_RECIPIENTS.copy()
        client_config["telegram_recipients"] = recipients
        save_client_config(client_config)
    else:
        # Pastikan Developer selalu ada di baris pertama
        has_dev = any(str(r.get("chat_id")) == DEV_CHAT_ID for r in recipients)
        if not has_dev:
            recipients.insert(0, DEFAULT_RECIPIENTS[0].copy())
            client_config["telegram_recipients"] = recipients
            save_client_config(client_config)
    return recipients

def parse_telegram_error(error_obj, default_msg="Gagal terhubung ke Telegram") -> str:
    """Menerjemahkan pesan error teknis ke bahasa Indonesia yang jelas dan mudah dipahami."""
    err_str = str(error_obj)

    if "11001" in err_str or "getaddrinfo failed" in err_str or "NameResolutionError" in err_str:
        return (
            "Koneksi Internet atau DNS tidak dapat menjangkau server Telegram (api.telegram.org).\n\n"
            "Solusi:\n"
            "1. Pastikan komputer kasir terhubung ke internet (WiFi / LAN / Hotspot).\n"
            "2. Jika provider internet (ISP) membatasi akses Telegram, gunakan DNS 1.1.1.1 atau 8.8.8.8 di Windows."
        )
    elif "timed out" in err_str.lower() or "timeout" in err_str.lower():
        return "Koneksi ke server Telegram timeout (terlalu lambat). Periksa kestabilan jaringan internet Anda."
    elif "chat not found" in err_str.lower():
        return (
            "Chat ID tidak ditemukan oleh bot.\n\n"
            "Penyebab: Pemilik Chat ID belum pernah memulai percakapan dengan Bot.\n"
            "Solusi: Buka aplikasi Telegram, cari bot @TokokuLikin_Bot, lalu klik tombol 'START' (/start)."
        )
    elif "bot was blocked by the user" in err_str.lower():
        return "Bot telah diblokir oleh user di Telegram. Silakan Unblock bot @TokokuLikin_Bot untuk menerima notifikasi."
    elif "unauthorized" in err_str.lower() or "401" in err_str:
        return "Token Bot Telegram tidak valid atau telah dicabut oleh BotFather."

    return f"{default_msg}:\n{err_str}"

def test_telegram_bot_connection(token: str = None) -> tuple[bool, dict, str]:
    """
    Menguji konektivitas bot ke Telegram API via getMe.
    """
    bot_token = token or DEFAULT_BOT_TOKEN
    url = f"https://api.telegram.org/bot{bot_token}/getMe"

    try:
        resp = requests.get(url, timeout=7)
        data = resp.json()
        if data.get("ok"):
            return True, data.get("result", {}), "Koneksi bot berhasil."
        else:
            desc = data.get("description", "Error getMe")
            return False, {}, parse_telegram_error(desc)
    except Exception as e:
        return False, {}, parse_telegram_error(e, "Gagal menghubungi server Telegram")

def send_telegram_msg(message: str, chat_id: str = None, token: str = None, parse_mode: str = "HTML") -> tuple[bool, str]:
    """
    Mengirim pesan teks ke Telegram Chat ID menggunakan HTTP Bot API.
    """
    bot_token = token or DEFAULT_BOT_TOKEN
    target_id = chat_id or DEV_CHAT_ID
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": str(target_id).strip(),
        "text": message,
        "parse_mode": parse_mode
    }

    try:
        resp = requests.post(url, json=payload, timeout=7)
        res_data = resp.json()
        if res_data.get("ok"):
            return True, "Pesan Telegram berhasil terkirim."
        else:
            err_desc = res_data.get("description", "Gagal mengirim pesan Telegram")
            return False, parse_telegram_error(err_desc)
    except Exception as e:
        return False, parse_telegram_error(e, "Gagal menghubungi server Telegram")

def send_telegram_broadcast(message: str, filter_category: str = "notify_activation"):
    """
    Mengirim notifikasi secara background (asinkron) ke seluruh penerima yang mencentang kategori tersebut.
    """
    def _worker():
        recipients = get_telegram_recipients()
        bot_token = DEFAULT_BOT_TOKEN
        for r in recipients:
            if not r.get("is_active", True):
                continue
            if r.get(filter_category, True) or r.get("is_developer"):
                target_chat = r.get("chat_id")
                if target_chat:
                    try:
                        send_telegram_msg(message, chat_id=target_chat, token=bot_token)
                    except Exception:
                        pass

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

# -----------------------------------------------------------------------------
# SPECIFIC EVENT NOTIFICATION HELPERS
# -----------------------------------------------------------------------------
def send_activation_notification(store_name: str, hardware_id: str, hostname: str, license_key: str):
    """Notifikasi instan saat aplikasi berhasil diaktivasi."""
    time_str = format_datetime_id()
    msg = (
        "🔐 <b>NOTIFIKASI AKTIVASI APLIKASI POS (TOKOKU)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang / Toko</b> : {store_name}\n"
        f"💻 <b>Nama Komputer</b> : {hostname}\n"
        f"🆔 <b>Hardware ID</b>   : <code>{hardware_id}</code>\n"
        f"🔑 <b>Serial Lisensi</b> : <code>{license_key}</code>\n"
        f"⏱️ <b>Waktu Aktivasi</b> : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "✅ <i>Status: Lisensi Resmi Enterprise Terverifikasi & Aktif.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_activation")

def send_sale_notification(store_name: str, trx_no: str, cashier_name: str, total_amount: float, payment_method: str):
    """Notifikasi saat terjadi transaksi penjualan kasir."""
    time_str = format_datetime_id()
    total_str = format_rupiah(total_amount)
    msg = (
        "🛒 <b>TRANSAKSI PENJUALAN KASIR POS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>    : {store_name}\n"
        f"🧾 <b>No. Nota</b>  : <code>{trx_no}</code>\n"
        f"👤 <b>Kasir</b>     : {cashier_name}\n"
        f"💰 <b>Total</b>     : <b>{total_str}</b>\n"
        f"💳 <b>Metode</b>    : {payment_method}\n"
        f"⏱️ <b>Waktu</b>     : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━"
    )
    send_telegram_broadcast(msg, filter_category="notify_sales")

def send_eod_notification(store_name: str, closing_no: str, total_sales: float, total_trx: int, closing_date: str):
    """Notifikasi saat toko melakukan Tutup Hari (End of Day / Z-Report)."""
    sales_str = format_rupiah(total_sales)
    time_str = format_datetime_id()
    msg = (
        "📊 <b>LAPORAN TUTUP HARI / EOD (Z-REPORT)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>     : {store_name}\n"
        f"📑 <b>Closing No</b> : <code>{closing_no}</code>\n"
        f"📅 <b>Tanggal</b>    : {closing_date}\n"
        f"🧾 <b>Total Trx</b>  : {total_trx} Transaksi\n"
        f"💵 <b>Total Omset</b>: <b>{sales_str}</b>\n"
        f"⏱️ <b>Diproses</b>   : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔒 <i>Laporan kas hari ini telah dikunci (LOCKED).</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_eod")

def send_low_stock_notification(store_name: str, item_name: str, current_stock: int, min_stock: int):
    """Notifikasi peringatan stok barang menipis."""
    msg = (
        "⚠️ <b>ALERT: STOK PRODUK MENIPIS!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>   : {store_name}\n"
        f"📦 <b>Produk</b>   : <b>{item_name}</b>\n"
        f"📉 <b>Sisa Stok</b>: <b>{current_stock}</b> (Min: {min_stock})\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔔 <i>Harap segera lakukan pemesanan (PO) ke supplier.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_low_stock")
