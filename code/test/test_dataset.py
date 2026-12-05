"""The dataset contract between the generator and the engines."""
import datetime as dt
from decimal import Decimal

import pytest
from synthforge.canonical import CanonicalSchema
from synthforge.dataset import Dataset, NotTyped, read_rows, typed

SCHEMA = CanonicalSchema.from_dict({"schema_id": "s", "entities": [{"name": "e", "fields": [
    {"name": "qty", "type": "integer"}, {"name": "price", "type": "decimal", "scale": 2},
    {"name": "spot", "type": "object", "fields": [{"name": "lat", "type": "decimal", "scale": 4}]}]}]})


def test_rows_must_be_readable_more_than_once():
    with pytest.raises(TypeError, match="only be read once"):
        Dataset(SCHEMA, {"e": iter([{"qty": 1}])})
    streamed = Dataset(SCHEMA, {"e": lambda: ({"qty": n} for n in range(3))})
    assert list(streamed.rows("e")) == list(streamed.rows("e")) and streamed.count("e") is None
    assert Dataset(SCHEMA, {"e": [{"qty": 1}]}).count("e") == 1


def test_rows_for_an_unknown_entity_are_refused():
    with pytest.raises(ValueError, match="nope"):
        Dataset(SCHEMA, {"nope": []})


def test_read_rows_keeps_decimals_exact_and_broken_values_raw():
    rows = read_rows('[{"qty": 3, "price": 12.5, "spot": {"lat": 72.998}}, {"qty": "3.5", "price": 1.234}]',
                     SCHEMA.entities[0])
    assert rows[0] == {"qty": 3, "price": Decimal("12.50"), "spot": {"lat": Decimal("72.9980")}}
    assert rows[1] == {"qty": "3.5", "price": Decimal("1.234")}      # too many places: kept, never rounded
    lines = read_rows('{"qty": 1}\n\n{"qty": 2}\n', SCHEMA.entities[0], json_lines=True)
    assert lines == [{"qty": 1}, {"qty": 2}]


@pytest.mark.parametrize("value, field_type, scale, expected", [
    (5, "integer", None, 5),
    (Decimal("12.5"), "decimal", 2, Decimal("12.50")),
    (3, "decimal", 2, Decimal("3.00")),
    (True, "boolean", None, True),
    ("2026-01-31", "date", None, dt.date(2026, 1, 31)),
    ("2026-01-31T09:30:00Z", "timestamp", None, dt.datetime(2026, 1, 31, 9, 30, tzinfo=dt.timezone.utc)),
    ("Mia", "string", None, "Mia"),
    (None, "integer", None, None),
])
def test_typed_accepts_valid_values(value, field_type, scale, expected):
    assert typed(value, field_type, scale) == expected


@pytest.mark.parametrize("value, field_type, scale", [
    ("3.5", "integer", None), (True, "integer", None), ("abc", "decimal", 2), (Decimal("1.234"), "decimal", 2),
    ("yes", "boolean", None), ("2026-02-30", "date", None), ("2026-13-05", "date", None),
    ("2026-01-31 09:30", "timestamp", None), (42, "string", None), ("x", "array", None),
])
def test_typed_refuses_broken_values(value, field_type, scale):
    with pytest.raises(NotTyped):
        typed(value, field_type, scale)
