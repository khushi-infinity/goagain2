"""Pipeline mode: a valid event stream, batch by batch (the config's "pipeline" section).

For each batch n (the window start + n x batch_minutes):
    how many events   events_per_batch: a fixed number, or {"min": .., "max": ..} drawn per batch
    event time        spread over the batch's events_minute_window: the window is cut into one slot
                      per event and each event lands at a random second of its slot, so there are
                      no long silences inside a batch
    ingest time       event time + a delay from distributions.ingest_delay_seconds (default 1..60 s)
    checkpoint id     CP- and checkpoint_start + n in six digits (the checkpoint field's pattern)
    schema version    the schema's own version
    every other field the dataset generator's values (values.py), with the config's distributions

A number in the pipeline section named after a field ("shipments": 60 for shipment_id) makes that
many values, and each event belongs to one of them at random. An integer field named sequence_no
(seq, sequence, sequence_number) then counts each one's events 1, 2, 3 in event-time order.

Weighted fields get exact counts over the whole stream: rows x weight / total, largest remainder
(a tie goes to the value listed first), dealt over the events in a seeded order. So 480 events
weighted IN_TRANSIT 45 hold exactly 216 of them; "tags.count" does the same for array lengths.
Rows in a batch are in arrival (ingest time) order.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from ..canonical import CanonicalSchema, Entity, FieldSpec
from ..dataset.model import Row
from ..dataset.stream import TIMESTAMP, Batch, Stream, StreamError, StreamSettings, field_at
from ..dataset.values import parse_timestamp
from . import distributions as dist
from .config import ConfigError, GenerationConfig
from .randomness import Streams
from .rules import apply_row_rules
from .values import ValueMaker

_SEQUENCE = re.compile(r"seq(uence)?(_no|_num|_number)?")
UNIQUE_ATTEMPTS = 200


class EventMaker:
    """Makes valid events for the stream entity; used for the stream and for step 4's extra events."""

    def __init__(self, schema: CanonicalSchema, config: GenerationConfig, settings: StreamSettings,
                 streams: Streams) -> None:
        self.schema = schema
        self.config = config
        self.settings = settings
        self.streams = streams
        self.entity: Entity = schema.entity(settings.stream)
        self.spec = self.entity.stream
        self.values = ValueMaker(config, streams)
        self.rules = [r for r in schema.rules if r.entity == self.entity.name and r.type != "derived_sum"]
        self.group_field, self.group_count = group_field(self.entity, settings)
        self.sequence_field = sequence_field(self.entity, self.group_field, self.spec)
        self.special = {n for n in (self.spec.event_time_field, self.spec.ingest_time_field, self.spec.checkpoint_field,
                                    self.spec.schema_version_field) if n}
        self.delay = settings.delay

    # ---- exact weighted counts -------------------------------------------------------------
    def deal(self, rows: int, first_index: int = 0) -> None:
        """Exact counts for every weighted field over `rows` events, numbered from first_index."""
        self.values.dealt = {}
        for key, spec in self.config.distributions.items():
            if not isinstance(spec, dict) or spec.get("type") != "weighted":
                continue
            path = key[len(self.entity.name) + 1:] if key.startswith(self.entity.name + ".") else key
            target = path[:-6] if path.endswith(".count") else path
            leaf = field_at(self.entity, target)
            if leaf is None or (path.endswith(".count") and leaf.type != "array"):
                continue                                   # not a field of the stream (e.g. a pipeline setting)
            if "" in spec["weights"] and leaf.required and not path.endswith(".count"):
                raise ConfigError(f"{key}: {target} is required, so it cannot be weighted to be empty ('')")
            try:
                values = dist.deal(spec["weights"], rows, self.streams.get(self.entity.name, path, "#deal"))
            except ValueError as exc:
                raise ConfigError(f"{key}: {exc}") from None
            self.values.dealt[path] = {first_index + i: v for i, v in enumerate(values)}

    # ---- groups (shipments) ---------------------------------------------------------------
    def make_groups(self) -> list[Any]:
        if self.group_field is None:
            return []
        seen, values = set(), []
        for i in range(self.group_count):
            for _ in range(UNIQUE_ATTEMPTS):
                value = self.values.value(self.entity.name, self.group_field, {}, i, allow_null=False)
                if value not in seen:
                    break
            else:
                raise ConfigError(f"pipeline: couldn't make {self.group_count} different {self.group_field.name} values")
            seen.add(value)
            values.append(value)
        return values

    def pick_group(self, groups: list[Any], counts: dict[Any, int]) -> Any:
        """A group at random, among those whose sequence numbers still fit the field's max."""
        limit = int(self.sequence_field.max) if self.sequence_field is not None and self.sequence_field.max is not None else None
        open_groups = [g for g in groups if limit is None or counts.get(g, 0) < limit]
        if not open_groups:
            raise StreamError(f"more events than {len(groups)} {self.group_field.name} values x {limit} "
                              f"{self.sequence_field.name} values; raise the number in the pipeline section")
        group = self.streams.get(self.entity.name, "#group").choice(open_groups)
        counts[group] = counts.get(group, 0) + 1
        return group

    # ---- events ----------------------------------------------------------------------------
    def event_times(self, n: int, count: int, start: dt.datetime | None = None,
                    end: dt.datetime | None = None) -> list[dt.datetime]:
        """`count` moments spread over batch n's event window (or start..end): one per slot."""
        first, last = self.settings.events_in(n)
        first, last = start or first, end or last
        span = int((last - first).total_seconds())
        rng = self.streams.get(self.entity.name, "#event_time", n)
        return [first + dt.timedelta(seconds=min(span - 1, int((k + rng.random()) * span / count)))
                for k in range(count)]

    def delay_seconds(self, n: int) -> int:
        rng = self.streams.get(self.entity.name, "#ingest_delay")
        low, high = int(self.delay.get("min", 1)), int(self.delay.get("max", 60))
        kind = self.delay.get("type", "uniform")
        if kind == "normal":
            return int(round(dist.normal(rng, float(self.delay["mean"]), float(self.delay["stddev"]), low, high)))
        if kind == "skewed":
            return dist.skewed(rng, low, high, float(self.delay.get("decay", 0.5)))
        return rng.randint(low, high)

    def event(self, n: int, moment: dt.datetime, index: int, group: Any, keys: set) -> Row:
        """One valid event of batch n that happened at `moment`."""
        name, spec = self.entity.name, self.spec
        row: Row = {}
        for f in self.entity.fields:
            if f.name == spec.event_time_field:
                row[f.name] = moment.strftime(TIMESTAMP)
            elif f.name == spec.ingest_time_field:
                row[f.name] = (moment + dt.timedelta(seconds=self.delay_seconds(n))).strftime(TIMESTAMP)
            elif f.name == spec.checkpoint_field:
                row[f.name] = self.settings.checkpoint_id(n)
            elif f.name == spec.schema_version_field:
                row[f.name] = self.values.typed_value(f, self.schema.schema_version)
            elif self.group_field is not None and f.name == self.group_field.name:
                row[f.name] = group
            elif self.sequence_field is not None and f.name == self.sequence_field.name:
                row[f.name] = 1                            # numbered once every event exists
            elif f.name == spec.event_key:
                row[f.name] = self._unique_key(f, row, index, keys)
            else:
                row[f.name] = self.values.value(name, f, row, index)
        apply_row_rules(row, self.entity, self.rules, self.streams.get(name, "#rules"),
                        lambda f, r, i=index: self.values.value(name, f, r, i, allow_null=False))
        return row

    def batch_events(self, n: int, count: int, first_index: int, groups: list[Any], group_counts: dict,
                     keys: set, start: dt.datetime | None = None, end: dt.datetime | None = None) -> list[Row]:
        rows = []
        for k, moment in enumerate(self.event_times(n, count, start, end)):
            group = self.pick_group(groups, group_counts) if groups else None
            rows.append(self.event(n, moment, first_index + k, group, keys))
        return rows

    def _unique_key(self, f: FieldSpec, row: Row, index: int, keys: set) -> Any:
        for _ in range(UNIQUE_ATTEMPTS):
            value = self.values.value(self.entity.name, f, row, index, allow_null=False)
            if value not in keys:
                keys.add(value)
                return value
        raise StreamError(f"{self.entity.name}.{f.name}: couldn't find {len(keys) + 1} different event keys")

    def arrival_order(self, rows: list[Row]) -> list[Row]:
        """Rows sorted by ingest time (a row whose ingest time can't be read keeps its place)."""
        name = self.spec.ingest_time_field
        if not name:
            return rows
        keyed, last = [], None
        for i, row in enumerate(rows):
            moment = parse_timestamp(row.get(name))
            last = moment or last
            keyed.append(((moment or last or dt.datetime.min.replace(tzinfo=dt.timezone.utc)), i, row))
        return [row for _, _, row in sorted(keyed, key=lambda item: (item[0], item[1]))]

    def number_sequences(self, batches: list[Batch]) -> None:
        """sequence_no = 1, 2, 3 ... per group in event-time order, over every batch (delivered or not)."""
        if self.group_field is None or self.sequence_field is None:
            return
        time_field = self.spec.event_time_field
        per_group: dict[Any, list] = {}
        for batch in batches:
            for position, row in enumerate(batch.rows):
                moment = parse_timestamp(row.get(time_field))
                if row.get(self.group_field.name) is not None and moment is not None:
                    per_group.setdefault(row[self.group_field.name], []).append((moment, batch.index, position, row))
        for events in per_group.values():
            for number, (*_, row) in enumerate(sorted(events, key=lambda e: e[:3]), start=1):
                row[self.sequence_field.name] = number


def generate_stream(schema: CanonicalSchema, config: GenerationConfig, settings: StreamSettings | None = None) -> Stream:
    """The valid stream: every batch delivered, at its configured size, window and distributions."""
    settings = settings or StreamSettings.from_config(config.raw, schema)
    maker = EventMaker(schema, config, settings, Streams(config.seed))
    sizes = [batch_size(settings, n, maker.streams) for n in range(settings.batches)]
    maker.deal(sum(sizes))
    groups, group_counts, keys = maker.make_groups(), {}, set()
    batches, index = [], 0
    for n, size in enumerate(sizes):
        rows = maker.batch_events(n, size, index, groups, group_counts, keys)
        index += size
        batches.append(Batch(n, settings.checkpoint_id(n), settings.window_start(n).strftime(TIMESTAMP),
                             settings.window_end(n).strftime(TIMESTAMP), settings.batch_file(n), maker.arrival_order(rows)))
    maker.number_sequences(batches)
    return Stream(schema, settings, batches, {schema.schema_version: schema})


def batch_size(settings: StreamSettings, n: int, streams: Streams) -> int:
    size = settings.events_per_batch
    if isinstance(size, int):
        return size
    return streams.get(settings.stream, "#batch_size").randint(int(size["min"]), int(size["max"]))


def group_field(entity: Entity, settings: StreamSettings) -> tuple[FieldSpec | None, int]:
    """("shipments": 60) -> (the shipment_id field, 60): a pipeline number named after a field."""
    names = {f.name: f for f in entity.fields}
    for key, count in settings.groups.items():
        singular = key[:-3] + "y" if key.endswith("ies") else key[:-1] if key.endswith("s") else key
        for candidate in (f"{singular}_id", f"{singular}_key", f"{singular}_no", singular, f"{key}_id"):
            if candidate in names and names[candidate].type not in ("array", "object"):
                if count < 1:
                    raise StreamError(f"pipeline.{key} must be at least 1")
                return names[candidate], count
    return None, 0


def sequence_field(entity: Entity, group: FieldSpec | None, spec) -> FieldSpec | None:
    if group is None:
        return None
    taken = {group.name, spec.event_key, spec.event_time_field, spec.ingest_time_field}
    return next((f for f in entity.fields if f.type == "integer" and f.name not in taken
                 and _SEQUENCE.fullmatch(f.name.lower())), None)


