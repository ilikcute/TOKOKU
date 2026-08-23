import tkinter as tk
from tkinter import messagebox
import platform
import socket
import subprocess
import hashlib
import uuid
import os
import json
from datetime import datetime

try:
    import winreg
except ImportError:
    winreg = None

from desktop.styles import (
    BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    TEXT_WHITE, TEXT_DARK, FONT_NAME, center_window
)

REG_PATH = r"Software\EMSSoft\TOKOKU"
TRIAL_DAYS_LIMIT = 30
DEVELOPER_PHONE = "0822-4331-1441"
DEVELOPER_SMS = "085865414323"
DEVELOPER_EMAIL = "ilikcute@gmail.com"
SECRET_DEV_SALT = "EMSSOFT_TOKOKU_PROPRIETARY_2026_@#X9"

# =============================================================================
# 1. HARDWARE FINGERPRINT & DIGITAL SIGNATURE GENERATION
# =============================================================================
def get_machine_hardware_id():
    """
    Menghasilkan Machine Hardware ID unik berbasis Motherboard UUID,
    CPU Processor ID, dan Network Node. Format: HW-XXXX-YYYY
    """
    components = []
    if platform.system() == "Windows":
        # 1. Motherboard UUID
        try:
            out = subprocess.check_output("wmic csproduct get uuid", shell=True, text=True, stderr=subprocess.DEVNULL)
            lines = [line.strip() for line in out.splitlines() if line.strip() and "UUID" not in line.upper()]
            if lines:
                components.append(lines[0])
        except Exception:
            pass

        # 2. CPU Processor ID
        try:
            out = subprocess.check_output("wmic cpu get processorid", shell=True, text=True, stderr=subprocess.DEVNULL)
            lines = [line.strip() for line in out.splitlines() if line.strip() and "PROCESSORID" not in line.upper()]
            if lines:
                components.append(lines[0])
        except Exception:
            pass

    # 3. MAC / Network Node
    components.append(str(uuid.getnode()))
    components.append(socket.gethostname())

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
# 2. HIDDEN LOCAL TOKEN TRACKING (ANTI-TRIAL RESET)
# =============================================================================
def get_hidden_token_path():
    appdata = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
    dir_path = os.path.join(appdata, "EMSSoft")
    os.makedirs(dir_path, exist_ok=True)
    return os.path.join(dir_path, "sys_tkn.dat")

def read_hidden_trial_start():
    try:
        path = get_hidden_token_path()
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("trial_start")
    except Exception:
        pass
    return None

def save_hidden_trial_start(trial_start_str):
    try:
        path = get_hidden_token_path()
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"trial_start": trial_start_str, "hwid": get_machine_hardware_id()}, f)
    except Exception:
        pass

# =============================================================================
# 3. REGISTRY VERIFICATION WITH HARDWARE LOCK
# =============================================================================
def check_license_status():
    """
    Memeriksa status lisensi dari Windows Registry dengan validasi Hardware ID fisik:
    - ACTIVATED : Lisensi permanen aktif & Hardware ID cocok
    - TRIAL     : Masa percobaan aktif (1 - 30 hari)
    - EXPIRED   : Masa percobaan 30 hari telah habis atau manipulasi terdeteksi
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

        # 1. Cek apakah sudah teraktivasi permanen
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
                # CEK 1: Apakah Hardware ID di registry cocok dengan hardware fisik saat ini?
                if reg_hwid == current_hwid:
                    expected_key, _ = calculate_activation_blocks(app_code, inst_date, u_name, phone, current_hwid)
                    expected_sig = calculate_digital_signature(app_code, current_hwid, u_name, phone, inst_date, expected_key)

                    # CEK 2: Verifikasi Signature Digital Anti-Edit
                    if serial == expected_key and reg_sig == expected_sig:
                        winreg.CloseKey(key)
                        return {
                            "status": "ACTIVATED",
                            "days_remaining": 9999,
                            "serial": serial,
                            "user_name": u_name,
                            "phone": phone,
                            "install_date": inst_date,
                            "app_code": app_code,
                            "hwid": current_hwid,
                            "message": f"Aktif - Serial Number : {serial}"
                        }
                else:
                    print("[SECURITY] Registry injection terdeteksi! Hardware ID tidak cocok.")
        except Exception:
            pass

        # 2. Cek Masa Percobaan (Trial 30 Hari) dengan Dual Tracking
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

def save_registry_activation(app_code, install_date, user_name, phone, activation_key):
    """Menyimpan data aktivasi permanen dengan Hardware Binding & Digital Signature"""
    current_hwid = get_machine_hardware_id()
    if not winreg or platform.system() != "Windows":
        return True
    try:
        sig = calculate_digital_signature(app_code, current_hwid, user_name, phone, install_date, activation_key)
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH)
        winreg.SetValueEx(key, "AppCode", 0, winreg.REG_SZ, str(app_code))
        winreg.SetValueEx(key, "InstallDate", 0, winreg.REG_SZ, str(install_date))
        winreg.SetValueEx(key, "UserName", 0, winreg.REG_SZ, str(user_name))
        winreg.SetValueEx(key, "Phone", 0, winreg.REG_SZ, str(phone))
        winreg.SetValueEx(key, "HardwareID", 0, winreg.REG_SZ, current_hwid)
        winreg.SetValueEx(key, "ComputerName", 0, winreg.REG_SZ, socket.gethostname())
        winreg.SetValueEx(key, "ActivationKey", 0, winreg.REG_SZ, str(activation_key))
        winreg.SetValueEx(key, "Signature", 0, winreg.REG_SZ, sig)
        winreg.SetValueEx(key, "IsActivated", 0, winreg.REG_DWORD, 1)
        winreg.CloseKey(key)
        return True
    except Exception as e:
        print(f"Error write registry: {e}")
        return False


# =============================================================================
# 4. FORM AKTIVASI DENGAN TATA LETAK & PETUNJUK SINKRON (BEBAS CLIPPING)
# =============================================================================
class ActivationDialog(tk.Toplevel):
    def __init__(self, parent, is_mandatory=False, on_success_callback=None):
        super().__init__(parent)
        self.title("Aktifasi Aplikasi - Hardware Locked Security")
        self.geometry("980x570")
        self.minsize(960, 560)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.is_mandatory = is_mandatory
        self.on_success = on_success_callback
        self.current_hwid = get_machine_hardware_id()

        self._build_ui()
        self._load_saved_data()

        center_window(self, 980, 570, parent)

    def _build_ui(self):
        # 1. HEADER
        header = tk.Frame(self, bg="#004d40", height=60, padx=16, pady=10)
        header.pack(fill="x", side="top")

        lbl_gear = tk.Label(
            header, text="[*]", font=(FONT_NAME, 14, "bold"),
            bg="#00b4d8", fg="#004d40", width=3, height=1, relief="solid", bd=1
        )
        lbl_gear.pack(side="left", padx=(4, 12), pady=2)

        lbl_title = tk.Label(
            header, text="Aktifasi Aplikasi (Hardware Locked)",
            font=(FONT_NAME, 18, "bold"), fg="#38bdf8", bg="#004d40"
        )
        lbl_title.pack(side="left")

        # 2. MAIN BODY
        body = tk.Frame(self, bg="#009688", padx=16, pady=14)
        body.pack(fill="both", expand=True)

        # --- LEFT FORM COLUMN (WIDTH ~410PX) ---
        left_col = tk.Frame(body, bg="#009688", width=410)
        left_col.pack(side="left", fill="both", padx=(0, 16))

        # Row 1: Kode Aplikasi
        tk.Label(left_col, text="Kode Aplikasi", font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#009688", anchor="w", width=16).grid(row=0, column=0, sticky="w", pady=4)
        self.ent_app_code = tk.Entry(left_col, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#000000", width=25, relief="solid", bd=1)
        self.ent_app_code.grid(row=0, column=1, sticky="w", padx=6, pady=4, ipady=3)
        self.ent_app_code.insert(0, "MT02")

        # Row 2: Nama Pengguna
        tk.Label(left_col, text="Nama Pengguna", font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#009688", anchor="w", width=16).grid(row=1, column=0, sticky="w", pady=4)
        self.ent_user_name = tk.Entry(left_col, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#000000", width=25, relief="solid", bd=1)
        self.ent_user_name.grid(row=1, column=1, sticky="w", padx=6, pady=4, ipady=3)
        self.ent_user_name.insert(0, "LIKIN")

        # Row 3: Nomor Telepon
        tk.Label(left_col, text="Nomor Telepon", font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#009688", anchor="w", width=16).grid(row=2, column=0, sticky="w", pady=4)
        self.ent_phone = tk.Entry(left_col, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#000000", width=25, relief="solid", bd=1)
        self.ent_phone.grid(row=2, column=1, sticky="w", padx=6, pady=4, ipady=3)
        self.ent_phone.insert(0, "082243311441")

        # Row 4: Hardware ID
        tk.Label(left_col, text="Hardware ID (HWID)", font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#009688", anchor="w", width=16).grid(row=3, column=0, sticky="w", pady=4)
        
        hw_box = tk.Frame(left_col, bg="#009688")
        hw_box.grid(row=3, column=1, sticky="w", padx=6, pady=4)

        self.ent_hwid = tk.Entry(hw_box, font=(FONT_NAME, 10, "bold"), bg="#e0f2fe", fg="#0000cc", width=16, relief="solid", bd=1)
        self.ent_hwid.pack(side="left", ipady=3)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")

        btn_copy_hw = tk.Button(
            hw_box, text="Salin", font=(FONT_NAME, 8, "bold"),
            bg="#ffffff", fg="#004d40", relief="raised", cursor="hand2", command=self._copy_hwid
        )
        btn_copy_hw.pack(side="left", padx=(4, 0), ipady=2)

        # Row 5: Tanggal Instal
        tk.Label(left_col, text="Tanggal Instal", font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#009688", anchor="w", width=16).grid(row=4, column=0, sticky="w", pady=4)
        self.ent_install_date = tk.Entry(left_col, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#000000", width=25, relief="solid", bd=1)
        self.ent_install_date.grid(row=4, column=1, sticky="w", padx=6, pady=4, ipady=3)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))

        # Row 6: Kode Aktifasi (5 Box Input Terikat Hardware)
        tk.Label(left_col, text="Kode Aktifasi", font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#009688", anchor="w", width=16).grid(row=5, column=0, sticky="w", pady=4)
        
        box_frame = tk.Frame(left_col, bg="#009688")
        box_frame.grid(row=5, column=1, sticky="w", padx=6, pady=4)

        self.ent_k1 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg="#ffffff", fg="#000000", width=5, justify="center", relief="solid", bd=1)
        self.ent_k1.pack(side="left", padx=(0, 2), ipady=3)
        self.ent_k2 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg="#ffffff", fg="#000000", width=5, justify="center", relief="solid", bd=1)
        self.ent_k2.pack(side="left", padx=2, ipady=3)
        self.ent_k3 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg="#ffffff", fg="#000000", width=5, justify="center", relief="solid", bd=1)
        self.ent_k3.pack(side="left", padx=2, ipady=3)
        self.ent_k4 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg="#ffffff", fg="#000000", width=5, justify="center", relief="solid", bd=1)
        self.ent_k4.pack(side="left", padx=2, ipady=3)
        self.ent_k5 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg="#ffffff", fg="#000000", width=5, justify="center", relief="solid", bd=1)
        self.ent_k5.pack(side="left", padx=(2, 0), ipady=3)

        # Buttons Row: Aktifasi & Keluar
        btn_box = tk.Frame(left_col, bg="#009688")
        btn_box.grid(row=6, column=1, sticky="w", padx=6, pady=(10, 6))

        self.btn_activate = tk.Button(
            btn_box, text="Aktifasi", font=(FONT_NAME, 10, "bold"),
            bg="#e0e0e0", fg="#000000", width=11, relief="raised", cursor="hand2", command=self._do_activate
        )
        self.btn_activate.pack(side="left", padx=(0, 8), ipady=3)

        self.btn_cancel = tk.Button(
            btn_box, text="Keluar", font=(FONT_NAME, 10, "bold"),
            bg="#e0e0e0", fg="#000000", width=11, relief="raised", cursor="hand2", command=self._on_close_dialog
        )
        self.btn_cancel.pack(side="left", ipady=3)

        # Status Serial Box (Bawah Kiri)
        self.status_card = tk.Frame(left_col, bg="#ffffff", relief="solid", bd=1, padx=10, pady=8)
        self.status_card.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        self.lbl_status = tk.Label(
            self.status_card, text="Status Lisensi Memuat...",
            font=(FONT_NAME, 9, "bold"), fg="#0000cc", bg="#ffffff", wraplength=370, justify="left"
        )
        self.lbl_status.pack(anchor="w")

        # --- RIGHT INSTRUCTIONS COLUMN (WHITE BOX) ---
        right_card = tk.Frame(body, bg="#ffffff", relief="solid", bd=1, padx=18, pady=16)
        right_card.pack(side="right", fill="both", expand=True)

        tk.Label(
            right_card, text="PETUNJUK CARA MEMINTA KODE AKTIFASI",
            font=(FONT_NAME, 10, "bold"), fg="#004d40", bg="#ffffff", anchor="w"
        ).pack(fill="x", pady=(0, 4))

        step_txt = (
            "Ikuti 3 langkah mudah berikut untuk mengaktifkan aplikasi:\n\n"
            "[1] Isi Nama Pengguna & Nomor Telepon Anda di kolom sebelah kiri.\n"
            f"[2] Klik tombol di bawah untuk menyalin format pesan otomatis, lalu kirimkan via WhatsApp ke Developer ({DEVELOPER_PHONE})."
        )
        tk.Label(
            right_card, text=step_txt,
            font=(FONT_NAME, 8), fg="#000000", bg="#ffffff", wraplength=440, justify="left", anchor="w"
        ).pack(fill="x", pady=(0, 4))

        # 1-Click Copy WhatsApp Message Button
        btn_copy_all = tk.Button(
            right_card, text="[ SALIN PESAN WHATSAPP OTOMATIS ]", font=(FONT_NAME, 9, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", command=self._copy_wa_message
        )
        btn_copy_all.pack(fill="x", padx=2, pady=(2, 6), ipady=3)

        tk.Label(
            right_card, text="Format Urutan Data Pesan WA/SMS:",
            font=(FONT_NAME, 8, "bold"), fg="#0f172a", bg="#ffffff", anchor="w"
        ).pack(fill="x")

        fmt_box = tk.Label(
            right_card, text="kode_aplikasi <spasi> nama_pengguna <spasi> no_telepon <spasi> hardware_id <spasi> tgl_instal",
            font=(FONT_NAME, 8, "bold"), fg="#cc0000", bg="#ffffff", wraplength=440, justify="left", anchor="w"
        )
        fmt_box.pack(fill="x", pady=(0, 2))

        ex_msg = f"Contoh: MT02 LIKIN 082243311441 {self.current_hwid} {datetime.now().strftime('%Y-%m-%d')}"
        tk.Label(
            right_card, text=ex_msg,
            font=(FONT_NAME, 8, "bold"), fg="#0000cc", bg="#f1f5f9", padx=8, pady=4, relief="solid", bd=1, wraplength=430, justify="left", anchor="w"
        ).pack(fill="x", pady=(2, 6))

        sub_notes = (
            "[3] Masukkan 5 blok Kode Lisensi balasan dari Developer ke 5 kotak di sebelah kiri, lalu klik 'Aktifasi'.\n\n"
            "CATATAN KEAMANAN HARDWARE:\n"
            "• Setiap Kode Lisensi terikat unik pada Hardware ID fisik komputer ini.\n"
            "• Masa Percobaan (Trial) berlaku 30 Hari sejak tanggal instalasi pertama.\n"
            f"• Setelah 30 hari, Wajib hubungi Developer ({DEVELOPER_PHONE}) untuk meminta Key Lisensi.\n"
            "• Jika Windows diinstal ulang, minta Kode Lisensi baru ke Developer (Gratis)."
        )
        tk.Label(
            right_card, text=sub_notes,
            font=(FONT_NAME, 8), fg="#000000", bg="#ffffff", wraplength=440, justify="left", anchor="w"
        ).pack(fill="x", pady=(0, 6))

        # Bottom Developer Contact Box
        contact_frame = tk.Frame(right_card, bg="#f8fafc", relief="solid", bd=1, padx=8, pady=6)
        contact_frame.pack(side="bottom", fill="x", pady=(4, 0))

        tk.Label(
            contact_frame, text=f"Bantuan Developer : Telp/WA {DEVELOPER_PHONE} | Email: {DEVELOPER_EMAIL}",
            font=(FONT_NAME, 8, "bold"), fg="#004d40", bg="#f8fafc"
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

            self.lbl_status.configure(text=f"Aktif - Serial Number : {serial}\n(Terkunci pada {self.current_hwid})", fg="#0000cc")
            
            # Kunci Tombol Aktivasi dan Input Field jika sudah teraktivasi permanen
            self.btn_activate.configure(
                state="disabled", text="Teraktivasi",
                bg="#cbd5e1", fg="#64748b", relief="flat", cursor="arrow"
            )
            for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date, self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
                ent.configure(state="readonly")
        elif lic["status"] == "EXPIRED":
            self.lbl_status.configure(text=f"TRIAL HABIS (0 Hari) - Wajib Hubungi {DEVELOPER_PHONE}", fg="#cc0000")
            self.btn_activate.configure(state="normal", text="Aktifasi", bg="#e0e0e0", fg="#000000", relief="raised", cursor="hand2")
        else:
            self.lbl_status.configure(text=f"Versi Trial - Sisa {lic['days_remaining']} Hari Percobaan\n(Hardware ID: {self.current_hwid})", fg="#d97706")
            self.btn_activate.configure(state="normal", text="Aktifasi", bg="#e0e0e0", fg="#000000", relief="raised", cursor="hand2")

    def _do_activate(self):
        app_code = self.ent_app_code.get().strip()
        u_name = self.ent_user_name.get().strip()
        phone = self.ent_phone.get().strip()
        inst_date = self.ent_install_date.get().strip()

        if not app_code or not inst_date or not u_name or not phone:
            messagebox.showwarning("Peringatan", "Semua kolom data pengguna wajib diisi!", parent=self)
            return

        entered_key = f"{self.ent_k1.get().strip()}-{self.ent_k2.get().strip()}-{self.ent_k3.get().strip()}-{self.ent_k4.get().strip()}-{self.ent_k5.get().strip()}".upper()
        expected_key, _ = calculate_activation_blocks(app_code, inst_date, u_name, phone, self.current_hwid)

        if entered_key == expected_key:
            saved = save_registry_activation(app_code, inst_date, u_name, phone, entered_key)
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

                self.lbl_status.configure(text=f"Aktif - Serial Number : {entered_key}\n(Terkunci pada {self.current_hwid})", fg="#0000cc")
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
