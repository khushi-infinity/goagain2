"""Command line.

    python -m synthforge formats                         what we can read and write
    python -m synthforge convert retail_orders.sql -o retail_orders.canonical.json
    python -m synthforge generate generation_config.json --out output
    python -m synthforge export retail_orders.canonical.json data/json --formats csv,parquet --out build/data
    python -m synthforge compare ours.canonical.json reference.canonical.json
    python -m synthforge samples                         every organiser answer key, scored
    python -m synthforge serve                           the web app and its API on http://127.0.0.1:8000

convert (stage 1) turns a schema into the common format. generate (stage 2) makes valid rows
from a generation config and checks them, then adds the defects, anomalies and boundary values
of the config and its profile (step 4, recorded in anomaly_ledger.csv), checks again, and
writes them (stage 3) with quality_report.json / .md and manifest.json; it exits with 1 when
the quality report says FAIL. export writes rows that already exist (JSON / JSON Lines files) in the
output formats.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

from .canonical import CanonicalSchema
from .compare import compare_schemas
from .converters import Hints, all_converters, convert_file
from .dataset import Dataset, load_dataset, read_rows
from .engines import WriteOptions, all_engines, write_formats
from .generator import GenerationConfig
from .pipeline import locate_schema, pack_id_for, run
from .samples import (
    ENGINE_SAMPLES,
    SAMPLE_ZIP,
    SampleFiles,
    run_converter_samples,
    run_engine_sample,
    run_generator_samples,
    run_mutation_samples,
    run_validator_samples,
)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except (ValueError, KeyError, OSError) as exc:   # ConversionError and bad JSON are ValueErrors; OSError: file problems
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m synthforge",
                                     description="SynthForge: schemas to the common format, rows to output formats.")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    formats = commands.add_parser("formats", help="list the schema formats we read and the data formats we write")
    formats.set_defaults(run=_formats)

    convert = commands.add_parser("convert", help="convert one schema file to canonical JSON (stage 1)")
    convert.add_argument("input", help="schema file (.sql, .schema.json, .openapi.yaml, .csv, .canonical.json)")
    convert.add_argument("-o", "--output", help="where to write the canonical JSON (default: print it)")
    convert.add_argument("-f", "--format", dest="format_id", choices=[c.format_id for c in all_converters()],
                         help="input format (default: worked out from the file)")
    convert.add_argument("--schema-id", help="schema_id to use (default: from the file name)")
    convert.add_argument("--schema-version", help="schema_version to use (default: from the file, else 1.0.0)")
    convert.add_argument("--title", help="title to use")
    convert.add_argument("--entity-name", help="entity name, for formats that hold one record type")
    convert.add_argument("--compare", metavar="REFERENCE", help="also score the result against this canonical file")
    convert.add_argument("-q", "--quiet", action="store_true", help="don't list the notes")
    convert.set_defaults(run=_convert)

    generate = commands.add_parser("generate", help="make valid rows from a generation config, check them, write them")
    generate.add_argument("config", help="a generation_config.json (the organisers' format), or the folder holding one")
    generate.add_argument("--schema", help="the schema, in any format we read (default: the config's schema.path)")
    generate.add_argument("-o", "--out", default="output", help="output folder (default: output); files go to <out>/data")
    generate.add_argument("--formats", help="comma-separated formats, or all (default: the config's outputs.formats)")
    generate.add_argument("--seed", type=int, help="use this seed instead of the config's")
    generate.add_argument("--profile", help="use this built-in profile instead of the config's (valid, mixed_quality, "
                                            "negative, boundary, anomaly_rich, sparse, high_volume, schema_drift)")
    generate.set_defaults(run=_generate)

    export = commands.add_parser("export", help="write rows in the output formats (stage 3)")
    export.add_argument("schema", help="the schema, in any format we read (canonical JSON is used as is)")
    export.add_argument("data", help="a folder of <entity>.json / <entity>.jsonl files, or one such file")
    export.add_argument("--formats", default="all", help="comma-separated formats, or all (default: all)")
    export.add_argument("-o", "--out", default="output/data", help="output folder (default: output/data)")
    export.add_argument("--rows-per-file", type=int, help="split each entity into files of this many rows")
    export.add_argument("--entity", help="entity of a single data file (default: the schema's only entity)")
    export.set_defaults(run=_export)

    compare = commands.add_parser("compare", help="compare two canonical JSON files")
    compare.add_argument("ours")
    compare.add_argument("reference")
    compare.add_argument("--soft", action="store_true", help="also list description and title differences")
    compare.set_defaults(run=_compare)

    serve = commands.add_parser("serve", help="run the web app and its API (needs fastapi and uvicorn)")
    serve.add_argument("--host", default="127.0.0.1", help="address to listen on (default 127.0.0.1)")
    serve.add_argument("--port", type=int, default=8000, help="port (default 8000)")
    serve.set_defaults(run=_serve)

    samples = commands.add_parser("samples", help="score the converters and engines against the organisers' samples")
    samples.add_argument("--samples", help=f"sample zip or unzipped folder (default: {SAMPLE_ZIP} in this or a parent folder)")
    samples.add_argument("--out", help="folder to keep what we wrote (default: a temporary folder)")
    samples.set_defaults(run=_samples)
    return parser


def _serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:
        raise OSError("the web server needs fastapi and uvicorn: pip install -r code/requirements.txt") from None
    from .server import create_app
    print(f"SynthForge web app and API on http://{args.host}:{args.port}  (Ctrl+C to stop)")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")
    return 0


def _formats(args: argparse.Namespace) -> int:
    print("Schema formats we read (stage 1, convert):")
    for converter in all_converters():
        print(f"  {converter.format_id:<16} {converter.label:<46} {', '.join(converter.extensions) or '-'}")
    print("\nData formats we write (stage 3, export):")
    for engine in all_engines():
        print(f"  {', '.join(engine.formats):<16} {engine.label}")
    return 0


def _convert(args: argparse.Namespace) -> int:
    hints = Hints(schema_id=args.schema_id, schema_version=args.schema_version, title=args.title,
                  entity_name=args.entity_name)
    result = convert_file(args.input, args.format_id, hints)
    if args.output:
        Path(args.output).write_text(result.schema.to_json(), encoding="utf-8")
    else:
        sys.stdout.write(result.schema.to_json())
    if not args.quiet:
        print(f"{Path(args.input).name} read as {result.format_id}: {result.summary()}", file=sys.stderr)
        for note in result.notes:
            print(f"  {note}", file=sys.stderr)
    if args.compare:
        reference = CanonicalSchema.from_json(Path(args.compare).read_text(encoding="utf-8"))
        report = compare_schemas(result.schema, reference)
        print(report.as_text(), file=sys.stderr)
        return 1 if report.conflicts else 0
    return 0


def _generate(args: argparse.Namespace) -> int:
    config_path = Path(args.config)
    if config_path.is_dir():                                   # a pack's input/ folder: use the config inside it
        config_path = config_path / "generation_config.json"
    if not config_path.is_file():
        raise FileNotFoundError(f"no generation config at {config_path}")
    config = GenerationConfig.load(config_path)
    if args.seed is not None:
        config.seed = args.seed
    if args.profile:
        config.raw["profile"] = args.profile
        config.raw.pop("profile_file", None)
    schema_file = locate_schema(config, config_path, args.schema)
    schema = convert_file(schema_file.path).schema
    formats = [f.strip() for f in args.formats.split(",")] if args.formats else None
    result = run(schema, config, Path(args.out), formats, config_path=config_path, pack_id=pack_id_for(config_path),
                 schema_file=schema_file)

    print(f"generated {schema.schema_id} with seed {config.seed}: "
          + ", ".join(f"{name} {count}" for name, count in result.validation.records.items()))
    if result.stream is not None:
        _print_stream(result.stream)
    print(f"1. valid rows, checked against the schema and the config: {result.validation.summary()}")
    _print_mutation(result)
    print(f"3. checked again after the changes: {result.final_validation.summary()}")
    print(f"   ledger vs validator: {result.reconciliation.summary()}")
    print(f"4. written to {args.out}:")
    print(f"  {'ledger':<11} {result.ledger_path}  ({len(result.mutation.ledger)} entries)")
    for f in result.written.files:
        print(f"  {f.format:<11} {f.path}  ({f.records} rows)")
    for skipped in result.written.skipped:
        print(f"  {skipped.format:<11} NOT WRITTEN: {skipped}")
    return _print_reports(result)


def _print_reports(result) -> int:
    reports, flags = result.reports, result.anomalies
    summary = reports.report["summary"]
    if flags.flags or flags.covered or flags.not_run:
        unit = "batch(es)" if getattr(result, "stream", None) is not None else "row(s)"
        print(f"5. anomaly checks: {len(flags.flags)} {unit} flagged"
              + "".join(f"; not run: {n}" for n in flags.not_run))
    print(f"6. quality report: {summary['status']}: {summary['total_records']} records, {summary['valid_records']} valid; "
          f"{summary['deliberate_failures_expected']} deliberate findings expected, "
          f"{summary['checks_failed_or_flagged']} found, {summary['missed_defects']} missed, "
          f"{summary['unexplained_findings']} unexplained")
    for note in summary["notes"]:
        print(f"   {note}")
    for b in reports.report.get("batch_findings", []):
        print(f"   batch {b['class']:<4} {b['check']:<22} {b['ref']}: {b['detail']}")
    for path in (reports.json_path, reports.markdown_path, reports.manifest_path):
        print(f"  {path}")
    return 0 if reports.status == "PASS" else 1


def _print_stream(stream) -> None:
    s = stream.settings
    delivered = stream.delivered()
    print(f"   pipeline mode: stream {s.stream}, {len(stream.batches)} batches of {s.batch_minutes} min, "
          f"{len(delivered)} delivered, {sum(len(b.rows) for b in delivered)} events; checkpoint log {s.checkpoint_log}")


def _print_mutation(result) -> None:
    profile, mutation = result.profile, result.mutation
    mix = ", ".join(f"{k.removesuffix('_pct')} {v}%" for k, v in profile.quality_mix.items()) or "none"
    print(f"2. profile {profile.profile_id} ({profile.source}): {mix}")
    for setting in result.settings_from_profile:
        print(f"   applied before generating: {setting}")
    if not mutation.allocation:
        print("   no changes: every row stays valid")
        return
    for b in mutation.budgets:
        print(f"   {b['entity']:<18} {b['class']:<15} {b['budget']:>3} of {b['records']} rows ({b['percentage']}%)")
    print(f"   {'rule':<6} {'defect':<31} {'entity':<18} {'class':<15} {'rows':>4}  how")
    for a in mutation.allocation:
        rows = f"{a.applied}" if a.applied == a.requested else f"{a.applied}/{a.requested}"
        print(f"   {a.rule_id:<6} {a.defect_id:<31} {a.entity:<18} {a.case_class:<15} {rows:>4}  {a.how}"
              + (f"  ({a.note})" if a.note else ""))


def _export(args: argparse.Namespace) -> int:
    schema = convert_file(args.schema).schema
    data = Path(args.data)
    if data.is_dir():
        dataset = load_dataset(schema, data)
    else:
        if not args.entity and len(schema.entities) != 1:
            raise ValueError(f"the schema has {len(schema.entities)} entities: name the file's entity with --entity")
        entity = schema.entity(args.entity or schema.entities[0].name)
        rows = read_rows(data.read_text(encoding="utf-8"), entity, json_lines=data.suffix == ".jsonl")
        dataset = Dataset(schema, {entity.name: rows})
    formats = [f.strip() for f in args.formats.split(",") if f.strip()]
    result = write_formats(dataset, formats, WriteOptions(Path(args.out), rows_per_file=args.rows_per_file))
    for f in result.files:
        print(f"{f.format:<11} {f.path}  ({f.records} rows){'  ' + f.note if f.note else ''}")
    for skipped in result.skipped:
        print(f"{skipped.format:<11} NOT WRITTEN: {skipped}")
    return 0


def _compare(args: argparse.Namespace) -> int:
    ours = json.loads(Path(args.ours).read_text(encoding="utf-8"))
    reference = json.loads(Path(args.reference).read_text(encoding="utf-8"))
    report = compare_schemas(ours, reference)
    print(report.as_text(show_soft=args.soft))
    return 1 if report.conflicts else 0


def _samples(args: argparse.Namespace) -> int:
    files = SampleFiles(Path(args.samples)) if args.samples else SampleFiles.locate()
    if files is None:
        print(f"error: sample data not found; run from the repo or pass --samples (looked for {SAMPLE_ZIP})",
              file=sys.stderr)
        return 1
    print(f"Organisers' samples from {files}\n")
    failures = _converter_table(files, Path(args.out) if args.out else None)
    failures += _generator_table(files)
    if args.out:
        failures += _engine_table(files, Path(args.out))
        print(f"\nWhat we wrote is in {args.out}/ (canonical/ for stage 1, engines_N/ for stage 3)")
    else:
        with tempfile.TemporaryDirectory() as tmp:
            failures += _engine_table(files, Path(tmp))
    return 1 if failures else 0


def _converter_table(files: SampleFiles, out: Path | None) -> int:
    print("STAGE 1  Converters: native schema -> canonical JSON, scored against the organisers' canonical file")
    print(f"  {'native schema':<42} {'format':<15} {'match':>7} {'conflicts':>10} {'extra':>6}  known gaps")
    failures, gaps = 0, []
    for check in run_converter_samples(files):
        case, report = check.case, check.report
        unexpected = report.unexpected(case.known_gaps)
        failures += bool(unexpected)
        print(f"  {case.name:<42} {case.format_id:<15} {report.score:>6}% {len(report.conflicts):>10} "
              f"{len(report.extra):>6}  {len(case.known_gaps)}")
        gaps += [f"    {case.name}: {path} ({why})" for path, why in case.known_gaps.items()]
        gaps += [f"    {case.name}: UNEXPECTED {d}" for d in unexpected]
        if out:
            (out / "canonical").mkdir(parents=True, exist_ok=True)
            (out / "canonical" / Path(case.reference).name).write_text(check.result.schema.to_json(), encoding="utf-8")
    if gaps:
        print("  What the native formats cannot say (so no converter can recover it):")
        print("\n".join(gaps))
    return failures


def _generator_table(files: SampleFiles) -> int:
    print("\nSTAGE 2  Generator: the organisers' configs run by us, every row checked against schema and config")
    failures = 0
    for check in run_generator_samples(files):
        counts = ", ".join(f"{name} {n}" for name, n in check.report.records.items())
        failures += not check.report.ok
        print(f"  {check.name:<34} {check.report.summary()}")
        print(f"  {'':<34} rows: {counts}")
    print("  Validator, checked on the organisers' own rows:")
    for check in run_validator_samples(files):
        failures += not check.ok
        if not check.expected:
            print(f"  {check.sample.name:<34} {check.report.summary()}" + ("" if check.ok else "  MISMATCH"))
        else:
            verdict = "same findings as their expected_results.json" if check.ok else f"MISMATCH: expected {check.expected}"
            print(f"  {check.sample.name:<34} {len(check.report.findings)} findings, {verdict}")
    print("\nSTEP 4   Mutation: the organisers' defect configs run by us on our valid rows; the validator must")
    print("         find every bad ledger entry (row and check) and nothing else")
    for check in run_mutation_samples(files):
        failures += not check.ok
        classes = Counter(e.case_class for e in check.result.ledger if e.record_position)
        print(f"  {check.name:<34} {len(check.result.allocation)} rules, rows changed: "
              + ", ".join(f"{c} {n}" for c, n in sorted(classes.items())))
        print(f"  {'':<34} {check.reconciliation.summary()}"
              + (f"; SHORT: {', '.join(check.shortfalls)}" if check.shortfalls else ""))
    return failures


def _engine_table(files: SampleFiles, out: Path) -> int:
    print("\nSTAGE 3  Output engines: the organisers' rows written in every format, compared with their files")
    failures = 0
    for index, sample in enumerate(ENGINE_SAMPLES, start=1):
        _, checks = run_engine_sample(files, sample, out / f"engines_{index}")
        print(f"  {sample.name}")
        by_format: dict[str, list] = defaultdict(list)
        for check in checks:
            by_format[check.format].append(check)
            failures += not check.ok
        for fmt, items in by_format.items():
            counts = Counter(c.verdict for c in items)
            summary = ", ".join(f"{n} {verdict}" for verdict, n in counts.items())
            details = [f"{c.target}: {c.detail}" for c in items if c.detail]
            print(f"    {fmt:<11} {summary}" + (f" ({'; '.join(details)})" if details else ""))
    print("  (same content: every file inside the XLSX zip matches; only the zip compression differs)")
    return failures
