"""Step 4 for an event stream (pipeline mode): the config's stream defects, batch by batch.

A rule names its batches in target (the organisers' P03):
    {"batch": 5}                     MISSING_BATCH, VOLUME_SPIKE, TIMESTAMP_GAP, DISTRIBUTION_SHIFT
                                     ("batches": [..] for several)
    {"from_batch": 10}               SCHEMA_DRIFT: every event of batch 10 and after, rewritten in the
                                     version of params.to_schema
    {"from_batches": [0, 1, 2], "to_batch": 4}
                                     DUPLICATE_RECORD: events of those batches re-delivered in batch 4
                                     (a copy with a new ingest time and checkpoint id);
                                     LATE_OR_OUT_OF_ORDER_EVENT: events moved to batch 4, so they
                                     arrive later than the allowed lateness
    {"field": "event_type", "batches": [0, 1, 2]}
                                     a field defect on events of those batches (a dotted path reaches
                                     into an object: "location.city")
    {"rule": "R01", "batches": [..]} INCONSISTENT_FIELD_COMBINATION
Batch defects take their batches; the others take count events (or percentage of the events in
their batches). The profile's percentages are reported, not applied: in pipeline mode the config's
counts and batch targets say what to change.

Order of work:
    1. anomalies   volume spike (multiplier x the batch's events, the extra ones with exact weighted
                   counts), timestamp gap (the batch's events moved after its first gap_minutes),
                   distribution shift (the field drawn from params' distribution); row anomalies
                   and boundary values
    2. renumber    sequence numbers per group in event-time order (spike events included)
    3. bad         missing batch (no file, no checkpoint line), the drift batches set aside,
                   re-delivered duplicates, late events, field and rule defects, and last the drift
                   batches rewritten in the new schema version
    4. arrival     every batch in ingest-time order; ledger positions become file:line

One change per event. A changed event is checked as in dataset mode: a bad change must cause
exactly its check, a valid one none. Batch-level ledger entries have no position; their
record_ref is the checkpoint id the validator's batch finding names.
"""
from __future__ import annotations

import copy
import dataclasses
import datetime as dt
import math
import random
import re
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from ..canonical import CanonicalSchema, Relationship, Rule
from ..dataset.model import Row
from ..dataset.stream import TIMESTAMP, Batch, Stream, container_at, field_at, position
from ..dataset.values import parse_timestamp, to_decimal
from ..generator.config import GenerationConfig
from ..generator.randomness import Streams
from ..generator.stream import EventMaker
from ..profiles import Profile
from ..validator.field_checks import check_value
from ..validator.stream_checks import late_problem
from .catalog import CATALOG, fits
from .ledger import LedgerEntry, text
from .mutator import AllocationLine, MutationResult
from .operations import OPERATIONS
from .plan import PlanError, round_half_up
from .verify import row_problems

BATCH_DEFECTS = ("MISSING_BATCH", "VOLUME_SPIKE", "TIMESTAMP_GAP", "DISTRIBUTION_SHIFT", "SCHEMA_DRIFT")
BAD_ORDER = {"MISSING_BATCH": 0, "SCHEMA_DRIFT": 1, "DUPLICATE_RECORD": 2, "DUPLICATE_KEY": 2,
             "LATE_OR_OUT_OF_ORDER_EVENT": 3}
NEEDS_TABLES = ("BROKEN_FOREIGN_KEY", "ORPHAN_RECORD")
_RENAMED = re.compile(r"(\w+)\s+(?:renamed\s+to|->)\s+(\w+)")
_UNITS = {                                  # unit suffix of a field name -> (quantity, size in the base unit)
    "kg": ("mass", Decimal(1000)), "g": ("mass", Decimal(1)), "grams": ("mass", Decimal(1)),
    "mg": ("mass", Decimal("0.001")), "km": ("length", Decimal(1000)), "m": ("length", Decimal(1)),
    "cm": ("length", Decimal("0.01")), "mm": ("length", Decimal("0.001")), "s": ("time", Decimal(1)),
    "seconds": ("time", Decimal(1)), "ms": ("time", Decimal("0.001")), "minutes": ("time", Decimal(60)),
    "hours": ("time", Decimal(3600)),
}


@dataclass
class StreamRule:
    rule_id: str
    defect_id: str
    case_class: str
    entity: str
    target: dict[str, Any]
    params: dict[str, Any]
    field: str | None = None                # a dotted path
    schema_rule: str | None = None
    count: int | None = None
    percentage: float | None = None
    relationship: str | None = None         # (read by the operations; a stream has none)


@dataclass
class StreamMutationResult(MutationResult):
    stream: Stream | None = None            # the changed stream: batches, files, versions


def mutate_stream(stream: Stream, config: GenerationConfig, profile: Profile,
                  schemas: dict[str, CanonicalSchema] | None = None) -> StreamMutationResult:
    """schemas: each SCHEMA_DRIFT rule's params.to_schema, read (the pipeline finds the files)."""
    return StreamMutator(stream, config, profile, schemas).run()


# ---- the config's rules ----------------------------------------------------------------------

def read_stream_rules(stream: Stream, raw: dict[str, Any]) -> list[StreamRule]:
    items = [(item, item.get("defect_id")) for item in raw.get("defects") or [] if isinstance(item, dict)]
    items += [(item, "BOUNDARY_VALUE") for item in raw.get("boundary_cases") or [] if isinstance(item, dict)]
    return [_stream_rule(stream, item, defect_id) for item, defect_id in items]


def _stream_rule(stream: Stream, item: dict[str, Any], defect_id: str | None) -> StreamRule:
    rule_id = str(item.get("id") or defect_id)
    kind = CATALOG.get(defect_id or "")
    if kind is None:
        raise PlanError(f"{rule_id}: unknown defect_id {defect_id!r}")
    if defect_id in NEEDS_TABLES:
        raise PlanError(f"{rule_id}: {defect_id} breaks a link between tables; an event stream is one entity")
    name = stream.settings.stream
    target = dict(item.get("target") or {})
    if target.get("entity") not in (None, name):
        raise PlanError(f"{rule_id}: pipeline mode changes the stream {name}, not {target['entity']!r}")
    if "record_positions" in item:
        raise PlanError(f"{rule_id}: record_positions don't apply to a stream; name batches in target")
    for key in ("batch", "from_batch", "to_batch", "batches", "from_batches"):
        if key in target:
            numbers = target[key] if isinstance(target[key], list) else [target[key]]
            if not numbers or not all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n < stream.settings.batches
                                      for n in numbers):
                raise PlanError(f"{rule_id}: target.{key} must name batches 0..{stream.settings.batches - 1}")
    params = dict(item.get("params") or {})
    path = target.get("field")
    entity = stream.entity
    if path and field_at(entity, path) is None:
        raise PlanError(f"{rule_id}: {name} has no field {path!r}")
    schema_rule = target.get("rule") or params.get("rule")
    if kind.targets == "rule" and schema_rule not in {r.rule_id for r in stream.schema.rules}:
        raise PlanError(f"{rule_id}: unknown rule {schema_rule!r}")
    if defect_id in BATCH_DEFECTS:
        keys = ("from_batch", "batch", "batches") if defect_id == "SCHEMA_DRIFT" else ("batch", "batches")
        if not any(k in target for k in keys):
            raise PlanError(f"{rule_id}: {defect_id} needs target.{' or target.'.join(keys)}")
    elif item.get("count") is None and item.get("percentage") is None:
        raise PlanError(f"{rule_id}: give a count (or a percentage of the target batches' events) in pipeline mode")
    if defect_id == "DISTRIBUTION_SHIFT":
        leaf = field_at(entity, path) if path else None
        if leaf is None or leaf.type not in ("integer", "decimal"):
            raise PlanError(f"{rule_id}: DISTRIBUTION_SHIFT needs target.field, a number field")
        shift_spec(rule_id, params)
    if defect_id == "VOLUME_SPIKE" and not _number(params.get("multiplier", 4)) > 1:
        raise PlanError(f"{rule_id}: params.multiplier must be a number above 1")
    if defect_id == "SCHEMA_DRIFT":
        if not params.get("to_schema"):
            raise PlanError(f"{rule_id}: SCHEMA_DRIFT needs params.to_schema, the new version's schema file")
        if not (entity.stream and entity.stream.schema_version_field):
            raise PlanError(f"{rule_id}: SCHEMA_DRIFT needs a schema_version_field in the stream section")
    return StreamRule(rule_id, defect_id, kind.case_class, name, target, params, path, schema_rule,
                      item.get("count"), item.get("percentage"))


def shift_spec(rule_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """The distribution a DISTRIBUTION_SHIFT draws from: normal (mean, stddev) or uniform (min, max)."""
    if params.get("mean") is not None:
        mean = _number(params["mean"])
        return {"type": "normal", "mean": mean, "stddev": _number(params.get("stddev", abs(mean) / 10 or 1))}
    if params.get("min") is not None and params.get("max") is not None:
        return {"type": "uniform", "min": _number(params["min"]), "max": _number(params["max"])}
    raise PlanError(f"{rule_id}: DISTRIBUTION_SHIFT needs params.mean (and stddev), or params.min and max")


# ---- applying them ---------------------------------------------------------------------------

class StreamMutator:
    def __init__(self, stream: Stream, config: GenerationConfig, profile: Profile,
                 schemas: dict[str, CanonicalSchema] | None = None) -> None:
        batches = [dataclasses.replace(b, rows=copy.deepcopy(b.rows)) for b in stream.batches]
        self.stream = Stream(stream.schema, stream.settings, batches, dict(stream.versions))
        self.schema: CanonicalSchema = stream.schema
        self.settings = stream.settings
        self.entity = stream.entity
        self.spec = self.entity.stream
        self.config = config
        self.profile = profile
        self.schemas = dict(schemas or {})
        self.streams = Streams(f"{config.seed}|mutation")
        self.maker = EventMaker(self.schema, config, self.settings, self.streams)
        self.values = self.maker.values                 # the operations make values with it
        self.used: set[int] = set()                     # events already changed (one change per event)
        self.lost: list[Row] = []                       # events of missing batches (kept, so their ids stay unique)
        self.entries: dict[str, list[LedgerEntry]] = {}
        self.lines: dict[str, AllocationLine] = {}
        self.drift: list[tuple[StreamRule, CanonicalSchema, list[Row], int]] = []
        self.next_index = sum(len(b.rows) for b in batches)
        names = [self.spec.event_key, self.spec.event_time_field, self.spec.ingest_time_field,
                 self.spec.checkpoint_field, self.spec.schema_version_field]
        names += [f.name for f in (self.maker.group_field, self.maker.sequence_field) if f is not None]
        self.specials = {n for n in names if n}           # fields only the stream defects touch

    def run(self) -> StreamMutationResult:
        rules = read_stream_rules(self.stream, self.config.raw)
        order = {r.rule_id: i for i, r in enumerate(rules)}
        for rule in (r for r in rules if r.case_class != "bad"):
            self._apply(rule)
        self.maker.number_sequences(self.stream.batches)
        for rule in sorted((r for r in rules if r.case_class == "bad"),
                           key=lambda r: (BAD_ORDER.get(r.defect_id, 4), order[r.rule_id])):
            self._apply(rule)
        self._rewrite_drift()
        for batch in self.stream.batches:
            batch.rows = self.maker.arrival_order(batch.rows)
        ledger = self._ledger(rules)
        allocation = [self.lines[r.rule_id] for r in rules if r.rule_id in self.lines]
        return StreamMutationResult(self.stream.dataset(), ledger, allocation, [], [], stream=self.stream)

    def _apply(self, rule: StreamRule) -> None:
        handler = {
            "MISSING_BATCH": self._missing_batch, "VOLUME_SPIKE": self._spike, "TIMESTAMP_GAP": self._gap,
            "DISTRIBUTION_SHIFT": self._shift, "SCHEMA_DRIFT": self._set_drift_aside,
            "DUPLICATE_RECORD": self._duplicates, "DUPLICATE_KEY": self._duplicates,
            "LATE_OR_OUT_OF_ORDER_EVENT": self._late,
        }.get(rule.defect_id, self._row_defect)
        handler(rule)

    # ---- batch anomalies -------------------------------------------------------------------
    def _spike(self, rule: StreamRule) -> None:
        multiplier = _number(rule.params.get("multiplier", 4))
        targets = self._batches(rule, "batch", "batches")
        for batch in targets:
            extra = round_half_up(len(batch.rows) * (multiplier - 1))
            batch.rows += self._new_events(batch.index, extra)
            self._batch_entry(rule, batch, note=f"x{_plain(multiplier)} normal volume; {len(batch.rows)} events in batch")
        self._line(rule, len(targets), len(targets))

    def _gap(self, rule: StreamRule) -> None:
        minutes = _number(rule.params.get("gap_minutes", 40))
        targets, applied = self._batches(rule, "batch", "batches"), 0
        event_name, ingest_name = self.spec.event_time_field, self.spec.ingest_time_field
        for batch in targets:
            start = self.settings.window_start(batch.index) + dt.timedelta(minutes=float(minutes))
            _, last = self.settings.events_in(batch.index)
            if start >= last or not batch.rows:
                continue
            rows = sorted(batch.rows, key=lambda r: parse_timestamp(r.get(event_name)) or start)
            for row, moment in zip(rows, self.maker.event_times(batch.index, len(rows), start, last)):
                before, ingest = parse_timestamp(row.get(event_name)), parse_timestamp(row.get(ingest_name))
                row[event_name] = moment.strftime(TIMESTAMP)
                if ingest_name and before is not None and ingest is not None:
                    row[ingest_name] = (moment + (ingest - before)).strftime(TIMESTAMP)   # same delay as before
            self.used.update(map(id, rows))
            self._batch_entry(rule, batch, note=f"no events in the first {_plain(minutes)} minutes of the batch; "
                                                f"{len(batch.rows)} events in batch")
            applied += 1
        self._line(rule, len(targets), applied, "" if applied == len(targets)
                   else "gap_minutes leaves no room in the batch's event window")

    def _shift(self, rule: StreamRule) -> None:
        path = rule.field or ""
        leaf = field_at(self.entity, path)
        spec = shift_spec(rule.rule_id, rule.params)
        rng = self.streams.get("#rule", rule.rule_id)
        targets = self._batches(rule, "batch", "batches")
        for batch in targets:
            for i, row in enumerate(batch.rows):
                holder, name = container_at(row, path)
                if holder is not None and holder.get(name) is not None:
                    holder[name] = self.values.with_spec(self.entity.name, leaf, row, i, spec, rng, path=path)
            self.used.update(map(id, batch.rows))
            self._batch_entry(rule, batch, field=path,
                              note=f"{path} drawn from {_describe(spec)}; {len(batch.rows)} events in batch")
        self._line(rule, len(targets), len(targets))

    def _new_events(self, n: int, count: int) -> list[Row]:
        """`count` more valid events in batch n: new keys, the stream's own groups, exact weighted counts."""
        rows = [r for b in self.stream.batches for r in b.rows]
        keys = {r.get(self.spec.event_key) for r in rows} if self.spec.event_key else set()
        groups: list[Any] = []
        counts: dict[Any, int] = {}
        if self.maker.group_field is not None:
            seen = [r[self.maker.group_field.name] for r in rows if r.get(self.maker.group_field.name) is not None]
            groups, counts = list(dict.fromkeys(seen)), dict(Counter(seen))
        first = self.next_index
        self.maker.deal(count, first)
        self.next_index += count
        return self.maker.batch_events(n, count, first, groups, counts, keys)

    # ---- bad: batches ----------------------------------------------------------------------
    def _missing_batch(self, rule: StreamRule) -> None:
        targets, applied = self._batches(rule, "batch", "batches"), 0
        for batch in targets:
            if not batch.delivered:
                continue
            lost = len(batch.rows)
            self.lost += batch.rows
            batch.rows, batch.delivered = [], False
            self._batch_entry(rule, batch, note=f"batch {batch.index} ({batch.window_start} to {batch.window_end}) "
                                                f"not delivered; {lost} events lost")
            applied += 1
        self._line(rule, len(targets), applied)

    def _set_drift_aside(self, rule: StreamRule) -> None:
        """The drift batches' events are kept from the other defects, and rewritten at the end."""
        target = self.schemas.get(str(rule.params["to_schema"]))
        if target is None:
            raise PlanError(f"{rule.rule_id}: the schema {rule.params['to_schema']!r} was not read")
        if target.schema_version == self.schema.schema_version:
            raise PlanError(f"{rule.rule_id}: {rule.params['to_schema']} has the stream's own version "
                            f"{target.schema_version}; drift needs another")
        try:
            target.entity(self.entity.name)
        except KeyError:
            raise PlanError(f"{rule.rule_id}: {rule.params['to_schema']} has no entity {self.entity.name}") from None
        if "from_batch" in rule.target:
            batches = self.stream.batches[rule.target["from_batch"]:]
        else:
            batches = self._batches(rule, "batch", "batches")
        rows = [r for b in batches if b.delivered for r in b.rows]
        free = [r for r in rows if self._free(r)]
        self.used.update(map(id, free))
        self.drift.append((rule, target, free, len(rows)))
        self.stream.versions[target.schema_version] = target

    def _rewrite_drift(self) -> None:
        version_field = self.spec.schema_version_field or ""
        for rule, target, rows, requested in self.drift:
            entity = target.entity(self.entity.name)
            old = [f.name for f in self.entity.fields]
            new = [f.name for f in entity.fields]
            renamed = {a: b for a, b in _renames(rule.params.get("changes")).items() if a in old and b in new and a not in new}
            added = [n for n in new if n not in old and n not in renamed.values()]
            removed = [n for n in old if n not in new and n not in renamed]
            note = "; ".join([f"{a} -> {b}" for a, b in renamed.items()] + [f"{n} added" for n in added]
                             + [f"{n} removed" for n in removed])
            applied = 0
            for i, row in enumerate(rows):
                rewritten = self._in_version(row, target, renamed, i)
                if rewritten is None:
                    continue
                before = row.get(version_field)
                row.clear()
                row.update(rewritten)                   # same dict: its position is found at the end
                self._row_entry(rule, row, field=version_field, original=text(before),
                                injected=text(row.get(version_field)), note=note)
                applied += 1
            self._line(rule, requested, applied)

    def _in_version(self, row: Row, schema: CanonicalSchema, renamed: dict[str, str], index: int) -> Row | None:
        """The event as the other version writes it: kept fields as they are, renamed ones converted
        (kg -> grams), new ones made; None if the result isn't valid in that version."""
        entity = schema.entity(self.entity.name)
        source = {b: a for a, b in renamed.items()}
        old = {f.name for f in self.entity.fields}
        out: Row = {}
        for f in entity.fields:
            if f.name == self.spec.schema_version_field:
                value = self.values.typed_value(f, schema.schema_version)
            elif f.name in source and source[f.name] in row:
                value = _converted(row[source[f.name]], source[f.name], f)
            elif f.name in row and f.name in old:
                value = row[f.name]
            else:
                value = self.values.value(entity.name, f, out, 1_000_000 + index)
            if check_value(value, f, True) is not None:
                value = self.values.value(entity.name, f, out, 1_000_000 + index, allow_null=not f.required)
            out[f.name] = value
        return None if row_problems(out, entity, schema) else out

    # ---- bad: events re-delivered or delivered late ----------------------------------------
    def _duplicates(self, rule: StreamRule) -> None:
        rng = self.streams.get("#rule", rule.rule_id)
        pool = [(b, r) for b in self._sources(rule) for r in b.rows]
        wanted = self._wanted(rule, len(pool))
        candidates = [(b, r) for b, r in pool if self._free(r) and self._current(r)]
        rng.shuffle(candidates)
        to = rule.target.get("to_batch")
        applied, note = 0, ""
        for batch, source in candidates:
            if applied >= wanted:
                break
            dest = self.stream.batches[to] if to is not None else batch
            if not dest.delivered:
                note = f"batch {dest.index} is not delivered"
                break
            twin = copy.deepcopy(source)
            changed = ""
            if rule.defect_id == "DUPLICATE_KEY":
                changed = self._change_non_key(twin, rng)
                if changed is None:
                    continue
            if not self._redeliver(twin, dest, rng, after=source) or row_problems(twin, self.entity, self.schema):
                continue
            dest.rows.append(twin)
            self.used.update({id(source), id(twin)})
            ingest = self.spec.ingest_time_field or "ingest time"
            if rule.defect_id == "DUPLICATE_RECORD":
                text_note = f"first delivered in {batch.checkpoint_id}, re-delivered in {dest.checkpoint_id} with new {ingest}"
            else:
                text_note = (f"same {self.spec.event_key} as an event of {batch.checkpoint_id}, {changed}; "
                             f"delivered in {dest.checkpoint_id}")
            self._row_entry(rule, twin, ref=self._ref(source), note=text_note)
            applied += 1
        self._line(rule, wanted, applied, note)

    def _late(self, rule: StreamRule) -> None:
        rng = self.streams.get("#rule", rule.rule_id)
        event_name, ingest_name = self.spec.event_time_field, self.spec.ingest_time_field
        pool = [(b, r) for b in self._sources(rule) for r in b.rows]
        wanted = self._wanted(rule, len(pool))
        candidates = [(b, r) for b, r in pool if self._free(r) and self._current(r)
                      and parse_timestamp(r.get(event_name)) is not None]
        rng.shuffle(candidates)
        to = rule.target.get("to_batch")
        applied = 0
        for batch, row in candidates:
            if applied >= wanted:
                break
            dest = self.stream.batches[to] if to is not None else self._later_batch(batch)
            if dest is None or dest is batch or not dest.delivered:
                continue
            before = copy.deepcopy(row)
            if not self._redeliver(row, dest, rng, late=True) or self._problems(row) != {"late_arrival"}:
                row.clear()
                row.update(before)
                continue
            batch.rows = [r for r in batch.rows if r is not row]
            dest.rows.append(row)
            self.used.add(id(row))
            self._row_entry(rule, row, field=ingest_name or "", original=text(before.get(ingest_name)),
                            injected=text(row.get(ingest_name)),
                            note=f"{event_name} {row.get(event_name)} belongs to {batch.checkpoint_id} "
                                 f"but delivered in {dest.checkpoint_id}")
            applied += 1
        self._line(rule, wanted, applied)

    def _redeliver(self, row: Row, dest: Batch, rng: random.Random, after: Row | None = None, late: bool = False) -> bool:
        """Delivered in batch `dest`: an ingest time at a whole minute of its window (never before the
        event happened, after the first delivery of a copy, beyond the allowed lateness if late), and
        that batch's checkpoint id."""
        event_name, ingest_name, checkpoint = (self.spec.event_time_field, self.spec.ingest_time_field,
                                               self.spec.checkpoint_field)
        event = parse_timestamp(row.get(event_name))
        earliest = parse_timestamp(after.get(ingest_name)) if after is not None and ingest_name else None
        lateness = dt.timedelta(minutes=self.settings.allowed_lateness_minutes)
        start = self.settings.window_start(dest.index)
        minutes = list(range(self.settings.batch_minutes))
        rng.shuffle(minutes)
        for minute in minutes:
            moment = start + dt.timedelta(minutes=minute)
            if (event is not None and moment < event) or (earliest is not None and moment <= earliest):
                continue
            if late and (event is None or moment - event <= lateness):
                continue
            if ingest_name:
                row[ingest_name] = moment.strftime(TIMESTAMP)
            if checkpoint:
                row[checkpoint] = dest.checkpoint_id
            return True
        return False

    def _later_batch(self, batch: Batch) -> Batch | None:
        """The first batch that starts later than the allowed lateness after this one ends."""
        n = batch.index + math.ceil(self.settings.allowed_lateness_minutes / self.settings.batch_minutes) + 1
        return self.stream.batches[n] if n < len(self.stream.batches) else None

    def _change_non_key(self, row: Row, rng: random.Random) -> str | None:
        options = [f for f in self.entity.fields if f.name not in self.specials and f.type not in ("array", "object")]
        rng.shuffle(options)
        for f in options:
            for attempt in range(10):
                value = self.values.value(self.entity.name, f, row, 700000 + attempt, allow_null=False)
                if value != row.get(f.name):
                    before, row[f.name] = row.get(f.name), value
                    return f"{f.name} {text(before, f.scale)} -> {text(value, f.scale)}"
        return None

    # ---- one field or rule on chosen events ------------------------------------------------
    def _row_defect(self, rule: StreamRule) -> None:
        batches = [b for b in (self._batches(rule, "batches", "batch") or self.stream.batches) if b.delivered]
        rows = [r for b in batches for r in b.rows]
        wanted = self._wanted(rule, len(rows))
        rng = self.streams.get("#rule", rule.rule_id)
        candidates = [r for r in rows if self._free(r) and self._current(r)]
        rng.shuffle(candidates)
        applied = 0
        for row in candidates:
            if applied >= wanted:
                break
            if self._try_row(rule, row, rng):
                applied += 1
        self._line(rule, wanted, applied)

    def _try_row(self, rule: StreamRule, row: Row, rng: random.Random) -> bool:
        for path, schema_rule in self._targets(rule, rng)[:6]:
            holder, leaf = row, None
            if path is not None:
                holder, _ = container_at(row, path)
                leaf = field_at(self.entity, path)
                if holder is None or leaf is None:
                    continue
            before = copy.deepcopy(row)
            work = dataclasses.replace(rule, schema_rule=schema_rule) if schema_rule else rule
            change = OPERATIONS[rule.defect_id](row=holder, f=leaf, params=self._params(rule), rng=rng,
                                                mutator=self, rule=work)
            where = path or (change.field if change is not None else None)
            if change is not None and self._verified(work, row, where):
                spec = leaf or (field_at(self.entity, where) if where else None)
                scale = spec.scale if spec is not None else None
                self.used.add(id(row))
                self._row_entry(work, row, field=where or "", original=text(change.original, scale),
                                injected=text(change.injected, scale), check=self._expected(work, where), note=change.note)
                return True
            row.clear()
            row.update(before)
        return False

    def _targets(self, rule: StreamRule, rng: random.Random) -> list[tuple[str | None, str | None]]:
        if rule.defect_id == "INCONSISTENT_FIELD_COMBINATION":
            ids = [rule.schema_rule] if rule.schema_rule else [r.rule_id for r in self.schema.rules
                                                               if r.entity == self.entity.name and r.type != "derived_sum"]
            rng.shuffle(ids)
            return [(None, rid) for rid in ids]
        if rule.field:
            return [(rule.field, rule.schema_rule)]
        fitting = [f.name for f in self.entity.fields if f.name not in self.specials and fits(rule.defect_id, f, self.entity, set())]
        rng.shuffle(fitting)
        return [(name, None) for name in fitting]

    def _params(self, rule: StreamRule) -> dict[str, Any]:
        """A broken timestamp rule stays near the event: within one batch length (P03: ingest just before the event)."""
        return {"within_minutes": self.settings.batch_minutes, **rule.params}

    def _verified(self, rule: StreamRule, row: Row, path: str | None) -> bool:
        problems = self._problems(row)
        if rule.case_class != "bad":
            return not problems
        return problems == {self._expected(rule, path)}

    def _problems(self, row: Row) -> set[str]:
        problems = row_problems(row, self.entity, self.schema)
        if late_problem(row, self.entity, self.spec, self.settings):
            problems.add("late_arrival")
        return problems

    def _expected(self, rule: StreamRule, path: str | None) -> str:
        if rule.case_class == "boundary_valid":
            return "none"
        if rule.defect_id == "INCONSISTENT_FIELD_COMBINATION":
            return f"rule:{rule.schema_rule}"
        leaf = field_at(self.entity, path) if path else None
        if rule.defect_id == "OUT_OF_RANGE" and leaf is not None and leaf.type == "array":
            return "array_size"
        return CATALOG[rule.defect_id].expected_check

    # ---- lookups the operations use --------------------------------------------------------
    def schema_rule(self, rule_id: str | None) -> Rule:
        return next(r for r in self.schema.rules if r.rule_id == rule_id)

    def relationship_for(self, entity: str, field_name: str, rel_id: str | None) -> Relationship | None:
        return None

    def parent_values(self, rel: Relationship, field_name: str) -> set:
        return set()

    # ---- helpers ---------------------------------------------------------------------------
    def _batches(self, rule: StreamRule, *keys: str) -> list[Batch]:
        """The batches a rule names under the first of these target keys it has."""
        for key in keys:
            if key in rule.target:
                value = rule.target[key]
                return [self.stream.batches[n] for n in (value if isinstance(value, list) else [value])]
        return []

    def _sources(self, rule: StreamRule) -> list[Batch]:
        """Where duplicates and late events come from: from_batches (or batches), else every batch."""
        found = self._batches(rule, "from_batches", "batches", "batch") or self.stream.batches
        return [b for b in found if b.delivered]

    def _wanted(self, rule: StreamRule, pool: int) -> int:
        if rule.count is not None:
            return int(rule.count)
        return round_half_up(pool * float(rule.percentage) / 100)

    def _free(self, row: Row) -> bool:
        return id(row) not in self.used

    def _current(self, row: Row) -> bool:
        """An event of the stream's own schema version (not rewritten by drift)."""
        name = self.spec.schema_version_field
        return not name or row.get(name) == self.schema.schema_version

    def _ref(self, row: Row) -> str:
        return text(row.get(self.spec.event_key)) if self.spec.event_key else ""

    def _batch_entry(self, rule: StreamRule, batch: Batch, field: str = "", note: str = "") -> None:
        self.entries.setdefault(rule.rule_id, []).append(LedgerEntry(
            rule.rule_id, rule.case_class, rule.defect_id, rule.entity, batch.checkpoint_id, field=field,
            expected_check=CATALOG[rule.defect_id].expected_check, notes=note))

    def _row_entry(self, rule: StreamRule, row: Row, ref: str | None = None, field: str = "", original: str = "",
                   injected: str = "", check: str | None = None, note: str = "") -> None:
        self.entries.setdefault(rule.rule_id, []).append(LedgerEntry(
            rule.rule_id, rule.case_class, rule.defect_id, rule.entity, self._ref(row) if ref is None else ref,
            field=field, original_value=original, injected_value=injected,
            expected_check=check or CATALOG[rule.defect_id].expected_check, notes=note, row_id=id(row)))

    def _line(self, rule: StreamRule, requested: int, applied: int, note: str = "") -> None:
        if rule.defect_id in BATCH_DEFECTS:
            how = f"batch target {rule.target!r}"
        else:
            how = "percentage" if rule.count is None else "count"
        if not note and applied != requested:
            note = f"only {applied} events could take it"
        self.lines[rule.rule_id] = AllocationLine(rule.rule_id, rule.defect_id, rule.entity, rule.case_class,
                                                  requested, applied, how, note)

    def _ledger(self, rules: list[StreamRule]) -> list[LedgerEntry]:
        """Batch-level entries first, then each rule's events in file order (schema drift last);
        positions are file:line now that every batch is in arrival order."""
        places = {id(row): (batch.index, line, position(batch, line)) for batch, line, row in self.stream.records()}

        def events(rule: StreamRule) -> list[LedgerEntry]:
            entries = [e for e in self.entries.get(rule.rule_id, []) if e.row_id is not None]
            for e in entries:
                e.record_position = places[e.row_id][2] if e.row_id in places else None
            return sorted(entries, key=lambda e: places.get(e.row_id, (math.inf, 0))[:2])

        ledger = [e for r in rules for e in self.entries.get(r.rule_id, []) if e.row_id is None]
        ledger += [e for r in rules if r.defect_id != "SCHEMA_DRIFT" for e in events(r)]
        ledger += [e for r in rules if r.defect_id == "SCHEMA_DRIFT" for e in events(r)]
        for number, entry in enumerate(ledger, start=1):
            entry.ledger_id = f"L{number:04d}"
        return ledger


# ---- schema drift: renamed fields and their units --------------------------------------------

def _renames(changes: Any) -> dict[str, str]:
    """"weight_kg renamed to weight_grams (integer grams)" -> {"weight_kg": "weight_grams"}."""
    items = [changes] if isinstance(changes, str) else list(changes or [])
    found: dict[str, str] = {}
    for item in items:
        for old, new in _RENAMED.findall(str(item)):
            found.setdefault(old, new)
    return found


def _converted(value: Any, old_name: str, f) -> Any:
    """A renamed field's value in the new field: units converted by the names' suffixes (kg -> grams
    x 1000), then written in the new field's type."""
    number = to_decimal(value) if not isinstance(value, bool) else None
    if number is None:
        return value
    old_unit, new_unit = _UNITS.get(old_name.rsplit("_", 1)[-1]), _UNITS.get(f.name.rsplit("_", 1)[-1])
    if old_unit and new_unit and old_unit[0] == new_unit[0] and "_" in old_name and "_" in f.name:
        number = number * old_unit[1] / new_unit[1]
    if f.type == "integer":
        return int(number.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    if f.type == "decimal" and f.scale is not None:
        return number.quantize(Decimal(1).scaleb(-f.scale), rounding=ROUND_HALF_UP)
    return number if f.type == "decimal" else value


def _describe(spec: dict[str, Any]) -> str:
    if spec["type"] == "normal":
        return f"normal(mean {_plain(spec['mean'])}, sd {_plain(spec['stddev'])})"
    return f"uniform({_plain(spec['min'])}..{_plain(spec['max'])})"


def _number(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise PlanError(f"{value!r} is not a number") from None


def _plain(value: Any) -> str:
    number = float(value)
    return str(int(number)) if number == int(number) else f"{number:g}"


__all__ = ["StreamMutationResult", "StreamMutator", "StreamRule", "mutate_stream", "read_stream_rules"]
