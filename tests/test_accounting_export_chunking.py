"""
Ekspor ledger AP/AR harus mengambil SELURUH data yang cocok filter, bukan hanya
halaman yang sedang tampil di tabel.

Temuan audit: implementasi lama menulis baris dari `treeview` halaman aktif,
sehingga file ekspor hanya berisi ~25 baris terakhir yang tampil walaupun filter
menyaring ratusan/ribuan baris. Backend membatasi `limit` maksimal 500
(app/routers/accounting_router.py), jadi pengambilan bertahap wajib.
"""
import pytest

from desktop.views.accounting_shared_view import AccountingLedgerView

CHUNK = AccountingLedgerView.EXPORT_CHUNK_SIZE


def _make_cfg(fetch_list):
    return {
        "mode": "AP",
        "fetch_list": fetch_list,
        "export_sheet": "AP",
        "export_headers": ["No", "Kode", "Nama"],
        "excel_row": lambda rec, idx: [idx + 1, rec["code"], rec["name"]],
        "export_filename": "AP",
        "export_warn_msg": "Tidak ada data",
    }


def _paged_source(total_rows, cap_requests=None):
    """Palsukan endpoint paginasi: hormati parameter page/limit, balas dict."""
    calls = []

    def fetch_list(**kwargs):
        calls.append(dict(kwargs))
        if cap_requests and len(calls) > cap_requests:
            return {"items": [], "total_count": total_rows}
        page = kwargs.get("page", 1)
        limit = kwargs.get("limit", CHUNK)
        start = (page - 1) * limit
        end = min(start + limit, total_rows)
        items = [
            {"code": f"C{i:05d}", "name": f"Party {i}"}
            for i in range(start + 1, end + 1)
        ]
        return {"items": items, "total_count": total_rows}

    return fetch_list, calls


@pytest.mark.parametrize("total_rows,expected_calls", [
    (0, 1),
    (1, 1),
    (25, 1),
    (CHUNK - 1, 1),
    (CHUNK, 1),
    (CHUNK + 1, 2),
    (1237, 3),
    (2000, 4),
])
def test_export_fetches_every_chunk(total_rows, expected_calls):
    fetch_list, calls = _paged_source(total_rows)
    cfg = _make_cfg(fetch_list)

    records = AccountingLedgerView._fetch_all_for_export(cfg, {"store_id": 1})

    assert len(records) == total_rows
    assert len(calls) == expected_calls
    # Setiap permintaan harus memakai ukuran chunk dan halaman berurutan
    for i, call in enumerate(calls, start=1):
        assert call["page"] == i
        assert call["limit"] == CHUNK
        assert call["store_id"] == 1


def test_export_covers_rows_beyond_first_displayed_page():
    """Regresi inti: data harus lebih dari sekadar 1 halaman tabel (25 baris)."""
    total = 640
    fetch_list, calls = _paged_source(total)
    records = AccountingLedgerView._fetch_all_for_export(_make_cfg(fetch_list), {"store_id": 1})

    assert len(records) == total
    assert len(records) > 25
    assert records[0]["code"] == "C00001"
    assert records[-1]["code"] == f"C{total:05d}"
    # tidak ada baris hilang / duplikat
    assert len({r["code"] for r in records}) == total


def test_export_passes_filters_through():
    fetch_list, calls = _paged_source(3)
    filters = {"store_id": 2, "start_date": "2026-08-01", "end_date": "2026-08-31", "q": "acme"}
    AccountingLedgerView._fetch_all_for_export(_make_cfg(fetch_list), filters)

    assert len(calls) == 1
    for key, value in filters.items():
        assert calls[0][key] == value


def test_export_handles_unpaginated_list_response():
    """Endpoint yang membalas list (tanpa paginasi) harus tetap didukung."""

    def fetch_list(**kwargs):
        return [{"code": f"C{i}", "name": "X"} for i in range(1, 4)]

    records = AccountingLedgerView._fetch_all_for_export(_make_cfg(fetch_list), {"store_id": 1})
    assert len(records) == 3


def test_export_handles_unexpected_none_response():
    def fetch_list(**kwargs):
        return None

    records = AccountingLedgerView._fetch_all_for_export(_make_cfg(fetch_list), {"store_id": 1})
    assert records == []


def test_export_stops_on_empty_chunk():
    """Server mengembalikan halaman kosong lebih awal -> jangan loop tanpa henti."""
    fetch_list, calls = _paged_source(1000, cap_requests=1)
    records = AccountingLedgerView._fetch_all_for_export(_make_cfg(fetch_list), {"store_id": 1})

    assert len(records) == CHUNK
    assert len(calls) == 2
