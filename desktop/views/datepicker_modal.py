import calendar
import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox, ttk

from desktop.design_system import bind_readonly_combobox
from desktop.locale_id import format_date_id, get_today_wib
from desktop.spacing import SP_0, SP_2, SP_4, SP_8, SP_12, SP_16
from desktop.styles import (
    BG_INPUT_FIELD,
    BG_INPUT_MUTED,
    BG_MODAL_CANVAS,
    BG_SURFACE_CARD,
    BORDER_CONTROL,
    BORDER_DEFAULT,
    BORDER_FOCUS,
    COLOR_DANGER,
    COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT,
    FONT_SIZE_BODY,
    FONT_SIZE_CAPTION,
    MODAL_MAX_HEIGHT_RATIO,
    TEXT_MUTED,
    TEXT_ON_DARK,
    TEXT_PRIMARY,
    _get_monitor_for_window,
    center_window,
    clamp_window_geometry,
    font_px,
    scale_dpi,
    set_window_icon,
)
from desktop.views.button_helper import (
    UIButton,
    create_bordered_button,
    create_btn_primary,
)


class DatePickerModal(tk.Toplevel):
    """
    Modal pemilih tanggal kalender Tkinter tanpa dependensi eksternal.
    Tanpa pita header berwarna, tanpa bingkai berlapis, satu tombol primary.
    """

    MONTH_NAMES = [
        "Januari", "Februari", "Maret", "April", "Mei", "Juni",
        "Juli", "Agustus", "September", "Oktober", "November", "Desember",
    ]

    def __init__(
        self,
        parent,
        target_entry=None,
        initial_date_str=None,
        title="Pilih Tanggal",
        initial_date=None,
        on_select=None,
        companion_entry=None,
        max_range_days=None,
    ):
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
        _dw, _dh = clamp_window_geometry(self, 440, 480, apply_scale=True)
        try:
            _mx, _my, _sw, sh = _get_monitor_for_window(parent)
            tk_sh = int(parent.winfo_screenheight())
            if tk_sh > 0:
                sh = min(sh, tk_sh)
            _dh = min(_dh, int(sh * MODAL_MAX_HEIGHT_RATIO))
        except Exception:
            pass
        self.geometry(f"{_dw}x{_dh}")
        self.minsize(min(_dw, scale_dpi(380)), min(_dh, scale_dpi(420)))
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
        body_font = font_px(FONT_SIZE_BODY)
        st = ttk.Style(self)
        st.configure(
            "DatePicker.TCombobox",
            padding=[scale_dpi(SP_8), scale_dpi(SP_4)],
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
            "DatePicker.TCombobox",
            bordercolor=[("focus", BORDER_FOCUS), ("active", BORDER_FOCUS)],
            fieldbackground=[("readonly", BG_INPUT_FIELD)],
            selectbackground=[("readonly", BG_INPUT_FIELD)],
            selectforeground=[("readonly", TEXT_PRIMARY)],
        )

        # 1. Bottom bar FIRST (guarantees actions stay visible)
        bottom_bar = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_12)
        bottom_bar.pack(fill="x", side="bottom")

        clear_wrap, _btn_clear = create_bordered_button(
            bottom_bar,
            text="Kosongkan",
            variant="secondary",
            size="sm",
            command=self._clear_and_close,
        )
        clear_wrap.pack(side="left")

        btn_set = create_btn_primary(
            bottom_bar,
            text="Terapkan Tanggal",
            size="sm",
            command=self._confirm_and_close,
        )
        btn_set.pack(side="right")

        today_wrap, _btn_today = create_bordered_button(
            bottom_bar,
            text="Hari Ini",
            variant="secondary",
            size="sm",
            command=self._select_today,
        )
        today_wrap.pack(side="right", padx=(SP_0, SP_8))

        # 2. Main calendar body directly on BG_MODAL_CANVAS
        body = tk.Frame(self, bg=BG_MODAL_CANVAS, padx=SP_16, pady=SP_16)
        body.pack(fill="both", expand=True)

        sel_bar = tk.Frame(body, bg=BG_MODAL_CANVAS)
        sel_bar.pack(fill="x", pady=(SP_0, SP_12))

        self.cb_month = ttk.Combobox(
            sel_bar,
            values=self.MONTH_NAMES,
            state="readonly",
            width=13,
            style="DatePicker.TCombobox",
            font=body_font,
        )
        self.cb_month.current(self.sel_month - 1)
        self.cb_month.pack(side="left", padx=(SP_0, SP_8))
        self.cb_month.bind("<<ComboboxSelected>>", lambda e: self._on_nav_change())
        bind_readonly_combobox(self.cb_month)

        current_year = get_today_wib().year
        year_list = [str(y) for y in range(1930, current_year + 10)]
        self.cb_year = ttk.Combobox(
            sel_bar,
            values=year_list,
            state="readonly",
            width=7,
            style="DatePicker.TCombobox",
            font=body_font,
        )
        year_idx = year_list.index(str(self.sel_year)) if str(self.sel_year) in year_list else len(year_list) - 1
        self.cb_year.current(year_idx)
        self.cb_year.pack(side="left")
        self.cb_year.bind("<<ComboboxSelected>>", lambda e: self._on_nav_change())
        bind_readonly_combobox(self.cb_year)

        next_wrap, _btn_next = create_bordered_button(
            sel_bar, text=">", variant="secondary", size="sm", command=self._next_month
        )
        next_wrap.pack(side="right")

        prev_wrap, _btn_prev = create_bordered_button(
            sel_bar, text="<", variant="secondary", size="sm", command=self._prev_month
        )
        prev_wrap.pack(side="right", padx=(SP_0, SP_4))

        self.days_frame = tk.Frame(body, bg=BG_MODAL_CANVAS)
        self.days_frame.pack(fill="both", expand=True)

        self._render_calendar_grid()

        self.lbl_selected_preview = tk.Label(
            body,
            text="",
            font=font_px(FONT_SIZE_BODY, "bold"),
            fg=TEXT_PRIMARY,
            bg=BG_INPUT_MUTED,
            padx=SP_12,
            pady=SP_8,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER_DEFAULT,
        )
        self.lbl_selected_preview.pack(fill="x", pady=(SP_12, SP_0))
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
            lbl = tk.Label(
                self.days_frame,
                text=h,
                font=font_px(FONT_SIZE_CAPTION, "bold"),
                fg=fg_color,
                bg=BG_MODAL_CANVAS,
                pady=SP_4,
            )
            lbl.grid(row=0, column=col_idx, sticky="nsew")

        for col_idx in range(7):
            self.days_frame.columnconfigure(col_idx, weight=1)

        cal = calendar.Calendar(firstweekday=6)
        month_days = cal.monthdayscalendar(self.sel_year, self.sel_month)
        today = get_today_wib()

        for r_idx, week in enumerate(month_days):
            for c_idx, day_num in enumerate(week):
                if day_num == 0:
                    lbl = tk.Label(self.days_frame, text="", bg=BG_MODAL_CANVAS)
                    lbl.grid(row=r_idx + 1, column=c_idx, sticky="nsew", padx=SP_2, pady=SP_2)
                else:
                    is_selected = day_num == self.sel_day
                    is_today = (
                        self.sel_year == today.year
                        and self.sel_month == today.month
                        and day_num == today.day
                    )

                    if is_selected:
                        btn_bg = COLOR_PRIMARY
                        btn_fg = TEXT_ON_DARK
                    elif is_today:
                        btn_bg = COLOR_PRIMARY_SOFT
                        btn_fg = COLOR_PRIMARY
                    else:
                        btn_bg = BG_SURFACE_CARD
                        btn_fg = COLOR_DANGER if c_idx == 0 else TEXT_PRIMARY

                    btn = UIButton(
                        self.days_frame,
                        text=str(day_num),
                        font=font_px(FONT_SIZE_BODY, "bold" if (is_selected or is_today) else ""),
                        variant="secondary",
                        bg=btn_bg,
                        fg=btn_fg,
                        hover_bg=COLOR_PRIMARY_SOFT if not is_selected else btn_bg,
                        activebackground=btn_bg,
                        activeforeground=btn_fg,
                        relief="flat",
                        bd=0,
                        highlightthickness=0,
                        padx=SP_4,
                        pady=SP_4,
                        cursor="hand2",
                        command=lambda d=day_num: self._on_day_clicked(d),
                    )
                    btn.grid(row=r_idx + 1, column=c_idx, sticky="nsew", padx=SP_2, pady=SP_2)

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
            self.lbl_selected_preview.configure(text=f"Tanggal Terpilih: {format_date_id(d)}")
        except Exception:
            self.lbl_selected_preview.configure(text="")

    def _confirm_and_close(self):
        try:
            d = date(self.sel_year, self.sel_month, self.sel_day)
            formatted = d.strftime("%Y-%m-%d")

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
