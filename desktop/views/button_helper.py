import tkinter as tk
from desktop.styles import FONT_LABEL
from desktop.styles import FONT_SMALL
from desktop.styles import (
    FONT_NAME, scale_dpi, sanitize_emoji,
    COLOR_PRIMARY, COLOR_PRIMARY_HOVER, COLOR_PRIMARY_ACTIVE,
    COLOR_BLUE, COLOR_BLUE_HOVER,
    COLOR_SUCCESS, COLOR_GREEN_HOVER,
    COLOR_EMERALD, COLOR_EMERALD_DARK,
    COLOR_DANGER, TEXT_ERROR, COLOR_RED_HOVER,
    COLOR_WARNING, COLOR_YELLOW_HOVER,
    TEXT_PLACEHOLDER, TEXT_MUTED,
    BG_SURFACE_CARD, TEXT_PRIMARY,
    BG_APP_CANVAS, BG_INPUT_DISABLED,
    BG_INFO, BG_INFO_CONTAINER,
    BG_ERROR, BG_ERROR_CONTAINER,
    TEXT_ON_DARK,
    COLOR_TEAL_DARK, COLOR_TEAL_DEEPEST,
    BORDER_DEFAULT, BORDER_CONTROL, BORDER_FOCUS, POSNET_YELLOW
)

# Standard Palette matching RBAC Management Modal & Desktop Theme
BUTTON_VARIANTS = {
    "primary": {
        "bg": COLOR_BLUE,          # Sky-700  — kontras 5.93:1 vs putih (WCAG AA)
        "fg": TEXT_ON_DARK,
        "hover": COLOR_BLUE_HOVER,  # Sky-800
        "active_bg": COLOR_PRIMARY_ACTIVE,
        "active_fg": TEXT_ON_DARK,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "success": {
        "bg": COLOR_SUCCESS,        # Emerald-700 — kontras 5.48:1 vs putih (WCAG AA)
        "fg": TEXT_ON_DARK,
        "hover": COLOR_GREEN_HOVER, # Emerald-800
        "active_bg": COLOR_GREEN_HOVER,
        "active_fg": TEXT_ON_DARK,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "danger": {
        "bg": COLOR_DANGER,         # Red-600
        "fg": TEXT_ON_DARK,
        "hover": COLOR_RED_HOVER,   # Red-700
        "active_bg": COLOR_RED_HOVER,
        "active_fg": TEXT_ON_DARK,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "warning": {
        "bg": COLOR_WARNING,        # Amber-700 — kontras 5.02:1 vs putih (WCAG AA)
        "fg": TEXT_ON_DARK,
        "hover": COLOR_YELLOW_HOVER, # Amber-800
        "active_bg": COLOR_YELLOW_HOVER,
        "active_fg": TEXT_ON_DARK,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "secondary": {
        "bg": TEXT_PLACEHOLDER,     # Slate-500
        "fg": TEXT_ON_DARK,
        "hover": TEXT_MUTED,        # Slate-600
        "active_bg": TEXT_MUTED,
        "active_fg": TEXT_ON_DARK,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "dark": {
        "bg": COLOR_PRIMARY,
        "fg": TEXT_ON_DARK,
        "hover": COLOR_PRIMARY_HOVER,
        "active_bg": COLOR_PRIMARY_ACTIVE,
        "active_fg": TEXT_ON_DARK,
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "outline": {
        "bg": BG_SURFACE_CARD,
        "fg": TEXT_PRIMARY,
        "hover": BG_APP_CANVAS,
        "active_bg": BG_INPUT_DISABLED,
        "active_fg": TEXT_PRIMARY,
        "relief": "solid",
        "bd": 1,
        "highlightthickness": 1,
        "highlightbackground": BORDER_CONTROL,
        "highlightcolor": BORDER_FOCUS,
        "hover_border": BORDER_FOCUS
    },
    "outline_primary": {
        "bg": BG_SURFACE_CARD,
        "fg": COLOR_BLUE,           # Sky-700
        "hover": BG_INFO,
        "active_bg": BG_INFO_CONTAINER,
        "active_fg": COLOR_BLUE,
        "relief": "solid",
        "bd": 1,
        "highlightthickness": 1,
        "highlightbackground": COLOR_BLUE,
        "highlightcolor": COLOR_BLUE_HOVER,
        "hover_border": COLOR_BLUE_HOVER
    },
    "outline_danger": {
        "bg": BG_SURFACE_CARD,
        "fg": TEXT_ERROR,
        "hover": BG_ERROR,
        "active_bg": BG_ERROR_CONTAINER,
        "active_fg": TEXT_ERROR,
        "relief": "solid",
        "bd": 1,
        "highlightthickness": 1,
        "highlightbackground": COLOR_DANGER,
        "highlightcolor": COLOR_RED_HOVER,
        "hover_border": COLOR_RED_HOVER
    }
}

# Skala Ukuran Tombol Ergonomis Bertingkat (Grid 8px/4px — aman di 1366x768)
# sm/filter (~32px): toolbar admin/laporan & footer modal; md (~40px) & lg (~48px): kasir POS & CTA utama
BUTTON_SIZES = {
    "filter": {
        "font": (FONT_NAME, 10, "bold"),
        "padx": scale_dpi(12),
        "pady": scale_dpi(4)
    },
    "sm": {
        "font": (FONT_NAME, 10, "bold"),
        "padx": scale_dpi(12),
        "pady": scale_dpi(4)
    },
    "md": {
        "font": (FONT_NAME, 12, "bold"),
        "padx": scale_dpi(16),
        "pady": scale_dpi(8)
    },
    "lg": {
        "font": (FONT_NAME, 12, "bold"),
        "padx": scale_dpi(24),
        "pady": scale_dpi(12)
    },
    "xl": {
        "font": (FONT_NAME, 14, "bold"),
        "padx": scale_dpi(24),
        "pady": scale_dpi(12)
    }
}


class UIButton(tk.Button):
    """
    Komponen Button Standar Terpadu TOKOKU POS & Inventory.
    Menyelaraskan seluruh tombol di form modal pop-up dan on-frame view
    dengan format yang seragam, clean, flat, high-contrast, dan memiliki hover feedback.
    """
    def __init__(
        self,
        parent,
        text="",
        command=None,
        variant="primary",
        size="md",
        padx=None,
        pady=None,
        font=None,
        width=None,
        height=None,
        state="normal",
        **kwargs
    ):
        self.variant_name = variant if variant in BUTTON_VARIANTS else "primary"
        self.size_name = size if size in BUTTON_SIZES else "md"
        
        var_spec = BUTTON_VARIANTS[self.variant_name]
        size_spec = BUTTON_SIZES[self.size_name]

        # Allow custom color overrides via kwargs
        custom_bg = kwargs.pop("bg", None)
        custom_fg = kwargs.pop("fg", None)
        custom_hover = kwargs.pop("hover_bg", kwargs.pop("hover", None))
        custom_active_bg = kwargs.pop("activebackground", kwargs.pop("active_bg", None))
        custom_active_fg = kwargs.pop("activeforeground", kwargs.pop("active_fg", None))

        self._normal_bg = custom_bg if custom_bg is not None else var_spec["bg"]
        self._normal_fg = custom_fg if custom_fg is not None else var_spec["fg"]
        self._hover_bg = (
            custom_hover
            if custom_hover is not None
            else ((custom_active_bg or custom_bg) if custom_bg is not None else var_spec["hover"])
        )
        self._active_bg = custom_active_bg if custom_active_bg is not None else var_spec["active_bg"]
        self._active_fg = custom_active_fg if custom_active_fg is not None else var_spec["active_fg"]

        self._highlightbackground = var_spec.get("highlightbackground", None)
        self._highlightcolor = var_spec.get("highlightcolor", None)
        self._hover_border = var_spec.get("hover_border", None)
        self._base_highlightthickness = var_spec.get("highlightthickness", 0)

        self._disabled_bg = kwargs.pop("disabled_bg", BG_INPUT_DISABLED)
        self._disabled_fg = kwargs.pop("disabled_fg", TEXT_PLACEHOLDER)

        actual_padx = padx if padx is not None else size_spec["padx"]
        actual_pady = pady if pady is not None else size_spec["pady"]
        actual_font = font if font is not None else size_spec["font"]

        is_disabled = (state == "disabled")
        btn_kwargs = {
            "text": sanitize_emoji(text) if text else text,
            "command": command,

            "font": actual_font,
            "bg": self._disabled_bg if is_disabled else self._normal_bg,
            "fg": self._disabled_fg if is_disabled else self._normal_fg,
            "disabledforeground": self._disabled_fg,
            "activebackground": self._active_bg,
            "activeforeground": self._active_fg,
            "relief": var_spec["relief"],
            "bd": var_spec["bd"],
            "highlightthickness": var_spec["highlightthickness"],
            "padx": actual_padx,
            "pady": actual_pady,
            "cursor": "arrow" if is_disabled else "hand2",
            "state": state
        }
        if self._highlightbackground:
            btn_kwargs["highlightbackground"] = self._highlightbackground
        if self._highlightcolor:
            btn_kwargs["highlightcolor"] = self._highlightcolor
        if width is not None:
            btn_kwargs["width"] = width
        if height is not None:
            btn_kwargs["height"] = height

        btn_kwargs.update(kwargs)
        super().__init__(parent, **btn_kwargs)

        # Bind hover & keyboard focus feedback
        self._is_hovered = False
        self._is_focused = False
        self._is_loading = False
        self._pre_loading_text = None
        self._pre_loading_state = 'normal'
        self.bind("<Enter>", self._on_enter, add="+")
        self.bind("<Leave>", self._on_leave, add="+")
        self.bind("<FocusIn>", self._on_focus_in, add="+")
        self.bind("<FocusOut>", self._on_focus_out, add="+")

    def _on_enter(self, event=None):
        if self.cget("state") == "normal":
            self._is_hovered = True
            cfg = {"bg": self._hover_bg}
            if self._hover_border:
                cfg["highlightbackground"] = self._hover_border
            super().configure(**cfg)

    def _on_leave(self, event=None):
        if self.cget("state") == "normal":
            self._is_hovered = False
            cfg = {"bg": self._hover_bg if self._is_focused else self._normal_bg}
            if self._highlightbackground and not self._is_focused:
                cfg["highlightbackground"] = self._highlightbackground
            super().configure(**cfg)

    def _on_focus_in(self, event=None):
        if self.cget("state") == "normal":
            self._is_focused = True
            ring_color = BORDER_FOCUS if self.variant_name.startswith("outline") else TEXT_PRIMARY
            super().configure(
                bg=self._hover_bg,
                highlightthickness=2,
                highlightcolor=ring_color,
                highlightbackground=ring_color,
            )

    def _on_focus_out(self, event=None):
        self._is_focused = False
        cfg = {"highlightthickness": self._base_highlightthickness}
        if self.cget("state") == "normal":
            cfg["bg"] = self._hover_bg if self._is_hovered else self._normal_bg
        if self._highlightbackground:
            cfg["highlightbackground"] = self._hover_border if (self._is_hovered and self._hover_border) else self._highlightbackground
        if self._highlightcolor:
            cfg["highlightcolor"] = self._highlightcolor
        super().configure(**cfg)

    def set_variant(self, variant):
        """Ubah styling variant secara dinamis (primary, success, danger, secondary, dll)"""
        if variant in BUTTON_VARIANTS:
            self.variant_name = variant
            spec = BUTTON_VARIANTS[variant]
            self._normal_bg = spec["bg"]
            self._normal_fg = spec["fg"]
            self._hover_bg = spec["hover"]
            self._active_bg = spec["active_bg"]
            self._active_fg = spec["active_fg"]
            self._highlightbackground = spec.get("highlightbackground", None)
            self._highlightcolor = spec.get("highlightcolor", None)
            self._hover_border = spec.get("hover_border", None)
            self._base_highlightthickness = spec.get("highlightthickness", 0)
            cfg = {
                "bg": self._normal_bg,
                "fg": self._normal_fg,
                "activebackground": self._active_bg,
                "activeforeground": self._active_fg,
                "relief": spec["relief"],
                "bd": spec["bd"],
                "highlightthickness": spec.get("highlightthickness", 0)
            }
            if self._highlightbackground:
                cfg["highlightbackground"] = self._highlightbackground
            if self._highlightcolor:
                cfg["highlightcolor"] = self._highlightcolor
            self.configure(**cfg)

    def configure(self, **kwargs):
        if not kwargs:
            return super().configure()
        variant_override = kwargs.pop("variant", None)
        if variant_override is not None:
            self.set_variant(variant_override)
            if not kwargs:
                return
        hover_bg_override = kwargs.pop("hover_bg", None)
        if hover_bg_override is not None:
            self._hover_bg = hover_bg_override
        if "text" in kwargs and kwargs["text"]:
            kwargs["text"] = sanitize_emoji(kwargs["text"])
        if "state" in kwargs:
            new_state = kwargs["state"]
            if new_state == "disabled":
                self._is_focused = False
                self._is_hovered = False
                kwargs.setdefault("cursor", "arrow")
                kwargs.setdefault("bg", self._disabled_bg)
                kwargs.setdefault("disabledforeground", self._disabled_fg)
                kwargs.setdefault("highlightthickness", self._base_highlightthickness)
            elif new_state == "normal":
                kwargs.setdefault("cursor", "hand2")
                kwargs.setdefault("bg", self._normal_bg)
                kwargs.setdefault("fg", self._normal_fg)
        elif self.cget("state") == "normal":
            if "bg" in kwargs and kwargs["bg"] is not None:
                self._normal_bg = kwargs["bg"]
                if hover_bg_override is None:
                    self._hover_bg = kwargs.get("activebackground") or kwargs["bg"]
            if "fg" in kwargs and kwargs["fg"] is not None:
                self._normal_fg = kwargs["fg"]
        return super().configure(**kwargs)


    @property
    def is_loading(self) -> bool:
        return bool(self._is_loading)

    def set_loading(self, loading: bool, text: str = 'Memproses...'):
        '''Aktifkan/nonaktifkan state loading agar tombol tidak bisa diklik ganda.'''
        if loading:
            if not self._is_loading:
                self._pre_loading_text = self.cget('text')
                self._pre_loading_state = str(self.cget('state'))
            self._is_loading = True
            self.configure(text=text, state='disabled', cursor='watch')
        else:
            if not self._is_loading:
                return
            self._is_loading = False
            restore_text = self._pre_loading_text if self._pre_loading_text is not None else self.cget('text')
            restore_state = self._pre_loading_state if self._pre_loading_state in ('normal', 'disabled') else 'normal'
            self._pre_loading_text = None
            self.configure(text=restore_text, state=restore_state)

    config = configure


# =============================================================================
# STANDAR IKON AKSI RESMI TOKOKU (CLEAN ENTERPRISE - NO EMOJI)
# =============================================================================
ACTION_ICON_SAVE = ""       # Simpan data / submit form / commit transaksi
ACTION_ICON_CANCEL = ""     # Batal / batalkan perubahan / tutup modal
ACTION_ICON_DELETE = ""     # Hapus entri / baris / objek
ACTION_ICON_ADD = ""        # Tambah entri / baris baru
ACTION_ICON_EDIT = ""       # Ubah / koreksi / edit
ACTION_ICON_REFRESH = ""    # Segarkan data / muat ulang tabel
ACTION_ICON_PRINT = ""      # Cetak struk / dokumen / label
ACTION_ICON_EXPORT = ""     # Ekspor ke file (Excel, CSV, teks)
ACTION_ICON_SEARCH = ""     # Pencarian & filter data
ACTION_ICON_CLOSE = ""      # Tutup jendela / dialog

# Aliases for shorter reference
ICON_SAVE = ACTION_ICON_SAVE
ICON_CANCEL = ACTION_ICON_CANCEL
ICON_DELETE = ACTION_ICON_DELETE
ICON_ADD = ACTION_ICON_ADD
ICON_EDIT = ACTION_ICON_EDIT
ICON_REFRESH = ACTION_ICON_REFRESH
ICON_PRINT = ACTION_ICON_PRINT
ICON_EXPORT = ACTION_ICON_EXPORT
ICON_SEARCH = ACTION_ICON_SEARCH
ICON_CLOSE = ACTION_ICON_CLOSE

# Standar Label Aksi Tunggal Resmi TOKOKU (Konsistensi Bahasa Indonesia)
LABEL_SAVE = "Simpan"
LABEL_CANCEL = "Batal"
LABEL_DELETE = "Hapus"
LABEL_ADD = "Tambah"
LABEL_EDIT = "Edit"
LABEL_REFRESH = "Segarkan"
LABEL_PRINT = "Cetak"
LABEL_EXPORT = "Ekspor Excel"
LABEL_SEARCH = "Cari"
LABEL_CLOSE = "Tutup"
LABEL_PICK_DATE = "Pilih Tgl"


def format_action_text(icon: str = "", text: str = "", default_verb: str = "") -> str:
    """
    Format teks tombol aksi dengan standar resmi TOKOKU:
    - Menghilangkan ikon-ikon lama di awal teks
    - Memastikan kata kerja standar (default_verb) terpasang jika belum ada
    - Mengembalikan teks bersih profesional tanpa emoji
    """
    if not text:
        return f"{icon} {default_verb}".strip() if default_verb else (icon or "")

    t = text.strip()
    from desktop.styles import strip_emoji
    t = strip_emoji(t)
    for sym in ["+", "✓", "✔", "✕", "✗"]:
        if t.startswith(sym):
            t = t[len(sym):].strip()

    t_clean = t.lower()
    if t_clean in ("segarkan data", "refresh"):
        t = LABEL_REFRESH
    elif t_clean in ("export excel", "export", "ekspor"):
        t = LABEL_EXPORT

    if default_verb:
        # Jika teks belum diawali kata kerja bawaan (misal "Produk" -> "Simpan Produk")
        if not t.lower().startswith(default_verb.lower()):
            t = f"{default_verb} {t}".strip()

    return f"{icon} {t}".strip() if icon else t


# =============================================================================
# CONVENIENCE FACTORY FUNCTIONS
# =============================================================================
def create_button(parent, text, command=None, variant="primary", size="md", **kwargs):
    """Factory helper untuk membuat instance UIButton seragam."""
    return UIButton(parent, text=text, command=command, variant=variant, size=size, **kwargs)

def create_btn_primary(parent, text, command=None, size="md", **kwargs):
    """Tombol Aksi Utama / Edit / Detail (Biru Sky-700 #0369a1, kontras 5.93:1)"""
    return UIButton(parent, text=text, command=command, variant="primary", size=size, **kwargs)

def create_btn_success(parent, text, command=None, size="md", **kwargs):
    """Tombol Tambah Data / Simpan / Kirim / Selesai (Hijau Emerald-700 #047857, kontras 5.48:1)"""
    return UIButton(parent, text=text, command=command, variant="success", size=size, **kwargs)

def create_btn_danger(parent, text, command=None, size="md", **kwargs):
    """Tombol Hapus / Batal / Tolak / Tutup Sesi (Merah #dc2626)"""
    return UIButton(parent, text=text, command=command, variant="danger", size=size, **kwargs)

def create_btn_secondary(parent, text, command=None, size="md", **kwargs):
    """Tombol Segarkan / Netral / Kembali / Tutup (Slate #64748b)"""
    return UIButton(parent, text=text, command=command, variant="secondary", size=size, **kwargs)

def create_btn_outline(parent, text, command=None, size="md", **kwargs):
    """Tombol Pilihan Ringan / Outline (Putih Border Solid)"""
    return UIButton(parent, text=text, command=command, variant="outline", size=size, **kwargs)

def create_btn_warning(parent, text, command=None, size="md", **kwargs):
    """Tombol Peringatan / Otorisasi Khusus (Amber-700 #b45309, kontras 5.02:1)"""
    return UIButton(parent, text=text, command=command, variant="warning", size=size, **kwargs)

def create_btn_dark(parent, text, command=None, size="md", **kwargs):
    """Tombol Deep Teal / Brand POS (Teal #004d40)"""
    return UIButton(parent, text=text, command=command, variant="dark", size=size, **kwargs)


# =============================================================================
# ACTION-SPECIFIC FACTORY FUNCTIONS (STANDAR IKON TERPADU)
# =============================================================================
def create_btn_save(parent, text="Simpan", command=None, size="sm", **kwargs):
    """
    Tombol Simpan Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi 💾
    - Menggunakan varian 'success' (Emerald-700)
    - Ukuran default 'sm' yang ergonomis di modal dialog & form
    """
    final_text = format_action_text(ACTION_ICON_SAVE, text, default_verb="Simpan")
    variant = kwargs.pop("variant", "success")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_cancel(parent, text="Batal", command=None, size="sm", **kwargs):
    """
    Tombol Batal Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi ✕
    - Menggunakan varian 'secondary' (Slate)
    - Ukuran default 'sm'
    """
    default_verb = "Batal" if ("tutup" not in (text or "").lower()) else ""
    final_text = format_action_text(ACTION_ICON_CANCEL, text, default_verb=default_verb)
    variant = kwargs.pop("variant", "secondary")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_delete(parent, text="Hapus", command=None, size="md", **kwargs):
    """
    Tombol Hapus Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi 🗑️
    - Menggunakan varian 'danger' (Red-600)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    final_text = format_action_text(ACTION_ICON_DELETE, text, default_verb="Hapus")
    variant = kwargs.pop("variant", "danger")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_add(parent, text="Tambah", command=None, size="md", **kwargs):
    """
    Tombol Tambah Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi ➕
    - Menggunakan varian 'success' (Emerald-700)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    final_text = format_action_text(ACTION_ICON_ADD, text, default_verb="Tambah")
    variant = kwargs.pop("variant", "success")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_edit(parent, text="Edit", command=None, size="md", **kwargs):
    """
    Tombol Edit / Ubah Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi ✏️
    - Menggunakan varian 'primary' (Sky-700)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    final_text = format_action_text(ACTION_ICON_EDIT, text, default_verb="")
    variant = kwargs.pop("variant", "primary")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_refresh(parent, text=LABEL_REFRESH, command=None, size="md", **kwargs):
    """
    Tombol Segarkan / Refresh Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi 🔄
    - Menyeragamkan label refresh menjadi "Segarkan"
    - Menggunakan varian 'secondary' (Slate)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    clean_text = (text or "").strip()
    if clean_text.lower() in ("segarkan", "segarkan data", "refresh"):
        clean_text = LABEL_REFRESH
    final_text = format_action_text(ACTION_ICON_REFRESH, clean_text, default_verb="")
    variant = kwargs.pop("variant", "secondary")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_print(parent, text="Cetak", command=None, size="md", **kwargs):
    """
    Tombol Cetak Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi 🖨️
    - Menggunakan varian 'primary' (Sky-700)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    final_text = format_action_text(ACTION_ICON_PRINT, text, default_verb="")
    variant = kwargs.pop("variant", "primary")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_export(parent, text=LABEL_EXPORT, command=None, size="md", **kwargs):
    """
    Tombol Ekspor Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi 📥
    - Menyeragamkan label ekspor menjadi "Ekspor Excel"
    - Menggunakan varian 'outline'
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    clean_text = (text or "").strip()
    if clean_text.lower() in ("ekspor", "export", "ekspor excel", "export excel"):
        clean_text = LABEL_EXPORT
    final_text = format_action_text(ACTION_ICON_EXPORT, clean_text, default_verb="")
    variant = kwargs.pop("variant", "outline")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_search(parent, text="Cari", command=None, size="md", **kwargs):
    """
    Tombol Cari Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi 🔍
    - Menggunakan varian 'primary' (Sky-700)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    final_text = format_action_text(ACTION_ICON_SEARCH, text, default_verb="")
    variant = kwargs.pop("variant", "primary")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_close(parent, text="Tutup", command=None, size="md", **kwargs):
    """
    Tombol Tutup Standar Resmi TOKOKU:
    - Otomatis menyisipkan ikon resmi ✕
    - Menggunakan varian 'secondary' (Slate)
    - Ukuran default 'md' selaras dengan tombol toolbar & view utama
    """
    final_text = format_action_text(ACTION_ICON_CLOSE, text, default_verb="")
    variant = kwargs.pop("variant", "secondary")
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)

def create_btn_filter(parent, text="Filter", command=None, variant="secondary", size="filter", **kwargs):
    """
    Tombol Filter Standar Resmi TOKOKU:
    - Ukuran presisi 'filter' (tinggi rendered 28px) selaras dengan CTkEntry & Combobox
    - Menggunakan varian default 'secondary' atau 'outline'
    """
    style = kwargs.pop("style", None)
    actual_variant = style or variant
    return UIButton(parent, text=text, command=command, variant=actual_variant, size=size, **kwargs)

def create_btn_datepicker(parent, text=LABEL_PICK_DATE, command=None, size="filter", **kwargs):
    """
    Tombol Pemilih Tanggal (Kalender) Standar Resmi TOKOKU:
    - Ukuran default 'filter' (tinggi rendered 28px) untuk toolbar/filter bar, atau 'sm' untuk modal dialog
    - Menggunakan varian 'outline' terstandarisasi dengan soft border (#cbd5e1)
    - Teks seragam 'Pilih Tgl'
    - Opsional: mendukung target_entry & parent_modal langsung tanpa perlu lambda manual
    """
    target_entry = kwargs.pop("target_entry", None)
    parent_modal = kwargs.pop("parent_modal", None)
    if command is None and target_entry is not None:
        from desktop.views.datepicker_modal import DatePickerModal
        p_win = parent_modal or parent.winfo_toplevel()

        def _open_datepicker():
            init_val = target_entry.get() if hasattr(target_entry, "get") else None
            DatePickerModal(p_win, target_entry=target_entry, initial_date_str=init_val)

        command = _open_datepicker

    variant = kwargs.pop("variant", "outline")
    final_text = text if text else LABEL_PICK_DATE
    return UIButton(parent, text=final_text, command=command, variant=variant, size=size, **kwargs)


# =============================================================================
# STANDAR TAB NAVIGATION BUTTON (SUB-TAB & MODAL TABS SERAGAM DENGAN NOTEBOOK)
# =============================================================================
TAB_ACTIVE_BG = COLOR_PRIMARY      # #004d40 (Brand Dark Teal resmi)
TAB_ACTIVE_FG = TEXT_ON_DARK         # #ffffff (Putih tebal)
TAB_INACTIVE_BG = BG_INPUT_DISABLED  # #e2e8f0 (Slate-200)
TAB_INACTIVE_FG = TEXT_MUTED         # #475569 (Slate-600)

def set_tab_button_state(button, is_active: bool):
    """Menyeragamkan state visual tab aktif dan nonaktif agar 100% konsisten antar halaman & modal."""
    if is_active:
        button.configure(
            bg=TAB_ACTIVE_BG,
            fg=TAB_ACTIVE_FG,
            hover_bg=TAB_ACTIVE_BG,
            activebackground=TAB_ACTIVE_BG,
            activeforeground=TAB_ACTIVE_FG,
            font=FONT_LABEL,
            relief="flat",
            bd=0,
            cursor="arrow"
        )
    else:
        button.configure(
            bg=TAB_INACTIVE_BG,
            fg=TAB_INACTIVE_FG,
            hover_bg=BORDER_DEFAULT,
            activebackground=BORDER_DEFAULT,
            activeforeground=TEXT_PRIMARY,
            font=FONT_SMALL,
            relief="flat",
            bd=0,
            cursor="hand2"
        )

def create_tab_button(parent, text, command=None, is_active=False, **kwargs):
    """
    Membuat tombol navigasi sub-tab seragam yang selaras dengan ttk.Notebook.
    Tab aktif: Dark Teal (#004d40) teks Putih tebal.
    Tab non-aktif: Slate-200 (#e2e8f0) teks Slate-600 normal.
    """
    initial_bg = TAB_ACTIVE_BG if is_active else TAB_INACTIVE_BG
    initial_fg = TAB_ACTIVE_FG if is_active else TAB_INACTIVE_FG
    initial_font = (FONT_NAME, 10, "bold" if is_active else "normal")
    btn = UIButton(
        parent,
        text=text,
        command=command,
        bg=initial_bg,
        fg=initial_fg,
        font=initial_font,
        size="sm",
        padx=scale_dpi(16),
        pady=scale_dpi(7),
        **kwargs
    )
    set_tab_button_state(btn, is_active)
    return btn



