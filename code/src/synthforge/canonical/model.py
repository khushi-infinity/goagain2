"""The common format: Pydantic models for the organisers' canonical JSON (canonical_version 1.0).

Every converter produces a CanonicalSchema, and later stages (the generator and the
output writers) only ever read this model, never the original SQL, JSON Schema etc.

The attribute order in each class follows the key order of the organisers'
*.canonical.json files, so the JSON we write reads like theirs.
"""
from __future__ import annotations

import json
from typing import Any, Literal, Union, get_args

from pydantic import BaseModel, ConfigDict, model_validator

CANONICAL_VERSION = "1.0"

FieldType = Literal[
    "integer", "decimal", "boolean", "string", "text", "date", "timestamp",
    "uuid", "email", "url", "category", "array", "object",
]
FIELD_TYPES: tuple[str, ...] = get_args(FieldType)

# A min/max bound: a number, or an ISO date / timestamp written as text.
Bound = Union[int, float, str]

# The parameters each rule type needs (organisers' How_To_Use_Data.md, Part D).
RULE_PARAMETERS: dict[str, tuple[str, ...]] = {
    "derived_product": ("target", "operands"),                 # target = product of operands
    "derived_sum": ("target", "relationship", "child_field"),  # parent target = sum of a child field
    "conditional_required": ("field", "when", "otherwise"),    # field required when another field has given values
    "compare": ("left", "operator", "right"),                  # left <operator> right
    "max_duration_minutes": ("start", "end", "value"),         # end - start <= value minutes
    "min_age": ("field", "reference", "years"),                # field (a birth date) is >= years before reference
}
COMPARE_OPERATORS = (">", ">=", "<", "<=", "=", "!=")


class _Model(BaseModel):
    """Shared settings: keep keys we don't model, so nothing in a source file is dropped."""
    model_config = ConfigDict(extra="allow")


class ItemSpec(_Model):
    """Type and constraints of every element of an array field."""
    type: FieldType
    enum: list[Any] | None = None
    pattern: str | None = None
    min_length: int | None = None
    max_length: int | None = None
    min: Bound | None = None
    max: Bound | None = None
    scale: int | None = None


class FieldSpec(_Model):
    """One field: a table column, a JSON property or a form input."""
    model_config = ConfigDict(extra="forbid")   # only the field keys listed in Part D

    name: str
    type: FieldType
    required: bool = False
    unique: bool | None = None
    min_length: int | None = None
    max_length: int | None = None
    min: Bound | None = None
    max: Bound | None = None
    scale: int | None = None
    pattern: str | None = None
    enum: list[Any] | None = None
    default: Any = None
    items: ItemSpec | None = None
    min_items: int | None = None
    max_items: int | None = None
    csv_delimiter: str | None = None
    semantic_type: str | None = None
    description: str | None = None
    fields: list[FieldSpec] | None = None       # sub-fields of an object field

    @model_validator(mode="after")
    def _check_shape(self) -> FieldSpec:
        if self.type == "array" and self.items is None:
            raise ValueError(f"array field '{self.name}' needs 'items' (the type of its elements)")
        if self.type == "object" and not self.fields:
            raise ValueError(f"object field '{self.name}' needs 'fields'")
        if self.type == "category" and not self.enum:
            raise ValueError(f"category field '{self.name}' needs 'enum' (its allowed values)")
        return self


class StreamSpec(_Model):
    """Pipeline settings for event records (only set on streaming entities)."""
    event_key: str | None = None
    event_time_field: str | None = None
    ingest_time_field: str | None = None
    checkpoint_field: str | None = None
    schema_version_field: str | None = None
    delivery_fields: list[str] = []


class Entity(_Model):
    """A record type: a table, a JSON document type, an API body or a form."""
    name: str
    description: str | None = None
    primary_key: list[str] = []
    stream: StreamSpec | None = None
    fields: list[FieldSpec]

    def field(self, name: str) -> FieldSpec:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(f"{self.name} has no field '{name}'")

    def field_at(self, path: str) -> FieldSpec:
        """A field by its dotted path through nested objects ("vehicle.model_year")."""
        head, *rest = path.split(".")
        spec = self.field(head)
        for step in rest:
            spec = next((f for f in spec.fields or [] if f.name == step), None) if spec.type == "object" else None
            if spec is None:
                raise KeyError(f"{self.name} has no field '{path}'")
        return spec

    def has_field(self, path: str) -> bool:
        try:
            self.field_at(path)
        except KeyError:
            return False
        return True


class Relationship(_Model):
    """A parent-child link (a foreign key)."""
    relationship_id: str
    parent: str
    parent_key: list[str]
    child: str
    child_key: list[str]
    cardinality: Literal["one_to_one", "one_to_many"] = "one_to_many"
    optional_parent: bool = False
    description: str | None = None


class Rule(_Model):
    """A rule across fields. Its parameters depend on its type (see RULE_PARAMETERS),
    so they are kept as extra keys, in the order they were given."""
    rule_id: str
    entity: str
    type: str

    @property
    def params(self) -> dict[str, Any]:
        return dict(self.model_extra or {})

    @model_validator(mode="after")
    def _check_parameters(self) -> Rule:
        missing = [p for p in RULE_PARAMETERS.get(self.type, ()) if self.params.get(p) is None]
        if missing:
            raise ValueError(f"rule {self.rule_id} ({self.type}) is missing: {', '.join(missing)}")
        return self


class CanonicalSchema(_Model):
    """The whole schema in the common format."""
    canonical_version: str = CANONICAL_VERSION
    schema_id: str
    schema_version: str = "1.0.0"
    title: str | None = None
    description: str | None = None
    entities: list[Entity]
    relationships: list[Relationship] = []
    rules: list[Rule] = []
    api: dict[str, Any] | None = None           # endpoints, for schemas read from an API contract

    def entity(self, name: str) -> Entity:
        for e in self.entities:
            if e.name == name:
                return e
        raise KeyError(f"no entity '{name}'")

    def to_dict(self) -> dict[str, Any]:
        """Plain dictionary in the organisers' layout (empty optional keys left out)."""
        return self.model_dump(mode="json", exclude_none=True)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False) + "\n"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CanonicalSchema:
        return cls.model_validate(data)

    @classmethod
    def from_json(cls, text: str) -> CanonicalSchema:
        return cls.model_validate(json.loads(text))
