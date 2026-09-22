import tkinter as tk
from tkinter import messagebox
import platform
import socket
import subprocess
import hashlib
import uuid
import os
import json
import re
from datetime import datetime

try:
    import winreg
except ImportError:
    winreg = None

from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SIDEBAR_ACTIVE,
    BG_SIDEBAR_HOVER,
    BG_SIDEBAR_TEAL,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_WARNING,
    FONT_MONO,
    FONT_MONO_NAME,
    FONT_NAME,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_WHITE,
    TEXT_TEAL_LIGHT,
    BG_INFO_CONTAINER,
    BG_SUCCESS,
    BG_ERROR,
    BG_WARNING_LIGHT,
    attach_focus_lifecycle,
    center_window,
    scale_dpi,
)
from desktop.design_system import FONT_LABEL, FONT_MICRO
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_20, SP_4, SP_6, SP_8
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline
)

# Re-export all license core constants and functions from single source of truth
from desktop.license_core import (
    REG_PATH,
    TRIAL_DAYS_LIMIT,
    DEVELOPER_PHONE,
    DEVELOPER_SMS,
    DEVELOPER_EMAIL,
    SECRET_DEV_SALT,
    get_all_mac_addresses,
    get_all_machine_hardware_ids,
    is_hardware_id_matched,
    get_machine_hardware_id,
    calculate_digital_signature,
    calculate_activation_blocks,
    get_hidden_token_paths,
    read_hidden_trial_start,
    save_hidden_trial_start,
    get_license_backup_paths,
    save_license_backup,
    read_license_backup,
    check_license_status,
    save_registry_activation
)


# =============================================================================
# 4. FORM AKTIVASI REFATORED & RESPONSIVE (BEBAS CLIPPING / TERPOTONG)
# =============================================================================
class ActivationDialog(tk.Toplevel):
    def __init__(self, parent, is_mandatory=False, on_success_callback=None):
        super().__init__(parent)
        # Terapkan High-DPI scaling & batas aman layar (muat nyaman di 1024x768 & 1280x720)
        w = scale_dpi(960)
        h = scale_dpi(580)
        try:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            max_safe_w = max(scale_dpi(480), sw - scale_dpi(40))
            max_safe_h = max(scale_dpi(360), sh - scale_dpi(85))
            w = min(w, max_safe_w)
            h = min(h, max_safe_h)
        except Exception:
            pass

        self.title("Aktivasi Lisensi Aplikasi - Hardware Locked Security")
        self.geometry(f"{w}x{h}")
        self.minsize(min(w, scale_dpi(720)), min(h, scale_dpi(460)))
        self.resizable(True, True)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        self.grab_set()

        self.is_mandatory = is_mandatory
        self.on_success = on_success_callback
        self.current_hwid = get_machine_hardware_id()

        self._build_ui()
        self._load_saved_data()

        center_window(self, w, h, parent)

    def _build_ui(self):
        # 1. TOP HEADER BAR
        header = tk.Frame(self, bg=BG_MODAL_HEADER, padx=SP_20, pady=SP_10)
        header.pack(fill="x", side="top")

        lbl_gear = tk.Label(
            header, text="🔑", font=(FONT_NAME, 16),
            bg=BG_SIDEBAR_HOVER, fg=TEXT_ON_DARK, width=2, height=1, relief="solid", bd=1
        )
        lbl_gear.pack(side="left", padx=(SP_0, SP_16))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Aktivasi Lisensi Aplikasi (Hardware Locked)",
            font=(FONT_NAME, 14, "bold"), fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Sistem Keamanan & Registrasi Lisensi Terikat Hardware ID Komputer Fisik",
            font=FONT_MICRO, fg=TEXT_TEAL_LIGHT, bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. MAIN BODY CONTAINER (2 EQUAL-HEIGHT CARDS)
        body = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_12)
        body.pack(fill="both", expand=True)

        # --- LEFT CARD: FORM REGISTRASI & SERIAL (RESPONSIVE FLEX) ---
        left_card = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=SP_16, pady=SP_16, highlightbackground=BORDER_DEFAULT)
        left_card.pack(side="left", fill="both", expand=True, padx=(SP_0, SP_12))

        tk.Label(
            left_card, text="FORM REGISTRASI LISENSI",
            font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_8))

        form_grid = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        form_grid.pack(fill="x", pady=(SP_0, SP_6))
        form_grid.columnconfigure(0, weight=0, minsize=140)
        form_grid.columnconfigure(1, weight=1)

        # Row 0: Kode Aplikasi
        tk.Label(form_grid, text="Kode Aplikasi", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=SP_4)
        self.ent_app_code = tk.Entry(form_grid, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_app_code.grid(row=0, column=1, sticky="ew", pady=SP_4, ipady=3)
        self.ent_app_code.insert(0, "MT02")
        attach_focus_lifecycle(self.ent_app_code)

        # Row 1: Nama Pengguna
        tk.Label(form_grid, text="Nama Pengguna", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=SP_4)
        self.ent_user_name = tk.Entry(form_grid, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_user_name.grid(row=1, column=1, sticky="ew", pady=SP_4, ipady=3)
        self.ent_user_name.insert(0, "LIKIN")
        attach_focus_lifecycle(self.ent_user_name)

        # Row 2: Nomor Telepon
        tk.Label(form_grid, text="Nomor Telepon", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=SP_4)
        self.ent_phone = tk.Entry(form_grid, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_phone.grid(row=2, column=1, sticky="ew", pady=SP_4, ipady=3)
        self.ent_phone.insert(0, "082243311441")
        attach_focus_lifecycle(self.ent_phone)

        # Row 3: Hardware ID
        tk.Label(form_grid, text="Hardware ID (HWID)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=SP_4)
        
        hw_box = tk.Frame(form_grid, bg=BG_SURFACE_CARD)
        hw_box.grid(row=3, column=1, sticky="ew", pady=SP_4)
        hw_box.columnconfigure(0, weight=1)

        self.ent_hwid = tk.Entry(hw_box, font=FONT_LABEL, bg=BG_INFO_CONTAINER, fg=COLOR_BLUE, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_hwid.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_6), ipady=3)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")

        btn_copy_hw = create_btn_outline(
            hw_box, text="Salin", size="sm", command=self._copy_hwid
        )
        btn_copy_hw.grid(row=0, column=1, sticky="e", ipady=1)

        # Row 4: Tanggal Instal
        tk.Label(form_grid, text="Tanggal Instal", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=SP_4)
        self.ent_install_date = tk.Entry(form_grid, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_install_date.grid(row=4, column=1, sticky="ew", pady=SP_4, ipady=3)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        attach_focus_lifecycle(self.ent_install_date)

        # Row 5: Kode Aktivasi (5 Kolom Kotak Input)
        tk.Label(form_grid, text="Kode Aktivasi", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=(SP_6, SP_4))
        
        box_frame = tk.Frame(form_grid, bg=BG_SURFACE_CARD)
        box_frame.grid(row=5, column=1, sticky="ew", pady=(SP_6, SP_4))
        for i in range(5):
            box_frame.columnconfigure(i, weight=1, uniform="keybox")

        self.ent_k1 = tk.Entry(box_frame, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k1.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_2), ipady=3)
        self.ent_k2 = tk.Entry(box_frame, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k2.grid(row=0, column=1, sticky="ew", padx=SP_2, ipady=3)
        self.ent_k3 = tk.Entry(box_frame, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k3.grid(row=0, column=2, sticky="ew", padx=SP_2, ipady=3)
        self.ent_k4 = tk.Entry(box_frame, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k4.grid(row=0, column=3, sticky="ew", padx=SP_2, ipady=3)
        self.ent_k5 = tk.Entry(box_frame, font=FONT_LABEL, bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k5.grid(row=0, column=4, sticky="ew", padx=(SP_2, SP_0), ipady=3)

        for ent_k in (self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
            attach_focus_lifecycle(ent_k)

        # Action Buttons Row: Aktifasi & Keluar
        btn_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        btn_bar.pack(fill="x", pady=(SP_10, SP_8))
        btn_bar.columnconfigure(0, weight=1, uniform="act_btn")
        btn_bar.columnconfigure(1, weight=1, uniform="act_btn")

        self.btn_activate = create_btn_success(
            btn_bar, text="🔑 Aktifkan Sekarang", size="md", command=self._do_activate
        )
        self.btn_activate.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_4))

        self.btn_cancel = create_btn_secondary(
            btn_bar, text="✕ Tutup / Keluar", size="md", command=self._on_close_dialog
        )
        self.btn_cancel.grid(row=0, column=1, sticky="ew", padx=(SP_4, SP_0))

        # Status Card (Bawah Kiri)
        self.status_card = tk.Frame(left_card, bg=BG_SUCCESS, relief="solid", bd=1, padx=SP_10, pady=SP_8, highlightbackground=BORDER_DEFAULT)
        self.status_card.pack(fill="x", side="bottom")

        self.lbl_status = tk.Label(
            self.status_card, text="Memeriksa Status Lisensi...",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS, wraplength=420, justify="left"
        )
        self.lbl_status.pack(anchor="w")

        # --- RIGHT CARD: PETUNJUK & FORMAT WHATSAPP (EXPANDED) ---
        right_card = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=SP_16, pady=SP_16, highlightbackground=BORDER_DEFAULT)
        right_card.pack(side="right", fill="both", expand=True)

        tk.Label(
            right_card, text="PETUNJUK CARA MEMINTA KODE AKTIVASI",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_8))

        # Steps Grid (Clean vertical layout with full wraplength)
        steps_grid = tk.Frame(right_card, bg=BG_SURFACE_CARD)
        steps_grid.pack(fill="x", pady=(SP_0, SP_4))
        steps_grid.columnconfigure(0, weight=0, minsize=28)
        steps_grid.columnconfigure(1, weight=1)

        # Step 1
        tk.Label(
            steps_grid, text="[1]", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, padx=SP_4, pady=SP_2
        ).grid(row=0, column=0, sticky="nw", pady=(SP_0, SP_6))

        tk.Label(
            steps_grid, text="Lengkapi Nama Pengguna & Nomor Telepon Anda pada form di sebelah kiri.",
            font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=0, column=1, sticky="w", padx=(SP_8, SP_0), pady=(SP_0, SP_6))

        # Step 2
        tk.Label(
            steps_grid, text="[2]", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, padx=SP_4, pady=SP_2
        ).grid(row=1, column=0, sticky="nw", pady=(SP_0, SP_6))

        tk.Label(
            steps_grid, text=f"Klik tombol di bawah untuk menyalin pesan otomatis, lalu kirim ke WhatsApp Developer ({DEVELOPER_PHONE}).",
            font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=1, column=1, sticky="w", padx=(SP_8, SP_0), pady=(SP_0, SP_6))

        # 1-Click Copy WhatsApp Message Button
        btn_copy_all = create_btn_success(
            right_card, text="📋 [ SALIN FORMAT PESAN WHATSAPP OTOMATIS ]", size="md", command=self._copy_wa_message
        )
        btn_copy_all.pack(fill="x", pady=(SP_0, SP_6))

        # Code Format Box
        code_box = tk.Frame(right_card, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=SP_10, pady=SP_6)
        code_box.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(
            code_box, text="Format Teks WhatsApp / SMS:",
            font=(FONT_NAME, 8, "bold"), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, anchor="w"
        ).pack(anchor="w")

        self.lbl_format_preview = tk.Label(
            code_box, text=f"Contoh: MT02 LIKIN 082243311441 {self.current_hwid} {datetime.now().strftime('%Y-%m-%d')}",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_BLUE, bg=BG_INPUT_MUTED, anchor="w", wraplength=440, justify="left"
        )
        self.lbl_format_preview.pack(anchor="w", pady=(SP_2, SP_0))

        # Step 3
        step3_grid = tk.Frame(right_card, bg=BG_SURFACE_CARD)
        step3_grid.pack(fill="x", pady=(SP_0, SP_6))
        step3_grid.columnconfigure(0, weight=0, minsize=28)
        step3_grid.columnconfigure(1, weight=1)

        tk.Label(
            step3_grid, text="[3]", font=(FONT_NAME, 8, "bold"),
            bg=BG_MODAL_HEADER, fg=TEXT_ON_DARK, padx=SP_4, pady=SP_2
        ).grid(row=0, column=0, sticky="nw")

        tk.Label(
            step3_grid, text="Masukkan 5 blok Kode Serial balasan dari Developer ke kotak Kode Aktivasi, lalu klik tombol 'Aktifkan Sekarang'.",
            font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=0, column=1, sticky="w", padx=(SP_8, SP_0))

        # Hardware Notes Card
        notes_card = tk.Frame(right_card, bg=BG_WARNING_LIGHT, relief="solid", bd=1, padx=SP_10, pady=SP_8)
        notes_card.pack(fill="x", pady=(SP_4, SP_8))

        tk.Label(
            notes_card, text="CATATAN KEAMANAN HARDWARE:",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, anchor="w"
        ).pack(anchor="w")

        notes_text = (
            "• Serial Lisensi terikat unik pada Hardware ID fisik komputer ini.\n"
            "• Masa Percobaan (Trial) berlaku 30 Hari sejak instalasi pertama.\n"
            "• Jika Windows diinstall ulang pada PC yang sama, lisensi dapat diaktifkan kembali tanpa biaya tambahan dengan syarat dan ketentuan konfirmasi ke Developer sebelum install ulang."
        )
        tk.Label(
            notes_card, text=notes_text,
            font=FONT_MICRO, fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, justify="left", anchor="w", wraplength=440
        ).pack(anchor="w", pady=(SP_4, SP_0))

        # Bottom Developer Contact Box
        contact_frame = tk.Frame(right_card, bg=BG_MODAL_CANVAS, relief="solid", bd=1, padx=SP_8, pady=SP_6)
        contact_frame.pack(side="bottom", fill="x")

        tk.Label(
            contact_frame, text=f"Bantuan Developer : Telp/WA: {DEVELOPER_PHONE} | Email: {DEVELOPER_EMAIL}",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_PRIMARY, bg=BG_MODAL_CANVAS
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

            self.status_card.configure(bg=BG_SUCCESS)
            self.lbl_status.configure(
                text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {serial}\n(Terkunci pada {self.current_hwid})",
                fg=COLOR_SUCCESS, bg=BG_SUCCESS
            )
            
            # Kunci Tombol Aktivasi dan Input Field jika sudah teraktivasi permanen
            self.btn_activate.configure(
                state="disabled", text="✓ Teraktivasi",
                bg=BORDER_DEFAULT, fg=TEXT_PLACEHOLDER, relief="flat", cursor="arrow"
            )
            for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date, self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
                ent.configure(state="readonly")
        elif lic["status"] == "EXPIRED":
            self.status_card.configure(bg=BG_ERROR)
            self.lbl_status.configure(
                text=f"🔴 STATUS: TRIAL TELAH HABIS (0 Hari)\nWajib Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi",
                fg=COLOR_RED, bg=BG_ERROR
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang", bg=COLOR_SUCCESS, fg=TEXT_ON_DARK, relief="flat", cursor="hand2")
        else:
            self.status_card.configure(bg=BG_WARNING_LIGHT)
            self.lbl_status.configure(
                text=f"🟡 STATUS: VERSI TRIAL (Sisa {lic['days_remaining']} Hari Percobaan)\n(Hardware ID: {self.current_hwid})",
                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang", bg=COLOR_SUCCESS, fg=TEXT_ON_DARK, relief="flat", cursor="hand2")

    def _do_activate(self):
        app_code = self.ent_app_code.get().strip()
        u_name = self.ent_user_name.get().strip()
        phone = self.ent_phone.get().strip()
        inst_date = self.ent_install_date.get().strip()

        if not app_code or not inst_date or not u_name or not phone:
            messagebox.showwarning("Peringatan", "Semua kolom data pengguna wajib diisi!", parent=self)
            return

        entered_key = f"{self.ent_k1.get().strip()}-{self.ent_k2.get().strip()}-{self.ent_k3.get().strip()}-{self.ent_k4.get().strip()}-{self.ent_k5.get().strip()}".upper()
        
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
            saved = save_registry_activation(app_code, inst_date, u_name, phone, entered_key, hwid=target_hwid)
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

                self.status_card.configure(bg=BG_SUCCESS)
                self.lbl_status.configure(
                    text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {entered_key}\n(Terkunci pada {self.current_hwid})",
                    fg=COLOR_SUCCESS, bg=BG_SUCCESS
                )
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
