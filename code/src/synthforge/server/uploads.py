"""Upload and generate: the uploaded files -> one pipeline run -> one zip to download.

The page has a slot for each kind of file, so nothing is guessed and nothing is read from
the server's own disk:

    config    generation_config.json (required)
    schemas   one or more schema files (required): SQL DDL, JSON Schema, OpenAPI, a CSV data
              dictionary or canonical JSON; the format of each is detected by stage 1. The one
              named by the config's schema.path is the main schema; the others are there for
              anything else the config names (P03's schema drift names a second schema).
    profile   a profile JSON (optional; otherwise the built-in profile the config names)

Then the same run as `python -m synthforge generate`: valid data checked against schema and
config, the defects of the config and profile, the ledger checked against the validator,
every output format, the quality report and the manifest. All of it comes back as one zip.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from ..converters import convert_text, detect_format
from ..generator import GenerationConfig
from ..pipeline import run
from ..profiles import Profile, load_profile

CONFIG_KEYS = {"seed", "volume", "defects", "quality_mix", "distributions", "boundary_cases", "outputs", "mode",
               "config_id", "config_version", "date_range", "schema", "pipeline", "api"}


class UploadError(ValueError):
    """The uploaded files can't be run as they are; the message says what to change."""


@dataclass
class UploadedFile:
    name: str
    data: bytes

    @property
    def text(self) -> str:
        return self.data.decode("utf-8-sig")


@dataclass
class RunOutcome:
    run_id: str
    folder: Path
    bundle: Path
    status: str
    steps: list[str]
    files: list[dict[str, Any]]
    notes: list[str] = field(default_factory=list)
    seconds: float = 0.0

    def public(self) -> dict[str, Any]:
        return {"run_id": self.run_id, "status": self.status, "steps": self.steps, "files": self.files,
                "notes": self.notes, "seconds": round(self.seconds, 2), "download": f"/api/v1/runs/{self.run_id}/download"}


def read_config(f: UploadedFile) -> dict[str, Any]:
    try:
        doc = json.loads(f.text)
    except (ValueError, UnicodeDecodeError):
        raise UploadError(f"{f.name} is not JSON: upload your generation_config.json in the config slot") from None
    if not isinstance(doc, dict) or len(CONFIG_KEYS & doc.keys()) < 2 or "entities" in doc:
        raise UploadError(f"{f.name} does not look like a generation config (seed, volume, schema, defects, ...); "
                          "a schema goes in the schema slot")
    return doc


def read_schemas(schemas: list[UploadedFile], config: dict[str, Any]) -> tuple[UploadedFile, str, list[UploadedFile]]:
    """(main schema, its format, every schema file). The main one is the file named by schema.path."""
    if not schemas:
        raise UploadError("upload at least one schema file")
    formats = {}
    for f in schemas:
        try:
            formats[f.name] = detect_format(f.text, f.name)
        except Exception:
            raise UploadError(f"{f.name} is not a schema we can read (SQL DDL, JSON Schema, OpenAPI, CSV data "
                              "dictionary or canonical JSON)") from None
    names = [f.name for f in schemas]
    if len(set(names)) != len(names):
        raise UploadError("two schema files have the same name: " + ", ".join(sorted({n for n in names if names.count(n) > 1})))
    wanted = PurePosixPath(str((config.get("schema") or {}).get("path") or "")).name
    main = next((f for f in schemas if f.name == wanted), None)
    if main is None and len(schemas) == 1:
        main = schemas[0]
    if main is None:
        raise UploadError(f"the config's schema.path names {wanted or 'no file'}, and none of the uploaded schemas "
                          f"({', '.join(names)}) has that name; rename it or upload only the one to use")
    return main, formats[main.name], schemas


def _referenced_paths(config: Any, name: str) -> set[str]:
    """Every path string in the config that ends with this file name (schema.path, a drift's to_schema, ...)."""
    found: set[str] = set()
    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
        elif isinstance(value, str) and PurePosixPath(value).name == name and not PurePosixPath(value).is_absolute() \
                and ".." not in PurePosixPath(value).parts:
            found.add(value)
    walk(config)
    return found


def generate_from_upload(config_file: UploadedFile, schemas: list[UploadedFile], profile_file: UploadedFile | None,
                         root: Path, formats: list[str] | None = None) -> RunOutcome:
    started = time.monotonic()
    raw = read_config(config_file)
    main, fmt, all_schemas = read_schemas(schemas, raw)
    schema = convert_text(main.text, fmt, filename=main.name).schema

    run_id = "run_" + uuid.uuid4().hex[:12]
    folder = root / run_id
    inputs = folder / "input"
    inputs.mkdir(parents=True)
    config_path = inputs / "generation_config.json"
    config_path.write_bytes(config_file.data)
    notes: list[str] = []
    for f in all_schemas:                                  # each schema where the config's paths point (inside the run)
        (inputs / f.name).write_bytes(f.data)
        refs = _referenced_paths(raw, f.name)
        for ref in refs:
            target = folder / ref
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(f.data)
        if f is not main and not refs:
            notes.append(f"{f.name} was uploaded but the config does not name it")
    profile: Profile
    if profile_file is not None:
        try:
            profile = Profile.from_dict(json.loads(profile_file.text), profile_file.name)
        except (ValueError, UnicodeDecodeError):
            raise UploadError(f"{profile_file.name} is not a profile JSON") from None
        (inputs / profile_file.name).write_bytes(profile_file.data)
        notes.append(f"profile {profile.profile_id} from {profile_file.name}")
    else:
        profile = load_profile({k: v for k, v in raw.items() if k != "profile_file"})    # built-in, by name
    config = GenerationConfig.from_dict(raw)
    pack_id = str(raw.get("config_id") or run_id)
    out = folder / "output"
    result = run(schema, config, out, formats=formats, profile=profile, config_path=config_path, pack_id=pack_id)

    steps = [
        f"schema {main.name} read as {fmt}: {len(schema.entities)} entities, {len(schema.relationships)} "
        f"relationships, {len(schema.rules)} rules" + (f" (also uploaded: {', '.join(f.name for f in all_schemas if f is not main)})"
                                                       if len(all_schemas) > 1 else ""),
        f"valid rows checked against the schema and the config: {result.validation.summary()}",
        f"profile {result.profile.profile_id}: {len(result.mutation.ledger)} ledger entries from "
        f"{len(result.mutation.allocation)} rules",
        f"checked again: {result.final_validation.summary()}",
        f"ledger vs validator: {result.reconciliation.summary()}",
    ]
    if result.reports:
        steps.append(f"quality report: {result.reports.status}")
    notes += list(result.mutation.skipped)
    notes += [f"{a.rule_id} {a.defect_id}: {a.applied} of {a.requested} rows ({a.note})"
              for a in result.mutation.allocation if a.applied != a.requested]
    notes += [f"{s.format} not written: {s}" for s in result.written.skipped]
    bundle = _bundle(folder, out)
    listing = [{"path": p.relative_to(out).as_posix(), "bytes": p.stat().st_size}
               for p in sorted(out.rglob("*")) if p.is_file()]
    status = result.reports.status if result.reports else ("PASS" if result.reconciliation.ok else "FAIL")
    return RunOutcome(run_id, folder, bundle, status, steps, listing, notes, time.monotonic() - started)


def _bundle(folder: Path, out: Path) -> Path:
    path = folder / "synthforge_output.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.rglob("*")):
            if p.is_file():
                z.write(p, Path("output") / p.relative_to(out))
        for p in sorted((folder / "input").glob("*")):
            z.write(p, Path("input") / p.name)
    return path


class RunStore:
    """Finished runs, so their zip can be downloaded after the page shows the result."""

    def __init__(self, root: Path | None = None, keep: int = 50) -> None:
        self.root = Path(root or tempfile.mkdtemp(prefix="synthforge-runs-"))
        self.keep = keep
        self.runs: dict[str, RunOutcome] = {}

    def add(self, outcome: RunOutcome) -> None:
        self.runs[outcome.run_id] = outcome
        while len(self.runs) > self.keep:                    # keep the disk tidy
            old = self.runs.pop(next(iter(self.runs)))
            shutil.rmtree(old.folder, ignore_errors=True)
