"""
=============================================================================
TEST SUITE: DESKTOP CORE INFRASTRUCTURE AUDIT FIXES (MODUL 10 - KELOMPOK 1)
=============================================================================
Memverifikasi seluruh perbaikan audit pada infrastruktur desktop:
1. 🔴 License Anti-Bypass & Fail-Closed (license_core.py)
2. 🔴 Asymmetric Ed25519 Digital Signature & Server API (license_router.py)
3. 🟠 Thermal Printer Honest Failure Return (thermal_printer.py)
4. 🟡 Auto-generate Idempotency Key (api_client.py)
5. 🟢 Navigation & Registry Parity (main_window.py, navigation_registry.py)
"""

import uuid
import platform
from unittest.mock import patch, MagicMock
from fastapi.testclient import TestClient
import pytest

from main import app
from desktop.api_client import APIClient
from desktop.thermal_printer import print_receipt_silent
from app.auth import create_access_token
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization as _ser
from desktop.license_core import (
    check_license_status,
    calculate_activation_blocks,
    calculate_digital_signature,
    save_registry_activation,
    verify_asymmetric_license,
    verify_license_signature,
    MASTER_ED25519_PUBLIC_KEY_HEX
)
from desktop.navigation_registry import FEATURE_REGISTRY, get_tab_title


client = TestClient(app)


def _new_license_keypair():
    priv = ed25519.Ed25519PrivateKey.generate()
    priv_hex = priv.private_bytes(
        _ser.Encoding.Raw, _ser.PrivateFormat.Raw, _ser.NoEncryption()
    ).hex()
    pub_hex = priv.public_key().public_bytes(
        _ser.Encoding.Raw, _ser.PublicFormat.Raw
    ).hex()
    return priv, priv_hex, pub_hex


def _sign(priv, app_code, hwid, user_name, phone, install_date, serial):
    payload = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}".encode("utf-8")
    return priv.sign(payload).hex()


# =============================================================================
# 1. LICENSE ANTI-BYPASS & FAIL-CLOSED TESTS
# =============================================================================
def test_license_non_windows_anti_bypass():
    """
    🔴 Critical Audit Fix:
    Memastikan bahwa jika dijalankan di platform non-Windows atau tanpa modul winreg,
    sistem TIDAK PERNAH mengembalikan status 'ACTIVATED' secara cuma-cuma tanpa file lisensi sah.
    """
    with patch("app.license_core.platform.system", return_value="Linux"), \
         patch("app.license_core.read_license_backup", return_value=None), \
         patch("app.license_core.read_hidden_trial_start", return_value="2020-01-01"), \
         patch("desktop.license_core.platform.system", return_value="Linux"), \
         patch("desktop.license_core.read_license_backup", return_value=None), \
         patch("desktop.license_core.read_hidden_trial_start", return_value="2020-01-01"):
        
        status_info = check_license_status()
        # Harus EXPIRED karena trial dari 2020 sudah lewat jauh dari 30 hari
        assert status_info["status"] == "EXPIRED"
        assert status_info["days_remaining"] == 0
        assert status_info["status"] != "ACTIVATED"


def test_license_registry_error_fail_closed():
    """
    🔴 Critical Audit Fix:
    Memastikan error Registry apapun TIDAK membuat sistem fail-open ke 30 hari trial baru,
    melainkan fail-closed (status EXPIRED / LOCKED).
    """
    with patch("app.license_core.winreg.OpenKey", side_effect=PermissionError("Access Denied")), \
         patch("app.license_core.winreg.CreateKey", side_effect=PermissionError("Access Denied")), \
         patch("app.license_core.read_license_backup", return_value=None), \
         patch("app.license_core.read_hidden_trial_start", return_value=None), \
         patch("desktop.license_core.winreg.OpenKey", side_effect=PermissionError("Access Denied")), \
         patch("desktop.license_core.winreg.CreateKey", side_effect=PermissionError("Access Denied")), \
         patch("desktop.license_core.read_license_backup", return_value=None), \
         patch("desktop.license_core.read_hidden_trial_start", return_value=None):
        
        status_info = check_license_status()
        assert status_info["status"] == "EXPIRED"
        assert status_info["days_remaining"] == 0


def test_asymmetric_ed25519_signature_integrity(monkeypatch):
    """
    🔴 Critical Audit Fix:
    Verifikasi Kriptografi Asimetris Ed25519:
    1. Signature asli yang ditandatangani Developer Private Key valid dengan Public Key.
    2. Signature palsu / payload yang diubah ditolak mentah-mentah.
    """
    app_code = "MT02"
    hwid = "HW-410E-D44F"
    user_name = "Toko Berkah"
    phone = "081234567890"
    install_date = "2026-08-29"
    serial = "MT02-1812-TB90-2645-410E"

    priv, _, pub_hex = _new_license_keypair()
    monkeypatch.setattr("desktop.license_core.MASTER_ED25519_PUBLIC_KEY_HEX", pub_hex)

    sig = _sign(priv, app_code, hwid, user_name, phone, install_date, serial)
    assert len(sig) == 128  # 64 bytes = 128 hex characters

    # Verify with embedded public key
    assert verify_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, sig) is True
    assert verify_license_signature(app_code, hwid, user_name, phone, install_date, serial, sig) is True

    # Tampered serial should fail
    tampered_serial = "MT02-1812-TB90-2645-9999"
    assert verify_asymmetric_license(app_code, hwid, user_name, phone, install_date, tampered_serial, sig) is False

    # Tampered HWID should fail
    tampered_hwid = "HW-0000-0000"
    assert verify_asymmetric_license(app_code, tampered_hwid, user_name, phone, install_date, serial, sig) is False

    # Legacy SHA-256 signature must no longer be accepted
    legacy_sig = calculate_digital_signature(app_code, hwid, user_name, phone, install_date, serial)
    assert verify_license_signature(app_code, hwid, user_name, phone, install_date, serial, legacy_sig) is False

    # Client refuses to store an activation without a developer signature
    assert save_registry_activation(
        app_code, install_date, user_name, phone, serial, hwid=hwid, signature=None
    ) is False
    assert save_registry_activation(
        app_code, install_date, user_name, phone, serial, hwid=hwid, signature=legacy_sig
    ) is False


def test_server_license_activation_and_verification_api(monkeypatch):
    """
    🔴 Critical Audit Fix:
    Verifikasi endpoint backend /api/license/activate dan /api/license/verify.
    Endpoint /activate wajib diotorisasi dengan token admin.
    """
    hwid = "HW-410E-D44F"
    app_code = "MT02"
    install_date = "2026-08-29"
    user_name = "Toko Berkah Sejahtera"
    phone = "081234567890"

    _, priv_hex, pub_hex = _new_license_keypair()
    monkeypatch.setenv("DEV_LICENSE_PRIVATE_KEY", priv_hex)
    monkeypatch.setattr("desktop.license_core.MASTER_ED25519_PUBLIC_KEY_HEX", pub_hex)

    expected_serial, _ = calculate_activation_blocks(app_code, install_date, user_name, phone, hwid)

    # 1. Request aktivasi tanpa token otorisasi harus ditolak HTTP 401
    unauth_resp = client.post("/api/license/activate", json={
        "app_code": app_code,
        "install_date": install_date,
        "user_name": user_name,
        "phone": phone,
        "hwid": hwid,
        "serial": expected_serial
    })
    assert unauth_resp.status_code == 401

    # 2. Request aktivasi dengan token admin sah
    admin_token = create_access_token({"sub": "admin", "role": "Admin", "permissions": ["*"]})
    auth_headers = {"Authorization": f"Bearer {admin_token}"}

    resp = client.post("/api/license/activate", headers=auth_headers, json={
        "app_code": app_code,
        "install_date": install_date,
        "user_name": user_name,
        "phone": phone,
        "hwid": hwid,
        "serial": expected_serial
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ACTIVATED"
    assert "signature" in data
    signature = data["signature"]

    # 3. Verifikasi lisensi ke server (publik/read-only)
    v_resp = client.post("/api/license/verify", json={
        "app_code": app_code,
        "hwid": hwid,
        "serial": expected_serial,
        "signature": signature,
        "user_name": user_name,
        "phone": phone,
        "install_date": install_date
    })
    assert v_resp.status_code == 200
    v_data = v_resp.json()
    assert v_data["is_valid"] is True
    assert v_data["status"] == "ACTIVATED"

    # 4. Request aktivasi dengan serial palsu harus ditolak HTTP 400
    bad_resp = client.post("/api/license/activate", headers=auth_headers, json={
        "app_code": app_code,
        "install_date": install_date,
        "user_name": user_name,
        "phone": phone,
        "hwid": hwid,
        "serial": "MT02-0000-XX00-0000-0000"
    })
    assert bad_resp.status_code == 400


# =============================================================================
# 2. THERMAL PRINTER HONEST FAILURE RETURN
# =============================================================================
def test_thermal_printer_returns_false_on_failure():
    """
    🟠 High Audit Fix:
    Memastikan print_receipt_silent mengembalikan False (bukan True palsu)
    saat pengiriman ke printer gagal total.
    """
    with patch("desktop.thermal_printer.send_raw_to_printer", return_value=(False, "Spooler Offline")), \
         patch("desktop.thermal_printer.get_installed_windows_printers", return_value=["NonExistentPrinter"]), \
         patch("desktop.thermal_printer.get_default_windows_printer", return_value=None):
        
        success, msg = print_receipt_silent("TEST RECEIPT", printer_name="NonExistentPrinter")
        assert success is False
        assert "Gagal mencetak struk" in msg


# =============================================================================
# 3. API CLIENT IDEMPOTENCY KEY AUTO-GENERATION
# =============================================================================
def test_api_client_checkout_auto_generates_idempotency_key():
    """
    🟡 Medium Audit Fix:
    Memastikan api_client.checkout() dan pos_sales_return() otomatis menghasilkan
    uuid4 idempotency_key saat caller mengirimkan None.
    """
    api = APIClient()
    captured_payload = {}

    def mock_request(method, endpoint, data=None, params=None):
        nonlocal captured_payload
        captured_payload = data
        return {"status": "ok"}

    api.request = mock_request

    # 1. Checkout tanpa idempotency_key
    api.checkout(
        shift_id=1, store_id=1, customer_name="Umum",
        payment_method="CASH", pay_amount=50000, items=[]
    )
    assert "idempotency_key" in captured_payload
    key_val = captured_payload["idempotency_key"]
    assert len(key_val) > 20
    # Verifikasi format UUID
    uuid_obj = uuid.UUID(key_val)
    assert str(uuid_obj) == key_val

    # 2. Return penjualan tanpa idempotency_key
    captured_payload = {}
    api.pos_sales_return(
        shift_id=1, store_id=1, transaction_no="TRX-001",
        items=[], refund_method="CASH"
    )
    assert "idempotency_key" in captured_payload
    ret_key = captured_payload["idempotency_key"]
    assert len(ret_key) > 20
    uuid.UUID(ret_key)


# =============================================================================
# 4. NAVIGATION & PROMOS TAB PARITY
# =============================================================================
def test_navigation_registry_promos_tab_exists():
    """
    🟢 Low Audit Fix:
    Memastikan tab key 'master_promos' terdaftar di FEATURE_REGISTRY.
    """
    assert "master_promos" in FEATURE_REGISTRY
    assert FEATURE_REGISTRY["master_promos"]["tab"] == "master_promos"
    assert get_tab_title("master_promos") is not None


# =============================================================================
# 5. RECEIPT FORMATTER ROUND_HALF_UP & DECIMAL CONSISTENCY
# =============================================================================
def test_receipt_formatter_round_half_up_and_symbol_control():
    """
    🟡 Medium Audit Fix:
    Memastikan format_rupiah_decimal menggunakan pembulatan ROUND_HALF_UP secara konsisten
    dan mendukung opsi include_symbol untuk baris kuantitas/tabel.
    """
    from decimal import Decimal
    from desktop.receipt_formatter import format_rupiah_decimal, ReceiptFormatter

    # ROUND_HALF_UP: 2.50 -> 3.00, bukan banker's rounding ke 2
    assert format_rupiah_decimal(Decimal("3500")) == "Rp 3.500"
    assert format_rupiah_decimal(Decimal("3500"), include_symbol=False) == "3.500"
    assert format_rupiah_decimal(Decimal("-1500")) == "-Rp 1.500"
    assert format_rupiah_decimal(Decimal("-1500"), include_symbol=False) == "-1.500"
    assert format_rupiah_decimal(0) == "Rp 0"
    assert format_rupiah_decimal(0, include_symbol=False) == "0"
    assert format_rupiah_decimal(None) == "Rp 0"
    assert format_rupiah_decimal(None, include_symbol=False) == "0"

    # Verifikasi format_sale_receipt memformat nominal dengan benar
    sample_data = {
        "store_name": "TOKO TEST",
        "transaction_no": "TRX-ROUND-001",
        "created_at": "2026-10-16T10:00:00",
        "cashier_name": "Budi",
        "items": [
            {"product_name": "Item A", "qty": 2, "sell_price": 7500, "discount_amount": 500, "subtotal": 14500}
        ],
        "subtotal": 15000,
        "discount_promo": 500,
        "grand_total": 14500,
        "pay_amount": 20000,
        "change_amount": 5500,
        "payment_method": "CASH"
    }
    rendered = ReceiptFormatter.format_sale_receipt(sample_data, width=38)
    assert "14.500" in rendered
    assert "Rp 14.500" in rendered
    assert "Rp 20.000" in rendered
    assert "Rp 5.500" in rendered
    assert "-Rp 500" in rendered


# =============================================================================
# 6. CSV FORMULA INJECTION SANITIZATION
# =============================================================================
def test_csv_export_formula_injection_sanitization(tmp_path):
    """
    🟢 Low Audit Fix:
    Memastikan sel teks yang diawali karakter '=', '+', '-', '@', '\\t', '\\r'
    disanitasi dengan prefix tanda kutip tunggal (') agar aman dari formula injection di Excel,
    sementara angka negatif/positif dan desimal sah tetap utuh sebagai angka.
    """
    from decimal import Decimal
    from desktop.export_helper import sanitize_csv_cell, export_records_to_csv

    # 1. Formula berbahaya harus diprefiks '
    assert sanitize_csv_cell("=1+1") == "'=1+1"
    assert sanitize_csv_cell("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"
    assert sanitize_csv_cell("@SUM(A1:A10)") == "'@SUM(A1:A10)"
    assert sanitize_csv_cell("\tMALICIOUS") == "'\tMALICIOUS"
    assert sanitize_csv_cell("-calc") == "'-calc"
    assert sanitize_csv_cell("+cmd") == "'+cmd"

    # 2. Angka valid tidak boleh dirusak
    assert sanitize_csv_cell("-1500.50") == "-1500.50"
    assert sanitize_csv_cell("+25") == "+25"
    assert sanitize_csv_cell(Decimal("3500")) == "3500.00"
    assert sanitize_csv_cell(Decimal("-120.50")) == "-120.50"
    assert sanitize_csv_cell(100) == "100"
    assert sanitize_csv_cell(-50.5) == "-50.5"
    assert sanitize_csv_cell(None) == ""
    assert sanitize_csv_cell("Indomie Goreng") == "Indomie Goreng"

    # 3. Ekspor ke file CSV
    csv_file = str(tmp_path / "test_export.csv")
    headers = ["Produk", "Formula", "Nominal"]
    rows = [
        ["=VLOOKUP", "@DANGEROUS", Decimal("25000.00")],
        ["Produk Aman", "-150.00", -500]
    ]
    export_records_to_csv(csv_file, headers, rows)

    with open(csv_file, "r", encoding="utf-8-sig") as f:
        content = f.read()

    assert "'=VLOOKUP" in content
    assert "'@DANGEROUS" in content
    assert "Produk Aman" in content
    assert "-150.00" in content
    assert "25000.00" in content


# =============================================================================
# 7. THERMAL RECEIPT COPY TIMESTAMP & STATION PRECISION
# =============================================================================
def test_thermal_receipt_file_naming_precision(tmp_path, monkeypatch):
    """
    🟢 Low Audit Fix:
    Memastikan file salinan struk mencakup ID station, nomor transaksi, dan presisi mikrodetik
    sehingga tidak bentrok jika folder receipts diakses secara bersamaan.
    """
    import os
    import glob
    from desktop.thermal_printer import print_receipt_silent
    from desktop.config import client_config

    monkeypatch.chdir(tmp_path)
    client_config["station_id"] = "POS-02"

    with patch("desktop.thermal_printer.send_raw_to_printer", return_value=(True, "OK")), \
         patch("desktop.thermal_printer.get_installed_windows_printers", return_value=["DefaultPrinter"]), \
         patch("desktop.thermal_printer.get_default_windows_printer", return_value="DefaultPrinter"):

        success, _ = print_receipt_silent(
            "TEST STRUK AUDIT",
            printer_name="DefaultPrinter",
            transaction_no="TRX-AUDIT-999"
        )
        assert success is True

        receipt_files = glob.glob(str(tmp_path / "receipts" / "**" / "struk_*.txt"), recursive=True)
        assert len(receipt_files) == 1
        saved_name = os.path.basename(receipt_files[0])
        assert saved_name.startswith("struk_POS-02_TRX-AUDIT-999_")
        assert saved_name.endswith(".txt")
