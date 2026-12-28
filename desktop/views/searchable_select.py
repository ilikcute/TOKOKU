"""
=============================================================================
TOKOKU - SEARCHABLE SELECT / COMBOBOX COMPONENT
=============================================================================
Komponen UI seragam untuk pemilihan entitas master (Supplier, Pelanggan,
Produk, Akun CoA, Rak) dengan dukungan:
1. Multi-Field Search (Ketik Kode, Nama, Barcode, atau Substring).
2. Built-in Debounce (Mencegah freeze saat pengetikan cepat).
3. Floating Overlay Popup (Listbox melayang tanpa merusak layout form).
4. Full Keyboard Navigation (Panah Bawah/Atas, Enter, Escape, Tab).
5. Drop-in Compatibility dengan ttk.Combobox (.get, .current, configure values).
=============================================================================
"""

import tkinter as tk
from tkinter import ttk
from typing import List, Dict, Any, Optional, Callable, Union

from desktop.styles import (
    safe_after,
    BG_INPUT_FIELD, BG_INPUT_MUTED, BG_SURFACE_CARD,
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ON_DARK,
    BORDER_CONTROL, BORDER_DEFAULT, BORDER_FOCUS, COLOR_PRIMARY,
    FONT_SIZE_BODY, FONT_SIZE_CAPTION, font_px,
    scale_dpi,
)
from desktop.design_system import resolve_widget_bg
from desktop.api_client import non_blocking_busy, run_in_background
from desktop.logger import get_logger

logger = get_logger("tokoku.gui.searchable_select")


class SearchableSelect(tk.Frame):
    """
    Searchable dropdown component with live filtering and debounce.
    Dapat digunakan sebagai pengganti langsung (drop-in replacement) ttk.Combobox.
    """

    def __init__(
        self,
        parent,
        items: Optional[List[Any]] = None,
        search_keys: Optional[List[str]] = None,
        display_fn: Optional[Callable[[Any], str]] = None,
        value_fn: Optional[Callable[[Any], Any]] = None,
        placeholder: str = "(Pilih / Ketik Pencarian...)",
        allow_empty: bool = True,
        debounce_ms: int = 200,
        max_visible_items: int = 8,
        on_select: Optional[Callable[[Any], None]] = None,
        remote_search_fn: Optional[Callable[[str], List[Any]]] = None,
        width: int = 30,
        font=None,
        bg=None,
        fg=None,
        **kwargs
    ):
        actual_bg = bg if bg is not None else resolve_widget_bg(parent)
        super().__init__(parent, bg=actual_bg, **kwargs)

        self._parent = parent
        self._raw_items = list(items or [])
        self._remote_search_fn = remote_search_fn
        self._search_keys = search_keys or ["code", "name"]
        self._placeholder = placeholder
        self._allow_empty = allow_empty
        self.debounce_ms = debounce_ms
        self.max_visible_items = max_visible_items
        self._on_select_cb = on_select

        self._display_fn = display_fn or self._default_display_fn
        self._value_fn = value_fn or self._default_value_fn

        self._selected_item: Optional[Any] = None
        self._debounce_job = None
        self._remote_search_seq = 0
        self._popup_frame: Optional[tk.Frame] = None
        self._popup_listbox: Optional[tk.Listbox] = None
        self._popup_scrollbar: Optional[ttk.Scrollbar] = None
        self._filtered_items: List[Any] = []
        self._click_bind_id = None
        self._resize_bind_id = None
        self._custom_event_listeners: Dict[str, List[Callable]] = {}

        self.font = font or font_px(FONT_SIZE_BODY)
        self.act_bg = bg or BG_INPUT_FIELD
        self.act_fg = fg or TEXT_PRIMARY
        self.entry_width = width

        self._build_ui()
        self._rebuild_item_cache()

    @staticmethod
    def _default_display_fn(item: Any) -> str:
        if isinstance(item, str):
            return item
        if isinstance(item, dict):
            code = item.get("code") or item.get("sku") or item.get("barcode") or ""
            name = item.get("name") or ""
            item_id = item.get("id")
            if code and name:
                return f"{code} - {name}"
            elif item_id and name:
                return f"{item_id} - {name}"
            elif name:
                return str(name)
            elif code:
                return str(code)
            return str(item_id or "")
        return str(item)

    @staticmethod
    def _default_value_fn(item: Any) -> Any:
        if isinstance(item, dict):
            return item.get("id")
        return item

    def _build_ui(self):
        """Membangun antarmuka entry seragam dengan tombol dropdown."""
        self.container = tk.Frame(
            self, bg=self.act_bg, relief="flat", bd=0,
            highlightthickness=1, highlightbackground=BORDER_CONTROL,
            highlightcolor=BORDER_FOCUS
        )
        self.container.pack(fill="x", expand=True)

        self.entry = tk.Entry(
            self.container, font=self.font, bg=self.act_bg, fg=self.act_fg,
            relief="flat", bd=0, highlightthickness=0, width=self.entry_width
        )
        self.entry.pack(side="left", fill="x", expand=True, padx=(scale_dpi(12), scale_dpi(4)), ipady=scale_dpi(5))

        # Tombol Clear cepat
        self.btn_clear = tk.Label(
            self.container, text="\u00d7", font=font_px(FONT_SIZE_CAPTION, "bold"),
            bg=self.act_bg, fg=TEXT_MUTED, cursor="hand2", padx=scale_dpi(4)
        )
        self.btn_clear.pack(side="left")
        self.btn_clear.bind("<Button-1>", lambda e: self.clear_selection(trigger_callback=True))

        # Tombol Dropdown Chevron
        self.btn_toggle = tk.Label(
            self.container, text="\u25be", font=font_px(FONT_SIZE_CAPTION, "bold"),
            bg=BG_INPUT_MUTED, fg=TEXT_MUTED, cursor="hand2",
            padx=scale_dpi(8), pady=scale_dpi(2)
        )
        self.btn_toggle.pack(side="right", fill="y")
        self.btn_toggle.bind("<Button-1>", lambda e: self._toggle_popup())

        # Event Binding Entry
        self.entry.bind("<KeyRelease>", self._on_key_release)
        self.entry.bind("<KeyPress>", self._on_key_press)
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<Button-1>", lambda e: self._show_popup(filter_now=False))
        self.entry.bind("<Alt-Down>", lambda e: (self._toggle_popup(), "break")[1])
        self.entry.bind("<Control-BackSpace>", lambda e: (self.clear_selection(trigger_callback=True), "break")[1])
        self.entry.bind("<Tab>", lambda e: self._hide_popup())
        self.entry.bind("<Shift-Tab>", lambda e: self._hide_popup())

        # Default placeholder
        self.entry.insert(0, self._placeholder)
        self.entry.configure(fg=TEXT_MUTED)

    def _rebuild_item_cache(self):
        """Memperbarui cache representasi string untuk pencarian instan O(N)."""
        self._item_search_index = []
        for it in self._raw_items:
            searchable_tokens = []
            if isinstance(it, dict):
                for k in self._search_keys:
                    val = it.get(k)
                    if val:
                        searchable_tokens.append(str(val).lower())
            disp = self._display_fn(it)
            searchable_tokens.append(disp.lower())
            val = self._value_fn(it)
            if val is not None:
                searchable_tokens.append(str(val).lower())
            self._item_search_index.append(" ".join(searchable_tokens))

    # -------------------------------------------------------------------------
    # FILTERING & POPUP MANAGEMENT
    # -------------------------------------------------------------------------

    def _on_key_release(self, event):
        if event.keysym in ("Up", "Down", "Return", "KP_Enter", "Escape", "Tab"):
            return
        if self._debounce_job:
            try:
                self.after_cancel(self._debounce_job)
            except Exception:
                pass
        self._debounce_job = safe_after(self, self.debounce_ms, self._do_filter)

    def _on_key_press(self, event):
        if event.keysym == "Down":
            if not self._is_popup_open():
                self._show_popup(filter_now=False)
            elif self._popup_listbox and self._filtered_items:
                cur = self._popup_listbox.curselection()
                nxt = (cur[0] + 1) if cur else 0
                if nxt < len(self._filtered_items):
                    self._popup_listbox.selection_clear(0, "end")
                    self._popup_listbox.selection_set(nxt)
                    self._popup_listbox.activate(nxt)
                    self._popup_listbox.see(nxt)
            return "break"

        elif event.keysym == "Up":
            if self._popup_listbox and self._filtered_items:
                cur = self._popup_listbox.curselection()
                prev = (cur[0] - 1) if cur else 0
                if prev >= 0:
                    self._popup_listbox.selection_clear(0, "end")
                    self._popup_listbox.selection_set(prev)
                    self._popup_listbox.activate(prev)
                    self._popup_listbox.see(prev)
            return "break"

        elif event.keysym in ("Return", "KP_Enter"):
            if self._debounce_job:
                try:
                    self.after_cancel(self._debounce_job)
                except Exception:
                    pass
                self._debounce_job = None

            if not self._is_popup_open():
                self._show_popup(filter_now=True)

            if self._filtered_items:
                sel = self._popup_listbox.curselection() if self._popup_listbox else None
                if not sel:
                    exact_match_idx = None
                    cur_txt = self.entry.get().strip().lower()
                    for idx, it in enumerate(self._filtered_items):
                        if isinstance(it, dict):
                            bcode = str(it.get("barcode") or "").lower()
                            code = str(it.get("code") or "").lower()
                            sku = str(it.get("sku") or "").lower()
                            if cur_txt in (bcode, code, sku):
                                exact_match_idx = idx
                                break
                    if exact_match_idx is not None and self._popup_listbox:
                        self._popup_listbox.selection_set(exact_match_idx)
                    elif len(self._filtered_items) == 1 and self._popup_listbox:
                        self._popup_listbox.selection_set(0)

                self._commit_active_listbox_selection()
                return "break"

        elif event.keysym == "Escape":
            self._hide_popup()
            return "break"

    def _on_focus_in(self, event):
        if self.entry.get() == self._placeholder:
            self.entry.delete(0, "end")
            self.entry.configure(fg=self.act_fg)
        self.container.configure(highlightthickness=2, highlightbackground=BORDER_FOCUS, highlightcolor=BORDER_FOCUS)

    def _on_focus_out(self, event):
        self.container.configure(highlightthickness=1, highlightbackground=BORDER_CONTROL, highlightcolor=BORDER_FOCUS)
        # Jika teks kosong, kembalikan teks placeholder
        txt = self.entry.get().strip()
        if not txt:
            if self._selected_item is not None:
                self.set_item(self._selected_item, trigger_callback=False)
            else:
                self.entry.insert(0, self._placeholder)
                self.entry.configure(fg=TEXT_MUTED)
        safe_after(self, 120, self._hide_popup_if_unfocused)

    def _hide_popup_if_unfocused(self):
        try:
            if not self.winfo_exists() or not self._is_popup_open():
                return
            focused = self.focus_get()
            if focused not in (self.entry, self._popup_listbox):
                self._hide_popup()
        except Exception:
            pass

    def _is_popup_open(self) -> bool:
        return self._popup_frame is not None and self._popup_frame.winfo_ismapped()

    def _toggle_popup(self):
        if self._is_popup_open():
            self._hide_popup()
        else:
            self._show_popup(filter_now=False)

    def _show_popup(self, filter_now=True):
        top = self.winfo_toplevel()
        if not top or not top.winfo_exists():
            return

        if not self._popup_frame:
            self._popup_frame = tk.Frame(
                top, bg=BG_SURFACE_CARD, relief="flat", bd=0,
                highlightthickness=1, highlightbackground=BORDER_CONTROL
            )
            self._popup_scrollbar = ttk.Scrollbar(self._popup_frame, orient="vertical")
            self._popup_listbox = tk.Listbox(
                self._popup_frame, font=self.font, bg=BG_SURFACE_CARD, fg=TEXT_PRIMARY,
                selectbackground=COLOR_PRIMARY, selectforeground=TEXT_ON_DARK,
                activestyle="none", relief="flat", bd=0, highlightthickness=0,
                yscrollcommand=self._popup_scrollbar.set
            )
            self._popup_scrollbar.configure(command=self._popup_listbox.yview)
            self._popup_listbox.pack(side="left", fill="both", expand=True)

            self._popup_listbox.bind("<ButtonRelease-1>", lambda e: self._commit_active_listbox_selection())
            self._popup_listbox.bind("<Return>", lambda e: self._commit_active_listbox_selection())

        if filter_now:
            self._do_filter()
        else:
            self._populate_listbox(self._raw_items)

        self._position_popup()

        # Daftarkan auto-dismiss saat klik di luar
        if self._click_bind_id is None:
            self._click_bind_id = top.bind("<Button-1>", self._on_click_outside, add="+")
        if self._resize_bind_id is None:
            self._resize_bind_id = top.bind("<Configure>", lambda e: self._hide_popup(), add="+")

    def _position_popup(self):
        if not self._popup_frame:
            return
        top = self.winfo_toplevel()
        top.update_idletasks()

        try:
            rx = self.container.winfo_rootx() - top.winfo_rootx()
            ry = self.container.winfo_rooty() - top.winfo_rooty() + self.container.winfo_height()
            rw = max(self.container.winfo_width(), scale_dpi(220))
        except Exception:
            return

        item_count = len(self._filtered_items)
        visible_lines = min(max(item_count, 1), self.max_visible_items)
        row_height = scale_dpi(26)
        popup_h = (visible_lines * row_height) + scale_dpi(8)
        if self._popup_scrollbar is not None:
            if item_count > self.max_visible_items:
                self._popup_scrollbar.pack(side="right", fill="y")
            else:
                self._popup_scrollbar.pack_forget()

        # Jika menabrak batas bawah dialog, tampilkan melayang di atas entry
        top_h = top.winfo_height()
        if ry + popup_h > top_h and (self.container.winfo_rooty() - top.winfo_rooty()) > popup_h:
            ry = (self.container.winfo_rooty() - top.winfo_rooty()) - popup_h - scale_dpi(2)

        self._popup_frame.place(x=rx, y=ry, width=rw, height=popup_h)
        self._popup_frame.lift()

    def _hide_popup(self):
        if self._popup_frame and self._popup_frame.winfo_ismapped():
            self._popup_frame.place_forget()
        top = self.winfo_toplevel()
        if top and top.winfo_exists():
            if self._click_bind_id:
                try:
                    top.unbind("<Button-1>", self._click_bind_id)
                except Exception:
                    pass
                self._click_bind_id = None
            if self._resize_bind_id:
                try:
                    top.unbind("<Configure>", self._resize_bind_id)
                except Exception:
                    pass
                self._resize_bind_id = None

    def destroy(self):
        if getattr(self, "_debounce_job", None):
            try:
                self.after_cancel(self._debounce_job)
            except Exception:
                pass
            self._debounce_job = None
        try:
            self._hide_popup()
        except Exception:
            pass
        if getattr(self, "_popup_frame", None) is not None:
            try:
                self._popup_frame.destroy()
            except Exception:
                pass
            self._popup_frame = None
        super().destroy()

    def _on_click_outside(self, event):
        if not self._is_popup_open():
            return
        # Cek apakah klik berada di dalam widget SearchableSelect atau popup
        curr = event.widget
        while curr:
            if curr == self or curr == self._popup_frame:
                return
            try:
                curr = curr.master
            except Exception:
                break
        self._hide_popup()

    def _do_filter(self):
        if not self.winfo_exists():
            return
        q = self.entry.get().strip().lower()
        self._remote_search_seq += 1
        seq = self._remote_search_seq
        if q == self._placeholder.lower() or not q:
            self._populate_listbox(self._raw_items)
            return

        tokens = q.split()
        matched = []
        for idx, searchable_text in enumerate(self._item_search_index):
            if all(tok in searchable_text for tok in tokens):
                matched.append(self._raw_items[idx])

        self._populate_listbox(matched)

        # Fallback ke remote search secara async jika lokal tidak ada / sedikit dan ada remote_search_fn
        remote_fn = getattr(self, "_remote_search_fn", None)
        if (not matched or len(matched) <= 2) and remote_fn and len(q) >= 2:
            if not matched and self._popup_listbox:
                self._popup_listbox.delete(0, "end")
                self._popup_listbox.insert("end", "  (Mencari di server...)")
                self._popup_listbox.itemconfig("end", fg=TEXT_MUTED)

            try:
                tk_root = self.winfo_toplevel()
            except Exception:
                tk_root = self

            def _remote_task():
                return remote_fn(q) or []

            def _on_remote_done(remote_items):
                try:
                    if not self.winfo_exists() or seq != self._remote_search_seq:
                        return
                except Exception:
                    return
                if remote_items:
                    existing_ids = {self._value_fn(it) for it in self._raw_items}
                    added = False
                    for r_it in remote_items:
                        if self._value_fn(r_it) not in existing_ids:
                            self._raw_items.append(r_it)
                            existing_ids.add(self._value_fn(r_it))
                            added = True
                    if added:
                        self._rebuild_item_cache()
                    fresh_matched = [
                        self._raw_items[idx]
                        for idx, searchable_text in enumerate(self._item_search_index)
                        if all(tok in searchable_text for tok in tokens)
                    ]
                    self._populate_listbox(fresh_matched)
                elif not matched:
                    self._populate_listbox([])

            def _on_remote_err(err):
                logger.warning(f"Remote search gagal ({q!r}): {err}")
                try:
                    if not self.winfo_exists() or seq != self._remote_search_seq:
                        return
                except Exception:
                    return
                if not matched and self._popup_listbox:
                    self._popup_listbox.delete(0, "end")
                    self._popup_listbox.insert("end", "  (Gagal memuat hasil dari server)")
                    self._popup_listbox.itemconfig("end", fg=TEXT_MUTED)

            with non_blocking_busy():
                run_in_background(_remote_task, on_done=_on_remote_done, on_error=_on_remote_err, root=tk_root)

    def _populate_listbox(self, items: List[Any]):
        self._filtered_items = list(items)
        if not self._popup_listbox:
            return
        self._popup_listbox.delete(0, "end")

        if self._allow_empty and not self.entry.get().strip():
            self._popup_listbox.insert("end", self._placeholder)
            self._popup_listbox.itemconfig(0, fg=TEXT_MUTED)

        if not self._filtered_items:
            self._popup_listbox.insert("end", "  (Tidak ada hasil yang cocok)")
            self._popup_listbox.itemconfig("end", fg=TEXT_MUTED)
        else:
            offset = 1 if (self._allow_empty and not self.entry.get().strip()) else 0
            for it in self._filtered_items:
                disp = self._display_fn(it)
                self._popup_listbox.insert("end", f"  {disp}")

            # Highlight item yang sedang terpilih
            if self._selected_item is not None:
                sel_val = self._value_fn(self._selected_item)
                for i, it in enumerate(self._filtered_items):
                    if self._value_fn(it) == sel_val:
                        self._popup_listbox.selection_set(i + offset)
                        self._popup_listbox.activate(i + offset)
                        self._popup_listbox.see(i + offset)
                        break

        self._position_popup()

    def _commit_active_listbox_selection(self):
        if not self._popup_listbox or not self._filtered_items:
            self._hide_popup()
            return

        sel = self._popup_listbox.curselection()
        if not sel:
            if len(self._filtered_items) == 1:
                idx = 0
            else:
                self._hide_popup()
                return
        else:
            idx = sel[0]
        has_placeholder = self._allow_empty and not self.entry.get().strip()
        if has_placeholder and idx == 0:
            self.clear_selection(trigger_callback=True)
            self._hide_popup()
            return

        item_idx = idx - 1 if has_placeholder else idx
        if 0 <= item_idx < len(self._filtered_items):
            picked_item = self._filtered_items[item_idx]
            self.set_item(picked_item, trigger_callback=True)

        self._hide_popup()

    # -------------------------------------------------------------------------
    # PUBLIC API & TTK.COMBOBOX COMPATIBILITY
    # -------------------------------------------------------------------------

    def cget(self, key):
        if key == "values":
            vals = [self._display_fn(it) for it in self._raw_items]
            if self._allow_empty:
                return [self._placeholder] + vals
            return vals
        return super().cget(key)

    def __getitem__(self, key):
        if key == "values":
            return self.cget("values")
        return super().__getitem__(key)

    def __setitem__(self, key, val):
        if key == "values":
            self.set_items(val)
        else:
            super().__setitem__(key, val)

    def event_generate(self, sequence, **kwargs):
        """Mendukung event_generate('<<ComboboxSelected>>') seperti ttk.Combobox."""
        if sequence == "<<ComboboxSelected>>":
            self._trigger_selection_event()
        try:
            return super().event_generate(sequence, **kwargs)
        except Exception:
            return None

    def set_items(self, items: List[Any]):
        """Memperbarui daftar item yang tersedia."""
        self._raw_items = list(items or [])
        self._rebuild_item_cache()
        if self._selected_item:
            # Verifikasi apakah item terpilih masih ada
            cur_val = self._value_fn(self._selected_item)
            found = next((it for it in self._raw_items if self._value_fn(it) == cur_val), None)
            if found:
                self._selected_item = found
            else:
                self.clear_selection(trigger_callback=False)

    def configure(self, **kwargs):
        """Mendukung panggilan konvensional configure(values=...) seperti ttk.Combobox."""
        if "values" in kwargs:
            vals = kwargs.pop("values")
            self.set_items(vals)
        if kwargs:
            super().configure(**kwargs)

    def set_item(self, item: Any, trigger_callback: bool = True):
        """Memilih item tertentu secara programatik."""
        self._selected_item = item
        disp = self._display_fn(item)
        self.entry.delete(0, "end")
        self.entry.insert(0, disp)
        self.entry.configure(fg=self.act_fg)

        if trigger_callback:
            self._trigger_selection_event()

    def clear_selection(self, trigger_callback: bool = True):
        """Mereset pilihan ke kosong / placeholder."""
        self._selected_item = None
        self.entry.delete(0, "end")
        self.entry.insert(0, self._placeholder)
        self.entry.configure(fg=TEXT_MUTED)

        if trigger_callback:
            self._trigger_selection_event()

    def _trigger_selection_event(self):
        val = self.get_selected_value()
        if self._on_select_cb:
            try:
                self._on_select_cb(self._selected_item)
            except TypeError:
                self._on_select_cb(val)

        # Trigger event <<ComboboxSelected>> untuk listener terdaftar
        listeners = self._custom_event_listeners.get("<<ComboboxSelected>>", [])
        for fn in listeners:
            try:
                fn(None)
            except Exception:
                pass

    def get(self) -> str:
        """Mengembalikan teks yang tampil pada Entry."""
        txt = self.entry.get().strip()
        if txt == self._placeholder:
            return ""
        return txt

    def get_selected_item(self) -> Optional[Any]:
        """Mengembalikan objek/dict item yang terpilih."""
        return self._selected_item

    def get_selected_value(self) -> Any:
        """Mengembalikan nilai (ID / code) dari item yang terpilih."""
        if self._selected_item is None:
            return None
        return self._value_fn(self._selected_item)

    def set_value(self, value: Any, trigger_callback: bool = True) -> bool:
        """Memilih item berdasarkan nilai value-nya (misal ID supplier)."""
        if value is None:
            self.clear_selection(trigger_callback=trigger_callback)
            return True
        for it in self._raw_items:
            if self._value_fn(it) == value:
                self.set_item(it, trigger_callback=trigger_callback)
                return True
        return False

    def current(self, newindex: Optional[int] = None) -> Union[int, None]:
        """
        Kompatibel dengan ttk.Combobox.current():
        - current() -> integer index (0 jika unselected/placeholder, 1..N jika terpilih).
        - current(idx) -> memilih item pada indeks ke-idx.
        """
        offset = 1 if self._allow_empty else 0
        if newindex is None:
            if self._selected_item is None:
                return -1 if not self._allow_empty else 0
            cur_val = self._value_fn(self._selected_item)
            for idx, it in enumerate(self._raw_items):
                if self._value_fn(it) == cur_val:
                    return idx + offset
            return -1 if not self._allow_empty else 0
        else:
            if self._allow_empty and newindex <= 0:
                self.clear_selection(trigger_callback=True)
            else:
                idx = newindex - offset
                if 0 <= idx < len(self._raw_items):
                    self.set_item(self._raw_items[idx], trigger_callback=True)
                elif not self._allow_empty and newindex < 0:
                    self.clear_selection(trigger_callback=True)
            return None

    def bind(self, sequence=None, func=None, add=None):
        """Mendukung binding event kustom seperti '<<ComboboxSelected>>'."""
        if sequence == "<<ComboboxSelected>>":
            if sequence not in self._custom_event_listeners:
                self._custom_event_listeners[sequence] = []
            if func:
                self._custom_event_listeners[sequence].append(func)
            return
        return self.entry.bind(sequence, func, add)
