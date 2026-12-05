"""The anomaly ledger: one line per deliberate change, in the organisers' columns
(How_To_Use_Data.md Part D), and the check that it matches what the validator finds.

    ledger_id, pack_id, config_rule_id, case_class, defect_id, entity, record_ref, record_position,
    field, original_value, injected_value, expected_check, notes

In a dataset the position is the record's 1-based place in its entity. In an event stream
(pipeline mode) it is file:line, and a batch-level entry (a missing batch, a volume spike...)
has no position: its record_ref is the batch's checkpoint id, matched with the validator's
batch finding of that checkpoint.
"""
from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

COLUMNS = ("ledger_id", "pack_id", "config_rule_id", "case_class", "defect_id", "entity", "record_ref",
           "record_position", "field", "original_value", "injected_value", "expected_check", "notes")
MISSING = object()                       # marks a key removed from the row (MISSING_FIELD): "<absent>"


@dataclass
class LedgerEntry:
    config_rule_id: str
    case_class: str
    defect_id: str
    entity: str
    record_ref: str
    field: str = ""
    original_value: str = ""
    injected_value: str = ""
    expected_check: str = ""
    notes: str = ""
    row_id: int | None = None            # id() of the row object, to find its final position
    record_position: int | str | None = None   # filled in once every change is made (file:line in a stream)
    ledger_id: str = ""


BATCH_CHECKS = ("checkpoint_continuity", "volume_profile", "distribution_drift", "timestamp_continuity")


@dataclass
class Reconciliation:
    """The ledger's entries against the validator's findings: (entity, position, check) for a
    bad record; (entity, checkpoint id, check) for a stream's batch-level entry."""
    expected: set[tuple[str, Any, str]] = field(default_factory=set)
    found: set[tuple[str, Any, str]] = field(default_factory=set)

    @property
    def missing(self) -> set:
        return self.expected - self.found

    @property
    def unexpected(self) -> set:
        return self.found - self.expected

    @property
    def ok(self) -> bool:
        return not self.missing and not self.unexpected

    def summary(self) -> str:
        if self.ok:
            return f"every bad ledger entry found by the validator ({len(self.expected)} of {len(self.expected)}), nothing else"
        return (f"{len(self.expected - self.missing)} of {len(self.expected)} ledger entries found; "
                f"missing {sorted(self.missing)[:5]}, unexpected {sorted(self.unexpected)[:5]}")


def text(value: Any, scale: int | None = None) -> str:
    """A value as the ledger shows it."""
    if value is MISSING:
        return "<absent>"
    if value is None:
        return "<null>"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Decimal) and scale is not None and -value.as_tuple().exponent <= scale:
        return str(value.quantize(Decimal(1).scaleb(-scale)))
    if isinstance(value, (list, dict)):
        return json.dumps(value, default=str)
    return str(value)


def write_ledger(entries: list[LedgerEntry], path: str | Path, pack_id: str,
                 position_text: Callable[[LedgerEntry], str] | None = None) -> Path:
    """position_text: how record_position is written (api mode writes the case id, as the organisers do)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(COLUMNS)
        for e in entries:
            writer.writerow([e.ledger_id, pack_id, e.config_rule_id, e.case_class, e.defect_id, e.entity, e.record_ref,
                             (position_text(e) if position_text and e.record_position else e.record_position or ""), e.field, e.original_value, e.injected_value, e.expected_check, e.notes])
    return path


def reconcile(entries: list[LedgerEntry], findings) -> Reconciliation:
    expected = set()
    for e in entries:
        if e.expected_check in ("none", ""):
            continue
        if e.record_position and e.case_class == "bad":
            expected.add((e.entity, e.record_position, e.expected_check))
        elif not e.record_position and e.expected_check in BATCH_CHECKS:      # a batch: missing, spike, gap, shift
            expected.add((e.entity, e.record_ref, e.expected_check))
    found = {(f.entity, f.position or getattr(f, "ref", None), f.check) for f in findings
             if f.position or getattr(f, "ref", None)}
    return Reconciliation(expected, found)
