"""
⚡ TAMPILAN CETAK ID CARD KARYAWAN & QR CODE ABSENSI
=============================================================================
Menyediakan fitur pencetakan ID Card Karyawan standar industri:
- Format Kartu Wajib:
  1. Nama Toko
  2. QR Code (Alat Scan Absensi)
  3. Nama Karyawan
  4. Bagian (Role / Jabatan)
  5. NIK (Nomor Induk Karyawan)
- Panel Live Preview interaktif kartu identitas (Rasio CR-80)
- Dukungan Multi-Select & Cetak Massal (Batch Print A4 Grid & Kartu Satuan)
- Cetak Format Label Thermal untuk ditempel ke kartu polos
=============================================================================
"""

import os
import io
import base64
import tempfile
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox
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
    build_page_container, build_toolbar, build_card,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.views.button_helper import create_btn_secondary, create_btn_save, create_btn_primary

logger = get_logger("tokoku.gui.employee_id_card")


class EmployeeIdCardView(tk.Frame):
    """
    Tampilan Layar Utama Cetak ID Card Karyawan ber-QR Code.
    Terbuka langsung di dalam Kanvas Utama MainWindow.
    """

    def __init__(self, parent, main_window):
        super().__init__(parent, bg=BG_MAIN)
        self.main_window = main_window

        self.users_data: List[Dict[str, Any]] = []
        self.stores_data: List[Dict[str, Any]] = []
        self.filtered_users: List[Dict[str, Any]] = []
        self.selected_user_ids = set()
        self.current_preview_user: Optional[Dict[str, Any]] = None
        self.qr_image_tk = None

        self._build_ui()
        self._load_initial_data()

    def load_data(self):
        """Loader standar yang dipanggil saat beralih ke tab ini."""
        self._load_users()

    def _build_ui(self):
        container = build_page_container(self)

        # 1. Unified Control Toolbar Card (2-Row Compact Toolbar)
        unified_card, u_inner = build_toolbar(container)

        # Row 1: Judul Modul & Tombol Aksi Cetak Massal
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, 6))

        tk.Label(
            r1, text="CETAK ID CARD KARYAWAN & QR CODE ABSENSI",
            font=FONT_SUB_SECTION, fg=COLOR_CYAN, bg=BG_SURFACE_CARD
        ).pack(side="left", padx=(2, 10))

        btn_refresh = create_btn_secondary(r1, text="Segarkan", command=self.load_data, size="sm")
        btn_refresh.pack(side="right", padx=(2, 0))

        self.btn_batch_print = create_btn_save(
            r1, text="🖨️ Cetak ID Card Terpilih",
            command=self._print_selected_cards, size="sm"
        )
        self.btn_batch_print.pack(side="right", padx=2)

        # Row 2: Kontrol Filter Toko, Bagian/Role, Pencarian, & Seleksi
        r2 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r2.pack(fill="x")

        ds_filter_label(r2, text="Toko / Cabang:").pack(side="left", padx=(2, SP_4))
        self.cb_store = ds_filter_combobox(
            r2, width=22,
            command=lambda _: self._apply_filters()
        )
        self.cb_store.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Bagian / Role:").pack(side="left", padx=(0, SP_4))
        self.cb_role = ds_filter_combobox(
            r2, width=16,
            command=lambda _: self._apply_filters()
        )
        self.cb_role.pack(side="left", padx=(0, SP_8))

        ds_filter_label(r2, text="Cari:").pack(side="left", padx=(0, SP_4))
        self.ent_search = ds_search_entry(
            r2, placeholder_text="Nama / NIK / ID...", width=160,
            command=lambda: self._apply_filters()
        )
        self.ent_search.pack(side="left", padx=(0, SP_8))

        ds_filter_button(r2, text="↺ Reset", style="secondary", command=self._reset_filters).pack(side="left", padx=(0, SP_8))

        # Checkbox Pilih Semua
        self.var_select_all = tk.BooleanVar(value=False)
        self.chk_all = ttk.Checkbutton(
            r2, text="Pilih Semua", variable=self.var_select_all,
            command=self._on_toggle_select_all
        )
        self.chk_all.pack(side="left", padx=(SP_4, SP_8))

        self.lbl_selected_count = tk.Label(
            r2, text="Terpilih: 0 Karyawan",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_selected_count.pack(side="right", padx=2)

        # 2. Main Content Split View (Kiri: Daftar Karyawan Tabel, Kanan: Live Card Preview)
        content_split = tk.Frame(container, bg=BG_MAIN)
        content_split.pack(fill="both", expand=True, pady=(0, SP_8))

        # --- KOLOM KIRI (Tabel Karyawan) ---
        left_card = build_card(content_split, expand=True, pady=(0, 0))
        left_card.pack(side="left", fill="both", expand=True, padx=(0, SP_8))

        tree_box = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_10, pady=SP_8)

        columns_spec = (
            ("check", "Pilih", 45, "center"),
            ("no", "No.", 40, "center"),
            ("nik", "NIK", 90, "center"),
            ("name", "Nama Karyawan", 180, "w"),
            ("role", "Bagian / Role", 110, "center"),
            ("store", "Toko Penugasan", 130, "w"),
            ("status", "Status", 80, "center"),
        )
        cols = tuple(c[0] for c in columns_spec)
        self.tree = ttk.Treeview(tree_box, columns=cols, show="headings", selectmode="browse", height=12)

        for key, text, width, anchor in columns_spec:
            self.tree.heading(key, text=text)
            self.tree.column(key, width=scale_dpi(width), anchor=anchor)

        setup_treeview_zebra_striping(self.tree)

        scroll_y = ttk.Scrollbar(tree_box, orient="vertical", command=self.tree.yview)
        scroll_x = ttk.Scrollbar(tree_box, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        scroll_y.pack(side="right", fill="y")
        scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<Double-1>", self._on_tree_double_click)

        # --- KOLOM KANAN (Live ID Card Preview Interaktif) ---
        right_card = build_card(content_split, expand=False, pady=(0, 0))
        right_card.pack(side="right", fill="y", padx=(SP_4, 0))
        right_card.configure(width=scale_dpi(360))

        rc_inner = tk.Frame(right_card, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_10)
        rc_inner.pack(fill="both", expand=True)

        tk.Label(
            rc_inner, text="PRATINJAU KARTU (CR-80 RATIO)",
            font=(FONT_NAME, 9, "bold"), fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        ).pack(fill="x", pady=(0, 6))

        # Kartu Identitas Fisik
        self.preview_card = ctk.CTkFrame(
            rc_inner,
            fg_color="#093330",  # Dark Emerald Teal
            corner_radius=12,
            border_width=2,
            border_color="#0f766e",
            width=scale_dpi(320),
            height=scale_dpi(380)
        )
        self.preview_card.pack(pady=SP_4)
        self.preview_card.pack_propagate(False)

        # 1. Header Kartu: Nama Toko
        self.card_hdr = tk.Frame(self.preview_card, bg="#0f766e", padx=SP_10, pady=SP_6)
        self.card_hdr.pack(fill="x")

        self.lbl_card_store_name = tk.Label(
            self.card_hdr, text="TOKOKU RETAIL SYSTEM",
            font=(FONT_NAME, 9, "bold"), fg="#ffffff", bg="#0f766e"
        )
        self.lbl_card_store_name.pack(side="left")

        tk.Label(
            self.card_hdr, text="ID CARD",
            font=(FONT_NAME, 8, "bold"), fg="#99f6e4", bg="#0f766e"
        ).pack(side="right")

        # 2. Body Kartu
        card_body = tk.Frame(self.preview_card, bg="#093330", padx=SP_12, pady=SP_8)
        card_body.pack(fill="both", expand=True)

        # Avatar
        self.lbl_card_avatar = tk.Label(
            card_body, text="👤",
            font=(FONT_NAME, 24), fg="#5eead4", bg="#093330"
        )
        self.lbl_card_avatar.pack(pady=(0, 2))

        # 3. Nama Karyawan
        self.lbl_card_emp_name = tk.Label(
            card_body, text="PILIH KARYAWAN",
            font=(FONT_NAME, 11, "bold"), fg="#ffffff", bg="#093330"
        )
        self.lbl_card_emp_name.pack()

        # 4. Bagian (Role) & 5. NIK
        self.lbl_card_role = tk.Label(
            card_body, text="Bagian: -",
            font=(FONT_NAME, 9, "bold"), fg="#5eead4", bg="#093330"
        )
        self.lbl_card_role.pack(pady=(2, 0))

        self.lbl_card_nik = tk.Label(
            card_body, text="NIK: -",
            font=(FONT_NAME, 8), fg="#cbd5e1", bg="#093330"
        )
        self.lbl_card_nik.pack(pady=(0, SP_6))

        # 2. QR Code Display Box (Putih Bersih)
        self.qr_box = tk.Label(card_body, bg="#ffffff", padx=6, pady=6, relief="solid", bd=1)
        self.qr_box.pack(pady=2)

        self.lbl_card_footer = tk.Label(
            card_body, text="ALAT SCAN ABSENSI MASUK & PULANG",
            font=(FONT_NAME, 7, "bold"), fg="#99f6e4", bg="#093330"
        )
        self.lbl_card_footer.pack(pady=(4, 0))

        # Tombol Aksi Single Print di Bawah Pratinjau
        btn_frame = tk.Frame(rc_inner, bg=BG_SURFACE_CARD)
        btn_frame.pack(fill="x", pady=(SP_10, 0))

        self.btn_single_print = create_btn_primary(
            btn_frame, text="🖨️ Cetak Kartu Ini",
            command=self._print_single_card, size="sm"
        )
        self.btn_single_print.pack(fill="x", pady=2)

    def _load_initial_data(self):
        def _fetch():
            return api_client.get_stores() or [], api_client.get_users() or []

        def _on_done(res):
            if not self.winfo_exists():
                return
            stores, users = res
            self.stores_data = stores
            self.users_data = users

            # Pilihan Toko
            store_vals = ["Semua Toko"] + [f"{s.get('id')} - {s.get('name')}" for s in stores]
            self.cb_store.configure(values=store_vals)
            cur_store_id = client_config.get("store_id", 1)
            def_idx = next((i for i, s in enumerate(stores) if s.get("id") == cur_store_id), -1)
            if def_idx >= 0:
                self.cb_store.set(store_vals[def_idx + 1])
            else:
                self.cb_store.set(store_vals[0])

            # Pilihan Bagian / Role
            roles = sorted(list(set(u.get("role_name", "-") for u in users if u.get("role_name"))))
            self.cb_role.configure(values=["Semua Bagian"] + roles)
            self.cb_role.set("Semua Bagian")

            self._apply_filters()

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _load_users(self):
        def _fetch():
            return api_client.get_users() or []

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.users_data = res
            self._apply_filters()

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _get_selected_store_id(self) -> Optional[int]:
        val = self.cb_store.get()
        if not val or val == "Semua Toko" or " - " not in val:
            return None
        return int(val.split(" - ")[0])

    def _reset_filters(self):
        self.cb_store.set("Semua Toko")
        self.cb_role.set("Semua Bagian")
        self.ent_search.delete(0, 'end')
        self._apply_filters()

    def _apply_filters(self):
        store_id = self._get_selected_store_id()
        role_filter = self.cb_role.get()
        search_kw = self.ent_search.get().strip().lower()

        filtered = []
        for u in self.users_data:
            if store_id and u.get("store_id") != store_id:
                continue
            if role_filter and role_filter != "Semua Bagian" and u.get("role_name") != role_filter:
                continue
            if search_kw:
                name = str(u.get("full_name") or "").lower()
                uname = str(u.get("username") or "").lower()
                nik = str(u.get("nik") or "").lower()
                if search_kw not in name and search_kw not in uname and search_kw not in nik:
                    continue
            filtered.append(u)

        self.filtered_users = filtered
        self._render_table()

    def _render_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        for i, u in enumerate(self.filtered_users):
            u_id = u.get("id")
            is_checked = u_id in self.selected_user_ids
            check_mark = "☑" if is_checked else "☐"

            nik = str(u.get("nik")) if u.get("nik") else (u.get("display_nik") or "-")
            name = u.get("full_name") or u.get("username") or "-"
            role = u.get("role_name") or "-"
            store = u.get("store_name") or "Semua Cabang"
            status = "Aktif" if u.get("is_active", True) else "Nonaktif"

            zebra_tag = get_zebra_tag(i)
            self.tree.insert(
                "", "end", iid=str(u_id),
                values=(check_mark, i + 1, nik, name, role, store, status),
                tags=(zebra_tag,)
            )

        self._update_selection_counter()

        # Render preview kartu karyawan pertama jika ada
        if self.filtered_users:
            if not self.current_preview_user or self.current_preview_user.get("id") not in [u.get("id") for u in self.filtered_users]:
                self._show_user_card(self.filtered_users[0])
                self.tree.selection_set(str(self.filtered_users[0].get("id")))

    def _update_selection_counter(self):
        count = len(self.selected_user_ids)
        tot = len(self.filtered_users)
        self.lbl_selected_count.configure(text=f"Terpilih: {count} dari {tot} Karyawan")
        if count > 0:
            self.btn_batch_print.configure(text=f"🖨️ Cetak ID Card ({count} Terpilih)")
        else:
            self.btn_batch_print.configure(text="🖨️ Cetak Seluruh Karyawan")

    def _on_toggle_select_all(self):
        is_all = self.var_select_all.get()
        if is_all:
            self.selected_user_ids = set(u.get("id") for u in self.filtered_users)
        else:
            self.selected_user_ids.clear()
        self._render_table()

    def _on_tree_select(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        u_id = int(sel[0])
        user = next((u for u in self.users_data if u.get("id") == u_id), None)
        if user:
            self._show_user_card(user)

    def _on_tree_double_click(self, event=None):
        sel = self.tree.selection()
        if not sel:
            return
        u_id = int(sel[0])
        if u_id in self.selected_user_ids:
            self.selected_user_ids.remove(u_id)
        else:
            self.selected_user_ids.add(u_id)
        self._render_table()
        self.tree.selection_set(str(u_id))

    def _show_user_card(self, user: Dict[str, Any]):
        self.current_preview_user = user
        u_id = user.get("id", 0)
        name = user.get("full_name") or user.get("username") or "-"
        nik = str(user.get("nik")) if user.get("nik") else (user.get("display_nik") or "-")
        role = user.get("role_name") or "-"

        # Ambil nama toko dari user atau toko aktif
        store_name = user.get("store_name")
        if not store_name or store_name == "Semua Cabang":
            cur_store = next((s for s in self.stores_data if s.get("id") == client_config.get("store_id", 1)), None)
            store_name = cur_store.get("name") if cur_store else "TOKOKU POS"

        # 5 FORMAT ELEMEN WAJIB
        self.lbl_card_store_name.configure(text=store_name.upper())
        self.lbl_card_emp_name.configure(text=name.upper())
        self.lbl_card_role.configure(text=f"Bagian: {role}")
        self.lbl_card_nik.configure(text=f"NIK: {nik}")

        # QR Code Generator
        qr_payload = f"TOKOKU:EMP:{u_id}"
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=5,
            border=2
        )
        qr.add_data(qr_payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#093330", back_color="white")

        self.qr_pil = img
        self.qr_image_tk = ImageTk.PhotoImage(img)
        self.qr_box.configure(image=self.qr_image_tk)

    def _generate_qr_base64(self, user_id: int) -> str:
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=6,
            border=2
        )
        qr.add_data(f"TOKOKU:EMP:{user_id}")
        qr.make(fit=True)
        img = qr.make_image(fill_color="#093330", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def _print_single_card(self):
        if not self.current_preview_user:
            messagebox.showwarning("Peringatan", "Pilih karyawan terlebih dahulu untuk dicetak!", parent=self)
            return
        self._build_and_open_html_cards([self.current_preview_user])

    def _print_selected_cards(self):
        targets = []
        if self.selected_user_ids:
            targets = [u for u in self.filtered_users if u.get("id") in self.selected_user_ids]
        else:
            targets = self.filtered_users

        if not targets:
            messagebox.showwarning("Peringatan", "Tidak ada data karyawan yang dipilih untuk dicetak!", parent=self)
            return

        self._build_and_open_html_cards(targets)

    def _build_and_open_html_cards(self, users: List[Dict[str, Any]]):
        """
        Membangun lembar cetak HTML siap cetak (Layout Kartu Nama CR-80 atau Lembar Kisi-kisi A4).
        Memenuhi 100% dari 5 Format Wajib:
        1. Nama Toko
        2. QR Code
        3. Nama Karyawan
        4. Bagian (Role)
        5. NIK
        """
        cur_store = next((s for s in self.stores_data if s.get("id") == client_config.get("store_id", 1)), None)
        default_store_name = cur_store.get("name") if cur_store else "TOKOKU POS"

        cards_html = ""
        for u in users:
            u_id = u.get("id", 0)
            name = (u.get("full_name") or u.get("username") or "-").upper()
            nik = str(u.get("nik")) if u.get("nik") else (u.get("display_nik") or "-")
            role = u.get("role_name") or "-"
            store_name = u.get("store_name")
            if not store_name or store_name == "Semua Cabang":
                store_name = default_store_name

            qr_b64 = self._generate_qr_base64(u_id)

            cards_html += f"""
            <div class="card">
                <div class="card-inner">
                    <div class="card-header">
                        <div class="store-name">{store_name.upper()}</div>
                        <div class="card-badge">EMPLOYEE ID</div>
                    </div>
                    <div class="card-content">
                        <div class="card-left">
                            <div class="emp-name">{name}</div>
                            <div class="emp-field"><span class="label">Bagian:</span> <span class="val">{role}</span></div>
                            <div class="emp-field"><span class="label">NIK:</span> <span class="val">{nik}</span></div>
                        </div>
                        <div class="card-right">
                            <img class="qr-img" src="data:image/png;base64,{qr_b64}" alt="QR Code" />
                            <div class="qr-caption">SCAN ABSENSI</div>
                        </div>
                    </div>
                </div>
            </div>
            """

        html_document = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Cetak ID Card Karyawan - TOKOKU POS</title>
<style>
@page {{
    size: A4 portrait;
    margin: 10mm;
}}
body {{
    margin: 0;
    padding: 0;
    font-family: Arial, Helvetica, sans-serif;
    background: #f8fafc;
}}
.no-print-toolbar {{
    background: #0f172a;
    color: #ffffff;
    padding: 10px 20px;
    display: flex;
    justify-content: space-between;
    align-items: center;
}}
.no-print-toolbar button {{
    background: #0f766e;
    color: #ffffff;
    border: none;
    padding: 8px 16px;
    font-weight: bold;
    border-radius: 4px;
    cursor: pointer;
}}
.grid-container {{
    display: flex;
    flex-wrap: wrap;
    gap: 8mm;
    justify-content: flex-start;
    padding: 10mm;
    background: #ffffff;
}}
.card {{
    width: 85.6mm;
    height: 53.98mm;
    box-sizing: border-box;
    border: 1px dashed #cbd5e1;
    border-radius: 8px;
    overflow: hidden;
    page-break-inside: avoid;
    background: #ffffff;
    box-shadow: 0 2px 4px rgba(0,0,0,0.06);
}}
.card-inner {{
    width: 100%;
    height: 100%;
    box-sizing: border-box;
    background: linear-gradient(135deg, #093330 0%, #0f766e 100%);
    color: #ffffff;
    padding: 8px 12px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}}
.card-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 1px solid rgba(255,255,255,0.25);
    padding-bottom: 4px;
}}
.store-name {{
    font-size: 10px;
    font-weight: bold;
    color: #99f6e4;
    letter-spacing: 0.5px;
}}
.card-badge {{
    font-size: 7px;
    font-weight: bold;
    background: rgba(255,255,255,0.2);
    padding: 2px 6px;
    border-radius: 4px;
    letter-spacing: 0.5px;
}}
.card-content {{
    display: flex;
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    margin-top: 4px;
}}
.card-left {{
    flex: 1;
    padding-right: 8px;
}}
.emp-name {{
    font-size: 12px;
    font-weight: bold;
    color: #ffffff;
    margin-bottom: 4px;
    line-height: 1.2;
}}
.emp-field {{
    font-size: 9px;
    color: #e2e8f0;
    margin-bottom: 2px;
}}
.emp-field .label {{
    color: #99f6e4;
    font-weight: bold;
}}
.emp-field .val {{
    font-weight: bold;
}}
.card-right {{
    width: 72px;
    text-align: center;
    background: #ffffff;
    padding: 4px;
    border-radius: 6px;
}}
.qr-img {{
    width: 68px;
    height: 68px;
    display: block;
}}
.qr-caption {{
    font-size: 6px;
    font-weight: bold;
    color: #0f172a;
    margin-top: 2px;
    letter-spacing: 0.5px;
}}
@media print {{
    body {{ background: #ffffff; }}
    .no-print-toolbar {{ display: none; }}
    .grid-container {{ padding: 0; gap: 6mm; }}
    .card {{ box-shadow: none; border: 1px dashed #94a3b8; }}
}}
</style>
</head>
<body>
<div class="no-print-toolbar">
    <div><b>TOKOKU POS</b> &mdash; Lembar Cetak ID Card Karyawan ({len(users)} Kartu)</div>
    <button onclick="window.print()">🖨️ Cetak Dokumen</button>
</div>
<div class="grid-container">
    {cards_html}
</div>
</body>
</html>"""

        try:
            with tempfile.NamedTemporaryFile("w", delete=False, suffix=".html", encoding="utf-8") as f:
                f.write(html_document)
                temp_path = f.name
            webbrowser.open(f"file://{os.path.abspath(temp_path)}")
        except Exception as e:
            messagebox.showerror("Error", f"Gagal membuka pratinjau cetak ID Card:\n{e}", parent=self)
