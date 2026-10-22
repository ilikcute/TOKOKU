import pytest
import os
import sys
import json

if sys.platform != "win32":
    pytest.skip("winreg is only available on Windows", allow_module_level=True)

import winreg
from desktop.views.activation_dialog import (
    get_machine_hardware_id,
    get_all_machine_hardware_ids,
    is_hardware_id_matched,
    check_license_status,
    save_registry_activation,
    calculate_activation_blocks,
    calculate_digital_signature,
    REG_PATH,
    read_license_backup,
    save_license_backup
)

def test_multi_nic_hardware_id_recognition():
    current_hwid = get_machine_hardware_id()
    assert current_hwid.startswith("HW-")
    assert is_hardware_id_matched(current_hwid) is True
    
    # Fake HWID should be rejected
    assert is_hardware_id_matched("HW-FAKE-9999") is False

def test_license_self_healing_from_registry_cleaner_wipe():
    # 1. Pastikan lisensi aktif saat ini
    lic = check_license_status()
    assert lic["status"] == "ACTIVATED", f"License should be activated! Details: {lic}"
    
    # 2. Simulasi pembersih pihak ketiga menghapus Registry
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_ALL_ACCESS)
    winreg.DeleteValue(key, "IsActivated")
    winreg.DeleteValue(key, "ActivationKey")
    winreg.CloseKey(key)
    
    # 3. Panggil check_license_status()
    # Mekanisme Self-Healing harus membaca backup file dan memulihkan Registry kembali
    lic_after = check_license_status()
    assert lic_after["status"] == "ACTIVATED"
    assert lic_after["serial"] == lic["serial"]
    
    # 4. Verifikasi bahwa Registry telah dipulihkan secara otomatis
    key_verify = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ)
    is_act, _ = winreg.QueryValueEx(key_verify, "IsActivated")
    serial_val, _ = winreg.QueryValueEx(key_verify, "ActivationKey")
    winreg.CloseKey(key_verify)
    
    assert is_act == 1
    assert serial_val == lic["serial"]

def test_tamper_rejection_security():
    # Registry injection dengan Hardware ID acak mesin lain harus ditolak
    fake_hwid = "HW-FAKE-0001"
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_ALL_ACCESS)
    winreg.SetValueEx(key, "HardwareID", 0, winreg.REG_SZ, fake_hwid)
    winreg.CloseKey(key)
    
    # Temporarily hide backup files to test tamper detection without self-healing override
    from desktop.views.activation_dialog import get_license_backup_paths
    backup_paths = get_license_backup_paths()
    backups = {}
    for p in backup_paths:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                backups[p] = f.read()
            os.remove(p)
            
    try:
        tampered_lic = check_license_status()
        assert tampered_lic["status"] != "ACTIVATED", "Tampered hardware ID must not be activated!"
    finally:
        # Restore backups
        for p, content in backups.items():
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)
        # Restore real activation
        check_license_status()
