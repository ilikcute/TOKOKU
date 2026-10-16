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
from desktop.design_system import FONT_CAPTION, FONT_LABEL, FONT_MICRO
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_20, SP_4, SP_6, SP_8
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import (
    UIButton, create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline, create_btn_save, create_btn_cancel
)

# Re-export all license core constants and functions from single source of truth
from desktop.license_core import (
    REG_PATH,
    TRIAL_DAYS_LIMIT,
    DEVELOPER_PHONE,
    DEVELOPER_SMS,
    DEVELOPER_EMAIL,
    SECRET_DEV_SALT,
    MASTER_ED25519_PUBLIC_KEY_HEX,
    get_all_mac_addresses,
    get_all_machine_hardware_ids,
    is_hardware_id_matched,
    get_machine_hardware_id,
    calculate_digital_signature,
    calculate_activation_blocks,
    verify_asymmetric_license,
    sign_asymmetric_license,
    verify_license_signature,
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
class ActivationDialog(StandardModal):
    """
    ⚡ StandardModal: Dialog Aktivasi Lisensi Aplikasi Hardware-Locked Security.
    Desain Simetris 2-Panel Responsif (Form Registrasi & Panduan WhatsApp).
    Menyesuaikan standar Design System:
    - Mewarisi StandardModal dengan header teal dan bottom bar terpadu
    - Tombol aksi ukuran standar sm di bottom bar (kanan bawah)
    - Ukuran form, label, dan entry box simetris serta proporsional
    - 5 blok kode aktivasi rapi dengan pemisah dash '-' serta fitur auto-advance & smart paste
    - Bebas scrollbar dan pas di seluruh resolusi layar (1024x768 / 1280x720+)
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
            icon_symbol="🔑",
            subtitle="Sistem Keamanan & Registrasi Lisensi Terikat Hardware ID Komputer Fisik",
            resizable=True
        )

        self._build_ui()
        self._load_saved_data()

    def _build_ui(self):
        # 1. ACTION BUTTONS DI BOTTOM BAR (Standar Design System: di pojok kanan bawah)
        self.btn_cancel.configure(text="✕ Tutup / Keluar [Esc]", command=self._on_close_dialog)

        self.btn_activate = create_btn_primary(
            self.bottom_bar, text="🔑 Aktifkan Sekarang", size="sm", command=self._do_activate
        )
        self.btn_activate.pack(side="right", padx=(0, SP_6))

        # Badge status permanen di sisi kiri bottom bar
        self.lbl_badge_status = tk.Label(
            self.bottom_bar, text="✓ Lisensi Teraktivasi Permanen",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_SUCCESS, bg=BG_MODAL_CANVAS
        )

        # 2. MAIN CARD CONTAINER (2 Kolom Simetris & Proporsional)
        main_grid = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12)
        main_grid.pack(fill="both", expand=True)
        main_grid.columnconfigure(0, weight=5, uniform="panel")  # Panel Kiri (~450px)
        main_grid.columnconfigure(1, weight=4, uniform="panel")  # Panel Kanan (~350px)
        main_grid.rowconfigure(0, weight=1)

        # --- PANEL KIRI: FORM REGISTRASI & SERIAL ---
        left_panel = tk.Frame(main_grid, bg=BG_MODAL_CARD)
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, SP_10))

        tk.Label(
            left_panel, text="📋 FORM REGISTRASI LISENSI",
            font=FONT_LABEL, fg=BG_SIDEBAR_TEAL, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(0, SP_6))

        form_grid = tk.Frame(left_panel, bg=BG_MODAL_CARD)
        form_grid.pack(fill="x", pady=(0, SP_6))
        form_grid.columnconfigure(0, weight=0, minsize=130)
        form_grid.columnconfigure(1, weight=1)

        # Row 0: Kode Aplikasi
        tk.Label(
            form_grid, text="Kode Aplikasi", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=0, column=0, sticky="w", pady=SP_2)
        self.ent_app_code = tk.Entry(
            form_grid, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_app_code.grid(row=0, column=1, sticky="ew", pady=SP_2, ipady=2)
        self.ent_app_code.insert(0, "MT02")
        attach_focus_lifecycle(self.ent_app_code)

        # Row 1: Nama Pengguna
        tk.Label(
            form_grid, text="Nama Pengguna", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.ent_user_name = tk.Entry(
            form_grid, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_user_name.grid(row=1, column=1, sticky="ew", pady=SP_2, ipady=2)
        self.ent_user_name.insert(0, "LIKIN")
        attach_focus_lifecycle(self.ent_user_name)

        # Row 2: Nomor Telepon
        tk.Label(
            form_grid, text="Nomor Telepon", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=2, column=0, sticky="w", pady=SP_2)
        self.ent_phone = tk.Entry(
            form_grid, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_phone.grid(row=2, column=1, sticky="ew", pady=SP_2, ipady=2)
        self.ent_phone.insert(0, "082243311441")
        attach_focus_lifecycle(self.ent_phone)

        # Row 3: Hardware ID
        tk.Label(
            form_grid, text="Hardware ID (HWID)", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=3, column=0, sticky="w", pady=SP_2)

        hw_box = tk.Frame(form_grid, bg=BG_MODAL_CARD)
        hw_box.grid(row=3, column=1, sticky="ew", pady=SP_2)
        hw_box.columnconfigure(0, weight=1)

        self.ent_hwid = tk.Entry(
            hw_box, font=(FONT_NAME, 9, "bold"), bg=BG_INFO_CONTAINER, fg=COLOR_BLUE,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_hwid.grid(row=0, column=0, sticky="ew", padx=(0, SP_6), ipady=2)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")

        btn_copy_hw = create_btn_outline(
            hw_box, text="📋 Salin", size="sm", command=self._copy_hwid
        )
        btn_copy_hw.grid(row=0, column=1, sticky="e")

        # Row 4: Tanggal Instal
        tk.Label(
            form_grid, text="Tanggal Instal", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=4, column=0, sticky="w", pady=SP_2)
        self.ent_install_date = tk.Entry(
            form_grid, font=FONT_CAPTION, bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY,
            relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT
        )
        self.ent_install_date.grid(row=4, column=1, sticky="ew", pady=SP_2, ipady=2)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        attach_focus_lifecycle(self.ent_install_date)

        # Row 5: Kode Aktivasi (5 Kolom Kotak Input Terpusat & Rapi)
        tk.Label(
            form_grid, text="Kode Aktivasi", font=(FONT_NAME, 8, "bold"),
            fg=TEXT_MUTED, bg=BG_MODAL_CARD, anchor="w"
        ).grid(row=5, column=0, sticky="w", pady=(SP_4, SP_2))

        box_frame = tk.Frame(form_grid, bg=BG_MODAL_CARD)
        box_frame.grid(row=5, column=1, sticky="ew", pady=(SP_4, SP_2))
        for i in (0, 2, 4, 6, 8):
            box_frame.columnconfigure(i, weight=1, uniform="keybox")

        self.ent_k1 = tk.Entry(box_frame, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k1.grid(row=0, column=0, sticky="ew", ipady=2)
        tk.Label(box_frame, text="-", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).grid(row=0, column=1, padx=SP_2)

        self.ent_k2 = tk.Entry(box_frame, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k2.grid(row=0, column=2, sticky="ew", ipady=2)
        tk.Label(box_frame, text="-", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).grid(row=0, column=3, padx=SP_2)

        self.ent_k3 = tk.Entry(box_frame, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k3.grid(row=0, column=4, sticky="ew", ipady=2)
        tk.Label(box_frame, text="-", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).grid(row=0, column=5, padx=SP_2)

        self.ent_k4 = tk.Entry(box_frame, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k4.grid(row=0, column=6, sticky="ew", ipady=2)
        tk.Label(box_frame, text="-", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_MODAL_CARD).grid(row=0, column=7, padx=SP_2)

        self.ent_k5 = tk.Entry(box_frame, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k5.grid(row=0, column=8, sticky="ew", ipady=2)

        for ent_k in (self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
            attach_focus_lifecycle(ent_k)

        # Smart Auto-Advance antar kotak serial saat mencapai 4 karakter
        def _make_key_handler(curr_ent, next_ent):
            def _handler(event):
                if event.keysym in ("BackSpace", "Delete", "Left", "Right", "Tab", "Shift_L", "Shift_R"):
                    return
                val = curr_ent.get().strip()
                if len(val) >= 4 and next_ent:
                    next_ent.focus_set()
            return _handler

        self.ent_k1.bind("<KeyRelease>", _make_key_handler(self.ent_k1, self.ent_k2))
        self.ent_k2.bind("<KeyRelease>", _make_key_handler(self.ent_k2, self.ent_k3))
        self.ent_k3.bind("<KeyRelease>", _make_key_handler(self.ent_k3, self.ent_k4))
        self.ent_k4.bind("<KeyRelease>", _make_key_handler(self.ent_k4, self.ent_k5))

        # Smart Paste: jika paste full format serial (misal MT02-0512-LN24-2242-410E), sebarkan ke 5 kotak
        def _handle_paste(event):
            try:
                clip = self.clipboard_get().strip().upper()
                parts = clip.split("-") if "-" in clip else (clip.split() if " " in clip else [])
                if len(parts) == 5:
                    for ent, p in zip((self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5), parts):
                        ent.delete(0, "end")
                        ent.insert(0, p.strip()[:4])
                    return "break"
            except Exception:
                pass

        for ent_k in (self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
            ent_k.bind("<Control-v>", _handle_paste)

        # Status Card Lisensi (Bawah Panel Kiri)
        self.status_card = tk.Frame(left_panel, bg=BG_SUCCESS, relief="solid", bd=1, padx=SP_10, pady=SP_6, highlightbackground=BORDER_DEFAULT)
        self.status_card.pack(fill="x", pady=(SP_6, 0))

        self.lbl_status = tk.Label(
            self.status_card, text="Memeriksa Status Lisensi...",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg=BG_SUCCESS, wraplength=380, justify="left"
        )
        self.lbl_status.pack(anchor="w")

        # --- PANEL KANAN: PETUNJUK & FORMAT WHATSAPP ---
        right_panel = tk.Frame(main_grid, bg=BG_MODAL_CARD)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(SP_10, 0))

        tk.Label(
            right_panel, text="💬 PETUNJUK KODE AKTIVASI",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_MODAL_CARD
        ).pack(anchor="w", pady=(0, SP_6))

        # Langkah-langkah Panduan Ringkas
        steps_grid = tk.Frame(right_panel, bg=BG_MODAL_CARD)
        steps_grid.pack(fill="x", pady=(0, SP_4))
        steps_grid.columnconfigure(0, weight=0, minsize=24)
        steps_grid.columnconfigure(1, weight=1)

        # Step 1
        tk.Label(steps_grid, text="[1]", font=(FONT_NAME, 7, "bold"), bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, padx=2, pady=1).grid(row=0, column=0, sticky="nw", pady=(0, SP_4))
        tk.Label(steps_grid, text="Lengkapi Nama & No. HP Anda pada form di sebelah kiri.", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, justify="left", wraplength=310).grid(row=0, column=1, sticky="w", padx=(SP_6, 0), pady=(0, SP_4))

        # Step 2
        tk.Label(steps_grid, text="[2]", font=(FONT_NAME, 7, "bold"), bg=COLOR_PRIMARY, fg=TEXT_ON_DARK, padx=2, pady=1).grid(row=1, column=0, sticky="nw", pady=(0, SP_4))
        tk.Label(steps_grid, text=f"Klik tombol di bawah untuk menyalin pesan ke WhatsApp ({DEVELOPER_PHONE}).", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, justify="left", wraplength=310).grid(row=1, column=1, sticky="w", padx=(SP_6, 0), pady=(0, SP_4))

        # Tombol Salin Format WhatsApp (Rata Lebar Kolom Kanan)
        btn_copy_all = create_btn_success(
            right_panel, text="📋 Salin Format Pesan WhatsApp", size="sm", command=self._copy_wa_message
        )
        btn_copy_all.pack(fill="x", pady=(SP_2, SP_6))

        # Box Preview Format Pesan
        code_box = tk.Frame(right_panel, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=SP_8, pady=SP_4)
        code_box.pack(fill="x", pady=(0, SP_6))

        tk.Label(code_box, text="Format Teks WhatsApp / SMS:", font=(FONT_NAME, 7, "bold"), fg=TEXT_PLACEHOLDER, bg=BG_INPUT_MUTED, anchor="w").pack(anchor="w")
        self.lbl_format_preview = tk.Label(
            code_box, text=f"Contoh: MT02 LIKIN 082243311441 {self.current_hwid} {datetime.now().strftime('%Y-%m-%d')}",
            font=(FONT_NAME, 7, "bold"), fg=COLOR_BLUE, bg=BG_INPUT_MUTED, anchor="w", wraplength=300, justify="left"
        )
        self.lbl_format_preview.pack(anchor="w", pady=(1, 0))

        # Step 3
        step3_grid = tk.Frame(right_panel, bg=BG_MODAL_CARD)
        step3_grid.pack(fill="x", pady=(0, SP_4))
        step3_grid.columnconfigure(0, weight=0, minsize=24)
        step3_grid.columnconfigure(1, weight=1)
        tk.Label(step3_grid, text="[3]", font=(FONT_NAME, 7, "bold"), bg=BG_MODAL_HEADER, fg=TEXT_ON_DARK, padx=2, pady=1).grid(row=0, column=0, sticky="nw")
        tk.Label(step3_grid, text="Masukkan 5 blok kode serial balasan Developer, lalu klik 'Aktifkan Sekarang'.", font=FONT_MICRO, fg=TEXT_SECONDARY, bg=BG_MODAL_CARD, justify="left", wraplength=310).grid(row=0, column=1, sticky="w", padx=(SP_6, 0))

        # Catatan Keamanan Hardware
        notes_card = tk.Frame(right_panel, bg=BG_WARNING_LIGHT, relief="solid", bd=1, padx=SP_8, pady=SP_4)
        notes_card.pack(fill="x", pady=(SP_4, 0))
        tk.Label(notes_card, text="CATATAN KEAMANAN HARDWARE:", font=(FONT_NAME, 7, "bold"), fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, anchor="w").pack(anchor="w")
        notes_text = "• Lisensi terikat unik pada Hardware ID komputer ini.\n• Masa Percobaan (Trial) berlaku 30 Hari sejak instalasi."
        tk.Label(notes_card, text=notes_text, font=FONT_MICRO, fg=COLOR_WARNING, bg=BG_WARNING_LIGHT, justify="left", anchor="w", wraplength=300).pack(anchor="w", pady=(2, 0))

        # Info Kontak Developer di Bawah Panel Kanan
        tk.Label(
            right_panel, text=f"No Developer: WA {DEVELOPER_PHONE} | {DEVELOPER_EMAIL}",
            font=FONT_MICRO, fg=TEXT_MUTED, bg=BG_MODAL_CARD
        ).pack(side="bottom", anchor="w", pady=(SP_4, 0))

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
                for ent, part in zip((self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5), parts):
                    ent.delete(0, "end")
                    ent.insert(0, part)

            self.status_card.configure(bg=BG_SUCCESS)
            self.lbl_status.configure(
                text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {serial}\n(Terkunci pada {self.current_hwid})",
                fg=COLOR_SUCCESS, bg=BG_SUCCESS
            )

            # Sembunyikan tombol aktivasi karena sudah aktif permanen, tampilkan status badge
            self.btn_activate.pack_forget()
            if hasattr(self, "lbl_badge_status"):
                self.lbl_badge_status.pack(side="left", padx=SP_4)
            self.btn_cancel.configure(text="✕ Tutup [Esc]")

            for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date,
                        self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
                ent.configure(state="readonly")
        elif lic["status"] == "EXPIRED":
            self.status_card.configure(bg=BG_ERROR)
            self.lbl_status.configure(
                text=f"🔴 STATUS: TRIAL TELAH HABIS (0 Hari)\nWajib Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi",
                fg=COLOR_RED, bg=BG_ERROR
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang")
            self.btn_cancel.configure(text="✕ Tutup / Keluar [Esc]")
        else:
            self.status_card.configure(bg=BG_WARNING_LIGHT)
            self.lbl_status.configure(
                text=f"🟡 STATUS: VERSI TRIAL (Sisa {lic['days_remaining']} Hari Percobaan)\n(Hardware ID: {self.current_hwid})",
                fg=COLOR_WARNING, bg=BG_WARNING_LIGHT
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang")
            self.btn_cancel.configure(text="✕ Batal [Esc]")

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
            server_sig = None
            try:
                from desktop.api_client import api_client
                res = api_client.activate_license(app_code, inst_date, u_name, phone, target_hwid, entered_key)
                if isinstance(res, dict) and res.get("status") == "ACTIVATED":
                    server_sig = res.get("signature")
            except Exception:
                pass

            saved = save_registry_activation(app_code, inst_date, u_name, phone, entered_key, hwid=target_hwid, signature=server_sig)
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
                self.close_modal()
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
                return
        self.close_modal()
