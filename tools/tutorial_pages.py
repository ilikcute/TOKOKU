"""
Registry Gabungan 59 Skenario Video Tutorial Per Halaman TOKOKU POS
Diurutkan persis mengikuti struktur Menu A–J dan Sub-Menu aplikasi.
"""

from __future__ import annotations

from typing import Callable, List, Tuple

from tools.tutorial_pages_a import build_pages_a
from tools.tutorial_pages_b import build_pages_b


def build_page_chapters(win, helpers: dict) -> List[Tuple[str, str, str, str, Callable]]:
    """Kembalikan seluruh 59 chapter per halaman dalam urutan Menu & Sub-Menu."""
    return [*build_pages_a(win, helpers), *build_pages_b(win, helpers)]
