import pytest
from desktop.license_core import (
    calculate_activation_blocks,
    get_machine_hardware_id,
    is_hardware_id_matched,
    REG_PATH
)
from desktop.views.activation_dialog import (
    calculate_activation_blocks as view_calc_blocks,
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

def test_single_source_of_truth_parity():
    # Verify that activation_dialog re-exports identical functions
    assert view_calc_blocks is calculate_activation_blocks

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
    assert not any("Downloads" in p for p in paths)


def test_trial_day_30_expired_and_hidden_token_hmac(tmp_path, monkeypatch):
    from datetime import datetime, timedelta
    import json
    from app import license_core

    now_dt = datetime(2026, 12, 17, 12, 0, 0)
    day30_start = (now_dt - timedelta(days=30)).strftime("%Y-%m-%d")
    res = license_core._evaluate_trial_window(day30_start, "HW-A1B2-C3D4", now_dt)
    assert res["status"] == "EXPIRED"
    assert res["days_remaining"] == 0

    tok_file = tmp_path / "sys_tkn.dat"
    monkeypatch.setattr(license_core, "get_hidden_token_paths", lambda: [str(tok_file)])
    monkeypatch.setattr(license_core, "is_hardware_id_matched", lambda h: h == "HW-A1B2-C3D4")
    monkeypatch.setattr(license_core, "get_machine_hardware_id", lambda: "HW-A1B2-C3D4")
    license_core.save_hidden_trial_start("2026-12-01", "2026-12-10")
    assert license_core.read_hidden_trial_state() == ("2026-12-01", "2026-12-10")

    data = json.loads(tok_file.read_text(encoding="utf-8"))
    data["trial_start"] = "2099-01-01"
    tok_file.write_text(json.dumps(data), encoding="utf-8")
    assert license_core.read_hidden_trial_state() == (None, None)

