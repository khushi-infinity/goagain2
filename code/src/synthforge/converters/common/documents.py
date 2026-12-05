"""Load JSON or YAML text into Python objects."""
from __future__ import annotations

import json
from typing import Any

import yaml


def load_json_or_yaml(text: str) -> Any:
    """JSON first (strict and fast), then YAML (which also covers OpenAPI files)."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return yaml.safe_load(text)
