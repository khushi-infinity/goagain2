"""The quality report (quality_report.json and .md): requested vs generated vs detected, in the
organisers' sections (How_To_Use_Data.md, Part D):

    summary               status, totals, validity rate, missed and unexplained findings
    volume                rows requested vs generated per entity
    quality_mix           per entity: requested %, generated bad / anomaly / boundary rows, what the
                          validator detected or flagged, valid records and validity rate
    defects_by_type       requested, injected and detected rows per defect
    checks                expected (from the ledger) vs actual (found by validation) per entity and check
    referential_integrity per relationship
    rule_conformance      per schema rule
    outputs               each written file read back
    reproducibility, missed_defects, unexplained_findings, and any mode-specific sections

Expected comes from the anomaly ledger: every bad entry must be found at its row with its
check, and every anomaly on a field an anomaly check looks at must be flagged. In an event
stream (pipeline mode) a row's position is file:line, and a batch-level entry (missing batch,
volume spike, timestamp gap, distribution shift) is matched by its checkpoint id with the
validator's batch finding; batch_findings lists those. Anything found
that the ledger doesn't explain is listed as unexplained. The status is PASS when nothing is
missed or unexplained and every file reads back. A rule that got fewer rows than it asked for
(for example an orphan rule when no parent has few enough children) is listed in the notes and
in defects_by_type, but doesn't fail the run: what was made is still fully accounted for, and
the organisers' samples report such a run as PASS too.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..canonical import CanonicalSchema
from ..engines.base import OutputFile
from ..generator.config import GenerationConfig
from ..mutation import AllocationLine, LedgerEntry
from ..mutation.ledger import BATCH_CHECKS
from ..mutation.plan import budget
from ..profiles import Profile
from ..validator import Finding
from ..validator.anomaly_checks import FLAG_CHECKS, AnomalyFlags
from .readback import read_back

REPORT_VERSION = "1.0"
RERUN_RULE = ("Same configuration file, same seed and same generator version produce byte-identical output "
              "files. Compare the sha256 values in manifest.json.")
Key = tuple[str, Any, str]                      # (entity, record position or a batch's checkpoint id, check)


@dataclass
class ReportInput:
    """Everything the report and the manifest are made from. Nothing here is mode-specific; a mode
    adds its own sections through `extra` (for example P03's batch_findings)."""
    pack_id: str
    schema: CanonicalSchema
    config: GenerationConfig
    profile: Profile
    records: dict[str, int]                     # final rows per entity
    ledger: list[LedgerEntry]
    allocation: list[AllocationLine]
    findings: list[Finding]                     # failures found in the written rows
    anomalies: AnomalyFlags                     # flags raised by the config's anomaly checks
    outputs: list[OutputFile]                   # the data files (not the ledger or the reports)
    root: Path                                  # paths are written relative to this folder
    volume_requested: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)

    def relative(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()


@dataclass
class Tally:
    """The ledger's expectations against what was found, as (entity, position, check) keys."""
    expected: set[Key]
    found: set[Key]
    failing_rows: dict[str, set[int]]           # entity -> positions with a failure finding
    flagged_rows: dict[str, set[int]]           # entity -> positions with an anomaly flag
    batch: set[Key] = field(default_factory=set)   # keys of stream batches (checkpoint ids), not rows

    @property
    def missed(self) -> set[Key]:
        return self.expected - self.found

    @property
    def unexplained(self) -> set[Key]:
        return self.found - self.expected


def tally(inp: ReportInput) -> Tally:
    expected: set[Key] = set()
    batch: set[Key] = set()
    for e in inp.ledger:
        if e.expected_check in ("", "none"):
            continue
        if not e.record_position:
            if e.expected_check in BATCH_CHECKS:       # a stream batch: found by its checkpoint id
                expected.add((e.entity, e.record_ref, e.expected_check))
                batch.add((e.entity, e.record_ref, e.expected_check))
            continue
        if e.case_class == "bad" or (e.case_class == "anomaly" and (e.entity, e.field) in inp.anomalies.covered):
            expected.add((e.entity, e.record_position, e.expected_check))
    failing: dict[str, set[int]] = {}
    for f in inp.findings:
        if f.position:
            failing.setdefault(f.entity, set()).add(f.position)
    flagged: dict[str, set[int]] = {}
    for f in inp.anomalies.flags:
        if f.position:
            flagged.setdefault(f.entity, set()).add(f.position)
    found: set[Key] = set()
    for f in [*inp.findings, *inp.anomalies.flags]:
        if f.position:
            found.add((f.entity, f.position, f.check))
        elif getattr(f, "ref", None):
            found.add((f.entity, f.ref, f.check))
            batch.add((f.entity, f.ref, f.check))
    return Tally(expected, found, failing, flagged, batch)


def quality_report(inp: ReportInput) -> dict[str, Any]:
    t = tally(inp)
    outputs = [_output(inp, f) for f in inp.outputs]
    shortfalls = [f"{a.rule_id} ({a.defect_id}, {a.entity}): {a.applied} of {a.requested} rows"
                  for a in inp.allocation if a.applied != a.requested]
    unreadable = [f"{o['file']}: {o.pop('error')}" for o in outputs if not o["parsed_ok"]]
    for o in outputs:
        o.pop("error", None)
    total = sum(inp.records.values())
    valid = total - sum(len(rows) for rows in t.failing_rows.values())
    status = "PASS" if not (t.missed or t.unexplained or unreadable) else "FAIL"     # a short rule is a note
    report: dict[str, Any] = {
        "report_version": REPORT_VERSION,
        "pack_id": inp.pack_id,
        "config_id": inp.config.config_id,
        "schema_id": inp.schema.schema_id,
        "schema_version": inp.schema.schema_version,
        "seed": inp.config.seed,
        "profile": inp.profile.profile_id,
        "summary": {
            "status": status,
            "total_records": total,
            "valid_records": valid,
            "validity_rate": _rate(valid, total),
            "ledger_entries": len(inp.ledger),
            "deliberate_failures_expected": len(t.expected),
            "checks_failed_or_flagged": len(t.found),
            "missed_defects": len(t.missed),
            "unexplained_findings": len(t.unexplained),
            "notes": [*(f"rule short of rows: {s}" for s in shortfalls), *(f"not read back: {u}" for u in unreadable),
                      *(f"anomaly check not run: {n}" for n in inp.anomalies.not_run)],
        },
        "volume": [{"entity": name, "requested": inp.volume_requested.get(name), "generated": count}
                   for name, count in inp.records.items()],
        "quality_mix": [_mix(inp, t, name, count) for name, count in inp.records.items()],
        "defects_by_type": _defects(inp, t),
        "checks": _checks(t),
        "referential_integrity": _links(inp, t),
        "rule_conformance": _rules(inp, t),
        "outputs": outputs,
        "reproducibility": {"seed": inp.config.seed, "rerun_rule": RERUN_RULE},
        "missed_defects": [_missed(inp, key) for key in sorted(t.missed, key=_order)],
        "unexplained_findings": [_unexplained(inp, key) for key in sorted(t.unexplained, key=_order)],
    }
    report.update(inp.extra)
    return report


# ---- sections ----------------------------------------------------------------------------

def _mix(inp: ReportInput, t: Tally, name: str, count: int) -> dict[str, Any]:
    def rows(case_class: str) -> int:
        return len({e.record_position for e in inp.ledger
                    if e.entity == name and e.case_class == case_class and e.record_position})
    failing = len(t.failing_rows.get(name, ()))
    return {
        "entity": name,
        "records": count,
        "requested_bad_pct": _pct(inp, name, "bad", count),
        "generated_bad_rows": rows("bad"),
        "detected_bad_rows": failing,
        "requested_anomaly_pct": _pct(inp, name, "anomaly", count),
        "generated_anomaly_rows": rows("anomaly"),
        "flagged_anomaly_rows": len(t.flagged_rows.get(name, ())),
        "boundary_valid_rows": rows("boundary_valid"),
        "valid_records": count - failing,
        "validity_rate": _rate(count - failing, count),
    }


def _defects(inp: ReportInput, t: Tally) -> list[dict[str, Any]]:
    requested: Counter = Counter()
    injected: Counter = Counter()
    for a in inp.allocation:
        requested[a.defect_id] += a.requested
        injected[a.defect_id] += a.applied
    detected: dict[str, set] = {d: set() for d in requested}
    for e in inp.ledger:
        where = e.record_position or (e.record_ref if (e.entity, e.record_ref, e.expected_check) in t.batch else None)
        if where and (e.entity, where, e.expected_check) in t.found:
            detected.setdefault(e.defect_id, set()).add((e.entity, where))
    return [{"defect_id": d, "requested_rows": requested[d], "injected_rows": injected[d],
             "detected_rows": len(detected.get(d, ()))} for d in sorted(requested)]


def _checks(t: Tally) -> list[dict[str, Any]]:
    expected = Counter((e, c) for e, _, c in t.expected)
    actual = Counter((e, c) for e, _, c in t.found)
    return [{"entity": entity, "check": check, "class": "anomaly_flag" if check in FLAG_CHECKS else "failure",
             "expected": expected[(entity, check)], "actual": actual[(entity, check)],
             "match": expected[(entity, check)] == actual[(entity, check)]}
            for entity, check in sorted(set(expected) | set(actual))]


def _links(inp: ReportInput, t: Tally) -> list[dict[str, Any]]:
    expected: Counter = Counter()
    for e in inp.ledger:
        if (e.entity, e.record_position, "referential_integrity") in t.expected:
            rel = _relationship_of(inp.schema, e.entity, e.field)
            if rel is not None:
                expected[rel] += 1
    found: Counter = Counter()
    for f in inp.findings:
        if f.check == "referential_integrity":
            rel = _relationship_of(inp.schema, f.entity, f.field)
            if rel is not None:
                found[rel] += 1
    return [{"relationship_id": r.relationship_id, "parent": r.parent, "child": r.child, "cardinality": r.cardinality,
             "violations_expected": expected[r.relationship_id], "violations_found": found[r.relationship_id]}
            for r in inp.schema.relationships]


def _relationship_of(schema: CanonicalSchema, child: str, field_name: str | None) -> str | None:
    for r in schema.relationships:
        if r.child == child and field_name in (",".join(r.child_key), r.child_key[0]):
            return r.relationship_id
    return None


def _rules(inp: ReportInput, t: Tally) -> list[dict[str, Any]]:
    expected = Counter(c for _, _, c in t.expected)
    found = Counter(c for _, _, c in t.found)
    return [{"rule_id": r.rule_id, "entity": r.entity, "description": r.params.get("description") or r.type,
             "violations_expected": expected[f"rule:{r.rule_id}"], "violations_found": found[f"rule:{r.rule_id}"]}
            for r in inp.schema.rules]


def _output(inp: ReportInput, f: OutputFile) -> dict[str, Any]:
    back = read_back(f.path, f.format, f.records)
    return {"file": inp.relative(f.path), "format": f.format, "records": back.records if back.ok else f.records,
            "parsed_ok": back.ok, "error": back.error}


def _missed(inp: ReportInput, key: Key) -> dict[str, Any]:
    entity, position, check = key
    entry = next((e for e in inp.ledger if (e.entity, e.record_position or e.record_ref, e.expected_check) == key), None)
    return {"ledger_id": entry.ledger_id if entry else None, "config_rule_id": entry.config_rule_id if entry else None,
            "entity": entity, "record_ref": entry.record_ref if entry else None, "record_position": position,
            "expected_check": check}


def _unexplained(inp: ReportInput, key: Key) -> dict[str, Any]:
    entity, position, check = key
    finding = next(f for f in [*inp.findings, *inp.anomalies.flags]
                   if (f.entity, f.position or getattr(f, "ref", None), f.check) == key)
    return {"entity": entity, "record_position": position, "field": finding.field, "check": check,
            "message": finding.message}


# ---- helpers -----------------------------------------------------------------------------

def _pct(inp: ReportInput, entity: str, case_class: str, rows: int) -> int | float:
    pct = budget(inp.config.raw, inp.profile, entity, case_class, rows)[1]
    return int(pct) if float(pct).is_integer() else pct


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _order(key: Key) -> tuple:
    place = key[1]
    return key[0], ((0, place, "") if isinstance(place, int) else (1, 0, str(place or ""))), key[2]


# ---- markdown ------------------------------------------------------------------------------

def quality_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        f"# Quality report: {report['pack_id']}",
        "",
        (f"Config `{report['config_id']}`, schema `{report['schema_id']}` {report['schema_version']}, "
         f"seed `{report['seed']}`, profile `{report['profile']}`."),
        "",
        (f"**Result: {s['status']}.** {s['total_records']} records, {s['valid_records']} valid "
         f"({_percent(s['validity_rate'])}). {s['deliberate_failures_expected']} deliberate findings expected from "
         f"the anomaly ledger; {s['checks_failed_or_flagged']} found. Missed: {s['missed_defects']}. "
         f"Unexplained: {s['unexplained_findings']}."),
    ]
    if s["notes"]:
        lines += ["", *(f"- {note}" for note in s["notes"])]
    lines += _table("Volume (requested vs generated)", ["Entity", "Requested", "Generated"],
                    [[v["entity"], v["requested"], v["generated"]] for v in report["volume"]])
    lines += _table("Volume and quality mix (requested vs generated vs detected)",
                    ["Entity", "Records", "Bad % requested", "Bad rows generated", "Bad rows detected",
                     "Anomaly % requested", "Anomaly rows generated", "Anomaly rows flagged", "Boundary-valid rows",
                     "Validity rate"],
                    [[m["entity"], m["records"], m["requested_bad_pct"], m["generated_bad_rows"], m["detected_bad_rows"],
                      m["requested_anomaly_pct"], m["generated_anomaly_rows"], m["flagged_anomaly_rows"],
                      m["boundary_valid_rows"], _percent(m["validity_rate"])] for m in report["quality_mix"]])
    if "batch_findings" in report:                      # pipeline mode: checks on whole batches
        lines += _table("Batch-level findings", ["Check", "Batch", "Class", "Detail"],
                        [[b["check"], b["ref"], b["class"], b["detail"]] for b in report["batch_findings"]])
    lines += _table("Defects by type", ["Defect", "Requested rows", "Injected rows", "Detected rows"],
                    [[d["defect_id"], d["requested_rows"], d["injected_rows"], d["detected_rows"]]
                     for d in report["defects_by_type"]])
    lines += _table("Checks (expected from ledger vs found by validation)",
                    ["Entity", "Check", "Class", "Expected", "Found", "Match"],
                    [[c["entity"], c["check"], c["class"], c["expected"], c["actual"], "yes" if c["match"] else "NO"]
                     for c in report["checks"]])
    lines += _table("Referential integrity",
                    ["Relationship", "Parent", "Child", "Cardinality", "Violations expected", "Violations found"],
                    [[r["relationship_id"], r["parent"], r["child"], r["cardinality"], r["violations_expected"],
                      r["violations_found"]] for r in report["referential_integrity"]])
    lines += _table("Business rule conformance",
                    ["Rule", "Entity", "Rule text", "Violations expected", "Violations found"],
                    [[r["rule_id"], r["entity"], r["description"], r["violations_expected"], r["violations_found"]]
                     for r in report["rule_conformance"]])
    lines += _table("Output files", ["File", "Format", "Records", "Parsed back OK"],
                    [[f"`{o['file']}`", o["format"], o["records"], "yes" if o["parsed_ok"] else "NO"]
                     for o in report["outputs"]])
    if report["missed_defects"]:
        lines += _table("Missed defects", ["Ledger", "Rule", "Entity", "Record", "Expected check"],
                        [[m["ledger_id"], m["config_rule_id"], m["entity"], m["record_ref"], m["expected_check"]]
                         for m in report["missed_defects"]])
    if report["unexplained_findings"]:
        lines += _table("Unexplained findings", ["Entity", "Record position", "Field", "Check", "Message"],
                        [[u["entity"], u["record_position"], u["field"], u["check"], u["message"]]
                         for u in report["unexplained_findings"]])
    lines += ["", "## Reproducibility", "", report["reproducibility"]["rerun_rule"], ""]
    return "\n".join(lines)


def _table(title: str, header: list[str], rows: list[list[Any]]) -> list[str]:
    if not rows:
        return ["", f"## {title}", "", "None."]
    out = ["", f"## {title}", "", "| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return out


def _cell(value: Any) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def _percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate * 100:.1f}%"
