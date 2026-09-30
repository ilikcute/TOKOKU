"""
TOKOKU POS - CLIENT INSTALLER WIZARD
Aplikasi Setup Wizard Grafis untuk Instalasi & Konfigurasi Client POS.
Dapat dijalankan langsung dengan Python atau dikompilasi menjadi Setup.exe.
"""

import os
import sys
import json
import shutil
import subprocess
import threading
import urllib.request
import urllib.error
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

DEFAULT_INSTALL_DIR = r"C:\TOKOKU_POS"
DEFAULT_SERVER_URL = "http://192.168.1.100:8000"
DEFAULT_STATION_ID = "POS-02"

def get_base_dir():
    """Mengembalikan direktori lokasi installer dijalankan."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))

def create_windows_shortcut(target_path, shortcut_path, icon_path=None, description="TOKOKU POS"):
    """Membuat Windows Shortcut (.lnk) menggunakan PowerShell WScript.Shell."""
    try:
        ps_target = target_path.replace("'", "''")
        ps_lnk = shortcut_path.replace("'", "''")
        work_dir = os.path.dirname(target_path).replace("'", "''")
        
        icon_cmd = ""
        if icon_path and os.path.exists(icon_path):
            ps_icon = icon_path.replace("'", "''")
            icon_cmd = f"$s.IconLocation = '{ps_icon}';"

        ps_script = (
            f"$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{ps_lnk}'); "
            f"$s.TargetPath = '{ps_target}'; "
            f"$s.WorkingDirectory = '{work_dir}'; "
            f"$s.Description = '{description}'; "
            f"{icon_cmd} "
            f"$s.Save()"
        )
        cmd = ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_script]
        subprocess.run(cmd, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        return True
    except Exception as e:
        print(f"Gagal membuat shortcut {shortcut_path}: {e}")
        return False

class InstallerWizard(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Setup Instalasi TOKOKU POS Client")
        self.geometry("620x520")
        self.resizable(False, False)

        # Set window icon if available
        base_dir = get_base_dir()
        icon_candidates = [
            os.path.join(base_dir, "app_icon.ico"),
            os.path.join(base_dir, "desktop", "assets", "app_icon.ico"),
            os.path.join(base_dir, "TOKOKU_POS", "_internal", "desktop", "assets", "app_icon.ico"),
            os.path.join(base_dir, "TOKOKU_POS", "desktop", "assets", "app_icon.ico"),
            os.path.join(base_dir, "TOKOKU_POS", "app_icon.ico")
        ]
        for ico in icon_candidates:
            if os.path.exists(ico):
                try:
                    self.iconbitmap(ico)
                    break
                except Exception:
                    pass

        self._init_variables()
        self._detect_source_dir()
        self._build_ui()

    def _init_variables(self):
        self.var_install_dir = tk.StringVar(value=DEFAULT_INSTALL_DIR)
        self.var_server_url = tk.StringVar(value=DEFAULT_SERVER_URL)
        self.var_station_id = tk.StringVar(value=DEFAULT_STATION_ID)
        self.var_station_name = tk.StringVar(value="Kasir Client 02")
        self.var_create_desktop = tk.BooleanVar(value=True)
        self.var_create_startmenu = tk.BooleanVar(value=True)
        self.var_status = tk.StringVar(value="Siap untuk memulai instalasi.")
        self.var_ping_result = tk.StringVar(value="")

    def _detect_source_dir(self):
        """Mencari direktori bundel TOKOKU_POS yang akan di-copy."""
        base_dir = get_base_dir()
        candidates = [
            os.path.join(base_dir, "TOKOKU_POS"),
            base_dir,
            os.path.join(base_dir, "..", "dist", "TOKOKU_POS"),
            os.path.join(base_dir, "dist", "TOKOKU_POS"),
        ]
        self.source_dir = None
        for c in candidates:
            if os.path.exists(os.path.join(c, "TOKOKU_POS.exe")):
                self.source_dir = os.path.abspath(c)
                break

    def _build_ui(self):
        # Header Frame
        header_frame = tk.Frame(self, bg="#1e293b", height=80)
        header_frame.pack(fill=tk.X, side=tk.TOP)
        header_frame.pack_propagate(False)

        lbl_title = tk.Label(
            header_frame,
            text="TOKOKU POS - Setup Wizard Client",
            font=("Segoe UI", 14, "bold"),
            bg="#1e293b",
            fg="#f8fafc"
        )
        lbl_title.pack(anchor="w", padx=20, pady=(15, 2))

        lbl_subtitle = tk.Label(
            header_frame,
            text="Panduan instalasi & konfigurasi otomatis untuk workstation kasir client",
            font=("Segoe UI", 9),
            bg="#1e293b",
            fg="#94a3b8"
        )
        lbl_subtitle.pack(anchor="w", padx=20)

        # Main Body Frame
        body_frame = tk.Frame(self, padx=20, pady=15)
        body_frame.pack(fill=tk.BOTH, expand=True)

        # 1. Target Folder
        lbl_dir = tk.Label(body_frame, text="Folder Tujuan Instalasi:", font=("Segoe UI", 9, "bold"))
        lbl_dir.grid(row=0, column=0, sticky="w", pady=(0, 2))

        dir_frame = tk.Frame(body_frame)
        dir_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        entry_dir = tk.Entry(dir_frame, textvariable=self.var_install_dir, font=("Segoe UI", 9))
        entry_dir.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        btn_browse = tk.Button(dir_frame, text="Pilih...", command=self._browse_dir, width=8)
        btn_browse.pack(side=tk.RIGHT)

        # 2. Server URL & Ping Test
        lbl_url = tk.Label(body_frame, text="Alamat URL Server Utama (FastAPI):", font=("Segoe UI", 9, "bold"))
        lbl_url.grid(row=2, column=0, sticky="w", pady=(0, 2))

        url_frame = tk.Frame(body_frame)
        url_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 5))
        entry_url = tk.Entry(url_frame, textvariable=self.var_server_url, font=("Segoe UI", 9))
        entry_url.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        self.btn_ping = tk.Button(url_frame, text="Tes Koneksi", command=self._test_server_connection, width=12, bg="#0284c7", fg="white", font=("Segoe UI", 8, "bold"))
        self.btn_ping.pack(side=tk.RIGHT)

        self.lbl_ping_status = tk.Label(body_frame, textvariable=self.var_ping_result, font=("Segoe UI", 8), fg="#64748b")
        self.lbl_ping_status.grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, 10))

        # 3. Station ID & Station Name
        lbl_station = tk.Label(body_frame, text="Identitas Terminal Kasir (Station ID):", font=("Segoe UI", 9, "bold"))
        lbl_station.grid(row=5, column=0, sticky="w", pady=(0, 2))

        station_frame = tk.Frame(body_frame)
        station_frame.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(0, 10))

        tk.Label(station_frame, text="ID:").pack(side=tk.LEFT, padx=(0, 5))
        entry_id = tk.Entry(station_frame, textvariable=self.var_station_id, width=12, font=("Segoe UI", 9))
        entry_id.pack(side=tk.LEFT, padx=(0, 15))

        tk.Label(station_frame, text="Nama Kasir:").pack(side=tk.LEFT, padx=(0, 5))
        entry_name = tk.Entry(station_frame, textvariable=self.var_station_name, font=("Segoe UI", 9))
        entry_name.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # 4. Shortcut Options
        chk_frame = tk.Frame(body_frame)
        chk_frame.grid(row=7, column=0, columnspan=2, sticky="w", pady=(5, 10))
        chk_desktop = tk.Checkbutton(chk_frame, text="Buat Shortcut di Desktop", variable=self.var_create_desktop, font=("Segoe UI", 9))
        chk_desktop.pack(side=tk.LEFT, padx=(0, 15))
        chk_start = tk.Checkbutton(chk_frame, text="Tambahkan ke Start Menu", variable=self.var_create_startmenu, font=("Segoe UI", 9))
        chk_start.pack(side=tk.LEFT)

        # 5. Progress Bar & Status
        self.progress_bar = ttk.Progressbar(body_frame, mode="indeterminate")
        self.progress_bar.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(10, 5))

        lbl_status = tk.Label(body_frame, textvariable=self.var_status, font=("Segoe UI", 8, "italic"), fg="#475569")
        lbl_status.grid(row=9, column=0, columnspan=2, sticky="w")

        # Bottom Action Bar
        bottom_frame = tk.Frame(self, bg="#f1f5f9", height=50)
        bottom_frame.pack(fill=tk.X, side=tk.BOTTOM)
        bottom_frame.pack_propagate(False)

        btn_cancel = tk.Button(bottom_frame, text="Batal", command=self.destroy, width=10)
        btn_cancel.pack(side=tk.RIGHT, padx=(5, 20), pady=10)

        self.btn_install = tk.Button(
            bottom_frame,
            text="Install Sekarang",
            command=self._start_installation,
            width=16,
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 9, "bold")
        )
        self.btn_install.pack(side=tk.RIGHT, padx=5, pady=10)

        if not self.source_dir:
            self.var_status.set("PERINGATAN: Berkas TOKOKU_POS.exe tidak ditemukan di direktori installer.")
            self.btn_install.config(state=tk.DISABLED)

    def _browse_dir(self):
        chosen = filedialog.askdirectory(initialdir=self.var_install_dir.get(), title="Pilih Folder Instalasi")
        if chosen:
            self.var_install_dir.set(chosen)

    def _test_server_connection(self):
        url = self.var_server_url.get().strip().rstrip("/")
        self.btn_ping.config(state=tk.DISABLED)
        self.var_ping_result.set("Menguji koneksi ke server...")
        self.lbl_ping_status.config(fg="#0284c7")

        def _do_ping():
            try:
                test_url = f"{url}/api/health"
                req = urllib.request.Request(test_url, headers={"User-Agent": "TOKOKU-Installer"})
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    if resp.status == 200:
                        self.after(0, lambda: self._on_ping_done(True, f"✓ Terhubung ke Server ({url})"))
                        return
                self.after(0, lambda: self._on_ping_done(False, f"Server merespon tetapi bukan status 200."))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda: self._on_ping_done(False, f"✕ Gagal terhubung ke {url} ({err_msg})"))

        threading.Thread(target=_do_ping, daemon=True).start()

    def _on_ping_done(self, success, message):
        self.btn_ping.config(state=tk.NORMAL)
        self.var_ping_result.set(message)
        self.lbl_ping_status.config(fg="#16a34a" if success else "#dc2626")

    def _start_installation(self):
        target_dir = self.var_install_dir.get().strip()
        server_url = self.var_server_url.get().strip().rstrip("/")
        station_id = self.var_station_id.get().strip()

        if not target_dir:
            messagebox.showwarning("Perhatian", "Pilih folder tujuan instalasi.")
            return

        if not server_url:
            messagebox.showwarning("Perhatian", "Alamat URL Server tidak boleh kosong.")
            return

        if not station_id:
            messagebox.showwarning("Perhatian", "Station ID tidak boleh kosong (contoh: POS-02).")
            return

        self.btn_install.config(state=tk.DISABLED)
        self.progress_bar.start(10)
        self.var_status.set("Memulai proses penyalinan file...")

        threading.Thread(target=self._run_install_thread, daemon=True).start()

    def _run_install_thread(self):
        try:
            target_dir = os.path.abspath(self.var_install_dir.get().strip())
            server_url = self.var_server_url.get().strip().rstrip("/")
            station_id = self.var_station_id.get().strip()
            station_name = self.var_station_name.get().strip() or f"Kasir {station_id}"

            # 1. Pastikan folder target ada
            os.makedirs(target_dir, exist_ok=True)
            self.after(0, lambda: self.var_status.set(f"Menyalin berkas aplikasi ke {target_dir}..."))

            # 2. Copy file dari source_dir ke target_dir (jika belum terpasang)
            src_abs = os.path.abspath(self.source_dir) if self.source_dir else None
            is_same_dir = False
            if src_abs and os.path.exists(target_dir):
                try:
                    is_same_dir = os.path.samefile(src_abs, target_dir)
                except Exception:
                    is_same_dir = (os.path.normcase(os.path.abspath(src_abs)) == os.path.normcase(os.path.abspath(target_dir)))

            has_app_already = (
                os.path.exists(os.path.join(target_dir, "TOKOKU_POS.exe")) and
                os.path.exists(os.path.join(target_dir, "_internal"))
            )

            if src_abs and not is_same_dir and not has_app_already:
                for item in os.listdir(src_abs):
                    s = os.path.join(src_abs, item)
                    d = os.path.join(target_dir, item)
                    try:
                        if os.path.isdir(s):
                            shutil.copytree(s, d, dirs_exist_ok=True)
                        else:
                            shutil.copy2(s, d)
                    except OSError:
                        pass

            # 3. Tulis / Update station_config.json
            self.after(0, lambda: self.var_status.set("Mengkonfigurasi station_config.json..."))
            config_file = os.path.join(target_dir, "station_config.json")
            example_cfg = os.path.join(target_dir, "station_config.example.json")

            config_data = {}
            if os.path.exists(example_cfg):
                try:
                    with open(example_cfg, "r", encoding="utf-8") as f:
                        config_data = json.load(f)
                except Exception:
                    pass

            config_data.update({
                "server_url": server_url,
                "station_id": station_id,
                "station_name": station_name,
                "auto_print_receipt": True
            })

            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2)

            # 4. Buat Shortcut jika dipilih
            exe_path = os.path.join(target_dir, "TOKOKU_POS.exe")
            icon_path = os.path.join(target_dir, "_internal", "desktop", "assets", "app_icon.ico")
            if not os.path.exists(icon_path):
                icon_path = os.path.join(target_dir, "desktop", "assets", "app_icon.ico")
            if not os.path.exists(icon_path):
                icon_path = exe_path

            if self.var_create_desktop.get():
                self.after(0, lambda: self.var_status.set("Membuat shortcut Desktop..."))
                desktop_folder = os.path.join(os.environ.get("USERPROFILE", ""), "Desktop")
                if os.path.exists(desktop_folder):
                    create_windows_shortcut(
                        exe_path,
                        os.path.join(desktop_folder, "TOKOKU POS.lnk"),
                        icon_path,
                        f"TOKOKU POS Kasir ({station_id})"
                    )

            if self.var_create_startmenu.get():
                self.after(0, lambda: self.var_status.set("Membuat shortcut Start Menu..."))
                startmenu_folder = os.path.join(
                    os.environ.get("APPDATA", ""),
                    r"Microsoft\Windows\Start Menu\Programs\TOKOKU POS"
                )
                os.makedirs(startmenu_folder, exist_ok=True)
                create_windows_shortcut(
                    exe_path,
                    os.path.join(startmenu_folder, "TOKOKU POS.lnk"),
                    icon_path,
                    f"TOKOKU POS Kasir ({station_id})"
                )

            self.after(0, self._on_install_success)

        except Exception as e:
            err_text = str(e)
            self.after(0, lambda: self._on_install_error(err_text))

    def _on_install_success(self):
        self.progress_bar.stop()
        self.var_status.set("Instalasi berhasil diselesaikan!")
        target_exe = os.path.join(self.var_install_dir.get().strip(), "TOKOKU_POS.exe")

        ans = messagebox.askyesno(
            "Instalasi Berhasil",
            "TOKOKU POS Client berhasil diinstall dan dikonfigurasi!\n\n"
            "Apakah Anda ingin membuka aplikasi TOKOKU POS sekarang?"
        )
        if ans:
            try:
                subprocess.Popen([target_exe], cwd=self.var_install_dir.get().strip())
            except Exception as e:
                messagebox.showerror("Gagal Menjalankan", f"Tidak dapat membuka aplikasi: {e}")
        self.destroy()

    def _on_install_error(self, err_msg):
        self.progress_bar.stop()
        self.btn_install.config(state=tk.NORMAL)
        self.var_status.set(f"Gagal: {err_msg}")
        messagebox.showerror("Kesalahan Instalasi", f"Terjadi kesalahan saat instalasi:\n{err_msg}")

if __name__ == "__main__":
    app = InstallerWizard()
    app.mainloop()
