"""CSV data dictionary -> common format.

A data dictionary is a CSV with one row per field. The organisers' columns are:
    field_name, data_type, required, unique, min_length, max_length, min_value, max_value,
    pattern, allowed_values, array_min_items, array_max_items, csv_delimiter, default,
    rules, description
Common other spellings are accepted too (name, type, enum, ...), plus optional
scale, semantic_type and entity columns. With an entity (or table) column, one
dictionary can describe several entities.

    primary key   the first required + unique field, preferring names ending in _id (a guess)
    rules         the 'rules' column only names them (R01, R02); each is read from the
                  description of a field that mentions it ("Required for STUDENT, empty otherwise")
"""
from __future__ import annotations

import csv
import io
from typing import Any

from ..canonical import FIELD_TYPES
from .base import ConversionError, Converter, Hints, Notes
from .common.names import schema_id_from_filename, snake_case
from .common.rule_text import context_for, rule_ids_mentioned, rules_from_mentions
from .common.values import parse_bool, parse_int, split_values, typed_value
from .registry import register

# canonical column -> accepted header spellings
_COLUMNS: dict[str, tuple[str, ...]] = {
    "field_name": ("field_name", "field", "name", "column", "column_name"),
    "data_type": ("data_type", "type", "datatype"),
    "required": ("required", "mandatory", "is_required"),
    "unique": ("unique", "is_unique"),
    "min_length": ("min_length", "minlength"),
    "max_length": ("max_length", "maxlength", "length"),
    "min_value": ("min_value", "min", "minimum"),
    "max_value": ("max_value", "max", "maximum"),
    "pattern": ("pattern", "regex", "format_pattern"),
    "allowed_values": ("allowed_values", "enum", "values", "allowed"),
    "array_min_items": ("array_min_items", "min_items"),
    "array_max_items": ("array_max_items", "max_items"),
    "csv_delimiter": ("csv_delimiter", "delimiter"),
    "default": ("default", "default_value"),
    "scale": ("scale", "decimal_places"),
    "semantic_type": ("semantic_type",),
    "rules": ("rules", "rule_ids"),
    "description": ("description", "notes", "comment"),
    "entity": ("entity", "table", "entity_name"),
}
_TYPE_ALIASES = {
    "int": "integer", "number": "decimal", "float": "decimal", "double": "decimal", "numeric": "decimal",
    "bool": "boolean", "datetime": "timestamp", "date-time": "timestamp", "varchar": "string", "str": "string",
    "char": "string", "enum": "category", "list": "array", "uri": "url",
}


@register
class CsvDictionaryConverter(Converter):
    format_id = "csv_dictionary"
    label = "CSV data dictionary (one row per field)"
    extensions = (".csv",)

    def sniff(self, text: str, filename: str = "") -> int:
        header = {h.strip().lower() for h in (text.splitlines() or [""])[0].split(",")}
        looks_like_dictionary = bool(header & set(_COLUMNS["field_name"])) and bool(header & set(_COLUMNS["data_type"]))
        score = 2 if filename.lower().endswith(self.extensions) else 0
        return score + (7 if looks_like_dictionary else 0)

    def build(self, text: str, hints: Hints, notes: Notes) -> dict[str, Any]:
        reader = csv.DictReader(io.StringIO(text))
        columns = _map_columns(reader.fieldnames or [])
        if "field_name" not in columns or "data_type" not in columns:
            raise ConversionError("CSV data dictionary: needs at least a field_name and a data_type column")

        schema_id = hints.schema_id or schema_id_from_filename(hints.source_name) or "data_dictionary"
        default_entity = hints.entity_name or schema_id
        rows_by_entity: dict[str, list[dict[str, str]]] = {}
        for row in reader:
            values = {key: (row.get(header) or "").strip() for key, header in columns.items()}
            if values["field_name"]:
                entity_name = snake_case(values.get("entity") or "") or default_entity
                rows_by_entity.setdefault(entity_name, []).append(values)
        if not rows_by_entity:
            raise ConversionError("CSV data dictionary: no field rows found")
        if not hints.entity_name and "entity" not in columns:
            notes.inferred(default_entity, "entity name taken from the schema id; pass entity_name to choose it")

        entities, rules = [], []
        for entity_name, rows in rows_by_entity.items():
            entity, mentions = _entity(entity_name, rows, notes)
            entities.append(entity)
            descriptions = {f["name"]: f.get("description", "") for f in entity["fields"]}
            rules += rules_from_mentions(mentions, descriptions, context_for(entity), {r["rule_id"] for r in rules}, notes)
        return {
            "schema_id": schema_id,
            "schema_version": hints.schema_version or "1.0.0",
            "title": hints.title,
            "entities": entities,
            "relationships": [],
            "rules": sorted(rules, key=lambda r: r["rule_id"]),
        }


def _entity(name: str, rows: list[dict[str, str]], notes: Notes) -> tuple[dict[str, Any], dict[str, list[str]]]:
    fields = [_field(row, f"{name}.{row['field_name']}", notes) for row in rows]
    mentions: dict[str, list[str]] = {}
    for row in rows:
        for rule_id in rule_ids_mentioned(row.get("rules")) + rule_ids_mentioned(row.get("description")):
            names = mentions.setdefault(rule_id, [])
            if row["field_name"] not in names:
                names.append(row["field_name"])

    candidates = [f for f in fields if f.get("required") and f.get("unique")]
    key = next((f for f in candidates if f["name"].endswith("_id")), candidates[0] if candidates else None)
    if key:
        notes.inferred(name, f"primary key {key['name']} guessed (required, unique{', named *_id' if key['name'].endswith('_id') else ''})")
    return {"name": name, "primary_key": [key["name"]] if key else [], "fields": fields}, mentions


def _field(row: dict[str, str], where: str, notes: Notes) -> dict[str, Any]:
    field_type = _type(row["data_type"], where, notes)
    f: dict[str, Any] = {"name": row["field_name"], "type": field_type,
                         "required": bool(parse_bool(row.get("required")))}
    if parse_bool(row.get("unique")):
        f["unique"] = True
    f["min_length"] = parse_int(row.get("min_length"))
    f["max_length"] = parse_int(row.get("max_length"))
    f["min"] = typed_value(row.get("min_value"), field_type)
    f["max"] = typed_value(row.get("max_value"), field_type)
    f["scale"] = parse_int(row.get("scale"))
    f["pattern"] = row.get("pattern") or None

    allowed = split_values(row.get("allowed_values"))
    if field_type == "array":
        f["items"] = {"type": "category", "enum": allowed} if allowed else {"type": "string"}
        f["min_items"] = parse_int(row.get("array_min_items"))
        f["max_items"] = parse_int(row.get("array_max_items"))
        f["csv_delimiter"] = row.get("csv_delimiter") or None
    elif allowed:
        f["enum"] = [typed_value(v, field_type) for v in allowed]

    f["default"] = typed_value(row.get("default"), field_type)
    f["semantic_type"] = row.get("semantic_type") or None
    f["description"] = row.get("description") or None
    return {k: v for k, v in f.items() if v is not None}


def _type(raw: str, where: str, notes: Notes) -> str:
    name = raw.strip().lower()
    name = _TYPE_ALIASES.get(name, name)
    if name not in FIELD_TYPES:
        notes.lost(where, f"data type '{raw}' is not a canonical type; read as string")
        return "string"
    return name


def _map_columns(headers: list[str]) -> dict[str, str]:
    """canonical column name -> the header used in this file."""
    by_lower = {h.strip().lower(): h for h in headers if h}
    mapping = {}
    for canonical, spellings in _COLUMNS.items():
        header = next((by_lower[s] for s in spellings if s in by_lower), None)
        if header is not None:
            mapping[canonical] = header
    return mapping
