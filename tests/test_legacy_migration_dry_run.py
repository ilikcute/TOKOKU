import pytest
from dev_tools.legacy_migration.schema_mapper import (
    clean_str,
    clean_decimal,
    clean_int,
    parse_legacy_datetime,
    hash_legacy_password,
    normalize_unit_code,
    generate_unique_phone
)
import bcrypt

def test_schema_mapper_helpers():
    # String and Number Cleaners
    assert clean_str("  Toko Jaya  ", 5) == "Toko "
    assert clean_str(None) == ""
    assert clean_decimal("15000.50") == 15000.50
    assert clean_decimal(None, 0.0) == 0.0
    assert clean_int("42") == 42
    assert clean_int(None, 10) == 10

    # Date parser
    dt = parse_legacy_datetime("2023-05-10", "14:30:00")
    assert dt.year == 2023
    assert dt.month == 5
    assert dt.day == 10
    assert dt.hour == 14
    assert dt.minute == 30

    # Zero date fallback
    dt_zero = parse_legacy_datetime("0000-00-00 00:00:00")
    assert dt_zero is not None
    assert dt_zero.year >= 2020

    # Password hash with bcrypt
    hashed = hash_legacy_password("kasir123")
    assert hashed.startswith("$2b$")
    assert bcrypt.checkpw(b"kasir123", hashed.encode("utf-8")) is True

    # Unit Normalization
    assert normalize_unit_code("  pcs  ") == "PCS"
    assert normalize_unit_code("karton / dus") == "KARTON / DUS"
    assert normalize_unit_code(None) == "PCS"

    # Unique Phone Generator
    p1 = generate_unique_phone("081234567890", "PL01")
    assert p1 == "081234567890"

    p2 = generate_unique_phone("", "PL01")
    assert p2 == "0800-MIG-PL01"

    p3 = generate_unique_phone(None, "PL99")
    assert p3 == "0800-MIG-PL99"
