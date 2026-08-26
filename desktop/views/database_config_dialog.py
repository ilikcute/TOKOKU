import os
import re
import tkinter as tk
from tkinter import ttk, messagebox
import pymysql

from desktop.styles import (
    BG_HEADER_WHITE, BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, COLOR_BLUE, COLOR_GREEN,
    FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    center_window
)
from desktop.api_client import api_client, run_in_background

FONT_NAME = "Segoe UI"
ENV_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))


def parse_database_url():
    """Membaca DATABASE_URL dari file .env"""
    cfg = {
        "host": "localhost",
        "port": "3306",
        "user": "root",
        "password": "",
        "database": "pos_inventory_db"
    }

    if not os.path.exists(ENV_PATH):
        return cfg

    try:
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()

        for line in lines:
            line = line.strip()
            if line.startswith("DATABASE_URL="):
                val = line.split("=", 1)[1].strip().strip('"').strip("'")
                # Format: mysql+pymysql://user:password@host:port/database
                # Format: mysql+pymysql://user@host:port/database (tanpa password)
                match = re.match(r"mysql\+pymysql://([^:@]+)(?::([^@]*)?)?@([^:/]+)(?::(\d+))?/([^?]+)", val)
                if match:
                    cfg["user"] = match.group(1) or "root"
                    cfg["password"] = match.group(2) or ""
                    cfg["host"] = match.group(3) or "localhost"
                    cfg["port"] = match.group(4) or "3306"
                    cfg["database"] = match.group(5) or "pos_inventory_db"
                break
    except Exception:
        pass

    return cfg


def save_database_config(host, database, user, password, port):
    """Menyimpan DATABASE_URL baru ke file .env"""
    # Konstruksi URL MySQL
    if password:
        db_url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
    else:
        db_url = f"mysql+pymysql://{user}@{host}:{port}/{database}"

    lines = []
    found = False

    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8") as f:
            lines = f.readlines()

    new_lines = []
    for line in lines:
        if line.strip().startswith("DATABASE_URL="):
            new_lines.append(f'DATABASE_URL="{db_url}"\n')
            found = True
        else:
            new_lines.append(line)

    if not found:
        new_lines.append(f'DATABASE_URL="{db_url}"\n')

    try:
        with open(ENV_PATH, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
        return True
    except Exception:
        return False


def test_mysql_connection(host, database, user, password, port):
    """Menguji koneksi langsung ke MySQL Server via PyMySQL"""
    try:
        conn = pymysql.connect(
            host=host,
            user=user,
            password=password,
            port=int(port) if port.isdigit() else 3306,
            database=database,
            connect_timeout=4
        )
        conn.close()
        return True, "Koneksi ke Database MySQL Berhasil!"
    except Exception as e:
        return False, str(e)


class DatabaseConfigDialog(tk.Toplevel):
    """
    Dialog Pengaturan Koneksi Database MySQL & Sinkronisasi SQLite Lokal (Offline Mirror).
    Desain Modern berbasis Card Container dengan Manajemen Status Dual-Engine.
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Pengaturan Database & Sinkronisasi Offline")
        self.geometry("720x630")
        self.minsize(680, 580)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.current_cfg = parse_database_url()
        self._build_ui()

        center_window(self, 720, 630, parent)
        self.load_sync_status()

    def _build_ui(self):
        # 1. HEADER (DEEP TEAL WITH GEAR ICON BADGE)
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_gear = tk.Label(
            header, text="⚙️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_gear.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pengaturan Database & Sinkronisasi Offline",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Konfigurasi Koneksi MySQL Server & Replika SQLite Lokal (Offline-Resilient POS)",
            font=(FONT_NAME, 8), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card_container = tk.Frame(self, bg="#ffffff", padx=18, pady=14, relief="solid", bd=1)
        card_container.pack(fill="both", expand=True, padx=16, pady=(10, 8))

        # --- SECTION A: MYSQL SERVER CONFIGURATION ---
        tk.Label(
            card_container, text="🌐 KONEKSI DATABASE UTAMA (MYSQL SERVER)",
            font=(FONT_NAME, 9, "bold"), fg=BG_SIDEBAR_TEAL, bg="#ffffff"
        ).pack(anchor="w", pady=(0, 6))

        grid_mysql = tk.Frame(card_container, bg="#ffffff")
        grid_mysql.pack(fill="x", pady=(0, 10))
        grid_mysql.columnconfigure(0, weight=0, minsize=140)
        grid_mysql.columnconfigure(1, weight=1)

        # Row 0: IP Address Server
        tk.Label(grid_mysql, text="IP Server / Host", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_host = tk.Entry(grid_mysql, font=(FONT_NAME, 9), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_host.grid(row=0, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_host.insert(0, self.current_cfg.get("host", "localhost"))

        # Row 1: Database
        tk.Label(grid_mysql, text="Nama Database", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_database = tk.Entry(grid_mysql, font=(FONT_NAME, 9), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_database.grid(row=1, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_database.insert(0, self.current_cfg.get("database", "pos_inventory_db"))

        # Row 2: User
        tk.Label(grid_mysql, text="User Database", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=2, column=0, sticky="w", pady=3)
        self.ent_user = tk.Entry(grid_mysql, font=(FONT_NAME, 9), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_user.grid(row=2, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_user.insert(0, self.current_cfg.get("user", "root"))

        # Row 3: Password (with Show/Hide Toggle)
        tk.Label(grid_mysql, text="Password Database", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=3, column=0, sticky="w", pady=3)
        pwd_box = tk.Frame(grid_mysql, bg="#ffffff")
        pwd_box.grid(row=3, column=1, sticky="ew", pady=3)
        pwd_box.columnconfigure(0, weight=1)

        self.ent_password = tk.Entry(pwd_box, font=(FONT_NAME, 9), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, show="*", highlightthickness=1, highlightcolor="#0284c7")
        self.ent_password.grid(row=0, column=0, sticky="ew", padx=(0, 6), ipady=3)
        self.ent_password.insert(0, self.current_cfg.get("password", ""))

        self.show_pwd_var = tk.BooleanVar(value=False)
        btn_eye = tk.Checkbutton(
            pwd_box, text="Lihat", variable=self.show_pwd_var, font=(FONT_NAME, 7, "bold"),
            bg="#ffffff", fg="#475569", selectcolor="#ffffff", activebackground="#ffffff",
            activeforeground="#0f172a", command=self._toggle_pwd_visibility
        )
        btn_eye.grid(row=0, column=1, sticky="e")

        # Row 4: Port
        tk.Label(grid_mysql, text="Port MySQL", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#ffffff", anchor="w").grid(row=4, column=0, sticky="w", pady=3)
        self.ent_port = tk.Entry(grid_mysql, font=(FONT_NAME, 9), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7")
        self.ent_port.grid(row=4, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_port.insert(0, self.current_cfg.get("port", "3306"))

        # Divider
        tk.Frame(card_container, bg="#e2e8f0", height=1).pack(fill="x", pady=(4, 8))

        # --- SECTION B: SQLITE OFFLINE MIRROR & SYNC CONTROLS ---
        tk.Label(
            card_container, text="💾 BASIS DATA REPLIKA OFFLINE LOKAL (SQLITE MIRROR)",
            font=(FONT_NAME, 9, "bold"), fg="#0f766e", bg="#ffffff"
        ).pack(anchor="w", pady=(0, 4))

        sync_card = tk.Frame(card_container, bg="#f0fdfa", relief="solid", bd=1, padx=10, pady=8)
        sync_card.pack(fill="x", pady=(0, 4))

        self.lbl_sync_engine = tk.Label(
            sync_card, text="Status Engine: Memeriksa koneksi...",
            font=(FONT_NAME, 8, "bold"), fg="#0f766e", bg="#f0fdfa"
        )
        self.lbl_sync_engine.pack(anchor="w")

        self.lbl_sync_details = tk.Label(
            sync_card, text="Replika Lokal: tokoku.db | Terakhir Disinkronkan: -",
            font=(FONT_NAME, 8), fg="#475569", bg="#f0fdfa"
        )
        self.lbl_sync_details.pack(anchor="w", pady=(2, 2))

        self.lbl_offline_trxs = tk.Label(
            sync_card, text="Antrian Transaksi Offline: 0 data",
            font=(FONT_NAME, 8, "bold"), fg="#b45309", bg="#f0fdfa"
        )
        self.lbl_offline_trxs.pack(anchor="w")

        # Sync Action Buttons Grid (Rata 2 Kolom Simetris, Tidak Terputus)
        sync_btn_bar = tk.Frame(card_container, bg="#ffffff")
        sync_btn_bar.pack(fill="x", pady=(6, 0))
        sync_btn_bar.columnconfigure(0, weight=1, uniform="sync_action")
        sync_btn_bar.columnconfigure(1, weight=1, uniform="sync_action")

        self.btn_mirror_sync = tk.Button(
            sync_btn_bar, text="🔄 Sinkron Master Data (MySQL ➔ SQLite)", font=(FONT_NAME, 8, "bold"),
            bg="#0f766e", fg="#ffffff", activebackground="#115e59", activeforeground="#ffffff",
            relief="flat", cursor="hand2", pady=5, command=self._do_mirror_sync
        )
        self.btn_mirror_sync.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_upload_trxs = tk.Button(
            sync_btn_bar, text="⬆️ Unggah Transaksi (SQLite ➔ MySQL)", font=(FONT_NAME, 8, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", pady=5, command=self._do_upload_offline_trxs
        )
        self.btn_upload_trxs.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 9, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=14, pady=4, command=self.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="💾 Simpan Pengaturan", font=(FONT_NAME, 9, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=14, pady=4, command=self._do_save
        )
        btn_save.pack(side="right", padx=(0, 6))

        btn_test = tk.Button(
            bottom_bar, text="🔌 Tes Koneksi MySQL", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=14, pady=4, command=self._do_test_connection
        )
        btn_test.pack(side="right", padx=(0, 6))

    def load_sync_status(self):
        def _fetch():
            return api_client.get_sync_status()

        def _update_ui(res):
            if not res or not self.winfo_exists():
                return
            
            is_offline = res.get("is_offline_mode", False)
            mysql_ok = res.get("mysql_connected", False)
            last_sync = res.get("last_sync_time") or "Belum pernah"
            sqlite_size = res.get("sqlite_size_kb", 0)
            pending_trxs = res.get("pending_offline_trxs", 0)

            if is_offline:
                self.lbl_sync_engine.configure(
                    text="Status Engine: 🟠 MODE OFFLINE AKTIF (Menggunakan SQLite Lokal)",
                    fg="#b45309"
                )
            else:
                status_txt = "🟢 ONLINE (Terhubung ke MySQL Server)" if mysql_ok else "🟡 MYSQL TERHUBUNG LOKAL"
                self.lbl_sync_engine.configure(
                    text=f"Status Engine: {status_txt}",
                    fg="#15803d"
                )

            self.lbl_sync_details.configure(
                text=f"Replika Lokal: tokoku.db ({sqlite_size} KB) | Terakhir Sinkron: {last_sync}"
            )
            self.lbl_offline_trxs.configure(
                text=f"Antrian Transaksi Offline: {pending_trxs} transaksi belum diunggah"
            )

        run_in_background(_fetch, on_done=_update_ui, root=self)

    def _do_mirror_sync(self):
        self.btn_mirror_sync.configure(state="disabled", text="⏳ Menyinkronkan...")

        def _worker():
            return api_client.trigger_offline_mirror()

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_mirror_sync.configure(state="normal", text="🔄 Sinkronkan Master Data (MySQL ➔ SQLite)")
            if res and res.get("success"):
                messagebox.showinfo(
                    "Sinkronisasi Berhasil",
                    f"Master data berhasil disinkronkan ke SQLite lokal!\n\n{res.get('message', '')}",
                    parent=self
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Terjadi kesalahan koneksi server."
                messagebox.showerror("Sinkronisasi Gagal", err_msg, parent=self)

        run_in_background(_worker, on_done=_on_done, root=self)

    def _do_upload_offline_trxs(self):
        self.btn_upload_trxs.configure(state="disabled", text="⏳ Mengunggah...")

        def _worker():
            return api_client.upload_offline_transactions()

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_upload_trxs.configure(state="normal", text="⬆️ Unggah Transaksi Offline (SQLite ➔ MySQL)")
            if res and res.get("success"):
                messagebox.showinfo(
                    "Unggah Berhasil",
                    f"Transaksi offline berhasil diunggah ke MySQL Server!\n\n{res.get('message', '')}",
                    parent=self
                )
                self.load_sync_status()
            else:
                err_msg = res.get("message") if res else "Gagal mengunggah transaksi offline."
                messagebox.showerror("Unggah Gagal", err_msg, parent=self)

        run_in_background(_worker, on_done=_on_done, root=self)

    def _toggle_pwd_visibility(self):
        if self.show_pwd_var.get():
            self.ent_password.configure(show="")
        else:
            self.ent_password.configure(show="*")

    def _do_test_connection(self):
        host = self.ent_host.get().strip() or "localhost"
        database = self.ent_database.get().strip() or "pos_inventory_db"
        user = self.ent_user.get().strip() or "root"
        password = self.ent_password.get().strip()
        port = self.ent_port.get().strip() or "3306"

        ok, msg = test_mysql_connection(host, database, user, password, port)
        if ok:
            messagebox.showinfo(
                "Tes Koneksi Sukses",
                f"Berhasil terhubung ke MySQL Server!\n\n• Server: {host}:{port}\n• Database: {database}\n• User: {user}",
                parent=self
            )
        else:
            messagebox.showerror(
                "Tes Koneksi Gagal",
                f"Gagal terhubung ke MySQL Server:\n\n{msg}\n\nPastikan MySQL Server aktif dan IP/Port dapat dijangkau dari komputer ini.",
                parent=self
            )

    def _do_save(self):
        host = self.ent_host.get().strip() or "localhost"
        database = self.ent_database.get().strip() or "pos_inventory_db"
        user = self.ent_user.get().strip() or "root"
        password = self.ent_password.get().strip()
        port = self.ent_port.get().strip() or "3306"

        ok, msg = test_mysql_connection(host, database, user, password, port)
        if not ok:
            if not messagebox.askyesno(
                "Peringatan Koneksi Gagal",
                f"Koneksi ke MySQL Server gagal diuji:\n{msg}\n\nApakah Anda tetap ingin menyimpan pengaturan ini?",
                parent=self
            ):
                return

        saved = save_database_config(host, database, user, password, port)
        if saved:
            messagebox.showinfo(
                "Pengaturan Disimpan",
                f"Konfigurasi database MySQL berhasil disimpan!\n\n• Server: {host}:{port}\n• Database: {database}\n• User: {user}\n\nSilakan restart aplikasi agar koneksi baru aktif sepenuhnya.",
                parent=self
            )
            self.destroy()
        else:
            messagebox.showerror("Error", "Gagal menyimpan konfigurasi database!", parent=self)
