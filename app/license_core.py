"""
MODUL INTI KRIPTOGRAFI LISENSI TOKOKU (app.license_core)
Menangani verifikasi Hardware ID, perhitungan blok aktivasi,
dan validasi tanda tangan digital asimetris Ed25519 (fail-closed).
"""
import os
import sys
import re
import json
import uuid
import socket
import hashlib
import hmac
import platform
import subprocess
from datetime import datetime, timedelta, timezone
import logging
logger = logging.getLogger(__name__)

_WIB_TZ = timezone(timedelta(hours=7))


def _now_wib_naive() -> datetime:
    """Mengembalikan datetime lokal WIB (UTC+7) naive untuk konsistensi evaluasi trial."""
    try:
        from app.utils.timezone import get_now_wib_naive
        return get_now_wib_naive()
    except Exception:
        return datetime.now(_WIB_TZ).replace(tzinfo=None)


def _evaluate_trial_window(trial_start_str: str, current_hwid: str, now_dt: datetime, rollback_ref_dt: datetime = None, fallback_err: str = None):
    """Evaluasi status masa percobaan (30 hari) secara seragam dan fail-closed."""
    try:
        trial_start_dt = datetime.strptime(trial_start_str, "%Y-%m-%d")
    except Exception:
        return {
            "status": "EXPIRED",
            "days_remaining": 0,
            "hwid": current_hwid,
            "trial_start": trial_start_str,
            "message": f"Masa Percobaan 30 Hari Telah Habis! Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi.",
        }
    ref_dt = rollback_ref_dt or trial_start_dt
    if now_dt.date() < ref_dt.date():
        return {
            "status": "EXPIRED",
            "days_remaining": 0,
            "hwid": current_hwid,
            "trial_start": trial_start_str,
            "message": f"Manipulasi Waktu Komputer Terdeteksi! Hubungi Developer {DEVELOPER_PHONE}.",
        }
    days_used = (now_dt - trial_start_dt).days
    days_remaining = max(0, TRIAL_DAYS_LIMIT - days_used)
    if days_used >= TRIAL_DAYS_LIMIT:
        return {
            "status": "EXPIRED",
            "days_remaining": 0,
            "hwid": current_hwid,
            "trial_start": trial_start_str,
            "message": f"Masa Percobaan 30 Hari Telah Habis! Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi.",
        }
    msg = (
        f"Versi Trial (Sisa {days_remaining} Hari)"
        if fallback_err
        else f"Versi Trial (Masa Percobaan) - Sisa {days_remaining} Hari"
    )
    return {
        "status": "TRIAL",
        "days_remaining": days_remaining,
        "hwid": current_hwid,
        "trial_start": trial_start_str,
        "message": msg,
    }

try:
    import winreg
except ImportError:
    winreg = None

REG_PATH = r"Software\EMSSoft\TOKOKU"
TRIAL_DAYS_LIMIT = 30
DEVELOPER_PHONE = "0822-4331-1441"
DEVELOPER_SMS = "085865414323"
DEVELOPER_EMAIL = "ilikcute@gmail.com"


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
        out = subprocess.check_output(
            ["getmac", "/fo", "csv", "/nh"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for line in out.splitlines():
            m = re.search(r"([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})", line)
            if m:
                macs.add(m.group(0).replace("-", "").replace(":", "").upper())
    except Exception:
        pass

    try:
        out = subprocess.check_output(
            ["ipconfig", "/all"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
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


# =============================================================================
# ASYMMETRIC DIGITAL SIGNATURE (ED25519) - ANTI-REVERSE ENGINEERING
# =============================================================================
MASTER_ED25519_PUBLIC_KEY_HEX = "52af0aefbf8f3bc8d1b1b58ab5950cefab7a0673e09298e489a21833b9eeda04"

def verify_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, signature_hex: str) -> bool:
    """
    Verifikasi signature lisensi menggunakan Kriptografi Asimetris Ed25519.
    Menjamin bahwa serial number benar-benar ditandatangani oleh Developer / Server Resmi.
    Client hanya memegang kunci publik (1-way verify) dan tidak dapat menghasilkan signature baru.
    """
    if not signature_hex or len(signature_hex) != 128:
        return False
    try:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        import sys
        key_hex = MASTER_ED25519_PUBLIC_KEY_HEX
        if "desktop.license_core" in sys.modules:
            key_hex = getattr(sys.modules["desktop.license_core"], "MASTER_ED25519_PUBLIC_KEY_HEX", key_hex)
        pub_key = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_hex))
        payload = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}".encode("utf-8")
        sig_bytes = bytes.fromhex(signature_hex)
        pub_key.verify(sig_bytes, payload)
        return True
    except Exception:
        return False

def verify_license_signature(app_code, hwid, user_name, phone, install_date, serial, signature: str) -> bool:
    """
    Verifikasi signature lisensi. Hanya Ed25519 yang diterima.
    Legacy SHA-256 tidak lagi diterima karena salt-nya ada di client dan bisa dipalsukan.
    """
    if not signature:
        return False
    return verify_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, signature)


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
    prog_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    paths.append(os.path.join(prog_data, "EMSSoft", "TOKOKU", "sys_tkn.dat"))
    appdata = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    paths.append(os.path.join(appdata, "EMSSoft", "sys_tkn.dat"))
    return paths


def _compute_hidden_trial_mac(hwid: str, trial_start: str, last_run: str | None) -> str:
    msg = f"{hwid.strip().upper()}|{trial_start}|{last_run or ''}".encode("utf-8")
    return hmac.new(b"EMSSoft-TOKOKU-TRIAL-V1", msg, hashlib.sha256).hexdigest()


def read_hidden_trial_state() -> tuple[str | None, str | None]:
    for path in get_hidden_token_paths():
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    t_start = data.get("trial_start")
                    t_last = data.get("last_run")
                    t_hwid = data.get("hwid") or ""
                    t_mac = data.get("mac") or ""
                    if not (t_start and t_mac and is_hardware_id_matched(t_hwid)):
                        continue
                    expected = _compute_hidden_trial_mac(t_hwid, t_start, t_last)
                    if hmac.compare_digest(str(t_mac), expected):
                        return t_start, t_last
        except Exception:
            pass
    return None, None


def read_hidden_trial_start():
    return read_hidden_trial_state()[0]


def save_hidden_trial_start(trial_start_str, last_run_str=None):
    for path in get_hidden_token_paths():
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            hwid = get_machine_hardware_id()
            payload = {
                "trial_start": trial_start_str,
                "hwid": hwid,
                "mac": _compute_hidden_trial_mac(hwid, trial_start_str, last_run_str),
            }
            if last_run_str:
                payload["last_run"] = last_run_str
            with open(path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
        except Exception:
            pass


def get_license_backup_paths():
    """Mengembalikan seluruh kemungkinan lokasi file lisensi (tokoku.lic / toko.lic / backup.dat)."""
    search_dirs = []
    try:
        if getattr(sys, "frozen", False):
            app_dir = os.path.dirname(os.path.abspath(sys.executable))
        else:
            app_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        search_dirs.append(app_dir)
        parent_dir = os.path.dirname(app_dir)
        if parent_dir and parent_dir not in search_dirs:
            search_dirs.append(parent_dir)
    except Exception:
        pass

    try:
        cwd = os.getcwd()
        if cwd not in search_dirs:
            search_dirs.append(cwd)
    except Exception:
        pass

    prog_data = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    search_dirs.append(os.path.join(prog_data, "EMSSoft", "TOKOKU"))
    search_dirs.append(os.path.join(prog_data, "EMSSoft"))

    local_app = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    search_dirs.append(os.path.join(local_app, "EMSSoft", "TOKOKU"))
    search_dirs.append(os.path.join(local_app, "EMSSoft"))
    user_home = os.path.expanduser("~")
    search_dirs.append(user_home)

    # Varian nama file yang didukung (mencegah typo toko.lic vs tokoku.lic)
    filenames = ["tokoku.lic", "toko.lic", "license.lic", "license.json", "license_backup.dat"]

    seen = set()
    paths = []
    for d in search_dirs:
        for fn in filenames:
            p = os.path.normpath(os.path.join(d, fn))
            if p not in seen:
                seen.add(p)
                paths.append(p)
    return paths


def save_license_backup(data: dict):
    """Menyimpan backup lisensi terenkripsi/terlindungi ke beberapa lokasi aman."""
    user_home = os.path.expanduser("~")
    for p in get_license_backup_paths():
        try:
            # Hanya simpan ke path aplikasi terlindungi, hindari Downloads atau root home publik
            if "Downloads" in p or p == os.path.join(user_home, "tokoku.lic"):
                continue
            if os.path.basename(p) == "tokoku.lic":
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
                    if isinstance(data, dict):
                        if data.get("signature") and data.get("serial"):
                            return data
        except Exception:
            pass
    return None


# =============================================================================
# 3. REGISTRY VERIFICATION WITH MULTI-NIC HARDWARE LOCK & SELF-HEALING
# =============================================================================
def check_license_status():
    current_hwid = get_machine_hardware_id()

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

        hidden_start, hidden_last = read_hidden_trial_state()
        if hidden_start is None:
            hidden_start = read_hidden_trial_start()
        now_dt = _now_wib_naive()
        today_str = now_dt.strftime("%Y-%m-%d")
        trial_start_str = hidden_start or today_str
        rollback_ref_dt = None
        if hidden_last:
            try:
                rollback_ref_dt = datetime.strptime(hidden_last, "%Y-%m-%d")
            except Exception:
                rollback_ref_dt = None
        if not hidden_start or not hidden_last or (rollback_ref_dt and now_dt.date() >= rollback_ref_dt.date()):
            save_hidden_trial_start(trial_start_str, last_run_str=today_str)

        return _evaluate_trial_window(trial_start_str, current_hwid, now_dt, rollback_ref_dt=rollback_ref_dt)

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
                if is_hardware_id_matched(reg_hwid):
                    expected_key, _ = calculate_activation_blocks(app_code, inst_date, u_name, phone, reg_hwid)
                    if serial == expected_key and verify_license_signature(app_code, reg_hwid, u_name, phone, inst_date, serial, reg_sig):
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
                    logger.warning("[SECURITY] Hardware ID tidak cocok dengan komputer fisik ini.")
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
        now_dt = _now_wib_naive()
        today_str = now_dt.strftime("%Y-%m-%d")
        hidden_start, hidden_last = read_hidden_trial_state()
        if hidden_start is None:
            hidden_start = read_hidden_trial_start()

        try:
            trial_start_str, _ = winreg.QueryValueEx(key, "TrialStartDate")
        except Exception:
            trial_start_str = hidden_start or today_str
            winreg.SetValueEx(key, "TrialStartDate", 0, winreg.REG_SZ, trial_start_str)
            winreg.SetValueEx(key, "InstallDate", 0, winreg.REG_SZ, trial_start_str)
            winreg.SetValueEx(key, "HardwareID", 0, winreg.REG_SZ, current_hwid)
            winreg.SetValueEx(key, "IsActivated", 0, winreg.REG_DWORD, 0)

        # Anti-Clock Rollback check: jangan pernah mundurkan LastRunDate jika jam sistem dimundurkan
        last_run_dt = None
        try:
            last_run_str, _ = winreg.QueryValueEx(key, "LastRunDate")
            last_run_dt = datetime.strptime(last_run_str, "%Y-%m-%d")
        except Exception:
            last_run_dt = None
        if hidden_last:
            try:
                hidden_last_dt = datetime.strptime(hidden_last, "%Y-%m-%d")
                if last_run_dt is None or hidden_last_dt.date() > last_run_dt.date():
                    last_run_dt = hidden_last_dt
            except Exception:
                pass

        if last_run_dt is None or now_dt.date() >= last_run_dt.date():
            winreg.SetValueEx(key, "LastRunDate", 0, winreg.REG_SZ, today_str)
            save_hidden_trial_start(trial_start_str, last_run_str=today_str)
        elif not hidden_start:
            save_hidden_trial_start(trial_start_str, last_run_str=last_run_dt.strftime("%Y-%m-%d"))

        winreg.CloseKey(key)
        return _evaluate_trial_window(trial_start_str, current_hwid, now_dt, rollback_ref_dt=last_run_dt)
    except Exception as e:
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
            hidden_start, hidden_last = read_hidden_trial_state()
            if hidden_start:
                rollback_ref_dt = None
                if hidden_last:
                    try:
                        rollback_ref_dt = datetime.strptime(hidden_last, "%Y-%m-%d")
                    except Exception:
                        rollback_ref_dt = None
                res = _evaluate_trial_window(
                    hidden_start, current_hwid, _now_wib_naive(),
                    rollback_ref_dt=rollback_ref_dt, fallback_err=str(e),
                )
                if res.get("status") == "TRIAL" or "Manipulasi" in res.get("message", ""):
                    return res
        except Exception:
            pass

        return {
            "status": "EXPIRED",
            "days_remaining": 0,
            "hwid": current_hwid,
            "message": f"Integritas Lisensi Gagal/Terkunci ({e}). Hubungi Developer {DEVELOPER_PHONE}."
        }


def save_registry_activation(app_code, install_date, user_name, phone, activation_key, hwid=None, signature=None):
    """Menyimpan data aktivasi permanen ke Registry dan Persistent Backup Files (Self-Healing)."""
    target_hwid = hwid or get_machine_hardware_id()
    sig = signature
    if not sig or not verify_asymmetric_license(
        app_code, target_hwid, user_name, phone, install_date, activation_key, sig
    ):
        return False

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
            logger.warning(f"Error write registry: {e}")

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
