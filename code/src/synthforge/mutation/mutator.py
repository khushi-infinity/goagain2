"""Step 4: change chosen rows of a valid dataset on purpose, and record every change.

Order of work (the organisers' P02 order):
    1. anomalies        valid but unusual values; the row's derived fields are recalculated
    2. boundary values  valid values exactly at a limit
    3. recalculate      derived sums (order totals) from the children
    4. bad defects      each breaks one check and is not repaired afterwards

Rows are picked at random (seeded), one change per row at most; rows named by record_positions
are kept for their rule. After each change the row is checked: a bad defect must cause exactly
its expected finding and an anomaly or boundary value none, and no change may clash with another
row (a unique value or a key already used). Otherwise the change is undone and another row is
tried. Duplicates are appended at the end of their table; an orphan rule removes a parent that
nothing else points to, so its unchanged children point to nothing.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import random
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..canonical import CanonicalSchema, Entity, FieldSpec, Relationship, Rule
from ..dataset import Dataset
from ..dataset.values import to_decimal
from ..generator.config import GenerationConfig
from ..generator.randomness import Streams
from ..generator.rules import apply_derived_sum, derived_product
from ..generator.values import ValueMaker
from ..profiles import Profile
from .catalog import CATALOG, derived_fields, key_fields, random_target, summing_relationships
from .ledger import LedgerEntry, text
from .operations import OPERATIONS, Change
from .plan import MutationRule, allocate, budget, read_rules, round_half_up, suggested_rules
from .verify import row_problems

CLASS_ORDER = ("anomaly", "boundary_valid", "bad")
Scope = Callable[[MutationRule], "list[int] | None"]


@dataclass
class AllocationLine:
    rule_id: str
    defect_id: str
    entity: str
    case_class: str
    requested: int
    applied: int
    how: str
    note: str = ""


@dataclass
class MutationResult:
    dataset: Dataset
    ledger: list[LedgerEntry]
    allocation: list[AllocationLine]
    budgets: list[dict[str, Any]]
    skipped: list[str] = field(default_factory=list)


class Mutator:
    def __init__(self, dataset: Dataset, config: GenerationConfig, profile: Profile, scope: Scope | None = None) -> None:
        self.schema: CanonicalSchema = dataset.schema
        self.config = config
        self.profile = profile
        self.scope = scope
        self.tables = {e.name: copy.deepcopy(list(dataset.rows(e.name))) for e in dataset.entities()}
        self.base_position = {name: {id(r): i for i, r in enumerate(rows, 1)} for name, rows in self.tables.items()}
        self.streams = Streams(f"{config.seed}|mutation")
        self.values = ValueMaker(config, self.streams)
        self.used: set[int] = set()                       # rows already changed (one change per row)
        self.reserved: dict[int, str] = {}                # rows named by a rule's record_positions -> that rule
        self.ledger: list[LedgerEntry] = []
        self.allocation: list[AllocationLine] = []
        self.budgets: list[dict[str, Any]] = []
        self.skipped: list[str] = []
        self._orphans: dict[str, list[tuple[dict, list[dict]]]] = {}
        self._parent_values: dict[tuple, set] = {}
        self._unique: dict[tuple[str, tuple[str, ...]], Counter] = {}

    # ---- the run -------------------------------------------------------------------------
    def run(self) -> MutationResult:
        rules = self._plan()
        for case_class in CLASS_ORDER:
            if case_class == "bad":
                self._recalculate_sums()
            for rule in (r for r in rules if r.case_class == case_class):
                self._apply(rule)
        positions = {name: {id(r): i for i, r in enumerate(rows, 1)} for name, rows in self.tables.items()}
        for number, entry in enumerate(self.ledger, start=1):
            entry.ledger_id = f"L{number:04d}"
            if entry.row_id is not None:
                entry.record_position = positions.get(entry.entity, {}).get(entry.row_id)
        return MutationResult(Dataset(self.schema, self.tables), self.ledger, self.allocation, self.budgets, self.skipped)

    def _plan(self) -> list[MutationRule]:
        raw = self.config.raw
        config_rules = read_rules(self.schema, raw)
        for rule in config_rules:
            table = self.tables.get(rule.entity, [])
            for p in rule.positions or []:
                if 0 < p <= len(table):
                    self.reserved[id(table[p - 1])] = rule.rule_id
        classes_in_config = {r.case_class for r in config_rules}
        planned: list[MutationRule] = []
        for entity in self.schema.entities:
            rows = len(self.tables.get(entity.name, []))
            if not rows:
                continue
            for case_class in CLASS_ORDER:
                rules = [r for r in config_rules if r.entity == entity.name and r.case_class == case_class]
                rows_budget, pct = budget(raw, self.profile, entity.name, case_class, rows)
                if not rules and rows_budget and case_class not in classes_in_config:
                    rules = suggested_rules(self.schema, self.profile, entity.name, case_class,
                                            self.profile.settings.get("defect_mode"))
                if rows_budget and not rules:
                    source = "the config lists" if case_class in classes_in_config else f"profile {self.profile.profile_id} suggests"
                    self.skipped.append(f"{entity.name}: {rows_budget} {case_class} row(s) asked for, "
                                        f"but {source} no {case_class} defect that fits this table")
                explicit = {r.rule_id: self._explicit_rows(r, rows) for r in rules if r.explicit}
                allocate(rules, rows_budget, explicit)
                for r in rules:
                    if r.defect_id == "ORPHAN_RECORD" and r.explicit:
                        r.how = f"count {r.count or 1} parent(s)"
                if rules or rows_budget:
                    self.budgets.append({"entity": entity.name, "class": case_class, "records": rows,
                                         "percentage": pct, "budget": rows_budget})
                planned += rules
        if self.scope is not None:
            for rule in planned:
                rule.pool = self.scope(rule)
        return planned

    def _explicit_rows(self, rule: MutationRule, rows: int) -> int:
        if rule.defect_id == "ORPHAN_RECORD":
            self._orphans[rule.rule_id] = self._choose_orphans(rule, parents=rule.count or 1)
            return sum(len(children) for _, children in self._orphans[rule.rule_id])
        if rule.positions is not None:
            return len(rule.positions)
        if rule.percentage is not None:
            return round_half_up(rows * rule.percentage / 100)
        return int(rule.count)

    def _free(self, row: dict, rule: MutationRule) -> bool:
        return id(row) not in self.used and self.reserved.get(id(row), rule.rule_id) == rule.rule_id

    # ---- applying one rule ---------------------------------------------------------------
    def _apply(self, rule: MutationRule) -> None:
        kind = CATALOG[rule.defect_id]
        if kind.targets == "stream":
            self._record_allocation(rule, 0, "needs pipeline mode (event streams); not applied in dataset mode")
            return
        if rule.rows <= 0:
            return
        if rule.defect_id == "ORPHAN_RECORD":
            return self._apply_orphans(rule)
        if rule.defect_id in ("DUPLICATE_RECORD", "DUPLICATE_KEY"):
            return self._apply_duplicates(rule)

        rng = self.streams.get("#rule", rule.rule_id, rule.entity)
        entity = self.schema.entity(rule.entity)
        table = self.tables[rule.entity]
        if rule.positions is not None:
            candidates = [table[p - 1] for p in rule.positions if 0 < p <= len(table)]
        else:
            candidates = list(table) if rule.pool is None else [table[p - 1] for p in rule.pool if 0 < p <= len(table)]
            rng.shuffle(candidates)
        applied = 0
        for row in candidates:
            if applied >= rule.rows:
                break
            if self._free(row, rule) and self._try_row(rule, entity, row, rng):
                applied += 1
        self._record_allocation(rule, applied, "" if applied == rule.rows else f"only {applied} rows could take it")

    def _try_row(self, rule: MutationRule, entity: Entity, row: dict, rng: random.Random) -> bool:
        for target_field, schema_rule, path in self._targets(rule, entity, rng)[:6]:
            container = _container(row, path)
            if container is None:                         # the nested object isn't there to change
                continue
            before = copy.deepcopy(row)
            work = rule if schema_rule is None else dataclasses.replace(rule, schema_rule=schema_rule)
            change = OPERATIONS[rule.defect_id](row=container, f=target_field, params=rule.params, rng=rng,
                                                mutator=self, rule=work)
            if change is not None and path and "." in path:
                change.field = path                       # nested: the ledger names the dotted path
            if change is not None and rule.case_class != "bad":
                recalculated = self._recalculate_row(entity, row)
                if rule.defect_id == "VALUE_OUTLIER" and recalculated:
                    change.note = f"valid value; {' and '.join(recalculated)} recalculated"
            if (change is not None and not self._clashes(entity, row, before)
                    and self._verified(work, entity, row, change) and self._keep_parent_total(work, entity, row, before, change)):
                self._index_change(entity, before, row)
                self.used.add(id(row))
                self._log(work, entity, row, change)
                return True
            row.clear()
            row.update(before)
        return False

    def _targets(self, rule: MutationRule, entity: Entity,
                 rng: random.Random) -> list[tuple[FieldSpec | None, str | None, str | None]]:
        """(field, schema rule, dotted path) to try for this row: the rule's own, or fitting ones at random."""
        if rule.defect_id == "INCONSISTENT_FIELD_COMBINATION":
            ids = [rule.schema_rule] if rule.schema_rule else [r.rule_id for r in self.schema.rules if r.entity == entity.name]
            rng.shuffle(ids)
            return [(None, rid, None) for rid in ids]
        if rule.field:
            return [(entity.field_at(rule.field), rule.schema_rule, rule.field)]
        keys = key_fields(self.schema, entity)
        if rule.defect_id == "BROKEN_FOREIGN_KEY":
            summing = summing_relationships(self.schema)
            links = [r for r in self.schema.relationships if r.child == entity.name
                     and (rule.relationship is None or r.relationship_id == rule.relationship)]
            links.sort(key=lambda r: r.relationship_id in summing)        # links no total depends on first
            return [(entity.field(r.child_key[0]), None, r.child_key[0]) for r in links]
        derived = derived_fields(self.schema, entity)
        fitting = [f for f in entity.fields if random_target(rule.defect_id, f, entity, keys, derived)]
        rng.shuffle(fitting)
        return [(f, None, f.name) for f in fitting]

    def _verified(self, rule: MutationRule, entity: Entity, row: dict, change: Change) -> bool:
        problems = row_problems(row, entity, self.schema)
        if rule.case_class != "bad" or rule.defect_id == "BROKEN_FOREIGN_KEY":
            return not problems
        if rule.defect_id == "INCONSISTENT_FIELD_COMBINATION" and self.schema_rule(rule.schema_rule).type == "derived_sum":
            return not problems and self._claim_children(rule, row)
        return problems == {self._expected_check(rule, entity, change.field)}

    def _expected_check(self, rule: MutationRule, entity: Entity, field_name: str | None) -> str:
        if rule.defect_id == "INCONSISTENT_FIELD_COMBINATION":
            return f"rule:{rule.schema_rule}"
        if rule.defect_id == "OUT_OF_RANGE" and field_name and entity.field_at(field_name).type == "array":
            return "array_size"
        return CATALOG[rule.defect_id].expected_check

    def _log(self, rule: MutationRule, entity: Entity, row: dict, change: Change) -> None:
        scale = entity.field_at(change.field).scale if change.field and entity.has_field(change.field) else None
        self.ledger.append(LedgerEntry(
            config_rule_id=rule.rule_id, case_class=rule.case_class, defect_id=rule.defect_id, entity=entity.name,
            record_ref=self._ref(entity, row), field=change.field, original_value=text(change.original, scale),
            injected_value=text(change.injected, scale),
            expected_check="none" if rule.case_class == "boundary_valid" else self._expected_check(rule, entity, change.field),
            notes=change.note, row_id=id(row)))

    # ---- no clashes with other rows -------------------------------------------------------
    def _unique_sets(self, entity: Entity) -> list[tuple[str, ...]]:
        sets = [tuple(entity.primary_key)] if entity.primary_key else []
        return sets + [(f.name,) for f in entity.fields if f.unique and (f.name,) not in sets]

    def _index(self, entity: Entity, cols: tuple[str, ...]) -> Counter:
        key = (entity.name, cols)
        if key not in self._unique:
            self._unique[key] = Counter(_key(r, cols) for r in self.tables[entity.name])
        return self._unique[key]

    def _clashes(self, entity: Entity, row: dict, before: dict) -> bool:
        """Would the changed row reuse a unique value or a key that another row already has?"""
        for cols in self._unique_sets(entity):
            new, old = _key(row, cols), _key(before, cols)
            if new != old and None not in new and self._index(entity, cols)[new] > 0:
                return True
        return False

    def _index_change(self, entity: Entity, before: dict, row: dict) -> None:
        for cols in self._unique_sets(entity):
            if (entity.name, cols) in self._unique:
                index = self._unique[(entity.name, cols)]
                index[_key(before, cols)] -= 1
                index[_key(row, cols)] += 1

    def _forget_index(self, entity: str) -> None:
        self._unique = {k: v for k, v in self._unique.items() if k[0] != entity}

    # ---- broken links and the totals that depend on them ----------------------------------
    def _keep_parent_total(self, rule: MutationRule, entity: Entity, row: dict, before: dict, change: Change) -> bool:
        """A child moved away from its parent would make the parent's total wrong too (a second
        finding). So the parent's total is recalculated over its remaining children, and the
        parent is left alone afterwards. Not possible if the parent has no other children."""
        if rule.defect_id != "BROKEN_FOREIGN_KEY":
            return True
        rel = self.relationship_for(entity.name, change.field, rule.relationship)
        sums = [r for r in self.schema.rules if r.type == "derived_sum" and r.params.get("relationship") == rel.relationship_id]
        if not sums:
            return True
        old_key = tuple(before.get(k) for k in rel.child_key)
        parent = next((p for p in self.tables.get(rel.parent, []) if tuple(p.get(k) for k in rel.parent_key) == old_key), None)
        siblings = [c for c in self.tables[rel.child] if c is not row and tuple(c.get(k) for k in rel.child_key) == old_key]
        if parent is None or not siblings or not self._free(parent, rule):
            return False
        parent_entity = self.schema.entity(rel.parent)
        parent_before = copy.deepcopy(parent)
        for s in sums:
            apply_derived_sum(s, [parent], siblings, rel.parent_key, rel.child_key, parent_entity.field(s.params["target"]))
        if row_problems(parent, parent_entity, self.schema):
            parent.clear()
            parent.update(parent_before)
            return False
        self.used.add(id(parent))
        targets = " and ".join(s.params["target"] for s in sums)
        change.note += f"; the {targets} of {rel.parent} row {self._ref(parent_entity, parent)} recalculated without it"
        return True

    # ---- duplicates and orphans ----------------------------------------------------------
    def _apply_duplicates(self, rule: MutationRule) -> None:
        rng = self.streams.get("#rule", rule.rule_id, rule.entity)
        entity = self.schema.entity(rule.entity)
        table = self.tables[rule.entity]
        sources = [r for r in table if self._free(r, rule)]
        rng.shuffle(sources)
        applied = 0
        for source in sources:
            if applied >= rule.rows:
                break
            copy_row = copy.deepcopy(source)
            note = "exact copy appended at end of entity"
            if rule.defect_id == "DUPLICATE_KEY":
                if not entity.primary_key:
                    break
                changed = self._change_non_key(entity, copy_row, rng)
                if changed is None:
                    continue
                note = f"same key as an earlier row, {changed}; appended at end of entity"
            table.append(copy_row)
            self._forget_index(entity.name)
            self.used.update({id(source), id(copy_row)})
            self.ledger.append(LedgerEntry(rule.rule_id, rule.case_class, rule.defect_id, entity.name, self._ref(entity, source),
                                           expected_check=CATALOG[rule.defect_id].expected_check, notes=note, row_id=id(copy_row)))
            applied += 1
        self._record_allocation(rule, applied, "" if applied == rule.rows else f"only {applied} rows could take it")

    def _change_non_key(self, entity: Entity, row: dict, rng: random.Random) -> str | None:
        keys = key_fields(self.schema, entity)
        options = [f for f in entity.fields if f.name not in keys and f.type not in ("array", "object")]
        rng.shuffle(options)
        for f in options:
            for attempt in range(10):
                value = self.values.value(entity.name, f, row, 700000 + attempt, allow_null=False)
                if value != row.get(f.name):
                    before, row[f.name] = row.get(f.name), value
                    return f"{f.name} {text(before, f.scale)} -> {text(value, f.scale)}"
        return None

    def _choose_orphans(self, rule: MutationRule, parents: int | None = None, rows: int | None = None) -> list[tuple[dict, list[dict]]]:
        """Parents to remove: `parents` of them, or as many as give `rows` orphaned children.
        Only parents that nothing else points to, whose children are all still unchanged."""
        rel = self._relationship(rule.relationship)
        rng = self.streams.get("#rule", rule.rule_id, "orphans")
        others = [r for r in self.schema.relationships if r.parent == rel.parent and r is not rel]
        referenced = {tuple(c.get(k) for k in r.child_key) for r in others for c in self.tables.get(r.child, [])}
        children_of: dict[tuple, list[dict]] = {}
        for child in self.tables.get(rel.child, []):
            children_of.setdefault(tuple(child.get(k) for k in rel.child_key), []).append(child)
        candidates = []
        for parent in self.tables.get(rel.parent, []):
            key = tuple(parent.get(k) for k in rel.parent_key)
            kids = children_of.get(key, [])
            if kids and key not in referenced and self._free(parent, rule) and all(self._free(c, rule) for c in kids):
                candidates.append((parent, kids))
        rng.shuffle(candidates)
        chosen, orphaned = [], 0
        for parent, kids in candidates:
            if parents is not None and len(chosen) >= parents:
                break
            if rows is not None and orphaned + len(kids) > rows:
                continue
            chosen.append((parent, kids))
            orphaned += len(kids)
            self.used.update({id(parent), *map(id, kids)})
            if rows is not None and orphaned == rows:
                break
        return chosen

    def _apply_orphans(self, rule: MutationRule) -> None:
        if rule.rule_id not in self._orphans:                 # a weighted rule: as many parents as fill its rows
            self._orphans[rule.rule_id] = self._choose_orphans(rule, rows=rule.rows)
        rel = self._relationship(rule.relationship)
        parent_entity, child_entity = self.schema.entity(rel.parent), self.schema.entity(rel.child)
        applied = 0
        for parent, children in self._orphans[rule.rule_id]:
            self.tables[rel.parent] = [r for r in self.tables[rel.parent] if r is not parent]
            self._forget_index(rel.parent)
            self.ledger.append(LedgerEntry(rule.rule_id, rule.case_class, rule.defect_id, rel.parent, self._ref(parent_entity, parent),
                                           expected_check="none",
                                           notes=f"parent row removed from output; {len(children)} {rel.child} row(s) orphaned"))
            for child in children:
                key = "|".join(text(child.get(k)) for k in rel.child_key)
                self.ledger.append(LedgerEntry(rule.rule_id, rule.case_class, rule.defect_id, rel.child, self._ref(child_entity, child),
                                               field=",".join(rel.child_key), original_value=key, injected_value=key,
                                               expected_check="referential_integrity",
                                               notes="unchanged row whose parent was removed", row_id=id(child)))
                applied += 1
        self._record_allocation(rule, applied, "" if applied >= rule.rows else f"only {applied} rows could take it")

    # ---- derived fields ------------------------------------------------------------------
    def _recalculate_row(self, entity: Entity, row: dict) -> list[str]:
        """Recalculate this row's derived fields; returns what changes as a result (for the ledger note)."""
        changed = []
        for rule in self.schema.rules:
            if rule.entity == entity.name and rule.type == "derived_product":
                derived_product(row, entity.field(rule.params["target"]), rule.params["operands"])
                changed.append(rule.params["target"])
        for rule in (r for r in self.schema.rules if r.type == "derived_sum"):
            rel = self._relationship(rule.params["relationship"])
            if rel.child == entity.name and rule.params["child_field"] in changed:
                parent = "|".join(text(row.get(k)) for k in rel.child_key)
                changed.append(f"the {rule.params['target']} of {rel.parent} row {parent}")
        return changed

    def _recalculate_sums(self) -> None:
        for rule in (r for r in self.schema.rules if r.type == "derived_sum"):
            rel = self._relationship(rule.params["relationship"])
            if rel.parent in self.tables and rel.child in self.tables:
                target = self.schema.entity(rule.entity).field(rule.params["target"])
                apply_derived_sum(rule, self.tables[rel.parent], self.tables[rel.child], rel.parent_key, rel.child_key, target)

    def _claim_children(self, rule: MutationRule, parent: dict) -> bool:
        """A broken derived sum is only reported if the parent's children are clean: keep them clean."""
        schema_rule = self.schema_rule(rule.schema_rule)
        rel = self._relationship(schema_rule.params["relationship"])
        key = tuple(parent.get(k) for k in rel.parent_key)
        children = [c for c in self.tables.get(rel.child, []) if tuple(c.get(k) for k in rel.child_key) == key]
        if any(not self._free(c, rule) for c in children):
            return False
        total = sum((to_decimal(c.get(schema_rule.params["child_field"])) or 0 for c in children), 0)
        if to_decimal(parent.get(schema_rule.params["target"])) == total:
            return False
        self.used.update(map(id, children))
        return True

    # ---- lookups used by the operations --------------------------------------------------
    def schema_rule(self, rule_id: str | None) -> Rule:
        return next(r for r in self.schema.rules if r.rule_id == rule_id)

    def relationship_for(self, entity: str, field_name: str, rel_id: str | None) -> Relationship | None:
        for rel in self.schema.relationships:
            if rel.child == entity and field_name in rel.child_key and rel_id in (None, rel.relationship_id):
                return rel
        return None

    def parent_values(self, rel: Relationship, field_name: str) -> set:
        key = (rel.relationship_id, field_name)
        if key not in self._parent_values:
            self._parent_values[key] = {p.get(field_name) for p in self.tables.get(rel.parent, [])}
        return self._parent_values[key]

    def _relationship(self, rel_id: str | None) -> Relationship:
        return next(r for r in self.schema.relationships if r.relationship_id == rel_id)

    def _ref(self, entity: Entity, row: dict) -> str:
        if entity.primary_key:
            return "|".join(text(row.get(k)) for k in entity.primary_key)
        return str(self.base_position[entity.name].get(id(row), ""))

    def _record_allocation(self, rule: MutationRule, applied: int, note: str) -> None:
        self.allocation.append(AllocationLine(rule.rule_id, rule.defect_id, rule.entity, rule.case_class,
                                              rule.rows, applied, rule.how, note))


def _container(row: dict, path: str | None) -> dict | None:
    """The dict that holds the field at this dotted path: the row itself for a top-level field,
    the nested object for "vehicle.make" (None if that object is missing)."""
    if not path or "." not in path:
        return row
    for step in path.split(".")[:-1]:
        row = row.get(step) if isinstance(row, dict) else None
    return row if isinstance(row, dict) else None


def _key(row: dict, cols: tuple[str, ...]) -> tuple:
    return tuple(json.dumps(v, sort_keys=True, default=str) if isinstance(v, (list, dict)) else v
                 for v in (row.get(c) for c in cols))
