import tkinter as tk
from tkinter import ttk, messagebox
import json
import requests

from desktop.styles import (
    BG_MAIN_CANVAS, BG_SIDEBAR_TEAL, BG_SIDEBAR_HOVER, BG_SIDEBAR_ACTIVE,
    BG_HEADER_WHITE, TEXT_DARK, TEXT_WHITE, TEXT_MUTED,
    COLOR_BLUE, COLOR_GREEN, COLOR_YELLOW, COLOR_RED,
    FONT_NAME, FONT_MONO_NAME, FONT_TITLE, FONT_SUBTITLE, FONT_BOLD, FONT_REGULAR, FONT_SMALL, FONT_MONO,
    set_window_icon, center_window
)
from desktop.config import client_config, save_client_config
from desktop.telegram_notifier import (
    DEFAULT_BOT_TOKEN, DEV_CHAT_ID, DEV_USERNAME, DEV_ROLE_NAME,
    get_active_bot_token, get_telegram_recipients, send_telegram_msg
)

class TelegramConfigDialog(tk.Toplevel):
    """
    Dialog CRUD Konfigurasi API Telegram & Penerima Notifikasi
    HTTP API Token & ID Developer Terkunci Permanen (Read-Only)
    Desain Lega, Rapi, Responsive, Bebas Elemen Terpotong
    """
    def __init__(self, parent, on_saved=None):
        super().__init__(parent)
        self.on_saved = on_saved

        self.title("Pengaturan Bot & API Notifikasi Telegram")

        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()

        # Dynamic generous sizing based on monitor resolution
        width = min(1280, max(1120, screen_w - 60))
        height = min(780, max(660, screen_h - 60))

        self.geometry(f"{width}x{height}")
        self.minsize(1060, 620)
        self.resizable(True, True)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()

        set_window_icon(self)

        self.recipients_list = get_telegram_recipients()
        self.selected_recipient = None

        self._build_ui()
        self._load_recipients_table()

        if self.recipients_list:
            self._fill_form(self.recipients_list[0])

        center_window(self, width, height, parent)

    def _build_ui(self):
        # =====================================================================
        # 1. HEADER (TOP PINNED)
        # =====================================================================
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_icon = tk.Label(
            header, text="🤖", font=(FONT_NAME, 18),
            bg="#00b4d8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_icon.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="y")

        tk.Label(
            title_box, text="Pengaturan Bot & API Notifikasi Telegram",
            font=(FONT_NAME, 15, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box, text="Integrasi BotFather untuk Notifikasi Otomatis Penjualan, Aktivasi, Tutup Hari, & Alert Stok",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # =====================================================================
        # 2. BOTTOM ACTION TOOLBAR (BOTTOM PINNED)
        # =====================================================================
        bottom_bar = tk.Frame(self, bg="#004d40", padx=20, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_cancel = tk.Button(
            bottom_bar, text="Tutup [Esc]", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=20, pady=6, command=self.destroy
        )
        btn_cancel.pack(side="right")

        btn_save_all = tk.Button(
            bottom_bar, text="💾 Simpan Semua Pengaturan Telegram", font=(FONT_NAME, 10, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=20, pady=6, command=self._do_save_all
        )
        btn_save_all.pack(side="right", padx=(0, 12))

        self.bind("<Escape>", lambda e: self.destroy())

        # =====================================================================
        # 3. MAIN SPLIT BODY (GRID: 40% LEFT FORM, 60% RIGHT TABLE)
        # =====================================================================
        body = tk.Frame(self, bg="#009688", padx=16, pady=8)
        body.pack(fill="both", expand=True, pady=(0, 4))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=4, minsize=440)  # Left: Bot + Recipient Form
        body.columnconfigure(1, weight=6, minsize=620)  # Right: Recipients Table

        # --- LEFT PANEL: BOT SETTINGS & RECIPIENT FORM ---
        left_panel = tk.Frame(body, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        left_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        # 1. Bot API Token Section (READ-ONLY / HARDCODED)
        bot_box = tk.LabelFrame(
            left_panel, text=" 🔑 Kredensial Bot Telegram (Hardcoded & Terkunci) ",
            font=(FONT_NAME, 9, "bold"), fg="#004d40", bg="#f8fafc", padx=12, pady=10
        )
        bot_box.pack(fill="x", pady=(0, 8))
        bot_box.columnconfigure(0, weight=0, minsize=115)
        bot_box.columnconfigure(1, weight=1)

        tk.Label(bot_box, text="HTTP API Token:", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#f8fafc").grid(row=0, column=0, sticky="w", pady=3)

        tok_f = tk.Frame(bot_box, bg="#f8fafc")
        tok_f.grid(row=0, column=1, sticky="ew", padx=6, pady=3)
        tok_f.columnconfigure(0, weight=1)

        self.ent_bot_token = tk.Entry(
            tok_f, font=(FONT_MONO_NAME, 9, "bold"), bg="#f1f5f9", fg="#0284c7",
            relief="solid", bd=1, show="*"
        )
        self.ent_bot_token.grid(row=0, column=0, sticky="ew", padx=(0, 6), ipady=3)
        self.ent_bot_token.insert(0, DEFAULT_BOT_TOKEN)
        self.ent_bot_token.configure(state="readonly")

        self.var_show_token = tk.BooleanVar(value=False)
        chk_tok = tk.Checkbutton(
            tok_f, text="Lihat", variable=self.var_show_token, font=(FONT_NAME, 8),
            bg="#f8fafc", command=self._toggle_token_visibility
        )
        chk_tok.grid(row=0, column=1, sticky="e")

        tk.Label(bot_box, text="Username Bot:", font=(FONT_NAME, 8, "bold"), fg="#334155", bg="#f8fafc").grid(row=1, column=0, sticky="w", pady=3)

        bot_sub_f = tk.Frame(bot_box, bg="#f8fafc")
        bot_sub_f.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        bot_sub_f.columnconfigure(0, weight=1)

        self.lbl_bot_name = tk.Label(bot_sub_f, text="@TokokuLikin_Bot (Tokokubot)", font=(FONT_NAME, 8, "bold"), fg="#059669", bg="#f8fafc")
        self.lbl_bot_name.grid(row=0, column=0, sticky="w")

        btn_test_bot = tk.Button(
            bot_sub_f, text="🔌 Tes Koneksi Bot", font=(FONT_NAME, 8, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=self._test_bot_connection
        )
        btn_test_bot.grid(row=0, column=1, sticky="e")

        # 2. Recipient CRUD Form
        form_box = tk.LabelFrame(
            left_panel, text=" 👤 Form Data Penerima Notifikasi Telegram ",
            font=(FONT_NAME, 9, "bold"), fg="#004d40", bg="#ffffff", padx=12, pady=10
        )
        form_box.pack(fill="both", expand=True)
        form_box.columnconfigure(0, weight=0, minsize=140)
        form_box.columnconfigure(1, weight=1)

        # Badge Status Penerima
        self.lbl_badge_role = tk.Label(
            form_box, text="🔒 Akun Developer & System Administrator (Hardcoded & Read-Only)",
            font=(FONT_NAME, 8, "bold"), fg="#059669", bg="#ecfdf5", padx=8, pady=3, relief="solid", bd=1
        )
        self.lbl_badge_role.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))

        # Row 1: Chat ID
        tk.Label(form_box, text="Telegram Chat ID:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=1, column=0, sticky="w", pady=3)
        self.ent_chat_id = tk.Entry(form_box, font=(FONT_MONO_NAME, 10, "bold"), bg="#f8fafc", fg="#0f172a", relief="solid", bd=1)
        self.ent_chat_id.grid(row=1, column=1, sticky="ew", padx=6, pady=3, ipady=3)

        # Row 2: Nama Penerima
        tk.Label(form_box, text="Nama Penerima / Role:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=2, column=0, sticky="w", pady=3)
        self.ent_recipient_name = tk.Entry(form_box, font=(FONT_NAME, 10), bg="#f8fafc", relief="solid", bd=1)
        self.ent_recipient_name.grid(row=2, column=1, sticky="ew", padx=6, pady=3, ipady=3)

        # Row 3: Username
        tk.Label(form_box, text="Username Telegram:", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=3, column=0, sticky="w", pady=3)
        self.ent_username = tk.Entry(form_box, font=(FONT_NAME, 9), bg="#f8fafc", relief="solid", bd=1)
        self.ent_username.grid(row=3, column=1, sticky="ew", padx=6, pady=3, ipady=3)

        # Row 4: Checkboxes Notifikasi
        tk.Label(form_box, text="Langganan Notifikasi:", font=(FONT_NAME, 9, "bold"), fg="#334155", bg="#ffffff").grid(row=4, column=0, sticky="nw", pady=(6, 0))

        sub_box = tk.Frame(form_box, bg="#ffffff")
        sub_box.grid(row=4, column=1, sticky="ew", padx=6, pady=(4, 0))

        self.var_act = tk.BooleanVar(value=True)
        self.var_sales = tk.BooleanVar(value=True)
        self.var_eod = tk.BooleanVar(value=True)
        self.var_stock = tk.BooleanVar(value=True)

        self.chk_act = tk.Checkbutton(sub_box, text="Notifikasi Aktivasi Lisensi Sistem", variable=self.var_act, font=(FONT_NAME, 8), bg="#ffffff")
        self.chk_act.pack(anchor="w", pady=1)

        self.chk_sales = tk.Checkbutton(sub_box, text="Notifikasi Transaksi Penjualan Kasir", variable=self.var_sales, font=(FONT_NAME, 8), bg="#ffffff")
        self.chk_sales.pack(anchor="w", pady=1)

        self.chk_eod = tk.Checkbutton(sub_box, text="Notifikasi Tutup Hari (EOD Z-Report)", variable=self.var_eod, font=(FONT_NAME, 8), bg="#ffffff")
        self.chk_eod.pack(anchor="w", pady=1)

        self.chk_stock = tk.Checkbutton(sub_box, text="Notifikasi Peringatan Stok Menipis", variable=self.var_stock, font=(FONT_NAME, 8), bg="#ffffff")
        self.chk_stock.pack(anchor="w", pady=1)

        # Row 5: Status
        tk.Label(form_box, text="Status Penerima:", font=(FONT_NAME, 9), fg="#334155", bg="#ffffff").grid(row=5, column=0, sticky="w", pady=3)
        self.cb_status = ttk.Combobox(form_box, state="readonly", font=(FONT_NAME, 9), values=["Aktif (Menerima Pesan)", "Nonaktif (Senyap)"])
        self.cb_status.grid(row=5, column=1, sticky="ew", padx=6, pady=3, ipady=2)
        self.cb_status.current(0)

        # Action Buttons inside Form
        btn_form_f = tk.Frame(form_box, bg="#ffffff")
        btn_form_f.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        self.btn_save_rec = tk.Button(
            btn_form_f, text="💾 Simpan Penerima", font=(FONT_NAME, 9, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._do_save_recipient
        )
        self.btn_save_rec.pack(side="left", padx=(0, 8))

        self.btn_send_test = tk.Button(
            btn_form_f, text="📨 Tes Kirim Pesan", font=(FONT_NAME, 9, "bold"),
            bg="#0284c7", fg="#ffffff", activebackground="#0369a1", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=12, pady=4, command=self._send_test_message_to_current
        )
        self.btn_send_test.pack(side="left")

        # --- RIGHT PANEL: RECIPIENTS LIST TABLE ---
        right_panel = tk.Frame(body, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        right_panel.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        # Top Bar Table with proper spacing
        tb_top = tk.Frame(right_panel, bg="#ffffff")
        tb_top.pack(fill="x", pady=(0, 8))

        tk.Label(
            tb_top, text="📋 Daftar ID Penerima Notifikasi",
            font=(FONT_NAME, 11, "bold"), fg="#0f172a", bg="#ffffff"
        ).pack(side="left")

        btn_box_top = tk.Frame(tb_top, bg="#ffffff")
        btn_box_top.pack(side="right")

        btn_new = tk.Button(
            btn_box_top, text="➕ Tambah Penerima", font=(FONT_NAME, 8, "bold"),
            bg="#059669", fg="#ffffff", activebackground="#047857", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=self._reset_to_new_recipient
        )
        btn_new.pack(side="left", padx=(0, 6))

        btn_del = tk.Button(
            btn_box_top, text="🗑️ Hapus", font=(FONT_NAME, 8, "bold"),
            bg="#ef4444", fg="#ffffff", activebackground="#dc2626", activeforeground="#ffffff",
            relief="flat", cursor="hand2", padx=10, pady=3, command=self._do_delete_recipient
        )
        btn_del.pack(side="left")

        # Table Frame with Vertical & Horizontal Scrollbars
        table_container = tk.Frame(right_panel, bg="#ffffff")
        table_container.pack(fill="both", expand=True)

        cols = ("id", "chat_id", "name", "username", "role", "status")
        self.tree = ttk.Treeview(table_container, columns=cols, show="headings", height=14)

        self.tree.heading("id", text="No")
        self.tree.heading("chat_id", text="Telegram ID")
        self.tree.heading("name", text="Nama Penerima")
        self.tree.heading("username", text="Username")
        self.tree.heading("role", text="Peran / Hak Akses")
        self.tree.heading("status", text="Status")

        self.tree.column("id", width=45, minwidth=40, anchor="center")
        self.tree.column("chat_id", width=120, minwidth=110, anchor="center")
        self.tree.column("name", width=200, minwidth=160, anchor="w")
        self.tree.column("username", width=130, minwidth=110, anchor="w")
        self.tree.column("role", width=180, minwidth=150, anchor="w")
        self.tree.column("status", width=95, minwidth=85, anchor="center")

        tree_scroll_y = ttk.Scrollbar(table_container, orient="vertical", command=self.tree.yview)
        tree_scroll_x = ttk.Scrollbar(table_container, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=tree_scroll_y.set, xscrollcommand=tree_scroll_x.set)

        tree_scroll_y.pack(side="right", fill="y")
        tree_scroll_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        # Pagination Control (15 Baris / Halaman)
        from desktop.views.pagination_helper import TablePaginator
        self.paginator = TablePaginator(right_panel, self._load_recipients_table, page_size=15, bg="#ffffff")
        self.paginator.pack(fill="x", side="bottom", pady=(6, 0))

    def _toggle_token_visibility(self):
        self.ent_bot_token.configure(state="normal")
        if self.var_show_token.get():
            self.ent_bot_token.configure(show="")
        else:
            self.ent_bot_token.configure(show="*")
        self.ent_bot_token.configure(state="readonly")

    def _test_bot_connection(self):
        def _task():
            from desktop.telegram_notifier import test_telegram_bot_connection
            return test_telegram_bot_connection(DEFAULT_BOT_TOKEN)

        def _on_done(result):
            if not self.winfo_exists(): return
            ok, bot_info, msg = result
            if ok:
                b_name = bot_info.get("first_name", "")
                b_user = bot_info.get("username", "")
                self.lbl_bot_name.configure(text=f"@{b_user} ({b_name})")
                messagebox.showinfo(
                    "Koneksi Bot Berhasil",
                    f"✅ Bot Telegram Berhasil Terhubung!\n\n"
                    f"• Nama Bot : {b_name}\n"
                    f"• Username : @{b_user}\n"
                    f"• Bot ID   : {bot_info.get('id')}\n\n"
                    f"Status: Server Telegram siap mengirimkan notifikasi.",
                    parent=self
                )
            else:
                messagebox.showerror("Koneksi Gagal", f"❌ {msg}", parent=self)

        from desktop.api_client import run_in_background
        run_in_background(_task, on_done=_on_done, root=self)

    def _load_recipients_table(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        page_items, start_idx = self.paginator.get_slice(self.recipients_list)

        for idx, r in enumerate(page_items):
            is_dev = r.get("is_developer") or str(r.get("chat_id")) == DEV_CHAT_ID
            role_txt = "🔒 DEVELOPER (Hardcoded)" if is_dev else "👤 USER / OWNER"
            status_txt = "🟢 Aktif" if r.get("is_active", True) else "🔴 Nonaktif"

            self.tree.insert("", "end", iid=str(r.get("chat_id")), values=(
                start_idx + idx + 1,
                r.get("chat_id", "-"),
                r.get("name", "-"),
                r.get("username", "-"),
                role_txt,
                status_txt
            ))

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

        self.var_act.set(r.get("notify_activation", True))
        self.var_sales.set(r.get("notify_sales", True))
        self.var_eod.set(r.get("notify_eod", True))
        self.var_stock.set(r.get("notify_low_stock", True))

        self.cb_status.configure(state="normal")
        self.cb_status.set("Aktif (Menerima Pesan)" if r.get("is_active", True) else "Nonaktif (Senyap)")

        # APPLY READ-ONLY LOCK FOR DEVELOPER
        if is_dev:
            self.lbl_badge_role.configure(
                text="🔒 Akun Developer & System Administrator (Hardcoded & Read-Only)",
                fg="#059669", bg="#ecfdf5"
            )
            self.ent_chat_id.configure(state="readonly", fg="#059669")
            self.ent_recipient_name.configure(state="readonly", fg="#059669")
            self.ent_username.configure(state="readonly", fg="#059669")
            self.cb_status.configure(state="disabled")
            self.btn_save_rec.configure(state="disabled", bg="#94a3b8")
        else:
            self.lbl_badge_role.configure(
                text="👤 Akun Penerima Notifikasi Tambahan (Dapat Diedit & Disesuaikan)",
                fg="#0284c7", bg="#f0f9ff"
            )
            self.ent_chat_id.configure(state="normal", fg="#0f172a")
            self.ent_recipient_name.configure(state="normal", fg="#0f172a")
            self.ent_username.configure(state="normal", fg="#0f172a")
            self.cb_status.configure(state="readonly")
            self.btn_save_rec.configure(state="normal", bg="#059669")

    def _reset_to_new_recipient(self):
        self.selected_recipient = None
        self.lbl_badge_role.configure(
            text="➕ Tambah Penerima Notifikasi Baru",
            fg="#0284c7", bg="#f0f9ff"
        )
        self.ent_chat_id.configure(state="normal", fg="#0f172a")
        self.ent_chat_id.delete(0, "end")

        self.ent_recipient_name.configure(state="normal", fg="#0f172a")
        self.ent_recipient_name.delete(0, "end")

        self.ent_username.configure(state="normal", fg="#0f172a")
        self.ent_username.delete(0, "end")

        self.var_act.set(True)
        self.var_sales.set(True)
        self.var_eod.set(True)
        self.var_stock.set(True)

        self.cb_status.configure(state="readonly")
        self.cb_status.current(0)

        self.btn_save_rec.configure(state="normal", bg="#059669")
        self.ent_chat_id.focus_set()

    def _on_tree_selected(self, event):
        sel = self.tree.selection()
        if sel:
            chat_id = str(sel[0])
            r = next((item for item in self.recipients_list if str(item.get("chat_id")) == chat_id), None)
            if r:
                self._fill_form(r)

    def _do_save_recipient(self):
        if self.selected_recipient and (self.selected_recipient.get("is_developer") or str(self.selected_recipient.get("chat_id")) == DEV_CHAT_ID):
            messagebox.showwarning("Terkunci", "Akun Developer bersifat permanen dan tidak dapat diubah.", parent=self)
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
            "notify_activation": self.var_act.get(),
            "notify_sales": self.var_sales.get(),
            "notify_eod": self.var_eod.get(),
            "notify_low_stock": self.var_stock.get(),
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
        token = DEFAULT_BOT_TOKEN

        if not chat_id:
            messagebox.showwarning("Peringatan", "Masukkan Telegram Chat ID terlebih dahulu!", parent=self)
            return

        test_msg = (
            "🤖 <b>UJI COBA NOTIFIKASI TELEGRAM TOKOKU POS</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"Halo <b>{name}</b>,\n"
            "Sistem bot notifikasi POS TOKOKU berhasil terhubung dan siap mengirimkan notifikasi penjualan serta aktivitas toko secara realtime.\n"
            "━━━━━━━━━━━━━━━━━━━━━━━\n"
            "✅ <i>Status: Uji Coba Berhasil.</i>"
        )

        def _task():
            return send_telegram_msg(test_msg, chat_id=chat_id, token=token)

        def _on_done(res):
            if not self.winfo_exists(): return
            ok, msg = res
            if ok:
                messagebox.showinfo(
                    "Pesan Terkirim",
                    f"✅ Pesan uji coba berhasil dikirim ke Telegram Chat ID: [{chat_id}]!\n\nSilakan cek aplikasi Telegram Anda.",
                    parent=self
                )
            else:
                messagebox.showerror(
                    "Gagal Mengirim",
                    f"❌ Gagal mengirim pesan ke Chat ID [{chat_id}]:\n\n{msg}",
                    parent=self
                )

        from desktop.api_client import run_in_background
        run_in_background(_task, on_done=_on_done, root=self)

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
        save_client_config(client_config)

        messagebox.showinfo("Sukses", f"Penerima '{name}' berhasil dihapus.", parent=self)
        self._load_recipients_table()
        if self.recipients_list:
            self._fill_form(self.recipients_list[0])

    def _do_save_all(self):
        client_config["telegram_bot_token"] = DEFAULT_BOT_TOKEN
        client_config["telegram_recipients"] = self.recipients_list
        save_client_config(client_config)

        messagebox.showinfo(
            "Konfigurasi Disimpan",
            "✅ Seluruh konfigurasi Bot & Penerima Notifikasi Telegram berhasil disimpan!",
            parent=self
        )
        if self.on_saved:
            self.on_saved()
        self.destroy()
