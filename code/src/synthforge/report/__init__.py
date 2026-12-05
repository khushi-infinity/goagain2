"""The run's reports, written next to the data: quality_report.json, quality_report.md and,
last, manifest.json (which hashes every other output file, both reports included).

    readback.py   reads each written file back and counts its records
    quality.py    the quality report: requested vs generated vs detected, PASS or FAIL
    manifest.py   config and schema hashes, applied rules, and a SHA-256 of every output file

    reports = write_reports(ReportInput(...), out_dir, ledger_file, config_source, schema_source)
    reports.status, reports.manifest_path

Paths inside both files are relative to the folder above the output folder (the pack's root
when the output folder is <pack>/output, as in the organisers' samples).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..canonical import CanonicalSchema
from ..engines.base import OutputFile
from ..generator.builder import DEFAULT_ROWS
from ..generator.config import GenerationConfig
from .manifest import Source, generated_at, manifest
from .quality import ReportInput, quality_markdown, quality_report
from .readback import ReadBack, read_back


@dataclass
class Reports:
    report: dict[str, Any]
    manifest: dict[str, Any]
    json_path: Path
    markdown_path: Path
    manifest_path: Path

    @property
    def status(self) -> str:
        return self.report["summary"]["status"]


def write_reports(inp: ReportInput, out_dir: str | Path, ledger_file: OutputFile, config: Source,
                  schema: Source) -> Reports:
    out = Path(out_dir)
    report = quality_report(inp)
    json_path, markdown_path = out / "quality_report.json", out / "quality_report.md"
    _write(json_path, json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    _write(markdown_path, quality_markdown(report))
    files = [*inp.outputs, ledger_file, OutputFile(json_path, "json", "report", 0),
             OutputFile(markdown_path, "markdown", "report", 0)]
    document = manifest(inp, report, files, config, schema)
    manifest_path = out / "manifest.json"
    _write(manifest_path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    return Reports(report, document, json_path, markdown_path, manifest_path)


def requested_volume(schema: CanonicalSchema, config: GenerationConfig) -> dict[str, Any]:
    """What the config asked for, per entity, in words where it isn't a plain number
    ("60% of customers", "1-4 per order")."""
    relationships = {r.relationship_id: r for r in schema.relationships}
    out: dict[str, Any] = {}
    for entity in schema.entities:
        spec = config.volume.get(entity.name)
        if spec is None:
            out[entity.name] = f"{DEFAULT_ROWS} (default)"
        elif isinstance(spec, int):
            out[entity.name] = spec
        elif isinstance(spec, dict) and isinstance(spec.get("rows"), int):
            out[entity.name] = spec["rows"]
        elif isinstance(spec, dict):
            rel = relationships.get(spec.get("relationship"))
            parent = rel.parent if rel else "parent"
            if "per_parent_probability" in spec:
                out[entity.name] = f"{float(spec['per_parent_probability']) * 100:g}% of {parent}"
            else:
                per = spec.get("per_parent")
                span = f"{per.get('min', 0)}-{per.get('max', 1)}" if isinstance(per, dict) else str(per)
                out[entity.name] = f"{span} per {_one(parent)}"
        else:
            out[entity.name] = str(spec)
    return out


def _one(name: str) -> str:
    """orders -> order (for "1-4 per order")."""
    return name[:-1] if name.endswith("s") and not name.endswith("ss") else name


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


__all__ = ["ReadBack", "ReportInput", "Reports", "Source", "generated_at", "quality_report", "read_back",
           "requested_volume", "write_reports"]
