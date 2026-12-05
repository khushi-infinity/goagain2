"""Build the full volume of valid rows, entity by entity, parents before children.

For each entity:
    1. how many rows      volume: a fixed number, or per parent (min..max children, or a
                          chance of one child); with no volume entry, 10 rows
    2. each row's fields  keys first, then foreign keys, then every other field (values.py)
       primary keys       numbered when the pattern allows (SUP-001), otherwise random and unique;
                          a key made of the parent's key plus a number counts 1, 2, 3 per parent
       foreign keys       the driving parent's key, or a random existing parent
                          (optional ones are empty at the config's optional_parent null_rate)
       copied values      a decimal field with the same name as one in the referenced parent takes
                          the parent's value: order_items.unit_price is the product's unit_price
       unique fields      redrawn until unique
    3. the row's rules    rules.py repairs what each rule governs
At the end, derived sums (an order's total = sum of its lines) are filled in from the children.
"""
from __future__ import annotations

import math
from typing import Any

from ..canonical import CanonicalSchema, Entity, FieldSpec, Relationship, parent_first
from ..dataset import Dataset, Row
from .config import ConfigError, GenerationConfig
from .patterns import fixed_prefix_digits
from .randomness import Streams
from .rules import apply_derived_sum, apply_row_rules
from .values import ValueMaker

DEFAULT_ROWS = 10
DEFAULT_OPTIONAL_PARENT_NULL_RATE = 0.10
UNIQUE_ATTEMPTS = 200


class GenerationError(ValueError):
    """The schema and config can't produce valid rows (e.g. too few unique values)."""


class Builder:
    def __init__(self, schema: CanonicalSchema, config: GenerationConfig) -> None:
        self.schema = schema
        self.config = config
        self.streams = Streams(config.seed)
        self.values = ValueMaker(config, self.streams)
        self.rows: dict[str, list[Row]] = {}
        unknown = set(config.volume) - {e.name for e in schema.entities}
        if unknown:
            raise ConfigError(f"volume names entities not in the schema: {', '.join(sorted(unknown))}")

    def build(self) -> Dataset:
        for entity in parent_first(self.schema):
            self.rows[entity.name] = self._entity_rows(entity)
        for rule in (r for r in self.schema.rules if r.type == "derived_sum"):
            rel = self._relationship(rule.params["relationship"])
            target = self.schema.entity(rule.entity).field(rule.params["target"])
            apply_derived_sum(rule, self.rows[rel.parent], self.rows[rel.child], rel.parent_key, rel.child_key, target)
        return Dataset(self.schema, self.rows)

    # ---- one entity ----------------------------------------------------------------------
    def _entity_rows(self, entity: Entity) -> list[Row]:
        driver, parents_per_row = self._plan(entity)
        links = [r for r in self.schema.relationships if r.child == entity.name and r is not driver]
        rules = [r for r in self.schema.rules if r.entity == entity.name and r.type != "derived_sum"]
        rule_rng = self.streams.get(entity.name, "#rules")
        seen: dict[str, set] = {}
        position_in_parent: dict[tuple, int] = {}
        one_to_one_pool = {r.relationship_id: self._shuffled_parents(r) for r in links if r.cardinality == "one_to_one"}
        rows: list[Row] = []

        for index, parent in enumerate(parents_per_row):
            row: Row = {}
            preset: dict[str, Any] = {}
            if driver is not None:                          # the parent this row belongs to
                preset.update(zip(driver.child_key, (parent[k] for k in driver.parent_key)))
                group = tuple(preset[k] for k in driver.child_key)
                position_in_parent[group] = position_in_parent.get(group, 0) + 1
            for rel in links:                               # other parents: picked at random
                preset.update(self._pick_parent(entity, rel, one_to_one_pool.get(rel.relationship_id)))
            for rel in ([driver] if driver else []) + links:
                preset.update(self._copied_from_parent(entity, rel, preset))

            for field in entity.fields:
                if field.name in preset:
                    row[field.name] = preset[field.name]
                elif field.name in entity.primary_key:
                    row[field.name] = self._key_value(entity, field, {**preset, **row}, index, driver, position_in_parent)
                else:
                    row[field.name] = self._field_value(entity, field, row, index, seen)

            apply_row_rules(row, entity, rules, rule_rng,
                            lambda f, r, i=index: self.values.value(entity.name, f, r, i, allow_null=False))
            rows.append(row)
        self._check_keys_unique(entity, rows)
        return rows

    def _plan(self, entity: Entity) -> tuple[Relationship | None, list[Row | None]]:
        """The relationship that drives the row count (if any) and each row's parent row."""
        spec = self.config.volume.get(entity.name)
        if spec is None:
            return None, [None] * DEFAULT_ROWS
        if isinstance(spec, int) and not isinstance(spec, bool):
            return None, [None] * spec
        if isinstance(spec, dict) and isinstance(spec.get("rows"), int):
            return None, [None] * spec["rows"]
        if not isinstance(spec, dict) or "relationship" not in spec:
            raise ConfigError(f"volume.{entity.name}: give a number, or a relationship with per_parent "
                              "or per_parent_probability")
        rel = self._relationship(spec["relationship"])
        if rel.child != entity.name:
            raise ConfigError(f"volume.{entity.name}: {rel.relationship_id} is not a relationship into {entity.name}")
        rng = self.streams.get(entity.name, "#volume")
        parents: list[Row | None] = []
        for parent in self.rows[rel.parent]:
            if "per_parent_probability" in spec:
                count = 1 if rng.random() < float(spec["per_parent_probability"]) else 0
            elif "per_parent" in spec:
                per = spec["per_parent"]
                count = per if isinstance(per, int) else rng.randint(int(per.get("min", 0)), int(per.get("max", 1)))
            else:
                raise ConfigError(f"volume.{entity.name}: give per_parent or per_parent_probability")
            parents += [parent] * count
        return rel, parents

    # ---- keys and values -----------------------------------------------------------------
    def _key_value(self, entity, field: FieldSpec, row, index, driver, position_in_parent) -> Any:
        key = entity.primary_key
        rest = set(key) - {field.name}                      # a key made of the parent's key plus this number
        if driver is not None and field.type == "integer" and rest and rest <= set(driver.child_key):
            group = tuple(row.get(k) for k in driver.child_key)
            return position_in_parent[group]                 # line_no: 1, 2, 3 within each order
        if len(key) == 1 and field.type == "integer" and not self.config.distribution(entity.name, field.name):
            return int(field.min or 1) + index
        numbered = fixed_prefix_digits(field.pattern) if field.pattern and len(key) == 1 else None
        if numbered and index + 1 < 10 ** numbered[1]:
            value = f"{numbered[0]}{index + 1:0{numbered[1]}d}"    # SUP-001, SUP-002, ...
            self._key_seen(entity, field).add(value)
            return value
        return self._field_value(entity, field, row, index, None, unique=True)

    def _field_value(self, entity, field: FieldSpec, row, index, seen, unique: bool = False) -> Any:
        if not (unique or field.unique):
            return self.values.value(entity.name, field, row, index)
        used = (seen or {}).setdefault(field.name, set()) if seen is not None else self._key_seen(entity, field)
        for _ in range(UNIQUE_ATTEMPTS):
            value = self.values.value(entity.name, field, row, index, allow_null=not unique)
            if value is None or value not in used:
                if value is not None:
                    used.add(value)
                return value
        raise GenerationError(f"{entity.name}.{field.name}: couldn't find {index + 1} different values; "
                              "widen its limits or pattern, or lower the volume")

    def _key_seen(self, entity, field) -> set:
        return self.__dict__.setdefault("_keys", {}).setdefault((entity.name, field.name), set())

    def _pick_parent(self, entity: Entity, rel: Relationship, pool: list[Row] | None) -> dict[str, Any]:
        rng = self.streams.get(entity.name, f"#parent:{rel.relationship_id}")
        spec = self.config.distribution(entity.name, rel.child_key[0]) or {}
        optional = rel.optional_parent or not all(entity.field(k).required for k in rel.child_key)
        null_rate = float(spec.get("null_rate", DEFAULT_OPTIONAL_PARENT_NULL_RATE)) if optional else 0.0
        parents = self.rows.get(rel.parent) or []
        if not parents or rng.random() < null_rate:
            if not optional:
                raise GenerationError(f"{entity.name}: {rel.relationship_id} needs a {rel.parent} row, but there are none")
            return dict.fromkeys(rel.child_key)
        if pool is not None:                                # one-to-one: each parent used once
            if not pool:
                raise GenerationError(f"{entity.name}: more rows than {rel.parent} rows in one-to-one {rel.relationship_id}")
            parent = pool.pop()
        else:
            parent = rng.choice(parents)
        return dict(zip(rel.child_key, (parent[k] for k in rel.parent_key)))

    def _copied_from_parent(self, entity: Entity, rel: Relationship, preset: dict[str, Any]) -> dict[str, Any]:
        """Decimal fields the child shares by name with the parent it points at (prices)."""
        key = tuple(preset.get(k) for k in rel.child_key)
        if None in key:
            return {}
        parent = self._parent_index(rel).get(key)
        parent_entity = self.schema.entity(rel.parent)
        shared = [f.name for f in entity.fields if f.type == "decimal" and f.name not in rel.child_key
                  and any(p.name == f.name and p.type == "decimal" for p in parent_entity.fields)]
        return {name: parent[name] for name in shared if parent and parent.get(name) is not None}

    def _parent_index(self, rel: Relationship) -> dict[tuple, Row]:
        cache = self.__dict__.setdefault("_parent_indexes", {})
        if rel.relationship_id not in cache:
            cache[rel.relationship_id] = {tuple(p.get(k) for k in rel.parent_key): p for p in self.rows[rel.parent]}
        return cache[rel.relationship_id]

    def _shuffled_parents(self, rel: Relationship) -> list[Row]:
        pool = list(self.rows.get(rel.parent) or [])
        self.streams.get(rel.child, f"#pool:{rel.relationship_id}").shuffle(pool)
        return pool

    def _relationship(self, relationship_id: str) -> Relationship:
        for rel in self.schema.relationships:
            if rel.relationship_id == relationship_id:
                return rel
        raise ConfigError(f"unknown relationship {relationship_id!r}")

    @staticmethod
    def _check_keys_unique(entity: Entity, rows: list[Row]) -> None:
        if not entity.primary_key:
            return
        keys = [tuple(r.get(k) for k in entity.primary_key) for r in rows]
        if len(set(keys)) != len(keys):
            raise GenerationError(f"{entity.name}: primary key values repeat")


def expected_children(spec: Any, parents: int) -> tuple[int, int]:
    """The smallest and largest number of rows a volume entry allows (used by the validator)."""
    if isinstance(spec, int):
        return spec, spec
    if isinstance(spec, dict) and isinstance(spec.get("rows"), int):
        return spec["rows"], spec["rows"]
    if isinstance(spec, dict) and "per_parent_probability" in spec:
        return 0, parents
    per = spec.get("per_parent") if isinstance(spec, dict) else None
    if isinstance(per, int):
        return per * parents, per * parents
    if isinstance(per, dict):
        return int(per.get("min", 0)) * parents, int(per.get("max", 1)) * parents
    return 0, math.inf
