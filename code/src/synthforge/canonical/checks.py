"""Consistency checks on a canonical schema.

The Pydantic models check each piece on its own (types, required keys). These checks
look across pieces: does every key, relationship and rule point at things that exist?
A schema that fails them cannot be generated from, so converters report each problem.
"""
from __future__ import annotations

from collections import Counter

from .model import COMPARE_OPERATORS, CanonicalSchema, Entity, FieldSpec

# Rule parameters that name a field of the rule's own entity.
_FIELD_PARAMS = ("target", "field", "left", "right", "start", "end", "reference")


def find_problems(schema: CanonicalSchema) -> list[str]:
    """Return the problems found, in plain words. An empty list means the schema is consistent."""
    problems: list[str] = []
    entities = {e.name: e for e in schema.entities}
    problems += _duplicates("entity", [e.name for e in schema.entities])

    for entity in schema.entities:
        problems += _check_fields(entity.name, entity.fields)
        for key in entity.primary_key:
            if not has_field(entity, key):
                problems.append(f"{entity.name}: primary key field '{key}' does not exist")
        if entity.stream:
            s = entity.stream
            named = [s.event_key, s.event_time_field, s.ingest_time_field, s.checkpoint_field,
                     s.schema_version_field, *s.delivery_fields]
            for name in named:
                if name and not has_field(entity, name):
                    problems.append(f"{entity.name}: stream field '{name}' does not exist")

    problems += _duplicates("relationship", [r.relationship_id for r in schema.relationships])
    for rel in schema.relationships:
        where = f"relationship {rel.relationship_id}"
        if rel.parent not in entities or rel.child not in entities:
            problems.append(f"{where}: unknown entity ({rel.parent} -> {rel.child})")
            continue
        if len(rel.parent_key) != len(rel.child_key):
            problems.append(f"{where}: parent_key and child_key have different lengths")
        for side, entity_name, keys in (("parent", rel.parent, rel.parent_key), ("child", rel.child, rel.child_key)):
            for key in keys:
                if not has_field(entities[entity_name], key):
                    problems.append(f"{where}: {side} key '{entity_name}.{key}' does not exist")

    problems += _duplicates("rule", [r.rule_id for r in schema.rules])
    relationships = {r.relationship_id: r for r in schema.relationships}
    for rule in schema.rules:
        where = f"rule {rule.rule_id}"
        entity = entities.get(rule.entity)
        if entity is None:
            problems.append(f"{where}: unknown entity '{rule.entity}'")
            continue
        params = rule.params
        named = [params.get(p) for p in _FIELD_PARAMS] + list(params.get("operands") or [])
        if isinstance(params.get("when"), dict):
            named.append(params["when"].get("field"))
        for name in named:
            if isinstance(name, str) and not has_field(entity, name):
                problems.append(f"{where}: field '{rule.entity}.{name}' does not exist")
        if rule.type == "compare" and params.get("operator") not in COMPARE_OPERATORS:
            problems.append(f"{where}: unknown operator {params.get('operator')!r}")
        if rule.type == "derived_sum":
            rel = relationships.get(params.get("relationship"))
            if rel is None or rel.parent != rule.entity:
                problems.append(f"{where}: relationship {params.get('relationship')!r} is not a child link of {rule.entity}")
            elif rel.child in entities and not has_field(entities[rel.child], params.get("child_field", "")):
                problems.append(f"{where}: child field '{rel.child}.{params.get('child_field')}' does not exist")
    return problems


def has_field(entity: Entity, path: str) -> bool:
    """True if the entity has this field; dotted paths ('vehicle.model_year') reach into objects."""
    fields: list[FieldSpec] | None = entity.fields
    for part in path.split("."):
        match = next((f for f in fields or [] if f.name == part), None)
        if match is None:
            return False
        fields = match.fields
    return True


def _check_fields(where: str, fields: list[FieldSpec]) -> list[str]:
    problems = _duplicates(f"field in {where}", [f.name for f in fields])
    for f in fields:
        if f.fields:
            problems += _check_fields(f"{where}.{f.name}", f.fields)
    return problems


def _duplicates(what: str, names: list[str]) -> list[str]:
    return [f"duplicate {what} '{name}'" for name, count in Counter(names).items() if count > 1]
