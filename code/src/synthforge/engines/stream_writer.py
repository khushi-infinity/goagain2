"""Pipeline mode's output: one JSON Lines file per delivered batch, and the checkpoint log
(the organisers' P03 layout):

    <data>/<stream>/ingest_date=2026-11-24/hour=00/part-00000.jsonl   the batch's events in arrival
                                                                     order, each in its own schema
                                                                     version's field order
    <data>/_checkpoints.jsonl                                       one line per delivered batch

UTF-8, "\n" line ends, the same JSON text as the jsonl engine. A batch that was not delivered has
no file and no log line. Old *.jsonl files under <data>/<stream>/ that this run doesn't write
(an earlier run's batches) are removed, so the folder holds exactly this stream.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..dataset.stream import Stream
from .base import EngineResult, OutputFile
from .json_engine import record_json


def write_stream(stream: Stream, data_dir: str | Path) -> EngineResult:
    data_dir = Path(data_dir)
    name = stream.settings.stream
    delivered = stream.delivered()
    keep = {(data_dir / b.file).resolve() for b in delivered}
    stream_dir = data_dir / name
    if stream_dir.is_dir():
        for old in sorted(stream_dir.rglob("*.jsonl")):
            if old.resolve() not in keep:
                old.unlink()
        for folder in sorted((p for p in stream_dir.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            if not any(folder.iterdir()):
                folder.rmdir()
    files = []
    for batch in delivered:
        path = data_dir / batch.file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes("".join(record_json(row, stream.entity_for(row)) + "\n" for row in batch.rows).encode("utf-8"))
        files.append(OutputFile(path, "jsonl", name, len(batch.rows)))
    log = data_dir / stream.settings.checkpoint_log
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_bytes("".join(json.dumps(b.log_line(name)) + "\n" for b in delivered).encode("utf-8"))
    files.append(OutputFile(log, "jsonl", "checkpoint log", len(delivered)))
    return EngineResult(files)
