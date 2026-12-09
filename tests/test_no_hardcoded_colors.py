import io
import re
import tokenize
from pathlib import Path

# Direktori target
REPO_ROOT = Path(__file__).resolve().parent.parent
VIEWS_DIR = REPO_ROOT / "desktop" / "views"

# Regex mendeteksi string literal warna hex seperti "#dc2626", '#f0fdf4', '#fff'
HEX_COLOR_PATTERN = re.compile(r'^[rRuUfF]*["\']#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})["\']$')


def test_desktop_views_no_hardcoded_hex_colors():
    """
    MEMASTIKAN TIDAK ADA WARNA HARDCODE HEX DI DESKTOP/VIEWS
    Semua warna UI wajib menggunakan Semantic Design Tokens terpusat dari desktop.styles
    (seperti COLOR_DANGER, BG_SUCCESS, BG_WARNING, BORDER_DEFAULT, dll)
    agar tema konsisten dan mematuhi rasio kontras WCAG AA/AAA.
    """
    assert VIEWS_DIR.is_dir(), f"Folder views tidak ditemukan: {VIEWS_DIR}"

    violations = []

    for file_path in VIEWS_DIR.glob("**/*.py"):
        rel_path = file_path.relative_to(REPO_ROOT)
        src = file_path.read_text(encoding="utf-8-sig")
        lines = src.splitlines()

        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type != tokenize.STRING:
                continue
            # Abaikan triple-quoted docstrings & template cetak HTML
            if tok.string.lstrip("rRuUfFbB").startswith(('"""', "'''")):
                continue
            if HEX_COLOR_PATTERN.fullmatch(tok.string):
                line_no = tok.start[0]
                line_txt = lines[line_no - 1].strip() if 0 < line_no <= len(lines) else tok.string
                violations.append(
                    f"{rel_path}:{line_no} -> Ditemukan hardcode {tok.string} di baris:\n  {line_txt}"
                )

    error_msg = (
        f"\n[LINT FAILURE] Ditemukan {len(violations)} pelanggaran warna hardcode di desktop/views/!\n"
        "Seluruh warna tampilan UI harus diimpor dari desktop.styles (misal: COLOR_DANGER, BG_SUCCESS, BORDER_DEFAULT).\n"
        "Daftar pelanggaran:\n" + "\n".join(violations)
    )
    assert not violations, error_msg


def test_styles_exported_tokens_are_valid():
    """
    Memastikan konstanta design token di desktop.styles terdefinisi dengan format hex yang valid.
    """
    import desktop.styles as styles

    # Daftar token kunci yang harus tersedia dan valid
    key_tokens = [
        "COLOR_DANGER", "COLOR_SUCCESS", "COLOR_WARNING", "COLOR_BLUE",
        "BG_SUCCESS", "BG_WARNING", "BG_ERROR", "BG_INFO",
        "BG_MODAL_CANVAS", "BG_MODAL_CARD", "BG_MODAL_HEADER",
        "BORDER_DEFAULT", "BORDER_FOCUS", "BORDER_ERROR",
        "TEXT_PRIMARY", "TEXT_SECONDARY", "TEXT_MUTED", "TEXT_ON_DARK",
        "BG_SIDEBAR_HOVER", "TEXT_TEAL_LIGHT", "BORDER_TEAL_ACCENT",
        "COLOR_TEAL_DARK", "COLOR_TEAL_DEEPEST", "COLOR_CYAN_ACCENT",
        "COLOR_SKY_DARK", "PRINT_LABEL_OUTLINE"
    ]

    for token_name in key_tokens:
        assert hasattr(styles, token_name), f"Token '{token_name}' belum didefinisikan di desktop.styles"
        val = getattr(styles, token_name)
        assert isinstance(val, str), f"Token '{token_name}' harus berupa string hex, dapat: {type(val)}"
        assert re.match(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", val), (
            f"Token '{token_name}' bernilai hex tidak valid: {val}"
        )


def test_views_import_semantic_tokens():
    """
    Memastikan file-file view utama mengimpor token dari desktop.styles.
    """
    from desktop.views import pos_view
    from desktop.views import master_promo_view
    from desktop.views import payment_dialog
    from desktop.views import button_helper

    assert hasattr(pos_view, "BG_SUCCESS"), "pos_view harus mengimpor BG_SUCCESS dari styles"
    assert hasattr(master_promo_view, "COLOR_DANGER"), "master_promo_view harus mengimpor COLOR_DANGER dari styles"
    assert hasattr(master_promo_view, "BG_WARNING"), "master_promo_view harus mengimpor BG_WARNING dari styles"
    assert hasattr(payment_dialog, "COLOR_AMBER"), "payment_dialog harus mengimpor COLOR_AMBER dari styles"
    assert hasattr(button_helper, "COLOR_TEAL_DARK"), "button_helper harus mengimpor COLOR_TEAL_DARK dari styles"
