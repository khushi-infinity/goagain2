"""How many rows each mutation rule gets (How_To_Use_Data.md, Part C).

    budget      per table and class: round_half_up(rows x percentage / 100), where the percentage
                comes from (first found) the config's entity entry, its dataset entry, then the profile
    rules       from the config's defects[] and boundary_cases[]; if the config lists none for a
                table with a budget, the profile's suggested defects are used, on any fitting field
    explicit    a rule's own count, percentage or record_positions takes its rows first
                (an orphan rule's rows are the children of the parents it removes)
    weighted    the rest of the budget is shared by weight, largest remainder first

Example (P02, orders, 80 rows, 12%): budget 10; D09 count 2 and D10's two orphaned orders take 4;
the five weight-1 rules share 6: 1.2 each -> 1 each, and the one left over goes to the first.
"""
from __future__ import annotations

import math
import dataclasses
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..canonical import CanonicalSchema
from ..profiles import Profile
from .catalog import CATALOG, can_take, summing_relationships

PCT_KEYS = {"bad": "bad_pct", "anomaly": "anomaly_pct", "boundary_valid": "boundary_valid_pct"}


class PlanError(ValueError):
    """A defect rule in the config can't be planned (unknown defect, entity, field or rule)."""


@dataclass
class MutationRule:
    rule_id: str                      # D01, A01, BV01 from the config, or P01... for profile suggestions
    defect_id: str
    case_class: str                   # bad | anomaly | boundary_valid
    entity: str                       # the table whose rows it changes (children for an orphan rule)
    field: str | None = None          # None: any fitting field, picked per row
    relationship: str | None = None
    schema_rule: str | None = None    # Rxx for INCONSISTENT_FIELD_COMBINATION and rule edges
    params: dict[str, Any] = dataclasses.field(default_factory=dict)
    count: int | None = None
    percentage: float | None = None
    positions: list[int] | None = None
    weight: float | None = None
    pool: list[int] | None = None     # the only record positions it may change (api mode: its group of cases)
    rows: int = 0                     # rows allocated by the plan
    how: str = ""                     # how they were allocated, for the report

    @property
    def explicit(self) -> bool:
        return self.count is not None or self.percentage is not None or self.positions is not None


def round_half_up(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def read_rules(schema: CanonicalSchema, raw: dict[str, Any]) -> list[MutationRule]:
    """The config's defects[] and boundary_cases[] as rules (checked against the schema)."""
    rules = []
    for item in raw.get("defects") or []:
        rules.append(_rule(schema, item, item.get("defect_id")))
    for item in raw.get("boundary_cases") or []:
        rules.append(_rule(schema, item, "BOUNDARY_VALUE"))
    return rules


def _rule(schema: CanonicalSchema, item: dict[str, Any], defect_id: str | None) -> MutationRule:
    rule_id = str(item.get("id") or defect_id)
    kind = CATALOG.get(defect_id or "")
    if kind is None:
        raise PlanError(f"{rule_id}: unknown defect_id {defect_id!r}")
    target = item.get("target") or {}
    entity = target.get("entity")
    relationship = target.get("relationship")
    if kind.targets == "relationship" or (relationship and not entity):
        rel = next((r for r in schema.relationships if r.relationship_id == relationship), None)
        if rel is None:
            raise PlanError(f"{rule_id}: unknown relationship {relationship!r}")
        entity = rel.child
    if entity not in {e.name for e in schema.entities}:
        raise PlanError(f"{rule_id}: unknown entity {entity!r}")
    field_name = target.get("field")
    if field_name and not schema.entity(entity).has_field(field_name):
        raise PlanError(f"{rule_id}: {entity} has no field {field_name!r}")
    schema_rule = target.get("rule") or (item.get("params") or {}).get("rule")
    if kind.targets == "rule" and schema_rule not in {r.rule_id for r in schema.rules}:
        raise PlanError(f"{rule_id}: unknown rule {schema_rule!r}")
    quantity = [k for k in ("count", "percentage", "record_positions") if k in item]
    return MutationRule(
        rule_id=rule_id, defect_id=defect_id, case_class=kind.case_class, entity=entity, field=field_name,
        relationship=relationship, schema_rule=schema_rule, params=dict(item.get("params") or {}),
        count=item.get("count"), percentage=item.get("percentage"), positions=item.get("record_positions"),
        weight=item.get("weight", None if quantity else 1),
    )


def budget(raw: dict[str, Any], profile: Profile, entity: str, case_class: str, rows: int) -> tuple[int, float]:
    """(rows, percentage) for one table and class, by precedence entity > dataset > profile."""
    key = PCT_KEYS[case_class]
    mix = raw.get("quality_mix") or {}
    for level in ((mix.get("entities") or {}).get(entity) or {}, mix.get("dataset") or {}, profile.quality_mix):
        if isinstance(level.get(key), (int, float)):
            return round_half_up(rows * level[key] / 100), float(level[key])
    return 0, 0.0


def suggested_rules(schema: CanonicalSchema, profile: Profile, entity: str, case_class: str,
                    mode: str | None) -> list[MutationRule]:
    """The profile's suggested defects of this class that this table can take, as weighted rules.
    A broken link goes on a relationship that no total depends on, when there is one."""
    table = schema.entity(entity)
    rules = []
    for number, item in enumerate(profile.suggested_defects, start=1):
        kind = CATALOG.get(item.get("defect_id", ""))
        if kind is None or kind.case_class != case_class or not can_take(schema, kind.defect_id, table):
            continue
        params = dict(item.get("params") or {})
        if mode and item["defect_id"] == "OUT_OF_RANGE":
            params.setdefault("mode", mode)
        relationship = None
        if kind.targets == "relationship" or kind.defect_id == "BROKEN_FOREIGN_KEY":
            summing = summing_relationships(schema)
            links = sorted((r for r in schema.relationships if r.child == entity), key=lambda r: r.relationship_id in summing)
            relationship = links[0].relationship_id
        rules.append(MutationRule(f"P{number:02d}", kind.defect_id, case_class, entity, relationship=relationship,
                                  params=params, weight=float(item.get("weight", 1))))
    return rules


def allocate(rules: list[MutationRule], budget_rows: int, explicit_rows: dict[str, int]) -> None:
    """Fill rule.rows: explicit rules first (explicit_rows gives their sizes), the rest by weight."""
    used = 0
    for rule in rules:
        if rule.explicit:
            rule.rows = explicit_rows[rule.rule_id]
            rule.how = ("record_positions" if rule.positions is not None
                        else "percentage" if rule.percentage is not None else "count")
            used += rule.rows
    weighted = [r for r in rules if not r.explicit and (r.weight or 0) > 0]
    left = max(0, budget_rows - used)
    total = sum(r.weight for r in weighted)
    if not weighted or not total:
        return
    shares = [left * r.weight / total for r in weighted]
    for rule, share in zip(weighted, shares):
        rule.rows = math.floor(share)
        rule.how = f"weight {rule.weight:g}"
    rest = left - sum(r.rows for r in weighted)
    order = sorted(range(len(weighted)), key=lambda i: (-(shares[i] - math.floor(shares[i])), i))
    for i in order[:rest]:
        weighted[i].rows += 1
