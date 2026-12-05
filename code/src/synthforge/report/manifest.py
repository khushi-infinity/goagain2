"""manifest.json: what made the output and a SHA-256 of every file (How_To_Use_Data.md, Part D).

    pack_id, config_id, config_file, config_sha256, schema (id, version, file, sha256), seed, profile,
    generator (name, version), generated_at, record_counts, applied_rules, expected_quality, results,
    outputs[] (file_id, path, format, entity, records, bytes, sha256)

The config and schema hashes are of their files' bytes as read. The outputs are the data files,
the anomaly ledger and the two quality reports; the manifest does not list itself. generated_at
is the only value that changes between reruns, so it appears here and nowhere else: every file
the manifest hashes is byte-identical on a rerun with the same config, seed and version.
Set SOURCE_DATE_EPOCH to fix generated_at too (the reproducible-builds convention).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import __version__
from ..engines.base import OutputFile
from ..validator.anomaly_checks import FLAG_CHECKS
from .quality import ReportInput, tally

MANIFEST_VERSION = "1.0"
GENERATOR = "synthforge"


@dataclass(frozen=True)
class Source:
    """A file the run read (config or schema): how it is named in the manifest, and its bytes' hash."""
    label: str | None
    sha256: str | None

    @classmethod
    def of(cls, path: Path | None, label: str | None = None) -> Source:
        if path is None or not path.is_file():
            return cls(label, None)
        return cls(label or path.name, hashlib.sha256(path.read_bytes()).hexdigest())


def generated_at() -> str:
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    moment = (dt.datetime.fromtimestamp(int(epoch), dt.timezone.utc) if epoch and epoch.isdigit()
              else dt.datetime.now(dt.timezone.utc))
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def manifest(inp: ReportInput, report: dict[str, Any], files: list[OutputFile], config: Source,
             schema: Source) -> dict[str, Any]:
    """files: everything to hash, in order (data files, ledger, reports)."""
    t = tally(inp)
    expected_bad: dict[str, set[int]] = {}
    for entity, position, check in t.expected:
        if check not in FLAG_CHECKS and (entity, position, check) not in t.batch:   # a stream batch is no row
            expected_bad.setdefault(entity, set()).add(position)
    return {
        "manifest_version": MANIFEST_VERSION,
        "pack_id": inp.pack_id,
        "config_id": inp.config.config_id,
        "config_file": config.label,
        "config_sha256": config.sha256,
        "schema": {"schema_id": inp.schema.schema_id, "schema_version": inp.schema.schema_version,
                   "file": schema.label, "sha256": schema.sha256},
        "seed": inp.config.seed,
        "profile": inp.profile.profile_id,
        "generator": {"name": GENERATOR, "version": __version__},
        "generated_at": generated_at(),
        "record_counts": dict(inp.records),
        "applied_rules": [{"id": a.rule_id, "defect_id": a.defect_id, "entity": a.entity, "class": a.case_class,
                           "requested_rows": a.requested, "applied_rows": a.applied, "how": a.how}
                          for a in inp.allocation],
        "expected_quality": {
            "validity_rate": {name: (round((count - len(expected_bad.get(name, ()))) / count, 4) if count else None)
                              for name, count in inp.records.items()},
            "deliberate_findings": len(t.expected),
        },
        "results": {"status": report["summary"]["status"], "validity_rate": report["summary"]["validity_rate"],
                    "findings": report["summary"]["checks_failed_or_flagged"]},
        "outputs": [{"file_id": f"F{number:03d}", "path": inp.relative(f.path), "format": f.format,
                     "entity": _entity(f), "records": None if f.format in ("markdown",) or f.entity == "report"
                     else f.records, "bytes": f.bytes, "sha256": f.sha256}
                    for number, f in enumerate(files, start=1)],
    }


def _entity(f: OutputFile) -> str:
    if f.entity is not None:
        return f.entity
    return "all (one sheet per entity)" if f.format == "xlsx" else "all"
