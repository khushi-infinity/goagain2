"""The quality report and the manifest.

Runs go through the command line on a copy of the organisers' pack layout (<pack>/input and
<pack>/output, schemas under 01_schemas/), so paths and hashes can be compared with theirs.
P04 and P05 have fixed volumes, so their reports must equal the organisers' section by section;
P02's numbers differ only where its random row counts do, but it must still PASS with its
anomalies flagged by the config's IQR check."""
import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest
from synthforge.cli import main
from synthforge.report import read_back
from synthforge.validator.anomaly_checks import quartiles

PACKS = "03_sample_packs/"
SECTIONS = ("volume", "quality_mix", "defects_by_type", "checks", "referential_integrity", "rule_conformance")


def _generate(samples, tmp_path: Path, pack: str, *extra: str, edit=None) -> tuple[int, Path]:
    """Copy the pack's config and its schema into tmp_path (the organisers' layout) and run generate."""
    raw = json.loads(samples.read_text(f"{PACKS}{pack}/input/generation_config.json"))
    if edit:
        edit(raw)
    schema = tmp_path / raw["schema"]["path"]
    schema.parent.mkdir(parents=True, exist_ok=True)
    schema.write_bytes(samples.read_bytes(raw["schema"]["path"]))
    config = tmp_path / PACKS / pack / "input" / "generation_config.json"
    config.parent.mkdir(parents=True, exist_ok=True)
    if edit:
        config.write_text(json.dumps(raw, indent=2))
    else:
        config.write_bytes(samples.read_bytes(f"{PACKS}{pack}/input/generation_config.json"))
    out = config.parent.parent / "output"
    return main(["generate", str(config.parent), "--out", str(out), *extra]), out


def _theirs(samples, pack: str, name: str) -> dict:
    return json.loads(samples.read_text(f"{PACKS}{pack}/output/{name}"))


def test_p04_report_equals_the_organisers(samples, tmp_path):
    code, out = _generate(samples, tmp_path, "P04_appointments_api_negative")
    ours, theirs = json.loads((out / "quality_report.json").read_text()), _theirs(samples, "P04_appointments_api_negative",
                                                                                 "quality_report.json")
    assert code == 0
    assert {k: v for k, v in ours["summary"].items() if k != "notes"} == theirs["summary"]
    for section in (*SECTIONS, "outputs", "missed_defects", "unexplained_findings"):
        assert ours[section] == theirs[section], section


def test_p05_report_equals_the_organisers(samples, tmp_path):
    code, out = _generate(samples, tmp_path, "P05_event_registration_boundary")
    ours = json.loads((out / "quality_report.json").read_text())
    theirs = _theirs(samples, "P05_event_registration_boundary", "quality_report.json")
    assert code == 0
    assert {k: v for k, v in ours["summary"].items() if k != "notes"} == theirs["summary"]
    for section in SECTIONS:
        if section == "defects_by_type":            # they list the 9 boundary rows as 0 injected; we count them
            theirs[section] = [{**d, "injected_rows": d["requested_rows"]} if d["defect_id"] == "BOUNDARY_VALUE" else d
                               for d in theirs[section]]
        assert ours[section] == theirs[section], section


def test_p02_passes_with_its_anomalies_flagged(samples, tmp_path):
    code, out = _generate(samples, tmp_path, "P02_retail_orders_mixed_quality")
    report = json.loads((out / "quality_report.json").read_text())
    assert code == 0 and report["summary"]["status"] == "PASS"
    outlier = next(c for c in report["checks"] if c["check"] == "outlier")
    assert (outlier["entity"], outlier["class"], outlier["expected"], outlier["actual"]) == ("order_items", "anomaly_flag", 4, 4)
    items = next(m for m in report["quality_mix"] if m["entity"] == "order_items")
    assert items["generated_anomaly_rows"] == items["flagged_anomaly_rows"] == 4
    theirs = _theirs(samples, "P02_retail_orders_mixed_quality", "quality_report.json")
    assert {(c["entity"], c["check"]) for c in report["checks"]} == {(c["entity"], c["check"]) for c in theirs["checks"]}
    assert [v["requested"] for v in report["volume"]] == [v["requested"] for v in theirs["volume"]]


def test_manifest_hashes_every_file_and_a_rerun_gives_the_same_hashes(samples, tmp_path):
    code, out = _generate(samples, tmp_path / "a", "P01_retail_orders_valid", "--formats", "all")
    assert code == 0
    manifest = json.loads((out / "manifest.json").read_text())
    root = out.parent
    for item in manifest["outputs"]:
        assert hashlib.sha256((root / item["path"]).read_bytes()).hexdigest() == item["sha256"], item["path"]
        assert (root / item["path"]).stat().st_size == item["bytes"]
    assert {o["format"] for o in manifest["outputs"]} >= {"csv", "json", "jsonl", "xml", "xlsx", "parquet", "sql_insert",
                                                          "markdown"}
    assert manifest["outputs"][-3:][0]["path"] == "output/anomaly_ledger.csv"
    _, again = _generate(samples, tmp_path / "b", "P01_retail_orders_valid", "--formats", "all")
    rerun = json.loads((again / "manifest.json").read_text())
    assert [(o["path"], o["sha256"]) for o in rerun["outputs"]] == [(o["path"], o["sha256"]) for o in manifest["outputs"]]


def test_manifest_names_and_hashes_the_config_and_schema_like_the_organisers(samples, tmp_path):
    _, out = _generate(samples, tmp_path, "P04_appointments_api_negative")
    ours = json.loads((out / "manifest.json").read_text())
    theirs = _theirs(samples, "P04_appointments_api_negative", "manifest.json")
    for key in ("pack_id", "config_id", "config_file", "config_sha256", "schema", "seed", "profile", "record_counts",
                "expected_quality", "results"):
        assert ours[key] == theirs[key], key
    assert [o["path"] for o in ours["outputs"]] == [o["path"] for o in theirs["outputs"]]
    assert [(r["id"], r["requested_rows"], r["how"]) for r in ours["applied_rules"]] == \
        [(r["id"], r["requested_rows"], r["how"]) for r in theirs["applied_rules"]]


def test_generated_at_is_only_in_the_manifest_and_follows_source_date_epoch(samples, tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1795000000")
    _, out = _generate(samples, tmp_path, "P05_event_registration_boundary")
    assert json.loads((out / "manifest.json").read_text())["generated_at"] == "2026-11-18T11:06:40Z"
    assert "generated_at" not in json.loads((out / "quality_report.json").read_text())


def test_an_unexplained_flag_fails_the_report(samples, tmp_path):
    def flag_everything(raw):                 # k = -1: the fences cross, so every clean value is flagged
        raw["anomaly_checks"] = [{"check": "outlier", "entity": "appointment_request", "field": "vehicle.model_year",
                                  "method": "iqr", "k": -1}]
    code, out = _generate(samples, tmp_path, "P04_appointments_api_negative", edit=flag_everything)
    report = json.loads((out / "quality_report.json").read_text())
    assert code == 1 and report["summary"]["status"] == "FAIL"
    assert report["unexplained_findings"] and all(u["check"] == "outlier" for u in report["unexplained_findings"])
    assert {u["field"] for u in report["unexplained_findings"]} == {"vehicle.model_year"}


def test_an_anomaly_check_that_cannot_run_is_noted(samples, tmp_path):
    def unknown_field(raw):
        raw["anomaly_checks"] = [{"check": "outlier", "entity": "registrations", "field": "age"}]
    code, out = _generate(samples, tmp_path, "P05_event_registration_boundary", edit=unknown_field)
    summary = json.loads((out / "quality_report.json").read_text())["summary"]
    assert code == 0 and summary["notes"] == ["anomaly check not run: outlier on registrations.age: no such entity or field"]


def test_read_back_catches_a_broken_or_short_file(tmp_path):
    good, broken = tmp_path / "good.jsonl", tmp_path / "broken.jsonl"
    good.write_text('{"a": 1}\n{"a": 2}\n')
    broken.write_text('{"a": 1}\n{"a": \n')
    assert read_back(good, "jsonl", 2).ok
    assert not read_back(good, "jsonl", 3).ok
    assert not read_back(broken, "jsonl", 2).ok


def test_read_back_runs_sql_inserts(tmp_path):
    sql = tmp_path / "rows.sql"
    sql.write_text("-- rows\nINSERT INTO t (id, name) VALUES (1, 'it''s');\nINSERT INTO t (id, name) VALUES (2, NULL);\n")
    assert read_back(sql, "sql_insert", 2).records == 2


@pytest.mark.parametrize("values, expected", [([1, 2, 3, 4], ("1.75", "3.25")), ([1, 1, 2, 3, 3, 4, 20], ("1.5", "3.5"))])
def test_quartiles_interpolate_between_ranks(values, expected):
    assert quartiles([Decimal(v) for v in values]) == tuple(Decimal(e) for e in expected)


def test_a_rule_short_of_rows_is_a_note_not_a_failure(samples, tmp_path):
    """mixed_quality on P01 suggests orphaning 2 order lines, but every product has more lines than
    that, so the rule gets 0 rows. What was made is fully accounted for: PASS, with a note."""
    code, out = _generate(samples, tmp_path, "P01_retail_orders_valid", "--profile", "mixed_quality")
    report = json.loads((out / "quality_report.json").read_text())
    assert code == 0 and report["summary"]["status"] == "PASS"
    assert report["summary"]["missed_defects"] == report["summary"]["unexplained_findings"] == 0
    assert any(n.startswith("rule short of rows: ") and "ORPHAN_RECORD" in n for n in report["summary"]["notes"])
    orphan = next(d for d in report["defects_by_type"] if d["defect_id"] == "ORPHAN_RECORD")
    assert orphan["injected_rows"] < orphan["requested_rows"]
