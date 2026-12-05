"""The organisers' sample files as answer keys, read straight from their zip (never unpacked or changed).

Stage 1 (converters): each schema folder gives one model twice, as a native file (SQL, JSON
Schema, OpenAPI, CSV dictionary) and as the organisers' canonical JSON. Converting the native
file must give the canonical file, apart from known gaps: things the native format has no
way to say, which no converter can recover.

Stage 2 (generator + validator): we run the organisers' configs ourselves. Our random values
differ from theirs (different random generator), so the test is not "same rows" but "every
row passes the schema and the config". The validator itself is checked on the organisers'
rows: their valid pack P01 gives no findings, and their bad-data pack P02 gives exactly the
findings their expected_results.json lists.

Stage 3 (output engines): the packs hold the same rows in every format. We read their JSON
rows, write all formats ourselves, and compare file by file with theirs (see output_check.py).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .canonical import CanonicalSchema
from .compare import CompareReport, compare_schemas
from .converters import ConversionResult, Hints, convert_text
from .dataset import Dataset, read_rows
from .engines import EngineResult, WriteOptions, write_formats
from .generator import GenerationConfig, generate
from .mutation import MutationResult, Reconciliation
from .output_check import compare_files
from .pipeline import make
from .profiles import load_profile
from .validator import ValidationReport, validate

SAMPLE_ZIP = Path("docs") / "Data and FAQs" / "UC08_SynthForge_Sample_Data.zip"
ENV_VAR = "SYNTHFORGE_SAMPLES"          # optional: a sample zip or an unzipped folder


class SampleFiles:
    """Reads sample files by their path inside the organisers' package, from the zip or a folder."""

    def __init__(self, location: Path) -> None:
        self.location = Path(location)
        self._zip = zipfile.ZipFile(self.location) if self.location.is_file() else None

    @classmethod
    def locate(cls, start: Path | None = None) -> SampleFiles | None:
        """$SYNTHFORGE_SAMPLES if set, else docs/Data and FAQs/...zip in start or any folder above it."""
        if os.environ.get(ENV_VAR):
            return cls(Path(os.environ[ENV_VAR]))
        start = Path(start or Path.cwd()).resolve()
        for folder in [start, *start.parents]:
            if (folder / SAMPLE_ZIP).is_file():
                return cls(folder / SAMPLE_ZIP)
        return None

    def read_bytes(self, relative: str) -> bytes:
        if self._zip is not None:
            member = next((n for n in self._zip.namelist() if n == relative or n.endswith("/" + relative)), None)
            if member is None:
                raise FileNotFoundError(f"{relative} is not in {self.location}")
            return self._zip.read(member)
        for candidate in (self.location / relative, self.location / "SynthForge_Sample_Data" / relative):
            if candidate.is_file():
                return candidate.read_bytes()
        raise FileNotFoundError(f"{relative} is not under {self.location}")

    def read_text(self, relative: str) -> str:
        return self.read_bytes(relative).decode("utf-8-sig")

    def __str__(self) -> str:
        return str(self.location)


# ---- stage 1: converters ----------------------------------------------------------------

@dataclass(frozen=True)
class SampleCase:
    source: str                          # native schema, relative to the sample package root
    reference: str                       # the organisers' canonical version of it
    format_id: str
    hints: Hints                         # names the native file does not carry
    known_gaps: dict[str, str] = field(default_factory=dict)   # compare path -> why it can't be recovered

    @property
    def name(self) -> str:
        return PurePosixPath(self.source).name


_SQL_NO_MIN_LENGTH = "SQL has no way to say 'not empty' (min_length 1)"
_OPENAPI_NO_TIME_RANGE = "OpenAPI has no min/max for date-time strings"

SAMPLE_CASES: tuple[SampleCase, ...] = (
    SampleCase("01_schemas/relational_etl/retail_orders.sql",
               "01_schemas/relational_etl/retail_orders.canonical.json",
               "sql_ddl", Hints(schema_id="retail_orders"),
               {f"{e}.{f}.min_length": _SQL_NO_MIN_LENGTH for e, f in
                (("suppliers", "supplier_name"), ("products", "product_name"), ("customers", "full_name"))}),
    SampleCase("01_schemas/event_pipeline/shipment_event.v1.schema.json",
               "01_schemas/event_pipeline/shipment_event.v1.canonical.json",
               "json_schema", Hints(schema_id="shipment_events", entity_name="shipment_events")),
    SampleCase("01_schemas/event_pipeline/shipment_event.v2.schema.json",
               "01_schemas/event_pipeline/shipment_event.v2.canonical.json",
               "json_schema", Hints(schema_id="shipment_events", entity_name="shipment_events")),
    SampleCase("01_schemas/api_contract/appointments.openapi.yaml",
               "01_schemas/api_contract/appointments.canonical.json",
               "openapi", Hints(schema_id="service_appointments_api"),
               {f"appointment_request.{f}.{k}": _OPENAPI_NO_TIME_RANGE
                for f in ("start_time", "end_time") for k in ("min", "max")}),
    SampleCase("01_schemas/web_form/event_registration.data_dictionary.csv",
               "01_schemas/web_form/event_registration.canonical.json",
               "csv_dictionary", Hints(schema_id="event_registration", entity_name="registrations")),
)


@dataclass(frozen=True)
class ConverterCheck:
    case: SampleCase
    result: ConversionResult
    report: CompareReport


def run_converter_samples(files: SampleFiles) -> list[ConverterCheck]:
    checks = []
    for case in SAMPLE_CASES:
        result = convert_text(files.read_text(case.source), case.format_id, case.hints, filename=case.name)
        reference = CanonicalSchema.from_json(files.read_text(case.reference))
        checks.append(ConverterCheck(case, result, compare_schemas(result.schema, reference)))
    return checks


# ---- stage 2: generator and validator ---------------------------------------------------

GENERATOR_CONFIGS: tuple[str, ...] = (
    "03_sample_packs/P01_retail_orders_valid/input/generation_config.json",
    "03_sample_packs/P05_event_registration_boundary/input/generation_config.json",
)


@dataclass(frozen=True)
class GeneratorCheck:
    config_path: str
    config: GenerationConfig
    dataset: Dataset
    report: ValidationReport

    @property
    def name(self) -> str:
        return PurePosixPath(self.config_path).parts[1]


def run_generator_samples(files: SampleFiles) -> list[GeneratorCheck]:
    """Generate from each organiser config and validate against the schema and the config."""
    checks = []
    for path in GENERATOR_CONFIGS:
        config = GenerationConfig.from_dict(json.loads(files.read_text(path)))
        schema = CanonicalSchema.from_json(files.read_text(config.schema_path))
        dataset = generate(schema, config)
        checks.append(GeneratorCheck(path, config, dataset, validate(dataset, config)))
    return checks


MUTATION_CONFIGS: tuple[str, ...] = (
    "03_sample_packs/P02_retail_orders_mixed_quality/input/generation_config.json",
    "03_sample_packs/P05_event_registration_boundary/input/generation_config.json",
    "03_sample_packs/P04_appointments_api_negative/input/generation_config.json",
)


@dataclass(frozen=True)
class MutationCheck:
    config_path: str
    result: MutationResult
    report: ValidationReport                 # the changed rows, checked against the schema
    reconciliation: Reconciliation

    @property
    def name(self) -> str:
        return PurePosixPath(self.config_path).parts[1]

    @property
    def shortfalls(self) -> list[str]:
        return [f"{a.rule_id} {a.applied}/{a.requested}" for a in self.result.allocation if a.applied != a.requested]

    @property
    def ok(self) -> bool:
        return self.reconciliation.ok and not self.shortfalls


def run_mutation_samples(files: SampleFiles) -> list[MutationCheck]:
    """Step 4 on each organiser config with defects: valid rows, then the config's and profile's
    changes; the validator must then find every bad ledger entry and nothing else."""
    checks = []
    for path in MUTATION_CONFIGS:
        raw = json.loads(files.read_text(path))
        config = GenerationConfig.from_dict(raw)
        schema = CanonicalSchema.from_json(files.read_text(config.schema_path))
        made = make(schema, config, load_profile(raw))
        checks.append(MutationCheck(path, made.mutation, made.final_validation, made.reconciliation))
    return checks


@dataclass(frozen=True)
class ValidatorSample:
    name: str
    schema: str
    data: str                                # folder of <entity>.json files in the pack
    config: str | None = None                # also check against this config
    expected_results: str | None = None      # None: no findings expected
    # flags from statistics (IQR outliers) are not part of row validation
    not_checkable: tuple[str, ...] = ("outlier",)


VALIDATOR_SAMPLES: tuple[ValidatorSample, ...] = (
    ValidatorSample("P01 retail orders (valid)", "01_schemas/relational_etl/retail_orders.canonical.json",
                    "03_sample_packs/P01_retail_orders_valid/output/data/json",
                    config="03_sample_packs/P01_retail_orders_valid/input/generation_config.json"),
    ValidatorSample("P02 retail orders (bad data)", "01_schemas/relational_etl/retail_orders.canonical.json",
                    "03_sample_packs/P02_retail_orders_mixed_quality/output/data/json",
                    expected_results="03_sample_packs/P02_retail_orders_mixed_quality/expected_results.json"),
)


@dataclass(frozen=True)
class ValidatorCheck:
    sample: ValidatorSample
    report: ValidationReport
    expected: dict[tuple[str, str], int]     # (entity, check) -> count
    found: dict[tuple[str, str], int]

    @property
    def ok(self) -> bool:
        return self.expected == self.found


def run_validator_samples(files: SampleFiles) -> list[ValidatorCheck]:
    checks = []
    for sample in VALIDATOR_SAMPLES:
        schema = CanonicalSchema.from_json(files.read_text(sample.schema))
        tables = {}
        for entity in schema.entities:
            try:
                tables[entity.name] = read_rows(files.read_text(f"{sample.data}/{entity.name}.json"), entity)
            except FileNotFoundError:
                continue
        config = GenerationConfig.from_dict(json.loads(files.read_text(sample.config))) if sample.config else None
        report = validate(Dataset(schema, tables), config)
        expected: dict[tuple[str, str], int] = {}
        if sample.expected_results:
            answers = json.loads(files.read_text(sample.expected_results))
            for item in answers["expected_failures_by_check"]:
                if item["entity"] in tables and item["check"] not in sample.not_checkable:
                    expected[(item["entity"], item["check"])] = item["count"]
        found = dict(Counter((f.entity, f.check) for f in report.findings))
        checks.append(ValidatorCheck(sample, report, expected, found))
    return checks


# ---- stage 3: output engines ------------------------------------------------------------

RETAIL_ENTITIES = ("suppliers", "products", "customers", "loyalty_accounts", "orders", "order_items")
_P01 = "03_sample_packs/P01_retail_orders_valid/output/data"
_P02 = "03_sample_packs/P02_retail_orders_mixed_quality/output/data"
_NESTED = "04_format_examples/nested_shipment_events"
_PER_ENTITY_FORMATS = ("csv", "json", "jsonl", "xml", "parquet")

# The organisers' XLSX files record this creator and time; we use the same so the files inside the zip can match.
ORGANISER_XLSX_OPTIONS = {"creator": "SynthForge sample data", "created_at": dt.datetime(2026, 11, 25, 10, 0)}


@dataclass(frozen=True)
class EngineSample:
    name: str
    schema: str                          # canonical schema, relative to the sample package root
    data: dict[str, str]                 # entity -> JSON file whose rows are the input
    references: dict[str, str]           # our file (relative to the output folder) -> the organisers' file
    refused: tuple[str, ...] = ()        # what typed formats must refuse: "parquet/order_items", "sql_insert"


ENGINE_SAMPLES: tuple[EngineSample, ...] = (
    EngineSample(
        "P01 retail orders (valid)",
        "01_schemas/relational_etl/retail_orders.canonical.json",
        {e: f"{_P01}/json/{e}.json" for e in RETAIL_ENTITIES},
        {**{f"{fmt}/{e}.{fmt}": f"{_P01}/{fmt}/{e}.{fmt}" for fmt in _PER_ENTITY_FORMATS for e in RETAIL_ENTITIES},
         "sql_insert/retail_orders_inserts.sql": f"{_P01}/sql_insert/retail_orders_inserts.sql",
         "xlsx/retail_orders.xlsx": f"{_P01}/xlsx/retail_orders.xlsx"}),
    EngineSample(
        "Nested shipment events",
        "01_schemas/event_pipeline/shipment_event.v1.canonical.json",
        {"shipment_events": f"{_NESTED}/events.json"},
        {"csv/shipment_events.csv": f"{_NESTED}/events_flattened.csv",
         "json/shipment_events.json": f"{_NESTED}/events.json",
         "jsonl/shipment_events.jsonl": f"{_NESTED}/events.jsonl",
         "xml/shipment_events.xml": f"{_NESTED}/events.xml",
         "parquet/shipment_events.parquet": f"{_NESTED}/events.parquet",
         "xlsx/shipment_events.xlsx": f"{_NESTED}/events_flattened.xlsx"}),
    EngineSample(
        "P02 retail orders (bad data)",
        "01_schemas/relational_etl/retail_orders.canonical.json",
        {e: f"{_P02}/json/{e}.json" for e in ("customers", "order_items")},
        {f"{fmt}/{e}.{fmt}": f"{_P02}/{fmt}/{e}.{fmt}" for fmt in ("csv", "json") for e in ("customers", "order_items")},
        refused=("parquet/order_items", "sql_insert")),
)

GOOD_VERDICTS = ("identical", "same content", "same values", "refused as expected")


@dataclass(frozen=True)
class EngineCheck:
    sample: str
    format: str
    target: str          # our file, or what was refused ("parquet/order_items", "sql_insert")
    verdict: str         # identical | same content | same values | different | missing | refused as expected | ...
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.verdict in GOOD_VERDICTS


def run_engine_sample(files: SampleFiles, sample: EngineSample, out_dir: Path) -> tuple[EngineResult, list[EngineCheck]]:
    """Write every format from the sample's JSON rows into out_dir and check each file against the reference."""
    schema = CanonicalSchema.from_json(files.read_text(sample.schema))
    tables = {name: read_rows(files.read_text(path), schema.entity(name)) for name, path in sample.data.items()}
    result = write_formats(Dataset(schema, tables), "all", WriteOptions(out_dir, **ORGANISER_XLSX_OPTIONS))

    written = {f.path.relative_to(out_dir).as_posix(): f for f in result.files}
    checks = []
    for ours, theirs in sample.references.items():
        fmt = ours.split("/")[0]
        if ours not in written:
            checks.append(EngineCheck(sample.name, fmt, ours, "missing"))
            continue
        verdict = compare_files(fmt, written[ours].path.read_bytes(), files.read_bytes(theirs))
        checks.append(EngineCheck(sample.name, fmt, ours, verdict))

    refused = {s.format + (f"/{s.entity}" if s.entity else ""): s for s in result.skipped}
    for target in sample.refused:
        skipped = refused.pop(target, None)
        checks.append(EngineCheck(sample.name, target.split("/")[0], target,
                                  "refused as expected" if skipped else "not refused", skipped.reason if skipped else ""))
    for target, skipped in refused.items():
        checks.append(EngineCheck(sample.name, skipped.format, target, "refused unexpectedly", skipped.reason))
    return result, checks
