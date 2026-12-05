"""The cases of an api-mode run, laid out from the config's `api` block (How_To_Use_Data.md,
Part C, "API conventions (P04)").

    "api": {"endpoint": "POST /v1/appointments", "valid_cases": 8,
            "batch": {"endpoint": "POST /v1/appointments:batch", "valid_items": 5, "invalid_items_from": ["B01", ...]},
            "response_contract_cases": {"valid": 2, "invalid_from": ["R01", "R02"]}}

Three groups of cases, each made of rows of one entity:

    group      entity                  rows                                      case ids
    single     the endpoint's request  valid_cases + the counts of its rules     API-001 ... API-020
    batch      the endpoint's request  valid_items + the counts of its rules     BATCH-01#0 ... BATCH-01#7
    response   the endpoint's 201 body valid + the counts of its rules           RSP-001 ... RSP-004

The request rows are singles first (positions 1..S), then batch items (S+1..S+B); the response
rows are positions 1..R. Each defect rule changes rows of its own group only: rules named in
invalid_items_from go to the batch, rules named in invalid_from to the response bodies, every
other rule on the request entity to the single requests. One defect per case, so the number of
invalid cases in a group is the sum of its rules' counts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..canonical import CanonicalSchema
from ..generator.config import ConfigError, GenerationConfig
from ..mutation import MutationRule, PlanError

NOT_FOR_API = ("DUPLICATE_RECORD", "DUPLICATE_KEY", "BROKEN_FOREIGN_KEY", "ORPHAN_RECORD")


@dataclass(frozen=True)
class Endpoint:
    method: str
    path: str

    @classmethod
    def parse(cls, text: str, where: str) -> Endpoint:
        parts = str(text or "").split()
        if len(parts) != 2:
            raise ConfigError(f"{where}: give the endpoint as 'METHOD /path', not {text!r}")
        return cls(parts[0].upper(), parts[1])

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


@dataclass
class ApiCases:
    request_entity: str
    response_entity: str
    endpoint: Endpoint
    batch_endpoint: Endpoint | None
    singles: int                                   # single requests
    batch_items: int                               # items in the one batch call
    responses: int                                 # response-contract cases
    group_of_rule: dict[str, str] = field(default_factory=dict)    # rule id -> single | batch | response

    # ---- volume and scope ----------------------------------------------------------------
    def volume(self) -> dict[str, int]:
        return {self.request_entity: self.singles + self.batch_items, self.response_entity: self.responses}

    def requested(self) -> dict[str, str]:
        """The volume in words, for the quality report."""
        return {self.request_entity: f"{self.singles} single + {self.batch_items} batch items",
                self.response_entity: f"{self.responses} response contract cases"}

    def generation_volume(self) -> dict[str, int]:
        """What the generator makes: one extra valid request per response body, whose fields the
        body echoes (see echo_requests), so a contract case looks like a real answer to a request."""
        return {self.request_entity: self.singles + self.batch_items + self.responses,
                self.response_entity: self.responses}

    def positions(self, group: str) -> list[int]:
        if group == "single":
            return list(range(1, self.singles + 1))
        if group == "batch":
            return list(range(self.singles + 1, self.singles + self.batch_items + 1))
        return list(range(1, self.responses + 1))

    def scope(self, rule: MutationRule) -> list[int]:
        """The positions a rule may change: its group's (rules the config doesn't name, such as a
        profile's suggestions, go to the single requests or the response bodies by entity)."""
        if rule.defect_id in NOT_FOR_API:
            raise PlanError(f"{rule.rule_id}: {rule.defect_id} adds or removes records, which api mode's "
                            "fixed cases don't allow")
        group = self.group_of_rule.get(rule.rule_id)
        if group is None:
            group = "response" if rule.entity == self.response_entity else "single"
        return self.positions(group)

    # ---- case ids --------------------------------------------------------------------------
    def group(self, entity: str, position: int) -> str:
        if entity == self.response_entity:
            return "response"
        return "single" if position <= self.singles else "batch"

    def case_id(self, entity: str, position: int) -> str:
        group = self.group(entity, position)
        if group == "single":
            return f"API-{position:03d}"
        if group == "batch":
            return f"BATCH-01#{position - self.singles - 1}"
        return f"RSP-{position:03d}"

    def response_name(self) -> str:
        """The response body's contract name, as the OpenAPI schema calls it (AppointmentCreated)."""
        return "".join(part.capitalize() for part in re.split(r"[_\W]+", self.response_entity) if part)


def plan_cases(schema: CanonicalSchema, config: GenerationConfig) -> ApiCases:
    api = config.raw.get("api")
    if not isinstance(api, dict):
        raise ConfigError("api mode needs an 'api' block: endpoint, valid_cases, batch, response_contract_cases")
    endpoint = Endpoint.parse(api.get("endpoint"), "api.endpoint")
    request_entity, response_entity = _entities(schema, endpoint)
    batch = api.get("batch") or {}
    contract = api.get("response_contract_cases") or {}
    batch_ids = [str(i) for i in batch.get("invalid_items_from") or []]
    response_ids = [str(i) for i in contract.get("invalid_from") or []]

    group_of_rule: dict[str, str] = {}
    invalid = {"single": 0, "batch": 0, "response": 0}
    known = set()
    for item in config.defects:
        rule_id = str(item.get("id") or item.get("defect_id"))
        known.add(rule_id)
        entity = (item.get("target") or {}).get("entity")
        if rule_id in batch_ids:
            group = "batch"
        elif rule_id in response_ids:
            group = "response"
        else:
            group = "response" if entity == response_entity else "single"
        expected_entity = response_entity if group == "response" else request_entity
        if entity != expected_entity:
            raise ConfigError(f"{rule_id}: a {group} case changes {expected_entity}, not {entity!r}")
        group_of_rule[rule_id] = group
        invalid[group] += _cases(item, rule_id)
    for rule_id in batch_ids + response_ids:
        if rule_id not in known:
            raise ConfigError(f"api: {rule_id} is named as a batch or response case but is not in defects[]")

    return ApiCases(
        request_entity=request_entity, response_entity=response_entity, endpoint=endpoint,
        batch_endpoint=Endpoint.parse(batch["endpoint"], "api.batch.endpoint") if batch.get("endpoint") else None,
        singles=_whole(api.get("valid_cases", 0), "api.valid_cases") + invalid["single"],
        batch_items=_whole(batch.get("valid_items", 0), "api.batch.valid_items") + invalid["batch"],
        responses=_whole(contract.get("valid", 0), "api.response_contract_cases.valid") + invalid["response"],
        group_of_rule=group_of_rule,
    )


def _entities(schema: CanonicalSchema, endpoint: Endpoint) -> tuple[str, str]:
    """The request entity and the success-response entity of the endpoint, from the schema's api
    block; for a schema without one: the only two entities, request first."""
    names = {e.name for e in schema.entities}
    for item in (schema.api or {}).get("endpoints") or []:
        if str(item.get("method", "")).upper() == endpoint.method and item.get("path") == endpoint.path:
            request = item.get("request")
            responses = item.get("responses") or {}
            success = next((responses[code] for code in sorted(responses) if str(code).startswith("2")), None)
            if request in names and success in names:
                return request, success
            raise ConfigError(f"the schema's {endpoint} names {request!r} and {success!r}, which are not both entities")
    if len(schema.entities) == 2:
        return schema.entities[0].name, schema.entities[1].name
    raise ConfigError(f"the schema has no endpoint {endpoint} in its api block")


def _cases(item: dict[str, Any], rule_id: str) -> int:
    """How many cases a rule makes: one per row, so it needs a fixed number of rows."""
    if "count" in item:
        return _whole(item["count"], f"{rule_id}.count")
    if "record_positions" in item:
        raise ConfigError(f"{rule_id}: api mode places each rule in its group of cases; give a count, "
                          "not record_positions")
    raise ConfigError(f"{rule_id}: in api mode each defect rule needs a count (the number of invalid cases it makes)")


def _whole(value: Any, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ConfigError(f"{where} must be a whole number of cases, not {value!r}")
    return value
