"""Canonical JSON input is checked and passed through unchanged."""
import json

import pytest
from synthforge.converters import ConversionError, convert_text

DOC = {"canonical_version": "1.0", "schema_id": "s", "schema_version": "1.0.0",
       "entities": [{"name": "e", "primary_key": ["id"], "fields": [
           {"name": "id", "type": "string", "required": True, "max_length": 7, "pattern": "^A-[0-9]{5}$"}]}],
       "relationships": [], "rules": []}


def test_passed_through_unchanged():
    result = convert_text(json.dumps(DOC), "canonical_json")
    assert result.schema.to_dict() == DOC          # no tidy-ups applied (max_length kept)
    assert [n.level for n in result.notes] == ["info"]


def test_needs_canonical_version():
    with pytest.raises(ConversionError, match="canonical_version"):
        convert_text(json.dumps({"schema_id": "s"}), "canonical_json")


def test_broken_references_are_warned_about():
    doc = {**DOC, "rules": [{"rule_id": "R01", "entity": "nope", "type": "custom"}]}
    result = convert_text(json.dumps(doc), "canonical_json")
    assert any("unknown entity 'nope'" in n.message for n in result.notes_at("warning"))
