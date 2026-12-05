"""What the validator would say about one row on its own: field checks and row-level rules.

Every mutation is checked with this right after it is made: a bad defect must cause exactly
its expected check, an anomaly or boundary value must cause none. If not, the change is
undone and another row is tried, so the ledger always matches what the validator finds.
"""
from __future__ import annotations

from typing import Any

from ..canonical import CanonicalSchema, Entity
from ..validator.field_checks import check_value
from ..validator.rule_checks import broken_rule, fields_used


def row_problems(row: dict[str, Any], entity: Entity, schema: CanonicalSchema) -> set[str]:
    problems: set[str] = set()
    bad_fields: set[str] = set()
    for field in entity.fields:
        problem = check_value(row.get(field.name), field, field.name in row)
        if problem:
            problems.add(problem[0])
            bad_fields.add(field.name)
    if row.keys() - {f.name for f in entity.fields}:
        problems.add("unknown_field")
    types = {f.name: f.type for f in entity.fields}
    for rule in schema.rules:
        if rule.entity != entity.name or rule.type == "derived_sum" or fields_used(rule) & bad_fields:
            continue
        if broken_rule(rule, row, types, schema, {}, {}):
            problems.add(f"rule:{rule.rule_id}")
    return problems
