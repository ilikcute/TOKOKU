import tkinter as tk
from tkinter import ttk, messagebox
import calendar
from datetime import datetime, date
from desktop.locale_id import get_today_wib
from desktop.styles import (
    BG_INFO_CONTAINER,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_MODAL_CARD,
    BG_MODAL_HEADER,
    BG_SUCCESS,
    BG_SURFACE_CARD,
    BORDER_DEFAULT,
    COLOR_BLUE,
    COLOR_DANGER,
    COLOR_PRIMARY,
    FONT_NAME,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    center_window,
    clamp_window_geometry,
    set_window_icon,
)
from desktop.design_system import FONT_CAPTION, FONT_LABEL, FONT_SECTION
from desktop.spacing import SP_0, SP_10, SP_12, SP_16, SP_2, SP_4, SP_6, SP_8
from desktop.views.button_helper import (
    create_btn_primary, create_btn_success, create_btn_secondary, UIButton
)

class DatePickerModal(tk.Toplevel):
    """
    Modern, lightweight Tkinter calendar date picker modal.
    Allows easy selection of year, month, and day with zero external dependencies.
    Guarantees bottom action buttons are always clearly visible.
    """
    MONTH_NAMES = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni",
        "Juli", "Agustus", "September", "Oktober", "November", "Desember"
    ]

    def __init__(self, parent, target_entry=None, initial_date_str=None, title="Pilih Tanggal", initial_date=None, on_select=None, companion_entry=None, max_range_days=None):
        super().__init__(parent)
        self.target_entry = target_entry
        self.on_select = on_select
        self.companion_entry = companion_entry
        self.max_range_days = max_range_days
        self._prev_grab = None
        try:
            curr_grab = self.grab_current()
            if curr_grab is not None and curr_grab is not self:
                self._prev_grab = curr_grab
        except Exception:
            pass

        self.title(title)
        _dw, _dh = clamp_window_geometry(self, 480, 560, apply_scale=True)
        self.geometry(f"{_dw}x{_dh}")
        self.minsize(min(_dw, 460), min(_dh, 530))
        self.resizable(True, True)
        self.configure(bg=BG_MODAL_CANVAS)
        self.transient(parent)
        try:
            self.grab_set()
        except tk.TclError:
            pass
        self.protocol("WM_DELETE_WINDOW", self._close_modal)
        self.bind("<Escape>", lambda e: self._close_modal())
        set_window_icon(self)

        today = get_today_wib()
        self.sel_year = today.year
        self.sel_month = today.month
        self.sel_day = today.day

        raw_init = initial_date_str if initial_date_str is not None else initial_date
        if (raw_init is None or (isinstance(raw_init, str) and not raw_init.strip())) and target_entry is not None and hasattr(target_entry, "get"):
            try:
                raw_init = target_entry.get()
            except Exception:
                pass

        if raw_init:
            if isinstance(raw_init, (date, datetime)):
                self.sel_year = raw_init.year
                self.sel_month = raw_init.month
                self.sel_day = raw_init.day
            elif isinstance(raw_init, str) and raw_init.strip() and raw_init.strip() != "-":
                clean_raw = raw_init.strip()
                candidates = [clean_raw]
                if len(clean_raw) > 10:
                    candidates.append(clean_raw[:10])
                parsed_init = None
                for cand in candidates:
                    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                        try:
                            parsed_init = datetime.strptime(cand, fmt).date()
                            break
                        except ValueError:
                            continue
                    if parsed_init is not None:
                        break
                if parsed_init is not None:
                    self.sel_year = parsed_init.year
                    self.sel_month = parsed_init.month
                    self.sel_day = parsed_init.day

        self._preferred_day = self.sel_day
        self._build_ui()
        center_window(self, _dw, _dh, parent.winfo_toplevel())

    def _build_ui(self):
        # 1. Header (Top)
        header = tk.Frame(self, bg=BG_MODAL_HEADER, height=52, padx=SP_16, pady=SP_10)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        tk.Label(
            header, text="PILIH TANGGAL (KALENDER)", font=FONT_SECTION,
            fg=TEXT_ON_DARK, bg=BG_MODAL_HEADER
        ).pack(side="left")

        # 2. Bottom Bar FIRST (Guarantees buttons are never cut off)
        bottom_bar = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_10)
        bottom_bar.pack(fill="x", side="bottom")

        btn_clear = create_btn_secondary(
            bottom_bar, text="Kosongkan", size="sm",
            command=self._clear_and_close
        )
        btn_clear.pack(side="left")

        btn_set = create_btn_success(
            bottom_bar, text="Terapkan Tanggal", size="sm",
            command=self._confirm_and_close
        )
        btn_set.pack(side="right")

        btn_today = create_btn_primary(
            bottom_bar, text="Hari Ini", size="sm",
            command=self._select_today
        )
        btn_today.pack(side="right", padx=(SP_0, SP_8))

        # 3. Main Card (Middle Expandable)
        card = tk.Frame(self, bg=BG_MODAL_CARD, padx=SP_16, pady=SP_12, relief="solid", bd=1, highlightbackground=BORDER_DEFAULT)
        card.pack(fill="both", expand=True, padx=SP_16, pady=(SP_10, SP_6))

        # Year & Month Selector Bar
        sel_bar = tk.Frame(card, bg=BG_SURFACE_CARD)
        sel_bar.pack(fill="x", pady=(SP_0, SP_8))

        # Month combobox
        self.cb_month = ttk.Combobox(sel_bar, values=self.MONTH_NAMES, state="readonly", width=14, font=FONT_CAPTION)
        self.cb_month.current(self.sel_month - 1)
        self.cb_month.pack(side="left", padx=(SP_0, SP_6), ipady=3)
        self.cb_month.bind("<<ComboboxSelected>>", lambda e: self._on_nav_change())

        # Year combobox
        current_year = get_today_wib().year
        year_list = [str(y) for y in range(1930, current_year + 10)]
        self.cb_year = ttk.Combobox(sel_bar, values=year_list, state="readonly", width=8, font=FONT_CAPTION)
        year_idx = year_list.index(str(self.sel_year)) if str(self.sel_year) in year_list else len(year_list) - 1
        self.cb_year.current(year_idx)
        self.cb_year.pack(side="left", ipady=3)
        self.cb_year.bind("<<ComboboxSelected>>", lambda e: self._on_nav_change())

        # Month Navigation Buttons (< and >)
        btn_next = create_btn_secondary(
            sel_bar, text="▶", size="sm",
            command=self._next_month
        )
        btn_next.pack(side="right")

        btn_prev = create_btn_secondary(
            sel_bar, text="◀", size="sm",
            command=self._prev_month
        )
        btn_prev.pack(side="right", padx=(SP_0, SP_4))

        # Calendar Days Frame
        self.days_frame = tk.Frame(card, bg=BG_SURFACE_CARD)
        self.days_frame.pack(fill="both", expand=True)

        self._render_calendar_grid()

        # Selected Date Preview Label
        self.lbl_selected_preview = tk.Label(
            card, text="", font=FONT_LABEL,
            fg=COLOR_PRIMARY, bg=BG_SUCCESS, padx=SP_8, pady=SP_6, relief="solid", bd=1
        )
        self.lbl_selected_preview.pack(fill="x", pady=(SP_6, SP_0))
        self._update_preview()

    def _on_nav_change(self):
        self.sel_month = self.cb_month.current() + 1
        try:
            self.sel_year = int(self.cb_year.get())
        except Exception:
            self.sel_year = get_today_wib().year
        max_days = calendar.monthrange(self.sel_year, self.sel_month)[1]
        self.sel_day = min(getattr(self, "_preferred_day", self.sel_day), max_days)
        self._render_calendar_grid()
        self._update_preview()

    def _prev_month(self):
        if self.sel_month == 1:
            if self.sel_year > 1930:
                self.sel_year -= 1
                self.sel_month = 12
        else:
            self.sel_month -= 1
        self._sync_combos()
        self._on_nav_change()

    def _next_month(self):
        if self.sel_month == 12:
            self.sel_year += 1
            self.sel_month = 1
        else:
            self.sel_month += 1
        self._sync_combos()
        self._on_nav_change()

    def _sync_combos(self):
        self.cb_month.current(self.sel_month - 1)
        year_str = str(self.sel_year)
        vals = list(self.cb_year["values"])
        if year_str not in vals:
            vals = sorted(set(vals + [year_str]), key=int)
            self.cb_year.configure(values=vals)
        self.cb_year.set(year_str)

    def _select_today(self):
        today = get_today_wib()
        self.sel_year = today.year
        self.sel_month = today.month
        self.sel_day = today.day
        self._preferred_day = today.day
        self._sync_combos()
        self._render_calendar_grid()
        self._update_preview()

    def _render_calendar_grid(self):
        for widget in self.days_frame.winfo_children():
            widget.destroy()

        day_headers = ["Min", "Sen", "Sel", "Rab", "Kam", "Jum", "Sab"]
        for col_idx, h in enumerate(day_headers):
            fg_color = COLOR_DANGER if col_idx == 0 else TEXT_MUTED
            lbl = tk.Label(self.days_frame, text=h, font=FONT_LABEL, fg=fg_color, bg=BG_SURFACE_CARD, pady=SP_4)
            lbl.grid(row=0, column=col_idx, sticky="nsew")

        for col_idx in range(7):
            self.days_frame.columnconfigure(col_idx, weight=1)

        cal = calendar.Calendar(firstweekday=6) # 6 = Sunday
        month_days = cal.monthdayscalendar(self.sel_year, self.sel_month)

        today = get_today_wib()

        for r_idx, week in enumerate(month_days):
            for c_idx, day_num in enumerate(week):
                if day_num == 0:
                    lbl = tk.Label(self.days_frame, text="", bg=BG_SURFACE_CARD)
                    lbl.grid(row=r_idx + 1, column=c_idx, sticky="nsew", padx=SP_2, pady=SP_2)
                else:
                    is_selected = (day_num == self.sel_day)
                    is_today = (self.sel_year == today.year and self.sel_month == today.month and day_num == today.day)

                    if is_selected:
                        btn_bg = COLOR_BLUE
                        btn_fg = TEXT_ON_DARK
                    elif is_today:
                        btn_bg = BG_INFO_CONTAINER
                        btn_fg = COLOR_BLUE
                    else:
                        btn_bg = BG_INPUT_MUTED
                        btn_fg = COLOR_DANGER if c_idx == 0 else TEXT_PRIMARY

                    # Hover tidak mengubah warna ke biru terpilih agar hanya tanggal yang diklik terlihat terpilih
                    btn = UIButton(
                        self.days_frame, text=str(day_num), font=(FONT_NAME, 9, "bold" if (is_selected or is_today) else "normal"),
                        variant="secondary",
                        bg=btn_bg, fg=btn_fg, hover_bg=btn_bg,
                        activebackground=btn_bg, activeforeground=btn_fg,
                        relief="solid" if is_selected else "flat", bd=1 if is_selected else 0,
                        cursor="hand2", command=lambda d=day_num: self._on_day_clicked(d)
                    )
                    btn.grid(row=r_idx + 1, column=c_idx, sticky="nsew", padx=SP_2, pady=SP_2, ipady=2)

    def _on_day_clicked(self, day_num):
        self.sel_day = day_num
        self._preferred_day = day_num
        self._render_calendar_grid()
        self._update_preview()

    def _close_modal(self):
        prev = getattr(self, "_prev_grab", None)
        self.destroy()
        if prev is not None:
            try:
                if prev.winfo_exists():
                    prev.grab_set()
            except Exception:
                pass

    def _update_preview(self):
        try:
            d = date(self.sel_year, self.sel_month, self.sel_day)
            formatted = d.strftime("%Y-%m-%d")
            indo_str = f"{self.sel_day} {self.MONTH_NAMES[self.sel_month - 1]} {self.sel_year}"
            self.lbl_selected_preview.configure(text=f"Tanggal Terpilih: {indo_str}  ({formatted})")
        except Exception:
            self.lbl_selected_preview.configure(text="")

    def _confirm_and_close(self):
        try:
            d = date(self.sel_year, self.sel_month, self.sel_day)
            formatted = d.strftime("%Y-%m-%d")

            # Validasi rentang maksimum jika companion_entry tersedia
            if self.companion_entry is not None and self.max_range_days is not None:
                try:
                    companion_str = self.companion_entry.get().strip()
                    if companion_str:
                        companion_date = None
                        for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
                            try:
                                companion_date = datetime.strptime(companion_str, fmt).date()
                                break
                            except ValueError:
                                continue
                        if companion_date:
                            diff = abs((d - companion_date).days)
                            if diff > self.max_range_days:
                                # Otomatis sesuaikan companion_entry ke bulan yang sama (atau batas max_range_days)
                                # agar pengguna dapat bebas memilih bulan-bulan yang terlewat tanpa terblokir!
                                from datetime import timedelta
                                max_d = calendar.monthrange(d.year, d.month)[1]
                                if d < companion_date:
                                    adj_companion = min(date(d.year, d.month, max_d), d + timedelta(days=self.max_range_days - 1))
                                else:
                                    adj_companion = max(date(d.year, d.month, 1), d - timedelta(days=self.max_range_days - 1))
                                if hasattr(self.companion_entry, "delete") and hasattr(self.companion_entry, "insert"):
                                    self.companion_entry.delete(0, "end")
                                    self.companion_entry.insert(0, adj_companion.strftime("%Y-%m-%d"))
                except Exception:
                    pass

            # Update target_entry lebih dulu agar callback on_select membaca tanggal terbaru jika mengakses entry
            if self.target_entry and hasattr(self.target_entry, "delete") and hasattr(self.target_entry, "insert"):
                self.target_entry.delete(0, "end")
                self.target_entry.insert(0, formatted)
                if hasattr(self.target_entry, "event_generate"):
                    self.target_entry.event_generate("<KeyRelease>")
            if callable(self.on_select):
                try:
                    self.on_select(d)
                except Exception:
                    self.on_select(formatted)
            self._close_modal()
        except Exception as e:
            messagebox.showerror("Error", f"Format tanggal tidak valid: {e}", parent=self)

    def _clear_and_close(self):
        if hasattr(self.target_entry, "delete"):
            self.target_entry.delete(0, "end")
            if hasattr(self.target_entry, "event_generate"):
                self.target_entry.event_generate("<KeyRelease>")
        self._close_modal()
