"""The shared tidy-ups every converter's output gets."""
from synthforge.converters import Notes
from synthforge.converters.common.conventions import apply_conventions, fixed_max_length


def _tidy(*fields, primary_key=()):
    schema = {"entities": [{"name": "t", "primary_key": list(primary_key), "fields": [dict(f) for f in fields]}]}
    notes = Notes()
    apply_conventions(schema, notes)
    return {f["name"]: f for f in schema["entities"][0]["fields"]}, notes


def test_string_with_allowed_values_becomes_category_without_lengths():
    fields, _ = _tidy({"name": "c", "type": "string", "max_length": 2, "enum": ["US", "GB"]})
    assert fields["c"] == {"name": "c", "type": "category", "enum": ["US", "GB"]}


def test_uuid_has_no_length():
    fields, _ = _tidy({"name": "id", "type": "uuid", "max_length": 36})
    assert "max_length" not in fields["id"]


def test_length_the_pattern_already_fixes_is_dropped_with_a_note():
    fields, notes = _tidy({"name": "sku", "type": "string", "max_length": 8, "pattern": "^[A-Z]{3}-[0-9]{4}$"},
                          {"name": "nm", "type": "string", "max_length": 80, "pattern": "^[A-Za-z][A-Za-z .'-]*$"})
    assert "max_length" not in fields["sku"]
    assert fields["nm"]["max_length"] == 80          # open-ended pattern: the limit still matters
    assert any("sku" in n.where for n in notes)


def test_fixed_max_length():
    assert fixed_max_length("^SUP-[0-9]{3}$") == 7
    assert fixed_max_length("^[A-Z0-9]{2,8}$") == 8
    assert fixed_max_length("^a+$") is None
    assert fixed_max_length("(unclosed") is None


def test_array_without_minimum_may_be_empty():
    fields, _ = _tidy({"name": "tags", "type": "array", "items": {"type": "string", "enum": ["A"]}})
    assert fields["tags"]["min_items"] == 0
    assert fields["tags"]["items"]["type"] == "category"


def test_primary_key_is_required_and_not_unique_again():
    fields, _ = _tidy({"name": "id", "type": "string", "unique": True}, {"name": "x", "type": "string", "unique": False},
                      primary_key=["id"])
    assert fields["id"] == {"name": "id", "type": "string", "required": True}
    assert "unique" not in fields["x"]
