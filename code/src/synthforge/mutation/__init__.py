"""Step 4: deliberate defects, anomalies and boundary values, added after the valid data passes.

    catalog.py     what each defect is (class, the check that must catch it, which fields it fits)
    plan.py        how many rows each rule gets: budgets by percentage, explicit rules first,
                   then weights (largest remainder); profile suggestions when the config lists none
    operations.py  one function per kind of change
    verify.py      what the validator would say about one row
    mutator.py     picks rows, applies, verifies (or undoes and retries), records
    ledger.py      the anomaly ledger, and its reconciliation with the validator's findings

    result = mutate(valid_dataset, config, profile)
    result.dataset, result.ledger, result.allocation
"""
from __future__ import annotations

from ..dataset import Dataset
from ..generator.config import GenerationConfig
from ..profiles import Profile
from .ledger import LedgerEntry, Reconciliation, reconcile, write_ledger
from .mutator import AllocationLine, MutationResult, Mutator, Scope
from .plan import MutationRule, PlanError


def mutate(dataset: Dataset, config: GenerationConfig, profile: Profile, scope: Scope | None = None) -> MutationResult:
    """scope(rule) -> the record positions a rule may change, or None for any row (api mode keeps
    each rule inside its group of cases: single requests, batch items, response bodies)."""
    return Mutator(dataset, config, profile, scope).run()


__all__ = ["AllocationLine", "LedgerEntry", "MutationResult", "MutationRule", "PlanError", "Reconciliation", "Scope",
           "mutate", "reconcile", "write_ledger"]
