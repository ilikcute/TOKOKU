import pytest
from desktop.license_core import (
    calculate_activation_blocks,
    calculate_digital_signature,
    get_machine_hardware_id,
    is_hardware_id_matched,
    SECRET_DEV_SALT,
    REG_PATH
)
from desktop.views.activation_dialog import (
    calculate_activation_blocks as view_calc_blocks,
    calculate_digital_signature as view_calc_sig,
    SECRET_DEV_SALT as view_salt
)

def test_license_core_calculation_integrity():
    app_code = "MT02"
    install_date = "2026-08-29"
    user_name = "Toko Berkah Jaya"
    phone = "081234567890"
    hwid = "HW-A1B2-C3D4"

    serial, blocks = calculate_activation_blocks(app_code, install_date, user_name, phone, hwid)
    assert len(blocks) == 5
    assert serial == f"{blocks[0]}-{blocks[1]}-{blocks[2]}-{blocks[3]}-{blocks[4]}"
    assert blocks[0] == "MT02"
    assert blocks[4] == "A1B2"

    # Signature verification
    sig = calculate_digital_signature(app_code, hwid, user_name, phone, install_date, serial)
    assert len(sig) == 64  # SHA-256 hex string

def test_single_source_of_truth_parity():
    # Verify that activation_dialog re-exports identical functions
    assert view_calc_blocks is calculate_activation_blocks
    assert view_calc_sig is calculate_digital_signature
    assert view_salt == SECRET_DEV_SALT == "EMSSOFT_TOKOKU_PROPRIETARY_2026_@#X9"

def test_hardware_id_format():
    hwid = get_machine_hardware_id()
    assert hwid.startswith("HW-")
    assert len(hwid) == 12  # HW-XXXX-XXXX
    assert is_hardware_id_matched(hwid) is True

def test_license_backup_paths_includes_toko_and_tokoku_lic():
    from app.license_core import get_license_backup_paths
    paths = get_license_backup_paths()
    basenames = {p.split("\\")[-1].split("/")[-1] for p in paths}
    assert "tokoku.lic" in basenames
    assert "toko.lic" in basenames
    assert any("Downloads" in p for p in paths)

