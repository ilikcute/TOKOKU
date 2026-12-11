import logging
import os
import re
import html
import threading
from typing import Any
import requests

logger = logging.getLogger("tokoku.telegram.notifier")
from desktop.config import CONFIG_LOCK, client_config, save_client_config
from desktop.locale_id import format_datetime_id, format_rupiah

# =============================================================================
# DEVELOPER TELEGRAM CREDENTIALS (LOADED DYNAMICALLY / CONFIGURED VIA GUI)
# =============================================================================
_PLACEHOLDER_BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN_HERE"
DEFAULT_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", _PLACEHOLDER_BOT_TOKEN)
DEV_CHAT_ID = os.getenv("TELEGRAM_DEV_CHAT_ID", "000000000")
DEV_USERNAME = os.getenv("TELEGRAM_DEV_USERNAME", "@developer")
DEV_ROLE_NAME = "Developer & System Administrator"


def is_configured_bot_token(token: Any) -> bool:
    clean = str(token or "").strip()
    return bool(clean and clean != _PLACEHOLDER_BOT_TOKEN)

def redact_telegram_token(text: Any) -> str:
    """Menyensor pola token bot Telegram (dengan/tanpa prefiks 'bot') agar tidak bocor di UI atau log."""
    if not text:
        return ""
    return re.sub(r'(?:bot)?\d{6,15}:[A-Za-z0-9_-]{20,}', 'bot***', str(text))

def esc(val: Any) -> str:
    """Escape teks pengguna/sistem agar aman diinterpolasi ke format HTML Telegram."""
    if val is None:
        return ""
    return html.escape(str(val))

DEFAULT_RECIPIENTS = [
    {
        "id": 1,
        "chat_id": DEV_CHAT_ID,
        "name": "Developer & System Administrator",
        "username": DEV_USERNAME,
        "is_developer": True,
        "notify_activation": True,
        "notify_sales": True,
        "notify_shift_open": True,
        "notify_shift_close": True,
        "notify_eod": True,
        "notify_eom": True,
        "notify_goods_receipt": True,
        "notify_sales_return": True,
        "notify_purchase_return": True,
        "notify_low_stock": True,
        "notify_backup_restore": True,
        "is_active": True
    }
]

def get_active_bot_token() -> str:
    """Mengembalikan Bot Token aktif dari konfigurasi lokal atau environment."""
    with CONFIG_LOCK:
        return client_config.get("telegram_bot_token") or DEFAULT_BOT_TOKEN

def get_telegram_recipients() -> list:
    """Mengembalikan daftar penerima notifikasi Telegram."""
    with CONFIG_LOCK:
        recipients = client_config.get("telegram_recipients")
        dirty = False
        if recipients is None or not isinstance(recipients, list):
            recipients = [r.copy() for r in DEFAULT_RECIPIENTS]
            client_config["telegram_recipients"] = recipients
            dirty = True

        # Migrasi kompatibilitas: pastikan semua penerima memiliki key notify_backup_restore
        for r in recipients:
            if "notify_backup_restore" not in r:
                r["notify_backup_restore"] = True
                dirty = True

        if dirty:
            save_client_config(client_config)

        return [r.copy() if isinstance(r, dict) else r for r in recipients]

def parse_telegram_error(error_obj, default_msg="Gagal terhubung ke Telegram") -> str:
    """Menerjemahkan pesan error teknis ke bahasa Indonesia yang jelas dan aman dari kebocoran token."""
    err_str = redact_telegram_token(error_obj)
    err_lower = err_str.lower()

    if "expecting value" in err_lower or "line 1 column 1" in err_lower or "jsondecodeerror" in err_lower:
        return (
            "Respons dari server Telegram tidak valid atau kosong.\n\n"
            "Penyebab: Koneksi internet terputus saat menerima data atau akses diblokir oleh provider/firewall.\n"
            "Solusi: Periksa kestabilan koneksi internet kasir dan pastikan akses ke api.telegram.org tidak dibatasi."
        )
    elif "telegram_encryption_key" in err_lower:
        return (
            "Kunci keamanan enkripsi Telegram belum terpasang pada komputer kasir ini.\n\n"
            "Solusi: Hubungi administrator sistem untuk melengkapi konfigurasi kunci keamanan."
        )
    elif "11001" in err_str or "getaddrinfo failed" in err_str or "nameresolutionerror" in err_lower:
        return (
            "Koneksi Internet atau DNS tidak dapat menjangkau server Telegram (api.telegram.org).\n\n"
            "Solusi:\n"
            "1. Pastikan komputer kasir terhubung ke internet (WiFi / LAN / Hotspot).\n"
            "2. Jika provider internet (ISP) membatasi akses Telegram, gunakan DNS 1.1.1.1 atau 8.8.8.8 di Windows."
        )
    elif "timed out" in err_lower or "timeout" in err_lower:
        return "Koneksi ke server Telegram timeout (terlalu lambat). Periksa kestabilan jaringan internet Anda."
    elif "message is too long" in err_lower:
        return "Pesan Telegram terlalu panjang (> 4096 karakter) sehingga ditolak server Telegram."
    elif "can't parse entities" in err_lower:
        return "Format HTML pesan Telegram tidak valid (karakter khusus belum di-escape)."
    elif "chat not found" in err_lower or "user not found" in err_lower:
        return (
            "Chat ID tidak dapat ditemukan oleh Bot Telegram.\n\n"
            "Penyebab paling umum:\n"
            "  1. Pemilik Chat ID BELUM memulai percakapan dengan bot ini.\n"
            "  2. Chat ID yang dimasukkan salah/tidak valid.\n\n"
            "✅ Solusi: Buka aplikasi Telegram → cari bot berdasarkan username-nya → klik tombol 'START' atau kirim pesan /start\n"
            "Setelah itu, coba lagi Tes Kirim Pesan."
        )
    elif "bot was blocked by the user" in err_lower:
        return "Bot telah diblokir oleh user di Telegram. Silakan buka chat bot dan klik 'Unblock' untuk menerima notifikasi kembali."
    elif "unauthorized" in err_lower:
        return (
            "Token Bot Telegram tidak valid atau sudah dicabut.\n\n"
            "Solusi: Buka @BotFather di Telegram → pilih bot → klik 'API Token' → salin token baru ke field di atas."
        )

    return f"{default_msg}:\n{err_str}"

def test_telegram_bot_connection(token: str = None) -> tuple[bool, dict, str]:
    """
    Menguji konektivitas bot ke Telegram API via getMe.
    """
    bot_token = token or get_active_bot_token()
    if not is_configured_bot_token(bot_token):
        return False, {}, "Token Bot Telegram belum dikonfigurasi."
    url = f"https://api.telegram.org/bot{bot_token}/getMe"

    try:
        resp = requests.get(url, timeout=4)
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
    bot_token = token or get_active_bot_token()
    target_id = str(chat_id or DEV_CHAT_ID or "").strip()
    if not is_configured_bot_token(bot_token):
        return False, "Token Bot Telegram belum dikonfigurasi."
    if not target_id or target_id == "000000000":
        return False, "Chat ID tujuan belum dikonfigurasi."
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": str(target_id).strip(),
        "text": message,
        "parse_mode": parse_mode
    }

    try:
        resp = requests.post(url, json=payload, timeout=4)
        res_data = resp.json()
        if res_data.get("ok"):
            return True, "Pesan Telegram berhasil terkirim."
        else:
            err_desc = res_data.get("description", "Gagal mengirim pesan Telegram")
            return False, parse_telegram_error(err_desc)
    except Exception as e:
        return False, parse_telegram_error(e, "Gagal menghubungi server Telegram")

def send_telegram_broadcast(message: str, filter_category: str = "notify_activation", wait: bool = False):
    """
    ⚡ IO-003: Mengirim notifikasi secara background paralel menggunakan ThreadPoolExecutor.
    Jika wait=True (untuk skrip CLI/Task Scheduler), menunggu thread selesai sebelum keluar.
    """
    from concurrent.futures import ThreadPoolExecutor

    def _worker():
        recipients = get_telegram_recipients()
        bot_token = get_active_bot_token()  # Selalu pakai token yang aktif/tersimpan
        if not is_configured_bot_token(bot_token):
            return
        target_chats = []
        for r in recipients:
            if not r.get("is_active", True):
                continue
            if r.get(filter_category, True):
                tc = r.get("chat_id")
                if tc and str(tc).strip() != "000000000" and tc not in target_chats:
                    target_chats.append(tc)

        if not target_chats:
            return

        def _send(cid):
            try:
                ok, err_msg = send_telegram_msg(message, chat_id=cid, token=bot_token)
                if not ok:
                    logger.warning("Broadcast Telegram (%s) gagal ke chat_id=%s: %s", filter_category, cid, redact_telegram_token(err_msg))
            except Exception as exc:
                logger.warning("Broadcast Telegram (%s) error ke chat_id=%s: %s", filter_category, cid, redact_telegram_token(exc))

        with ThreadPoolExecutor(max_workers=min(len(target_chats), 5)) as executor:
            list(executor.map(_send, target_chats))

    thread = threading.Thread(target=_worker, daemon=not wait)
    thread.start()
    if wait:
        thread.join(timeout=15)

def _format_item_summary_lines(items: list, max_items: int = 6) -> str:
    """Format daftar item ringkasan yang rapi dan aman untuk Telegram HTML."""
    if not items:
        return "<i>(Tidak ada rincian item)</i>"
    lines = []
    for it in items[:max_items]:
        name = esc(it.get("name") or it.get("product_name") or "-")
        qty = esc(it.get("qty") or it.get("return_qty") or it.get("received_qty") or 0)
        unit = esc(it.get("unit") or "PCS")
        subtotal = it.get("subtotal") or 0
        sub_str = f" ({format_rupiah(subtotal)})" if subtotal else ""
        lines.append(f"• {name}: <b>{qty} {unit}</b>{sub_str}")
    if len(items) > max_items:
        lines.append(f"<i>... dan {len(items) - max_items} item lainnya</i>")
    return "\n".join(lines)

# -----------------------------------------------------------------------------
# SPECIFIC EVENT NOTIFICATION HELPERS
# -----------------------------------------------------------------------------
def send_activation_notification(store_name: str, hardware_id: str, hostname: str, license_key: str):
    """1. Notifikasi instan saat aplikasi berhasil diaktivasi (serial lisensi di-masking)."""
    time_str = format_datetime_id()
    raw_key = str(license_key or "").strip()
    license_key = f"****-{raw_key[-4:]}" if len(raw_key) > 4 else "****"
    msg = (
        "🔐 <b>NOTIFIKASI AKTIVASI APLIKASI POS (TOKOKU)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang / Toko</b> : {esc(store_name)}\n"
        f"💻 <b>Nama Komputer</b> : {esc(hostname)}\n"
        f"🆔 <b>Hardware ID</b>   : <code>{esc(hardware_id)}</code>\n"
        f"🔑 <b>Serial Lisensi</b> : <code>{esc(license_key)}</code>\n"
        f"⏱️ <b>Waktu Aktivasi</b> : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "✅ <i>Status: Lisensi Resmi Enterprise Terverifikasi & Aktif.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_activation")

def send_sale_notification(store_name: str, trx_no: str, cashier_name: str, total_amount: float, payment_method: str):
    """2. Notifikasi saat terjadi transaksi penjualan kasir."""
    time_str = format_datetime_id()
    total_str = format_rupiah(total_amount)
    msg = (
        "🛒 <b>TRANSAKSI PENJUALAN KASIR POS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>    : {esc(store_name)}\n"
        f"🧾 <b>No. Nota</b>  : <code>{esc(trx_no)}</code>\n"
        f"👤 <b>Kasir</b>     : <b>{esc(cashier_name)}</b>\n"
        f"💰 <b>Total</b>     : <b>{total_str}</b>\n"
        f"💳 <b>Metode</b>    : {esc(payment_method)}\n"
        f"⏱️ <b>Waktu</b>     : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━"
    )
    send_telegram_broadcast(msg, filter_category="notify_sales")

def send_shift_open_notification(store_name: str, shift_number: str, register_no: str, cashier_name: str, initial_float: float):
    """3. Notifikasi saat membuka sesi shift kasir baru."""
    time_str = format_datetime_id()
    float_str = format_rupiah(initial_float)
    msg = (
        "⏰ <b>BUKA SESI SHIFT KASIR BARU</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>     : {esc(store_name)}\n"
        f"🆔 <b>No. Shift</b>  : <code>{esc(shift_number)}</code> ({esc(register_no)})\n"
        f"👤 <b>Kasir Aktif</b>: <b>{esc(cashier_name)}</b>\n"
        f"💵 <b>Modal Awal</b> : <b>{float_str}</b>\n"
        f"⏱️ <b>Waktu Buka</b> : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🟢 <i>Sesi kasir aktif dan siap melayani transaksi pelanggan.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_shift_open")

def send_shift_close_notification(
    store_name: str, shift_number: str, register_no: str, cashier_name: str,
    start_time: str, end_time: str, total_trx: int, total_sales: float,
    actual_cash: float, expected_cash: float, cash_difference: float,
    cash_sales: float = 0, qris_sales: float = 0, edc_sales: float = 0
):
    """4. Notifikasi saat menutup sesi shift kasir (X-Report)."""
    sales_str = format_rupiah(total_sales)
    act_str = format_rupiah(actual_cash)
    exp_str = format_rupiah(expected_cash)

    if cash_difference == 0:
        diff_str = "Sesuai (Rp 0)"
    elif cash_difference > 0:
        diff_str = f"Lebih (+{format_rupiah(cash_difference)})"
    else:
        diff_str = f"Kurang (-{format_rupiah(abs(cash_difference))})"

    detail_sales_str = f"Tunai {format_rupiah(cash_sales)} | QRIS {format_rupiah(qris_sales)} | EDC {format_rupiah(edc_sales)}"

    msg = (
        "🔒 <b>TUTUP SESI SHIFT KASIR (X-REPORT)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>       : {esc(store_name)}\n"
        f"🆔 <b>No. Shift</b>    : <code>{esc(shift_number)}</code> ({esc(register_no)})\n"
        f"👤 <b>Kasir Aktif</b>  : <b>{esc(cashier_name)}</b>\n"
        f"⏱️ <b>Durasi Sesi</b>  : {esc(start_time)} s/d {esc(end_time)}\n"
        f"🧾 <b>Total Trx</b>    : {total_trx} Transaksi\n"
        f"💰 <b>Total Omset</b>  : <b>{sales_str}</b>\n"
        f"💵 <b>Fisik Kasir</b>  : {act_str} (Ekspektasi: {exp_str})\n"
        f"⚖️ <b>Selisih Kas</b>  : <b>{diff_str}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📋 <i>Rincian: {detail_sales_str}</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_shift_close")

def send_eod_notification(
    store_name: str, closing_no: str, closing_date: str, processed_by: str,
    total_sales: float, total_trx: int, total_shifts: int = 1,
    cash_sales: float = 0, non_cash_sales: float = 0
):
    """5. Notifikasi saat toko melakukan Tutup Hari (End of Day / Z-Report)."""
    sales_str = format_rupiah(total_sales)
    time_str = format_datetime_id()
    cash_str = format_rupiah(cash_sales)
    non_cash_str = format_rupiah(non_cash_sales)

    msg = (
        "📊 <b>LAPORAN TUTUP HARI / EOD (Z-REPORT)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>        : {esc(store_name)}\n"
        f"📑 <b>No. Closing</b>   : <code>{esc(closing_no)}</code>\n"
        f"📅 <b>Tanggal Buku</b>  : {esc(closing_date)}\n"
        f"👤 <b>Diproses Oleh</b> : <b>{esc(processed_by)}</b>\n"
        f"🧾 <b>Aktivitas</b>     : {total_trx} Transaksi ({total_shifts} Shift)\n"
        f"💰 <b>Total Omset</b>   : <b>{sales_str}</b>\n"
        f"💵 <b>Kas Masuk</b>     : {cash_str} (Non-Tunai: {non_cash_str})\n"
        f"⏱️ <b>Waktu Tutup</b>   : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔒 <i>Laporan transaksi hari ini telah dikunci (LOCKED).</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_eod")

def send_eom_notification(
    store_name: str, closing_no: str, period: str, processed_by: str,
    grand_total_sales: float, total_transactions: int, total_inventory_cost: float,
    total_days: int = 0, total_shifts: int = 0
):
    """6. Notifikasi saat toko melakukan Tutup Buku Bulanan (End of Month)."""
    sales_str = format_rupiah(grand_total_sales)
    inv_str = format_rupiah(total_inventory_cost)
    time_str = format_datetime_id()

    msg = (
        "📅 <b>LAPORAN TUTUP BUKU BULANAN (EOM)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>        : {esc(store_name)}\n"
        f"📑 <b>No. Closing EOM</b>: <code>{esc(closing_no)}</code>\n"
        f"🗓️ <b>Periode Bulan</b> : <b>{esc(period)}</b> ({total_days} Hari Aktif, {total_shifts} Shift)\n"
        f"👤 <b>Diproses Oleh</b> : <b>{esc(processed_by)}</b>\n"
        f"🧾 <b>Total Trx</b>     : {total_transactions:,} Transaksi\n"
        f"💰 <b>Grand Omset</b>   : <b>{sales_str}</b>\n"
        f"📦 <b>Nilai Persediaan</b>: <b>{inv_str}</b>\n"
        f"⏱️ <b>Waktu Proses</b>  : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🔒 <i>Laporan keuangan dan saldo persediaan bulan {esc(period)} telah diarsipkan & dikunci.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_eom")

def send_goods_receipt_notification(
    store_name: str, receipt_no: str, po_no: str, delivery_note: str,
    supplier_name: str, received_by: str, items_summary: list, total_amount: float = 0.0
):
    """7. Notifikasi saat penerimaan barang dari supplier (BPB / LPB)."""
    time_str = format_datetime_id()
    tot_str = format_rupiah(total_amount)
    total_qty = sum(it.get("qty") or it.get("received_qty") or 0 for it in items_summary)
    items_txt = _format_item_summary_lines(items_summary, max_items=6)

    msg = (
        "🚚 <b>PENERIMAAN BARANG SUPPLIER (BPB / LPB)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>       : {esc(store_name)}\n"
        f"📄 <b>No. BPB</b>      : <code>{esc(receipt_no)}</code>\n"
        f"📑 <b>Ref / PO</b>     : {esc(po_no)} (Surat Jalan: {esc(delivery_note)})\n"
        f"🏭 <b>Supplier</b>     : <b>{esc(supplier_name)}</b>\n"
        f"👤 <b>Penerima</b>     : <b>{esc(received_by)}</b>\n"
        f"📦 <b>Total Barang</b> : {len(items_summary)} SKU ({total_qty} Unit)\n"
        f"💰 <b>Total Nilai</b>  : <b>{tot_str}</b>\n"
        f"⏱️ <b>Waktu Terima</b> : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "📋 <b>Ringkasan Barang Masuk:</b>\n"
        f"{items_txt}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "✅ <i>Stok gudang telah diperbarui otomatis ke database.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_goods_receipt")

def send_purchase_return_notification(
    store_name: str, return_no: str, receipt_ref: str,
    supplier_name: str, processed_by: str, reason: str,
    items_summary: list, total_amount: float = 0.0
):
    """8. Notifikasi saat retur pembelian barang ke supplier."""
    time_str = format_datetime_id()
    tot_str = format_rupiah(total_amount)
    total_qty = sum(it.get("qty") or it.get("return_qty") or 0 for it in items_summary)
    items_txt = _format_item_summary_lines(items_summary, max_items=6)

    msg = (
        "📦 <b>RETUR PEMBELIAN KE SUPPLIER</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>       : {esc(store_name)}\n"
        f"📄 <b>No. Retur</b>    : <code>{esc(return_no)}</code>\n"
        f"📑 <b>Rujukan BPB</b>  : {esc(receipt_ref)}\n"
        f"🏭 <b>Supplier</b>     : <b>{esc(supplier_name)}</b>\n"
        f"👤 <b>Petugas</b>      : <b>{esc(processed_by)}</b>\n"
        f"⚠️ <b>Alasan Retur</b> : {esc(reason)}\n"
        f"📦 <b>Total Barang</b> : {len(items_summary)} SKU ({total_qty} Unit)\n"
        f"💰 <b>Total Retur</b>  : <b>{tot_str}</b>\n"
        f"⏱️ <b>Waktu Retur</b>  : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "📋 <b>Ringkasan Barang Diretur:</b>\n"
        f"{items_txt}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔄 <i>Saldo stok gudang telah dipotong sesuai kuantitas retur.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_purchase_return")

def send_sales_return_notification(
    store_name: str, return_no: str, trx_ref: str,
    customer_name: str, cashier_name: str, reason: str,
    items_summary: list, total_refund: float = 0.0
):
    """9. Notifikasi saat retur penjualan konsumen (Kasir Refund)."""
    time_str = format_datetime_id()
    refund_str = format_rupiah(total_refund)
    total_qty = sum(it.get("qty") or it.get("return_qty") or 0 for it in items_summary)
    items_txt = _format_item_summary_lines(items_summary, max_items=6)

    msg = (
        "↩️ <b>RETUR PENJUALAN KONSUMEN (REFUND)</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>       : {esc(store_name)}\n"
        f"🧾 <b>No. Retur</b>    : <code>{esc(return_no)}</code> (Nota: {esc(trx_ref)})\n"
        f"👤 <b>Kasir Aktif</b>  : <b>{esc(cashier_name)}</b>\n"
        f"👤 <b>Pelanggan</b>    : {esc(customer_name)}\n"
        f"⚠️ <b>Alasan Retur</b> : {esc(reason)}\n"
        f"📦 <b>Total Barang</b> : {len(items_summary)} SKU ({total_qty} Unit)\n"
        f"💵 <b>Total Refund</b> : <b>{refund_str}</b>\n"
        f"⏱️ <b>Waktu Retur</b>  : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "📋 <b>Ringkasan Barang Dikembalikan:</b>\n"
        f"{items_txt}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔄 <i>Pengembalian dana dicatat dan stok toko telah disesuaikan.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_sales_return")

def send_low_stock_notification(store_name: str, item_name: str, current_stock: int, min_stock: int):
    """10. Notifikasi peringatan stok barang menipis."""
    msg = (
        "⚠️ <b>ALERT: STOK PRODUK MENIPIS!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>   : {esc(store_name)}\n"
        f"📦 <b>Produk</b>   : <b>{esc(item_name)}</b>\n"
        f"📉 <b>Sisa Stok</b>: <b>{current_stock}</b> (Min: {min_stock})\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔔 <i>Harap segera lakukan pemesanan (PO) ke supplier.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_low_stock")

def send_backup_notification(backup_result: dict, wait: bool = False):
    """11. Notifikasi laporan hasil backup otomatis database TOKOKU."""
    status = backup_result.get("status", "UNKNOWN")
    time_str = format_datetime_id()
    icon = "✅" if status == "SUCCESS" else ("⚠️" if status == "PARTIAL" else "❌")

    my_info = backup_result.get("mysql") or {}
    sq_info = backup_result.get("sqlite") or {}
    my_status = my_info.get("status", "SKIPPED")
    sq_status = sq_info.get("status", "SKIPPED")
    my_file = my_info.get("backup_file", "-")
    sq_file = sq_info.get("backup_file", "-")
    my_error = my_info.get("error")
    sq_error = sq_info.get("error")

    extra_warnings = ""
    if my_status == "FAILED":
        clean_my_err = esc(redact_telegram_token(my_error or 'Koneksi database terputus.'))
        extra_warnings += f"\n\n🚨 <b>PERINGATAN MYSQL GAGAL:</b>\n<i>{clean_my_err}</i>\n👉 <i>Harap periksa apakah server Laragon / MySQL aktif dan lakukan backup manual!</i>"
    if sq_status == "FAILED":
        clean_sq_err = esc(redact_telegram_token(sq_error))
        extra_warnings += f"\n\n🚨 <b>PERINGATAN SQLITE GAGAL:</b>\n<i>{clean_sq_err}</i>"

    msg = (
        f"{icon} <b>LAPORAN BACKUP DATABASE OTOMATIS</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>Status Keseluruhan</b> : <b>{esc(status)}</b>\n"
        f"⏱️ <b>Waktu Eksekusi</b>     : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🐬 <b>MySQL Backup</b>      : <b>{esc(my_status)}</b>\n"
        f"📁 <i>File</i> : <code>{esc(my_file)}</code>\n\n"
        f"📦 <b>SQLite Backup</b>     : <b>{esc(sq_status)}</b>\n"
        f"📁 <i>File</i> : <code>{esc(sq_file)}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━"
        f"{extra_warnings}\n\n"
        "🛡️ <i>Sistem TOKOKU menjamin keamanan & integritas data operasional Anda.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_backup_restore", wait=wait)

def send_cash_movement_notification(
    store_name: str, shift_number: str, register_no: str, cashier_name: str,
    movement_type: str, amount: float, category: str = "",
    person_in_charge: str = "", voucher_no: str = "", notes: str = ""
):
    """12. Notifikasi saat terjadi pengeluaran beban operasional / penerimaan kas laci kasir."""
    time_str = format_datetime_id()
    amt_str = format_rupiah(amount)
    is_income = movement_type in ("OTHER_INCOME", "FLOAT_ADD")

    icon = "📥" if is_income else "💸"
    title = "PENERIMAAN KAS LAIN-LAIN (NON-POS)" if is_income else "PENGELUARAN BEBAN KAS LACI KASIR"
    type_label = "Pemasukan Kas (+)" if is_income else "Pengeluaran Kas (-)"
    party_label = "Diterima Dari" if is_income else "Dibayarkan Ke"

    v_line = f"📄 <b>No. Bukti</b>    : <code>{esc(voucher_no)}</code>\n" if voucher_no else ""
    cat_line = f"🏷️ <b>Kategori</b>     : <b>{esc(category)}</b>\n" if category else ""
    party_line = f"👤 <b>{party_label}</b>: <b>{esc(person_in_charge)}</b>\n" if person_in_charge else ""
    note_line = f"📝 <b>Catatan</b>      : <i>{esc(notes)}</i>\n" if notes else ""

    msg = (
        f"{icon} <b>{title}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🏢 <b>Cabang</b>       : {esc(store_name)}\n"
        f"{v_line}"
        f"🆔 <b>Shift/Stn</b>    : {esc(shift_number)} ({esc(register_no)})\n"
        f"👤 <b>Kasir Aktif</b>  : <b>{esc(cashier_name)}</b>\n"
        f"📊 <b>Jenis Mutasi</b> : {type_label}\n"
        f"{cat_line}"
        f"{party_line}"
        f"💰 <b>Nominal Uang</b> : <b>{amt_str}</b>\n"
        f"{note_line}"
        f"⏱️ <b>Waktu Catat</b>  : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        "ℹ️ <i>Saldo target kas di laci kasir telah disesuaikan secara real-time.</i>"
    )
    send_telegram_broadcast(msg, filter_category="notify_sales")

def send_restore_notification(
    status: str,
    target_file: str,
    db_type: str = "MYSQL",
    restored_by: str = "Administrator",
    tables_count: any = "-",
    products_count: any = "-",
    users_count: any = "-",
    safety_backup_file: str = None,
    error_message: str = None,
    wait: bool = False
):
    """13. Notifikasi penting saat proses Restore Database selesai dieksekusi (Sukses / Gagal)."""
    time_str = format_datetime_id()
    is_success = (str(status).upper() == "SUCCESS")
    icon = "✅" if is_success else "🚨"
    title = "RESTORE DATABASE BERHASIL LENGKAP" if is_success else "RESTORE DATABASE GAGAL / PERINGATAN"
    status_str = "100% SUKSES DITERAPKAN" if is_success else f"GAGAL / MASALAH ({esc(status)})"

    safety_str = f"<code>{esc(os.path.basename(safety_backup_file))}</code>" if safety_backup_file and safety_backup_file != "-" else "<i>(Dilewati / Tidak Ada)</i>"
    err_section = f"\n\n🚨 <b>DETAIL MASALAH:</b>\n<i>{esc(redact_telegram_token(error_message))}</i>" if error_message else ""

    stat_section = ""
    if is_success:
        stat_section = (
            f"📋 <b>Statistik Hasil Restore:</b>\n"
            f"• Tabel Terbentuk : <b>{esc(tables_count)}</b> tabel\n"
            f"• Total Produk    : <b>{esc(products_count)}</b> SKU\n"
            f"• Total Akun User : <b>{esc(users_count)}</b> akun\n"
            f"• Safety Net File : {safety_str}\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
        )

    msg = (
        f"{icon} <b>{title}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📊 <b>Status Restore</b> : <b>{status_str}</b>\n"
        f"📁 <b>File Backup</b>    : <code>{esc(os.path.basename(target_file))}</code>\n"
        f"🐬 <b>Tipe Database</b>  : <b>{esc(str(db_type).upper())}</b>\n"
        f"👤 <b>Otorisasi Admin</b>: <b>{esc(restored_by)}</b>\n"
        f"⏱️ <b>Waktu Eksekusi</b> : {time_str}\n"
        "━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{stat_section}"
        f"🛡️ <i>Sistem otomatis membuat Safety Net sebelum restore untuk proteksi Zero-Data-Loss.</i>"
        f"{err_section}"
    )
    send_telegram_broadcast(msg, filter_category="notify_backup_restore", wait=wait)

