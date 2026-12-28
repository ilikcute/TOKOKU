"""
⚡ TAMPILAN CETAK ID CARD KARYAWAN & QR CODE ABSENSI
=============================================================================
Menyediakan fitur pencetakan ID Card Karyawan standar industri ISO/IEC 7810 ID-1 (KTP / CR-80):
- Ukuran Kartu Standar: 8,56 cm x 5,4 cm (85,60 mm x 53,98 mm), mendukung Vertikal & Horizontal
- Susunan Vertikal Utama:
  1. Logo / Nama Perusahaan
  2. Foto Karyawan (Proporsi 6x8 / 3:4)
  3. Nama Karyawan
  4. NIK & Bagian (Role / Jabatan)
  5. QR Code (Alat Scan Absensi Masuk & Pulang)
- Panel Live Preview interaktif & Manajemen Foto Karyawan
- Dukungan Cetak Langsung Ukuran Kartu ISO/KTP maupun Lembar A4 Grid
=============================================================================
"""

import os
import io
import re
import html
import base64
import tempfile
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from typing import List, Optional, Dict, Any, Tuple
import customtkinter as ctk
from PIL import Image, ImageTk, ImageOps

from desktop.styles import (
    BG_MAIN, BG_SURFACE_CARD,
    BORDER_DEFAULT, BORDER_TEAL_ACCENT,
    COLOR_PRIMARY, COLOR_CYAN,
    FONT_NAME, FONT_SIZE_BODY, FONT_SIZE_H3, FONT_SUB_SECTION,
    INPUT_HEIGHT_MD,
    PRINT_IDCARD_DARK, PRINT_IDCARD_FRAME, PRINT_PAPER_WHITE,
    TEXT_ON_DARK, TEXT_PRIMARY, TEXT_SECONDARY, TEXT_SLATE_200, TEXT_TEAL_ACCENT,
    font_px, scale_dpi, setup_treeview_zebra_striping, get_zebra_tag
)
from desktop.spacing import SP_4, SP_8, SP_12, SP_16
from desktop.design_system import (
    build_action_toolbar, build_page_container, build_toolbar, build_card,
    create_combobox_input,
    ds_filter_label, ds_filter_combobox, ds_search_entry, ds_filter_button,
    make_toolbar_button,
)
from desktop.api_client import api_client, run_in_background, ForbiddenError
from desktop.config import client_config
from desktop.logger import get_logger
from desktop.views.button_helper import create_btn_secondary, create_btn_delete_outline, create_btn_primary
from desktop.views.modal_helper import ScrollableCardFrame
from desktop.styles import FONT_LABEL, FONT_SECTION, FONT_TITLE
from desktop.views.table_helper import sync_tree_empty_state, show_tree_loading

logger = get_logger("tokoku.gui.employee_id_card")

ORIENTATION_VERTICAL = "Vertikal (53.98 x 85.60 mm)"
ORIENTATION_HORIZONTAL = "Horizontal (85.60 x 53.98 mm)"
PAPER_ISO_KTP = "Kartu ISO/KTP (Langsung)"
PAPER_A4_GRID = "Lembar A4 (Grid)"
PHOTO_SIZE_6X8 = (180, 240)  # Proporsi tepat 6:8 (rasio 3:4 portrait)


def _decode_data_uri_image(data_uri: Optional[str]) -> Optional[Image.Image]:
    """Decode base64 Data URI image string menjadi PIL Image RGBA secara aman."""
    if not data_uri or not isinstance(data_uri, str):
        return None
    raw = data_uri.strip()
    if not raw.startswith("data:image/") or ";base64," not in raw:
        return None
    try:
        b64_part = raw.split(";base64,", 1)[1]
        img = Image.open(io.BytesIO(base64.b64decode(b64_part)))
        img = ImageOps.exif_transpose(img)
        return img.convert("RGBA")
    except Exception as exc:
        logger.debug("Gagal decode Data URI gambar: %s", exc)
        return None


def _prepare_photo_6x8_data_uri(img_source) -> str:
    """
    Potong/sesuaikan foto karyawan secara proporsional ke rasio 6:8 (3:4, 180x240 px)
    dan kembalikan sebagai Data URI JPEG yang ringkas untuk disimpan di database.
    """
    img = img_source if isinstance(img_source, Image.Image) else Image.open(img_source)
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        rgb = bg
    else:
        rgb = img.convert("RGB")

    cropped = ImageOps.fit(rgb, PHOTO_SIZE_6X8, Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    cropped.save(buf, format="JPEG", quality=88, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _user_initials(name: str) -> str:
    parts = [p for p in str(name or "").strip().split() if p]
    if not parts:
        return "ID"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


_SAFE_IMG_DATA_URI_RE = re.compile(r"^data:image/(?:png|jpe?g|webp|gif);base64,[A-Za-z0-9+/=\s]+$", re.IGNORECASE)


def _safe_data_uri(uri: Optional[str]) -> str:
    if isinstance(uri, str):
        raw = uri.strip()
        if _SAFE_IMG_DATA_URI_RE.match(raw):
            return html.escape(raw, quote=True)
    return ""


class EmployeeIdCardView(tk.Frame):
    """
    Tampilan Layar Utama Cetak ID Card Karyawan ISO/KTP ber-QR Code & Foto 6x8.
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
        self.photo_image_tk = None
        self.logo_image_tk = None

        self._build_ui()
        self._load_initial_data()

    def load_data(self):
        """Loader standar yang dipanggil saat beralih ke tab ini."""
        show_tree_loading(self.tree)
        self._load_users()

    def _build_ui(self):
        container = build_page_container(self)

        # 1. Unified Control Toolbar Card (2-Row Compact Toolbar)
        unified_card, u_inner = build_toolbar(container)

        # Row 1: Judul Modul
        r1 = tk.Frame(u_inner, bg=BG_SURFACE_CARD)
        r1.pack(fill="x", pady=(0, scale_dpi(SP_8)))

        tk.Label(
            r1, text="Cetak ID Card Karyawan (ISO/KTP) & QR Absensi",
            font=font_px(FONT_SIZE_H3, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        action_bar, grp_primary, _grp_sel, grp_data = build_action_toolbar(u_inner)

        self.btn_batch_print = make_toolbar_button(
            grp_primary, create_btn_secondary, text="Cetak ID Card Terpilih",
            command=self._print_selected_cards, size="md"
        )
        self._action_bar = action_bar
        self._toolbar_groups = (grp_primary, _grp_sel, grp_data)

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

        self.var_select_all = tk.BooleanVar(value=False)
        self.chk_all = ttk.Checkbutton(
            r2, text="Pilih Semua", variable=self.var_select_all,
            command=self._on_toggle_select_all
        )
        self.chk_all.pack(side="left", padx=(SP_4, SP_8))

        self.lbl_selected_count = tk.Label(
            r2, text="Terpilih: 0 Karyawan",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_selected_count.pack(side="right", padx=0)

        # 2. Main Content Split View (Kiri: Daftar Karyawan Tabel, Kanan: Live Card Preview)
        content_split = tk.Frame(container, bg=BG_MAIN)
        content_split.pack(fill="both", expand=True, pady=(0, SP_8))

        # --- KOLOM KIRI (Tabel Karyawan) ---
        left_card = build_card(content_split, expand=True, pady=(0, 0))
        left_card.pack(side="left", fill="both", expand=True, padx=(0, SP_8))

        tree_box = tk.Frame(left_card, bg=BG_SURFACE_CARD)
        tree_box.pack(fill="both", expand=True, padx=SP_8, pady=SP_8)

        columns_spec = (
            ("check", "Pilih", 45, "center"),
            ("no", "No.", 40, "center"),
            ("nik", "NIK", 90, "center"),
            ("name", "Nama Karyawan", 170, "w"),
            ("role", "Bagian / Role", 110, "center"),
            ("store", "Toko Penugasan", 125, "w"),
            ("photo", "Foto", 55, "center"),
            ("status", "Status", 70, "center"),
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
        self.tree.bind(
            "<Double-1>",
            lambda e: self._on_tree_double_click(e) if self.tree.identify_region(e.x, e.y) == "cell" else None,
        )

        # --- KOLOM KANAN (Live ID Card Preview Interaktif) ---
        right_card = build_card(content_split, expand=False, pady=(0, 0))
        right_card.pack(side="right", fill="y", padx=(SP_4, 0), before=left_card)
        right_card.configure(width=scale_dpi(416))
        right_card.pack_propagate(False)

        self._rc_scroll = ScrollableCardFrame(
            right_card, bg=BG_SURFACE_CARD, border_width=0,
            padx=scale_dpi(SP_16), pady=scale_dpi(SP_12),
        )
        self._rc_scroll.outer_frame.pack(fill="both", expand=True)
        rc_inner = self._rc_scroll

        tk.Label(
            rc_inner, text="Pratinjau Kartu (ISO/KTP 85,6 × 53,98 mm)",
            font=font_px(FONT_SIZE_H3, "bold"), fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD, anchor="w"
        ).pack(fill="x", pady=(0, scale_dpi(SP_12)))

        # Kontrol Orientasi & Kertas Cetak (label sama lebar, combobox rata, tinggi 40px, jarak 8px)
        opt_grid = tk.Frame(rc_inner, bg=BG_SURFACE_CARD)
        opt_grid.pack(fill="x", pady=(0, 0))
        opt_grid.columnconfigure(0, weight=0, minsize=scale_dpi(76))
        opt_grid.columnconfigure(1, weight=1)

        self.lbl_opt_orient = tk.Label(
            opt_grid, text="Orientasi",
            font=font_px(FONT_SIZE_BODY, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_opt_orient.grid(row=0, column=0, sticky="w", padx=(0, scale_dpi(SP_8)), pady=(0, scale_dpi(SP_8)))
        self._orient_wrap, self.cb_orientation = create_combobox_input(
            opt_grid,
            values=[ORIENTATION_VERTICAL, ORIENTATION_HORIZONTAL],
            height=INPUT_HEIGHT_MD,
            bg=BG_SURFACE_CARD,
        )
        self.cb_orientation.set(ORIENTATION_VERTICAL)
        self.cb_orientation.bind("<<ComboboxSelected>>", lambda _e: self._on_layout_change())
        self._orient_wrap.grid(row=0, column=1, sticky="ew", pady=(0, scale_dpi(SP_8)))

        self.lbl_opt_paper = tk.Label(
            opt_grid, text="Kertas",
            font=font_px(FONT_SIZE_BODY, "bold"), fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD, anchor="w"
        )
        self.lbl_opt_paper.grid(row=1, column=0, sticky="w", padx=(0, scale_dpi(SP_8)))
        self._paper_wrap, self.cb_paper_mode = create_combobox_input(
            opt_grid,
            values=[PAPER_ISO_KTP, PAPER_A4_GRID],
            height=INPUT_HEIGHT_MD,
            bg=BG_SURFACE_CARD,
        )
        self.cb_paper_mode.set(PAPER_ISO_KTP)
        self._paper_wrap.grid(row=1, column=1, sticky="ew")

        # Wadah Pratinjau Kartu Identitas Fisik (jarak 16px ke kontrol atas & tombol bawah)
        preview_holder = tk.Frame(rc_inner, bg=BG_SURFACE_CARD)
        preview_holder.pack(fill="x", pady=scale_dpi(SP_16))

        self.preview_card = ctk.CTkFrame(
            preview_holder,
            fg_color=PRINT_IDCARD_DARK,
            corner_radius=12,
            border_width=2,
            border_color=COLOR_PRIMARY,
            width=scale_dpi(240),
            height=scale_dpi(380)
        )
        self.preview_card.pack(anchor="center")
        self.preview_card.pack_propagate(False)

        self._rebuild_preview_layout()

        # Tombol Unggah / Hapus Foto & Cetak Kartu di Bawah Pratinjau (semua 40px, jarak 8px)
        btn_frame = tk.Frame(rc_inner, bg=BG_SURFACE_CARD)
        btn_frame.pack(fill="x", pady=(0, 0))

        btn_h = scale_dpi(INPUT_HEIGHT_MD)
        photo_btn_row = tk.Frame(btn_frame, bg=BG_SURFACE_CARD)
        photo_btn_row.pack(fill="x", pady=(0, scale_dpi(SP_8)))
        photo_btn_row.columnconfigure(0, weight=1)
        photo_btn_row.columnconfigure(1, weight=0)

        upload_holder = tk.Frame(photo_btn_row, height=btn_h, bg=BG_SURFACE_CARD)
        upload_holder.pack_propagate(False)
        upload_holder.grid(row=0, column=0, sticky="ew", padx=(0, scale_dpi(SP_8)))
        self.btn_upload_photo = create_btn_secondary(
            upload_holder, text="Unggah Foto",
            command=self._choose_photo, size="md"
        )
        (self.btn_upload_photo._geom_target() or self.btn_upload_photo).pack(fill="both", expand=True)

        remove_holder = tk.Frame(photo_btn_row, height=btn_h, bg=BG_SURFACE_CARD)
        remove_holder.pack_propagate(False)
        remove_holder.grid(row=0, column=1, sticky="ew")
        self.btn_remove_photo = create_btn_delete_outline(
            remove_holder, text="Hapus",
            command=self._remove_photo, size="md"
        )
        rem_target = self.btn_remove_photo._geom_target() or self.btn_remove_photo
        remove_holder.configure(width=self.btn_remove_photo.winfo_reqwidth() + (2 if rem_target is not self.btn_remove_photo else 0))
        rem_target.pack(fill="both", expand=True)
        self.btn_remove_photo.configure(state="disabled")

        print_holder = tk.Frame(btn_frame, height=btn_h, bg=BG_SURFACE_CARD)
        print_holder.pack_propagate(False)
        print_holder.pack(fill="x")
        self.btn_single_print = create_btn_primary(
            print_holder, text="Cetak Kartu Ini",
            command=self._print_single_card, size="md"
        )
        self.btn_single_print.pack(fill="both", expand=True)

    def _is_vertical_orientation(self, orientation: Optional[str] = None) -> bool:
        val = orientation if orientation is not None else self.cb_orientation.get()
        return val != ORIENTATION_HORIZONTAL

    def _rebuild_preview_layout(self):
        """Bangun ulang struktur widget pratinjau agar akurat untuk Vertikal maupun Horizontal."""
        for child in self.preview_card.winfo_children():
            child.destroy()

        is_vert = self._is_vertical_orientation()
        if is_vert:
            self.preview_card.configure(width=scale_dpi(240), height=scale_dpi(380))
        else:
            self.preview_card.configure(width=scale_dpi(356), height=scale_dpi(224))

        # 1. Header Kartu: (Logo / Nama Perusahaan)
        self.card_hdr = tk.Frame(self.preview_card, bg=COLOR_PRIMARY, padx=SP_8, pady=SP_4)
        self.card_hdr.pack(fill="x")

        hdr_left = tk.Frame(self.card_hdr, bg=COLOR_PRIMARY)
        hdr_left.pack(side="left", fill="x", expand=True)

        self.lbl_card_logo = tk.Label(hdr_left, bg=PRINT_PAPER_WHITE, bd=0)
        self.lbl_card_store_name = tk.Label(
            hdr_left, text="TOKOKU RETAIL SYSTEM",
            font=(FONT_NAME, -11 if is_vert else -12, "bold"),
            fg=TEXT_ON_DARK, bg=COLOR_PRIMARY, anchor="w", justify="left"
        )
        self.lbl_card_store_name.pack(side="left", fill="x", expand=True)

        if not is_vert:
            tk.Label(
                self.card_hdr, text="ID CARD",
                font=FONT_LABEL, fg=BORDER_TEAL_ACCENT, bg=COLOR_PRIMARY
            ).pack(side="right")

        card_body = tk.Frame(self.preview_card, bg=PRINT_IDCARD_DARK, padx=SP_8, pady=SP_8)
        card_body.pack(fill="both", expand=True)

        if is_vert:
            # Susunan Vertikal: (Logo/Nama Perusahaan) -> Photo 6x8 -> Nama -> NIK & Bagian -> QR
            photo_w, photo_h = scale_dpi(84), scale_dpi(112)
            photo_frame = tk.Frame(
                card_body, bg=PRINT_IDCARD_FRAME, width=photo_w, height=photo_h,
                highlightbackground=BORDER_TEAL_ACCENT, highlightthickness=1
            )
            photo_frame.pack(pady=(2, SP_4))
            photo_frame.pack_propagate(False)

            self.lbl_card_photo = tk.Label(
                photo_frame, text="ID", font=FONT_TITLE,
                fg=BORDER_TEAL_ACCENT, bg=PRINT_IDCARD_FRAME
            )
            self.lbl_card_photo.pack(fill="both", expand=True)

            self.lbl_card_emp_name = tk.Label(
                card_body, text="PILIH KARYAWAN",
                font=FONT_LABEL, fg=TEXT_ON_DARK, bg=PRINT_IDCARD_DARK,
                wraplength=scale_dpi(210), justify="center"
            )
            self.lbl_card_emp_name.pack(pady=(0, 0))

            self.lbl_card_nik = tk.Label(
                card_body, text="NIK: -",
                font=FONT_LABEL, fg=TEXT_SLATE_200, bg=PRINT_IDCARD_DARK
            )
            self.lbl_card_nik.pack()

            self.lbl_card_role = tk.Label(
                card_body, text="Bagian: -",
                font=FONT_LABEL, fg=TEXT_TEAL_ACCENT, bg=PRINT_IDCARD_DARK
            )
            self.lbl_card_role.pack(pady=(1, SP_4))

            self.qr_box = tk.Label(card_body, bg=PRINT_PAPER_WHITE, padx=4, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
            self.qr_box.pack(pady=(0, 0))

            tk.Label(
                card_body, text="SCAN ABSENSI",
                font=FONT_LABEL, fg=BORDER_TEAL_ACCENT, bg=PRINT_IDCARD_DARK
            ).pack(pady=(4, 0))
        else:
            # Susunan Horizontal: Header atas, bawah: Photo 6x8 | Nama, NIK & Bagian | QR Code
            row_body = tk.Frame(card_body, bg=PRINT_IDCARD_DARK)
            row_body.pack(fill="both", expand=True)

            photo_w, photo_h = scale_dpi(72), scale_dpi(96)
            photo_frame = tk.Frame(
                row_body, bg=PRINT_IDCARD_FRAME, width=photo_w, height=photo_h,
                highlightbackground=BORDER_TEAL_ACCENT, highlightthickness=1
            )
            photo_frame.pack(side="left", pady=4)
            photo_frame.pack_propagate(False)

            self.lbl_card_photo = tk.Label(
                photo_frame, text="ID", font=FONT_SECTION,
                fg=BORDER_TEAL_ACCENT, bg=PRINT_IDCARD_FRAME
            )
            self.lbl_card_photo.pack(fill="both", expand=True)

            info_col = tk.Frame(row_body, bg=PRINT_IDCARD_DARK, padx=SP_8)
            info_col.pack(side="left", fill="both", expand=True)

            self.lbl_card_emp_name = tk.Label(
                info_col, text="PILIH KARYAWAN",
                font=FONT_LABEL, fg=TEXT_ON_DARK, bg=PRINT_IDCARD_DARK,
                wraplength=scale_dpi(145), justify="left", anchor="w"
            )
            self.lbl_card_emp_name.pack(fill="x", pady=(8, 4))

            self.lbl_card_nik = tk.Label(
                info_col, text="NIK: -",
                font=FONT_LABEL, fg=TEXT_SLATE_200, bg=PRINT_IDCARD_DARK, anchor="w"
            )
            self.lbl_card_nik.pack(fill="x")

            self.lbl_card_role = tk.Label(
                info_col, text="Bagian: -",
                font=FONT_LABEL, fg=TEXT_TEAL_ACCENT, bg=PRINT_IDCARD_DARK, anchor="w"
            )
            self.lbl_card_role.pack(fill="x", pady=(0, 0))

            qr_col = tk.Frame(row_body, bg=PRINT_IDCARD_DARK)
            qr_col.pack(side="right", padx=(4, 0))

            self.qr_box = tk.Label(qr_col, bg=PRINT_PAPER_WHITE, padx=4, pady=4, relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDER_DEFAULT)
            self.qr_box.pack(pady=(4, 0))

            tk.Label(
                qr_col, text="SCAN ABSENSI",
                font=(FONT_NAME, -9, "bold"), fg=BORDER_TEAL_ACCENT, bg=PRINT_IDCARD_DARK
            ).pack(pady=(4, 0))

    def _on_layout_change(self):
        self._rebuild_preview_layout()
        if self.current_preview_user:
            self._show_user_card(self.current_preview_user)
        if hasattr(self, "_rc_scroll"):
            self.after_idle(self._rc_scroll._sync_scroll)

    def _fetch_hr_stores_and_users(self, fallback_stores=None):
        stores = api_client.get_stores() or fallback_stores or []
        try:
            users = api_client.get_users(include_photo=True) or []
        except ForbiddenError:
            opts = api_client.get_attendance_staff_options(include_photo=True) or {}
            users = opts.get("users", []) if isinstance(opts, dict) else []
            if not stores and isinstance(opts, dict):
                stores = opts.get("stores", []) or []
        return stores, users

    def _load_initial_data(self):
        def _fetch():
            return self._fetch_hr_stores_and_users()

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
            self.cb_store.set(store_vals[def_idx + 1] if def_idx >= 0 else store_vals[0])

            roles = sorted(list(set(u.get("role_name", "-") for u in users if u.get("role_name"))))
            self.cb_role.configure(values=["Semua Bagian"] + roles)
            self.cb_role.set("Semua Bagian")

            self._apply_filters()

        run_in_background(_fetch, on_done=_on_done, on_error=lambda e: None, root=self)

    def _load_users(self):
        def _fetch():
            return self._fetch_hr_stores_and_users(fallback_stores=self.stores_data)

        def _on_done(res):
            if not self.winfo_exists():
                return
            stores, users = res
            if stores:
                self.stores_data = stores
            self.users_data = users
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
            check_mark = "[x]" if u_id in self.selected_user_ids else "[ ]"

            from desktop.locale_id import mask_nik_display
            can_view_nik = bool(
                hasattr(self.main_app, "has_permission")
                and self.main_app.has_permission(["settings_rbac", "attendance_manage"])
            )
            nik = mask_nik_display(str(u.get("nik")) if u.get("nik") else u.get("display_nik"), can_view_full=can_view_nik)
            name = u.get("full_name") or u.get("username") or "-"
            role = u.get("role_name") or "-"
            store = u.get("store_name") or "Semua Cabang"
            foto = "Ada" if u.get("photo") else "-"
            status = "Aktif" if u.get("is_active", True) else "Nonaktif"

            zebra_tag = get_zebra_tag(i)
            self.tree.insert(
                "", "end", iid=str(u_id),
                values=(check_mark, i + 1, nik, name, role, store, foto, status),
                tags=(zebra_tag,)
            )

        self._update_selection_counter()

        if self.filtered_users:
            filtered_ids = {u.get("id") for u in self.filtered_users}
            if not self.current_preview_user or self.current_preview_user.get("id") not in filtered_ids:
                self._show_user_card(self.filtered_users[0])
                self.tree.selection_set(str(self.filtered_users[0].get("id")))
        sync_tree_empty_state(self.tree, title='Belum ada data karyawan', subtitle='Muat ulang daftar karyawan untuk mencetak kartu identitas.', action_text='Muat Ulang', on_action=self.load_data)

    def _update_selection_counter(self):
        count = len(self.selected_user_ids)
        tot = len(self.filtered_users)
        self.lbl_selected_count.configure(text=f"Terpilih: {count} dari {tot} Karyawan")
        if count > 0:
            self.btn_batch_print.configure(text=f"Cetak ID Card ({count} Terpilih)")
        else:
            self.btn_batch_print.configure(text="Cetak Seluruh Karyawan")

    def _on_toggle_select_all(self):
        if self.var_select_all.get():
            self.selected_user_ids = {u.get("id") for u in self.filtered_users}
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

    def _resolve_store_for_user(self, user: Dict[str, Any]) -> Tuple[str, Optional[str]]:
        """Ambil (nama_toko, logo_data_uri) dari penugasan user atau toko aktif."""
        u_store_id = user.get("store_id")
        store = next((s for s in self.stores_data if s.get("id") == u_store_id), None)
        if not store:
            cur_id = client_config.get("store_id", 1)
            store = next((s for s in self.stores_data if s.get("id") == cur_id), None)

        store_name = user.get("store_name")
        if (not store_name or store_name == "Semua Cabang") and store:
            store_name = store.get("name")
        if not store_name or store_name == "Semua Cabang":
            store_name = "TOKOKU POS"

        return store_name, (store.get("logo") if store else None)

    def _show_user_card(self, user: Dict[str, Any]):
        self.current_preview_user = user
        u_id = user.get("id", 0)
        name = user.get("full_name") or user.get("username") or "-"
        nik = str(user.get("nik")) if user.get("nik") else (user.get("display_nik") or "-")
        role = user.get("role_name") or "-"
        is_vert = self._is_vertical_orientation()

        store_name, store_logo = self._resolve_store_for_user(user)
        self.lbl_card_store_name.configure(text=store_name.upper())

        # Render Logo Perusahaan di Header jika tersedia
        logo_img = _decode_data_uri_image(store_logo)
        if logo_img is not None:
            logo_size = scale_dpi(22)
            logo_bg = Image.new("RGBA", (logo_size, logo_size), (255, 255, 255, 255))
            logo_resized = ImageOps.contain(logo_img, (logo_size - 2, logo_size - 2), Image.Resampling.LANCZOS)
            offset = ((logo_size - logo_resized.width) // 2, (logo_size - logo_resized.height) // 2)
            logo_bg.paste(logo_resized, offset, logo_resized)
            self.logo_image_tk = ImageTk.PhotoImage(logo_bg, master=self)
            self.lbl_card_logo.configure(image=self.logo_image_tk)
            self.lbl_card_logo.pack(side="left", before=self.lbl_card_store_name, padx=(0, SP_4))
        else:
            self.logo_image_tk = None
            self.lbl_card_logo.configure(image="")
            self.lbl_card_logo.pack_forget()

        # Render Foto Karyawan (Proporsi 6:8) atau inisial fallback
        photo_img = _decode_data_uri_image(user.get("photo"))
        if photo_img is not None:
            target_px = (scale_dpi(84), scale_dpi(112)) if is_vert else (scale_dpi(72), scale_dpi(96))
            photo_fit = ImageOps.fit(photo_img.convert("RGB"), target_px, Image.Resampling.LANCZOS)
            self.photo_image_tk = ImageTk.PhotoImage(photo_fit, master=self)
            self.lbl_card_photo.configure(image=self.photo_image_tk, text="")
        else:
            self.photo_image_tk = None
            self.lbl_card_photo.configure(image="", text=_user_initials(name))

        self.btn_remove_photo.configure(state="normal" if user.get("photo") else "disabled")

        self.lbl_card_emp_name.configure(text=name.upper())
        self.lbl_card_nik.configure(text=f"NIK: {nik}")
        self.lbl_card_role.configure(text=f"Bagian: {role}")

        # QR Code Generator
        import qrcode
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=5,
            border=1
        )
        qr.add_data(f"TOKOKU:EMP:{u_id}")
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color=PRINT_IDCARD_DARK, back_color="white").convert("RGB")
        qr_px = scale_dpi(66) if is_vert else scale_dpi(70)
        qr_img = qr_img.resize((qr_px, qr_px), Image.Resampling.NEAREST)

        self.qr_pil = qr_img
        self.qr_image_tk = ImageTk.PhotoImage(qr_img, master=self)
        self.qr_box.configure(image=self.qr_image_tk)

    def _choose_photo(self):
        if not self.current_preview_user:
            messagebox.showwarning("Peringatan", "Pilih karyawan terlebih dahulu sebelum mengunggah foto.", parent=self)
            return
        file_path = filedialog.askopenfilename(
            parent=self,
            title="Pilih Foto Karyawan (otomatis dipotong rasio 6x8)",
            filetypes=[("Gambar", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Semua File", "*.*")]
        )
        if not file_path:
            return
        try:
            data_uri = _prepare_photo_6x8_data_uri(file_path)
        except Exception as exc:
            messagebox.showerror("Error", f"Gagal memproses file foto:\n{exc}", parent=self)
            return
        self._save_user_photo(self.current_preview_user["id"], data_uri)

    def _remove_photo(self):
        if not self.current_preview_user:
            return
        if not messagebox.askyesno("Konfirmasi", "Hapus foto karyawan ini?", parent=self):
            return
        self._save_user_photo(self.current_preview_user["id"], None)

    def _save_user_photo(self, user_id: int, photo_data_uri: Optional[str]):
        self.btn_upload_photo.configure(state="disabled")
        self.btn_remove_photo.configure(state="disabled")

        def _work():
            return api_client.update_user_photo(user_id, photo_data_uri)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_upload_photo.configure(state="normal")
            saved_photo = res.get("photo") if isinstance(res, dict) else photo_data_uri
            for u in self.users_data:
                if u.get("id") == user_id:
                    u["photo"] = saved_photo
                    if self.current_preview_user and self.current_preview_user.get("id") == user_id:
                        self.current_preview_user = u
            self._render_table()
            if self.current_preview_user and self.current_preview_user.get("id") == user_id:
                self._show_user_card(self.current_preview_user)
                self.tree.selection_set(str(user_id))

        def _on_err(err):
            if not self.winfo_exists():
                return
            self.btn_upload_photo.configure(state="normal")
            self.btn_remove_photo.configure(
                state="normal" if (self.current_preview_user and self.current_preview_user.get("photo")) else "disabled"
            )
            messagebox.showerror("Gagal Simpan Foto", str(err), parent=self)

        run_in_background(_work, on_done=_on_done, on_error=_on_err, root=self)

    def _generate_qr_base64(self, user_id: int) -> str:
        import qrcode
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=6,
            border=2
        )
        qr.add_data(f"TOKOKU:EMP:{user_id}")
        qr.make(fit=True)
        img = qr.make_image(fill_color=PRINT_IDCARD_DARK, back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def _print_single_card(self):
        if not self.current_preview_user:
            messagebox.showwarning("Peringatan", "Pilih karyawan terlebih dahulu untuk dicetak!", parent=self)
            return
        self._build_and_open_html_cards([self.current_preview_user])

    def _print_selected_cards(self):
        if self.selected_user_ids:
            targets = [u for u in self.filtered_users if u.get("id") in self.selected_user_ids]
        else:
            targets = self.filtered_users

        if not targets:
            messagebox.showwarning("Peringatan", "Tidak ada data karyawan yang dipilih untuk dicetak!", parent=self)
            return

        self._build_and_open_html_cards(targets)

    def _build_and_open_html_cards(
        self,
        users: List[Dict[str, Any]],
        open_browser: bool = True,
        orientation: Optional[str] = None,
        paper_mode: Optional[str] = None,
    ) -> Optional[str]:
        """
        Membangun dokumen HTML siap cetak ukuran standar ISO/IEC 7810 ID-1 (KTP / CR-80:
        85,60 mm x 53,98 mm) dalam mode Vertikal maupun Horizontal, lengkap dengan
        susunan: (Logo/Nama Perusahaan) -> Foto 6x8 (3:4) -> Nama -> NIK & Bagian -> QR Absensi.
        """
        is_vert = self._is_vertical_orientation(orientation)
        selected_paper = paper_mode if paper_mode is not None else self.cb_paper_mode.get()
        is_iso_direct = selected_paper != PAPER_A4_GRID

        card_w_mm = "53.98mm" if is_vert else "85.60mm"
        card_h_mm = "85.60mm" if is_vert else "53.98mm"
        page_rule = (
            f"size: {card_w_mm} {card_h_mm}; margin: 0;"
            if is_iso_direct
            else "size: A4 portrait; margin: 10mm;"
        )

        cards_html = ""
        for u in users:
            u_id = u.get("id", 0)
            raw_name = (u.get("full_name") or u.get("username") or "-").upper()
            raw_nik = str(u.get("nik")) if u.get("nik") else (u.get("display_nik") or "-")
            raw_role = u.get("role_name") or "-"
            raw_store_name, store_logo = self._resolve_store_for_user(u)

            name_esc = html.escape(raw_name, quote=True)
            nik_esc = html.escape(raw_nik, quote=True)
            role_esc = html.escape(raw_role, quote=True)
            store_esc = html.escape(raw_store_name.upper(), quote=True)
            initials_esc = html.escape(_user_initials(raw_name), quote=True)

            safe_logo = _safe_data_uri(store_logo)
            logo_html = (
                f'<img class="store-logo" src="{safe_logo}" alt="Logo" />'
                if safe_logo else ""
            )

            safe_photo = _safe_data_uri(u.get("photo"))
            photo_html = (
                f'<img class="emp-photo" src="{safe_photo}" alt="Foto {name_esc}" />'
                if safe_photo
                else f'<div class="photo-placeholder">{initials_esc}</div>'
            )

            qr_b64 = self._generate_qr_base64(u_id)

            if is_vert:
                cards_html += f"""
            <div class="card card-vertical">
                <div class="card-inner card-inner-vert">
                    <div class="card-header card-header-vert">
                        {logo_html}
                        <div class="store-name">{store_esc}</div>
                    </div>
                    <div class="photo-wrap-vert">{photo_html}</div>
                    <div class="emp-info-vert">
                        <div class="emp-name">{name_esc}</div>
                        <div class="emp-field"><span class="label">NIK:</span> <span class="val">{nik_esc}</span></div>
                        <div class="emp-field"><span class="label">Bagian:</span> <span class="val">{role_esc}</span></div>
                    </div>
                    <div class="qr-box-vert">
                        <img class="qr-img" src="data:image/png;base64,{qr_b64}" alt="QR Code" />
                        <div class="qr-caption">SCAN ABSENSI</div>
                    </div>
                </div>
            </div>
            """
            else:
                cards_html += f"""
            <div class="card card-horizontal">
                <div class="card-inner card-inner-horiz">
                    <div class="card-header">
                        <div class="header-brand">
                            {logo_html}
                            <div class="store-name">{store_esc}</div>
                        </div>
                        <div class="card-badge">ID CARD</div>
                    </div>
                    <div class="card-content">
                        <div class="photo-wrap-horiz">{photo_html}</div>
                        <div class="card-center">
                            <div class="emp-name">{name_esc}</div>
                            <div class="emp-field"><span class="label">NIK:</span> <span class="val">{nik_esc}</span></div>
                            <div class="emp-field"><span class="label">Bagian:</span> <span class="val">{role_esc}</span></div>
                        </div>
                        <div class="card-right">
                            <img class="qr-img" src="data:image/png;base64,{qr_b64}" alt="QR Code" />
                            <div class="qr-caption">SCAN ABSENSI</div>
                        </div>
                    </div>
                </div>
            </div>
            """

        if is_iso_direct:
            print_layout_css = f"""
    .grid-container {{ display: block; padding: 0; margin: 0; background: #ffffff; }}
    .card {{
        border: none;
        border-radius: 0;
        box-shadow: none;
        margin: 0;
        page-break-after: always;
        break-after: page;
    }}
    .card:last-child {{ page-break-after: auto; break-after: auto; }}"""
        else:
            print_layout_css = """
    .grid-container { padding: 0; gap: 6mm; }
    .card { box-shadow: none; border: 1px dashed #94a3b8; }"""

        mode_label = "Vertikal" if is_vert else "Horizontal"
        paper_label = f"{card_w_mm} x {card_h_mm}" + (" (ISO/KTP)" if is_iso_direct else " (Lembar A4 Grid)")

        html_document = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Cetak ID Card Karyawan ({mode_label}) - TOKOKU POS</title>
<style>
@page {{
    {page_rule}
}}
* {{
    box-sizing: border-box;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
}}
body {{
    margin: 0;
    padding: 0;
    font-family: Arial, Helvetica, sans-serif;
    background: #e2e8f0;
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
    background: #0369a1;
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
    justify-content: center;
    padding: 10mm;
}}
.card {{
    width: {card_w_mm};
    height: {card_h_mm};
    border: 1px dashed #94a3b8;
    border-radius: 3mm;
    overflow: hidden;
    page-break-inside: avoid;
    break-inside: avoid;
    background: #ffffff;
    box-shadow: 0 2px 6px rgba(0,0,0,0.12);
}}
.card-inner {{
    width: 100%;
    height: 100%;
    background: linear-gradient(155deg, #0c4a6e 0%, #0369a1 100%);
    color: #ffffff;
    overflow: hidden;
}}
.card-inner-vert {{
    padding: 2.5mm 3mm;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: space-between;
    text-align: center;
}}
.card-inner-horiz {{
    padding: 2.5mm 3.5mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
}}
.card-header {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    border-bottom: 0.3mm solid rgba(255,255,255,0.28);
    padding-bottom: 1.5mm;
}}
.card-header-vert {{
    width: 100%;
    justify-content: center;
    gap: 2mm;
}}
.header-brand {{
    display: flex;
    align-items: center;
    gap: 2mm;
    min-width: 0;
}}
.store-logo {{
    width: 6.5mm;
    height: 6.5mm;
    object-fit: contain;
    background: #ffffff;
    border-radius: 1mm;
    padding: 0.4mm;
    flex-shrink: 0;
}}
.store-name {{
    font-size: 7.5pt;
    font-weight: bold;
    color: #ffffff;
    letter-spacing: 0.2px;
    line-height: 1.15;
    overflow: hidden;
    text-overflow: ellipsis;
}}
.card-badge {{
    font-size: 5.5pt;
    font-weight: bold;
    color: #99f6e4;
    background: rgba(255,255,255,0.18);
    padding: 0.8mm 2mm;
    border-radius: 1mm;
    letter-spacing: 0.4px;
    flex-shrink: 0;
}}
/* Foto Karyawan tepat proporsi 6:8 (3:4 portrait) */
.photo-wrap-vert {{
    display: flex;
    justify-content: center;
    align-items: center;
    margin-top: 0.5mm;
}}
.photo-wrap-horiz {{
    flex-shrink: 0;
}}
.emp-photo, .photo-placeholder {{
    width: 21mm;
    height: 28mm;
    aspect-ratio: 3 / 4;
    border-radius: 1.8mm;
    border: 0.45mm solid #99f6e4;
    display: block;
}}
.emp-photo {{
    object-fit: cover;
    background: #ffffff;
}}
.photo-placeholder {{
    background: #0f4c46;
    color: #99f6e4;
    font-weight: bold;
    font-size: 14pt;
    display: flex;
    align-items: center;
    justify-content: center;
}}
.emp-info-vert {{
    width: 100%;
    text-align: center;
}}
.card-inner-vert .emp-name {{
    font-size: 8.5pt;
    font-weight: bold;
    color: #ffffff;
    line-height: 1.15;
    margin-bottom: 1mm;
    word-break: break-word;
}}
.card-inner-vert .emp-field {{
    font-size: 6.8pt;
    color: #e2e8f0;
    line-height: 1.25;
}}
.card-content {{
    display: flex;
    flex-direction: row;
    align-items: center;
    justify-content: space-between;
    gap: 2.5mm;
    flex: 1;
    margin-top: 1.5mm;
}}
.card-center {{
    flex: 1;
    min-width: 0;
}}
.card-inner-horiz .emp-name {{
    font-size: 9pt;
    font-weight: bold;
    color: #ffffff;
    margin-bottom: 1.5mm;
    line-height: 1.15;
    word-break: break-word;
}}
.card-inner-horiz .emp-field {{
    font-size: 7pt;
    color: #e2e8f0;
    margin-bottom: 0.8mm;
}}
.emp-field .label {{
    color: #99f6e4;
    font-weight: bold;
}}
.emp-field .val {{
    font-weight: bold;
}}
.qr-box-vert, .card-right {{
    background: #ffffff;
    padding: 1.2mm;
    border-radius: 1.5mm;
    text-align: center;
    flex-shrink: 0;
}}
.card-inner-vert .qr-img {{
    width: 17mm;
    height: 17mm;
    display: block;
    margin: 0 auto;
}}
.card-inner-horiz .qr-img {{
    width: 18mm;
    height: 18mm;
    display: block;
    margin: 0 auto;
}}
.qr-caption {{
    font-size: 4.5pt;
    font-weight: bold;
    color: #0f172a;
    margin-top: 0.5mm;
    letter-spacing: 0.4px;
}}
@media print {{
    body {{ background: #ffffff; margin: 0; }}
    .no-print-toolbar {{ display: none; }}
    {print_layout_css}
}}
</style>
</head>
<body>
<div class="no-print-toolbar">
    <div><b>TOKOKU POS</b> &mdash; Cetak ID Card {html.escape(mode_label)} &bull; {html.escape(paper_label)} ({len(users)} Kartu)</div>
    <button onclick="window.print()">Cetak Dokumen</button>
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
            if open_browser:
                webbrowser.open(f"file://{os.path.abspath(temp_path)}")
            return temp_path
        except Exception as e:
            messagebox.showerror("Error", f"Gagal membuka pratinjau cetak ID Card:\n{e}", parent=self)
            return None
