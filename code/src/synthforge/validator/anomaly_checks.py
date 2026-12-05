"""Statistical checks from the config's anomaly_checks. They flag rows; a flag is not a failure
(How_To_Use_Data.md Part C: an anomaly is valid but unusual, and it is flagged).

    {"check": "outlier", "entity": "order_items", "field": "quantity", "method": "iqr", "k": 3}

    outlier   a value outside the IQR fences Q1 - k x IQR and Q3 + k x IQR (k = 1.5 by default)

The quartiles are taken over the rows with no failure finding and a readable number, so a
deliberately broken value never moves the fences or picks up a flag on top of its failure.
The event-stream checks (volume_profile, distribution_drift, timestamp_continuity) need a
pipeline run; they are listed as not run here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ..dataset import Dataset
from ..dataset.values import to_decimal
from .findings import FLAG_CHECKS, Finding

DEFAULT_K = Decimal("1.5")


@dataclass
class AnomalyFlags:
    flags: list[Finding] = field(default_factory=list)
    covered: set[tuple[str, str]] = field(default_factory=set)     # (entity, field) an outlier check looked at
    not_run: list[str] = field(default_factory=list)               # checks this run can't do, and why


def anomaly_flags(dataset: Dataset, checks: list[dict[str, Any]] | None, findings: list[Finding]) -> AnomalyFlags:
    result = AnomalyFlags()
    failing = {(f.entity, f.position) for f in findings if f.position}
    for spec in checks or []:
        kind = spec.get("check")
        if kind != "outlier":
            result.not_run.append(f"{kind}: needs a pipeline run (event batches)" if kind in FLAG_CHECKS
                                  else f"{kind}: unknown anomaly check")
            continue
        entity, name = spec.get("entity"), spec.get("field")
        if spec.get("method", "iqr") != "iqr":
            result.not_run.append(f"outlier on {entity}.{name}: method {spec.get('method')!r} is not supported (iqr is)")
            continue
        if entity not in {e.name for e in dataset.entities()} or not dataset.schema.entity(entity).has_field(name):
            result.not_run.append(f"outlier on {entity}.{name}: no such entity or field")
            continue
        result.covered.add((entity, name))
        result.flags += _outliers(dataset, entity, name, Decimal(str(spec.get("k", DEFAULT_K))), failing)
    return result


def _outliers(dataset: Dataset, entity: str, name: str, k: Decimal, failing: set) -> list[Finding]:
    values: list[tuple[int, Any, Decimal]] = []
    for position, row in enumerate(dataset.rows(entity), start=1):
        raw = _at(row, name)
        number = _number(raw)
        if number is not None and (entity, position) not in failing:
            values.append((position, raw, number))
    if len(values) < 4:
        return []
    q1, q3 = quartiles(sorted(v[2] for v in values))
    low, high = q1 - k * (q3 - q1), q3 + k * (q3 - q1)
    return [Finding("outlier", entity, position, name, raw, f"{raw} is outside the IQR fences {_plain(low)}..{_plain(high)}")
            for position, raw, number in values if number < low or number > high]


def quartiles(ordered: list[Decimal]) -> tuple[Decimal, Decimal]:
    """Q1 and Q3 by linear interpolation between closest ranks (the usual spreadsheet and numpy rule)."""
    def at(fraction: Decimal) -> Decimal:
        rank = fraction * (len(ordered) - 1)
        below = int(rank)
        above = min(below + 1, len(ordered) - 1)
        return ordered[below] + (ordered[above] - ordered[below]) * (rank - below)
    return at(Decimal("0.25")), at(Decimal("0.75"))


def _at(row: dict, path: str) -> Any:
    """The value at a field's dotted path ("vehicle.model_year")."""
    value: Any = row
    for step in path.split("."):
        value = value.get(step) if isinstance(value, dict) else None
    return value


def _number(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, Decimal, float)):
        return Decimal(str(value))
    return to_decimal(value) if isinstance(value, str) else None


def _plain(number: Decimal) -> str:
    return format(number.normalize(), "f")
