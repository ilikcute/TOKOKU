import threading
import time
import tkinter as tk
from unittest.mock import MagicMock, patch

import customtkinter as ctk
import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.auth import create_access_token, get_current_user
from app.database import Base, _create_sqlite_engine
from app.models import DebtStatusEnum, Role, User, AccountsReceivable
from desktop.views.backup_restore_dialog import BackupRestoreDialog
from desktop.views.master_category_view import MasterCategoryView
from desktop.views.master_product_view import MasterProductView
from desktop.views.modal_helper import StandardModal
from desktop.views.report_sales_view import SalesDetailModal


@pytest.fixture(scope="module")
def tk_root():
    try:
        root = ctk.CTk()
        root.withdraw()
        yield root
        try:
            root.destroy()
        except Exception:
            pass
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")


def _walk_widgets(root):
    stack = [root]
    out = []
    while stack:
        w = stack.pop(0)
        out.append(w)
        try:
            stack.extend(w.winfo_children())
        except Exception:
            pass
    return out


def _run_bg_in_real_thread(errors, calls):
    """Execute task_fn on a real worker thread without mainloop to surface any Tk thread violations."""
    def _runner(task_fn, on_done=None, on_error=None, root=None, on_complete=None):
        done_cb = on_done or on_complete

        def _t():
            try:
                res = task_fn()
                calls.append(("done", res, done_cb))
            except Exception as exc:
                errors.append(exc)
                calls.append(("err", exc, on_error))

        th = threading.Thread(target=_t, daemon=True)
        th.start()
        th.join(timeout=5)
        assert not th.is_alive()

    return _runner


def test_create_sqlite_engine_nullpool_concurrent_queries_and_eager_role(tmp_path):
    """Memastikan file SQLite memakai NullPool, aman diakses multi-thread, dan User.role di-eager load."""
    db_file = tmp_path / "tokoku_concurrent.db"
    mem_eng = _create_sqlite_engine("sqlite:///:memory:")
    file_eng = _create_sqlite_engine(f"sqlite:///{db_file}")

    try:
        assert isinstance(mem_eng.pool, StaticPool)
        assert isinstance(file_eng.pool, NullPool)

        Base.metadata.create_all(bind=file_eng)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=file_eng)

        with SessionLocal() as db:
            role = Role(name="Admin", permissions='["*"]')
            db.add(role)
            db.flush()
            user = User(
                username="conc_admin",
                password_hash="x",
                full_name="Concurrent Admin",
                role_id=role.id,
                is_active=True,
            )
            db.add(user)
            db.commit()

        token = create_access_token({"sub": "conc_admin"})
        thread_errors = []

        def _worker():
            for _ in range(10):
                sess = SessionLocal()
                try:
                    u = get_current_user(token=token, db=sess)
                    sess.expunge(u)
                    sess.close()
                    # Akses u.role setelah session ditutup membuktikan joinedload bekerja
                    assert u.role is not None
                    assert u.role.name == "Admin"

                    sess2 = SessionLocal()
                    try:
                        from sqlalchemy import func
                        from decimal import Decimal
                        stat = sess2.query(
                            func.coalesce(func.sum(AccountsReceivable.remaining_amount), Decimal("0.00")),
                            func.count(AccountsReceivable.id),
                        ).filter(
                            AccountsReceivable.status.in_([DebtStatusEnum.UNPAID, DebtStatusEnum.PARTIAL])
                        ).first()
                        assert stat is not None
                    finally:
                        sess2.close()
                except Exception as exc:
                    thread_errors.append(exc)
                    try:
                        sess.close()
                    except Exception:
                        pass

        threads = [threading.Thread(target=_worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)
            assert not t.is_alive()

        assert thread_errors == []
    finally:
        mem_eng.dispose()
        file_eng.dispose()


def test_master_product_view_load_data_thread_safe_without_mainloop(tk_root):
    """Memastikan MasterProductView.load_data tidak mengakses widget Tk dari thread pekerja."""
    view = MasterProductView(tk_root, MagicMock())
    view.categories = [{"id": 5, "name": "Minuman"}]
    view.racks = [{"id": 3, "code": "R01", "name": "Rak 1"}]
    view.suppliers = [{"id": 7, "name": "PT Sumber"}]
    view.units = [{"id": 2, "code": "PCS"}]

    view.ent_search.insert(0, "teh")
    view.cb_filter_category.set("Minuman")
    view.cb_filter_rack.set("R01 (Rak 1)")
    view.cb_filter_supplier.set("PT Sumber")
    view.cb_filter_unit.set("PCS")
    tk_root.update()  # Render UI tanpa masuk mainloop()

    worker_errors = []
    calls = []

    with patch("desktop.views.master_product_view.api_client") as mock_api, \
         patch("desktop.views.master_product_view.run_in_background", side_effect=_run_bg_in_real_thread(worker_errors, calls)):
        mock_api.get_products.return_value = {"items": [], "total_count": 0}
        mock_api.get_categories.return_value = view.categories
        mock_api.get_suppliers.return_value = view.suppliers
        mock_api.get_racks.return_value = view.racks
        mock_api.get_units.return_value = view.units
        mock_api.get_ppn_config.return_value = {"ppn_rate": 11.0, "price_includes_tax": False}

        view.load_data()

        assert worker_errors == []
        mock_api.get_products.assert_called_once_with(
            store_id=1,
            query="teh",
            category_id=5,
            rack_id=3,
            supplier_id=7,
            unit_id=2,
            page=1,
            limit=25,
            include_forecasting=True,
        )

        # Pastikan _update_ui aman ketika view sudah di-destroy sebelum callback tiba
        kind, payload, done_cb = calls[0]
        assert kind == "done"
        view.destroy()
        done_cb(payload)


def test_master_category_view_submit_and_update_thread_safe_without_mainloop(tk_root):
    """Memastikan dialog tambah & edit MasterCategoryView tidak memanggil BooleanVar.get() dari worker thread."""
    view = MasterCategoryView(tk_root, MagicMock())
    view.categories = [{
        "id": 9, "name": "Sembako", "description": "Pokok",
        "is_active": True, "default_is_taxable": False,
    }]
    view._render_table()
    tk_root.update()

    worker_errors = []
    calls = []

    with patch("desktop.views.master_category_view.api_client") as mock_api, \
         patch("desktop.views.master_category_view.run_in_background", side_effect=_run_bg_in_real_thread(worker_errors, calls)):
        mock_api.create_category.return_value = {"id": 10}
        mock_api.update_category.return_value = {"id": 9}

        # 1. Tambah Kategori
        view.open_add_category_dialog()
        add_dlg = [w for w in view.winfo_children() if isinstance(w, StandardModal)][-1]
        entries = [w for w in _walk_widgets(add_dlg) if isinstance(w, tk.Entry)]
        entries[0].insert(0, "Snack Baru")
        save_btn = next(w for w in _walk_widgets(add_dlg.bottom_bar) if isinstance(w, tk.Button) and "Simpan" in str(w.cget("text")))
        save_btn.invoke()
        assert worker_errors == []
        mock_api.create_category.assert_called_once_with("Snack Baru", "", default_is_taxable=True)
        add_dlg.destroy()

        # 2. Edit Kategori
        view.tree.selection_set("9")
        view.open_edit_category_dialog()
        edit_dlg = [w for w in view.winfo_children() if isinstance(w, StandardModal)][-1]
        upd_btn = next(w for w in _walk_widgets(edit_dlg.bottom_bar) if isinstance(w, tk.Button) and "Simpan" in str(w.cget("text")))
        upd_btn.invoke()
        assert worker_errors == []
        mock_api.update_category.assert_called_once_with(
            9, name="Sembako", description="Pokok", is_active=True,
            default_is_taxable=False, apply_to_products=False, force=False,
        )
        edit_dlg.destroy()

    view.destroy()


def test_backup_restore_scheduler_and_reprint_safe_after_destroy(tk_root):
    """Memastikan BackupRestoreDialog._load_scheduler_ui_status dan SalesDetailModal._do_reprint_receipt bebas thread crash saat modal ditutup."""
    captured = []
    orig_hook = threading.excepthook
    threading.excepthook = lambda args: captured.append(args.exc_value)

    try:
        # 1. BackupRestoreDialog tab scheduler
        started = threading.Event()
        release = threading.Event()

        def _slow_scheduler():
            started.set()
            release.wait(timeout=2)
            return {"exists": True, "status": "Ready"}

        dlg = BackupRestoreDialog(tk_root, main_app=MagicMock())
        with patch("desktop.views.backup_restore_dialog.get_scheduler_status", side_effect=_slow_scheduler):
            dlg._load_scheduler_ui_status()
            assert started.wait(timeout=2)
            dlg.destroy()
            release.set()
            time.sleep(0.15)
            tk_root.update()

        # 2. SalesDetailModal reprint
        r_started = threading.Event()
        r_release = threading.Event()

        def _slow_print(*args, **kwargs):
            r_started.set()
            r_release.wait(timeout=2)

        modal = SalesDetailModal(tk_root, {
            "transaction_no": "TRX-SAFE-01",
            "created_at": "2026-11-26 10:00:00",
            "cashier_name": "Kasir",
            "payment_method": "CASH",
            "grand_total": 10000,
            "items": [],
        })
        with patch("desktop.thermal_printer.print_receipt_silent", side_effect=_slow_print):
            modal._do_reprint_receipt()
            assert r_started.wait(timeout=2)
            modal.destroy()
            r_release.set()
            time.sleep(0.15)
            tk_root.update()

        assert captured == []
    finally:
        threading.excepthook = orig_hook
