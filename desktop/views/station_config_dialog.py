import tkinter as tk
from tkinter import ttk, messagebox
import platform
import socket
import uuid
import os
import subprocess
import json

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_MONO_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    set_window_icon, center_window
)
from desktop.config import client_config, save_client_config
from desktop.api_client import api_client, run_in_background

def detect_installed_printers():
    """Mendeteksi seluruh printer fisik dan virtual yang terpasang di Windows."""
    printers = []
    default_printer = ""
    try:
        ps_script = "Get-CimInstance Win32_Printer | Select-Object Name, Default | ConvertTo-Json -Compress"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=4)
        if res.stdout.strip():
            data = json.loads(res.stdout.strip())
            if isinstance(data, dict):
                data = [data]
            for item in data:
                name = item.get("Name")
                if name:
                    printers.append(name)
                    if item.get("Default"):
                        default_printer = name
    except Exception:
        pass

    # Generic Fallbacks
    generic_presets = [
        "POS-58 USB Thermal Printer",
        "POS-80 USB Thermal Printer",
        "EPSON TM-T82 Receipt",
        "Generic / Text Only"
    ]
    for g in generic_presets:
        if g not in printers:
            printers.append(g)

    if not default_printer and printers:
        default_printer = printers[0]

    return printers, default_printer

def detect_scanner_ports():
    """Mendeteksi port barcode scanner (USB HID Keyboard Wedge & Serial COM Ports)."""
    ports = ["USB HID (Keyboard Wedge - Plug & Play Automatis)"]
    try:
        ps_script = "Get-CimInstance Win32_SerialPort | Select-Object DeviceID, Name | ConvertTo-Json -Compress"
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=4)
        if res.stdout.strip():
            data = json.loads(res.stdout.strip())
            if isinstance(data, dict):
                data = [data]
            for item in data:
                dev = item.get("DeviceID", "COM")
                nm = item.get("Name", "Serial Port")
                ports.append(f"{dev} ({nm})")
    except Exception:
        pass

    # Standard COM fallbacks
    for c in ["COM1 (Serial Port)", "COM2 (Serial Port)", "COM3 (USB Serial)", "COM4 (USB Serial)"]:
        if c not in ports:
            ports.append(c)

    return ports

def get_hardware_info():
    """Mendeteksi identitas perangkat keras (hardware fingerprint) komputer kasir secara komprehensif."""
    # 1. Hostname / Computer Name
    hostname = os.environ.get("COMPUTERNAME") or platform.node() or "POS-TERMINAL"

    # 2. Operating System
    os_name = platform.system()
    os_release = platform.release()
    os_info = f"{os_name} {os_release} ({platform.machine()})"

    # 3. Local IP Address
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip_address = s.getsockname()[0]
        s.close()
    except Exception:
        try:
            ip_address = socket.gethostbyname(socket.gethostname())
        except Exception:
            ip_address = "127.0.0.1"

    # 4. Hardware MAC Address
    try:
        mac_raw = uuid.getnode()
        mac_hex = f"{mac_raw:012X}"
        mac_address = ":".join(mac_hex[i:i+2] for i in range(0, 12, 2))
    except Exception:
        mac_address = "00:00:00:00:00:00"

    # 5. Printers & Scanner Ports
    printers, default_printer = detect_installed_printers()
    scanner_ports = detect_scanner_ports()

    return {
        "hostname": hostname,
        "os_info": os_info,
        "ip_address": ip_address,
        "mac_address": mac_address,
        "printers": printers,
        "default_printer": default_printer,
        "scanner_ports": scanner_ports
    }


class StationConfigDialog(tk.Toplevel):
    """
    Dialog CRUD Konfigurasi Station POS & Identifikasi Perangkat Keras
    Desain Luas, Rapi, & Bebas Teks/Tombol Terpotong
    """
    def __init__(self, parent, on_saved=None):
        super().__init__(parent)
        self.on_saved = on_saved

        self.title("Konfigurasi Identitas Station POS & Hardware")
        self.geometry("1180x730")
        self.minsize(1080, 660)
        self.resizable(False, False)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        set_window_icon(self)

        self.terminals_list = []
        self.stores_list = []
        self.selected_terminal = None
        self.hardware_info = get_hardware_info()

        self._build_ui()
        self._load_initial_data()

        center_window(self, 1180, 730, parent)

    def _build_ui(self):
        # =====================================================================
        # 1. HEADER (TOP PINNED)
        # =====================================================================
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🖥️", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Konfigurasi Identitas Station POS & Hardware",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Auto-Deteksi Hardware, Printer Thermal Windows, Port Barcode Scanner, & Multi-Station Database",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # =====================================================================
        # 2. BOTTOM ACTION TOOLBAR (BOTTOM PINNED)
        # =====================================================================
        bottom_bar = tk.Frame(self, bg="#004d40", padx=20, pady=12)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=20, pady=6, command=self.destroy
        )
        btn_cancel.pack(side="right")

        btn_save = tk.Button(
            bottom_bar, text="💾 Simpan Konfigurasi Station", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=20, pady=6, command=self._do_save_station
        )
        btn_save.pack(side="right", padx=(0, 12))

        btn_set_active = tk.Button(
            bottom_bar, text="⚡ Set Station Ini Sebagai Terminal Lokal", font=(FONT_NAME, 10, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=20, pady=6, command=self._apply_local_station
        )
        btn_set_active.pack(side="left")

        # =====================================================================
        # 3. MAIN SPLIT BODY (LEFT: FORM & HW SPECS, RIGHT: STATIONS TABLE)
        # =====================================================================
        body = tk.Frame(self, bg="#009688", padx=16, pady=8)
        body.pack(fill="both", expand=True, pady=(0, 4))

        # --- LEFT PANEL: FORM & HARDWARE AUTO-DETECTION ---
        left_panel = tk.Frame(body, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1, width=540)
        left_panel.pack(side="left", fill="both", expand=True, padx=(0, 8))

        # 1. Hardware Fingerprint Info Box (Auto-Detection)
        hw_box = tk.LabelFrame(
            left_panel, text=" 🔍 Identifikasi Hardware & Perangkat Ini (Auto-Detect) ",
            font=(FONT_NAME, 9, "bold"), fg="#004d40", bg="#f8fafc", padx=12, pady=8
        )
        hw_box.pack(fill="x", pady=(0, 8))
        hw_box.columnconfigure(1, weight=1)

        tk.Label(hw_box, text="Nama PC / Host:", font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#f8fafc").grid(row=0, column=0, sticky="w", pady=2)
        self.lbl_hw_hostname = tk.Label(hw_box, text=self.hardware_info["hostname"], font=(FONT_NAME, 8, "bold"), fg="#0284c7", bg="#f8fafc")
        self.lbl_hw_hostname.grid(row=0, column=1, sticky="w", padx=6, pady=2)

        tk.Label(hw_box, text="Sistem Operasi:", font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#f8fafc").grid(row=1, column=0, sticky="w", pady=2)
        self.lbl_hw_os = tk.Label(hw_box, text=self.hardware_info["os_info"], font=(FONT_NAME, 8), fg="#0f172a", bg="#f8fafc")
        self.lbl_hw_os.grid(row=1, column=1, sticky="w", padx=6, pady=2)

        tk.Label(hw_box, text="MAC / Hardware ID:", font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#f8fafc").grid(row=2, column=0, sticky="w", pady=2)
        self.lbl_hw_mac = tk.Label(hw_box, text=self.hardware_info["mac_address"], font=(FONT_MONO_NAME, 8, "bold"), fg="#059669", bg="#f8fafc")
        self.lbl_hw_mac.grid(row=2, column=1, sticky="w", padx=6, pady=2)

        tk.Label(hw_box, text="IP Jaringan Lokal:", font=(FONT_NAME, 8, "bold"), fg="#475569", bg="#f8fafc").grid(row=3, column=0, sticky="w", pady=2)
        self.lbl_hw_ip = tk.Label(hw_box, text=self.hardware_info["ip_address"], font=(FONT_MONO_NAME, 8), fg="#0f172a", bg="#f8fafc")
        self.lbl_hw_ip.grid(row=3, column=1, sticky="w", padx=6, pady=2)

        btn_redetect = tk.Button(
            hw_box, text="🔄 Deteksi Ulang\nSemua Perangkat", font=(FONT_NAME, 8, "bold"),
            bg="#e2e8f0", fg="#0f172a", activebackground="#cbd5e1", relief="flat", cursor="hand2", padx=10, pady=4, command=self._redetect_hardware
        )
        btn_redetect.grid(row=0, column=2, rowspan=3, sticky="e", padx=4)

        # 2. Form Input Station Config (Card Container with Fluid Grid)
        form_box = tk.LabelFrame(
            left_panel, text=" ⚙️ Konfigurasi Identitas Station POS ",
            font=(FONT_NAME, 9, "bold"), fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        form_box.pack(fill="both", expand=True)
        form_box.columnconfigure(0, weight=0, minsize=165)
        form_box.columnconfigure(1, weight=1)

        # Row 0: Station ID / Code
        tk.Label(form_box, text="Kode / Station ID:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_code = tk.Entry(form_box, font=(FONT_NAME, 10, "bold"), bg="#f8fafc", fg="#0284c7", relief="solid", bd=1)
        self.ent_code.grid(row=0, column=1, sticky="ew", padx=6, pady=3, ipady=3)

        # Row 1: Nama Station
        tk.Label(form_box, text="Nama Station POS:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_name = tk.Entry(form_box, font=(FONT_NAME, 10), bg="#f8fafc", relief="solid", bd=1)
        self.ent_name.grid(row=1, column=1, sticky="ew", padx=6, pady=3, ipady=3)

        # Row 2: Cabang Toko Assignment
        tk.Label(form_box, text="Cabang / Toko:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=2, column=0, sticky="w", pady=3)
        self.cb_store = ttk.Combobox(form_box, state="readonly", font=(FONT_NAME, 9))
        self.cb_store.grid(row=2, column=1, sticky="ew", padx=6, pady=3, ipady=2)

        # Row 3: Tipe Station
        tk.Label(form_box, text="Tipe Station POS:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=3, column=0, sticky="w", pady=3)
        self.cb_type = ttk.Combobox(
            form_box, state="readonly", font=(FONT_NAME, 9),
            values=[
                "KASIR_STANDALONE (Kasir Utama Standalone)",
                "KASIR_CLIENT_LAN (Client Kasir Jaringan)",
                "SUPERVISOR_STATION (Station Supervisor)",
                "BACKOFFICE_ADMIN (Komputer Kantor Admin)"
            ]
        )
        self.cb_type.grid(row=3, column=1, sticky="ew", padx=6, pady=3, ipady=2)
        self.cb_type.current(0)

        # Row 4: Default Printer Thermal (AUTO-DETECTED DROPDOWN)
        tk.Label(form_box, text="Default Printer (Auto):", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=4, column=0, sticky="w", pady=3)
        self.cb_printer = ttk.Combobox(form_box, font=(FONT_NAME, 9), values=self.hardware_info["printers"])
        self.cb_printer.grid(row=4, column=1, sticky="ew", padx=6, pady=3, ipady=2)
        if self.hardware_info["default_printer"]:
            self.cb_printer.set(self.hardware_info["default_printer"])

        # Row 5: Scanner Port (AUTO-DETECTED DROPDOWN)
        tk.Label(form_box, text="Port Scanner (Auto):", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=5, column=0, sticky="w", pady=3)
        self.cb_scanner = ttk.Combobox(form_box, font=(FONT_NAME, 9), values=self.hardware_info["scanner_ports"])
        self.cb_scanner.grid(row=5, column=1, sticky="ew", padx=6, pady=3, ipady=2)
        self.cb_scanner.current(0)

        # Row 6: Status Station
        tk.Label(form_box, text="Status Station:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=6, column=0, sticky="w", pady=3)
        self.cb_status = ttk.Combobox(
            form_box, state="readonly", font=(FONT_NAME, 9),
            values=["Aktif (Terdaftar)", "Nonaktif (Perbaikan / Cadangan)"]
        )
        self.cb_status.grid(row=6, column=1, sticky="ew", padx=6, pady=3, ipady=2)
        self.cb_status.current(0)

        # Row 7: Catatan Hardware
        tk.Label(form_box, text="Catatan Hardware:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=7, column=0, sticky="w", pady=3)
        self.ent_notes = tk.Entry(form_box, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_notes.grid(row=7, column=1, sticky="ew", padx=6, pady=3, ipady=3)

        # Checkbox Apply Local
        self.var_apply_local = tk.BooleanVar(value=True)
        chk_app = tk.Checkbutton(
            form_box, text="Gunakan sebagai identitas aktif Station di komputer ini",
            variable=self.var_apply_local, font=(FONT_NAME, 8, "bold"), fg="#004d40", bg="#ffffff"
        )
        chk_app.grid(row=8, column=0, columnspan=2, sticky="w", pady=(6, 0))

        # --- RIGHT PANEL: TERMINALS LIST TABLE ---
        right_panel = tk.Frame(body, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        right_panel.pack(side="right", fill="both", expand=True, padx=(8, 0))

        # Top Bar Table
        tb_top = tk.Frame(right_panel, bg="#ffffff")
        tb_top.pack(fill="x", pady=(0, 8))

        tk.Label(
            tb_top, text="📋 Daftar Station POS di Database",
            font=(FONT_NAME, 11, "bold"), fg="#0f172a", bg="#ffffff"
        ).pack(side="left")

        # Cleanly formatted action buttons on right side
        btn_box_top = tk.Frame(tb_top, bg="#ffffff")
        btn_box_top.pack(side="right")

        btn_new_st = tk.Button(
            btn_box_top, text="+ Station Baru", font=(FONT_NAME, 8, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._reset_to_new_station
        )
        btn_new_st.pack(side="left", padx=(0, 8))

        btn_del_st = tk.Button(
            btn_box_top, text="🗑️ Hapus Station", font=(FONT_NAME, 8, "bold"),
            bg="#ef4444", fg="#ffffff", activebackground="#dc2626", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._do_delete_station
        )
        btn_del_st.pack(side="left")

        # Treeview Table with Expanded Column Widths
        cols = ("no", "code", "name", "store", "type", "printer", "status")
        self.tree = ttk.Treeview(right_panel, columns=cols, show="headings", height=13)

        self.tree.heading("no", text="No.")
        self.tree.heading("code", text="Kode")
        self.tree.heading("name", text="Nama Station")
        self.tree.heading("store", text="Cabang")
        self.tree.heading("type", text="Tipe")
        self.tree.heading("printer", text="Printer Terpasang")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=38, anchor="center")
        self.tree.column("code", width=80, anchor="center")
        self.tree.column("name", width=140, anchor="w")
        self.tree.column("store", width=115, anchor="w")
        self.tree.column("type", width=120, anchor="w")
        self.tree.column("printer", width=130, anchor="w")
        self.tree.column("status", width=75, anchor="center")

        tree_scroll_y = ttk.Scrollbar(right_panel, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll_y.set)

        self.tree.pack(side="top", fill="both", expand=True)
        tree_scroll_y.pack(side="right", fill="y", before=self.tree)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        # Pagination Control (15 Baris / Halaman)
        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(right_panel, self._render_terminals_table, page_size=15, bg="#ffffff")
        self.paginator.pack(fill="x", side="bottom", pady=(6, 0))

    def _redetect_hardware(self):
        self.hardware_info = get_hardware_info()
        self.lbl_hw_hostname.configure(text=self.hardware_info["hostname"])
        self.lbl_hw_os.configure(text=self.hardware_info["os_info"])
        self.lbl_hw_mac.configure(text=self.hardware_info["mac_address"])
        self.lbl_hw_ip.configure(text=self.hardware_info["ip_address"])

        # Update detected printers and ports in comboboxes
        self.cb_printer["values"] = self.hardware_info["printers"]
        if self.hardware_info["default_printer"] and not self.selected_terminal:
            self.cb_printer.set(self.hardware_info["default_printer"])

        self.cb_scanner["values"] = self.hardware_info["scanner_ports"]

        if not self.selected_terminal:
            self.ent_notes.delete(0, "end")
            self.ent_notes.insert(0, f"Host: {self.hardware_info['hostname']} | OS: {self.hardware_info['os_info']}")

        messagebox.showinfo(
            "Deteksi Perangkat Berhasil",
            f"Perangkat keras berhasil di-scan otomatis:\n\n"
            f"• Host PC        : {self.hardware_info['hostname']}\n"
            f"• Sistem Operasi : {self.hardware_info['os_info']}\n"
            f"• MAC ID         : {self.hardware_info['mac_address']}\n"
            f"• IP Jaringan    : {self.hardware_info['ip_address']}\n"
            f"• Default Printer: {self.hardware_info['default_printer'] or 'POS Thermal USB'}\n"
            f"• Port Scanner   : {len(self.hardware_info['scanner_ports'])} port terdeteksi",
            parent=self
        )

    def _load_initial_data(self):
        # 1. Immediate sync populate if parent already has stores loaded
        if hasattr(self.master, "stores") and self.master.stores:
            self.stores_list = self.master.stores
            s_vals = [f"{s['id']} - {s['name']} ({s['code']})" for s in self.stores_list]
            self.cb_store["values"] = s_vals
            cur_store_id = client_config.get("store_id", 1)
            sel_idx = next((i for i, s in enumerate(self.stores_list) if s["id"] == cur_store_id), 0)
            if s_vals:
                self.cb_store.current(sel_idx)

        def _fetch():
            stores = api_client.get_stores() or []
            terminals = api_client.get_terminals() or []
            return stores, terminals

        def _on_done(result):
            if not self.winfo_exists(): return
            stores, terminals = result
            if stores:
                self.stores_list = stores
                s_vals = [f"{s['id']} - {s['name']} ({s['code']})" for s in self.stores_list]
                self.cb_store["values"] = s_vals
                cur_store_id = client_config.get("store_id", 1)
                sel_idx = next((i for i, s in enumerate(self.stores_list) if s["id"] == cur_store_id), 0)
                if s_vals:
                    if self.cb_store.current() < 0:
                        self.cb_store.current(sel_idx)

            self.terminals_list = terminals or []

            # Render Terminals table
            self._render_terminals_table()

            # Check if this station matches local config
            local_station_id = client_config.get("station_id", "POS-01")
            match = next((t for t in self.terminals_list if t["code"] == local_station_id), None)
            if match:
                self._fill_form(match)
            elif self.terminals_list:
                self._fill_form(self.terminals_list[0])
            else:
                self._reset_to_new_station()

        def _on_err(err):
            print(f"[StationConfigDialog Error]: {err}")

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _render_terminals_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_items, start_idx = self.paginator.get_slice(self.terminals_list)

        for idx, t in enumerate(page_items):
            status_txt = "🟢 Aktif" if t.get("is_active", True) else "🔴 Nonaktif"
            self.tree.insert("", "end", iid=str(t["id"]), values=(
                start_idx + idx + 1,
                t["code"],
                t["name"],
                t.get("store_name", "-"),
                t.get("type", "KASIR_STANDALONE"),
                t.get("printer_name", "-") or "-",
                status_txt
            ))

    def _fill_form(self, t):
        self.selected_terminal = t
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, t.get("code", ""))

        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, t.get("name", ""))

        # Store Selection
        st_id = t.get("store_id")
        for idx, s in enumerate(self.stores_list):
            if s["id"] == st_id:
                self.cb_store.current(idx)
                break

        # Type Selection
        t_type = t.get("type", "KASIR_STANDALONE")
        for idx, val in enumerate(self.cb_type["values"]):
            if t_type in val:
                self.cb_type.current(idx)
                break

        printer_val = t.get("printer_name") or self.hardware_info.get("default_printer") or "POS-58/80 Thermal USB"
        self.cb_printer.set(printer_val)

        scanner_val = t.get("scanner_port") or "USB HID (Keyboard Wedge - Plug & Play Automatis)"
        self.cb_scanner.set(scanner_val)

        self.cb_status.set("Aktif (Terdaftar)" if t.get("is_active", True) else "Nonaktif (Perbaikan / Cadangan)")

        self.ent_notes.delete(0, "end")
        self.ent_notes.insert(0, t.get("notes") or "")

    def _reset_to_new_station(self):
        self.selected_terminal = None
        new_code = f"POS-{len(self.terminals_list)+1:02d}"
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, new_code)

        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, f"Kasir Station {len(self.terminals_list)+1}")

        if self.stores_list:
            self.cb_store.current(0)
        self.cb_type.current(0)

        # Use auto-detected printer & scanner
        if self.hardware_info["default_printer"]:
            self.cb_printer.set(self.hardware_info["default_printer"])
        else:
            self.cb_printer.set("POS-58 USB Thermal Printer")

        self.cb_scanner.current(0)
        self.cb_status.current(0)

        self.ent_notes.delete(0, "end")
        self.ent_notes.insert(0, f"Host: {self.hardware_info['hostname']} | OS: {self.hardware_info['os_info']}")

        self.ent_code.focus_set()

    def _on_tree_selected(self, event):
        sel = self.tree.selection()
        if sel:
            t_id = int(sel[0])
            t = next((item for item in self.terminals_list if item["id"] == t_id), None)
            if t:
                self._fill_form(t)

    def _do_save_station(self):
        code = self.ent_code.get().strip().upper()
        name = self.ent_name.get().strip()

        if not code or not name:
            messagebox.showwarning("Peringatan", "Kode Station dan Nama Station POS wajib diisi!", parent=self)
            return

        if not self.stores_list:
            messagebox.showerror("Error", "Belum ada Cabang Toko terdaftar di database!", parent=self)
            return

        sel_store_idx = self.cb_store.current()
        store_id = self.stores_list[sel_store_idx]["id"] if 0 <= sel_store_idx < len(self.stores_list) else self.stores_list[0]["id"]
        store_name = self.stores_list[sel_store_idx]["name"] if 0 <= sel_store_idx < len(self.stores_list) else "-"

        type_raw = self.cb_type.get().split()[0]
        printer = self.cb_printer.get().strip()
        scanner = self.cb_scanner.get().strip()
        is_active = "Aktif" in self.cb_status.get()
        notes = self.ent_notes.get().strip()

        payload = {
            "code": code,
            "name": name,
            "store_id": store_id,
            "type": type_raw,
            "hostname": self.hardware_info["hostname"],
            "mac_address": self.hardware_info["mac_address"],
            "ip_address": self.hardware_info["ip_address"],
            "os_info": self.hardware_info["os_info"],
            "printer_name": printer,
            "scanner_port": scanner,
            "is_active": is_active,
            "notes": notes
        }

        def _task():
            if self.selected_terminal:
                return api_client.update_terminal(self.selected_terminal["id"], payload)
            else:
                return api_client.create_terminal(payload)

        def _on_done(saved_res):
            if not self.winfo_exists(): return

            # Jika opsi apply local aktif, simpan ke station_config.json
            if self.var_apply_local.get():
                client_config["station_id"] = code
                client_config["station_name"] = name
                client_config["store_id"] = store_id
                client_config["store_name"] = store_name
                client_config["printer_name"] = printer
                client_config["scanner_port"] = scanner
                save_client_config(client_config)

            messagebox.showinfo(
                "Sukses",
                f"Konfigurasi Station POS '{name}' ({code}) berhasil disimpan ke database!\n\n"
                f"• Hardware ID    : {self.hardware_info['mac_address']}\n"
                f"• Host PC        : {self.hardware_info['hostname']}\n"
                f"• Default Printer: {printer}\n"
                f"• Port Scanner   : {scanner}\n"
                f"• Cabang Toko    : {store_name}",
                parent=self
            )

            if self.on_saved:
                self.on_saved(saved_res)

            self._load_initial_data()

        def _on_err(e):
            messagebox.showerror("Error Simpan", f"Gagal menyimpan konfigurasi station: {e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)

    def _apply_local_station(self):
        code = self.ent_code.get().strip().upper()
        name = self.ent_name.get().strip()
        printer = self.cb_printer.get().strip()
        scanner = self.cb_scanner.get().strip()
        sel_store_idx = self.cb_store.current()
        store_id = self.stores_list[sel_store_idx]["id"] if 0 <= sel_store_idx < len(self.stores_list) else 1
        store_name = self.stores_list[sel_store_idx]["name"] if 0 <= sel_store_idx < len(self.stores_list) else "TOKOKU"

        client_config["station_id"] = code
        client_config["station_name"] = name
        client_config["store_id"] = store_id
        client_config["store_name"] = store_name
        client_config["printer_name"] = printer
        client_config["scanner_port"] = scanner
        save_client_config(client_config)

        messagebox.showinfo(
            "Terminal Lokal Diaktifkan",
            f"Komputer ini telah disetel sebagai Station Aktif:\n\n"
            f"• Station ID     : {code}\n"
            f"• Nama Station   : {name}\n"
            f"• Cabang Toko    : {store_name}\n"
            f"• Default Printer: {printer}\n"
            f"• Port Scanner   : {scanner}",
            parent=self
        )

    def _do_delete_station(self):
        if not self.selected_terminal:
            messagebox.showwarning("Pilih Station", "Pilih data station POS yang ingin dihapus dari tabel!", parent=self)
            return

        st_id = self.selected_terminal["id"]
        st_code = self.selected_terminal["code"]
        st_name = self.selected_terminal["name"]

        if not messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Apakah Anda yakin ingin menghapus Station POS '{st_name}' ({st_code}) dari database?",
            parent=self
        ):
            return

        def _task():
            return api_client.delete_terminal(st_id)

        def _on_done(res):
            messagebox.showinfo("Sukses", f"Station POS '{st_code}' berhasil dihapus.", parent=self)
            self._load_initial_data()

        def _on_err(e):
            messagebox.showerror("Error Hapus", f"Gagal menghapus station: {e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)
