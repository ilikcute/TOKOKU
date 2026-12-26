import json
import logging
import os
import platform
import re
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

from desktop.design_system import auto_wrap_label
from desktop.locale_id import MONTHS_ID, MONTHS_SHORT_ID, format_date_id
from desktop.spacing import (
    SP_0,
    SP_4,
    SP_8,
    SP_12,
    SP_16,
    SP_32,
)
from desktop.styles import (
    BG_ERROR,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CARD,
    BG_SUCCESS,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    FONT_CAPTION,
    FONT_LABEL,
    FONT_MONO,
    FONT_MONO_BOLD,
    FONT_REGULAR,
    FONT_SMALL,
    FONT_SUBTITLE,
    TEXT_ERROR,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TEXT_SUCCESS,
    TEXT_WARNING,
    scale_dpi,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import StandardModal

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

logger = logging.getLogger(__name__)

_MONTH_NAME_TO_NUM = {}
for _mapping in (MONTHS_SHORT_ID, MONTHS_ID):
    for _num, _name in _mapping.items():
        _MONTH_NAME_TO_NUM[_name.lower()] = _num


def _format_install_date_display(raw: str) -> str:
    """Format tanggal instalasi ISO ('2026-08-29') ke format Indonesia ('29 Agu 2026')."""
    if hasattr(raw, "year") and hasattr(raw, "month") and hasattr(raw, "day"):
        return format_date_id(raw, short_month=True)
    text = str(raw or "").strip()
    if not text:
        return ""
    m_iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m_iso:
        try:
            dt = datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
            return format_date_id(dt, short_month=True)
        except ValueError:
            return text
    return text


def _parse_install_date_iso(raw: str) -> str:
    """Konversi tanggal tampilan ('29 Agu 2026' / '29 Agustus 2026') kembali ke ISO ('2026-08-29')."""
    text = str(raw or "").strip()
    if not text:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    m_id = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text)
    if m_id:
        month_num = _MONTH_NAME_TO_NUM.get(m_id.group(2).lower())
        if month_num:
            try:
                dt = datetime(int(m_id.group(3)), month_num, int(m_id.group(1)))
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                return text
    return text


class ActivationDialog(StandardModal):
    """
    StandardModal: Dialog Aktivasi Lisensi (Hardware-Locked Security).
    - Tanpa pita header & subjudul (judul cukup sekali di title bar)
    - Dua tampilan menurut status:
      1. ACTIVATED: ringkasan saja
      2. Belum aktif (TRIAL / EXPIRED): form satu kolom dengan tombol "Aktifkan Sekarang" selalu terlihat
    """

    def __init__(self, parent, is_mandatory=False, on_success_callback=None):
        self.is_mandatory = is_mandatory
        self.on_success = on_success_callback
        self.current_hwid = get_machine_hardware_id()
        self._license_info = check_license_status()
        self._wrapped_labels = []
        self._secondary_wraps = []
        self.btn_activate = None

        is_activated = self._license_info.get("status") == "ACTIVATED"
        if is_activated:
            w, h, min_w, min_h = 520, 380, 440, 300
        else:
            w, h, min_w, min_h = 560, 620, 460, 420

        super().__init__(
            parent,
            title="Aktivasi Lisensi",
            width=w,
            height=h,
            icon_symbol="",
            subtitle=None,
            resizable=True,
            scrollable=True,
            min_width=min_w,
            min_height=min_h,
            show_header=False,
        )

        # Ganti tombol cancel bawaan StandardModal (relief solid hitam di Windows) dengan gaya secondary #6B7280
        self.btn_cancel.destroy()

        if is_activated:
            self._build_activated_ui(self._license_info)
        else:
            self._build_activation_form_ui(self._license_info)

    def _bind_control_focus(self, entry_widget):
        def _on_in(_e):
            entry_widget.configure(
                highlightthickness=2,
                highlightbackground=BORDER_FOCUS,
                highlightcolor=BORDER_FOCUS,
            )

        def _on_out(_e):
            entry_widget.configure(
                highlightthickness=1,
                highlightbackground=BORDER_CONTROL,
                highlightcolor=BORDER_FOCUS,
            )

        entry_widget.bind("<FocusIn>", _on_in, add="+")
        entry_widget.bind("<FocusOut>", _on_out, add="+")

    def _create_entry(self, parent, *, font=FONT_REGULAR, readonly=False, height=40, justify="left"):
        wrap = tk.Frame(parent, height=scale_dpi(height), bg=BG_MODAL_CARD)
        wrap.pack_propagate(False)
        bg = BG_INPUT_MUTED if readonly else BG_INPUT_FIELD
        ent = tk.Entry(
            wrap,
            font=font,
            bg=bg,
            readonlybackground=BG_INPUT_MUTED,
            fg=TEXT_PRIMARY,
            justify=justify,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_FOCUS,
        )
        ent.pack(fill="both", expand=True)
        self._bind_control_focus(ent)
        if readonly:
            ent.configure(state="readonly")
        return wrap, ent

    def _create_secondary_button(self, parent, text, command, size="sm"):
        wrap, btn = create_bordered_button(
            parent, text=text, command=command, variant="secondary", size=size, border_color=BORDER_CONTROL
        )
        self._secondary_wraps.append(wrap)
        return wrap, btn

    def _wrap_text(self, label, container=None, margin=SP_16):
        auto_wrap_label(label, margin=margin, min_width=120)
        target = container or label.master or self.card_container

        def _sync(_event=None):
            try:
                if not label.winfo_exists():
                    return
                cw = target.winfo_width()
                if cw <= 1:
                    cw = self.card_container.winfo_width()
                if cw > 120:
                    try:
                        pad = int(target.cget("padx")) or 0
                    except Exception:
                        pad = 0
                    try:
                        hl = int(target.cget("highlightthickness")) or 0
                    except Exception:
                        hl = 0
                    avail = max(120, cw - 2 * (pad + hl) - margin)
                    label.configure(wraplength=avail)
            except Exception:
                pass

        label.bind("<Map>", _sync, add="+")
        target.bind("<Configure>", _sync, add="+")
        self.card_container.bind("<Configure>", _sync, add="+")
        self._wrapped_labels.append(label)
        return label

    def _build_activated_ui(self, lic):
        self._cancel_wrap, self.btn_cancel = self._create_secondary_button(
            self.bottom_bar, text="Tutup [Esc]", command=self._on_close_dialog, size="md"
        )
        self._cancel_wrap.pack(side="left")

        body = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_16)
        body.pack(fill="both", expand=True)

        status_box = tk.Frame(
            body,
            bg=BG_SUCCESS,
            padx=SP_12,
            pady=SP_8,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        status_box.pack(fill="x", pady=(SP_0, SP_16))
        lbl_title = tk.Label(
            status_box,
            text="[✓] Lisensi Permanen Aktif",
            font=FONT_LABEL,
            fg=TEXT_SUCCESS,
            bg=BG_SUCCESS,
            anchor="w",
            justify="left",
        )
        lbl_title.pack(fill="x", anchor="w")
        self._wrap_text(lbl_title, container=status_box, margin=SP_8)

        lbl_desc = tk.Label(
            status_box,
            text="Aplikasi terdaftar dan terkunci pada Hardware ID komputer ini.",
            font=FONT_SMALL,
            fg=TEXT_SUCCESS,
            bg=BG_SUCCESS,
            anchor="w",
            justify="left",
        )
        lbl_desc.pack(fill="x", anchor="w", pady=(SP_4, SP_0))
        self._wrap_text(lbl_desc, container=status_box, margin=SP_8)

        tk.Label(
            body,
            text="Ringkasan Lisensi",
            font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        grid = tk.Frame(body, bg=BG_MODAL_CARD)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=0, minsize=scale_dpi(130))
        grid.columnconfigure(1, weight=1)

        rows = [
            ("Kode Aplikasi", lic.get("app_code", "MT02"), FONT_REGULAR, False),
            ("Nama Pengguna", lic.get("user_name", "-") or "-", FONT_REGULAR, False),
            ("Nomor Telepon", lic.get("phone", "-") or "-", FONT_REGULAR, False),
            ("Hardware ID", self.current_hwid, FONT_MONO_BOLD, True),
            ("Tanggal Instal", _format_install_date_display(lic.get("install_date", "")) or "-", FONT_REGULAR, False),
            ("Serial Lisensi", lic.get("serial", "-") or "-", FONT_MONO_BOLD, False),
        ]
        for idx, (label_text, val_text, val_font, with_copy) in enumerate(rows):
            tk.Label(
                grid,
                text=label_text,
                font=FONT_SMALL,
                fg=TEXT_SECONDARY,
                bg=BG_MODAL_CARD,
                anchor="w",
            ).grid(row=idx, column=0, sticky="w", pady=SP_4, padx=(SP_0, SP_8))

            if with_copy:
                val_row = tk.Frame(grid, bg=BG_MODAL_CARD)
                val_row.grid(row=idx, column=1, sticky="ew", pady=SP_4)
                val_row.columnconfigure(0, weight=1)
                lbl_val = tk.Label(
                    val_row,
                    text=val_text,
                    font=val_font,
                    fg=TEXT_PRIMARY,
                    bg=BG_MODAL_CARD,
                    anchor="w",
                    justify="left",
                )
                lbl_val.grid(row=0, column=0, sticky="w")
                self._wrap_text(lbl_val, container=val_row, margin=scale_dpi(72))
                copy_wrap, _ = self._create_secondary_button(
                    val_row, text="Salin", command=self._copy_hwid, size="sm"
                )
                copy_wrap.grid(row=0, column=1, sticky="e", padx=(SP_8, SP_0))
            else:
                lbl_val = tk.Label(
                    grid,
                    text=val_text,
                    font=val_font,
                    fg=TEXT_PRIMARY,
                    bg=BG_MODAL_CARD,
                    anchor="w",
                    justify="left",
                )
                lbl_val.grid(row=idx, column=1, sticky="ew", pady=SP_4)
                self._wrap_text(lbl_val, container=grid, margin=scale_dpi(150))

    def _build_activation_form_ui(self, lic):
        status = lic.get("status", "TRIAL")
        is_expired = status == "EXPIRED"

        # Footer sticky: sekunder di kiri, satu-satunya primary di kanan
        cancel_text = "Tutup / Keluar [Esc]" if is_expired else "Batal [Esc]"
        self._cancel_wrap, self.btn_cancel = self._create_secondary_button(
            self.bottom_bar, text=cancel_text, command=self._on_close_dialog, size="md"
        )
        self._cancel_wrap.pack(side="left")

        self.btn_activate = create_btn_primary(
            self.bottom_bar, text="Aktifkan Sekarang", size="md", command=self._do_activate
        )
        self.btn_activate.pack(side="right")

        # Konten 1 kolom penuh
        body = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_16)
        body.pack(fill="both", expand=True)

        # Banner status semantik
        status_bg = BG_ERROR if is_expired else BG_WARNING
        status_fg = TEXT_ERROR if is_expired else TEXT_WARNING
        if is_expired:
            status_text = (
                f"[!] Masa Percobaan Berakhir (0 Hari)\n"
                f"Hubungi Developer {DEVELOPER_PHONE} untuk aktivasi."
            )
        else:
            days = lic.get("days_remaining", 0)
            status_text = (
                f"[!] Masa Percobaan — Sisa {days} Hari\n"
                f"Hardware ID: {self.current_hwid}"
            )

        self.status_card = tk.Frame(
            body,
            bg=status_bg,
            padx=SP_12,
            pady=SP_8,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.status_card.pack(fill="x", pady=(SP_0, SP_16))
        self.lbl_status = tk.Label(
            self.status_card,
            text=status_text,
            font=FONT_LABEL,
            fg=status_fg,
            bg=status_bg,
            anchor="w",
            justify="left",
        )
        self.lbl_status.pack(fill="x", anchor="w")
        self._wrap_text(self.lbl_status, container=self.status_card, margin=SP_8)

        # Seksi 1: Data Registrasi Lisensi (1 kolom)
        tk.Label(
            body,
            text="Data Registrasi Lisensi",
            font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        def _add_field(label_text, default_val=""):
            tk.Label(
                body,
                text=label_text,
                font=FONT_LABEL,
                fg=TEXT_PRIMARY,
                bg=BG_MODAL_CARD,
                anchor="w",
            ).pack(fill="x", pady=(SP_0, SP_4))
            wrap, ent = self._create_entry(body, font=FONT_REGULAR, height=40)
            wrap.pack(fill="x", pady=(SP_0, SP_12))
            if default_val:
                ent.insert(0, default_val)
            return ent

        self.ent_app_code = _add_field("Kode Aplikasi", "MT02")
        self.ent_user_name = _add_field("Nama Pengguna", "LIKIN")
        self.ent_phone = _add_field("Nomor Telepon", "082243311441")

        # Hardware ID + tombol Salin
        tk.Label(
            body,
            text="Hardware ID (HWID)",
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))
        hw_row = tk.Frame(body, bg=BG_MODAL_CARD)
        hw_row.pack(fill="x", pady=(SP_0, SP_12))
        hw_row.columnconfigure(0, weight=1)

        hw_wrap, self.ent_hwid = self._create_entry(hw_row, font=FONT_MONO, readonly=False, height=40)
        self.ent_hwid.configure(bg=BG_INPUT_MUTED, readonlybackground=BG_INPUT_MUTED)
        self.ent_hwid.insert(0, self.current_hwid)
        self.ent_hwid.configure(state="readonly")
        hw_wrap.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))

        copy_wrap, _ = self._create_secondary_button(
            hw_row, text="Salin", command=self._copy_hwid, size="md"
        )
        copy_wrap.grid(row=0, column=1, sticky="e")

        default_date_display = _format_install_date_display(datetime.now().strftime("%Y-%m-%d"))
        self.ent_install_date = _add_field("Tanggal Instal", default_date_display)

        # Pemisah tipis
        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_4, SP_16))

        # Seksi 2: Petunjuk Kode Aktivasi
        tk.Label(
            body,
            text="Petunjuk Kode Aktivasi",
            font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        steps = (
            "1. Lengkapi Nama Pengguna dan Nomor Telepon pada form di atas.",
            f"2. Klik tombol di bawah untuk menyalin pesan ke WhatsApp ({DEVELOPER_PHONE}).",
            "3. Masukkan 5 blok kode serial balasan Developer, lalu klik 'Aktifkan Sekarang'.",
        )
        for step_text in steps:
            lbl_step = tk.Label(
                body,
                text=step_text,
                font=FONT_SMALL,
                fg=TEXT_SECONDARY,
                bg=BG_MODAL_CARD,
                anchor="w",
                justify="left",
            )
            lbl_step.pack(fill="x", anchor="w", pady=(SP_0, SP_4))
            self._wrap_text(lbl_step, container=body, margin=SP_32)

        # Pratinjau format pesan WA
        preview_box = tk.Frame(
            body,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_8,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        preview_box.pack(fill="x", pady=(SP_8, SP_8))
        tk.Label(
            preview_box,
            text="Format Pesan WhatsApp:",
            font=FONT_CAPTION,
            fg=TEXT_SECONDARY,
            bg=BG_INPUT_MUTED,
            anchor="w",
        ).pack(fill="x", anchor="w")
        self.lbl_format_preview = tk.Label(
            preview_box,
            text=self._build_wa_message(),
            font=FONT_MONO,
            fg=TEXT_PRIMARY,
            bg=BG_INPUT_MUTED,
            anchor="w",
            justify="left",
        )
        self.lbl_format_preview.pack(fill="x", anchor="w", pady=(SP_4, SP_0))
        self._wrap_text(self.lbl_format_preview, container=preview_box, margin=SP_8)

        # Tombol bantu — seluruhnya gaya secondary bertopi #6B7280 (bukan primary/success, tanpa emoji)
        wa_wrap, _ = self._create_secondary_button(
            body, text="Salin Format Pesan WhatsApp", command=self._copy_wa_message, size="md"
        )
        wa_wrap.pack(fill="x", pady=(SP_0, SP_8))

        helper_row = tk.Frame(body, bg=BG_MODAL_CARD)
        helper_row.pack(fill="x", pady=(SP_0, SP_12))
        helper_row.columnconfigure(0, weight=1, uniform="helper")
        helper_row.columnconfigure(1, weight=1, uniform="helper")

        paste_wrap, _ = self._create_secondary_button(
            helper_row, text="Tempel Format WA", command=self._paste_wa_or_sig, size="md"
        )
        paste_wrap.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_4))

        import_wrap, _ = self._create_secondary_button(
            helper_row, text="Impor tokoku.lic", command=self._import_license_file, size="md"
        )
        import_wrap.grid(row=0, column=1, sticky="ew", padx=(SP_4, SP_0))

        # Pemisah tipis
        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_4, SP_16))

        # Seksi 3: Kode Aktivasi & Tanda Tangan Digital
        tk.Label(
            body,
            text="Kode Aktivasi & Tanda Tangan Digital",
            font=FONT_SUBTITLE,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            body,
            text="Kode Aktivasi",
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))

        box_frame = tk.Frame(body, bg=BG_MODAL_CARD)
        box_frame.pack(fill="x", pady=(SP_0, SP_12))
        self.key_entries = []
        for i in range(5):
            box_frame.columnconfigure(i * 2, weight=1, uniform="keybox")
            k_wrap, ent = self._create_entry(box_frame, font=FONT_MONO_BOLD, height=40, justify="center")
            k_wrap.grid(row=0, column=i * 2, sticky="ew")
            self.key_entries.append(ent)
            if i < 4:
                tk.Label(
                    box_frame, text="-", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_MODAL_CARD
                ).grid(row=0, column=i * 2 + 1, padx=SP_4)
        self.ent_k1, self.ent_k2, self.ent_k3, self.ent_k4, self.ent_k5 = self.key_entries

        # Smart Auto-Advance antar kotak serial saat 4 karakter
        def _make_key_handler(curr, next_e):
            return lambda e: next_e.focus_set() if len(curr.get().strip()) >= 4 and e.keysym not in ("BackSpace", "Delete", "Left", "Right", "Tab", "Shift_L", "Shift_R") else None

        for c, n in zip(self.key_entries[:-1], self.key_entries[1:]):
            c.bind("<KeyRelease>", _make_key_handler(c, n))

        # Smart Paste untuk serial berformat dash/spasi
        def _handle_paste(_event):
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

        tk.Label(
            body,
            text="Digital Signature",
            font=FONT_LABEL,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CARD,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_4))
        sig_wrap, self.ent_signature = self._create_entry(body, font=FONT_MONO, height=40)
        sig_wrap.pack(fill="x", pady=(SP_0, SP_12))

        # Catatan Keamanan Hardware
        notes_card = tk.Frame(
            body,
            bg=BG_WARNING,
            padx=SP_12,
            pady=SP_8,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        notes_card.pack(fill="x", pady=(SP_0, SP_8))
        tk.Label(
            notes_card,
            text="Catatan Keamanan Hardware",
            font=FONT_LABEL,
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            anchor="w",
        ).pack(fill="x", anchor="w")
        lbl_notes = tk.Label(
            notes_card,
            text=(
                "• Lisensi terikat unik pada Hardware ID komputer ini.\n"
                "• Masa percobaan (trial) berlaku 30 hari sejak instalasi."
            ),
            font=FONT_SMALL,
            fg=TEXT_WARNING,
            bg=BG_WARNING,
            anchor="w",
            justify="left",
        )
        lbl_notes.pack(fill="x", anchor="w", pady=(SP_4, SP_0))
        self._wrap_text(lbl_notes, container=notes_card, margin=SP_8)

        lbl_dev = tk.Label(
            body,
            text=f"Kontak Developer: WhatsApp {DEVELOPER_PHONE} | {DEVELOPER_EMAIL}",
            font=FONT_SMALL,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CARD,
            anchor="w",
            justify="left",
        )
        lbl_dev.pack(fill="x", anchor="w", pady=(SP_4, SP_0))
        self._wrap_text(lbl_dev, container=body, margin=SP_16)

        # Update pratinjau WA otomatis saat input berubah
        for ent in (self.ent_app_code, self.ent_user_name, self.ent_phone, self.ent_install_date):
            ent.bind("<KeyRelease>", lambda _e: self._refresh_wa_preview(), add="+")

        # Auto-load jika ada file lisensi di folder instalasi (tokoku.lic / toko.lic)
        self._load_backup_into_form()
        self._refresh_wa_preview()

    def _build_wa_message(self) -> str:
        app_code = self.ent_app_code.get().strip() or "MT02"
        u_name = self.ent_user_name.get().strip().replace(" ", "") or "USER"
        phone = self.ent_phone.get().strip().replace(" ", "") or "08123456789"
        inst_raw = self.ent_install_date.get().strip()
        inst_date = _parse_install_date_iso(inst_raw) or datetime.now().strftime("%Y-%m-%d")
        return f"{app_code} {u_name} {phone} {self.current_hwid} {inst_date}"

    def _refresh_wa_preview(self):
        if hasattr(self, "lbl_format_preview") and self.lbl_format_preview.winfo_exists():
            self.lbl_format_preview.configure(text=self._build_wa_message())

    def _load_backup_into_form(self):
        backup = read_license_backup()
        if not backup:
            return
        b_code = backup.get("app_code", "MT02")
        b_user = backup.get("user_name", "")
        b_phone = backup.get("phone", "")
        b_date = backup.get("install_date", "")
        b_ser = backup.get("serial", "")
        b_sig = backup.get("signature", "")

        if b_user:
            self.ent_user_name.delete(0, "end")
            self.ent_user_name.insert(0, b_user)
        if b_phone:
            self.ent_phone.delete(0, "end")
            self.ent_phone.insert(0, b_phone)
        if b_date:
            self.ent_install_date.delete(0, "end")
            self.ent_install_date.insert(0, _format_install_date_display(b_date))
        if b_code:
            self.ent_app_code.delete(0, "end")
            self.ent_app_code.insert(0, b_code)
        if b_ser and len(b_ser.split("-")) == 5:
            for ent, part in zip(self.key_entries, b_ser.split("-")):
                ent.delete(0, "end")
                ent.insert(0, part)
        if b_sig and hasattr(self, "ent_signature"):
            self.ent_signature.delete(0, "end")
            self.ent_signature.insert(0, b_sig)

    def _copy_hwid(self):
        self.clipboard_clear()
        self.clipboard_append(self.current_hwid)
        messagebox.showinfo("Tersalin", f"Hardware ID '{self.current_hwid}' berhasil disalin ke clipboard!", parent=self)

    def _copy_wa_message(self):
        msg = self._build_wa_message()
        self.clipboard_clear()
        self.clipboard_append(msg)
        messagebox.showinfo(
            "Pesan WhatsApp Tersalin",
            f"Format Pesan Berhasil Disalin ke Clipboard:\n\n{msg}\n\nSilakan buka WhatsApp/SMS dan Paste (Tempel) ke nomor Developer: {DEVELOPER_PHONE}",
            parent=self,
        )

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
            self.ent_install_date.insert(0, _format_install_date_display(m_date.group(1).strip()))

        self._refresh_wa_preview()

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
            filetypes=[("TOKOKU License File", "*.lic;*.json;*.dat"), ("Semua File", "*.*")],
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
                self.ent_install_date.insert(0, _format_install_date_display(inst_date))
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

            if hasattr(self, "lbl_format_preview"):
                self._refresh_wa_preview()

            self._do_activate()
        except Exception as e:
            messagebox.showerror("Gagal Membaca File", f"Gagal membaca file lisensi:\n{e}", parent=self)

    def _do_activate(self):
        app_code = self.ent_app_code.get().strip()
        u_name = self.ent_user_name.get().strip()
        phone = self.ent_phone.get().strip()
        inst_date = _parse_install_date_iso(self.ent_install_date.get().strip())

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

                saved = save_registry_activation(
                    app_code, inst_date, u_name, phone, entered_key, hwid=target_hwid, signature=sig_val
                )
                if saved:
                    try:
                        from desktop.telegram_notifier import send_activation_notification

                        send_activation_notification(
                            store_name=u_name,
                            hardware_id=self.current_hwid,
                            hostname=platform.node(),
                            license_key=entered_key,
                        )
                    except Exception as e:
                        logger.warning(f"Telegram notification error: {e}")

                    self.status_card.configure(bg=BG_SUCCESS)
                    self.lbl_status.configure(
                        text=f"Lisensi Permanen Aktif\nSerial: {entered_key}\n(Terkunci pada {self.current_hwid})",
                        fg=TEXT_SUCCESS,
                        bg=BG_SUCCESS,
                    )
                    messagebox.showinfo(
                        "Sukses Aktivasi",
                        f"Aplikasi Berhasil Diaktifkan Permanen!\n\nSerial Number:\n{entered_key}\n\nLisensi telah dikunci khusus untuk komputer ini ({self.current_hwid}).",
                        parent=self,
                    )
                    if self.on_success:
                        self.on_success(entered_key)
                    self.close_modal()
                else:
                    messagebox.showwarning(
                        "Aktivasi Membutuhkan Signature / File Lisensi",
                        "Serial Key cocok dengan Hardware ID komputer ini.\n\n"
                        "Namun, sistem membutuhkan Digital Signature Ed25519 atau file 'tokoku.lic' dari Developer untuk mengunci lisensi permanen secara aman.\n\n"
                        "Silakan klik tombol 'Tempel Format WA' atau 'Impor tokoku.lic' yang Anda terima dari Developer.",
                        parent=self,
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

                run_in_background(
                    _fetch_sig,
                    on_done=lambda sig: self.winfo_exists() and _complete_activation(sig),
                    on_error=lambda _e: self.winfo_exists() and _complete_activation(None),
                    root=self,
                )
                return

            _complete_activation(server_sig)
        else:
            messagebox.showerror(
                "Aktivasi Gagal",
                f"Kode Aktifasi tidak valid untuk Hardware ID '{self.current_hwid}'!\n\nPastikan data pengguna dan Hardware ID sesuai saat meminta kode ke Developer ({DEVELOPER_PHONE}).",
                parent=self,
            )

    def _on_close_dialog(self):
        if self.is_mandatory:
            lic = check_license_status()
            if lic["status"] == "EXPIRED":
                if messagebox.askyesno(
                    "Keluar Aplikasi",
                    f"Masa Trial telah habis dan aplikasi belum diaktifkan.\nAnda yakin ingin menutup aplikasi?\n\nHubungi Developer: {DEVELOPER_PHONE}",
                    parent=self,
                ):
                    self.master.destroy()
                    return
                return
        self.close_modal()
