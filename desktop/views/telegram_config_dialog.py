import html
import logging
import tkinter as tk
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
from desktop.secrets_store import has_encryption_key, save_encrypted_token
from desktop.spacing import SP_0, SP_2, SP_4, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_INFO,
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_BLUE,
    COLOR_PRIMARY_SOFT,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    FONT_SIZE_H3,
    INPUT_HEIGHT_MD,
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
from desktop.telegram_notifier import (
    DEV_CHAT_ID,
    get_active_bot_token,
    get_telegram_recipients,
    is_configured_bot_token,
    redact_telegram_token,
    send_telegram_msg,
)
from desktop.views.button_helper import (
    create_bordered_button,
    create_btn_danger,
    create_btn_primary,
)
from desktop.views.modal_helper import ScrollableCardFrame, StandardModal
from desktop.views.pagination_helper import TablePaginator

logger = logging.getLogger(__name__)


def _resolve_screen_bounds(widget):
    """Mengembalikan ukuran area monitor aktif dengan batas winfo_screenwidth/height."""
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


def _configure_telegram_styles(widget):
    """Konfigurasi ttk styles terpadu untuk dialog Telegram berbasis token tema."""
    body_font = font_px(FONT_SIZE_BODY)
    bold_font = font_px(FONT_SIZE_BODY, "bold")
    widget.option_add("*TCombobox*Listbox.font", body_font)

    st = ttk.Style(widget)
    st.configure(
        "Telegram.TCombobox",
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
        "Telegram.TCombobox",
        bordercolor=[("disabled", BORDER_DEFAULT), ("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        lightcolor=[("disabled", BORDER_DEFAULT), ("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
        fieldbackground=[("disabled", BG_INPUT_MUTED), ("readonly", BG_INPUT_FIELD)],
        foreground=[("disabled", TEXT_MUTED)],
        selectbackground=[("readonly", BG_INPUT_FIELD), ("disabled", BG_INPUT_MUTED)],
        selectforeground=[("readonly", TEXT_PRIMARY), ("disabled", TEXT_MUTED)],
        borderwidth=[("focus", 2), ("!focus", 1)],
    )
    st.configure(
        "Telegram.TCheckbutton",
        background=BG_MODAL_CANVAS,
        foreground=TEXT_PRIMARY,
        font=body_font,
    )
    st.map(
        "Telegram.TCheckbutton",
        background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )
    st.configure(
        "Telegram.TNotebook",
        background=BG_MODAL_CANVAS,
        borderwidth=0,
        tabmargins=[SP_0, SP_0, SP_0, SP_0],
    )
    st.configure(
        "Telegram.TNotebook.Tab",
        font=bold_font,
        padding=[scale_dpi(SP_16), scale_dpi(SP_8)],
        background=BG_INPUT_MUTED,
        foreground=TEXT_SECONDARY,
        borderwidth=1,
    )
    st.map(
        "Telegram.TNotebook.Tab",
        background=[("selected", BG_MODAL_CANVAS), ("active", COLOR_PRIMARY_SOFT)],
        foreground=[("selected", COLOR_PRIMARY), ("active", COLOR_PRIMARY)],
    )
    st.configure(
        "Telegram.Treeview",
        font=body_font,
        rowheight=scale_dpi(32),
        background=BG_SURFACE_CARD,
        fieldbackground=BG_SURFACE_CARD,
        foreground=TEXT_PRIMARY,
        borderwidth=0,
    )
    st.configure(
        "Telegram.Treeview.Heading",
        font=bold_font,
        background=BG_INPUT_MUTED,
        foreground=TEXT_PRIMARY,
        relief="flat",
        borderwidth=0,
        padding=[scale_dpi(SP_8), scale_dpi(SP_4)],
    )
    st.map(
        "Telegram.Treeview.Heading",
        background=[("active", COLOR_PRIMARY_SOFT)],
    )


def _set_text_input_state(ent, state="normal", fg=TEXT_PRIMARY):
    """Sinkronkan state dan warna latar/bingkai wrapper Entry."""
    wrap = getattr(ent, "_border_wrap", None)
    if state in ("readonly", "disabled"):
        ent.configure(
            state=state,
            fg=fg,
            readonlybackground=BG_INPUT_MUTED,
            disabledbackground=BG_INPUT_MUTED,
            disabledforeground=TEXT_MUTED,
        )
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
    else:
        ent.configure(state="normal", fg=fg, bg=BG_INPUT_FIELD)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_FIELD, highlightbackground=BORDER_CONTROL, highlightthickness=1)


def _attach_auto_scrollbars(container, tree):
    """Pasang Treeview dan scrollbar horizontal/vertikal auto-hide dalam grid penuh."""
    container.rowconfigure(0, weight=1)
    container.columnconfigure(0, weight=1)

    scroll_y = ttk.Scrollbar(container, orient="vertical", command=tree.yview)
    scroll_x = ttk.Scrollbar(container, orient="horizontal", command=tree.xview)

    def _sync_y(first, last):
        scroll_y.set(first, last)
        try:
            if float(first) <= 0.0 and float(last) >= 1.0:
                scroll_y.grid_remove()
            else:
                scroll_y.grid()
        except Exception:
            pass

    def _sync_x(first, last):
        scroll_x.set(first, last)
        try:
            if float(first) <= 0.0 and float(last) >= 1.0:
                scroll_x.grid_remove()
            else:
                scroll_x.grid()
        except Exception:
            pass

    tree.configure(yscrollcommand=_sync_y, xscrollcommand=_sync_x)
    tree.grid(row=0, column=0, sticky="nsew")
    scroll_y.grid(row=0, column=1, sticky="ns")
    scroll_x.grid(row=1, column=0, sticky="ew")
    scroll_y.grid_remove()
    scroll_x.grid_remove()


def _field_label(parent, text):
    lbl = tk.Label(
        parent,
        text=text,
        font=font_px(FONT_SIZE_BODY, "bold"),
        fg=TEXT_SECONDARY,
        bg=BG_MODAL_CANVAS,
        anchor="w",
    )
    lbl.pack(fill="x", pady=(SP_0, SP_4))
    return lbl


class TelegramConfigDialog(StandardModal):
    """
    StandardModal: Dialog Konfigurasi API Telegram & Penerima Notifikasi.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu tombol primary.
    """

    def __init__(self, parent, on_saved=None):
        eff_sw, eff_sh = _resolve_screen_bounds(parent)
        dpi = max(1.0, float(_styles.DPI_SCALE))
        dlg_w = min(1180, max(980, int((eff_sw - scale_dpi(40)) / dpi)))
        dlg_h = min(820, max(520, int((eff_sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))

        super().__init__(
            parent,
            title="Pengaturan Bot & API Notifikasi Telegram",
            width=dlg_w,
            height=dlg_h,
            resizable=True,
            scrollable=False,
        )
        self.on_saved = on_saved

        self.recipients_list = get_telegram_recipients()
        self.selected_recipient = None
        self._eligible_users = []
        self._last_otp_code = ""
        self._server_has_token = False
        self._server_poller_running = False

        self._build_ui()
        self._load_recipients_table()
        self._refresh_interactive_data()

        if self.recipients_list:
            self._fill_form(self.recipients_list[0])

        self._fit_dialog_geometry()
        self.after_idle(self._fit_dialog_geometry)

    def _fit_dialog_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            eff_sw, eff_sh = _resolve_screen_bounds(self)
            max_w = max(scale_dpi(720), eff_sw - scale_dpi(40))
            max_h = max(scale_dpi(440), int(eff_sh * MODAL_MAX_HEIGHT_RATIO))
            target_w = min(self.modal_width, max_w)
            target_h = min(self.modal_height, max_h)
            self.modal_width = target_w
            self.modal_height = target_h
            self.geometry(f"{target_w}x{target_h}")
            center_window(self, target_w, target_h, self.parent)
            if hasattr(self, "_left_scroll"):
                self._left_scroll._sync_scroll()
        except Exception:
            pass

    def _build_ui(self):
        _configure_telegram_styles(self)
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        h3_font = font_px(FONT_SIZE_H3, "bold")
        mono_bold_font = font_px(FONT_SIZE_BODY, "bold", family=FONT_MONO_NAME)

        # 1. FOOTER: Batal (kiri) -> Simpan Pengaturan Telegram (satu primary tunggal kanan)
        self.btn_save_all = create_btn_primary(
            self.bottom_bar,
            text="Simpan Pengaturan Telegram",
            size="md",
            command=self._do_save_all,
        )
        self.btn_save_all.pack(side="right", padx=(SP_8, SP_0))
        self._sync_footer_order()

        # 2. MAIN SPLIT BODY (grid penuh sticky="nsew", weight=1)
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=5, uniform="tg_split")
        body.columnconfigure(1, weight=6, uniform="tg_split")

        # --- PANEL KIRI: KREDENSIAL BOT & FORM PENERIMA (1 ScrollableCardFrame auto-hide) ---
        self._left_scroll = ScrollableCardFrame(body, bg=BG_MODAL_CANVAS, border_width=0)
        self._left_scroll.outer_frame.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_16))
        form = tk.Frame(self._left_scroll, bg=BG_MODAL_CANVAS, padx=SP_4, pady=SP_0)
        form.pack(fill="both", expand=True)
        self.after_idle(lambda: self._left_scroll.canvas.yview_moveto(0.0) if self.winfo_exists() else None)

        # Seksi 1: Kredensial Bot Telegram
        tk.Label(
            form,
            text="Kredensial Bot Telegram",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        _field_label(form, "HTTP API Token")
        tok_row = tk.Frame(form, bg=BG_MODAL_CANVAS)
        tok_row.pack(fill="x", pady=(SP_0, SP_4))
        tok_row.columnconfigure(0, weight=1)

        tok_wrap, self.ent_bot_token = create_text_input(
            tok_row,
            font=mono_bold_font,
            height=INPUT_HEIGHT_MD,
            pad_x=SP_12,
        )
        self.ent_bot_token.configure(show="*", fg=COLOR_BLUE)
        tok_wrap.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_8))
        self.ent_bot_token.insert(0, get_active_bot_token())

        self.var_show_token = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            tok_row,
            text="Lihat",
            variable=self.var_show_token,
            style="Telegram.TCheckbutton",
            command=self._toggle_token_visibility,
        ).grid(row=0, column=1, sticky="e")

        lbl_tok_hint = tk.Label(
            form,
            text="Masukkan Bot Token dari @BotFather, lalu klik Simpan Pengaturan Telegram.",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
            justify="left",
        )
        lbl_tok_hint.pack(fill="x", pady=(SP_0, SP_8))
        auto_wrap_label(lbl_tok_hint, margin=SP_4, min_width=180)

        bot_meta = tk.Frame(form, bg=BG_MODAL_CANVAS)
        bot_meta.pack(fill="x", pady=(SP_0, SP_8))
        bot_meta.columnconfigure(1, weight=1)

        tk.Label(
            bot_meta,
            text="Username Bot:",
            font=bold_font,
            fg=TEXT_SECONDARY,
            bg=BG_MODAL_CANVAS,
        ).grid(row=0, column=0, sticky="w", padx=(SP_0, SP_8))

        self.lbl_bot_name = tk.Label(
            bot_meta,
            text="(belum diuji)",
            font=body_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        )
        self.lbl_bot_name.grid(row=0, column=1, sticky="ew", padx=(SP_0, SP_8))

        test_bot_wrap, self.btn_test_bot = create_bordered_button(
            bot_meta,
            text="Tes Koneksi Bot",
            variant="secondary",
            size="sm",
            command=self._test_bot_connection,
        )
        test_bot_wrap.grid(row=0, column=2, sticky="e")

        if not has_encryption_key():
            lbl_enc_warn = tk.Label(
                form,
                text=(
                    "PERHATIAN: TELEGRAM_ENCRYPTION_KEY belum disetel di .env. "
                    "Token hanya aktif untuk sesi ini dan tidak tersimpan setelah restart."
                ),
                font=caption_font,
                fg=COLOR_RED,
                bg=BG_MODAL_CANVAS,
                anchor="w",
                justify="left",
            )
            lbl_enc_warn.pack(fill="x", pady=(SP_0, SP_8))
            auto_wrap_label(lbl_enc_warn, margin=SP_4, min_width=180)

        self.var_bot_interactive = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            form,
            text="Aktifkan Bot Interaktif (/menu, /omzet, /kas, /stok_kritis, /export)",
            variable=self.var_bot_interactive,
            style="Telegram.TCheckbutton",
        ).pack(anchor="w", pady=(SP_0, SP_4))

        self.lbl_poller_status = tk.Label(
            form,
            text="Status Bot Server: (mode lokal / belum tersinkronisasi)",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
            justify="left",
        )
        self.lbl_poller_status.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(self.lbl_poller_status, margin=SP_4, min_width=180)

        tk.Frame(form, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # Seksi 2: Data Penerima Notifikasi
        tk.Label(
            form,
            text="Data Penerima Notifikasi",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        self.lbl_badge_role = tk.Label(
            form,
            text="Akun Developer & System Administrator (Hardcoded & Read-Only)",
            font=caption_font,
            fg=COLOR_SUCCESS,
            bg=BG_SUCCESS,
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
            anchor="w",
            justify="left",
        )
        self.lbl_badge_role.pack(fill="x", pady=(SP_0, SP_12))
        auto_wrap_label(self.lbl_badge_role, margin=SP_12, min_width=180)

        g_rec = tk.Frame(form, bg=BG_MODAL_CANVAS)
        g_rec.pack(fill="x", pady=(SP_0, SP_8))
        g_rec.columnconfigure(0, weight=1, uniform="tg_f2")
        g_rec.columnconfigure(1, weight=1, uniform="tg_f2")

        def _cell(row, col, label_text):
            px = (SP_0, SP_8) if col == 0 else (SP_8, SP_0)
            c = tk.Frame(g_rec, bg=BG_MODAL_CANVAS)
            c.grid(row=row, column=col, sticky="ew", padx=px, pady=(SP_0, SP_8))
            _field_label(c, label_text)
            return c

        w_cid, self.ent_chat_id = create_text_input(_cell(0, 0, "Telegram Chat ID *"), font=mono_bold_font)
        w_cid.pack(fill="x")

        w_name, self.ent_recipient_name = create_text_input(_cell(0, 1, "Nama / Role *"), font=body_font)
        w_name.pack(fill="x")

        w_usr, self.ent_username = create_text_input(_cell(1, 0, "Username Telegram"), font=body_font)
        w_usr.pack(fill="x")

        c_status = _cell(1, 1, "Status Penerima")
        self.cb_status = ttk.Combobox(
            c_status,
            state="readonly",
            style="Telegram.TCombobox",
            font=body_font,
            values=["Aktif (Menerima Pesan)", "Nonaktif (Senyap)"],
        )
        self.cb_status.pack(fill="x")
        self.cb_status.current(0)
        bind_readonly_combobox(self.cb_status)

        # Header Kategori Notifikasi
        cat_hdr = tk.Frame(form, bg=BG_MODAL_CANVAS)
        cat_hdr.pack(fill="x", pady=(SP_4, SP_8))

        tk.Label(
            cat_hdr,
            text="Kategori Notifikasi",
            font=bold_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        desel_wrap, _btn_desel_all = create_bordered_button(
            cat_hdr,
            text="Hapus Centang",
            variant="secondary",
            size="sm",
            command=lambda: self._set_all_checkboxes(False),
        )
        desel_wrap.pack(side="right", padx=(SP_8, SP_0))

        sel_wrap, _btn_sel_all = create_bordered_button(
            cat_hdr,
            text="Centang Semua",
            variant="secondary",
            size="sm",
            command=lambda: self._set_all_checkboxes(True),
        )
        sel_wrap.pack(side="right")

        # 11 Kategori Notifikasi dalam grid 2 kolom datar
        self.var_shift_open = tk.BooleanVar(value=True)
        self.var_shift_close = tk.BooleanVar(value=True)
        self.var_sales = tk.BooleanVar(value=True)
        self.var_sales_ret = tk.BooleanVar(value=True)
        self.var_gr = tk.BooleanVar(value=True)
        self.var_purchase_ret = tk.BooleanVar(value=True)
        self.var_stock = tk.BooleanVar(value=True)
        self.var_eod = tk.BooleanVar(value=True)
        self.var_eom = tk.BooleanVar(value=True)
        self.var_act = tk.BooleanVar(value=True)
        self.var_backup_restore = tk.BooleanVar(value=True)

        chk_grid = tk.Frame(form, bg=BG_MODAL_CANVAS)
        chk_grid.pack(fill="x", pady=(SP_0, SP_12))
        chk_grid.columnconfigure(0, weight=1, uniform="tg_chk")
        chk_grid.columnconfigure(1, weight=1, uniform="tg_chk")

        left_items = [
            ("chk_shift_open", "Buka Shift Kasir", self.var_shift_open),
            ("chk_shift_close", "Tutup Shift (X-Report)", self.var_shift_close),
            ("chk_sales", "Penjualan Kasir POS", self.var_sales),
            ("chk_sales_ret", "Retur Penjualan Kasir", self.var_sales_ret),
            ("chk_gr", "Terima Barang (BPB)", self.var_gr),
            ("chk_purchase_ret", "Retur Pembelian", self.var_purchase_ret),
        ]
        right_items = [
            ("chk_stock", "Peringatan Stok Menipis", self.var_stock),
            ("chk_eod", "Tutup Hari (EOD)", self.var_eod),
            ("chk_eom", "Tutup Buku (EOM)", self.var_eom),
            ("chk_act", "Aktivasi Lisensi", self.var_act),
            ("chk_backup_restore", "Restore & Backup Database", self.var_backup_restore),
        ]
        for row_idx, (attr, text, var) in enumerate(left_items):
            cb = ttk.Checkbutton(chk_grid, text=text, variable=var, style="Telegram.TCheckbutton")
            cb.grid(row=row_idx, column=0, sticky="w", padx=(SP_0, SP_8), pady=SP_2)
            setattr(self, attr, cb)
        for row_idx, (attr, text, var) in enumerate(right_items):
            cb = ttk.Checkbutton(chk_grid, text=text, variable=var, style="Telegram.TCheckbutton")
            cb.grid(row=row_idx, column=1, sticky="w", padx=(SP_8, SP_0), pady=SP_2)
            setattr(self, attr, cb)

        btn_form_row = tk.Frame(form, bg=BG_MODAL_CANVAS)
        btn_form_row.pack(fill="x", pady=(SP_4, SP_8))

        save_rec_wrap, self.btn_save_rec = create_bordered_button(
            btn_form_row,
            text="Simpan Penerima",
            variant="secondary",
            size="sm",
            command=self._do_save_recipient,
        )
        save_rec_wrap.pack(side="left", padx=(SP_0, SP_8))

        send_test_wrap, self.btn_send_test = create_bordered_button(
            btn_form_row,
            text="Tes Kirim Pesan",
            variant="secondary",
            size="sm",
            command=self._send_test_message_to_current,
        )
        send_test_wrap.pack(side="left")

        # --- PANEL KANAN: NOTEBOOK MENGISI PENUH ---
        self.nb_right = ttk.Notebook(body, style="Telegram.TNotebook")
        self.nb_right.grid(row=0, column=1, sticky="nsew")

        tab_notif = tk.Frame(self.nb_right, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)
        tab_bot = tk.Frame(self.nb_right, bg=BG_MODAL_CANVAS, padx=SP_12, pady=SP_12)
        self.nb_right.add(tab_notif, text="Penerima Notifikasi")
        self.nb_right.add(tab_bot, text="Bot Interaktif & Pairing OTP")

        # --- TAB 1: DAFTAR PENERIMA NOTIFIKASI ---
        tb_top = tk.Frame(tab_notif, bg=BG_MODAL_CANVAS)
        tb_top.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            tb_top,
            text="Daftar Penerima Notifikasi",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        btn_box_top = tk.Frame(tb_top, bg=BG_MODAL_CANVAS)
        btn_box_top.pack(side="right")

        new_wrap, _btn_new = create_bordered_button(
            btn_box_top,
            text="Tambah",
            variant="secondary",
            size="sm",
            command=self._reset_to_new_recipient,
        )
        new_wrap.pack(side="left", padx=(SP_0, SP_8))

        btn_del = create_btn_danger(
            btn_box_top,
            text="Hapus",
            size="sm",
            command=self._do_delete_recipient,
        )
        btn_del.pack(side="left")

        self.paginator = TablePaginator(
            tab_notif,
            self._load_recipients_table,
            page_size=25,
            bg=BG_MODAL_CANVAS,
        )
        self.paginator.pack(fill="x", side="bottom", pady=(SP_8, SP_0))

        table_container = tk.Frame(
            tab_notif,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        table_container.pack(fill="both", expand=True)

        cols = ("id", "chat_id", "name", "username", "role", "status")
        self.tree = ttk.Treeview(
            table_container,
            columns=cols,
            show="headings",
            style="Telegram.Treeview",
        )

        self.tree.heading("id", text="No", anchor="center")
        self.tree.heading("chat_id", text="Telegram ID", anchor="center")
        self.tree.heading("name", text="Nama Penerima", anchor="w")
        self.tree.heading("username", text="Username", anchor="w")
        self.tree.heading("role", text="Peran / Hak", anchor="w")
        self.tree.heading("status", text="Status", anchor="center")

        self.tree.column("id", width=scale_dpi(40), minwidth=scale_dpi(34), anchor="center", stretch=False)
        self.tree.column("chat_id", width=scale_dpi(100), minwidth=scale_dpi(80), anchor="center")
        self.tree.column("name", width=scale_dpi(145), minwidth=scale_dpi(100), anchor="w")
        self.tree.column("username", width=scale_dpi(105), minwidth=scale_dpi(85), anchor="w")
        self.tree.column("role", width=scale_dpi(135), minwidth=scale_dpi(90), anchor="w")
        self.tree.column("status", width=scale_dpi(78), minwidth=scale_dpi(64), anchor="center", stretch=False)

        setup_treeview_zebra_striping(self.tree)
        _attach_auto_scrollbars(table_container, self.tree)
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        # --- TAB 2: PAIRING OTP & PERANGKAT TERHUBUNG ---
        pair_sec = tk.Frame(tab_bot, bg=BG_MODAL_CANVAS)
        pair_sec.pack(fill="x", pady=(SP_0, SP_12))

        tk.Label(
            pair_sec,
            text="Generate Kode Pairing OTP (Berlaku 5 Menit)",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        ).pack(fill="x", pady=(SP_0, SP_8))

        _field_label(pair_sec, "Pengguna TOKOKU")
        self.var_pair_user = tk.StringVar()
        self.cmb_pair_user = ttk.Combobox(
            pair_sec,
            textvariable=self.var_pair_user,
            state="readonly",
            style="Telegram.TCombobox",
            font=body_font,
        )
        self.cmb_pair_user.pack(fill="x", pady=(SP_0, SP_8))
        bind_readonly_combobox(self.cmb_pair_user)

        self.var_pair_hpp = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            pair_sec,
            text="Izinkan Akses HPP, Margin, & Laba (Khusus Owner / Auditor)",
            variable=self.var_pair_hpp,
            style="Telegram.TCheckbutton",
        ).pack(anchor="w", pady=(SP_0, SP_8))

        otp_action_f = tk.Frame(pair_sec, bg=BG_MODAL_CANVAS)
        otp_action_f.pack(fill="x", pady=(SP_0, SP_8))

        gen_otp_wrap, self.btn_gen_otp = create_bordered_button(
            otp_action_f,
            text="Generate Kode OTP",
            variant="secondary",
            size="sm",
            command=self._generate_pairing_otp,
        )
        gen_otp_wrap.pack(side="left", padx=(SP_0, SP_8))

        self.lbl_otp_code = tk.Label(
            otp_action_f,
            text="-",
            font=mono_bold_font,
            fg=COLOR_BLUE,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_4,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.lbl_otp_code.pack(side="left", padx=(SP_0, SP_8))

        copy_otp_wrap, _btn_copy_otp = create_bordered_button(
            otp_action_f,
            text="Salin /pair",
            variant="secondary",
            size="sm",
            command=self._copy_otp_command,
        )
        copy_otp_wrap.pack(side="left")

        self.lbl_otp_info = tk.Label(
            pair_sec,
            text="Pilih user lalu klik Generate Kode OTP. Pengguna mengirim '/pair KODE' ke Bot Telegram.",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
            justify="left",
        )
        self.lbl_otp_info.pack(fill="x")
        auto_wrap_label(self.lbl_otp_info, margin=SP_4, min_width=180)

        tk.Frame(tab_bot, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        bind_top = tk.Frame(tab_bot, bg=BG_MODAL_CANVAS)
        bind_top.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(
            bind_top,
            text="Perangkat Telegram Terhubung",
            font=h3_font,
            fg=TEXT_PRIMARY,
            bg=BG_MODAL_CANVAS,
        ).pack(side="left")

        bind_btns = tk.Frame(bind_top, bg=BG_MODAL_CANVAS)
        bind_btns.pack(side="right")

        reload_wrap, _btn_reload_bind = create_bordered_button(
            bind_btns,
            text="Muat Ulang",
            variant="secondary",
            size="sm",
            command=self._refresh_interactive_data,
        )
        reload_wrap.pack(side="left", padx=(SP_0, SP_8))

        btn_toggle_bind = create_btn_danger(
            bind_btns,
            text="Cabut / Aktifkan",
            size="sm",
            command=self._toggle_selected_binding,
        )
        btn_toggle_bind.pack(side="left")

        bind_tbl_box = tk.Frame(
            tab_bot,
            bg=BG_SURFACE_CARD,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        bind_tbl_box.pack(fill="both", expand=True)

        bcols = ("id", "user", "bot_role", "hpp", "chat_id", "status", "last_active")
        self.bindings_tree = ttk.Treeview(
            bind_tbl_box,
            columns=bcols,
            show="headings",
            style="Telegram.Treeview",
        )
        for cid, heading, w, anc in [
            ("id", "ID", 40, "center"),
            ("user", "Pengguna", 140, "w"),
            ("bot_role", "Peran Bot", 84, "center"),
            ("hpp", "HPP", 52, "e"),
            ("chat_id", "Chat ID", 100, "center"),
            ("status", "Status", 76, "center"),
            ("last_active", "Aktif Terakhir", 118, "center"),
        ]:
            self.bindings_tree.heading(cid, text=heading, anchor=anc)
            self.bindings_tree.column(cid, width=scale_dpi(w), minwidth=scale_dpi(36), anchor=anc)

        setup_treeview_zebra_striping(self.bindings_tree)
        self.bindings_tree.tag_configure("danger", foreground=COLOR_RED)
        _attach_auto_scrollbars(bind_tbl_box, self.bindings_tree)

    def destroy(self):
        super().destroy()

    def _set_all_checkboxes(self, state: bool):
        self.var_shift_open.set(state)
        self.var_shift_close.set(state)
        self.var_sales.set(state)
        self.var_sales_ret.set(state)
        self.var_gr.set(state)
        self.var_purchase_ret.set(state)
        self.var_stock.set(state)
        self.var_eod.set(state)
        self.var_eom.set(state)
        self.var_act.set(state)
        self.var_backup_restore.set(state)

    def _toggle_token_visibility(self):
        if self.var_show_token.get():
            self.ent_bot_token.configure(show="")
        else:
            self.ent_bot_token.configure(show="*")

    def _test_bot_connection(self):
        token_ui = self.ent_bot_token.get().strip()
        if not token_ui or token_ui in ("YOUR_TELEGRAM_BOT_TOKEN_HERE", ""):
            messagebox.showwarning(
                "Token Belum Diisi",
                "Masukkan HTTP API Token dari @BotFather terlebih dahulu, "
                "lalu klik Tes Koneksi Bot.",
                parent=self,
            )
            return

        if hasattr(self, "btn_test_bot"):
            self.btn_test_bot.configure(state="disabled", text="Menguji...")

        def _task():
            from desktop.telegram_notifier import test_telegram_bot_connection
            return test_telegram_bot_connection(token_ui)

        def _on_done(result):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_test_bot"):
                self.btn_test_bot.configure(state="normal", text="Tes Koneksi Bot")
            ok, bot_info, msg = result
            if ok:
                b_name = bot_info.get("first_name", "")
                b_user = bot_info.get("username", "")
                self.lbl_bot_name.configure(text=f"@{b_user} ({b_name})")
                messagebox.showinfo(
                    "Koneksi Bot Berhasil",
                    f"Bot Telegram Berhasil Terhubung!\n\n"
                    f"- Nama Bot : {b_name}\n"
                    f"- Username : @{b_user}\n"
                    f"- Bot ID   : {bot_info.get('id')}\n\n"
                    f"Status: Server Telegram siap mengirimkan notifikasi.",
                    parent=self,
                )
            else:
                messagebox.showerror("Koneksi Gagal", f"{msg}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_test_bot"):
                self.btn_test_bot.configure(state="normal", text="Tes Koneksi Bot")
            clean_err = redact_telegram_token(err)
            messagebox.showerror("Koneksi Gagal", f"Terjadi kesalahan saat menguji token bot:\n{clean_err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self)

    def _load_recipients_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_items, start_idx = self.paginator.get_slice(self.recipients_list)

        for idx, r in enumerate(page_items):
            is_dev = r.get("is_developer") or str(r.get("chat_id")) == DEV_CHAT_ID
            role_txt = "DEVELOPER (Hardcoded)" if is_dev else "USER / OWNER"
            status_txt = "Aktif" if r.get("is_active", True) else "Nonaktif"

            self.tree.insert(
                "",
                "end",
                iid=str(r.get("chat_id")),
                values=(
                    start_idx + idx + 1,
                    r.get("chat_id", "-"),
                    r.get("name", "-"),
                    r.get("username", "-"),
                    role_txt,
                    status_txt,
                ),
                tags=(get_zebra_tag(idx),),
            )

    def _fill_form(self, r):
        self.selected_recipient = r
        is_dev = r.get("is_developer") or str(r.get("chat_id")) == DEV_CHAT_ID

        _set_text_input_state(self.ent_chat_id, "normal", TEXT_PRIMARY)
        self.ent_chat_id.delete(0, "end")
        self.ent_chat_id.insert(0, str(r.get("chat_id", "")))

        _set_text_input_state(self.ent_recipient_name, "normal", TEXT_PRIMARY)
        self.ent_recipient_name.delete(0, "end")
        self.ent_recipient_name.insert(0, r.get("name", ""))

        _set_text_input_state(self.ent_username, "normal", TEXT_PRIMARY)
        self.ent_username.delete(0, "end")
        self.ent_username.insert(0, r.get("username", ""))

        self.var_shift_open.set(r.get("notify_shift_open", True))
        self.var_shift_close.set(r.get("notify_shift_close", True))
        self.var_sales.set(r.get("notify_sales", True))
        self.var_sales_ret.set(r.get("notify_sales_return", True))
        self.var_gr.set(r.get("notify_goods_receipt", True))
        self.var_purchase_ret.set(r.get("notify_purchase_return", True))
        self.var_stock.set(r.get("notify_low_stock", True))
        self.var_eod.set(r.get("notify_eod", True))
        self.var_eom.set(r.get("notify_eom", True))
        self.var_act.set(r.get("notify_activation", True))
        self.var_backup_restore.set(r.get("notify_backup_restore", True))

        self.cb_status.configure(state="normal")
        self.cb_status.set("Aktif (Menerima Pesan)" if r.get("is_active", True) else "Nonaktif (Senyap)")
        self.cb_status.configure(state="readonly")
        clear_combobox_selection(self.cb_status)

        dev_chat_id_is_placeholder = DEV_CHAT_ID in ("000000000", "", "YOUR_DEV_CHAT_ID")
        chat_id_locked = is_dev and not dev_chat_id_is_placeholder

        if is_dev:
            if dev_chat_id_is_placeholder:
                badge_text = "Akun Developer - Chat ID belum dikonfigurasi, silakan isi Chat ID Telegram Anda lalu Simpan."
                badge_fg, badge_bg = COLOR_YELLOW, BG_WARNING
            else:
                badge_text = "Akun Developer & System Administrator (Chat ID Terkunci)"
                badge_fg, badge_bg = COLOR_SUCCESS, BG_SUCCESS

            self.lbl_badge_role.configure(text=badge_text, fg=badge_fg, bg=badge_bg)
            _set_text_input_state(
                self.ent_chat_id,
                "readonly" if chat_id_locked else "normal",
                COLOR_SUCCESS if chat_id_locked else TEXT_PRIMARY,
            )
            _set_text_input_state(self.ent_recipient_name, "normal", TEXT_PRIMARY)
            _set_text_input_state(self.ent_username, "normal", TEXT_PRIMARY)
            self.btn_save_rec.configure(state="normal")
        else:
            self.lbl_badge_role.configure(
                text="Akun Penerima Notifikasi Tambahan (Dapat Diedit & Disesuaikan)",
                fg=COLOR_BLUE,
                bg=BG_INFO,
            )
            _set_text_input_state(self.ent_chat_id, "normal", TEXT_PRIMARY)
            _set_text_input_state(self.ent_recipient_name, "normal", TEXT_PRIMARY)
            _set_text_input_state(self.ent_username, "normal", TEXT_PRIMARY)
            self.btn_save_rec.configure(state="normal")

    def _reset_to_new_recipient(self):
        self.selected_recipient = None
        self.lbl_badge_role.configure(
            text="Tambah Penerima Notifikasi Baru",
            fg=COLOR_BLUE,
            bg=BG_INFO,
        )
        _set_text_input_state(self.ent_chat_id, "normal", TEXT_PRIMARY)
        self.ent_chat_id.delete(0, "end")

        _set_text_input_state(self.ent_recipient_name, "normal", TEXT_PRIMARY)
        self.ent_recipient_name.delete(0, "end")

        _set_text_input_state(self.ent_username, "normal", TEXT_PRIMARY)
        self.ent_username.delete(0, "end")

        self._set_all_checkboxes(True)

        self.cb_status.configure(state="readonly")
        self.cb_status.current(0)
        clear_combobox_selection(self.cb_status)

        self.btn_save_rec.configure(state="normal")
        self.ent_chat_id.focus_set()

    def _on_tree_selected(self, event):
        sel = self.tree.selection()
        if sel:
            chat_id = str(sel[0])
            r = next((item for item in self.recipients_list if str(item.get("chat_id")) == chat_id), None)
            if r:
                self._fill_form(r)

    def _do_save_recipient(self):
        if self.selected_recipient and (
            self.selected_recipient.get("is_developer")
            or str(self.selected_recipient.get("chat_id")) == DEV_CHAT_ID
        ):
            dev_chat_id_is_placeholder = DEV_CHAT_ID in ("000000000", "", "YOUR_DEV_CHAT_ID")
            if not dev_chat_id_is_placeholder:
                messagebox.showwarning(
                    "Terkunci",
                    "Chat ID Akun Developer sudah dikonfigurasi dan bersifat permanen.\n"
                    "Untuk mengubah, update variabel TELEGRAM_DEV_CHAT_ID di file .env server.",
                    parent=self,
                )
                return

        chat_id = self.ent_chat_id.get().strip()
        name = self.ent_recipient_name.get().strip()
        username = self.ent_username.get().strip()
        is_active = "Aktif" in self.cb_status.get()

        if not chat_id or not name:
            messagebox.showwarning("Peringatan", "Telegram Chat ID dan Nama Penerima wajib diisi!", parent=self)
            return

        if chat_id == DEV_CHAT_ID:
            messagebox.showwarning("Duplikat", "ID Telegram ini adalah milik Developer dan sudah terdaftar permanen.", parent=self)
            return

        preserve_is_dev = bool(
            self.selected_recipient
            and (
                self.selected_recipient.get("is_developer")
                or str(self.selected_recipient.get("chat_id")) == DEV_CHAT_ID
            )
        )
        new_data = {
            "id": len(self.recipients_list) + 1,
            "chat_id": chat_id,
            "name": name,
            "username": username if username.startswith("@") or not username else f"@{username}",
            "is_developer": preserve_is_dev,
            "notify_shift_open": self.var_shift_open.get(),
            "notify_shift_close": self.var_shift_close.get(),
            "notify_sales": self.var_sales.get(),
            "notify_sales_return": self.var_sales_ret.get(),
            "notify_goods_receipt": self.var_gr.get(),
            "notify_purchase_return": self.var_purchase_ret.get(),
            "notify_low_stock": self.var_stock.get(),
            "notify_eod": self.var_eod.get(),
            "notify_eom": self.var_eom.get(),
            "notify_activation": self.var_act.get(),
            "notify_backup_restore": self.var_backup_restore.get(),
            "is_active": is_active,
        }

        existing_idx = next((i for i, item in enumerate(self.recipients_list) if str(item.get("chat_id")) == chat_id), None)
        if existing_idx is not None:
            self.recipients_list[existing_idx] = new_data
        else:
            self.recipients_list.append(new_data)

        client_config["telegram_recipients"] = self.recipients_list
        save_client_config(client_config)

        messagebox.showinfo("Sukses", f"Data penerima '{name}' ({chat_id}) berhasil disimpan!", parent=self)
        self._load_recipients_table()
        self._fill_form(new_data)

    def _send_test_message_to_current(self):
        chat_id = self.ent_chat_id.get().strip()
        name = self.ent_recipient_name.get().strip() or "User"
        token = self.ent_bot_token.get().strip()

        if not token or token in ("YOUR_TELEGRAM_BOT_TOKEN_HERE", ""):
            messagebox.showwarning(
                "Token Belum Diisi",
                "Masukkan HTTP API Token Bot terlebih dahulu, lalu klik Simpan Pengaturan Telegram.",
                parent=self,
            )
            return

        if not chat_id:
            messagebox.showwarning("Peringatan", "Masukkan Telegram Chat ID terlebih dahulu!", parent=self)
            return

        safe_name = html.escape(name)
        test_msg = (
            "<b>UJI COBA NOTIFIKASI TELEGRAM TOKOKU POS</b>\n"
            "-----------------------\n"
            f"Halo <b>{safe_name}</b>,\n"
            "Sistem bot notifikasi POS TOKOKU berhasil terhubung dan siap mengirimkan notifikasi penjualan, shift kasir, BPB supplier, tutup buku, dan aktivitas toko secara realtime.\n"
            "-----------------------\n"
            "<i>Status: Uji Coba Berhasil.</i>"
        )

        self.btn_send_test.configure(state="disabled", text="Mengirim Pesan...")

        def _task():
            return send_telegram_msg(test_msg, chat_id=chat_id, token=token)

        def _on_done(res):
            if not self.winfo_exists():
                return
            self.btn_send_test.configure(state="normal", text="Tes Kirim Pesan")
            ok, msg = res
            if ok:
                messagebox.showinfo(
                    "Pesan Terkirim",
                    f"Pesan uji coba berhasil dikirim ke Telegram Chat ID: [{chat_id}]!\n\nSilakan cek aplikasi Telegram Anda.",
                    parent=self,
                )
            else:
                messagebox.showerror(
                    "Gagal Mengirim",
                    f"Gagal mengirim pesan ke Chat ID [{chat_id}]:\n\n{msg}",
                    parent=self,
                )

        def _on_err_send(e):
            if not self.winfo_exists():
                return
            self.btn_send_test.configure(state="normal", text="Tes Kirim Pesan")
            clean_e = redact_telegram_token(e)
            messagebox.showerror("Gagal Mengirim", f"Terjadi kesalahan koneksi:\n\n{clean_e}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_err_send, root=self)

    def _do_delete_recipient(self):
        if not self.selected_recipient:
            messagebox.showwarning("Pilih Penerima", "Pilih data penerima yang ingin dihapus dari tabel!", parent=self)
            return

        if self.selected_recipient.get("is_developer") or str(self.selected_recipient.get("chat_id")) == DEV_CHAT_ID:
            messagebox.showwarning(
                "Akses Terkunci",
                "Akun Developer & System Administrator bersifat permanen (Hardcoded) dan tidak dapat dihapus dari sistem.",
                parent=self,
            )
            return

        chat_id = str(self.selected_recipient.get("chat_id"))
        name = self.selected_recipient.get("name")

        if not messagebox.askyesno("Konfirmasi Hapus", f"Apakah Anda yakin ingin menghapus penerima '{name}' ({chat_id})?", parent=self):
            return

        self.recipients_list = [r for r in self.recipients_list if str(r.get("chat_id")) != chat_id]
        client_config["telegram_recipients"] = self.recipients_list
        if not save_client_config(client_config):
            messagebox.showerror("Gagal Simpan", "Gagal memperbarui file station_config.json!", parent=self)
            return

        messagebox.showinfo("Sukses", f"Penerima '{name}' berhasil dihapus.", parent=self)
        self._load_recipients_table()
        if self.recipients_list:
            self._fill_form(self.recipients_list[0])

    def _do_save_all(self):
        """Simpan token dan semua konfigurasi Telegram."""
        token = self.ent_bot_token.get().strip()
        has_local_tok = is_configured_bot_token(token)
        can_sync_server_only = (
            (not has_local_tok)
            and bool(getattr(api_client, "token", None))
            and self._server_has_token
        )
        if not has_local_tok and not can_sync_server_only:
            messagebox.showwarning(
                "Token Kosong",
                "HTTP API Token Bot belum diisi.\n"
                "Dapatkan token dari @BotFather di Telegram, lalu masukkan ke field Token.",
                parent=self,
            )
            return

        token_saved_permanently = False
        if has_local_tok:
            client_config["telegram_bot_token"] = token
            if has_encryption_key():
                try:
                    save_encrypted_token(token)
                    token_saved_permanently = True
                except Exception as e:
                    logger.warning(f"[TelegramConfig] Gagal enkripsi token: {e}")
                    token_saved_permanently = False

        client_config["telegram_recipients"] = self.recipients_list
        if not save_client_config(client_config):
            messagebox.showerror(
                "Gagal Simpan",
                "Gagal menyimpan konfigurasi penerima ke file station_config.json lokal!\n"
                "Periksa hak akses tulis folder aplikasi.",
                parent=self,
            )
            return

        def _finish_save(server_synced: bool, server_sync_note: str):
            self._saving = False
            if not self.winfo_exists():
                return
            if hasattr(self, "btn_save_all"):
                self.btn_save_all.configure(state="normal", text="Simpan Pengaturan Telegram")
            if token_saved_permanently or server_synced:
                messagebox.showinfo(
                    "Konfigurasi Disimpan",
                    "Seluruh konfigurasi Bot & Penerima Notifikasi Telegram berhasil disimpan!"
                    + ("\nToken Bot lokal telah terenkripsi permanen di komputer kasir ini." if token_saved_permanently else "")
                    + server_sync_note,
                    parent=self,
                )
            else:
                messagebox.showwarning(
                    "Penyimpanan Sementara (Sesi Ini Saja)",
                    "PERHATIAN: Kunci enkripsi (TELEGRAM_ENCRYPTION_KEY) belum dikonfigurasi di file .env.\n\n"
                    "- Token Bot HANYA aktif selama aplikasi sedang berjalan saat ini.\n"
                    "- Token AKAN HILANG setelah aplikasi ditutup / direstart.\n\n"
                    "Untuk mengaktifkan penyimpanan token permanen & aman, tambahkan kunci Fernet ke TELEGRAM_ENCRYPTION_KEY pada file .env sistem.",
                    parent=self,
                )

            if self.on_saved:
                self.on_saved()
            self.close_modal()

        if getattr(api_client, "token", None):
            if getattr(self, "_saving", False):
                return
            self._saving = True
            if hasattr(self, "btn_save_all"):
                self.btn_save_all.configure(state="disabled", text="Menyimpan...")
            bot_interactive = bool(self.var_bot_interactive.get())
            tok_payload = token if has_local_tok else None

            def _sync_worker():
                return api_client.save_telegram_bot_config(
                    bot_token=tok_payload,
                    is_enabled=bot_interactive,
                )

            def _on_sync_done(cfg_res):
                if not self.winfo_exists():
                    return
                if isinstance(cfg_res, dict):
                    self._apply_poller_status(cfg_res)
                if self._server_poller_running:
                    note = "\nWorker Telegram Bot Interaktif sedang berjalan di server."
                elif bot_interactive:
                    note = "\nKonfigurasi bot tersimpan aman di database server."
                else:
                    note = ""
                _finish_save(True, note)

            def _on_sync_err(api_err):
                if not self.winfo_exists():
                    return
                _finish_save(False, f"\nCatatan sinkronisasi server: {redact_telegram_token(api_err)}")

            run_in_background(_sync_worker, on_done=_on_sync_done, on_error=_on_sync_err, root=self)
            return

        _finish_save(False, "")

    def _refresh_interactive_data(self):
        if not getattr(api_client, "token", None):
            return

        def _fetch():
            cfg = api_client.get_telegram_bot_config()
            bindings = api_client.get_telegram_bindings()
            return cfg, bindings

        def _done(res):
            if not self.winfo_exists():
                return
            cfg, bindings = res
            if isinstance(cfg, dict):
                self._server_has_token = bool(cfg.get("has_token"))
                if self._server_has_token and not is_configured_bot_token(self.ent_bot_token.get().strip()):
                    self.lbl_bot_name.config(
                        text=f"Server: {cfg.get('token_masked') or '(tersimpan)'}", fg=COLOR_SUCCESS
                    )
                if self._server_has_token:
                    self.var_bot_interactive.set(bool(cfg.get("is_enabled", True)))
                self._apply_poller_status(cfg)

                self._eligible_users = cfg.get("eligible_users") or []
                labels = [
                    f"{u['id']} - {u['full_name']} ({u['role_name']} | {u['store_name']})"
                    for u in self._eligible_users
                ]
                self.cmb_pair_user["values"] = labels
                if labels and not self.var_pair_user.get():
                    self.cmb_pair_user.current(0)
                clear_combobox_selection(self.cmb_pair_user)

            self._render_bindings_table(bindings if isinstance(bindings, list) else [])

        def _err(exc):
            if self.winfo_exists():
                self.lbl_poller_status.config(
                    text=f"Status Bot Server: gagal memuat ({redact_telegram_token(exc)})",
                    fg=COLOR_RED,
                )

        run_in_background(_fetch, on_done=_done, on_error=_err, root=self)

    def _apply_poller_status(self, cfg: dict) -> None:
        self._server_poller_running = bool(cfg.get("poller_running"))
        if self._server_poller_running:
            self.lbl_poller_status.config(
                text="Status Bot Server: AKTIF (Long Polling berjalan)", fg=COLOR_SUCCESS
            )
        elif cfg.get("poller_error"):
            self.lbl_poller_status.config(
                text=f"Status Bot Server: Error - {redact_telegram_token(cfg['poller_error'])}", fg=COLOR_RED
            )
        elif cfg.get("has_token") and cfg.get("is_enabled"):
            self.lbl_poller_status.config(
                text="Status Bot Server: Siap (menunggu MySQL/aktifkan server)", fg=TEXT_MUTED
            )
        else:
            self.lbl_poller_status.config(
                text="Status Bot Server: NONAKTIF", fg=TEXT_MUTED
            )

    def _render_bindings_table(self, bindings: list):
        for iid in self.bindings_tree.get_children():
            self.bindings_tree.delete(iid)
        for idx, b in enumerate(bindings):
            status_txt = "Aktif" if b.get("is_active") else "Dicabut"
            hpp_txt = "Ya" if b.get("can_view_hpp") else "Tidak"
            zebra = get_zebra_tag(idx)
            row_tags = (zebra,) if b.get("is_active") else (zebra, "danger")
            self.bindings_tree.insert(
                "",
                "end",
                iid=str(b["id"]),
                values=(
                    b["id"],
                    f"{b.get('user_full_name', '')} ({b.get('store_name', '')})",
                    b.get("effective_bot_role", "-"),
                    hpp_txt,
                    b.get("chat_id", "-"),
                    status_txt,
                    b.get("last_active_at", "-"),
                ),
                tags=row_tags,
            )

    def _generate_pairing_otp(self):
        if not getattr(api_client, "token", None):
            messagebox.showwarning("Belum Login", "Silakan login ke server terlebih dahulu untuk membuat kode pairing.", parent=self)
            return
        sel = (self.var_pair_user.get() or "").strip()
        if not sel or " - " not in sel:
            messagebox.showwarning("Pilih Pengguna", "Pilih akun pengguna TOKOKU terlebih dahulu.", parent=self)
            return
        try:
            user_id = int(sel.split(" - ", 1)[0])
        except ValueError:
            return

        self.btn_gen_otp.config(state="disabled")
        can_hpp = bool(self.var_pair_hpp.get())

        def _done(res):
            if not self.winfo_exists():
                return
            self.btn_gen_otp.config(state="normal")
            code = str(res.get("code") or "")
            self._last_otp_code = code
            self.lbl_otp_code.config(text=code or "-")
            if self._server_poller_running:
                self.lbl_otp_info.config(
                    text=f"Kirim di Telegram: /pair {code}  |  Berlaku s.d. {res.get('expires_at', '-')} WIB",
                    fg=COLOR_SUCCESS,
                )
            else:
                self.lbl_otp_info.config(
                    text=(
                        f"Kirim /pair {code} (s.d. {res.get('expires_at', '-')} WIB) - "
                        "PERINGATAN: Bot Server NONAKTIF! Centang 'Aktifkan Bot Interaktif' & klik Simpan dulu."
                    ),
                    fg=COLOR_RED,
                )

        def _err(exc):
            if not self.winfo_exists():
                return
            self.btn_gen_otp.config(state="normal")
            messagebox.showerror("Gagal Generate OTP", str(exc), parent=self)

        run_in_background(
            lambda: api_client.generate_telegram_pair_code(user_id=user_id, can_view_hpp=can_hpp),
            on_done=_done,
            on_error=_err,
            root=self,
        )

    def _copy_otp_command(self):
        if not self._last_otp_code:
            return
        cmd = f"/pair {self._last_otp_code}"
        self.clipboard_clear()
        self.clipboard_append(cmd)
        self.lbl_otp_info.config(text=f"Disalin ke clipboard: {cmd}", fg=COLOR_BLUE)

    def _toggle_selected_binding(self):
        if not getattr(api_client, "token", None):
            return
        sel = self.bindings_tree.selection()
        if not sel:
            messagebox.showwarning("Pilih Perangkat", "Pilih baris perangkat Telegram pada tabel terlebih dahulu.", parent=self)
            return
        binding_id = int(sel[0])

        def _done(_res):
            self._refresh_interactive_data()

        def _err(exc):
            if self.winfo_exists():
                messagebox.showerror("Gagal Ubah Status", str(exc), parent=self)

        run_in_background(lambda: api_client.toggle_telegram_binding(binding_id), on_done=_done, on_error=_err, root=self)
