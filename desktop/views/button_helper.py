import tkinter as tk
from desktop.styles import FONT_NAME, scale_dpi, sanitize_emoji

# Standard Palette matching RBAC Management Modal & Desktop Theme
BUTTON_VARIANTS = {
    "primary": {
        "bg": "#0369a1",      # Sky-700  — kontras 5.93:1 vs #fff (WCAG AA)
        "fg": "#ffffff",
        "hover": "#075985",   # Sky-800
        "active_bg": "#075985",
        "active_fg": "#ffffff",
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "success": {
        "bg": "#047857",      # Emerald-700 — kontras 5.48:1 vs #fff (WCAG AA)
        "fg": "#ffffff",
        "hover": "#065f46",   # Emerald-900
        "active_bg": "#065f46",
        "active_fg": "#ffffff",
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "danger": {
        "bg": "#dc2626",
        "fg": "#ffffff",
        "hover": "#b91c1c",
        "active_bg": "#b91c1c",
        "active_fg": "#ffffff",
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "warning": {
        "bg": "#b45309",      # Amber-700 — kontras 5.02:1 vs #fff (WCAG AA)
        "fg": "#ffffff",
        "hover": "#92400e",   # Amber-800
        "active_bg": "#92400e",
        "active_fg": "#ffffff",
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "secondary": {
        "bg": "#64748b",
        "fg": "#ffffff",
        "hover": "#475569",
        "active_bg": "#475569",
        "active_fg": "#ffffff",
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "dark": {
        "bg": "#004d40",
        "fg": "#ffffff",
        "hover": "#00382e",
        "active_bg": "#00382e",
        "active_fg": "#ffffff",
        "relief": "flat",
        "bd": 0,
        "highlightthickness": 0
    },
    "outline": {
        "bg": "#ffffff",
        "fg": "#0f172a",
        "hover": "#f1f5f9",
        "active_bg": "#e2e8f0",
        "active_fg": "#0f172a",
        "relief": "solid",
        "bd": 1,
        "highlightthickness": 0
    },
    "outline_primary": {
        "bg": "#ffffff",
        "fg": "#0369a1",        # Sky-700
        "hover": "#eff6ff",
        "active_bg": "#dbeafe",
        "active_fg": "#0369a1",
        "relief": "solid",
        "bd": 1,
        "highlightthickness": 0
    },
    "outline_danger": {
        "bg": "#ffffff",
        "fg": "#dc2626",
        "hover": "#fef2f2",
        "active_bg": "#fee2e2",
        "active_fg": "#dc2626",
        "relief": "solid",
        "bd": 1,
        "highlightthickness": 0
    }
}

# Skala Ukuran Tombol Ergonomis & Touch-Friendly (Minimalkan Missclick di Kiosk/Touchscreen)
BUTTON_SIZES = {
    "sm": {
        "font": (FONT_NAME, 9, "bold"),
        "padx": scale_dpi(10),
        "pady": scale_dpi(5)
    },
    "md": {
        "font": (FONT_NAME, 10, "bold"),
        "padx": scale_dpi(14),
        "pady": scale_dpi(8)
    },
    "lg": {
        "font": (FONT_NAME, 11, "bold"),
        "padx": scale_dpi(18),
        "pady": scale_dpi(10)
    },
    "xl": {
        "font": (FONT_NAME, 12, "bold"),
        "padx": scale_dpi(22),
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
        self._hover_bg = custom_hover if custom_hover is not None else var_spec["hover"]
        self._active_bg = custom_active_bg if custom_active_bg is not None else var_spec["active_bg"]
        self._active_fg = custom_active_fg if custom_active_fg is not None else var_spec["active_fg"]

        actual_padx = padx if padx is not None else size_spec["padx"]
        actual_pady = pady if pady is not None else size_spec["pady"]
        actual_font = font if font is not None else size_spec["font"]

        btn_kwargs = {
            "text": sanitize_emoji(text) if text else text,
            "command": command,

            "font": actual_font,
            "bg": self._normal_bg,
            "fg": self._normal_fg,
            "activebackground": self._active_bg,
            "activeforeground": self._active_fg,
            "relief": var_spec["relief"],
            "bd": var_spec["bd"],
            "highlightthickness": var_spec["highlightthickness"],
            "padx": actual_padx,
            "pady": actual_pady,
            "cursor": "hand2" if state == "normal" else "arrow",
            "state": state
        }
        if width is not None:
            btn_kwargs["width"] = width
        if height is not None:
            btn_kwargs["height"] = height

        btn_kwargs.update(kwargs)
        super().__init__(parent, **btn_kwargs)

        # Bind hover feedback
        self._is_hovered = False
        self.bind("<Enter>", self._on_enter, add="+")
        self.bind("<Leave>", self._on_leave, add="+")

    def _on_enter(self, event=None):
        if self.cget("state") == "normal":
            self._is_hovered = True
            self.configure(bg=self._hover_bg)

    def _on_leave(self, event=None):
        if self.cget("state") == "normal":
            self._is_hovered = False
            self.configure(bg=self._normal_bg)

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
            self.configure(
                bg=self._normal_bg,
                fg=self._normal_fg,
                activebackground=self._active_bg,
                activeforeground=self._active_fg,
                relief=spec["relief"],
                bd=spec["bd"]
            )

    def configure(self, **kwargs):
        if "text" in kwargs and kwargs["text"]:
            kwargs["text"] = sanitize_emoji(kwargs["text"])
        if "state" in kwargs:
            new_state = kwargs["state"]
            if new_state == "disabled":
                kwargs.setdefault("cursor", "arrow")
            elif new_state == "normal":
                kwargs.setdefault("cursor", "hand2")
                kwargs.setdefault("bg", self._normal_bg)
                kwargs.setdefault("fg", self._normal_fg)
        super().configure(**kwargs)


    config = configure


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
