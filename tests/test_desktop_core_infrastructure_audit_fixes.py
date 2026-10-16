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
from desktop.license_core import (
    check_license_status,
    calculate_activation_blocks,
    calculate_digital_signature,
    sign_asymmetric_license,
    verify_asymmetric_license,
    verify_license_signature,
    MASTER_ED25519_PUBLIC_KEY_HEX
)
from desktop.navigation_registry import FEATURE_REGISTRY, get_tab_title


client = TestClient(app)


# =============================================================================
# 1. LICENSE ANTI-BYPASS & FAIL-CLOSED TESTS
# =============================================================================
def test_license_non_windows_anti_bypass():
    """
    🔴 Critical Audit Fix:
    Memastikan bahwa jika dijalankan di platform non-Windows atau tanpa modul winreg,
    sistem TIDAK PERNAH mengembalikan status 'ACTIVATED' secara cuma-cuma tanpa file lisensi sah.
    """
    with patch("desktop.license_core.platform.system", return_value="Linux"), \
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
    with patch("desktop.license_core.winreg.OpenKey", side_effect=PermissionError("Access Denied")), \
         patch("desktop.license_core.winreg.CreateKey", side_effect=PermissionError("Access Denied")), \
         patch("desktop.license_core.read_license_backup", return_value=None), \
         patch("desktop.license_core.read_hidden_trial_start", return_value=None):
        
        status_info = check_license_status()
        assert status_info["status"] == "EXPIRED"
        assert status_info["days_remaining"] == 0


def test_asymmetric_ed25519_signature_integrity():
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

    # Sign using developer private key
    sig = sign_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial)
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


def test_server_license_activation_and_verification_api():
    """
    🔴 Critical Audit Fix:
    Verifikasi endpoint backend /api/license/activate dan /api/license/verify
    """
    hwid = "HW-410E-D44F"
    app_code = "MT02"
    install_date = "2026-08-29"
    user_name = "Toko Berkah Sejahtera"
    phone = "081234567890"

    expected_serial, _ = calculate_activation_blocks(app_code, install_date, user_name, phone, hwid)

    # 1. Request aktivasi dengan serial yang valid
    resp = client.post("/api/license/activate", json={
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

    # 2. Verifikasi lisensi ke server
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

    # 3. Request aktivasi dengan serial palsu harus ditolak HTTP 400
    bad_resp = client.post("/api/license/activate", json={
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
