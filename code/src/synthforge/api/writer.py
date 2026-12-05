"""Write an api-mode run as the organisers' P04 files (How_To_Use_Data.md, Part C and Part D):

    requests.jsonl                   one line per single request: case_id, case_class, method, path, headers, body
    responses.jsonl                  the response to each: 201 with the created body, or 422 with an errors list
    batch_request.json               the one batch call with every batch item
    batch_response.json              its 207 answer, one result per item
    response_contract_cases.jsonl    201 bodies to test a client against the response schema
    expected_validation_outcomes.csv the answer sheet: expected status and errors (path:check) of every case

Two independent sources meet here. The answer sheet comes from the anomaly ledger (what was
broken on purpose); the responses come from the validator (what a server that enforces the
contract would answer). They must agree case by case, error path and check included, or the
run stops: that is the proof that every invalid case fails for its intended reason only.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..canonical import CanonicalSchema
from ..dataset import Row
from ..engines.base import OutputFile
from ..engines.common.layout import ordered
from ..engines.common.text import json_ready
from ..generator.config import GenerationConfig
from ..generator.randomness import Streams
from ..generator.values import ValueMaker
from ..mutation import LedgerEntry
from ..validator import Finding
from ..validator.rule_checks import rule_field
from .cases import ApiCases

HEADERS = {"Content-Type": "application/json"}
CREATED, INVALID, MULTI_STATUS = 201, 422, 207
OUTCOME_COLUMNS = ("case_id", "endpoint", "case_class", "expected_status", "expected_errors", "config_rule_ids")


class ApiMismatch(ValueError):
    """The validator's answer to a case differs from what the ledger says it should be."""


def write_api(cases: ApiCases, schema: CanonicalSchema, config: GenerationConfig, tables: dict[str, list[Row]],
              findings: list[Finding], ledger: list[LedgerEntry], out_dir: str | Path) -> list[OutputFile]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    writer = _Writer(cases, schema, config, tables, findings, ledger)
    writer.check_agreement()
    return [
        writer.jsonl(out / "requests.jsonl", [writer.request_line(p) for p in cases.positions("single")], cases.request_entity),
        writer.jsonl(out / "responses.jsonl", [writer.response_line(p) for p in cases.positions("single")], "responses"),
        writer.json(out / "batch_request.json", writer.batch_request(), "batch"),
        writer.json(out / "batch_response.json", writer.batch_response(), "batch"),
        writer.jsonl(out / "response_contract_cases.jsonl",
                     [writer.contract_line(p) for p in cases.positions("response")], cases.response_entity),
        writer.outcomes(out / "expected_validation_outcomes.csv"),
    ]


class _Writer:
    def __init__(self, cases: ApiCases, schema: CanonicalSchema, config: GenerationConfig,
                 tables: dict[str, list[Row]], findings: list[Finding], ledger: list[LedgerEntry]) -> None:
        self.cases = cases
        self.schema = schema
        self.request = schema.entity(cases.request_entity)
        self.response = schema.entity(cases.response_entity)
        self.tables = tables
        self.rules = {r.rule_id: r for r in schema.rules}
        self.values = ValueMaker(config, Streams(f"{config.seed}|api-responses"))
        self.found: dict[tuple[str, int], list[Finding]] = defaultdict(list)
        for f in findings:
            if f.position:
                self.found[(f.entity, f.position)].append(f)
        self.expected: dict[tuple[str, int], list[LedgerEntry]] = defaultdict(list)
        for e in ledger:
            if e.case_class == "bad" and e.record_position and e.expected_check not in ("", "none"):
                self.expected[(e.entity, e.record_position)].append(e)
        self._created: dict[int, dict[str, Any]] = {}

    # ---- the two sources must agree --------------------------------------------------------
    def check_agreement(self) -> None:
        for entity, group in ((self.request.name, "single"), (self.request.name, "batch"), (self.response.name, "response")):
            for position in self.cases.positions(group):
                expected = sorted(self._expected_errors(entity, position))
                answered = sorted(f"{e['path']}:{_check_text(e)}" for e in self._errors(entity, position))
                if expected != answered:
                    raise ApiMismatch(f"{self.cases.case_id(entity, position)}: the ledger expects {expected or 'no errors'}, "
                                      f"the validator answers {answered or 'no errors'}")

    def _expected_errors(self, entity: str, position: int) -> list[str]:
        out = []
        for e in self.expected.get((entity, position), []):
            path = e.field
            if e.expected_check.startswith("rule:"):                 # reported on the rule's field
                path = rule_field(self.rules[e.expected_check[5:]]) or e.field
            out.append(f"{path}:{e.expected_check}")
        return out

    def _errors(self, entity: str, position: int) -> list[dict[str, Any]]:
        """The validator's findings for one case, as API error objects {path, check, rule_id?, message}."""
        errors = []
        for f in self.found.get((entity, position), []):
            error: dict[str, Any] = {"path": f.field or "", "check": f.check}
            if f.check.startswith("rule:"):
                rule = self.rules[f.check[5:]]
                error.update(check="rule", rule_id=rule.rule_id)
                error["message"] = rule.params.get("description") or f.message
            else:
                error["message"] = f.message
            errors.append(error)
        return errors

    # ---- requests and responses --------------------------------------------------------------
    def _body(self, entity_name: str, position: int) -> dict[str, Any]:
        entity = self.request if entity_name == self.request.name else self.response
        return json_ready(ordered(self.tables[entity_name][position - 1], entity.fields))

    def _class(self, entity: str, position: int) -> str:
        return "invalid" if self.expected.get((entity, position)) else "valid"

    def request_line(self, position: int) -> dict[str, Any]:
        name = self.request.name
        return {"case_id": self.cases.case_id(name, position), "case_class": self._class(name, position),
                "request": {"method": self.cases.endpoint.method, "path": self.cases.endpoint.path,
                            "headers": dict(HEADERS), "body": self._body(name, position)}}

    def response_line(self, position: int) -> dict[str, Any]:
        return {"case_id": self.cases.case_id(self.request.name, position), "response": self._response(position)}

    def _response(self, position: int) -> dict[str, Any]:
        errors = self._errors(self.request.name, position)
        if errors:
            return {"status": INVALID, "headers": dict(HEADERS), "body": {"errors": errors}}
        return {"status": CREATED, "headers": dict(HEADERS), "body": self._created_body(position)}

    def _created_body(self, position: int) -> dict[str, Any]:
        """What the server creates for a valid request: the request's fields echoed, the rest
        (the new key, the status) made from the response schema with their own seeded streams."""
        if position not in self._created:
            request = self.tables[self.request.name][position - 1]
            body: dict[str, Any] = {}
            for f in self.response.fields:
                if f.name in request and request[f.name] is not None:
                    body[f.name] = request[f.name]
                else:
                    body[f.name] = self.values.value(self.response.name, f, body, position - 1, allow_null=False)
            self._created[position] = json_ready(body)
        return self._created[position]

    def batch_request(self) -> dict[str, Any]:
        endpoint = self.cases.batch_endpoint
        items = [self._body(self.request.name, p) for p in self.cases.positions("batch")]
        return {"method": endpoint.method if endpoint else "POST",
                "path": endpoint.path if endpoint else f"{self.cases.endpoint.path}:batch",
                "headers": dict(HEADERS), "body": {"items": items}}

    def batch_response(self) -> dict[str, Any]:
        keys = self.response.primary_key or [f.name for f in self.response.fields[:1]]
        results = []
        for index, position in enumerate(self.cases.positions("batch")):
            errors = self._errors(self.request.name, position)
            if errors:
                results.append({"index": index, "status": INVALID, "errors": errors})
            else:
                created = self._created_body(position)
                results.append({"index": index, "status": CREATED, **{k: created[k] for k in keys}})
        return {"status": MULTI_STATUS, "headers": dict(HEADERS), "body": {"results": results}}

    def contract_line(self, position: int) -> dict[str, Any]:
        name = self.response.name
        return {"case_id": self.cases.case_id(name, position), "case_class": self._class(name, position),
                "response": {"status": CREATED, "headers": dict(HEADERS), "body": self._body(name, position)}}

    # ---- the answer sheet ------------------------------------------------------------------
    def outcomes(self, path: Path) -> OutputFile:
        rows = []
        groups = (("single", self.request.name, str(self.cases.endpoint)),
                  ("batch", self.request.name, str(self.cases.batch_endpoint or f"{self.cases.endpoint}:batch")),
                  ("response", self.response.name, f"response contract: {self.cases.response_name()}"))
        for group, entity, endpoint in groups:
            for position in self.cases.positions(group):
                entries = self.expected.get((entity, position), [])
                invalid = bool(entries)
                if group == "response":
                    status = "violates" if invalid else "conforms"
                else:
                    status = str(INVALID if invalid else CREATED)
                rows.append([self.cases.case_id(entity, position), endpoint, "invalid" if invalid else "valid", status,
                             ";".join(self._expected_errors(entity, position)),
                             ";".join(dict.fromkeys(e.config_rule_id for e in entries))])
        with path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(OUTCOME_COLUMNS)
            writer.writerows(rows)
        return OutputFile(path, "csv", "expected outcomes", len(rows))

    # ---- files -----------------------------------------------------------------------------
    @staticmethod
    def jsonl(path: Path, lines: list[dict[str, Any]], entity: str) -> OutputFile:
        with path.open("w", encoding="utf-8", newline="\n") as fh:
            for line in lines:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
        return OutputFile(path, "jsonl", entity, len(lines))

    @staticmethod
    def json(path: Path, document: dict[str, Any], entity: str) -> OutputFile:
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        return OutputFile(path, "json", entity, 1)


def _check_text(error: dict[str, Any]) -> str:
    return f"rule:{error['rule_id']}" if error.get("check") == "rule" else error["check"]
