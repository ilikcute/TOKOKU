import tkinter as tk
from tkinter import ttk, messagebox
import os
import re
import json

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL,
    center_window
)
from desktop.config import client_config, save_client_config, CONFIG_FILE

ENV_FILE = ".env"

def parse_database_url():
    """Membaca konfigurasi koneksi database dari station_config.json atau .env"""
    # 1. Cek station_config.json terlebih dahulu
    if client_config.get("db_host"):
        return {
            "host": client_config.get("db_host", "localhost"),
            "database": client_config.get("db_name", "pos_inventory_db"),
            "user": client_config.get("db_user", "root"),
            "password": client_config.get("db_password", ""),
            "port": str(client_config.get("db_port", "3306"))
        }

    # 2. Cek file .env
    host = "localhost"
    database = "pos_inventory_db"
    user = "root"
    password = ""
    port = "3306"

    if os.path.exists(ENV_FILE):
        try:
            with open(ENV_FILE, "r", encoding="utf-8") as f:
                content = f.read()
                match = re.search(r"DATABASE_URL=mysql\+pymysql://([^:]+):([^@]*)@([^:]+):(\d+)/([^\s\?]+)", content)
                if match:
                    user = match.group(1)
                    password = match.group(2)
                    host = match.group(3)
                    port = match.group(4)
                    database = match.group(5)
        except Exception:
            pass

    return {
        "host": host,
        "database": database,
        "user": user,
        "password": password,
        "port": port
    }

def save_database_config(host, database, user, password, port):
    """Menyimpan konfigurasi koneksi database ke .env dan station_config.json"""
    # 1. Simpan ke station_config.json
    client_config["db_host"] = host
    client_config["db_name"] = database
    client_config["db_user"] = user
    client_config["db_password"] = password
    client_config["db_port"] = int(port) if port.isdigit() else 3306
    save_client_config(client_config)

    # 2. Simpan / Perbarui file .env
    db_url = f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"
    try:
        lines = []
        has_db_url = False
        if os.path.exists(ENV_FILE):
            with open(ENV_FILE, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("DATABASE_URL="):
                        lines.append(f"DATABASE_URL={db_url}\n")
                        has_db_url = True
                    else:
                        lines.append(line)
        if not has_db_url:
            lines.insert(0, f"DATABASE_URL={db_url}\n")

        with open(ENV_FILE, "w", encoding="utf-8") as f:
            f.writelines(lines)
        return True
    except Exception as e:
        print(f"Error writing to .env: {e}")
        return False

def test_mysql_connection(host, database, user, password, port):
    """Melakukan uji koneksi live ke MySQL server"""
    try:
        import pymysql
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
    Dialog Pengaturan Koneksi Database MySQL
    Desain Modern berbasis Card Container (Selaras dengan Profil Toko)
    """
    def __init__(self, parent):
        super().__init__(parent)
        self.title("Pengaturan Koneksi MySQL")
        self.geometry("640x510")
        self.minsize(580, 480)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        self.current_cfg = parse_database_url()
        self._build_ui()

        center_window(self, 640, 510, parent)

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
            title_box, text="Pengaturan Koneksi Database MySQL",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Konfigurasi Host Server, Port, & Kredensial Database Client POS",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. MAIN CARD CONTAINER (WHITE CARD ON TEAL BACKGROUND)
        card_container = tk.Frame(self, bg="#ffffff", padx=22, pady=18, relief="solid", bd=1)
        card_container.pack(fill="both", expand=True, padx=16, pady=(12, 10))

        # Grid configuration for fluid responsive width
        card_container.columnconfigure(0, weight=0, minsize=160)
        card_container.columnconfigure(1, weight=1)

        # Row 0: IP Address Server
        tk.Label(
            card_container, text="IP Address Server", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=0, column=0, sticky="w", pady=5)
        self.ent_host = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_host.grid(row=0, column=1, sticky="ew", pady=5, ipady=4)
        self.ent_host.insert(0, self.current_cfg.get("host", "localhost"))

        # Row 1: Database
        tk.Label(
            card_container, text="Nama Database", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=5)
        self.ent_database = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_database.grid(row=1, column=1, sticky="ew", pady=5, ipady=4)
        self.ent_database.insert(0, self.current_cfg.get("database", "pos_inventory_db"))

        # Row 2: User
        tk.Label(
            card_container, text="User Database", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=2, column=0, sticky="w", pady=5)
        self.ent_user = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_user.grid(row=2, column=1, sticky="ew", pady=5, ipady=4)
        self.ent_user.insert(0, self.current_cfg.get("user", "root"))

        # Row 3: Password (with Show/Hide Toggle)
        tk.Label(
            card_container, text="Password Database", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=3, column=0, sticky="w", pady=5)

        pwd_box = tk.Frame(card_container, bg="#ffffff")
        pwd_box.grid(row=3, column=1, sticky="ew", pady=5)
        pwd_box.columnconfigure(0, weight=1)

        self.ent_password = tk.Entry(
            pwd_box, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, show="*", highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_password.grid(row=0, column=0, sticky="ew", padx=(0, 8), ipady=4)
        self.ent_password.insert(0, self.current_cfg.get("password", ""))

        self.show_pwd_var = tk.BooleanVar(value=False)
        btn_eye = tk.Checkbutton(
            pwd_box, text="Lihat Password", variable=self.show_pwd_var, font=(FONT_NAME, 8, "bold"),
            bg="#ffffff", fg="#475569", selectcolor="#ffffff", activebackground="#ffffff",
            activeforeground="#0f172a", command=self._toggle_pwd_visibility
        )
        btn_eye.grid(row=0, column=1, sticky="e")

        # Row 4: Port
        tk.Label(
            card_container, text="Port MySQL", font=(FONT_NAME, 9, "bold"),
            fg="#334155", bg="#ffffff", anchor="w"
        ).grid(row=4, column=0, sticky="w", pady=5)
        self.ent_port = tk.Entry(
            card_container, font=(FONT_NAME, 10), bg="#f8fafc", fg="#0f172a",
            relief="solid", bd=1, highlightthickness=1, highlightcolor="#0284c7"
        )
        self.ent_port.grid(row=4, column=1, sticky="ew", pady=5, ipady=4)
        self.ent_port.insert(0, self.current_cfg.get("port", "3306"))

        # 3. BOTTOM ACTION BUTTONS
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Batal", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="Simpan Pengaturan", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self._do_save
        )
        btn_save.pack(side="right", padx=(0, 8))

        btn_test = tk.Button(
            bottom_bar, text="🔌 Tes Koneksi", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=16, pady=5, command=self._do_test_connection
        )
        btn_test.pack(side="right", padx=(0, 8))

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
