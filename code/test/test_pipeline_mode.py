"""Pipeline mode ("mode": "pipeline"): the organisers' P03 shipment event stream.

Runs go through the command line on a copy of the pack's layout (<pack>/input and <pack>/output,
schemas under 01_schemas/, the profile under 02_generation_config/). Our batches hold exactly the
config's events_per_batch (40), where the organisers' hold 36-44 (FAQ Q9), so we write 564 events to
their 565; everything that doesn't depend on that count must equal expected_results.json and their
quality report.
"""
import csv
import json
from collections import Counter
from pathlib import Path

import pytest
from synthforge.cli import main
from synthforge.converters import convert_file
from synthforge.dataset.stream import StreamSettings, read_stream
from synthforge.generator import GenerationConfig
from synthforge.generator.stream import generate_stream
from synthforge.pipeline import make
from synthforge.validator.stream_checks import validate_stream

PACK = "03_sample_packs/P03_shipment_events_pipeline"
V1 = "01_schemas/event_pipeline/shipment_event.v1.canonical.json"
V2 = "01_schemas/event_pipeline/shipment_event.v2.canonical.json"
PROFILE = "02_generation_config/profiles/anomaly_rich.json"
EPOCH = "1764064800"                                      # 2026-11-25T10:00:00Z, the organisers' generated_at


def _lay_out(samples, root: Path) -> Path:
    """The pack's config, both schema versions and the profile under root; returns the config path."""
    for name in (f"{PACK}/input/generation_config.json", V1, V2, PROFILE):
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(samples.read_bytes(name))
    return root / PACK / "input" / "generation_config.json"


def _generate(config: Path, out: Path, *extra: str) -> int:
    return main(["generate", str(config), "--out", str(out), *extra])


def _files(out: Path) -> dict[str, bytes]:
    return {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def p03(samples, tmp_path_factory):
    """One P03 run: (config path, output folder, exit code)."""
    root = tmp_path_factory.mktemp("p03")
    config = _lay_out(samples, root)
    out = config.parent.parent / "output"
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("SOURCE_DATE_EPOCH", EPOCH)
        code = _generate(config, out)
    return config, out, code


def _expected(samples) -> dict:
    return json.loads(samples.read_text(f"{PACK}/expected_results.json"))


def _theirs(samples, name: str) -> dict:
    return json.loads(samples.read_text(f"{PACK}/output/{name}"))


def test_p03_runs_and_writes_the_organisers_layout(samples, p03):
    _, out, code = p03
    assert code == 0
    theirs = sorted(n.split(f"{PACK}/", 1)[1] for n in samples._zip.namelist()
                    if f"{PACK}/output/" in n and not n.endswith("/")) if samples._zip else None
    ours = sorted(f"output/{name}" for name in _files(out))
    if theirs is not None:
        assert ours == theirs
    assert "output/data/shipment_events/ingest_date=2026-11-24/hour=05/part-00000.jsonl" not in ours   # batch 5 is missing
    assert "output/data/_checkpoints.jsonl" in ours


def test_p03_allocation_equals_expected_results(samples, p03):
    config, _, _ = p03
    made = make(convert_file(config.parent.parent.parent.parent / V1).schema, GenerationConfig.load(config),
                config_path=config)
    ours = [{"id": a.rule_id, "defect_id": a.defect_id, "entity": a.entity, "class": a.case_class,
             "requested_rows": a.requested, "how": a.how} for a in made.mutation.allocation]
    assert ours == _expected(samples)["defect_allocation"]
    assert all(a.applied == a.requested for a in made.mutation.allocation)


def test_p03_findings_by_check_equal_expected_results(samples, p03):
    _, out, _ = p03
    report = json.loads((out / "quality_report.json").read_text(encoding="utf-8"))
    expected = _expected(samples)
    found = {(c["entity"], c["check"]): c["actual"] for c in report["checks"]}
    assert found == {(e["entity"], e["check"]): e["count"] for e in expected["expected_failures_by_check"]}
    assert all(c["match"] for c in report["checks"])
    assert {r["rule_id"]: r["violations_found"] for r in report["rule_conformance"]} == expected["expected_rule_violations"]


def test_p03_report_equals_the_organisers_where_volume_does_not_matter(samples, p03):
    _, out, _ = p03
    ours, theirs = json.loads((out / "quality_report.json").read_text(encoding="utf-8")), _theirs(samples, "quality_report.json")
    for section in ("defects_by_type", "checks", "referential_integrity", "rule_conformance", "missed_defects",
                    "unexplained_findings"):
        assert ours[section] == theirs[section], section
    assert [(b["check"], b["ref"], b["class"]) for b in ours["batch_findings"]] == \
           [(b["check"], b["ref"], b["class"]) for b in theirs["batch_findings"]]
    same = ("status", "ledger_entries", "deliberate_failures_expected", "checks_failed_or_flagged", "missed_defects",
            "unexplained_findings")
    assert {k: ours["summary"][k] for k in same} == {k: theirs["summary"][k] for k in same}
    assert ours["summary"]["total_records"] == 564 and theirs["summary"]["total_records"] == 565
    mix, their_mix = ours["quality_mix"][0], theirs["quality_mix"][0]
    for key in ("requested_bad_pct", "generated_bad_rows", "detected_bad_rows", "requested_anomaly_pct",
                "generated_anomaly_rows", "flagged_anomaly_rows", "boundary_valid_rows"):
        assert mix[key] == their_mix[key], key
    assert mix["valid_records"] == mix["records"] - mix["generated_bad_rows"]


def test_p03_every_ledger_entry_is_found_in_the_written_files(p03):
    """Read the batches back from disk: the validator's findings are the ledger's entries, one for one."""
    config, out, _ = p03
    root = config.parent.parent.parent.parent
    v1, v2 = convert_file(root / V1).schema, convert_file(root / V2).schema
    raw = GenerationConfig.load(config).raw
    stream = read_stream(out / "data", v1, StreamSettings.from_config(raw, v1), {v2.schema_version: v2})
    findings = validate_stream(stream).findings
    with (out / "anomaly_ledger.csv").open(encoding="utf-8", newline="") as f:
        ledger = list(csv.DictReader(f))
    assert len(ledger) == 105
    assert {(e["record_position"] or e["record_ref"], e["expected_check"]) for e in ledger} == \
           {(f.position or f.ref, f.check) for f in findings}
    batch_entries = {e["defect_id"]: e["record_ref"] for e in ledger if not e["record_position"]}
    assert batch_entries == {"MISSING_BATCH": "CP-000106", "VOLUME_SPIKE": "CP-000108", "TIMESTAMP_GAP": "CP-000109",
                             "DISTRIBUTION_SHIFT": "CP-000104"}
    drift = [e for e in ledger if e["defect_id"] == "SCHEMA_DRIFT"]
    assert len(drift) == 80 and {e["record_position"].split("hour=")[1][:2] for e in drift} == {"10", "11"}


def test_p03_checkpoint_log_and_drifted_batches(p03):
    _, out, _ = p03
    log = [json.loads(line) for line in (out / "data" / "_checkpoints.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["checkpoint_id"] for e in log] == [f"CP-{n:06d}" for n in range(101, 113) if n != 106]
    for entry in log:
        lines = (out / "data" / entry["file"]).read_text(encoding="utf-8").splitlines()
        assert entry["record_count"] == len(lines)
    counts = {e["checkpoint_id"]: e["record_count"] for e in log}
    assert counts["CP-000108"] == 160                                    # x4 volume spike
    late = [json.loads(line) for line in (out / "data" / log[-1]["file"]).read_text(encoding="utf-8").splitlines()]
    assert {e["schema_version"] for e in late} == {"2.0.0"}
    assert all("weight_grams" in e and "weight_kg" not in e for e in late)


def test_p03_weighted_fields_get_exact_counts(samples, tmp_path):
    config_path = _lay_out(samples, tmp_path)
    config = GenerationConfig.load(config_path)
    schema = convert_file(tmp_path / V1).schema
    stream = generate_stream(schema, config, StreamSettings.from_config(config.raw, schema))
    rows = [row for batch in stream.batches for row in batch.rows]
    assert len(rows) == 480
    assert Counter(r["event_type"] for r in rows) == {"PICKED_UP": 72, "IN_TRANSIT": 216, "OUT_FOR_DELIVERY": 96,
                                                     "DELIVERED": 82, "EXCEPTION": 14}
    assert Counter(r["carrier_code"] for r in rows) == {"CX1": 192, "CX2": 144, "CX3": 96, "CX4": 48}
    assert Counter(len(r["tags"]) for r in rows) == {0: 240, 1: 168, 2: 72}


def test_p03_same_config_and_seed_give_byte_identical_files(samples, p03, tmp_path, monkeypatch):
    """A second run, in a second copy of the layout: every file, the manifest's hashes included, is the same."""
    _, out, _ = p03
    config = _lay_out(samples, tmp_path)
    monkeypatch.setenv("SOURCE_DATE_EPOCH", EPOCH)
    again = config.parent.parent / "output"
    assert _generate(config, again) == 0
    assert _files(again) == _files(out)


def test_p03_rerun_into_the_same_folder_leaves_no_stale_batches(samples, p03, tmp_path, monkeypatch):
    _, out, _ = p03
    config = _lay_out(samples, tmp_path)
    monkeypatch.setenv("SOURCE_DATE_EPOCH", EPOCH)
    target = config.parent.parent / "output"
    stale = target / "data" / "shipment_events" / "ingest_date=2026-11-24" / "hour=05" / "part-00000.jsonl"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}\n", encoding="utf-8")
    assert _generate(config, target) == 0
    assert not stale.parent.exists()
    assert _files(target) == _files(out)


def test_pipeline_mode_writes_only_json_lines(p03, tmp_path, capsys):
    config, _, _ = p03
    assert _generate(config, tmp_path / "output", "--formats", "csv") != 0
    assert "pipeline mode writes JSON Lines" in capsys.readouterr().err


def test_the_validator_finds_exactly_the_organisers_p03_ledger(samples, tmp_path):
    """Our stream checks on the organisers' own P03 output give their 105 ledger entries, no more."""
    config_path = _lay_out(samples, tmp_path)
    data = tmp_path / "theirs" / "data"
    log = samples.read_text(f"{PACK}/output/data/_checkpoints.jsonl")
    (data).mkdir(parents=True)
    (data / "_checkpoints.jsonl").write_text(log, encoding="utf-8")
    for line in log.splitlines():
        name = json.loads(line)["file"]
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_bytes(samples.read_bytes(f"{PACK}/output/data/{name}"))
    v1, v2 = convert_file(tmp_path / V1).schema, convert_file(tmp_path / V2).schema
    raw = GenerationConfig.load(config_path).raw
    stream = read_stream(data, v1, StreamSettings.from_config(raw, v1), {v2.schema_version: v2})
    findings = validate_stream(stream).findings
    ledger = list(csv.DictReader(samples.read_text(f"{PACK}/output/anomaly_ledger.csv").splitlines()))
    assert stream.total() == 565
    assert {(e["record_position"] or e["record_ref"], e["expected_check"]) for e in ledger} == \
           {(f.position or f.ref, f.check) for f in findings}
