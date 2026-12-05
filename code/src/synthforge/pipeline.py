"""One generation run, in a fixed order:

    1. generate   the full volume of valid rows               (synthforge.generator)
    2. validate   every row against the schema and the config  (synthforge.validator)
                  -> must be zero findings, or the run stops here
    3. mutate     defects, anomalies and boundary values, by the config's and the
                  profile's percentages and counts; every change goes in the ledger
                                                               (synthforge.mutation)
    4. re-check   validate the changed rows (schema only) and match the findings with
                  the ledger: every bad entry found, nothing else -> or the run stops
    5. write      the requested formats and anomaly_ledger.csv (synthforge.engines);
                  in api mode the requests, responses, batch call, contract cases and
                  expected outcomes instead (synthforge.api)
    6. report     the config's anomaly checks flag unusual rows (found in step 4); then
                  quality_report.json / .md compare requested, generated and detected, and
                  manifest.json hashes the config, the schema and every file written
                  (synthforge.report)

In api mode the row counts come from the config's api block (valid cases plus one case per
defect), and each defect rule only changes rows of its own group of cases.

In pipeline mode (an event stream, the organisers' P03) the rows are events in batches
(synthforge.generator.stream); step 4 applies the config's stream defects by batch target
(synthforge.mutation.stream); the checks add late arrival, schema conformance and the batch
checks (synthforge.validator.stream_checks); step 5 writes one JSON Lines file per delivered
batch and the checkpoint log, reads them back and checks them again; the quality report gets
batch_findings.
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path

from .api import ApiCases, echo_requests, order_ledger, plan_cases, write_api
from .canonical import CanonicalSchema
from .converters import convert_file
from .dataset import Dataset
from .dataset.stream import Stream, StreamSettings, read_stream
from .engines import EngineResult, OutputFile, WriteOptions, write_formats
from .engines.stream_writer import write_stream
from .generator import ConfigError, GenerationConfig, GenerationError, generate
from .generator.stream import generate_stream
from .mutation import MutationResult, PlanError, Reconciliation, mutate, reconcile, write_ledger
from .mutation.stream import mutate_stream
from .profiles import Profile, apply_to_config, load_profile
from .report import ReportInput, Reports, Source, requested_volume, write_reports
from .validator import ValidationReport, validate
from .validator.anomaly_checks import AnomalyFlags, anomaly_flags
from .validator.stream_checks import validate_stream


@dataclass
class Made:
    """Steps 1 to 4 of a run: the rows, made, checked, changed and checked again (nothing written yet)."""
    config: GenerationConfig              # as used: in api mode with the volume the cases imply
    validation: ValidationReport          # the valid rows, checked against schema + config: 0 findings
    profile: Profile
    mutation: MutationResult
    final_validation: ValidationReport    # the changed rows, checked against the schema
    reconciliation: Reconciliation        # the ledger vs final_validation
    anomalies: AnomalyFlags = field(default_factory=AnomalyFlags)    # rows the config's anomaly checks flag
    settings_from_profile: list[str] = field(default_factory=list)
    api: ApiCases | None = None           # api mode: the cases (single requests, batch items, responses)
    stream: Stream | None = None          # pipeline mode: the changed stream (batches, files, versions)

    @property
    def dataset(self) -> Dataset:
        return self.mutation.dataset


@dataclass
class RunResult(Made):
    ledger_path: Path = Path("anomaly_ledger.csv")
    written: EngineResult = field(default_factory=EngineResult)
    reports: Reports | None = None


def make(schema: CanonicalSchema, config: GenerationConfig, profile: Profile | None = None,
         config_path: str | Path | None = None) -> Made:
    """Generate, validate (must be 0 findings), mutate, and check the ledger against the validator."""
    profile = profile or load_profile(config.raw, config_path)
    settings = apply_to_config(profile, config.raw)
    if config.mode == "pipeline":
        return _make_stream(schema, config, profile, settings, config_path)

    cases = plan_cases(schema, config) if config.mode == "api" else None
    if cases is None:
        clean = generate(schema, config)
    else:
        config = _with_api_volume(config, cases)
        clean = echo_requests(generate(schema, dataclasses.replace(config, volume=cases.generation_volume())), cases)
    report = validate(clean, config)
    if not report.ok:
        raise GenerationError(f"the generated rows are not valid ({report.summary()}):\n{_first(report)}")

    mutation = mutate(clean, config, profile, cases.scope if cases else None)
    if cases is not None:
        mutation.ledger = order_ledger(mutation.ledger, cases)
    final = validate(mutation.dataset)
    reconciliation = reconcile(mutation.ledger, final.findings)
    if not reconciliation.ok:
        raise GenerationError(f"the changed rows don't match the ledger: {reconciliation.summary()}\n{_first(final)}")
    anomalies = anomaly_flags(mutation.dataset, config.raw.get("anomaly_checks"), final.findings)
    return Made(config, report, profile, mutation, final, reconciliation, anomalies, settings, cases)


def _make_stream(schema: CanonicalSchema, config: GenerationConfig, profile: Profile, applied: list[str],
                 config_path: str | Path | None) -> Made:
    """make() for an event stream: the valid batches, checked (0 findings), the stream defects, checked again."""
    settings = StreamSettings.from_config(config.raw, schema)
    clean = generate_stream(schema, config, settings)
    report = validate_stream(clean, config)
    if not report.ok:
        raise GenerationError(f"the generated events are not valid ({report.summary()}):\n{_first(report)}")
    mutation = mutate_stream(clean, config, profile, _drift_schemas(config, config_path))
    final = validate_stream(mutation.stream)
    reconciliation = reconcile(mutation.ledger, final.findings)
    if not reconciliation.ok:
        raise GenerationError(f"the changed events don't match the ledger: {reconciliation.summary()}\n{_first(final)}")
    flags = [f for f in final.findings if f.is_flag]
    outliers = [c.get("check") for c in config.raw.get("anomaly_checks") or [] if c.get("check") == "outlier"]
    anomalies = AnomalyFlags(flags=flags, not_run=[f"{c}: not run in pipeline mode" for c in outliers])
    return Made(config, report, profile, mutation, final, reconciliation, anomalies, applied, stream=mutation.stream)


def _drift_schemas(config: GenerationConfig, config_path: str | Path | None) -> dict[str, CanonicalSchema]:
    """Each SCHEMA_DRIFT rule's params.to_schema, read: looked up like the config's own schema."""
    found: dict[str, CanonicalSchema] = {}
    for item in config.raw.get("defects") or []:
        name = (item.get("params") or {}).get("to_schema") if isinstance(item, dict) else None
        if name and item.get("defect_id") == "SCHEMA_DRIFT" and name not in found:
            found[name] = convert_file(_find_file(str(name), config_path)).schema
    return found


def _find_file(relative: str, config_path: str | Path | None) -> Path:
    config_dir = Path(config_path).resolve().parent if config_path else Path.cwd()
    for base in [Path.cwd(), config_dir, *config_dir.parents]:
        if (base / relative).is_file():
            return base / relative
    raise FileNotFoundError(f"{relative} not found next to the config or above it")


def _write_stream(made: Made, schema: CanonicalSchema, data_dir: Path, formats: list[str] | None) -> EngineResult:
    """The batches and the checkpoint log; then read back from disk, they must give the same findings."""
    other = [f for f in formats or made.config.formats or [] if f != "jsonl"]
    if other:
        raise ConfigError(f"pipeline mode writes JSON Lines batches (jsonl), not {', '.join(other)}")
    written = write_stream(made.stream, data_dir)
    back = validate_stream(read_stream(data_dir, schema, made.stream.settings, made.stream.versions))
    key = lambda f: (f.entity, f.position or f.ref, f.check)    # noqa: E731
    if sorted(map(key, back.findings), key=str) != sorted(map(key, made.final_validation.findings), key=str):
        raise GenerationError("the written batches, read back, don't give the findings the stream had in memory")
    return written


def _stream_volume(made: Made) -> dict[str, str]:
    s = made.stream.settings
    size = s.events_per_batch if isinstance(s.events_per_batch, int) else \
        f"{s.events_per_batch['min']}-{s.events_per_batch['max']}"
    return {s.stream: f"{s.batches} batches x {size} events"}


def _batch_findings(made: Made) -> dict[str, list]:
    """The checks on whole batches (pipeline mode), as the organisers' P03 report lists them."""
    return {"batch_findings": [{"check": f.check, "ref": f.ref, "class": "flag" if f.is_flag else "fail",
                                "detail": f.message}
                               for f in made.final_validation.findings if f.ref and not f.position]}


def run(schema: CanonicalSchema, config: GenerationConfig, out_dir: str | Path,
        formats: list[str] | None = None, profile: Profile | None = None,
        config_path: str | Path | None = None, pack_id: str | None = None,
        schema_file: SchemaFile | None = None) -> RunResult:
    """make(), then write the data and anomaly_ledger.csv under out_dir, then the quality report
    and the manifest. schema_file: where the schema was read from, for its hash in the manifest."""
    made = make(schema, config, profile, config_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ledger_path = out / "anomaly_ledger.csv"
    pack = pack_id or made.config.config_id or schema.schema_id
    ledger = made.mutation.ledger
    if made.stream is not None:
        write_ledger(ledger, ledger_path, pack)
        written = _write_stream(made, schema, out / "data", formats)
    elif made.api is None:
        write_ledger(ledger, ledger_path, pack)
        written = write_formats(made.dataset, formats or made.config.formats or "all", WriteOptions(out / "data"))
    else:
        write_ledger(ledger, ledger_path, pack, position_text=lambda e: e.record_ref)
        tables = {e.name: list(made.dataset.rows(e.name)) for e in made.dataset.entities()}
        written = EngineResult(write_api(made.api, schema, made.config, tables, made.final_validation.findings,
                                         ledger, out / "data"))

    root = out.resolve().parent
    inputs = ReportInput(
        pack_id=pack, schema=schema, config=made.config, profile=made.profile,
        records={e.name: made.dataset.count(e.name) or 0 for e in made.dataset.entities()},
        ledger=ledger, allocation=made.mutation.allocation,
        findings=[f for f in made.final_validation.findings if not f.is_flag],
        anomalies=made.anomalies, outputs=written.files, root=root,
        volume_requested=(made.api.requested() if made.api else _stream_volume(made) if made.stream
                          else requested_volume(schema, made.config)),
        extra=_batch_findings(made) if made.stream else {})
    config_source = Source.of(Path(config_path), _label(Path(config_path), root)) if config_path else Source(None, None)
    schema_source = Source.of(schema_file.path, schema_file.label) if schema_file else Source(None, None)
    reports = write_reports(inputs, out, OutputFile(ledger_path, "csv", "ledger", len(ledger)), config_source,
                            schema_source)
    return RunResult(**{f.name: getattr(made, f.name) for f in dataclasses.fields(Made)},
                     ledger_path=ledger_path, written=written, reports=reports)


@dataclass(frozen=True)
class SchemaFile:
    path: Path                            # the file read
    label: str                            # how the manifest names it (the config's schema.path, or as given)


def _label(path: Path, root: Path) -> str:
    """A path for the manifest: relative to the output's root folder, else to the current folder,
    else just the file name (never an absolute path)."""
    for base in (root, Path.cwd().resolve()):
        try:
            return path.resolve().relative_to(base).as_posix()
        except ValueError:
            continue
    return path.name


def _with_api_volume(config: GenerationConfig, cases: ApiCases) -> GenerationConfig:
    """The config with the row counts the api block implies (a volume entry must agree with them)."""
    volume = cases.volume()
    for entity, rows in volume.items():
        given = config.volume.get(entity)
        if given is not None and given != rows:
            raise ConfigError(f"volume.{entity} is {given}, but the api block makes {rows} cases")
    return dataclasses.replace(config, volume={**config.volume, **volume})


def find_schema(config: GenerationConfig, config_path: str | Path, schema_path: str | None = None) -> CanonicalSchema:
    """The schema given on the command line, else the config's schema.path, looked up from the
    current folder and from the config's folder and every folder above it."""
    return convert_file(locate_schema(config, config_path, schema_path).path).schema


def locate_schema(config: GenerationConfig, config_path: str | Path, schema_path: str | None = None) -> SchemaFile:
    """Where find_schema reads the schema from, and how the manifest names it."""
    if schema_path:
        return SchemaFile(Path(schema_path), Path(schema_path).as_posix())
    if not config.schema_path:
        raise FileNotFoundError("the config names no schema (schema.path); pass one with --schema")
    config_dir = Path(config_path).resolve().parent
    for base in [Path.cwd(), config_dir, *config_dir.parents]:
        candidate = base / config.schema_path
        if candidate.is_file():
            return SchemaFile(candidate, config.schema_path)
    raise FileNotFoundError(f"schema {config.schema_path} not found next to the config or above it; pass --schema")


def pack_id_for(config_path: str | Path) -> str | None:
    """The organisers' packs keep the config in <pack>/input/: the pack's folder name is its id."""
    path = Path(config_path).resolve()
    return path.parent.parent.name if path.parent.name == "input" else None


def _first(report: ValidationReport, limit: int = 20) -> str:
    return "\n".join(f"  {f}" for f in report.findings[:limit])
