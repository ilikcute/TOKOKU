import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import timedelta
from desktop.locale_id import get_today_wib, now_wib, parse_date_input
import time

from desktop.styles import (
    BG_INFO,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_PURPLE_TINT,
    BG_STATUS_BAR,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BG_TEAL_TINT,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_GREEN_HOVER,
    COLOR_PRIMARY,
    COLOR_PURPLE_VIBRANT,
    COLOR_RED,
    COLOR_WARNING,
    COLOR_YELLOW,
    FONT_MONO_NAME,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_PLACEHOLDER,
    TEXT_PRIMARY,
    TEXT_RED_LIGHT,
    TEXT_SECONDARY,
    TEXT_SKY_ACCENT,
    attach_focus_lifecycle,
)
from desktop.design_system import FONT_CAPTION, FONT_EMPHASIS, FONT_LABEL, FONT_SECTION
from desktop.spacing import (
    SP_0,
    SP_10,
    SP_12,
    SP_16,
    SP_2,
    SP_4,
    SP_6,
    SP_8,
)
from desktop.api_client import api_client, run_in_background, post_to_ui
from desktop.config import client_config
from desktop.views.modal_helper import StandardModal
from desktop.views.view_mixins import KPICardMixin
from desktop.views.button_helper import create_btn_danger, create_btn_secondary
from desktop.styles import FONT_MONO


class InventoryRecalculationDialog(KPICardMixin, StandardModal):
    """
    ⚡ Modern StandardModal: Dialog UI Engine Rekalkulasi & Sinkronisasi Saldo Persediaan:
    Disaster Recovery & Ledger Self-Healing dengan tampilan standar seragam,
    live visual progress bar, real-time terminal log, dan kartu ringkasan KPI.
    """
    def __init__(self, parent, store_id=None):
        self.parent = parent
        self.store_id = store_id or (client_config.get("store_id") or 1)
        self.is_running = False
        self.stores_list = []

        super().__init__(
            parent,
            title="Engine Rekalkulasi & Sinkronisasi Saldo Persediaan",
            subtitle="Rekonstruksi saldo stok harian/bulanan, stok aktual, dan sinkronisasi jurnal buku besar.",
            width=1100,
            height=640,
            icon_symbol="",
            resizable=True
        )

        self._build_ui()
        self._load_stores()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: (self._on_close(), "break")[1])

    def _build_ui(self):
        # 1. ACTION BUTTONS IN BOTTOM BAR
        self.btn_close = self.btn_cancel
        self.btn_close.configure(text="Batal [Esc]", command=self._on_close)

        self.btn_start = create_btn_danger(
            self.bottom_bar, text="▶ Mulai Rekalkulasi & Sinkronisasi", size="sm", command=self._start_recalculation
        )
        self.btn_start.pack(side="right", padx=(SP_0, SP_8))

        lbl_bot_hint = tk.Label(
            self.bottom_bar, text="Proses berjalan aman di latar belakang tanpa mengubah faktur transaksi fisik.",
            font=FONT_CAPTION, fg=TEXT_PLACEHOLDER, bg=BG_MODAL_CANVAS
        )
        lbl_bot_hint.pack(side="left")

        # 2. MAIN WHITE CONTAINER CARD
        card = tk.Frame(self.card_container, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1)
        card.pack(fill="both", expand=True)

        # --- A. KPI SUMMARY CARDS (4 Columns) ---
        kpi_row = tk.Frame(card, bg=BG_SURFACE_CARD)
        kpi_row.pack(fill="x", pady=(SP_0, SP_10))
        kpi_row.columnconfigure(0, weight=1)
        kpi_row.columnconfigure(1, weight=1)
        kpi_row.columnconfigure(2, weight=1)
        kpi_row.columnconfigure(3, weight=1)

        self.kpi_box_days = self._create_kpi_card(kpi_row, 0, "Hari Rekonstruksi", "-", COLOR_BLUE, BG_INFO)
        self.kpi_box_healed = self._create_kpi_card(kpi_row, 1, "Selisih Dipulihkan", "-", COLOR_GREEN, BG_SUCCESS)
        self.kpi_box_prods = self._create_kpi_card(kpi_row, 2, "Total Produk Toko", "-", COLOR_PURPLE_VIBRANT, BG_PURPLE_TINT)
        self.kpi_box_status = self._create_kpi_card(kpi_row, 3, "Integritas Persediaan", "SIAP", BG_MODAL_HEADER, BG_TEAL_TINT)

        # --- B. PARAMETER & SCOPE CONFIGURATION BOX ---
        cfg_frame = tk.Frame(card, bg=BG_INPUT_MUTED, padx=SP_16, pady=SP_10, relief="solid", bd=1)
        cfg_frame.pack(fill="x", pady=(SP_0, SP_10))

        # Row 1: Cabang Toko
        r1 = tk.Frame(cfg_frame, bg=BG_INPUT_MUTED)
        r1.pack(fill="x", pady=(SP_0, SP_8))

        tk.Label(r1, text="Cabang Toko:", font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left", padx=(SP_0, SP_6))
        self.cb_store = ttk.Combobox(r1, state="readonly", width=34)
        self.cb_store.pack(side="left")

        # Row 2: Cakupan Audit Radio Buttons (Preset Scopes)
        r2 = tk.Frame(cfg_frame, bg=BG_INPUT_MUTED)
        r2.pack(fill="x", pady=(SP_0, SP_6))

        tk.Label(r2, text="Cakupan Audit:", font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_INPUT_MUTED, width=14, anchor="w").pack(side="left", padx=(SP_0, SP_6))

        self.scope_var = tk.StringVar(value="30_DAYS")
        rb_30 = tk.Radiobutton(
            r2, text="30 Hari Terakhir (Disarankan)", variable=self.scope_var, value="30_DAYS",
            font=FONT_LABEL, bg=BG_INPUT_MUTED, fg=COLOR_PRIMARY, command=self._on_scope_change
        )
        rb_30.pack(side="left", padx=(SP_0, SP_12))

        rb_90 = tk.Radiobutton(
            r2, text="90 Hari Terakhir", variable=self.scope_var, value="90_DAYS",
            font=FONT_LABEL, bg=BG_INPUT_MUTED, fg=COLOR_PURPLE_VIBRANT, command=self._on_scope_change
        )
        rb_90.pack(side="left", padx=(SP_0, SP_12))

        rb_full = tk.Radiobutton(
            r2, text="Penuh Dari Awal Transaksi (Disaster Recovery)", variable=self.scope_var, value="FULL",
            font=FONT_LABEL, bg=BG_INPUT_MUTED, fg=COLOR_BLUE, command=self._on_scope_change
        )
        rb_full.pack(side="left")

        # Row 3: Tanggal Kustom (Disandingkan langsung dengan input tanggalnya)
        r3 = tk.Frame(cfg_frame, bg=BG_INPUT_MUTED)
        r3.pack(fill="x")

        # Spacer sejajar dengan label "Cakupan Audit:"
        tk.Label(r3, text="", bg=BG_INPUT_MUTED, width=14).pack(side="left", padx=(SP_0, SP_6))

        rb_custom = tk.Radiobutton(
            r3, text="Rentang Tanggal Kustom", variable=self.scope_var, value="CUSTOM",
            font=FONT_LABEL, bg=BG_INPUT_MUTED, fg=COLOR_WARNING, command=self._on_scope_change
        )
        rb_custom.pack(side="left", padx=(SP_0, SP_10))
        self._scope_radios = (rb_30, rb_90, rb_full, rb_custom)

        self.lbl_custom_date = tk.Label(r3, text="Tanggal Mulai (YYYY-MM-DD):", font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_INPUT_MUTED)
        self.lbl_custom_date.pack(side="left", padx=(SP_0, SP_6))

        self.ent_start_date = tk.Entry(
            r3, font=FONT_EMPHASIS, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
            relief="solid", bd=1, width=14
        )
        self.ent_start_date.insert(0, (get_today_wib() - timedelta(days=30)).strftime("%Y-%m-%d"))
        self.ent_start_date.pack(side="left")
        attach_focus_lifecycle(self.ent_start_date)
        self.ent_start_date.configure(state="disabled", bg=BG_STATUS_BAR)

        # --- C. PROGRESS BAR & STATUS ---
        prog_top = tk.Frame(card, bg=BG_SURFACE_CARD)
        prog_top.pack(fill="x", pady=(SP_0, SP_4))

        self.lbl_status = tk.Label(
            prog_top, text="Status: Menunggu eksekusi pengguna...",
            font=FONT_EMPHASIS, fg=TEXT_SECONDARY, bg=BG_SURFACE_CARD
        )
        self.lbl_status.pack(side="left")

        self.lbl_pct = tk.Label(
            prog_top, text="0%", font=FONT_EMPHASIS, fg=COLOR_PRIMARY, bg=BG_SURFACE_CARD
        )
        self.lbl_pct.pack(side="right")

        self.progressbar = ttk.Progressbar(card, mode="indeterminate")
        self.progressbar.pack(fill="x", pady=(SP_0, SP_10))

        # --- D. REAL-TIME TERMINAL LOG CONSOLE ---
        tk.Label(
            card, text="LOG AUDIT & REKONSTRUKSI PERSISTEN (REAL-TIME CONSOLE):",
            font=FONT_LABEL, fg=TEXT_MUTED, bg=BG_SURFACE_CARD
        ).pack(anchor="w", pady=(SP_0, SP_4))

        log_box = tk.Frame(card, bg=TEXT_PRIMARY, relief="solid", bd=1)
        log_box.pack(fill="both", expand=True)

        self.txt_log = tk.Text(
            log_box, bg=TEXT_PRIMARY, fg=TEXT_SKY_ACCENT, font=FONT_MONO,
            wrap="word", relief="flat", padx=SP_12, pady=SP_10
        )
        self.txt_log.tag_config("info", foreground=TEXT_SKY_ACCENT)
        self.txt_log.tag_config("success", foreground=COLOR_GREEN_HOVER)
        self.txt_log.tag_config("warn", foreground=COLOR_YELLOW)
        self.txt_log.tag_config("error", foreground=TEXT_RED_LIGHT)
        scroll_log = ttk.Scrollbar(log_box, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=scroll_log.set)

        self.txt_log.pack(side="left", fill="both", expand=True)
        scroll_log.pack(side="right", fill="y")

        self._log("Siap. Pilih cakupan audit dan klik 'Mulai Rekalkulasi & Sinkronisasi'.")



    def _on_scope_change(self):
        mode = self.scope_var.get()
        if mode == "CUSTOM":
            self.ent_start_date.configure(state="normal", bg=BG_SURFACE_CARD)
            self.lbl_custom_date.configure(fg=TEXT_PRIMARY)
            self.ent_start_date.focus_set()
        else:
            self.ent_start_date.configure(state="disabled", bg=BG_STATUS_BAR)
            self.lbl_custom_date.configure(fg=TEXT_MUTED)

    def _load_stores(self):
        def _task():
            return api_client.get_stores()

        def _on_done(stores):
            if not self.winfo_exists():
                return
            self.stores_list = stores or []
            names = [f"{s['id']} - {s['name']}" for s in self.stores_list]
            self.cb_store["values"] = names
            for idx, s in enumerate(self.stores_list):
                if s["id"] == self.store_id:
                    self.cb_store.current(idx)
                    break
            if not self.cb_store.get() and names:
                self.cb_store.current(0)

        def _on_error(err):
            if not self.winfo_exists():
                return
            messagebox.showerror("Gagal Memuat Cabang", f"Gagal memuat daftar toko/cabang:\n{err}", parent=self)

        run_in_background(_task, on_done=_on_done, on_error=_on_error, root=self)

    def _log(self, message, level="INFO"):
        if not self.winfo_exists() or not self.txt_log.winfo_exists():
            return
        ts = now_wib().strftime("%H:%M:%S")
        prefix = f"[{ts}]"
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"{prefix} {message}\n", level.lower())
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _start_recalculation(self):
        if self.is_running:
            return

        if not self.stores_list:
            messagebox.showerror("Error", "Belum ada Cabang Toko yang terdaftar di database!", parent=self)
            return

        selected_store_str = self.cb_store.get()
        target_store_id = self.store_id
        if selected_store_str and " - " in selected_store_str:
            try:
                target_store_id = int(selected_store_str.split(" - ")[0])
            except ValueError:
                pass

        scope = self.scope_var.get()
        start_date = None
        today = get_today_wib()

        if scope == "30_DAYS":
            start_date = today - timedelta(days=30)
        elif scope == "90_DAYS":
            start_date = today - timedelta(days=90)
        elif scope == "CUSTOM":
            val = self.ent_start_date.get().strip()
            try:
                start_date = parse_date_input(val)
            except ValueError:
                start_date = None
            if not start_date:
                messagebox.showerror("Format Salah", "Format Tanggal Mulai harus YYYY-MM-DD!", parent=self)
                return

            if start_date > today:
                messagebox.showwarning(
                    "Tanggal Tidak Valid",
                    f"Tanggal Mulai ({start_date.strftime('%Y-%m-%d')}) tidak boleh berada di masa depan!",
                    parent=self
                )
                return

        start_date_str = start_date.strftime("%Y-%m-%d") if start_date else "Awal Transaksi (Full Inception)"

        confirm_msg = (
            f"Anda akan menjalankan Engine Rekalkulasi & Sinkronisasi untuk:\n\n"
            f"• Cabang Toko   : #{target_store_id}\n"
            f"• Cakupan Audit : {start_date_str} s/d {today.strftime('%Y-%m-%d')}\n\n"
            f"Sistem akan merekonstruksi seluruh snapshot saldo harian & bulanan, serta mensinkronkan saldo fisik real-time.\n\n"
            f"Lanjutkan proses?"
        )
        if not messagebox.askyesno("Konfirmasi Rekalkulasi Persediaan", confirm_msg, parent=self):
            return

        self.is_running = True
        self.btn_start.configure(state="disabled", text="Memproses...")
        self.btn_close.configure(state="disabled")
        self.cb_store.configure(state="disabled")
        for rb in getattr(self, "_scope_radios", ()):
            rb.configure(state="disabled")
        self.ent_start_date.configure(state="disabled")

        self.progressbar.configure(mode="indeterminate")
        self.progressbar.start(12)
        self.lbl_status.configure(text="Status: Sedang memproses rekalkulasi dan sinkronisasi persediaan...", fg=COLOR_WARNING)
        self.lbl_pct.configure(text="Memproses...")

        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

        self._log(f"Inisialisasi Engine Rekalkulasi untuk Toko #{target_store_id}...")
        self._log(f"Rentang audit: {start_date_str} s/d {today.strftime('%Y-%m-%d')}")
        self._log("Langkah 1: Menghubungkan ke buku besar stock_movements (Single Source of Truth)...")

        def _task():
            time.sleep(0.3)
            post_to_ui(self._log, "Langkah 2: Memeriksa dan merekonstruksi snapshot saldo harian (DailyStockBalance)...")
            return api_client.recalculate_inventory(
                store_id=target_store_id,
                start_date=start_date.strftime("%Y-%m-%d") if start_date else None,
                timeout=300
            )

        run_in_background(_task, on_done=self._on_success, on_error=self._on_error, root=self)

    def _on_success(self, res):
        if not self.winfo_exists():
            return

        self.is_running = False
        self.progressbar.stop()
        self.progressbar.configure(mode="determinate", value=100)
        self.lbl_pct.configure(text="100% Selesai")
        self.lbl_status.configure(text="Status: Rekalkulasi & Sinkronisasi Selesai 100%!", fg=COLOR_GREEN)

        self.btn_start.configure(state="normal", text="▶ Jalankan Ulang")
        self.btn_close.configure(state="normal")
        self.cb_store.configure(state="readonly")
        for rb in getattr(self, "_scope_radios", ()):
            rb.configure(state="normal")
        self._on_scope_change()

        days = res.get("days_rebuilt", 0)
        healed = res.get("discrepancies_healed", 0)
        prods = res.get("total_products", 0)
        journals_healed = res.get("journals_healed", 0)
        gl_status = str(res.get("gl_sync_status") or "ok").lower()
        gl_error = res.get("gl_error")

        self._log(f"Langkah 3: Rekonstruksi snapshot harian selesai ({days} hari diproses).", level="SUCCESS")
        self._log("Langkah 4: Snapshot bulanan (MonthlyStockBalance) diperbarui.", level="SUCCESS")
        self._log(f"Langkah 5: Sinkronisasi fisik real-time selesai ({healed} selisih stok dipulihkan).", level="SUCCESS")
        self._log(f"Langkah 6: Sinkronisasi Buku Besar Laporan Keuangan (GL) selesai ({journals_healed} jurnal bulan terlewat dipulihkan).", level="SUCCESS")
        self._log(f"Langkah 7: Total {prods} produk toko telah terverifikasi.", level="SUCCESS")

        # Update KPI Badges
        self.kpi_box_days.configure(text=f"{days} Hari")
        self.kpi_box_healed.configure(text=f"{healed} Item Dipulihkan")
        self.kpi_box_prods.configure(text=f"{prods} Produk")

        if gl_status == "warning" or gl_error:
            warn_detail = str(gl_error or "Sebagian sinkronisasi jurnal GL memerlukan pemeriksaan manual.")
            self._log(f"PERINGATAN SINKRONISASI GL: {warn_detail}", level="WARN")
            self.lbl_status.configure(text="Status: Stok Selesai, Sinkronisasi GL Ada Peringatan!", fg=COLOR_WARNING)
            self.kpi_box_status.configure(text="PERINGATAN GL", fg=COLOR_WARNING)
            messagebox.showwarning(
                "Rekalkulasi Selesai dengan Peringatan GL",
                f"Rekalkulasi saldo persediaan selesai ({days} hari, {healed} item dipulihkan), "
                f"tetapi sinkronisasi Buku Besar (GL) melaporkan peringatan:\n\n{warn_detail}",
                parent=self,
            )
        else:
            self._log("PROSES REKALKULASI & SINKRONISASI SELESAI DENGAN SUKSES!", level="SUCCESS")
            self.kpi_box_status.configure(text="100% SINKRON", fg=COLOR_GREEN)
            messagebox.showinfo(
                "Rekalkulasi Berhasil",
                f"Rekalkulasi & Sinkronisasi Persediaan Selesai!\n\n"
                f"• Hari Direkonstruksi  : {days} Hari\n"
                f"• Selisih Dipulihkan   : {healed} Item\n"
                f"• Total Produk Toko    : {prods} Produk\n\n"
                f"Integritas database persediaan telah 100% dipulihkan dan disinkronkan.",
                parent=self
            )

        # Refresh inventory view hanya jika tab inventory sudah pernah diinstansiasi
        views = getattr(self.parent, "views", None)
        if views is not None and (not hasattr(views, "is_instantiated") or views.is_instantiated("inventory")):
            inv_view = views.get("inventory")
            if inv_view is not None and hasattr(inv_view, "load_data"):
                inv_view.load_data()

    def _on_error(self, err_msg):
        if not self.winfo_exists():
            return

        self.is_running = False
        self.progressbar.stop()
        self.lbl_pct.configure(text="Gagal")
        self.lbl_status.configure(text="Status: Terjadi kesalahan saat rekalkulasi!", fg=COLOR_RED)

        self.btn_start.configure(state="normal", text="▶ Coba Lagi")
        self.btn_close.configure(state="normal")
        self.cb_store.configure(state="readonly")
        for rb in getattr(self, "_scope_radios", ()):
            rb.configure(state="normal")
        self._on_scope_change()

        self._log(f"ERROR: {err_msg}", level="ERROR")
        self.kpi_box_status.configure(text="GAGAL", fg=COLOR_RED)

        messagebox.showerror("Gagal Rekalkulasi", f"Proses rekalkulasi terhenti:\n\n{err_msg}", parent=self)

    def _on_close(self):
        if self.is_running:
            messagebox.showwarning(
                "Proses Sedang Berjalan",
                "Proses rekalkulasi dan pemulihan saldo persediaan sedang berjalan di server database.\n\n"
                "Jendela tidak dapat ditutup sampai proses selesai demi menjaga integritas koneksi dan tampilan log audit.",
                parent=self
            )
            return
        self.close_modal()
