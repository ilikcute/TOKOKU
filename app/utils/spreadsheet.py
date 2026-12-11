"""Shared spreadsheet (CSV / Excel) formula-injection sanitizer."""

import math
from typing import Any

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def sanitize_spreadsheet_cell(val: Any) -> Any:
    """Prefix leading formula/control characters with a single quote to neutralize Excel/Calc injection."""
    if val is None or isinstance(val, (int, float, bool)):
        return val
    s = str(val)
    if not s:
        return s
    stripped = s.lstrip(" \t\r\n")
    if s[0] in _FORMULA_PREFIXES or (stripped and stripped[0] in ("=", "+", "-", "@")):
        if stripped and stripped[0] in ("+", "-"):
            try:
                if math.isfinite(float(stripped.replace(",", ""))):
                    return s
            except ValueError:
                pass
        return f"'{s}"
    return s
