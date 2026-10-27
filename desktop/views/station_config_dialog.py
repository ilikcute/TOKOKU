import tkinter as tk
from tkinter import ttk, messagebox
import platform
import socket
import uuid
import os

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    FONT_MONO_NAME,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    get_zebra_tag,
    set_window_icon,
    setup_treeview_zebra_striping,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.config import client_config, save_client_config
from desktop.api_client import api_client, run_in_background
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_add, create_btn_delete
)

def detect_installed_printers():
    """Mendeteksi seluruh printer fisik dan virtual yang terpasang di Windows via Native Winreg (Instant < 1ms)."""
    printers = []
    default_printer = ""

    # 1. Native Windows Registry Detection (Instant < 1ms)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Devices") as key:
            num_values = winreg.QueryInfoKey(key)[1]
            for i in range(num_values):
                p_name, _, _ = winreg.EnumValue(key, i)
                if p_name and p_name not in printers:
                    printers.append(p_name)

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Windows") as key:
            def_val, _ = winreg.QueryValueEx(key, "Device")
            if def_val:
                default_printer = def_val.split(",")[0].strip()
    except Exception:
        pass

    # 2. Win32Print fallback (jika winreg kosong dan pywin32 tersedia)
    if not printers:
        try:
            import win32print
            for p in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS):
                p_name = p[2]
                if p_name and p_name not in printers:
                    printers.append(p_name)
            if not default_printer:
                default_printer = win32print.GetDefaultPrinter()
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
    """Mendeteksi port barcode scanner (USB HID Keyboard Wedge & Serial COM Ports) via Native Winreg (Instant < 1ms)."""
    ports = ["USB HID (Keyboard Wedge - Plug & Play Automatis)"]

    # 1. Native Windows Registry Detection (Instant < 1ms)
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            num_values = winreg.QueryInfoKey(key)[1]
            for i in range(num_values):
                dev_name, port_val, _ = winreg.EnumValue(key, i)
                dev_short = dev_name.split("\\")[-1]
                port_str = f"{port_val} ({dev_short})"
                if port_str not in ports:
                    ports.append(port_str)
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


class StationConfigDialog(StandardModal):
    """
    ⚡ Modern StandardModal: Dialog CRUD Konfigurasi Station POS & Identifikasi Perangkat Keras
    Desain Luas, Rapi, & Bebas Teks/Tombol Terpotong
    """
    def __init__(self, parent, on_saved=None):
        super().__init__(
            parent,
            title="Konfigurasi Identitas Station POS & Hardware",
            width=1080,
            height=620,
            icon_symbol="",
            subtitle="Auto-Deteksi Hardware, Printer Thermal Windows, Port Barcode Scanner, & Multi-Station Database",
            resizable=True
        )
        self.on_saved = on_saved

        set_window_icon(self)

        self.terminals_list = []
        self.stores_list = []
        self.selected_terminal = None
        self.hardware_info = get_hardware_info()

        self._build_ui()
        self.bind("<Destroy>", self._on_destroy_cleanup)
        self._load_initial_data()

    def _on_destroy_cleanup(self, event=None):
        if event is None or event.widget == self:
            try:
                self.canvas_left.unbind_all("<MouseWheel>")
            except Exception:
                pass

    def destroy(self):
        self._on_destroy_cleanup()
        super().destroy()

    def _build_ui(self):
        self.btn_save = create_btn_save(
            self.bottom_bar, text="Simpan Konfigurasi Station", size="sm", command=self._do_save_station
        )
        self.btn_save.pack(side="right", padx=(SP_0, SP_10))

        btn_set_active = create_btn_primary(
            self.bottom_bar, text="Set Station Ini Sebagai Terminal Lokal", size="sm", command=self._apply_local_station
        )
        btn_set_active.pack(side="left", padx=SP_8)

        # 2. MAIN SPLIT BODY (LEFT: FORM & HW SPECS, RIGHT: STATIONS TABLE)
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_8, pady=SP_8)
        body.pack(fill="both", expand=True)

        # --- LEFT PANEL: FORM & HARDWARE AUTO-DETECTION (SCROLLABLE CANVAS) ---
        left_panel = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1)
        left_panel.pack(side="left", fill="both", expand=False, padx=(SP_0, SP_6))

        self.canvas_left = tk.Canvas(left_panel, bg=BG_SURFACE_CARD, highlightthickness=0, width=480)
        scroll_left = ttk.Scrollbar(left_panel, orient="vertical", command=self.canvas_left.yview)
        self.canvas_left.configure(yscrollcommand=scroll_left.set)

        left_inner = tk.Frame(self.canvas_left, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10)
        win_left_id = self.canvas_left.create_window((0, 0), window=left_inner, anchor="nw")

        def _on_left_frame_config(e):
            self.canvas_left.configure(scrollregion=self.canvas_left.bbox("all"))

        def _on_canvas_config(e):
            self.canvas_left.itemconfig(win_left_id, width=e.width)

        left_inner.bind("<Configure>", _on_left_frame_config)
        self.canvas_left.bind("<Configure>", _on_canvas_config)

        scroll_left.pack(side="right", fill="y")
        self.canvas_left.pack(side="left", fill="both", expand=True)

        # 1. Hardware Fingerprint Info Box (Auto-Detection - Compact 2-Row Grid)
        hw_box = tk.LabelFrame(
            left_inner, text="Identifikasi Hardware & Perangkat Ini (Auto-Detect)",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, padx=SP_10, pady=SP_6
        )
        hw_box.pack(fill="x", pady=(SP_0, SP_6))
        hw_box.columnconfigure(1, weight=1)
        hw_box.columnconfigure(3, weight=1)

        # Row 0: Host & OS
        tk.Label(hw_box, text="Host:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.lbl_hw_hostname = tk.Label(hw_box, text=self.hardware_info["hostname"], font=(FONT_NAME, 8, "bold"), fg=COLOR_BLUE, bg=BG_INPUT_MUTED)
        self.lbl_hw_hostname.grid(row=0, column=1, sticky="w", padx=SP_4, pady=SP_2)

        tk.Label(hw_box, text="OS:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="w", pady=SP_2, padx=(SP_6, SP_0))
        self.lbl_hw_os = tk.Label(hw_box, text=self.hardware_info["os_info"][:18], font=FONT_MICRO, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_hw_os.grid(row=0, column=3, sticky="w", padx=SP_4, pady=SP_2)

        # Row 1: MAC & IP + Deteksi Ulang Button
        tk.Label(hw_box, text="MAC:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.lbl_hw_mac = tk.Label(hw_box, text=self.hardware_info["mac_address"], font=(FONT_MONO_NAME, 8, "bold"), fg=COLOR_GREEN, bg=BG_INPUT_MUTED)
        self.lbl_hw_mac.grid(row=1, column=1, sticky="w", padx=SP_4, pady=SP_2)

        tk.Label(hw_box, text="IP:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=1, column=2, sticky="w", pady=SP_2, padx=(SP_6, SP_0))
        self.lbl_hw_ip = tk.Label(hw_box, text=self.hardware_info["ip_address"], font=(FONT_MONO_NAME, 8), fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED)
        self.lbl_hw_ip.grid(row=1, column=3, sticky="w", padx=SP_4, pady=SP_2)

        btn_redetect = create_btn_outline(
            hw_box, text="Deteksi Ulang", size="sm", command=self._redetect_hardware
        )
        btn_redetect.grid(row=0, column=4, rowspan=2, sticky="e", padx=(SP_8, SP_2))

        # 2. Form Input Station Config (Card Container with Fluid Grid)
        form_box = tk.LabelFrame(
            left_inner, text="Konfigurasi Identitas Station POS",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_6
        )
        form_box.pack(fill="both", expand=True)
        form_box.columnconfigure(0, weight=0, minsize=145)
        form_box.columnconfigure(1, weight=1)

        # Row 0: Station ID / Code
        tk.Label(form_box, text="Kode / Station ID:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.ent_code = tk.Entry(form_box, font=FONT_EMPHASIS, bg=BG_INPUT_FIELD, fg=COLOR_BLUE, relief="solid", bd=1)
        self.ent_code.grid(row=0, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)

        # Row 1: Nama Station
        tk.Label(form_box, text="Nama Station POS:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.ent_name = tk.Entry(form_box, font=FONT_BODY, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_name.grid(row=1, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)

        # Row 2: Cabang Toko Assignment
        tk.Label(form_box, text="Cabang / Toko:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
        self.cb_store = ttk.Combobox(form_box, state="readonly", font=FONT_CAPTION)
        self.cb_store.grid(row=2, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)

        # Row 3: Tipe Station
        tk.Label(form_box, text="Tipe Station POS:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=3, column=0, sticky="w", pady=SP_2)
        self.cb_type = ttk.Combobox(
            form_box, state="readonly", font=FONT_CAPTION,
            values=[
                "KASIR_STANDALONE",
                "KASIR_CLIENT_LAN",
                "SUPERVISOR_STATION",
                "BACKOFFICE_ADMIN"
            ]
        )
        self.cb_type.grid(row=3, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.cb_type.current(0)

        # Row 4: Default Printer Thermal (AUTO-DETECTED DROPDOWN)
        tk.Label(form_box, text="Default Printer (Auto):", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=4, column=0, sticky="w", pady=SP_2)
        self.cb_printer = ttk.Combobox(form_box, font=FONT_CAPTION, values=self.hardware_info["printers"])
        self.cb_printer.grid(row=4, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        if self.hardware_info["default_printer"]:
            self.cb_printer.set(self.hardware_info["default_printer"])

        scanner_vals = self.hardware_info.get("scanner_ports") or ["USB HID (Keyboard Wedge - Plug & Play Automatis)"]
        self.cb_scanner = ttk.Combobox(form_box, font=FONT_CAPTION, values=scanner_vals)
        self.cb_scanner.grid(row=5, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        if scanner_vals:
            self.cb_scanner.current(0)

        # Row 6: Status Station
        tk.Label(form_box, text="Status Station:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=6, column=0, sticky="w", pady=SP_2)
        self.cb_status = ttk.Combobox(
            form_box, state="readonly", font=FONT_CAPTION,
            values=["Aktif (Terdaftar)", "Nonaktif (Perbaikan / Cadangan)"]
        )
        self.cb_status.grid(row=6, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.cb_status.current(0)

        # Row 7: Catatan Hardware
        tk.Label(form_box, text="Catatan Hardware:", font=FONT_LABEL, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD).grid(row=7, column=0, sticky="w", pady=SP_2)
        self.ent_notes = tk.Entry(form_box, font=FONT_CAPTION, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_notes.grid(row=7, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)

        # Checkbox Apply Local
        self.var_apply_local = tk.BooleanVar(value=True)
        chk_app = tk.Checkbutton(
            form_box, text="Gunakan sebagai identitas aktif Station di komputer ini",
            variable=self.var_apply_local, font=(FONT_NAME, 8, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        chk_app.grid(row=8, column=0, columnspan=2, sticky="w", pady=(SP_4, SP_0))

        # --- RIGHT PANEL: TERMINALS LIST TABLE ---
        right_panel = tk.Frame(body, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        right_panel.pack(side="right", fill="both", expand=True, padx=(SP_6, SP_0))

        # Top Bar Table
        tb_top = tk.Frame(right_panel, bg=BG_SURFACE_CARD)
        tb_top.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(
            tb_top, text="Daftar Station POS",
            font=FONT_LABEL, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        # Cleanly formatted action buttons on right side
        btn_box_top = tk.Frame(tb_top, bg=BG_SURFACE_CARD)
        btn_box_top.pack(side="right")

        btn_new_st = create_btn_add(
            btn_box_top, text="Tambah", size="sm", command=self._reset_to_new_station
        )
        btn_new_st.pack(side="left", padx=(SP_0, SP_6))

        btn_del_st = create_btn_delete(
            btn_box_top, text="Hapus", size="sm", command=self._do_delete_station
        )
        btn_del_st.pack(side="left")

        # Pagination Control (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(right_panel, self._render_terminals_table, page_size=25, bg=BG_SURFACE_CARD)
        self.paginator.pack(fill="x", side="bottom", pady=(SP_6, SP_0))

        # Treeview Table with Expanded Column Widths & Dual Scrollbars
        cols = ("no", "code", "name", "store", "type", "printer", "status")
        
        tree_container = tk.Frame(right_panel, bg=BG_SURFACE_CARD)
        tree_container.pack(side="top", fill="both", expand=True)

        self.tree = ttk.Treeview(tree_container, columns=cols, show="headings", height=12)

        self.tree.heading("no", text="No")
        self.tree.heading("code", text="Kode")
        self.tree.heading("name", text="Nama Station")
        self.tree.heading("store", text="Cabang")
        self.tree.heading("type", text="Tipe")
        self.tree.heading("printer", text="Printer")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=30, minwidth=25, anchor="center")
        self.tree.column("code", width=65, minwidth=55, anchor="center")
        self.tree.column("name", width=110, minwidth=85, anchor="w")
        self.tree.column("store", width=85, minwidth=70, anchor="w")
        self.tree.column("type", width=95, minwidth=80, anchor="w")
        self.tree.column("printer", width=95, minwidth=80, anchor="w")
        self.tree.column("status", width=65, minwidth=55, anchor="center")

        tree_scroll_y = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        tree_scroll_x = ttk.Scrollbar(tree_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        tree_scroll_y.pack(side="right", fill="y")
        tree_scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        # Scroll mouse di panel kiri (canvas) — pola sama dengan dialog scrollable lain
        def _on_left_wheel(e):
            try:
                if e.delta:
                    self.canvas_left.yview_scroll(int(-1 * (e.delta / 120)), "units")
                else:
                    self.canvas_left.yview_scroll(-1 if e.num == 4 else 1, "units")
            except Exception:
                pass

        def _bind_wheel_recursive(w):
            w.bind("<Enter>", lambda e: self.canvas_left.bind_all("<MouseWheel>", _on_left_wheel))
            w.bind("<Leave>", lambda e: self.canvas_left.unbind_all("<MouseWheel>"))
            for c in w.winfo_children():
                _bind_wheel_recursive(c)

        _bind_wheel_recursive(left_inner)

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

            # 🛡️ Hardware Fingerprint Matching: Cocokkan identitas fisik PC (MAC & Hostname)
            cur_mac = (self.hardware_info.get("mac_address") or "").strip().upper()
            cur_host = (self.hardware_info.get("hostname") or "").strip().upper()
            local_station_id = client_config.get("station_id") or client_config.get("register_no")

            matched = None
            # 1. Prioritas Utama: Hardware MAC Address fisik PC
            if cur_mac and cur_mac != "00:00:00:00:00:00":
                matched = next((t for t in self.terminals_list if (t.get("mac_address") or "").strip().upper() == cur_mac), None)

            # 2. Prioritas Kedua: Hostname PC jika terdaftar unik
            if not matched and cur_host:
                matched = next((t for t in self.terminals_list if (t.get("hostname") or "").strip().upper() == cur_host), None)

            # 3. Prioritas Ketiga: Kode station dari config.json lokal,
            # DENGAN SYARAT station tersebut belum terdaftar atas MAC address PC lain!
            if not matched and local_station_id:
                cand = next((t for t in self.terminals_list if t.get("code") == local_station_id), None)
                if cand:
                    cand_mac = (cand.get("mac_address") or "").strip().upper()
                    # Hanya klaim jika candidate belum punya MAC atau MAC-nya cocok dengan PC ini
                    if not cand_mac or cand_mac == "00:00:00:00:00:00" or cand_mac == cur_mac:
                        matched = cand

            if matched:
                self._fill_form(matched)
                # Sinkronkan identitas ke client_config lokal jika ada perbedaan
                if client_config.get("station_id") != matched.get("code"):
                    client_config["station_id"] = matched.get("code")
                    client_config["register_no"] = matched.get("code")
                    client_config["station_name"] = matched.get("name")
                    save_client_config(client_config)
            else:
                # Perangkat keras baru / belum terdaftar di database server.
                # JANGAN PERNAH menimpa station milik PC lain (terminals_list[0])!
                self._reset_to_new_station()

        def _on_err(err):
            print(f"[StationConfigDialog Error]: {err}")

        run_in_background(_fetch, on_done=_on_done, on_error=_on_err, root=self)

    def _render_terminals_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_items, start_idx = self.paginator.get_slice(self.terminals_list)
        cur_mac = (self.hardware_info.get("mac_address") or "").strip().upper()

        for idx, t in enumerate(page_items):
            is_this_pc = bool(cur_mac and cur_mac != "00:00:00:00:00:00" and (t.get("mac_address") or "").strip().upper() == cur_mac)
            status_txt = "Aktif" if t.get("is_active", True) else "Nonaktif"
            if is_this_pc:
                status_txt = f"★ {status_txt} (PC Ini)"
            self.tree.insert("", "end", iid=str(t["id"]), values=(
                start_idx + idx + 1,
                t["code"],
                t["name"],
                t.get("store_name", "-"),
                t.get("type", "KASIR_STANDALONE"),
                t.get("printer_name", "-") or "-",
                status_txt
            ), tags=(get_zebra_tag(idx),))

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
        # Hitung nomor sequence berikutnya dari daftar terminal yang sudah ada
        existing_nums = []
        for t in self.terminals_list:
            c = t.get("code", "")
            if c.startswith("POS-"):
                try:
                    existing_nums.append(int(c.replace("POS-", "")))
                except ValueError:
                    pass
        next_num = max(existing_nums, default=len(self.terminals_list)) + 1
        new_code = f"POS-{next_num:02d}"
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, new_code)

        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, f"Kasir Station {next_num}")

        if self.stores_list:
            self.cb_store.current(0)
        self.cb_type.current(0)

        # Use auto-detected printer & scanner
        if self.hardware_info["default_printer"]:
            self.cb_printer.set(self.hardware_info["default_printer"])
        else:
            self.cb_printer.set("POS-58 USB Thermal Printer")

        if self.cb_scanner["values"]:
            self.cb_scanner.current(0)
        if self.cb_status["values"]:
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
        if getattr(self, "_is_saving", False):
            return

        code = self.ent_code.get().strip().upper()
        name = self.ent_name.get().strip()

        if not code or not name:
            messagebox.showwarning("Peringatan", "Kode Station dan Nama Station POS wajib diisi!", parent=self)
            return

        if not self.stores_list:
            messagebox.showerror("Error", "Belum ada Cabang Toko terdaftar di database!", parent=self)
            return

        # 🛡️ Temuan 4: Hilangkan fallback diam-diam ke cabang 0 / default
        sel_store_idx = self.cb_store.current()
        if sel_store_idx < 0 or sel_store_idx >= len(self.stores_list):
            messagebox.showwarning("Peringatan", "Silakan pilih Cabang Toko yang valid dari daftar!", parent=self)
            return
        store_id = self.stores_list[sel_store_idx]["id"]
        store_name = self.stores_list[sel_store_idx]["name"]

        # 🛡️ Temuan 3: Peringatan perubahan kode stasiun
        if self.selected_terminal and code != self.selected_terminal.get("code"):
            if not messagebox.askyesno(
                "Konfirmasi Perubahan Kode",
                f"Perhatian: Anda sedang mengubah Kode Station dari '{self.selected_terminal.get('code')}' menjadi '{code}'.\n\n"
                "Pastikan tidak ada sesi kasir yang sedang aktif terbuka pada station ini.\n\n"
                "Lanjutkan simpan perubahan?",
                parent=self
            ):
                return

        type_raw = self.cb_type.get().split()[0]
        printer = self.cb_printer.get().strip()
        scanner = self.cb_scanner.get().strip()
        is_active = "Aktif" in self.cb_status.get()
        notes = self.ent_notes.get().strip()

        # 🛡️ Temuan 1: Jika mengedit terminal yang sudah ada dan bukan apply local ke PC ini,
        # pertahankan identitas hardware asli terminal tersebut agar tidak tertimpa identitas PC ini
        if self.selected_terminal and not self.var_apply_local.get():
            hw_hostname = self.selected_terminal.get("hostname") or self.hardware_info["hostname"]
            hw_mac = self.selected_terminal.get("mac_address") or self.hardware_info["mac_address"]
            hw_ip = self.selected_terminal.get("ip_address") or self.hardware_info["ip_address"]
            hw_os = self.selected_terminal.get("os_info") or self.hardware_info["os_info"]
        else:
            hw_hostname = self.hardware_info["hostname"]
            hw_mac = self.hardware_info["mac_address"]
            hw_ip = self.hardware_info["ip_address"]
            hw_os = self.hardware_info["os_info"]

        payload = {
            "code": code,
            "name": name,
            "store_id": store_id,
            "type": type_raw,
            "hostname": hw_hostname,
            "mac_address": hw_mac,
            "ip_address": hw_ip,
            "os_info": hw_os,
            "printer_name": printer,
            "scanner_port": scanner,
            "is_active": is_active,
            "notes": notes
        }

        self._is_saving = True
        if hasattr(self, "btn_save"):
            self.btn_save.configure(state="disabled")

        def _reset_saving():
            self._is_saving = False
            if hasattr(self, "btn_save") and self.winfo_exists():
                try:
                    self.btn_save.configure(state="normal")
                except Exception:
                    pass

        def _task():
            try:
                if self.selected_terminal:
                    return api_client.update_terminal(self.selected_terminal["id"], payload)
                else:
                    return api_client.create_terminal(payload)
            finally:
                self._is_saving = False

        def _on_done(saved_res):
            _reset_saving()
            if not self.winfo_exists(): return

            # 🛡️ Temuan 5: Jika opsi apply local aktif, simpan dan periksa status
            if self.var_apply_local.get():
                client_config["station_id"] = code
                client_config["register_no"] = code
                client_config["station_name"] = name
                client_config["store_id"] = store_id
                client_config["store_name"] = store_name
                client_config["printer_name"] = printer
                client_config["scanner_port"] = scanner
                if not save_client_config(client_config):
                    messagebox.showerror(
                        "Gagal Simpan Lokal",
                        "Pengaturan berhasil disimpan di server, tetapi gagal ditulis ke file station_config.json lokal!\n\n"
                        "Periksa izin penulisan disk.",
                        parent=self
                    )

            messagebox.showinfo(
                "Sukses",
                f"Konfigurasi Station POS '{name}' ({code}) berhasil disimpan ke database!\n\n"
                f"• Hardware ID    : {hw_mac}\n"
                f"• Host PC        : {hw_hostname}\n"
                f"• Default Printer: {printer}\n"
                f"• Port Scanner   : {scanner}\n"
                f"• Cabang Toko    : {store_name}",
                parent=self
            )

            if self.on_saved:
                self.on_saved(saved_res)

            self._load_initial_data()

        def _on_err(e):
            _reset_saving()
            messagebox.showerror("Error Simpan", f"Gagal menyimpan konfigurasi station: {e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err, root=self)


    def _apply_local_station(self):
        code = self.ent_code.get().strip().upper()
        name = self.ent_name.get().strip()
        printer = self.cb_printer.get().strip()
        scanner = self.cb_scanner.get().strip()

        if not code or not name:
            messagebox.showwarning("Peringatan", "Kode dan Nama Station tidak boleh kosong!", parent=self)
            return

        # 🛡️ Temuan 4: Tolak jika cabang tidak dipilih
        sel_store_idx = self.cb_store.current()
        if sel_store_idx < 0 or sel_store_idx >= len(self.stores_list):
            messagebox.showwarning("Peringatan", "Silakan pilih Cabang Toko yang valid terlebih dahulu!", parent=self)
            return

        store_id = self.stores_list[sel_store_idx]["id"]
        store_name = self.stores_list[sel_store_idx]["name"]

        client_config["station_id"] = code
        client_config["register_no"] = code
        client_config["station_name"] = name
        client_config["store_id"] = store_id
        client_config["store_name"] = store_name
        client_config["printer_name"] = printer
        client_config["scanner_port"] = scanner

        # 🛡️ Temuan 5: Cek hasil penulisan file konfigurasi
        if not save_client_config(client_config):
            messagebox.showerror(
                "Gagal Simpan Lokal",
                "Gagal menyimpan konfigurasi ke file lokal station_config.json!\n\n"
                "Periksa hak akses tulis pada folder aplikasi.",
                parent=self
            )
            return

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

        # 🛡️ Temuan 2: Tolak penghapusan jika terminal adalah station aktif di komputer ini
        local_station = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        if st_code == local_station:
            messagebox.showerror(
                "Dilarang Menghapus",
                f"Station POS '{st_code}' tidak dapat dihapus karena sedang aktif digunakan sebagai identitas komputer ini (station_config.json)!\n\n"
                "Ubah station aktif komputer ini terlebih dahulu sebelum menghapus.",
                parent=self
            )
            return

        if not messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Apakah Anda yakin ingin menghapus Station POS '{st_name}' ({st_code}) dari database?\n\n"
            "Catatan: Hanya station tanpa riwayat shift kasir yang dapat dihapus.",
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

