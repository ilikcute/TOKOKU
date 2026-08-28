import tkinter as tk
from tkinter import messagebox
import platform
import socket
import subprocess
import hashlib
import uuid
import os
import json
import re
from datetime import datetime

try:
    import winreg
except ImportError:
    winreg = None

from desktop.styles import (
    BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    TEXT_WHITE, TEXT_DARK, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    BG_INPUT_FIELD, BG_INPUT_MUTED, BG_SURFACE_CARD,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_PRIMARY, COLOR_BLUE, COLOR_GREEN, COLOR_WARNING, COLOR_RED,
    FONT_NAME, FONT_MONO, FONT_MONO_NAME, center_window,
    BG_MODAL_CANVAS, BG_MODAL_HEADER, BG_MODAL_CARD, attach_focus_lifecycle
)
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)

REG_PATH = r"Software\EMSSoft\TOKOKU"
TRIAL_DAYS_LIMIT = 30
DEVELOPER_PHONE = "0822-4331-1441"
DEVELOPER_SMS = "085865414323"
DEVELOPER_EMAIL = "ilikcute@gmail.com"
SECRET_DEV_SALT = "EMSSOFT_TOKOKU_PROPRIETARY_2026_@#X9"

# =============================================================================
# 1. HARDWARE FINGERPRINT & DIGITAL SIGNATURE GENERATION (MULTI-NIC RESILIENT)
# =============================================================================
def get_all_mac_addresses():
    """
    Mengambil seluruh physical MAC address pada komputer untuk toleransi multi-adapter.
    Mencegah lisensi berubah saat cleaner mereset adapter atau saat beralih Wi-Fi / LAN.
    """
    macs = set()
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

    return list(macs)

def get_all_machine_hardware_ids():
    """
    Menghasilkan semua varian Hardware ID yang sah untuk komputer ini.
    Mendukung toleransi multi-NIC (Wi-Fi, Ethernet, USB LAN, Wi-Fi Direct),
    sehingga ketika pengguna membersihkan temp/cache atau berganti koneksi jaringan,
    Hardware ID tetap cocok dan lisensi tetap aktif permanen.
    """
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

    return hwids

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
    """Menghasilkan Signature Digital Anti-Tamper & Anti-Registry Injection"""
    raw = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}|{SECRET_DEV_SALT}"
    return hashlib.sha256(raw.encode()).hexdigest()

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
        app_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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
# 3. REGISTRY VERIFICATION WITH MULTI-NIC HARDWARE LOCK & SELF-HEALING
# =============================================================================
def check_license_status():
    r"""
    Memeriksa status lisensi dengan arsitektur Dual-Storage & Self-Healing:
    1. Cek Windows Registry (HKCU\Software\EMSSoft\TOKOKU)
    2. Toleransi Multi-NIC (Wi-Fi, LAN, Virtual Adapter, USB LAN) agar tidak terputus saat cleaner berjalan
    3. Self-Healing: Jika registry terhapus/dibersihkan cleaner, pulihkan otomatis dari file lisensi backup
    4. Jika file backup terhapus, registry memulihkan file backup secara otomatis
    """
    current_hwid = get_machine_hardware_id()

    if not winreg or platform.system() != "Windows":
        return {
            "status": "ACTIVATED",
            "days_remaining": 30,
            "hwid": current_hwid,
            "message": "Lisensi Aktif (Non-Windows)"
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
                    expected_sig = calculate_digital_signature(app_code, reg_hwid, u_name, phone, inst_date, expected_key)

                    # Verifikasi Signature Digital Anti-Edit
                    if serial == expected_key and reg_sig == expected_sig:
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
                exp_sig = calculate_digital_signature(b_code, b_hwid, b_user, b_phone, b_date, exp_key)

                if b_serial == exp_key and b_sig == exp_sig:
                    # Otomatis RESTORE ke registry!
                    save_registry_activation(b_code, b_date, b_user, b_phone, b_serial, hwid=b_hwid)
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
        return {
            "status": "TRIAL",
            "days_remaining": 30,
            "hwid": current_hwid,
            "message": f"Trial Mode ({e})"
        }

def save_registry_activation(app_code, install_date, user_name, phone, activation_key, hwid=None):
    """Menyimpan data aktivasi permanen ke Registry dan Persistent Backup Files (Self-Healing)"""
    target_hwid = hwid or get_machine_hardware_id()
    if not winreg or platform.system() != "Windows":
        return True
    try:
        sig = calculate_digital_signature(app_code, target_hwid, user_name, phone, install_date, activation_key)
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
    except Exception as e:
        print(f"Error write registry: {e}")
        return False


# =============================================================================
# 4. FORM AKTIVASI REFATORED & RESPONSIVE (BEBAS CLIPPING / TERPOTONG)
# =============================================================================
class ActivationDialog(tk.Toplevel):
    def __init__(self, parent, is_mandatory=False, on_success_callback=None):
        super().__init__(parent)
        self.title("Aktivasi Lisensi Aplikasi - Hardware Locked Security")
        self.geometry("1060x610")
        self.minsize(980, 560)
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        self.grab_set()

        self.is_mandatory = is_mandatory
        self.on_success = on_success_callback
        self.current_hwid = get_machine_hardware_id()

        self._build_ui()
        self._load_saved_data()

        center_window(self, 1060, 650, parent)

    def _build_ui(self):
        # 1. TOP HEADER BAR
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_gear = tk.Label(
            header, text="🔑", font=(FONT_NAME, 16),
            bg="#115e59", fg="#ffffff", width=2, height=1, relief="solid", bd=1
        )
        lbl_gear.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Aktivasi Lisensi Aplikasi (Hardware Locked)",
            font=(FONT_NAME, 15, "bold"), fg="#ffffff", bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Sistem Keamanan & Registrasi Lisensi Terikat Hardware ID Komputer Fisik",
            font=(FONT_NAME, 8), fg="#ccfbf1", bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. MAIN BODY CONTAINER (2 EQUAL-HEIGHT CARDS)
        body = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        # --- LEFT CARD: FORM REGISTRASI & SERIAL (WIDTH ~470PX) ---
        left_card = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=16, pady=14, width=470, highlightbackground=BORDER_DEFAULT)
        left_card.pack(side="left", fill="both", padx=(0, 12))
        left_card.pack_propagate(False)

        tk.Label(
            left_card, text="FORM REGISTRASI LISENSI",
            font=(FONT_NAME, 9, "bold"), fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(0, 8))

        form_grid = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        form_grid.pack(fill="x", pady=(0, 6))
        form_grid.columnconfigure(0, weight=0, minsize=140)
        form_grid.columnconfigure(1, weight=1)

        # Row 0: Kode Aplikasi
        tk.Label(form_grid, text="Kode Aplikasi", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_app_code = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_app_code.grid(row=0, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_app_code.insert(0, "MT02")
        attach_focus_lifecycle(self.ent_app_code)

        # Row 1: Nama Pengguna
        tk.Label(form_grid, text="Nama Pengguna", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_user_name = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_user_name.grid(row=1, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_user_name.insert(0, "LIKIN")
        attach_focus_lifecycle(self.ent_user_name)

        # Row 2: Nomor Telepon
        tk.Label(form_grid, text="Nomor Telepon", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=3)
        self.ent_phone = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_phone.grid(row=2, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_phone.insert(0, "082243311441")
        attach_focus_lifecycle(self.ent_phone)

        # Row 3: Hardware ID
        tk.Label(form_grid, text="Hardware ID (HWID)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=3)
        
        hw_box = tk.Frame(form_grid, bg=BG_SURFACE_CARD)
        hw_box.grid(row=3, column=1, sticky="ew", pady=3)
        hw_box.columnconfigure(0, weight=1)

        self.ent_hwid = tk.Entry(hw_box, font=(FONT_NAME, 9, "bold"), bg="#e0f2fe", fg=COLOR_BLUE, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_hwid.grid(row=0, column=0, sticky="ew", padx=(0, 6), ipady=3)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")

        btn_copy_hw = create_btn_outline(
            hw_box, text="Salin", size="sm", command=self._copy_hwid
        )
        btn_copy_hw.grid(row=0, column=1, sticky="e", ipady=1)

        # Row 4: Tanggal Instal
        tk.Label(form_grid, text="Tanggal Instal", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=3)
        self.ent_install_date = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_install_date.grid(row=4, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        attach_focus_lifecycle(self.ent_install_date)

        # Row 5: Kode Aktivasi (5 Kolom Kotak Input)
        tk.Label(form_grid, text="Kode Aktivasi", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=(6, 3))
        
        box_frame = tk.Frame(form_grid, bg=BG_SURFACE_CARD)
        box_frame.grid(row=5, column=1, sticky="ew", pady=(6, 3))
        for i in range(5):
            box_frame.columnconfigure(i, weight=1, uniform="keybox")

        self.ent_k1 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k1.grid(row=0, column=0, sticky="ew", padx=(0, 2), ipady=3)
        self.ent_k2 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k2.grid(row=0, column=1, sticky="ew", padx=2, ipady=3)
        self.ent_k3 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k3.grid(row=0, column=2, sticky="ew", padx=2, ipady=3)
        self.ent_k4 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k4.grid(row=0, column=3, sticky="ew", padx=2, ipady=3)
        self.ent_k5 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k5.grid(row=0, column=4, sticky="ew", padx=(2, 0), ipady=3)

        for ent_k in (self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
            attach_focus_lifecycle(ent_k)

        # Action Buttons Row: Aktifasi & Keluar
        btn_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        btn_bar.pack(fill="x", pady=(10, 8))
        btn_bar.columnconfigure(0, weight=1, uniform="act_btn")
        btn_bar.columnconfigure(1, weight=1, uniform="act_btn")

        self.btn_activate = create_btn_success(
            btn_bar, text="🔑 Aktifkan Sekarang", size="md", command=self._do_activate
        )
        self.btn_activate.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_cancel = create_btn_secondary(
            btn_bar, text="✕ Tutup / Keluar", size="md", command=self._on_close_dialog
        )
        self.btn_cancel.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Status Card (Bawah Kiri)
        self.status_card = tk.Frame(left_card, bg="#f0fdf4", relief="solid", bd=1, padx=10, pady=8, highlightbackground=BORDER_DEFAULT)
        self.status_card.pack(fill="x", side="bottom")

        self.lbl_status = tk.Label(
            self.status_card, text="Memeriksa Status Lisensi...",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg="#f0fdf4", wraplength=420, justify="left"
        )
        self.lbl_status.pack(anchor="w")

        # --- RIGHT CARD: PETUNJUK & FORMAT WHATSAPP (EXPANDED) ---
        right_card = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=18, pady=14, highlightbackground=BORDER_DEFAULT)
        right_card.pack(side="right", fill="both", expand=True)

        tk.Label(
            right_card, text="PETUNJUK CARA MEMINTA KODE AKTIVASI",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        ).pack(fill="x", pady=(0, 8))

        # Steps Grid (Clean vertical layout with full wraplength)
        steps_grid = tk.Frame(right_card, bg=BG_SURFACE_CARD)
        steps_grid.pack(fill="x", pady=(0, 4))
        steps_grid.columnconfigure(0, weight=0, minsize=28)
        steps_grid.columnconfigure(1, weight=1)

        # Step 1
        tk.Label(
            steps_grid, text="[1]", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_PRIMARY, fg="#ffffff", padx=4, pady=1
        ).grid(row=0, column=0, sticky="nw", pady=(0, 6))

        tk.Label(
            steps_grid, text="Lengkapi Nama Pengguna & Nomor Telepon Anda pada form di sebelah kiri.",
            font=(FONT_NAME, 8), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=0, column=1, sticky="w", padx=(8, 0), pady=(0, 6))

        # Step 2
        tk.Label(
            steps_grid, text="[2]", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_PRIMARY, fg="#ffffff", padx=4, pady=1
        ).grid(row=1, column=0, sticky="nw", pady=(0, 6))

        tk.Label(
            steps_grid, text=f"Klik tombol di bawah untuk menyalin pesan otomatis, lalu kirim ke WhatsApp Developer ({DEVELOPER_PHONE}).",
            font=(FONT_NAME, 8), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(0, 6))

        # 1-Click Copy WhatsApp Message Button
        btn_copy_all = create_btn_success(
            right_card, text="📋 [ SALIN FORMAT PESAN WHATSAPP OTOMATIS ]", size="md", command=self._copy_wa_message
        )
        btn_copy_all.pack(fill="x", pady=(0, 6))

        # Code Format Box
        code_box = tk.Frame(right_card, bg="#f8fafc", relief="solid", bd=1, padx=10, pady=6)
        code_box.pack(fill="x", pady=(0, 6))

        tk.Label(
            code_box, text="Format Teks WhatsApp / SMS:",
            font=(FONT_NAME, 7, "bold"), fg="#64748b", bg="#f8fafc", anchor="w"
        ).pack(anchor="w")

        self.lbl_format_preview = tk.Label(
            code_box, text=f"Contoh: MT02 LIKIN 082243311441 {self.current_hwid} {datetime.now().strftime('%Y-%m-%d')}",
            font=(FONT_NAME, 8, "bold"), fg="#0284c7", bg="#f8fafc", anchor="w", wraplength=440, justify="left"
        )
        self.lbl_format_preview.pack(anchor="w", pady=(2, 0))

        # Step 3
        step3_grid = tk.Frame(right_card, bg="#ffffff")
        step3_grid.pack(fill="x", pady=(0, 6))
        step3_grid.columnconfigure(0, weight=0, minsize=28)
        step3_grid.columnconfigure(1, weight=1)

        tk.Label(
            step3_grid, text="[3]", font=(FONT_NAME, 8, "bold"),
            bg="#004d40", fg="#ffffff", padx=4, pady=1
        ).grid(row=0, column=0, sticky="nw")

        tk.Label(
            step3_grid, text="Masukkan 5 blok Kode Serial balasan dari Developer ke kotak Kode Aktivasi, lalu klik tombol 'Aktifkan Sekarang'.",
            font=(FONT_NAME, 8), fg="#1e293b", bg="#ffffff", justify="left", wraplength=440
        ).grid(row=0, column=1, sticky="w", padx=(8, 0))

        # Hardware Notes Card
        notes_card = tk.Frame(right_card, bg="#fffbeb", relief="solid", bd=1, padx=10, pady=8)
        notes_card.pack(fill="x", pady=(4, 8))

        tk.Label(
            notes_card, text="CATATAN KEAMANAN HARDWARE:",
            font=(FONT_NAME, 8, "bold"), fg="#b45309", bg="#fffbeb", anchor="w"
        ).pack(anchor="w")

        notes_text = (
            "• Serial Lisensi terikat unik pada Hardware ID fisik komputer ini.\n"
            "• Masa Percobaan (Trial) berlaku 30 Hari sejak instalasi pertama.\n"
            "• Jika Windows diinstall ulang pada PC yang sama, lisensi dapat diaktifkan kembali tanpa biaya tambahan dengan syarat dan ketentuan konfirmasi ke Developer sebelum install ulang."
        )
        tk.Label(
            notes_card, text=notes_text,
            font=(FONT_NAME, 8), fg="#92400e", bg="#fffbeb", justify="left", anchor="w", wraplength=440
        ).pack(anchor="w", pady=(3, 0))

        # Bottom Developer Contact Box
        contact_frame = tk.Frame(right_card, bg="#f1f5f9", relief="solid", bd=1, padx=8, pady=5)
        contact_frame.pack(side="bottom", fill="x")

        tk.Label(
            contact_frame, text=f"Bantuan Developer : Telp/WA: {DEVELOPER_PHONE} | Email: {DEVELOPER_EMAIL}",
            font=(FONT_NAME, 8, "bold"), fg="#0f766e", bg="#f1f5f9"
        ).pack(anchor="center")

    def _copy_hwid(self):
        self.clipboard_clear()
        self.clipboard_append(self.current_hwid)
        messagebox.showinfo("Tersalin", f"Hardware ID '{self.current_hwid}' berhasil disalin ke clipboard!", parent=self)

    def _copy_wa_message(self):
        app_code = self.ent_app_code.get().strip() or "MT02"
        u_name = self.ent_user_name.get().strip().replace(" ", "") or "USER"
        phone = self.ent_phone.get().strip().replace(" ", "") or "08123456789"
        hwid = self.current_hwid
        inst_date = self.ent_install_date.get().strip() or datetime.now().strftime("%Y-%m-%d")

        msg = f"{app_code} {u_name} {phone} {hwid} {inst_date}"
        self.clipboard_clear()
        self.clipboard_append(msg)
        messagebox.showinfo(
            "Pesan WhatsApp Tersalin",
            f"Format Pesan Berhasil Disalin ke Clipboard:\n\n{msg}\n\nSilakan buka WhatsApp/SMS dan Paste (Tempel) ke nomor Developer: {DEVELOPER_PHONE}",
            parent=self
        )

    def _load_saved_data(self):
        lic = check_license_status()
        if lic["status"] == "ACTIVATED":
            self.ent_app_code.delete(0, "end")
            self.ent_app_code.insert(0, lic.get("app_code", "MT02"))

            self.ent_user_name.delete(0, "end")
            self.ent_user_name.insert(0, lic.get("user_name", "LIKIN"))

            self.ent_phone.delete(0, "end")
            self.ent_phone.insert(0, lic.get("phone", "082243311441"))

            self.ent_install_date.delete(0, "end")
            self.ent_install_date.insert(0, lic.get("install_date", datetime.now().strftime("%Y-%m-%d")))

            serial = lic.get("serial", "")
            parts = serial.split("-") if "-" in serial else ["", "", "", "", ""]
            if len(parts) >= 5:
                self.ent_k1.insert(0, parts[0])
                self.ent_k2.insert(0, parts[1])
                self.ent_k3.insert(0, parts[2])
                self.ent_k4.insert(0, parts[3])
                self.ent_k5.insert(0, parts[4])

            self.status_card.configure(bg="#f0fdf4")
            self.lbl_status.configure(
                text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {serial}\n(Terkunci pada {self.current_hwid})",
                fg="#15803d", bg="#f0fdf4"
            )
            
            # Kunci Tombol Aktivasi dan Input Field jika sudah teraktivasi permanen
            self.btn_activate.configure(
                state="disabled", text="✓ Teraktivasi",
                bg="#cbd5e1", fg="#64748b", relief="flat", cursor="arrow"
            )
            for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date, self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
                ent.configure(state="readonly")
        elif lic["status"] == "EXPIRED":
            self.status_card.configure(bg="#fee2e2")
            self.lbl_status.configure(
                text=f"🔴 STATUS: TRIAL TELAH HABIS (0 Hari)\nWajib Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi",
                fg="#991b1b", bg="#fee2e2"
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang", bg="#059669", fg="#ffffff", relief="flat", cursor="hand2")
        else:
            self.status_card.configure(bg="#fef3c7")
            self.lbl_status.configure(
                text=f"🟡 STATUS: VERSI TRIAL (Sisa {lic['days_remaining']} Hari Percobaan)\n(Hardware ID: {self.current_hwid})",
                fg="#b45309", bg="#fef3c7"
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang", bg="#059669", fg="#ffffff", relief="flat", cursor="hand2")

    def _do_activate(self):
        app_code = self.ent_app_code.get().strip()
        u_name = self.ent_user_name.get().strip()
        phone = self.ent_phone.get().strip()
        inst_date = self.ent_install_date.get().strip()

        if not app_code or not inst_date or not u_name or not phone:
            messagebox.showwarning("Peringatan", "Semua kolom data pengguna wajib diisi!", parent=self)
            return

        entered_key = f"{self.ent_k1.get().strip()}-{self.ent_k2.get().strip()}-{self.ent_k3.get().strip()}-{self.ent_k4.get().strip()}-{self.ent_k5.get().strip()}".upper()
        
        target_hwid = self.current_hwid
        expected_key, _ = calculate_activation_blocks(app_code, inst_date, u_name, phone, target_hwid)

        # Multi-NIC tolerance fallback check
        if entered_key != expected_key:
            for hwid_cand in get_all_machine_hardware_ids():
                cand_key, _ = calculate_activation_blocks(app_code, inst_date, u_name, phone, hwid_cand)
                if entered_key == cand_key:
                    expected_key = cand_key
                    target_hwid = hwid_cand
                    self.current_hwid = hwid_cand
                    break

        if entered_key == expected_key:
            saved = save_registry_activation(app_code, inst_date, u_name, phone, entered_key, hwid=target_hwid)
            if saved:
                # Kirim notifikasi Telegram otomatis ke Developer & Admin
                try:
                    import platform
                    from desktop.telegram_notifier import send_activation_notification
                    send_activation_notification(
                        store_name=u_name,
                        hardware_id=self.current_hwid,
                        hostname=platform.node(),
                        license_key=entered_key
                    )
                except Exception as e:
                    print(f"Telegram notification error: {e}")

                self.status_card.configure(bg="#f0fdf4")
                self.lbl_status.configure(
                    text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {entered_key}\n(Terkunci pada {self.current_hwid})",
                    fg="#15803d", bg="#f0fdf4"
                )
                messagebox.showinfo("Sukses Aktivasi", f"Aplikasi Berhasil Diaktifkan Permanen!\n\nSerial Number:\n{entered_key}\n\nLisensi telah dikunci khusus untuk komputer ini ({self.current_hwid}).", parent=self)
                if self.on_success:
                    self.on_success(entered_key)
                self.destroy()
            else:
                messagebox.showwarning("Perhatian", "Aktivasi valid, namun gagal menulis ke Registry Windows. Periksa izin akses.", parent=self)
        else:
            messagebox.showerror("Aktivasi Gagal", f"Kode Aktifasi tidak valid untuk Hardware ID '{self.current_hwid}'!\n\nPastikan data pengguna dan Hardware ID sesuai saat meminta kode ke Developer ({DEVELOPER_PHONE}).", parent=self)

    def _on_close_dialog(self):
        if self.is_mandatory:
            lic = check_license_status()
            if lic["status"] == "EXPIRED":
                if messagebox.askyesno("Keluar Aplikasi", f"Masa Trial telah habis dan aplikasi belum diaktifkan.\nAnda yakin ingin menutup aplikasi?\n\nHubungi Developer: {DEVELOPER_PHONE}", parent=self):
                    self.master.destroy()
                    return
        self.destroy()
