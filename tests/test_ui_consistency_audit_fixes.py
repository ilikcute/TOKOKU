"""
Regression tests for TOKOKU UI consistency audit fixes across shared desktop components and views.
"""
import pathlib
import re
import tkinter as tk
from unittest.mock import MagicMock, patch

import customtkinter as ctk
import pytest

from desktop import styles as desktop_styles
from desktop.design_system import DSFilterEntry, ds_filter_combobox
from desktop.styles import apply_ttk_theme
from desktop.views.button_helper import BUTTON_VARIANTS
from desktop.views.pagination_helper import TablePaginator
from desktop.views.searchable_select import SearchableSelect


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
        root.withdraw()
        yield root
        try:
            root.destroy()
        except Exception:
            pass
    except tk.TclError as exc:
        pytest.skip(f"Tkinter display not available: {exc}")


def test_customtkinter_locked_to_light_mode(tk_root):
    assert desktop_styles.ctk.get_appearance_mode().lower() == "light"
    apply_ttk_theme(tk_root, "cosmo")
    assert ctk.get_appearance_mode().lower() == "light"


def test_outline_button_variants_render_solid_border():
    for variant_name in ("outline", "outline_primary", "outline_danger"):
        cfg = BUTTON_VARIANTS[variant_name]
        assert cfg["relief"] == "solid"
        assert cfg["bd"] >= 1
        assert cfg["highlightthickness"] >= 1


def test_ds_filter_entry_state_tvar_and_password_masking(tk_root):
    # 1. state & CTk-compat color cget for ttk.Entry
    ent_disabled = DSFilterEntry(tk_root, placeholder="Kode...")
    ent_disabled.configure(state="disabled")
    assert ent_disabled.cget("state") == "disabled"
    assert ent_disabled.cget("fg_color") == desktop_styles.BG_INPUT_DISABLED
    ent_normal = DSFilterEntry(tk_root, placeholder="Biasa...")
    assert ent_normal.cget("fg_color") == desktop_styles.BG_INPUT_FIELD

    # 2. StringVar placeholder isolation
    svar = tk.StringVar(value="")
    ent_var = DSFilterEntry(tk_root, placeholder="Rp 0", textvariable=svar)
    assert svar.get() == ""
    assert ent_var.get() == ""

    # 3. Password mask stays unmasked for placeholder and masks actual input
    ent_pwd = DSFilterEntry(tk_root, placeholder="Masukkan password...", show="•")
    assert str(ent_pwd.cget("show")) == ""
    assert ent_pwd.get() == ""
    ent_pwd.insert(0, "rahasia")
    assert str(ent_pwd.cget("show")) == "•"
    assert ent_pwd.get() == "rahasia"
    ent_pwd.delete(0, "end")
    assert str(ent_pwd.cget("show")) == ""
    assert ent_pwd.get() == ""


def test_ds_filter_combobox_normalizes_pixel_widths(tk_root):
    cb_wide = ds_filter_combobox(tk_root, values=["Semua"], width=130)
    cb_ultra = ds_filter_combobox(tk_root, values=["Semua"], width=165)
    assert int(cb_wide.cget("width")) <= 20
    assert int(cb_ultra.cget("width")) <= 22


def test_searchable_select_and_paginator_layout(tk_root):
    sel = SearchableSelect(tk_root, items=[{"id": 1, "name": "Item A"}], display_fn=lambda x: x["name"])
    assert str(sel.container.cget("relief")) == "flat"
    assert int(sel.container.cget("bd")) == 0

    pager = TablePaginator(tk_root, lambda: None, page_size=25, compact=True)
    pack_info = pager.lbl_info.pack_info()
    assert str(pack_info.get("fill")) == "x"
    assert str(pack_info.get("expand")) in ("1", "True", "true")


def test_lazy_registry_sets_inventory_non_compact(tk_root):
    from desktop.navigation_registry import LazyViewRegistry

    with patch("desktop.views.inventory_view.api_client") as mock_api, \
         patch("desktop.views.inventory_view.run_in_background", side_effect=lambda fn, on_done=None, on_error=None, root=None: on_done(fn()) if on_done else None):
        mock_api.get_products.return_value = {"items": [], "total": 0}
        mock_api.get_categories.return_value = []
        mock_api.get_racks.return_value = []
        app = MagicMock()
        app.active_view_key = None
        reg = LazyViewRegistry(tk_root, app)
        view = reg["inventory"]
        assert view.compact is False
        assert view.paginator.compact is False


def test_backoffice_views_free_of_ctk_combo_and_low_contrast_headers():
    views_dir = pathlib.Path(__file__).resolve().parents[1] / "desktop" / "views"
    non_kiosk_ctk_entries = []
    ctk_combos = []
    bad_headers = []

    allowed_ctk_entry_files = {"pos_view.py", "attendance_view.py"}  # ent_scan kiosk scanner bar
    modal_header_files = {
        "procurement_pr_view.py",
        "procurement_po_view.py",
        "procurement_gr_view.py",
        "procurement_return_view.py",
        "barcode_print_view.py",
        "accounting_installment_modal.py",
    }

    for py_file in sorted(views_dir.glob("*.py")):
        src = py_file.read_text(encoding="utf-8")
        if "ctk.CTkComboBox(" in src:
            ctk_combos.append(py_file.name)
        if py_file.name not in allowed_ctk_entry_files and "ctk.CTkEntry(" in src:
            non_kiosk_ctk_entries.append(py_file.name)
        elif py_file.name == "attendance_view.py":
            # Only self.ent_scan is allowed to use CTkEntry in attendance_view
            cnt = len(re.findall(r"ctk\.CTkEntry\(", src))
            if cnt > 1:
                non_kiosk_ctk_entries.append(f"attendance_view.py({cnt})")
        if py_file.name in modal_header_files:
            if "fg=TEXT_SKY_ACCENT, bg=BG_MODAL_HEADER" in src or "fg=COLOR_CYAN, bg=BG_MODAL_HEADER" in src:
                bad_headers.append(py_file.name)

    assert not ctk_combos, f"Unexpected CTkComboBox remaining: {ctk_combos}"
    assert not non_kiosk_ctk_entries, f"Unexpected non-kiosk CTkEntry remaining: {non_kiosk_ctk_entries}"
    assert not bad_headers, f"Low-contrast modal headers remaining: {bad_headers}"


def test_tampilkan_button_geometry_no_clipping_and_uniform_height(tk_root):
    from desktop.design_system import ds_filter_button, make_toolbar_button, pack_filter_control
    from desktop.styles import INPUT_HEIGHT_MD, scale_dpi
    from desktop.views.button_helper import create_btn_primary, create_btn_secondary

    frame = tk.Frame(tk_root)
    frame.pack()

    b_pack_sec = pack_filter_control(frame, ds_filter_button, text="Tampilkan", style="secondary")
    b_pack_pri = pack_filter_control(frame, ds_filter_button, text="Tampilkan", style="primary")
    b_tb_sec = make_toolbar_button(frame, create_btn_secondary, text="Tampilkan", size="md")
    b_tb_pri = make_toolbar_button(frame, create_btn_primary, text="Tampilkan", size="md")

    expected_h = scale_dpi(INPUT_HEIGHT_MD)
    for name, btn in (
        ("pack_sec", b_pack_sec),
        ("pack_pri", b_pack_pri),
        ("tb_sec", b_tb_sec),
        ("tb_pri", b_tb_pri),
    ):
        target = btn._geom_target()
        eff = target or btn
        holder = eff.master
        border_extra = 2 if (target is not None and target is not btn) else 0
        holder_w = int(holder.cget("width"))
        assert holder_w >= btn.winfo_reqwidth() + border_extra, (
            f"{name} clipped: holder_w={holder_w} < req={btn.winfo_reqwidth()} + {border_extra}"
        )
        assert holder.winfo_reqheight() == expected_h, (
            f"{name} height={holder.winfo_reqheight()} != {expected_h}"
        )

    assert int((b_pack_sec._geom_target() or b_pack_sec).master.cget("width")) == int(
        (b_tb_sec._geom_target() or b_tb_sec).master.cget("width")
    )
    assert int(b_pack_pri.master.cget("width")) == int(b_tb_pri.master.cget("width"))


def test_tampilkan_button_variant_consistency_across_views():
    views_dir = pathlib.Path(__file__).resolve().parents[1] / "desktop" / "views"
    secondary_views = {
        "accounting_journal_view.py": r'ds_filter_button,\s*text="Tampilkan",\s*style="secondary"',
        "accounting_shared_view.py": r'ds_filter_button,\s*text="Tampilkan",\s*style="secondary"',
        "attendance_view.py": r'ds_filter_button,\s*text="Tampilkan",\s*style="secondary"',
        "employee_leave_view.py": r'ds_filter_button,\s*text="Tampilkan"(?!.*style="primary")',
        "employee_schedule_view.py": r'ds_filter_button,\s*text="Tampilkan",\s*style="secondary"',
        "shift_view.py": r'create_btn_secondary,\s*text="Tampilkan"',
    }
    primary_report_views = [
        "report_attendance_view.py",
        "report_cart_void_view.py",
        "report_cashier_audit_view.py",
        "report_movement_summary_view.py",
        "report_owner_insights_view.py",
        "report_product_abc_view.py",
        "report_promo_usage_view.py",
        "report_purchase_bpb_view.py",
        "report_purchase_return_view.py",
        "report_sales_return_view.py",
        "report_sales_view.py",
        "report_stock_card_view.py",
        "report_tax_recap_view.py",
    ]
    for fname, pattern in secondary_views.items():
        src = (views_dir / fname).read_text(encoding="utf-8")
        assert re.search(pattern, src), f"{fname} missing secondary Tampilkan pattern: {pattern}"
    for fname in primary_report_views:
        src = (views_dir / fname).read_text(encoding="utf-8")
        assert re.search(r'create_btn_primary,\s*text="Tampilkan"', src), (
            f"{fname} must use create_btn_primary for Tampilkan"
        )
