"""JSON and JSON Lines engine: one engine, two layouts of the same records.

    json    one array per file, pretty-printed (2 spaces)
    jsonl   one record per line (also used for event streams)

Nested objects stay objects and arrays stay lists. Decimals are plain numbers (12.5),
a missing field is simply absent, null is null, and a broken value is written as the
string it is ("3.5" in an integer field).
"""
from __future__ import annotations

import json
import textwrap
from collections.abc import Iterator
from typing import IO

from ..canonical import Entity
from ..dataset import Dataset, Row
from .base import EngineResult, OutputEngine, OutputFile, WriteOptions
from .common.files import entity_file, parts
from .common.layout import ordered
from .common.text import json_ready
from .registry import register


@register
class JsonEngine(OutputEngine):
    formats = ("json", "jsonl")
    label = "JSON and JSON Lines"

    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        writer = write_lines if fmt == "jsonl" else write_array
        result = EngineResult()
        for entity in dataset.entities():
            for part, rows in parts(dataset.rows(entity.name), options.rows_per_file):
                path = entity_file(options.out_dir, fmt, entity.name, fmt, part)
                with path.open("w", encoding="utf-8", newline="\n") as fh:
                    count = writer(fh, rows, entity)
                result.files.append(OutputFile(path, fmt, entity.name, count))
        return result


def record_json(row: Row, entity: Entity, indent: int | None = None) -> str:
    return json.dumps(json_ready(ordered(row, entity.fields)), indent=indent, ensure_ascii=False)


def write_array(fh: IO[str], rows: Iterator[Row], entity: Entity) -> int:
    """Streams the same text as json.dumps(all_rows, indent=2), one record at a time."""
    fh.write("[")
    count = 0
    for row in rows:
        fh.write(",\n" if count else "\n")
        fh.write(textwrap.indent(record_json(row, entity, indent=2), "  "))
        count += 1
    fh.write("\n]\n" if count else "]\n")
    return count


def write_lines(fh: IO[str], rows: Iterator[Row], entity: Entity) -> int:
    count = 0
    for row in rows:
        fh.write(record_json(row, entity) + "\n")
        count += 1
    return count
