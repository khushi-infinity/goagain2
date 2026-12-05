"""What every output engine looks like, and what it reports back.

An engine takes the dataset (the same rows for every format) and writes them in its
file format. Engines never change values: a valid value is written the format's usual
way, a deliberately broken value is written exactly as it is. The one exception:
typed formats (Parquet, SQL INSERT) cannot hold a broken value, so they refuse that
entity (or file) and say why, as the organisers' pack P02 does.

Files go to <out_dir>/<format>/<entity>.<ext>, or <out_dir>/<format>/<entity>/part-00000.<ext>
when big entities are split into parts (rows_per_file).
"""
from __future__ import annotations

import datetime as dt
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import ClassVar

from ..dataset import Dataset


@dataclass
class WriteOptions:
    out_dir: Path
    rows_per_file: int | None = None                        # split each entity into parts of this many rows
    created_at: dt.datetime = dt.datetime(2026, 1, 1)       # fixed file metadata time: same input, same bytes
    creator: str = "SynthForge"

    def __post_init__(self) -> None:
        self.out_dir = Path(self.out_dir)
        if self.rows_per_file is not None and self.rows_per_file < 1:
            raise ValueError("rows_per_file must be at least 1")


@dataclass(frozen=True)
class OutputFile:
    path: Path
    format: str
    entity: str | None          # None for a file that holds every entity (SQL INSERT, XLSX)
    records: int
    note: str = ""

    @cached_property
    def sha256(self) -> str:
        digest = hashlib.sha256()
        with self.path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @property
    def bytes(self) -> int:
        return self.path.stat().st_size


@dataclass(frozen=True)
class Skipped:
    format: str
    entity: str | None
    reason: str

    def __str__(self) -> str:
        return f"{self.format}{' ' + self.entity if self.entity else ''} not written: {self.reason}"


@dataclass
class EngineResult:
    files: list[OutputFile] = field(default_factory=list)
    skipped: list[Skipped] = field(default_factory=list)

    def extend(self, other: EngineResult) -> EngineResult:
        self.files += other.files
        self.skipped += other.skipped
        return self


class OutputEngine(ABC):
    """Base class for one output engine. Subclasses set the class attributes and write write()."""

    formats: ClassVar[tuple[str, ...]]      # format ids this engine writes, e.g. ("json", "jsonl")
    label: ClassVar[str]                    # human name, e.g. "JSON and JSON Lines"

    @abstractmethod
    def write(self, dataset: Dataset, fmt: str, options: WriteOptions) -> EngineResult:
        """Write every entity of the dataset in format `fmt` under options.out_dir."""
