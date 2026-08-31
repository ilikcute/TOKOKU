import tkinter as tk
from tkinter import ttk, messagebox
from desktop.styles import FONT_NAME

class TablePaginator:
    """
    Komponen Paginasi Selectable (15 / 25 / 50 / 100 / Semua) untuk Seluruh Tabel Treeview TOKOKU POS
    Dilengkapi pengaman performa rendering untuk dataset besar (>500 baris).
    """
    PAGE_SIZE_OPTIONS = ["15", "25", "50", "100", "Semua"]
    MAX_UNCONFIRMED_ALL_ITEMS = 500

    def __init__(self, parent_frame, on_page_changed_callback, page_size=25, bg="#ffffff", fg="#0f172a"):
        self.on_page_changed = on_page_changed_callback
        
        # Inisialisasi ukuran halaman
        if str(page_size) in self.PAGE_SIZE_OPTIONS:
            self.current_page_size_str = str(page_size)
        else:
            self.current_page_size_str = "25"
            
        self.previous_page_size_str = self.current_page_size_str
        self.page_size = 999999999 if self.current_page_size_str == "Semua" else int(self.current_page_size_str)
        
        self.current_page = 1
        self.total_items = 0
        self.total_pages = 1
        self.bg = bg
        self.fg = fg

        self.frame = tk.Frame(parent_frame, bg=self.bg, pady=4)
        self._build_ui()

    def _build_ui(self):
        # 1. Left: Total Records Info
        self.lbl_info = tk.Label(
            self.frame, text="Menampilkan 0 data", font=(FONT_NAME, 8, "bold"),
            fg=self.fg, bg=self.bg
        )
        self.lbl_info.pack(side="left", padx=8)

        # 2. Right: Pagination Buttons & Page Indicator
        btn_box = tk.Frame(self.frame, bg=self.bg)
        btn_box.pack(side="right", padx=8)

        self.btn_first = tk.Button(
            btn_box, text="⏮️ Awal", font=(FONT_NAME, 8, "bold"),
            bg="#f1f5f9", fg="#334155", relief="flat", cursor="hand2", padx=6, pady=2,
            command=self.go_first
        )
        self.btn_first.pack(side="left", padx=2)

        self.btn_prev = tk.Button(
            btn_box, text="◀️ Prev", font=(FONT_NAME, 8, "bold"),
            bg="#f1f5f9", fg="#334155", relief="flat", cursor="hand2", padx=6, pady=2,
            command=self.go_prev
        )
        self.btn_prev.pack(side="left", padx=2)

        self.lbl_page = tk.Label(
            btn_box, text="Hal 1 / 1", font=(FONT_NAME, 8, "bold"),
            fg="#0284c7", bg=self.bg, padx=8
        )
        self.lbl_page.pack(side="left")

        self.btn_next = tk.Button(
            btn_box, text="Next ▶️", font=(FONT_NAME, 8, "bold"),
            bg="#f1f5f9", fg="#334155", relief="flat", cursor="hand2", padx=6, pady=2,
            command=self.go_next
        )
        self.btn_next.pack(side="left", padx=2)

        self.btn_last = tk.Button(
            btn_box, text="Akhir ⏭️", font=(FONT_NAME, 8, "bold"),
            bg="#f1f5f9", fg="#334155", relief="flat", cursor="hand2", padx=6, pady=2,
            command=self.go_last
        )
        self.btn_last.pack(side="left", padx=2)

        # 3. Middle-Right: Page Size Selector Dropdown (15 / 25 / 50 / 100 / Semua)
        size_box = tk.Frame(self.frame, bg=self.bg)
        size_box.pack(side="right", padx=(0, 16))

        tk.Label(
            size_box, text="Baris / Hal:", font=(FONT_NAME, 8),
            fg="#64748b", bg=self.bg
        ).pack(side="left", padx=(0, 4))

        self.cb_page_size = ttk.Combobox(
            size_box, values=self.PAGE_SIZE_OPTIONS, state="readonly",
            width=7, font=(FONT_NAME, 8, "bold")
        )
        self.cb_page_size.set(self.current_page_size_str)
        self.cb_page_size.pack(side="left")
        self.cb_page_size.bind("<<ComboboxSelected>>", self._on_page_size_changed)

    def pack(self, **kwargs):
        self.frame.pack(**kwargs)

    def _on_page_size_changed(self, event=None):
        new_val = self.cb_page_size.get()
        if new_val == self.current_page_size_str:
            return

        # Pengaman performa rendering untuk opsi "Semua"
        if new_val == "Semua":
            if self.total_items > self.MAX_UNCONFIRMED_ALL_ITEMS:
                try:
                    parent_win = self.frame.winfo_toplevel()
                except Exception:
                    parent_win = None
                
                confirmed = messagebox.askyesno(
                    "Konfirmasi Tampilan Data",
                    f"Menampilkan {self.total_items:,} baris sekaligus dapat memperlambat performa aplikasi.\n\nApakah Anda yakin ingin melanjutkan?",
                    parent=parent_win
                )
                if not confirmed:
                    # Batalkan dan kembalikan ke ukuran halaman sebelumnya
                    self.cb_page_size.set(self.previous_page_size_str)
                    return

        # Simpan previous page size untuk rollback jika dibutuhkan
        self.previous_page_size_str = self.current_page_size_str
        self.current_page_size_str = new_val

        if new_val == "Semua":
            self.page_size = 999999999
        else:
            try:
                self.page_size = int(new_val)
            except ValueError:
                self.page_size = 25

        self.current_page = 1
        if self.on_page_changed:
            self.on_page_changed()

    def update_pagination(self, total_items):
        self.total_items = total_items
        is_all = (self.current_page_size_str == "Semua")

        if is_all:
            self.total_pages = 1
            self.current_page = 1
            start_idx = 1 if total_items > 0 else 0
            end_idx = total_items
            self.lbl_info.configure(text=f"Menampilkan {start_idx}-{end_idx} dari {total_items:,} data (Semua)")
        else:
            effective_page_size = max(1, self.page_size)
            self.total_pages = max(1, (total_items + effective_page_size - 1) // effective_page_size)
            if self.current_page > self.total_pages:
                self.current_page = self.total_pages
            if self.current_page < 1:
                self.current_page = 1

            start_idx = (self.current_page - 1) * effective_page_size + 1 if total_items > 0 else 0
            end_idx = min(self.current_page * effective_page_size, total_items)
            self.lbl_info.configure(text=f"Menampilkan {start_idx}-{end_idx} dari {total_items:,} data ({self.page_size} baris/hal)")

        self.lbl_page.configure(text=f"Hal {self.current_page} / {self.total_pages}")

        # Update button states
        can_prev = (self.current_page > 1 and not is_all)
        can_next = (self.current_page < self.total_pages and not is_all)

        self.btn_first.configure(state="normal" if can_prev else "disabled")
        self.btn_prev.configure(state="normal" if can_prev else "disabled")
        self.btn_next.configure(state="normal" if can_next else "disabled")
        self.btn_last.configure(state="normal" if can_next else "disabled")

    def get_slice(self, data_list):
        self.update_pagination(len(data_list))
        if self.current_page_size_str == "Semua":
            return data_list, 0

        start = (self.current_page - 1) * self.page_size
        end = start + self.page_size
        return data_list[start:end], start

    def go_first(self):
        if self.current_page != 1:
            self.current_page = 1
            if self.on_page_changed:
                self.on_page_changed()

    def go_prev(self):
        if self.current_page > 1:
            self.current_page -= 1
            if self.on_page_changed:
                self.on_page_changed()

    def go_next(self):
        if self.current_page < self.total_pages:
            self.current_page += 1
            if self.on_page_changed:
                self.on_page_changed()

    def go_last(self):
        if self.current_page != self.total_pages:
            self.current_page = self.total_pages
            if self.on_page_changed:
                self.on_page_changed()

    def set_loading(self, is_loading=True):
        """Menampilkan status loading dan menonaktifkan tombol navigasi sementara"""
        if is_loading:
            self.lbl_info.configure(text="⏳ Memuat data dari server...")
            self.btn_first.configure(state="disabled")
            self.btn_prev.configure(state="disabled")
            self.btn_next.configure(state="disabled")
            self.btn_last.configure(state="disabled")

