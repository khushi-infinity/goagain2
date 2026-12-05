"""The validator: checks every row against the schema and, when given, the generation config.

    field_checks.py   required, type, enum, pattern, length, range, array_size (one per value)
    table_checks.py   duplicate_record, primary_key_unique, unique, referential_integrity, cardinality
    rule_checks.py    rule:Rxx for each schema rule
    config_checks.py  config:volume, config:date_range, config:distribution, config:fixed_value
    anomaly_checks.py the config's anomaly_checks (IQR outliers): flags, not failures
    findings.py       Finding and ValidationReport

Check names are the organisers' (How_To_Use_Data.md, Part C), and only root causes are reported.
Freshly generated data must come back with zero findings before step 4 corrupts anything.

    report = validate(dataset, config)
    report.ok, report.summary(), report.findings
"""
from __future__ import annotations

from ..dataset import Dataset
from .config_checks import config_findings
from .field_checks import check_value
from .findings import Finding, ValidationReport
from .rule_checks import rule_findings
from .table_checks import duplicate_and_key_findings, relationship_findings


def validate(dataset: Dataset, config=None) -> ValidationReport:
    schema = dataset.schema
    tables = {e.name: list(dataset.rows(e.name)) for e in dataset.entities()}
    report = ValidationReport(records={name: len(rows) for name, rows in tables.items()})
    bad_fields: dict[str, dict[int, set[str]]] = {}
    duplicates: dict[str, set[int]] = {}

    for entity in dataset.entities():
        known = {f.name for f in entity.fields}
        rows = tables[entity.name]
        found, duplicates[entity.name] = duplicate_and_key_findings(entity, rows)
        report.findings += found
        for position, row in enumerate(rows, start=1):
            if position in duplicates[entity.name]:
                continue
            for field in entity.fields:
                problem = check_value(row.get(field.name), field, field.name in row)
                if problem:
                    report.findings.append(Finding(problem[0], entity.name, position, problem[2],
                                                   _at(row, problem[2]), problem[1]))
                    bad_fields.setdefault(entity.name, {}).setdefault(position, set()).add(field.name)
            for name in row.keys() - known:
                report.findings.append(Finding("unknown_field", entity.name, position, name, row[name], "not in the schema"))

    report.findings += relationship_findings(schema, tables, duplicates)
    rows_with_findings: dict[str, set[int]] = {}
    for finding in report.findings:
        if finding.position:
            rows_with_findings.setdefault(finding.entity, set()).add(finding.position)
    report.findings += rule_findings(schema, tables, bad_fields, duplicates, rows_with_findings)
    if config is not None:
        report.findings += config_findings(dataset, config)
    return report


def _at(row, path: str):
    """The value at a dotted path ("vehicle.make"), or None when any step is missing."""
    value = row
    for step in path.split("."):
        value = value.get(step) if isinstance(value, dict) else None
    return value


__all__ = ["Finding", "ValidationReport", "check_value", "validate"]
