import html
import tkinter as tk
from tkinter import ttk, messagebox
import requests

from desktop.styles import (
    BG_INFO,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_WARNING,
    COLOR_BLUE,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_SUCCESS,
    COLOR_YELLOW,
    FONT_MONO_NAME,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PRIMARY,
    get_zebra_tag,
    set_window_icon,
    setup_treeview_zebra_striping,
)
from desktop.design_system import FONT_BODY, FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_MICRO
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.config import client_config, save_client_config
from desktop.secrets_store import has_encryption_key, save_encrypted_token
from desktop.telegram_notifier import (
    DEFAULT_BOT_TOKEN, DEV_CHAT_ID, DEV_USERNAME, DEV_ROLE_NAME,
    get_active_bot_token, get_telegram_recipients, send_telegram_msg,
    redact_telegram_token
)
from desktop.views.modal_helper import StandardModal
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_danger,
    create_btn_secondary, create_btn_outline,
    create_btn_save, create_btn_add, create_btn_delete
)

class TelegramConfigDialog(StandardModal):
    """
    ⚡ Modern StandardModal: Dialog Konfigurasi API Telegram & Penerima Notifikasi
    HTTP API Token & ID Developer Terkunci Permanen (Read-Only)
    Mendukung 10 Kategori Notifikasi Lengkap (Shift, EOD, EOM, BPB, Retur, Sales, Stok)
    """
    def __init__(self, parent, on_saved=None):
        screen_w = parent.winfo_screenwidth() if hasattr(parent, "winfo_screenwidth") else 1280
        screen_h = parent.winfo_screenheight() if hasattr(parent, "winfo_screenheight") else 800

        width = min(1200, max(980, screen_w - 40))
        height = min(660, max(520, screen_h - 100))

        super().__init__(
            parent,
            title="Pengaturan Bot & API Notifikasi Telegram",
            width=width,
            height=height,
            icon_symbol="",
            subtitle="Integrasi Realtime: Buka/Tutup Shift, EOD/EOM, Penjualan, BPB Supplier, Retur, Alert Stok, & Backup/Restore",
            resizable=True
        )
        self.on_saved = on_saved

        set_window_icon(self)

        self.recipients_list = get_telegram_recipients()
        self.selected_recipient = None

        self._build_ui()
        self._load_recipients_table()

        if self.recipients_list:
            self._fill_form(self.recipients_list[0])

    def _build_ui(self):
        # 1. ACTION BUTTON IN BOTTOM BAR
        btn_save_all = create_btn_save(
            self.bottom_bar, text="Simpan Semua Pengaturan Telegram", size="sm", command=self._do_save_all
        )
        btn_save_all.pack(side="right", padx=(SP_0, SP_10))

        # 2. MAIN SPLIT BODY (GRID: 48% LEFT FORM, 52% RIGHT TABLE)
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS, padx=SP_8, pady=SP_8)
        body.pack(fill="both", expand=True)
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=48, minsize=520)  # Left: Bot + Recipient Form
        body.columnconfigure(1, weight=52, minsize=520)  # Right: Recipients Table

        # --- LEFT PANEL: BOT SETTINGS & RECIPIENT FORM (SCROLLABLE CANVAS) ---
        left_outer = tk.Frame(body, bg=BG_SURFACE_CARD, relief="solid", bd=1)
        left_outer.grid(row=0, column=0, sticky="nsew", padx=(SP_0, SP_6))

        canvas_left = tk.Canvas(left_outer, bg=BG_SURFACE_CARD, highlightthickness=0)
        scroll_left = ttk.Scrollbar(left_outer, orient="vertical", command=canvas_left.yview)
        canvas_left.configure(yscrollcommand=scroll_left.set)

        left_panel = tk.Frame(canvas_left, bg=BG_SURFACE_CARD, padx=SP_12, pady=SP_8)
        win_left_id = canvas_left.create_window((0, 0), window=left_panel, anchor="nw")

        def _on_left_frame_config(e):
            canvas_left.configure(scrollregion=canvas_left.bbox("all"))

        def _on_canvas_config(e):
            canvas_left.itemconfig(win_left_id, width=e.width)

        left_panel.bind("<Configure>", _on_left_frame_config)
        canvas_left.bind("<Configure>", _on_canvas_config)

        def _on_mousewheel(event):
            try:
                canvas_left.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except Exception:
                pass

        def _bind_mousewheel_recursive(w):
            w.bind("<MouseWheel>", _on_mousewheel, add="+")
            for c in w.winfo_children():
                _bind_mousewheel_recursive(c)

        scroll_left.pack(side="right", fill="y")
        canvas_left.pack(side="left", fill="both", expand=True)

        # 1. Bot API Token Section — EDITABLE
        bot_box = tk.LabelFrame(
            left_panel, text="Kredensial Bot Telegram",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_INPUT_MUTED, padx=SP_10, pady=SP_6
        )
        bot_box.pack(fill="x", pady=(SP_0, SP_6))
        bot_box.columnconfigure(0, weight=0, minsize=110)
        bot_box.columnconfigure(1, weight=1)

        tk.Label(bot_box, text="HTTP API Token:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=0, column=0, sticky="w", pady=SP_2)

        tok_f = tk.Frame(bot_box, bg=BG_INPUT_MUTED)
        tok_f.grid(row=0, column=1, sticky="ew", padx=SP_6, pady=SP_2)
        tok_f.columnconfigure(0, weight=1)

        self.ent_bot_token = tk.Entry(
            tok_f, font=(FONT_MONO_NAME, 9, "bold"), bg=BG_MODAL_CANVAS, fg=COLOR_BLUE,
            relief="solid", bd=1, show="*"
        )
        self.ent_bot_token.grid(row=0, column=0, sticky="ew", padx=(SP_0, SP_4), ipady=3)
        current_token = get_active_bot_token()
        self.ent_bot_token.insert(0, current_token)
        # Default: bisa diedit langsung
        self.ent_bot_token.configure(state="normal")

        self.var_show_token = tk.BooleanVar(value=False)
        chk_tok = tk.Checkbutton(
            tok_f, text="Lihat", variable=self.var_show_token, font=FONT_MICRO,
            bg=BG_INPUT_MUTED, command=self._toggle_token_visibility
        )
        chk_tok.grid(row=0, column=1, sticky="e")

        # Instruksi singkat di bawah token
        tk.Label(
            bot_box, text="Masukkan Bot Token dari @BotFather, lalu klik Simpan Semua Pengaturan Telegram",
            font=(FONT_NAME, 7), fg=TEXT_MUTED, bg=BG_INPUT_MUTED, wraplength=380, justify="left"
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(SP_0, SP_2))

        tk.Label(bot_box, text="Username Bot:", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED).grid(row=2, column=0, sticky="w", pady=SP_2)

        bot_sub_f = tk.Frame(bot_box, bg=BG_INPUT_MUTED)
        bot_sub_f.grid(row=2, column=1, sticky="ew", padx=SP_6, pady=SP_2)
        bot_sub_f.columnconfigure(0, weight=1)

        self.lbl_bot_name = tk.Label(bot_sub_f, text="(belum diuji)", font=(FONT_NAME, 8, "bold"), fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_bot_name.grid(row=0, column=0, sticky="w")

        btn_test_bot = create_btn_secondary(
            bot_sub_f, text="Tes Koneksi Bot",
            command=self._test_bot_connection,
            padx=SP_10, pady=SP_2
        )
        btn_test_bot.grid(row=0, column=1, sticky="e")

        if not has_encryption_key():
            lbl_enc_warn = tk.Label(
                bot_box,
                text="PERHATIAN: TELEGRAM_ENCRYPTION_KEY belum disetel di .env.\nToken hanya aktif untuk sesi ini dan tidak akan tersimpan setelah restart.",
                font=(FONT_NAME, 7, "bold"), fg=COLOR_RED, bg=BG_INPUT_MUTED, justify="left", wraplength=420
            )
            lbl_enc_warn.grid(row=3, column=0, columnspan=2, sticky="w", padx=SP_6, pady=(SP_4, SP_2))

        # 2. Recipient CRUD Form
        form_box = tk.LabelFrame(
            left_panel, text="Form Data Penerima & Pilihan Notifikasi",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD, padx=SP_10, pady=SP_8
        )
        form_box.pack(fill="x", pady=(SP_0, SP_4))
        form_box.columnconfigure(0, weight=0, minsize=130)
        form_box.columnconfigure(1, weight=1)

        # Badge Status Penerima
        self.lbl_badge_role = tk.Label(
            form_box, text="Akun Developer & System Administrator (Hardcoded & Read-Only)",
            font=(FONT_NAME, 8, "bold"), fg=COLOR_SUCCESS, bg=BG_SUCCESS, padx=SP_8, pady=SP_4, relief="solid", bd=1
        )
        self.lbl_badge_role.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(SP_0, SP_6))

        # Row 1: Chat ID
        tk.Label(form_box, text="Telegram Chat ID *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=1, column=0, sticky="w", pady=SP_2)
        self.ent_chat_id = tk.Entry(form_box, font=(FONT_MONO_NAME, 10, "bold"), bg=BG_INPUT_MUTED, fg=TEXT_PRIMARY, relief="solid", bd=1)
        self.ent_chat_id.grid(row=1, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=3)

        # Row 2: Nama Penerima
        tk.Label(form_box, text="Nama / Role *:", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=2, column=0, sticky="w", pady=SP_2)
        self.ent_recipient_name = tk.Entry(form_box, font=FONT_BODY, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_recipient_name.grid(row=2, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=3)

        # Row 3: Username
        tk.Label(form_box, text="Username Telegram:", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=3, column=0, sticky="w", pady=SP_2)
        self.ent_username = tk.Entry(form_box, font=FONT_CAPTION, bg=BG_INPUT_MUTED, relief="solid", bd=1)
        self.ent_username.grid(row=3, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=3)

        # Row 4: Status Penerima
        tk.Label(form_box, text="Status Penerima:", font=FONT_CAPTION, fg=TEXT_MUTED, bg=BG_SURFACE_CARD).grid(row=4, column=0, sticky="w", pady=SP_2)
        self.cb_status = ttk.Combobox(form_box, state="readonly", font=FONT_CAPTION, values=["Aktif (Menerima Pesan)", "Nonaktif (Senyap)"])
        self.cb_status.grid(row=4, column=1, sticky="ew", padx=SP_6, pady=SP_2, ipady=2)
        self.cb_status.current(0)

        # Row 5: Header Kategori Notifikasi (Spanning across full width)
        cat_hdr_box = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        cat_hdr_box.grid(row=5, column=0, columnspan=2, sticky="ew", pady=(SP_6, SP_2))

        tk.Label(
            cat_hdr_box, text="Kategori Notifikasi yang Diterima:",
            font=FONT_LABEL, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        # Row 6: Checkboxes Container (Full width across both columns)
        sub_outer = tk.Frame(form_box, bg=BG_INPUT_MUTED, relief="solid", bd=1, padx=SP_8, pady=SP_6)
        sub_outer.grid(row=6, column=0, columnspan=2, sticky="nsew", pady=(SP_0, SP_6))
        sub_outer.columnconfigure(0, weight=1)
        sub_outer.columnconfigure(1, weight=1)

        # Variables for 11 Notification Categories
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

        # Quick Select Toolbar
        quick_bar = tk.Frame(sub_outer, bg=BG_INPUT_MUTED)
        quick_bar.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(SP_0, SP_6))

        btn_sel_all = create_btn_outline(
            quick_bar, text="Centang Semua", size="sm",
            command=lambda: self._set_all_checkboxes(True)
        )
        btn_sel_all.pack(side="left", padx=(SP_0, SP_8))

        btn_desel_all = create_btn_outline(
            quick_bar, text="Hapus Centang", size="sm",
            command=lambda: self._set_all_checkboxes(False)
        )
        btn_desel_all.pack(side="left")

        # Column 1 (Left): Kasir, Penjualan, Retur, & Pengadaan
        col1_f = tk.Frame(sub_outer, bg=BG_INPUT_MUTED)
        col1_f.grid(row=1, column=0, sticky="nsew", padx=(SP_0, SP_6))

        self.chk_shift_open = tk.Checkbutton(col1_f, text="Buka Shift Kasir", variable=self.var_shift_open, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_shift_open.pack(fill="x", pady=SP_2)

        self.chk_shift_close = tk.Checkbutton(col1_f, text="Tutup Shift (X-Report)", variable=self.var_shift_close, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_shift_close.pack(fill="x", pady=SP_2)

        self.chk_sales = tk.Checkbutton(col1_f, text="Penjualan Kasir POS", variable=self.var_sales, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_sales.pack(fill="x", pady=SP_2)

        self.chk_sales_ret = tk.Checkbutton(col1_f, text="Retur Penjualan Kasir", variable=self.var_sales_ret, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_sales_ret.pack(fill="x", pady=SP_2)

        self.chk_gr = tk.Checkbutton(col1_f, text="Terima Barang (BPB)", variable=self.var_gr, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_gr.pack(fill="x", pady=SP_2)

        self.chk_purchase_ret = tk.Checkbutton(col1_f, text="Retur Pembelian", variable=self.var_purchase_ret, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_purchase_ret.pack(fill="x", pady=SP_2)

        # Column 2 (Right): Stok, EOD, EOM, Lisensi, & Backup/Restore
        col2_f = tk.Frame(sub_outer, bg=BG_INPUT_MUTED)
        col2_f.grid(row=1, column=1, sticky="nsew", padx=(SP_2, SP_0))

        self.chk_stock = tk.Checkbutton(col2_f, text="Peringatan Stok Menipis", variable=self.var_stock, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_stock.pack(fill="x", pady=SP_2)

        self.chk_eod = tk.Checkbutton(col2_f, text="Tutup Hari (EOD)", variable=self.var_eod, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_eod.pack(fill="x", pady=SP_2)

        self.chk_eom = tk.Checkbutton(col2_f, text="Tutup Buku (EOM)", variable=self.var_eom, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_eom.pack(fill="x", pady=SP_2)

        self.chk_act = tk.Checkbutton(col2_f, text="Aktivasi Lisensi", variable=self.var_act, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_act.pack(fill="x", pady=SP_2)

        self.chk_backup_restore = tk.Checkbutton(col2_f, text="Restore & Backup Database", variable=self.var_backup_restore, font=FONT_MICRO, bg=BG_INPUT_MUTED, anchor="w")
        self.chk_backup_restore.pack(fill="x", pady=SP_2)

        # Row 7: Action Buttons inside Form
        btn_form_f = tk.Frame(form_box, bg=BG_SURFACE_CARD)
        btn_form_f.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(SP_8, SP_4))

        self.btn_save_rec = create_btn_save(
            btn_form_f, text="Simpan Penerima", size="md", command=self._do_save_recipient
        )
        self.btn_save_rec.pack(side="left", padx=(SP_0, SP_8))

        self.btn_send_test = create_btn_primary(
            btn_form_f, text="Tes Kirim Pesan", size="md", command=self._send_test_message_to_current
        )
        self.btn_send_test.pack(side="left")

        # Bind MouseWheel recursively to all widgets in left_panel
        _bind_mousewheel_recursive(left_panel)
        _bind_mousewheel_recursive(canvas_left)

        # --- RIGHT PANEL: RECIPIENTS LIST TABLE ---
        right_panel = tk.Frame(body, bg=BG_SURFACE_CARD, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(SP_6, SP_0))

        # Top Bar Table with proper spacing
        tb_top = tk.Frame(right_panel, bg=BG_SURFACE_CARD)
        tb_top.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(
            tb_top, text="Daftar Penerima Notifikasi",
            font=FONT_EMPHASIS, fg=TEXT_PRIMARY, bg=BG_SURFACE_CARD
        ).pack(side="left")

        btn_box_top = tk.Frame(tb_top, bg=BG_SURFACE_CARD)
        btn_box_top.pack(side="right")

        btn_new = create_btn_add(
            btn_box_top, text="Tambah", size="sm", command=self._reset_to_new_recipient
        )
        btn_new.pack(side="left", padx=(SP_0, SP_6))

        btn_del = create_btn_delete(
            btn_box_top, text="Hapus", size="sm", command=self._do_delete_recipient
        )
        btn_del.pack(side="left")

        # Pagination Control (Dipasang side="bottom" lebih dulu agar tidak terpotong di layar 1366x768)
        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(right_panel, self._load_recipients_table, page_size=25, bg=BG_SURFACE_CARD)
        self.paginator.pack(fill="x", side="bottom", pady=(SP_6, SP_0))

        # Table Frame with Vertical & Horizontal Scrollbars
        table_container = tk.Frame(right_panel, bg=BG_SURFACE_CARD)
        table_container.pack(fill="both", expand=True)

        cols = ("id", "chat_id", "name", "username", "role", "status")
        self.tree = ttk.Treeview(table_container, columns=cols, show="headings", height=13)

        self.tree.heading("id", text="No")
        self.tree.heading("chat_id", text="Telegram ID")
        self.tree.heading("name", text="Nama Penerima")
        self.tree.heading("username", text="Username")
        self.tree.heading("role", text="Peran / Hak")
        self.tree.heading("status", text="Status")

        self.tree.column("id", width=35, minwidth=30, anchor="center")
        self.tree.column("chat_id", width=95, minwidth=80, anchor="center")
        self.tree.column("name", width=145, minwidth=100, anchor="w")
        self.tree.column("username", width=105, minwidth=85, anchor="w")
        self.tree.column("role", width=125, minwidth=90, anchor="w")
        self.tree.column("status", width=70, minwidth=60, anchor="center")

        tree_scroll_y = ttk.Scrollbar(table_container, orient="vertical", command=self.tree.yview)
        tree_scroll_x = ttk.Scrollbar(table_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)

        tree_scroll_y.pack(side="right", fill="y")
        tree_scroll_x.pack(side="bottom", fill="x")
        setup_treeview_zebra_striping(self.tree)
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

    def destroy(self):
        try:
            self.unbind_all("<MouseWheel>")
        except Exception:
            pass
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
        # Ambil token dari field UI (sudah diedit mungkin)
        token_ui = self.ent_bot_token.get().strip()
        if not token_ui or token_ui in ("YOUR_TELEGRAM_BOT_TOKEN_HERE", ""):
            messagebox.showwarning(
                "Token Belum Diisi",
                "Masukkan HTTP API Token dari @BotFather terlebih dahulu, "
                "lalu klik Tes Koneksi Bot.",
                parent=self
            )
            return

        def _task():
            from desktop.telegram_notifier import test_telegram_bot_connection
            return test_telegram_bot_connection(token_ui)

        def _on_done(result):
            if not self.winfo_exists(): return
            ok, bot_info, msg = result
            if ok:
                b_name = bot_info.get("first_name", "")
                b_user = bot_info.get("username", "")
                self.lbl_bot_name.configure(text=f"@{b_user} ({b_name})")
                messagebox.showinfo(
                    "Koneksi Bot Berhasil",
                    f"Bot Telegram Berhasil Terhubung!\n\n"
                    f"• Nama Bot : {b_name}\n"
                    f"• Username : @{b_user}\n"
                    f"• Bot ID   : {bot_info.get('id')}\n\n"
                    f"Status: Server Telegram siap mengirimkan notifikasi.",
                    parent=self
                )
            else:
                messagebox.showerror("Koneksi Gagal", f"{msg}", parent=self)

        def _on_error(err):
            if not self.winfo_exists():
                return
            clean_err = redact_telegram_token(err)
            messagebox.showerror("Koneksi Gagal", f"Terjadi kesalahan saat menguji token bot:\n{clean_err}", parent=self)

        from desktop.api_client import run_in_background
        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self)

    def _load_recipients_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_items, start_idx = self.paginator.get_slice(self.recipients_list)

        for idx, r in enumerate(page_items):
            is_dev = r.get("is_developer") or str(r.get("chat_id")) == DEV_CHAT_ID
            role_txt = "DEVELOPER (Hardcoded)" if is_dev else "USER / OWNER"
            status_txt = "Aktif" if r.get("is_active", True) else "Nonaktif"

            self.tree.insert("", "end", iid=str(r.get("chat_id")), values=(
                start_idx + idx + 1,
                r.get("chat_id", "-"),
                r.get("name", "-"),
                r.get("username", "-"),
                role_txt,
                status_txt
            ), tags=(get_zebra_tag(idx),))

    def _fill_form(self, r):
        self.selected_recipient = r
        is_dev = r.get("is_developer") or str(r.get("chat_id")) == DEV_CHAT_ID

        # Set values
        self.ent_chat_id.configure(state="normal")
        self.ent_chat_id.delete(0, "end")
        self.ent_chat_id.insert(0, str(r.get("chat_id", "")))

        self.ent_recipient_name.configure(state="normal")
        self.ent_recipient_name.delete(0, "end")
        self.ent_recipient_name.insert(0, r.get("name", ""))

        self.ent_username.configure(state="normal")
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

        # APPLY READ-ONLY LOCK FOR DEVELOPER
        # Chat ID hanya dikunci jika DEV_CHAT_ID sudah dikonfigurasi (bukan placeholder "000000000")
        dev_chat_id_is_placeholder = (DEV_CHAT_ID in ("000000000", "", "YOUR_DEV_CHAT_ID"))
        chat_id_locked = is_dev and not dev_chat_id_is_placeholder

        if is_dev:
            if dev_chat_id_is_placeholder:
                badge_text = (
                    "Akun Developer — Chat ID belum dikonfigurasi, silakan isi Chat ID Telegram Anda lalu Simpan"
                )
                badge_fg, badge_bg = COLOR_YELLOW, BG_WARNING
            else:
                badge_text = "Akun Developer & System Administrator (Chat ID Terkunci)"
                badge_fg, badge_bg = COLOR_SUCCESS, BG_SUCCESS

            self.lbl_badge_role.configure(text=badge_text, fg=badge_fg, bg=badge_bg)

            # Chat ID: terkunci hanya jika sudah terkonfigurasi
            self.ent_chat_id.configure(
                state="readonly" if chat_id_locked else "normal",
                fg=COLOR_SUCCESS if chat_id_locked else TEXT_PRIMARY,
                bg=BG_INPUT_MUTED
            )
            # Nama & Username: SELALU bisa diedit untuk developer
            self.ent_recipient_name.configure(state="normal", fg=TEXT_PRIMARY)
            self.ent_username.configure(state="normal", fg=TEXT_PRIMARY)
            # Status: tetap bisa diubah
            self.cb_status.configure(state="readonly")
            # Tombol Simpan: aktif agar admin bisa update chat_id / nama
            self.btn_save_rec.configure(state="normal", bg=COLOR_SUCCESS)
        else:
            self.lbl_badge_role.configure(
                text="Akun Penerima Notifikasi Tambahan (Dapat Diedit & Disesuaikan)",
                fg=COLOR_BLUE, bg=BG_INFO
            )
            self.ent_chat_id.configure(state="normal", fg=TEXT_PRIMARY)
            self.ent_recipient_name.configure(state="normal", fg=TEXT_PRIMARY)
            self.ent_username.configure(state="normal", fg=TEXT_PRIMARY)
            self.cb_status.configure(state="readonly")
            self.btn_save_rec.configure(state="normal", bg=COLOR_SUCCESS)

    def _reset_to_new_recipient(self):
        self.selected_recipient = None
        self.lbl_badge_role.configure(
            text="Tambah Penerima Notifikasi Baru",
            fg=COLOR_BLUE, bg=BG_INFO
        )
        self.ent_chat_id.configure(state="normal", fg=TEXT_PRIMARY)
        self.ent_chat_id.delete(0, "end")

        self.ent_recipient_name.configure(state="normal", fg=TEXT_PRIMARY)
        self.ent_recipient_name.delete(0, "end")

        self.ent_username.configure(state="normal", fg=TEXT_PRIMARY)
        self.ent_username.delete(0, "end")

        self._set_all_checkboxes(True)

        self.cb_status.configure(state="readonly")
        self.cb_status.current(0)

        self.btn_save_rec.configure(state="normal", bg=COLOR_SUCCESS)
        self.ent_chat_id.focus_set()

    def _on_tree_selected(self, event):
        sel = self.tree.selection()
        if sel:
            chat_id = str(sel[0])
            r = next((item for item in self.recipients_list if str(item.get("chat_id")) == chat_id), None)
            if r:
                self._fill_form(r)

    def _do_save_recipient(self):
        # Developer entry boleh disimpan (untuk update chat_id jika masih placeholder)
        # Hanya blokir jika chat_id developer sudah dikonfigurasi dan user mencoba
        # menyalin/mengubah ke chat_id yang sama dengan DEV_CHAT_ID lewat form user biasa
        pass_through = True
        if self.selected_recipient and (
            self.selected_recipient.get("is_developer")
            or str(self.selected_recipient.get("chat_id")) == DEV_CHAT_ID
        ):
            dev_chat_id_is_placeholder = (DEV_CHAT_ID in ("000000000", "", "YOUR_DEV_CHAT_ID"))
            if not dev_chat_id_is_placeholder:
                # Chat ID sudah terkunci — tidak boleh mengubah entri developer ini
                messagebox.showwarning(
                    "Terkunci",
                    "Chat ID Akun Developer sudah dikonfigurasi dan bersifat permanen.\n"
                    "Untuk mengubah, update variabel TELEGRAM_DEV_CHAT_ID di file .env server.",
                    parent=self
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

        new_data = {
            "id": len(self.recipients_list) + 1,
            "chat_id": chat_id,
            "name": name,
            "username": username if username.startswith("@") or not username else f"@{username}",
            "is_developer": False,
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
            "is_active": is_active
        }

        # Check existing
        existing_idx = next((i for i, item in enumerate(self.recipients_list) if str(item.get("chat_id")) == chat_id), None)
        if existing_idx is not None:
            self.recipients_list[existing_idx] = new_data
        else:
            self.recipients_list.append(new_data)

        # Save to client_config
        client_config["telegram_recipients"] = self.recipients_list
        save_client_config(client_config)

        messagebox.showinfo("Sukses", f"Data penerima '{name}' ({chat_id}) berhasil disimpan!", parent=self)
        self._load_recipients_table()
        self._fill_form(new_data)

    def _send_test_message_to_current(self):
        chat_id = self.ent_chat_id.get().strip()
        name = self.ent_recipient_name.get().strip() or "User"
        # Baca token dari field UI — sama dengan yang digunakan saat Tes Koneksi Bot
        # Jangan pakai get_active_bot_token() karena user mungkin belum klik Simpan
        token = self.ent_bot_token.get().strip()

        if not token or token in ("YOUR_TELEGRAM_BOT_TOKEN_HERE", ""):
            messagebox.showwarning(
                "Token Belum Diisi",
                "Masukkan HTTP API Token Bot terlebih dahulu, lalu klik Simpan Semua Pengaturan Telegram.",
                parent=self
            )
            return

        if not chat_id:
            messagebox.showwarning("Peringatan", "Masukkan Telegram Chat ID terlebih dahulu!", parent=self)
            return

        safe_name = html.escape(name)
        test_msg = (
            "<b>UJI COBA NOTIFIKASI TELEGRAM TOKOKU POS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Halo <b>{safe_name}</b>,\n"
            "Sistem bot notifikasi POS TOKOKU berhasil terhubung dan siap mengirimkan notifikasi penjualan, shift kasir, BPB supplier, tutup buku, dan aktivitas toko secara realtime.\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            "<i>Status: Uji Coba Berhasil.</i>"
        )

        # Visual loading feedback
        self.btn_send_test.configure(state="disabled", text="Mengirim Pesan...")

        def _task():
            return send_telegram_msg(test_msg, chat_id=chat_id, token=token)

        def _on_done(res):
            if not self.winfo_exists(): return
            self.btn_send_test.configure(state="normal", text="Tes Kirim Pesan")
            ok, msg = res
            if ok:
                messagebox.showinfo(
                    "Pesan Terkirim",
                    f"Pesan uji coba berhasil dikirim ke Telegram Chat ID: [{chat_id}]!\n\nSilakan cek aplikasi Telegram Anda.",
                    parent=self
                )
            else:
                messagebox.showerror(
                    "Gagal Mengirim",
                    f"Gagal mengirim pesan ke Chat ID [{chat_id}]:\n\n{msg}",
                    parent=self
                )

        def _on_err_send(e):
            if not self.winfo_exists(): return
            self.btn_send_test.configure(state="normal", text="Tes Kirim Pesan")
            clean_e = redact_telegram_token(e)
            messagebox.showerror("Gagal Mengirim", f"Terjadi kesalahan koneksi:\n\n{clean_e}", parent=self)

        from desktop.api_client import run_in_background
        run_in_background(_task, on_done=_on_done, on_error=_on_err_send, root=self)

    def _do_delete_recipient(self):
        if not self.selected_recipient:
            messagebox.showwarning("Pilih Penerima", "Pilih data penerima yang ingin dihapus dari tabel!", parent=self)
            return

        if self.selected_recipient.get("is_developer") or str(self.selected_recipient.get("chat_id")) == DEV_CHAT_ID:
            messagebox.showwarning(
                "Akses Terkunci",
                "Akun Developer & System Administrator bersifat permanen (Hardcoded) dan tidak dapat dihapus dari sistem.",
                parent=self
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
        """Simpan token dan semua konfigurasi Telegram.
        Token dienkripsi ke station_secrets.enc jika TELEGRAM_ENCRYPTION_KEY tersedia.
        """
        token = self.ent_bot_token.get().strip()
        if not token or token in ("YOUR_TELEGRAM_BOT_TOKEN_HERE", ""):
            messagebox.showwarning(
                "Token Kosong",
                "HTTP API Token Bot belum diisi.\n"
                "Dapatkan token dari @BotFather di Telegram, lalu masukkan ke field Token.",
                parent=self
            )
            return

        # 1. Simpan token ke client_config in-memory
        client_config["telegram_bot_token"] = token

        # 2. Enkripsi ke station_secrets.enc jika kunci enkripsi tersedia
        token_saved_permanently = False
        if has_encryption_key():
            try:
                save_encrypted_token(token)
                token_saved_permanently = True
            except Exception as e:
                print(f"[TelegramConfig] Gagal enkripsi token: {e}")
                token_saved_permanently = False

        # 3. Simpan daftar penerima (disimpan ke station_config.json tanpa plaintext bot token)
        client_config["telegram_recipients"] = self.recipients_list
        if not save_client_config(client_config):
            messagebox.showerror(
                "Gagal Simpan",
                "Gagal menyimpan konfigurasi penerima ke file station_config.json lokal!\n"
                "Periksa hak akses tulis folder aplikasi.",
                parent=self
            )
            return

        if token_saved_permanently:
            messagebox.showinfo(
                "Konfigurasi Disimpan",
                "Seluruh konfigurasi Bot & Penerima Notifikasi Telegram berhasil disimpan!\n\n"
                "Token Bot telah terenkripsi secara permanen dan aman di komputer kasir ini.",
                parent=self
            )
        else:
            messagebox.showwarning(
                "Penyimpanan Sementara (Sesi Ini Saja)",
                "PERHATIAN: Kunci enkripsi (TELEGRAM_ENCRYPTION_KEY) belum dikonfigurasi di file .env.\n\n"
                "• Token Bot HANYA aktif selama aplikasi sedang berjalan saat ini.\n"
                "• Token AKAN HILANG setelah aplikasi ditutup / direstart.\n\n"
                "Untuk mengaktifkan penyimpanan token permanen & aman, tambahkan kunci Fernet ke TELEGRAM_ENCRYPTION_KEY pada file .env sistem.",
                parent=self
            )

        if self.on_saved:
            self.on_saved()
        self.close_modal()
