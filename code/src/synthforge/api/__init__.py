"""API mode (P04): request and response payloads for one endpoint, a batch call, response-contract
cases, and the expected validation outcome of each case.

    cases.py    the cases, laid out from the config's api block, and which rows each rule may change
    writer.py   requests, responses, batch call, contract cases and the answer sheet

The rows themselves are made, checked and changed by the same generator, validator and step 4
as in dataset mode; nested fields ("vehicle.model_year") are targeted by their dotted path.
"""
from __future__ import annotations

from ..dataset import Dataset
from ..mutation import LedgerEntry
from .cases import ApiCases, Endpoint, plan_cases
from .writer import ApiMismatch, write_api


def echo_requests(dataset: Dataset, cases: ApiCases) -> Dataset:
    """The generated rows with the extra requests made for the response bodies taken out: each
    body echoes its request's fields (customer_ref, start_time, ...) and keeps its own key and
    status, the way the server's 201 answer would."""
    requests = list(dataset.rows(cases.request_entity))
    responses = [dict(r) for r in dataset.rows(cases.response_entity)]
    keep = cases.singles + cases.batch_items
    for body, source in zip(responses, requests[keep:]):
        for name in body:
            if source.get(name) is not None:
                body[name] = source[name]
    tables = {e.name: list(dataset.rows(e.name)) for e in dataset.entities()}
    tables.update({cases.request_entity: requests[:keep], cases.response_entity: responses})
    return Dataset(dataset.schema, tables)


def order_ledger(entries: list[LedgerEntry], cases: ApiCases) -> list[LedgerEntry]:
    """The ledger in case order (singles, batch items, response bodies), renumbered, with each
    record_ref the case id."""
    rank = {cases.request_entity: 0, cases.response_entity: 1}
    ordered = sorted(entries, key=lambda e: (rank.get(e.entity, 2), e.record_position or 0))
    for number, entry in enumerate(ordered, start=1):
        entry.ledger_id = f"L{number:04d}"
        if entry.record_position:
            entry.record_ref = cases.case_id(entry.entity, entry.record_position)
    return ordered


__all__ = ["ApiCases", "ApiMismatch", "Endpoint", "echo_requests", "order_ledger", "plan_cases", "write_api"]
