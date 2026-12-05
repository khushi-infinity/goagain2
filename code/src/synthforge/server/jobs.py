"""Generation jobs: one background thread per job, kept in memory, files in a work folder.

A job runs the same pipeline as `python -m synthforge generate`, then lists what it wrote in
the shape the web app shows (docs/API.md): a summary, quality report sections, artifacts and
a bundle zip.
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import tempfile
import threading
import time
import traceback
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..generator import GenerationConfig
from ..pipeline import run
from .adapter import Translation


@dataclass
class Artifact:
    artifact_id: str
    name: str
    label: str
    type: str
    path: Path

    def public(self) -> dict[str, Any]:
        return {"artifact_id": self.artifact_id, "name": self.name, "label": self.label, "type": self.type,
                "size_bytes": self.path.stat().st_size}


@dataclass
class Job:
    job_id: str
    folder: Path
    status: str = "queued"
    progress: float = 0.0
    stage: str = "Queued"
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)
    artifacts: dict[str, Artifact] = field(default_factory=dict)
    bundle: Path | None = None

    def public(self) -> dict[str, Any]:
        out: dict[str, Any] = {"job_id": self.job_id, "status": self.status, "progress": self.progress, "stage": self.stage}
        if self.status == "failed":
            out["error"] = self.error
        if self.status == "completed":
            out.update(self.result)
            out["artifacts"] = [a.public() for a in self.artifacts.values()]
        return out


class JobStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root or tempfile.mkdtemp(prefix="synthforge-jobs-"))
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def submit(self, translation: Translation, request: dict[str, Any], wait: bool = False) -> Job:
        job_id = "job_" + uuid.uuid4().hex[:12]
        job = Job(job_id, self.root / job_id)
        with self.lock:
            self.jobs[job_id] = job
        thread = threading.Thread(target=_work, args=(job, translation, request), daemon=True)
        thread.start()
        if wait:
            thread.join()
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)


def _work(job: Job, t: Translation, request: dict[str, Any]) -> None:
    started = time.monotonic()
    try:
        job.status, job.progress, job.stage = "running", 0.1, "Generating, checking and writing the data"
        out = job.folder / "output"
        out.mkdir(parents=True, exist_ok=True)
        config = GenerationConfig.from_dict(json.loads(json.dumps(t.config)))
        (job.folder / "generation_config.json").write_text(json.dumps(t.config, indent=2), encoding="utf-8")
        (job.folder / "canonical_schema.json").write_text(t.schema.model_dump_json(indent=2, exclude_none=True), encoding="utf-8")
        (job.folder / "request.json").write_text(json.dumps(request, indent=2), encoding="utf-8")
        result = run(t.schema, config, out, profile=t.profile, pack_id=t.pack_id)
        job.progress, job.stage = 0.85, "Packaging the files"
        job.artifacts = _artifacts(job.folder, out)
        job.bundle = _zip(job.folder / "bundle.zip", [(a.path, a.name) for a in job.artifacts.values()])
        job.result = _result(result, t, time.monotonic() - started)
        job.status, job.progress, job.stage = "completed", 1.0, "Done"
    except Exception as exc:                                    # report it to the web app, keep the server up
        job.status, job.stage = "failed", "Failed"
        job.error = f"{type(exc).__name__}: {exc}"
        (job.folder / "error.txt").parent.mkdir(parents=True, exist_ok=True)
        (job.folder / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")


def _artifacts(folder: Path, out: Path) -> dict[str, Artifact]:
    found: list[Artifact] = []
    data = out / "data"
    for fmt_dir in sorted(p for p in data.iterdir() if p.is_dir()) if data.is_dir() else []:
        files = sorted(p for p in fmt_dir.rglob("*") if p.is_file())
        if not files:
            continue
        if len(files) == 1:
            found.append(Artifact(f"data_{fmt_dir.name}", files[0].name, f"Synthetic dataset ({fmt_dir.name.upper()})",
                                  fmt_dir.name, files[0]))
        else:
            z = _zip(folder / f"dataset_{fmt_dir.name}.zip", [(f, f.relative_to(fmt_dir).as_posix()) for f in files])
            found.append(Artifact(f"data_{fmt_dir.name}", z.name, f"Synthetic dataset ({fmt_dir.name.upper()}, one file per entity)",
                                  "zip", z))
    loose = sorted(p for p in data.iterdir() if p.is_file()) if data.is_dir() else []    # api mode: files in data/
    if loose:
        z = _zip(folder / "api_cases.zip", [(f, f.name) for f in loose])
        found.append(Artifact("data_api", z.name, "API test cases (requests, responses, expected outcomes)", "zip", z))
    for name, label, kind, path in (
        ("canonical_schema.json", "Canonical schema", "json", folder / "canonical_schema.json"),
        ("anomaly_ledger.csv", "Anomaly ledger", "csv", out / "anomaly_ledger.csv"),
        ("quality_report.json", "Quality report", "json", out / "quality_report.json"),
        ("quality_report.md", "Quality report (readable)", "md", out / "quality_report.md"),
        ("manifest.json", "Generation manifest", "json", out / "manifest.json"),
        ("generation_config.json", "Generation configuration (as run)", "json", folder / "generation_config.json"),
    ):
        if path.is_file():
            found.append(Artifact(name.rsplit(".", 1)[0] + ("_md" if name.endswith(".md") else ""), name, label, kind, path))
    return {a.artifact_id: a for a in found}


def _zip(path: Path, members: list[tuple[Path, str]]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for source, arcname in members:
            z.write(source, arcname)
    return path


STATUS = {True: "pass", False: "fail"}


def _result(result, t: Translation, seconds: float) -> dict[str, Any]:
    report = result.reports.report if result.reports else {}
    summary = report.get("summary", {})
    ledger = result.mutation.ledger
    bad = [e for e in ledger if e.case_class == "bad" and e.expected_check not in ("none", "")]
    records = sum(result.final_validation.records.values())
    checks = report.get("checks", [])
    sections = [
        {"key": "schema", "title": "Valid data before defects",
         "status": STATUS[result.validation.ok], "detail": result.validation.summary() + " (schema and configuration)"},
        {"key": "reconciliation", "title": "Defects found by the validator",
         "status": STATUS[result.reconciliation.ok], "detail": result.reconciliation.summary()},
        {"key": "checks", "title": "Findings per check (expected vs found)",
         "status": STATUS[all(c.get("match", True) for c in checks)],
         "detail": "; ".join(f"{c['entity']} {c['check']}: {c['actual']}/{c['expected']}" for c in checks) or "no deliberate findings"},
        {"key": "relationships", "title": "Referential integrity",
         "status": STATUS[all(r.get("violations_found") == r.get("violations_expected") for r in report.get("referential_integrity", []))],
         "detail": "; ".join(f"{r['relationship_id']} {r['parent']}->{r['child']}: {r['violations_found']} violations "
                             f"({r['violations_expected']} planned)" for r in report.get("referential_integrity", [])) or "no relationships"},
        {"key": "rules", "title": "Business rules",
         "status": STATUS[all(r.get("violations_found") == r.get("violations_expected") for r in report.get("rule_conformance", []))],
         "detail": "; ".join(f"{r['rule_id']} ({r.get('description') or ''}): {r['violations_found']} violations "
                             f"({r['violations_expected']} planned)" for r in report.get("rule_conformance", [])) or "no rules"},
        {"key": "outputs", "title": "Files written and read back",
         "status": STATUS[all(o.get("parsed_ok", True) for o in report.get("outputs", []))],
         "detail": f"{len(report.get('outputs', []))} files; skipped: "
                   + (", ".join(f"{s.format} ({s})" for s in result.written.skipped) or "none")},
        {"key": "schema_source", "title": "Schema used", "status": "info", "detail": t.schema_source},
    ]
    if t.notes or result.mutation.skipped:
        sections.append({"key": "notes", "title": "Notes", "status": "warn", "detail": " · ".join(t.notes + result.mutation.skipped)})
    short = [f"{a.rule_id} {a.applied}/{a.requested}" for a in result.mutation.allocation if a.applied != a.requested]
    if short:
        sections.append({"key": "shortfalls", "title": "Rules that could not reach their row count", "status": "warn",
                         "detail": ", ".join(short)})
    return {
        "summary": {"records_generated": records, "entities_generated": len(result.final_validation.records),
                    "duration_ms": int(seconds * 1000), "schema_validation_status": "passed" if result.validation.ok else "failed",
                    "defects_injected": len(ledger), "defects_detected": len(result.reconciliation.found & result.reconciliation.expected),
                    "status": summary.get("status")},
        "quality_report": {"generated_by": "SynthForge backend validator", "rows_checked": records,
                           "created_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "sections": sections},
        "notes": t.notes + result.mutation.skipped,
    }


def cleanup(store: JobStore) -> None:
    shutil.rmtree(store.root, ignore_errors=True)
