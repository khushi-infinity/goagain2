"""The registry: every format is registered, and the right converter is picked for a file."""
import pytest
from synthforge.converters import (
    ConversionError,
    all_converters,
    convert_text,
    detect_format,
    get_converter,
)


def test_all_five_formats_are_registered():
    assert {c.format_id for c in all_converters()} == {
        "sql_ddl", "json_schema", "openapi", "csv_dictionary", "canonical_json"}


@pytest.mark.parametrize("filename, text, expected", [
    ("orders.sql", "CREATE TABLE t (id INT);", "sql_ddl"),
    ("", "create table t (id int);", "sql_ddl"),
    ("event.schema.json", '{"$schema": "x", "type": "object", "properties": {}}', "json_schema"),
    ("", '{"type": "object", "properties": {"a": {"type": "string"}}}', "json_schema"),
    ("api.yaml", "openapi: 3.0.3\npaths: {}\n", "openapi"),
    ("", '{"openapi": "3.1.0", "paths": {}}', "openapi"),
    ("dict.csv", "field_name,data_type\nid,integer\n", "csv_dictionary"),
    ("model.canonical.json", '{"canonical_version": "1.0"}', "canonical_json"),
    ("", '{"canonical_version": "1.0", "properties": {}}', "canonical_json"),
])
def test_detect_format(filename, text, expected):
    assert detect_format(text, filename) == expected


def test_unrecognised_input_asks_for_the_format():
    with pytest.raises(ConversionError, match="--format"):
        detect_format("just some words", "notes.txt")


def test_unknown_format_id_lists_the_known_ones():
    with pytest.raises(ConversionError, match="sql_ddl"):
        get_converter("xml")


def test_broken_input_raises_a_conversion_error_naming_the_format():
    with pytest.raises(ConversionError, match="OpenAPI"):
        convert_text("openapi: [unclosed", "openapi")
