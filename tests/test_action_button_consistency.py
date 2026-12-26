import pytest
import tkinter as tk
from unittest.mock import MagicMock

from desktop.views.button_helper import (
    ACTION_ICON_SAVE, ACTION_ICON_CANCEL, ACTION_ICON_DELETE, ACTION_ICON_ADD,
    ACTION_ICON_EDIT, ACTION_ICON_REFRESH, ACTION_ICON_PRINT, ACTION_ICON_EXPORT,
    ACTION_ICON_SEARCH, ACTION_ICON_CLOSE,
    format_action_text,
    create_btn_save, create_btn_cancel, create_btn_delete, create_btn_add,
    create_btn_edit, create_btn_refresh, create_btn_print, create_btn_export,
    create_btn_search, create_btn_close, UIButton
)


@pytest.fixture(scope="module")
def root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except Exception:
        yield None


def test_action_icon_constants():
    """Memastikan seluruh konstanta ikon aksi terdefinisi sesuai standar UI TOKOKU bersih tanpa emoji."""
    assert ACTION_ICON_SAVE == ""
    assert ACTION_ICON_CANCEL == ""
    assert ACTION_ICON_DELETE == ""
    assert ACTION_ICON_ADD == ""
    assert ACTION_ICON_EDIT == ""
    assert ACTION_ICON_REFRESH == ""
    assert ACTION_ICON_PRINT == ""
    assert ACTION_ICON_EXPORT == ""
    assert ACTION_ICON_SEARCH == ""
    assert ACTION_ICON_CLOSE == ""


def test_format_action_text_cleaning_and_prefixing():
    """Menguji pembersihan ikon lama dan otomatisasi prefix kata kerja standar bersih."""
    # Simpan
    assert format_action_text(ACTION_ICON_SAVE, "Simpan", "Simpan") == "Simpan"
    assert format_action_text(ACTION_ICON_SAVE, "✓ Simpan Produk", "Simpan") == "Simpan Produk"
    assert format_action_text(ACTION_ICON_SAVE, "💾 Simpan Perubahan", "Simpan") == "Simpan Perubahan"
    assert format_action_text(ACTION_ICON_SAVE, "Produk", "Simpan") == "Simpan Produk"
    assert format_action_text(ACTION_ICON_SAVE, "Simpan Penerimaan (BPB)", "Simpan") == "Simpan Penerimaan (BPB)"
    assert format_action_text(ACTION_ICON_SAVE, "Simpan Hasil Opname", "Simpan") == "Simpan Hasil Opname"

    # Batal
    assert format_action_text(ACTION_ICON_CANCEL, "Batal", "Batal") == "Batal"
    assert format_action_text(ACTION_ICON_CANCEL, "❌ Batal", "Batal") == "Batal"
    assert format_action_text(ACTION_ICON_CANCEL, "✗ Batal Pilihan", "Batal") == "Batal Pilihan"
    assert format_action_text(ACTION_ICON_CANCEL, "✕ Batal [Esc]", "Batal") == "Batal [Esc]"
    assert format_action_text(ACTION_ICON_CANCEL, "Batal [Esc]", "Batal") == "Batal [Esc]"
    assert format_action_text(ACTION_ICON_CANCEL, "Tutup [Esc]", "") == "Tutup [Esc]"

    # Tambah
    assert format_action_text(ACTION_ICON_ADD, "+ Tambah Satuan", "Tambah") == "Tambah Satuan"
    assert format_action_text(ACTION_ICON_ADD, "➕ Tambah Produk", "Tambah") == "Tambah Produk"
    assert format_action_text(ACTION_ICON_ADD, "Satuan", "Tambah") == "Tambah Satuan"

    # Hapus
    assert format_action_text(ACTION_ICON_DELETE, "Hapus Pengguna", "Hapus") == "Hapus Pengguna"
    assert format_action_text(ACTION_ICON_DELETE, "🗑️ Hapus", "Hapus") == "Hapus"


def test_create_btn_save_factory(root_tk):
    """Menguji helper create_btn_save menghasilkan teks bersih Simpan dan variant primary."""
    if not root_tk:
        pytest.skip("No graphical display available")

    # Tanpa teks argumen
    btn1 = create_btn_save(root_tk)
    assert btn1.cget("text") == "Simpan"
    assert btn1.variant_name == "primary"

    # Teks dengan kata kunci obyek
    btn2 = create_btn_save(root_tk, text="Pelanggan")
    assert btn2.cget("text") == "Simpan Pelanggan"

    # Teks warisan lama dengan centang '✓'
    btn3 = create_btn_save(root_tk, text="✓ Simpan Produk")
    assert btn3.cget("text") == "Simpan Produk"

    btn1.destroy()
    btn2.destroy()
    btn3.destroy()


def test_create_btn_cancel_factory(root_tk):
    """Menguji helper create_btn_cancel menghasilkan teks bersih Batal dan variant secondary."""
    if not root_tk:
        pytest.skip("No graphical display available")

    btn1 = create_btn_cancel(root_tk)
    assert btn1.cget("text") == "Batal"
    assert btn1.variant_name == "secondary"

    # Warisan lama dengan silang merah '❌'
    btn2 = create_btn_cancel(root_tk, text="❌ Batal")
    assert btn2.cget("text") == "Batal"

    # Modal dialog cancel dengan shortcut Esc
    btn3 = create_btn_cancel(root_tk, text="Batal [Esc]")
    assert btn3.cget("text") == "Batal [Esc]"

    btn1.destroy()
    btn2.destroy()
    btn3.destroy()


def test_create_btn_delete_and_add_factories(root_tk):
    """Menguji helper create_btn_delete dan create_btn_add."""
    if not root_tk:
        pytest.skip("No graphical display available")

    btn_del = create_btn_delete(root_tk, text="Hapus Kategori")
    assert btn_del.cget("text") == "Hapus Kategori"
    assert btn_del.variant_name == "danger"

    btn_add = create_btn_add(root_tk, text="+ Tambah Kategori")
    assert btn_add.cget("text") == "Tambah Kategori"
    assert btn_add.variant_name == "primary"

    btn_del.destroy()
    btn_add.destroy()


def test_uibutton_disabled_state_styling_consistency(root_tk):
    """Menguji penanganan state disabled dan normal pada UIButton mencegah teks coklat default Windows."""
    if not root_tk:
        pytest.skip("No graphical display available")

    from desktop.views.button_helper import (
        UIButton, create_tab_button, set_tab_button_state,
        TAB_ACTIVE_BG, TAB_ACTIVE_FG, TAB_INACTIVE_BG, TAB_INACTIVE_FG
    )

    btn = UIButton(root_tk, text="Detail PO", variant="primary")
    # Default normal state
    assert btn.cget("state") == "normal"
    assert btn.cget("bg") == "#0369a1"
    assert btn.cget("fg") == "#ffffff"

    # Set disabled
    btn.configure(state="disabled")
    assert btn.cget("state") == "disabled"
    assert btn.cget("bg") == "#e2e8f0"
    assert btn.cget("disabledforeground") == "#6b7280"

    # Set normal again
    btn.configure(state="normal")
    assert btn.cget("state") == "normal"
    assert btn.cget("bg") == "#0369a1"
    assert btn.cget("fg") == "#ffffff"

    # Test Tab Button
    tab_btn = create_tab_button(root_tk, "Tab Eksekusi", is_active=True)
    assert tab_btn.cget("bg") == TAB_ACTIVE_BG
    assert tab_btn.cget("fg") == TAB_ACTIVE_FG

    set_tab_button_state(tab_btn, is_active=False)
    assert tab_btn.cget("bg") == TAB_INACTIVE_BG
    assert tab_btn.cget("fg") == TAB_INACTIVE_FG

    btn.destroy()
    tab_btn.destroy()

