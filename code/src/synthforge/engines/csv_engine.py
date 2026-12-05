"""CSV engine: one file per entity, one column per field.

    nested objects   dotted columns: location -> location.city, location.country_code, ...
    arrays           one cell, joined with the field's csv_delimiter (default |): S1|S4
    decimals         fixed scale: 12.50
    null             an empty cell (a missing field looks the same: CSV always has every column)

Fields the schema doesn't know (schema drift) have no column; the file's note counts those rows.
"""
from __future__ import annotations

import csv
import json
from typing import Any

from ..canonical import FieldSpec
from ..dataset import Dataset
from .base import EngineResult, OutputEngine, OutputFile, WriteOptions
from .common.files import entity_file, parts
from .common.layout import dig, flat_columns, has_unknown_fields
from .common.text import joined, json_ready, scalar_text
from .registry import register


@register
class CsvEngine(OutputEngine):
    formats = ("csv",)
    label = "CSV"

    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        result = EngineResult()
        for entity in dataset.entities():
            columns = list(flat_columns(entity.fields))
            for part, rows in parts(dataset.rows(entity.name), options.rows_per_file):
                path = entity_file(options.out_dir, "csv", entity.name, "csv", part)
                count = drifted = 0
                with path.open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.writer(fh, lineterminator="\n")
                    writer.writerow([name for name, _, _ in columns])
                    for row in rows:
                        writer.writerow([cell(dig(row, keys), f) for _, keys, f in columns])
                        drifted += has_unknown_fields(row, entity.fields)
                        count += 1
                note = f"{drifted} rows had fields the schema doesn't list; they have no column" if drifted else ""
                result.files.append(OutputFile(path, "csv", entity.name, count, note))
        return result


def cell(value: Any, field: FieldSpec) -> str:
    """Text of one CSV cell."""
    if isinstance(value, list):
        item = field.items
        return joined(value, field.csv_delimiter, item.type if item else "string", item.scale if item else None)
    if isinstance(value, dict):                 # an object where a plain value belongs: keep it readable
        return json.dumps(json_ready(value), ensure_ascii=False)
    return scalar_text(value, field.type, field.scale)
