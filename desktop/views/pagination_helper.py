import tkinter as tk
from tkinter import ttk, messagebox
from desktop.design_system import bind_readonly_combobox
from desktop.spacing import SP_4, SP_8, SP_16
from desktop.styles import (
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_PRIMARY,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    TEXT_MUTED,
    TEXT_PRIMARY,
    font_px,
    scale_dpi,
)
from desktop.api_client import non_blocking_busy
from desktop.views.button_helper import UIButton


def _fmt_int(n: int) -> str:
    """Format bilangan bulat Indonesia dengan titik pemisah ribuan (mis. 15.218)."""
    try:
        return f"{int(n):,}".replace(",", ".")
    except Exception:
        return str(n)


def _attach_tooltip(widget, text: str) -> None:
    """Pasang tooltip ringan saat pointer mengarah ke tombol pagination."""
    widget._tooltip_text = text
    tip_win = {"win": None}

    def _hide(_e=None):
        w = tip_win["win"]
        if w is not None:
            tip_win["win"] = None
            try:
                w.destroy()
            except Exception:
                pass

    def _show(_e=None):
        _hide()
        try:
            if not widget.winfo_exists():
                return
            x = widget.winfo_rootx()
            y = widget.winfo_rooty() - scale_dpi(28)
            tw = tk.Toplevel(widget)
            tw.wm_overrideredirect(True)
            tw.wm_geometry(f"+{x}+{max(0, y)}")
            lbl = tk.Label(
                tw,
                text=text,
                font=font_px(FONT_SIZE_CAPTION),
                bg=BG_SURFACE_CARD,
                fg=TEXT_PRIMARY,
                padx=SP_8,
                pady=SP_4,
                relief="flat",
                bd=0,
                highlightthickness=1,
                highlightbackground=BORDER_DEFAULT,
            )
            lbl.pack()
            tip_win["win"] = tw
        except Exception:
            pass

    widget.bind("<Enter>", _show, add="+")
    widget.bind("<Leave>", _hide, add="+")
    widget.bind("<ButtonPress>", _hide, add="+")
    widget.bind("<Destroy>", _hide, add="+")


class TablePaginator:
    """
    Komponen Paginasi Satu Bentuk (15 / 25 / 50 / 100 / Semua) untuk Seluruh Tabel Treeview TOKOKU POS.
    - Kiri: "Menampilkan 1-25 dari 15.218 data"
    - Kanan: "Baris/Hal [25]" (tersembunyi saat compact=True), lalu « ‹ "Hal 1 / 609" › » (40x40px, jarak 8px).
    """

    PAGE_SIZE_OPTIONS = ["15", "25", "50", "100", "Semua"]
    MAX_UNCONFIRMED_ALL_ITEMS = 500

    def __init__(self, parent_frame, on_page_changed_callback, page_size=25, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY, compact=False):
        self.on_page_changed = on_page_changed_callback
        self.compact = bool(compact)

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

    def _make_symbol_btn(self, parent, symbol: str, tooltip: str, command, padx=(0, SP_8)):
        btn_dim = scale_dpi(40)
        slot = tk.Frame(parent, width=btn_dim, height=btn_dim, bg=self.bg)
        slot.pack_propagate(False)
        slot.pack(side="left", padx=padx)
        btn = UIButton(
            slot,
            text=symbol,
            variant="secondary",
            size="sm",
            padx=0,
            pady=0,
            command=command,
        )
        btn.pack(fill="both", expand=True)
        _attach_tooltip(btn, tooltip)
        return btn

    def _build_ui(self):
        # 1. Right: Symbol pagination buttons (40x40px, 8px spacing) & page indicator
        btn_box = tk.Frame(self.frame, bg=self.bg)
        btn_box.pack(side="right", padx=(0, SP_8))
        self._btn_box = btn_box

        self.btn_first = self._make_symbol_btn(btn_box, "«", "Halaman Pertama", self.go_first, padx=(0, SP_8))
        self.btn_prev = self._make_symbol_btn(btn_box, "‹", "Halaman Sebelumnya", self.go_prev, padx=(0, SP_8))

        self.lbl_page = tk.Label(
            btn_box,
            text="Hal 1 / 1",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=COLOR_PRIMARY,
            bg=self.bg,
            padx=SP_4,
        )
        self.lbl_page.pack(side="left", padx=(0, SP_8))

        self.btn_next = self._make_symbol_btn(btn_box, "›", "Halaman Berikutnya", self.go_next, padx=(0, SP_8))
        self.btn_last = self._make_symbol_btn(btn_box, "»", "Halaman Terakhir", self.go_last, padx=0)

        # 2. Middle-Right: Page Size Selector Dropdown (disembunyikan hanya pada mode compact)
        size_box = tk.Frame(self.frame, bg=self.bg)
        self._size_box = size_box
        if not self.compact:
            size_box.pack(side="right", padx=(0, SP_16))

        tk.Label(
            size_box,
            text="Baris/Hal",
            font=font_px(FONT_SIZE_CAPTION),
            fg=TEXT_MUTED,
            bg=self.bg,
        ).pack(side="left", padx=(0, SP_8))

        self.cb_page_size = ttk.Combobox(
            size_box,
            values=self.PAGE_SIZE_OPTIONS,
            state="readonly",
            width=7,
            font=font_px(FONT_SIZE_BODY),
        )
        self.cb_page_size.set(self.current_page_size_str)
        self.cb_page_size.pack(side="left")
        self.cb_page_size.bind("<<ComboboxSelected>>", self._on_page_size_changed)
        bind_readonly_combobox(self.cb_page_size)

        # 3. Left: Total Records Info (Fills remaining space on left)
        self.lbl_info = tk.Label(
            self.frame,
            text="Menampilkan 0 data",
            font=font_px(FONT_SIZE_CAPTION, "bold"),
            fg=self.fg,
            bg=self.bg,
            anchor="w",
        )
        self.lbl_info.pack(side="left", fill="x", expand=True, padx=(SP_8, SP_8))

    def pack(self, **kwargs):
        self.frame.pack(**kwargs)

    def set_compact(self, compact: bool):
        """Mode compact hanya menyembunyikan pemilih Baris/Hal; bentuk tombol dan teks info tetap sama."""
        self.compact = bool(compact)
        if self.compact:
            if self._size_box.winfo_manager():
                self._size_box.pack_forget()
        elif not self._size_box.winfo_manager():
            self._size_box.pack(side="right", padx=(0, SP_16), before=self.lbl_info)
        self.update_pagination(self.total_items)

    def _on_page_size_changed(self, event=None):
        new_val = self.cb_page_size.get()
        if new_val == self.current_page_size_str:
            return

        if new_val == "Semua":
            if self.total_items > self.MAX_UNCONFIRMED_ALL_ITEMS:
                try:
                    parent_win = self.frame.winfo_toplevel()
                except Exception:
                    parent_win = None

                confirmed = messagebox.askyesno(
                    "Konfirmasi Tampilan Data",
                    f"Menampilkan {_fmt_int(self.total_items)} baris sekaligus dapat memperlambat performa aplikasi.\n\nApakah Anda yakin ingin melanjutkan?",
                    parent=parent_win,
                )
                if not confirmed:
                    self.cb_page_size.set(self.previous_page_size_str)
                    return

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
        self.total_items = max(0, int(total_items or 0))
        is_all = (self.current_page_size_str == "Semua")

        if is_all:
            self.total_pages = 1
            self.current_page = 1
            start_idx = 1 if self.total_items > 0 else 0
            end_idx = self.total_items
        else:
            effective_page_size = max(1, self.page_size)
            self.total_pages = max(1, (self.total_items + effective_page_size - 1) // effective_page_size)
            if self.current_page > self.total_pages:
                self.current_page = self.total_pages
            if self.current_page < 1:
                self.current_page = 1
            start_idx = (self.current_page - 1) * effective_page_size + 1 if self.total_items > 0 else 0
            end_idx = min(self.current_page * effective_page_size, self.total_items)

        if self.total_items <= 0:
            self.lbl_info.configure(text="Menampilkan 0 data")
        else:
            self.lbl_info.configure(
                text=f"Menampilkan {_fmt_int(start_idx)}-{_fmt_int(end_idx)} dari {_fmt_int(self.total_items)} data"
            )

        self.lbl_page.configure(text=f"Hal {_fmt_int(self.current_page)} / {_fmt_int(self.total_pages)}")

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
