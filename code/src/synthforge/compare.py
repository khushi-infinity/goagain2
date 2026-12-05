"""Compare two canonical schemas: ours (from a converter) against a reference (the organisers').

Every constraint the reference sets counts once:
    matched    we have the same value
    missing    we don't have it
    conflict   we have a different value
Constraints only we have are "extra". Titles, descriptions, semantic hints and field
order are "soft": listed, but not scored, because generation doesn't depend on them.

    report = compare_schemas(ours, reference)
    report.score        # 97.9  (% of the reference's constraints we matched)
    print(report.as_text())
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable

from .canonical import CanonicalSchema

FIELD_KEYS = ("type", "required", "unique", "min_length", "max_length", "min", "max", "scale", "pattern",
              "enum", "default", "items", "min_items", "max_items", "csv_delimiter")
SOFT_FIELD_KEYS = ("semantic_type", "description")
RELATIONSHIP_KEYS = ("relationship_id", "parent_key", "cardinality", "optional_parent")


@dataclass(frozen=True)
class Difference:
    kind: str           # missing | conflict | extra | soft
    path: str           # e.g. "orders.status.enum", "relationship REL2.cardinality", "rule R03.when"
    expected: Any = None
    actual: Any = None

    def __str__(self) -> str:
        if self.kind == "missing":
            return f"{self.path}: missing (reference has {self.expected!r})"
        if self.kind == "extra":
            return f"{self.path}: only in ours ({self.actual!r})"
        if self.kind == "conflict":
            return f"{self.path}: reference has {self.expected!r}, ours has {self.actual!r}"
        return f"{self.path}: differs (reference {self.expected!r}, ours {self.actual!r})"


@dataclass
class CompareReport:
    matched: int = 0
    differences: list[Difference] = field(default_factory=list)

    def of_kind(self, kind: str) -> list[Difference]:
        return [d for d in self.differences if d.kind == kind]

    @property
    def missing(self) -> list[Difference]:
        return self.of_kind("missing")

    @property
    def conflicts(self) -> list[Difference]:
        return self.of_kind("conflict")

    @property
    def extra(self) -> list[Difference]:
        return self.of_kind("extra")

    @property
    def soft(self) -> list[Difference]:
        return self.of_kind("soft")

    @property
    def score(self) -> float:
        """Percentage of the reference's constraints we matched."""
        total = self.matched + len(self.missing) + len(self.conflicts)
        return round(100 * self.matched / total, 1) if total else 100.0

    def unexpected(self, known_gaps: Iterable[str] = ()) -> list[Difference]:
        """Scored differences that are not on the known-gaps list (soft ones never count)."""
        gaps = set(known_gaps)
        return [d for d in self.differences if d.kind != "soft" and d.path not in gaps]

    def as_text(self, known_gaps: dict[str, str] | None = None, show_soft: bool = False) -> str:
        known_gaps = known_gaps or {}
        total = self.matched + len(self.missing) + len(self.conflicts)
        lines = [f"Matched {self.matched} of {total} reference constraints ({self.score}%); "
                 f"{len(self.conflicts)} conflicts, {len(self.missing)} missing, {len(self.extra)} extra."]
        for d in self.differences:
            if d.kind == "soft" and not show_soft:
                continue
            reason = known_gaps.get(d.path)
            lines.append(f"  - {d}" + (f"  [known gap: {reason}]" if reason else ""))
        return "\n".join(lines)

    # -- recording ------------------------------------------------------------------------
    def check(self, path: str, expected: Any, actual: Any, soft: bool = False) -> None:
        e, a = _comparable(path, expected), _comparable(path, actual)
        if e is None and a is None:
            return
        if soft:
            if e is not None and e != a:
                self.differences.append(Difference("soft", path, expected, actual))
        elif e is None:
            self.differences.append(Difference("extra", path, None, actual))
        elif a is None:
            self.differences.append(Difference("missing", path, expected, None))
        elif e == a:
            self.matched += 1
        else:
            self.differences.append(Difference("conflict", path, expected, actual))


def compare_schemas(ours: CanonicalSchema | dict[str, Any], reference: CanonicalSchema | dict[str, Any]) -> CompareReport:
    ours, reference = _as_dict(ours), _as_dict(reference)
    report = CompareReport()
    for key in ("schema_id", "schema_version"):
        report.check(key, reference.get(key), ours.get(key))
    for key in ("title", "description"):
        report.check(key, reference.get(key), ours.get(key), soft=True)

    our_entities = {e["name"]: e for e in ours.get("entities", [])}
    for ref_entity in reference.get("entities", []):
        name = ref_entity["name"]
        our_entity = our_entities.pop(name, None)
        if our_entity is None:
            report.differences.append(Difference("missing", f"entity {name}", "entity", None))
            continue
        report.check(f"{name}.primary_key", ref_entity.get("primary_key") or None, our_entity.get("primary_key") or None)
        report.check(f"{name}.description", ref_entity.get("description"), our_entity.get("description"), soft=True)
        ref_stream, our_stream = ref_entity.get("stream") or {}, our_entity.get("stream") or {}
        for key in dict.fromkeys([*ref_stream, *our_stream]):
            report.check(f"{name}.stream.{key}", ref_stream.get(key), our_stream.get(key))
        _compare_fields(report, name, ref_entity.get("fields", []), our_entity.get("fields", []))
    for name in our_entities:
        report.differences.append(Difference("extra", f"entity {name}", None, "entity"))

    _compare_keyed(report, "relationship", reference.get("relationships", []), ours.get("relationships", []),
                   key=lambda r: (r["parent"], r["child"], tuple(r["child_key"])),
                   label=lambda r: r["relationship_id"], keys=lambda r: RELATIONSHIP_KEYS)
    _compare_keyed(report, "rule", reference.get("rules", []), ours.get("rules", []),
                   key=lambda r: r["rule_id"], label=lambda r: r["rule_id"],
                   keys=lambda r: [k for k in r if k not in ("rule_id", "description")])
    ref_api, our_api = reference.get("api") or {}, ours.get("api") or {}
    _compare_keyed(report, "endpoint", ref_api.get("endpoints", []), our_api.get("endpoints", []),
                   key=lambda e: (e.get("method"), e.get("path")), label=lambda e: f"{e.get('method')} {e.get('path')}",
                   keys=lambda e: ("request", "responses"))
    for key in ref_api:
        if key != "endpoints":
            report.check(f"api.{key}", ref_api.get(key), our_api.get(key), soft=True)
    return report


def _compare_fields(report: CompareReport, where: str, ref_fields: list[dict], our_fields: list[dict]) -> None:
    ours = {f["name"]: f for f in our_fields}
    ref_order = [f["name"] for f in ref_fields]
    our_order = [f["name"] for f in our_fields if f["name"] in ref_order]
    if our_order != [n for n in ref_order if n in ours]:
        report.check(f"{where} (field order)", ref_order, our_order, soft=True)
    for ref in ref_fields:
        path = f"{where}.{ref['name']}"
        mine = ours.pop(ref["name"], None)
        if mine is None:
            report.differences.append(Difference("missing", path, "field", None))
            continue
        for key in FIELD_KEYS:
            report.check(f"{path}.{key}", ref.get(key), mine.get(key))
        for key in SOFT_FIELD_KEYS:
            report.check(f"{path}.{key}", ref.get(key), mine.get(key), soft=True)
        if ref.get("fields") or mine.get("fields"):
            _compare_fields(report, path, ref.get("fields") or [], mine.get("fields") or [])
    for name in ours:
        report.differences.append(Difference("extra", f"{where}.{name}", None, "field"))


def _compare_keyed(report: CompareReport, what: str, ref_items: list[dict], our_items: list[dict],
                   key, label, keys) -> None:
    ours = {key(item): item for item in our_items}
    for ref in ref_items:
        mine = ours.pop(key(ref), None)
        path = f"{what} {label(ref)}"
        if mine is None:
            report.differences.append(Difference("missing", path, what, None))
            continue
        for k in keys(ref):
            report.check(f"{path}.{k}", ref.get(k), mine.get(k))
    for item in ours.values():
        report.differences.append(Difference("extra", f"{what} {label(item)}", None, what))


def _comparable(path: str, value: Any) -> Any:
    """Make equal meanings compare equal: false/absent flags, 0 vs 0.0, lists vs tuples."""
    key = path.rsplit(".", 1)[-1]
    if key in ("required", "optional_parent"):          # always a yes/no: absent means no
        return bool(value)
    if key == "unique" and value in (None, False):      # only counted where someone says yes
        return None
    if key == "min_items" and value in (None, 0):
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value)).normalize()
    if isinstance(value, dict):
        return tuple(sorted((k, _comparable(k, v)) for k, v in value.items() if v is not None))
    if isinstance(value, (list, tuple)):
        return tuple(_comparable(path, v) for v in value)
    return value


def _as_dict(schema: CanonicalSchema | dict[str, Any]) -> dict[str, Any]:
    return schema.to_dict() if isinstance(schema, CanonicalSchema) else schema
