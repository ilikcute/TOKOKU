import os
import sys
import re
import json
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# Deteksi apakah berjalan sebagai file EXE PyInstaller beku (frozen) atau script biasa
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
    # Pada build --onefile, __file__ ada di %TEMP%\_MEIxxx; induk dist\ adalah PROJECT_ROOT
    PROJECT_ROOT = os.path.dirname(APP_DIR)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    BUNDLE_DIR = APP_DIR
    PROJECT_ROOT = os.path.abspath(os.path.join(APP_DIR, ".."))

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

try:
    from app.license_core import (
        calculate_activation_blocks,
        get_machine_hardware_id,
        MASTER_ED25519_PUBLIC_KEY_HEX
    )
except ImportError:
    from desktop.license_core import (
        calculate_activation_blocks,
        get_machine_hardware_id,
        MASTER_ED25519_PUBLIC_KEY_HEX
    )

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

import shutil
import tempfile

TOOL_DIR = APP_DIR
DEFAULT_PIN = "2026"


def get_dev_config_dir() -> str:
    """Direktori konfigurasi developer di luar folder dist/ agar aman & tahan rebuild."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "TOKOKU_DevSuite")


CONFIG_DIR = get_dev_config_dir()
CONFIG_FILE_PATH = os.path.join(CONFIG_DIR, ".dev_config.json")
PRIVATE_KEY_FILE_PATH = os.path.join(CONFIG_DIR, ".dev_private_key")


def get_config_candidates():
    candidates = [
        CONFIG_FILE_PATH,
        os.path.join(APP_DIR, ".dev_config.json"),
        os.path.join(PROJECT_ROOT, "license_tools", ".dev_config.json"),
        os.path.join(PROJECT_ROOT, ".dev_config.json"),
    ]
    seen = set()
    result = []
    for c in candidates:
        norm = os.path.normpath(c)
        if norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def get_log_file_path() -> str:
    # Cek apakah direktori APP_DIR dapat ditulis untuk menyimpan log riwayat lisensi
    try:
        test_file = os.path.join(APP_DIR, ".write_test")
        with open(test_file, "w") as f:
            f.write("ok")
        if os.path.exists(test_file):
            os.remove(test_file)
        return os.path.join(APP_DIR, "license_issued_log.json")
    except Exception:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        fallback_dir = os.path.join(base, ".tokoku", "license_tools")
        try:
            os.makedirs(fallback_dir, exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
        except Exception:
            fallback_dir = tempfile.mkdtemp(prefix="tokoku_lic_")
        return os.path.join(fallback_dir, "license_issued_log.json")


LOG_FILE_PATH = get_log_file_path()


def try_load_env():
    candidates = [
        os.path.join(APP_DIR, ".env"),
        os.path.join(PROJECT_ROOT, ".env"),
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                from dotenv import load_dotenv
                load_dotenv(p)
                return
            except Exception:
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if line and not line.startswith("#") and "=" in line:
                                k, v = line.split("=", 1)
                                k = k.strip()
                                v = v.strip().strip("'\"")
                                if k and k not in os.environ:
                                    os.environ[k] = v
                    return
                except Exception:
                    pass


try_load_env()


def load_dev_config() -> dict:
    for path in get_config_candidates():
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    cfg = json.load(f)
                    if isinstance(cfg, dict):
                        return cfg
            except Exception:
                pass
    env_pin = os.getenv("DEV_GENERATOR_PIN", "").strip()
    return {"default_app_code": "MT02", **({"pin": env_pin} if env_pin else {})}


def _hash_pin_pbkdf2(pin: str, salt_hex: str = None) -> str:
    import hashlib
    import secrets
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 100_000)
    return f"pbkdf2$100000${salt.hex()}${dk.hex()}"


def _verify_stored_pin(pin_input: str, cfg: dict) -> bool:
    import hashlib
    import hmac
    stored_hash = str(cfg.get("pin_hash") or "").strip()
    if stored_hash.startswith("pbkdf2$"):
        try:
            _, iter_s, salt_hex, dk_hex = stored_hash.split("$", 3)
            dk = hashlib.pbkdf2_hmac("sha256", pin_input.encode("utf-8"), bytes.fromhex(salt_hex), int(iter_s))
            return hmac.compare_digest(dk.hex(), dk_hex)
        except Exception:
            return False
    expected = str(cfg.get("pin") or os.getenv("DEV_GENERATOR_PIN") or DEFAULT_PIN).strip()
    return hmac.compare_digest(pin_input, expected)


def save_dev_config(cfg: dict):
    os.makedirs(os.path.dirname(CONFIG_FILE_PATH), exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
    tmp_cfg = CONFIG_FILE_PATH + ".tmp"
    with open(tmp_cfg, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    try:
        os.chmod(tmp_cfg, 0o600)
    except OSError:
        pass
    os.replace(tmp_cfg, CONFIG_FILE_PATH)
    try:
        from desktop.secrets_store import _restrict_windows_acl
        _restrict_windows_acl(CONFIG_FILE_PATH)
    except Exception:
        pass


def validate_private_key_hex(priv_hex: str) -> None:
    """Validasi format hex 64-char dan kecocokan public key dengan aplikasi TOKOKU."""
    if len(priv_hex) != 64:
        raise ValueError("Private key Ed25519 harus berupa string heksadesimal 64 karakter (32 bytes).")
    try:
        raw = bytes.fromhex(priv_hex)
    except ValueError:
        raise ValueError("Private key harus berisi karakter heksadesimal yang valid (0-9, a-f).")
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    pub_hex = ed25519.Ed25519PrivateKey.from_private_bytes(raw).public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw
    ).hex()
    if pub_hex.lower() != MASTER_ED25519_PUBLIC_KEY_HEX.lower():
        raise ValueError("Private key tidak cocok dengan Public Key resmi aplikasi TOKOKU.")


def get_developer_private_key() -> str:
    """Mengambil Kunci Privat Developer dari ENV atau file lokal rahasia developer."""
    priv_env = os.getenv("DEV_LICENSE_PRIVATE_KEY")
    if priv_env and len(priv_env.strip()) == 64:
        return priv_env.strip()

    search_dirs = [CONFIG_DIR, APP_DIR, os.path.join(PROJECT_ROOT, "license_tools"), PROJECT_ROOT]
    for d in search_dirs:
        key_file = os.path.join(d, ".dev_private_key")
        if os.path.exists(key_file):
            try:
                with open(key_file, "r", encoding="utf-8") as f:
                    k = f.read().strip()
                    if len(k) == 64:
                        return k
            except Exception:
                pass

    cfg_key = load_dev_config().get("license_private_key_hex")
    if isinstance(cfg_key, str) and len(cfg_key.strip()) == 64:
        return cfg_key.strip()

    raise RuntimeError(
        "Private key lisensi tidak ditemukan. Set DEV_LICENSE_PRIVATE_KEY "
        "atau isi license_private_key_hex di .dev_config.json."
    )


def has_developer_private_key() -> bool:
    try:
        get_developer_private_key()
        return True
    except Exception:
        return False


def sign_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial, private_key_hex: str = None) -> str:
    """
    Menandatangani lisensi menggunakan Kunci Privat Asimetris Ed25519 (Khusus Offline Dev Tool).
    Kunci ini tidak dikirimkan ke aplikasi client.
    """
    priv_hex = private_key_hex or get_developer_private_key()
    from cryptography.hazmat.primitives.asymmetric import ed25519
    priv_key = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(priv_hex))
    payload = f"{app_code}|{hwid}|{user_name}|{phone}|{install_date}|{serial}".encode("utf-8")
    sig = priv_key.sign(payload)
    return sig.hex()


HWID_REGEX = re.compile(r"^HW-[0-9A-F]{4}-[0-9A-F]{4}$", re.IGNORECASE)


def load_license_logs() -> list:
    log_path = get_log_file_path()
    if os.path.exists(log_path):
        try:
            with open(log_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


def save_license_logs(logs: list):
    log_path = get_log_file_path()
    log_dir = os.path.dirname(log_path)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
    tmp_log = log_path + ".tmp"
    with open(tmp_log, "w", encoding="utf-8") as f:
        json.dump(logs, f, indent=2)
    os.replace(tmp_log, log_path)


def append_license_log(entry: dict):
    logs = load_license_logs()
    logs.insert(0, entry)  # Prepend newest
    save_license_logs(logs)


# =============================================================================
# MAIN DEVELOPER KEY GENERATOR APPLICATION
# =============================================================================
class LicenseKeyGeneratorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("🛠️ TOKOKU — Activation Key Generator (Developer Suite)")
        self.geometry("960x680")
        self.minsize(880, 620)
        self.configure(bg="#f8fafc")

        self.cfg = load_dev_config()
        self._pin_fail_count = 0
        self._pin_locked_until = 0.0

        self._center_window(960, 680)
        self._build_pin_screen()

    def _center_window(self, w, h):
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    # =========================================================================
    # IN-WINDOW PIN SCREEN (Directly Rendered)
    # =========================================================================
    def _build_pin_screen(self):
        self.pin_container = tk.Frame(self, bg="#0f172a")
        self.pin_container.pack(fill="both", expand=True)

        card = tk.Frame(self.pin_container, bg="#1e293b", padx=32, pady=28, relief="solid", bd=1)
        card.place(relx=0.5, rely=0.5, anchor="center", width=480, height=320)

        tk.Label(
            card, text="🛡️ TOKOKU DEVELOPER SUITE",
            font=("Segoe UI", 12, "bold"), fg="#38bdf8", bg="#1e293b"
        ).pack(pady=(0, 4))

        tk.Label(
            card, text="Generator Key Aktivasi Resmi & Manajemen Lisensi Customer",
            font=("Segoe UI", 9), fg="#94a3b8", bg="#1e293b"
        ).pack(pady=(0, 16))

        tk.Label(
            card, text="Masukkan PIN Developer:",
            font=("Segoe UI", 9, "bold"), fg="#f8fafc", bg="#1e293b"
        ).pack(anchor="w", padx=10, pady=(0, 4))

        self.ent_pin = tk.Entry(
            card, font=("Segoe UI", 14, "bold"), show="•",
            justify="center", width=16, bg="#0f172a", fg="#ffffff",
            insertbackground="#38bdf8", relief="solid", bd=1
        )
        self.ent_pin.pack(pady=(0, 14), ipady=3)
        self.ent_pin.bind("<Return>", lambda e: self._verify_pin())

        self.lbl_pin_hint = tk.Label(
            card, text="Masukkan PIN developer dari konfigurasi lokal / DEV_GENERATOR_PIN.",
            font=("Segoe UI", 8, "italic"), fg="#64748b", bg="#1e293b"
        )
        self.lbl_pin_hint.pack(pady=(0, 14))

        btn_box = tk.Frame(card, bg="#1e293b")
        btn_box.pack(fill="x", padx=10)

        btn_enter = tk.Button(
            btn_box, text="🔓 Buka Generator Lisensi", font=("Segoe UI", 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1",
            activeforeground="#ffffff", relief="flat", padx=18, pady=8,
            cursor="hand2", command=self._verify_pin
        )
        btn_enter.pack(fill="x")

        self.after(100, lambda: self.ent_pin.focus_set())

    def _verify_pin(self):
        import time
        now = time.monotonic()
        if now < getattr(self, "_pin_locked_until", 0.0):
            rem = int(self._pin_locked_until - now) + 1
            messagebox.showerror("Akses Terkunci", f"Terlalu banyak percobaan PIN salah. Tunggu {rem} detik.", parent=self)
            return
        pin_input = self.ent_pin.get().strip()
        if _verify_stored_pin(pin_input, self.cfg):
            self._pin_fail_count = 0
            self.pin_container.destroy()
            self._build_main_ui()
        else:
            self._pin_fail_count += 1
            if self._pin_fail_count >= 5:
                self._pin_locked_until = now + 60.0
            messagebox.showerror("PIN Salah", "PIN Developer yang Anda masukkan salah!", parent=self)
            self.ent_pin.delete(0, "end")
            self.ent_pin.focus_set()

    # =========================================================================
    # MAIN APPLICATION UI (3 TABS)
    # =========================================================================
    def _build_main_ui(self):
        # 1. Header Banner
        header = tk.Frame(self, bg="#0f766e", padx=20, pady=12)
        header.pack(fill="x")

        hdr_left = tk.Frame(header, bg="#0f766e")
        hdr_left.pack(side="left", fill="both", expand=True)

        tk.Label(
            hdr_left, text="🔑 GENERATOR KEY AKTIVASI LISENSI TOKOKU",
            font=("Segoe UI", 14, "bold"), fg="#ffffff", bg="#0f766e"
        ).pack(anchor="w")

        tk.Label(
            hdr_left, text="Tools Internal Developer — Menghasilkan Serial Key 5-Blok Resmi & Log Pencatatan Customer",
            font=("Segoe UI", 9), fg="#ccfbf1", bg="#0f766e"
        ).pack(anchor="w", pady=(2, 0))

        hdr_right = tk.Frame(header, bg="#0f766e")
        hdr_right.pack(side="right", anchor="e")

        self.lbl_key_status = tk.Label(
            hdr_right, font=("Segoe UI", 8, "bold"), padx=10, pady=4
        )
        self.lbl_key_status.pack(side="left", padx=(0, 10))

        btn_settings = tk.Button(
            hdr_right, text="⚙️ Pengaturan Developer",
            font=("Segoe UI", 9, "bold"), bg="#115e59", fg="#ffffff",
            activebackground="#0f766e", activeforeground="#ffffff",
            relief="solid", bd=1, padx=12, pady=5, cursor="hand2",
            command=self._open_developer_settings
        )
        btn_settings.pack(side="left")

        self._refresh_key_status_badge()

        # 2. Notebook Tabs
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=14, pady=12)

        self.tab_generator = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(self.tab_generator, text="  ⚡ Generator Key Lisensi  ")

        self.tab_history = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(self.tab_history, text="  📋 Riwayat Penerbitan Key  ")

        self.tab_verify = tk.Frame(self.notebook, bg="#ffffff")
        self.notebook.add(self.tab_verify, text="  🔍 Verifikasi Balik (Audit Key)  ")

        self._build_generator_tab()
        self._build_history_tab()
        self._build_verify_tab()

    # =========================================================================
    # TAB 1: GENERATOR FORM (Responsive Layout with Column Weights & ipady)
    # =========================================================================
    def _build_generator_tab(self):
        tab = self.tab_generator

        content = tk.Frame(tab, bg="#ffffff", padx=18, pady=14)
        content.pack(fill="both", expand=True)

        # Form Left Card
        form_card = tk.LabelFrame(
            content, text=" 📝 Data Pelanggan & Spesifikasi Lisensi ",
            font=("Segoe UI", 9, "bold"), fg="#0f766e", bg="#ffffff",
            padx=16, pady=12, relief="solid", bd=1
        )
        form_card.pack(fill="x", pady=(0, 12))

        form_grid = tk.Frame(form_card, bg="#ffffff")
        form_grid.pack(fill="x")
        form_grid.columnconfigure(1, weight=1)
        form_grid.columnconfigure(3, weight=1)

        # Row 0: App Code & Install Date
        tk.Label(form_grid, text="Kode Aplikasi:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=6)
        self.cb_app_code = ttk.Combobox(form_grid, values=["MT02", "TOKOKU", "POS01", "CUSTOM"], width=16)
        self.cb_app_code.set(self.cfg.get("default_app_code", "MT02"))
        self.cb_app_code.grid(row=0, column=1, sticky="w", padx=(0, 20), pady=6)

        tk.Label(form_grid, text="Tanggal Install (YYYY-MM-DD):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=2, sticky="w", padx=(0, 8), pady=6)
        self.ent_install_date = tk.Entry(form_grid, font=("Segoe UI", 9), width=18, relief="solid", bd=1)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.ent_install_date.grid(row=0, column=3, sticky="w", pady=6, ipady=3)

        # Row 1: Customer Name & Phone
        tk.Label(form_grid, text="Nama Pelanggan / Toko:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=6)
        self.ent_customer_name = tk.Entry(form_grid, font=("Segoe UI", 9), relief="solid", bd=1)
        self.ent_customer_name.grid(row=1, column=1, sticky="ew", padx=(0, 20), pady=6, ipady=3)

        tk.Label(form_grid, text="No. HP / WhatsApp:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=2, sticky="w", padx=(0, 8), pady=6)
        self.ent_customer_phone = tk.Entry(form_grid, font=("Segoe UI", 9), relief="solid", bd=1)
        self.ent_customer_phone.grid(row=1, column=3, sticky="ew", pady=6, ipady=3)

        # Row 2: Customer Hardware ID (HWID)
        tk.Label(form_grid, text="Hardware ID (HWID):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=6)
        hw_box = tk.Frame(form_grid, bg="#ffffff")
        hw_box.grid(row=2, column=1, columnspan=3, sticky="ew", pady=6)

        self.ent_customer_hwid = tk.Entry(hw_box, font=("Consolas", 10, "bold"), fg="#0f172a", width=22, relief="solid", bd=1)
        self.ent_customer_hwid.pack(side="left", padx=(0, 12), ipady=3)
        self.ent_customer_hwid.bind("<KeyRelease>", self._on_hwid_keyrelease)

        self.lbl_hwid_val = tk.Label(hw_box, text="Format: HW-XXXX-XXXX (12 Karakter)", font=("Segoe UI", 8, "italic"), fg="#64748b", bg="#ffffff")
        self.lbl_hwid_val.pack(side="left")

        # Action Buttons for Generation
        btn_bar = tk.Frame(content, bg="#ffffff")
        btn_bar.pack(fill="x", pady=(0, 12))

        self.btn_generate = tk.Button(
            btn_bar, text="⚡ GENERATE KEY AKTIVASI SEKARANG",
            font=("Segoe UI", 10, "bold"), bg="#0f766e", fg="#ffffff",
            activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", padx=20, pady=8, cursor="hand2",
            command=self._do_generate_key
        )
        self.btn_generate.pack(side="left")

        btn_clear = tk.Button(
            btn_bar, text="🧹 Bersihkan Form", font=("Segoe UI", 9),
            bg="#f1f5f9", fg="#475569", activebackground="#e2e8f0",
            relief="solid", bd=1, padx=14, pady=7, cursor="hand2",
            command=self._clear_generator_form
        )
        btn_clear.pack(side="left", padx=(10, 0))

        # Result Display Card (Spacious Vertical Stack)
        res_card = tk.LabelFrame(
            content, text=" 🎯 Hasil Serial Key Aktivasi Resmi ",
            font=("Segoe UI", 9, "bold"), fg="#0f766e", bg="#f0fdfa",
            padx=16, pady=12, relief="solid", bd=1
        )
        res_card.pack(fill="x")

        # 1. Serial Key Display (Full Width)
        self.lbl_serial_key = tk.Label(
            res_card, text="---- - ---- - ---- - ---- - ----",
            font=("Consolas", 18, "bold"), fg="#0f766e", bg="#ffffff",
            relief="solid", bd=1, padx=16, pady=10
        )
        self.lbl_serial_key.pack(fill="x", pady=(0, 10))

        # 2. Action Buttons Underneath Serial Key
        btn_action_row = tk.Frame(res_card, bg="#f0fdfa")
        btn_action_row.pack(fill="x", pady=(0, 6))

        btn_copy = tk.Button(
            btn_action_row, text="📋 Salin Serial Key", font=("Segoe UI", 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1",
            activeforeground="#ffffff", relief="flat", padx=16, pady=7,
            cursor="hand2", command=self._copy_key_to_clipboard
        )
        btn_copy.pack(side="left", padx=(0, 10))

        btn_wa = tk.Button(
            btn_action_row, text="💬 Format Pesan WhatsApp (Siap Kirim)", font=("Segoe UI", 9, "bold"),
            bg="#16a34a", fg="#ffffff", activebackground="#15803d",
            activeforeground="#ffffff", relief="flat", padx=16, pady=7,
            cursor="hand2", command=self._open_whatsapp_preview_dialog
        )
        btn_wa.pack(side="left", padx=(0, 10))

        btn_sig = tk.Button(
            btn_action_row, text="🔏 Salin Signature Ed25519", font=("Segoe UI", 9, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#0d9488",
            activeforeground="#ffffff", relief="flat", padx=14, pady=7,
            cursor="hand2", command=self._copy_signature_to_clipboard
        )
        btn_sig.pack(side="left", padx=(0, 10))

        btn_save_lic = tk.Button(
            btn_action_row, text="💾 Simpan tokoku.lic", font=("Segoe UI", 9, "bold"),
            bg="#0369a1", fg="#ffffff", activebackground="#0284c7",
            activeforeground="#ffffff", relief="flat", padx=14, pady=7,
            cursor="hand2", command=self._export_license_file
        )
        btn_save_lic.pack(side="left")

        # 3. Breakdown Blocks Info
        self.lbl_block_info = tk.Label(
            res_card, text="Struktur 5-Blok: [B1: AppCode] - [B2: LenName+LenPhone] - [B3: Initials+Digits] - [B4: DateFormula] - [B5: HW-Signature]",
            font=("Segoe UI", 8), fg="#0d9488", bg="#f0fdfa"
        )
        self.lbl_block_info.pack(anchor="w", pady=(4, 0))

    def _on_hwid_keyrelease(self, event=None):
        hw_val = self.ent_customer_hwid.get().strip().upper()
        if not hw_val:
            self.lbl_hwid_val.config(text="Format: HW-XXXX-XXXX (12 Karakter)", fg="#64748b")
            return

        if HWID_REGEX.match(hw_val):
            self.lbl_hwid_val.config(text="✅ Format HWID Valid", fg="#16a34a")
        else:
            self.lbl_hwid_val.config(text="⚠️ Format HWID Belum Valid (Pola: HW-XXXX-XXXX)", fg="#dc2626")

    def _clear_generator_form(self):
        self.ent_customer_name.delete(0, "end")
        self.ent_customer_phone.delete(0, "end")
        self.ent_customer_hwid.delete(0, "end")
        self.lbl_serial_key.config(text="---- - ---- - ---- - ---- - ----", fg="#0f766e")
        self.lbl_hwid_val.config(text="Format: HW-XXXX-XXXX (12 Karakter)", fg="#64748b")
        self.lbl_block_info.config(text="Struktur 5-Blok: [B1: AppCode] - [B2: LenName+LenPhone] - [B3: Initials+Digits] - [B4: DateFormula] - [B5: HW-Signature]")

    def _do_generate_key(self):
        app_code = self.cb_app_code.get().strip().upper() or "MT02"
        user_name = self.ent_customer_name.get().strip()
        phone = self.ent_customer_phone.get().strip()
        install_date = self.ent_install_date.get().strip()
        hwid = self.ent_customer_hwid.get().strip().upper()

        # Validations
        if not user_name:
            messagebox.showerror("Data Belum Lengkap", "Masukkan Nama Pelanggan / Toko!", parent=self)
            self.ent_customer_name.focus_set()
            return

        if not phone:
            messagebox.showerror("Data Belum Lengkap", "Masukkan No. HP / WhatsApp Pelanggan!", parent=self)
            self.ent_customer_phone.focus_set()
            return

        if not hwid:
            messagebox.showerror("Data Belum Lengkap", "Masukkan Hardware ID (HWID) komputer pelanggan!", parent=self)
            self.ent_customer_hwid.focus_set()
            return

        if not HWID_REGEX.match(hwid):
            messagebox.showwarning(
                "Peringatan Format HWID",
                f"Hardware ID `{hwid}` tidak sesuai pola standar `HW-XXXX-XXXX`.\nPastikan tidak ada salah ketik atau salah copy dari WhatsApp.",
                parent=self
            )

        try:
            datetime.strptime(install_date, "%Y-%m-%d")
        except ValueError:
            messagebox.showerror("Format Tanggal Salah", "Format Tanggal Install harus YYYY-MM-DD (misal: 2026-08-29)!", parent=self)
            self.ent_install_date.focus_set()
            return

        # CALL SINGLE SOURCE OF TRUTH FROM LICENSE_CORE.PY
        serial_key, blocks = calculate_activation_blocks(
            app_code=app_code,
            install_date_str=install_date,
            user_name=user_name,
            phone=phone,
            hwid=hwid
        )

        self.generated_key = serial_key
        self.generated_signature = ""
        self._signed_snapshot = None
        self.lbl_serial_key.config(text=serial_key, fg="#0f766e")
        self.lbl_block_info.config(
            text=f"Rincian Blok: [B1: {blocks[0]}] - [B2: {blocks[1]}] - [B3: {blocks[2]}] - [B4: {blocks[3]}] - [B5: {blocks[4]}]"
        )

        # Generate Ed25519 signature in developer tool (fail loudly, no legacy fallback)
        try:
            signature = sign_asymmetric_license(app_code, hwid, user_name, phone, install_date, serial_key)
        except Exception as e:
            self.lbl_serial_key.config(text="---- ---- ---- ---- ----", fg="#b91c1c")
            ans = messagebox.askyesno(
                "Private Key Tidak Tersedia",
                f"Gagal menandatangani lisensi:\n{e}\n\n"
                "Apakah Anda ingin membuka menu Pengaturan Developer untuk memasukkan Private Key sekarang?",
                parent=self
            )
            if ans:
                self._open_developer_settings()
            return

        self.generated_signature = signature
        self._signed_snapshot = {
            "app_code": app_code,
            "install_date": install_date,
            "user_name": user_name,
            "phone": phone,
            "serial": serial_key,
            "hwid": hwid,
            "signature": signature,
        }

        # Log to local history
        log_entry = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "customer_name": user_name,
            "phone": phone,
            "hwid": hwid,
            "app_code": app_code,
            "install_date": install_date,
            "serial_key": serial_key,
            "signature": signature
        }
        try:
            append_license_log(log_entry)
            self._load_history_table()
        except Exception as e:
            messagebox.showwarning(
                "Log Tidak Tersimpan",
                f"Serial key berhasil dibuat, tetapi riwayat lokal gagal disimpan:\n{e}",
                parent=self,
            )

    def _copy_key_to_clipboard(self):
        key = self.lbl_serial_key.cget("text")
        if not key or "----" in key:
            messagebox.showwarning("Key Kosong", "Generate key terlebih dahulu sebelum menyalin!", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(key)
        messagebox.showinfo("Tersalin", f"Serial Key `{key}` telah disalin ke clipboard!", parent=self)

    def _copy_signature_to_clipboard(self):
        sig = getattr(self, "generated_signature", "")
        if not sig:
            messagebox.showwarning("Signature Kosong", "Generate key terlebih dahulu sebelum menyalin signature!", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(sig)
        messagebox.showinfo("Tersalin", "Digital Signature Ed25519 (128 karakter) telah disalin ke clipboard!", parent=self)

    def _refresh_key_status_badge(self):
        if hasattr(self, "lbl_key_status"):
            if has_developer_private_key():
                self.lbl_key_status.config(
                    text="🔒 Ed25519: Siap",
                    bg="#047857", fg="#ecfdf5"
                )
            else:
                self.lbl_key_status.config(
                    text="⚠️ Private Key: Kosong",
                    bg="#b91c1c", fg="#fef2f2"
                )

    def _open_developer_settings(self):
        dlg = tk.Toplevel(self)
        dlg.title("⚙️ Pengaturan Developer Suite")
        dlg.geometry("560x380")
        dlg.configure(bg="#f8fafc")
        dlg.transient(self)
        dlg.grab_set()
        self._center_subwindow(dlg, 560, 380)

        card = tk.LabelFrame(
            dlg, text=" Konfigurasi Kunci & Akses Developer ",
            font=("Segoe UI", 9, "bold"), fg="#0f766e", bg="#ffffff",
            padx=16, pady=14, relief="solid", bd=1
        )
        card.pack(fill="both", expand=True, padx=16, pady=16)

        grid = tk.Frame(card, bg="#ffffff")
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)

        tk.Label(grid, text="PIN Developer Baru (kosongkan jika tetap):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=0, sticky="w", pady=6)
        ent_pin = tk.Entry(grid, font=("Segoe UI", 10), show="•", relief="solid", bd=1, width=14)
        ent_pin.grid(row=0, column=1, sticky="w", pady=6, ipady=2)

        tk.Label(grid, text="Default Kode App:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=0, sticky="w", pady=6)
        cbo_app = ttk.Combobox(grid, values=["MT02", "MT01", "POS01"], state="readonly", width=12)
        cbo_app.grid(row=1, column=1, sticky="w", pady=6)
        cbo_app.set(self.cfg.get("default_app_code", "MT02"))

        tk.Label(grid, text="Private Key Ed25519 (Hex 64-char):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 4))
        ent_key = tk.Entry(grid, font=("Consolas", 9), show="•", relief="solid", bd=1)
        ent_key.grid(row=3, column=0, columnspan=2, sticky="ew", pady=2, ipady=4)
        curr_key = self.cfg.get("license_private_key_hex", "")
        if not curr_key:
            try:
                curr_key = get_developer_private_key()
            except Exception:
                curr_key = ""
        ent_key.insert(0, curr_key)

        lbl_info = tk.Label(
            card,
            text=f"Lokasi File Konfigurasi: {CONFIG_FILE_PATH}",
            font=("Segoe UI", 8), fg="#64748b", bg="#ffffff", wraplength=500, justify="left"
        )
        lbl_info.pack(anchor="w", pady=(10, 0))

        btn_box = tk.Frame(dlg, bg="#f8fafc")
        btn_box.pack(fill="x", padx=16, pady=(0, 14))

        def _save():
            new_pin = ent_pin.get().strip()
            new_app = cbo_app.get().strip() or "MT02"
            new_key = ent_key.get().strip()

            if new_key:
                try:
                    validate_private_key_hex(new_key)
                except ValueError as e:
                    messagebox.showerror("Private Key Tidak Valid", str(e), parent=dlg)
                    return

            if new_pin:
                self.cfg["pin_hash"] = _hash_pin_pbkdf2(new_pin)
                self.cfg.pop("pin", None)
            self.cfg["default_app_code"] = new_app
            try:
                if new_key:
                    os.makedirs(os.path.dirname(PRIVATE_KEY_FILE_PATH), exist_ok=True, **({} if os.name == "nt" else {"mode": 0o700}))
                    tmp_key = PRIVATE_KEY_FILE_PATH + ".tmp"
                    with open(tmp_key, "w", encoding="utf-8") as kf:
                        kf.write(new_key)
                    try:
                        os.chmod(tmp_key, 0o600)
                    except OSError:
                        pass
                    os.replace(tmp_key, PRIVATE_KEY_FILE_PATH)
                    try:
                        from desktop.secrets_store import _restrict_windows_acl
                        _restrict_windows_acl(PRIVATE_KEY_FILE_PATH)
                    except Exception:
                        pass
                    self.cfg.pop("license_private_key_hex", None)
                save_dev_config(self.cfg)
            except Exception as e:
                messagebox.showerror(
                    "Gagal Menyimpan",
                    f"Pengaturan tidak dapat disimpan:\n{e}",
                    parent=dlg,
                )
                return
            self._refresh_key_status_badge()
            messagebox.showinfo("Berhasil", "Pengaturan developer berhasil disimpan (PIN ter-hash & Key terlindungi ACL)!", parent=dlg)
            dlg.destroy()

        tk.Button(
            btn_box, text="Simpan Pengaturan", font=("Segoe UI", 9, "bold"),
            bg="#0f766e", fg="#ffffff", relief="flat", padx=16, pady=7,
            cursor="hand2", command=_save
        ).pack(side="right", padx=(8, 0))

        tk.Button(
            btn_box, text="Batal", font=("Segoe UI", 9),
            bg="#e2e8f0", fg="#334155", relief="flat", padx=14, pady=7,
            cursor="hand2", command=dlg.destroy
        ).pack(side="right")

    def _export_license_file(self):
        key = self.lbl_serial_key.cget("text")
        if not key or "----" in key:
            messagebox.showwarning("Key Kosong", "Generate key terlebih dahulu sebelum mengekspor file lisensi!", parent=self)
            return

        sig = getattr(self, "generated_signature", "")
        if not sig:
            messagebox.showwarning("Signature Kosong", "Generate key terlebih dahulu!", parent=self)
            return

        file_path = filedialog.asksaveasfilename(
            parent=self,
            title="Simpan File Lisensi TOKOKU",
            defaultextension=".lic",
            initialfile="tokoku.lic",
            filetypes=[("TOKOKU License File", "*.lic"), ("JSON File", "*.json"), ("All Files", "*.*")]
        )
        if not file_path:
            return

        snap = getattr(self, "_signed_snapshot", None)
        if not snap or snap.get("signature") != sig or snap.get("serial") != key:
            messagebox.showwarning("Snapshot Tidak Cocok", "Generate ulang serial & signature sebelum ekspor!", parent=self)
            return

        lic_data = {**snap, "is_activated": True}

        try:
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(lic_data, f, indent=2)
            messagebox.showinfo("Sukses Ekspor", f"File lisensi resmi berhasil disimpan ke:\n{file_path}\n\nKirimkan file 'tokoku.lic' ini ke pelanggan untuk aktivasi instan 1-klik.", parent=self)
        except Exception as e:
            messagebox.showerror("Gagal Simpan", f"Gagal menyimpan file lisensi:\n{e}", parent=self)

    def _open_whatsapp_preview_dialog(self):
        key = self.lbl_serial_key.cget("text")
        if not key or "----" in key:
            messagebox.showwarning("Key Kosong", "Generate key terlebih dahulu!", parent=self)
            return

        snap = getattr(self, "_signed_snapshot", None) or {}
        name = snap.get("user_name") or self.ent_customer_name.get().strip() or "Pelanggan"
        phone = snap.get("phone") or self.ent_customer_phone.get().strip()
        date_str = snap.get("install_date") or self.ent_install_date.get().strip()
        hwid = snap.get("hwid") or self.ent_customer_hwid.get().strip().upper()
        sig = snap.get("signature") or getattr(self, "generated_signature", "")

        wa_text = (
            f"Halo Bpk/Ibu *{name}*,\n"
            f"Terima kasih telah menggunakan aplikasi *TOKOKU POS & Inventory System*.\n\n"
            f"Berikut adalah Lisensi & Serial Key Aktivasi Resmi Anda:\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔑 *Serial Key*   : `{key}`\n"
            f"📅 *Tgl Aktivasi* : {date_str}\n"
            f"📱 *No. WhatsApp*  : {phone}\n"
            f"🖥️ *Hardware ID*  : `{hwid}`\n"
            f"🔏 *Signature*    : `{sig}`\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"👉 *Petunjuk Aktivasi*:\n"
            f"1. Buka aplikasi TOKOKU di komputer Anda.\n"
            f"2. Buka menu *Aplikasi ➔ Aktivasi Aplikasi*.\n"
            f"3. Klik tombol *Tempel Format WA* (otomatis terisi) atau masukkan Serial Key di atas.\n"
            f"4. Klik tombol *Aktifkan Sekarang*.\n\n"
            f"Jika membutuhkan bantuan teknis, hubungi kami di nomor ini.\n"
            f"Salam hangat,\n*Tim Developer TOKOKU*"
        )

        dlg = tk.Toplevel(self)
        dlg.title("💬 Format Pesan WhatsApp untuk Customer")
        dlg.geometry("560x500")
        dlg.configure(bg="#ffffff")
        dlg.transient(self)
        dlg.grab_set()

        self._center_subwindow(dlg, 560, 500)

        tk.Label(
            dlg, text="💬 PRATINJAU PESAN WHATSAPP SIAP KIRIM",
            font=("Segoe UI", 10, "bold"), fg="#16a34a", bg="#ffffff"
        ).pack(pady=(14, 4))

        txt_box = tk.Text(dlg, font=("Segoe UI", 9), wrap="word", padx=10, pady=10, relief="solid", bd=1)
        txt_box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        txt_box.insert("1.0", wa_text)

        btn_box = tk.Frame(dlg, bg="#ffffff")
        btn_box.pack(fill="x", padx=16, pady=(0, 14))

        def _copy_wa():
            self.clipboard_clear()
            self.clipboard_append(txt_box.get("1.0", "end-1c"))
            messagebox.showinfo("Tersalin", "Teks pesan WhatsApp siap kirim telah disalin ke clipboard!", parent=dlg)

        btn_copy_wa = tk.Button(
            btn_box, text="📋 Salin Seluruh Pesan WA", font=("Segoe UI", 9, "bold"),
            bg="#16a34a", fg="#ffffff", relief="flat", padx=16, pady=7,
            cursor="hand2", command=_copy_wa
        )
        btn_copy_wa.pack(side="right", padx=(8, 0))

        btn_close = tk.Button(
            btn_box, text="Tutup", font=("Segoe UI", 9),
            bg="#e2e8f0", fg="#334155", relief="flat", padx=14, pady=7,
            cursor="hand2", command=dlg.destroy
        )
        btn_close.pack(side="right")

    def _center_subwindow(self, win, w, h):
        win.update_idletasks()
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        win.geometry(f"{w}x{h}+{x}+{y}")

    # =========================================================================
    # TAB 2: RIWAYAT PENERBITAN KEY & EXPORT EXCEL
    # =========================================================================
    def _build_history_tab(self):
        tab = self.tab_history

        top_bar = tk.Frame(tab, bg="#ffffff", padx=16, pady=12)
        top_bar.pack(fill="x")

        tk.Label(top_bar, text="Cari Riwayat:", font=("Segoe UI", 9, "bold"), bg="#ffffff").pack(side="left", padx=(0, 6))
        self.ent_search_history = tk.Entry(top_bar, font=("Segoe UI", 9), width=26, relief="solid", bd=1)
        self.ent_search_history.pack(side="left", padx=(0, 10), ipady=2)
        self.ent_search_history.bind("<KeyRelease>", lambda e: self._load_history_table())

        btn_refresh = tk.Button(
            top_bar, text="🔄 Refresh", font=("Segoe UI", 9),
            bg="#f1f5f9", fg="#334155", relief="solid", bd=1, padx=12, pady=5,
            cursor="hand2", command=self._load_history_table
        )
        btn_refresh.pack(side="left")

        btn_export = tk.Button(
            top_bar, text="📊 Export ke Excel (.xlsx)", font=("Segoe UI", 9, "bold"),
            bg="#16a34a", fg="#ffffff", relief="flat", padx=16, pady=5,
            cursor="hand2", command=self._export_history_to_excel
        )
        btn_export.pack(side="right")

        btn_delete_selected = tk.Button(
            top_bar, text="🗑️ Hapus Terpilih", font=("Segoe UI", 9),
            bg="#fee2e2", fg="#dc2626", relief="solid", bd=1, padx=12, pady=5,
            cursor="hand2", command=self._delete_selected_log
        )
        btn_delete_selected.pack(side="right", padx=(0, 8))

        # Table Treeview
        table_frame = tk.Frame(tab, bg="#ffffff", padx=16, pady=6)
        table_frame.pack(fill="both", expand=True)

        cols = ("timestamp", "customer", "phone", "hwid", "app_code", "install_date", "serial_key")
        self.tree_history = ttk.Treeview(table_frame, columns=cols, show="headings", height=14)
        self.tree_history.heading("timestamp", text="Waktu Penerbitan")
        self.tree_history.heading("customer", text="Nama Pelanggan")
        self.tree_history.heading("phone", text="No. HP / WA")
        self.tree_history.heading("hwid", text="Hardware ID (HWID)")
        self.tree_history.heading("app_code", text="Kode App")
        self.tree_history.heading("install_date", text="Tgl Install")
        self.tree_history.heading("serial_key", text="Serial Key yang Diterbitkan")

        self.tree_history.column("timestamp", width=130, anchor="center")
        self.tree_history.column("customer", width=160, anchor="w")
        self.tree_history.column("phone", width=110, anchor="center")
        self.tree_history.column("hwid", width=120, anchor="center")
        self.tree_history.column("app_code", width=70, anchor="center")
        self.tree_history.column("install_date", width=90, anchor="center")
        self.tree_history.column("serial_key", width=190, anchor="center")

        scroll_y = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree_history.yview)
        self.tree_history.configure(yscrollcommand=scroll_y.set)

        self.tree_history.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self._load_history_table()

    def _load_history_table(self):
        for item in self.tree_history.get_children():
            self.tree_history.delete(item)

        q = getattr(self, "ent_search_history", None)
        query = q.get().strip().lower() if q else ""

        logs = load_license_logs()
        for idx, entry in enumerate(logs):
            c_name = str(entry.get("customer_name", ""))
            c_phone = str(entry.get("phone", ""))
            c_hwid = str(entry.get("hwid", ""))
            c_key = str(entry.get("serial_key", ""))

            if query:
                match = (query in c_name.lower() or query in c_phone.lower() or query in c_hwid.lower() or query in c_key.lower())
                if not match:
                    continue

            self.tree_history.insert(
                "", "end", iid=str(idx),
                values=(
                    entry.get("timestamp", "-"),
                    c_name,
                    c_phone,
                    c_hwid,
                    entry.get("app_code", "MT02"),
                    entry.get("install_date", "-"),
                    c_key
                )
            )

    def _delete_selected_log(self):
        selected = self.tree_history.selection()
        if not selected:
            messagebox.showwarning("Pilih Entri", "Pilih baris riwayat yang ingin dihapus!", parent=self)
            return

        if not messagebox.askyesno("Konfirmasi Hapus", "Hapus catatan riwayat lisensi terpilih dari log lokal?", parent=self):
            return

        idx = int(selected[0])
        logs = load_license_logs()
        if 0 <= idx < len(logs):
            logs.pop(idx)
            try:
                save_license_logs(logs)
            except Exception as e:
                messagebox.showerror("Gagal Menghapus", f"Perubahan log gagal disimpan:\n{e}", parent=self)
                return
            self._load_history_table()
            messagebox.showinfo("Terhapus", "Catatan lisensi berhasil dihapus dari log lokal.", parent=self)

    def _export_history_to_excel(self):
        if not HAS_OPENPYXL:
            messagebox.showerror("Error Dependensi", "Package openpyxl belum terpasang!", parent=self)
            return

        logs = load_license_logs()
        if not logs:
            messagebox.showwarning("Log Kosong", "Belum ada riwayat penerbitan lisensi untuk diexport!", parent=self)
            return

        default_fname = f"Riwayat_Lisensi_TOKOKU_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
        fpath = filedialog.asksaveasfilename(
            title="Simpan File Rekap Lisensi Excel",
            initialfile=default_fname,
            defaultextension=".xlsx",
            filetypes=[("Excel Workbook", "*.xlsx"), ("All Files", "*.*")],
            parent=self
        )
        if not fpath:
            return

        try:
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Riwayat Lisensi TOKOKU"

            # Header Styling
            headers = [
                "No", "Waktu Penerbitan", "Nama Pelanggan / Toko",
                "No. HP / WA", "Hardware ID (HWID)", "Kode Aplikasi",
                "Tanggal Install", "Serial Key Lisensi Resmi"
            ]
            ws.append(headers)

            hdr_fill = PatternFill(start_color="0F766E", end_color="0F766E", fill_type="solid")
            hdr_font = Font(name="Segoe UI", size=10, bold=True, color="FFFFFF")
            thin_border = Border(
                left=Side(style="thin", color="CBD5E1"),
                right=Side(style="thin", color="CBD5E1"),
                top=Side(style="thin", color="CBD5E1"),
                bottom=Side(style="thin", color="CBD5E1")
            )

            for col_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=1, column=col_idx)
                cell.fill = hdr_fill
                cell.font = hdr_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.border = thin_border

            # Data rows (sanitized against Excel formula injection)
            from desktop.export_helper import sanitize_excel_row
            for idx, entry in enumerate(logs, start=1):
                row = sanitize_excel_row([
                    idx,
                    entry.get("timestamp", "-"),
                    entry.get("customer_name", "-"),
                    entry.get("phone", "-"),
                    entry.get("hwid", "-"),
                    entry.get("app_code", "MT02"),
                    entry.get("install_date", "-"),
                    entry.get("serial_key", "-")
                ])
                ws.append(row)
                row_idx = idx + 1
                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    cell.font = Font(name="Segoe UI", size=9)
                    cell.border = thin_border
                    if col_idx in [1, 2, 4, 5, 6, 7, 8]:
                        cell.alignment = Alignment(horizontal="center" if col_idx != 3 else "left", vertical="center")

            # Column auto width
            for col in ws.columns:
                max_len = max(len(str(cell.value or "")) for cell in col)
                col_letter = openpyxl.utils.get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

            wb.save(fpath)
            messagebox.showinfo("Export Berhasil", f"Data riwayat lisensi berhasil diexport ke:\n{fpath}", parent=self)
        except Exception as e:
            messagebox.showerror("Gagal Export", f"Terjadi kesalahan saat export Excel:\n{e}", parent=self)

    # =========================================================================
    # TAB 3: VERIFIKASI BALIK (AUDIT KEY)
    # =========================================================================
    def _build_verify_tab(self):
        tab = self.tab_verify

        content = tk.Frame(tab, bg="#ffffff", padx=18, pady=14)
        content.pack(fill="both", expand=True)

        info_card = tk.Frame(content, bg="#f8fafc", padx=16, pady=10, relief="solid", bd=1)
        info_card.pack(fill="x", pady=(0, 12))

        tk.Label(
            info_card, text="🔍 FORM AUDIT & VERIFIKASI BALIK SERIAL KEY",
            font=("Segoe UI", 10, "bold"), fg="#0f766e", bg="#f8fafc"
        ).pack(anchor="w")

        tk.Label(
            info_card,
            text="Gunakan form ini bila customer komplain 'Key Tidak Valid' untuk memeriksa kecocokan data input vs rumus lisensi.",
            font=("Segoe UI", 8), fg="#64748b", bg="#f8fafc"
        ).pack(anchor="w", pady=(2, 0))

        # Form Inputs
        v_form = tk.LabelFrame(content, text=" Input Data yang Dilaporkan Customer ", font=("Segoe UI", 9, "bold"), bg="#ffffff", padx=16, pady=12)
        v_form.pack(fill="x", pady=(0, 12))

        vg = tk.Frame(v_form, bg="#ffffff")
        vg.pack(fill="x")
        vg.columnconfigure(1, weight=1)
        vg.columnconfigure(3, weight=1)

        tk.Label(vg, text="Serial Key yang Diuji:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=6)
        self.ent_v_key = tk.Entry(vg, font=("Consolas", 10, "bold"), relief="solid", bd=1)
        self.ent_v_key.grid(row=0, column=1, columnspan=3, sticky="ew", pady=6, ipady=3)

        tk.Label(vg, text="Nama Pelanggan:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=0, sticky="w", padx=(0, 8), pady=6)
        self.ent_v_name = tk.Entry(vg, font=("Segoe UI", 9), relief="solid", bd=1)
        self.ent_v_name.grid(row=1, column=1, sticky="ew", padx=(0, 20), pady=6, ipady=3)

        tk.Label(vg, text="No. HP / WA:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=2, sticky="w", padx=(0, 8), pady=6)
        self.ent_v_phone = tk.Entry(vg, font=("Segoe UI", 9), relief="solid", bd=1)
        self.ent_v_phone.grid(row=1, column=3, sticky="ew", pady=6, ipady=3)

        tk.Label(vg, text="Tanggal Install:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=0, sticky="w", padx=(0, 8), pady=6)
        self.ent_v_date = tk.Entry(vg, font=("Segoe UI", 9), width=18, relief="solid", bd=1)
        self.ent_v_date.grid(row=2, column=1, sticky="w", padx=(0, 20), pady=6, ipady=3)

        tk.Label(vg, text="Hardware ID (HWID):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=2, sticky="w", padx=(0, 8), pady=6)
        self.ent_v_hwid = tk.Entry(vg, font=("Consolas", 9), width=20, relief="solid", bd=1)
        self.ent_v_hwid.grid(row=2, column=3, sticky="w", pady=6, ipady=3)

        tk.Label(vg, text="Kode App:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=3, column=0, sticky="w", padx=(0, 8), pady=6)
        cb_app_main = getattr(self, "cb_app_code", None)
        app_vals = list(cb_app_main.cget("values")) if cb_app_main is not None else ["MT02", "TK01", "POS1"]
        self.cb_v_app_code = ttk.Combobox(vg, values=app_vals, font=("Consolas", 9, "bold"), width=12)
        self.cb_v_app_code.set((cb_app_main.get().strip() if cb_app_main is not None else "") or str(self.cfg.get("default_app_code", "MT02")) or "MT02")
        self.cb_v_app_code.grid(row=3, column=1, sticky="w", padx=(0, 20), pady=6)

        # Verify Button
        btn_v_act = tk.Button(
            content, text="🔍 PERIKSA & AUDIT KEABSAHAN KEY INI",
            font=("Segoe UI", 9, "bold"), bg="#0284c7", fg="#ffffff",
            activebackground="#0369a1", relief="flat", padx=18, pady=8,
            cursor="hand2", command=self._do_verify_audit_key
        )
        btn_v_act.pack(anchor="w", pady=(0, 12))

        # Result Card
        self.v_res_card = tk.LabelFrame(content, text=" Hasil Audit Perhitungan ", font=("Segoe UI", 9, "bold"), bg="#ffffff", padx=16, pady=12)
        self.v_res_card.pack(fill="both", expand=True)

        self.lbl_v_status = tk.Label(
            self.v_res_card, text="Masukkan data dan klik tombol periksa.",
            font=("Segoe UI", 11, "bold"), fg="#64748b", bg="#ffffff"
        )
        self.lbl_v_status.pack(anchor="w", pady=(0, 8))

        self.lbl_v_details = tk.Label(
            self.v_res_card, text="", font=("Consolas", 9),
            justify="left", bg="#ffffff", fg="#334155"
        )
        self.lbl_v_details.pack(anchor="w")

    def _do_verify_audit_key(self):
        test_key = self.ent_v_key.get().strip().upper()
        name = self.ent_v_name.get().strip()
        phone = self.ent_v_phone.get().strip()
        date_str = self.ent_v_date.get().strip()
        hwid = self.ent_v_hwid.get().strip().upper()

        if not test_key or not name or not phone or not date_str or not hwid:
            messagebox.showwarning("Form Belum Lengkap", "Lengkapi seluruh field untuk melakukan audit keabsahan key!", parent=self)
            return

        # Calculate expected serial memakai app_code pada form Verifikasi Balik
        audit_app_code = (
            self.cb_v_app_code.get().strip().upper()
            if hasattr(self, "cb_v_app_code")
            else ""
        ) or str(self.cfg.get("default_app_code", "MT02")).strip().upper() or "MT02"
        exp_serial, exp_blocks = calculate_activation_blocks(
            app_code=audit_app_code,
            install_date_str=date_str,
            user_name=name,
            phone=phone,
            hwid=hwid
        )

        test_blocks = test_key.split("-")
        is_exact_match = (test_key == exp_serial)

        if is_exact_match:
            self.lbl_v_status.config(text="✅ SERIAL KEY VALID 100% (COCOK DENGAN DATA PELANGGAN)", fg="#16a34a")
        else:
            self.lbl_v_status.config(text="❌ SERIAL KEY TIDAK VALID / DATA TIDAK COCOK", fg="#dc2626")

        detail_lines = [
            f"Serial yang Diuji : {test_key}",
            f"Serial yang Sah   : {exp_serial}",
            "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
            f"• Blok 1 [AppCode]      : Uji='{test_blocks[0] if len(test_blocks)>0 else ''}' vs Sah='{exp_blocks[0]}' -> {'MATCH ✅' if len(test_blocks)>0 and test_blocks[0]==exp_blocks[0] else 'MISMATCH ❌'}",
            f"• Blok 2 [Length Len]   : Uji='{test_blocks[1] if len(test_blocks)>1 else ''}' vs Sah='{exp_blocks[1]}' -> {'MATCH ✅' if len(test_blocks)>1 and test_blocks[1]==exp_blocks[1] else 'MISMATCH ❌'}",
            f"• Blok 3 [Initials+No]  : Uji='{test_blocks[2] if len(test_blocks)>2 else ''}' vs Sah='{exp_blocks[2]}' -> {'MATCH ✅' if len(test_blocks)>2 and test_blocks[2]==exp_blocks[2] else 'MISMATCH ❌'}",
            f"• Blok 4 [Date Formula] : Uji='{test_blocks[3] if len(test_blocks)>3 else ''}' vs Sah='{exp_blocks[3]}' -> {'MATCH ✅' if len(test_blocks)>3 and test_blocks[3]==exp_blocks[3] else 'MISMATCH ❌'}",
            f"• Blok 5 [HW-Signature] : Uji='{test_blocks[4] if len(test_blocks)>4 else ''}' vs Sah='{exp_blocks[4]}' -> {'MATCH ✅' if len(test_blocks)>4 and test_blocks[4]==exp_blocks[4] else 'MISMATCH ❌'}"
        ]

        self.lbl_v_details.config(text="\n".join(detail_lines))


if __name__ == "__main__":
    app = LicenseKeyGeneratorApp()
    app.mainloop()
