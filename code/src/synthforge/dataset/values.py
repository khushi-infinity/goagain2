"""Value rules: how each canonical type is held in a dataset row.

    type                               valid value in a row             example
    integer                            int                              42
    decimal                            Decimal                          Decimal("12.50")
    boolean                            bool                             True
    date                               str, YYYY-MM-DD                  "2026-01-31"
    timestamp                          str, UTC, YYYY-MM-DDThh:mm:ssZ   "2026-01-31T09:30:00Z"
    string, text, email, url, uuid,
    category                           str                              "Mia Hart"
    array                              list of item values              ["S1", "S4"]
    object                             dict of sub-field values         {"city": "Pune", ...}

    null                    -> None
    a field left out        -> the key is missing from the row (MISSING_FIELD)
    a deliberately broken   -> the raw string, exactly as it should appear in the files,
    value                      e.g. "3.5" in an integer field or "2026-13-45" in a date field

Text formats (CSV, JSON, XML, XLSX) can write every value. Typed formats (Parquet, SQL)
need typed(): it returns the value as its real type, or raises NotTyped.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, InvalidOperation
from typing import Any

TEXT_TYPES = {"string", "text", "email", "url", "uuid", "category"}
_TIMESTAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class NotTyped(ValueError):
    """A value that cannot be held by its type (a deliberately broken value)."""


def parse_date(value: Any) -> dt.date | None:
    """'2026-01-31' -> date(2026, 1, 31); anything else (including '2026-13-45') -> None."""
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def parse_timestamp(value: Any) -> dt.datetime | None:
    """'2026-01-31T09:30:00Z' -> an aware UTC datetime; anything else -> None."""
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        return None
    try:
        return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def decimal_places(value: Decimal) -> int:
    exponent = value.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def typed(value: Any, field_type: str, scale: int | None = None, sub_fields: list | None = None,
          item: Any = None) -> Any:
    """The value as its real type (for Parquet and SQL). Raises NotTyped if it can't be one.

    sub_fields: the fields of an object; item: the ItemSpec of an array."""
    if value is None:
        return None
    if field_type == "integer":
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    elif field_type == "decimal":
        number = to_decimal(value)
        if number is not None:
            if scale is None or decimal_places(number) <= scale:
                return number.quantize(Decimal(1).scaleb(-scale)) if scale is not None else number
    elif field_type == "boolean":
        if isinstance(value, bool):
            return value
    elif field_type == "date":
        parsed = parse_date(value)
        if parsed is not None:
            return parsed
    elif field_type == "timestamp":
        parsed = parse_timestamp(value)
        if parsed is not None:
            return parsed
    elif field_type == "array":
        if isinstance(value, list):
            return [typed(v, item.type, getattr(item, "scale", None)) for v in value] if item else list(value)
    elif field_type == "object":
        if isinstance(value, dict):
            return {f.name: typed(value.get(f.name), f.type, f.scale, f.fields, f.items) for f in sub_fields or []}
    elif field_type in TEXT_TYPES:
        if isinstance(value, str):
            return value
    raise NotTyped(f"{value!r} is not a valid {field_type}")


def to_decimal(value: Any) -> Decimal | None:
    """Decimal for numbers given as Decimal, int or float; None for anything else."""
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, float)):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None
