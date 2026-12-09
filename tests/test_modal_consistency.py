"""Static & contract guards ensuring modal dialogs follow one unified Design System."""

import ast
import glob
import os
import re

VIEWS_DIR = os.path.join("desktop", "views")


def _iter_view_sources():
    for path in sorted(glob.glob(os.path.join(VIEWS_DIR, "*.py"))):
        with open(path, encoding="utf-8") as fh:
            yield os.path.basename(path), fh.read()


def test_no_ctk_scrollable_frame_or_legacy_tk_scrollbar_in_views():
    ctk_scroll_hits = []
    legacy_scroll_hits = []
    for fname, src in _iter_view_sources():
        if "CTkScrollableFrame" in src:
            ctk_scroll_hits.append(fname)
        if re.search(r"(?<!t)tk\.Scrollbar\(", src):
            legacy_scroll_hits.append(fname)
    assert not ctk_scroll_hits, f"Gunakan ScrollableCardFrame (ttk.Scrollbar), bukan CTkScrollableFrame: {ctk_scroll_hits}"
    assert not legacy_scroll_hits, f"Gunakan ttk.Scrollbar, bukan tk.Scrollbar klasik: {legacy_scroll_hits}"


def test_modals_do_not_mix_ctk_entry_label_or_nested_card_frames():
    bad_widgets = []
    double_cards = []
    leaking_wheel = []

    for fname, src in _iter_view_sources():
        tree = ast.parse(src, filename=fname)
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or node.name == "StandardModal":
                continue
            bases = [ast.unparse(b) for b in node.bases]
            if not any(b in ("StandardModal", "tk.Toplevel") or "StandardModal" in b or "Toplevel" in b for b in bases):
                continue
            cls_src = ast.get_source_segment(src, node) or ""
            if "CTkEntry" in cls_src or "CTkLabel" in cls_src:
                bad_widgets.append(f"{fname}:{node.name}")
            if re.search(r"ctk\.CTkFrame\(\s*(?:self\.card(?:_container)?|f_card)\b", cls_src):
                double_cards.append(f"{fname}:{node.name}")
            if re.search(r"bind_all\([^\n]*MouseWheel", cls_src) and "Destroy" not in cls_src and "def destroy" not in cls_src:
                leaking_wheel.append(f"{fname}:{node.name}")

    assert not bad_widgets, f"Modal tidak boleh mencampur CTkEntry/CTkLabel: {bad_widgets}"
    assert not double_cards, f"StandardModal tidak boleh menumpuk CTkFrame ganda di card_container: {double_cards}"
    assert not leaking_wheel, f"Modal dengan bind_all(<MouseWheel>) wajib unbind saat destroy: {leaking_wheel}"


def test_menu_i_and_migrated_modals_inherit_standard_modal():
    from desktop.views.modal_helper import StandardModal
    from desktop.views.store_profile_dialog import StoreProfileDialog
    from desktop.views.receipt_template_dialog import ReceiptTemplateDialog
    from desktop.views.station_config_dialog import StationConfigDialog
    from desktop.views.rbac_dialog import RBACDialog
    from desktop.views.telegram_config_dialog import TelegramConfigDialog
    from desktop.views.database_config_dialog import DatabaseConfigDialog
    from desktop.views.backup_restore_dialog import BackupRestoreDialog
    from desktop.views.database_reset_dialog import DatabaseResetDialog
    from desktop.views.accounting_coa_view import AccountFormModal
    from desktop.views.accounting_fixed_asset_view import DepreciationPostingModal
    from desktop.views.accounting_journal_view import ManualJournalModal
    from desktop.views.accounting_installment_modal import InstallmentPaymentModal
    from desktop.views.accounting_shared_view import AccountingLedgerDetailModal
    from desktop.views.pos_view import ProductSearchModal, ChangeReturnModal, PromoDetailModal
    from desktop.views.report_sales_view import SalesDetailModal
    from desktop.views.report_sales_return_view import SalesReturnDetailModal
    from desktop.views.report_purchase_bpb_view import BPBDetailModal
    from desktop.views.report_purchase_return_view import PurchaseReturnDetailModal
    from desktop.views.report_tax_recap_view import TaxInvoiceStandardModal
    from desktop.views.report_attendance_view import AttendanceDetailModal
    from desktop.views.supervisor_override_dialog import SupervisorOverrideDialog

    for cls in (
        StoreProfileDialog, ReceiptTemplateDialog, StationConfigDialog, RBACDialog,
        TelegramConfigDialog, DatabaseConfigDialog, BackupRestoreDialog, DatabaseResetDialog,
        AccountFormModal, DepreciationPostingModal, ManualJournalModal,
        InstallmentPaymentModal, AccountingLedgerDetailModal,
        ProductSearchModal, ChangeReturnModal, PromoDetailModal,
        SalesDetailModal, SalesReturnDetailModal, BPBDetailModal, PurchaseReturnDetailModal,
        TaxInvoiceStandardModal, AttendanceDetailModal, SupervisorOverrideDialog,
    ):
        assert issubclass(cls, StandardModal), f"{cls.__name__} harus mewarisi StandardModal"


def test_menu_i_modals_all_provide_subtitle():
    menu_i_files = [
        "store_profile_dialog.py",
        "receipt_template_dialog.py",
        "station_config_dialog.py",
        "rbac_dialog.py",
        "telegram_config_dialog.py",
        "database_config_dialog.py",
        "backup_restore_dialog.py",
        "database_reset_dialog.py",
    ]
    for fname in menu_i_files:
        src = open(os.path.join(VIEWS_DIR, fname), encoding="utf-8").read()
        assert "subtitle=" in src, f"Modal Menu I ({fname}) wajib memiliki subtitle agar tinggi header seragam"
