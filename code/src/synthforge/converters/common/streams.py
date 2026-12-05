"""Pipeline settings ("stream") for event records.

An event record has a time it happened and a time it arrived. When both fields are
present we fill in the entity's stream block; a source that states it (x-stream)
wins over the guess.
"""
from __future__ import annotations

from typing import Any

_EVENT_TIME = ("event_time", "event_timestamp", "event_ts", "occurred_at")
_INGEST_TIME = ("ingest_time", "ingested_at", "received_at", "ingest_ts", "arrival_time")
_CHECKPOINT = ("checkpoint_id", "batch_id", "checkpoint")
_SCHEMA_VERSION = ("schema_version",)


def infer_stream(entity: dict[str, Any], notes, declared: dict[str, Any] | None = None) -> None:
    if declared:
        entity["stream"] = dict(declared)
        return
    fields = {f["name"]: f for f in entity.get("fields", [])}
    event_time = _first_present(_EVENT_TIME, fields)
    ingest_time = _first_present(_INGEST_TIME, fields)
    if not (event_time and ingest_time):
        return
    checkpoint = _first_present(_CHECKPOINT, fields)
    delivery = [name for name, f in fields.items() if "delivery field" in (f.get("description") or "").lower()]
    key = entity.get("primary_key") or []
    entity["stream"] = {
        "event_key": key[0] if len(key) == 1 else None,
        "event_time_field": event_time,
        "ingest_time_field": ingest_time,
        "checkpoint_field": checkpoint,
        "schema_version_field": _first_present(_SCHEMA_VERSION, fields),
        "delivery_fields": delivery or [name for name in (ingest_time, checkpoint) if name],
    }
    entity["stream"] = {k: v for k, v in entity["stream"].items() if v is not None}
    notes.inferred(entity["name"], f"stream settings guessed: events timed by {event_time}, arriving at {ingest_time}")


def _first_present(candidates: tuple[str, ...], fields: dict[str, Any]) -> str | None:
    return next((name for name in candidates if name in fields), None)
