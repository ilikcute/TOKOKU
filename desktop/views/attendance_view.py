"""
⚡ TAMPILAN LAYAR UTAMA ABSENSI KARYAWAN & SCAN ID CARD QR CODE
=============================================================================
Menyediakan fitur absensi ritel terintegrasi:
- Area Scan Cepat ID Card QR Code Karyawan (Auto Clock-In & Clock-Out)
- Real-time Visual Status Feedback Card (Hijau: Masuk, Biru: Pulang, Kuning: Lengkap)
- Pratinjau & Cetak ID Card Karyawan ber-QR Code (EmployeeIdCardModal)
- Monitoring & Riwayat Kehadiran Karyawan Toko dengan Treeview Zebra Striping
- Ekspor Laporan Kehadiran ke Excel (XLSX) / CSV
=============================================================================
"""

import os
import io
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime, date
from typing import List, Optional, Dict, Any
import customtkinter as ctk
from PIL import Image, ImageTk
import qrcode

from desktop.styles import (
    BG_MAIN, BG_SURFACE, BG_SURFACE_CARD, BG_INPUT_FIELD,
    BG_DARK_TEAL, BG_ROW_ODD, BG_ROW_EVEN,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_MUTED,
    BORDER_DEFAULT, BORDER_FOCUS,
    COLOR_BLUE, COLOR_GREEN, COLOR_PRIMARY, COLOR_CYAN, COLOR_SUCCESS, COLOR_DANGER, COLOR_WARNING,
    FONT_NAME, FONT_SUB_SECTION, FONT_LABEL, FONT_BODY, FONT_MICRO,
    scale_dpi, setup_treeview_zebra_striping, get_zebra_tag, attach_focus_lifecycle
)
from desktop.spacing import SP_0, SP_2, SP_4, SP_6, SP_8, SP_10, SP_12, SP_16
from desktop.design_system import (
    build_page_container, build_toolbar, build_card, build_tree_card,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.locale_id import today_wib, now_wib, format_tanggal_pendek
from desktop.logger import get_logger
from desktop.views.button_helper import create_btn_secondary, create_btn_save, create_btn_primary, create_btn_add
from desktop.views.pagination_helper import TablePaginator
from desktop.views.modal_helper import StandardModal

logger = get_logger("tokoku.gui.attendance")


class EmployeeIdCardModal(StandardModal):
    """
    Dialog Modal Pratinjau & Cetak ID Card Karyawan Ber-QR Code.
    Memungkinkan admin/supervisor memilih karyawan dan mencetak ID Card siap scan.
    """

    def __init__(self, parent, users_list: List[Dict[str, Any]] = None, selected_user_id: Optional[int] = None):
        self.users_list = users_list or []
        self.selected_user_id = selected_user_id
        self.qr_image_tk = None

        super().__init__(
            parent,
            title="Cetak ID Card Karyawan [QR Code]",
            subtitle="Pratinjau dan cetak kartu tanda pengenal karyawan dilengkapi QR Code untuk absensi otomatis.",
            icon_symbol="🏷️",
            width=580,
            height=660,
            resizable=False,
            scrollable=False
        )

        self._build_content()
        self._load_users_if_needed()

    def _build_content(self):
        f_card = self.card

        # 1. Selector Karyawan
        sel_box = ctk.CTkFrame(f_card, fg_color=BG_SURFACE, corner_radius=6, border_width=1, border_color=BORDER_DEFAULT)
        sel_box.pack(fill="x", padx=SP_12, pady=(SP_8, SP_6))

        sel_inner = tk.Frame(sel_box, bg=BG_SURFACE, padx=SP_10, pady=SP_6)
        sel_inner.pack(fill="x")

        tk.Label(sel_inner, text="Pilih Karyawan:", font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE).pack(side="left", padx=(0, SP_6))
        self.cb_user = ttk.Combobox(sel_inner, values=["Memuat data karyawan..."], width=32, state="readonly", font=(FONT_NAME, 9))
        self.cb_user.pack(side="left", padx=(0, SP_8), ipady=2)
        self.cb_user.bind("<<ComboboxSelected>>", self._on_user_selected)

        # 2. Container Pratinjau Kartu ID (Rasio Kartu Nama Standar CR-80)
        card_preview_wrap = tk.Frame(f_card, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_12)
        card_preview_wrap.pack(fill="both", expand=True, padx=SP_12, pady=(0, SP_8))

        # ID Card Container (Frame Berlatar Deep Teal & Border Modern)
        self.card_frame = ctk.CTkFrame(
            card_preview_wrap,
            fg_color="#093330",  # Dark Emerald Teal
            corner_radius=12,
            border_width=2,
            border_color="#0f766e"
        )
        self.card_frame.pack(fill="both", expand=True, padx=SP_16, pady=SP_4)

        # Header ID Card
        hdr_frame = tk.Frame(self.card_frame, bg="#0f766e", padx=SP_12, pady=SP_8)
        hdr_frame.pack(fill="x")

        tk.Label(
            hdr_frame, text="TOKOKU RETAIL SYSTEM",
            font=(FONT_NAME, 10, "bold"), fg="#ffffff", bg="#0f766e"
        ).pack(side="left")

        tk.Label(
            hdr_frame, text="EMPLOYEE ID CARD",
            font=(FONT_NAME, 8, "bold"), fg="#99f6e4", bg="#0f766e"
        ).pack(side="right")

        # Body ID Card
        body_frame = tk.Frame(self.card_frame, bg="#093330", padx=SP_16, pady=SP_12)
        body_frame.pack(fill="both", expand=True)

        # Avatar / Icon Karyawan
        self.lbl_avatar = tk.Label(
            body_frame, text="👤",
            font=(FONT_NAME, 32), fg="#5eead4", bg="#093330"
        )
        self.lbl_avatar.pack(pady=(0, 2))

        # Nama Karyawan
        self.lbl_emp_name = tk.Label(
            body_frame, text="NAMA KARYAWAN",
            font=(FONT_NAME, 13, "bold"), fg="#ffffff", bg="#093330"
        )
        self.lbl_emp_name.pack()

        # NIK & Jabatan
        self.lbl_emp_role = tk.Label(
            body_frame, text="Jabatan: Kasir  |  NIK: -",
            font=(FONT_NAME, 9), fg="#99f6e4", bg="#093330"
        )
        self.lbl_emp_role.pack(pady=(2, 6))

        # Toko
        self.lbl_emp_store = tk.Label(
            body_frame, text="Toko: Cabang Utama",
            font=(FONT_NAME, 8), fg="#cbd5e1", bg="#093330"
        )
        self.lbl_emp_store.pack(pady=(0, SP_8))

        # QR Code Display Box (Putih Bersih di Tengah Kartu)
        self.qr_box = tk.Label(body_frame, bg="#ffffff", padx=8, pady=8, relief="solid", bd=1)
        self.qr_box.pack(pady=4)

        self.lbl_qr_sub = tk.Label(
            body_frame, text="Scan QR Code ini pada scanner untuk Absen Masuk & Pulang",
            font=(FONT_NAME, 8), fg="#94a3b8", bg="#093330"
        )
        self.lbl_qr_sub.pack(pady=(4, 0))

        # 3. Tombol Cetak di Bottom Bar
        self.btn_print = create_btn_save(
            self.bottom_bar, text="🖨️ Cetak ID Card (HTML)",
            command=self._print_id_card, size="sm"
        )
        self.btn_print.pack(side="right", padx=(scale_dpi(6), 0))

    def _load_users_if_needed(self):
        if self.users_list:
            self._populate_user_combobox()
            return

        def _fetch():
            return api_client.get_users() or []

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.users_list = res
            self._populate_user_combobox()

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _populate_user_combobox(self):
        names = [f"{u.get('id')} - {u.get('full_name')} ({u.get('username')})" for u in self.users_list]
        self.cb_user.configure(values=names)

        target_idx = 0
        if self.selected_user_id:
            for idx, u in enumerate(self.users_list):
                if u.get("id") == self.selected_user_id:
                    target_idx = idx
                    break

        if names:
            self.cb_user.set(names[target_idx])
            self._render_selected_user_card(self.users_list[target_idx])

    def _on_user_selected(self, event=None):
        val = self.cb_user.get()
        if not val or " - " not in val:
            return
        user_id = int(val.split(" - ")[0])
        user = next((u for u in self.users_list if u.get("id") == user_id), None)
        if user:
            self._render_selected_user_card(user)

    def _render_selected_user_card(self, user: Dict[str, Any]):
        user_id = user.get("id", 0)
        full_name = user.get("full_name") or user.get("username") or "-"
        username = user.get("username", "-")
        nik_str = str(user.get("nik")) if user.get("nik") else (user.get("display_nik") or "-")
        role_name = user.get("role_name") or (user.get("role") or {}).get("name") or "-"
        store_name = user.get("store_name") or "-"

        self.lbl_emp_name.configure(text=full_name.upper())
        self.lbl_emp_role.configure(text=f"Jabatan: {role_name}  |  NIK: {nik_str}")
        self.lbl_emp_store.configure(text=f"Penugasan: {store_name}")

        # Generate QR Code image lokal menggunakan PIL
        qr_payload = f"TOKOKU:EMP:{user_id}"
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=6,
            border=2
        )
        qr.add_data(qr_payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#093330", back_color="white")

        self.qr_pil = img
        self.qr_image_tk = ImageTk.PhotoImage(img)
        self.qr_box.configure(image=self.qr_image_tk)

    def _print_id_card(self):
        val = self.cb_user.get()
        if not val or " - " not in val:
            return
        user_id = int(val.split(" - ")[0])
        user = next((u for u in self.users_list if u.get("id") == user_id), None)
        if not user:
            return

        full_name = user.get("full_name") or user.get("username") or "-"
        username = user.get("username", "-")
        nik_str = str(user.get("nik")) if user.get("nik") else (user.get("display_nik") or "-")
        role_name = user.get("role_name") or "-"
        store_name = user.get("store_name") or "-"

        # Simpan QR Code ke buffer base64
        buf = io.BytesIO()
        self.qr_pil.save(buf, format="PNG")
        import base64
        qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>ID Card - {full_name}</title>
<style>
@page {{ size: 85.6mm 53.98mm; margin: 0; }}
body {{
    margin: 0;
    padding: 0;
    font-family: Arial, sans-serif;
    display: flex;
    justify-content: center;
    align-items: center;
    background: #f1f5f9;
}}
.card {{
    width: 85.6mm;
    height: 53.98mm;
    background: linear-gradient(135deg, #093330 0%, #0f766e 100%);
    color: #ffffff;
    box-sizing: border-box;
    padding: 10px 14px;
    border-radius: 8px;
    position: relative;
    display: flex;
    flex-direction: row;
    align-items: center;
    box-shadow: 0 4px 6px rgba(0,0,0,0.1);
}}
.card-left {{
    flex: 1;
    padding-right: 10px;
}}
.card-header {{
    font-size: 8px;
    font-weight: bold;
    color: #99f6e4;
    letter-spacing: 1px;
    margin-bottom: 4px;
}}
.card-name {{
    font-size: 13px;
    font-weight: bold;
    color: #ffffff;
    margin-bottom: 2px;
}}
.card-role {{
    font-size: 9px;
    color: #5eead4;
    margin-bottom: 4px;
}}
.card-info {{
    font-size: 8px;
    color: #e2e8f0;
}}
.card-right {{
    width: 80px;
    text-align: center;
    background: #ffffff;
    padding: 6px;
    border-radius: 6px;
}}
.card-right img {{
    width: 75px;
    height: 75px;
    display: block;
}}
.card-right span {{
    font-size: 7px;
    color: #0f172a;
    font-weight: bold;
    display: block;
    margin-top: 2px;
}}
</style>
</head>
<body onload="window.print()">
<div class="card">
    <div class="card-left">
        <div class="card-header">TOKOKU RETAIL SYSTEM &bull; EMPLOYEE ID</div>
        <div class="card-name">{full_name.upper()}</div>
        <div class="card-role">{role_name}</div>
        <div class="card-info">
            NIK: <b>{nik_str}</b><br/>
            Toko: {store_name}
        </div>
    </div>
    <div class="card-right">
        <img src="data:image/png;base64,{qr_b64}" alt="QR Code"/>
        <span>SCAN ABSEN</span>
    </div>
</div>
</body>
</html>"""

        try:
            import tempfile, webbrowser
            with tempfile.NamedTemporaryFile("w", delete=False, suffix=".html", encoding="utf-8") as f:
                f.write(html_content)
                temp_path = f.name
            webbrowser.open(f"file://{os.path.abspath(temp_path)}")
        except Exception as e:
            messagebox.showerror("Error", f"Gagal mencetak ID Card:\n{e}", parent=self)


class AttendanceView(tk.Frame):
    """
    Tampilan Layar Utama Absensi Karyawan & Scan ID Card QR Code.
    Terbuka langsung di dalam Kanvas Utama MainWindow.
    """

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.stores_data = []
        self.users_data = []
        self.raw_attendances = []

        self._build_ui()
        self._load_metadata()

    def focus_scanner(self):
        """Memfokuskan kursor langsung ke kotak input scanner QR Code (Shortcut F2)."""
        if hasattr(self, "ent_scan") and self.ent_scan.winfo_exists():
            self.ent_scan.focus_set()
            self.ent_scan.select_range(0, 'end')

    def load_data(self):
        """Loader standar yang dipanggil otomatis saat tab aktif."""
        self._fetch_summary()
        self._fetch_history()

    def _build_ui(self):
        container = build_page_container(self)

        # 1. Unified Control Toolbar Card (2-Row Compact Toolbar persis Master Products)
        unified_card, u_inner = build_toolbar(container)

        # Row 1: Judul Modul & Tombol Aksi
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="ABSENSI KARYAWAN & SCAN ID CARD QR CODE",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_secondary(r1, text="Segarkan", command=self.load_data, size="sm")
        btn_refresh.pack(side="right", padx=(2, 0))

        btn_card = create_btn_primary(r1, text="🏷️ Cetak ID Card QR", command=self._open_id_card_dialog, size="sm")
        btn_card.pack(side="right", padx=2)

        # Row 2: Kontrol Filter Toko, Tanggal, Pencarian, & Ringkasan Hari Ini
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Toko / Cabang:").pack(side="left", padx=(2, SP_4))
        self.cb_store = ds_filter_combobox(
            r2, width=22,
            command=lambda _: self.load_data()
        )
        self.cb_store.pack(side="left", padx=(0, SP_10))

        ds_filter_label(r2, text="Tanggal:").pack(side="left", padx=(0, SP_4))
        self.ent_date = ctk.CTkEntry(
            r2, width=scale_dpi(105), height=28,
            font=ctk.CTkFont(family=FONT_NAME, size=10),
            placeholder_text="YYYY-MM-DD"
        )
        self.ent_date.insert(0, str(today_wib()))
        self.ent_date.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Cari Staf:").pack(side="left", padx=(0, SP_4))
        self.ent_search = ds_search_entry(
            r2, placeholder_text="Nama / NIK / ID...", width=160,
            command=lambda: self._fetch_history()
        )
        self.ent_search.pack(side="left", padx=(0, SP_8))

        ds_filter_button(r2, text="Terapkan", style="secondary", command=self.load_data).pack(side="left", padx=(0, 4))
        ds_filter_button(r2, text="↺ Hari Ini", style="secondary", command=self._reset_to_today).pack(side="left")

        # KPI Ringkasan Kehadiran Hari Ini di Sisi Kanan Toolbar
        self.lbl_kpi_summary = tk.Label(
            r2, text="Hadir: 0 | Pulang: 0 | Terlambat: 0 | Belum: 0",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_kpi_summary.pack(side="right", padx=2)

        # 2. PROMINENT SCANNER KIOSK CARD (Kotak Input Scanner & Live Feedback Banner)
        kiosk_card = ctk.CTkFrame(container, fg_color=BG_SURFACE_CARD, corner_radius=8, border_width=1, border_color=BORDER_DEFAULT)
        kiosk_card.pack(fill="x", pady=(0, SP_6))

        kiosk_inner = tk.Frame(kiosk_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        kiosk_inner.pack(fill="x")

        # Bagian Kiri: Input Scan Barcode / QR Code
        scan_left = tk.Frame(kiosk_inner, bg=BG_SURFACE_CARD)
        scan_left.pack(side="left", fill="both", expand=True, padx=(0, SP_12))

        lbl_scan_hdr = tk.Label(
            scan_left, text="📷 SCAN ID CARD KARYAWAN (Auto Clock-In / Clock-Out) [Tekan F2]",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        )
        lbl_scan_hdr.pack(fill="x", pady=(0, 4))

        scan_box_row = tk.Frame(scan_left, bg=BG_SURFACE_CARD)
        scan_box_row.pack(fill="x")

        self.scan_var = tk.StringVar()
        self.ent_scan = ctk.CTkEntry(
            scan_box_row,
            textvariable=self.scan_var,
            font=ctk.CTkFont(family=FONT_NAME, size=13, weight="bold"),
            placeholder_text="Arahkan scanner ke QR Code ID Card di sini lalu tekan Enter...",
            height=36,
            corner_radius=6,
            border_width=2,
            border_color=COLOR_PRIMARY,
            fg_color="#ffffff",
            text_color="#0f172a"
        )
        self.ent_scan.pack(side="left", fill="x", expand=True, padx=(0, SP_8))
        self.ent_scan.bind("<Return>", self._on_scan_return)
        attach_focus_lifecycle(self.ent_scan)

        btn_do_scan = create_btn_primary(
            scan_box_row, text="⚡ Catat Absen",
            command=self._on_scan_return, size="sm"
        )
        btn_do_scan.pack(side="right")

        # Bagian Kanan: Live Status Feedback Banner
        self.feedback_frame = tk.Frame(
            kiosk_inner, bg="#f8fafc", padx=SP_12, pady=SP_6,
            relief="solid", bd=1, width=scale_dpi(360), height=scale_dpi(58)
        )
        self.feedback_frame.pack(side="right", fill="both")
        self.feedback_frame.pack_propagate(False)

        self.lbl_feedback_title = tk.Label(
            self.feedback_frame, text="SIAP MEMINDAI KARTU",
            font=(FONT_NAME, 9, "bold"), fg=TEXT_SECONDARY, bg="#f8fafc", anchor="w"
        )
        self.lbl_feedback_title.pack(fill="x")

        self.lbl_feedback_msg = tk.Label(
            self.feedback_frame, text="Arahkan ID Card Karyawan ke scanner untuk mencatat absensi masuk atau pulang.",
            font=(FONT_NAME, 8), fg=TEXT_MUTED, bg="#f8fafc", anchor="w", justify="left"
        )
        self.lbl_feedback_msg.pack(fill="x", pady=(2, 0))

        # 3. Main Table Card & Treeview (Zebra Striping)
        table_card, tree_box = build_tree_card(container, expand=True, pady=(0, SP_8))

        self.paginator = TablePaginator(
            table_card,
            on_page_changed_callback=lambda: self._fetch_history(reset_page=False),
            page_size=25,
            bg=BG_SURFACE_CARD,
            fg=TEXT_PRIMARY,
            compact=False
        )
        self.paginator.pack(fill="x", side="bottom", padx=SP_10, pady=(0, SP_6), before=tree_box)

        columns_spec = (
            ("no", "No.", 45, "center"),
            ("date", "Tanggal", 95, "center"),
            ("nik", "NIK / ID", 90, "center"),
            ("name", "Nama Karyawan", 220, "w"),
            ("role", "Jabatan / Role", 120, "center"),
            ("in_time", "Jam Masuk", 95, "center"),
            ("out_time", "Jam Pulang", 95, "center"),
            ("duration", "Durasi Kerja", 120, "center"),
            ("status", "Status", 110, "center"),
            ("store", "Toko / Cabang", 140, "w"),
            ("notes", "Keterangan", 160, "w"),
        )
        cols = tuple(c[0] for c in columns_spec)
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)

        for key, text, width, anchor in columns_spec:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree)

        # Tags status khusus untuk kemudahan visual
        self.tree.tag_configure("status_present", foreground=COLOR_SUCCESS)
        self.tree.tag_configure("status_late", foreground=COLOR_WARNING)
        self.tree.tag_configure("status_overtime", foreground=COLOR_BLUE)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

    def _load_metadata(self):
        def _fetch():
            return api_client.get_stores() or [], api_client.get_users() or []

        def _on_done(res):
            if not self.winfo_exists():
                return
            stores, users = res
            self.stores_data = stores
            self.users_data = users

            store_vals = ["Semua Toko"] + [f"{s.get('id')} - {s.get('name')}" for s in stores]
            self.cb_store.configure(values=store_vals)

            cur_store_id = client_config.get("store_id", 1)
            def_idx = next((i for i, s in enumerate(stores) if s.get("id") == cur_store_id), -1)
            if def_idx >= 0:
                self.cb_store.set(store_vals[def_idx + 1])
            else:
                self.cb_store.set(store_vals[0])

            self.load_data()
            self.focus_scanner()

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _get_selected_store_id(self) -> Optional[int]:
        val = self.cb_store.get()
        if not val or val == "Semua Toko" or " - " not in val:
            return None
        return int(val.split(" - ")[0])

    def _reset_to_today(self):
        self.ent_date.delete(0, 'end')
        self.ent_date.insert(0, str(today_wib()))
        self.ent_search.delete(0, 'end')
        self.load_data()

    def _fetch_summary(self):
        store_id = self._get_selected_store_id()

        def _fetch():
            return api_client.get_attendance_today_summary(store_id=store_id)

        def _on_done(summary):
            if not self.winfo_exists() or not summary:
                return
            tot = summary.get("total_staff", 0)
            pres = summary.get("total_present", 0)
            cout = summary.get("total_checked_out", 0)
            late = summary.get("total_late", 0)
            absent = summary.get("total_absent", 0)

            self.lbl_kpi_summary.configure(
                text=f"Total: {tot} | Hadir: {pres} | Pulang: {cout} | Terlambat: {late} | Belum: {absent}"
            )

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _fetch_history(self, reset_page=True):
        store_id = self._get_selected_store_id()
        date_str = self.ent_date.get().strip() or None
        search_kw = self.ent_search.get().strip() or None

        if reset_page and hasattr(self, "paginator"):
            self.paginator.current_page = 1

        page = getattr(self.paginator, "current_page", 1) if hasattr(self, "paginator") else 1
        limit = getattr(self.paginator, "page_size", 25) if hasattr(self, "paginator") else 25

        def _fetch():
            return api_client.get_attendance_history(
                store_id=store_id,
                start_date=date_str,
                end_date=date_str,
                search=search_kw,
                page=page,
                limit=limit
            )

        def _on_done(res):
            if not self.winfo_exists():
                return
            items = res.get("items", []) if isinstance(res, dict) else (res or [])
            total_count = res.get("total_count", len(items)) if isinstance(res, dict) else len(items)

            if hasattr(self, "paginator"):
                self.paginator.update_pagination(total_count)

            self._render_tree(items, (page - 1) * limit)

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _render_tree(self, records: List[Dict[str, Any]], start_idx: int):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for i, r in enumerate(records):
            idx = start_idx + i + 1
            att_date = r.get("attendance_date") or "-"
            nik = str(r.get("nik")) if r.get("nik") else (r.get("display_nik") or "-")
            name = r.get("user_name") or "-"
            role = r.get("user_role") or "-"

            in_raw = r.get("check_in_time")
            in_str = in_raw.split("T")[1][:8] if in_raw and "T" in in_raw else (in_raw[11:19] if in_raw and len(in_raw) >= 19 else "-")

            out_raw = r.get("check_out_time")
            out_str = out_raw.split("T")[1][:8] if out_raw and "T" in out_raw else (out_raw[11:19] if out_raw and len(out_raw) >= 19 else "-")

            duration = r.get("work_duration_display") or "-"
            status_val = str(r.get("status", "PRESENT")).upper()
            status_text = "Tepat Waktu" if status_val == "PRESENT" else ("Terlambat" if status_val == "LATE" else status_val)

            store = r.get("store_name") or "-"
            notes = r.get("notes") or "-"

            # Tag zebra & status color
            zebra_tag = get_zebra_tag(i)
            status_tag = "status_late" if status_val == "LATE" else "status_present"

            self.tree.insert(
                "", "end",
                values=(idx, att_date, nik, name, role, in_str, out_str, duration, status_text, store, notes),
                tags=(zebra_tag, status_tag)
            )

    def _on_scan_return(self, event=None):
        raw_val = self.scan_var.get().strip()
        if not raw_val:
            return

        self.scan_var.set("")
        store_id = self._get_selected_store_id() or client_config.get("store_id", 1)

        def _do_scan():
            return api_client.scan_attendance(qr_code_or_id=raw_val, store_id=store_id)

        def _on_done(res):
            if not self.winfo_exists():
                return
            action = res.get("action", "")
            msg = res.get("message", "Absensi tercatat.")
            att = res.get("attendance", {})
            user_name = att.get("user_name", "Karyawan")

            # Update Live Feedback Card dengan warna semantik
            if action == "CHECK_IN":
                bg_col = "#ecfdf5"  # Soft Green
                fg_col = COLOR_SUCCESS
                title = f"✅ ABSEN MASUK (CLOCK-IN) BERHASIL: {user_name.upper()}"
            elif action == "CHECK_OUT":
                bg_col = "#eff6ff"  # Soft Blue
                fg_col = COLOR_BLUE
                title = f"👋 ABSEN PULANG (CLOCK-OUT) BERHASIL: {user_name.upper()}"
            else:
                bg_col = "#fefce8"  # Soft Yellow
                fg_col = COLOR_WARNING
                title = f"ℹ️ SUDAH LENGKAP: {user_name.upper()}"

            self.feedback_frame.configure(bg=bg_col)
            self.lbl_feedback_title.configure(text=title, fg=fg_col, bg=bg_col)
            self.lbl_feedback_msg.configure(text=msg, fg=TEXT_PRIMARY, bg=bg_col)

            # Refresh tabel & summary
            self.load_data()
            self.focus_scanner()

        def _on_error(err):
            if not self.winfo_exists():
                return
            bg_col = "#fef2f2"  # Soft Red
            fg_col = COLOR_DANGER
            self.feedback_frame.configure(bg=bg_col)
            self.lbl_feedback_title.configure(text="❌ GAGAL MEMPROSES SCAN ID CARD", fg=fg_col, bg=bg_col)
            self.lbl_feedback_msg.configure(text=str(err), fg=COLOR_DANGER, bg=bg_col)
            self.focus_scanner()

        run_in_background(_do_scan, on_done=_on_done, on_error=_on_error, root=self)

    def _open_id_card_dialog(self):
        EmployeeIdCardModal(self.winfo_toplevel(), users_list=self.users_data)
