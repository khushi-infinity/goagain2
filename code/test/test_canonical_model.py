"""The common format: the models accept the organisers' files and reject broken ones."""
import json

import pytest
from pydantic import ValidationError
from synthforge.canonical import CanonicalSchema, find_problems
from synthforge.samples import SAMPLE_CASES

REFERENCES = sorted({case.reference for case in SAMPLE_CASES})


def _minimal(**field):
    return {"schema_id": "s", "entities": [{"name": "e", "fields": [{"name": "f", "type": "string", **field}]}]}


@pytest.mark.parametrize("reference", REFERENCES)
def test_organisers_canonical_files_load_and_round_trip(samples, reference):
    original = json.loads(samples.read_text(reference))
    schema = CanonicalSchema.from_dict(original)
    assert schema.to_dict() == original          # nothing added, nothing lost
    assert find_problems(schema) == []


def test_unknown_field_type_is_rejected():
    with pytest.raises(ValidationError):
        CanonicalSchema.from_dict(_minimal(type="money"))


def test_unknown_field_key_is_rejected():
    with pytest.raises(ValidationError):
        CanonicalSchema.from_dict(_minimal(colour="red"))


def test_category_needs_values_and_array_needs_items():
    with pytest.raises(ValidationError):
        CanonicalSchema.from_dict(_minimal(type="category"))
    with pytest.raises(ValidationError):
        CanonicalSchema.from_dict(_minimal(type="array"))


def test_rule_missing_a_parameter_is_rejected():
    data = _minimal()
    data["rules"] = [{"rule_id": "R01", "entity": "e", "type": "compare", "left": "f", "operator": ">"}]
    with pytest.raises(ValidationError, match="right"):
        CanonicalSchema.from_dict(data)


def test_consistency_check_names_broken_references():
    data = _minimal()
    data["entities"][0]["primary_key"] = ["nope"]
    data["rules"] = [{"rule_id": "R01", "entity": "e", "type": "compare", "left": "f", "operator": ">=", "right": "g"}]
    problems = find_problems(CanonicalSchema.from_dict(data))
    assert any("primary key field 'nope'" in p for p in problems)
    assert any("'e.g' does not exist" in p for p in problems)
