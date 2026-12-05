"""Read each written file back and count its records, for the quality report's outputs section.

    csv         rows after the header (quoted line breaks handled)
    json        items of the top-level array (one document counts as one record)
    jsonl       lines, each parsed as JSON
    xml         <record> elements under the root
    xlsx        rows after the header, over every sheet
    parquet     rows of the table, read in full
    sql_insert  rows inserted when the file is run in an empty in-memory SQLite database
                (each table created from its INSERT column list)

A file is parsed back OK when it reads without error and holds as many records as were written.
"""
from __future__ import annotations

import csv
import json
import re
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

_INSERT = re.compile(r"^INSERT INTO\s+([^\s(]+)\s*\(([^)]*)\)", re.MULTILINE)


@dataclass(frozen=True)
class ReadBack:
    records: int | None
    ok: bool
    error: str = ""


def read_back(path: Path, fmt: str, written: int | None) -> ReadBack:
    reader = _READERS.get(fmt)
    if reader is None:
        return ReadBack(None, path.is_file(), "" if path.is_file() else "missing")
    try:
        records = reader(path)
    except Exception as exc:  # noqa: BLE001  any parse failure, whatever its type, is what we report
        return ReadBack(None, False, f"{type(exc).__name__}: {exc}")
    if written is not None and records != written:
        return ReadBack(records, False, f"{records} records read, {written} written")
    return ReadBack(records, True)


def _csv(path: Path) -> int:
    with path.open(encoding="utf-8", newline="") as fh:
        return max(0, sum(1 for _ in csv.reader(fh)) - 1)


def _json(path: Path) -> int:
    document = json.loads(path.read_text(encoding="utf-8"))
    return len(document) if isinstance(document, list) else 1


def _jsonl(path: Path) -> int:
    with path.open(encoding="utf-8") as fh:
        return sum(1 for line in fh if line.strip() and json.loads(line) is not None)


def _xml(path: Path) -> int:
    return sum(1 for child in ET.parse(path).getroot() if child.tag == "record")


def _xlsx(path: Path) -> int:
    from openpyxl import load_workbook
    workbook = load_workbook(path, read_only=True)
    try:
        return sum(max(0, sum(1 for _ in sheet.iter_rows(values_only=True)) - 1) for sheet in workbook.worksheets)
    finally:
        workbook.close()


def _parquet(path: Path) -> int:
    import pyarrow.parquet as pq
    return pq.read_table(path).num_rows


def _sql(path: Path) -> int:
    script = path.read_text(encoding="utf-8")
    db = sqlite3.connect(":memory:")
    try:
        tables: dict[str, str] = {}
        for name, columns in _INSERT.findall(script):
            tables.setdefault(name, columns)
        for name, columns in tables.items():
            db.execute(f"CREATE TABLE {name} ({columns})")
        db.executescript(script)
        return sum(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0] for name in tables)
    finally:
        db.close()


_READERS = {"csv": _csv, "json": _json, "jsonl": _jsonl, "xml": _xml, "xlsx": _xlsx, "parquet": _parquet,
            "sql_insert": _sql}
