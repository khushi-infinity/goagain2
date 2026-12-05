"""Parquet engine: one file per entity, with typed columns.

    integer -> int64             decimal -> decimal128(12, scale)    boolean -> bool
    date -> date32               timestamp -> timestamp(s, UTC)      text types -> string
    array -> list<item type>     object -> struct of its fields

A typed column cannot hold a broken value ("3.5" in an int64 column), so an entity that
has one is not written in Parquet, and the result says which value stopped it. Use the
text formats for bad data (the organisers' pack P02 does the same).
Rows are written in batches of 100,000 (one row group each), so memory stays flat.
"""
from __future__ import annotations

from collections.abc import Iterator
from itertools import islice
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from ..canonical import Entity, FieldSpec
from ..dataset import Dataset, NotTyped, typed
from .base import EngineResult, OutputEngine, OutputFile, Skipped, WriteOptions
from .common.files import entity_file, parts
from .common.layout import has_unknown_fields
from .registry import register

BATCH_ROWS = 100_000
DECIMAL_PRECISION = 12


@register
class ParquetEngine(OutputEngine):
    formats = ("parquet",)
    label = "Parquet"

    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        result = EngineResult()
        for entity in dataset.entities():
            schema = arrow_schema(entity)
            written: list[Path] = []
            try:
                files = []
                for part, rows in parts(dataset.rows(entity.name), options.rows_per_file):
                    path = entity_file(options.out_dir, "parquet", entity.name, "parquet", part)
                    written.append(path)
                    count, drifted = _write_file(path, rows, entity, schema)
                    note = f"{drifted} rows had fields the schema doesn't list; they have no column" if drifted else ""
                    files.append(OutputFile(path, "parquet", entity.name, count, note))
                result.files += files
            except (NotTyped, pa.ArrowInvalid) as exc:
                for path in written:
                    path.unlink(missing_ok=True)
                result.skipped.append(Skipped("parquet", entity.name, f"{exc}; typed columns can't hold it"))
        return result


def arrow_schema(entity: Entity) -> pa.Schema:
    return pa.schema([pa.field(f.name, arrow_type(f.type, f.scale, f.fields, f.items)) for f in entity.fields])


def arrow_type(field_type: str, scale: int | None, sub_fields: list[FieldSpec] | None, item: Any) -> pa.DataType:
    simple = {"integer": pa.int64(), "boolean": pa.bool_(), "date": pa.date32(), "timestamp": pa.timestamp("s", tz="UTC")}
    if field_type in simple:
        return simple[field_type]
    if field_type == "decimal":
        return pa.decimal128(DECIMAL_PRECISION, scale or 0)
    if field_type == "array":
        return pa.list_(arrow_type(item.type, getattr(item, "scale", None), None, None) if item else pa.string())
    if field_type == "object" and sub_fields:
        return pa.struct([pa.field(f.name, arrow_type(f.type, f.scale, f.fields, f.items)) for f in sub_fields])
    return pa.string()


def _write_file(path: Path, rows: Iterator[dict], entity: Entity, schema: pa.Schema) -> tuple[int, int]:
    count = drifted = 0
    rows = iter(rows)
    with pq.ParquetWriter(path, schema) as writer:
        while True:
            batch = list(islice(rows, BATCH_ROWS))
            if not batch and count:
                break
            columns = {f.name: [] for f in entity.fields}
            for position, row in enumerate(batch, start=count + 1):
                for f in entity.fields:
                    try:
                        columns[f.name].append(typed(row.get(f.name), f.type, f.scale, f.fields, f.items))
                    except NotTyped as exc:
                        raise NotTyped(f"row {position}, {f.name}: {exc}") from None
                drifted += has_unknown_fields(row, entity.fields)
            writer.write_table(pa.Table.from_pydict(columns, schema=schema))
            count += len(batch)
            if len(batch) < BATCH_ROWS:
                break
    return count, drifted
