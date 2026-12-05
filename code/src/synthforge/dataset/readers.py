"""Read data files into a Dataset (JSON arrays or JSON Lines, one file per entity).

Used to feed the engines with existing data, such as the organisers' sample packs,
until our generator makes the rows itself. Numbers in decimal fields become Decimal
(read exactly, never through float); everything else is kept as written, so a broken
value such as "3.5" in an integer field stays the raw string.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..canonical import CanonicalSchema, Entity, FieldSpec
from .model import Dataset, Row
from .values import decimal_places


def read_rows(text: str, entity: Entity, json_lines: bool = False) -> list[Row]:
    """Rows of one entity from JSON text (an array) or JSON Lines text (one object per line)."""
    if json_lines:
        records = [json.loads(line, parse_float=Decimal) for line in text.splitlines() if line.strip()]
    else:
        records = json.loads(text, parse_float=Decimal)
        if not isinstance(records, list):
            raise ValueError(f"{entity.name}: expected a JSON array of records")
    return [_record(r, entity.fields) for r in records]


def load_dataset(schema: CanonicalSchema, folder: str | Path) -> Dataset:
    """Every <entity>.json or <entity>.jsonl file found in the folder (other entities are left out)."""
    folder = Path(folder)
    tables = {}
    for entity in schema.entities:
        for suffix, lines in ((".json", False), (".jsonl", True)):
            path = folder / f"{entity.name}{suffix}"
            if path.is_file():
                tables[entity.name] = read_rows(path.read_text(encoding="utf-8"), entity, json_lines=lines)
                break
    if not tables:
        raise FileNotFoundError(f"no <entity>.json or <entity>.jsonl files for schema {schema.schema_id} in {folder}")
    return Dataset(schema, tables)


def _record(record: Any, fields: list[FieldSpec]) -> Any:
    if not isinstance(record, dict):
        return record
    by_name = {f.name: f for f in fields}
    return {key: _value(value, by_name.get(key)) for key, value in record.items()}


def _value(value: Any, field: FieldSpec | None) -> Any:
    if field is None or value is None:
        return value
    if field.type == "decimal":
        return _decimal(value, field.scale)
    if field.type == "object" and field.fields:
        return _record(value, field.fields)
    if field.type == "array" and isinstance(value, list) and field.items and field.items.type == "decimal":
        return [_decimal(v, field.items.scale) for v in value]
    if isinstance(value, Decimal):                    # a fractional number outside a decimal field
        return float(value)
    return value


def _decimal(value: Any, scale: int | None) -> Any:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int)):
        return value                                   # a broken value stays as written
    number = Decimal(value)
    if scale is not None and decimal_places(number) <= scale:
        number = number.quantize(Decimal(1).scaleb(-scale))   # 6.7 -> 6.70 for scale 2: exact, no rounding
    return number
