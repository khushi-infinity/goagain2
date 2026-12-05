"""The answer key for the output engines: we read the organisers' JSON rows, write every format,
and compare each file with the organisers' own (P01: flat tables, nested example: objects and
arrays, P02: bad data that typed formats must refuse)."""
import pytest
from synthforge.output_check import parquet_writer
from synthforge.samples import ENGINE_SAMPLES, run_engine_sample


@pytest.mark.parametrize("sample", ENGINE_SAMPLES, ids=lambda s: s.name)
def test_every_format_matches_the_organisers_files(samples, sample, tmp_path):
    result, checks = run_engine_sample(samples, sample, tmp_path)
    problems = [f"{c.target}: {c.verdict} {c.detail}" for c in checks if not c.ok]
    assert problems == []
    for check in checks:
        if check.format == "xlsx":                 # zip compression bytes depend on the zlib build
            assert check.verdict in ("identical", "same content")
        elif check.format == "parquet" and check.verdict == "same values":
            # allowed only when a different pyarrow wrote it: the file records its writer's version
            ours = (tmp_path / check.target).read_bytes()
            theirs = samples.read_bytes(sample.references[check.target])
            assert parquet_writer(ours) != parquet_writer(theirs)
        elif "refused" not in check.verdict:
            assert check.verdict == "identical", check.target


def test_every_reference_file_is_checked():
    for sample in ENGINE_SAMPLES:
        assert sample.references, sample.name
    formats = {path.split("/")[0] for sample in ENGINE_SAMPLES for path in sample.references}
    assert formats == {"csv", "json", "jsonl", "xml", "parquet", "sql_insert", "xlsx"}
