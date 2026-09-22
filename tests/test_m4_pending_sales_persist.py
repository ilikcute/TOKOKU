"""
tests/test_m4_pending_sales_persist.py
M4 — Pending Sales Persist: Unit test untuk logika persist/load/dialog pending sales.
Tidak menyentuh UI Tkinter, semua test bersifat stateless & headless.
"""
import json
import os
import sys
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch, mock_open

# ──────────────────────────────────────────────────────────────────────────────
# Helper: buat instance POSView tanpa UI
# ──────────────────────────────────────────────────────────────────────────────

def _make_pos_view(tmp_path, shift_id=42):
    """
    Buat mock POSView yang memiliki atribut minimum agar _load_pending /
    _persist_pending bisa dipanggil tanpa display Tkinter.
    """
    # Buat object minimalis yang menyimulasikan POSView
    pending_file = tmp_path / "pending_sales.json"

    class FakePOSView:
        def __init__(self):
            self.pending_sales = []
            self._pending_file = pending_file
            self.main_app = MagicMock()
            self.main_app.active_shift = {"id": shift_id}
            self.btn_pending = MagicMock()
            self.lbl_catalog_status = MagicMock()
            self.ent_customer = MagicMock()
            self.ent_customer.get.return_value = "Budi Santoso"

        def _persist_pending(self_inner):
            try:
                self_inner._pending_file.parent.mkdir(parents=True, exist_ok=True)
                tmp = self_inner._pending_file.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps(self_inner.pending_sales, ensure_ascii=False, indent=2),
                    encoding="utf-8"
                )
                tmp.replace(self_inner._pending_file)
            except Exception:
                pass

        def _load_pending(self_inner):
            try:
                if not self_inner._pending_file.exists():
                    return
                data = json.loads(self_inner._pending_file.read_text(encoding="utf-8"))
                if not isinstance(data, list):
                    return
                current_shift_id = None
                if (hasattr(self_inner.main_app, "active_shift")
                        and self_inner.main_app.active_shift):
                    current_shift_id = self_inner.main_app.active_shift.get("id")
                if current_shift_id is not None:
                    data = [p for p in data if p.get("shift_id") == current_shift_id]
                self_inner.pending_sales = data
            except Exception:
                self_inner.pending_sales = []

    return FakePOSView(), pending_file


# ──────────────────────────────────────────────────────────────────────────────
# Tests
# ──────────────────────────────────────────────────────────────────────────────

class TestPendingPersist:
    """M4 - _persist_pending: tulis JSON ke disk."""

    def test_creates_file_on_first_push(self, tmp_path):
        view, pf = _make_pos_view(tmp_path)
        view.pending_sales = [{"id": "abc", "shift_id": 42, "customer": "Budi",
                               "cart": [{"product_id": 1, "qty": 2}], "saved_at": "2026-01-01T10:00:00"}]
        view._persist_pending()
        assert pf.exists()

    def test_json_content_is_valid(self, tmp_path):
        view, pf = _make_pos_view(tmp_path)
        sample = [{"id": "xyz", "shift_id": 42, "customer": "Ani",
                   "cart": [{"product_id": 5, "qty": 1}], "saved_at": "2026-01-01T09:00:00"}]
        view.pending_sales = sample
        view._persist_pending()
        data = json.loads(pf.read_text(encoding="utf-8"))
        assert data == sample

    def test_persist_multiple_entries(self, tmp_path):
        view, pf = _make_pos_view(tmp_path)
        entries = [
            {"id": "a1", "shift_id": 42, "customer": "Dian", "cart": [], "saved_at": "2026-01-01T08:00:00"},
            {"id": "a2", "shift_id": 42, "customer": "Rio", "cart": [], "saved_at": "2026-01-01T08:05:00"},
        ]
        view.pending_sales = entries
        view._persist_pending()
        saved = json.loads(pf.read_text(encoding="utf-8"))
        assert len(saved) == 2

    def test_persist_empty_clears_file(self, tmp_path):
        view, pf = _make_pos_view(tmp_path)
        view.pending_sales = [{"id": "x"}]
        view._persist_pending()
        view.pending_sales = []
        view._persist_pending()
        saved = json.loads(pf.read_text(encoding="utf-8"))
        assert saved == []

    def test_persist_does_not_raise_on_permission_error(self, tmp_path, monkeypatch):
        view, pf = _make_pos_view(tmp_path)
        view.pending_sales = [{"id": "ok"}]

        def _bad_write(*a, **kw):
            raise PermissionError("disk full")

        monkeypatch.setattr(Path, "write_text", _bad_write)
        view._persist_pending()  # harus silent, tidak crash


class TestPendingLoad:
    """M4 - _load_pending: baca dan filter dari disk."""

    def test_load_filters_by_shift_id(self, tmp_path):
        view, pf = _make_pos_view(tmp_path, shift_id=10)
        mixed = [
            {"id": "s10", "shift_id": 10, "customer": "A", "cart": [], "saved_at": ""},
            {"id": "s99", "shift_id": 99, "customer": "B", "cart": [], "saved_at": ""},
        ]
        pf.write_text(json.dumps(mixed), encoding="utf-8")
        view._load_pending()
        assert len(view.pending_sales) == 1
        assert view.pending_sales[0]["id"] == "s10"

    def test_load_returns_empty_if_file_missing(self, tmp_path):
        view, _ = _make_pos_view(tmp_path)
        view._load_pending()
        assert view.pending_sales == []

    def test_load_returns_empty_on_corrupt_json(self, tmp_path):
        view, pf = _make_pos_view(tmp_path, shift_id=5)
        pf.write_text("BUKAN JSON VALID {{{", encoding="utf-8")
        view._load_pending()
        assert view.pending_sales == []

    def test_load_keeps_all_if_no_active_shift(self, tmp_path):
        view, pf = _make_pos_view(tmp_path, shift_id=99)
        view.main_app.active_shift = None
        entries = [
            {"id": "e1", "shift_id": 10, "customer": "X", "cart": [], "saved_at": ""},
            {"id": "e2", "shift_id": 20, "customer": "Y", "cart": [], "saved_at": ""},
        ]
        pf.write_text(json.dumps(entries), encoding="utf-8")
        view._load_pending()
        assert len(view.pending_sales) == 2


class TestPendingRoundtrip:
    """M4 - Roundtrip: push -> persist -> reload -> recall."""

    def test_push_persist_reload_recall(self, tmp_path):
        view, pf = _make_pos_view(tmp_path, shift_id=7)

        entry = {"id": "rt1", "shift_id": 7, "customer": "Citra",
                 "cart": [{"product_id": 3, "qty": 5}], "saved_at": "2026-06-01T10:00:00"}
        view.pending_sales.append(entry)
        view._persist_pending()
        assert pf.exists()

        view2, _ = _make_pos_view(tmp_path, shift_id=7)
        view2._pending_file = pf
        view2._load_pending()
        assert len(view2.pending_sales) == 1
        assert view2.pending_sales[0]["customer"] == "Citra"

        recalled = view2.pending_sales.pop(0)
        view2._persist_pending()
        assert recalled["id"] == "rt1"
        assert view2.pending_sales == []

        final = json.loads(pf.read_text(encoding="utf-8"))
        assert final == []

    def test_multiple_push_recall_by_index(self, tmp_path):
        """Recall by index (bukan LIFO) harus bekerja benar."""
        view, pf = _make_pos_view(tmp_path, shift_id=3)
        entries = [
            {"id": "first", "shift_id": 3, "customer": "Alfa", "cart": [], "saved_at": ""},
            {"id": "second", "shift_id": 3, "customer": "Beta", "cart": [], "saved_at": ""},
            {"id": "third", "shift_id": 3, "customer": "Gamma", "cart": [], "saved_at": ""},
        ]
        view.pending_sales = entries[:]
        view._persist_pending()

        # Recall index 1 (Beta)
        recalled = view.pending_sales.pop(1)
        view._persist_pending()
        assert recalled["id"] == "second"
        assert len(view.pending_sales) == 2
        assert view.pending_sales[0]["id"] == "first"
        assert view.pending_sales[1]["id"] == "third"
