"""Checks on an event stream (pipeline mode), with the organisers' check names (How_To_Use_Data.md, Part C).

Each delivered record (its position is file:line, as in the organisers' P03 ledger):
    duplicate_record     the same event again, the delivery fields (ingest_time, checkpoint_id) aside:
                         a re-delivered copy; reported once, and nothing else is checked on it
    primary_key_unique   an event key used again for different content (also nothing else)
    schema_conformance   the record says it follows another schema version than the stream's; it is
                         then checked against that version's schema when we have it
    required ... rule:Rxx   the same field and rule checks as in dataset mode
    late_arrival         ingested more than allowed_lateness_minutes after its event time

Each batch (the finding's ref is its checkpoint id):
    checkpoint_continuity  a checkpoint missing from the log, between the ones before and after it
    volume_profile         flag: more records than factor x the median batch count
    distribution_drift     flag: a field's batch mean above factor x the median of batch means (or
                           below median / factor), over the batch's valid values, when it has min_values
    timestamp_continuity   flag: no events for more than max_gap_minutes, unless a missing batch
                           explains the silence

Flags mark valid data that looks unusual; ValidationReport.summary() counts them apart.
With the generation config, the valid stream is also checked against what it asked for:
config:distribution (weighted fields hold their exact counts) and config:pipeline (batch sizes,
event times inside the batch's event window, ingest delays, checkpoint ids).
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import json
import statistics
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ..canonical import Entity, StreamSpec
from ..dataset.model import Row
from ..dataset.stream import TIMESTAMP, Stream, StreamSettings, field_at, position, value_at
from ..dataset.values import parse_timestamp, to_decimal
from ..engines.common.text import json_ready
from ..generator.distributions import exact_counts
from .config_checks import config_findings
from .field_checks import check_value
from .findings import Finding, ValidationReport
from .rule_checks import broken_rule, fields_used, rule_field


@dataclass
class _Checked:
    """What the record checks learnt about one row, for the batch checks."""
    duplicate: bool = False
    expected_version: bool = True
    bad: set[str] | None = field(default_factory=set)      # fields with a finding; None: version unknown


def validate_stream(stream: Stream, config=None) -> ValidationReport:
    entity = stream.entity
    report = ValidationReport(records={entity.name: stream.total()})
    found, checked = record_findings(stream)
    report.findings += found
    report.findings += batch_findings(stream, checked)
    if config is not None:
        report.findings += pipeline_config_findings(stream, config)
    return report


# ---- each record -----------------------------------------------------------------------------

def record_findings(stream: Stream) -> tuple[list[Finding], dict[int, _Checked]]:
    """Findings on single records, and what was learnt about each row (by id())."""
    entity, spec = stream.entity, stream.entity.stream
    name, expected = entity.name, stream.schema.schema_version
    delivery = set(spec.delivery_fields or ())
    findings: list[Finding] = []
    checked: dict[int, _Checked] = {}
    first_seen: dict[str, str] = {}
    keys: dict[Any, str] = {}
    unique: dict[str, dict[Any, str]] = {}
    for batch, line, row in stream.records():
        where = position(batch, line)
        if not isinstance(row, dict):
            findings.append(Finding("schema_conformance", name, where, None, None, "not a JSON object"))
            continue
        fingerprint = json.dumps(json_ready({k: v for k, v in row.items() if k not in delivery}),
                                 sort_keys=True, default=str)
        if fingerprint in first_seen:
            findings.append(Finding("duplicate_record", name, where, None, None,
                                    f"same event as {first_seen[fingerprint]} (delivery fields aside)"))
            checked[id(row)] = _Checked(duplicate=True)
            continue
        first_seen[fingerprint] = where
        key = _hashable(row.get(spec.event_key)) if spec.event_key else None
        if key is not None:
            if key in keys:
                findings.append(Finding("primary_key_unique", name, where, spec.event_key, row.get(spec.event_key),
                                        f"event key already used at {keys[key]}"))
                checked[id(row)] = _Checked(duplicate=True)
                continue
            keys[key] = where
        version = row.get(spec.schema_version_field) if spec.schema_version_field else expected
        schema, target = stream.schema, entity
        if version != expected:
            findings.append(Finding("schema_conformance", name, where, spec.schema_version_field, version,
                                    f"schema version {version!r}; the stream's is {expected}"))
            other = stream.versions.get(version) if isinstance(version, str) else None
            if other is None:
                checked[id(row)] = _Checked(expected_version=False, bad=None)
                continue
            schema, target = other, other.entity(name)
        bad: set[str] = set()
        for f in target.fields:
            problem = check_value(row.get(f.name), f, f.name in row)
            if problem:
                findings.append(Finding(problem[0], name, where, problem[2], value_at(row, problem[2]), problem[1]))
                bad.add(f.name)
        known = {f.name for f in target.fields}
        for extra in (k for k in row if k not in known):
            findings.append(Finding("unknown_field", name, where, extra, row[extra], "not in the schema"))
        for f in target.fields:
            value = _hashable(row.get(f.name))
            if f.unique and f.name != spec.event_key and value is not None and f.name not in bad:
                seen = unique.setdefault(f.name, {})
                if value in seen:
                    findings.append(Finding("unique", name, where, f.name, row.get(f.name), f"value already used at {seen[value]}"))
                else:
                    seen[value] = where
        types = {f.name: f.type for f in target.fields}
        for rule in schema.rules:
            if rule.entity != name or rule.type == "derived_sum" or fields_used(rule) & bad:
                continue
            problem = broken_rule(rule, row, types, schema, {}, {})
            if problem:
                findings.append(Finding(f"rule:{rule.rule_id}", name, where, rule_field(rule), None, problem))
        late = late_problem(row, target, spec, stream.settings)
        if late:
            findings.append(Finding("late_arrival", name, where, spec.ingest_time_field, row.get(spec.ingest_time_field), late))
        checked[id(row)] = _Checked(expected_version=version == expected, bad=bad)
    return findings, checked


def late_problem(row: Row, entity: Entity, spec: StreamSpec, settings: StreamSettings) -> str | None:
    """Ingested more than the allowed lateness after it happened? (Only when both times are valid.)"""
    names = (spec.event_time_field, spec.ingest_time_field)
    fields = {f.name: f for f in entity.fields}
    if not all(names) or any(n not in fields or check_value(row.get(n), fields[n], n in row) for n in names):
        return None
    event, ingest = parse_timestamp(row.get(names[0])), parse_timestamp(row.get(names[1]))
    if event is None or ingest is None:
        return None
    if ingest - event > dt.timedelta(minutes=settings.allowed_lateness_minutes):
        return (f"ingested {_minutes(ingest - event)} minutes after its {names[0]} {row[names[0]]}; "
                f"{_number(settings.allowed_lateness_minutes)} allowed")
    return None


# ---- each batch ------------------------------------------------------------------------------

def batch_findings(stream: Stream, checked: dict[int, _Checked]) -> list[Finding]:
    return (_continuity(stream) + _volume(stream) + _drift(stream, checked) + _gaps(stream, checked))


def _continuity(stream: Stream) -> list[Finding]:
    s, name = stream.settings, stream.entity.name
    delivered = [b.index for b in stream.batches if b.delivered]
    findings = []
    for batch in stream.batches:
        if batch.delivered:
            continue
        before = max((i for i in delivered if i < batch.index), default=None)
        after = min((i for i in delivered if i > batch.index), default=None)
        if before is not None and after is not None:
            where = f" between {s.checkpoint_id(before)} and {s.checkpoint_id(after)}"
        elif before is not None:
            where = f" after {s.checkpoint_id(before)}"
        elif after is not None:
            where = f" before {s.checkpoint_id(after)}"
        else:
            where = ""
        findings.append(Finding("checkpoint_continuity", name, None, None, batch.checkpoint_id,
                                f"checkpoint {batch.checkpoint_id} missing{where}", ref=batch.checkpoint_id))
    return findings


def _volume(stream: Stream) -> list[Finding]:
    findings = []
    counts = [(b, len(b.rows)) for b in stream.delivered()]
    if not counts:
        return findings
    median = statistics.median(c for _, c in counts)
    for check in stream.settings.check("volume_profile"):
        factor = Decimal(str(check.get("factor", 3)))
        for batch, count in counts:
            if median > 0 and count > factor * Decimal(str(median)):
                findings.append(Finding("volume_profile", stream.entity.name, None, None, count,
                                        f"{count} records vs median {_number(median)}", ref=batch.checkpoint_id))
    return findings


def _drift(stream: Stream, checked: dict[int, _Checked]) -> list[Finding]:
    findings = []
    for check in stream.settings.check("distribution_drift"):
        path = str(check["field"])
        factor = Decimal(str(check.get("factor", 2)))
        min_values = int(check.get("min_values", 10))
        top = path.split(".")[0]
        means = []
        for batch in stream.delivered():
            values = []
            for row in batch.rows:
                state = checked.get(id(row))
                if state is None or state.duplicate or not state.expected_version or state.bad is None or top in state.bad:
                    continue
                number = to_decimal(value_at(row, path))
                if number is not None and not isinstance(value_at(row, path), bool):
                    values.append(number)
            if len(values) >= min_values:
                means.append((batch, sum(values) / len(values)))
        if len(means) < 2:
            continue
        median = statistics.median(m for _, m in means)
        for batch, mean in means:
            if median > 0 and (mean > factor * median or mean * factor < median):
                findings.append(Finding("distribution_drift", stream.entity.name, None, path, round(mean, 2),
                                        f"batch mean {mean:.1f} vs median of batch means {median:.1f}",
                                        ref=batch.checkpoint_id))
    return findings


def _gaps(stream: Stream, checked: dict[int, _Checked]) -> list[Finding]:
    s, spec = stream.settings, stream.entity.stream
    time_field = spec.event_time_field
    moments = []
    for _, _, row in stream.records():
        state = checked.get(id(row))
        if state is None or state.duplicate or state.bad is None or time_field in state.bad:
            continue
        moment = parse_timestamp(row.get(time_field))
        if moment is not None:
            moments.append(moment)
    moments.sort()
    missing = [(s.window_start(b.index), s.window_end(b.index)) for b in stream.batches if not b.delivered]
    findings = []
    for check in s.check("timestamp_continuity"):
        longest = dt.timedelta(minutes=float(check.get("max_gap_minutes", 30)))
        for before, after in zip(moments, moments[1:]):
            if after - before > longest and not any(start < after and end > before for start, end in missing):
                n = s.batch_at(after)
                ref = s.checkpoint_id(n) if 0 <= n < s.batches else None
                findings.append(Finding("timestamp_continuity", stream.entity.name, None, time_field, None,
                                        f"no events between {before.strftime(TIMESTAMP)} and {after.strftime(TIMESTAMP)}",
                                        ref=ref))
    return findings


# ---- against the generation config (the valid stream) ----------------------------------------

def pipeline_config_findings(stream: Stream, config) -> list[Finding]:
    s, entity = stream.settings, stream.entity
    spec, name = entity.stream, entity.name
    places = [position(batch, line) for batch, line, _ in stream.records()]
    findings = [dataclasses.replace(f, position=places[f.position - 1]) if isinstance(f.position, int) else f
                for f in config_findings(stream.dataset(), config)]
    findings += exact_count_findings(stream, config)
    low, high = float(s.delay.get("min", 0)), float(s.delay.get("max", 0))
    size = s.events_per_batch
    for batch in stream.batches:
        if not batch.delivered:
            findings.append(Finding("config:pipeline", name, None, None, batch.checkpoint_id, "batch not delivered",
                                    ref=batch.checkpoint_id))
            continue
        count = len(batch.rows)
        if (count != size) if isinstance(size, int) else not int(size["min"]) <= count <= int(size["max"]):
            findings.append(Finding("config:pipeline", name, None, None, count, f"{count} events; the config asks for {size}",
                                    ref=batch.checkpoint_id))
        first, last = s.events_in(batch.index)
        for line, row in enumerate(batch.rows, start=1):
            where = position(batch, line)
            event = parse_timestamp(row.get(spec.event_time_field))
            ingest = parse_timestamp(row.get(spec.ingest_time_field)) if spec.ingest_time_field else None
            if event is None or not first <= event < last:
                findings.append(Finding("config:pipeline", name, where, spec.event_time_field, row.get(spec.event_time_field),
                                        f"outside the batch's event window {first.strftime(TIMESTAMP)}..{last.strftime(TIMESTAMP)}"))
            elif ingest is not None and not low <= (ingest - event).total_seconds() <= high:
                findings.append(Finding("config:pipeline", name, where, spec.ingest_time_field, row.get(spec.ingest_time_field),
                                        f"ingest delay {(ingest - event).total_seconds():g} s, outside {low:g}..{high:g} s"))
            if spec.checkpoint_field and row.get(spec.checkpoint_field) != batch.checkpoint_id:
                findings.append(Finding("config:pipeline", name, where, spec.checkpoint_field, row.get(spec.checkpoint_field),
                                        f"in batch {batch.checkpoint_id}"))
    return findings


def exact_count_findings(stream: Stream, config) -> list[Finding]:
    """Each weighted field (or array length, "tags.count") holds exactly its share of the events:
    rows x weight / total, largest remainder (distributions.exact_counts)."""
    entity = stream.entity
    rows = [row for _, _, row in stream.records()]
    findings = []
    for key, spec in config.distributions.items():
        if not isinstance(spec, dict) or spec.get("type") != "weighted":
            continue
        path = key[len(entity.name) + 1:] if key.startswith(entity.name + ".") else key
        counting = path.endswith(".count")
        target = path[:-6] if counting else path
        leaf = field_at(entity, target)
        if leaf is None or (counting and leaf.type != "array"):
            continue
        values = [value_at(row, target) for row in rows]
        got = Counter(str(len(v)) if counting and isinstance(v, list) else _weight_key(v) for v in values)
        for value, wanted in exact_counts(spec["weights"], len(rows)):
            if got.get(str(value), 0) != wanted:
                findings.append(Finding("config:distribution", entity.name, None, path, got.get(str(value), 0),
                                        f"{got.get(str(value), 0)} events with {value!r}; the exact share of "
                                        f"{len(rows)} is {wanted}"))
    return findings


# ---- helpers ---------------------------------------------------------------------------------

def _hashable(value: Any) -> Any:
    return json.dumps(json_ready(value), sort_keys=True) if isinstance(value, (list, dict)) else value


def _weight_key(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _minutes(delta: dt.timedelta) -> str:
    return _number(round(delta.total_seconds() / 60, 1))


def _number(value: Any) -> str:
    """43 for 43.0, 42.5 for 42.5."""
    number = float(value)
    return str(int(number)) if number == int(number) else f"{number:g}"


__all__ = ["batch_findings", "exact_count_findings", "late_problem", "pipeline_config_findings", "record_findings",
           "validate_stream"]
