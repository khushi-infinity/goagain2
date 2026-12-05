"""Checks that the rows are what the generation config asked for (not what one particular random
run happened to give): config:volume, config:date_range, config:distribution, config:fixed_value.

    volume         a fixed count is exact; per_parent counts stay inside min..max for every parent;
                   per_parent_probability gives each parent 0 or 1 child
    date_range     every value of the named field is inside start..end
    distribution   values stay inside the distribution's min/max (or start/end), weighted values come
                   from the listed ones, sequential values follow start + step x position,
                   "<array>.count" weights limit the array's length
    fixed values   a field fixed at the top of the config has that value in every row
"""
from __future__ import annotations

from collections import Counter
from typing import Any

from ..dataset import Dataset
from ..dataset.ordering import readable
from ..dataset.values import to_decimal
from .findings import Finding


def config_findings(dataset: Dataset, config) -> list[Finding]:
    tables = {e.name: list(dataset.rows(e.name)) for e in dataset.entities()}
    schema = dataset.schema
    findings = _volume(schema, tables, config)
    for entity in dataset.entities():
        types = {f.name: f.type for f in entity.fields}
        rows = tables[entity.name]
        for name, spec in config.distributions.items():
            field_name = _field_for(entity.name, name, types)
            if field_name and isinstance(spec, dict):
                findings += _distribution(entity.name, field_name, types[field_name], spec, rows, name)
        for item in config.date_ranges:
            field_name = _field_for(entity.name, str(item.get("field", "")), types)
            if field_name:
                findings += _within(entity.name, field_name, types[field_name], item.get("start"), item.get("end"),
                                    rows, "config:date_range", "date_range")
        for field_name, value in config.fixed_values.items():
            if field_name in types:
                findings += [Finding("config:fixed_value", entity.name, i, field_name, row.get(field_name),
                                     f"should be {value!r}") for i, row in enumerate(rows, 1) if row.get(field_name) != value]
    return findings


def _volume(schema, tables: dict[str, list], config) -> list[Finding]:
    findings = []
    for entity_name, spec in config.volume.items():
        rows = tables.get(entity_name)
        if rows is None:
            continue
        if isinstance(spec, int) or (isinstance(spec, dict) and isinstance(spec.get("rows"), int)):
            wanted = spec if isinstance(spec, int) else spec["rows"]
            if len(rows) != wanted:
                findings.append(Finding("config:volume", entity_name, None, None, len(rows), f"{len(rows)} rows, config asks for {wanted}"))
            continue
        rel = next((r for r in schema.relationships if r.relationship_id == spec.get("relationship")), None)
        if rel is None or rel.parent not in tables:
            continue
        per_parent = Counter(tuple(r.get(k) for k in rel.child_key) for r in rows)
        low, high = _per_parent_limits(spec)
        for position, parent in enumerate(tables[rel.parent], start=1):
            count = per_parent.get(tuple(parent.get(k) for k in rel.parent_key), 0)
            if not low <= count <= high:
                findings.append(Finding("config:volume", entity_name, None, None, count,
                                        f"{rel.parent} #{position} has {count} {entity_name}, config allows {low}..{high}"))
    return findings


def _per_parent_limits(spec: dict[str, Any]) -> tuple[int, int]:
    if "per_parent_probability" in spec:
        return 0, 1
    per = spec.get("per_parent")
    if isinstance(per, int):
        return per, per
    return int((per or {}).get("min", 0)), int((per or {}).get("max", 1))


def _distribution(entity: str, field_name: str, field_type: str, spec: dict, rows: list, key: str) -> list[Finding]:
    kind = spec.get("type")
    if key.endswith(".count") and kind == "weighted":
        allowed = {int(k) for k in spec["weights"]}
        return [Finding("config:distribution", entity, i, field_name, len(row[field_name]),
                        f"{len(row[field_name])} items, config allows {sorted(allowed)}")
                for i, row in enumerate(rows, 1) if isinstance(row.get(field_name), list) and len(row[field_name]) not in allowed]
    if kind == "weighted":
        allowed = {str(k) for k in spec["weights"]}
        return [Finding("config:distribution", entity, i, field_name, row.get(field_name), "not one of the weighted values")
                for i, row in enumerate(rows, 1)
                if row.get(field_name) is not None and _as_key(row[field_name]) not in allowed]
    if kind == "sequential":
        start, step = spec.get("start", 1), spec.get("step", 1)
        return [Finding("config:distribution", entity, i, field_name, row.get(field_name), f"should be {start + step * (i - 1)}")
                for i, row in enumerate(rows, 1) if row.get(field_name) != start + step * (i - 1)]
    if kind in ("uniform", "normal", "skewed"):
        return _within(entity, field_name, field_type, spec.get("min", spec.get("start")),
                       spec.get("max", spec.get("end")), rows, "config:distribution", kind)
    return []


def _within(entity, field_name, field_type, low, high, rows, check, what) -> list[Finding]:
    findings = []
    low_v = readable(low, field_type) if low is not None else None
    high_v = readable(high, field_type) if high is not None else None
    if field_type in ("integer", "decimal"):
        low_v, high_v = to_decimal(low), to_decimal(high)
    for i, row in enumerate(rows, 1):
        value = readable(row.get(field_name), field_type)
        if value is None:
            continue
        if (low_v is not None and value < low_v) or (high_v is not None and value > high_v):
            findings.append(Finding(check, entity, i, field_name, row.get(field_name), f"outside the {what} {low}..{high}"))
    return findings


def _field_for(entity: str, key: str, types: dict[str, str]) -> str | None:
    """'orders.order_date' -> 'order_date' for orders; a bare 'event_type' -> itself; '<array>.count' -> the array."""
    name = key[len(entity) + 1:] if key.startswith(entity + ".") else key
    if name.endswith(".count") and name[:-6] in types:
        return name[:-6]
    return name if name in types else None


def _as_key(value: Any) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else str(value)
