"""Tidy-ups applied to every converter's output, so all formats end up looking the same.

    1. A string with a fixed list of allowed values is a category.
    2. Category, uuid and boolean fields carry no length limits (the values decide the length).
    3. A max_length the pattern already guarantees is dropped: ^SUP-[0-9]{3}$ is always 7 long.
    4. An array with no minimum may be empty, so min_items is 0.
    5. Primary-key fields are required, and a one-field key is not marked unique a second time.
    6. unique: false is left out (false is the default).

Also here: note_missing_ranges(), which points out date and timestamp fields with
no range, because the generator will need one from the generation config.
"""
from __future__ import annotations

import sys
from typing import Any, Iterator

try:                                    # Python 3.11+
    from re import _parser as _regex_parser
except ImportError:                     # Python 3.10
    import sre_parse as _regex_parser

_NO_LENGTH_TYPES = {"category", "uuid", "boolean"}


def apply_conventions(schema: dict[str, Any], notes) -> None:
    for entity in schema.get("entities", []):
        for where, f in walk_fields(entity["name"], entity.get("fields", [])):
            _tidy_field(where, f, notes)
            if isinstance(f.get("items"), dict):
                _tidy_items(f["items"])
        _tidy_primary_key(entity)


def walk_fields(where: str, fields: list[dict[str, Any]]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every field with its dotted path, nested object fields included."""
    for f in fields:
        path = f"{where}.{f['name']}"
        yield path, f
        if f.get("fields"):
            yield from walk_fields(path, f["fields"])


def fixed_max_length(pattern: str) -> int | None:
    """Longest string a regex can match, or None if it has no limit (or can't be read)."""
    try:
        _, longest = _regex_parser.parse(pattern).getwidth()
    except Exception:
        return None
    return longest if longest < min(sys.maxsize, 1 << 31) else None


def note_missing_ranges(schema: dict[str, Any], notes) -> None:
    for entity in schema.get("entities", []):
        for where, f in walk_fields(entity["name"], entity.get("fields", [])):
            if f.get("type") in ("date", "timestamp") and (f.get("min") is None or f.get("max") is None):
                notes.info(where, f"no {f['type']} range in the source; the generation config must give one")


def _tidy_field(where: str, f: dict[str, Any], notes) -> None:
    if f.get("enum") and f.get("type") in ("string", "text"):
        f["type"] = "category"
    if f.get("type") in _NO_LENGTH_TYPES:
        f.pop("min_length", None)
        f.pop("max_length", None)
    if f.get("pattern") and f.get("max_length") is not None:
        longest = fixed_max_length(f["pattern"])
        if longest is not None and longest <= f["max_length"]:
            notes.info(where, f"max_length {f.pop('max_length')} left out: the pattern already limits the length to {longest}")
    if f.get("type") == "array" and f.get("min_items") is None:
        f["min_items"] = 0
    if f.get("unique") is False:
        del f["unique"]


def _tidy_items(items: dict[str, Any]) -> None:
    if items.get("enum") and items.get("type") in ("string", "text"):
        items["type"] = "category"
    if items.get("type") in _NO_LENGTH_TYPES:
        items.pop("min_length", None)
        items.pop("max_length", None)


def _tidy_primary_key(entity: dict[str, Any]) -> None:
    key = entity.get("primary_key") or []
    for f in entity.get("fields", []):
        if f["name"] in key:
            f["required"] = True
            if len(key) == 1:
                f.pop("unique", None)
