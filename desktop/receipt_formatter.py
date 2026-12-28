import os
import re
import textwrap
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Any, List, Optional
from datetime import datetime

class ReceiptWidth:
    """Logical Character Width Profiles for POS Printers"""
    CHARS_58 = 32  # Standard 58mm printer logical layout width
    CHARS_80 = 48  # Standard 80mm printer logical layout width


def _dec(d: Dict[str, Any], key: str, default: Any = 0) -> Decimal:
    v = d.get(key)
    return Decimal(str(default if v is None else v))


def _flt(d: Dict[str, Any], key: str, default: float = 0.0) -> float:
    v = d.get(key)
    return float(default if v is None else v)


def _fmt_receipt_dt(val: Any) -> str:
    """Format timestamp struk ke standar Indonesia '24 Des 2026 09.50' (fallback string asli)."""
    text = str(val or "-").strip()
    if text in ("", "-"):
        return "-"
    try:
        from desktop.locale_id import format_date_id
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return f"{format_date_id(dt)} {dt.strftime('%H.%M')}"
    except Exception:
        return text


def _fmt_receipt_date(val: Any) -> str:
    """Format tanggal struk ke standar Indonesia '24 Des 2026' (fallback string asli)."""
    text = str(val or "-").strip()
    if text in ("", "-"):
        return "-"
    try:
        from desktop.locale_id import format_date_id
        return format_date_id(datetime.fromisoformat(text[:10]))
    except Exception:
        return text


def _int(d: Dict[str, Any], key: str, default: int = 0) -> int:
    v = d.get(key)
    return int(default if v is None else v)

def format_rupiah_decimal(val: Any, include_symbol: bool = True) -> str:
    """
    Format angka moneter Indonesia berbasis Decimal presisi tanpa IEEE-754 floating point drift.
    Menggunakan pembulatan ROUND_HALF_UP (0.5 dibulatkan ke atas).
    Contoh:
      Decimal("3500") -> "Rp 3.500" (atau "3.500" jika include_symbol=False)
      Decimal("3500.50") -> "Rp 3.500,50"
      Decimal("0") -> "Rp 0"
      Decimal("-3500") -> "-Rp 3.500"
    """
    if val is None:
        return "Rp 0" if include_symbol else "0"

    try:
        d = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return "Rp 0" if include_symbol else "0"

    is_negative = d < 0
    d_abs = abs(d)
    parts = str(d_abs).split(".")
    int_str = f"{int(parts[0]):,}".replace(",", ".")

    sym = "Rp " if include_symbol else ""
    if len(parts) > 1 and parts[1] != "00":
        formatted = f"{sym}{int_str},{parts[1]}"
    else:
        formatted = f"{sym}{int_str}"

    return f"-{formatted}" if is_negative else formatted

def wrap_text(text: str, width: int) -> List[str]:
    """Membungkus teks panjang ke beberapa baris tanpa memotong kata sembarangan"""
    if not text:
        return [""]
    words = text.split(" ")
    lines = []
    current_line = []
    current_len = 0

    for word in words:
        if not word:
            continue
        word_len = len(word)
        if current_len + word_len + (1 if current_line else 0) <= width:
            current_line.append(word)
            current_len += word_len + (1 if len(current_line) > 1 else 0)
        else:
            if current_line:
                lines.append(" ".join(current_line))
            # Jika kata itu sendiri lebih panjang dari width, potong paksa
            while len(word) > width:
                lines.append(word[:width])
                word = word[width:]
            current_line = [word]
            current_len = len(word)

    if current_line:
        lines.append(" ".join(current_line))
    return lines or [""]

def align_line(left: str, right: str, width: int) -> str:
    """Menggabungkan teks kiri dan kanan dengan spasi pengisi yang presisi"""
    left = str(left)
    right = str(right)
    space_needed = width - len(left) - len(right)
    if space_needed < 1:
        # Jika tidak muat dalam 1 baris, tempatkan left di atas dan right di baris bawah
        return f"{left}\n{' ' * (width - len(right))}{right}"
    return f"{left}{' ' * space_needed}{right}"

def center_line(text: str, width: int, fill: str = " ") -> str:
    """Memposisikan teks di tengah baris"""
    text = str(text)
    if len(text) >= width:
        return text[:width]
    total_fill = width - len(text)
    left_fill = total_fill // 2
    right_fill = total_fill - left_fill
    return f"{fill * left_fill}{text}{fill * right_fill}"

def format_receipt_line(left_text: str, right_text: str = "", max_width: int = 32, align: str = "left") -> str:
    """
    Memformat satu baris struk agar presisi secara matematis di Python dan 100% aman dari wrap.
    max_width: 32 untuk 58mm, 48 untuk 80mm.
    """
    left_text = str(left_text if left_text is not None else "").replace('\n', ' ').replace('\r', '')
    right_text = str(right_text if right_text is not None else "").replace('\n', ' ').replace('\r', '')

    if align == "center":
        combined = left_text
        if len(combined) > max_width:
            return combined[:max_width-3] + "..."
        return combined.center(max_width)

    elif align == "right":
        combined = left_text
        if len(combined) > max_width:
            return combined[-max_width:]
        return combined.rjust(max_width)

    else:  # align == "left"
        if not right_text:
            return left_text[:max_width].ljust(max_width)

        total_len = len(left_text) + len(right_text)
        if total_len >= max_width:
            available_for_left = max_width - len(right_text) - 1
            if available_for_left < 3:
                return right_text.rjust(max_width)
            return f"{left_text[:available_for_left]} {right_text}"
        else:
            spaces = " " * (max_width - total_len)
            return f"{left_text}{spaces}{right_text}"


def generate_receipt_string(data: dict, paper_size: str = "80mm", max_width: Optional[int] = None, template_config: Optional[dict] = None) -> str:
    """Wrapper kompatibilitas untuk merender struk penjualan lewat ReceiptFormatter (SSOT)."""
    if max_width is None:
        if template_config and template_config.get("col_width"):
            max_width = int(template_config["col_width"])
        else:
            max_width = ReceiptWidth.CHARS_58 if paper_size == "58mm" else ReceiptWidth.CHARS_80
    return ReceiptFormatter.format_sale_receipt(data, width=max_width, template=template_config)


class ReceiptFormatter:
    @staticmethod
    def format_sale_receipt(receipt_data: Dict[str, Any], width: Optional[int] = None, template: Optional[Dict[str, Any]] = None) -> str:
        """
        Memformat data struk penjualan menjadi format teks monospaced presisi
        yang 100% konsisten dengan template dan tampilan live preview nota.
        """
        from desktop.config import client_config
        if template is None:
            template = client_config.get("active_receipt_template") or {}

        if width is None:
            width = template.get("col_width") or (ReceiptWidth.CHARS_80 if template.get("paper_size") == "80mm" else ReceiptWidth.CHARS_58)

        lines = []
        sep_line = "=" * width
        dash_line = "-" * width

        # 1. Header Toko (SSOT: Prioritaskan data transaksi resmi > template > client_config)
        store_name = receipt_data.get("store_name") or template.get("store_name") or client_config.get("store_name") or "TOKOKU RETAIL"
        for chunk in textwrap.wrap(store_name, width=width):
            lines.append(chunk.center(width))

        addr = receipt_data.get("store_address") or template.get("header_address") or client_config.get("store_address")
        if addr:
            for chunk in textwrap.wrap(addr, width=width):
                lines.append(chunk.center(width))

        phone = receipt_data.get("store_phone") or template.get("header_phone") or client_config.get("store_phone")
        if phone:
            for chunk in textwrap.wrap(phone, width=width):
                lines.append(chunk.center(width))

        # ⚡ PPN-001 (FASE 3): NPWP toko — syarat struk untuk Pengusaha Kena Pajak.
        npwp = receipt_data.get("store_npwp") or template.get("header_npwp") or client_config.get("store_npwp")
        if npwp:
            for chunk in textwrap.wrap(f"NPWP: {npwp}", width=width):
                lines.append(chunk.center(width))

        lines.append(sep_line)

        # 2. Metadata Transaksi
        trx_no = receipt_data.get("transaction_no") or receipt_data.get("sale_number", "-")
        created_at = receipt_data.get("created_at")
        if isinstance(created_at, str) and "T" in created_at:
            created_at = created_at.replace("T", " ").split(".")[0]
        elif not created_at:
            created_at = datetime.now().strftime("%d/%m/%Y %H:%M WIB")

        cashier = receipt_data.get("cashier_name", "Kasir")
        customer = receipt_data.get("customer_name", "Umum")

        if template.get("show_trx_no", True):
            trx_str = str(trx_no)
            if 11 + len(trx_str) < width:
                lines.append(format_receipt_line("No. Nota  :", trx_str, max_width=width))
            elif 5 + len(trx_str) < width:
                lines.append(format_receipt_line("Nota:", trx_str, max_width=width))
            else:
                lines.append(format_receipt_line("No. Nota  :", "", max_width=width))
                lines.append(format_receipt_line(trx_str, "", max_width=width))
        if template.get("show_datetime", True):
            lines.append(format_receipt_line("Waktu     :", str(created_at), max_width=width))
        if template.get("show_cashier", True):
            lines.append(format_receipt_line("Kasir     :", str(cashier), max_width=width))
        if template.get("show_customer", True):
            lines.append(format_receipt_line("Pelanggan :", str(customer), max_width=width))
        lines.append(dash_line)

        # 3. Item List
        items = receipt_data.get("items", [])
        show_item_code = template.get("show_item_code", False)

        for it in items:
            name = (it.get("product_name") or it.get("name", "Item")).strip()
            code = (it.get("barcode") or it.get("product_code") or "").strip()
            qty = _dec(it, "qty", 1)
            sell_price = _dec(it, "sell_price", 0)
            discount = _dec(it, "discount_amount", 0)
            subtotal = _dec(it, "subtotal", (qty * sell_price) - discount)

            if show_item_code and code:
                full_header = f"[{code}] {name}"
                if len(full_header) <= width:
                    lines.append(format_receipt_line(full_header, max_width=width))
                else:
                    lines.append(format_receipt_line(f"[{code}]", max_width=width))
                    for w_line in (textwrap.wrap(name, width=width) or [name[:width]]):
                        lines.append(format_receipt_line(w_line, max_width=width))
            else:
                for w_line in (textwrap.wrap(name, width=width) or [name[:width]]):
                    lines.append(format_receipt_line(w_line, max_width=width))

            qty_str = f"  {qty:g} x {format_rupiah_decimal(sell_price, include_symbol=False)}"
            tot_str = format_rupiah_decimal(subtotal, include_symbol=False)
            lines.append(format_receipt_line(qty_str, tot_str, max_width=width))

            if template.get("show_item_discount", True) and discount > 0:
                disc_str = format_rupiah_decimal(-abs(discount))
                lines.append(format_receipt_line("  (Diskon)", disc_str, max_width=width))

            # Informasi diskon harga grosir bertingkat (Member Tier Wholesale)
            promo_tag_str = str(it.get("promo_tag") or "").strip()
            is_wholesale = bool(it.get("is_wholesale") or "grosir" in promo_tag_str.lower())
            normal_price = Decimal(str(it.get("normal_price") or 0))
            tier_savings = (normal_price - sell_price) * qty if normal_price > sell_price else Decimal("0")

            if is_wholesale or tier_savings > 0:
                tier_label = "Grosir"
                for t_name in ("Platinum", "Gold", "Silver"):
                    if t_name.lower() in promo_tag_str.lower():
                        tier_label = f"Grosir {t_name}"
                        break
                left_lbl = f"  [{tier_label}]"
                if tier_savings > 0:
                    sav_txt = f"Hemat {format_rupiah_decimal(tier_savings, include_symbol=False)}"
                    lines.append(format_receipt_line(left_lbl, sav_txt, max_width=width))
                else:
                    lines.append(format_receipt_line(left_lbl, "Harga Khusus", max_width=width))

        lines.append(dash_line)

        # 4. Totals & Payment Breakdown
        subtotal_val = Decimal(str(receipt_data.get("subtotal") or 0))
        total_discount = Decimal(str(receipt_data.get("discount_promo") or receipt_data.get("total_discount") or 0))
        total_tier_savings = Decimal(str(receipt_data.get("total_tier_savings") or 0))
        if total_tier_savings <= 0:
            for it in items:
                norm_p = Decimal(str(it.get("normal_price") or 0))
                sell_p = Decimal(str(it.get("sell_price") or 0))
                q_val = Decimal(str(it.get("qty") or 1))
                if norm_p > sell_p and (it.get("is_wholesale") or "grosir" in str(it.get("promo_tag", "")).lower()):
                    total_tier_savings += (norm_p - sell_p) * q_val
        tax_val = Decimal(str(receipt_data.get("tax") or 0))
        # ⚡ PPN-001 (FASE 3): DPP = dasar pengenaan pajak, dan porsi PPN yang
        # berasal dari barang hadiah (pemberian cuma-cuma) ditampilkan terpisah
        # agar pembeli paham mengapa ada pajak atas barang yang "gratis".
        dpp_val = Decimal(str(receipt_data.get("dpp") or 0))
        tax_reward_val = Decimal(str(receipt_data.get("tax_on_rewards") or 0))
        grand_total = Decimal(str(receipt_data.get("grand_total") or receipt_data.get("final_amount") or 0))
        pay_amount = Decimal(str(receipt_data.get("pay_amount") or grand_total))
        change_amount = Decimal(str(receipt_data.get("change_amount") or 0))
        payment_method = receipt_data.get("payment_method", "CASH")

        price_includes_tax = receipt_data.get("price_includes_tax")
        if price_includes_tax is None:
            price_includes_tax = os.getenv("PRICE_INCLUDES_TAX", "false").lower() in ("true", "1", "yes")

        def _format_row(label, val_dec, is_minus=False):
            if is_minus:
                val_txt = format_rupiah_decimal(-abs(Decimal(str(val_dec or 0))))
            else:
                val_txt = format_rupiah_decimal(Decimal(str(val_dec or 0)))
            return format_receipt_line(label, val_txt, max_width=width)

        if price_includes_tax:
            # ⚡ Ritel Modern (Indomaret / Alfamart Style - Tax Inclusive):
            # Harga produk di rak sudah mencakup PPN.
            # Struk menampilkan TOTAL AKHIR bulat, pembayaran, hemat diskon,
            # serta ringkasan PPN fiskal di bawah pembayaran.
            lines.append(sep_line)
            lines.append(_format_row("TOTAL AKHIR", grand_total))
            lines.append(sep_line)

            # Payments
            pm_upper = payment_method.upper().strip()
            is_non_tunai = any(kw in pm_upper for kw in ("NON TUNAI", "NON-TUNAI", "CASHLESS", "QRIS", "DEBIT", "EDC", "TRANSFER", "POINT"))
            is_cash = not is_non_tunai and ("CASH" in pm_upper or "TUNAI" in pm_upper)
            if is_cash:
                pay_label = "Bayar Tunai"
            elif pm_upper == "POINT":
                pay_label = "Bayar Poin Member"
            elif pm_upper in ("NON TUNAI", "NON-TUNAI", "CASHLESS", ""):
                pay_label = "NON TUNAI"
            else:
                pay_label = f"NON TUNAI ({payment_method})"

            split_payments = receipt_data.get("split_payments") or []
            if split_payments:
                lines.append(format_receipt_line("Pembayaran : SPLIT BILL", "", max_width=width))
                for sp in split_payments:
                    sp_m = str(sp.get("payment_method", "-")).upper()
                    sp_val = Decimal(str(sp.get("pay_amount") or sp.get("amount") or 0))
                    lines.append(_format_row(f"  - {sp_m}", sp_val))
                    if sp.get("reference_no"):
                        lines.append(format_receipt_line(f"    Ref {sp_m}:", str(sp["reference_no"]), max_width=width))
                lines.append(_format_row("Total Bayar", pay_amount))
            else:
                lines.append(_format_row(pay_label, pay_amount))
                ref_no = receipt_data.get("reference_no")
                if ref_no:
                    ref_lbl = "RRN QRIS  :" if "QRIS" in pm_upper else "No. Ref   :"
                    lines.append(format_receipt_line(ref_lbl, str(ref_no), max_width=width))
            if is_cash or change_amount > 0 or split_payments:
                lines.append(_format_row("Kembalian", change_amount))

            if total_discount > 0:
                lines.append(_format_row("ANDA HEMAT", total_discount))
            if total_tier_savings > 0:
                lines.append(_format_row("HEMAT GROSIR", total_tier_savings))

            if tax_val > 0 or dpp_val > 0:
                dpp_fmt = format_rupiah_decimal(dpp_val, include_symbol=False)
                tax_fmt = format_rupiah_decimal(tax_val, include_symbol=False)
                tax_info = f"DPP= {dpp_fmt} PPN= {tax_fmt}"
                ppn_prefix = "PPN       : " if width >= 38 else "PPN : "
                if len(f"{ppn_prefix}{tax_info}") <= width:
                    lines.append(f"{ppn_prefix}{tax_info}")
                else:
                    lines.append(format_receipt_line("PPN (DPP)", f"DPP= {dpp_fmt}", max_width=width))
                    lines.append(format_receipt_line("PPN", f"PPN= {tax_fmt}", max_width=width))

                # Harga Jual katalog kotor (Gross Tax Base) hanya dicetak bila ada penyesuaian voucher/diskon
                gross_dpp_val = Decimal(str(receipt_data.get("gross_dpp") or 0))
                if total_discount > 0 and gross_dpp_val > dpp_val:
                    gross_dpp_fmt = format_rupiah_decimal(gross_dpp_val, include_symbol=False)
                    lines.append(f"HARGA JUAL : {gross_dpp_fmt}")

                if tax_reward_val > 0:
                    lines.append(format_receipt_line("  termasuk PPN hadiah", format_rupiah_decimal(tax_reward_val), max_width=width))

            lines.append(dash_line)
        else:
            # Mode Konvensional (Tax Exclusive):
            lines.append(_format_row("Subtotal", subtotal_val))
            if total_discount > 0:
                lines.append(_format_row("Total Diskon", total_discount, is_minus=True))
            if tax_val > 0:
                if dpp_val > 0:
                    lines.append(_format_row("DPP (Sebelum PPN)", dpp_val))
                lines.append(_format_row("PPN / Pajak", tax_val))
                if tax_reward_val > 0:
                    lines.append(_format_row("  termasuk PPN hadiah", tax_reward_val))
            lines.append(sep_line)
            lines.append(_format_row("TOTAL AKHIR", grand_total))
            lines.append(sep_line)

            # Payments
            split_payments = receipt_data.get("split_payments") or []
            lines.append(format_receipt_line(f"Pembayaran : {payment_method}", "", max_width=width))
            if split_payments:
                for sp in split_payments:
                    sp_m = str(sp.get("payment_method", "-")).upper()
                    sp_val = Decimal(str(sp.get("pay_amount") or sp.get("amount") or 0))
                    lines.append(_format_row(f"  - {sp_m}", sp_val))
                    if sp.get("reference_no"):
                        lines.append(format_receipt_line(f"    Ref {sp_m}:", str(sp["reference_no"]), max_width=width))
                lines.append(_format_row("Total Bayar", pay_amount))
            else:
                pay_label = "Bayar Tunai" if "CASH" in payment_method.upper() or "TUNAI" in payment_method.upper() else ("Bayar Poin Member" if payment_method.upper() == "POINT" else f"Bayar ({payment_method})")
                lines.append(_format_row(pay_label, pay_amount))
                ref_no = receipt_data.get("reference_no")
                if ref_no:
                    ref_lbl = "RRN QRIS  :" if "QRIS" in payment_method.upper() else "No. Ref   :"
                    lines.append(format_receipt_line(ref_lbl, str(ref_no), max_width=width))
            lines.append(_format_row("Kembalian", change_amount))
            if total_tier_savings > 0:
                lines.append(_format_row("HEMAT GROSIR", total_tier_savings))
            lines.append(dash_line)

        # 4b. Loyalty Points Pelanggan (jika member memakai, mendapatkan, atau memiliki saldo poin)
        points_earned = int(receipt_data.get("points_earned") or 0)
        points_redeemed = int(receipt_data.get("points_redeemed") or 0)
        points_balance = int(receipt_data.get("points_balance") or 0)
        if points_earned > 0 or points_redeemed > 0 or points_balance > 0:
            if points_redeemed > 0:
                lines.append(format_receipt_line("Poin Digunakan", f"-{points_redeemed} Poin", max_width=width))
            if points_earned > 0 or points_balance > 0:
                lines.append(format_receipt_line("Poin Diperoleh", f"+{points_earned} Poin", max_width=width))
            lines.append(format_receipt_line("Total Saldo Poin", f"{points_balance} Poin", max_width=width))
            lines.append(dash_line)

        # 5. Footers
        for fk in ("footer_1", "footer_2", "footer_3"):
            f_text = template.get(fk)
            if f_text:
                for chunk in (textwrap.wrap(f_text, width=width) or [f_text[:width]]):
                    lines.append(chunk.center(width))

        if template.get("show_barcode", True):
            lines.append("")
            lines.append(center_line(f"*{trx_no}*", width))

        # Margin Kiri (Spasi sebelah kiri untuk memposisikan struk presisi di tengah kertas)
        left_margin = template.get("left_margin")
        if left_margin is None:
            left_margin = 0
        else:
            try:
                left_margin = int(left_margin)
            except Exception:
                left_margin = 0

        # Batasi agar total lebar baris tidak melebihi batas cetak buffer printer (48 kolom)
        if (left_margin + width) > 48:
            left_margin = max(0, 48 - width)

        # Khusus proteksi overflow guard printer 42 kolom (Epson TM-T82 SA4 maks 42 kolom)
        if width <= 42 and (left_margin + width) > 42:
            left_margin = max(0, 42 - width)

        if left_margin > 0:
            pad = " " * left_margin
            lines = [(pad + l) if l else "" for l in lines]

        return "\n".join(lines)

    @staticmethod
    def format_sale_receipt_html(receipt_data: Dict[str, Any], width: Optional[int] = None, template: Optional[Dict[str, Any]] = None) -> str:
        """Menghasilkan representasi HTML dari struk penjualan untuk pratinjau webview atau browser."""
        import base64
        import html
        import io
        from desktop.config import client_config

        tmpl = template if template is not None else (client_config.get("active_receipt_template") or {})
        txt = ReceiptFormatter.format_sale_receipt(receipt_data, width=width, template=tmpl)

        barcode_html = ""
        if tmpl.get("show_barcode", True):
            trx_no = str(receipt_data.get("transaction_no") or receipt_data.get("sale_number") or "").strip()
            if len(trx_no) >= 4:
                pattern = re.compile(rf"\r?\n\s*\*{re.escape(trx_no)}\*\s*$", re.MULTILINE)
                txt = pattern.sub("", txt)
                try:
                    from desktop.utils.barcode_generator import generate_receipt_code_image
                    code_img, _ = generate_receipt_code_image(
                        trx_no,
                        barcode_type=tmpl.get("barcode_type") or "auto",
                        max_width_px=340,
                        height=44,
                        show_text=True,
                    )
                    buf = io.BytesIO()
                    code_img.save(buf, format="PNG")
                    b64_code = base64.b64encode(buf.getvalue()).decode("ascii")
                    barcode_html = f"<div class='receipt-barcode'><img src='data:image/png;base64,{b64_code}' alt='Kode Transaksi'/></div>"
                except Exception:
                    pass

        escaped_txt = html.escape(txt)
        logo_html = ""
        if tmpl.get("show_logo", True):
            logo_uri = receipt_data.get("store_logo") or client_config.get("store_logo")
            if logo_uri:
                raw_logo = str(logo_uri).strip()
                is_safe_logo = bool(re.match(r"^data:image/(?:png|jpe?g|webp|gif);base64,[a-z0-9+/=\s]+$", raw_logo, re.IGNORECASE))
                if is_safe_logo:
                    logo_html = f"<div class='receipt-logo'><img src='{html.escape(raw_logo, quote=True)}' alt='Logo Toko'/></div>"
        return (
            "<!DOCTYPE html><html lang='id'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1.0'><title>Struk Penjualan</title>"
            "<style>"
            "body { margin: 0; padding: 20px; background: #f1f5f9; display: flex; justify-content: center; font-family: monospace; font-size: 12px; }"
            ".receipt-container { width: fit-content; max-width: 100%; background: #fff; padding: 16px 20px; border: 1px solid #cbd5e1; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1); margin: 0 auto; }"
            ".receipt-logo { text-align: center; margin-bottom: 10px; }"
            ".receipt-logo img { max-height: 60px; max-width: 220px; display: inline-block; vertical-align: middle; }"
            ".receipt-barcode { text-align: center; margin-top: 8px; }"
            ".receipt-barcode img { max-width: 100%; height: auto; display: inline-block; }"
            "pre { margin: 0; font-family: monospace; font-size: 12px; line-height: 1.25; color: #000; }"
            "@media print {"
            "  body { margin: 0; padding: 0; background: #fff; display: block; }"
            "  .receipt-container { border: none; box-shadow: none; padding: 0; margin: 0 auto; width: fit-content; }"
            "}"
            "</style>"
            f"</head><body><div class='receipt-container'>{logo_html}<pre>{escaped_txt}</pre>{barcode_html}</div></body></html>"
        )

    @staticmethod
    def format_x_report(x_data: Dict[str, Any], width: int = ReceiptWidth.CHARS_58) -> str:
        """
        Memformat X-Report Tutup Sesi Shift Kasir menjadi format monospaced presisi.
        """
        lines = []
        div_single = "-" * width
        div_double = "=" * width

        store_name = x_data.get("store_name", "TOKOKU RETAIL")
        shift_num = x_data.get("shift_number", "-")
        register_no = x_data.get("register_no", "-")
        cashier_name = x_data.get("cashier_name", "-")

        lines.append(center_line(store_name.upper(), width))
        lines.append(center_line("LAPORAN TUTUP SHIFT (X-REPORT)", width))
        lines.append(center_line(f"SESI: {shift_num} ({register_no})", width))
        lines.append(div_double)

        lines.append(align_line("Kasir       :", str(cashier_name), width))
        lines.append(align_line("Waktu Buka  :", _fmt_receipt_dt(x_data.get("start_time", "-")), width))
        lines.append(align_line("Waktu Tutup :", _fmt_receipt_dt(x_data.get("end_time", "-")), width))
        lines.append(align_line("Total Trx   :", f"{x_data.get('total_transactions', 0)} Transaksi", width))
        lines.append(div_single)

        # Ringkasan Penjualan, Margin, HPP, PPN & APC
        tot_trx = _int(x_data, "total_transactions", 0)
        gross_sales = _dec(x_data, "total_gross_sales", _dec(x_data, "grand_total_sales", 0))
        tot_discount = _dec(x_data, "total_discount", 0)
        net_sales = _dec(x_data, "total_net_sales", _dec(x_data, "grand_total_sales", 0))
        show_margin = x_data.get("total_cogs") is not None
        tot_cogs = _dec(x_data, "total_cogs", 0)

        gross_margin = _dec(x_data, "gross_margin", net_sales - tot_cogs)
        gross_margin_pct = _flt(x_data, "gross_margin_pct", 0.0)
        if gross_margin_pct == 0.0 and net_sales > 0:
            gross_margin_pct = round(float(gross_margin / net_sales * 100), 1)

        net_margin = _dec(x_data, "net_margin", gross_margin)
        net_margin_pct = _flt(x_data, "net_margin_pct", 0.0)
        if net_margin_pct == 0.0 and net_sales > 0:
            net_margin_pct = round(float(net_margin / net_sales * 100), 1)

        apc_val = _dec(x_data, "apc", 0)
        if apc_val == 0 and tot_trx > 0:
            apc_val = (_dec(x_data, "grand_total_sales", net_sales) / Decimal(str(tot_trx))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        x_dpp = _dec(x_data, "total_dpp", 0)
        x_tax = _dec(x_data, "total_tax", 0)

        lines.append(center_line("RINGKASAN PENJUALAN & LABA", width))
        lines.append(align_line("Total Struk", f"{tot_trx} Struk", width))
        lines.append(align_line("Penjualan Gross", format_rupiah_decimal(gross_sales), width))
        if tot_discount > 0:
            lines.append(align_line("Total Diskon", f"-{format_rupiah_decimal(tot_discount)}", width))
        lines.append(align_line("Total Net", format_rupiah_decimal(net_sales), width))
        if show_margin:
            lines.append(align_line("Penjualan HPP", format_rupiah_decimal(tot_cogs), width))
            gm_pct_str = f"{gross_margin_pct:.1f}".replace(".", ",")
            gm_label = f"{format_rupiah_decimal(gross_margin)} ({gm_pct_str}%)"
            lines.append(align_line("Gross Margin", gm_label, width))
        if show_margin:
            nm_pct_str = f"{net_margin_pct:.1f}".replace(".", ",")
            nm_label = f"{format_rupiah_decimal(net_margin)} ({nm_pct_str}%)"
            lines.append(align_line("Net Margin", nm_label, width))
        lines.append(align_line("Sales Rata2 / APC", format_rupiah_decimal(apc_val), width))
        lines.append(div_single)

        # Financial Breakdown (Decimal Safe)
        initial_float = _dec(x_data, "initial_float", 0)
        cash_sales = _dec(x_data, "total_cash_sales", 0)
        qris_sales = _dec(x_data, "total_qris_sales", 0)
        debit_sales = _dec(x_data, "total_debit_sales", 0)
        credit_sales = _dec(x_data, "total_credit_sales", 0)
        point_sales = _dec(x_data, "total_point_sales", 0)
        grand_sales = _dec(x_data, "grand_total_sales", 0)

        float_adds = _dec(x_data, "float_adds", 0)
        other_incomes = _dec(x_data, "other_incomes", 0)
        expenses = _dec(x_data, "expenses", _dec(x_data, "paid_outs", 0))
        cash_drops = _dec(x_data, "cash_drops", 0)

        expected_drawer = _dec(x_data, "expected_cash_in_drawer", 0)
        actual_counted = _dec(x_data, "actual_cash_counted", 0)
        discrepancy = _dec(x_data, "discrepancy", 0)

        lines.append(align_line("OMSET PENJUALAN", format_rupiah_decimal(grand_sales), width))
        lines.append(align_line(" + Penjualan Tunai", format_rupiah_decimal(cash_sales), width))
        lines.append(align_line(" + QRIS Standar", format_rupiah_decimal(qris_sales), width))
        lines.append(align_line(" + Kartu Debit EDC", format_rupiah_decimal(debit_sales), width))
        lines.append(align_line(" + Piutang / Kredit", format_rupiah_decimal(credit_sales), width))
        if point_sales > 0:
            lines.append(align_line(" + Poin Member", format_rupiah_decimal(point_sales), width))
        # ⚡ PPN-001 (FASE 4): pemisahan pajak — hanya tampil bila PPN aktif
        if x_tax > 0:
            lines.append(align_line(" - DPP (Dasar Pajak)", format_rupiah_decimal(x_dpp), width))
            lines.append(align_line(" - PPN Keluaran", format_rupiah_decimal(x_tax), width))
        lines.append(div_single)

        lines.append("ARUS KAS LACI KASIR:")
        lines.append(align_line(" [1] Modal Awal Kasir", format_rupiah_decimal(initial_float), width))
        lines.append(align_line(" [2] Penjualan Tunai", format_rupiah_decimal(cash_sales), width))
        if float_adds > 0:
            lines.append(align_line(" [+] Tambah Modal Kas", format_rupiah_decimal(float_adds), width))
        if other_incomes > 0:
            lines.append(align_line(" [+] Penerimaan Lain", format_rupiah_decimal(other_incomes), width))
        if expenses > 0:
            lines.append(align_line(" [-] Beban Operasional", format_rupiah_decimal(expenses), width))
        if cash_drops > 0:
            lines.append(align_line(" [-] Setor ke Brankas", format_rupiah_decimal(cash_drops), width))
        lines.append(div_single)

        lines.append(align_line("TARGET KAS DI LACI", format_rupiah_decimal(expected_drawer), width))
        lines.append(align_line("HITUNG KAS FISIK", format_rupiah_decimal(actual_counted), width))

        disc_label = "SELISIH KAS (PAS)"
        if discrepancy > 0:
            disc_label = "SELISIH LEBIH (+)"
        elif discrepancy < 0:
            disc_label = "SELISIH KURANG (-)"
        lines.append(align_line(disc_label, format_rupiah_decimal(discrepancy), width))

        if x_data.get("discrepancy_note"):
            lines.append(f"Catatan: {x_data.get('discrepancy_note')}")
        lines.append(div_double)

        lines.append("")
        lines.append(align_line("    Kasir Bertugas,", "    Supervisor/Admin,", width))
        lines.append("")
        lines.append("")
        lines.append(align_line(f" ( {str(cashier_name)[:14]} )", " ( .............. )", width))
        lines.append(div_double)

        return "\n".join(lines)

    @staticmethod
    def format_cash_voucher(voucher_data: Dict[str, Any], width: int = ReceiptWidth.CHARS_58) -> str:
        """
        Memformat Bukti Kas Keluar (BKK) / Bukti Kas Masuk (BKM) menjadi struk kasir termal.
        """
        lines = []
        div_single = "-" * width
        div_double = "=" * width

        store_name = voucher_data.get("store_name", "TOKOKU RETAIL")
        voucher_no = voucher_data.get("voucher_no", "-")
        created_at = voucher_data.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        mov_type = voucher_data.get("movement_type", "EXPENSE")
        is_income = mov_type in ("OTHER_INCOME", "FLOAT_ADD")
        
        doc_title = "BUKTI KAS MASUK (BKM)" if is_income else "BUKTI KAS KELUAR (BKK)"
        lines.append(center_line(store_name.upper(), width))
        lines.append(center_line(doc_title, width))
        lines.append(div_double)

        lines.append(align_line("No. Bukti :", str(voucher_no), width))
        lines.append(align_line("Tanggal   :", str(created_at), width))
        lines.append(align_line("Shift/Stn :", f"{voucher_data.get('shift_number', '-')} / {voucher_data.get('register_no', '-')}", width))
        lines.append(align_line("Kasir     :", str(voucher_data.get("cashier_name", "-")), width))
        lines.append(div_single)

        lines.append(align_line("Jenis Transaksi", "Pemasukan Kas (+)" if is_income else "Pengeluaran Kas (-)", width))
        if voucher_data.get("category"):
            lines.append(align_line("Kategori", str(voucher_data.get("category")), width))
        if voucher_data.get("person_in_charge"):
            party_label = "Diterima Dari" if is_income else "Dibayarkan Ke"
            lines.append(align_line(party_label, str(voucher_data.get("person_in_charge")), width))

        lines.append(div_single)
        amt = _dec(voucher_data, "amount", 0)
        lines.append(align_line("JUMLAH UANG", format_rupiah_decimal(amt), width))
        lines.append(div_single)

        if voucher_data.get("notes"):
            lines.append("Keterangan / Keperluan:")
            for chunk in wrap_text(voucher_data.get("notes", ""), width):
                lines.append(f" {chunk}")
            lines.append(div_single)

        lines.append("")
        lines.append(align_line("  Diserahkan Oleh,", "  Diterima Oleh,", width))
        lines.append("")
        lines.append("")
        lines.append(align_line(" ( .............. )", " ( .............. )", width))
        lines.append(div_double)
        lines.append(center_line("TOKOKU POS CASH CONTROL", width))

        return "\n".join(lines)

    @staticmethod
    def format_z_report(eod_data: Dict[str, Any], width: int = ReceiptWidth.CHARS_58) -> str:
        """
        Memformat Z-Report Tutup Hari resmi menjadi format monospaced presisi.
        """
        lines = []
        div_single = "-" * width
        div_double = "=" * width

        store_name = eod_data.get("store_name", "TOKOKU RETAIL")
        closing_no = eod_data.get("closing_no", "-")
        closing_date = eod_data.get("closing_date", "-")
        closed_by = eod_data.get("closed_by", "-")

        lines.append(center_line(store_name.upper(), width))
        lines.append(center_line("LAPORAN TUTUP HARI (Z-REPORT)", width))
        lines.append(center_line("DOKUMEN RESMI FINANCIAL AUDIT", width))
        lines.append(div_double)

        lines.append(align_line("No. Closing:", str(closing_no), width))
        lines.append(align_line("Tanggal    :", _fmt_receipt_date(closing_date), width))
        lines.append(align_line("Otorisator :", str(closed_by), width))
        lines.append(align_line("Status     :", str(eod_data.get("status", "LOCKED")), width))
        lines.append(div_single)

        # Summary Counts
        lines.append(align_line("Total Shift Kasir", str(eod_data.get("total_shifts_processed", eod_data.get("total_shifts", 0))), width))
        lines.append(align_line("Total Transaksi", str(eod_data.get("total_transactions", 0)), width))
        lines.append(div_single)

        # Ringkasan Penjualan, Margin, HPP, PPN & APC
        tot_trx = _int(eod_data, "total_transactions", 0)
        z_gross = _dec(eod_data, "total_gross_sales", _dec(eod_data, "grand_total_sales", 0))
        z_discount = _dec(eod_data, "total_discount", 0)
        z_net = _dec(eod_data, "total_net_sales", _dec(eod_data, "grand_total_sales", 0))
        z_cogs = _dec(eod_data, "total_cogs", 0)

        z_gross_margin = _dec(eod_data, "gross_margin", z_net - z_cogs)
        z_gm_pct = _flt(eod_data, "gross_margin_pct", 0.0)
        if z_gm_pct == 0.0 and z_net > 0:
            z_gm_pct = round(float(z_gross_margin / z_net * 100), 1)

        z_net_margin = _dec(eod_data, "net_margin", z_gross_margin)
        z_nm_pct = _flt(eod_data, "net_margin_pct", 0.0)
        if z_nm_pct == 0.0 and z_net > 0:
            z_nm_pct = round(float(z_net_margin / z_net * 100), 1)

        z_apc = _dec(eod_data, "apc", 0)
        if z_apc == 0 and tot_trx > 0:
            z_apc = (_dec(eod_data, "grand_total_sales", z_net) / Decimal(str(tot_trx))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        lines.append(center_line("RINGKASAN PENJUALAN & LABA", width))
        lines.append(align_line("Total Struk", f"{tot_trx} Struk", width))
        lines.append(align_line("Penjualan Gross", format_rupiah_decimal(z_gross), width))
        if z_discount > 0:
            lines.append(align_line("Total Diskon", f"-{format_rupiah_decimal(z_discount)}", width))
        lines.append(align_line("Total Net", format_rupiah_decimal(z_net), width))
        lines.append(align_line("Penjualan HPP", format_rupiah_decimal(z_cogs), width))
        z_gm_pct_str = f"{z_gm_pct:.1f}".replace(".", ",")
        lines.append(align_line("Gross Margin", f"{format_rupiah_decimal(z_gross_margin)} ({z_gm_pct_str}%)", width))
        z_tax = _dec(eod_data, "total_tax", 0)
        if z_tax > 0:
            lines.append(align_line("PPN Keluaran", format_rupiah_decimal(z_tax), width))
        z_nm_pct_str = f"{z_nm_pct:.1f}".replace(".", ",")
        lines.append(align_line("Net Margin", f"{format_rupiah_decimal(z_net_margin)} ({z_nm_pct_str}%)", width))
        lines.append(align_line("Sales Rata2 / APC", format_rupiah_decimal(z_apc), width))
        lines.append(div_single)

        # Detail Per Station (Register POS)
        station_breakdown = eod_data.get("station_breakdown") or eod_data.get("per_station") or []
        if station_breakdown:
            lines.append(center_line("DETAIL PER STATION (POS)", width))
            for stn in station_breakdown:
                stn_name = str(stn.get("register_no") or "POS").strip()
                stn_trx = _int(stn, "total_transactions", 0)
                stn_sales = _dec(stn, "total_sales", 0)
                stn_apc = _dec(stn, "apc", 0)
                if stn_apc == 0 and stn_trx > 0:
                    stn_apc = (stn_sales / Decimal(str(stn_trx))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                stn_cogs = _dec(stn, "total_cogs", 0)
                stn_gm = _dec(stn, "gross_margin", stn_sales - stn_cogs)

                lines.append(f"[{stn_name}]")
                lines.append(align_line(" Total Struk", f"{stn_trx} Struk", width))
                lines.append(align_line(" Total Omset", format_rupiah_decimal(stn_sales), width))
                if stn_cogs > 0:
                    lines.append(align_line(" Total HPP", format_rupiah_decimal(stn_cogs), width))
                    lines.append(align_line(" Margin Kotor", format_rupiah_decimal(stn_gm), width))
                lines.append(align_line(" APC / Struk", format_rupiah_decimal(stn_apc), width))
            lines.append(div_single)

        # Financial Breakdown (Decimal Safe)
        grand_sales = _dec(eod_data, "grand_total_sales", 0)
        total_cash = _dec(eod_data, "total_cash", 0)
        total_qris = _dec(eod_data, "total_qris", 0)
        total_debit = _dec(eod_data, "total_debit", 0)
        total_credit = _dec(eod_data, "total_credit", 0)
        total_point = _dec(eod_data, "total_point", 0)
        total_float = _dec(eod_data, "total_cash_float", 0)
        total_other_in = _dec(eod_data, "total_other_income", 0)
        total_exp = _dec(eod_data, "total_expenses", 0)
        total_drops = _dec(eod_data, "total_cash_drops", 0)
        total_disc = _dec(eod_data, "total_discrepancy", 0)

        lines.append(align_line("OMSET PENJUALAN", format_rupiah_decimal(grand_sales), width))
        lines.append(align_line(" - Penjualan Tunai", format_rupiah_decimal(total_cash), width))
        lines.append(align_line(" - QRIS Standar", format_rupiah_decimal(total_qris), width))
        lines.append(align_line(" - Kartu Debit", format_rupiah_decimal(total_debit), width))
        lines.append(align_line(" - Kartu Kredit", format_rupiah_decimal(total_credit), width))
        if total_point > 0:
            lines.append(align_line(" - Poin Member", format_rupiah_decimal(total_point), width))
        # ⚡ PPN-001 (FASE 4): pemisahan pajak — hanya tampil bila PPN aktif
        z_dpp = _dec(eod_data, "total_dpp", 0)
        z_tax = _dec(eod_data, "total_tax", 0)
        z_net_kena = _dec(eod_data, "total_taxable_net_sales", 0)
        z_net_bebas = _dec(eod_data, "total_non_taxable_sales", 0)
        if z_tax > 0:
            lines.append(align_line(" - Penjualan Kena PPN", format_rupiah_decimal(z_net_kena), width))
            lines.append(align_line(" - Penjualan Bebas PPN", format_rupiah_decimal(z_net_bebas), width))
            lines.append(align_line(" - DPP (Dasar Pajak)", format_rupiah_decimal(z_dpp), width))
            lines.append(align_line(" - PPN Keluaran", format_rupiah_decimal(z_tax), width))
        lines.append(div_single)

        lines.append("RINGKASAN ARUS KAS HARIAN:")
        lines.append(align_line(" [+] Total Modal Awal", format_rupiah_decimal(total_float), width))
        lines.append(align_line(" [+] Penerimaan Tunai", format_rupiah_decimal(total_cash), width))
        if total_other_in > 0:
            lines.append(align_line(" [+] Penerimaan Lain", format_rupiah_decimal(total_other_in), width))
        if total_exp > 0:
            lines.append(align_line(" [-] Beban Operasional", format_rupiah_decimal(total_exp), width))
        if total_drops > 0:
            lines.append(align_line(" [-] Setor ke Brankas", format_rupiah_decimal(total_drops), width))
        lines.append(align_line(" Total Selisih Kas", format_rupiah_decimal(total_disc), width))
        lines.append(div_double)

        lines.append(center_line("[ DATA TELAH DIKUNCI & TERKONSOLIDASI ]", width))
        try:
            from desktop.locale_id import get_now_wib
            _printed_at = get_now_wib()
        except Exception:
            _printed_at = datetime.now()
        lines.append(center_line(f"Waktu Cetak: {_fmt_receipt_dt(_printed_at)}", width))

        return "\n".join(lines)

    @staticmethod
    def format_qris_slip(qris_data: dict, paper_size: str = "58mm", max_width: Optional[int] = None) -> str:
        return generate_qris_slip_string(qris_data, paper_size=paper_size, max_width=max_width)

    @staticmethod
    def format_cup_sticker(item: dict, order_info: Optional[dict] = None, width: int = 32) -> str:
        return generate_cup_sticker_string(item, order_info=order_info, width=width)


def generate_qris_slip_string(
    qris_data: dict,
    paper_size: str = "58mm",
    max_width: Optional[int] = None
) -> str:
    """
    Menghasilkan string bukti transaksi QRIS berstandar Bank Indonesia & ASPI
    (terinspirasi dari RptStrukQris.rpt dan RptStrukQris-small.rpt Indomaret POS).
    Dapat dicetak sebagai slip duplikat (Lembar Merchant / Lembar Konsumen)
    pada printer kasir thermal 58mm (32 col) atau 80mm (48 col).
    """
    if max_width is None:
        max_width = ReceiptWidth.CHARS_58 if paper_size == "58mm" else ReceiptWidth.CHARS_80

    sep_double = "=" * max_width
    sep_single = "-" * max_width

    store_name = str(qris_data.get("store_name") or qris_data.get("merchant_name") or "TOKOKU RETAIL").strip()
    store_addr = str(qris_data.get("store_address") or "").strip()

    nmid = str(qris_data.get("nmid") or "ID1020023849182").strip()
    acquirer = str(qris_data.get("acquirer") or qris_data.get("issuer") or "ASPI / QRIS MPM").strip()
    tid = str(qris_data.get("terminal_id") or qris_data.get("tid") or "TID-POS-01").strip()
    trx_no = str(qris_data.get("transaction_no") or qris_data.get("sale_number") or "-").strip()

    created_at = qris_data.get("created_at")
    if isinstance(created_at, str) and "T" in created_at:
        date_str = created_at.replace("T", " ").split(".")[0]
    elif not created_at:
        date_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    else:
        date_str = str(created_at)

    rrn = str(qris_data.get("reference_no") or qris_data.get("rrn") or qris_data.get("trx_id") or "-").strip()
    amount_val = Decimal(str(qris_data.get("amount") or qris_data.get("grand_total") or qris_data.get("pay_amount") or 0))
    status_str = str(qris_data.get("status") or "BERHASIL / APPROVED").strip()
    copy_label = str(qris_data.get("copy_label") or "*** BUKTI PEMBAYARAN QRIS ***").strip()

    lines = []
    lines.append(sep_double)
    lines.append(center_line("QRIS STANDAR PEMBAYARAN", max_width))
    lines.append(center_line("BANK INDONESIA / ASPI", max_width))
    for chunk in textwrap.wrap(store_name, width=max_width):
        lines.append(center_line(chunk, max_width))
    if store_addr:
        for chunk in textwrap.wrap(store_addr, width=max_width):
            lines.append(center_line(chunk, max_width))
    lines.append(sep_double)

    if copy_label:
        lines.append(center_line(copy_label, max_width))

    lines.append(format_receipt_line("NMID", nmid, max_width=max_width))
    lines.append(format_receipt_line("Acquirer", acquirer, max_width=max_width))
    lines.append(format_receipt_line("Terminal ID", tid, max_width=max_width))
    lines.append(format_receipt_line("No. Nota", trx_no, max_width=max_width))
    lines.append(format_receipt_line("Tanggal", date_str, max_width=max_width))
    lines.append(format_receipt_line("RRN / Trx ID", rrn, max_width=max_width))

    pan = qris_data.get("customer_pan")
    if pan:
        lines.append(format_receipt_line("Customer PAN", str(pan), max_width=max_width))

    lines.append(sep_single)
    amt_fmt = format_rupiah_decimal(amount_val)
    lines.append(format_receipt_line("TOTAL BAYAR", amt_fmt, max_width=max_width))
    lines.append(sep_single)
    lines.append(format_receipt_line("STATUS", status_str, max_width=max_width))
    lines.append(sep_single)

    footer = qris_data.get("footer_msg") or "Simpan struk ini sebagai bukti pembayaran yang sah."
    for chunk in textwrap.wrap(str(footer), width=max_width):
        lines.append(center_line(chunk, max_width))
    lines.append(sep_double)

    return "\n".join(lines)


def generate_cup_sticker_string(
    item: dict,
    order_info: Optional[dict] = None,
    width: int = 32
) -> str:
    """
    Menghasilkan teks stiker cup minuman / pesanan dapur F&B
    (terinspirasi dari rptStruk-Sticker.rpt Point Coffee pada Indomaret POS).
    Dirancang untuk printer kasir thermal atau thermal sticker roll 58mm (32 col).
    """
    def _s(v: Any) -> str:
        import re
        return re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", str(v or "")).strip()

    info = order_info or {}
    brand = _s(info.get("store_name") or info.get("brand") or "TOKOKU CAFE & BAKERY")
    order_no = _s(info.get("order_no") or info.get("transaction_no") or info.get("queue_no") or "-")
    customer = _s(info.get("customer_name") or "Umum")
    service_type = _s(info.get("service_type") or info.get("order_type") or "TAKE AWAY").upper()

    created_at = info.get("created_at")
    if not created_at:
        date_str = datetime.now().strftime("%d/%m/%y %H:%M")
    else:
        date_str = _s(created_at)[:16]

    item_name = _s(item.get("name") or item.get("product_name") or "MINUMAN").upper()
    variant = _s(item.get("variant") or item.get("size") or "").upper()
    temp = _s(item.get("temperature") or ("HOT" if "HOT" in item_name else ("ICE" if "ICE" in item_name else ""))).upper()

    idx = item.get("item_index", 1)
    tot = item.get("total_items", 1)
    item_seq_badge = f"[{idx}/{tot}]"

    sep_double = "=" * width
    sep_single = "-" * width

    lines = []
    lines.append(sep_double)
    lines.append(center_line(brand, width))
    lines.append(align_line(f"No: {order_no}", item_seq_badge, width))
    lines.append(sep_double)

    cust_line = f"Pelanggan: {customer}"
    if service_type:
        cust_line += f" ({service_type})"
    for chunk in textwrap.wrap(cust_line, width=width):
        lines.append(chunk)
    lines.append(f"Waktu    : {date_str}")
    lines.append(sep_single)

    # Item Header
    item_header = f"*** {item_name} ***"
    for chunk in textwrap.wrap(item_header, width=width):
        lines.append(center_line(chunk, width))

    # Variant / Size / Ice
    spec_parts = []
    if variant:
        spec_parts.append(variant)
    if temp and temp not in variant:
        spec_parts.append(temp)
    if spec_parts:
        lines.append(f"  Varian: {' / '.join(spec_parts)}")

    # Modifiers / Customization (Sugar, Ice Level, Topping, etc.)
    mods = item.get("modifiers") or item.get("options") or []
    if isinstance(mods, str):
        mods = [m.strip() for m in mods.split(",") if m.strip()]
    for m in mods:
        for chunk in textwrap.wrap(f"  • {_s(m)}", width=width):
            lines.append(chunk)

    notes = item.get("notes") or item.get("note")
    if notes:
        for chunk in textwrap.wrap(f"  Catatan: {_s(notes)}", width=width):
            lines.append(chunk)

    lines.append(sep_single)
    tagline = _s(info.get("tagline") or "Sajikan Dingin & Nikmati!")
    lines.append(center_line(tagline, width))
    lines.append(sep_double)

    return "\n".join(lines)

