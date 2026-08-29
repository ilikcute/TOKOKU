import os
import sys
import re
import json
from datetime import datetime
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

# Add project root to sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from desktop.license_core import (
    calculate_activation_blocks,
    calculate_digital_signature,
    get_machine_hardware_id,
    SECRET_DEV_SALT
)

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

DEV_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_FILE_PATH = os.path.join(DEV_TOOLS_DIR, "license_issued_log.json")
CONFIG_FILE_PATH = os.path.join(DEV_TOOLS_DIR, ".dev_config.json")
DEFAULT_PIN = "2026"

HWID_REGEX = re.compile(r"^HW-[0-9A-F]{4}-[0-9A-F]{4}$", re.IGNORECASE)


def load_dev_config() -> dict:
    if os.path.exists(CONFIG_FILE_PATH):
        try:
            with open(CONFIG_FILE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    default_cfg = {"pin": DEFAULT_PIN, "default_app_code": "MT02"}
    save_dev_config(default_cfg)
    return default_cfg


def save_dev_config(cfg: dict):
    try:
        with open(CONFIG_FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        print(f"Failed to save dev config: {e}")


def load_license_logs() -> list:
    if os.path.exists(LOG_FILE_PATH):
        try:
            with open(LOG_FILE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []


def save_license_logs(logs: list):
    try:
        with open(LOG_FILE_PATH, "w", encoding="utf-8") as f:
            json.dump(logs, f, indent=2)
    except Exception as e:
        print(f"Failed to save license logs: {e}")


def append_license_log(entry: dict):
    logs = load_license_logs()
    logs.insert(0, entry)  # Prepend newest
    save_license_logs(logs)


# =============================================================================
# PIN PROTECTION MODAL
# =============================================================================
class PinProtectionDialog(tk.Toplevel):
    def __init__(self, parent, on_success):
        super().__init__(parent)
        self.on_success = on_success
        self.cfg = load_dev_config()
        self.correct_pin = self.cfg.get("pin", DEFAULT_PIN)

        self.title("🔐 Otorisasi Developer TOKOKU")
        self.geometry("440x260")
        self.resizable(False, False)
        self.configure(bg="#0f172a")  # Dark slate
        self.transient(parent)
        self.grab_set()

        self._center_window(440, 260)
        self._build_ui()

    def _center_window(self, w, h):
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _build_ui(self):
        tk.Label(
            self, text="🛡️ TOKOKU DEVELOPER KEY GENERATOR",
            font=("Segoe UI", 11, "bold"), fg="#38bdf8", bg="#0f172a"
        ).pack(pady=(18, 4))

        tk.Label(
            self, text="Tools ini khusus untuk Developer internal.\nMasukkan PIN Keamanan untuk membuka generator:",
            font=("Segoe UI", 9), fg="#94a3b8", bg="#0f172a", justify="center"
        ).pack(pady=(0, 14))

        self.ent_pin = tk.Entry(
            self, font=("Segoe UI", 14, "bold"), show="•",
            justify="center", width=12, bg="#1e293b", fg="#ffffff",
            insertbackground="#38bdf8", relief="flat", bd=4
        )
        self.ent_pin.pack(pady=(0, 16))
        self.ent_pin.bind("<Return>", lambda e: self._verify_pin())

        btn_box = tk.Frame(self, bg="#0f172a")
        btn_box.pack(fill="x", padx=40)

        btn_enter = tk.Button(
            btn_box, text="🔓 Masuk", font=("Segoe UI", 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1",
            activeforeground="#ffffff", relief="flat", padx=16, pady=6,
            cursor="hand2", command=self._verify_pin
        )
        btn_enter.pack(side="right", padx=(8, 0))

        btn_exit = tk.Button(
            btn_box, text="Batal", font=("Segoe UI", 9),
            bg="#334155", fg="#cbd5e1", activebackground="#475569",
            activeforeground="#ffffff", relief="flat", padx=12, pady=6,
            cursor="hand2", command=self.master.destroy
        )
        btn_exit.pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self.master.destroy)
        self.after(100, self.ent_pin.focus_set)

    def _verify_pin(self):
        pin_input = self.ent_pin.get().strip()
        if pin_input == self.correct_pin:
            self.destroy()
            self.on_success()
        else:
            messagebox.showerror("PIN Salah", "PIN Developer yang Anda masukkan salah!", parent=self)
            self.ent_pin.delete(0, "end")
            self.ent_pin.focus_set()


# =============================================================================
# MAIN DEVELOPER KEY GENERATOR APPLICATION
# =============================================================================
class LicenseKeyGeneratorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("🛠️ TOKOKU — Activation Key Generator (Developer Suite)")
        self.geometry("920x680")
        self.minsize(860, 620)
        self.configure(bg="#f8fafc")

        self._center_window(920, 680)
        self.withdraw()  # Sembunyikan sampai PIN berhasil divalidasi

        # Show PIN auth modal
        PinProtectionDialog(self, on_success=self._on_pin_success)

    def _center_window(self, w, h):
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = (sw - w) // 2
        y = (sh - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    def _on_pin_success(self):
        self.deiconify()
        self._build_main_ui()

    def _build_main_ui(self):
        # 1. Header Banner
        header = tk.Frame(self, bg="#0f766e", padx=20, pady=12)
        header.pack(fill="x")

        tk.Label(
            header, text="🔑 GENERATOR KEY AKTIVASI LISENSI TOKOKU",
            font=("Segoe UI", 14, "bold"), fg="#ffffff", bg="#0f766e"
        ).pack(anchor="w")

        tk.Label(
            header, text="Tools Internal Developer — Menghasilkan Serial Key 5-Blok Resmi & Log Pencatatan Customer",
            font=("Segoe UI", 9), fg="#ccfbf1", bg="#0f766e"
        ).pack(anchor="w", pady=(2, 0))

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
    # TAB 1: GENERATOR FORM
    # =========================================================================
    def _build_generator_tab(self):
        tab = self.tab_generator

        content = tk.Frame(tab, bg="#ffffff", padx=20, pady=14)
        content.pack(fill="both", expand=True)

        # Form Left Card
        form_card = tk.LabelFrame(
            content, text=" 📝 Data Pelanggan & Spesifikasi Lisensi ",
            font=("Segoe UI", 9, "bold"), fg="#0f766e", bg="#ffffff",
            padx=14, pady=12, relief="solid", bd=1
        )
        form_card.pack(fill="x", pady=(0, 12))

        form_grid = tk.Frame(form_card, bg="#ffffff")
        form_grid.pack(fill="x")

        # Row 0: App Code & Install Date
        tk.Label(form_grid, text="Kode Aplikasi:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=0, sticky="w", pady=4)
        self.cb_app_code = ttk.Combobox(form_grid, values=["MT02", "TOKOKU", "POS01", "CUSTOM"], width=14)
        self.cb_app_code.set("MT02")
        self.cb_app_code.grid(row=0, column=1, sticky="w", padx=(6, 20), pady=4)

        tk.Label(form_grid, text="Tanggal Install (YYYY-MM-DD):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=2, sticky="w", pady=4)
        self.ent_install_date = tk.Entry(form_grid, font=("Segoe UI", 9), width=16, relief="solid", bd=1)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.ent_install_date.grid(row=0, column=3, sticky="w", padx=(6, 0), pady=4)

        # Row 1: Customer Name & Phone
        tk.Label(form_grid, text="Nama Pelanggan / Toko:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=0, sticky="w", pady=6)
        self.ent_customer_name = tk.Entry(form_grid, font=("Segoe UI", 9), width=28, relief="solid", bd=1)
        self.ent_customer_name.grid(row=1, column=1, sticky="w", padx=(6, 20), pady=6)

        tk.Label(form_grid, text="No. HP / WhatsApp:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=2, sticky="w", pady=6)
        self.ent_customer_phone = tk.Entry(form_grid, font=("Segoe UI", 9), width=20, relief="solid", bd=1)
        self.ent_customer_phone.grid(row=1, column=3, sticky="w", padx=(6, 0), pady=6)

        # Row 2: Customer Hardware ID (HWID)
        tk.Label(form_grid, text="Hardware ID (HWID):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=0, sticky="w", pady=6)
        hw_box = tk.Frame(form_grid, bg="#ffffff")
        hw_box.grid(row=2, column=1, columnspan=3, sticky="ew", padx=(6, 0), pady=6)

        self.ent_customer_hwid = tk.Entry(hw_box, font=("Consolas", 10, "bold"), fg="#0f172a", width=22, relief="solid", bd=1)
        self.ent_customer_hwid.pack(side="left", padx=(0, 8))
        self.ent_customer_hwid.bind("<KeyRelease>", self._on_hwid_keyrelease)

        self.lbl_hwid_val = tk.Label(hw_box, text="Format: HW-XXXX-XXXX (12 Karakter)", font=("Segoe UI", 8, "italic"), fg="#64748b", bg="#ffffff")
        self.lbl_hwid_val.pack(side="left")

        # Action Buttons for Generation
        btn_bar = tk.Frame(content, bg="#ffffff")
        btn_bar.pack(fill="x", pady=(0, 14))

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
            relief="solid", bd=1, padx=12, pady=6, cursor="hand2",
            command=self._clear_generator_form
        )
        btn_clear.pack(side="left", padx=(10, 0))

        # Result Display Card
        res_card = tk.LabelFrame(
            content, text=" 🎯 Hasil Serial Key Aktivasi Resmi ",
            font=("Segoe UI", 9, "bold"), fg="#0f766e", bg="#f0fdfa",
            padx=16, pady=14, relief="solid", bd=1
        )
        res_card.pack(fill="x")

        res_box = tk.Frame(res_card, bg="#f0fdfa")
        res_box.pack(fill="x")

        self.lbl_serial_key = tk.Label(
            res_box, text="---- - ---- - ---- - ---- - ----",
            font=("Consolas", 18, "bold"), fg="#0f766e", bg="#ffffff",
            relief="solid", bd=1, padx=16, pady=10
        )
        self.lbl_serial_key.pack(side="left", fill="x", expand=True, padx=(0, 12))

        btn_copy = tk.Button(
            res_box, text="📋 Salin Key", font=("Segoe UI", 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1",
            activeforeground="#ffffff", relief="flat", padx=14, pady=10,
            cursor="hand2", command=self._copy_key_to_clipboard
        )
        btn_copy.pack(side="left", padx=(0, 6))

        btn_wa = tk.Button(
            res_box, text="💬 Format Pesan WA", font=("Segoe UI", 9, "bold"),
            bg="#16a34a", fg="#ffffff", activebackground="#15803d",
            activeforeground="#ffffff", relief="flat", padx=14, pady=10,
            cursor="hand2", command=self._open_whatsapp_preview_dialog
        )
        btn_wa.pack(side="left")

        # Breakdown Blocks Info
        self.lbl_block_info = tk.Label(
            res_card, text="Struktur 5-Blok: [B1: AppCode] - [B2: LenName+LenPhone] - [B3: Initials+Digits] - [B4: DateFormula] - [B5: HW-Signature]",
            font=("Segoe UI", 8), fg="#0d9488", bg="#f0fdfa"
        )
        self.lbl_block_info.pack(anchor="w", pady=(8, 0))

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
        self.lbl_serial_key.config(text=serial_key, fg="#0f766e")
        self.lbl_block_info.config(
            text=f"Rincian Blok: [B1: {blocks[0]}] - [B2: {blocks[1]}] - [B3: {blocks[2]}] - [B4: {blocks[3]}] - [B5: {blocks[4]}]"
        )

        # Log to local history
        log_entry = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "customer_name": user_name,
            "phone": phone,
            "hwid": hwid,
            "app_code": app_code,
            "install_date": install_date,
            "serial_key": serial_key
        }
        append_license_log(log_entry)
        self._load_history_table()

    def _copy_key_to_clipboard(self):
        key = self.lbl_serial_key.cget("text")
        if not key or "----" in key:
            messagebox.showwarning("Key Kosong", "Generate key terlebih dahulu sebelum menyalin!", parent=self)
            return
        self.clipboard_clear()
        self.clipboard_append(key)
        messagebox.showinfo("Tersalin", f"Serial Key `{key}` telah disalin ke clipboard!", parent=self)

    def _open_whatsapp_preview_dialog(self):
        key = self.lbl_serial_key.cget("text")
        if not key or "----" in key:
            messagebox.showwarning("Key Kosong", "Generate key terlebih dahulu!", parent=self)
            return

        name = self.ent_customer_name.get().strip() or "Pelanggan"
        phone = self.ent_customer_phone.get().strip()
        date_str = self.ent_install_date.get().strip()
        hwid = self.ent_customer_hwid.get().strip().upper()

        wa_text = (
            f"Halo Bpk/Ibu *{name}*,\n"
            f"Terima kasih telah menggunakan aplikasi *TOKOKU POS & Inventory System*.\n\n"
            f"Berikut adalah Lisensi & Serial Key Aktivasi Resmi Anda:\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"🔑 *Serial Key*   : `{key}`\n"
            f"📅 *Tgl Aktivasi* : {date_str}\n"
            f"🖥️ *Hardware ID*  : `{hwid}`\n"
            f"━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
            f"👉 *Petunjuk Aktivasi*:\n"
            f"1. Buka aplikasi TOKOKU di komputer Anda.\n"
            f"2. Buka menu *Aplikasi ➔ Aktivasi Aplikasi*.\n"
            f"3. Masukkan Nama Toko, No. HP, dan salin-tempel *Serial Key* di atas.\n"
            f"4. Klik tombol *Aktifkan Lisensi Sekarang*.\n\n"
            f"Jika membutuhkan bantuan teknis, hubungi kami di nomor ini.\n"
            f"Salam hangat,\n*Tim Developer TOKOKU*"
        )

        dlg = tk.Toplevel(self)
        dlg.title("💬 Format Pesan WhatsApp untuk Customer")
        dlg.geometry("540x480")
        dlg.configure(bg="#ffffff")
        dlg.transient(self)
        dlg.grab_set()

        self._center_subwindow(dlg, 540, 480)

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
            bg="#16a34a", fg="#ffffff", relief="flat", padx=14, pady=6,
            cursor="hand2", command=_copy_wa
        )
        btn_copy_wa.pack(side="right", padx=(8, 0))

        btn_close = tk.Button(
            btn_box, text="Tutup", font=("Segoe UI", 9),
            bg="#e2e8f0", fg="#334155", relief="flat", padx=12, pady=6,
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

        top_bar = tk.Frame(tab, bg="#ffffff", padx=14, pady=10)
        top_bar.pack(fill="x")

        tk.Label(top_bar, text="Cari Riwayat:", font=("Segoe UI", 9, "bold"), bg="#ffffff").pack(side="left", padx=(0, 6))
        self.ent_search_history = tk.Entry(top_bar, font=("Segoe UI", 9), width=24, relief="solid", bd=1)
        self.ent_search_history.pack(side="left", padx=(0, 10))
        self.ent_search_history.bind("<KeyRelease>", lambda e: self._load_history_table())

        btn_refresh = tk.Button(
            top_bar, text="🔄 Refresh", font=("Segoe UI", 9),
            bg="#f1f5f9", fg="#334155", relief="solid", bd=1, padx=10, pady=4,
            cursor="hand2", command=self._load_history_table
        )
        btn_refresh.pack(side="left")

        btn_export = tk.Button(
            top_bar, text="📊 Export ke Excel (.xlsx)", font=("Segoe UI", 9, "bold"),
            bg="#16a34a", fg="#ffffff", relief="flat", padx=14, pady=4,
            cursor="hand2", command=self._export_history_to_excel
        )
        btn_export.pack(side="right")

        btn_delete_selected = tk.Button(
            top_bar, text="🗑️ Hapus Terpilih", font=("Segoe UI", 9),
            bg="#fee2e2", fg="#dc2626", relief="solid", bd=1, padx=10, pady=4,
            cursor="hand2", command=self._delete_selected_log
        )
        btn_delete_selected.pack(side="right", padx=(0, 8))

        # Table Treeview
        table_frame = tk.Frame(tab, bg="#ffffff", padx=14, pady=(0, 12))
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
        self.tree_history.column("customer", width=150, anchor="w")
        self.tree_history.column("phone", width=110, anchor="center")
        self.tree_history.column("hwid", width=120, anchor="center")
        self.tree_history.column("app_code", width=70, anchor="center")
        self.tree_history.column("install_date", width=90, anchor="center")
        self.tree_history.column("serial_key", width=180, anchor="center")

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
            save_license_logs(logs)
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

            # Data rows
            for idx, entry in enumerate(logs, start=1):
                row = [
                    idx,
                    entry.get("timestamp", "-"),
                    entry.get("customer_name", "-"),
                    entry.get("phone", "-"),
                    entry.get("hwid", "-"),
                    entry.get("app_code", "MT02"),
                    entry.get("install_date", "-"),
                    entry.get("serial_key", "-")
                ]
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

        content = tk.Frame(tab, bg="#ffffff", padx=20, pady=14)
        content.pack(fill="both", expand=True)

        info_card = tk.Frame(content, bg="#f8fafc", padx=14, pady=10, relief="solid", bd=1)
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
        v_form = tk.LabelFrame(content, text=" Input Data yang Dilaporkan Customer ", font=("Segoe UI", 9, "bold"), bg="#ffffff", padx=14, pady=10)
        v_form.pack(fill="x", pady=(0, 12))

        vg = tk.Frame(v_form, bg="#ffffff")
        vg.pack(fill="x")

        tk.Label(vg, text="Serial Key yang Diuji:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=0, column=0, sticky="w", pady=4)
        self.ent_v_key = tk.Entry(vg, font=("Consolas", 10, "bold"), width=32, relief="solid", bd=1)
        self.ent_v_key.grid(row=0, column=1, columnspan=3, sticky="w", padx=(6, 0), pady=4)

        tk.Label(vg, text="Nama Pelanggan:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=0, sticky="w", pady=4)
        self.ent_v_name = tk.Entry(vg, font=("Segoe UI", 9), width=24, relief="solid", bd=1)
        self.ent_v_name.grid(row=1, column=1, sticky="w", padx=(6, 16), pady=4)

        tk.Label(vg, text="No. HP / WA:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=1, column=2, sticky="w", pady=4)
        self.ent_v_phone = tk.Entry(vg, font=("Segoe UI", 9), width=18, relief="solid", bd=1)
        self.ent_v_phone.grid(row=1, column=3, sticky="w", padx=(6, 0), pady=4)

        tk.Label(vg, text="Tanggal Install:", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=0, sticky="w", pady=4)
        self.ent_v_date = tk.Entry(vg, font=("Segoe UI", 9), width=16, relief="solid", bd=1)
        self.ent_v_date.grid(row=2, column=1, sticky="w", padx=(6, 16), pady=4)

        tk.Label(vg, text="Hardware ID (HWID):", font=("Segoe UI", 9, "bold"), bg="#ffffff").grid(row=2, column=2, sticky="w", pady=4)
        self.ent_v_hwid = tk.Entry(vg, font=("Consolas", 9), width=18, relief="solid", bd=1)
        self.ent_v_hwid.grid(row=2, column=3, sticky="w", padx=(6, 0), pady=4)

        # Verify Button
        btn_v_act = tk.Button(
            content, text="🔍 PERIKSA & AUDIT KEABSAHAN KEY INI",
            font=("Segoe UI", 9, "bold"), bg="#0284c7", fg="#ffffff",
            activebackground="#0369a1", relief="flat", padx=16, pady=7,
            cursor="hand2", command=self._do_verify_audit_key
        )
        btn_v_act.pack(anchor="w", pady=(0, 12))

        # Result Card
        self.v_res_card = tk.LabelFrame(content, text=" Hasil Audit Perhitungan ", font=("Segoe UI", 9, "bold"), bg="#ffffff", padx=14, pady=10)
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

        # Calculate expected serial
        exp_serial, exp_blocks = calculate_activation_blocks(
            app_code="MT02",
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
