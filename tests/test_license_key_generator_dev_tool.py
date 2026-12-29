import os
import re
import json
import pytest
from unittest.mock import patch, MagicMock

from license_tools.license_key_generator import (
    load_dev_config,
    save_dev_config,
    load_license_logs,
    save_license_logs,
    append_license_log,
    HWID_REGEX
)
from desktop.license_core import (
    calculate_activation_blocks,
)
from desktop.views.activation_dialog import (
    calculate_activation_blocks as client_calc_blocks
)

def test_hwid_regex_validation():
    valid_hwids = [
        "HW-A1B2-C3D4",
        "HW-410E-D44F",
        "HW-0000-FFFF",
        "hw-1234-abcd"
    ]
    invalid_hwids = [
        "HW-123-456",       # too short
        "HW-12345-6789",    # too long
        "HW-GGGG-ZZZZ",     # non hex
        "1234-5678",        # missing prefix
        "HW 1234 5678"      # spaces instead of dashes
    ]

    for hw in valid_hwids:
        assert HWID_REGEX.match(hw) is not None, f"HWID '{hw}' should be valid"

    for hw in invalid_hwids:
        assert HWID_REGEX.match(hw) is None, f"HWID '{hw}' should be invalid"

def test_developer_generator_and_client_dialog_parity():
    """
    Krusial: Memastikan key yang digenerate oleh developer tool
    100% IDENTIK dengan key yang divalidasi oleh ActivationDialog aplikasi customer.
    """
    test_cases = [
        {
            "app_code": "MT02",
            "install_date": "2026-08-29",
            "customer_name": "Toko Berkah Sejahtera",
            "phone": "081234567890",
            "hwid": "HW-410E-D44F"
        },
        {
            "app_code": "TOKOKU",
            "install_date": "2026-01-15",
            "customer_name": "Minimarket Budi Santoso",
            "phone": "085865414323",
            "hwid": "HW-A9B8-C7D6"
        },
        {
            "app_code": "MT02",
            "install_date": "2026-12-31",
            "customer_name": "Warung Madura 24 Jam",
            "phone": "082243311441",
            "hwid": "HW-1122-3344"
        }
    ]

    for tc in test_cases:
        # 1. Generate via license_core / license_tools
        dev_serial, dev_blocks = calculate_activation_blocks(
            tc["app_code"], tc["install_date"], tc["customer_name"], tc["phone"], tc["hwid"]
        )

        # 2. Client verification via activation_dialog
        client_serial, client_blocks = client_calc_blocks(
            tc["app_code"], tc["install_date"], tc["customer_name"], tc["phone"], tc["hwid"]
        )

        assert dev_serial == client_serial
        assert dev_blocks == client_blocks

def test_license_log_storage_lifecycle(tmp_path):
    log_file = tmp_path / "test_issued_log.json"
    # load/save_license_logs memanggil get_log_file_path() saat runtime,
    # jadi yang dipatch adalah fungsi itu (bukan konstanta LOG_FILE_PATH).
    with patch("license_tools.license_key_generator.get_log_file_path", return_value=str(log_file)):
        # Initially empty
        assert load_license_logs() == []

        # Append entry
        entry1 = {
            "timestamp": "2026-08-29 12:00:00",
            "customer_name": "Toko Makmur",
            "phone": "0811111111",
            "hwid": "HW-1111-2222",
            "app_code": "MT02",
            "install_date": "2026-08-29",
            "serial_key": "MT02-1010-TR11-2300-1111"
        }
        append_license_log(entry1)

        logs = load_license_logs()
        assert len(logs) == 1
        assert logs[0]["customer_name"] == "Toko Makmur"

def test_excel_export_openpyxl(tmp_path):
    import openpyxl
    xlsx_file = str(tmp_path / "test_export.xlsx")

    from license_tools.license_key_generator import HAS_OPENPYXL
    assert HAS_OPENPYXL is True

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Riwayat Lisensi"
    ws.append(["No", "Customer", "Serial Key"])
    ws.append([1, "Toko Uji Coba", "MT02-0512-LN24-2133-0119"])
    wb.save(xlsx_file)

    # Verify saved workbook
    wb_loaded = openpyxl.load_workbook(xlsx_file)
    assert "Riwayat Lisensi" in wb_loaded.sheetnames
    sheet = wb_loaded["Riwayat Lisensi"]
    assert sheet.cell(row=2, column=2).value == "Toko Uji Coba"
    assert sheet.cell(row=2, column=3).value == "MT02-0512-LN24-2133-0119"

def test_license_key_generator_app_ui_lifecycle():
    import tkinter as tk
    try:
        from license_tools.license_key_generator import LicenseKeyGeneratorApp
        app = LicenseKeyGeneratorApp()
        app.withdraw()

        # Test PIN verification and UI build transition
        assert hasattr(app, "ent_pin")
        app.ent_pin.insert(0, "2026")
        app._verify_pin()

        # Verify 3 tabs are built
        assert app.tab_generator is not None
        assert app.tab_history is not None
        assert app.tab_verify is not None
        assert app.tree_history is not None

        # Clean up
        try:
            app.destroy()
            del app
            import gc
            gc.collect()
        except Exception:
            pass
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")


def test_frozen_config_candidates_resolve_project_license_tools(tmp_path):
    import license_tools.license_key_generator as lkg

    fake_root = tmp_path / "TOKOKU"
    fake_dist = fake_root / "dist"
    fake_bundle = tmp_path / "_MEI12345"
    fake_cfg_file = tmp_path / "LocalAppData" / "TOKOKU_DevSuite" / ".dev_config.json"

    with patch.object(lkg, "PROJECT_ROOT", str(fake_root)), \
         patch.object(lkg, "APP_DIR", str(fake_dist)), \
         patch.object(lkg, "BUNDLE_DIR", str(fake_bundle)), \
         patch.object(lkg, "CONFIG_FILE_PATH", str(fake_cfg_file)):
        candidates = lkg.get_config_candidates()

    assert os.path.normpath(str(fake_cfg_file)) in candidates
    assert os.path.normpath(str(fake_root / "license_tools" / ".dev_config.json")) in candidates
    assert all(os.path.dirname(c) != os.path.normpath(str(fake_bundle)) for c in candidates)


def test_validate_private_key_hex_rejects_mismatched_key():
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption
    from license_tools.license_key_generator import validate_private_key_hex

    random_priv = ed25519.Ed25519PrivateKey.generate()
    random_hex = random_priv.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()).hex()

    with pytest.raises(ValueError, match="Public Key"):
        validate_private_key_hex(random_hex)
    with pytest.raises(ValueError, match="64 karakter"):
        validate_private_key_hex("abcd")
    with pytest.raises(ValueError, match="heksadesimal"):
        validate_private_key_hex("z" * 64)


def test_save_dev_config_raises_on_write_error(tmp_path):
    import license_tools.license_key_generator as lkg

    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x", encoding="utf-8")
    bad_cfg_path = str(blocker / ".dev_config.json")

    with patch.object(lkg, "CONFIG_FILE_PATH", bad_cfg_path):
        with pytest.raises(OSError):
            save_dev_config({"default_app_code": "MT02"})



