import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("winreg is only available on Windows", allow_module_level=True)

import winreg
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.hazmat.primitives import serialization as _ser

from desktop.views.activation_dialog import (
    get_machine_hardware_id,
    is_hardware_id_matched,
    check_license_status,
    save_registry_activation,
    calculate_activation_blocks,
    REG_PATH,
    get_license_backup_paths,
)

def _can_write_reg():
    try:
        k = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH)
        winreg.CloseKey(k)
        return True
    except (PermissionError, OSError):
        return False

if not _can_write_reg():
    pytest.skip("HKCU Registry write access denied in sandbox/restricted environment", allow_module_level=True)

TEST_APP_CODE = "MT02"
TEST_INSTALL_DATE = "2026-08-29"
TEST_USER = "Toko Test"
TEST_PHONE = "081234567890"


def _read_reg_values():
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ)
    except OSError:
        return {}
    values = {}
    idx = 0
    while True:
        try:
            name, value, vtype = winreg.EnumValue(key, idx)
        except OSError:
            break
        values[name] = (value, vtype)
        idx += 1
    winreg.CloseKey(key)
    return values


def _write_reg_values(values):
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH)
    for name, (value, vtype) in values.items():
        winreg.SetValueEx(key, name, 0, vtype, value)
    existing = []
    idx = 0
    while True:
        try:
            existing.append(winreg.EnumValue(key, idx)[0])
        except OSError:
            break
        idx += 1
    for name in existing:
        if name not in values:
            winreg.DeleteValue(key, name)
    winreg.CloseKey(key)


@pytest.fixture(autouse=True)
def ephemeral_license(monkeypatch):
    """Aktivasi sementara dengan kunci Ed25519 uji, tanpa menyentuh lisensi asli."""
    priv = ed25519.Ed25519PrivateKey.generate()
    pub_hex = priv.public_key().public_bytes(
        _ser.Encoding.Raw, _ser.PublicFormat.Raw
    ).hex()
    monkeypatch.setattr("desktop.license_core.MASTER_ED25519_PUBLIC_KEY_HEX", pub_hex)

    reg_snapshot = _read_reg_values()
    backup_snapshot = {}
    for path in get_license_backup_paths():
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                backup_snapshot[path] = f.read()
        else:
            backup_snapshot[path] = None

    hwid = get_machine_hardware_id()
    serial, _ = calculate_activation_blocks(
        TEST_APP_CODE, TEST_INSTALL_DATE, TEST_USER, TEST_PHONE, hwid
    )
    payload = f"{TEST_APP_CODE}|{hwid}|{TEST_USER}|{TEST_PHONE}|{TEST_INSTALL_DATE}|{serial}".encode("utf-8")
    sig = priv.sign(payload).hex()
    assert save_registry_activation(
        TEST_APP_CODE, TEST_INSTALL_DATE, TEST_USER, TEST_PHONE, serial,
        hwid=hwid, signature=sig
    ) is True

    yield

    _write_reg_values(reg_snapshot)
    for path, content in backup_snapshot.items():
        if content is None:
            if os.path.exists(path):
                os.remove(path)
        else:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)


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
    backups = {}
    for p in get_license_backup_paths():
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
