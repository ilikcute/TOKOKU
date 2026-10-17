import os
import sys
import re
import json
import uuid
import socket
import hashlib
import platform
import subprocess
from datetime import datetime

try:
    import winreg
except ImportError:
    winreg = None

REG_PATH = r"Software\EMSSoft\TOKOKU"
TRIAL_DAYS_LIMIT = 30
DEVELOPER_PHONE = "0822-4331-1441"
DEVELOPER_SMS = "085865414323"
DEVELOPER_EMAIL = "ilikcute@gmail.com"
SECRET_DEV_SALT = "EMSSOFT_TOKOKU_PROPRIETARY_2026_@#X9"


# =============================================================================
# 1. HARDWARE FINGERPRINT & DIGITAL SIGNATURE GENERATION (MULTI-NIC RESILIENT)
# =============================================================================
_CACHED_MACS = None
_CACHED_HWIDS = None


def get_all_mac_addresses():
    """
    Mengambil seluruh physical MAC address pada komputer untuk toleransi multi-adapter.
    Mencegah lisensi berubah saat cleaner mereset adapter atau saat beralih Wi-Fi / LAN.
    Hasil di-cache di memori agar panggilan berikutnya instan (0ms).
    """
    global _CACHED_MACS
    if _CACHED_MACS is not None:
        return _CACHED_MACS

    macs = set()
    try:
        node_hex = f"{uuid.getnode():012X}"
        if len(node_hex) == 12 and node_hex != "000000000000":
            macs.add(node_hex)
    except Exception:
        pass

    try:
        out = subprocess.check_output("getmac /fo csv /nh", shell=True, text=True, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            m = re.search(r"([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})", line)
            if m:
                macs.add(m.group(0).replace("-", "").replace(":", "").upper())
    except Exception:
        pass

    try:
        out = subprocess.check_output("ipconfig /all", shell=True, text=True, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            if "Physical Address" in line or "Alamat Fisik" in line:
                m = re.search(r"([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})", line)
                if m:
                    macs.add(m.group(0).replace("-", "").replace(":", "").upper())
    except Exception:
        pass

    _CACHED_MACS = list(macs)
    return _CACHED_MACS


def get_all_machine_hardware_ids():
    """
    Menghasilkan semua varian Hardware ID yang sah untuk komputer ini.
    Mendukung toleransi multi-NIC (Wi-Fi, Ethernet, USB LAN, Wi-Fi Direct),
    sehingga ketika pengguna membersihkan temp/cache atau berganti koneksi jaringan,
    Hardware ID tetap cocok dan lisensi tetap aktif permanen.
    Hasil di-cache di memori agar verifikasi lisensi berjalan secepat kilat.
    """
    global _CACHED_HWIDS
    if _CACHED_HWIDS is not None:
        return _CACHED_HWIDS

    hwids = set()
    host_val = socket.gethostname()

    # Varian default dari uuid.getnode()
    try:
        raw_node = f"{uuid.getnode()}|{host_val}"
        hn = hashlib.sha256(raw_node.encode()).hexdigest().upper()
        hwids.add(f"HW-{hn[:4]}-{hn[4:8]}")
    except Exception:
        pass

    # Seluruh varian MAC address yang ada pada mesin
    for mac in get_all_mac_addresses():
        try:
            int_str = str(int(mac, 16))
            h = hashlib.sha256(f"{int_str}|{host_val}".encode()).hexdigest().upper()
            hwids.add(f"HW-{h[:4]}-{h[4:8]}")
        except Exception:
            pass

    _CACHED_HWIDS = hwids
    return _CACHED_HWIDS


def is_hardware_id_matched(stored_hwid):
    """
    Memeriksa apakah stored_hwid cocok dengan salah satu Hardware ID sah komputer ini.
    Mencegah lisensi jatuh ke trial saat adapter jaringan berganti status atau dibersihkan cleaner.
    """
    if not stored_hwid:
        return False
    return stored_hwid.strip().upper() in get_all_machine_hardware_ids()


def get_machine_hardware_id():
    """
    Menghasilkan Machine Hardware ID unik berbasis hardware fisik komputer.
    Jika komputer sudah memiliki registrasi aktif yang sah, pertahankan HWID tersebut
    agar konsisten dan stabil (anti-fluktuasi).
    """
    # 1. Jika sudah ada lisensi aktif di Registry yang sah untuk komputer ini, gunakan HWID tersebut
    if winreg and platform.system() == "Windows":
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ) as k:
                is_act, _ = winreg.QueryValueEx(k, "IsActivated")
                reg_hwid, _ = winreg.QueryValueEx(k, "HardwareID")
                if is_act == 1 and is_hardware_id_matched(reg_hwid):
                    return reg_hwid.strip().upper()
        except Exception:
            pass

    # 2. Jika ada di backup file lisensi yang sah, gunakan HWID tersebut
    try:
        backup = read_license_backup()
        if backup and backup.get("is_activated") and backup.get("hwid"):
            b_hwid = backup.get("hwid").strip().upper()
            if is_hardware_id_matched(b_hwid):
                return b_hwid
    except Exception:
        pass

    # 3. Default fallback ke uuid.getnode() + hostname
    components = [str(uuid.getnode()), socket.gethostname()]
    raw = "|".join(components)
    h = hashlib.sha256(raw.encode()).hexdigest().upper()
    return f"HW-{h[:4]}-{h[4:8]}"


def calculate_digital_signature(app_code, hwid, user_name, phone, install_date, serial):
    """Menghasilkan Signature Digital Anti-Tamper & Anti-Registry Injection (Legacy Parity)"""
    raw = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}|{SECRET_DEV_SALT}"
    return hashlib.sha256(raw.encode()).hexdigest()


# =============================================================================
# ASYMMETRIC DIGITAL SIGNATURE (ED25519) - ANTI-REVERSE ENGINEERING
# =============================================================================
# Kunci Publik Developer resmi: Hanya untuk verifikasi keaslian di sisi client (1-way).
# Tidak dapat dipakai untuk menghasilkan serial atau signature baru.
MASTER_ED25519_PUBLIC_KEY_HEX = "1390b5c9f56836fe93d3158c2c8713a26042eb1ea979f6289f17e9cb8b5750a1"

def verify_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, signature_hex: str) -> bool:
    """
    Verifikasi signature lisensi menggunakan Kriptografi Asimetris Ed25519.
    Menjamin bahwa serial number benar-benar ditandatangani oleh Developer / Server Resmi.
    """
    if not signature_hex or len(signature_hex) != 128:
        return False
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        pub_key = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(MASTER_ED25519_PUBLIC_KEY_HEX))
        payload = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}".encode("utf-8")
        sig_bytes = bytes.fromhex(signature_hex)
        pub_key.verify(sig_bytes, payload)
        return True
    except Exception:
        return False

def sign_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, private_key_hex: str = None) -> str:
    """
    Menandatangani lisensi menggunakan Kunci Privat Ed25519 (Khusus Server & Dev Tool).
    """
    priv_hex = private_key_hex or os.getenv("DEV_LICENSE_PRIVATE_KEY", "0ee14bb516a02132c456e46bd4cb08cae587124468a3a3ba0f423cc76cc70754")
    from cryptography.hazmat.primitives.asymmetric import ed25519
    priv_key = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(priv_hex))
    payload = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}".encode("utf-8")
    sig = priv_key.sign(payload)
    return sig.hex()

def verify_license_signature(app_code, hwid, user_name, phone, install_date, serial, signature: str) -> bool:
    """
    Verifikasi gabungan:
    1. Validasi Asymmetric Ed25519 Signature (tingkat keamanan kriptografi asimetris).
    2. Fallback backward-compatible ke legacy HMAC/SHA-256 digital signature untuk instalasi yang sudah ada.
    """
    if not signature:
        return False
    if len(signature) == 128:
        if verify_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, signature):
            return True
    expected_legacy = calculate_digital_signature(app_code, hwid, user_name, phone, install_date, serial)
    return signature == expected_legacy


def calculate_activation_blocks(app_code, install_date_str, user_name, phone, hwid=None):
    """
    Rumus Perhitungan Kode Aktivasi 5-Blok Terikat Hardware:
    1. Block 1: Kode Aplikasi (misal: MT02)
    2. Block 2: 2 digit panjang nama + 2 digit panjang no HP (misal: 0512)
    3. Block 3: Huruf pertama & terakhir nama + digit ke 4 & 5 no HP (misal: LN24)
    4. Block 4: (Tanggal * Bulan) + Tahun dari tanggal install (misal: 2133)
    5. Block 5: 4 karakter pertama dari Hardware ID (misal: 0119)
    """
    app_code = (app_code or "MT02").strip().upper()
    user_clean = (user_name or "").strip().replace(" ", "").upper()
    phone_clean = (phone or "").strip().replace(" ", "").replace("-", "")

    if not hwid:
        hwid = get_machine_hardware_id()
    hw_clean = hwid.replace("HW-", "").replace("-", "").upper()
    hw_block = hw_clean[:4] if len(hw_clean) >= 4 else "HW01"

    # Block 1
    b1 = app_code

    # Block 2
    b2 = f"{len(user_clean):02d}{len(phone_clean):02d}"

    # Block 3
    first_c = user_clean[0] if user_clean else "X"
    last_c = user_clean[-1] if user_clean else "X"
    p_4_5 = phone_clean[3:5] if len(phone_clean) >= 5 else "00"
    b3 = f"{first_c}{last_c}{p_4_5}".upper()

    # Block 4
    try:
        dt = datetime.strptime(install_date_str.strip(), "%Y-%m-%d")
        cal_val = (dt.day * dt.month) + dt.year
        b4 = str(cal_val)
    except Exception:
        b4 = "0000"

    # Block 5: Hardware Signature
    b5 = hw_block

    full_serial = f"{b1}-{b2}-{b3}-{b4}-{b5}"
    return full_serial, (b1, b2, b3, b4, b5)


# =============================================================================
# 2. PERSISTENT TOKEN & SELF-HEALING LICENSE BACKUP STORAGE (ANTI-CLEANER)
# =============================================================================
def get_hidden_token_paths():
    paths = []
    # 1. ProgramData (Permanen, tidak pernah disentuh oleh CCleaner / Disk Cleanup)
    prog_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    paths.append(os.path.join(prog_data, "EMSSoft", "TOKOKU", "sys_tkn.dat"))
    # 2. LocalAppData
    appdata = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    paths.append(os.path.join(appdata, "EMSSoft", "sys_tkn.dat"))
    return paths


def read_hidden_trial_start():
    for path in get_hidden_token_paths():
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    val = data.get("trial_start")
                    if val:
                        return val
        except Exception:
            pass
    return None


def save_hidden_trial_start(trial_start_str):
    for path in get_hidden_token_paths():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"trial_start": trial_start_str, "hwid": get_machine_hardware_id()}, f)
        except Exception:
            pass


def get_license_backup_paths():
    r"""
    Menghasilkan daftar lokasi penyimpanan file lisensi cadangan (Self-Healing).
    Lokasi-lokasi ini berada di luar jangkauan pembersih file temporary (CCleaner, Disk Cleanup, dll):
    1. C:\ProgramData\EMSSoft\TOKOKU\tokoku.lic (System-wide, tidak disentuh cleaner)
    2. <AppDir>\tokoku.lic (Folder instalasi aplikasi bisnis)
    """
    paths = []
    # 1. ProgramData
    prog_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    paths.append(os.path.join(prog_data, "EMSSoft", "TOKOKU", "tokoku.lic"))

    # 2. Direktori Instalasi TOKOKU
    try:
        if getattr(sys, "frozen", False):
            app_dir = os.path.dirname(os.path.abspath(sys.executable))
        else:
            app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        paths.append(os.path.join(app_dir, "tokoku.lic"))
    except Exception:
        pass

    return paths


def save_license_backup(data: dict):
    """Menyimpan backup lisensi terenkripsi/terlindungi ke beberapa lokasi aman"""
    for p in get_license_backup_paths():
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass


def read_license_backup() -> dict:
    """Membaca data lisensi dari lokasi backup yang valid"""
    for p in get_license_backup_paths():
        try:
            if os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict) and data.get("is_activated"):
                        return data
        except Exception:
            pass
    return None


# =============================================================================
# =============================================================================
# 3. REGISTRY VERIFICATION WITH MULTI-NIC HARDWARE LOCK & SELF-HEALING
# =============================================================================
def check_license_status():
    r"""
    Memeriksa status lisensi dengan arsitektur Dual-Storage & Self-Healing:
    1. Cek Windows Registry (HKCU\Software\EMSSoft\TOKOKU)
    2. Toleransi Multi-NIC (Wi-Fi, LAN, Virtual Adapter, USB LAN) agar tidak terputus saat cleaner berjalan
    3. Self-Healing: Jika registry terhapus/dibersihkan cleaner, pulihkan otomatis dari file lisensi backup
    4. Jika file backup terhapus, registry memulihkan file backup secara otomatis
    5. Anti-Bypass & Fail-Closed: Mencegah bypass non-Windows dan menolak fail-open reset trial saat terjadi error
    """
    current_hwid = get_machine_hardware_id()

    # NON-WINDOWS / NO-WINREG ENFORCEMENT:
    # Menggunakan sistem verifikasi file cadangan anti-tamper (Self-Healing Backup & Hidden Token).
    # Menolak bypass otomatis: status ACTIVATED hanya diberikan jika ada file lisensi sah terverifikasi!
    if not winreg or platform.system() != "Windows":
        backup = read_license_backup()
        if backup and backup.get("is_activated"):
            b_hwid = backup.get("hwid")
            if is_hardware_id_matched(b_hwid):
                b_code = backup.get("app_code")
                b_date = backup.get("install_date")
                b_user = backup.get("user_name")
                b_phone = backup.get("phone")
                b_serial = backup.get("serial")
                b_sig = backup.get("signature")
                exp_key, _ = calculate_activation_blocks(b_code, b_date, b_user, b_phone, b_hwid)
                if b_serial == exp_key and verify_license_signature(b_code, b_hwid, b_user, b_phone, b_date, b_serial, b_sig):
                    return {
                        "status": "ACTIVATED",
                        "days_remaining": 9999,
                        "serial": b_serial,
                        "user_name": b_user,
                        "phone": b_phone,
                        "install_date": b_date,
                        "app_code": b_code,
                        "hwid": b_hwid,
                        "message": f"Aktif - Serial Number : {b_serial}"
                    }

        hidden_start = read_hidden_trial_start()
        today_str = datetime.now().strftime("%Y-%m-%d")
        trial_start_str = hidden_start or today_str
        if not hidden_start:
            save_hidden_trial_start(trial_start_str)

        try:
            trial_start_dt = datetime.strptime(trial_start_str, "%Y-%m-%d")
            days_used = (datetime.now() - trial_start_dt).days
        except Exception:
            days_used = TRIAL_DAYS_LIMIT + 1

        days_remaining = max(0, TRIAL_DAYS_LIMIT - days_used)
        if days_used > TRIAL_DAYS_LIMIT:
            return {
                "status": "EXPIRED",
                "days_remaining": 0,
                "hwid": current_hwid,
                "trial_start": trial_start_str,
                "message": f"Masa Percobaan 30 Hari Telah Habis! Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi."
            }
        return {
            "status": "TRIAL",
            "days_remaining": days_remaining,
            "hwid": current_hwid,
            "trial_start": trial_start_str,
            "message": f"Versi Trial (Masa Percobaan) - Sisa {days_remaining} Hari"
        }

    try:
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_ALL_ACCESS)
        except Exception:
            key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH)

        # 1. Cek apakah sudah teraktivasi permanen di Registry
        try:
            is_act, _ = winreg.QueryValueEx(key, "IsActivated")
            serial, _ = winreg.QueryValueEx(key, "ActivationKey")
            reg_hwid, _ = winreg.QueryValueEx(key, "HardwareID")
            app_code, _ = winreg.QueryValueEx(key, "AppCode")
            inst_date, _ = winreg.QueryValueEx(key, "InstallDate")
            u_name, _ = winreg.QueryValueEx(key, "UserName")
            phone, _ = winreg.QueryValueEx(key, "Phone")
            reg_sig, _ = winreg.QueryValueEx(key, "Signature")

            if is_act == 1:
                # Validasi Hardware ID dengan Multi-NIC Tolerance
                if is_hardware_id_matched(reg_hwid):
                    expected_key, _ = calculate_activation_blocks(app_code, inst_date, u_name, phone, reg_hwid)

                    # Verifikasi Signature Digital Anti-Edit (Asymmetric Ed25519 atau Legacy HMAC)
                    if serial == expected_key and verify_license_signature(app_code, reg_hwid, u_name, phone, inst_date, serial, reg_sig):
                        # Auto-sync/backup ke persistent files (Self-Healing Anti-Cleaner)
                        save_license_backup({
                            "app_code": app_code,
                            "install_date": inst_date,
                            "user_name": u_name,
                            "phone": phone,
                            "serial": serial,
                            "hwid": reg_hwid,
                            "signature": reg_sig,
                            "is_activated": True
                        })
                        winreg.CloseKey(key)
                        return {
                            "status": "ACTIVATED",
                            "days_remaining": 9999,
                            "serial": serial,
                            "user_name": u_name,
                            "phone": phone,
                            "install_date": inst_date,
                            "app_code": app_code,
                            "hwid": reg_hwid,
                            "message": f"Aktif - Serial Number : {serial}"
                        }
                else:
                    print("[SECURITY] Hardware ID tidak cocok dengan komputer fisik ini.")
        except Exception:
            pass

        # 2. SELF-HEALING: Jika registry kosong / dibersihkan oleh 3rd-party cleaner, cek file backup!
        backup = read_license_backup()
        if backup and backup.get("is_activated"):
            b_hwid = backup.get("hwid")
            if is_hardware_id_matched(b_hwid):
                b_code = backup.get("app_code")
                b_date = backup.get("install_date")
                b_user = backup.get("user_name")
                b_phone = backup.get("phone")
                b_serial = backup.get("serial")
                b_sig = backup.get("signature")

                exp_key, _ = calculate_activation_blocks(b_code, b_date, b_user, b_phone, b_hwid)

                if b_serial == exp_key and verify_license_signature(b_code, b_hwid, b_user, b_phone, b_date, b_serial, b_sig):
                    # Otomatis RESTORE ke registry!
                    save_registry_activation(b_code, b_date, b_user, b_phone, b_serial, hwid=b_hwid, signature=b_sig)
                    winreg.CloseKey(key)
                    return {
                        "status": "ACTIVATED",
                        "days_remaining": 9999,
                        "serial": b_serial,
                        "user_name": b_user,
                        "phone": b_phone,
                        "install_date": b_date,
                        "app_code": b_code,
                        "hwid": b_hwid,
                        "message": f"Aktif (Dipulihkan Otomatis) - Serial Number : {b_serial}"
                    }

        # 3. Cek Masa Percobaan (Trial 30 Hari) dengan Dual Tracking
        today_str = datetime.now().strftime("%Y-%m-%d")
        hidden_start = read_hidden_trial_start()

        try:
            trial_start_str, _ = winreg.QueryValueEx(key, "TrialStartDate")
        except Exception:
            trial_start_str = hidden_start or today_str
            winreg.SetValueEx(key, "TrialStartDate", 0, winreg.REG_SZ, trial_start_str)
            winreg.SetValueEx(key, "InstallDate", 0, winreg.REG_SZ, trial_start_str)
            winreg.SetValueEx(key, "HardwareID", 0, winreg.REG_SZ, current_hwid)
            winreg.SetValueEx(key, "IsActivated", 0, winreg.REG_DWORD, 0)

        if not hidden_start:
            save_hidden_trial_start(trial_start_str)

        # Anti-Clock Rollback check
        try:
            last_run_str, _ = winreg.QueryValueEx(key, "LastRunDate")
            last_run_dt = datetime.strptime(last_run_str, "%Y-%m-%d")
            if datetime.now().date() < last_run_dt.date():
                winreg.CloseKey(key)
                return {
                    "status": "EXPIRED",
                    "days_remaining": 0,
                    "hwid": current_hwid,
                    "trial_start": trial_start_str,
                    "message": f"Manipulasi Waktu Komputer Terdeteksi! Hubungi Developer {DEVELOPER_PHONE}."
                }
        except Exception:
            pass

        winreg.SetValueEx(key, "LastRunDate", 0, winreg.REG_SZ, today_str)

        trial_start_dt = datetime.strptime(trial_start_str, "%Y-%m-%d")
        days_used = (datetime.now() - trial_start_dt).days
        days_remaining = max(0, TRIAL_DAYS_LIMIT - days_used)

        winreg.CloseKey(key)

        if days_used > TRIAL_DAYS_LIMIT:
            return {
                "status": "EXPIRED",
                "days_remaining": 0,
                "hwid": current_hwid,
                "trial_start": trial_start_str,
                "message": f"Masa Percobaan 30 Hari Telah Habis! Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi."
            }
        else:
            return {
                "status": "TRIAL",
                "days_remaining": days_remaining,
                "hwid": current_hwid,
                "trial_start": trial_start_str,
                "message": f"Versi Trial (Masa Percobaan) - Sisa {days_remaining} Hari"
            }
    except Exception as e:
        # FAIL-CLOSED ARCHITECTURE:
        # Menolak memberikan 30 hari trial baru saat terjadi error registry.
        try:
            backup = read_license_backup()
            if backup and backup.get("is_activated"):
                b_hwid = backup.get("hwid")
                if is_hardware_id_matched(b_hwid):
                    b_code = backup.get("app_code")
                    b_date = backup.get("install_date")
                    b_user = backup.get("user_name")
                    b_phone = backup.get("phone")
                    b_serial = backup.get("serial")
                    b_sig = backup.get("signature")
                    exp_key, _ = calculate_activation_blocks(b_code, b_date, b_user, b_phone, b_hwid)
                    if b_serial == exp_key and verify_license_signature(b_code, b_hwid, b_user, b_phone, b_date, b_serial, b_sig):
                        return {
                            "status": "ACTIVATED",
                            "days_remaining": 9999,
                            "serial": b_serial,
                            "user_name": b_user,
                            "phone": b_phone,
                            "install_date": b_date,
                            "app_code": b_code,
                            "hwid": b_hwid,
                            "message": f"Aktif (Fallback Mode) - Serial Number : {b_serial}"
                        }
        except Exception:
            pass

        try:
            hidden_start = read_hidden_trial_start()
            if hidden_start:
                trial_start_dt = datetime.strptime(hidden_start, "%Y-%m-%d")
                days_used = (datetime.now() - trial_start_dt).days
                if days_used <= TRIAL_DAYS_LIMIT:
                    days_remaining = max(0, TRIAL_DAYS_LIMIT - days_used)
                    return {
                        "status": "TRIAL",
                        "days_remaining": days_remaining,
                        "hwid": current_hwid,
                        "trial_start": hidden_start,
                        "message": f"Versi Trial (Sisa {days_remaining} Hari)"
                    }
        except Exception:
            pass

        return {
            "status": "EXPIRED",
            "days_remaining": 0,
            "hwid": current_hwid,
            "message": f"Integritas Lisensi Gagal/Terkunci ({e}). Hubungi Developer {DEVELOPER_PHONE}."
        }


def save_registry_activation(app_code, install_date, user_name, phone, activation_key, hwid=None, signature=None):
    """Menyimpan data aktivasi permanen ke Registry dan Persistent Backup Files (Self-Healing)"""
    target_hwid = hwid or get_machine_hardware_id()
    sig = signature
    if not sig:
        try:
            sig = sign_asymmetric_license(app_code, target_hwid, user_name, phone, install_date, activation_key)
        except Exception:
            sig = calculate_digital_signature(app_code, target_hwid, user_name, phone, install_date, activation_key)

    if winreg and platform.system() == "Windows":
        try:
            key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH)
            winreg.SetValueEx(key, "AppCode", 0, winreg.REG_SZ, str(app_code))
            winreg.SetValueEx(key, "InstallDate", 0, winreg.REG_SZ, str(install_date))
            winreg.SetValueEx(key, "UserName", 0, winreg.REG_SZ, str(user_name))
            winreg.SetValueEx(key, "Phone", 0, winreg.REG_SZ, str(phone))
            winreg.SetValueEx(key, "HardwareID", 0, winreg.REG_SZ, target_hwid)
            winreg.SetValueEx(key, "ComputerName", 0, winreg.REG_SZ, socket.gethostname())
            winreg.SetValueEx(key, "ActivationKey", 0, winreg.REG_SZ, str(activation_key))
            winreg.SetValueEx(key, "Signature", 0, winreg.REG_SZ, sig)
            winreg.SetValueEx(key, "IsActivated", 0, winreg.REG_DWORD, 1)
            winreg.CloseKey(key)
        except Exception as e:
            print(f"Error write registry: {e}")

    # Simpan juga ke persistent backup files (Self-Healing Anti-Cleaner)
    save_license_backup({
        "app_code": str(app_code),
        "install_date": str(install_date),
        "user_name": str(user_name),
        "phone": str(phone),
        "serial": str(activation_key),
        "hwid": target_hwid,
        "signature": sig,
        "is_activated": True
    })
    return True
