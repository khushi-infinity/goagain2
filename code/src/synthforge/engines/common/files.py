"""Where files go, splitting a row stream into parts, and writing a header after the rows are counted."""
from __future__ import annotations

import itertools
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Any

_END = object()


def entity_file(out_dir: Path, folder: str, entity: str, extension: str, part: int | None) -> Path:
    """csv/customers.csv, or csv/customers/part-00003.csv when the entity is split into parts."""
    base = Path(out_dir) / folder
    path = base / f"{entity}.{extension}" if part is None else base / entity / f"part-{part:05d}.{extension}"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def parts(rows: Iterator[Any], rows_per_file: int | None) -> Iterator[tuple[int | None, Iterator[Any]]]:
    """Split a row stream into consecutive parts of at most rows_per_file rows.

    Yields (part number, rows). Without rows_per_file there is one part, numbered None.
    Each part must be read to the end before the next one is asked for."""
    rows = iter(rows)
    if not rows_per_file:
        yield None, rows
        return
    for number in itertools.count():
        first = next(rows, _END)
        if first is _END:
            if number == 0:
                yield 0, iter(())         # an entity with no rows still gets one (empty) part
            return
        yield number, itertools.chain([first], itertools.islice(rows, rows_per_file - 1))


def spool() -> IO[str]:
    """A text buffer for a file body: kept in memory while small, moved to disk when big."""
    return tempfile.SpooledTemporaryFile(max_size=16 << 20, mode="w+", encoding="utf-8", newline="")


def copy_into(body: IO[str], target: IO[str]) -> None:
    body.seek(0)
    shutil.copyfileobj(body, target)
