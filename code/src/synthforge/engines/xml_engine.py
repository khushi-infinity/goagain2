"""XML engine: one file per entity, one <record> per row.

    <dataset entity="customers" records="40">
      <record>
        <full_name>Mia Hart</full_name>
        <website nil="true"/>             null
        <location> <city>...</city> ...   nested object: child elements
        <tags> <item>A</item> ... </tags> array: one <item> per value; an empty list is <tags/>
      </record>
    </dataset>

A missing field has no element at all. Decimals use fixed scale (72.9980). The record
count in the header is known only after the rows are read, so the body is written to a
temporary buffer first (kept in memory while small) and the file is put together after.
"""
from __future__ import annotations

from typing import IO, Any
from xml.sax.saxutils import escape

from ..canonical import FieldSpec
from ..dataset import Dataset
from .base import EngineResult, OutputEngine, OutputFile, WriteOptions
from .common.files import copy_into, entity_file, parts, spool
from .common.layout import ordered
from .common.text import scalar_text
from .registry import register


@register
class XmlEngine(OutputEngine):
    formats = ("xml",)
    label = "XML"

    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        result = EngineResult()
        for entity in dataset.entities():
            fields = {f.name: f for f in entity.fields}
            for part, rows in parts(dataset.rows(entity.name), options.rows_per_file):
                path = entity_file(options.out_dir, "xml", entity.name, "xml", part)
                with spool() as body:
                    count = 0
                    for row in rows:
                        body.write("  <record>\n")
                        write_elements(body, ordered(row, entity.fields), fields, depth=2)
                        body.write("  </record>\n")
                        count += 1
                    with path.open("w", encoding="utf-8", newline="\n") as fh:
                        fh.write('<?xml version="1.0" encoding="UTF-8"?>\n')
                        fh.write(f'<dataset entity="{entity.name}" records="{count}">\n')
                        copy_into(body, fh)
                        fh.write("</dataset>\n")
                result.files.append(OutputFile(path, "xml", entity.name, count))
        return result


def write_elements(out: IO[str], record: dict[str, Any], fields: dict[str, FieldSpec], depth: int) -> None:
    pad = "  " * depth
    for name, value in record.items():
        field = fields.get(name)                 # None for a field the schema doesn't list
        if value is None:
            out.write(f'{pad}<{name} nil="true"/>\n')
        elif isinstance(value, list):
            if not value:
                out.write(f"{pad}<{name}/>\n")
                continue
            item = field.items if field else None
            item_type, item_scale = (item.type, item.scale) if item else ("string", None)
            out.write(f"{pad}<{name}>\n")
            for v in value:
                out.write(f"{pad}  <item>{escape(scalar_text(v, item_type, item_scale))}</item>\n")
            out.write(f"{pad}</{name}>\n")
        elif isinstance(value, dict):
            out.write(f"{pad}<{name}>\n")
            write_elements(out, value, {f.name: f for f in (field.fields or [])} if field else {}, depth + 1)
            out.write(f"{pad}</{name}>\n")
        else:
            text = scalar_text(value, field.type if field else "string", field.scale if field else None)
            out.write(f"{pad}<{name}>{escape(text)}</{name}>\n")
