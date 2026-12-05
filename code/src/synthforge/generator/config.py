"""The generation config, in the organisers' format (generation_config.json, How_To_Use_Data.md Part D).

    seed            same seed + same config -> the same rows
    volume          rows per entity: a number ("customers": 40), or per parent:
                    {"relationship": "REL4", "per_parent": {"min": 1, "max": 4}}
                    {"relationship": "REL2", "per_parent_probability": 0.6}
    date_range      {"field": "orders.order_date", "start": ..., "end": ...} (one, or a list)
    distributions   per field ("entity.field", or "field" when there is one entity):
                    uniform, normal, weighted, sequential, skewed, optional_parent
    outputs.formats the formats to write
    quality_mix, defects, boundary_cases   used by step 4 (corruption), after the valid rows pass validation

A top-level key named like a field with a plain value fixes that field for every row
(the organisers' P05 sets "event_date": "2026-12-10").
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KNOWN_KEYS = {
    "config_id", "config_version", "description", "mode", "schema", "seed", "profile", "profile_file",
    "volume", "date_range", "distributions", "quality_mix", "defects", "boundary_cases", "anomaly_checks",
    "pipeline", "api", "outputs",
}


class ConfigError(ValueError):
    """The generation config is missing something or contradicts the schema."""


@dataclass
class GenerationConfig:
    seed: int = 1
    volume: dict[str, Any] = field(default_factory=dict)
    date_ranges: list[dict[str, Any]] = field(default_factory=list)
    distributions: dict[str, dict[str, Any]] = field(default_factory=dict)
    fixed_values: dict[str, Any] = field(default_factory=dict)
    formats: list[str] = field(default_factory=list)
    config_id: str | None = None
    description: str | None = None
    mode: str = "dataset"
    schema_path: str | None = None
    quality_mix: dict[str, Any] = field(default_factory=dict)
    defects: list[dict[str, Any]] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GenerationConfig:
        if not isinstance(data, dict):
            raise ConfigError("the generation config must be a JSON object")
        seed = data.get("seed", 1)
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ConfigError(f"seed must be a whole number, not {seed!r}")
        date_range = data.get("date_range") or []
        return cls(
            seed=seed,
            volume=dict(data.get("volume") or {}),
            date_ranges=[date_range] if isinstance(date_range, dict) else list(date_range),
            distributions=dict(data.get("distributions") or {}),
            fixed_values={k: v for k, v in data.items()
                          if k not in KNOWN_KEYS and not isinstance(v, (dict, list))},
            formats=list((data.get("outputs") or {}).get("formats") or []),
            config_id=data.get("config_id"),
            description=data.get("description"),
            mode=data.get("mode") or "dataset",
            schema_path=(data.get("schema") or {}).get("path"),
            quality_mix=dict(data.get("quality_mix") or {}),
            defects=list(data.get("defects") or []),
            raw=data,
        )

    @classmethod
    def load(cls, path: str | Path) -> GenerationConfig:
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"{path} is not valid JSON: {exc}") from exc

    def distribution(self, entity: str, name: str) -> dict[str, Any] | None:
        """The distribution for entity.name, or for a bare name (single-entity configs)."""
        return self.distributions.get(f"{entity}.{name}") or self.distributions.get(name)

    def date_range(self, entity: str, name: str) -> tuple[str, str] | None:
        for item in self.date_ranges:
            if item.get("field") in (f"{entity}.{name}", name):
                return str(item["start"]), str(item["end"])
        return None
