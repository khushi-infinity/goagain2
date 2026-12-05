"""Excel (XLSX) engine: one workbook per dataset, one sheet per entity.

    columns    the same as CSV: dotted columns for nested objects, arrays joined with |
    dates      valid dates and timestamps become real Excel dates; broken ones stay text
    decimals   Excel numbers (Excel has no fixed-scale decimal type)

Rows are streamed into the workbook (openpyxl write-only mode). A sheet holds at most
1,048,575 rows below its header; extra rows continue on <entity>_2, <entity>_3, ...
For reproducible bytes, the workbook's created/modified times and the zip entry times
are pinned to options.created_at, never "now". Write-only mode can't know a sheet's size
in advance, so each sheet's <dimension> (its used range) is added once the rows are in.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import re
import zipfile
from typing import Any

os.environ.setdefault("OPENPYXL_LXML", "False")   # the standard-library XML writer: the same bytes on every machine
import openpyxl  # noqa: E402
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from ..canonical import FieldSpec  # noqa: E402
from ..dataset import Dataset, parse_date, parse_timestamp  # noqa: E402
from ..dataset.values import to_decimal  # noqa: E402
from .base import EngineResult, OutputEngine, OutputFile, WriteOptions  # noqa: E402
from .common.layout import dig, flat_columns  # noqa: E402
from .common.text import joined, json_ready  # noqa: E402
from .registry import register  # noqa: E402

MAX_ROWS_PER_SHEET = 1_048_575        # Excel's row limit minus the header row


@register
class XlsxEngine(OutputEngine):
    formats = ("xlsx",)
    label = "Excel (XLSX)"

    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        workbook = openpyxl.Workbook(write_only=True)
        total, notes, replaced = 0, [], [0]
        used_ranges: list[str] = []              # one per sheet, in sheet order: "A1:D7"
        for entity in dataset.entities():
            columns = list(flat_columns(entity.fields))
            header = [name for name, _, _ in columns]
            last_column = get_column_letter(len(columns))
            sheet, in_sheet, number = _sheet(workbook, entity.name, 1, header), 0, 1
            for row in dataset.rows(entity.name):
                if in_sheet == MAX_ROWS_PER_SHEET:
                    used_ranges.append(f"A1:{last_column}{in_sheet + 1}")
                    number += 1
                    sheet, in_sheet = _sheet(workbook, entity.name, number, header), 0
                    notes.append(f"{entity.name} continues on sheet {sheet.title}")
                sheet.append([excel_value(dig(row, keys), f, replaced) for _, keys, f in columns])
                in_sheet += 1
                total += 1
            used_ranges.append(f"A1:{last_column}{in_sheet + 1}")
        if replaced[0]:
            notes.append(f"{replaced[0]} characters Excel cannot store were replaced with U+FFFD")

        workbook.properties.creator = options.creator
        workbook.properties.created = workbook.properties.modified = options.created_at
        raw = io.BytesIO()
        workbook.save(raw)
        path = options.out_dir / "xlsx" / f"{dataset.schema.schema_id}.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pin_zip(raw.getvalue(), options.created_at, used_ranges))
        return EngineResult([OutputFile(path, "xlsx", None, total, "; ".join(notes))])


def excel_value(value: Any, field: FieldSpec, replaced: list[int]) -> Any:
    """The cell value: real dates and numbers where the value is valid, text otherwise."""
    if value is None:
        return None
    if isinstance(value, list):
        item = field.items
        value = joined(value, field.csv_delimiter, item.type if item else "string", item.scale if item else None)
    elif isinstance(value, dict):
        value = json.dumps(json_ready(value), ensure_ascii=False)
    elif field.type == "date" and parse_date(value):
        return parse_date(value)
    elif field.type == "timestamp" and parse_timestamp(value):
        return parse_timestamp(value).replace(tzinfo=None)      # Excel has no time zones; values are UTC
    elif field.type == "decimal" and to_decimal(value) is not None:
        return float(to_decimal(value))
    if isinstance(value, str) and ILLEGAL_CHARACTERS_RE.search(value):
        replaced[0] += len(ILLEGAL_CHARACTERS_RE.findall(value))
        value = ILLEGAL_CHARACTERS_RE.sub("�", value)
    return value


def _sheet(workbook: Any, entity: str, number: int, header: list[str]) -> Any:
    title = entity[:31] if number == 1 else f"{entity[:31 - len(str(number)) - 1]}_{number}"
    sheet = workbook.create_sheet(title)
    sheet.append(header)
    return sheet


def pin_zip(data: bytes, when: dt.datetime, used_ranges: list[str]) -> bytes:
    """Rewrite the xlsx zip with fixed entry times and attributes (the same data gives the same
    bytes) and each sheet's used range (xl/worksheets/sheetN.xml gets used_ranges[N-1])."""
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    stamp = when.timetuple()[:6]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            body = source.read(info.filename)
            if info.filename == "docProps/core.xml":
                iso = when.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
                body = re.sub(rb'(<dcterms:(?:created|modified) xsi:type="dcterms:W3CDTF">)[^<]*', rb"\g<1>" + iso, body)
            sheet = re.fullmatch(r"xl/worksheets/sheet(\d+)\.xml", info.filename)
            if sheet and int(sheet.group(1)) <= len(used_ranges) and b"<dimension " not in body[:2000]:
                dimension = f'<dimension ref="{used_ranges[int(sheet.group(1)) - 1]}" />'.encode()
                body = body.replace(b"</sheetPr>", b"</sheetPr>" + dimension, 1)
            entry = zipfile.ZipInfo(info.filename, date_time=stamp)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            entry.create_system = 3
            target.writestr(entry, body)
    return out.getvalue()
