"""Helpers shared by the converters. None of them knows about a particular input format.

    names.py              snake_case names, schema ids from file names, versions
    values.py             numbers, booleans and lists written as text
    documents.py          load JSON or YAML text
    semantics.py          generation hints guessed from field names (full_name -> person.full_name)
    conventions.py        tidy-ups applied to every converter's output
    rule_text.py          rules written as text ("ingest_time >= event_time", "Required for STUDENT")
    jsonschema_fields.py  JSON Schema properties -> canonical fields (JSON Schema and OpenAPI)
    streams.py            pipeline settings for event records
"""
