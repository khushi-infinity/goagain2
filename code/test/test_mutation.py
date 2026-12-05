"""Step 4: defects, anomalies and boundary values added to valid rows, by the config and the profile.

The proof is the reconciliation: after the changes the validator must find every bad ledger
entry, at its row and with its check, and nothing else. Anomaly and boundary rows stay valid.
Checked against the organisers' rules and counts, never against their random values."""
import csv
import json

import pytest
from synthforge.canonical import CanonicalSchema
from synthforge.cli import main
from synthforge.generator import GenerationConfig, generate
from synthforge.mutation import mutate, reconcile
from synthforge.mutation.ledger import COLUMNS
from synthforge.mutation.plan import allocate, budget, read_rules, round_half_up
from synthforge.pipeline import run
from synthforge.profiles import BUILT_IN, load_profile
from synthforge.validator import validate

PACKS = "03_sample_packs/"
P01 = PACKS + "P01_retail_orders_valid/"
P02 = PACKS + "P02_retail_orders_mixed_quality/"
P05 = PACKS + "P05_event_registration_boundary/"


def _load(samples, pack, seed=None, profile=None):
    raw = json.loads(samples.read_text(pack + "input/generation_config.json"))
    if profile:                                              # the profile alone decides what changes
        raw["profile"] = profile
        for key in ("profile_file", "quality_mix", "defects", "boundary_cases"):
            raw.pop(key, None)
    if seed is not None:
        raw["seed"] = seed
    config = GenerationConfig.from_dict(raw)
    return CanonicalSchema.from_json(samples.read_text(config.schema_path)), config


def _step4(samples, pack, seed=None, profile=None):
    schema, config = _load(samples, pack, seed, profile)
    clean = generate(schema, config)
    assert validate(clean, config).ok
    result = mutate(clean, config, load_profile(config.raw))
    return result, validate(result.dataset)


@pytest.mark.parametrize("pack", [P02, P05], ids=["P02", "P05"])
def test_organiser_configs_every_change_found_and_nothing_else(samples, pack):
    result, report = _step4(samples, pack)
    reconciliation = reconcile(result.ledger, report.findings)
    assert reconciliation.ok, reconciliation.summary()
    assert all(a.applied == a.requested for a in result.allocation), [a for a in result.allocation if a.applied != a.requested]
    flagged = {(f.entity, f.position) for f in report.findings}
    for entry in result.ledger:                              # anomaly and boundary rows stay valid
        if entry.case_class != "bad":
            assert (entry.entity, entry.record_position) not in flagged, entry


def test_p02_rows_per_rule_match_the_organisers_for_their_row_counts(samples):
    """Same budgets, same split by weight. Their record_counts are the output (after appended
    duplicates and removed orphan parents); budgets are worked on the rows as generated."""
    schema, config = _load(samples, P02)
    expected = json.loads(samples.read_text(P02 + "expected_results.json"))
    ledger = list(csv.DictReader(samples.read_text(P02 + "output/anomaly_ledger.csv").splitlines()))
    generated = dict(expected["record_counts"])
    for entry in ledger:
        if entry["defect_id"].startswith("DUPLICATE"):
            generated[entry["entity"]] -= 1
        if entry["defect_id"] == "ORPHAN_RECORD" and entry["expected_check"] == "none":
            generated[entry["entity"]] += 1
    profile = load_profile(config.raw)
    rules = read_rules(schema, config.raw)
    for entity, rows in generated.items():
        for case_class in ("anomaly", "boundary_valid", "bad"):
            mine = [r for r in rules if r.entity == entity and r.case_class == case_class]
            explicit = {}
            for r in (r for r in mine if r.explicit):
                if r.defect_id == "ORPHAN_RECORD":           # its orphaned children: 2 in their data
                    explicit[r.rule_id] = sum(e["config_rule_id"] == r.rule_id and e["expected_check"] != "none" for e in ledger)
                elif r.positions is not None:
                    explicit[r.rule_id] = len(r.positions)
                elif r.percentage is not None:
                    explicit[r.rule_id] = round_half_up(rows * r.percentage / 100)
                else:
                    explicit[r.rule_id] = int(r.count)
            allocate(mine, budget(config.raw, profile, entity, case_class, rows)[0], explicit)
    theirs = {a["id"]: a["requested_rows"] for a in expected["defect_allocation"]}
    assert {r.rule_id: r.rows for r in rules if r.rule_id in theirs} == theirs


def test_p05_finds_exactly_the_organisers_checks(samples):
    """P05 has a fixed volume, so its finding counts must equal theirs check for check."""
    _, report = _step4(samples, P05)
    expected = json.loads(samples.read_text(P05 + "expected_results.json"))["expected_failures_by_check"]
    assert report.by_check() == {e["check"]: e["count"] for e in expected}


def test_same_seed_same_changes(samples):
    first, _ = _step4(samples, P02)
    again, _ = _step4(samples, P02)
    other, _ = _step4(samples, P02, seed=11)
    row = lambda e: (e.config_rule_id, e.entity, e.record_position, e.field, e.injected_value)
    assert [row(e) for e in first.ledger] == [row(e) for e in again.ledger]
    assert [row(e) for e in first.ledger] != [row(e) for e in other.ledger]


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("pack", [P02, P05], ids=["P02", "P05"])
def test_other_seeds_still_reconcile(samples, pack, seed):
    result, report = _step4(samples, pack, seed=seed)
    assert reconcile(result.ledger, report.findings).ok
    assert all(a.applied == a.requested for a in result.allocation)


@pytest.mark.parametrize("profile", [p for p in BUILT_IN if p != "custom"])
def test_every_profile_on_its_own_reconciles(samples, profile):
    for seed in (1, 2):
        result, report = _step4(samples, P01, seed=seed, profile=profile)
        assert reconcile(result.ledger, report.findings).ok, (profile, seed)
        if profile in ("valid", "sparse", "schema_drift"):
            assert not result.ledger and report.ok
        if profile in ("negative", "boundary", "mixed_quality"):
            assert result.ledger


def test_profile_budget_follows_its_percentages(samples):
    result, _ = _step4(samples, P05, profile="negative")             # 60% bad of 30 rows
    assert sum(a.applied for a in result.allocation if a.case_class == "bad") == 18
    result, _ = _step4(samples, P05, profile="boundary")             # 30% bad + 30% boundary
    by_class = {c: sum(a.applied for a in result.allocation if a.case_class == c) for c in ("bad", "boundary_valid")}
    assert by_class == {"bad": 9, "boundary_valid": 9}


def test_sparse_profile_empties_most_free_optional_fields(samples):
    schema, config = _load(samples, P05, profile="sparse")
    from synthforge.profiles import apply_to_config
    assert apply_to_config(load_profile(config.raw), config.raw) == ["optional_field_null_rate 0.7 (from sparse)"]
    rows = generate(schema, config).tables["registrations"]
    assert sum(r.get("website") is None for r in rows) > len(rows) / 2


def test_one_change_per_row_and_duplicates_skip_other_checks(samples):
    result, report = _step4(samples, P02)
    changed = [(e.entity, e.record_position) for e in result.ledger if e.record_position]
    assert len(changed) == len(set(changed))
    copies = {(e.entity, e.record_position) for e in result.ledger if e.defect_id.startswith("DUPLICATE")}
    per_row = {}
    for f in report.findings:
        per_row.setdefault((f.entity, f.position), []).append(f.check)
    for row in copies:                                       # a copy gets its one finding, no knock-ons
        assert len(per_row[row]) == 1


def test_orphan_removes_a_parent_nothing_else_points_to(samples):
    result, _ = _step4(samples, P02)
    parents = [e for e in result.ledger if e.defect_id == "ORPHAN_RECORD" and e.expected_check == "none"]
    children = [e for e in result.ledger if e.defect_id == "ORPHAN_RECORD" and e.expected_check != "none"]
    assert len(parents) == 1 and children and not parents[0].record_position
    customer = parents[0].record_ref
    assert customer not in {r["customer_id"] for r in result.dataset.tables["customers"]}
    assert customer not in {r["customer_id"] for r in result.dataset.tables["loyalty_accounts"]}


def test_pipeline_writes_the_ledger_and_checks_it(samples, tmp_path):
    schema, config = _load(samples, P02)
    result = run(schema, config, tmp_path, ["json", "csv"], pack_id="P02_retail_orders_mixed_quality")
    assert result.validation.ok and result.reconciliation.ok
    lines = list(csv.reader(result.ledger_path.open(encoding="utf-8")))
    assert lines[0] == list(COLUMNS) == samples.read_text(P01 + "output/anomaly_ledger.csv").strip().split(",")
    assert len(lines) - 1 == len(result.mutation.ledger)
    assert {line[1] for line in lines[1:]} == {"P02_retail_orders_mixed_quality"}
    from synthforge.dataset import load_dataset            # the written JSON gives the same findings
    again = validate(load_dataset(schema, tmp_path / "data/json"))
    assert reconcile(result.mutation.ledger, again.findings).ok


def test_valid_profile_writes_an_empty_ledger(samples, tmp_path):
    schema, config = _load(samples, P01)
    result = run(schema, config, tmp_path, ["json"])
    assert result.final_validation.ok
    assert result.ledger_path.read_text(encoding="utf-8").strip() == ",".join(COLUMNS)


def test_cli_generate_shows_profile_rules_and_reconciliation(samples, tmp_path, capsys):
    schema_path = "01_schemas/relational_etl/retail_orders.canonical.json"
    (tmp_path / "retail_orders.canonical.json").write_bytes(samples.read_bytes(schema_path))
    raw = json.loads(samples.read_text(P02 + "input/generation_config.json"))
    raw["schema"]["path"] = "retail_orders.canonical.json"
    pack = tmp_path / "P02_retail_orders_mixed_quality" / "input"
    pack.mkdir(parents=True)
    (pack / "generation_config.json").write_text(json.dumps(raw))
    assert main(["generate", str(pack), "--out", str(tmp_path / "out"), "--formats", "csv"]) == 0
    out = capsys.readouterr().out
    assert "profile mixed_quality" in out and "D10" in out and "count 1 parent(s)" in out
    assert "every bad ledger entry found by the validator" in out
    ledger = (tmp_path / "out/anomaly_ledger.csv").read_text(encoding="utf-8")
    assert ",P02_retail_orders_mixed_quality," in ledger
    for key in ("quality_mix", "defects"):                   # no rules of its own: the profile decides
        raw.pop(key)
    (pack / "generation_config.json").write_text(json.dumps(raw))
    assert main(["generate", str(pack), "--out", str(tmp_path / "out2"), "--formats", "csv", "--profile", "valid"]) == 0
    assert "no changes: every row stays valid" in capsys.readouterr().out
    assert main(["generate", str(pack), "--out", str(tmp_path / "out3"), "--formats", "csv", "--profile", "negative"]) == 0
    out = capsys.readouterr().out
    assert "profile negative (built-in): bad 60%" in out and "every bad ledger entry found by the validator" in out


def test_profile_outliers_never_land_on_calculated_fields(samples):
    """A valid change to line_total or total_amount would be recalculated away, leaving the ledger wrong."""
    result, _ = _step4(samples, P01, seed=1, profile="anomaly_rich")
    tables = {e: list(result.dataset.rows(e)) for e in ("orders", "order_items", "products", "customers", "loyalty_accounts")}
    outliers = [e for e in result.ledger if e.defect_id == "VALUE_OUTLIER"]
    assert outliers and not {(e.entity, e.field) for e in outliers} & {("order_items", "line_total"), ("orders", "total_amount")}
    from synthforge.mutation.ledger import text
    schema = result.dataset.schema
    for e in outliers:                                       # every ledger value is really in the data
        row = tables[e.entity][e.record_position - 1]
        assert text(row.get(e.field), schema.entity(e.entity).field(e.field).scale) == e.injected_value, e


def test_validator_is_not_fooled_by_a_reused_list_id(samples):
    """Validating one dataset, then another, must not reuse the first one's child groups."""
    first, _ = _step4(samples, P02)
    clean_schema, config = _load(samples, P02)
    for _ in range(5):
        validate(generate(clean_schema, config))
        report = validate(first.dataset)
        assert reconcile(first.ledger, report.findings).ok
