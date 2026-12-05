"""API mode (P04): request and response payloads, a batch call and response-contract cases.

P04 has fixed counts (every rule a count, every group a fixed number of valid cases), so our
run must equal the organisers' expected_results.json check for check. The responses come from
the validator and the answer sheet from the ledger; they must agree case by case."""
import csv
import json
from collections import Counter

import pytest
from synthforge.api import plan_cases
from synthforge.canonical import CanonicalSchema
from synthforge.generator import ConfigError, GenerationConfig
from synthforge.mutation import PlanError
from synthforge.pipeline import make, run

P04 = "03_sample_packs/P04_appointments_api_negative/"
API_FILES = ("requests.jsonl", "responses.jsonl", "batch_request.json", "batch_response.json",
             "response_contract_cases.jsonl", "expected_validation_outcomes.csv")


def _load(samples, seed=None, **changes):
    raw = json.loads(samples.read_text(P04 + "input/generation_config.json"))
    if seed is not None:
        raw["seed"] = seed
    raw.update(changes)
    config = GenerationConfig.from_dict(raw)
    return CanonicalSchema.from_json(samples.read_text(config.schema_path)), config


@pytest.fixture(scope="module")
def p04(samples, tmp_path_factory):
    schema, config = _load(samples)
    out = tmp_path_factory.mktemp("p04")
    return run(schema, config, out), out


def _jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_cases_come_from_the_api_block(samples):
    schema, config = _load(samples)
    cases = plan_cases(schema, config)
    assert (cases.singles, cases.batch_items, cases.responses) == (20, 8, 4)
    assert (cases.request_entity, cases.response_entity) == ("appointment_request", "appointment_created")
    assert [cases.case_id("appointment_request", p) for p in (1, 20, 21, 28)] == \
        ["API-001", "API-020", "BATCH-01#0", "BATCH-01#7"]
    assert cases.case_id("appointment_created", 4) == "RSP-004"


def test_p04_equals_the_organisers_expected_results(samples, p04):
    result, _ = p04
    expected = json.loads(samples.read_text(P04 + "expected_results.json"))
    assert result.final_validation.records == expected["record_counts"]
    bad_rows = Counter(e.entity for e in result.mutation.ledger if e.case_class == "bad")
    assert {m["entity"]: m["generated_bad_rows"] for m in expected["quality_mix"]} == dict(bad_rows)
    found = Counter((f.entity, f.check) for f in result.final_validation.findings)
    assert {(e["entity"], e["check"]): e["count"] for e in expected["expected_failures_by_check"]} == dict(found)
    rules = Counter(f.check[5:] for f in result.final_validation.findings if f.check.startswith("rule:"))
    assert expected["expected_rule_violations"] == dict(rules)
    allocation = {a.rule_id: (a.requested, a.applied) for a in result.mutation.allocation}
    assert {d["id"]: (d["requested_rows"], d["requested_rows"]) for d in expected["defect_allocation"]} == allocation
    assert result.reconciliation.ok


def test_each_rule_stays_in_its_group_of_cases(p04):
    result, _ = p04
    prefix = {"D": "API-", "B": "BATCH-01#", "R": "RSP-"}
    for entry in result.mutation.ledger:
        assert entry.record_ref.startswith(prefix[entry.config_rule_id[0]]), entry


def test_requests_and_responses(p04):
    _, out = p04
    requests, responses = _jsonl(out / "data/requests.jsonl"), _jsonl(out / "data/responses.jsonl")
    outcomes = {row["case_id"]: row for row in csv.DictReader((out / "data/expected_validation_outcomes.csv").open())}
    assert len(requests) == len(responses) == 20 and len(outcomes) == 32
    assert Counter(r["case_class"] for r in requests) == {"valid": 8, "invalid": 12}
    for request, response in zip(requests, responses):
        case = outcomes[request["case_id"]]
        assert request["request"]["method"] == "POST" and request["request"]["path"] == "/v1/appointments"
        assert str(response["response"]["status"]) == case["expected_status"]
        if response["response"]["status"] == 201:
            body, sent = response["response"]["body"], request["request"]["body"]
            assert body["customer_ref"] == sent["customer_ref"] and body["start_time"] == sent["start_time"]
        else:
            errors = response["response"]["body"]["errors"]
            said = [f"{e['path']}:{'rule:' + e['rule_id'] if e['check'] == 'rule' else e['check']}" for e in errors]
            assert said == case["expected_errors"].split(";")


def test_missing_field_removes_the_key_and_null_value_keeps_it(p04):
    result, out = p04
    bodies = {r["case_id"]: r["request"]["body"] for r in _jsonl(out / "data/requests.jsonl")}
    missing = next(e for e in result.mutation.ledger if e.config_rule_id == "D01")
    null = next(e for e in result.mutation.ledger if e.config_rule_id == "D02")
    assert "customer_ref" not in bodies[missing.record_ref] and missing.injected_value == "<absent>"
    assert bodies[null.record_ref]["vehicle"] == {**bodies[null.record_ref]["vehicle"], "make": None}


def test_batch_call_and_its_207_answer(p04):
    _, out = p04
    request = json.loads((out / "data/batch_request.json").read_text())
    answer = json.loads((out / "data/batch_response.json").read_text())
    assert request["path"] == "/v1/appointments:batch" and len(request["body"]["items"]) == 8
    assert answer["status"] == 207
    statuses = Counter(r["status"] for r in answer["body"]["results"])
    assert statuses == {201: 5, 422: 3}
    assert all("appointment_id" in r for r in answer["body"]["results"] if r["status"] == 201)


def test_response_contract_cases_echo_a_valid_request(p04):
    _, out = p04
    cases = _jsonl(out / "data/response_contract_cases.jsonl")
    assert [c["case_id"] for c in cases] == ["RSP-001", "RSP-002", "RSP-003", "RSP-004"]
    assert Counter(c["case_class"] for c in cases) == {"valid": 2, "invalid": 2}
    for case in cases:
        body = case["response"]["body"]
        assert body["end_time"] > body["start_time"]               # echoed from a request that obeys R01


def test_ledger_names_cases_and_nested_paths(p04):
    _, out = p04
    rows = list(csv.DictReader((out / "anomaly_ledger.csv").open()))
    assert len(rows) == 17
    assert all(r["record_ref"] == r["record_position"] for r in rows)
    assert {"vehicle.make", "vehicle.model_year", "vehicle.plate"} <= {r["field"] for r in rows}


def test_same_seed_same_bytes(samples, tmp_path):
    schema, config = _load(samples)
    run(schema, config, tmp_path / "a")
    schema, config = _load(samples)
    run(schema, config, tmp_path / "b")
    for name in ("anomaly_ledger.csv", *(f"data/{f}" for f in API_FILES)):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name


@pytest.mark.parametrize("seed", [1, 7, 20261202])
def test_other_seeds_still_reconcile(samples, seed):
    schema, config = _load(samples, seed=seed)
    made = make(schema, config)
    assert made.reconciliation.ok
    assert all(a.applied == a.requested for a in made.mutation.allocation)


def test_api_rules_need_a_count(samples):
    schema, config = _load(samples)
    config.defects[0] = {**config.defects[0], "weight": 1}
    del config.defects[0]["count"]
    with pytest.raises(ConfigError, match="needs a count"):
        plan_cases(schema, config)


def test_a_named_batch_rule_must_exist(samples):
    raw = json.loads(samples.read_text(P04 + "input/generation_config.json"))
    raw["api"]["batch"]["invalid_items_from"].append("B99")
    config = GenerationConfig.from_dict(raw)
    schema = CanonicalSchema.from_json(samples.read_text(config.schema_path))
    with pytest.raises(ConfigError, match="B99"):
        plan_cases(schema, config)


def test_record_adding_defects_are_refused(samples):
    raw = json.loads(samples.read_text(P04 + "input/generation_config.json"))
    raw["defects"].append({"id": "D13", "defect_id": "DUPLICATE_RECORD",
                           "target": {"entity": "appointment_request"}, "count": 1})
    config = GenerationConfig.from_dict(raw)
    schema = CanonicalSchema.from_json(samples.read_text(config.schema_path))
    with pytest.raises(PlanError, match="fixed cases"):
        make(schema, config)
