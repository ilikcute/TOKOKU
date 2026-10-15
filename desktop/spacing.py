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
# A. SPACING SCALE (basis grid 8pt + nilai pragmatis 2/4/6/10)
# -----------------------------------------------------------------------------
SP_0 = 0
SP_2 = 2
SP_4 = 4
SP_6 = 6
SP_8 = 8
SP_10 = 10
SP_12 = 12
SP_14 = 14
SP_16 = 16
SP_20 = 20
SP_24 = 24
SP_32 = 32

# -----------------------------------------------------------------------------
# B. KONSTANTA LAYOUT STANDAR
# -----------------------------------------------------------------------------
PAGE_PADDING = (SP_16, SP_12)                # Padding tepi halaman view
CARD_PADDING = (SP_12, SP_10)                # Padding dalam kartu form / toolbar
SECTION_GAP_Y = (SP_0, SP_8)                 # Jarak antar seksi vertikal
TREE_VIEW_PADDING = (SP_12, (SP_12, SP_4))   # Padding box pohon tabel
BUTTON_GAP_DENSE = SP_2                      # Antar tombol berdekatan (1 baris)
BUTTON_GAP = SP_6                            # Jarak normal antar kontrol
ROW_GAP_Y = SP_4                             # Gap antar baris horizontal
FORM_ROW_PADY = SP_8                         # Jarak vertikal baris grid form
FORM_LABEL_WIDTH = 160                       # Lebar minimal kolom label field
FIELD_GAP_X = SP_10                          # Jarak label -> input / antar field


def pad(h, v=None):
    """Membuat tuple padding (horizontal, vertikal) yang seragam."""
    return (h, v) if v is not None else (h, h)


def hpad(v):
    """Tuple padding horizontal saja: (v, 0)."""
    return (v, SP_0)


def vpad(v):
    """Tuple padding vertikal saja: (0, v)."""
    return (SP_0, v)