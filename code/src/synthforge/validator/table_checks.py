"""Checks across rows and tables: duplicate_record, primary_key_unique, unique,
referential_integrity, cardinality.

Root cause only (organisers' Part C): an exact copy of an earlier row is reported once as
duplicate_record, and a row that reuses a key with different content once as primary_key_unique;
no other check is reported for those rows.
"""
from __future__ import annotations

import json
from typing import Any

from ..canonical import CanonicalSchema, Entity
from ..dataset.model import Row
from ..engines.common.text import json_ready
from .findings import Finding


def duplicate_and_key_findings(entity: Entity, rows: list[Row]) -> tuple[list[Finding], set[int]]:
    """Findings plus the positions of exact duplicates and key reuses (other checks skip those rows)."""
    findings: list[Finding] = []
    duplicates: set[int] = set()
    seen_rows: dict[str, int] = {}
    seen_keys: dict[tuple, int] = {}
    seen_unique: dict[str, dict[Any, int]] = {f.name: {} for f in entity.fields if f.unique}
    for position, row in enumerate(rows, start=1):
        fingerprint = json.dumps(json_ready(row), sort_keys=True, default=str)
        if fingerprint in seen_rows:
            duplicates.add(position)
            findings.append(Finding("duplicate_record", entity.name, position, None, None,
                                    f"exact copy of record {seen_rows[fingerprint]}"))
            continue
        seen_rows[fingerprint] = position
        if entity.primary_key:
            key = tuple(_hashable(row.get(k)) for k in entity.primary_key)
            if None not in key:
                if key in seen_keys:
                    duplicates.add(position)
                    findings.append(Finding("primary_key_unique", entity.name, position, ",".join(entity.primary_key),
                                            key, f"key already used by record {seen_keys[key]}"))
                    continue
                else:
                    seen_keys[key] = position
        for name, seen in seen_unique.items():
            value = _hashable(row.get(name))
            if value is None:
                continue
            if value in seen:
                findings.append(Finding("unique", entity.name, position, name, row.get(name),
                                        f"value already used by record {seen[value]}"))
            else:
                seen[value] = position
    return findings, duplicates


def relationship_findings(schema: CanonicalSchema, tables: dict[str, list[Row]],
                          skip: dict[str, set[int]] | None = None) -> list[Finding]:
    """referential_integrity and cardinality. Rows in `skip` (exact duplicates, reused keys) are
    left out: their one finding is the root cause, and a copy would otherwise also count as a
    second child of its parent."""
    findings: list[Finding] = []
    skip = skip or {}
    for rel in schema.relationships:
        if rel.child not in tables:
            continue
        parent_keys = {tuple(_hashable(p.get(k)) for k in rel.parent_key) for p in tables.get(rel.parent, [])}
        children_of: dict[tuple, int] = {}
        for position, row in enumerate(tables[rel.child], start=1):
            if position in skip.get(rel.child, ()):
                continue
            key = tuple(_hashable(row.get(k)) for k in rel.child_key)
            if None in key:
                continue                                  # an empty optional key points nowhere
            if rel.parent in tables and key not in parent_keys:
                findings.append(Finding("referential_integrity", rel.child, position, ",".join(rel.child_key),
                                        key if len(key) > 1 else key[0],
                                        f"no {rel.parent} with this key ({rel.relationship_id})"))
            elif rel.cardinality == "one_to_one":
                if key in children_of:
                    findings.append(Finding("cardinality", rel.child, position, ",".join(rel.child_key),
                                            key if len(key) > 1 else key[0],
                                            f"second child of one parent in one-to-one {rel.relationship_id} "
                                            f"(first: record {children_of[key]})"))
                else:
                    children_of[key] = position
    return findings


def _hashable(value: Any) -> Any:
    return json.dumps(json_ready(value), sort_keys=True) if isinstance(value, (list, dict)) else value
