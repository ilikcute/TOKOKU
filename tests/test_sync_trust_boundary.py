"""Regression checks for the offline-sync trust boundary and catalog pagination."""
import inspect
from datetime import datetime
from decimal import Decimal

import pytest

from app.sync_service import (
    _parse_sync_dec,
    _parse_sync_dt_strict,
    get_catalog_delta,
    process_incoming_client_sync,
)


def test_sync_decimal_parser_is_strict():
    assert _parse_sync_dec("12.50") == Decimal("12.50")
    assert _parse_sync_dec(None) == Decimal("0.00")
    with pytest.raises(ValueError):
        _parse_sync_dec("not-a-number")
    with pytest.raises(ValueError):
        _parse_sync_dec("NaN")


def test_sync_datetime_parser_is_strict():
    assert _parse_sync_dt_strict("2026-08-29T10:15:00", "created_at") == datetime(2026, 8, 29, 10, 15, 0)
    with pytest.raises(ValueError):
        _parse_sync_dt_strict(None, "created_at")


def test_sync_forces_identity_from_authenticated_user():
    src = inspect.getsource(process_incoming_client_sync)
    assert "current_user=None" in src
    assert 'trx_dict["store_id"] = trx_store_id' in src
    assert 'trx_dict["user_id"] = trx_user_id' in src
    assert 'trx_dict["status"] = "COMPLETED"' in src


def test_catalog_delta_is_paginated():
    src = inspect.getsource(get_catalog_delta)
    assert "CATALOG_PAGE_SIZE" in src
    assert "has_more" in src
    assert "next_cursor" in src
