"""JSON Schema converter, on a small inline example."""
import json

from synthforge.converters import Hints, convert_text

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://example.test/schemas/reading/3.2.1",
    "title": "Sensor reading 3.2.1",
    "description": "Rule R01: ingest_time >= event_time (cannot be written in JSON Schema).",
    "type": "object",
    "$defs": {"place": {"type": "object", "required": ["city"],
                        "properties": {"city": {"type": "string", "minLength": 1, "maxLength": 40}}}},
    "properties": {
        "reading_id": {"type": "string", "format": "uuid"},
        "event_time": {"type": "string", "format": "date-time", "x-minimum": "2026-01-01T00:00:00Z"},
        "ingest_time": {"type": "string", "format": "date-time", "description": "Delivery field."},
        "value": {"type": "number", "minimum": 0, "maximum": 99.5, "x-scale": 1},
        "price": {"type": "number", "multipleOf": 0.01},
        "level": {"type": "string", "enum": ["LOW", "HIGH"]},
        "place": {"$ref": "#/$defs/place"},
        "tags": {"type": "array", "items": {"type": "string", "enum": ["A", "B"]}, "maxItems": 2},
        "remark": {"type": "string", "maxLength": 500},
        "site": {"type": "string", "format": "uri"},
        "batch_id": {"type": "string", "pattern": "^B[0-9]+$"},
    },
    "required": ["reading_id", "event_time", "ingest_time", "value", "place"],
}


def test_json_schema_to_canonical():
    result = convert_text(json.dumps(SCHEMA), "json_schema", Hints(entity_name="readings"))
    s = result.schema.to_dict()
    assert (s["schema_id"], s["schema_version"]) == ("sensor_reading", "3.2.1")
    entity = s["entities"][0]
    fields = {f["name"]: f for f in entity["fields"]}
    assert entity["name"] == "readings" and entity["primary_key"] == ["reading_id"]
    assert fields["reading_id"]["type"] == "uuid" and fields["reading_id"]["required"] is True
    assert fields["event_time"] == {"name": "event_time", "type": "timestamp", "required": True,
                                    "min": "2026-01-01T00:00:00Z"}
    assert (fields["value"]["type"], fields["value"]["scale"], fields["value"]["max"]) == ("decimal", 1, 99.5)
    assert fields["price"]["scale"] == 2
    assert fields["level"] == {"name": "level", "type": "category", "required": False, "enum": ["LOW", "HIGH"]}
    assert fields["place"]["fields"] == [{"name": "city", "type": "string", "required": True,
                                          "min_length": 1, "max_length": 40, "semantic_type": "address.city"}]
    assert fields["tags"]["items"] == {"type": "category", "enum": ["A", "B"]}
    assert (fields["tags"]["min_items"], fields["tags"]["max_items"]) == (0, 2)
    assert fields["remark"]["type"] == "text"
    assert fields["site"]["type"] == "url"
    assert entity["stream"] == {"event_key": "reading_id", "event_time_field": "event_time",
                                "ingest_time_field": "ingest_time", "checkpoint_field": "batch_id",
                                "delivery_fields": ["ingest_time"]}
    assert [(r["rule_id"], r["type"], r["left"], r["right"]) for r in s["rules"]] == \
        [("R01", "compare", "ingest_time", "event_time")]
    assert not result.notes_at("warning")


def test_yaml_json_schema_and_entity_name_from_title():
    text = "$schema: x\ntitle: Parcel scan\ntype: object\nproperties:\n  code: {type: string}\n"
    s = convert_text(text, "json_schema").schema.to_dict()
    assert s["entities"][0]["name"] == "parcel_scan"
