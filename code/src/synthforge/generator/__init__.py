"""Stage 2: the generator. Schema + config + seed -> the full volume of valid rows (a Dataset).

    config.py         reads the organisers' generation_config.json
    randomness.py     one seeded random stream per entity and field
    distributions.py  uniform, normal, weighted, sequential, skewed
    patterns.py       random strings that match a regex pattern
    vocab.py          word lists for realistic fictional names, companies, products, cities
    values.py         one valid value for a field of each type
    rules.py          makes each row obey the schema's rules
    builder.py        row counts, keys, foreign keys and values, entity by entity

    dataset = generate(schema, GenerationConfig.load("generation_config.json"))

The rows are then validated (synthforge.validator) before anything else happens to them;
deliberate defects and anomalies are added only after that check passes (step 4).
"""
from __future__ import annotations

from ..canonical import CanonicalSchema
from ..dataset import Dataset
from .builder import Builder, GenerationError
from .config import ConfigError, GenerationConfig
from .rules import RuleError


def generate(schema: CanonicalSchema, config: GenerationConfig) -> Dataset:
    """The full volume of valid rows for every entity of the schema."""
    return Builder(schema, config).build()


__all__ = ["ConfigError", "GenerationConfig", "GenerationError", "RuleError", "generate"]
