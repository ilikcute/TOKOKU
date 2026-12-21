"""
desktop/spacing.py — Skala Spasi Standar (Spacing Scale) TOKOKU POS & Inventory
==============================================================================

Modul murni (tanpa ketergantungan tkinter) sebagai satu sumber kebenaran
untuk seluruh konstanta jarak/spasi antarmuka. Dipakai oleh design_system.py
dan seluruh builder layout.

Wajib digunakan untuk semua nilai padx / pady / gap — JANGAN hardcode angka
acak (padx=6, pady=7, dst) di view baru.
"""

# -----------------------------------------------------------------------------
# A. SPACING SCALE (grid 8px ketat + mikro 2/4px untuk border & gap ikon-teks)
# -----------------------------------------------------------------------------
SP_0 = 0
SP_2 = 2
SP_4 = 4
SP_8 = 8
SP_12 = 12
SP_16 = 16
SP_20 = 20
SP_24 = 24
SP_32 = 32
SP_40 = 40
SP_48 = 48

# shortcut: alias transisi menuju grid 4/8px agar ~45 view lama tidak ImportError; hapus setelah Fase 3 migrasi view selesai
SP_6 = SP_8
SP_10 = SP_8
SP_14 = SP_16

# -----------------------------------------------------------------------------
# B. KONSTANTA LAYOUT STANDAR (Grid 8px/4px)
# -----------------------------------------------------------------------------
PAGE_PADDING = (SP_16, SP_16)                # Padding tepi halaman view
CARD_PADDING = (SP_16, SP_12)                # Padding dalam kartu form / toolbar (hemat tinggi di 1366x768)
SECTION_GAP_Y = (SP_0, SP_8)                 # Jarak antar seksi vertikal
TREE_VIEW_PADDING = (SP_12, (SP_12, SP_4))   # Padding box pohon tabel
BUTTON_GAP_DENSE = SP_4                      # Antar tombol berdekatan (1 baris)
BUTTON_GAP = SP_8                            # Jarak normal antar kontrol
ROW_GAP_Y = SP_4                             # Gap antar baris horizontal
FORM_ROW_PADY = SP_8                         # Jarak vertikal baris grid form
FORM_LABEL_WIDTH = 160                       # Lebar minimal kolom label field
FIELD_GAP_X = SP_8                           # Jarak label -> input / antar field
PARAGRAPH_GAP = SP_16                        # Jarak antar paragraf/blok teks (= base body 16px)
HEADING_PADY = (SP_24, SP_8)                 # Ruang atas heading >= 2x ruang bawah


def nested_radius(outer_radius: int, padding: int, min_radius: int = 4) -> int:
    """Rumus nested radius aman: R_inner = max(min_radius, R_outer - padding)."""
    return max(int(min_radius), int(outer_radius) - int(padding))


def pill_radius(height: int) -> int:
    """Radius bentuk pill (fully rounded): height // 2."""
    return max(1, int(height) // 2)


def pad(h, v=None):
    """Membuat tuple padding (horizontal, vertikal) yang seragam."""
    return (h, v) if v is not None else (h, h)


def hpad(v):
    """Tuple padding horizontal saja: (v, 0)."""
    return (v, SP_0)


def vpad(v):
    """Tuple padding vertikal saja: (0, v)."""
    return (SP_0, v)