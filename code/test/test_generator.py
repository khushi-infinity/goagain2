"""The generator: valid rows that obey the schema and the config, the same every time for a seed.
Checked against constraints (schema + config), never against the organisers' particular random values."""
import json
import random
import re
from decimal import Decimal

import pytest
from synthforge.canonical import CanonicalSchema
from synthforge.generator import ConfigError, GenerationConfig, GenerationError, generate
from synthforge.generator.patterns import fixed_prefix_digits, from_pattern
from synthforge.samples import GENERATOR_CONFIGS, run_generator_samples
from synthforge.validator import validate


@pytest.mark.parametrize("path", GENERATOR_CONFIGS, ids=lambda p: p.split("/")[1])
def test_organiser_configs_give_valid_rows(samples, path):
    check = next(c for c in run_generator_samples(samples) if c.config_path == path)
    assert check.report.ok, check.report.summary() + "\n" + "\n".join(map(str, check.report.findings[:10]))
    for entity, spec in check.config.volume.items():         # fixed counts are exact
        if isinstance(spec, int):
            assert check.report.records[entity] == spec


def _p01(samples, seed=None):
    config = GenerationConfig.from_dict(json.loads(samples.read_text(GENERATOR_CONFIGS[0])))
    if seed is not None:
        config.seed = seed
    schema = CanonicalSchema.from_json(samples.read_text(config.schema_path))
    return schema, config, generate(schema, config)


def test_same_seed_same_rows_other_seed_other_rows(samples):
    _, _, first = _p01(samples)
    _, _, again = _p01(samples)
    _, _, other = _p01(samples, seed=7)
    assert first.tables == again.tables
    assert first.tables["customers"] != other.tables["customers"]


def test_retail_rows_look_and_link_right(samples):
    _, _, data = _p01(samples)
    suppliers, products = data.tables["suppliers"], data.tables["products"]
    orders, items = data.tables["orders"], data.tables["order_items"]
    assert [s["supplier_id"] for s in suppliers][:3] == ["SUP-001", "SUP-002", "SUP-003"]
    customers = data.tables["customers"]
    assert [c["customer_no"] for c in customers][:3] == [100001, 100002, 100003]      # sequential from the config
    assert all(c["email"].endswith("@example.test") for c in customers)
    price = {p["sku"]: p["unit_price"] for p in products}
    assert all(i["unit_price"] == price[i["sku"]] for i in items)                      # the product's own price
    assert all(i["line_total"] == i["quantity"] * i["unit_price"] for i in items)       # R01
    for order in orders:                                                                # R02, line_no 1..n
        lines = [i for i in items if i["order_id"] == order["order_id"]]
        assert order["total_amount"] == sum((i["line_total"] for i in lines), Decimal(0))
        assert [i["line_no"] for i in lines] == list(range(1, len(lines) + 1))
        assert 1 <= len(lines) <= 4
        assert (order["shipped_date"] is not None) == (order["status"] in ("SHIPPED", "DELIVERED"))  # R03
        assert "2026-06-01" <= order["order_date"] <= "2026-11-20"                      # the config's date_range


def test_weighted_values_follow_the_weights(samples):
    _, _, data = _p01(samples)
    statuses = [o["status"] for o in data.tables["orders"]]
    assert statuses.count("DELIVERED") > statuses.count("NEW")          # 45% vs 10%


SMALL = CanonicalSchema.from_dict({"schema_id": "tiny", "entities": [{"name": "codes", "primary_key": ["code"], "fields": [
    {"name": "code", "type": "string", "required": True, "pattern": "^[AB]$"}]}]})


def test_too_few_unique_values_is_a_clear_error():
    with pytest.raises(GenerationError, match="couldn't find 3 different values"):
        generate(SMALL, GenerationConfig.from_dict({"volume": {"codes": 3}}))


def test_config_mistakes_are_named():
    with pytest.raises(ConfigError, match="nope"):
        generate(SMALL, GenerationConfig.from_dict({"volume": {"nope": 3}}))
    with pytest.raises(ConfigError, match="seed"):
        GenerationConfig.from_dict({"seed": "abc"})


@pytest.mark.parametrize("pattern", [r"^SUP-[0-9]{3}$", r"^[A-Z]{3}-[0-9]{4}$", r"^[A-Za-z][A-Za-z .'-]*$",
                                     r"^\+1-555-01[0-9]{2}$", r"^(AB|CD)\d+x?$", r"^[^0-9]{3}$"])
def test_pattern_strings_match(pattern):
    rng = random.Random(3)
    assert all(re.fullmatch(pattern, from_pattern(pattern, rng, max_length=20)) for _ in range(50))


def test_numbered_key_patterns():
    assert fixed_prefix_digits(r"^SUP-[0-9]{3}$") == ("SUP-", 3)
    assert fixed_prefix_digits(r"^[A-Z]{3}-[0-9]{4}$") is None


def test_valid_rows_pass_the_validator_for_every_sample_schema(samples):
    """Schemas without organiser configs (nested events, API bodies) still give valid rows."""
    for path in ("01_schemas/event_pipeline/shipment_event.v2.canonical.json",
                 "01_schemas/api_contract/appointments.canonical.json"):
        schema = CanonicalSchema.from_json(samples.read_text(path))
        config = GenerationConfig.from_dict({"seed": 5, "volume": {e.name: 25 for e in schema.entities}})
        report = validate(generate(schema, config), config)
        assert report.ok, f"{path}: " + "; ".join(map(str, report.findings[:5]))
