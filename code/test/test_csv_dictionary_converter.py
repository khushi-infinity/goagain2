"""CSV data dictionary converter, on a small inline dictionary."""
import pytest
from synthforge.converters import ConversionError, Hints, convert_text

DICTIONARY = """field_name,data_type,required,unique,min_length,max_length,min_value,max_value,pattern,allowed_values,array_min_items,array_max_items,csv_delimiter,default,rules,description
member_id,string,true,true,,,,,^M-[0-9]{4}$,,,,,,,Member key.
email,email,true,true,,100,,,,,,,,,,Contact address.
plan,category,true,false,,,,,,BASIC|PRO,,,,BASIC,R01,Drives rule R01.
seats,integer,false,false,,,1,50,,,,,,,,Seats bought.
company,string,false,false,1,80,,,,,,,,,R01,"Required for PRO, empty otherwise (rule R01)."
topics,array,true,false,,,,,,T1|T2|T3,1,2,|,,,Chosen topics.
joined_on,date,true,false,,,2026-01-01,2026-12-31,,,,,,,,Join date.
newsletter,boolean,false,false,,,,,,,,,,false,,Opt-in.
"""


def test_dictionary_to_canonical():
    result = convert_text(DICTIONARY, "csv_dictionary", Hints(schema_id="club", entity_name="members"))
    s = result.schema.to_dict()
    entity = s["entities"][0]
    fields = {f["name"]: f for f in entity["fields"]}
    assert entity["name"] == "members" and entity["primary_key"] == ["member_id"]
    assert "unique" not in fields["member_id"] and fields["email"]["unique"] is True
    assert fields["plan"] == {"name": "plan", "type": "category", "required": True, "enum": ["BASIC", "PRO"],
                              "default": "BASIC", "description": "Drives rule R01."}
    assert (fields["seats"]["min"], fields["seats"]["max"]) == (1, 50)
    assert fields["topics"]["items"] == {"type": "category", "enum": ["T1", "T2", "T3"]}
    assert (fields["topics"]["min_items"], fields["topics"]["max_items"], fields["topics"]["csv_delimiter"]) == (1, 2, "|")
    assert fields["joined_on"]["min"] == "2026-01-01"
    assert fields["newsletter"]["default"] is False
    assert s["rules"] == [{"rule_id": "R01", "entity": "members", "type": "conditional_required", "field": "company",
                           "when": {"field": "plan", "in": ["PRO"]}, "otherwise": "must_be_empty",
                           "description": "Required for PRO, empty otherwise (rule R01)."}]


def test_unreadable_rule_is_reported_as_lost():
    text = "field_name,data_type,rules,description\na,string,R07,Something vague.\n"
    result = convert_text(text, "csv_dictionary")
    assert result.schema.rules == []
    assert [n.where for n in result.notes_at("lost")] == ["rule R07"]


def test_unknown_type_is_read_as_string_with_a_note():
    result = convert_text("name,type\nx,money\n", "csv_dictionary")
    assert result.schema.entities[0].fields[0].type == "string"
    assert result.notes_at("lost")


def test_missing_required_columns():
    with pytest.raises(ConversionError, match="field_name"):
        convert_text("a,b\n1,2\n", "csv_dictionary")
