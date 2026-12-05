"""One function per kind of change. Each takes a row and a field, changes the row in place
and returns what changed, or None when this row can't take the change (then another row is
tried). Whether the change really causes the intended finding is checked by the mutator.

Bad (each breaks one check)            Anomaly / boundary (each stays valid)
    NULL_VALUE, BLANK_VALUE, MISSING_FIELD     VALUE_OUTLIER    extreme but valid number
    INVALID_TYPE, MALFORMED_DATE               BOUNDARY_VALUE   exactly at a limit: min, max,
    OUT_OF_RANGE, EXCESSIVE_LENGTH                              min_length, max_length, max_items,
    ILLEGAL_CHARACTERS, INVALID_ENUM                            a rule's edge, or a given value
    BROKEN_FOREIGN_KEY
    INCONSISTENT_FIELD_COMBINATION (breaks one schema rule, every field still valid)
"""
from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Callable

from ..canonical import FieldSpec, Rule
from ..dataset.values import parse_date, parse_timestamp, to_decimal
from ..generator.rules import flip, value_satisfying
from .ledger import MISSING

NEGATE = {">=": "<", ">": "<=", "<=": ">", "<": ">=", "=": "!=", "!=": "="}
_VARIANTS = {
    "integer": ["twelve", "3.5", "7a"], "decimal": ["12,50"], "boolean": ["yes"], "uuid": ["not-a-uuid-123"],
    "url": ["www example com"], "date": ["2026-02-30", "24/11/2026", "2026-13-05"],
    "timestamp": ["2026-11-24 25:61:00", "2026-11-24T08:15:00+0530", "24-11-2026T08:15:00Z"],
}
_TS = "%Y-%m-%dT%H:%M:%SZ"


@dataclass
class Change:
    field: str
    original: Any
    injected: Any
    note: str = ""


Operation = Callable[..., "Change | None"]


# ---- bad: one field, one check --------------------------------------------------------

def null_value(row, f: FieldSpec, **_) -> Change | None:
    if row.get(f.name) is None:
        return None
    original, row[f.name] = row[f.name], None
    return Change(f.name, original, None)


def blank_value(row, f: FieldSpec, params, **_) -> Change | None:
    if not isinstance(row.get(f.name), str):
        return None
    original, row[f.name] = row[f.name], params.get("value", "   ")
    return Change(f.name, original, row[f.name])


def missing_field(row, f: FieldSpec, **_) -> Change | None:
    if f.name not in row or row[f.name] is None:
        return None
    original = row.pop(f.name)
    return Change(f.name, original, MISSING, "key removed (visible in JSON and XML; an empty cell in CSV)")


def invalid_type(row, f: FieldSpec, rng, **_) -> Change | None:
    original = row.get(f.name)
    if original is None:
        return None
    if f.type == "email":
        bad = original.replace("@", " at ") if "@" in str(original) else "someone at example.test"
    else:
        bad = rng.choice(_VARIANTS.get(f.type, ["not-a-value"]))
    row[f.name] = bad
    return Change(f.name, original, bad)


def malformed_date(row, f: FieldSpec, rng, **_) -> Change | None:
    if row.get(f.name) is None or f.type not in ("date", "timestamp"):
        return None
    original, row[f.name] = row[f.name], rng.choice(_VARIANTS[f.type])
    return Change(f.name, original, row[f.name])


def out_of_range(row, f: FieldSpec, params, rng, **_) -> Change | None:
    original = row.get(f.name)
    if original is None:
        return None
    mode = params.get("mode", "far")
    sides = [s for s in ("above", "below") if (f.max if s == "above" else f.min) is not None]
    if f.type == "array":
        sides = ["above"] if f.max_items is not None else []
        if (f.min_items or 0) > 0:
            sides.append("below")
    side = params.get("side") if params.get("side") in sides else (rng.choice(sides) if sides else None)
    if side is None:
        return None
    if f.type == "array":
        count = (f.max_items + (1 if mode == "just_outside" else 2)) if side == "above" else f.min_items - 1
        pool = list(f.items.enum) if f.items and f.items.enum else list(original) or ["x"]
        bad = [pool[i % len(pool)] for i in range(count)]
        row[f.name] = bad
        return Change(f.name, original, bad, f"{len(bad)} items")
    bad = _beyond(f, side, mode, rng)
    if bad is None:
        return None
    row[f.name] = bad
    return Change(f.name, original, bad)


def excessive_length(row, f: FieldSpec, params, **_) -> Change | None:
    original = row.get(f.name)
    if not isinstance(original, str) or not original.strip() or f.max_length is None:
        return None
    target = f.max_length + int(params.get("extra", 15))
    bad = _repeat_to(original, target)
    row[f.name] = bad
    return Change(f.name, original, bad, f"{len(bad)} characters, max_length {f.max_length}")


def illegal_characters(row, f: FieldSpec, params, **_) -> Change | None:
    original = row.get(f.name)
    chars = params.get("chars", "<>")
    if not isinstance(original, str) or len(original) <= len(chars):
        return None
    start = max(1, len(original) // 2 - len(chars) // 2)
    bad = original[:start] + chars + original[start + len(chars):]
    row[f.name] = bad
    return Change(f.name, original, bad)


def invalid_enum(row, f: FieldSpec, params, **_) -> Change | None:
    original = row.get(f.name)
    value = params.get("value", "UNKNOWN")
    if original is None:
        return None
    if f.type == "array":
        if not original:
            return None
        row[f.name] = [value, *original[1:]]
    elif original == value:
        return None
    else:
        row[f.name] = value
    return Change(f.name, original, row[f.name])


def broken_foreign_key(row, f: FieldSpec, mutator, rule, rng, **_) -> Change | None:
    rel = mutator.relationship_for(rule.entity, f.name, rule.relationship)
    if rel is None or row.get(f.name) is None:
        return None
    parent_field = mutator.schema.entity(rel.parent).field(rel.parent_key[rel.child_key.index(f.name)])
    taken = mutator.parent_values(rel, parent_field.name)
    for attempt in range(50):
        candidate = mutator.values.value(rel.parent, parent_field, {}, 900000 + attempt, allow_null=False)
        if candidate not in taken and candidate != row[f.name]:
            original, row[f.name] = row[f.name], candidate
            return Change(f.name, original, candidate, f"no {rel.parent} has this key ({rel.relationship_id})")
    return None


def inconsistent(row, f: FieldSpec | None, mutator, rule, rng, params=None, **_) -> Change | None:
    """Break one schema rule while every field stays valid on its own. A compare rule on timestamps
    moves one side to within params["within_minutes"] of the other (3 days unless given)."""
    schema_rule: Rule = mutator.schema_rule(rule.schema_rule)
    near = int(float((params or {})["within_minutes"]) * 60) if (params or {}).get("within_minutes") else None
    entity = mutator.schema.entity(schema_rule.entity)
    fields = {x.name: x for x in entity.fields}
    p = schema_rule.params
    kind = schema_rule.type
    if kind == "compare":
        left, right = fields[p["left"]], fields[p["right"]]
        if row.get(left.name) is None or row.get(right.name) is None:
            return None
        wanted = NEGATE[p["operator"]]
        for moving, other, op in ((left, right, wanted), (right, left, flip(wanted))):
            value = value_satisfying(moving, op, row[other.name], other.type, rng, near)
            if value is not None and value != row[moving.name]:
                original, row[moving.name] = row[moving.name], value
                return Change(moving.name, original, value, schema_rule.params.get("description", "") or _describe(schema_rule))
        return None
    if kind == "conditional_required":
        target, when = fields[p["field"]], p["when"]
        applies = row.get(when["field"]) in when["in"]
        if applies and row.get(target.name) is not None:
            original, row[target.name] = row[target.name], None
            return Change(target.name, original, None, _describe(schema_rule))
        if not applies and p["otherwise"] == "must_be_empty" and row.get(target.name) is None:
            value = mutator.values.value(entity.name, target, row, 800000, allow_null=False)
            row[target.name] = value
            return Change(target.name, None, value, _describe(schema_rule))
        return None
    if kind == "min_age":
        target, reference = fields[p["field"]], fields[p["reference"]]
        on = _day(row.get(reference.name), reference.type)
        if on is None:
            return None
        youngest = _years_before(on, int(p["years"])) + dt.timedelta(days=1)       # one day too young
        candidate = youngest + dt.timedelta(days=rng.randint(0, 200))
        limit = parse_date(target.max) if target.max else None
        if limit and candidate > limit:
            candidate = youngest if youngest <= limit else None
        if candidate is None:
            return None
        original, row[target.name] = row.get(target.name), candidate.isoformat()
        return Change(target.name, original, row[target.name], _describe(schema_rule))
    if kind == "max_duration_minutes":
        start, end = parse_timestamp(row.get(p["start"])), fields[p["end"]]
        if start is None:
            return None
        original = row.get(end.name)
        row[end.name] = (start + dt.timedelta(minutes=int(p["value"]) + 15)).strftime(_TS)
        return Change(end.name, original, row[end.name], _describe(schema_rule))
    if kind in ("derived_product", "derived_sum"):
        target = fields[p["target"]]
        value = to_decimal(row.get(target.name))
        if value is None:
            return None
        step = Decimal(1).scaleb(-(target.scale or 0)) * (1 if kind == "derived_product" else 100)
        bad = value + step if target.max is None or value + step <= to_decimal(target.max) else value - step
        if target.type == "integer":
            bad = int(bad)
        elif target.scale is not None:
            bad = bad.quantize(Decimal(1).scaleb(-target.scale))
        original, row[target.name] = row[target.name], bad
        return Change(target.name, original, bad, _describe(schema_rule))
    return None


# ---- anomaly: valid but unusual --------------------------------------------------------

def value_outlier(row, f: FieldSpec, params, rng, **_) -> Change | None:
    original = row.get(f.name)
    if original is None or f.type not in ("integer", "decimal"):
        return None
    low = to_decimal(params.get("min")) if params.get("min") is not None else None
    high = to_decimal(params.get("max")) if params.get("max") is not None else None
    if low is None or high is None:                                   # default: the top tenth of the range
        fmin, fmax = to_decimal(f.min), to_decimal(f.max)
        low, high = fmax - (fmax - fmin) / 10, fmax
    if f.type == "integer":
        value: Any = rng.randint(int(low), int(high))
    else:
        scale = f.scale if f.scale is not None else 2
        value = Decimal(str(rng.uniform(float(low), float(high)))).quantize(Decimal(1).scaleb(-scale))
    if value == original:
        return None
    row[f.name] = value
    return Change(f.name, original, value, "valid value; derived fields recalculated")


# ---- boundary: valid, exactly at a limit -----------------------------------------------

def boundary_value(row, f: FieldSpec, params, mutator, rule, rng, **_) -> Change | None:
    original = row.get(f.name)
    side = params.get("side") or _first_side(f)
    value: Any = None
    note = ""
    if side == "value":
        value, note = params.get("value"), f"value = {params.get('value')}"
    elif side in ("min", "max"):
        limit = f.min if side == "min" else f.max
        if limit is None:
            return None
        value = _typed_limit(limit, f)
        note = f"{side} = {limit}"
    elif side in ("min_length", "max_length"):
        length = f.min_length if side == "min_length" else f.max_length
        if length is None or not isinstance(original, str) or not original:
            return None
        value, note = _repeat_to(original, length), f"{side} = {length}"
    elif side in ("max_items", "min_items"):
        count = f.max_items if side == "max_items" else f.min_items
        if count is None or not (f.items and f.items.enum):
            return None
        value, note = list(f.items.enum[:count]), f"{side} = {count}"
    elif side == "rule_edge":
        return _rule_edge(row, f, mutator.schema_rule(rule.schema_rule or params.get("rule")))
    if value is None or value == original:
        return None
    row[f.name] = value
    return Change(f.name, original, value, note + "; must pass")


def _rule_edge(row, f: FieldSpec, schema_rule: Rule) -> Change | None:
    p = schema_rule.params
    original = row.get(f.name)
    if schema_rule.type == "min_age" and p["field"] == f.name:
        on = parse_date(str(row.get(p["reference"]) or "")[:10])
        if on is None:
            return None
        value, note = _years_before(on, int(p["years"])).isoformat(), f"age exactly {p['years']} on {p['reference']} ({schema_rule.rule_id} edge)"
    elif schema_rule.type == "compare" and p["left"] == f.name:
        other = row.get(p["right"])
        if other is None:
            return None
        if f.type == "timestamp" and len(str(other)) == 10:          # against a date: its last (or first) second
            value = f"{other}T23:59:59Z" if p["operator"] in ("<=", "<") else f"{other}T00:00:00Z"
        elif p["operator"] in (">=", "<=", "="):
            value = other
        else:
            return None
        note = f"exactly at {p['right']} ({schema_rule.rule_id} edge)"
    else:
        return None
    if value == original:
        return None
    row[f.name] = value
    return Change(f.name, original, value, note + "; must pass")


OPERATIONS: dict[str, Operation] = {
    "NULL_VALUE": null_value, "BLANK_VALUE": blank_value, "MISSING_FIELD": missing_field,
    "INVALID_TYPE": invalid_type, "MALFORMED_DATE": malformed_date, "OUT_OF_RANGE": out_of_range,
    "EXCESSIVE_LENGTH": excessive_length, "ILLEGAL_CHARACTERS": illegal_characters, "INVALID_ENUM": invalid_enum,
    "BROKEN_FOREIGN_KEY": broken_foreign_key, "INCONSISTENT_FIELD_COMBINATION": inconsistent,
    "VALUE_OUTLIER": value_outlier, "BOUNDARY_VALUE": boundary_value,
}


# ---- helpers ----------------------------------------------------------------------------

def _beyond(f: FieldSpec, side: str, mode: str, rng: random.Random) -> Any:
    limit = f.max if side == "above" else f.min
    sign = 1 if side == "above" else -1
    if f.type in ("integer", "decimal"):
        unit = Decimal(1) if f.type == "integer" else Decimal(1).scaleb(-(f.scale or 0))
        span = abs(to_decimal(f.max) - to_decimal(f.min)) if f.min is not None and f.max is not None else Decimal(100)
        steps = 1 if mode == "just_outside" else rng.randint(2, max(3, int(span / unit / 4)))
        value = to_decimal(limit) + sign * unit * steps
        return int(value) if f.type == "integer" else value.quantize(unit)
    if f.type == "date":
        days = 1 if mode == "just_outside" else rng.randint(2, 365)
        return (parse_date(str(limit)[:10]) + dt.timedelta(days=sign * days)).isoformat()
    if f.type == "timestamp":
        moment = parse_timestamp(str(limit))
        if moment is None:
            return None
        seconds = 1 if mode == "just_outside" else rng.randint(3600, 30 * 86400)
        return (moment + dt.timedelta(seconds=sign * seconds)).strftime(_TS)
    return None


def _repeat_to(text: str, length: int) -> str:
    """'Varga' -> 'Varga Varga Varga Va' at exactly `length` characters (only characters already used)."""
    return ((text + " ") * (length // (len(text) + 1) + 2))[:length]


def _typed_limit(limit: Any, f: FieldSpec) -> Any:
    if f.type == "integer":
        return int(limit)
    if f.type == "decimal":
        number = to_decimal(limit)
        return number.quantize(Decimal(1).scaleb(-f.scale)) if f.scale is not None else number
    return limit


def _first_side(f: FieldSpec) -> str | None:
    for side, present in (("min", f.min), ("max", f.max), ("min_length", f.min_length), ("max_length", f.max_length),
                          ("max_items", f.max_items)):
        if present is not None:
            return side
    return None


def _day(value: Any, field_type: str) -> dt.date | None:
    if field_type == "timestamp":
        moment = parse_timestamp(value)
        return moment.date() if moment else None
    return parse_date(value)


def _years_before(day: dt.date, years: int) -> dt.date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def _describe(rule: Rule) -> str:
    return rule.params.get("description") or f"breaks {rule.rule_id} ({rule.type})"
