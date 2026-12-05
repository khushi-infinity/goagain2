"""JSON Schema properties -> canonical fields.

Shared by the JSON Schema converter and the OpenAPI converter, because the schemas
inside an OpenAPI contract are JSON Schema too.

    JSON Schema                               canonical
    "type": "integer" / "number" / "boolean"  integer / decimal / boolean
    "format": date-time, date, uuid, email,   timestamp, date, uuid, email, url
              uri
    "enum": [...]                             category with enum
    "type": "object" + properties             object with nested fields
    "type": "array" + items                   array with items, min_items, max_items
    minimum/maximum, x-minimum/x-maximum      min / max
    minLength/maxLength, pattern, default     same meaning, canonical names
    x-scale (or multipleOf 0.01)              scale
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

FORMAT_TYPES = {"date-time": "timestamp", "date": "date", "uuid": "uuid", "email": "email",
                "uri": "url", "url": "url", "iri": "url"}
SCALAR_TYPES = {"integer": "integer", "number": "decimal", "boolean": "boolean", "string": "string"}
TEXT_FROM_MAX_LENGTH = 200       # a free string at least this long is text (notes, comments), not a short string


def resolve_refs(node: Any, root: dict[str, Any], _depth: int = 0) -> Any:
    """Replace local "$ref": "#/..." pointers with what they point at."""
    if _depth > 50:
        raise ValueError("$ref chain too deep (is the schema recursive?)")
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/"):
            target: Any = root
            for part in ref[2:].split("/"):
                target = target[part.replace("~1", "/").replace("~0", "~")]
            extra = {k: v for k, v in node.items() if k != "$ref"}     # e.g. a description next to the $ref
            return resolve_refs({**target, **extra}, root, _depth + 1)
        return {k: resolve_refs(v, root, _depth + 1) for k, v in node.items()}
    if isinstance(node, list):
        return [resolve_refs(v, root, _depth + 1) for v in node]
    return node


def object_to_fields(obj: dict[str, Any], where: str, notes) -> list[dict[str, Any]]:
    """The properties of an object schema as canonical fields, in their written order."""
    required = set(obj.get("required", []))
    return [property_to_field(name, prop or {}, name in required, f"{where}.{name}", notes)
            for name, prop in (obj.get("properties") or {}).items()]


def property_to_field(name: str, prop: dict[str, Any], required: bool, where: str, notes) -> dict[str, Any]:
    prop = _flatten(prop, where, notes)
    f: dict[str, Any] = {"name": name, "type": _canonical_type(prop), "required": required}

    if f["type"] == "object":
        f["fields"] = object_to_fields(prop, where, notes)
    elif f["type"] == "array":
        f["items"] = _item_spec(prop.get("items") or {})
        f["min_items"], f["max_items"] = prop.get("minItems"), prop.get("maxItems")
    if "enum" in prop or "const" in prop:
        f["enum"] = list(prop["enum"]) if "enum" in prop else [prop["const"]]
        f["type"] = "category" if f["type"] in ("string", "text") else f["type"]

    f["min"], f["max"] = _bounds(prop, f["type"], where, notes)
    f["min_length"], f["max_length"] = prop.get("minLength"), prop.get("maxLength")
    f["scale"] = _scale(prop) if f["type"] == "decimal" else None
    f["pattern"] = prop.get("pattern")
    f["default"] = prop.get("default")
    f["description"] = prop.get("description")

    if f["type"] == "string" and (f["max_length"] or 0) >= TEXT_FROM_MAX_LENGTH and not f["pattern"]:
        f["type"] = "text"
        notes.inferred(where, f"a free string of up to {f['max_length']} characters read as type text")
    return {k: v for k, v in f.items() if v is not None}


def guess_primary_key(fields: list[dict[str, Any]]) -> list[str]:
    """First required uuid field whose name ends in _id (event_id, appointment_id), else none."""
    for f in fields:
        if f.get("type") == "uuid" and f.get("required") and f["name"].endswith("_id"):
            return [f["name"]]
    return []


def _flatten(prop: dict[str, Any], where: str, notes) -> dict[str, Any]:
    """Merge allOf parts; for anyOf/oneOf keep the first non-null choice (and say so)."""
    if "allOf" in prop:
        merged = {k: v for k, v in prop.items() if k != "allOf"}
        for part in prop["allOf"]:
            merged = {**merged, **part, "required": merged.get("required", []) + part.get("required", [])}
        prop = merged
    for key in ("anyOf", "oneOf"):
        if key in prop:
            choices = [c for c in prop[key] if c.get("type") != "null"]
            if choices:
                if len(choices) > 1:
                    notes.lost(where, f"{key} has {len(choices)} choices; only the first is kept")
                prop = {**{k: v for k, v in prop.items() if k != key}, **choices[0]}
    return prop


def _canonical_type(prop: dict[str, Any]) -> str:
    js_type = prop.get("type")
    if isinstance(js_type, list):                       # ["string", "null"] -> "string"
        js_type = next((t for t in js_type if t != "null"), "string")
    if js_type is None:
        js_type = "object" if "properties" in prop else "array" if "items" in prop else "string"
    if js_type == "object":
        return "object"
    if js_type == "array":
        return "array"
    if js_type == "string" and prop.get("format") in FORMAT_TYPES:
        return FORMAT_TYPES[prop["format"]]
    return SCALAR_TYPES.get(js_type, "string")


def _item_spec(item: dict[str, Any]) -> dict[str, Any]:
    spec: dict[str, Any] = {"type": _canonical_type(item)}
    if "enum" in item:
        spec["enum"] = list(item["enum"])
        spec["type"] = "category" if spec["type"] in ("string", "text") else spec["type"]
    for source, target in (("pattern", "pattern"), ("minLength", "min_length"), ("maxLength", "max_length"),
                           ("minimum", "min"), ("maximum", "max")):
        if source in item:
            spec[target] = item[source]
    return spec


def _bounds(prop: dict[str, Any], field_type: str, where: str, notes) -> tuple[Any, Any]:
    low = _first(prop, "minimum", "x-minimum", "formatMinimum")
    high = _first(prop, "maximum", "x-maximum", "formatMaximum")
    for key, step in (("exclusiveMinimum", 1), ("exclusiveMaximum", -1)):
        value = prop.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if field_type == "integer":
                value = int(value) + step
            else:
                notes.lost(where, f"{key} {value} kept as an inclusive bound (canonical bounds are inclusive)")
            if step == 1:
                low = value
            else:
                high = value
    return low, high


def _scale(prop: dict[str, Any]) -> int | None:
    if "x-scale" in prop:
        return int(prop["x-scale"])
    step = prop.get("multipleOf")
    if isinstance(step, (int, float)) and 0 < step < 1 and re.fullmatch(r"0\.0*1", str(Decimal(str(step)))):
        return -Decimal(str(step)).as_tuple().exponent
    return None


def _first(prop: dict[str, Any], *keys: str) -> Any:
    return next((prop[k] for k in keys if k in prop), None)
