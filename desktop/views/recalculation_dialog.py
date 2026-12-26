from datetime import timedelta
import time
import tkinter as tk
from tkinter import messagebox, ttk

import desktop.styles as _styles
from desktop.api_client import api_client, post_to_ui, run_in_background
from desktop.config import client_config
from desktop.design_system import (
    auto_wrap_label,
    bind_readonly_combobox,
    create_text_input,
)
from desktop.locale_id import get_today_wib, now_wib, parse_date_input
from desktop.spacing import SP_0, SP_4, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_GREEN,
    COLOR_GREEN_HOVER,
    COLOR_PRIMARY,
    COLOR_RED,
    COLOR_WARNING,
    COLOR_YELLOW,
    FONT_MONO_NAME,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_RED_LIGHT,
    TEXT_SECONDARY,
    TEXT_SKY_ACCENT,
    _get_monitor_for_window,
    center_window,
    font_px,
    scale_dpi,
)
from desktop.views.button_helper import create_bordered_button, create_btn_primary
from desktop.views.modal_helper import StandardModal
from desktop.views.view_mixins import KPICardMixin


def _set_input_disabled(ent, disabled=True):
    wrap = getattr(ent, "_border_wrap", None)
    if disabled:
        ent.configure(state="disabled", disabledbackground=BG_INPUT_MUTED)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_MUTED, highlightbackground=BORDER_DEFAULT, highlightthickness=1)
    else:
        ent.configure(state="normal", bg=BG_INPUT_FIELD)
        if wrap is not None:
            wrap.configure(bg=BG_INPUT_FIELD, highlightbackground=BORDER_CONTROL, highlightthickness=1)


class InventoryRecalculationDialog(KPICardMixin, StandardModal):
    """
    Dialog UI Engine Rekalkulasi & Sinkronisasi Saldo Persediaan.
    Tanpa pita header, tanpa subjudul, tanpa bingkai berlapis, satu tombol primary.
    """

    def __init__(self, parent, store_id=None):
        self.parent = parent
        self.store_id = store_id or (client_config.get("store_id") or 1)
        self.is_running = False
        self.stores_list = []

        try:
            _mx, _my, sw, sh = _get_monitor_for_window(parent)
            tk_sw, tk_sh = int(parent.winfo_screenwidth()), int(parent.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            dpi = max(1.0, float(_styles.DPI_SCALE))
            dlg_w = min(1060, max(820, int((sw - scale_dpi(40)) / dpi)))
            dlg_h = min(680, max(480, int((sh * MODAL_MAX_HEIGHT_RATIO) / dpi)))
        except Exception:
            dlg_w, dlg_h = 1040, 640

        super().__init__(
            parent,
            title="Engine Rekalkulasi & Sinkronisasi Saldo Persediaan",
            width=dlg_w,
            height=dlg_h,
            resizable=True,
            scrollable=False,
        )

        self._build_ui()
        self._load_stores()
        self._fit_geometry()
        self.after_idle(self._fit_geometry)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda _e: (self._on_close(), "break")[1])

    def _fit_geometry(self):
        try:
            if not self.winfo_exists():
                return
            self.update_idletasks()
            _mx, _my, sw, sh = _get_monitor_for_window(self)
            tk_sw, tk_sh = int(self.winfo_screenwidth()), int(self.winfo_screenheight())
            if tk_sw > 0:
                sw = min(sw, tk_sw)
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            max_w = max(scale_dpi(680), sw - scale_dpi(40))
            max_h = max(scale_dpi(420), int(sh * MODAL_MAX_HEIGHT_RATIO))
            tw = min(self.modal_width, max_w)
            th = min(self.modal_height, max_h)
            self.modal_width, self.modal_height = tw, th
            self.geometry(f"{tw}x{th}")
            center_window(self, tw, th, self.parent)
        except Exception:
            pass

    def _build_ui(self):
        body_font = font_px(FONT_SIZE_BODY)
        bold_font = font_px(FONT_SIZE_BODY, "bold")
        caption_font = font_px(FONT_SIZE_CAPTION)
        mono_font = font_px(FONT_SIZE_CAPTION, family=FONT_MONO_NAME)

        st = ttk.Style(self)
        st.configure(
            "Recalc.TCombobox",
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
            "Recalc.TCombobox",
            bordercolor=[("disabled", BORDER_DEFAULT), ("focus", BORDER_FOCUS)],
            fieldbackground=[("disabled", BG_INPUT_MUTED), ("readonly", BG_INPUT_FIELD)],
            selectbackground=[("readonly", BG_INPUT_FIELD)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
        )
        st.configure(
            "Recalc.TRadiobutton",
            background=BG_MODAL_CANVAS,
            foreground=TEXT_PRIMARY,
            font=body_font,
        )
        st.map(
            "Recalc.TRadiobutton",
            background=[("active", BG_MODAL_CANVAS), ("disabled", BG_MODAL_CANVAS)],
            foreground=[("disabled", TEXT_MUTED)],
        )

        # 1. Footer: petunjuk kiri, Batal -> Mulai Rekalkulasi (1 primary kanan)
        self.btn_cancel.destroy()
        self.btn_start = create_btn_primary(
            self.bottom_bar,
            text="Mulai Rekalkulasi & Sinkronisasi",
            size="md",
            command=self._start_recalculation,
        )
        self.btn_start.pack(side="right", padx=(SP_8, SP_0))

        self._cancel_wrap, self.btn_close = create_bordered_button(
            self.bottom_bar,
            text="Batal [Esc]",
            variant="secondary",
            size="md",
            command=self._on_close,
        )
        self.btn_cancel = self.btn_close
        self._cancel_wrap.pack(side="right")

        lbl_bot_hint = tk.Label(
            self.bottom_bar,
            text="Berjalan aman di latar belakang tanpa mengubah faktur fisik.",
            font=caption_font,
            fg=TEXT_MUTED,
            bg=BG_MODAL_CANVAS,
            anchor="w",
        )
        lbl_bot_hint.pack(side="left", fill="x", expand=True, padx=(SP_0, SP_12))
        auto_wrap_label(lbl_bot_hint, margin=SP_8, min_width=160)

        # 2. Main Body langsung di BG_MODAL_CANVAS
        body = tk.Frame(self.card_container, bg=BG_MODAL_CANVAS)
        body.pack(fill="both", expand=True)

        # A. 4 KPI Summary Cards (angka netral saat awal)
        kpi_row = tk.Frame(body, bg=BG_MODAL_CANVAS)
        kpi_row.pack(fill="x", pady=(SP_0, SP_12))
        for col in range(4):
            kpi_row.columnconfigure(col, weight=1, uniform="rc_kpi")

        self.kpi_box_days = self._create_kpi_card(kpi_row, 0, "Hari Rekonstruksi", "-", TEXT_PRIMARY)
        self.kpi_box_healed = self._create_kpi_card(kpi_row, 1, "Selisih Dipulihkan", "-", TEXT_PRIMARY)
        self.kpi_box_prods = self._create_kpi_card(kpi_row, 2, "Total Produk Toko", "-", TEXT_PRIMARY)
        self.kpi_box_status = self._create_kpi_card(kpi_row, 3, "Integritas Persediaan", "Siap", TEXT_PRIMARY)

        # B. Parameter & Cakupan Audit
        cfg_grid = tk.Frame(body, bg=BG_MODAL_CANVAS)
        cfg_grid.pack(fill="x", pady=(SP_0, SP_12))
        cfg_grid.columnconfigure(0, weight=0, minsize=scale_dpi(135))
        cfg_grid.columnconfigure(1, weight=1)

        tk.Label(
            cfg_grid, text="Cabang Toko", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).grid(row=0, column=0, sticky="w", pady=(SP_0, SP_8))
        self.cb_store = ttk.Combobox(
            cfg_grid, state="readonly", style="Recalc.TCombobox", font=body_font, width=36
        )
        self.cb_store.grid(row=0, column=1, sticky="w", pady=(SP_0, SP_8))
        bind_readonly_combobox(self.cb_store)

        tk.Label(
            cfg_grid, text="Cakupan Audit", font=bold_font,
            fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).grid(row=1, column=0, sticky="nw", pady=(SP_4, SP_0))

        scope_wrap = tk.Frame(cfg_grid, bg=BG_MODAL_CANVAS)
        scope_wrap.grid(row=1, column=1, sticky="ew")

        self.scope_var = tk.StringVar(value="30_DAYS")
        row_scopes = tk.Frame(scope_wrap, bg=BG_MODAL_CANVAS)
        row_scopes.pack(fill="x", pady=(SP_0, SP_4))

        rb_30 = ttk.Radiobutton(
            row_scopes, text="30 Hari Terakhir (Disarankan)", variable=self.scope_var,
            value="30_DAYS", style="Recalc.TRadiobutton", command=self._on_scope_change
        )
        rb_30.pack(side="left", padx=(SP_0, SP_12))

        rb_90 = ttk.Radiobutton(
            row_scopes, text="90 Hari Terakhir", variable=self.scope_var,
            value="90_DAYS", style="Recalc.TRadiobutton", command=self._on_scope_change
        )
        rb_90.pack(side="left", padx=(SP_0, SP_12))

        rb_full = ttk.Radiobutton(
            row_scopes, text="Penuh dari Awal Transaksi", variable=self.scope_var,
            value="FULL", style="Recalc.TRadiobutton", command=self._on_scope_change
        )
        rb_full.pack(side="left")

        row_custom = tk.Frame(scope_wrap, bg=BG_MODAL_CANVAS)
        row_custom.pack(fill="x")

        rb_custom = ttk.Radiobutton(
            row_custom, text="Rentang Tanggal Kustom", variable=self.scope_var,
            value="CUSTOM", style="Recalc.TRadiobutton", command=self._on_scope_change
        )
        rb_custom.pack(side="left", padx=(SP_0, SP_12))
        self._scope_radios = (rb_30, rb_90, rb_full, rb_custom)

        self.lbl_custom_date = tk.Label(
            row_custom, text="Tanggal Mulai (YYYY-MM-DD):", font=caption_font,
            fg=TEXT_MUTED, bg=BG_MODAL_CANVAS
        )
        self.lbl_custom_date.pack(side="left", padx=(SP_0, SP_8))

        date_wrap, self.ent_start_date = create_text_input(
            row_custom, font=body_font, height=34, pad_x=SP_8
        )
        date_wrap.configure(width=scale_dpi(145))
        date_wrap.pack(side="left")
        self.ent_start_date.insert(0, (get_today_wib() - timedelta(days=30)).strftime("%Y-%m-%d"))
        _set_input_disabled(self.ent_start_date, True)

        tk.Frame(body, bg=BORDER_DEFAULT, height=1).pack(fill="x", pady=(SP_0, SP_12))

        # C. Progress Bar & Status
        prog_top = tk.Frame(body, bg=BG_MODAL_CANVAS)
        prog_top.pack(fill="x", pady=(SP_0, SP_4))

        self.lbl_status = tk.Label(
            prog_top, text="Status: Menunggu eksekusi pengguna...",
            font=bold_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS
        )
        self.lbl_status.pack(side="left")

        self.lbl_pct = tk.Label(
            prog_top, text="0%", font=bold_font, fg=COLOR_PRIMARY, bg=BG_MODAL_CANVAS
        )
        self.lbl_pct.pack(side="right")

        self.progressbar = ttk.Progressbar(body, mode="indeterminate")
        self.progressbar.pack(fill="x", pady=(SP_0, SP_12))

        # D. Real-Time Terminal Log Console
        tk.Label(
            body, text="Log Audit & Rekonstruksi",
            font=bold_font, fg=TEXT_SECONDARY, bg=BG_MODAL_CANVAS, anchor="w"
        ).pack(fill="x", pady=(SP_0, SP_4))

        log_box = tk.Frame(
            body,
            bg=TEXT_PRIMARY,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        log_box.pack(fill="both", expand=True)
        log_box.rowconfigure(0, weight=1)
        log_box.columnconfigure(0, weight=1)

        self.txt_log = tk.Text(
            log_box, bg=TEXT_PRIMARY, fg=TEXT_SKY_ACCENT, font=mono_font,
            wrap="word", relief="flat", bd=0, padx=SP_12, pady=SP_8
        )
        self.txt_log.tag_config("info", foreground=TEXT_SKY_ACCENT)
        self.txt_log.tag_config("success", foreground=COLOR_GREEN_HOVER)
        self.txt_log.tag_config("warn", foreground=COLOR_YELLOW)
        self.txt_log.tag_config("error", foreground=TEXT_RED_LIGHT)
        scroll_log = ttk.Scrollbar(log_box, orient="vertical", command=self.txt_log.yview)

        def _sync_log_scroll(first, last):
            scroll_log.set(first, last)
            try:
                scroll_log.grid_remove() if (float(first) <= 0.0 and float(last) >= 1.0) else scroll_log.grid()
            except Exception:
                pass

        self.txt_log.configure(yscrollcommand=_sync_log_scroll)
        self.txt_log.grid(row=0, column=0, sticky="nsew")
        scroll_log.grid(row=0, column=1, sticky="ns")
        scroll_log.grid_remove()

        self._log("Siap. Pilih cakupan audit dan klik 'Mulai Rekalkulasi & Sinkronisasi'.")

    def _on_scope_change(self):
        mode = self.scope_var.get()
        if mode == "CUSTOM":
            _set_input_disabled(self.ent_start_date, False)
            self.lbl_custom_date.configure(fg=TEXT_PRIMARY)
            self.ent_start_date.focus_set()
        else:
            _set_input_disabled(self.ent_start_date, True)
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
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{ts}] {message}\n", level.lower())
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
                    parent=self,
                )
                return

        start_date_str = start_date.strftime("%Y-%m-%d") if start_date else "Awal Transaksi (Full Inception)"

        confirm_msg = (
            f"Anda akan menjalankan Engine Rekalkulasi & Sinkronisasi untuk:\n\n"
            f"- Cabang Toko   : #{target_store_id}\n"
            f"- Cakupan Audit : {start_date_str} s/d {today.strftime('%Y-%m-%d')}\n\n"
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
        _set_input_disabled(self.ent_start_date, True)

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
                timeout=300,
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

        self.btn_start.configure(state="normal", text="Jalankan Ulang")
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

        self.kpi_box_days.configure(text=f"{days} Hari")
        self.kpi_box_healed.configure(text=f"{healed} Item")
        self.kpi_box_prods.configure(text=f"{prods} Produk")

        if gl_status == "warning" or gl_error:
            warn_detail = str(gl_error or "Sebagian sinkronisasi jurnal GL memerlukan pemeriksaan manual.")
            self._log(f"PERINGATAN SINKRONISASI GL: {warn_detail}", level="WARN")
            self.lbl_status.configure(text="Status: Stok Selesai, Sinkronisasi GL Ada Peringatan!", fg=COLOR_WARNING)
            self.kpi_box_status.configure(text="Peringatan GL", fg=COLOR_WARNING)
            messagebox.showwarning(
                "Rekalkulasi Selesai dengan Peringatan GL",
                f"Rekalkulasi saldo persediaan selesai ({days} hari, {healed} item dipulihkan), "
                f"tetapi sinkronisasi Buku Besar (GL) melaporkan peringatan:\n\n{warn_detail}",
                parent=self,
            )
        else:
            self._log("PROSES REKALKULASI & SINKRONISASI SELESAI DENGAN SUKSES!", level="SUCCESS")
            self.kpi_box_status.configure(text="100% Sinkron", fg=COLOR_GREEN)
            messagebox.showinfo(
                "Rekalkulasi Berhasil",
                f"Rekalkulasi & Sinkronisasi Persediaan Selesai!\n\n"
                f"- Hari Direkonstruksi  : {days} Hari\n"
                f"- Selisih Dipulihkan   : {healed} Item\n"
                f"- Total Produk Toko    : {prods} Produk\n\n"
                f"Integritas database persediaan telah 100% dipulihkan dan disinkronkan.",
                parent=self,
            )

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

        self.btn_start.configure(state="normal", text="Coba Lagi")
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
                parent=self,
            )
            return
        self.close_modal()
