"""Values written as text: numbers, booleans, lists, and values typed by a field's type."""
from __future__ import annotations

import re
from typing import Any

_TRUE = {"true", "t", "yes", "y", "1"}
_FALSE = {"false", "f", "no", "n", "0"}


def parse_number(value: Any) -> int | float:
    """'100001' -> 100001, '0.50' -> 0.5, '-90' -> -90. Raises ValueError for non-numbers."""
    if isinstance(value, bool):
        raise ValueError(f"not a number: {value!r}")
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    return float(text)


def parse_bool(value: Any) -> bool | None:
    """'true'/'yes'/'1' -> True, 'false'/'no'/'0' -> False, '' -> None."""
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    if text == "":
        return None
    raise ValueError(f"not a true/false value: {value!r}")


def parse_int(value: Any) -> int | None:
    text = str(value if value is not None else "").strip()
    return int(parse_number(text)) if text else None


def split_values(text: str | None) -> list[str]:
    """'S1|S2|S3' or 'R01, R02' -> ['S1', 'S2', 'S3'] / ['R01', 'R02']. The first separator found wins."""
    text = (text or "").strip()
    if not text:
        return []
    for sep in ("|", ";", ","):
        if sep in text:
            return [part.strip() for part in text.split(sep) if part.strip()]
    return [text]


def typed_value(value: Any, field_type: str) -> Any:
    """Turn a default or bound written as text into the field's type ('false' -> False for a boolean)."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if field_type == "boolean":
        return parse_bool(value)
    if field_type == "integer":
        return int(parse_number(value))
    if field_type == "decimal":
        return parse_number(value)
    return value if not isinstance(value, str) else value.strip()
