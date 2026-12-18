import json
import os
import tkinter as tk
from tkinter import messagebox
import platform
import re
from datetime import datetime

from desktop.styles import (
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_TEAL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_MONO_NAME,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    BG_INFO_CONTAINER,
    BG_SUCCESS,
    BG_ERROR,
    BG_WARNING_LIGHT,
    attach_focus_lifecycle,
)
from desktop.design_system import FONT_CAPTION, FONT_LABEL, FONT_MICRO
from desktop.spacing import (
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import create_btn_primary, create_btn_success, create_btn_outline

# Re-export all license core constants and functions from single source of truth
from desktop.license_core import (
    REG_PATH,
    DEVELOPER_PHONE,
    DEVELOPER_EMAIL,
    get_all_machine_hardware_ids,
    is_hardware_id_matched,
    get_machine_hardware_id,
    calculate_activation_blocks,
    verify_asymmetric_license,
    get_license_backup_paths,
    read_license_backup,
    check_license_status,
    save_registry_activation,
)
import logging
logger = logging.getLogger(__name__)


class ActivationDialog(StandardModal):
    """
    StandardModal: Dialog Aktivasi Lisensi Aplikasi Hardware-Locked Security.
    Desain Simetris 2-Panel Responsif (Form Registrasi & Panduan WhatsApp).
    - Mewarisi StandardModal dengan header teal dan bottom bar terpadu
    - 5 blok kode aktivasi dengan auto-advance & smart paste
    - Kompatibel dengan resolusi layar 1024x768 / 1280x720+
    """
    def __init__(self, parent, is_mandatory=False, on_success_callback=None):
        self.is_mandatory = is_mandatory
        self.on_success = on_success_callback
        self.current_hwid = get_machine_hardware_id()

        super().__init__(
            parent,
            title="Aktivasi Lisensi Aplikasi - Hardware Locked Security",
            width=820,
            height=540,
            icon_symbol="",
            subtitle="Sistem Keamanan & Registrasi Lisensi Terikat Hardware ID Komputer Fisik",
            resizable=True
        )

        self._build_ui()
        self._load_saved_data()

    def _build_ui(self):
        # 1. Action Buttons di Bottom Bar
        self.btn_cancel.configure(text="Tutup / Keluar [Esc]", command=self._on_close_dialog)

        self.btn_activate = create_btn_primary(
            self.bottom_bar, text="Aktifkan Sekarang", size="sm", command=self._do_activate
        )
        self.btn_activate.pack(side="right", padx=(0, SP_6))

        self.lbl_badge_status = tk.Label(
            self.bottom_bar, text="Lisensi Teraktivasi Permanen",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_SUCCESS, bg=BG_MODAL_CANVAS
        )

        # 2. Main Card Container (2 Kolom Simetris & Proporsional)
        main_grid = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        main_grid.pack(fill="both", expand=True)
        main_grid.columnconfigure(0, weight=5, uniform="panel")
        main_grid.columnconfigure(1, weight=4, uniform="panel")
        main_grid.rowconfigure(0, weight=1)

        # --- PANEL KIRI: FORM REGISTRASI & SERIAL ---
        left_panel = tk.Frame(main_grid, bg=BG_MODAL_CARD)
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, SP_10))

        tk.Label(
            left_panel, text="FORM REGISTRASI LISENSI",
            font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(0, SP_6))

        form_grid = tk.Frame(left_panel, bg=BG_MODAL_CARD)
        form_grid.pack(fill="x", pady=(0, SP_6))
        form_grid.columnconfigure(0, weight=0, minsize=130)
        form_grid.columnconfigure(1, weight=1)

        def _add_field(row, label_text, default_val=""):
            tk.Label(form_grid, text=label_text, font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=row, column=0, sticky="w", pady=SP_2)
            ent = tk.Entry(form_grid, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
            ent.grid(row=row, column=1, sticky="ew", pady=SP_2, ipady=2)
            if default_val:
                ent.insert(0, default_val)
            attach_focus_lifecycle(ent)
            return ent

        self.ent_app_code = _add_field(0, "Kode Aplikasi", "MT02")
        self.ent_user_name = _add_field(1, "Nama Pengguna", "LIKIN")
        self.ent_phone = _add_field(2, "Nomor Telepon", "082243311441")

        # Row 3: Hardware ID
        tk.Label(form_grid, text="Hardware ID (HWID)", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=SP_2)
        hw_box = tk.Frame(form_grid, bg=BG_MODAL_CARD)
        hw_box.grid(row=3, column=1, sticky="ew", pady=SP_2)
        hw_box.columnconfigure(0, weight=1)

        self.ent_hwid = tk.Entry(hw_box, font=(FONT_NAME, 9, "bold"), bg=BG_INFO_CONTAINER, fg=COLOR_BLUE, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_hwid.grid(row=0, column=0, sticky="ew", padx=(0, SP_6), ipady=2)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")
        create_btn_outline(hw_box, text="Salin", size="sm", command=self._copy_hwid).grid(row=0, column=1, sticky="e")

        self.ent_install_date = _add_field(4, "Tanggal Instal", datetime.now().strftime("%Y-%m-%d"))

        # Row 5: 5 Blok Kode Aktivasi
        tk.Label(form_grid, text="Kode Aktivasi", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=(SP_4, SP_2))
        box_frame = tk.Frame(form_grid, bg=BG_MODAL_CARD)
        box_frame.grid(row=5, column=1, sticky="ew", pady=(SP_4, SP_2))

        self.key_entries = []
        for i in range(5):
            box_frame.columnconfigure(i * 2, weight=1, uniform="keybox")
            ent = tk.Entry(box_frame, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
            ent.grid(row=0, column=i * 2, sticky="ew", ipady=2)
            attach_focus_lifecycle(ent)
            self.key_entries.append(ent)
            if i < 4:
                tk.Label(box_frame, text="-", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).grid(row=0, column=i * 2 + 1, padx=SP_2)

        self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5 = self.key_entries

        # Row 6: Digital Signature (Ed25519)
        tk.Label(form_grid, text="Digital Signature", font=(FONT_NAME, 9, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w").grid(row=6, column=0, sticky="w", pady=(SP_2, SP_2))
        sig_box = tk.Frame(form_grid, bg=BG_MODAL_CARD)
        sig_box.grid(row=6, column=1, sticky="ew", pady=(SP_2, SP_2))
        sig_box.columnconfigure(0, weight=1)

        self.ent_signature = tk.Entry(
            sig_box, font=(FONT_MONO_NAME, 9), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS,
            highlightbackground=BORDER_DEFAULT
        )
        self.ent_signature.grid(row=0, column=0, sticky="ew", ipady=2)
        attach_focus_lifecycle(self.ent_signature)

        # Smart Auto-Advance antar kotak serial saat 4 karakter
        def _make_key_handler(curr, next_e):
            return lambda e: next_e.focus_set() if len(curr.get().strip()) >= 4 and e.keysym not in ("BackSpace", "Delete", "Left", "Right", "Tab", "Shift_L", "Shift_R") else None

        for c, n in zip(self.key_entries[:-1], self.key_entries[1:]):
            c.bind("<KeyRelease>", _make_key_handler(c, n))

        # Smart Paste untuk serial berformat dash/spasi
        def _handle_paste(event):
            try:
                clip = self.clipboard_get().strip().upper()
                parts = clip.split("-") if "-" in clip else (clip.split() if " " in clip else [])
                if len(parts) == 5:
                    for ent, p in zip(self.key_entries, parts):
                        ent.delete(0, "end")
                        ent.insert(0, p.strip()[:4])
                    return "break"
            except Exception:
                pass

        for ent_k in self.key_entries:
            ent_k.bind("<Control-v>", _handle_paste)

        # Status Card Lisensi
        self.status_card = tk.Frame(left_panel, bg=BG_SUCCESS, relief="solid", bd=1, padx=SP_10, pady=SP_6, highlightbackground=BORDER_DEFAULT)
        self.status_card.pack(fill="x", pady=(SP_6, 0))
        self.lbl_status = tk.Label(self.status_card, text="Memeriksa Status Lisensi...", font=(FONT_NAME, 9, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS, wraplength=380, justify="left")
        self.lbl_status.pack(anchor="w")

        # --- PANEL KANAN: PETUNJUK & FORMAT WHATSAPP ---
        right_panel = tk.Frame(main_grid, bg=BG_MODAL_CARD)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(SP_10, 0))

        tk.Label(right_panel, text="PETUNJUK KODE AKTIVASI", font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MODAL_CARD).pack(anchor="w", pady=(0, SP_6))

        steps_grid = tk.Frame(right_panel, bg=BG_MODAL_CARD)
        steps_grid.pack(fill="x", pady=(0, SP_4))
        steps_grid.columnconfigure(0, weight=0, minsize=24)
        steps_grid.columnconfigure(1, weight=1)

        tk.Label(steps_grid, text="[1]", font=(FONT_NAME, 9, "bold"), bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, padx=2, pady=1).grid(row=0, column=0, sticky="nw", pady=(0, SP_4))
        tk.Label(steps_grid, text="Lengkapi Nama & No. HP Anda pada form di sebelah kiri.", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, justify="left", wraplength=310).grid(row=0, column=1, sticky="w", padx=(SP_6, 0), pady=(0, SP_4))

        tk.Label(steps_grid, text="[2]", font=(FONT_NAME, 9, "bold"), bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, padx=2, pady=1).grid(row=1, column=0, sticky="nw", pady=(0, SP_4))
        tk.Label(steps_grid, text=f"Klik tombol di bawah untuk menyalin pesan ke WhatsApp ({DEVELOPER_PHONE}).", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, justify="left", wraplength=310).grid(row=1, column=1, sticky="w", padx=(SP_6, 0), pady=(0, SP_4))

        create_btn_success(right_panel, text="Salin Format Pesan WhatsApp", size="sm", command=self._copy_wa_message).pack(fill="x", pady=(SP_2, SP_6))

        code_box = tk.Frame(right_panel, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=SP_8, pady=SP_4)
        code_box.pack(fill="x", pady=(0, SP_6))
        tk.Label(code_box, text="Format Teks WhatsApp / SMS:", font=(FONT_NAME, 9, "bold"), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, anchor="w").pack(anchor="w")
        self.lbl_format_preview = tk.Label(
            code_box, text=f"Contoh: MT02 LIKIN 082243311441 {self.current_hwid} {datetime.now().strftime('%Y-%m-%d')}",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_BLUE, bg=BG_INPUT_MUTED, anchor="w", wraplength=300, justify="left"
        )
        self.lbl_format_preview.pack(anchor="w", pady=(1, 0))

        step3_grid = tk.Frame(right_panel, bg=BG_MODAL_CARD)
        step3_grid.pack(fill="x", pady=(0, SP_4))
        step3_grid.columnconfigure(0, weight=0, minsize=24)
        step3_grid.columnconfigure(1, weight=1)
        tk.Label(step3_grid, text="[3]", font=(FONT_NAME, 9, "bold"), bg=BG_MODAL_HEADER, fg=TEXT_ON_DARK, padx=2, pady=1).grid(row=0, column=0, sticky="nw")
        tk.Label(step3_grid, text="Masukkan 5 blok kode serial balasan Developer, lalu klik 'Aktifkan Sekarang'.", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, justify="left", wraplength=310).grid(row=0, column=1, sticky="w", padx=(SP_6, 0))

        # Tombol aksi praktis aktivasi
        action_row = tk.Frame(right_panel, bg=BG_MODAL_CARD)
        action_row.pack(fill="x", pady=(SP_2, SP_4))
        action_row.columnconfigure(0, weight=1)
        action_row.columnconfigure(1, weight=1)

        create_btn_primary(action_row, text="📋 Tempel Format WA", size="sm", command=self._paste_wa_or_sig).grid(row=0, column=0, sticky="ew", padx=(0, SP_2))
        create_btn_outline(action_row, text="📂 Impor tokoku.lic", size="sm", command=self._import_license_file).grid(row=0, column=1, sticky="ew", padx=(SP_2, 0))

        notes_card = tk.Frame(right_panel, bg=BG_WARNING_LIGHT, relief="solid", bd=1, padx=SP_8, pady=SP_4)
        notes_card.pack(fill="x", pady=(SP_4, 0))
        tk.Label(notes_card, text="CATATAN KEAMANAN HARDWARE:", font=(FONT_NAME, 9, "bold"), fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, anchor="w").pack(anchor="w")
        tk.Label(notes_card, text="• Lisensi terikat unik pada Hardware ID komputer ini.\n• Masa Percobaan (Trial) berlaku 30 Hari sejak instalasi.", font=FONT_MICRO, fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, justify="left", anchor="w", wraplength=300).pack(anchor="w", pady=(2, 0))

        tk.Label(right_panel, text=f"No Developer: WA {DEVELOPER_PHONE} | {DEVELOPER_EMAIL}", font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD).pack(side="bottom", anchor="w", pady=(SP_4, 0))

    def _copy_hwid(self):
        self.clipboard_clear()
        self.clipboard_append(self.current_hwid)
        messagebox.showinfo("Tersalin", f"Hardware ID '{self.current_hwid}' berhasil disalin ke clipboard!", parent=self)

    def _copy_wa_message(self):
        app_code = self.ent_app_code.get().strip() or "MT02"
        u_name = self.ent_user_name.get().strip().replace(" ", "") or "USER"
        phone = self.ent_phone.get().strip().replace(" ", "") or "08123456789"
        inst_date = self.ent_install_date.get().strip() or datetime.now().strftime("%Y-%m-%d")
        msg = f"{app_code} {u_name} {phone} {self.current_hwid} {inst_date}"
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
            for ent, val in (
                (self.ent_app_code, lic.get("app_code", "MT02")),
                (self.ent_user_name, lic.get("user_name", "LIKIN")),
                (self.ent_phone, lic.get("phone", "082243311441")),
                (self.ent_install_date, lic.get("install_date", datetime.now().strftime("%Y-%m-%d"))),
            ):
                ent.delete(0, "end")
                ent.insert(0, val)

            serial = lic.get("serial", "")
            parts = serial.split("-") if "-" in serial else [""] * 5
            if len(parts) >= 5:
                for ent, part in zip(self.key_entries, parts):
                    ent.delete(0, "end")
                    ent.insert(0, part)

            self.status_card.configure(bg=BG_SUCCESS)
            self.lbl_status.configure(
                text=f"STATUS: LISENSI PERMANEN AKTIF\nSerial: {serial}\n(Terkunci pada {self.current_hwid})",
                fg=COLOR_SUCCESS, bg=BG_SUCCESS
            )
            self.btn_activate.pack_forget()
            if hasattr(self, "lbl_badge_status"):
                self.lbl_badge_status.pack(side="left", padx=SP_4)
            self.btn_cancel.configure(text="Tutup [Esc]")

            for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date, *self.key_entries):
                ent.configure(state="readonly")
            if hasattr(self, "ent_signature"):
                self.ent_signature.delete(0, "end")
                self.ent_signature.insert(0, lic.get("signature", ""))
                self.ent_signature.configure(state="readonly")
        elif lic["status"] == "EXPIRED":
            self.status_card.configure(bg=BG_ERROR)
            self.lbl_status.configure(
                text=f"STATUS: TRIAL TELAH HABIS (0 Hari)\nWajib Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi",
                fg=COLOR_RED, bg=BG_ERROR
            )
            self.btn_activate.configure(state="normal", text="Aktifkan Sekarang")
            self.btn_cancel.configure(text="Tutup / Keluar [Esc]")

            # Auto-load jika ada file lisensi di folder instalasi (tokoku.lic / toko.lic)
            backup = read_license_backup()
            if backup:
                b_code = backup.get("app_code", "MT02")
                b_user = backup.get("user_name", "")
                b_phone = backup.get("phone", "")
                b_date = backup.get("install_date", "")
                b_ser = backup.get("serial", "")
                b_sig = backup.get("signature", "")

                if b_user:
                    self.ent_user_name.delete(0, "end"); self.ent_user_name.insert(0, b_user)
                if b_phone:
                    self.ent_phone.delete(0, "end"); self.ent_phone.insert(0, b_phone)
                if b_date:
                    self.ent_install_date.delete(0, "end"); self.ent_install_date.insert(0, b_date)
                if b_code:
                    self.ent_app_code.delete(0, "end"); self.ent_app_code.insert(0, b_code)
                if b_ser and len(b_ser.split("-")) == 5:
                    for ent, part in zip(self.key_entries, b_ser.split("-")):
                        ent.delete(0, "end"); ent.insert(0, part)
                if b_sig and hasattr(self, "ent_signature"):
                    self.ent_signature.delete(0, "end"); self.ent_signature.insert(0, b_sig)
        else:
            self.status_card.configure(bg=BG_WARNING_LIGHT)
            self.lbl_status.configure(
                text=f"STATUS: VERSI TRIAL (Sisa {lic['days_remaining']} Hari Percobaan)\n(Hardware ID: {self.current_hwid})",
                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
            )
            self.btn_activate.configure(state="normal", text="Aktifkan Sekarang")
            self.btn_cancel.configure(text="Batal [Esc]")

            # Auto-load jika ada file lisensi di folder instalasi (tokoku.lic / toko.lic)
            backup = read_license_backup()
            if backup:
                b_code = backup.get("app_code", "MT02")
                b_user = backup.get("user_name", "")
                b_phone = backup.get("phone", "")
                b_date = backup.get("install_date", "")
                b_ser = backup.get("serial", "")
                b_sig = backup.get("signature", "")

                if b_user:
                    self.ent_user_name.delete(0, "end"); self.ent_user_name.insert(0, b_user)
                if b_phone:
                    self.ent_phone.delete(0, "end"); self.ent_phone.insert(0, b_phone)
                if b_date:
                    self.ent_install_date.delete(0, "end"); self.ent_install_date.insert(0, b_date)
                if b_code:
                    self.ent_app_code.delete(0, "end"); self.ent_app_code.insert(0, b_code)
                if b_ser and len(b_ser.split("-")) == 5:
                    for ent, part in zip(self.key_entries, b_ser.split("-")):
                        ent.delete(0, "end"); ent.insert(0, part)
                if b_sig and hasattr(self, "ent_signature"):
                    self.ent_signature.delete(0, "end"); self.ent_signature.insert(0, b_sig)

    def _paste_wa_or_sig(self):
        try:
            clip = self.clipboard_get().strip()
        except Exception:
            messagebox.showwarning("Clipboard Kosong", "Tidak ada teks yang tersalin di clipboard!", parent=self)
            return

        # 1. Deteksi Serial Key 5-blok
        m_serial = re.search(r"([A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4})", clip, re.IGNORECASE)
        if m_serial:
            parts = m_serial.group(1).upper().split("-")
            for ent, p in zip(self.key_entries, parts):
                ent.delete(0, "end")
                ent.insert(0, p)

        # 2. Deteksi Signature Ed25519 (128 char hex)
        m_sig = re.search(r"([0-9a-fA-F]{128})", clip)
        if m_sig and hasattr(self, "ent_signature"):
            self.ent_signature.delete(0, "end")
            self.ent_signature.insert(0, m_sig.group(1).lower())

        # 3. Deteksi data form dari format WA (Nama, No HP, Tanggal)
        m_name = re.search(r"(?:Bpk/Ibu|Nama Toko|Nama)\s*[:*]?\s*\*?([^\n*]+)\*?", clip)
        if m_name and m_name.group(1).strip():
            val = m_name.group(1).strip()
            self.ent_user_name.delete(0, "end")
            self.ent_user_name.insert(0, val)

        m_phone = re.search(r"(?:No\.?\s*HP|WhatsApp|Telepon|Phone)\s*[:*]?\s*\*?([0-9\-]+)\*?", clip, re.IGNORECASE)
        if m_phone:
            val = m_phone.group(1).replace("-", "").strip()
            if len(val) >= 9:
                self.ent_phone.delete(0, "end")
                self.ent_phone.insert(0, val)

        m_date = re.search(r"(?:Tgl Aktivasi|Tanggal Install|Tanggal)\s*[:*]?\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", clip, re.IGNORECASE)
        if m_date:
            self.ent_install_date.delete(0, "end")
            self.ent_install_date.insert(0, m_date.group(1).strip())

        if m_serial or m_sig:
            sig_val = self.ent_signature.get().strip() if hasattr(self, "ent_signature") else ""
            if m_serial and sig_val:
                self._do_activate()
            else:
                messagebox.showinfo("Tersalin", "Data lisensi berhasil ditempel dari clipboard!", parent=self)
        else:
            messagebox.showwarning("Format Tidak Dikenali", "Clipboard tidak memuat Serial Key atau Signature lisensi yang valid.", parent=self)

    def _import_license_file(self):
        from tkinter import filedialog
        file_path = filedialog.askopenfilename(
            parent=self,
            title="Pilih File Lisensi Resmi TOKOKU",
            filetypes=[("TOKOKU License File", "*.lic;*.json;*.dat"), ("Semua File", "*.*")]
        )
        if not file_path or not os.path.exists(file_path):
            return

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("Format file tidak valid.")

            app_code = data.get("app_code", "MT02")
            user_name = data.get("user_name", "")
            phone = data.get("phone", "")
            inst_date = data.get("install_date", "")
            serial = data.get("serial", "")
            sig = data.get("signature", "")

            if user_name:
                self.ent_user_name.delete(0, "end")
                self.ent_user_name.insert(0, user_name)
            if phone:
                self.ent_phone.delete(0, "end")
                self.ent_phone.insert(0, phone)
            if inst_date:
                self.ent_install_date.delete(0, "end")
                self.ent_install_date.insert(0, inst_date)
            if app_code:
                self.ent_app_code.delete(0, "end")
                self.ent_app_code.insert(0, app_code)
            if serial and len(serial.split("-")) == 5:
                for ent, p in zip(self.key_entries, serial.split("-")):
                    ent.delete(0, "end")
                    ent.insert(0, p)
            if sig and hasattr(self, "ent_signature"):
                self.ent_signature.delete(0, "end")
                self.ent_signature.insert(0, sig)

            self._do_activate()
        except Exception as e:
            messagebox.showerror("Gagal Membaca File", f"Gagal membaca file lisensi:\n{e}", parent=self)

    def _do_activate(self):
        app_code = self.ent_app_code.get().strip()
        u_name = self.ent_user_name.get().strip()
        phone = self.ent_phone.get().strip()
        inst_date = self.ent_install_date.get().strip()

        if not app_code or not inst_date or not u_name or not phone:
            messagebox.showwarning("Peringatan", "Semua kolom data pengguna wajib diisi!", parent=self)
            return

        entered_key = "-".join(ent.get().strip() for ent in self.key_entries).upper()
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
            if getattr(self, "_activating", False):
                return
            server_sig = self.ent_signature.get().strip() if hasattr(self, "ent_signature") else None
            if not server_sig:
                server_sig = None

            def _complete_activation(sig_val):
                self._activating = False
                if not self.winfo_exists():
                    return
                if not sig_val:
                    backup = read_license_backup()
                    if backup and backup.get("signature"):
                        b_sig = str(backup.get("signature", "")).strip()
                        b_ser = str(backup.get("serial", "")).strip().upper()
                        if (not b_ser or b_ser == entered_key) and verify_asymmetric_license(
                            app_code, target_hwid, u_name, phone, inst_date, entered_key, b_sig
                        ):
                            sig_val = b_sig

                saved = save_registry_activation(app_code, inst_date, u_name, phone, entered_key, hwid=target_hwid, signature=sig_val)
                if saved:
                    try:
                        from desktop.telegram_notifier import send_activation_notification
                        send_activation_notification(
                            store_name=u_name,
                            hardware_id=self.current_hwid,
                            hostname=platform.node(),
                            license_key=entered_key
                        )
                    except Exception as e:
                        logger.warning(f"Telegram notification error: {e}")

                    self.status_card.configure(bg=BG_SUCCESS)
                    self.lbl_status.configure(
                        text=f"STATUS: LISENSI PERMANEN AKTIF\nSerial: {entered_key}\n(Terkunci pada {self.current_hwid})",
                        fg=COLOR_SUCCESS, bg=BG_SUCCESS
                    )
                    messagebox.showinfo("Sukses Aktivasi", f"Aplikasi Berhasil Diaktifkan Permanen!\n\nSerial Number:\n{entered_key}\n\nLisensi telah dikunci khusus untuk komputer ini ({self.current_hwid}).", parent=self)
                    if self.on_success:
                        self.on_success(entered_key)
                    self.close_modal()
                else:
                    messagebox.showwarning(
                        "Aktivasi Membutuhkan Signature / File Lisensi",
                        "Serial Key cocok dengan Hardware ID komputer ini.\n\n"
                        "Namun, sistem membutuhkan Digital Signature Ed25519 atau file 'tokoku.lic' dari Developer untuk mengunci lisensi permanen secara aman.\n\n"
                        "Silakan klik tombol 'Tempel Format WA' atau 'Impor tokoku.lic' yang Anda terima dari Developer.",
                        parent=self
                    )

            # 1. Coba request signature otomatis dari backend di background thread jika terhubung
            if not server_sig:
                self._activating = True
                from desktop.api_client import api_client, run_in_background

                def _fetch_sig():
                    try:
                        res = api_client.activate_license(app_code, inst_date, u_name, phone, target_hwid, entered_key)
                        if isinstance(res, dict) and res.get("status") == "ACTIVATED":
                            return res.get("signature")
                    except Exception:
                        pass
                    return None

                run_in_background(_fetch_sig, on_done=lambda sig: self.winfo_exists() and _complete_activation(sig), on_error=lambda _e: self.winfo_exists() and _complete_activation(None), root=self)
                return

            _complete_activation(server_sig)
        else:
            messagebox.showerror("Aktivasi Gagal", f"Kode Aktifasi tidak valid untuk Hardware ID '{self.current_hwid}'!\n\nPastikan data pengguna dan Hardware ID sesuai saat meminta kode ke Developer ({DEVELOPER_PHONE}).", parent=self)

    def _on_close_dialog(self):
        if self.is_mandatory:
            lic = check_license_status()
            if lic["status"] == "EXPIRED":
                if messagebox.askyesno("Keluar Aplikasi", f"Masa Trial telah habis dan aplikasi belum diaktifkan.\nAnda yakin ingin menutup aplikasi?\n\nHubungi Developer: {DEVELOPER_PHONE}", parent=self):
                    self.master.destroy()
                    return
                return
        self.close_modal()
