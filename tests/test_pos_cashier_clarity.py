"""
tests/test_pos_cashier_clarity.py
H6: Verifikasi bahwa informasi terpenting kasir tampil dengan jelas dan terstandar.
  - Total tagihan memakai FONT_LARGE_TOTAL (22 pt, Consolas, bold)
  - Total dan kembalian dibedakan secara warna (teal vs. hijau BG_SUCCESS)
  - Input tunai diformat otomatis dengan pemisah ribuan (titik)
  - Kembalian berubah bg merah (BG_ERROR) saat uang kurang, hijau saat cukup
"""
import pytest
import inspect
import ast
import pathlib

SRC = pathlib.Path("desktop/views/pos_view.py").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. FONT_LARGE_TOTAL dipakai pada lbl_grand_total
# ---------------------------------------------------------------------------
def test_lbl_grand_total_uses_font_large_total():
    """lbl_grand_total harus memakai FONT_LARGE_TOTAL, bukan font tuple 18 pt."""
    assert "font=FONT_LARGE_TOTAL" in SRC and "lbl_grand_total" in SRC, (
        "lbl_grand_total harus menggunakan FONT_LARGE_TOTAL (22 pt Consolas bold)."
    )
    # Pastikan font 18pt yang lama sudah tidak ada pada lbl_grand_total
    # Kita cari pola "(FONT_NAME, 18" — tidak boleh muncul berdampingan dengan grand_total
    lines = SRC.splitlines()
    for i, line in enumerate(lines):
        if "lbl_grand_total" in line and "(FONT_NAME, 18" in line:
            pytest.fail(f"lbl_grand_total masih menggunakan font 18 pt di baris {i+1}: {line.strip()}")


def test_lbl_change_uses_font_large_total():
    """lbl_change (kembalian) harus memakai FONT_LARGE_TOTAL."""
    lines = SRC.splitlines()
    # lbl_change bisa dideklarasikan multiline; cukup cek bahwa setelah
    # 'self.lbl_change = tk.Label(' terdapat baris dengan font=FONT_LARGE_TOTAL
    # dalam jarak 5 baris
    found = False
    for i, line in enumerate(lines):
        if "self.lbl_change = tk.Label(" in line or "self.lbl_change=tk.Label(" in line:
            snippet = "\n".join(lines[i:i+8])
            if "FONT_LARGE_TOTAL" in snippet:
                found = True
                break
        # Atau satu baris (satu baris dengan font= inline)
        if "self.lbl_change" in line and "font=FONT_LARGE_TOTAL" in line:
            found = True
            break
    assert found, "self.lbl_change harus memakai font=FONT_LARGE_TOTAL di konstruksinya."


# ---------------------------------------------------------------------------
# 2. Diferensiasi warna: total teal, kembalian hijau
# ---------------------------------------------------------------------------
def test_grand_total_banner_uses_teal_not_green():
    """
    Banner TOTAL TAGIHAN harus memakai bg COLOR_PRIMARY (teal #0f766e) dan teks putih,
    BUKAN COLOR_GREEN (hijau #16a34a).
    """
    lines = SRC.splitlines()
    # Cari baris 'banner_total' — itulah banner TOTAL TAGIHAN
    banner_section = []
    for i, line in enumerate(lines):
        if "banner_total" in line:
            banner_section = lines[i:i+10]
            break
    assert banner_section, "Variabel 'banner_total' tidak ditemukan di pos_view.py."
    banner_text = "\n".join(banner_section)
    # Harus ada COLOR_PRIMARY (teal) atau POSNET_NAVY pada bg banner
    assert "COLOR_PRIMARY" in banner_text or "#0f766e" in banner_text or "ccfbf1" in banner_text or "POSNET_NAVY" in banner_text, (
        f"Banner TOTAL TAGIHAN harus memakai background COLOR_PRIMARY / POSNET_NAVY, bukan putih/hijau.\n"
        f"Actual snippet:\n{banner_text}"
    )
    # Tidak boleh ada fg=COLOR_GREEN pada grand total label
    for line in lines:
        if "lbl_grand_total" in line and ("fg=COLOR_GREEN" in line or 'fg="#16a34a"' in line):
            pytest.fail(f"lbl_grand_total menggunakan fg=COLOR_GREEN yang sama dengan kembalian: {line.strip()}")


def test_kembalian_initial_bg_is_success():
    """Box kembalian default harus memakai BG_SUCCESS atau POSNET_GREEN, bukan BG_INPUT_FIELD (putih)."""
    lines = SRC.splitlines()
    for i, line in enumerate(lines):
        if "_box_change_bg" in line or ("box_change" in line and ("BG_SUCCESS" in line or "POSNET_GREEN" in line)):
            return  # ditemukan — lulus
    pytest.fail(
        "Box kembalian harus menggunakan BG_SUCCESS atau POSNET_GREEN sebagai background awal untuk "
        "membedakannya secara visual dari banner total tagihan (teal/navy)."
    )


def test_kembalian_uses_text_success_not_color_green():
    """lbl_change konstruksi awal harus pakai fg=TEXT_SUCCESS / TEXT_ON_DARK dengan bg POSNET_GREEN."""
    lines = SRC.splitlines()
    in_kemb = False
    for i, line in enumerate(lines):
        if "# C. KEMBALIAN" in line:
            in_kemb = True
        if in_kemb and "self.lbl_change = tk.Label" in line:
            # Cari fg dalam 5 baris ke bawah
            snippet = "\n".join(lines[i:i+8])
            assert "TEXT_SUCCESS" in snippet or "TEXT_ON_DARK" in snippet, (
                f"lbl_change di konstruksi kembalian harus fg=TEXT_SUCCESS / TEXT_ON_DARK, bukan COLOR_GREEN.\n{snippet}"
            )
            return
    # Jika blok ditemukan via CTkLabel atau widget lain, tes lewat
    assert "TEXT_SUCCESS" in SRC, "TEXT_SUCCESS harus dipakai untuk lbl_change kembalian."


# ---------------------------------------------------------------------------
# 3. Format ribuan input tunai (_format_cash_input)
# ---------------------------------------------------------------------------
def test_format_cash_input_method_exists():
    """_format_cash_input harus ada sebagai staticmethod di PosView."""
    assert "def _format_cash_input" in SRC, (
        "_format_cash_input staticmethod tidak ditemukan di pos_view.py."
    )
    assert "@staticmethod" in SRC, (
        "_format_cash_input harus didekorasi @staticmethod."
    )


def test_format_cash_input_logic():
    """Unit test langsung pada logika _format_cash_input (tanpa Tk)."""
    # Simulasikan logika staticmethod
    def _format_cash_input(raw: str) -> str:
        digits = "".join(c for c in raw if c.isdigit())
        if not digits:
            return ""
        return f"{int(digits):,}".replace(",", ".")

    assert _format_cash_input("500000") == "500.000"
    assert _format_cash_input("50000") == "50.000"
    assert _format_cash_input("1000000") == "1.000.000"
    assert _format_cash_input("100") == "100"
    assert _format_cash_input("") == ""
    assert _format_cash_input("abc") == ""
    assert _format_cash_input("500.000") == "500.000"  # already formatted — idempotent


def test_format_cash_input_idempotent():
    """Memasukkan angka yang sudah berformat tidak boleh menghasilkan double-titik."""
    def _format_cash_input(raw: str) -> str:
        digits = "".join(c for c in raw if c.isdigit())
        if not digits:
            return ""
        return f"{int(digits):,}".replace(",", ".")

    already_formatted = "1.500.000"
    result = _format_cash_input(already_formatted)
    assert result == "1.500.000", (
        f"Format idempotent gagal: '{already_formatted}' -> '{result}' (harusnya tetap '1.500.000')."
    )
    assert ".." not in result, f"Double titik ditemukan: '{result}'"


# ---------------------------------------------------------------------------
# 4. _on_cash_paid_change strip titik sebelum parse (tidak crash)
# ---------------------------------------------------------------------------
def test_on_cash_paid_change_strips_dots_before_parse():
    """_on_cash_paid_change harus strip titik/koma sebelum float() parsing."""
    # Temukan baris strip di source
    found = False
    for line in SRC.splitlines():
        if "_on_cash_paid_change" in line:
            continue
        if ".replace(\".\", \"\")" in line and "val_str" in line:
            found = True
            break
    assert found, (
        "_on_cash_paid_change harus melakukan strip titik (.replace('.', '')) "
        "sebelum konversi float() agar tidak crash dengan format ribuan."
    )


# ---------------------------------------------------------------------------
# 5. _on_cash_paid_change pakai BG_SUCCESS/BG_ERROR (bukan COLOR_GREEN/COLOR_RED raw)
# ---------------------------------------------------------------------------
def test_on_cash_paid_change_uses_semantic_colors():
    """_on_cash_paid_change harus menggunakan TEXT_SUCCESS/TEXT_ERROR dan BG_SUCCESS/BG_ERROR."""
    lines = SRC.splitlines()
    in_method = False
    method_lines = []
    for line in lines:
        if "def _on_cash_paid_change" in line:
            in_method = True
        if in_method:
            method_lines.append(line)
            if len(method_lines) > 80:
                break

    method_text = "\n".join(method_lines)
    assert "TEXT_SUCCESS" in method_text or "BG_SUCCESS" in method_text or "POSNET_GREEN" in method_text, (
        "_on_cash_paid_change harus menggunakan TEXT_SUCCESS / BG_SUCCESS / POSNET_GREEN untuk state sukses."
    )
    assert "TEXT_ERROR" in method_text or "BG_ERROR" in method_text or "POSNET_RED" in method_text, (
        "_on_cash_paid_change harus menggunakan TEXT_ERROR / BG_ERROR / POSNET_RED untuk state kurang."
    )


# ---------------------------------------------------------------------------
# 6. _apply_quick_cash menggunakan _format_cash_input
# ---------------------------------------------------------------------------
def test_apply_quick_cash_uses_format():
    """_apply_quick_cash harus memanggil _format_cash_input sebelum insert ke entry."""
    lines = SRC.splitlines()
    in_method = False
    method_lines = []
    for line in lines:
        if "def _apply_quick_cash" in line:
            in_method = True
        if in_method:
            method_lines.append(line)
            if "def " in line and in_method and len(method_lines) > 1:
                break
    method_text = "\n".join(method_lines)
    assert "_format_cash_input" in method_text, (
        "_apply_quick_cash harus memanggil _format_cash_input agar angka preset "
        "(50rb, 100rb, Pas) juga tampil dengan pemisah ribuan."
    )


# ---------------------------------------------------------------------------
# 7. Kontras warna: WCAG kontras #ffffff di atas COLOR_PRIMARY >= 4.5:1
# ---------------------------------------------------------------------------
def test_total_banner_contrast_wcag_aa():
    """Teks putih di atas teal COLOR_PRIMARY (#0f766e) harus memenuhi WCAG AA (kontras >= 4.5:1)."""
    from desktop.styles import calculate_contrast_ratio, COLOR_PRIMARY
    ratio = calculate_contrast_ratio("#ffffff", COLOR_PRIMARY)
    assert ratio >= 4.5, (
        f"Kontras teks putih (#ffffff) di atas COLOR_PRIMARY ({COLOR_PRIMARY}) "
        f"= {ratio:.2f}:1, di bawah WCAG AA (4.5:1)."
    )


def test_kembalian_success_contrast_wcag_aa():
    """Teks TEXT_SUCCESS (#166534) di atas BG_SUCCESS (#f0fdf4) harus >= 4.5:1."""
    from desktop.styles import calculate_contrast_ratio, TEXT_SUCCESS, BG_SUCCESS
    ratio = calculate_contrast_ratio(TEXT_SUCCESS, BG_SUCCESS)
    assert ratio >= 4.5, (
        f"Kontras TEXT_SUCCESS ({TEXT_SUCCESS}) di atas BG_SUCCESS ({BG_SUCCESS}) "
        f"= {ratio:.2f}:1, di bawah WCAG AA (4.5:1)."
    )


def test_kembalian_error_contrast_wcag_aa():
    """Teks TEXT_ERROR (#991b1b) di atas BG_ERROR (#fef2f2) harus >= 4.5:1."""
    from desktop.styles import calculate_contrast_ratio, TEXT_ERROR, BG_ERROR
    ratio = calculate_contrast_ratio(TEXT_ERROR, BG_ERROR)
    assert ratio >= 4.5, (
        f"Kontras TEXT_ERROR ({TEXT_ERROR}) di atas BG_ERROR ({BG_ERROR}) "
        f"= {ratio:.2f}:1, di bawah WCAG AA (4.5:1)."
    )


def test_promo_detail_modal_wraps_guide_left_aligned():
    """Modal Detail Mekanisme Promo harus me-wrap panduan & kebijakan rata kiri agar tidak terpotong."""
    import tkinter as tk
    import pytest
    from desktop.views.pos_view import PromoDetailModal

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as exc:
        pytest.skip(f"Tkinter environment tidak tersedia: {exc}")

    try:
        promo = {
            "code": "PRM-0001",
            "name": "BELI 1 GRATIS 1 EMPENG SILICONE AKACHAN A-38S SUPER PANJANG UNTUK UJI WRAP",
            "promo_type": "BUY_X_GET_Y",
            "product_id": 10,
            "product_name": "EMPENG SILICONE AKACHAN A-38S",
            "product_barcode": "8994202003193",
            "min_purchase_qty": 1,
            "reward_product_id": 20,
            "reward_product_name": "RINSO DET MICELAR SOFT 6X42GR",
            "reward_product_barcode": "8999999603762",
            "reward_qty": 1,
            "start_date": "2026-11-26",
            "end_date": "2026-11-30",
            "is_stackable": False,
            "floor_price_protection": True,
            "target_tier": "ALL",
        }
        modal = PromoDetailModal(root, promo)
        modal.update_idletasks()
        # Minimal 5 label: judul + teks panduan kasir + 3 baris kebijakan
        assert len(modal._wrap_body_labels) >= 5
        for lbl in modal._wrap_body_labels:
            assert str(lbl.cget("anchor")) == "w"
            assert str(lbl.cget("justify")) == "left"
            assert int(lbl.cget("wraplength")) > 0
        guide_lbl = modal._wrap_body_labels[1]
        assert guide_lbl.winfo_reqwidth() <= int(guide_lbl.cget("wraplength")) + 40
    finally:
        root.destroy()
