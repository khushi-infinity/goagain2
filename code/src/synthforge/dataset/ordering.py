"""Comparing two values of possibly different types, for compare rules (left <operator> right).

Numbers compare as numbers, dates as dates, timestamps as moments. A timestamp against a
date compares by day: "submitted_at <= event_date" means submitted on or before that day.
Shared by the generator (to make rows obey a rule) and the validator (to check it).
"""
from __future__ import annotations

import operator
from typing import Any, Callable

from .values import parse_date, parse_timestamp, to_decimal

OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    ">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "=": operator.eq, "!=": operator.ne,
}


def readable(value: Any, field_type: str) -> Any:
    """The value in a comparable form, or None if it can't be read as its type."""
    if value is None:
        return None
    if field_type in ("integer", "decimal"):
        return to_decimal(value)
    if field_type == "date":
        return parse_date(value)
    if field_type == "timestamp":
        return parse_timestamp(value)
    return value if isinstance(value, str) else None


def compare(left: Any, left_type: str, op: str, right: Any, right_type: str) -> bool | None:
    """True/False for 'left op right', or None when a side is empty or unreadable (nothing to check)."""
    a, b = readable(left, left_type), readable(right, right_type)
    if a is None or b is None:
        return None
    if {left_type, right_type} == {"date", "timestamp"}:     # compare by day
        a = a.date() if left_type == "timestamp" else a
        b = b.date() if right_type == "timestamp" else b
    return OPERATORS[op](a, b)
