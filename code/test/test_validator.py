"""The validator: the organisers' check names, root causes only, and config checks.
It is proven on the organisers' own rows: their valid P01 gives no findings, their bad P02
gives exactly the findings in their expected_results.json."""
import pytest
from synthforge.canonical import CanonicalSchema
from synthforge.dataset import Dataset
from synthforge.generator import GenerationConfig
from synthforge.samples import run_validator_samples
from synthforge.validator import validate


def test_organisers_rows_give_their_expected_findings(samples):
    for check in run_validator_samples(samples):
        assert check.ok, f"{check.sample.name}: expected {check.expected}, found {check.found}"


SCHEMA = CanonicalSchema.from_dict({
    "schema_id": "shop",
    "entities": [
        {"name": "customers", "primary_key": ["id"], "fields": [
            {"name": "id", "type": "integer", "required": True},
            {"name": "name", "type": "string", "required": True, "max_length": 5, "pattern": "^[A-Z][a-z]*$"},
            {"name": "email", "type": "email", "required": True, "unique": True},
            {"name": "tier", "type": "category", "enum": ["A", "B"]},
            {"name": "age", "type": "integer", "min": 18, "max": 99},
            {"name": "joined", "type": "date"},
            {"name": "tags", "type": "array", "items": {"type": "category", "enum": ["x", "y"]}, "max_items": 2}]},
        {"name": "orders", "primary_key": ["order_id"], "fields": [
            {"name": "order_id", "type": "integer", "required": True},
            {"name": "customer_id", "type": "integer", "required": True},
            {"name": "placed", "type": "date", "required": True},
            {"name": "shipped", "type": "date"}]},
    ],
    "relationships": [{"relationship_id": "REL1", "parent": "customers", "parent_key": ["id"],
                       "child": "orders", "child_key": ["customer_id"]}],
    "rules": [{"rule_id": "R01", "entity": "orders", "type": "compare", "left": "shipped", "operator": ">=", "right": "placed"}],
})
GOOD = {"id": 1, "name": "Mia", "email": "mia@example.test", "tier": "A", "age": 30, "joined": "2026-01-02", "tags": ["x"]}


@pytest.mark.parametrize("change, check", [
    ({"name": None}, "required"), ({"name": "   "}, "required"), ({"age": "thirty"}, "type"),
    ({"joined": "2026-02-30"}, "type"), ({"tier": "C"}, "enum"), ({"name": "mia"}, "pattern"),
    ({"name": "Maximilian"}, "length"), ({"age": 12}, "range"), ({"tags": ["x", "y", "x"]}, "array_size"),
    ({"tags": ["z"]}, "enum"), ({"colour": "red"}, "unknown_field"),
])
def test_each_field_check(change, check):
    report = validate(Dataset(SCHEMA, {"customers": [{**GOOD, **change}]}))
    assert [f.check for f in report.findings] == [check]


def test_keys_duplicates_and_links_report_root_causes_only():
    customers = [GOOD, dict(GOOD), {**GOOD, "email": "other@example.test"}, {**GOOD, "id": 2}]
    orders = [{"order_id": 1, "customer_id": 1, "placed": "2026-03-01", "shipped": "2026-02-01"},
              {"order_id": 2, "customer_id": 9, "placed": "2026-03-01", "shipped": None},
              {"order_id": 3, "customer_id": 1, "placed": "not a date", "shipped": "2026-02-01"}]
    report = validate(Dataset(SCHEMA, {"customers": customers, "orders": orders}))
    found = [(f.entity, f.position, f.check) for f in report.findings]
    assert ("customers", 2, "duplicate_record") in found
    assert ("customers", 3, "primary_key_unique") in found          # same key, different content
    assert ("customers", 4, "unique") in found                      # email reused under a new key
    assert ("orders", 2, "referential_integrity") in found
    assert ("orders", 1, "rule:R01") in found
    assert ("orders", 3, "type") in found and ("orders", 3, "rule:R01") not in found   # no knock-on finding
    assert len(found) == 6


def test_config_checks_count_and_ranges():
    config = GenerationConfig.from_dict({
        "volume": {"customers": 2},
        "date_range": {"field": "customers.joined", "start": "2026-01-01", "end": "2026-01-31"},
        "distributions": {"customers.tier": {"type": "weighted", "weights": {"A": 1}},
                          "customers.age": {"type": "normal", "mean": 40, "stddev": 5, "min": 20, "max": 60}}})
    rows = [{**GOOD, "tier": "B", "age": 70, "joined": "2026-03-01"}]
    report = validate(Dataset(SCHEMA, {"customers": rows}), config)
    assert sorted(f.check for f in report.findings) == ["config:date_range", "config:distribution",
                                                         "config:distribution", "config:volume"]


NESTED = CanonicalSchema.from_dict({
    "schema_id": "api",
    "entities": [{"name": "request", "primary_key": [], "fields": [
        {"name": "ref", "type": "string", "required": True},
        {"name": "vehicle", "type": "object", "required": True, "fields": [
            {"name": "plate", "type": "string", "required": True, "pattern": "^[A-Z0-9]{2,8}$"},
            {"name": "model_year", "type": "integer", "required": True, "min": 1990, "max": 2027}]}]}],
})


@pytest.mark.parametrize("vehicle, check, path", [
    ({"plate": "AB12", "model_year": "2018a"}, "type", "vehicle.model_year"),
    ({"plate": "AB12", "model_year": 1981}, "range", "vehicle.model_year"),
    ({"plate": "A-#2", "model_year": 2020}, "pattern", "vehicle.plate"),
    ({"model_year": 2020}, "required", "vehicle.plate"),
    ({"plate": "AB12", "model_year": 2020, "colour": "red"}, "unknown_field", "vehicle.colour"),
    ("a van", "type", "vehicle"),
])
def test_nested_problems_are_reported_at_their_dotted_path(vehicle, check, path):
    report = validate(Dataset(NESTED, {"request": [{"ref": "R1", "vehicle": vehicle}]}))
    assert [(f.check, f.field) for f in report.findings] == [(check, path)]


def test_a_derived_sum_is_judged_on_its_own_tables_only():
    """Two runs must not share grouped children, even when Python reuses the first table's memory
    address for the second (a cache keyed by id() once reported correct totals as wrong)."""
    from decimal import Decimal
    from synthforge.validator.rule_checks import broken_rule
    schema = CanonicalSchema.from_dict({"schema_id": "s", "entities": [
        {"name": "orders", "primary_key": ["id"], "fields": [
            {"name": "id", "type": "integer"}, {"name": "total", "type": "decimal", "scale": 2}]},
        {"name": "items", "primary_key": ["oid", "n"], "fields": [
            {"name": "oid", "type": "integer"}, {"name": "n", "type": "integer"},
            {"name": "amt", "type": "decimal", "scale": 2}]}],
        "relationships": [{"relationship_id": "REL1", "parent": "orders", "parent_key": ["id"],
                           "child": "items", "child_key": ["oid"]}],
        "rules": [{"rule_id": "R1", "entity": "orders", "type": "derived_sum", "target": "total",
                   "relationship": "REL1", "child_field": "amt"}]})
    rule, order = schema.rules[0], {"id": 1, "total": Decimal("9.00")}
    first = [{"oid": 1, "n": 1, "amt": Decimal("5.00")}]
    assert broken_rule(rule, order, {}, schema, {"items": first}, {})
    address = id(first)
    del first
    for _ in range(1000):                         # try to land a new table at the freed address
        second = [{"oid": 1, "n": 1, "amt": Decimal("9.00")}]
        if id(second) == address:
            break
    assert broken_rule(rule, order, {}, schema, {"items": second}, {}) is None
