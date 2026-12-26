import logging
import os
import platform
import socket
import tkinter as tk
import uuid
from tkinter import messagebox, ttk

import desktop.styles as _styles
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config, save_client_config
from desktop.design_system import (
    auto_wrap_label,
    bind_readonly_combobox,
    clear_combobox_selection,
    create_text_input,
)
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _get_monitor_for_window,
    center_window,
    font_px,
    get_zebra_tag,
    scale_dpi,
    setup_treeview_zebra_striping,
)
from desktop.views.button_helper import (
    create_bordered_button,
    create_btn_danger,
    create_btn_primary,
)
from desktop.views.modal_helper import ScrollableCardFrame, StandardModal

logger = logging.getLogger(__name__)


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
        "Generic / Text Only",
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
        mac_address = ":".join(mac_hex[i:i + 2] for i in range(0, 12, 2))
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
        "scanner_ports": scanner_ports,
    }


class StationConfigDialog(StandardModal):
    """
    StandardModal: Dialog CRUD Konfigurasi Station POS & Identifikasi Perangkat Keras.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu tombol primary.
    """

    def __init__(self, parent, on_saved=None):
        eff_sw, eff_sh = self._resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        dlg_w = min(1160, max(980, int((eff_sw - scale_dpi(40)) / dpi)))
        dlg_h = min(820, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi))

        super().__init__(
            parent,
            title="Konfigurasi Station POS & Hardware",
            width=dlg_w,
            height=dlg_h,
            resizable=True,
            scrollable=False,
        )
        self.on_saved = on_saved

        self.terminals_list = []
        self.stores_list = []
        self.selected_terminal = None
        self.hardware_info = get_hardware_info()

        self._build_ui()
        self._load_initial_data()
        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    @staticmethod
    def _resolve_screen_bounds(widget):
        try:
            _mx, _my, sw, sh = _get_monitor_for_window(widget)
        except Exception:
            sw, sh = 1366, 768
        try:
            tk_sw = int(widget.winfo_screenwidth())
            tk_sh = int(widget.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
        except Exception:
            pass
        return sw, sh

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = self._resolve_screen_bounds(self)
            max_w = max(scale_dpi(640), eff_sw - scale_dpi(40))
            max_h = max(scale_dpi(420), int(eff_sh * MODAL_MAX_HEIGHT_RATIO))
            target_w = min(self.modal_width, max_w)
            ideal_h = self.modal_height
            if hasattr(self, "_left_scroll"):
                req_h = self._left_scroll.winfo_reqheight() + self.bottom_bar.winfo_reqheight() + scale_dpi(SP_16 * 2)
                ideal_h = max(scale_dpi(540), req_h)
            target_h = min(ideal_h, max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
            if hasattr(self, "_left_scroll"):
                self._left_scroll._sync_scroll()
        except Exception:
            pass

    def _field_label(self, parent, text):
        tk.Label(
            parent,
            text=text,
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        mono_font = font_px(FONT_SIZE_CAPTION, family=FONT_MONO_NAME)
        self.option_add("*TCombobox*Listbox.font", body_font)

        st = ttk.Style(self)
        st.configure(
            "StationConfig.TCombobox",
            padding=[scale_dpi(SP_12), scale_dpi(SP_4)],
            font=body_font,
            fieldbackground=BG_INPUT_FIELD,
            background=BG_INPUT_FIELD,
            foreground=TEXT_PRIMARY,
            bordercolor=BORDER_CONTROL,
            lightcolor=BORDER_CONTROL,
            darkcolor=BORDER_CONTROL,
            arrowcolor=TEXT_PRIMARY,
            relief="flat",
            borderwidth=1,
        )
        st.map(
            "StationConfig.TCombobox",
            bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            lightcolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            fieldbackground=[("readonly", BG_INPUT_FIELD)],
            selectbackground=[("readonly", BG_INPUT_FIELD)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
            borderwidth=[("focus", 2), ("!focus", 1)],
        )
        st.configure(
            "StationConfig.TCheckbutton",
            background=BG_MODAL_CANVAS,
            foreground=TEXT_PRIMARY,
            font=body_font,
        )
        st.map(
            "StationConfig.TCheckbutton",
            background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
            foreground=[("disabled", TEXT_MUTED)],
        )

        # 1. FOOTER: Set Station (secondary kiri), Batal -> Simpan (satu primary tunggal di kanan)
        self.btn_cancel.destroy()
        self._set_active_wrap, self.btn_set_active = create_bordered_button(
            self.bottom_bar,
            text="Set Station Ini Sebagai Terminal Lokal",
            variant="secondary",
            size="md",
            command=self._apply_local_station,
        )
        self._set_active_wrap.pack(side="left")

        self.btn_save = create_btn_primary(
            self.bottom_bar,
            text="Simpan Konfigurasi Station",
            size="md",
            command=self._do_save_station,
        )
        self._cancel_wrap, self.btn_cancel = create_bordered_button(
            self.bottom_bar,
            text="Batal [Esc]",
            variant="secondary",
            size="md",
            command=self.close_modal,
        )
        self.btn_save.pack(side="right", padx=(SP_8, SP_0))
        self._cancel_wrap.pack(side="right", padx=(SP_0, SP_0))
        self._sync_footer_order()

        # 2. MAIN SPLIT BODY (grid penuh sticky="nsew", weight=1)
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=5, uniform="split")
        body.columnconfigure(1, weight=6, uniform="split")
        self._body = body

        # --- PANEL KIRI: IDENTIFIKASI HARDWARE & FORM (1 scroll auto-hide) ---
        self._left_scroll = ScrollableCardFrame(body, bg=BG_MODAL_CANVAS, border_width=0)
        self._left_scroll.outer_frame.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))
        form = tk.Frame(self._left_scroll, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_0)
        form.pack(fill="both", expand=True)
        self.after_idle(lambda: self._left_scroll.canvas.yview_moveto(0.0) if self.winfo_exists() else None)

        # Seksi 1: Identifikasi Perangkat Ini
        hw_head = tk.Frame(form, bg=BG_MODAL_CANVAS)
        hw_head.pack(fill="x", pady=(SP_0, SP_8))
        tk.Label(
            hw_head,
            text="Identifikasi Perangkat Ini",
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        redetect_wrap, self.btn_redetect = create_bordered_button(
            hw_head,
            text="Deteksi Ulang",
            variant="secondary",
            size="sm",
            command=self._redetect_hardware,
        )
        redetect_wrap.pack(side="right")

        hw_strip = tk.Frame(
            form,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        hw_strip.pack(fill="x", pady=(SP_0, SP_12))
        hw_strip.columnconfigure(1, weight=1)
        hw_strip.columnconfigure(3, weight=1)

        tk.Label(hw_strip, text="Host", font=caption_font, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=(SP_0, SP_4))
        self.lbl_hw_hostname = tk.Label(hw_strip, text=self.hardware_info["hostname"], font=bold_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_hw_hostname.grid(row=0, column=1, sticky="ew", padx=(SP_8, SP_12), pady=(SP_0, SP_4))

        tk.Label(hw_strip, text="OS", font=caption_font, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=2, sticky="nw", pady=(SP_0, SP_4))
        self.lbl_hw_os = tk.Label(hw_strip, text=self.hardware_info["os_info"], font=caption_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w", justify="left")
        self.lbl_hw_os.grid(row=0, column=3, sticky="ew", padx=(SP_8, SP_0), pady=(SP_0, SP_4))
        auto_wrap_label(self.lbl_hw_os, margin=SP_8, min_width=100)

        tk.Label(hw_strip, text="MAC", font=caption_font, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=1, column=0, sticky="w")
        self.lbl_hw_mac = tk.Label(hw_strip, text=self.hardware_info["mac_address"], font=mono_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_hw_mac.grid(row=1, column=1, sticky="ew", padx=(SP_8, SP_12))

        tk.Label(hw_strip, text="IP", font=caption_font, fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=1, column=2, sticky="w")
        self.lbl_hw_ip = tk.Label(hw_strip, text=self.hardware_info["ip_address"], font=mono_font, fg=TEXT_PRIMARY, bg=BG_INPUT_MUTED, anchor="w")
        self.lbl_hw_ip.grid(row=1, column=3, sticky="ew", padx=(SP_8, SP_0))

        # Pemisah tipis
        tk.Frame(form, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # Seksi 2: Identitas Station POS (2 kolom, label di atas input)
        tk.Label(
            form,
            text="Identitas Station POS",
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        g_form = tk.Frame(form, bg=BG_MODAL_CANVAS)
        g_form.pack(fill="x")
        g_form.columnconfigure(0, weight=1, uniform="col2")
        g_form.columnconfigure(1, weight=1, uniform="col2")

        def _cell(row, col, label_text, *, columnspan=1, pady=(SP_0, SP_8)):
            px = (SP_0, SP_0) if columnspan == 2 else ((SP_0, SP_8) if col == 0 else (SP_8, SP_0))
            c = tk.Frame(g_form, bg=BG_MODAL_CANVAS)
            c.grid(row=row, column=col, columnspan=columnspan, sticky="ew", padx=px, pady=pady)
            self._field_label(c, label_text)
            return c

        w_code, self.ent_code = create_text_input(_cell(0, 0, "Kode / Station ID"), font=bold_font)
        w_code.pack(fill="x")

        w_name, self.ent_name = create_text_input(_cell(0, 1, "Nama Station POS"), font=body_font)
        w_name.pack(fill="x")

        c_store = _cell(1, 0, "Cabang / Toko")
        self.cb_store = ttk.Combobox(c_store, state="readonly", font=body_font, style="StationConfig.TCombobox")
        self.cb_store.pack(fill="x")
        bind_readonly_combobox(self.cb_store)

        c_type = _cell(1, 1, "Tipe Station POS")
        self.cb_type = ttk.Combobox(
            c_type,
            state="readonly",
            font=body_font,
            style="StationConfig.TCombobox",
            values=[
                "KASIR_STANDALONE",
                "KASIR_CLIENT_LAN",
                "SUPERVISOR_STATION",
                "BACKOFFICE_ADMIN",
            ],
        )
        self.cb_type.pack(fill="x")
        self.cb_type.current(0)
        bind_readonly_combobox(self.cb_type)

        c_printer = _cell(2, 0, "Default Printer")
        self.cb_printer = ttk.Combobox(
            c_printer,
            font=body_font,
            style="StationConfig.TCombobox",
            values=self.hardware_info["printers"],
        )
        self.cb_printer.pack(fill="x")
        if self.hardware_info["default_printer"]:
            self.cb_printer.set(self.hardware_info["default_printer"])

        c_scanner = _cell(2, 1, "Port Scanner")
        scanner_vals = self.hardware_info.get("scanner_ports") or ["USB HID (Keyboard Wedge - Plug & Play Automatis)"]
        self.cb_scanner = ttk.Combobox(
            c_scanner,
            font=body_font,
            style="StationConfig.TCombobox",
            values=scanner_vals,
        )
        self.cb_scanner.pack(fill="x")
        if scanner_vals:
            self.cb_scanner.current(0)

        c_status = _cell(3, 0, "Status Station")
        self.cb_status = ttk.Combobox(
            c_status,
            state="readonly",
            font=body_font,
            style="StationConfig.TCombobox",
            values=["Aktif (Terdaftar)", "Nonaktif (Perbaikan / Cadangan)"],
        )
        self.cb_status.pack(fill="x")
        self.cb_status.current(0)
        bind_readonly_combobox(self.cb_status)

        w_notes, self.ent_notes = create_text_input(_cell(3, 1, "Catatan Hardware"), font=body_font)
        w_notes.pack(fill="x")

        self.var_apply_local = tk.BooleanVar(value=True)
        self.chk_apply_local = ttk.Checkbutton(
            form,
            text="Gunakan sebagai identitas aktif Station di komputer ini",
            variable=self.var_apply_local,
            style="StationConfig.TCheckbutton",
        )
        self.chk_apply_local.pack(anchor="w", pady=(SP_4, SP_0))

        # --- PANEL KANAN: DAFTAR STATION POS ---
        self._right_panel = tk.Frame(body, bg=BG_MODAL_CANVAS)
        self._right_panel.grid(row=0, column=1, sticky="nsew")

        tb_top = tk.Frame(self._right_panel, bg=BG_MODAL_CANVAS)
        tb_top.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            tb_top,
            text="Daftar Station POS",
            font=font_px(FONT_SIZE_H3, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        btn_box_top = tk.Frame(tb_top, bg=BG_MODAL_CANVAS)
        btn_box_top.pack(side="right")

        self._new_st_wrap, self.btn_new_st = create_bordered_button(
            btn_box_top,
            text="Tambah",
            variant="secondary",
            size="sm",
            command=self._reset_to_new_station,
        )
        self._new_st_wrap.pack(side="left", padx=(SP_0, SP_8))

        self.btn_del_st = create_btn_danger(
            btn_box_top,
            text="Hapus",
            size="sm",
            command=self._do_delete_station,
        )
        self.btn_del_st.pack(side="left")

        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(
            self._right_panel,
            self._render_terminals_table,
            page_size=25,
            bg=BG_MODAL_CANVAS,
            compact=True,
        )
        self.paginator.pack(fill="x", side="bottom", pady=(SP_8, SP_0))

        cols = ("no", "code", "name", "store", "type", "printer", "status")
        tree_container = tk.Frame(
            self._right_panel,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        tree_container.pack(side="top", fill="both", expand=True)

        self.tree = ttk.Treeview(tree_container, columns=cols, show="headings", height=12)

        self.tree.heading("no", text="No")
        self.tree.heading("code", text="Kode")
        self.tree.heading("name", text="Nama Station")
        self.tree.heading("store", text="Cabang")
        self.tree.heading("type", text="Tipe")
        self.tree.heading("printer", text="Printer")
        self.tree.heading("status", text="Status")

        self.tree.column("no", width=36, minwidth=28, anchor="center")
        self.tree.column("code", width=70, minwidth=55, anchor="center")
        self.tree.column("name", width=115, minwidth=85, anchor="w")
        self.tree.column("store", width=90, minwidth=70, anchor="w")
        self.tree.column("type", width=105, minwidth=80, anchor="w")
        self.tree.column("printer", width=105, minwidth=80, anchor="w")
        self.tree.column("status", width=80, minwidth=60, anchor="center")

        tree_scroll_y = ttk.Scrollbar(tree_container, orient="vertical", command=self.tree.yview)
        tree_scroll_x = ttk.Scrollbar(tree_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)
        setup_treeview_zebra_striping(self.tree)

        tree_scroll_y.pack(side="right", fill="y")
        tree_scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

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
            parent=self,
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
                clear_combobox_selection(self.cb_store)

        def _fetch():
            stores = api_client.get_stores() or []
            terminals = api_client.get_terminals() or []
            return stores, terminals

        def _on_done(result):
            if not self.winfo_exists():
                return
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
                        clear_combobox_selection(self.cb_store)

            self.terminals_list = terminals or []

            # Render Terminals table
            self._render_terminals_table()

            # Hardware Fingerprint Matching: Cocokkan identitas fisik PC (MAC & Hostname)
            cur_mac = (self.hardware_info.get("mac_address") or "").strip().upper()
            cur_host = (self.hardware_info.get("hostname") or "").strip().upper()
            local_station_id = client_config.get("station_id") or client_config.get("register_no")

            matched = None
            if cur_mac and cur_mac != "00:00:00:00:00:00":
                matched = next((t for t in self.terminals_list if (t.get("mac_address") or "").strip().upper() == cur_mac), None)

            if not matched and cur_host:
                matched = next((t for t in self.terminals_list if (t.get("hostname") or "").strip().upper() == cur_host), None)

            if not matched and local_station_id:
                cand = next((t for t in self.terminals_list if t.get("code") == local_station_id), None)
                if cand:
                    cand_mac = (cand.get("mac_address") or "").strip().upper()
                    if not cand_mac or cand_mac == "00:00:00:00:00:00" or cand_mac == cur_mac:
                        matched = cand

            if matched:
                self._fill_form(matched)
                if client_config.get("station_id") != matched.get("code"):
                    client_config["station_id"] = matched.get("code")
                    client_config["register_no"] = matched.get("code")
                    client_config["station_name"] = matched.get("name")
                    save_client_config(client_config)
            else:
                self._reset_to_new_station()

        def _on_err(err):
            logger.warning(f"[StationConfigDialog Error]: {err}")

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
                status_txt,
            ), tags=(get_zebra_tag(idx),))

    def _fill_form(self, t):
        self.selected_terminal = t
        self.ent_code.delete(0, "end")
        self.ent_code.insert(0, t.get("code", ""))

        self.ent_name.delete(0, "end")
        self.ent_name.insert(0, t.get("name", ""))

        st_id = t.get("store_id")
        for idx, s in enumerate(self.stores_list):
            if s["id"] == st_id:
                self.cb_store.current(idx)
                break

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

        for cb in (self.cb_store, self.cb_type, self.cb_status):
            clear_combobox_selection(cb)

    def _reset_to_new_station(self):
        self.selected_terminal = None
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

        for cb in (self.cb_store, self.cb_type, self.cb_status):
            clear_combobox_selection(cb)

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

        sel_store_idx = self.cb_store.current()
        if sel_store_idx < 0 or sel_store_idx >= len(self.stores_list):
            messagebox.showwarning("Peringatan", "Silakan pilih Cabang Toko yang valid dari daftar!", parent=self)
            return
        store_id = self.stores_list[sel_store_idx]["id"]
        store_name = self.stores_list[sel_store_idx]["name"]

        if self.selected_terminal and code != self.selected_terminal.get("code"):
            if not messagebox.askyesno(
                "Konfirmasi Perubahan Kode",
                f"Perhatian: Anda sedang mengubah Kode Station dari '{self.selected_terminal.get('code')}' menjadi '{code}'.\n\n"
                "Pastikan tidak ada sesi kasir yang sedang aktif terbuka pada station ini.\n\n"
                "Lanjutkan simpan perubahan?",
                parent=self,
            ):
                return

        type_raw = self.cb_type.get().split()[0]
        printer = self.cb_printer.get().strip()
        scanner = self.cb_scanner.get().strip()
        is_active = "Aktif" in self.cb_status.get()
        notes = self.ent_notes.get().strip()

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
            "notes": notes,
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
            if not self.winfo_exists():
                return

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
                        parent=self,
                    )

            messagebox.showinfo(
                "Sukses",
                f"Konfigurasi Station POS '{name}' ({code}) berhasil disimpan ke database!\n\n"
                f"• Hardware ID    : {hw_mac}\n"
                f"• Host PC        : {hw_hostname}\n"
                f"• Default Printer: {printer}\n"
                f"• Port Scanner   : {scanner}\n"
                f"• Cabang Toko    : {store_name}",
                parent=self,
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

        if not save_client_config(client_config):
            messagebox.showerror(
                "Gagal Simpan Lokal",
                "Gagal menyimpan konfigurasi ke file lokal station_config.json!\n\n"
                "Periksa hak akses tulis pada folder aplikasi.",
                parent=self,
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
            parent=self,
        )

    def _do_delete_station(self):
        if not self.selected_terminal:
            messagebox.showwarning("Pilih Station", "Pilih data station POS yang ingin dihapus dari tabel!", parent=self)
            return

        st_id = self.selected_terminal["id"]
        st_code = self.selected_terminal["code"]
        st_name = self.selected_terminal["name"]

        local_station = client_config.get("station_id") or client_config.get("register_no") or "POS-01"
        if st_code == local_station:
            messagebox.showerror(
                "Dilarang Menghapus",
                f"Station POS '{st_code}' tidak dapat dihapus karena sedang aktif digunakan sebagai identitas komputer ini (station_config.json)!\n\n"
                "Ubah station aktif komputer ini terlebih dahulu sebelum menghapus.",
                parent=self,
            )
            return

        if not messagebox.askyesno(
            "Konfirmasi Hapus",
            f"Apakah Anda yakin ingin menghapus Station POS '{st_name}' ({st_code}) dari database?\n\n"
            "Catatan: Hanya station tanpa riwayat shift kasir yang dapat dihapus.",
            parent=self,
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
