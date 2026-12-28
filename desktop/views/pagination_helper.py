import tkinter as tk
from tkinter import ttk, messagebox
from desktop.design_system import bind_readonly_combobox
from desktop.spacing import SP_2, SP_4, SP_8, SP_16
from desktop.styles import (
    BG_SURFACE_CARD,
    COLOR_PRIMARY,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    TEXT_MUTED,
    TEXT_PRIMARY,
    font_px,
)
from desktop.api_client import non_blocking_busy
from desktop.views.button_helper import UIButton

class TablePaginator:
    """
    Komponen Paginasi Selectable (15 / 25 / 50 / 100 / Semua) untuk Seluruh Tabel Treeview TOKOKU POS
    Dilengkapi pengaman performa rendering untuk dataset besar (>500 baris).
    Memakai UIButton + Spacing Scale dari Design System agar tampil seragam di semua view.
    """
    PAGE_SIZE_OPTIONS = ["15", "25", "50", "100", "Semua"]
    MAX_UNCONFIRMED_ALL_ITEMS = 500

    def __init__(self, parent_frame, on_page_changed_callback, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, compact=False):
        self.on_page_changed = on_page_changed_callback
        self.compact = compact
        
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

        self.frame = tk.Frame(parent_frame, bg=self.bg, pady=SP_4)
        self._build_ui()

    @property
    def limit(self) -> int:
        """Alias kompatibilitas untuk page_size."""
        return self.page_size

    def _build_ui(self):
        # 1. Right: Pagination Buttons & Page Indicator (PACK FIRST on right to guarantee visibility)
        btn_box = tk.Frame(self.frame, bg=self.bg)
        btn_box.pack(side="right", padx=SP_4 if self.compact else SP_8)
        self._btn_box = btn_box

        first_txt = "«" if self.compact else "Awal"
        prev_txt = "◀" if self.compact else "◀ Prev"
        next_txt = "▶" if self.compact else "Next ▶"
        last_txt = "»" if self.compact else "Akhir"

        self.btn_first = UIButton(
            btn_box, text=first_txt, variant="secondary", size="sm",
            command=self.go_first
        )
        self.btn_first.pack(side="left", padx=SP_2)

        self.btn_prev = UIButton(
            btn_box, text=prev_txt, variant="secondary", size="sm",
            command=self.go_prev
        )
        self.btn_prev.pack(side="left", padx=SP_2)

        self.lbl_page = tk.Label(
            btn_box, text="1 / 1" if self.compact else "Hal 1 / 1",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=COLOR_PRIMARY, bg=self.bg, padx=SP_4 if self.compact else SP_8
        )
        self.lbl_page.pack(side="left")

        self.btn_next = UIButton(
            btn_box, text=next_txt, variant="secondary", size="sm",
            command=self.go_next
        )
        self.btn_next.pack(side="left", padx=SP_2)

        self.btn_last = UIButton(
            btn_box, text=last_txt, variant="secondary", size="sm",
            command=self.go_last
        )
        self.btn_last.pack(side="left", padx=SP_2)

        # 2. Middle-Right: Page Size Selector Dropdown (15 / 25 / 50 / 100 / Semua)
        size_box = tk.Frame(self.frame, bg=self.bg)
        self._size_box = size_box
        if not self.compact:
            size_box.pack(side="right", padx=(0, SP_16))

        tk.Label(
            size_box, text="Baris / Hal:", font=font_px(FONT_SIZE_CAPTION),
            fg=TEXT_MUTED, bg=self.bg
        ).pack(side="left", padx=(0, SP_4))

        self.cb_page_size = ttk.Combobox(
            size_box, values=self.PAGE_SIZE_OPTIONS, state="readonly",
            width=7, font=font_px(FONT_SIZE_BODY)
        )
        self.cb_page_size.set(self.current_page_size_str)
        self.cb_page_size.pack(side="left")
        self.cb_page_size.bind("<<ComboboxSelected>>", self._on_page_size_changed)
        bind_readonly_combobox(self.cb_page_size)

        # 3. Left: Total Records Info (Fills remaining space on left)
        self.lbl_info = tk.Label(
            self.frame, text="0 data" if self.compact else "Menampilkan 0 data",
            font=font_px(FONT_SIZE_CAPTION, "bold"),
            fg=self.fg, bg=self.bg, anchor="w"
        )
        self.lbl_info.pack(side="left", fill="x", expand=True, padx=SP_4 if self.compact else SP_8)

    def pack(self, **kwargs):
        self.frame.pack(**kwargs)

    def set_compact(self, compact: bool):
        """Ubah mode compact/penuh dan perbarui label tombol, dropdown ukuran, serta teks info."""
        self.compact = bool(compact)
        self.btn_first.configure(text="«" if self.compact else "Awal")
        self.btn_prev.configure(text="◀" if self.compact else "◀ Prev")
        self.btn_next.configure(text="▶" if self.compact else "Next ▶")
        self.btn_last.configure(text="»" if self.compact else "Akhir")
        if self.compact:
            if self._size_box.winfo_manager():
                self._size_box.pack_forget()
        elif not self._size_box.winfo_manager():
            self._size_box.pack(side="right", padx=(0, SP_16), before=self.lbl_info)
        pad = SP_4 if self.compact else SP_8
        self._btn_box.pack_configure(padx=pad)
        self.lbl_page.configure(padx=pad)
        self.lbl_info.pack_configure(padx=pad)
        self.update_pagination(self.total_items)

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
        self._emit_page_changed()

    def _emit_page_changed(self):
        if self.on_page_changed:
            with non_blocking_busy():
                self.on_page_changed()

    def update_pagination(self, total_items):
        self.total_items = total_items
        is_all = (self.current_page_size_str == "Semua")

        if is_all:
            self.total_pages = 1
            self.current_page = 1
            start_idx = 1 if total_items > 0 else 0
            end_idx = total_items
            if self.compact:
                self.lbl_info.configure(text=f"{total_items:,} data")
            else:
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
            if self.compact:
                self.lbl_info.configure(text=f"{start_idx}-{end_idx} / {total_items:,}")
            else:
                self.lbl_info.configure(text=f"Menampilkan {start_idx}-{end_idx} dari {total_items:,} data ({self.page_size} baris/hal)")

        page_str = f"{self.current_page} / {self.total_pages}" if self.compact else f"Hal {self.current_page} / {self.total_pages}"
        self.lbl_page.configure(text=page_str)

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
            self._emit_page_changed()

    def go_prev(self):
        if self.current_page > 1:
            self.current_page -= 1
            self._emit_page_changed()

    def go_next(self):
        if self.current_page < self.total_pages:
            self.current_page += 1
            self._emit_page_changed()

    def go_last(self):
        if self.current_page != self.total_pages:
            self.current_page = self.total_pages
            self._emit_page_changed()

    def set_loading(self, is_loading=True):
        """Menampilkan status loading dan menonaktifkan tombol navigasi sementara"""
        if not self.frame.winfo_exists():
            return
        if is_loading:
            self.lbl_info.configure(text="Memuat data dari server...")
            self.btn_first.configure(state="disabled")
            self.btn_prev.configure(state="disabled")
            self.btn_next.configure(state="disabled")
            self.btn_last.configure(state="disabled")
        else:
            self.update_pagination(self.total_items)
