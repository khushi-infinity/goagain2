"""Text forms of values, following the organisers' conventions (How_To_Use_Data.md, Part C):

    decimals   fixed scale in text formats (12.50), plain numbers in JSON (12.5)
    booleans   true / false
    null       an empty CSV cell (XML and SQL have their own null forms)
    arrays     joined with the field's csv_delimiter in flat formats (S1|S4)

A broken value is never "fixed": it is written exactly as it is in the row.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from ...dataset.values import decimal_places, to_decimal


def decimal_text(value: Any, scale: int | None) -> str:
    """12.5 -> '12.50' for scale 2. Values with more places than the scale (a broken value)
    and non-numbers are written unchanged, never rounded."""
    number = to_decimal(value)
    if number is None:
        return str(value)
    if scale is not None and decimal_places(number) <= scale:
        return str(number.quantize(Decimal(1).scaleb(-scale)))
    return str(number)


def scalar_text(value: Any, field_type: str, scale: int | None = None) -> str:
    """Text form of one value for CSV, XML and SQL."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if field_type == "decimal":
        return decimal_text(value, scale)
    return str(value)


def joined(values: list[Any], delimiter: str | None, item_type: str, scale: int | None = None) -> str:
    """An array as one cell: ['S1', 'S4'] -> 'S1|S4'."""
    return (delimiter or "|").join(scalar_text(v, item_type, scale) for v in values)


def json_ready(value: Any) -> Any:
    """Decimals become JSON numbers (12.50 -> 12.5); containers are converted all the way down."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: json_ready(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_ready(v) for v in value]
    return value
