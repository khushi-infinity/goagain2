"""Parent-first entity order: every parent before its children.

The generator needs it (a child's foreign key must point at a parent that already exists)
and so does the SQL INSERT engine (the file must load with foreign keys switched on).
"""
from __future__ import annotations

from .model import CanonicalSchema, Entity


def parent_first(schema: CanonicalSchema, entities: list[Entity] | None = None) -> list[Entity]:
    """The entities (default: all of the schema's) with every parent before its children;
    otherwise schema order is kept."""
    remaining = list(schema.entities if entities is None else entities)
    names = {e.name for e in remaining}
    done: list[Entity] = []
    while remaining:
        for entity in remaining:
            parents = {r.parent for r in schema.relationships
                       if r.child == entity.name and r.parent != entity.name and r.parent in names}
            if parents <= {d.name for d in done}:
                done.append(entity)
                remaining.remove(entity)
                break
        else:
            raise ValueError("the relationships form a cycle, so there is no parent-first order")
    return done
