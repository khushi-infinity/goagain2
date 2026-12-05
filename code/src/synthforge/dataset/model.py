"""The dataset: the rows that every output engine writes.

One canonical schema plus, for each entity, its rows (dictionaries, field name -> value,
following the value rules in values.py). The generator makes a Dataset once, and each
engine writes the very same rows in its own format.

Rows can be given as a list, or as a function that returns a fresh iterator. The
second form is for big data: each engine asks for the rows again and they are streamed,
never all held in memory. A one-shot iterator is refused, because only the first
engine would see the rows.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sized
from typing import Any, Union

from ..canonical import CanonicalSchema, Entity

Row = dict[str, Any]
RowSource = Union[Iterable[Row], Callable[[], Iterable[Row]]]


class Dataset:
    def __init__(self, schema: CanonicalSchema, tables: dict[str, RowSource]) -> None:
        known = {e.name for e in schema.entities}
        unknown = sorted(set(tables) - known)
        if unknown:
            raise ValueError(f"rows given for entities not in schema {schema.schema_id}: {', '.join(unknown)}")
        for name, source in tables.items():
            if isinstance(source, Iterator):
                raise TypeError(f"rows for {name} can only be read once; pass a list, "
                                "or a function that returns the rows")
        self.schema = schema
        self.tables = dict(tables)

    def entities(self) -> list[Entity]:
        """Entities that have rows in this dataset, in schema order."""
        return [e for e in self.schema.entities if e.name in self.tables]

    def rows(self, entity: str) -> Iterator[Row]:
        """A fresh pass over the entity's rows."""
        source = self.tables.get(entity, [])
        return iter(source() if callable(source) else source)

    def count(self, entity: str) -> int | None:
        """Number of rows if known without reading them (lists), else None."""
        source = self.tables.get(entity, [])
        return len(source) if isinstance(source, Sized) else None
