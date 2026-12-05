"""An event stream (pipeline mode): the rows of one entity, delivered in hourly (or other) batches.

    StreamSettings   the config's "pipeline" section: start, batches, batch size, lateness,
                     checkpoint numbering, file layout, and the stream checks' thresholds
    Batch            one batch: its checkpoint id, its time window, its file and its rows
                     (in arrival order), and whether it was delivered at all
    Stream           the schema, the batches, and the schema of every version a record may carry
    read_stream()    a written stream read back from its files and its checkpoint log

The organisers' conventions (How_To_Use_Data.md, Part C, "Pipeline conventions"):
batch n is the window starting at start + n x batch_minutes; its checkpoint id is CP- and
checkpoint_start + n in six digits; its rows go to <stream>/ingest_date=YYYY-MM-DD/hour=HH/
part-00000.jsonl in arrival (ingest_time) order; _checkpoints.jsonl has one line per delivered
batch, so a missing batch has no file and no log line.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

from ..canonical import CanonicalSchema, Entity, FieldSpec
from .model import Dataset, Row
from .readers import _record
from .values import parse_timestamp

TIMESTAMP = "%Y-%m-%dT%H:%M:%SZ"
DEFAULT_PARTITIONING = "ingest_date=YYYY-MM-DD/hour=HH/part-00000.jsonl"
DELAY_KEY = "ingest_delay_seconds"                # ingest time - event time, a distribution in seconds
DEFAULT_DELAY = {"type": "uniform", "min": 1, "max": 60}
DEFAULT_CHECKS = {
    "volume_profile": {"factor": 3},
    "distribution_drift": {"factor": 2, "min_values": 10},
    "timestamp_continuity": {"max_gap_minutes": 30},
}
SETTING_KEYS = {"stream", "start", "batches", "batch_minutes", "events_per_batch", "events_minute_window",
                "allowed_lateness_minutes", "checkpoint_start", "partitioning", "checkpoint_log"}


class StreamError(ValueError):
    """The pipeline settings are missing something or contradict the schema."""


@dataclass
class StreamSettings:
    stream: str                                   # the entity whose records are the events
    start: dt.datetime                            # start of batch 0 (UTC)
    batches: int
    batch_minutes: int = 60
    events_per_batch: Any = 40                    # a number, or {"min": 36, "max": 44}
    window: tuple[float, float] = (0, 60)         # minutes into each batch in which events happen
    allowed_lateness_minutes: float = 60
    checkpoint_start: int = 1
    checkpoint_prefix: str = "CP-"
    checkpoint_digits: int = 6
    partitioning: str = DEFAULT_PARTITIONING
    checkpoint_log: str = "_checkpoints.jsonl"
    groups: dict[str, int] = field(default_factory=dict)              # "shipments": 60
    checks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)   # check name -> its settings
    delay: dict[str, Any] = field(default_factory=lambda: dict(DEFAULT_DELAY))   # ingest_delay_seconds

    @classmethod
    def from_config(cls, raw: dict[str, Any], schema: CanonicalSchema) -> StreamSettings:
        """Read the config's "pipeline" section (and "anomaly_checks") for this schema."""
        p = raw.get("pipeline") or {}
        if not isinstance(p, dict):
            raise StreamError("pipeline must be an object")
        streaming = [e for e in schema.entities if e.stream is not None]
        name = p.get("stream") or (streaming[0].name if len(streaming) == 1 else None)
        if name is None:
            raise StreamError("pipeline.stream must name the entity whose records are the events")
        try:
            entity = schema.entity(name)
        except KeyError:
            raise StreamError(f"pipeline.stream: no entity {name!r} in schema {schema.schema_id}") from None
        spec = entity.stream
        if spec is None or not spec.event_time_field:
            raise StreamError(f"{name} has no stream section with an event_time_field in the schema")
        start = parse_timestamp(str(p.get("start", "")))
        if start is None:
            raise StreamError(f"pipeline.start must be a UTC timestamp like 2026-11-24T00:00:00Z, not {p.get('start')!r}")
        batches, minutes = p.get("batches"), p.get("batch_minutes", 60)
        if not isinstance(batches, int) or batches < 1 or not isinstance(minutes, int) or minutes < 1:
            raise StreamError("pipeline.batches and pipeline.batch_minutes must be whole numbers of at least 1")
        window = tuple(p.get("events_minute_window") or (0, minutes))
        if len(window) != 2 or not 0 <= window[0] < window[1] <= minutes:
            raise StreamError(f"pipeline.events_minute_window must be [from, to] inside 0..{minutes}, not {list(window)}")
        size = p.get("events_per_batch", 40)
        if not (isinstance(size, int) and size >= 0) and not (isinstance(size, dict) and {"min", "max"} <= set(size)):
            raise StreamError("pipeline.events_per_batch must be a number, or {\"min\": .., \"max\": ..}")
        prefix, digits = _checkpoint_format(entity, spec.checkpoint_field)
        checks: dict[str, list[dict[str, Any]]] = {}
        for item in raw.get("anomaly_checks") or []:
            if isinstance(item, dict) and item.get("check"):
                checks.setdefault(item["check"], []).append({**DEFAULT_CHECKS.get(item["check"], {}), **item})
        for check, defaults in DEFAULT_CHECKS.items():
            checks.setdefault(check, [dict(defaults, check=check)])
        drift = checks["distribution_drift"]
        for item in raw.get("defects") or []:          # a distribution shift is checked even if no check names its field
            shifted = (item.get("target") or {}).get("field") if isinstance(item, dict) else None
            if shifted and item.get("defect_id") == "DISTRIBUTION_SHIFT" and shifted not in {c.get("field") for c in drift}:
                drift.append(dict(DEFAULT_CHECKS["distribution_drift"], check="distribution_drift", field=shifted))
        checks["distribution_drift"] = [c for c in drift if c.get("field")]    # a mean needs a field
        delay = dict((raw.get("distributions") or {}).get(DELAY_KEY) or p.get(DELAY_KEY) or DEFAULT_DELAY)
        if delay.get("type", "uniform") not in ("uniform", "normal", "skewed") or not {"min", "max"} <= set(delay):
            raise StreamError(f"{DELAY_KEY} must be a uniform, normal or skewed distribution with min and max seconds")
        settings = cls(
            stream=name, start=start, batches=batches, batch_minutes=minutes, events_per_batch=size,
            window=(float(window[0]), float(window[1])),
            allowed_lateness_minutes=float(p.get("allowed_lateness_minutes", 60)),
            checkpoint_start=int(p.get("checkpoint_start", 1)), checkpoint_prefix=prefix, checkpoint_digits=digits,
            partitioning=str(p.get("partitioning") or DEFAULT_PARTITIONING),
            checkpoint_log=str(p.get("checkpoint_log") or "_checkpoints.jsonl"),
            groups={k: v for k, v in p.items() if k not in SETTING_KEYS and isinstance(v, int) and not isinstance(v, bool)},
            checks=checks, delay=delay,
        )
        files = [settings.batch_file(n) for n in range(batches)]
        if len(set(files)) != len(files):
            raise StreamError(f"pipeline.partitioning {settings.partitioning!r} gives two batches the same file; "
                              "add the minutes (mm) to it")
        return settings

    # ---- batch n -------------------------------------------------------------------------
    def window_start(self, n: int) -> dt.datetime:
        return self.start + dt.timedelta(minutes=n * self.batch_minutes)

    def window_end(self, n: int) -> dt.datetime:
        return self.window_start(n + 1)

    def checkpoint_id(self, n: int) -> str:
        return f"{self.checkpoint_prefix}{self.checkpoint_start + n:0{self.checkpoint_digits}d}"

    def batch_of(self, checkpoint_id: str) -> int | None:
        """The batch number of a checkpoint id (None if it is not one of this stream's)."""
        digits = checkpoint_id[len(self.checkpoint_prefix):] if checkpoint_id.startswith(self.checkpoint_prefix) else ""
        return int(digits) - self.checkpoint_start if digits.isdigit() else None

    def batch_at(self, moment: dt.datetime) -> int:
        """The batch whose window holds this moment (may be outside 0..batches-1)."""
        return int((moment - self.start).total_seconds() // (self.batch_minutes * 60))

    def batch_file(self, n: int) -> str:
        """shipment_events/ingest_date=2026-11-24/hour=03/part-00000.jsonl: the file under the data folder."""
        t = self.window_start(n)
        path = self.partitioning
        for token, value in (("YYYY", f"{t.year:04d}"), ("MM", f"{t.month:02d}"), ("DD", f"{t.day:02d}"),
                             ("HH", f"{t.hour:02d}"), ("mm", f"{t.minute:02d}")):
            path = path.replace(token, value)
        return f"{self.stream}/{path}"

    def events_in(self, n: int) -> tuple[dt.datetime, dt.datetime]:
        """The part of batch n's window in which its events happen (events_minute_window)."""
        start = self.window_start(n)
        return start + dt.timedelta(minutes=self.window[0]), start + dt.timedelta(minutes=self.window[1])

    def check(self, name: str) -> list[dict[str, Any]]:
        return self.checks.get(name, [])


@dataclass
class Batch:
    index: int
    checkpoint_id: str
    window_start: str
    window_end: str
    file: str                                     # relative to the data folder
    rows: list[Row] = field(default_factory=list)
    delivered: bool = True

    def log_line(self, stream: str) -> dict[str, Any]:
        """Its line in the checkpoint log."""
        return {"checkpoint_id": self.checkpoint_id, "stream": stream, "window_start": self.window_start,
                "window_end": self.window_end, "record_count": len(self.rows), "file": self.file}


@dataclass
class Stream:
    schema: CanonicalSchema                       # the version consumers expect (1.0.0 in P03)
    settings: StreamSettings
    batches: list[Batch]
    versions: dict[str, CanonicalSchema] = field(default_factory=dict)   # schema_version -> schema

    @property
    def entity(self) -> Entity:
        return self.schema.entity(self.settings.stream)

    @property
    def version_field(self) -> str | None:
        return self.entity.stream.schema_version_field if self.entity.stream else None

    def delivered(self) -> list[Batch]:
        return [b for b in self.batches if b.delivered]

    def entity_for(self, row: Row) -> Entity:
        """The entity definition of the schema version the row says it follows (field order, checks)."""
        version = row.get(self.version_field) if self.version_field else None
        schema = self.versions.get(version) if isinstance(version, str) else None
        return (schema or self.schema).entity(self.settings.stream)

    def records(self) -> Iterator[tuple[Batch, int, Row]]:
        """(batch, line, row) for every delivered row, in delivery order."""
        for batch in self.delivered():
            for line, row in enumerate(batch.rows, start=1):
                yield batch, line, row

    def dataset(self) -> Dataset:
        """Every delivered row as one table (for the dataset checks)."""
        return Dataset(self.schema, {self.settings.stream: [row for _, _, row in self.records()]})

    def total(self) -> int:
        return sum(len(b.rows) for b in self.delivered())


def position(batch: Batch, line: int) -> str:
    """A row's place in the output, as the organisers' P03 ledger gives it: file:line."""
    return f"{batch.file}:{line}"


def field_at(entity: Entity, path: str) -> FieldSpec | None:
    """The field at a dotted path ("location.city"), through nested objects; None if there is none."""
    return entity.field_at(path) if entity.has_field(path) else None


def container_at(row: Row, path: str) -> tuple[dict[str, Any] | None, str]:
    """(the dict holding the value at a dotted path, the last name): (row["location"], "city")."""
    *parents, name = path.split(".")
    holder: Any = row
    for part in parents:
        holder = holder.get(part) if isinstance(holder, dict) else None
    return (holder if isinstance(holder, dict) else None), name


def value_at(row: Row, path: str) -> Any:
    holder, name = container_at(row, path)
    return holder.get(name) if holder is not None else None


def read_stream(data_dir: str | Path, schema: CanonicalSchema, settings: StreamSettings,
                versions: dict[str, CanonicalSchema] | None = None) -> Stream:
    """A written stream, read back from its checkpoint log and the batch files it names.
    Batches with no log line are not delivered (and have no rows)."""
    data_dir = Path(data_dir)
    versions = dict(versions or {})
    versions.setdefault(schema.schema_version, schema)
    log_path = data_dir / settings.checkpoint_log
    if not log_path.is_file():
        raise FileNotFoundError(f"no checkpoint log {log_path}")
    delivered: dict[int, dict[str, Any]] = {}
    for number, line in enumerate(log_path.read_text(encoding="utf-8").splitlines(), start=1):
        if line.strip():
            entry = json.loads(line)
            n = settings.batch_of(str(entry.get("checkpoint_id", "")))
            if n is None or not 0 <= n < settings.batches:
                raise ValueError(f"{log_path.name} line {number}: unknown checkpoint {entry.get('checkpoint_id')!r}")
            delivered[n] = entry
    probe = Stream(schema, settings, [], versions)
    batches = []
    for n in range(settings.batches):
        entry = delivered.get(n)
        batch = Batch(n, settings.checkpoint_id(n), settings.window_start(n).strftime(TIMESTAMP),
                      settings.window_end(n).strftime(TIMESTAMP), settings.batch_file(n), delivered=entry is not None)
        if entry is not None:
            batch.file = str(entry.get("file") or batch.file)
            text = (data_dir / batch.file).read_text(encoding="utf-8")
            for line in text.splitlines():
                if line.strip():
                    raw = json.loads(line, parse_float=Decimal)
                    batch.rows.append(_record(raw, probe.entity_for(raw).fields) if isinstance(raw, dict) else raw)
        batches.append(batch)
    return Stream(schema, settings, batches, versions)


def _checkpoint_format(entity: Entity, name: str | None) -> tuple[str, int]:
    """('CP-', 6) from the checkpoint field's pattern ^CP-[0-9]{6}$; the organisers' format otherwise."""
    from ..generator.patterns import fixed_prefix_digits      # local: generator imports dataset
    field_spec: FieldSpec | None = next((f for f in entity.fields if f.name == name), None)
    found = fixed_prefix_digits(field_spec.pattern) if field_spec is not None and field_spec.pattern else None
    return found or ("CP-", 6)
