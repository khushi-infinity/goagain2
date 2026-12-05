"""What each defect is: its class, the check that must catch it, and which fields it fits.

    class            bad              breaks one check (named in expected_check)
                     anomaly          valid but unusual, flagged by a statistical check
                     boundary_valid   valid and exactly at a limit; must pass every check

The ids are the organisers' (02_generation_config/defect_catalog.json). Defects that only
make sense in an event stream (late events, missing batches, schema drift, gaps, spikes,
shifts) need pipeline mode and are reported as skipped in dataset mode.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..canonical import CanonicalSchema, Entity, FieldSpec


@dataclass(frozen=True)
class DefectKind:
    defect_id: str
    case_class: str          # bad | anomaly | boundary_valid
    expected_check: str      # check that must report it ("range" becomes "array_size" for arrays)
    targets: str             # field | entity | relationship | rule


CATALOG: dict[str, DefectKind] = {k.defect_id: k for k in (
    DefectKind("NULL_VALUE", "bad", "required", "field"),
    DefectKind("BLANK_VALUE", "bad", "required", "field"),
    DefectKind("MISSING_FIELD", "bad", "required", "field"),
    DefectKind("INVALID_TYPE", "bad", "type", "field"),
    DefectKind("MALFORMED_DATE", "bad", "type", "field"),
    DefectKind("OUT_OF_RANGE", "bad", "range", "field"),
    DefectKind("EXCESSIVE_LENGTH", "bad", "length", "field"),
    DefectKind("ILLEGAL_CHARACTERS", "bad", "pattern", "field"),
    DefectKind("INVALID_ENUM", "bad", "enum", "field"),
    DefectKind("DUPLICATE_RECORD", "bad", "duplicate_record", "entity"),
    DefectKind("DUPLICATE_KEY", "bad", "primary_key_unique", "entity"),
    DefectKind("BROKEN_FOREIGN_KEY", "bad", "referential_integrity", "field"),
    DefectKind("ORPHAN_RECORD", "bad", "referential_integrity", "relationship"),
    DefectKind("INCONSISTENT_FIELD_COMBINATION", "bad", "rule", "rule"),
    DefectKind("VALUE_OUTLIER", "anomaly", "outlier", "field"),
    DefectKind("BOUNDARY_VALUE", "boundary_valid", "none", "field"),
    # event-stream defects: pipeline mode only
    DefectKind("LATE_OR_OUT_OF_ORDER_EVENT", "bad", "late_arrival", "stream"),
    DefectKind("MISSING_BATCH", "bad", "checkpoint_continuity", "stream"),
    DefectKind("SCHEMA_DRIFT", "bad", "schema_conformance", "stream"),
    DefectKind("TIMESTAMP_GAP", "anomaly", "timestamp_continuity", "stream"),
    DefectKind("VOLUME_SPIKE", "anomaly", "volume_profile", "stream"),
    DefectKind("DISTRIBUTION_SHIFT", "anomaly", "distribution_drift", "stream"),
)}

_TEXT = {"string", "text", "category", "email", "url"}
_TYPED = {"integer", "decimal", "boolean", "date", "timestamp", "uuid", "email", "url"}


def fits(defect_id: str, field: FieldSpec, entity: Entity, key_fields: set[str]) -> bool:
    """Can this field-level defect be put on this field? (Keys are left to the key defects.)"""
    if field.name in key_fields and defect_id not in ("BROKEN_FOREIGN_KEY", "BOUNDARY_VALUE"):
        return False
    t = field.type
    return {
        "NULL_VALUE": field.required,
        "MISSING_FIELD": field.required,
        "BLANK_VALUE": field.required and t in _TEXT,
        "INVALID_TYPE": t in _TYPED,
        "MALFORMED_DATE": t in ("date", "timestamp"),
        "OUT_OF_RANGE": (t in ("integer", "decimal", "date", "timestamp") and (field.min is not None or field.max is not None))
                        or (t == "array" and field.max_items is not None),
        "EXCESSIVE_LENGTH": t in ("string", "text") and field.max_length is not None,
        "ILLEGAL_CHARACTERS": t == "string" and bool(field.pattern),
        "INVALID_ENUM": t == "category" or (t == "array" and field.items is not None and bool(field.items.enum)),
        "VALUE_OUTLIER": t in ("integer", "decimal") and field.min is not None and field.max is not None,
        "BOUNDARY_VALUE": field.min is not None or field.max is not None or field.min_length is not None
                          or field.max_length is not None or field.max_items is not None,
    }.get(defect_id, False)


def key_fields(schema: CanonicalSchema, entity: Entity) -> set[str]:
    """The entity's primary key and the fields that point to a parent."""
    return set(entity.primary_key) | {k for r in schema.relationships if r.child == entity.name for k in r.child_key}


def summing_relationships(schema: CanonicalSchema) -> set[str]:
    """Relationships whose children add up to a parent total (a derived_sum rule)."""
    return {r.params.get("relationship") for r in schema.rules if r.type == "derived_sum"}


def derived_fields(schema: CanonicalSchema, entity: Entity) -> set[str]:
    """Fields the schema calculates (line_total, total_amount): a valid change there is recalculated away."""
    return {r.params.get("target") for r in schema.rules
            if r.entity == entity.name and r.type in ("derived_product", "derived_sum")}


def random_target(defect_id: str, field: FieldSpec, entity: Entity, keys: set[str], derived: set[str]) -> bool:
    """Can this defect go on this field when the rule names no field? Keys only take key defects;
    anomalies and boundary values never go on calculated fields."""
    if defect_id in ("VALUE_OUTLIER", "BOUNDARY_VALUE") and (field.name in derived or field.name in keys):
        return False
    return fits(defect_id, field, entity, keys)


def can_take(schema: CanonicalSchema, defect_id: str, entity: Entity) -> bool:
    """Does this table have anything this defect can be put on? (Used for profile suggestions.)"""
    kind = CATALOG.get(defect_id)
    if kind is None or kind.targets == "stream":
        return False
    if defect_id == "INCONSISTENT_FIELD_COMBINATION":
        return any(r.entity == entity.name for r in schema.rules)
    if defect_id in ("BROKEN_FOREIGN_KEY", "ORPHAN_RECORD"):
        return any(r.child == entity.name for r in schema.relationships)
    if defect_id == "DUPLICATE_KEY":
        return bool(entity.primary_key)
    if defect_id == "DUPLICATE_RECORD":
        return True
    keys, derived = key_fields(schema, entity), derived_fields(schema, entity)
    return any(random_target(defect_id, f, entity, keys, derived) for f in entity.fields)
