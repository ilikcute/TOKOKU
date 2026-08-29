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
    BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    TEXT_WHITE, TEXT_DARK, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    BG_INPUT_FIELD, BG_INPUT_MUTED, BG_SURFACE_CARD,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_PRIMARY, COLOR_BLUE, COLOR_GREEN, COLOR_WARNING, COLOR_RED,
    FONT_NAME, FONT_MONO, FONT_MONO_NAME, center_window,
    BG_MODAL_CANVAS, BG_MODAL_HEADER, BG_MODAL_CARD, attach_focus_lifecycle
)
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
        self.title("Aktivasi Lisensi Aplikasi - Hardware Locked Security")
        self.geometry("1060x610")
        self.minsize(980, 560)
        self.resizable(False, False)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        self.grab_set()

        self.is_mandatory = is_mandatory
        self.on_success = on_success_callback
        self.current_hwid = get_machine_hardware_id()

        self._build_ui()
        self._load_saved_data()

        center_window(self, 1060, 650, parent)

    def _build_ui(self):
        # 1. TOP HEADER BAR
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_gear = tk.Label(
            header, text="🔑", font=(FONT_NAME, 16),
            bg="#115e59", fg="#ffffff", width=2, height=1, relief="solid", bd=1
        )
        lbl_gear.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg=BG_MODAL_HEADER)
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Aktivasi Lisensi Aplikasi (Hardware Locked)",
            font=(FONT_NAME, 15, "bold"), fg="#ffffff", bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Sistem Keamanan & Registrasi Lisensi Terikat Hardware ID Komputer Fisik",
            font=(FONT_NAME, 8), fg="#ccfbf1", bg=BG_MODAL_HEADER
        ).pack(anchor="w")

        # 2. MAIN BODY CONTAINER (2 EQUAL-HEIGHT CARDS)
        body = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=16, pady=12)
        body.pack(fill="both", expand=True)

        # --- LEFT CARD: FORM REGISTRASI & SERIAL (WIDTH ~470PX) ---
        left_card = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=16, pady=14, width=470, highlightbackground=BORDER_DEFAULT)
        left_card.pack(side="left", fill="both", padx=(0, 12))
        left_card.pack_propagate(False)

        tk.Label(
            left_card, text="FORM REGISTRASI LISENSI",
            font=(FONT_NAME, 9, "bold"), fg=BG_SIDEBAR_TEAL, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(0, 8))

        form_grid = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        form_grid.pack(fill="x", pady=(0, 6))
        form_grid.columnconfigure(0, weight=0, minsize=140)
        form_grid.columnconfigure(1, weight=1)

        # Row 0: Kode Aplikasi
        tk.Label(form_grid, text="Kode Aplikasi", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=0, column=0, sticky="w", pady=3)
        self.ent_app_code = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_app_code.grid(row=0, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_app_code.insert(0, "MT02")
        attach_focus_lifecycle(self.ent_app_code)

        # Row 1: Nama Pengguna
        tk.Label(form_grid, text="Nama Pengguna", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_user_name = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_user_name.grid(row=1, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_user_name.insert(0, "LIKIN")
        attach_focus_lifecycle(self.ent_user_name)

        # Row 2: Nomor Telepon
        tk.Label(form_grid, text="Nomor Telepon", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=2, column=0, sticky="w", pady=3)
        self.ent_phone = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_phone.grid(row=2, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_phone.insert(0, "082243311441")
        attach_focus_lifecycle(self.ent_phone)

        # Row 3: Hardware ID
        tk.Label(form_grid, text="Hardware ID (HWID)", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=3, column=0, sticky="w", pady=3)
        
        hw_box = tk.Frame(form_grid, bg=BG_SURFACE_CARD)
        hw_box.grid(row=3, column=1, sticky="ew", pady=3)
        hw_box.columnconfigure(0, weight=1)

        self.ent_hwid = tk.Entry(hw_box, font=(FONT_NAME, 9, "bold"), bg="#e0f2fe", fg=COLOR_BLUE, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_hwid.grid(row=0, column=0, sticky="ew", padx=(0, 6), ipady=3)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")

        btn_copy_hw = create_btn_outline(
            hw_box, text="Salin", size="sm", command=self._copy_hwid
        )
        btn_copy_hw.grid(row=0, column=1, sticky="e", ipady=1)

        # Row 4: Tanggal Instal
        tk.Label(form_grid, text="Tanggal Instal", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=4, column=0, sticky="w", pady=3)
        self.ent_install_date = tk.Entry(form_grid, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_install_date.grid(row=4, column=1, sticky="ew", pady=3, ipady=3)
        self.ent_install_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        attach_focus_lifecycle(self.ent_install_date)

        # Row 5: Kode Aktivasi (5 Kolom Kotak Input)
        tk.Label(form_grid, text="Kode Aktivasi", font=(FONT_NAME, 8, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w").grid(row=5, column=0, sticky="w", pady=(6, 3))
        
        box_frame = tk.Frame(form_grid, bg=BG_SURFACE_CARD)
        box_frame.grid(row=5, column=1, sticky="ew", pady=(6, 3))
        for i in range(5):
            box_frame.columnconfigure(i, weight=1, uniform="keybox")

        self.ent_k1 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k1.grid(row=0, column=0, sticky="ew", padx=(0, 2), ipady=3)
        self.ent_k2 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k2.grid(row=0, column=1, sticky="ew", padx=2, ipady=3)
        self.ent_k3 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k3.grid(row=0, column=2, sticky="ew", padx=2, ipady=3)
        self.ent_k4 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k4.grid(row=0, column=3, sticky="ew", padx=2, ipady=3)
        self.ent_k5 = tk.Entry(box_frame, font=(FONT_NAME, 9, "bold"), bg=BG_INPUT_FIELD, fg=TEXT_PRIMARY, justify="center", relief="solid", bd=1, highlightthickness=1, highlightcolor=BORDER_FOCUS, highlightbackground=BORDER_DEFAULT)
        self.ent_k5.grid(row=0, column=4, sticky="ew", padx=(2, 0), ipady=3)

        for ent_k in (self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
            attach_focus_lifecycle(ent_k)

        # Action Buttons Row: Aktifasi & Keluar
        btn_bar = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        btn_bar.pack(fill="x", pady=(10, 8))
        btn_bar.columnconfigure(0, weight=1, uniform="act_btn")
        btn_bar.columnconfigure(1, weight=1, uniform="act_btn")

        self.btn_activate = create_btn_success(
            btn_bar, text="🔑 Aktifkan Sekarang", size="md", command=self._do_activate
        )
        self.btn_activate.grid(row=0, column=0, sticky="ew", padx=(0, 4))

        self.btn_cancel = create_btn_secondary(
            btn_bar, text="✕ Tutup / Keluar", size="md", command=self._on_close_dialog
        )
        self.btn_cancel.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        # Status Card (Bawah Kiri)
        self.status_card = tk.Frame(left_card, bg="#f0fdf4", relief="solid", bd=1, padx=10, pady=8, highlightbackground=BORDER_DEFAULT)
        self.status_card.pack(fill="x", side="bottom")

        self.lbl_status = tk.Label(
            self.status_card, text="Memeriksa Status Lisensi...",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_GREEN, bg="#f0fdf4", wraplength=420, justify="left"
        )
        self.lbl_status.pack(anchor="w")

        # --- RIGHT CARD: PETUNJUK & FORMAT WHATSAPP (EXPANDED) ---
        right_card = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1, padx=18, pady=14, highlightbackground=BORDER_DEFAULT)
        right_card.pack(side="right", fill="both", expand=True)

        tk.Label(
            right_card, text="PETUNJUK CARA MEMINTA KODE AKTIVASI",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        ).pack(fill="x", pady=(0, 8))

        # Steps Grid (Clean vertical layout with full wraplength)
        steps_grid = tk.Frame(right_card, bg=BG_SURFACE_CARD)
        steps_grid.pack(fill="x", pady=(0, 4))
        steps_grid.columnconfigure(0, weight=0, minsize=28)
        steps_grid.columnconfigure(1, weight=1)

        # Step 1
        tk.Label(
            steps_grid, text="[1]", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_PRIMARY, fg="#ffffff", padx=4, pady=1
        ).grid(row=0, column=0, sticky="nw", pady=(0, 6))

        tk.Label(
            steps_grid, text="Lengkapi Nama Pengguna & Nomor Telepon Anda pada form di sebelah kiri.",
            font=(FONT_NAME, 8), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=0, column=1, sticky="w", padx=(8, 0), pady=(0, 6))

        # Step 2
        tk.Label(
            steps_grid, text="[2]", font=(FONT_NAME, 8, "bold"),
            bg=COLOR_PRIMARY, fg="#ffffff", padx=4, pady=1
        ).grid(row=1, column=0, sticky="nw", pady=(0, 6))

        tk.Label(
            steps_grid, text=f"Klik tombol di bawah untuk menyalin pesan otomatis, lalu kirim ke WhatsApp Developer ({DEVELOPER_PHONE}).",
            font=(FONT_NAME, 8), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, justify="left", wraplength=440
        ).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(0, 6))

        # 1-Click Copy WhatsApp Message Button
        btn_copy_all = create_btn_success(
            right_card, text="📋 [ SALIN FORMAT PESAN WHATSAPP OTOMATIS ]", size="md", command=self._copy_wa_message
        )
        btn_copy_all.pack(fill="x", pady=(0, 6))

        # Code Format Box
        code_box = tk.Frame(right_card, bg="#f8fafc", relief="solid", bd=1, padx=10, pady=6)
        code_box.pack(fill="x", pady=(0, 6))

        tk.Label(
            code_box, text="Format Teks WhatsApp / SMS:",
            font=(FONT_NAME, 7, "bold"), fg="#64748b", bg="#f8fafc", anchor="w"
        ).pack(anchor="w")

        self.lbl_format_preview = tk.Label(
            code_box, text=f"Contoh: MT02 LIKIN 082243311441 {self.current_hwid} {datetime.now().strftime('%Y-%m-%d')}",
            font=(FONT_NAME, 8, "bold"), fg="#0284c7", bg="#f8fafc", anchor="w", wraplength=440, justify="left"
        )
        self.lbl_format_preview.pack(anchor="w", pady=(2, 0))

        # Step 3
        step3_grid = tk.Frame(right_card, bg="#ffffff")
        step3_grid.pack(fill="x", pady=(0, 6))
        step3_grid.columnconfigure(0, weight=0, minsize=28)
        step3_grid.columnconfigure(1, weight=1)

        tk.Label(
            step3_grid, text="[3]", font=(FONT_NAME, 8, "bold"),
            bg="#004d40", fg="#ffffff", padx=4, pady=1
        ).grid(row=0, column=0, sticky="nw")

        tk.Label(
            step3_grid, text="Masukkan 5 blok Kode Serial balasan dari Developer ke kotak Kode Aktivasi, lalu klik tombol 'Aktifkan Sekarang'.",
            font=(FONT_NAME, 8), fg="#1e293b", bg="#ffffff", justify="left", wraplength=440
        ).grid(row=0, column=1, sticky="w", padx=(8, 0))

        # Hardware Notes Card
        notes_card = tk.Frame(right_card, bg="#fffbeb", relief="solid", bd=1, padx=10, pady=8)
        notes_card.pack(fill="x", pady=(4, 8))

        tk.Label(
            notes_card, text="CATATAN KEAMANAN HARDWARE:",
            font=(FONT_NAME, 8, "bold"), fg="#b45309", bg="#fffbeb", anchor="w"
        ).pack(anchor="w")

        notes_text = (
            "• Serial Lisensi terikat unik pada Hardware ID fisik komputer ini.\n"
            "• Masa Percobaan (Trial) berlaku 30 Hari sejak instalasi pertama.\n"
            "• Jika Windows diinstall ulang pada PC yang sama, lisensi dapat diaktifkan kembali tanpa biaya tambahan dengan syarat dan ketentuan konfirmasi ke Developer sebelum install ulang."
        )
        tk.Label(
            notes_card, text=notes_text,
            font=(FONT_NAME, 8), fg="#92400e", bg="#fffbeb", justify="left", anchor="w", wraplength=440
        ).pack(anchor="w", pady=(3, 0))

        # Bottom Developer Contact Box
        contact_frame = tk.Frame(right_card, bg="#f1f5f9", relief="solid", bd=1, padx=8, pady=5)
        contact_frame.pack(side="bottom", fill="x")

        tk.Label(
            contact_frame, text=f"Bantuan Developer : Telp/WA: {DEVELOPER_PHONE} | Email: {DEVELOPER_EMAIL}",
            font=(FONT_NAME, 8, "bold"), fg="#0f766e", bg="#f1f5f9"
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

            self.status_card.configure(bg="#f0fdf4")
            self.lbl_status.configure(
                text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {serial}\n(Terkunci pada {self.current_hwid})",
                fg="#15803d", bg="#f0fdf4"
            )
            
            # Kunci Tombol Aktivasi dan Input Field jika sudah teraktivasi permanen
            self.btn_activate.configure(
                state="disabled", text="✓ Teraktivasi",
                bg="#cbd5e1", fg="#64748b", relief="flat", cursor="arrow"
            )
            for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date, self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5):
                ent.configure(state="readonly")
        elif lic["status"] == "EXPIRED":
            self.status_card.configure(bg="#fee2e2")
            self.lbl_status.configure(
                text=f"🔴 STATUS: TRIAL TELAH HABIS (0 Hari)\nWajib Hubungi Developer {DEVELOPER_PHONE} untuk Aktivasi",
                fg="#991b1b", bg="#fee2e2"
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang", bg="#059669", fg="#ffffff", relief="flat", cursor="hand2")
        else:
            self.status_card.configure(bg="#fef3c7")
            self.lbl_status.configure(
                text=f"🟡 STATUS: VERSI TRIAL (Sisa {lic['days_remaining']} Hari Percobaan)\n(Hardware ID: {self.current_hwid})",
                fg="#b45309", bg="#fef3c7"
            )
            self.btn_activate.configure(state="normal", text="🛡️ Aktifkan Sekarang", bg="#059669", fg="#ffffff", relief="flat", cursor="hand2")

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

                self.status_card.configure(bg="#f0fdf4")
                self.lbl_status.configure(
                    text=f"🟢 STATUS: LISENSI PERMANEN AKTIF\nSerial: {entered_key}\n(Terkunci pada {self.current_hwid})",
                    fg="#15803d", bg="#f0fdf4"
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
