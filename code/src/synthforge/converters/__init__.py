"""Stage 1: turn a schema in any supported format into the common (canonical) format.

    format_id       reads                                  module
    sql_ddl         SQL CREATE TABLE statements            sql_ddl.py
    json_schema     JSON Schema                            json_schema.py
    openapi         OpenAPI 3.x contract (YAML or JSON)    openapi.py
    csv_dictionary  CSV data dictionary                    csv_dictionary.py
    canonical_json  canonical JSON (already common)        canonical_json.py

To add a format: write one new module with a Converter subclass marked @register,
then add it to the import line below. Nothing else changes.

    result = convert_file("retail_orders.sql")                    # format worked out from the file
    result = convert_text(text, "openapi", Hints(schema_id="x"))  # or named, with hints
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from .base import ConversionError, ConversionResult, Converter, Hints, Note, Notes
from .registry import all_converters, detect_format, get_converter, register

# Importing each module registers its converter.
from . import canonical_json, csv_dictionary, json_schema, openapi, sql_ddl  # noqa: E402,F401  isort: skip


def convert_text(text: str, format_id: str | None = None, hints: Hints | None = None,
                 filename: str = "") -> ConversionResult:
    """Convert schema text. The format is detected from the text (and file name) unless given."""
    hints = hints or Hints()
    if filename and not hints.source_name:
        hints = replace(hints, source_name=Path(filename).name)
    return get_converter(format_id or detect_format(text, filename)).convert(text, hints)


def convert_file(path: str | Path, format_id: str | None = None, hints: Hints | None = None) -> ConversionResult:
    """Convert a schema file. utf-8-sig also accepts the byte-order mark Excel puts in CSV files."""
    path = Path(path)
    return convert_text(path.read_text(encoding="utf-8-sig"), format_id, hints, filename=path.name)


__all__ = [
    "ConversionError", "ConversionResult", "Converter", "Hints", "Note", "Notes",
    "all_converters", "convert_file", "convert_text", "detect_format", "get_converter", "register",
]
