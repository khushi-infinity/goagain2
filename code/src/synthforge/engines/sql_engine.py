"""SQL INSERT engine: one .sql file for the whole dataset.

    -- INSERT statements for schema retail_orders 1.0.0
    -- Parent tables first so the file loads with foreign keys enabled.

    -- suppliers: 6 rows
    INSERT INTO suppliers (supplier_id, supplier_name, ...) VALUES ('SUP-001', 'Northwind Labs', ...);

Parent tables come before their children, so the file loads with foreign keys on.
Literals: NULL, TRUE/FALSE, numbers (decimals at fixed scale: 83.30), quoted text with
'' for a quote, dates and timestamps as quoted ISO text, arrays and objects as quoted JSON.

Like Parquet, SQL columns are typed: if any value is broken ("3.5" in an INTEGER column),
the file is not written and the result says which value stopped it.
"""
from __future__ import annotations

import json
from typing import Any

from ..canonical import FieldSpec
from ..dataset import Dataset, NotTyped, typed
from .base import EngineResult, OutputEngine, OutputFile, Skipped, WriteOptions
from .common.files import copy_into, spool
from .common.layout import parent_first
from .common.text import decimal_text, json_ready
from .registry import register


@register
class SqlInsertEngine(OutputEngine):
    formats = ("sql_insert",)
    label = "SQL INSERT"

    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        schema = dataset.schema
        path = options.out_dir / "sql_insert" / f"{schema.schema_id}_inserts.sql"
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".partial")
        total = 0
        try:
            with partial.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(f"-- INSERT statements for schema {schema.schema_id} {schema.schema_version}\n")
                fh.write("-- Parent tables first so the file loads with foreign keys enabled.\n")
                for entity in parent_first(schema, dataset.entities()):
                    columns = ", ".join(f.name for f in entity.fields)
                    with spool() as body:
                        count = 0
                        for position, row in enumerate(dataset.rows(entity.name), start=1):
                            try:
                                values = ", ".join(literal(row.get(f.name), f) for f in entity.fields)
                            except NotTyped as exc:
                                raise NotTyped(f"{entity.name} row {position}: {exc}") from None
                            body.write(f"INSERT INTO {entity.name} ({columns}) VALUES ({values});\n")
                            count += 1
                        fh.write(f"\n-- {entity.name}: {count} rows\n")
                        copy_into(body, fh)
                    total += count
        except NotTyped as exc:
            partial.unlink(missing_ok=True)
            return EngineResult(skipped=[Skipped("sql_insert", None, f"{exc}; typed SQL columns can't hold it")])
        partial.replace(path)
        return EngineResult([OutputFile(path, "sql_insert", None, total)])


def literal(value: Any, field: FieldSpec) -> str:
    """The SQL literal for one value. Raises NotTyped for a broken value."""
    checked = typed(value, field.type, field.scale, field.fields, field.items)
    if checked is None:
        return "NULL"
    if isinstance(checked, bool):
        return "TRUE" if checked else "FALSE"
    if field.type == "integer":
        return str(checked)
    if field.type == "decimal":
        return decimal_text(checked, field.scale)
    if isinstance(value, (list, dict)):
        value = json.dumps(json_ready(value), ensure_ascii=False)
    return "'" + str(value).replace("'", "''") + "'"
