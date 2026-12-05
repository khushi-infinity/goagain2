"""Checks on one value against its field: required, type, enum, pattern, length, range, array_size.

The first failing check is the one reported, in that order, so a value gets one finding:
a malformed date is a "type" problem, not also a "range" one. For a nested object the
problem is reported at the leaf, with its dotted path ("vehicle.model_year").
"""
from __future__ import annotations

import re
from typing import Any

from ..canonical import FieldSpec
from ..dataset.ordering import readable
from ..dataset.values import NotTyped, typed

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_URL = re.compile(r"https?://[^\s/$.?#][^\s]*")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def check_value(value: Any, field: FieldSpec, present: bool = True,
                path: str | None = None) -> tuple[str, str, str] | None:
    """(check name, message, dotted path) for the first problem, or None when the value is fine.
    The path is the field's name, or the nested field's dotted path when the problem is inside an object."""
    path = path or field.name
    problem = _check(value, field, present, path)
    if problem is None or len(problem) == 3:
        return problem
    return problem[0], problem[1], path


def _check(value: Any, field: FieldSpec, present: bool, path: str) -> tuple | None:
    if not present or value is None or (isinstance(value, str) and not value.strip()):
        if field.required:
            return "required", "missing" if not present else "empty"
        return None
    if field.type == "object" and isinstance(value, dict):
        for sub in field.fields or []:                      # each leaf on its own, reported at its path
            inner = check_value(value.get(sub.name), sub, sub.name in value, f"{path}.{sub.name}")
            if inner:
                return inner
        unknown = sorted(value.keys() - {sub.name for sub in field.fields or []})
        if unknown:
            return "unknown_field", "not in the schema", f"{path}.{unknown[0]}"
        return None
    try:
        typed(value, field.type, field.scale, field.fields, field.items)
    except NotTyped as exc:
        return "type", str(exc)
    if field.type == "email" and not _EMAIL.fullmatch(value):
        return "type", f"{value!r} is not an email address"
    if field.type == "url" and not _URL.fullmatch(value):
        return "type", f"{value!r} is not a URL"
    if field.type == "uuid" and not _UUID.fullmatch(value):
        return "type", f"{value!r} is not a UUID"
    if field.enum is not None and value not in field.enum:
        return "enum", f"{value!r} is not one of {field.enum}"
    if field.pattern and isinstance(value, str) and not re.fullmatch(field.pattern, value):
        return "pattern", f"{value!r} does not match {field.pattern}"
    if isinstance(value, str) and field.type not in ("date", "timestamp"):
        if field.min_length is not None and len(value) < field.min_length:
            return "length", f"{len(value)} characters, at least {field.min_length} needed"
        if field.max_length is not None and len(value) > field.max_length:
            return "length", f"{len(value)} characters, at most {field.max_length} allowed"
    problem = _range(value, field.type, field.min, field.max)
    if problem:
        return "range", problem
    if field.type == "array":
        return _array(value, field)
    return None


def _range(value: Any, field_type: str, low: Any, high: Any) -> str | None:
    if field_type not in ("integer", "decimal", "date", "timestamp"):
        return None
    number = readable(value, field_type)
    for limit, name, too in ((low, "min", lambda a, b: a < b), (high, "max", lambda a, b: a > b)):
        bound = readable(limit, field_type) if limit is not None else None
        if bound is not None and too(number, bound):
            return f"{value} is {'below' if name == 'min' else 'above'} the {name} {limit}"
    return None


def _array(value: list, field: FieldSpec) -> tuple[str, str] | None:
    if field.min_items is not None and len(value) < field.min_items:
        return "array_size", f"{len(value)} items, at least {field.min_items} needed"
    if field.max_items is not None and len(value) > field.max_items:
        return "array_size", f"{len(value)} items, at most {field.max_items} allowed"
    item = field.items
    for v in value:
        if item.enum is not None and v not in item.enum:
            return "enum", f"item {v!r} is not one of {item.enum}"
        if item.pattern and isinstance(v, str) and not re.fullmatch(item.pattern, v):
            return "pattern", f"item {v!r} does not match {item.pattern}"
    return None
