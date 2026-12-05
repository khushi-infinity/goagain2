"""The answer key: each organiser sample, converted from its native format, must give the
organisers' own canonical file. Allowed differences: only the known gaps (things the
native format has no way to say) and soft ones (titles, descriptions, generation hints)."""
import pytest
from synthforge.canonical import CanonicalSchema
from synthforge.compare import compare_schemas
from synthforge.converters import convert_text, detect_format
from synthforge.samples import SAMPLE_CASES


@pytest.mark.parametrize("case", SAMPLE_CASES, ids=lambda case: case.name)
def test_native_schema_converts_to_the_organisers_canonical_file(samples, case):
    result = convert_text(samples.read_text(case.source), case.format_id, case.hints)
    reference = CanonicalSchema.from_json(samples.read_text(case.reference))
    report = compare_schemas(result.schema, reference)

    assert report.conflicts == [], report.as_text(case.known_gaps)
    assert report.extra == [], report.as_text(case.known_gaps)
    assert report.unexpected(case.known_gaps) == [], report.as_text(case.known_gaps)
    assert {d.path for d in report.missing} == set(case.known_gaps)   # the gaps are still real
    assert result.notes_at("warning") == []


@pytest.mark.parametrize("case", SAMPLE_CASES, ids=lambda case: case.name)
def test_format_is_detected_from_the_file(samples, case):
    assert detect_format(samples.read_text(case.source), case.name) == case.format_id


def test_schema_drift_between_v1_and_v2_is_visible(samples):
    v1, v2 = (convert_text(samples.read_text(c.source), c.format_id, c.hints).schema
              for c in SAMPLE_CASES if "shipment_event" in c.source)
    names_v1 = {f.name for f in v1.entities[0].fields}
    names_v2 = {f.name for f in v2.entities[0].fields}
    assert (v1.schema_version, v2.schema_version) == ("1.0.0", "2.0.0")
    assert names_v1 - names_v2 == {"weight_kg"}
    assert names_v2 - names_v1 == {"weight_grams", "temperature_c"}
