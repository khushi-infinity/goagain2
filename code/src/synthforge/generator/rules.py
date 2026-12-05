"""Make each generated row obey the schema's rules.

Fields are first made one by one, independently. Then each row-level rule repairs what it
governs, in this order (a later rule can rely on an earlier one):

    conditional_required   when attendee_type is STUDENT, student_id gets a value; otherwise
                           it is emptied if the rule says must_be_empty
    min_age                date_of_birth moved back so the person is old enough on event_date
    max_duration_minutes   end_time set within the allowed minutes after start_time
    compare                shipped_date moved to a few days on or after order_date
    derived_product        line_total = quantity x unit_price

derived_sum (total_amount = sum of the order's line totals) needs the children, so the
builder applies it once every entity has its rows.
"""
from __future__ import annotations

import datetime as dt
import random
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Callable

from ..canonical import Entity, FieldSpec, Rule
from ..dataset.ordering import compare
from ..dataset.values import parse_date, parse_timestamp, to_decimal

ROW_RULE_ORDER = ("conditional_required", "min_age", "max_duration_minutes", "compare", "derived_product")
_NEAR_DAYS = 14                     # how far a moved date may land from the date it is compared with
_NEAR_SECONDS = 3 * 24 * 3600


class RuleError(ValueError):
    """A rule can't be satisfied inside the fields' own limits."""


MakeValue = Callable[[FieldSpec, dict[str, Any]], Any]   # makes a fresh non-empty value for a field


def apply_row_rules(row: dict[str, Any], entity: Entity, rules: list[Rule], rng: random.Random,
                    make_value: MakeValue) -> None:
    fields = {f.name: f for f in entity.fields}
    for kind in ROW_RULE_ORDER:
        for rule in (r for r in rules if r.type == kind):
            p = rule.params
            if kind == "conditional_required":
                _conditional(row, fields[p["field"]], p, make_value)
            elif kind == "min_age":
                _min_age(row, fields[p["field"]], fields[p["reference"]], int(p["years"]), rng)
            elif kind == "max_duration_minutes":
                _max_duration(row, fields[p["start"]], fields[p["end"]], int(p["value"]), rng)
            elif kind == "compare":
                _compare(row, fields[p["left"]], p["operator"], fields[p["right"]], rng, rule.rule_id)
            elif kind == "derived_product":
                derived_product(row, fields[p["target"]], p["operands"])


def apply_derived_sum(rule: Rule, parents: list[dict[str, Any]], children: list[dict[str, Any]],
                      parent_key: list[str], child_key: list[str], target: FieldSpec) -> None:
    """parent.target = sum of child_field over the parent's children (0 when it has none)."""
    totals: dict[tuple, Decimal] = {}
    child_field = rule.params["child_field"]
    for child in children:
        number = to_decimal(child.get(child_field))
        if number is not None:
            key = tuple(child.get(k) for k in child_key)
            totals[key] = totals.get(key, Decimal(0)) + number
    for parent in parents:
        total = totals.get(tuple(parent.get(k) for k in parent_key), Decimal(0))
        parent[target.name] = _as_type(total, target)


# ---- the row-level rules ----------------------------------------------------------------

def _conditional(row, field: FieldSpec, p, make_value: MakeValue) -> None:
    applies = row.get(p["when"]["field"]) in p["when"]["in"]
    if applies and row.get(field.name) is None:
        row[field.name] = make_value(field, row)
    elif not applies and p["otherwise"] == "must_be_empty":
        row[field.name] = None


def _min_age(row, field: FieldSpec, reference: FieldSpec, years: int, rng) -> None:
    born, on = parse_date(row.get(field.name)), _day(row.get(reference.name), reference.type)
    if born is None or on is None:
        return
    latest = _years_before(on, years)
    if born <= latest:
        return
    lowest = max(_years_before(latest, 50), parse_date(field.min) or dt.date.min)
    highest = min(latest, parse_date(field.max) or dt.date.max)
    if lowest > highest:
        raise RuleError(f"{field.name} can't be at least {years} years before {reference.name} inside its limits")
    row[field.name] = (lowest + dt.timedelta(days=rng.randint(0, (highest - lowest).days))).isoformat()


def _max_duration(row, start: FieldSpec, end: FieldSpec, minutes: int, rng) -> None:
    begin, finish = parse_timestamp(row.get(start.name)), parse_timestamp(row.get(end.name))
    if begin is None or (finish is not None and begin < finish <= begin + dt.timedelta(minutes=minutes)):
        return
    step = 15 if minutes >= 15 else 1                       # whole quarter hours look like real slots
    finish = begin + dt.timedelta(minutes=step * rng.randint(1, minutes // step))
    row[end.name] = finish.strftime("%Y-%m-%dT%H:%M:%SZ")


def _compare(row, left: FieldSpec, op: str, right: FieldSpec, rng, rule_id: str) -> None:
    if compare(row.get(left.name), left.type, op, row.get(right.name), right.type) is not False:
        return                                              # already true, or a side is empty
    for moving, other, direction in ((left, right, op), (right, left, flip(op))):
        value = value_satisfying(moving, direction, row.get(other.name), other.type, rng)
        if value is not None:
            row[moving.name] = value
            return
    raise RuleError(f"rule {rule_id}: {left.name} {op} {right.name} can't be met inside the fields' limits")


def derived_product(row, target: FieldSpec, operands: list[str]) -> None:
    numbers = [to_decimal(row.get(name)) for name in operands]
    if None in numbers:
        return
    product = Decimal(1)
    for number in numbers:
        product *= number
    row[target.name] = _as_type(product, target)


# ---- helpers ----------------------------------------------------------------------------

def value_satisfying(field: FieldSpec, op: str, other: Any, other_type: str, rng, near_seconds: int | None = None) -> Any:
    """A value for field so that 'value op other' holds, close to other and inside the field's limits
    (a timestamp within near_seconds of it: 3 days unless given)."""
    if field.type == "date":
        anchor = _day(other, other_type)
        if anchor is None:
            return None
        low, high = _window(op, anchor.toordinal(), _NEAR_DAYS, 1)
        low, high = _clip(low, high, _ordinal(field.min), _ordinal(field.max))
        return None if low is None else dt.date.fromordinal(rng.randint(low, high)).isoformat()
    if field.type == "timestamp":
        anchor = _moment(other, other_type, op)
        if anchor is None:
            return None
        low, high = _window(op, int(anchor.timestamp()), near_seconds or _NEAR_SECONDS, 1)
        low, high = _clip(low, high, _seconds(field.min, True), _seconds(field.max, False))
        if low is None:
            return None
        return dt.datetime.fromtimestamp(rng.randint(low, high), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if field.type in ("integer", "decimal"):
        anchor = to_decimal(other)
        if anchor is None:
            return None
        unit = Decimal(1) if field.type == "integer" else Decimal(1).scaleb(-(field.scale or 0))
        near = max(unit, abs(anchor) / 10)
        low, high = _window(op, anchor, near, unit)
        low, high = _clip(low, high, to_decimal(field.min), to_decimal(field.max))
        if low is None:
            return None
        steps = int((high - low) / unit)
        return _as_type(low + unit * rng.randint(0, max(steps, 0)), field)
    return None


def _window(op: str, anchor, near, unit):
    """The values allowed by 'value op anchor', limited to a window near the anchor."""
    return {">=": (anchor, anchor + near), ">": (anchor + unit, anchor + near), "<=": (anchor - near, anchor),
            "<": (anchor - near, anchor - unit), "=": (anchor, anchor)}.get(op, (None, None))


def _clip(low, high, field_low, field_high):
    if low is None:
        return None, None
    low = low if field_low is None else max(low, field_low)
    high = high if field_high is None else min(high, field_high)
    return (low, high) if low <= high else (None, None)


def flip(op: str) -> str:
    return {">": "<", ">=": "<=", "<": ">", "<=": ">=", "=": "=", "!=": "!="}[op]


def _day(value: Any, field_type: str) -> dt.date | None:
    if field_type == "timestamp":
        moment = parse_timestamp(value)
        return moment.date() if moment else None
    return parse_date(value)


def _moment(value: Any, field_type: str, op: str) -> dt.datetime | None:
    """The other side as a moment. A date counts as its whole day: on or after it starts at
    00:00:00, on or before it ends at 23:59:59 (and strictly after/before skips that day)."""
    if field_type == "timestamp":
        return parse_timestamp(value)
    day = parse_date(value)
    if day is None:
        return None
    start = dt.datetime.combine(day, dt.time.min, dt.timezone.utc)
    return {">=": start, ">": start + dt.timedelta(days=1) - dt.timedelta(seconds=1),
            "<=": start + dt.timedelta(days=1) - dt.timedelta(seconds=1), "<": start}.get(op, start)


def _ordinal(text: Any) -> int | None:
    day = parse_date(str(text)[:10]) if text else None
    return day.toordinal() if day else None


def _seconds(text: Any, start: bool) -> int | None:
    if not text:
        return None
    moment = parse_timestamp(text)
    if moment is None and parse_date(text):
        moment = dt.datetime.combine(parse_date(text), dt.time.min if start else dt.time(23, 59, 59), dt.timezone.utc)
    return int(moment.timestamp()) if moment else None


def _years_before(day: dt.date, years: int) -> dt.date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:                                        # 29 February in a year without one
        return day.replace(year=day.year - years, day=28)


def _as_type(number: Decimal, field: FieldSpec) -> Any:
    if field.type == "integer":
        return int(number.to_integral_value(rounding=ROUND_HALF_UP))
    if field.scale is not None:
        return number.quantize(Decimal(1).scaleb(-field.scale), rounding=ROUND_HALF_UP)
    return number
