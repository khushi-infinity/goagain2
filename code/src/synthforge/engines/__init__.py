"""Stage 3: write the dataset in the output formats. One engine per format family:

    engine            formats              module
    JSON + JSON Lines json, jsonl          json_engine.py
    CSV               csv                  csv_engine.py
    XML               xml                  xml_engine.py
    Excel             xlsx                 xlsx_engine.py
    Parquet           parquet              parquet_engine.py
    SQL INSERT        sql_insert           sql_engine.py

Every engine gets the same Dataset (the rows are made once), so all formats hold the
same records. To add a format: write one module with an OutputEngine subclass marked
@register, then add it to the import line below.

    result = write_formats(dataset, ["csv", "parquet"], WriteOptions(out_dir="build/data"))
    result.files     # what was written
    result.skipped   # what a typed format refused (bad values), and why
"""
from __future__ import annotations

from collections.abc import Iterable

from ..dataset import Dataset
from .base import EngineResult, OutputEngine, OutputFile, Skipped, WriteOptions
from .registry import all_engines, available_formats, get_engine, register

# Importing each module registers its engine.
from . import csv_engine, json_engine, parquet_engine, sql_engine, xlsx_engine, xml_engine  # noqa: E402,F401  isort: skip


def write_formats(dataset: Dataset, formats: Iterable[str] | str, options: WriteOptions) -> EngineResult:
    """Write the dataset in each requested format ("all" means every format)."""
    wanted = [formats] if isinstance(formats, str) else list(formats)
    if "all" in wanted:
        wanted = available_formats()
    for fmt in wanted:
        get_engine(fmt)                      # fail on an unknown format before writing anything
    result = EngineResult()
    for fmt in dict.fromkeys(wanted):
        result.extend(get_engine(fmt).write(dataset, fmt, options))
    return result


__all__ = ["EngineResult", "OutputEngine", "OutputFile", "Skipped", "WriteOptions",
           "all_engines", "available_formats", "get_engine", "register", "write_formats"]
