import tkinter as tk
from tkinter import ttk, messagebox
import customtkinter as ctk
from datetime import date, datetime, timedelta
import threading
import time

from desktop.styles import (
    FONT_NAME, FONT_MONO_NAME, format_rupiah, center_window, set_window_icon
)
from desktop.api_client import api_client, run_in_background
from desktop.config import client_config


class InventoryRecalculationDialog(tk.Toplevel):
    """
    Dialog UI Engine Rekalkulasi & Sinkronisasi Saldo Persediaan:
    Disaster Recovery & Ledger Self-Healing dengan tampilan standar seragam,
    live visual progress bar, real-time terminal log, dan kartu ringkasan KPI.
    """
    def __init__(self, parent, store_id=None):
        super().__init__(parent)
        self.parent = parent
        self.store_id = store_id or client_config.get("store_id", 1)

        self.title("Engine Rekalkulasi & Sinkronisasi Saldo Persediaan")
        self.geometry("1080x740")
        self.minsize(980, 640)
        self.resizable(True, True)
        self.configure(bg="#009688")
        self.transient(parent)
        self.grab_set()
        set_window_icon(self)

        self.is_running = False
        self.stores_list = []

        self._build_ui()
        center_window(self, 1080, 740, parent)
        self._load_stores()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        # 1. HEADER BAR (Standard Tokoku Deep Teal Header)
        header = tk.Frame(self, bg="#004d40", height=65, padx=20, pady=10)
        header.pack(fill="x", side="top")

        lbl_badge = tk.Label(
            header, text="🔧", font=(FONT_NAME, 18),
            bg="#38bdf8", fg="#004d40", width=2, height=1, relief="solid", bd=1
        )
        lbl_badge.pack(side="left", padx=(0, 14))

        title_box = tk.Frame(header, bg="#004d40")
        title_box.pack(side="left", fill="both", expand=True)

        tk.Label(
            title_box, text="Engine Rekalkulasi & Sinkronisasi Saldo Persediaan",
            font=(FONT_NAME, 14, "bold"), fg="#38bdf8", bg="#004d40"
        ).pack(anchor="w")

        tk.Label(
            title_box,
            text="Disaster Recovery & Ledger Self-Healing: Rekonstruksi snapshot harian/bulanan dari buku besar (SSOT) dan sinkronisasi saldo fisik live.",
            font=(FONT_NAME, 9), fg="#94a3b8", bg="#004d40"
        ).pack(anchor="w")

        # 2. BOTTOM ACTION BAR (Standard Tokoku Bottom Bar)
        bottom_bar = tk.Frame(self, bg="#009688", padx=16, pady=10)
        bottom_bar.pack(fill="x", side="bottom")

        self.btn_close = tk.Button(
            bottom_bar, text="Tutup", font=(FONT_NAME, 10, "bold"),
            bg="#64748b", fg="#ffffff", activebackground="#475569", relief="flat", cursor="hand2",
            padx=18, pady=6, command=self._on_close
        )
        self.btn_close.pack(side="right")

        self.btn_start = tk.Button(
            bottom_bar, text="▶️ Mulai Rekalkulasi & Sinkronisasi", font=(FONT_NAME, 10, "bold"),
            bg="#dc2626", fg="#ffffff", activebackground="#b91c1c", relief="flat", cursor="hand2",
            padx=18, pady=6, command=self._start_recalculation
        )
        self.btn_start.pack(side="right", padx=(0, 10))

        lbl_bot_hint = tk.Label(
            bottom_bar, text="🛡️ Proses berjalan aman di latar belakang tanpa mengubah faktur transaksi fisik.",
            font=(FONT_NAME, 9), fg="#e0f2fe", bg="#009688"
        )
        lbl_bot_hint.pack(side="left")

        # 3. MAIN WHITE CONTAINER CARD
        card = tk.Frame(self, bg="#ffffff", padx=16, pady=12, relief="solid", bd=1)
        card.pack(fill="both", expand=True, padx=16, pady=(10, 10))

        # --- A. KPI SUMMARY CARDS (4 Columns) ---
        kpi_row = tk.Frame(card, bg="#ffffff")
        kpi_row.pack(fill="x", pady=(0, 10))
        kpi_row.columnconfigure(0, weight=1)
        kpi_row.columnconfigure(1, weight=1)
        kpi_row.columnconfigure(2, weight=1)
        kpi_row.columnconfigure(3, weight=1)

        self.kpi_box_days = self._create_kpi_card(kpi_row, 0, "Hari Rekonstruksi", "-", "#0284c7", "#f0f9ff")
        self.kpi_box_healed = self._create_kpi_card(kpi_row, 1, "Selisih Dipulihkan", "-", "#16a34a", "#f0fdf4")
        self.kpi_box_prods = self._create_kpi_card(kpi_row, 2, "Total Produk Toko", "-", "#8b5cf6", "#f5f3ff")
        self.kpi_box_status = self._create_kpi_card(kpi_row, 3, "Integritas Persediaan", "SIAP", "#0f766e", "#f0fdfa")

        # --- B. PARAMETER & SCOPE CONFIGURATION BOX ---
        cfg_frame = tk.Frame(card, bg="#f8fafc", padx=14, pady=10, relief="solid", bd=1)
        cfg_frame.pack(fill="x", pady=(0, 10))

        # Row 1: Cabang Toko & Tanggal Kustom
        r1 = tk.Frame(cfg_frame, bg="#f8fafc")
        r1.pack(fill="x", pady=(0, 8))

        tk.Label(r1, text="Cabang Toko:", font=(FONT_NAME, 10, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left", padx=(0, 6))
        self.cb_store = ttk.Combobox(r1, state="readonly", width=30)
        self.cb_store.pack(side="left", padx=(0, 25))

        self.lbl_custom_date = tk.Label(r1, text="Tanggal Mulai (YYYY-MM-DD):", font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#f8fafc")
        self.lbl_custom_date.pack(side="left", padx=(0, 6))

        self.ent_start_date = tk.Entry(
            r1, font=(FONT_NAME, 10, "bold"), bg="#ffffff", fg="#0f172a",
            relief="solid", bd=1, width=14
        )
        self.ent_start_date.insert(0, (date.today() - timedelta(days=30)).strftime("%Y-%m-%d"))
        self.ent_start_date.pack(side="left")
        self.ent_start_date.configure(state="disabled", bg="#e2e8f0")

        # Row 2: Cakupan Audit Radio Buttons
        r2 = tk.Frame(cfg_frame, bg="#f8fafc")
        r2.pack(fill="x")

        tk.Label(r2, text="Cakupan Audit:", font=(FONT_NAME, 10, "bold"), fg="#1e293b", bg="#f8fafc").pack(side="left", padx=(0, 10))

        self.scope_var = tk.StringVar(value="FULL")
        rb_full = tk.Radiobutton(
            r2, text="Penuh Dari Awal Transaksi", variable=self.scope_var, value="FULL",
            font=(FONT_NAME, 9, "bold"), bg="#f8fafc", fg="#0284c7", command=self._on_scope_change
        )
        rb_full.pack(side="left", padx=(0, 12))

        rb_30 = tk.Radiobutton(
            r2, text="30 Hari Terakhir", variable=self.scope_var, value="30_DAYS",
            font=(FONT_NAME, 9, "bold"), bg="#f8fafc", fg="#0f766e", command=self._on_scope_change
        )
        rb_30.pack(side="left", padx=(0, 12))

        rb_90 = tk.Radiobutton(
            r2, text="90 Hari Terakhir", variable=self.scope_var, value="90_DAYS",
            font=(FONT_NAME, 9, "bold"), bg="#f8fafc", fg="#8b5cf6", command=self._on_scope_change
        )
        rb_90.pack(side="left", padx=(0, 12))

        rb_custom = tk.Radiobutton(
            r2, text="Rentang Tanggal Kustom", variable=self.scope_var, value="CUSTOM",
            font=(FONT_NAME, 9, "bold"), bg="#f8fafc", fg="#d97706", command=self._on_scope_change
        )
        rb_custom.pack(side="left")

        # --- C. PROGRESS BAR & STATUS ---
        prog_top = tk.Frame(card, bg="#ffffff")
        prog_top.pack(fill="x", pady=(0, 4))

        self.lbl_status = tk.Label(
            prog_top, text="Status: Menunggu eksekusi pengguna...",
            font=(FONT_NAME, 10, "bold"), fg="#1e293b", bg="#ffffff"
        )
        self.lbl_status.pack(side="left")

        self.lbl_pct = tk.Label(
            prog_top, text="0%", font=(FONT_NAME, 10, "bold"), fg="#0f766e", bg="#ffffff"
        )
        self.lbl_pct.pack(side="right")

        self.progressbar = ttk.Progressbar(card, mode="indeterminate")
        self.progressbar.pack(fill="x", pady=(0, 10))

        # --- D. REAL-TIME TERMINAL LOG CONSOLE ---
        tk.Label(
            card, text="LOG AUDIT & REKONSTRUKSI PERSISTEN (REAL-TIME CONSOLE):",
            font=(FONT_NAME, 9, "bold"), fg="#475569", bg="#ffffff"
        ).pack(anchor="w", pady=(0, 4))

        log_box = tk.Frame(card, bg="#0f172a", relief="solid", bd=1)
        log_box.pack(fill="both", expand=True)

        self.txt_log = tk.Text(
            log_box, bg="#0f172a", fg="#38bdf8", font=(FONT_MONO_NAME, 9),
            wrap="word", relief="flat", padx=12, pady=10
        )
        scroll_log = ttk.Scrollbar(log_box, orient="vertical", command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=scroll_log.set)

        self.txt_log.pack(side="left", fill="both", expand=True)
        scroll_log.pack(side="right", fill="y")

        self._log("Siap. Pilih cakupan audit dan klik 'Mulai Rekalkulasi & Sinkronisasi'.")

    def _create_kpi_card(self, parent, col, title, value, fg_color, bg_color):
        f = tk.Frame(parent, bg=bg_color, padx=12, pady=8, relief="solid", bd=1)
        f.grid(row=0, column=col, sticky="nsew", padx=3)
        tk.Label(f, text=title.upper(), font=(FONT_NAME, 8, "bold"), fg="#64748b", bg=bg_color).pack(anchor="w")
        lbl = tk.Label(f, text=value, font=(FONT_NAME, 13, "bold"), fg=fg_color, bg=bg_color)
        lbl.pack(anchor="w", pady=(2, 0))
        return lbl

    def _on_scope_change(self):
        mode = self.scope_var.get()
        if mode == "CUSTOM":
            self.ent_start_date.configure(state="normal", bg="#ffffff")
            self.ent_start_date.focus_set()
        else:
            self.ent_start_date.configure(state="disabled", bg="#e2e8f0")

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

        run_in_background(_task, on_done=_on_done, root=self)

    def _log(self, message, level="INFO"):
        ts = datetime.now().strftime("%H:%M:%S")
        prefix = f"[{ts}]"
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"{prefix} {message}\n", level.lower())
        self.txt_log.tag_config("info", foreground="#38bdf8")
        self.txt_log.tag_config("success", foreground="#4ade80")
        self.txt_log.tag_config("warn", foreground="#facc15")
        self.txt_log.tag_config("error", foreground="#f87171")
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _start_recalculation(self):
        if self.is_running:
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
        today = date.today()

        if scope == "30_DAYS":
            start_date = today - timedelta(days=30)
        elif scope == "90_DAYS":
            start_date = today - timedelta(days=90)
        elif scope == "CUSTOM":
            val = self.ent_start_date.get().strip()
            try:
                start_date = datetime.strptime(val, "%Y-%m-%d").date()
            except ValueError:
                messagebox.showerror("Format Salah", "Format Tanggal Mulai harus YYYY-MM-DD!", parent=self)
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
        self.btn_start.configure(state="disabled", text="⏳ Memproses...")
        self.btn_close.configure(state="disabled")
        self.cb_store.configure(state="disabled")

        self.progressbar.configure(mode="indeterminate")
        self.progressbar.start(12)
        self.lbl_status.configure(text="Status: Sedang memproses rekalkulasi dan sinkronisasi persediaan...", fg="#d97706")
        self.lbl_pct.configure(text="Memproses...")

        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

        self._log(f"Inisialisasi Engine Rekalkulasi untuk Toko #{target_store_id}...")
        self._log(f"Rentang audit: {start_date_str} s/d {today.strftime('%Y-%m-%d')}")
        self._log("Langkah 1: Menghubungkan ke buku besar stock_movements (Single Source of Truth)...")

        def _worker():
            try:
                time.sleep(0.3)
                self.after(100, lambda: self._log("Langkah 2: Memeriksa dan merekonstruksi snapshot saldo harian (DailyStockBalance)..."))

                res = api_client.recalculate_inventory(
                    store_id=target_store_id,
                    start_date=start_date.strftime("%Y-%m-%d") if start_date else None
                )

                self.after(200, lambda: self._on_success(res))
            except Exception as e:
                self.after(100, lambda: self._on_error(str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_success(self, res):
        if not self.winfo_exists():
            return

        self.is_running = False
        self.progressbar.stop()
        self.progressbar.configure(mode="determinate", value=100)
        self.lbl_pct.configure(text="100% Selesai")
        self.lbl_status.configure(text="Status: Rekalkulasi & Sinkronisasi Selesai 100%!", fg="#16a34a")

        self.btn_start.configure(state="normal", text="▶️ Jalankan Ulang")
        self.btn_close.configure(state="normal")
        self.cb_store.configure(state="readonly")

        days = res.get("days_rebuilt", 0)
        healed = res.get("discrepancies_healed", 0)
        prods = res.get("total_products", 0)

        self._log(f"Langkah 3: Rekonstruksi snapshot harian selesai ({days} hari diproses).", level="SUCCESS")
        self._log("Langkah 4: Snapshot bulanan (MonthlyStockBalance) terkunci dan diperbarui.", level="SUCCESS")
        self._log(f"Langkah 5: Sinkronisasi fisik real-time selesai ({healed} selisih stok dipulihkan).", level="SUCCESS")
        self._log(f"Langkah 6: Total {prods} produk toko telah terverifikasi dan 100% klop dengan audit trail.", level="SUCCESS")
        self._log("PROSES REKALKULASI & SINKRONISASI SELESAI DENGAN SUKSES!", level="SUCCESS")

        # Update KPI Badges
        self.kpi_box_days.configure(text=f"{days} Hari")
        self.kpi_box_healed.configure(text=f"{healed} Item Dipulihkan")
        self.kpi_box_prods.configure(text=f"{prods} Produk")
        self.kpi_box_status.configure(text="100% SINKRON", fg="#16a34a")

        messagebox.showinfo(
            "Rekalkulasi Berhasil",
            f"✅ Rekalkulasi & Sinkronisasi Persediaan Selesai!\n\n"
            f"• Hari Direkonstruksi  : {days} Hari\n"
            f"• Selisih Dipulihkan   : {healed} Item\n"
            f"• Total Produk Toko    : {prods} Produk\n\n"
            f"Integritas database persediaan telah 100% dipulihkan dan disinkronkan.",
            parent=self
        )

        # Refresh inventory view if open
        if hasattr(self.parent, "views") and "inventory" in self.parent.views:
            self.parent.views["inventory"].load_data()

    def _on_error(self, err_msg):
        if not self.winfo_exists():
            return

        self.is_running = False
        self.progressbar.stop()
        self.lbl_pct.configure(text="Gagal")
        self.lbl_status.configure(text="Status: Terjadi kesalahan saat rekalkulasi!", fg="#dc2626")

        self.btn_start.configure(state="normal", text="▶️ Coba Lagi")
        self.btn_close.configure(state="normal")
        self.cb_store.configure(state="readonly")

        self._log(f"ERROR: {err_msg}", level="ERROR")
        self.kpi_box_status.configure(text="GAGAL", fg="#dc2626")

        messagebox.showerror("Gagal Rekalkulasi", f"Proses rekalkulasi terhenti:\n\n{err_msg}", parent=self)

    def _on_close(self):
        if self.is_running:
            if not messagebox.askyesno("Proses Sedang Berjalan", "Proses rekalkulasi sedang berjalan di latar belakang. Yakin ingin menutup jendela ini?", parent=self):
                return
        self.destroy()
