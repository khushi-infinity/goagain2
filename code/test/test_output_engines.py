"""Each output engine on a small made-up dataset: nesting, arrays, nulls, missing fields,
broken values, part files, refusals by typed formats, and reproducible bytes."""
import csv
import datetime as dt
import io
import json
from decimal import Decimal

import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from synthforge.canonical import CanonicalSchema
from synthforge.dataset import Dataset
from synthforge.engines import WriteOptions, available_formats, write_formats, xlsx_engine

SCHEMA = CanonicalSchema.from_dict({
    "schema_id": "league", "schema_version": "1.2.0",
    "entities": [   # the child comes first on purpose: SQL must still put the parent first
        {"name": "players", "primary_key": ["player_id"], "fields": [
            {"name": "player_id", "type": "integer", "required": True},
            {"name": "team_id", "type": "string", "required": True},
            {"name": "score", "type": "decimal", "scale": 2},
            {"name": "active", "type": "boolean"},
            {"name": "joined", "type": "date"},
            {"name": "seen_at", "type": "timestamp"},
            {"name": "address", "type": "object", "fields": [
                {"name": "city", "type": "string"}, {"name": "lat", "type": "decimal", "scale": 4}]},
            {"name": "skills", "type": "array", "csv_delimiter": ";",
             "items": {"type": "category", "enum": ["A", "B", "C"]}},
        ]},
        {"name": "teams", "primary_key": ["team_id"], "fields": [
            {"name": "team_id", "type": "string", "required": True},
            {"name": "name", "type": "string", "required": True}]},
    ],
    "relationships": [{"relationship_id": "REL1", "parent": "teams", "parent_key": ["team_id"],
                       "child": "players", "child_key": ["team_id"]}],
})
PLAYERS = [
    {"player_id": 1, "team_id": "T1", "score": Decimal("12.50"), "active": True, "joined": "2026-01-31",
     "seen_at": "2026-02-01T09:30:00Z", "address": {"city": "Pune", "lat": Decimal("18.5204")}, "skills": ["A", "C"]},
    {"player_id": 2, "team_id": "T1", "score": None, "joined": "2026-02-01", "seen_at": None,
     "address": None, "skills": []},                                     # "active" is missing on purpose
    {"player_id": 3, "team_id": "T2", "score": Decimal("0.00"), "active": False, "joined": "2026-03-01",
     "seen_at": "2026-03-01T00:00:00Z", "address": {"city": "O'Hare & Co <test>", "lat": None}, "skills": ["B"]},
]
TEAMS = [{"team_id": "T1", "name": "Falcons"}, {"team_id": "T2", "name": "Comets"}]
BROKEN = [{**PLAYERS[0], "player_id": 4, "score": "abc", "joined": "2026-02-30"}]


def _write(tmp_path, formats="all", players=PLAYERS, **options):
    dataset = Dataset(SCHEMA, {"players": players, "teams": TEAMS})
    return write_formats(dataset, formats, WriteOptions(tmp_path, **options))


def test_json_keeps_nesting_numbers_nulls_and_missing_fields(tmp_path):
    _write(tmp_path, ["json", "jsonl"])
    rows = json.loads((tmp_path / "json/players.json").read_text())
    assert rows[0]["score"] == 12.5 and rows[0]["address"] == {"city": "Pune", "lat": 18.5204}
    assert "active" not in rows[1] and rows[1]["score"] is None and rows[1]["skills"] == []
    assert list(rows[0]) == ["player_id", "team_id", "score", "active", "joined", "seen_at", "address", "skills"]
    lines = (tmp_path / "jsonl/players.jsonl").read_text().splitlines()
    assert [json.loads(line) for line in lines] == rows


def test_csv_flattens_objects_joins_arrays_and_fixes_decimal_scale(tmp_path):
    _write(tmp_path, ["csv"])
    rows = list(csv.DictReader(io.StringIO((tmp_path / "csv/players.csv").read_text())))
    assert list(rows[0]) == ["player_id", "team_id", "score", "active", "joined", "seen_at",
                             "address.city", "address.lat", "skills"]
    assert (rows[0]["score"], rows[0]["active"], rows[0]["skills"], rows[0]["address.lat"]) == \
        ("12.50", "true", "A;C", "18.5204")
    assert (rows[1]["score"], rows[1]["active"], rows[1]["address.city"], rows[1]["skills"]) == ("", "", "", "")


def test_xml_marks_null_omits_missing_and_escapes_text(tmp_path):
    _write(tmp_path, ["xml"])
    text = (tmp_path / "xml/players.xml").read_text()
    assert text.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<dataset entity="players" records="3">\n')
    second = text.split("<record>")[2]
    assert '<score nil="true"/>' in second and "<skills/>" in second and "<active>" not in second
    assert "<skills>\n      <item>A</item>\n      <item>C</item>\n    </skills>" in text
    assert "<city>O'Hare &amp; Co &lt;test&gt;</city>" in text and '<lat nil="true"/>' in text


def test_xlsx_one_sheet_per_entity_with_real_dates(tmp_path):
    result = _write(tmp_path, ["xlsx"])
    book = openpyxl.load_workbook(result.files[0].path)
    assert book.sheetnames == ["players", "teams"]
    header, first = list(book["players"].iter_rows(values_only=True))[:2]
    assert header[6:8] == ("address.city", "address.lat")
    assert first[3:6] == (True, dt.datetime(2026, 1, 31), dt.datetime(2026, 2, 1, 9, 30))
    assert first[2] == 12.5 and first[8] == "A;C"
    assert book["players"].dimensions == "A1:I4"


def test_xlsx_keeps_broken_values_as_text(tmp_path):
    result = _write(tmp_path, ["xlsx"], players=BROKEN)
    row = list(openpyxl.load_workbook(result.files[0].path)["players"].iter_rows(values_only=True))[1]
    assert (row[2], row[4]) == ("abc", "2026-02-30")


def test_xlsx_continues_on_a_new_sheet_when_one_is_full(tmp_path, monkeypatch):
    monkeypatch.setattr(xlsx_engine, "MAX_ROWS_PER_SHEET", 2)
    result = _write(tmp_path, ["xlsx"])
    book = openpyxl.load_workbook(result.files[0].path)
    assert book.sheetnames == ["players", "players_2", "teams"]
    assert book["players_2"].max_row == 2 and "players_2" in result.files[0].note


def test_parquet_uses_typed_columns(tmp_path):
    _write(tmp_path, ["parquet"])
    table = pq.read_table(tmp_path / "parquet/players.parquet")
    types = {f.name: f.type for f in table.schema}
    assert types["player_id"] == pa.int64() and types["score"] == pa.decimal128(12, 2)
    assert types["joined"] == pa.date32()
    assert pa.types.is_timestamp(types["seen_at"]) and types["seen_at"].tz == "UTC"   # Parquet stores seconds as ms
    assert types["address"] == pa.struct([("city", pa.string()), ("lat", pa.decimal128(12, 4))])
    assert pa.types.is_list(types["skills"])
    assert table.column("skills").to_pylist() == [["A", "C"], [], ["B"]]
    assert table.column("active").to_pylist() == [True, None, False]


def test_typed_formats_refuse_broken_values_and_leave_no_file(tmp_path):
    result = _write(tmp_path, ["parquet", "sql_insert", "csv"], players=BROKEN)
    refused = {(s.format, s.entity): s.reason for s in result.skipped}
    assert "'abc' is not a valid decimal" in refused[("parquet", "players")]
    assert "players row 1" in refused[("sql_insert", None)]
    assert not (tmp_path / "parquet/players.parquet").exists()
    assert (tmp_path / "parquet/teams.parquet").exists()             # the clean entity is still written
    assert not list((tmp_path / "sql_insert").glob("*"))
    assert "abc" in (tmp_path / "csv/players.csv").read_text()      # text formats keep the broken value


def test_sql_puts_parents_first_and_writes_literals(tmp_path):
    _write(tmp_path, ["sql_insert"])
    lines = (tmp_path / "sql_insert/league_inserts.sql").read_text().splitlines()
    assert lines[:4] == ["-- INSERT statements for schema league 1.2.0",
                         "-- Parent tables first so the file loads with foreign keys enabled.", "", "-- teams: 2 rows"]
    first_player = next(line for line in lines if line.startswith("INSERT INTO players"))
    assert first_player.endswith("VALUES (1, 'T1', 12.50, TRUE, '2026-01-31', '2026-02-01T09:30:00Z', "
                                 "'{\"city\": \"Pune\", \"lat\": 18.5204}', '[\"A\", \"C\"]');")
    assert "'{\"city\": \"O''Hare & Co <test>\", \"lat\": null}'" in "\n".join(lines)


def test_rows_per_file_splits_into_numbered_parts(tmp_path):
    many = [{**PLAYERS[0], "player_id": n} for n in range(1, 6)]
    result = _write(tmp_path, ["csv", "jsonl", "json", "xml", "parquet"], players=many, rows_per_file=2)
    parts = sorted(f.path.relative_to(tmp_path).as_posix() for f in result.files if f.format == "csv")
    assert parts == ["csv/players/part-00000.csv", "csv/players/part-00001.csv", "csv/players/part-00002.csv",
                     "csv/teams/part-00000.csv"]
    counts = [f.records for f in result.files if f.format == "parquet" and f.entity == "players"]
    assert counts == [2, 2, 1]
    assert (tmp_path / "xml/players/part-00002.xml").read_text().count("<record>") == 1


def test_rows_can_stream_from_a_function(tmp_path):
    def players():                       # called again by every engine: nothing is held in memory
        for n in range(1, 4):
            yield {**PLAYERS[0], "player_id": n}
    result = write_formats(Dataset(SCHEMA, {"players": players}), ["csv", "parquet"], WriteOptions(tmp_path))
    assert [f.records for f in result.files] == [3, 3]


def test_all_formats_and_same_bytes_every_time(tmp_path):
    first = _write(tmp_path / "a")
    second = _write(tmp_path / "b")
    assert sorted({f.format for f in first.files}) == sorted(available_formats())
    assert [f.sha256 for f in first.files] == [f.sha256 for f in second.files]


def test_unknown_format_fails_before_anything_is_written(tmp_path):
    with pytest.raises(ValueError, match="unknown output format 'pdf'"):
        _write(tmp_path, ["csv", "pdf"])
    assert not (tmp_path / "csv").exists()
