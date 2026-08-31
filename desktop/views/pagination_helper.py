import tkinter as tk
from tkinter import ttk
from desktop.styles import FONT_NAME

class TablePaginator:
    """
    Komponen Paginasi Standar 25 Baris per Halaman untuk Semua Tabel Treeview TOKOKU POS
    """
    def __init__(self, parent_frame, on_page_changed_callback, page_size=25, bg="#ffffff", fg="#0f172a"):
        self.on_page_changed = on_page_changed_callback
        self.page_size = page_size
        self.current_page = 1
        self.total_items = 0
        self.total_pages = 1
        self.bg = bg
        self.fg = fg

        self.frame = tk.Frame(parent_frame, bg=self.bg, pady=4)
        self._build_ui()

    def _build_ui(self):
        # Left: Total Records Info
        self.lbl_info = tk.Label(
            self.frame, text="Menampilkan 0 data", font=(FONT_NAME, 8, "bold"),
            fg=self.fg, bg=self.bg
        )
        self.lbl_info.pack(side="left", padx=8)

        # Right: Pagination Buttons & Page Indicator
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

    def pack(self, **kwargs):
        self.frame.pack(**kwargs)

    def update_pagination(self, total_items):
        self.total_items = total_items
        self.total_pages = max(1, (total_items + self.page_size - 1) // self.page_size)
        if self.current_page > self.total_pages:
            self.current_page = self.total_pages
        if self.current_page < 1:
            self.current_page = 1

        start_idx = (self.current_page - 1) * self.page_size + 1 if total_items > 0 else 0
        end_idx = min(self.current_page * self.page_size, total_items)

        self.lbl_info.configure(text=f"Menampilkan {start_idx}-{end_idx} dari {total_items} data ({self.page_size} baris/hal)")

        self.lbl_page.configure(text=f"Hal {self.current_page} / {self.total_pages}")

        # Update button states
        self.btn_first.configure(state="normal" if self.current_page > 1 else "disabled")
        self.btn_prev.configure(state="normal" if self.current_page > 1 else "disabled")
        self.btn_next.configure(state="normal" if self.current_page < self.total_pages else "disabled")
        self.btn_last.configure(state="normal" if self.current_page < self.total_pages else "disabled")

    def get_slice(self, data_list):
        self.update_pagination(len(data_list))
        start = (self.current_page - 1) * self.page_size
        end = start + self.page_size
        return data_list[start:end], start

    def go_first(self):
        if self.current_page != 1:
            self.current_page = 1
            self.on_page_changed()

    def go_prev(self):
        if self.current_page > 1:
            self.current_page -= 1
            self.on_page_changed()

    def go_next(self):
        if self.current_page < self.total_pages:
            self.current_page += 1
            self.on_page_changed()

    def go_last(self):
        if self.current_page != self.total_pages:
            self.current_page = self.total_pages
            self.on_page_changed()
