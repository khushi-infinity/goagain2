"""Checks of the schema's rules, reported as rule:Rxx.

Root cause only: a rule is checked on a row only when every field it uses passed its own
checks (an order with a malformed order_date fails "type", and R04 is skipped for it), and a
derived sum is skipped for a parent whose children have any finding.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

from ..canonical import CanonicalSchema, Rule
from ..dataset.model import Row
from ..dataset.ordering import compare
from ..dataset.values import parse_date, parse_timestamp, to_decimal
from .findings import Finding


def rule_findings(schema: CanonicalSchema, tables: dict[str, list[Row]],
                  bad_fields: dict[str, dict[int, set[str]]], skip_rows: dict[str, set[int]],
                  rows_with_findings: dict[str, set[int]]) -> list[Finding]:
    """bad_fields: entity -> position -> fields with a finding; skip_rows: positions not to check at all;
    rows_with_findings: positions that already have any finding (a derived sum skips their parents)."""
    findings: list[Finding] = []
    flagged = {name: set(positions) for name, positions in rows_with_findings.items()}
    row_rules = [r for r in schema.rules if r.type != "derived_sum"]
    sum_rules = [r for r in schema.rules if r.type == "derived_sum"]
    for rule in row_rules + sum_rules:                    # sums last: they look at the children's findings
        rows = tables.get(rule.entity)
        if rows is None:
            continue
        entity = schema.entity(rule.entity)
        types = {f.name: f.type for f in entity.fields}
        used = fields_used(rule)
        for position, row in enumerate(rows, start=1):
            if position in skip_rows.get(rule.entity, set()) or used & bad_fields.get(rule.entity, {}).get(position, set()):
                continue
            problem = broken_rule(rule, row, types, schema, tables, flagged)
            if problem:
                findings.append(Finding(f"rule:{rule.rule_id}", rule.entity, position, rule_field(rule), None, problem))
                flagged.setdefault(rule.entity, set()).add(position)
    return findings


def broken_rule(rule: Rule, row: Row, types: dict[str, str], schema, tables, flagged) -> str | None:
    p = rule.params
    if rule.type == "compare":
        result = compare(row.get(p["left"]), types[p["left"]], p["operator"], row.get(p["right"]), types[p["right"]])
        return f"{p['left']} {p['operator']} {p['right']} is false" if result is False else None
    if rule.type == "conditional_required":
        applies = row.get(p["when"]["field"]) in p["when"]["in"]
        empty = row.get(p["field"]) is None or (isinstance(row.get(p["field"]), str) and not row[p["field"]].strip())
        if applies and empty:
            return f"{p['field']} is required when {p['when']['field']} is {row.get(p['when']['field'])}"
        if not applies and p["otherwise"] == "must_be_empty" and not empty:
            return f"{p['field']} must be empty when {p['when']['field']} is {row.get(p['when']['field'])}"
        return None
    if rule.type == "derived_product":
        numbers = [to_decimal(row.get(name)) for name in p["operands"]]
        target = to_decimal(row.get(p["target"]))
        if None in numbers or target is None:
            return None
        product = Decimal(1)
        for number in numbers:
            product *= number
        return None if _same_amount(target, product) else f"{p['target']} {target} is not {' x '.join(p['operands'])} = {product}"
    if rule.type == "max_duration_minutes":
        start, end = parse_timestamp(row.get(p["start"])), parse_timestamp(row.get(p["end"]))
        if start and end and end - start > dt.timedelta(minutes=int(p["value"])):
            return f"{p['end']} is more than {p['value']} minutes after {p['start']}"
        return None
    if rule.type == "min_age":
        born = parse_date(row.get(p["field"]))
        on = _day(row.get(p["reference"]), types.get(p["reference"], "date"))
        if born and on and _age(born, on) < int(p["years"]):
            return f"younger than {p['years']} on {p['reference']} ({_age(born, on)})"
        return None
    if rule.type == "derived_sum":
        return _derived_sum(rule, row, schema, tables, flagged)
    return None


def _derived_sum(rule: Rule, row: Row, schema, tables, flagged) -> str | None:
    rel = next(r for r in schema.relationships if r.relationship_id == rule.params["relationship"])
    groups = _children_by_parent(rel, tables)
    key = tuple(row.get(k) for k in rel.parent_key)
    total, child_flagged = Decimal(0), flagged.get(rel.child, set())
    for position, child in groups.get(key, []):
        if position in child_flagged:
            return None                                       # its lines have findings: skip (root cause)
        number = to_decimal(child.get(rule.params["child_field"]))
        total += number if number is not None else 0
    target = to_decimal(row.get(rule.params["target"]))
    if target is None:
        return None
    return None if _same_amount(target, total) else f"{rule.params['target']} {target} is not the sum {total}"


_GROUPS: dict[tuple, dict] = {}


def _children_by_parent(rel, tables) -> dict[tuple, list[tuple[int, Row]]]:
    """Each parent key's children with their positions (built once per relationship and table)."""
    children = tables.get(rel.child, [])
    cached = _GROUPS.get(rel.relationship_id)
    if cached is None or cached[0] is not children:     # the same list object, not just the same id():
        groups: dict[tuple, list] = {}                     # Python reuses the id of a freed list
        for position, child in enumerate(children, start=1):
            groups.setdefault(tuple(child.get(k) for k in rel.child_key), []).append((position, child))
        cached = _GROUPS[rel.relationship_id] = (children, groups)
    return cached[1]


def fields_used(rule: Rule) -> set[str]:
    p = rule.params
    names = {p.get(k) for k in ("target", "field", "left", "right", "start", "end", "reference")}
    names |= set(p.get("operands") or [])
    if isinstance(p.get("when"), dict):
        names.add(p["when"].get("field"))
    return {n for n in names if isinstance(n, str)}


def rule_field(rule: Rule) -> str | None:
    """The field a broken rule is reported on (end_time for "end_time > start_time")."""
    p = rule.params
    return p.get("target") or p.get("field") or p.get("left") or p.get("end")


def _same_amount(a: Decimal, b: Decimal) -> bool:
    return abs(a - b) <= Decimal("0.005")                     # equal once rounded to the cent


def _day(value: Any, field_type: str) -> dt.date | None:
    if field_type == "timestamp":
        moment = parse_timestamp(value)
        return moment.date() if moment else None
    return parse_date(value)


def _age(born: dt.date, on: dt.date) -> int:
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))
