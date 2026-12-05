"""What every converter looks like, and what it gives back.

A converter only has to do one thing: read the source text and build the schema as
a plain dictionary in the common (canonical) layout. Everything else is shared and
happens in Converter.convert(), in this order:

    1. build()                 the format-specific part (one module per format)
    2. add semantic hints      e.g. full_name -> person.full_name, for realistic values
    3. apply conventions       small tidy-ups so every format ends up looking the same
    4. validate                the Pydantic models check types and required keys
    5. consistency check       keys, relationships and rules must point at real fields

Along the way the converter writes notes: what it guessed (inferred), what the
source could not express (lost), and anything else worth knowing (info, warning).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

from pydantic import ValidationError

from ..canonical import CanonicalSchema, find_problems
from .common.conventions import apply_conventions, note_missing_ranges
from .common.semantics import add_semantic_hints

NOTE_LEVELS = ("info", "inferred", "lost", "warning")


class ConversionError(ValueError):
    """The input could not be read as the chosen format."""


@dataclass(frozen=True)
class Note:
    level: str      # info | inferred | lost | warning
    where: str      # what it is about: "orders.status", "rule R02", "schema"
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.where}: {self.message}"


class Notes(list):
    """The notes a converter collects while it works."""

    def info(self, where: str, message: str) -> None:
        self.append(Note("info", where, message))

    def inferred(self, where: str, message: str) -> None:
        self.append(Note("inferred", where, message))

    def lost(self, where: str, message: str) -> None:
        self.append(Note("lost", where, message))

    def warning(self, where: str, message: str) -> None:
        self.append(Note("warning", where, message))


@dataclass(frozen=True)
class Hints:
    """Names a source file may not contain. Anything left empty is worked out or defaulted."""
    schema_id: str | None = None
    schema_version: str | None = None
    title: str | None = None
    entity_name: str | None = None      # for formats that hold a single record type
    source_name: str | None = None      # the input's file name, used for defaults


@dataclass
class ConversionResult:
    format_id: str
    schema: CanonicalSchema
    notes: list[Note]

    def notes_at(self, level: str) -> list[Note]:
        return [n for n in self.notes if n.level == level]

    def summary(self) -> str:
        s = self.schema
        counts = ", ".join(f"{len(self.notes_at(level))} {level}" for level in NOTE_LEVELS if self.notes_at(level))
        return (f"{s.schema_id} {s.schema_version}: {len(s.entities)} entities, {len(s.relationships)} relationships, "
                f"{len(s.rules)} rules" + (f" (notes: {counts})" if counts else ""))


class Converter(ABC):
    """Base class for one input format. Subclasses set the class attributes and write build()."""

    format_id: ClassVar[str]            # short id, e.g. "sql_ddl"
    label: ClassVar[str]                # human name, e.g. "SQL DDL (CREATE TABLE statements)"
    extensions: ClassVar[tuple[str, ...]] = ()
    tidy: ClassVar[bool] = True         # run the shared hints and conventions (off for pass-through)

    def sniff(self, text: str, filename: str = "") -> int:
        """How sure we are that this input is our format: 0 = not ours, higher = more sure."""
        return 3 if self.extensions and filename.lower().endswith(self.extensions) else 0

    @abstractmethod
    def build(self, text: str, hints: Hints, notes: Notes) -> dict[str, Any]:
        """Read the source text and return the schema as a plain canonical dictionary."""

    def convert(self, text: str, hints: Hints | None = None) -> ConversionResult:
        hints = hints or Hints()
        notes = Notes()
        try:
            data = self.build(text, hints, notes)
        except ConversionError:
            raise
        except Exception as exc:  # a parser error deep inside a library: say which format failed
            raise ConversionError(f"{self.label}: could not read the input ({type(exc).__name__}: {exc})") from exc

        if self.tidy:
            add_semantic_hints(data, notes)
            apply_conventions(data, notes)
            note_missing_ranges(data, notes)
        try:
            schema = CanonicalSchema.model_validate(data)
        except ValidationError as exc:
            raise ConversionError(f"{self.label}: the result is not valid canonical JSON:\n{exc}") from exc
        for problem in find_problems(schema):
            notes.warning("schema", problem)
        return ConversionResult(self.format_id, schema, list(notes))
