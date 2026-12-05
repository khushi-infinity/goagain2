"""What the validator reports: one Finding per problem, named with the organisers' check names
(How_To_Use_Data.md, Part C), plus config: checks for what the generation config asked for."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

SCHEMA_CHECKS = (
    "required", "type", "enum", "pattern", "length", "range", "array_size", "unique", "primary_key_unique",
    "duplicate_record", "referential_integrity", "cardinality", "unknown_field",   # and rule:Rxx
)
CONFIG_CHECKS = ("config:volume", "config:date_range", "config:distribution", "config:fixed_value", "config:pipeline")
# Event streams (pipeline mode): failures on a record or a batch, and statistical flags on a batch.
STREAM_CHECKS = ("schema_conformance", "late_arrival", "checkpoint_continuity")
FLAG_CHECKS = ("outlier", "volume_profile", "distribution_drift", "timestamp_continuity")


@dataclass(frozen=True)
class Finding:
    check: str                  # e.g. "range", "referential_integrity", "rule:R03", "config:volume"
    entity: str
    position: int | str | None  # 1-based record position in the entity; in a stream, "file:line" (None: not one record)
    field: str | None
    value: Any
    message: str
    ref: str | None = None      # a batch-level finding's checkpoint id (pipeline mode)

    @property
    def is_flag(self) -> bool:
        """A statistical flag (valid but unusual) rather than a failure."""
        return self.check in FLAG_CHECKS

    def __str__(self) -> str:
        where = (f"{self.entity}" + (f" #{self.position}" if self.position else "") + (f" {self.ref}" if self.ref else "")
                 + (f" {self.field}" if self.field else ""))
        return f"[{self.check}] {where}: {self.message}"


@dataclass
class ValidationReport:
    records: dict[str, int] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.findings

    def by_check(self) -> dict[str, int]:
        return dict(Counter(f.check for f in self.findings))

    def summary(self) -> str:
        total = sum(self.records.values())
        if self.ok:
            return f"valid: {total} records in {len(self.records)} entities, 0 findings"
        counts = ", ".join(f"{check} {n}" for check, n in sorted(self.by_check().items()))
        flags = sum(f.is_flag for f in self.findings)
        kinds = f" ({len(self.findings) - flags} failures, {flags} flags)" if flags else ""
        return f"{len(self.findings)} findings{kinds} in {total} records ({counts})"
