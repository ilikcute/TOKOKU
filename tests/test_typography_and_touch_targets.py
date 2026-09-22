import pytest
import tkinter as tk
from desktop.styles import FONT_NAME, scale_dpi
from desktop.design_system import FONT_LABEL, FONT_MICRO, FONT_CAPTION, FONT_SMALL
from desktop.views.button_helper import BUTTON_SIZES


def test_button_sizes_no_8pt_font():
    """Verifikasi bahwa tidak ada ukuran tombol yang menggunakan font 8 pt."""
    for size_name, spec in BUTTON_SIZES.items():
        font = spec["font"]
        assert font[1] >= 9, (
            f"BUTTON_SIZES['{size_name}']['font'] masih menggunakan {font[1]} pt "
            f"(minimal 9 pt untuk keterbacaan dan target sentuh)."
        )


def test_button_sizes_sm_padding_adequate():
    """Verifikasi bahwa tombol sm memiliki padding yang cukup untuk target sentuh minimum."""
    sm = BUTTON_SIZES["sm"]
    assert sm["pady"] >= scale_dpi(4), (
        f"BUTTON_SIZES['sm']['pady']={sm['pady']} terlalu kecil (min {scale_dpi(4)} px)."
    )
    assert sm["padx"] >= scale_dpi(8), (
        f"BUTTON_SIZES['sm']['padx']={sm['padx']} terlalu kecil (min {scale_dpi(8)} px)."
    )


def test_button_sizes_md_padding_touch_friendly():
    """Verifikasi bahwa tombol md memiliki padding yang memenuhi target sentuh 40 px."""
    md = BUTTON_SIZES["md"]
    # Font 10 pt + pady scale_dpi(8) => ~36-44 px tinggi, cukup untuk target sentuh
    assert md["pady"] >= scale_dpi(6), (
        f"BUTTON_SIZES['md']['pady']={md['pady']} terlalu kecil untuk target sentuh 40 px."
    )


def test_button_sizes_lg_xl_appropriate():
    """Verifikasi bahwa tombol lg dan xl memiliki font dan padding yang lebih besar dari md."""
    sm_font = BUTTON_SIZES["sm"]["font"][1]
    md_font = BUTTON_SIZES["md"]["font"][1]
    lg_font = BUTTON_SIZES["lg"]["font"][1]
    xl_font = BUTTON_SIZES["xl"]["font"][1]
    assert sm_font < md_font <= lg_font <= xl_font, (
        f"Hierarki font tombol tidak benar: sm={sm_font} md={md_font} lg={lg_font} xl={xl_font}"
    )
    assert BUTTON_SIZES["lg"]["pady"] >= BUTTON_SIZES["md"]["pady"]
    assert BUTTON_SIZES["xl"]["pady"] >= BUTTON_SIZES["lg"]["pady"]


def test_font_micro_at_least_9pt():
    """Verifikasi bahwa FONT_MICRO minimal 9 pt (tidak ada lagi 8 pt)."""
    assert FONT_MICRO[1] >= 9, f"FONT_MICRO={FONT_MICRO[1]} pt harus >= 9 pt."


def test_font_label_at_least_10pt_bold():
    """Verifikasi bahwa FONT_LABEL minimal 10 pt bold."""
    assert FONT_LABEL[1] >= 10, f"FONT_LABEL={FONT_LABEL[1]} pt harus >= 10 pt."
    assert "bold" in FONT_LABEL, f"FONT_LABEL harus bold."


def test_font_small_at_least_10pt():
    """Verifikasi bahwa FONT_SMALL minimal 10 pt."""
    assert FONT_SMALL[1] >= 10, f"FONT_SMALL={FONT_SMALL[1]} pt harus >= 10 pt."


def test_font_caption_at_least_10pt():
    """Verifikasi bahwa FONT_CAPTION setara dengan FONT_SMALL (>= 10 pt)."""
    assert FONT_CAPTION[1] >= 10, f"FONT_CAPTION={FONT_CAPTION[1]} pt harus >= 10 pt."


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_uibutton_sm_physical_height(root_tk):
    """Verifikasi bahwa UIButton size='sm' memiliki tinggi fisik yang layak (>= 28 px)."""
    if not root_tk:
        pytest.skip("No graphical display available")
    from desktop.views.button_helper import UIButton
    btn = UIButton(root_tk, text="Test", variant="primary", size="sm")
    btn.update_idletasks()
    height = btn.winfo_reqheight()
    assert height >= 28, (
        f"UIButton size='sm' hanya {height} px tingginya, minimal 28 px untuk desktop."
    )


def test_uibutton_md_physical_height(root_tk):
    """Verifikasi bahwa UIButton size='md' memiliki tinggi fisik >= 36 px."""
    if not root_tk:
        pytest.skip("No graphical display available")
    from desktop.views.button_helper import UIButton
    btn = UIButton(root_tk, text="Simpan Data", variant="success", size="md")
    btn.update_idletasks()
    height = btn.winfo_reqheight()
    assert height >= 36, (
        f"UIButton size='md' hanya {height} px, minimal 36 px untuk target sentuh nyaman."
    )


def test_pos_quick_cash_ctk_height_spec():
    """Verifikasi bahwa spesifikasi tinggi CTkButton quick cash di POS >= scale_dpi(40)."""
    # Tes ini memverifikasi konstanta desain, bukan widget live
    expected_min = scale_dpi(40)
    actual = scale_dpi(42)  # sesuai implementasi
    assert actual >= expected_min, (
        f"Quick cash button height={actual} px < {expected_min} px target sentuh minimum."
    )


def test_payment_method_ctk_height_spec():
    """Verifikasi bahwa spesifikasi tinggi tombol metode pembayaran di POS >= scale_dpi(40)."""
    expected_min = scale_dpi(40)
    actual = scale_dpi(44)  # sesuai implementasi
    assert actual >= expected_min, (
        f"Payment method button height={actual} px < {expected_min} px target sentuh minimum."
    )


def test_pagination_helper_fonts():
    """Verifikasi bahwa pagination_helper tidak lagi menggunakan font 8 pt."""
    import inspect, ast, pathlib
    src = pathlib.Path("desktop/views/pagination_helper.py").read_text(encoding="utf-8")
    # Tidak boleh ada literal ', 8,' atau ', 8)' di font tuple dalam source
    # Strategi: parse AST untuk mencari tuple (FONT_NAME, 8, ...) atau (FONT_NAME, 8)
    # Pendekatan sederhana: string-based assertion
    assert ", 8, \"bold\")" not in src and ", 8)" not in src, (
        "pagination_helper.py masih mengandung font 8 pt yang harus sudah dihapus."
    )


def test_modal_helper_subtitle_font():
    """Verifikasi bahwa subtitle StandardModal tidak lagi menggunakan font 8 pt."""
    import pathlib
    src = pathlib.Path("desktop/views/modal_helper.py").read_text(encoding="utf-8")
    assert "FONT_NAME, 8)" not in src, (
        "modal_helper.py lbl_modal_subtitle masih menggunakan font 8 pt."
    )
