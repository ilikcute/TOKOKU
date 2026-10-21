import ast
import glob
import os

def test_main_window_fixes():
    file_path = os.path.join(os.path.dirname(__file__), "..", "desktop", "main_window.py")
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 1. Pastikan kompilasi AST berhasil (valid Python syntax)
    tree = ast.parse(content, filename=file_path)
    assert tree is not None, "Gagal mengurai AST desktop/main_window.py"

    # 2. Finding 1: Reset is_standby_active pada _do_logout
    assert "self.is_standby_active = False" in content, "is_standby_active harus di-reset ke False pada _do_logout"

    # 3. Finding 2: Target method publik open_shift_dialog dan open_close_shift_dialog
    assert "open_shift_dialog" in content, "Harus menargetkan open_shift_dialog pada ShiftView"
    assert "open_close_shift_dialog" in content, "Harus menargetkan open_close_shift_dialog pada ShiftView"
    assert "_open_start_shift_dialog" not in content, "Method lama _open_start_shift_dialog tidak boleh ada"
    assert "_open_close_shift_dialog" not in content, "Method lama _open_close_shift_dialog tidak boleh ada"

    # 4. Finding 3: Penutupan jendela laporan standalone pada _do_logout
    assert "_open_report_windows" in content, "Jendela laporan standalone harus dibersihkan saat logout"

    # 5. Finding 4: Injeksi current_user independen pada open_standalone_report
    assert 'elif "current_user" in params' not in content, "Pengecekan current_user tidak boleh memakai elif"
    assert 'if "current_user" in params' in content, "Pengecekan current_user harus berupa if independen"

    # 6. Finding 5: Sinkronisasi refresh modul aktif pada _on_store_change
    assert "active_view.load_data(force=True)" in content or "active_view.load_data()" in content, "Harus me-refresh view aktif saat ganti store"

    # 7. Finding 6: Akses aman nama user pada logout modal
    assert "self.current_user['full_name']" not in content, "Tidak boleh mengakses full_name langsung dengan subscript"
    assert '.get("full_name")' in content, "Harus menggunakan .get('full_name') yang aman"

    # 8. Finding 7: Dead code sidebar lama dibersihkan
    assert "_on_btn_hover" not in content, "_on_btn_hover harus sudah dibersihkan"
    assert "_on_nav_btn_click" not in content, "_on_nav_btn_click harus sudah dibersihkan"
    assert "SIDEBAR_ORDER" not in content, "SIDEBAR_ORDER import harus sudah dibersihkan"

    # 9. Audit Styles: Tidak ada hardcoded hex di main_window.py
    import re
    hex_matches = re.findall(r'#[0-9a-fA-F]{6}\b', content)
    assert not hex_matches, f"Ditemukan hardcoded hex di main_window.py: {hex_matches}"

    print("Semua verifikasi invariant untuk desktop/main_window.py BERHASIL!")

def test_styles_and_spacing_invariants():
    base_dir = os.path.join(os.path.dirname(__file__), "..", "desktop", "views")
    
    # 1. supervisor_override_dialog uses desktop.spacing
    with open(os.path.join(base_dir, "supervisor_override_dialog.py"), "r", encoding="utf-8") as f:
        sup_content = f.read()
    assert "from desktop.spacing import" in sup_content
    assert "padx=SP_16, pady=SP_12" in sup_content

    # 2. receipt_dialog uses desktop.spacing
    with open(os.path.join(base_dir, "receipt_dialog.py"), "r", encoding="utf-8") as f:
        rec_content = f.read()
    assert "from desktop.spacing import" in rec_content
    assert "padx=SP_12, pady=SP_10" in rec_content

    # 3. log_viewer_dialog uses FONT_MONO_NAME instead of hardcoded 'Consolas'
    with open(os.path.join(base_dir, "log_viewer_dialog.py"), "r", encoding="utf-8") as f:
        log_content = f.read()
    assert '"Consolas"' not in log_content
    assert "FONT_MONO_NAME" in log_content

    # 4. report_tax_recap_view uses FONT_MONO instead of hardcoded 'Consolas'
    with open(os.path.join(base_dir, "report_tax_recap_view.py"), "r", encoding="utf-8") as f:
        tax_content = f.read()
    assert '"Consolas"' not in tax_content
    assert "FONT_MONO" in tax_content

    # 5. about_dialog AST check & dead code cleanup verification
    with open(os.path.join(base_dir, "about_dialog.py"), "r", encoding="utf-8") as f:
        about_content = f.read()
    about_tree = ast.parse(about_content)
    assert about_tree is not None
    assert "COLOR_BLUE" not in about_content
    assert "COLOR_GREEN" not in about_content
    assert "_open_shortcuts_dialog" in about_content
    assert "_open_log_viewer" in about_content
    assert "_open_log_folder" in about_content
    assert "Station Kasir" in about_content
    assert "Printer Struk Kasir" in about_content
    assert "Status Lisensi" in about_content

    # 6. Accounting views AST & key contract verification
    accounting_files = [
        "accounting_shared_view.py",
        "accounting_ap_view.py",
        "accounting_ar_view.py",
        "accounting_coa_view.py",
        "accounting_installment_modal.py",
        "accounting_journal_view.py",
        "accounting_opening_balance_modal.py"
    ]
    for fname in accounting_files:
        fpath = os.path.join(base_dir, fname)
        with open(fpath, "r", encoding="utf-8") as f:
            code = f.read()
        tree = ast.parse(code, filename=fname)
        assert tree is not None, f"Gagal mengurai AST untuk {fname}"

    # Invariant contracts
    with open(os.path.join(base_dir, "accounting_shared_view.py"), "r", encoding="utf-8") as f:
        shared_code = f.read()
    assert "EXPORT_CHUNK_SIZE = 500" in shared_code
    assert "_fetch_all_for_export" in shared_code
    assert "AccountingLedgerView" in shared_code
    assert "AccountingLedgerDetailModal" in shared_code

    with open(os.path.join(base_dir, "accounting_installment_modal.py"), "r", encoding="utf-8") as f:
        inst_code = f.read()
    assert "from desktop.thermal_printer import print_receipt_silent" not in inst_code
    assert "Decimal" not in inst_code

    with open(os.path.join(base_dir, "accounting_journal_view.py"), "r", encoding="utf-8") as f:
        journal_code = f.read()
    assert "AccountingJournalView" in journal_code
    assert "ManualJournalModal" in journal_code
    assert "lbl_cutoff_notice" in journal_code
    assert "tree_master" in journal_code
    assert "tree_detail" in journal_code

    # 7. activation_dialog AST & re-export verification
    with open(os.path.join(base_dir, "activation_dialog.py"), "r", encoding="utf-8") as f:
        act_code = f.read()
    act_tree = ast.parse(act_code)
    assert act_tree is not None
    assert "import socket" not in act_code
    assert "import subprocess" not in act_code
    assert "import hashlib" not in act_code
    assert "winreg" not in act_code
    assert "ActivationDialog" in act_code
    assert "check_license_status" in act_code
    assert "DEVELOPER_PHONE" in act_code

    # 8. backup_restore_dialog AST & structural invariant verification
    with open(os.path.join(base_dir, "backup_restore_dialog.py"), "r", encoding="utf-8") as f:
        br_code = f.read()
    br_tree = ast.parse(br_code)
    assert br_tree is not None
    assert "import subprocess" not in br_code
    assert "import sqlite3" not in br_code
    assert "import json" not in br_code
    assert "BackupRestoreDialog" in br_code
    assert "OperationLoadingModal" in br_code
    assert "verify_backup_checksum" in br_code
    assert "ent_backup_dest" in br_code
    assert "var_bk_mysql" in br_code
    assert "var_bk_sqlite" in br_code
    assert "var_bk_verify" in br_code
    assert "tree_history" in br_code
    assert "ent_restore_file" in br_code
    assert "btn_run_restore" in br_code
    assert "_inspect_restore_file" in br_code
    assert "_do_restore_with_rbac" in br_code
    assert "cb_frequency" in br_code
    assert "cb_time" in br_code
    assert "var_sch_enabled" in br_code
    assert "var_sch_ret_enabled" in br_code
    assert "close_modal" in br_code

    # 9. Verify all views compile and parse via AST without syntax errors
    views_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "desktop", "views")
    for view_file in glob.glob(os.path.join(views_dir, "*.py")):
        with open(view_file, "r", encoding="utf-8") as f:
            v_code = f.read()
        v_tree = ast.parse(v_code)
    # 10. Verify all widgets compile and parse via AST without syntax errors
    widgets_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "desktop", "widgets")
    for widget_file in glob.glob(os.path.join(widgets_dir, "*.py")):
        with open(widget_file, "r", encoding="utf-8") as f:
            w_code = f.read()
        w_tree = ast.parse(w_code)
    # 11. Verify all desktop root files compile and parse via AST without syntax errors
    desktop_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "desktop")
    for desktop_file in glob.glob(os.path.join(desktop_dir, "*.py")):
        with open(desktop_file, "r", encoding="utf-8") as f:
            d_code = f.read()
        d_tree = ast.parse(d_code)
        assert d_tree is not None, f"Failed to parse AST for {desktop_file}"

    print("Semua verifikasi invariant untuk desktop modules, styles, views, dan widgets BERHASIL!")

if __name__ == "__main__":
    test_main_window_fixes()
    test_styles_and_spacing_invariants()




